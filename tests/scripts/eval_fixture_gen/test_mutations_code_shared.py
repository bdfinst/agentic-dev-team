"""The plumbing every code-defect family shares: finding ids, targets and edits.

Each test builds the smallest input that shows one rule, so a failure names the
rule that broke and not a seed that happened to exercise it.
"""

from __future__ import annotations

from eval_fixture_gen_lib.mutations_code._edit import finding_ids


def test_one_path_serves_every_line_and_a_shared_line_gains_its_place():
    assert finding_ids("kind", "pkg/x.py", [1, 2, 2]) == [
        "kind-x-line-1",
        "kind-x-line-2-1",
        "kind-x-line-2-2",
    ]


def test_two_files_that_share_a_stem_and_a_line_get_distinct_ids():
    ids = finding_ids("kind", ["a/x.py", "b/x.py", "a/y.py"], [3, 3, 3])

    assert ids == ["kind-x-line-3-1", "kind-x-line-3-2", "kind-y-line-3"]
