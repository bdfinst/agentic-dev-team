#!/usr/bin/env python3
"""Derive a labelled eval fixture from a clean seed fixture by a structural mutation.

    eval_fixture_gen.py --seed srv-clean-pagination --mutation remove-test --index 3

writes `evals/fixtures/<seed>-remove-test-3/` and `evals/expected/<seed>-remove-test-3.json`
whose `_calibration` records the generator, mutation and seed. The output is
deterministic: the same seed and mutation give identical bytes.

Exit codes: 0 written, 1 the request cannot apply (a mutation that does not fit the
seed, a missing or misplaced `--index`, an unknown seed; nothing is written), 2 an
argparse usage error.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from eval_fixture_gen_lib import MutationError, generate, write_generated
from eval_fixture_gen_lib.core import MUTATIONS

REPO_ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--seed", required=True, help="stem of the clean seed fixture")
    parser.add_argument("--mutation", required=True, choices=sorted(MUTATIONS))
    parser.add_argument("--index", type=int, help="which criterion or branch (1-based)")
    parser.add_argument(
        "--fixtures-dir", type=Path, default=REPO_ROOT / "evals" / "fixtures"
    )
    parser.add_argument(
        "--expected-dir", type=Path, default=REPO_ROOT / "evals" / "expected"
    )
    args = parser.parse_args(argv)
    try:
        generated = generate(
            args.seed, args.mutation, args.index, args.fixtures_dir, args.expected_dir
        )
        write_generated(generated, args.fixtures_dir, args.expected_dir)
    except MutationError as error:
        print(f"eval_fixture_gen: {error}", file=sys.stderr)
        return 1
    print(generated.stem)
    return 0


if __name__ == "__main__":
    sys.exit(main())
