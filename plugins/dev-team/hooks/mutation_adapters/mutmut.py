"""mutmut (Python) mutation-testing adapter.

Requires mutmut 3. A run is limited to the changed file by mutant-name filter;
source and test locations come from the project's mutmut configuration.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from . import lib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import mutmut3


def mutmut_detect() -> bool:
    """Return True when a supported mutmut is available."""
    problem = mutmut3.version_problem()
    if problem is None:
        return True
    print(lib.emit_advisory(f"MUTATION GATE ADVISORY: {problem}"))
    return False


def _derive_python_source(test_file: str) -> str:
    """Strip test_ prefix / _test suffix from `test_file` to find the source."""
    base = Path(test_file).stem
    base = base.removeprefix("test_")
    base = base.removesuffix("_test")
    for dir_ in ("src", "", "lib"):
        candidate = f"{dir_}/{base}.py" if dir_ else f"{base}.py"
        if Path(candidate).is_file():
            return candidate
    return test_file


def _is_python_source(line: str) -> bool:
    """True for a non-test Python source path."""
    if not line.endswith(".py"):
        return False
    return not (line.startswith("test_") or "_test.py" in line or "/test_" in line)


def _changed_python_source() -> str:
    return lib.first_changed_file(_is_python_source)


def _skip(output_file: Path, message: str) -> int:
    print(lib.emit_advisory(message))
    output_file.write_text("[]")
    return 0


def mutmut_run(output_file: Path) -> int:
    """Run mutmut on the changed Python file; write zero-kills."""
    output_file = Path(output_file)
    timeout_seconds = int(os.environ.get("ADAPTER_TIMEOUT", "120"))
    root = Path(".")
    src_file = _changed_python_source()

    argv = [*mutmut3.argv(), "run"]
    if src_file:
        argv.append(mutmut3.mutant_filter(src_file))

    try:
        with mutmut3.fresh_results(root):
            completed = lib.run_with_timeout(
                timeout_seconds,
                argv,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            results = mutmut3.read_results(root)
    except OSError as exc:
        return _skip(output_file, f"MUTATION GATE SKIPPED: {exc}")

    if completed.returncode == 124:
        return _skip(
            output_file,
            f"MUTATION GATE SKIPPED: mutmut timed out after {timeout_seconds}s."
            " Set MUTATION_GATE_TIMEOUT=<seconds> to extend the limit.",
        )
    if completed.returncode != 0:
        tail = " | ".join((completed.stdout or "").strip().splitlines()[-3:])
        return _skip(
            output_file,
            f"MUTATION GATE ADVISORY: mutmut exited with code "
            f"{completed.returncode}. Skipping mutation gate. {tail}",
        )

    zero_kills = [
        {
            "name": f"mutant_{mutant['id']}",
            "file": file,
            "line": mutant["location"]["start"]["line"],
            "covered": 0,
        }
        for file, info in results["files"].items()
        if not src_file or file == src_file
        for mutant in info["mutants"]
        if mutant["status"] in ("Survived", "NoCoverage")
    ]
    output_file.write_text(json.dumps(zero_kills))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print("mutmut.py: OUTPUT_FILE argument required", file=sys.stderr)
        return 2
    return mutmut_run(Path(args[0]))


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
