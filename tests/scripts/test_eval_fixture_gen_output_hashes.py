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

import pytest

from _repo_root import REPO_ROOT

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from eval_fixture_gen_lib import core

DATA = Path(__file__).parent / "data" / "eval_fixture_gen_output_hashes.json"
FIXTURES = REPO_ROOT / "evals" / "fixtures"
EXPECTED = REPO_ROOT / "evals" / "expected"
DIGEST_LENGTH = 16
MAX_REPORTED = 20
# Seed -> the step that changes its output on purpose. A seed outside this map must
# not move, and a seed in it must. The stored hashes stay the baseline from before the
# output-changing steps, so the map grows by one step's seeds after another.
EXPECTED_CHANGED: dict[str, str] = {
    "lv-a11y-article-blog": "9.1",
    "lv-fp-feed-filters": "9.2",
    "lv-fp-form-rules": "9.2",
    "lv-fp-inventory-stock": "9.2",
    "lv-fp-invoice-totals": "9.2",
    "lv-fp-playlist-queue": "9.2",
    "lv-fp-route-planner": "9.2",
    "lv-fp-settings-merge": "9.2",
    "lv-fp-shift-roster": "9.2",
    "lv-react-auth-provider": "9.2",
    "lv-react-chat-room": "9.2",
    "lv-react-checkout-wizard": "9.2",
    "lv-react-live-metrics": "9.2",
    "lv-react-map-markers": "9.2",
    "lv-react-notifications": "9.2",
    "lv-react-search-results": "9.2",
    "lv-react-video-player": "9.2",
    "lv-cc-metrics": "9.3",
    "lv-cc-jobqueue": "9.4",
}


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


def gate_problems(
    stored: dict[str, dict[str, str]],
    current: dict[str, dict[str, str]],
    expected_changed: dict[str, str],
) -> list[str]:
    """Every moved key whose seed is not allowed to move, and every allowed seed that did not."""
    moved = moved_keys(stored, current)
    moved_seeds = {line.split("/", 1)[0] for line in moved}
    problems = [line for line in moved if line.split("/", 1)[0] not in expected_changed]
    problems += [
        f"{seed}: listed in EXPECTED_CHANGED for step {step} but no hash changed"
        for seed, step in sorted(expected_changed.items())
        if seed not in moved_seeds
    ]
    return problems


def problem_report(problems: list[str]) -> str:
    """The first `MAX_REPORTED` problems and the total, with where the hashes live and how to renew them."""
    shown = "\n".join(problems[:MAX_REPORTED])
    return (
        f"{len(problems)} problems (first {min(len(problems), MAX_REPORTED)} shown):\n"
        f"{shown}\n"
        f"If the change is intended, regenerate {DATA.relative_to(REPO_ROOT)} with "
        "`python3 tests/scripts/test_eval_fixture_gen_output_hashes.py --write`."
    )


def test_generated_output_and_every_whole_target_match_the_stored_hashes():
    problems = gate_problems(stored_hashes(), current_hashes(), EXPECTED_CHANGED)
    assert not problems, problem_report(problems)


def test_the_report_caps_the_listed_problems_and_states_the_total_and_the_fix():
    report = problem_report([f"lv_a/kind/{n}: output changed" for n in range(50)])

    assert "50 problems" in report
    assert "lv_a/kind/19: output changed" in report
    assert "lv_a/kind/20: output changed" not in report
    assert "tests/scripts/data/eval_fixture_gen_output_hashes.json" in report
    assert "test_eval_fixture_gen_output_hashes.py --write" in report


def hashes(**per_key: str) -> dict[str, dict[str, str]]:
    """Stored-style hashes where each keyword is a key's `output` digest."""
    return {
        key.replace("__", "/"): {"output": value, "target": "t"}
        for key, value in per_key.items()
    }


def test_a_moved_target_is_named_by_seed_mutation_and_index():
    stored = hashes(lv_a__kind__1="x", lv_a__kind__2="y")
    current = hashes(lv_a__kind__1="x", lv_a__kind__2="moved")
    assert gate_problems(stored, current, {}) == ["lv_a/kind/2: output changed"]


def test_a_changed_hash_outside_the_allowlist_fails_and_names_its_seed():
    stored = hashes(lv_a__kind__1="x", lv_b__kind__1="y")
    current = hashes(lv_a__kind__1="moved", lv_b__kind__1="moved")
    problems = gate_problems(stored, current, {"lv_a": "9.1"})
    assert len(problems) == 1
    assert "lv_b" in problems[0]
    assert "lv_a" not in problems[0]


def test_a_listed_seed_whose_hash_did_not_change_fails_and_names_it():
    stored = hashes(lv_a__kind__1="x")
    problems = gate_problems(stored, dict(stored), {"lv_a": "9.1"})
    assert len(problems) == 1
    assert "lv_a" in problems[0]


def test_a_listed_seed_that_changed_passes():
    stored = hashes(lv_a__kind__1="x")
    current = hashes(lv_a__kind__1="moved")
    assert gate_problems(stored, current, {"lv_a": "9.1"}) == []


def changed_label_field(target: core.Target, label_field: str) -> core.Target:
    """`target` with one label field changed in memory: its names, places or text fields."""
    if label_field == "text_fields":
        fields = [*target.match["textFields"], "perturbed"]
        return dataclasses.replace(target, match={**target.match, "textFields": fields})
    near = target.near
    changed = (
        dataclasses.replace(near, names=(*near.names, "perturbed"))
        if label_field == "names"
        else dataclasses.replace(near, places=(*near.places, ("perturbed.py", 1)))
    )
    return dataclasses.replace(target, near=changed)


@pytest.mark.parametrize("label_field", ["names", "places", "text_fields"])
def test_changing_a_label_field_changes_the_target_hash(label_field):
    target = next(
        target
        for _, target in registered_targets()
        if target.near
        and target.near.names
        and target.near.places
        and "textFields" in target.match
    )
    assert digest(changed_label_field(target, label_field)) != digest(target)


if __name__ == "__main__":
    if sys.argv[1:] != ["--write"]:
        sys.exit("usage: test_eval_fixture_gen_output_hashes.py --write")
    DATA.parent.mkdir(exist_ok=True)
    DATA.write_text(
        json.dumps(current_hashes(), sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
