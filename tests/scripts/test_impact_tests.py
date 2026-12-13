"""Tests for scripts/impact_tests.py — select the tests a change can actually
affect (issue #2005).

The inner loop had two speeds: one file (46% of invocations) or the full
9,469-test list (27%). Nothing in between, so "what does this change affect"
was answered by a guess, which fails expensively in both directions.

This is a test-SELECTION tool, so the tests below weight the dangerous
direction: narrowing is only sound when the map can account for the change,
and every case where it cannot must refuse rather than silently emit a
subset.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "scripts"))

import impact_tests

SCRIPT = REPO_ROOT / "scripts" / "impact_tests.py"


@pytest.fixture
def mapping():
    return {
        "plugins/dev-team/hooks/telemetry.py": [
            "tests/hooks/test_telemetry.py::test_a",
            "tests/hooks/test_telemetry.py::test_b",
        ],
        "scripts/thing.py": ["tests/scripts/test_thing.py::test_c"],
    }


# --- selection --------------------------------------------------------------


def test_a_covered_file_selects_its_tests(mapping):
    selected, refusal = impact_tests.select(
        mapping, ["plugins/dev-team/hooks/telemetry.py"]
    )
    assert refusal == ""
    assert selected == [
        "tests/hooks/test_telemetry.py::test_a",
        "tests/hooks/test_telemetry.py::test_b",
    ]


def test_multiple_changed_files_union_their_tests(mapping):
    selected, refusal = impact_tests.select(
        mapping, ["plugins/dev-team/hooks/telemetry.py", "scripts/thing.py"]
    )
    assert refusal == ""
    assert len(selected) == 3


# --- every unaccountable case refuses ---------------------------------------


def test_an_unmapped_source_file_refuses(mapping):
    """A new or previously uncovered file has unknown reach, and "no test
    covers it" is indistinguishable from "the map predates it"."""
    selected, refusal = impact_tests.select(mapping, ["plugins/dev-team/hooks/new.py"])
    assert selected == []
    assert "absent from the impact map" in refusal


def test_a_changed_test_file_refuses(mapping):
    """A changed test must run regardless, and a test added since the map was
    built has no entry at all."""
    selected, refusal = impact_tests.select(mapping, ["tests/hooks/test_telemetry.py"])
    assert selected == []
    assert "is a test file" in refusal


def test_a_trailing_test_suffix_is_also_recognised(mapping):
    selected, refusal = impact_tests.select(mapping, ["tests/some_test.py"])
    assert selected == []
    assert "is a test file" in refusal


def test_an_empty_changed_set_refuses(mapping):
    selected, refusal = impact_tests.select(mapping, [])
    assert selected == []
    assert refusal


def test_a_mapped_file_with_no_tests_refuses():
    """Refusing to select nothing: an empty selection must never be read as
    "nothing to run"."""
    selected, refusal = impact_tests.select({"a.py": []}, ["a.py"])
    assert selected == []
    assert "refusing to select nothing" in refusal


def test_one_unaccountable_file_poisons_the_whole_selection(mapping):
    """Mixed diffs take the safe branch — a subset that silently omits the
    unaccountable file is the false-narrow failure this tool must not have."""
    selected, refusal = impact_tests.select(
        mapping, ["plugins/dev-team/hooks/telemetry.py", "brand/new/file.py"]
    )
    assert selected == []
    assert refusal


CORPUS_TESTS = ["tests/scripts/test_eval_fixture_gen.py"]


def test_a_changed_corpus_file_selects_the_corpus_tests(mapping):
    """Fixtures and expected files are never imported, so the map cannot list
    them; the tests that read the corpus run instead."""
    selected, refusal = impact_tests.select(
        mapping,
        ["evals/fixtures/lv-x/mod.py", "evals/expected/lv-x.json"],
        CORPUS_TESTS,
    )
    assert refusal == ""
    assert selected == CORPUS_TESTS


def test_a_fixture_named_like_a_test_is_still_corpus(mapping):
    selected, refusal = impact_tests.select(
        mapping, ["evals/fixtures/lv-x/test_mod.py"], CORPUS_TESTS
    )
    assert refusal == ""
    assert selected == CORPUS_TESTS


def test_corpus_and_mapped_changes_union_their_tests(mapping):
    selected, refusal = impact_tests.select(
        mapping, ["evals/expected/lv-x.json", "scripts/thing.py"], CORPUS_TESTS
    )
    assert refusal == ""
    assert selected == sorted([*CORPUS_TESTS, "tests/scripts/test_thing.py::test_c"])


def test_a_corpus_file_beside_an_unmapped_file_still_refuses(mapping):
    selected, refusal = impact_tests.select(
        mapping, ["evals/expected/lv-x.json", "brand/new/file.py"], CORPUS_TESTS
    )
    assert selected == []
    assert "absent from the impact map" in refusal


def test_a_corpus_file_refuses_when_no_corpus_tests_exist(mapping):
    selected, refusal = impact_tests.select(mapping, ["evals/expected/lv-x.json"], [])
    assert selected == []
    assert "absent from the impact map" in refusal


def test_corpus_tests_are_found_by_pattern(tmp_path):
    for rel in (
        "tests/scripts/test_eval_fixture_gen_a.py",
        "tests/scripts/lens_validation/test_metrics.py",
        "tests/scripts/test_other.py",
    ):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("", encoding="utf-8")
    assert impact_tests.corpus_test_files(tmp_path) == [
        "tests/scripts/lens_validation/test_metrics.py",
        "tests/scripts/test_eval_fixture_gen_a.py",
    ]


# --- map loading ------------------------------------------------------------


def test_a_missing_map_loads_as_none(tmp_path):
    assert impact_tests.load_map(tmp_path / "nope.json") is None


def test_a_corrupt_map_loads_as_none(tmp_path):
    path = tmp_path / "m.json"
    path.write_text("{not json", encoding="utf-8")
    assert impact_tests.load_map(path) is None


def test_a_wrong_version_map_loads_as_none(tmp_path):
    path = tmp_path / "m.json"
    path.write_text(
        json.dumps({"version": impact_tests.MAP_VERSION + 1, "files": {}}),
        encoding="utf-8",
    )
    assert impact_tests.load_map(path) is None


# --- coverage schema: the branch-mode trap ----------------------------------


def _coverage_db(path, table: str):
    """Build a minimal coverage.py-shaped DB using `table` for measurements."""
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE context (id INTEGER PRIMARY KEY, context TEXT)")
    db.execute("CREATE TABLE file (id INTEGER PRIMARY KEY, path TEXT)")
    db.execute(f"CREATE TABLE {table} (file_id INTEGER, context_id INTEGER)")
    db.execute("INSERT INTO context VALUES (1, 'tests/test_x.py::test_y|run')")
    db.execute("INSERT INTO file VALUES (1, ?)", (str(REPO_ROOT / "src" / "a.py"),))
    db.execute(f"INSERT INTO {table} VALUES (1, 1)")
    db.commit()
    db.close()


def test_read_contexts_handles_line_coverage(tmp_path):
    db = tmp_path / "line.db"
    _coverage_db(db, "line_bits")
    assert impact_tests.read_contexts(db, REPO_ROOT) == {
        "src/a.py": ["tests/test_x.py::test_y"]
    }


def test_read_contexts_handles_branch_coverage(tmp_path):
    """The trap this tool actually hit: .coveragerc sets `branch = True`, so
    coverage stores measurements in `arc`, not `line_bits`. A line_bits-only
    query returned zero rows and produced a silently EMPTY map — measured on
    this repo as files: 135, contexts: 23, line_bits: 0."""
    db = tmp_path / "arc.db"
    _coverage_db(db, "arc")
    assert impact_tests.read_contexts(db, REPO_ROOT) == {
        "src/a.py": ["tests/test_x.py::test_y"]
    }


def test_read_contexts_drops_the_empty_import_time_context(tmp_path):
    db = tmp_path / "empty.db"
    _coverage_db(db, "line_bits")
    conn = sqlite3.connect(db)
    conn.execute("INSERT INTO context VALUES (2, '')")
    conn.execute("INSERT INTO line_bits VALUES (1, 2)")
    conn.commit()
    conn.close()
    # Only the named test survives; the empty context names no test.
    assert impact_tests.read_contexts(db, REPO_ROOT) == {
        "src/a.py": ["tests/test_x.py::test_y"]
    }


# --- CLI --------------------------------------------------------------------


def _cli(*args, cwd=REPO_ROOT) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=str(cwd),
    )


# Pinned so a contributor's global git config (signing, hooks) cannot make a
# fixture commit fail or prompt.
GIT_CONFIG = (
    "-c", "user.email=t@t", "-c", "user.name=t",
    "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null",
)  # fmt: skip


def _git(repo, *args) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *GIT_CONFIG, *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _make_repo(root, files: dict[str, str]):
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "base")
    return root


@pytest.fixture
def map_file(tmp_path, mapping):
    path = tmp_path / "map.json"
    path.write_text(
        json.dumps({"version": impact_tests.MAP_VERSION, "files": mapping}),
        encoding="utf-8",
    )
    return path


def test_cli_refusals_exit_with_run_everything(map_file):
    """Exit 2 is the contract: a caller must treat any non-zero exit as the
    full suite, never as an empty selection."""
    for changed in ("brand/new/file.py", "tests/hooks/test_telemetry.py"):
        result = _cli("select", "--map", str(map_file), "--changed", changed)
        assert result.returncode == impact_tests.EXIT_RUN_EVERYTHING, changed


def test_cli_missing_map_exits_with_run_everything(tmp_path):
    result = _cli("select", "--map", str(tmp_path / "nope.json"), "--changed", "a.py")
    assert result.returncode == impact_tests.EXIT_RUN_EVERYTHING


def test_cli_defaults_to_file_granularity(map_file, tmp_path):
    """A parametrized node id can contain spaces and brackets, so a naive
    $(...) split corrupts it — file paths cannot."""
    repo = _make_repo(tmp_path / "repo", {"tests/hooks/test_telemetry.py": ""})
    result = _cli(
        "select",
        "--map",
        str(map_file),
        "--changed",
        "plugins/dev-team/hooks/telemetry.py",
        cwd=repo,
    )
    assert result.returncode == 0
    assert result.stdout.split() == ["tests/hooks/test_telemetry.py"]


def test_cli_test_granularity_emits_node_ids(map_file):
    result = _cli(
        "select",
        "--map",
        str(map_file),
        "--changed",
        "plugins/dev-team/hooks/telemetry.py",
        "--granularity",
        "test",
    )
    assert result.returncode == 0
    assert "::test_a" in result.stdout


def test_cli_null_separation_for_ids_containing_spaces(tmp_path):
    path = tmp_path / "m.json"
    path.write_text(
        json.dumps(
            {
                "version": impact_tests.MAP_VERSION,
                "files": {"src/a.py": ["tests/t.py::test_x[a b c]"]},
            }
        ),
        encoding="utf-8",
    )
    result = _cli(
        "select",
        "--map",
        str(path),
        "--changed",
        "src/a.py",
        "--granularity",
        "test",
        "--null",
    )
    assert result.returncode == 0
    assert result.stdout.split("\0")[0] == "tests/t.py::test_x[a b c]"


def test_default_cov_targets_are_wider_than_coveragerc(tmp_path):
    """.coveragerc scopes `source` to the informational report's two trees, so
    a bare --cov maps nothing under plugins/dev-team/scripts. Measured: the
    first build against .coveragerc mapped 0 files."""
    assert "plugins/dev-team/scripts" in impact_tests.DEFAULT_COV_TARGETS
    coveragerc = (REPO_ROOT / ".coveragerc").read_text(encoding="utf-8")
    assert "plugins/dev-team/scripts" not in coveragerc


# --- test-file filtering ----------------------------------------------------


def test_excluded_test_files_are_dropped(tmp_path):
    for rel in ("tests/test_a.py", "tests/test_skip.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("")
    kept, reason = impact_tests.filter_test_files(
        ["tests/test_a.py", "tests/test_skip.py"], {"tests/test_skip.py"}, tmp_path
    )
    assert (kept, reason) == (["tests/test_a.py"], "")


def test_a_selection_of_only_excluded_files_refuses(tmp_path):
    kept, reason = impact_tests.filter_test_files(
        ["tests/test_skip.py"], {"tests/test_skip.py"}, tmp_path
    )
    assert kept == []
    assert reason == "the selection holds only excluded test files"


def test_a_selected_test_that_no_longer_exists_refuses(tmp_path):
    kept, reason = impact_tests.filter_test_files(
        ["tests/test_gone.py"], set(), tmp_path
    )
    assert kept == []
    assert "tests/test_gone.py no longer exists" in reason


# --- static import edges ----------------------------------------------------


def test_a_module_reached_only_at_import_time_is_credited_to_its_tests(tmp_path):
    """Coverage credits import-time lines to no test; the import edge does."""
    files = {
        "scripts/consts.py": "LIMIT = 3\n",
        "scripts/helper.py": "from consts import LIMIT\n",
        "pkg/__init__.py": "",
        "pkg/inner.py": "from . import leaf\n",
        "pkg/leaf.py": "",
        "tests/conftest.py": "import fixturemod\n",
        "tests/fixturemod.py": "",
        "tests/test_a.py": "import helper\nimport pkg.inner\n",
        "tests/test_b.py": "",
    }
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text)
    edges = impact_tests.static_import_edges(
        tmp_path, list(files), ["tests/test_a.py", "tests/test_b.py"]
    )
    assert edges["scripts/consts.py"] == {"tests/test_a.py"}
    assert edges["scripts/helper.py"] == {"tests/test_a.py"}
    assert edges["pkg/leaf.py"] == {"tests/test_a.py"}
    assert edges["tests/fixturemod.py"] == {"tests/test_a.py", "tests/test_b.py"}


def test_build_records_its_commit_and_import_edges(tmp_path):
    """The map a build writes is one select --changed-since-map accepts."""
    # build runs pytest under --cov; the ceiling job's environment has no
    # pytest-cov.
    pytest.importorskip("pytest_cov")
    repo = _make_repo(
        tmp_path / "repo",
        {
            "tests/consts.py": "LIMIT = 3\n",
            "tests/helper.py": "def one():\n    return 1\n",
            "tests/test_c.py": (
                "from consts import LIMIT\nimport helper\n\n"
                "def test_c():\n    assert helper.one() < LIMIT\n"
            ),
        },
    )
    out = tmp_path / "map.json"
    assert impact_tests.build(out, ["tests"], repo, ["tests"]) == impact_tests.EXIT_OK
    payload = json.loads(out.read_text())
    assert payload["commit"] == _git(repo, "rev-parse", "HEAD")
    assert "tests/test_c.py" in payload["files"]["tests/consts.py"]

    result = _cli(
        "select", "--map", str(out), "--changed", "tests/consts.py",
        "--changed-since-map", cwd=repo,
    )  # fmt: skip
    assert (result.returncode, result.stdout.split()) == (0, ["tests/test_c.py"])


# --- change sources, in a real repo -----------------------------------------


@pytest.fixture
def branch_repo(tmp_path):
    """widget.py maps to tests/test_w.py; other.py is unmapped."""
    return _make_repo(
        tmp_path / "repo",
        {"widget.py": "", "other.py": "", "tests/test_w.py": ""},
    )


def _branch_map(tmp_path, repo, commit=None):
    path = tmp_path / "map.json"
    payload = {
        "version": impact_tests.MAP_VERSION,
        "files": {"widget.py": ["tests/test_w.py::test_x"]},
    }
    if commit is not False:
        payload["commit"] = commit or _git(repo, "rev-parse", "HEAD")
    path.write_text(json.dumps(payload))
    return path


def _select_range(repo, map_path, base):
    return _cli(
        "select", "--map", str(map_path), "--changed-from-range", base, "HEAD",
        "--changed-since-map", cwd=repo,
    )  # fmt: skip


def _commit_change(repo, rel, *, delete=False):
    if delete:
        _git(repo, "rm", "-q", rel)
    else:
        with (repo / rel).open("a") as handle:
            handle.write("# changed\n")
    _git(repo, "commit", "-qam", rel)


def test_main_moving_after_the_branch_forked_is_not_counted(branch_repo, tmp_path):
    """The map was built on main after this branch forked. Only the branch's
    own changes count, so main's edit to unmapped other.py does not refuse."""
    base = _git(branch_repo, "rev-parse", "HEAD")
    _git(branch_repo, "switch", "-qc", "feature")
    _git(branch_repo, "switch", "-q", "main")
    _commit_change(branch_repo, "other.py")
    map_path = _branch_map(tmp_path, branch_repo)
    _git(branch_repo, "switch", "-q", "feature")
    _commit_change(branch_repo, "widget.py")
    result = _select_range(branch_repo, map_path, base)
    assert (result.returncode, result.stdout.split()) == (0, ["tests/test_w.py"])


def test_a_deleted_source_file_selects_its_tests(branch_repo, tmp_path):
    map_path = _branch_map(tmp_path, branch_repo)
    base = _git(branch_repo, "rev-parse", "HEAD")
    _commit_change(branch_repo, "widget.py", delete=True)
    result = _select_range(branch_repo, map_path, base)
    assert (result.returncode, result.stdout.split()) == (0, ["tests/test_w.py"])


def test_a_deleted_test_file_refuses(branch_repo, tmp_path):
    map_path = _branch_map(tmp_path, branch_repo)
    base = _git(branch_repo, "rev-parse", "HEAD")
    _commit_change(branch_repo, "tests/test_w.py", delete=True)
    result = _select_range(branch_repo, map_path, base)
    assert result.returncode == impact_tests.EXIT_RUN_EVERYTHING
    assert "tests/test_w.py is a test file" in result.stderr


@pytest.mark.parametrize(
    ("commit", "reason"),
    [
        (False, "the map records no build commit"),
        ("0" * 40, "merge-base"),
    ],
    ids=["no-commit", "unknown-commit"],
)
def test_a_map_commit_git_cannot_use_refuses(branch_repo, tmp_path, commit, reason):
    map_path = _branch_map(tmp_path, branch_repo, commit=commit)
    base = _git(branch_repo, "rev-parse", "HEAD")
    _commit_change(branch_repo, "widget.py")
    result = _select_range(branch_repo, map_path, base)
    assert result.returncode == impact_tests.EXIT_RUN_EVERYTHING
    assert reason in result.stderr


# --- locate-map -------------------------------------------------------------


def test_locate_map_prefers_the_explicit_then_local_then_shared(tmp_path):
    repo = _make_repo(tmp_path / "repo", {"a.py": ""})
    env = {**os.environ, "XDG_CACHE_HOME": str(tmp_path / "xdg")}
    shared = tmp_path / "xdg" / "agentic-dev-team" / impact_tests.MAP_FILENAME
    local = repo / ".cache" / impact_tests.MAP_FILENAME

    def locate(*args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "locate-map", *args],
            cwd=repo, env=env, capture_output=True, text=True, check=False,
        )  # fmt: skip

    assert locate().returncode == 1
    shared.parent.mkdir(parents=True)
    shared.write_text("{}")
    assert locate().stdout.strip() == str(shared)
    local.parent.mkdir()
    local.write_text("{}")
    assert Path(locate().stdout.strip()).resolve() == local.resolve()
    explicit = tmp_path / "explicit.json"
    explicit.write_text("{}")
    assert locate("--prefer", str(explicit)).stdout.strip() == str(explicit)
