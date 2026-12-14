"""Pin the generator's real output so a refactor of it cannot move a byte unnoticed.

Two digests per `seed/mutation/index` key: `output` hashes what `core.generate`
returns (the mutated tree and the entry text, or the `MutationError` for a blocked
target), and `target` hashes the whole `Target` (every field, so a label field
that never reaches the output is still covered). The walk is sorted, so import
order does not matter. Regenerate the data file with
`python3 tests/scripts/test_eval_fixture_gen_output_hashes.py --write`.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import sys
from pathlib import Path

from _repo_root import REPO_ROOT

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from eval_fixture_gen_lib import core

DATA = Path(__file__).parent / "data" / "eval_fixture_gen_output_hashes.json"
FIXTURES = REPO_ROOT / "evals" / "fixtures"
EXPECTED = REPO_ROOT / "evals" / "expected"
DIGEST_LENGTH = 16


def _canonical(value: object) -> object:
    """A JSON-ready form of `value` that keeps each dataclass's type name."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            "__type__": type(value).__name__,
            **{
                f.name: _canonical(getattr(value, f.name))
                for f in dataclasses.fields(value)
            },
        }
    if isinstance(value, dict):
        return {str(key): _canonical(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canonical(item) for item in value]
    if isinstance(value, type):
        return f"{value.__module__}.{value.__qualname__}"
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    # A repr with a memory address would hash differently every run.
    raise TypeError(f"cannot hash a {type(value).__name__} deterministically")


def digest(value: object) -> str:
    text = json.dumps(_canonical(value), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:DIGEST_LENGTH]


def registered_targets() -> list[tuple[str, core.Target]]:
    """Every `("seed/mutation/index", target)`, sorted by seed, mutation, index."""
    return [
        (f"{seed}/{mutation}/{index}", target)
        for seed, profile in sorted(core.SEEDS.items())
        for mutation in sorted(core.MUTATIONS)
        for index, target in enumerate(profile.targets.get(mutation, ()), start=1)
    ]


def generated_output(key: str) -> object:
    """What `core.generate` yields for `key`: the tree and entry, or the refusal."""
    seed, mutation, number = key.rsplit("/", 2)
    kind = core.MUTATIONS[mutation]
    try:
        result = core.generate(
            seed, mutation, int(number) if kind.indexed else None, FIXTURES, EXPECTED
        )
    except core.MutationError as error:
        return {"error": str(error)}
    return {
        "stem": result.stem,
        "tree": result.tree,
        "entry": core.entry_text(result.entry),
    }


def current_hashes() -> dict[str, dict[str, str]]:
    return {
        key: {"output": digest(generated_output(key)), "target": digest(target)}
        for key, target in registered_targets()
    }


def stored_hashes() -> dict[str, dict[str, str]]:
    return json.loads(DATA.read_text(encoding="utf-8"))


def moved_keys(
    stored: dict[str, dict[str, str]], current: dict[str, dict[str, str]]
) -> list[str]:
    """The keys whose digests differ, added or removed, with which digest moved."""
    moved = []
    for key in sorted(stored.keys() | current.keys()):
        if key not in current:
            moved.append(f"{key}: no longer registered")
        elif key not in stored:
            moved.append(f"{key}: not in the stored hashes")
        else:
            for part in ("output", "target"):
                if stored[key][part] != current[key][part]:
                    moved.append(f"{key}: {part} changed")
    return moved


def test_generated_output_and_every_whole_target_match_the_stored_hashes():
    moved = moved_keys(stored_hashes(), current_hashes())
    assert not moved, f"{len(moved)} seed/mutation/index moved:\n" + "\n".join(moved)


if __name__ == "__main__":
    if sys.argv[1:] != ["--write"]:
        sys.exit("usage: test_eval_fixture_gen_output_hashes.py --write")
    DATA.parent.mkdir(exist_ok=True)
    DATA.write_text(
        json.dumps(current_hashes(), sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
