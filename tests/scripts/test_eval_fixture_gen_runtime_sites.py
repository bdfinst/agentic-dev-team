"""What the runtime finders accept as a site, and what they refuse or block.

Each case hands a finder one small source and reads the sites it returns, so a
site that would plant a doubtful defect is seen blocked (or absent) here before
it reaches a corpus.
"""

from __future__ import annotations

import dataclasses
import sys

import ab_harness_path  # noqa: F401  (puts scripts/ on sys.path first)
import pytest
from eval_fixture_gen_lib.core import MutationError

from _repo_root import REPO_ROOT

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from eval_fixture_gen_lib.mutations_code import runtime


def sites(kind: str, source: str) -> list[runtime.Rewrite]:
    return runtime.KINDS[kind].finder(source)


def unblocked(kind: str, source: str) -> list[runtime.Rewrite]:
    return [site for site in sites(kind, source) if not site.blocked]


NESTED_LOCKS = """\
def move(a, b):
    with first_lock:
        with second_lock:
            a.total -= 1
            b.total += 1
{after}

def back(a, b):
    with first_lock:
        with second_lock:
            a.total += 1
            b.total -= 1
"""


def test_a_nested_lock_pair_is_a_pair_only_when_the_inner_with_is_the_whole_outer_body():
    only = NESTED_LOCKS.format(after="")
    crowded = NESTED_LOCKS.format(after="        a.moved += 1")

    assert len(unblocked(runtime.SWAP_LOCK_ORDER, only)) == 2
    assert sites(runtime.SWAP_LOCK_ORDER, crowded)[0].line != 2
    assert len(sites(runtime.SWAP_LOCK_ORDER, crowded)) == 1


LOCK_NAMES = """\
class Tally:
    def add(self, n):
        with {held}:
            self.total += n
            self.count += 1

    def read(self):
        with {held}:
            return self.total, self.count
"""


@pytest.mark.parametrize(
    "held", ["self._lock", "self.state_lock", "self._RLock", "self.mutex"]
)
def test_a_name_that_starts_a_word_with_lock_or_mutex_is_a_lock(held):
    assert unblocked(runtime.DROP_LOCK, LOCK_NAMES.format(held=held))


@pytest.mark.parametrize("held", ["self.block", "self._clock", "self.unblock_reader"])
def test_a_name_that_only_contains_lock_inside_a_word_is_not_a_lock(held):
    assert sites(runtime.DROP_LOCK, LOCK_NAMES.format(held=held)) == []


GUARD = """\
class Handler:
    def handle(self, event):
        if event.id in self.seen:
            return
{after}
"""


def test_a_duplicate_check_with_nothing_after_it_that_changes_state_is_blocked():
    pure = GUARD.format(after="        return len(event.items) + 1")
    effect = GUARD.format(
        after="        self.seen.add(event.id)\n        self.apply(event)"
    )

    assert [s.blocked for s in sites(runtime.DROP_IDEMPOTENCY_GUARD, effect)] == [None]
    (blocked,) = sites(runtime.DROP_IDEMPOTENCY_GUARD, pure)
    assert "changes state" in blocked.blocked


def test_a_guard_on_an_unknown_key_is_blocked_while_a_repeat_check_stays_a_site():
    source = (
        "class Pool:\n"
        "    def submit(self, key):\n"
        "        if key in self._seen:\n"
        "            return False\n"
        "        self._seen.add(key)\n"
        "        return True\n"
        "\n"
        "    def cancel(self, key):\n"
        "        if key not in self._seen or key in self._running:\n"
        "            return False\n"
        "        self._cancelled.add(key)\n"
        "        return True\n"
    )

    by_name = {
        site.anchors[0]: site for site in sites(runtime.DROP_IDEMPOTENCY_GUARD, source)
    }

    assert by_name["submit"].blocked is None
    assert "not a repeat call" in by_name["cancel"].blocked


@pytest.mark.parametrize(
    ("literal", "is_blocked"),
    [
        ('f"{name} is here"', False),
        ('f"{name} is " "here"', True),
        ('f"{name}" f" is {state}"', True),
        ("f\"{name} is {'x'}\"", False),
    ],
)
def test_an_f_string_joined_to_another_literal_is_blocked(literal, is_blocked):
    source = f"def show(name, state):\n    return {literal}\n"

    (site,) = sites(runtime.FSTRING_TO_LITERAL, source)

    assert bool(site.blocked) is is_blocked


ASSIGNED = """\
def tally(flag, rows):
{first}
    count = 5
    return count + len(rows)
"""


@pytest.mark.parametrize(
    ("first", "is_blocked"),
    [
        ("    count = 0", False),
        ("    if flag:\n        count = 0", True),
        ("    for row in rows:\n        count = row", True),
    ],
)
def test_an_earlier_store_frees_a_dropped_assignment_only_when_it_always_runs(
    first, is_blocked
):
    source = ASSIGNED.format(first=first)

    (site,) = [
        s
        for s in sites(runtime.DROP_ASSIGNMENT, source)
        if s.line == 3 + first.count("\n")
    ]

    assert bool(site.blocked) is is_blocked


def test_a_loop_variable_counts_as_bound_inside_its_loop():
    source = (
        "def tally(rows):\n"
        "    for row in rows:\n"
        "        row = row + 1\n"
        "        print(row)\n"
    )

    (site,) = sites(runtime.DROP_ASSIGNMENT, source)

    assert site.blocked is None


def test_an_inverted_comparison_reports_the_line_of_its_operator():
    source = "def same(a, b):\n    if (a\n            == b):\n        return 1\n"

    (site,) = sites(runtime.INVERT_COMPARISON, source)

    assert (site.line, source.splitlines()[site.line - 1].strip()) == (3, "== b):")


def test_a_rewrite_edit_refuses_a_tree_whose_site_moved_since_the_target_was_built():
    seed = "def same(a, b):\n    if a == b:\n        return 1\n    return 2\n"
    (target,) = runtime.rewrite_targets(
        "m.py", seed, runtime.KINDS[runtime.INVERT_COMPARISON]
    )
    moved = {"m.py": "\n" + seed}
    unchanged = {"m.py": seed}

    with pytest.raises(MutationError, match="moved"):
        target.edits[0].apply(moved)
    target.edits[0].apply(unchanged)

    assert "a != b" in unchanged["m.py"]


JOIN_THEN_GET = """\
def run(items):
    results = make_queue()
    threads = [make_thread(item, results) for item in items]
    for thread in threads:
        thread.join()
    {after}
"""


def test_a_wait_before_a_get_guarded_by_an_emptiness_check_is_a_site():
    source = JOIN_THEN_GET.format(
        after="if not results.empty():\n        raise results.get()"
    )

    (site,) = sites(runtime.DROP_JOIN, source)

    assert site.blocked is None


def test_a_wait_before_a_get_per_worker_is_blocked_as_redundant():
    source = JOIN_THEN_GET.format(after="return [results.get() for _ in items]")

    (site,) = sites(runtime.DROP_JOIN, source)

    assert "blocks on a queue" in site.blocked


def test_the_sample_gauges_wait_in_the_metrics_seed_is_a_site():
    seed = REPO_ROOT / "evals" / "fixtures" / "lv-cc-metrics" / "metrics.py"

    targets = [
        t
        for t in runtime.rewrite_targets(
            "metrics.py",
            seed.read_text(encoding="utf-8"),
            runtime.KINDS[runtime.DROP_JOIN],
        )
        if "`sample_gauges`" in t.summary
    ]

    assert [t.blocked for t in targets] == [None]


@dataclasses.dataclass(frozen=True)
class _TaggedRewrite(runtime.Rewrite):
    tag: str = ""


def test_blocking_a_site_sets_the_reason_and_keeps_every_other_field():
    site = _TaggedRewrite(3, 10, 20, "new", "a summary", ("name",), None, tag="kept")

    blocked = runtime._blocked(site, "because")

    assert blocked.blocked == "because"
    assert dataclasses.replace(blocked, blocked=None) == site
