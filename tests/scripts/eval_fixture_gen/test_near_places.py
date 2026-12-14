"""The places a label's `near` gets from the lines an edit changed.

A reviewer reads the mutant, so a place is a line of the mutant. These tests feed
`changed_places` a seed and a mutant and read the places back.
"""

from __future__ import annotations

import pytest
from eval_fixture_gen_lib.core import NEAR_WINDOW, changed_places


def numbered(count: int, *, skip: tuple[int, ...] = ()) -> str:
    return "".join(f"line {n}\n" for n in range(1, count + 1) if n not in skip)


def lines(places: list[dict]) -> list[int]:
    return [place["line"] for place in places]


def test_one_replaced_line_is_one_place_in_its_file():
    seed = {"a.py": numbered(5), "b.py": "same\n"}
    mutant = {"a.py": numbered(5).replace("line 3", "changed"), "b.py": "same\n"}

    assert changed_places(seed, mutant) == [{"file": "a.py", "line": 3}]


def test_a_deleted_line_is_the_line_above_and_the_line_below_it():
    seed = {"a.py": numbered(6)}
    mutant = {"a.py": numbered(6, skip=(4,))}

    assert lines(changed_places(seed, mutant)) == [3, 4]


def test_a_deletion_at_the_top_or_bottom_has_only_the_line_that_exists():
    assert lines(
        changed_places({"a.py": numbered(3)}, {"a.py": numbered(3, skip=(1,))})
    ) == [1]
    assert lines(
        changed_places({"a.py": numbered(3)}, {"a.py": numbered(3, skip=(3,))})
    ) == [2]


@pytest.mark.parametrize("length", [1, 3, 5, 6, 12, 40])
def test_every_changed_line_of_a_run_is_within_the_window_of_a_place(length: int):
    seed = {"a.py": numbered(60)}
    rewritten = "".join(f"new {n}\n" for n in range(length))
    first = 10
    mutant_lines = numbered(60).splitlines(keepends=True)
    mutant_lines[first - 1 : first - 1 + length] = [rewritten] if length else []
    mutant = {"a.py": "".join(mutant_lines)}

    places = lines(changed_places(seed, mutant))

    for changed in range(first, first + length):
        assert min(abs(changed - place) for place in places) <= NEAR_WINDOW
    assert len(places) <= -(-length // (2 * NEAR_WINDOW + 1)) + 1


def test_a_seed_line_an_edit_pushed_down_is_moved_with_it():
    seed = {"a.py": numbered(8)}
    mutant = {"a.py": "added 1\nadded 2\n" + numbered(8)}

    places = changed_places(seed, mutant, extra=(("a.py", 5),))

    assert {"file": "a.py", "line": 7} in places


def test_a_seed_line_in_an_untouched_file_keeps_its_number():
    seed = {"a.py": numbered(8), "spec.md": numbered(20)}
    mutant = {"a.py": numbered(8, skip=(2,)), "spec.md": numbered(20)}

    places = changed_places(seed, mutant, extra=(("spec.md", 12),))

    assert places[-1] == {"file": "spec.md", "line": 12}


def test_a_place_that_two_sources_give_is_listed_once():
    seed = {"a.py": numbered(8)}
    mutant = {"a.py": numbered(8).replace("line 3", "changed")}

    assert changed_places(seed, mutant, extra=(("a.py", 3),)) == [
        {"file": "a.py", "line": 3}
    ]


def test_an_extra_place_with_its_own_window_keeps_it_in_the_label():
    seed = {"a.py": numbered(8), "spec.md": numbered(20)}
    mutant = {"a.py": numbered(8, skip=(2,)), "spec.md": numbered(20)}

    places = changed_places(seed, mutant, extra=(("spec.md", 12, 0),))

    assert places[-1] == {"file": "spec.md", "line": 12, "within": 0}
    assert all("within" not in place for place in places[:-1])


def test_a_zero_window_puts_a_place_on_every_changed_line():
    seed = {"a.py": numbered(20)}
    changed = numbered(20)
    for number in (5, 6, 7):
        changed = changed.replace(f"line {number}\n", f"new {number}\n")

    assert lines(changed_places(seed, {"a.py": changed}, window=0)) == [5, 6, 7]
