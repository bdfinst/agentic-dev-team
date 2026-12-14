"""Unit tests for the #821 benchmark harness's Defects4J and BugsJS adapters.

CSV fixtures are real (trimmed) data fetched from the actual datasets this
session — `list_bugs()` is asserted against real column names/formats, not
assumed ones. All checkout/describe/ground-truth calls use an injected
`run_fn` (plain dependency injection) — no real subprocess or network call
is made.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_HARNESS_DIR = Path(__file__).resolve().parents[2] / "evals" / "code-review-benchmark"
if str(_HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(_HARNESS_DIR))

from adapters import bugsjs_adapter, defects4j_adapter
from adapters.common import unified_diff_hunks

_FIXTURES = _HARNESS_DIR / "fixtures"


class _FakeRun:
    """Injected `run_fn` recording every call; returns a canned CompletedProcess."""

    def __init__(self, returncode: int = 0, stdout: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.calls: list[dict] = []

    def __call__(self, timeout, argv, **kwargs):
        self.calls.append({"timeout": timeout, "argv": list(argv), "kwargs": kwargs})
        return subprocess.CompletedProcess(
            args=list(argv), returncode=self.returncode, stdout=self.stdout, stderr=""
        )


class _SequencedFakeRun:
    """Injected `run_fn` returning a different canned (returncode, stdout) per call,
    in call order — for `run_tests()`, whose configure/run steps need distinct results."""

    def __init__(self, results: list[tuple]) -> None:
        self._results = list(results)
        self.calls: list[dict] = []

    def __call__(self, timeout, argv, **kwargs):
        self.calls.append({"timeout": timeout, "argv": list(argv), "kwargs": kwargs})
        returncode, stdout = self._results.pop(0)
        return subprocess.CompletedProcess(
            args=list(argv), returncode=returncode, stdout=stdout, stderr=""
        )


# ---------------------------------------------------------------------------
# Defects4J
# ---------------------------------------------------------------------------


@pytest.fixture()
def d4j_home(tmp_path: Path) -> Path:
    home = tmp_path / "d4j-home"
    patches_dir = home / "framework" / "projects" / "Lang" / "patches"
    patches_dir.mkdir(parents=True)
    shutil.copy(
        _FIXTURES / "lang-active-bugs.csv", patches_dir.parent / "active-bugs.csv"
    )
    shutil.copy(_FIXTURES / "lang-1.src.patch", patches_dir / "1.src.patch")
    return home


def test_defects4j_list_bugs_real_format(d4j_home: Path) -> None:
    cases = defects4j_adapter.list_bugs("Lang", str(d4j_home))
    assert len(cases) == 1
    case = cases[0]
    assert case.case_id == "defects4j:Lang:1"
    assert case.language == "java"
    assert case.ground_truth_files == [
        "src/main/java/org/apache/commons/lang3/math/NumberUtils.java"
    ]
    assert case.extra["revision_buggy"] == "396afc3e4693cfee182efe582455f2d97058c068"
    assert case.description == "https://issues.apache.org/jira/browse/LANG-747"


def test_defects4j_list_bugs_old_side_is_buggy_and_new_side_is_fixed(
    d4j_home: Path,
) -> None:
    # The .src.patch runs FIXED -> BUGGY; the adapter swaps it so the old
    # side is the buggy revision (what /code-review reviews) like BugsJS.
    (case,) = defects4j_adapter.list_bugs("Lang", str(d4j_home))
    (hunk,) = case.ground_truth_hunks
    # patch header: @@ -464,20 +464,11 @@ (20 fixed lines, 11 buggy lines)
    assert (hunk["start_line"], hunk["end_line"]) == (464, 474)
    assert (hunk["new_start"], hunk["new_end"], hunk["new_count"]) == (464, 483, 20)


def test_defects4j_list_bugs_fix_added_line_lands_on_new_side(
    d4j_home: Path,
) -> None:
    # `-` lines of the reversed patch are lines the fix adds. A pure
    # fix-added hunk (`-` only in the patch) has an empty buggy side.
    patch = d4j_home / "framework/projects/Lang/patches/1.src.patch"
    patch.write_text(
        "diff --git a/A.java b/A.java\n--- a/A.java\n+++ b/A.java\n"
        "@@ -6,2 +5,0 @@\n-fix line one\n-fix line two\n",
        encoding="utf-8",
    )
    (case,) = defects4j_adapter.list_bugs("Lang", str(d4j_home))
    (hunk,) = case.ground_truth_hunks
    assert hunk["end_line"] == hunk["start_line"] - 1  # empty buggy side
    assert (hunk["new_start"], hunk["new_end"], hunk["new_count"]) == (6, 7, 2)


def test_defects4j_list_bugs_skips_bug_whose_patch_file_is_missing(
    d4j_home: Path,
) -> None:
    (d4j_home / "framework/projects/Lang/patches/1.src.patch").unlink()
    assert defects4j_adapter.list_bugs("Lang", str(d4j_home)) == []


def test_defects4j_list_bugs_unknown_project_is_empty(d4j_home: Path) -> None:
    assert defects4j_adapter.list_bugs("NoSuchProject", str(d4j_home)) == []


def test_defects4j_list_projects(d4j_home: Path) -> None:
    assert defects4j_adapter.list_projects(str(d4j_home)) == ["Lang"]


def test_defects4j_detect_false_without_binary(
    d4j_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert defects4j_adapter.detect(str(d4j_home)) is False


def test_defects4j_detect_false_without_home(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/defects4j")
    assert defects4j_adapter.detect(None) is False
    assert defects4j_adapter.detect("/nonexistent") is False


def test_defects4j_detect_uses_explicit_bin_path_instead_of_path_lookup(
    d4j_home: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Not on PATH at all — but an explicit defects4j_bin path is checked instead.
    monkeypatch.setattr(shutil, "which", lambda name: None)
    missing_bin = tmp_path / "no-such-binary"
    assert defects4j_adapter.detect(str(d4j_home), str(missing_bin)) is False

    real_bin = tmp_path / "defects4j"
    real_bin.write_text("#!/bin/sh\n")
    assert defects4j_adapter.detect(str(d4j_home), str(real_bin)) is True


def test_defects4j_checkout_builds_expected_argv(d4j_home: Path) -> None:
    cases = defects4j_adapter.list_bugs("Lang", str(d4j_home))
    fake = _FakeRun(returncode=0)
    ok = defects4j_adapter.checkout(cases[0], "/tmp/workdir", run_fn=fake)
    assert ok is True
    assert fake.calls[0]["argv"] == [
        "defects4j",
        "checkout",
        "-p",
        "Lang",
        "-v",
        "1b",
        "-w",
        "/tmp/workdir",
    ]


@pytest.mark.parametrize(
    ("revision", "expected_version"),
    [("buggy", "1b"), ("fixed", "1f")],
)
def test_defects4j_checkout_version_suffix_follows_revision(
    d4j_home: Path, revision: str, expected_version: str
) -> None:
    cases = defects4j_adapter.list_bugs("Lang", str(d4j_home))
    fake = _FakeRun(returncode=0)
    defects4j_adapter.checkout(cases[0], "/tmp/workdir", revision=revision, run_fn=fake)
    assert (
        fake.calls[0]["argv"][fake.calls[0]["argv"].index("-v") + 1] == expected_version
    )


def test_defects4j_checkout_rejects_unknown_revision(d4j_home: Path) -> None:
    cases = defects4j_adapter.list_bugs("Lang", str(d4j_home))
    fake = _FakeRun()
    with pytest.raises(ValueError, match="revision"):
        defects4j_adapter.checkout(
            cases[0], "/tmp/workdir", revision="head", run_fn=fake
        )
    assert fake.calls == []


def test_defects4j_checkout_uses_explicit_bin(d4j_home: Path) -> None:
    cases = defects4j_adapter.list_bugs("Lang", str(d4j_home))
    fake = _FakeRun(returncode=0)
    defects4j_adapter.checkout(
        cases[0],
        "/tmp/workdir",
        defects4j_bin="/cache/defects4j/framework/bin/defects4j",
        run_fn=fake,
    )
    assert fake.calls[0]["argv"][0] == "/cache/defects4j/framework/bin/defects4j"


def test_defects4j_checkout_passes_env_through(d4j_home: Path) -> None:
    cases = defects4j_adapter.list_bugs("Lang", str(d4j_home))
    fake = _FakeRun(returncode=0)
    custom_env = {"JAVA_HOME": "/opt/openjdk11", "PERL5LIB": "/home/x/perl5"}
    defects4j_adapter.checkout(cases[0], "/tmp/workdir", env=custom_env, run_fn=fake)
    assert fake.calls[0]["kwargs"]["env"] == custom_env


def test_defects4j_checkout_false_on_nonzero_exit(d4j_home: Path) -> None:
    cases = defects4j_adapter.list_bugs("Lang", str(d4j_home))
    fake = _FakeRun(returncode=1)
    assert defects4j_adapter.checkout(cases[0], "/tmp/workdir", run_fn=fake) is False


def test_defects4j_describe_none_on_failure(d4j_home: Path) -> None:
    cases = defects4j_adapter.list_bugs("Lang", str(d4j_home))
    fake = _FakeRun(returncode=1)
    assert defects4j_adapter.describe(cases[0], run_fn=fake) is None


def test_defects4j_describe_returns_stdout_on_success(d4j_home: Path) -> None:
    cases = defects4j_adapter.list_bugs("Lang", str(d4j_home))
    fake = _FakeRun(returncode=0, stdout="Bug info text")
    assert defects4j_adapter.describe(cases[0], run_fn=fake) == "Bug info text"


def test_defects4j_run_tests_configure_failure_short_circuits(
    d4j_home: Path, tmp_path: Path
) -> None:
    cases = defects4j_adapter.list_bugs("Lang", str(d4j_home))
    fake = _SequencedFakeRun([(1, "")])
    result = defects4j_adapter.run_tests(cases[0], str(tmp_path), run_fn=fake)
    assert result == {"configured": False, "ran": False, "reproduced": False}
    assert len(fake.calls) == 1  # `defects4j test` never runs after a failed compile
    assert fake.calls[0]["argv"] == ["defects4j", "compile"]


def test_defects4j_run_tests_reproduced_parses_failing_tests(
    d4j_home: Path, tmp_path: Path
) -> None:
    (tmp_path / "failing_tests").write_text(
        "--- org.apache.commons.lang3.math.NumberUtilsTest::testCreateNumber\n"
        "java.lang.AssertionError\n"
        "\tat org.apache.commons.lang3.math.NumberUtilsTest.testCreateNumber\n",
        encoding="utf-8",
    )
    cases = defects4j_adapter.list_bugs("Lang", str(d4j_home))
    fake = _SequencedFakeRun([(0, ""), (0, "")])
    result = defects4j_adapter.run_tests(cases[0], str(tmp_path), run_fn=fake)
    assert result == {
        "configured": True,
        "ran": True,
        "reproduced": True,
        "failing_tests": [
            "org.apache.commons.lang3.math.NumberUtilsTest::testCreateNumber"
        ],
    }
    assert fake.calls[1]["argv"] == ["defects4j", "test"]


def test_defects4j_run_tests_uses_explicit_bin(d4j_home: Path, tmp_path: Path) -> None:
    cases = defects4j_adapter.list_bugs("Lang", str(d4j_home))
    fake = _SequencedFakeRun([(0, ""), (0, "")])
    defects4j_adapter.run_tests(
        cases[0],
        str(tmp_path),
        defects4j_bin="/cache/defects4j/framework/bin/defects4j",
        run_fn=fake,
    )
    assert fake.calls[0]["argv"] == [
        "/cache/defects4j/framework/bin/defects4j",
        "compile",
    ]
    assert fake.calls[1]["argv"] == ["/cache/defects4j/framework/bin/defects4j", "test"]


def test_defects4j_run_tests_passes_env_through(d4j_home: Path, tmp_path: Path) -> None:
    cases = defects4j_adapter.list_bugs("Lang", str(d4j_home))
    fake = _SequencedFakeRun([(0, ""), (0, "")])
    custom_env = {"JAVA_HOME": "/opt/openjdk11"}
    defects4j_adapter.run_tests(cases[0], str(tmp_path), env=custom_env, run_fn=fake)
    assert fake.calls[0]["kwargs"]["env"] == custom_env
    assert fake.calls[1]["kwargs"]["env"] == custom_env


def test_defects4j_run_tests_not_reproduced_without_failing_tests_file(
    d4j_home: Path, tmp_path: Path
) -> None:
    cases = defects4j_adapter.list_bugs("Lang", str(d4j_home))
    fake = _SequencedFakeRun([(0, ""), (0, "")])
    result = defects4j_adapter.run_tests(cases[0], str(tmp_path), run_fn=fake)
    assert result == {
        "configured": True,
        "ran": True,
        "reproduced": False,
        "failing_tests": [],
    }


# ---------------------------------------------------------------------------
# BugsJS
# ---------------------------------------------------------------------------


@pytest.fixture()
def bugsjs_home(tmp_path: Path) -> Path:
    home = tmp_path / "bugsjs-home"
    (home / "Projects" / "Bower").mkdir(parents=True)
    (home / "main.py").write_text("# stub\n", encoding="utf-8")
    shutil.copy(_FIXTURES / "bower-projects.csv", home / "Projects.csv")
    shutil.copy(
        _FIXTURES / "bower-bugs.csv", home / "Projects" / "Bower" / "Bower_bugs.csv"
    )
    return home


def test_bugsjs_detect(bugsjs_home: Path) -> None:
    assert bugsjs_adapter.detect(str(bugsjs_home)) is True
    assert bugsjs_adapter.detect(None) is False
    assert bugsjs_adapter.detect("/nonexistent") is False


def test_bugsjs_list_projects(bugsjs_home: Path) -> None:
    projects = bugsjs_adapter.list_projects(str(bugsjs_home))
    assert "Bower" in projects
    assert "Express" in projects


def test_bugsjs_list_bugs_real_format(bugsjs_home: Path) -> None:
    cases = bugsjs_adapter.list_bugs("Bower", str(bugsjs_home))
    assert len(cases) == 3
    case = cases[0]
    assert case.case_id == "bugsjs:Bower:1"
    assert case.language == "javascript"
    assert case.extra["repo_url"] == "https://github.com/BugsJS/bower"
    # No commit hash / description available from this dataset's CSV.
    assert case.ground_truth_hunks == []


def test_bugsjs_checkout_clones_then_checks_out_parent_tag(bugsjs_home: Path) -> None:
    cases = bugsjs_adapter.list_bugs("Bower", str(bugsjs_home))
    fake = _FakeRun(returncode=0)
    ok = bugsjs_adapter.checkout(cases[0], "/tmp/bower-work", run_fn=fake)
    assert ok is True
    assert fake.calls[0]["argv"] == [
        "git",
        "clone",
        "https://github.com/BugsJS/bower",
        "/tmp/bower-work",
    ]
    assert fake.calls[1]["argv"] == ["git", "checkout", "tags/Bug-1^"]


@pytest.mark.parametrize(
    ("revision", "expected_ref"),
    [("buggy", "tags/Bug-1^"), ("fixed", "tags/Bug-1")],
)
def test_bugsjs_checkout_ref_follows_revision(
    bugsjs_home: Path, revision: str, expected_ref: str
) -> None:
    cases = bugsjs_adapter.list_bugs("Bower", str(bugsjs_home))
    fake = _FakeRun(returncode=0)
    bugsjs_adapter.checkout(cases[0], "/tmp/bower-work", revision=revision, run_fn=fake)
    assert fake.calls[1]["argv"] == ["git", "checkout", expected_ref]


def test_bugsjs_checkout_rejects_unknown_revision(bugsjs_home: Path) -> None:
    cases = bugsjs_adapter.list_bugs("Bower", str(bugsjs_home))
    fake = _FakeRun()
    with pytest.raises(ValueError, match="revision"):
        bugsjs_adapter.checkout(
            cases[0], "/tmp/bower-work", revision="head", run_fn=fake
        )
    assert fake.calls == []


def test_bugsjs_checkout_false_when_clone_fails(bugsjs_home: Path) -> None:
    cases = bugsjs_adapter.list_bugs("Bower", str(bugsjs_home))
    fake = _FakeRun(returncode=1)
    assert bugsjs_adapter.checkout(cases[0], "/tmp/bower-work", run_fn=fake) is False
    assert len(fake.calls) == 1  # never reaches the checkout call


def test_bugsjs_ground_truth_filters_test_files(bugsjs_home: Path) -> None:
    cases = bugsjs_adapter.list_bugs("Bower", str(bugsjs_home))
    diff_text = """diff --git a/lib/core/resolvers/Resolver.js b/lib/core/resolvers/Resolver.js
--- a/lib/core/resolvers/Resolver.js
+++ b/lib/core/resolvers/Resolver.js
@@ -10,2 +10,3 @@
-old
+new
diff --git a/test/core/resolvers/Resolver.js b/test/core/resolvers/Resolver.js
--- a/test/core/resolvers/Resolver.js
+++ b/test/core/resolvers/Resolver.js
@@ -1,2 +1,2 @@
-old test
+new test
"""
    fake = _FakeRun(returncode=0, stdout=diff_text)
    hunks = bugsjs_adapter.ground_truth(cases[0], "/tmp/bower-work", run_fn=fake)
    assert len(hunks) == 1
    assert hunks[0].file == "lib/core/resolvers/Resolver.js"


def test_bugsjs_ground_truth_diffs_buggy_parent_against_fixed_tag(
    bugsjs_home: Path,
) -> None:
    cases = bugsjs_adapter.list_bugs("Bower", str(bugsjs_home))
    fake = _FakeRun(returncode=0, stdout="")
    bugsjs_adapter.ground_truth(cases[0], "/tmp/bower-work", run_fn=fake)
    assert fake.calls[0]["argv"] == [
        "git",
        "-c",
        "core.quotepath=off",
        "diff",
        "--no-color",
        "--no-ext-diff",
        "--src-prefix=a/",
        "--dst-prefix=b/",
        "tags/Bug-1^",
        "tags/Bug-1",
    ]


def test_bugsjs_ground_truth_keeps_new_side_ranges(bugsjs_home: Path) -> None:
    cases = bugsjs_adapter.list_bugs("Bower", str(bugsjs_home))
    diff_text = """diff --git a/lib/a.js b/lib/a.js
--- a/lib/a.js
+++ b/lib/a.js
@@ -10,2 +10,5 @@
-old
+new
"""
    fake = _FakeRun(returncode=0, stdout=diff_text)
    hunk = bugsjs_adapter.ground_truth(cases[0], "/tmp/bower-work", run_fn=fake)[0]
    assert (hunk.new_start, hunk.new_end, hunk.new_count) == (10, 14, 5)
    assert (hunk.old_start, hunk.old_end) == (10, 11)


def test_bugsjs_ground_truth_empty_on_git_failure(bugsjs_home: Path) -> None:
    cases = bugsjs_adapter.list_bugs("Bower", str(bugsjs_home))
    fake = _FakeRun(returncode=1)
    assert bugsjs_adapter.ground_truth(cases[0], "/tmp/bower-work", run_fn=fake) == []


def test_bugsjs_run_tests_no_package_json_short_circuits(
    bugsjs_home: Path, tmp_path: Path
) -> None:
    cases = bugsjs_adapter.list_bugs("Bower", str(bugsjs_home))
    fake = _SequencedFakeRun([])
    result = bugsjs_adapter.run_tests(cases[0], str(tmp_path), run_fn=fake)
    assert result == {
        "configured": False,
        "ran": False,
        "reproduced": False,
        "error": "no package.json",
    }
    assert fake.calls == []


def test_bugsjs_run_tests_uses_npm_ci_when_lockfile_present(
    bugsjs_home: Path, tmp_path: Path
) -> None:
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    (tmp_path / "package-lock.json").write_text("{}", encoding="utf-8")
    cases = bugsjs_adapter.list_bugs("Bower", str(bugsjs_home))
    fake = _SequencedFakeRun([(0, ""), (1, "")])
    result = bugsjs_adapter.run_tests(cases[0], str(tmp_path), run_fn=fake)
    assert fake.calls[0]["argv"] == ["npm", "ci"]
    assert fake.calls[1]["argv"] == ["npm", "test"]
    assert result == {
        "configured": True,
        "ran": True,
        "reproduced": True,
        "exit_code": 1,
    }


def test_bugsjs_run_tests_uses_npm_install_without_lockfile(
    bugsjs_home: Path, tmp_path: Path
) -> None:
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    cases = bugsjs_adapter.list_bugs("Bower", str(bugsjs_home))
    fake = _SequencedFakeRun([(0, ""), (0, "")])
    result = bugsjs_adapter.run_tests(cases[0], str(tmp_path), run_fn=fake)
    assert fake.calls[0]["argv"] == ["npm", "install"]
    assert result == {
        "configured": True,
        "ran": True,
        "reproduced": False,
        "exit_code": 0,
    }


def test_bugsjs_run_tests_install_failure_short_circuits(
    bugsjs_home: Path, tmp_path: Path
) -> None:
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    cases = bugsjs_adapter.list_bugs("Bower", str(bugsjs_home))
    fake = _SequencedFakeRun([(1, "")])
    result = bugsjs_adapter.run_tests(cases[0], str(tmp_path), run_fn=fake)
    assert result == {"configured": False, "ran": False, "reproduced": False}
    assert len(fake.calls) == 1  # `npm test` never runs after a failed install


# ---------------------------------------------------------------------------
# unified_diff_hunks: old-side and new-side ranges
# ---------------------------------------------------------------------------

_SOLE_FILE = "A.java"


def _single_hunk_diff(header: str, path: str = _SOLE_FILE) -> str:
    return f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n{header}\n"


def test_unified_diff_hunks_round_trips_old_and_new_ranges_on_lang_1_patch() -> None:
    diff_text = (_FIXTURES / "lang-1.src.patch").read_text(encoding="utf-8")
    (hunk,) = unified_diff_hunks(diff_text)
    # @@ -464,20 +464,11 @@
    assert (hunk.old_start, hunk.old_end) == (464, 483)
    assert (hunk.new_start, hunk.new_end, hunk.new_count) == (464, 474, 11)


def test_unified_diff_hunks_deletion_only_hunk_has_empty_new_range() -> None:
    (hunk,) = unified_diff_hunks(_single_hunk_diff("@@ -10,3 +9,0 @@"))
    assert hunk.new_count == 0
    assert hunk.new_end == hunk.new_start - 1
    assert (hunk.old_start, hunk.old_end) == (10, 12)


def test_unified_diff_hunks_addition_only_hunk_has_empty_old_range() -> None:
    (hunk,) = unified_diff_hunks(_single_hunk_diff("@@ -5,0 +6,2 @@"))
    assert hunk.old_end == hunk.old_start - 1
    assert (hunk.new_start, hunk.new_end, hunk.new_count) == (6, 7, 2)


def test_hunk_swapped_exchanges_sides_and_keeps_empty_range_rule() -> None:
    (hunk,) = unified_diff_hunks(_single_hunk_diff("@@ -10,0 +9,3 @@"))
    swapped = hunk.swapped()
    assert (swapped.old_start, swapped.old_end) == (9, 11)
    assert swapped.new_count == 0
    assert swapped.new_end == swapped.new_start - 1 == 9
    assert swapped.swapped() == hunk


def test_unified_diff_hunks_omitted_count_means_one_line_on_both_sides() -> None:
    (hunk,) = unified_diff_hunks(_single_hunk_diff("@@ -7 +9 @@"))
    assert (hunk.old_start, hunk.old_end) == (7, 7)
    assert (hunk.new_start, hunk.new_end, hunk.new_count) == (9, 9, 1)


def test_unified_diff_hunks_deleted_file_lends_no_path_to_next_file() -> None:
    deleted_b = (
        "diff --git a/B.java b/B.java\n"
        "deleted file mode 100644\n"
        "--- a/B.java\n"
        "+++ /dev/null\n"
        "@@ -1,2 +0,0 @@\n"
        "-gone\n"
        "-gone2\n"
    )
    diff_text = "".join(
        [
            _single_hunk_diff("@@ -5,0 +6,2 @@", "A.java"),
            deleted_b,
            _single_hunk_diff("@@ -20,2 +20,3 @@", "C.java"),
        ]
    )
    hunks = unified_diff_hunks(diff_text)
    assert [(h.file, h.old_start) for h in hunks] == [("A.java", 5), ("C.java", 20)]
    assert hunks[0].old_end == hunks[0].old_start - 1


@pytest.mark.parametrize(
    "header_path",
    ["../outside.java", "a/../../outside.java", "/etc/passwd", "a/b/.."],
    ids=["leading-dotdot", "inner-dotdot", "absolute", "trailing-dotdot"],
)
def test_unified_diff_hunks_drops_hunks_of_unsafe_header_paths(
    header_path: str,
) -> None:
    diff_text = f"--- a/x\n+++ b/{header_path}\n@@ -1,1 +1,1 @@\n"
    assert unified_diff_hunks(diff_text) == []


def test_unified_diff_hunks_unsafe_path_lends_no_path_to_next_hunk() -> None:
    diff_text = (
        _single_hunk_diff("@@ -1,1 +1,1 @@", "A.java")
        + "--- a/x\n+++ b/../evil.java\n@@ -9,1 +9,1 @@\n"
    )
    assert [h.file for h in unified_diff_hunks(diff_text)] == ["A.java"]


def test_hunk_to_dict_keeps_old_side_range_under_start_and_end_line() -> None:
    (hunk,) = unified_diff_hunks(_single_hunk_diff("@@ -464,20 +464,11 @@"))
    assert hunk.to_dict() == {
        "file": _SOLE_FILE,
        "start_line": 464,
        "end_line": 483,
        "new_start": 464,
        "new_end": 474,
        "new_count": 11,
    }


def test_hunk_to_dict_deletion_only_hunk_reports_empty_new_range() -> None:
    (hunk,) = unified_diff_hunks(_single_hunk_diff("@@ -10,3 +9,0 @@"))
    exported = hunk.to_dict()
    assert exported["new_count"] == 0
    assert exported["new_end"] == exported["new_start"] - 1
