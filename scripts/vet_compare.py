#!/usr/bin/env python3
"""Compare vet with the lens roster from `--with-vet` lens-validation runs (#2664).

--runs is a directory of artifacts or a manifest file listing one artifact path
per line, as for lens_roster_decide.py. Every run must have a vet arm, or with
--vet-group-budget a vet-split arm (#2715), which is then compared instead.
--trial-costs prices a roster lens these runs did not run.

The report goes to stdout as markdown, or JSON with --format json: per lens,
the lens's and vet's catches and false positives; pooled catch rates; mean cost
per review for each architecture; and the AC 10 verdict.

Exit codes:
  0  vet meets AC 10: catch rate at least the roster's, and lower cost per review
  1  vet does not meet AC 10, or a comparison input is missing (no priced review)
  2  bad input: an artifact is missing, unreadable or incomplete, or a run has
     no vet arm
Messages go to stderr.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from collections.abc import Sequence
from pathlib import Path

# The only sys.path bootstrap: it makes the harness packages importable.
_PACKAGE_PARENT = Path(__file__).resolve().parent / "lib"
if str(_PACKAGE_PARENT) not in sys.path:
    sys.path.insert(0, str(_PACKAGE_PARENT))

from lens_validation import trial_costs, vet_compare
from lens_validation.lens_run import artifact_paths, load_lens_run
from lens_validation.vet_arm import VET_LABEL, VET_SPLIT_LABEL
from model_effort.errors import UsageError


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def _usd(value: float | None) -> str:
    return "n/a" if value is None else f"${value:.4f}"


def render_markdown(result: vet_compare.Comparison) -> str:
    lines = [
        (
            "| Lens | Finding cases | Lens catches | vet catches | Clean cases | "
            "Lens false positives | vet false positives | vet not dispatched | Ungradeable |"
        ),
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for lc in result.lenses:
        lines.append(
            f"| {lc.lens} | {lc.finding_cases} | {lc.lens_catches} | {lc.vet_catches} | "
            f"{lc.clean_cases} | {lc.lens_false_positives} | {lc.vet_false_positives} | "
            f"{lc.vet_undispatched} | {lc.ungradeable} |"
        )
    lines += [
        "",
        (
            f"Catch rate: roster {_pct(result.roster_catch_rate)}, "
            f"vet {_pct(result.vet_catch_rate)}."
        ),
        (
            f"Mean cost per review ({result.priced_reviews} reviews priced): roster "
            f"{_usd(result.roster_cost_per_review)}, vet {_usd(result.vet_cost_per_review)}."
        ),
    ]
    if result.unpriced:
        lines.append(
            f"Unpriced, so reviews needing them are left out: {', '.join(result.unpriced)}."
        )
    verdict = "adopt vet" if result.adopt_vet else "keep the roster"
    lines.append(f"AC 10 verdict: {verdict}.")
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=Path, required=True)
    parser.add_argument(
        "--trial-costs", type=Path, default=trial_costs.TRIAL_COSTS_PATH
    )
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    parser.add_argument(
        "--vet-group-budget",
        type=int,
        metavar="TOKENS",
        help="compare the vet-split arm (#2715) run with this budget, not the vet arm",
    )
    args = parser.parse_args(argv)
    label = VET_LABEL if args.vet_group_budget is None else VET_SPLIT_LABEL
    try:
        runs = [load_lens_run(path) for path in artifact_paths(args.runs)]
        missing = sorted(
            r.run_id for r in runs if all(t.arm != label for t in r.trials)
        )
        if missing:
            raise UsageError(f"runs without a {label} arm: {', '.join(missing)}")
        costs = trial_costs.read_trial_costs(args.trial_costs)
        roster_lenses, vet_partitions, partition_of = vet_compare.selectors(
            args.vet_group_budget
        )
        result = vet_compare.compare(
            runs,
            roster_lenses,
            vet_partitions,
            partition_of,
            fallback_cost={k: v.per_trial_usd for k, v in costs.arms.items()},
            vet_label=label,
        )
    except UsageError as error:
        print(f"vet_compare: {error}", file=sys.stderr)
        return 2
    if args.format == "json":
        document = {**dataclasses.asdict(result), "adopt_vet": result.adopt_vet}
        print(json.dumps(document, indent=2))
    else:
        print(render_markdown(result), end="")
    return 0 if result.adopt_vet else 1


if __name__ == "__main__":
    raise SystemExit(main())
