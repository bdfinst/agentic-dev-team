#!/usr/bin/env python3
"""Run the two baseline arms and one lens over the lens's cases, and write one artifact.

The arms are B-generalist (a generic review prompt), B-correctness
(correctness-review) and the lens, all on the shared output contract and the same
read-only tools, so they differ only in prompt, model and effort. B-generalist and
B-correctness run on correctness-review's model and effort. Every case runs 3
trials per arm, each in a fresh copy of the case under an opaque name.

The baselines run every case: the lens's own cases (every evals/expected entry
with a block for the lens, finding and clean) and any case added with --cases.
The lens arm runs only its own. Every arm is graded by the case's finding
constraints, so a baseline that words a finding its own way still matches. For
correctness-review the lens is B-correctness: it runs once and the artifact
records it under both labels, marking the lens arm `same_as`.

A trial is gradeable when its output parses to the shared output contract. An
output with no finding is a miss; a timeout, a CLI error or an output that does
not parse is a harness error and says nothing about the lens.

Progress goes to stderr, one line per trial: `<arm> <case> n/N spent $x of $est`.
With --resume <artifact>, trials that matched or missed are not run again, each
harness error is run again with its earlier record kept (`superseded: true`), and
the artifact is finished in place. Ctrl-C and SIGTERM end the run, keeping the
completed trials in a valid artifact with status `incomplete`.

Exit codes:
  0  the run completed and the artifact was written
  1  the run was declined, or stopped early (spend limit, systemic failure, Ctrl-C
     or a termination signal, or an unexpected error; the artifact keeps the
     completed trials), or the artifact could not be written (its JSON is printed
     to stdout so paid results survive)
  2  usage error or pre-run refusal, including an unknown lens (the valid names
     are listed, the nearest match first)
Messages go to stderr.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from functools import partial
from pathlib import Path

# The only sys.path bootstrap: it makes the harness packages and the sibling driver importable.
_SCRIPTS_DIR = Path(__file__).resolve().parent
for _path in (_SCRIPTS_DIR / "lib", _SCRIPTS_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from lens_validation import lens_artifact, planning, report, resume
from model_effort import session
from model_effort.cli_args import add_run_args, positive_int
from model_effort.errors import UsageError
from model_effort.interrupts import RunGuard
from model_effort.run_types import TrialSettings
from model_effort.stop_rules import SpendLimit
from model_effort.trial_count import TrialCount
from model_effort_ab import Deps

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
    console = session.Console(deps.stdin, deps.stdin_is_tty, sys.stdout, sys.stderr)
    spend_limit = (
        SpendLimit(args.max_cost_usd) if args.max_cost_usd is not None else None
    )
    previous = _load_previous(args)
    with planning.plan_lens_run(
        args.lens,
        trials=_trial_count(args, previous),
        extra_cases=previous.cases if previous else args.cases,
        runs_dir=args.runs_dir,
        now=deps.clock(),
        rng=deps.rng,
        git_sha=deps.read_git_sha(),
        eval_paths=deps.eval_paths,
        pricing_table=deps.pricing_table,
        resume=(previous.run_id, previous.path) if previous else None,
    ) as run:
        if previous is not None:
            resume.refuse_changed_run(previous, run)
        return session.run_session(
            run.plan,
            TrialSettings(
                trials=run.trials,
                trial_timeout_seconds=args.trial_timeout_seconds,
                claude_bin=args.claude_bin,
            ),
            spend_limit,
            console,
            assume_yes=args.yes,
            pricing_table=deps.pricing_table,
            run_trial=deps.run_trial,
            guard=guard,
            completed=previous.completed if previous else (),
            render_progress=partial(
                report.render_progress,
                prior_spend_usd=previous.spent_usd if previous else 0.0,
            ),
            shape_artifact=partial(
                lens_artifact.shape_artifact,
                run=run,
                previous=previous.data if previous else None,
            ),
        )


def _load_previous(args: argparse.Namespace) -> resume.Previous | None:
    if args.resume is None:
        return None
    if args.trials is not None or args.cases:
        raise UsageError(
            "--resume takes the trials and cases from the artifact: drop --trials "
            "and --cases"
        )
    return resume.load_previous(args.resume, args.lens)


def _trial_count(
    args: argparse.Namespace, previous: resume.Previous | None
) -> TrialCount:
    if previous is not None:
        return TrialCount(previous.trials_per_case, TRIALS_RESUMED_REASON)
    if args.trials is not None:
        return TrialCount(args.trials, TRIALS_FLAG_REASON)
    return TrialCount(planning.DEFAULT_TRIALS, TRIALS_DEFAULT_REASON)


if __name__ == "__main__":
    sys.exit(main())
