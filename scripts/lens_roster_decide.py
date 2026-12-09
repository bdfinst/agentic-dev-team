#!/usr/bin/env python3
"""Decide each lens's place in the roster from its lens-validation run artifacts.

--runs is a directory of artifacts or a manifest file listing one artifact path
per line (relative to the manifest). Each artifact is one lens-validation run; the
runs of one lens are read together, and a case that several runs cover is read
from the last. --field-evidence names JSON-lines files, one review per line as
`{"review_id": ..., "categories": [...]}`, where `categories` are lens (agent)
names: the lenses that reported a finding in that review. The files are pooled
into the share of reviews that list each lens's name; without it a lens's
field-evidence share is "no data".

The report goes to stdout, as markdown or, with --format json, JSON: each lens's
decision and metrics, the cases too few trials could grade, and a summary.

Exit codes:
  0  every lens is decided and no case is ungradeable
  1  a lens is ambiguous or a case is ungradeable
  2  bad input: an artifact is missing, not valid JSON, not a lens-validation
     artifact or incomplete, the runs of one lens ran different numbers of
     trials per case, or a field-evidence file cannot be read
Messages go to stderr.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

# The only sys.path bootstrap: it makes the harness packages importable.
_PACKAGE_PARENT = Path(__file__).resolve().parent / "lib"
if str(_PACKAGE_PARENT) not in sys.path:
    sys.path.insert(0, str(_PACKAGE_PARENT))

from lens_validation import decision_report
from lens_validation.field_evidence import load_field_evidence
from lens_validation.lens_run import artifact_paths, load_lens_run
from lens_validation.metrics import MixedTrialsError
from lens_validation.verdicts import decide_verdicts, is_final
from model_effort.errors import UsageError

EXIT_DECIDED = 0
EXIT_UNDECIDED = 1
EXIT_BAD_INPUT = 2

FORMATS = {
    "md": decision_report.render_markdown,
    "json": decision_report.render_json,
}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lens_roster_decide.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--runs",
        type=Path,
        required=True,
        metavar="DIR_OR_MANIFEST",
        help="a directory of run artifacts, or a manifest listing one artifact path per line",
    )
    parser.add_argument(
        "--field-evidence",
        type=Path,
        action="append",
        default=[],
        metavar="JSONL",
        help=(
            "a JSON-lines file of recorded reviews, each with the lens (agent) names "
            "that reported a finding in it as `categories`; repeat to pool several"
        ),
    )
    parser.add_argument("--format", choices=sorted(FORMATS), default="md")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        runs = [load_lens_run(path) for path in artifact_paths(args.runs)]
        evidence = load_field_evidence(args.field_evidence)
    except UsageError as error:
        print(error, file=sys.stderr)
        return EXIT_BAD_INPUT
    try:
        report = decide_verdicts(runs, evidence)
    except MixedTrialsError as error:
        print(error, file=sys.stderr)
        return EXIT_BAD_INPUT
    print(FORMATS[args.format](report))
    return EXIT_DECIDED if is_final(report) else EXIT_UNDECIDED


if __name__ == "__main__":
    sys.exit(main())
