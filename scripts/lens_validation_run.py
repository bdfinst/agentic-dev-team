#!/usr/bin/env python3
"""Run the two baseline arms and one lens over the lens's cases, and write one artifact.

The arms are B-generalist (a generic review prompt), B-correctness
(correctness-review) and the lens, all on the shared output contract and the same
read-only tools, so they differ only in prompt, model and effort. B-generalist and
B-correctness run on correctness-review's model and effort. Every case runs 3
trials per arm, each in a fresh copy of the case under an opaque name.

The baselines run every case: the lens's own cases (every evals/expected entry
with a block for the lens, finding and clean) and any case added with --cases.
The lens arm runs only its own. A lens case whose block cannot be graded (a
verdict block with no `mustMention`, say) is skipped, named on stderr and
recorded in the artifact; the same case named in --cases is an error. Every arm is graded by the case's finding
constraints, so a baseline that words a finding its own way still matches. For
correctness-review the lens is B-correctness: it runs once and the artifact
records it under both labels, marking the lens arm `same_as`.

A trial is gradeable when its output parses to the shared output contract. An
output with no finding is a miss; a timeout, a CLI error or an output that does
not parse is a harness error and says nothing about the lens.

Progress goes to stderr, one line per trial: `<arm> <case> n/N spent $x of $est`.
The artifact is rewritten as `incomplete` after every trial, so a process killed
outright keeps each paid trial. With --resume <artifact>, trials that matched or
missed are not run again, each harness error is run again with its earlier record
kept (`superseded: true`), and the artifact is finished in place. A resumed run
counts what the earlier session spent toward --max-cost, and its estimate prices
only the trials still to run. An artifact killed before its first trial finished
is an empty file; resuming it starts the run over under the same run ID. One run
holds an artifact at a time, through a `<artifact>.lock` file beside it. Ctrl-C and
SIGTERM end the run, keeping the completed trials in a valid artifact with status
`incomplete`.

Exit codes:
  0  the run completed and the artifact was written
  1  the run was declined, or stopped early (spend limit, systemic failure, Ctrl-C
     or a termination signal, or an unexpected error; the artifact keeps the
     completed trials), or the artifact could not be written (its JSON is printed
     to stdout so paid results survive)
  2  usage error or pre-run refusal, including an unknown lens (the valid names
     are listed, the nearest match first) and an artifact another run holds
Messages go to stderr.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from contextlib import ExitStack
from functools import partial
from pathlib import Path

# The only sys.path bootstrap: it makes the harness packages importable.
_PACKAGE_PARENT = Path(__file__).resolve().parent / "lib"
if str(_PACKAGE_PARENT) not in sys.path:
    sys.path.insert(0, str(_PACKAGE_PARENT))

from lens_validation import lens_artifact, planning, report, resume
from lens_validation.artifact_lock import artifact_lock
from model_effort import session
from model_effort.cli_args import (
    add_run_args,
    console_from,
    positive_int,
    spend_limit_from,
    trial_settings_from,
)
from model_effort.deps import Deps
from model_effort.errors import UsageError
from model_effort.execution import NO_PRIOR_RUN
from model_effort.interrupts import RunGuard
from model_effort.trial_count import TrialCount

TRIALS_FLAG_REASON = "--trials"
TRIALS_DEFAULT_REASON = "lens-validation default"
TRIALS_RESUMED_REASON = "the resumed artifact"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lens_validation_run.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--lens",
        required=True,
        help="the lens to validate, as in plugins/dev-team/agents/<lens>.md",
    )
    parser.add_argument(
        "--cases",
        nargs="+",
        default=[],
        metavar="STEM",
        help="extra evals/expected case stems from another lens's category; the "
        "baselines run them, the lens does not",
    )
    parser.add_argument(
        "--trials",
        type=positive_int,
        help=f"trials per arm per case (default: {planning.DEFAULT_TRIALS})",
    )
    parser.add_argument(
        "--resume",
        type=Path,
        metavar="ARTIFACT",
        help="finish an interrupted run in place: its trials, cases and arms come "
        "from the artifact, so --trials and --cases are refused",
    )
    add_run_args(parser, planning.RUNS_DIR)
    return parser


def main(argv: Sequence[str] | None = None, *, deps: Deps | None = None) -> int:
    deps = deps or Deps()
    args = _build_parser().parse_args(argv)
    return session.run_cli(lambda guard: _run(args, deps, guard))


def _run(args: argparse.Namespace, deps: Deps, guard: RunGuard) -> int:
    console = console_from(deps)
    spend_limit = spend_limit_from(args.max_cost_usd)
    with ExitStack() as held:
        previous = (
            held.enter_context(resume.locked_previous(args.resume, args.lens))
            if args.resume is not None
            else None
        )
        _refuse_options_the_artifact_fixes(args, previous)
        recorded = previous.recorded if previous else None
        with planning.plan_lens_run(
            args.lens,
            trials=_trial_count(args, recorded),
            extra_cases=recorded.stems if recorded else args.cases,
            runs_dir=args.runs_dir,
            now=deps.clock(),
            rng=deps.rng,
            git_sha=deps.read_git_sha(),
            eval_paths=deps.eval_paths,
            pricing_table=deps.pricing_table,
            resume=(previous.run_id, previous.path) if previous else None,
        ) as lens_plan:
            for case in lens_plan.cases.unconvertible:
                print(
                    f"unconvertible case skipped: {case.stem}: {case.reason}",
                    file=console.stderr,
                )
            if previous is None:
                held.enter_context(artifact_lock(lens_plan.plan.artifact_path))
            else:
                resume.refuse_unresumable_run(previous, lens_plan)
            return session.run_session(
                lens_plan.plan,
                trial_settings_from(args, lens_plan.trials),
                spend_limit,
                console,
                assume_yes=args.yes,
                pricing_table=deps.pricing_table,
                run_trial=deps.run_trial,
                guard=guard,
                prior=previous.prior() if previous else NO_PRIOR_RUN,
                render_progress=report.render_progress,
                shape_artifact=partial(
                    lens_artifact.shape_artifact,
                    lens_plan=lens_plan,
                    previous_artifact=(
                        previous.data if previous and previous.recorded else None
                    ),
                ),
                checkpoint=True,
            )


def _refuse_options_the_artifact_fixes(
    args: argparse.Namespace, previous: resume.Previous | None
) -> None:
    if previous is None or previous.recorded is None:
        return
    if args.trials is not None or args.cases:
        raise UsageError(
            "--resume takes the trials and cases from the artifact: drop --trials "
            "and --cases"
        )


def _trial_count(
    args: argparse.Namespace, recorded: resume.RecordedRun | None
) -> TrialCount:
    if recorded is not None:
        return TrialCount(recorded.trials_per_case, TRIALS_RESUMED_REASON)
    if args.trials is not None:
        return TrialCount(args.trials, TRIALS_FLAG_REASON)
    return TrialCount(planning.DEFAULT_TRIALS, TRIALS_DEFAULT_REASON)


if __name__ == "__main__":
    sys.exit(main())
