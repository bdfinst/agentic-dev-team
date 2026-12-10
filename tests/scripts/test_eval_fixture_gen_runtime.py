"""The runtime-lens code mutations plant one labelled defect in a clean Python seed.

Each test builds its own clean seed under `tmp_path` and registers a profile for
it for the test's duration, so the real corpus and the real seed registry stay
untouched. A mutant is checked by its exact text, and its entry by grading a
report of the defect and a report of nothing through the same `finding_ids`
grader the lens harness uses.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import pytest
from _cli_refusal import refuse_through_cli
from eval_graders.finding_ids import grade_finding_ids
from lens_validation.case_grading import grading_spec

from _repo_root import REPO_ROOT

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from eval_fixture_gen_lib.core import SEEDS, MutationError, generate, write_generated
from eval_fixture_gen_lib.mutations_code import runtime

SEED = "test-runtime-seed"
SEED_FILE = "module.py"


def seed_entry(lens: str) -> dict:
    return {
        "fixture": SEED,
        "applicableAgents": [lens],
        "agents": {
            lens: {
                "grader": "finding_ids",
                "requiredFields": ["issues"],
                "findingFields": ["issues"],
                "clean": True,
                "expectedFindingIds": [],
                "maxFindings": 0,
            }
        },
    }


def build_corpus(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    lens: str,
    source: str,
    renames: tuple[tuple[str, str], ...] = (),
) -> Path:
    """Write `source` as the seed under `root` and register its profile for `lens`."""
    fixtures, expected = root / "fixtures", root / "expected"
    (fixtures / SEED).mkdir(parents=True)
    expected.mkdir()
    (fixtures / SEED / SEED_FILE).write_text(source, encoding="utf-8", newline="\n")
    (expected / f"{SEED}.json").write_text(json.dumps(seed_entry(lens)))
    monkeypatch.setitem(
        SEEDS, SEED, runtime.code_profile(SEED, lens, SEED_FILE, source, renames)
    )
    return root


def mutate(corpus: Path, kind: str, index: int):
    generated = generate(SEED, kind, index, corpus / "fixtures", corpus / "expected")
    return generated, generated.tree[SEED_FILE]


def replace_line(source: str, old: str, new: str) -> str:
    assert source.count(old) == 1
    return source.replace(old, new)


def report(lens_entry: dict, *findings: dict) -> list[str]:
    """The failures the grader finds in a report that holds `findings`."""
    spec = grading_spec(lens_entry["applicableAgents"][0], lens_entry).spec
    return grade_finding_ids(spec, {"issues": list(findings)})


def finding(severity: str, message: str, line: int = 1) -> dict:
    return {"severity": severity, "file": SEED_FILE, "line": line, "message": message}


CORRECTNESS_SEED = '''\
"""Billing helpers."""

GRACE_DAYS = 5


def late_fee(days_overdue, balance):
    """No fee within the 5-day grace period; 2% of the balance after, at most 50.00."""
    if balance < 0:
        raise ValueError("balance must not be negative")
    if days_overdue <= GRACE_DAYS:
        return 0.0
    fee = balance * 0.02
    if fee > 50.0:
        fee = 50.0
    return fee


def total_due(items):
    """Sum of price * quantity over (price, quantity) pairs."""
    total = 0.0
    for price, quantity in items:
        line = price * quantity
        total += line
    return total


def describe(days_overdue, name):
    status = "overdue" if days_overdue > 0 else "current"
    if status == "overdue":
        return f"{name} is {status}"
    return "current"


def pair():
    a = 1
    b = 2
    return a + b
'''


@pytest.fixture
def correctness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    return build_corpus(tmp_path, monkeypatch, runtime.CORRECTNESS, CORRECTNESS_SEED)


@pytest.mark.parametrize(
    ("kind", "index", "seed_line", "mutant_line"),
    [
        ("lt-to-le", 1, "if balance < 0:", "if balance <= 0:"),
        ("gt-to-ge", 1, "if fee > 50.0:", "if fee >= 50.0:"),
        (
            "le-to-lt",
            1,
            "if days_overdue <= GRACE_DAYS:",
            "if days_overdue < GRACE_DAYS:",
        ),
        (
            "invert-comparison",
            1,
            'if status == "overdue":',
            'if status != "overdue":',
        ),
        (
            "fstring-to-literal",
            1,
            'return f"{name} is {status}"',
            'return "{name} is {status}"',
        ),
        ("drop-assignment", 5, "        total += line\n", ""),
        (
            "drop-guard",
            1,
            '    if balance < 0:\n        raise ValueError("balance must not be negative")\n',
            "",
        ),
    ],
)
def test_a_correctness_mutant_is_the_seed_with_only_the_chosen_site_changed(
    correctness: Path, kind: str, index: int, seed_line: str, mutant_line: str
):
    _, mutant = mutate(correctness, kind, index)

    assert mutant == replace_line(CORRECTNESS_SEED, seed_line, mutant_line)


@pytest.mark.parametrize(
    ("kind", "index", "reason"),
    [
        ("drop-assignment", 1, "first bound here"),
        ("drop-assignment", 2, "only statement of its block"),
        ("drop-assignment", 4, "first bound here"),
    ],
)
def test_a_site_that_would_not_give_one_clear_finding_is_refused_and_writes_nothing(
    correctness: Path,
    capsys: pytest.CaptureFixture[str],
    kind: str,
    index: int,
    reason: str,
):
    code, stderr, wrote = refuse_through_cli(
        correctness / "fixtures",
        correctness / "expected",
        SEED,
        kind,
        index,
        capsys,
    )

    assert (code, reason in stderr, wrote) == (1, True, False)


GE_SEED = """\
def passes(score, limit):
    if score >= limit:
        return True
    return False
"""


def test_a_ge_to_gt_mutant_is_the_seed_with_only_the_operator_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    corpus = build_corpus(tmp_path, monkeypatch, runtime.CORRECTNESS, GE_SEED)

    _, mutant = mutate(corpus, "ge-to-gt", 1)

    assert mutant == replace_line(GE_SEED, "if score >= limit:", "if score > limit:")


def test_a_kind_with_no_site_in_the_seed_refuses_naming_the_count(correctness: Path):
    with pytest.raises(MutationError, match=r"0 found"):
        mutate(correctness, "ge-to-gt", 1)


def test_a_planted_defect_entry_grades_a_report_of_the_defect_and_fails_a_miss(
    correctness: Path,
):
    generated, _ = mutate(correctness, "gt-to-ge", 1)

    entry = generated.entry
    block = entry["agents"][runtime.CORRECTNESS]
    caught = finding(
        "error", "`fee >= 50.0` is an off-by-one: the cap should be exclusive", 13
    )
    assert block["expectedFindingIds"][0]["id"] == "gt-to-ge-module-line-13"
    assert block["maxFindings"] == 2
    assert block["_calibration"]["mutation"] == "gt-to-ge:1"
    assert report(entry, caught) == []
    assert report(entry) != []
    assert report(entry, finding("suggestion", "boundary looks odd")) != []


def test_a_behavior_preserving_derivative_converts_to_a_clean_case(
    correctness: Path,
):
    generated, mutant = mutate(correctness, "swap-independent-assignments", 1)

    block = generated.entry["agents"][runtime.CORRECTNESS]
    assert "expectedFindingIds" in block
    assert block["expectedFindingIds"] == []
    assert grading_spec(runtime.CORRECTNESS, generated.entry).expects_no_finding
    assert mutant == replace_line(
        CORRECTNESS_SEED, "    a = 1\n    b = 2\n", "    b = 2\n    a = 1\n"
    )
    assert report(generated.entry, finding("error", "anything")) != []


def test_a_written_mutant_lands_beside_the_seed_under_its_own_name(
    correctness: Path,
):
    generated, _ = mutate(correctness, "invert-comparison", 1)

    fixture_dir, entry_file = write_generated(
        generated, correctness / "fixtures", correctness / "expected"
    )

    assert fixture_dir.name == f"{SEED}-invert-comparison-1"
    assert json.loads(entry_file.read_text())["fixture"] == fixture_dir.name


# --- concurrency ---------------------------------------------------------------------

THREADED_SEED = '''\
"""Totals updated from many threads."""

import threading


class Ledger:
    """Every update takes the lock."""

    def __init__(self):
        self._a_lock = threading.Lock()
        self._b_lock = threading.Lock()
        self._seen = set()
        self.total = 0

    def add(self, key, amount):
        """Apply `amount` once per key; a retried key is ignored."""
        with self._a_lock:
            if key in self._seen:
                return
            balance = self.total
            self.total = balance + amount
            self._seen.add(key)

    def move(self, amount):
        with self._a_lock:
            with self._b_lock:
                self.total -= amount

    def back(self, amount):
        with self._a_lock:
            with self._b_lock:
                self.total += amount


def run(ledger, keys):
    threads = [threading.Thread(target=ledger.add, args=(k, 1)) for k in keys]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return ledger.total
'''

ASYNC_SEED = '''\
"""A load-once cache shared by tasks."""

import asyncio


class Cache:
    def __init__(self, loader):
        self._loader = loader
        self._lock = asyncio.Lock()
        self._data = {}

    async def get(self, key):
        """Load each key once; concurrent callers share the result."""
        async with self._lock:
            if key not in self._data:
                self._data[key] = await self._loader(key)
            return self._data[key]

    async def warm(self, keys):
        for key in keys:
            await self.get(key)

    def size(self):
        return len(self._data)
'''


@pytest.fixture
def threaded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    return build_corpus(tmp_path, monkeypatch, runtime.CONCURRENCY, THREADED_SEED)


@pytest.fixture
def asynchronous(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    return build_corpus(tmp_path, monkeypatch, runtime.CONCURRENCY, ASYNC_SEED)


def test_dropping_a_lock_dedents_its_body_and_leaves_the_rest(threaded: Path):
    _, mutant = mutate(threaded, "drop-lock", 1)

    assert mutant == replace_line(
        THREADED_SEED,
        "        with self._a_lock:\n"
        "            if key in self._seen:\n"
        "                return\n"
        "            balance = self.total\n"
        "            self.total = balance + amount\n"
        "            self._seen.add(key)\n",
        "        if key in self._seen:\n"
        "            return\n"
        "        balance = self.total\n"
        "        self.total = balance + amount\n"
        "        self._seen.add(key)\n",
    )


def test_dropping_an_async_lock_dedents_its_body(asynchronous: Path):
    _, mutant = mutate(asynchronous, "drop-lock", 1)

    assert mutant == replace_line(
        ASYNC_SEED,
        "        async with self._lock:\n"
        "            if key not in self._data:\n"
        "                self._data[key] = await self._loader(key)\n"
        "            return self._data[key]\n",
        "        if key not in self._data:\n"
        "            self._data[key] = await self._loader(key)\n"
        "        return self._data[key]\n",
    )


@pytest.mark.parametrize(
    ("index", "seed_line", "mutant_line"),
    [
        (
            1,
            "= await self._loader(key)",
            "= self._loader(key)",
        ),
        (2, "await self.get(key)", "self.get(key)"),
    ],
)
def test_dropping_an_await_leaves_the_call_unawaited(
    asynchronous: Path, index: int, seed_line: str, mutant_line: str
):
    _, mutant = mutate(asynchronous, "drop-await", index)

    assert mutant == replace_line(ASYNC_SEED, seed_line, mutant_line)


def test_dropping_a_join_loop_removes_the_whole_loop(threaded: Path):
    _, mutant = mutate(threaded, "drop-join", 1)

    assert mutant == replace_line(
        THREADED_SEED, "    for t in threads:\n        t.join()\n", ""
    )


@pytest.mark.parametrize("index", [1, 2])
def test_swapping_a_lock_order_reverses_one_nested_pair(threaded: Path, index: int):
    _, mutant = mutate(threaded, "swap-lock-order", index)

    method = ("move", "back")[index - 1]
    assert (
        f"    def {method}(self, amount):\n"
        "        with self._b_lock:\n"
        "            with self._a_lock:\n"
    ) in mutant


def test_dropping_the_duplicate_check_removes_only_the_early_return(threaded: Path):
    _, mutant = mutate(threaded, "drop-idempotency-guard", 1)

    assert mutant == replace_line(
        THREADED_SEED, "            if key in self._seen:\n                return\n", ""
    )


@pytest.mark.parametrize(
    ("kind", "index", "reason"),
    [
        ("drop-lock", 2, "one plain statement"),
        ("drop-lock", 3, "enclosing lock"),
    ],
)
def test_a_lock_that_leaves_no_clear_race_when_removed_is_refused(
    threaded: Path, kind: str, index: int, reason: str
):
    with pytest.raises(MutationError, match=reason):
        mutate(threaded, kind, index)


def test_a_lock_that_only_one_method_uses_cannot_race_and_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    sole = THREADED_SEED.replace(
        "    def move(self, amount):\n"
        "        with self._a_lock:\n"
        "            with self._b_lock:\n"
        "                self.total -= amount\n\n"
        "    def back(self, amount):\n"
        "        with self._a_lock:\n"
        "            with self._b_lock:\n"
        "                self.total += amount\n",
        "",
    )
    corpus = build_corpus(tmp_path, monkeypatch, runtime.CONCURRENCY, sole)

    with pytest.raises(MutationError, match="no other method of `Ledger` takes"):
        mutate(corpus, "drop-lock", 1)


HELPER_SEED = '''\
"""Totals updated from many threads."""

import threading


class Ledger:
    def __init__(self):
        self._lock = threading.Lock()
        self.total = 0

    def add(self, amount):
        with self._lock:
            self._record(amount)
            self._audit(amount)

    def _record(self, amount):
        self.total += amount

    def _audit(self, amount):
        self.last = amount
'''


def test_a_lock_that_guards_only_a_helper_call_is_refused_when_no_other_method_takes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    corpus = build_corpus(tmp_path, monkeypatch, runtime.CONCURRENCY, HELPER_SEED)

    with pytest.raises(MutationError, match="no other method of `Ledger` takes"):
        mutate(corpus, "drop-lock", 1)


def test_a_lock_that_guards_only_a_helper_call_is_kept_when_another_method_takes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    shared = HELPER_SEED + (
        "\n    def read(self):\n"
        "        with self._lock:\n"
        "            return self.total\n"
    )
    corpus = build_corpus(tmp_path, monkeypatch, runtime.CONCURRENCY, shared)

    generated, _ = mutate(corpus, "drop-lock", 1)

    assert generated.entry["agents"][runtime.CONCURRENCY]["expectedFindingIds"]


def test_a_lock_order_seen_once_cannot_be_swapped_into_an_inconsistency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    lone = THREADED_SEED.replace(
        "    def back(self, amount):\n"
        "        with self._a_lock:\n"
        "            with self._b_lock:\n"
        "                self.total += amount\n",
        "",
    )
    corpus = build_corpus(tmp_path, monkeypatch, runtime.CONCURRENCY, lone)

    with pytest.raises(MutationError, match="no other site takes these locks"):
        mutate(corpus, "swap-lock-order", 1)


def test_a_concurrency_defect_is_graded_by_a_report_that_names_it(threaded: Path):
    generated, _ = mutate(threaded, "drop-lock", 1)

    entry = generated.entry
    race = finding(
        "error", "`add` updates self.total without the lock: a race", line=17
    )
    assert entry["agents"][runtime.CONCURRENCY]["expectedFindingIds"][0]["id"] == (
        "drop-lock-module-line-17"
    )
    assert report(entry, race) == []
    assert report(entry, finding("error", "unrelated style remark")) != []


# --- performance ---------------------------------------------------------------------

PERFORMANCE_SEED = '''\
"""Report export."""

from collections import deque
from contextlib import closing
from functools import lru_cache
from urllib.request import urlopen


@lru_cache(maxsize=128)
def region_name(code):
    return code.upper()


def export(db, path, rows):
    """Write the last 50 totals to `path`, then tell the hook."""
    with closing(db.connect()) as conn:
        rate = conn.execute("SELECT rate FROM tax").fetchone()[0]
        totals = []
        for row in rows:
            totals.append(row * rate)
    recent = deque(maxlen=50)
    for total in totals:
        recent.append(total)
        if len(recent) > 50:
            recent.popleft()
    with open(path, "w") as out:
        out.write(str(list(recent)))
    return urlopen("https://example.test/done", timeout=5)
'''


@pytest.fixture
def performance(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    return build_corpus(tmp_path, monkeypatch, runtime.PERFORMANCE, PERFORMANCE_SEED)


@pytest.mark.parametrize(
    ("kind", "index", "seed_text", "mutant_text"),
    [
        (
            "drop-with-resource",
            1,
            (
                "    with closing(db.connect()) as conn:\n"
                '        rate = conn.execute("SELECT rate FROM tax").fetchone()[0]\n'
                "        totals = []\n"
                "        for row in rows:\n"
                "            totals.append(row * rate)\n"
            ),
            (
                "    conn = db.connect()\n"
                '    rate = conn.execute("SELECT rate FROM tax").fetchone()[0]\n'
                "    totals = []\n"
                "    for row in rows:\n"
                "        totals.append(row * rate)\n"
            ),
        ),
        (
            "drop-with-resource",
            2,
            '    with open(path, "w") as out:\n        out.write(str(list(recent)))\n',
            '    out = open(path, "w")\n    out.write(str(list(recent)))\n',
        ),
        ("drop-timeout", 1, '/done", timeout=5)', '/done")'),
        ("unbound-collection", 2, "deque(maxlen=50)", "deque(maxlen=None)"),
        (
            "drop-evict-guard",
            1,
            "        if len(recent) > 50:\n            recent.popleft()\n",
            "",
        ),
        (
            "inline-hoisted-query",
            1,
            "totals.append(row * rate)",
            'totals.append(row * conn.execute("SELECT rate FROM tax").fetchone()[0])',
        ),
    ],
)
def test_a_performance_mutant_is_the_seed_with_only_the_chosen_site_changed(
    performance: Path, kind: str, index: int, seed_text: str, mutant_text: str
):
    _, mutant = mutate(performance, kind, index)

    assert mutant == replace_line(PERFORMANCE_SEED, seed_text, mutant_text)


def test_a_timeout_that_is_the_calls_only_argument_cannot_be_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    alone = PERFORMANCE_SEED.replace(
        'urlopen("https://example.test/done", timeout=5)', "urlopen(timeout=5)"
    )
    corpus = build_corpus(tmp_path, monkeypatch, runtime.PERFORMANCE, alone)

    with pytest.raises(MutationError, match="only argument"):
        mutate(corpus, "drop-timeout", 1)


def test_an_lru_cache_cannot_be_unbounded_because_the_linter_would_rewrite_it(
    performance: Path,
):
    with pytest.raises(MutationError, match=r"functools\.cache"):
        mutate(performance, "unbound-collection", 1)


def test_a_collection_that_nothing_adds_to_cannot_lose_its_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    idle = PERFORMANCE_SEED.replace(
        "        recent.append(total)\n", "        print(total)\n"
    )
    corpus = build_corpus(tmp_path, monkeypatch, runtime.PERFORMANCE, idle)

    with pytest.raises(MutationError, match="nothing adds to `recent`"):
        mutate(corpus, "unbound-collection", 2)


def test_a_collection_held_on_self_counts_as_filled_by_a_put_on_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    queued = (
        "import queue\n\n\n"
        "class Spool:\n"
        "    def __init__(self):\n"
        "        self.waiting = queue.Queue(maxsize=8)\n\n"
        "    def add(self, job):\n"
        "        self.waiting.put(job)\n\n"
        "    def idle(self):\n"
        "        return self.waiting.qsize()\n"
    )
    corpus = build_corpus(tmp_path, monkeypatch, runtime.PERFORMANCE, queued)

    _, mutant = mutate(corpus, "unbound-collection", 1)

    assert "queue.Queue(maxsize=0)" in mutant

    unused = queued.replace("        self.waiting.put(job)\n", "        pass\n")
    corpus = build_corpus(tmp_path / "again", monkeypatch, runtime.PERFORMANCE, unused)
    with pytest.raises(MutationError, match=r"nothing adds to `self\.waiting`"):
        mutate(corpus, "unbound-collection", 1)


def test_a_query_that_the_loop_rebinds_cannot_be_inlined(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    moving = (
        PERFORMANCE_SEED.replace(
            'conn.execute("SELECT rate FROM tax")',
            'conn.execute("SELECT rate FROM tax WHERE n > ?", (cursor,))',
        )
        .replace("        totals = []\n", "        totals = []\n        cursor = 0\n")
        .replace(
            "            totals.append(row * rate)\n",
            "            totals.append(row * rate)\n            cursor += 1\n",
        )
    )
    corpus = build_corpus(tmp_path, monkeypatch, runtime.PERFORMANCE, moving)

    with pytest.raises(MutationError, match="rebinds"):
        mutate(corpus, "inline-hoisted-query", 1)


def test_a_performance_defect_is_graded_by_a_report_that_names_it(performance: Path):
    generated, _ = mutate(performance, "unbound-collection", 2)

    entry = generated.entry
    growth = finding(
        "warning", "the deque no longer has a maxlen: it grows without bound", 21
    )
    assert report(entry, growth) == []
    assert report(entry) != []
