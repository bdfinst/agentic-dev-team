#!/usr/bin/env python3
"""Write the measured cost per trial of each lens-validation arm, which prices the next estimates.

--runs is a directory of artifacts or a manifest file listing one artifact path
per line, as for lens_roster_decide.py. Commit the file this writes. Writing it
again changes the price of every later estimate, so finish the runs of an approved
estimate first: a changed price needs a new approval.

Exit codes:
  0  the file was written
  2  an artifact is missing, unreadable, incomplete or listed twice, or an arm ran
     on two models or cost nothing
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

from lens_validation import trial_costs
from lens_validation.lens_run import artifact_paths
from model_effort.errors import UsageError
from model_effort.paths import relative_to_repo


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="lens_trial_costs.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--runs", type=Path, required=True, metavar="DIR_OR_MANIFEST")
    parser.add_argument(
        "--out",
        type=Path,
        default=trial_costs.TRIAL_COSTS_PATH,
        help=f"file to write (default: {relative_to_repo(trial_costs.TRIAL_COSTS_PATH)})",
    )
    args = parser.parse_args(argv)
    try:
        paths = [path.resolve() for path in artifact_paths(args.runs)]
        costs = trial_costs.measure(paths)
    except UsageError as error:
        print(error, file=sys.stderr)
        return 2
    args.out.write_text(trial_costs.render_trial_costs(costs, paths), encoding="utf-8")
    print(f"wrote {relative_to_repo(args.out)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
