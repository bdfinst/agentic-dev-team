#!/usr/bin/env python3
"""Decide each lens's place in the roster from its lens-validation run artifacts.

--runs is a directory of artifacts or a manifest file listing one artifact path
per line (relative to the manifest). Each artifact is one lens-validation run; the
runs of one lens are read together, and a case that several runs cover is read
from the last. --field-evidence names JSON-lines files, one review per line as
`{"review_id": ..., "categories": [...]}`, pooled into the share of reviews that
list each lens's name; without it a lens's field-evidence share is "no data".

The report goes to stdout, as markdown or, with --format json, JSON: each lens's
decision and metrics, the cases too few trials could grade, and a summary.

Exit codes:
  0  every lens is decided and no case is ungradeable
  1  a lens is ambiguous or a case is ungradeable
  2  bad input: an artifact is missing, not valid JSON, not a lens-validation
     artifact or incomplete, or a field-evidence file cannot be read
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
from lens_validation.decide import FieldEvidence, parse_field_evidence
from lens_validation.lens_artifact import artifact_paths, load_lens_run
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
        help="a JSON-lines file of recorded reviews and their categories; repeat to pool several",
    )
    parser.add_argument("--format", choices=sorted(FORMATS), default="md")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        runs = [load_lens_run(path) for path in artifact_paths(args.runs)]
        evidence = _field_evidence(args.field_evidence)
    except UsageError as error:
        print(error, file=sys.stderr)
        return EXIT_BAD_INPUT
    report = decision_report.verdicts(runs, evidence)
    print(FORMATS[args.format](report))
    return EXIT_DECIDED if decision_report.all_decided(report) else EXIT_UNDECIDED


def _field_evidence(paths: Sequence[Path]) -> FieldEvidence | None:
    evidence = None
    for path in paths:
        try:
            read = parse_field_evidence(path.read_text(encoding="utf-8").splitlines())
        except (OSError, UnicodeDecodeError) as error:
            raise UsageError(f"cannot read field evidence {path}: {error}") from error
        except ValueError as error:
            raise UsageError(f"field evidence {path}: {error}") from error
        evidence = read if evidence is None else evidence + read
    return evidence


if __name__ == "__main__":
    sys.exit(main())
