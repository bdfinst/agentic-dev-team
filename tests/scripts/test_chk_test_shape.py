"""Tests for the test-shape gate: scripts/test_audit.py --changed-since --gate.

Each scenario builds a temp git repo that holds a copy of the audit script, so
the script's own repo root is the temp repo, then runs it as a subprocess and
reads the exit code and stderr. A branch is a commit on top of `origin/main`.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from _repo_root import REPO_ROOT

SCRIPT = REPO_ROOT / "scripts" / "test_audit.py"
CI_LOCAL = REPO_ROOT / "scripts" / "ci-local.sh"
PLUGIN_TESTS_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "plugin-tests.yml"
SUBPROCESS_TIMEOUT_SECONDS = 120


def default_test_dirs() -> tuple[str, ...]:
    """DEFAULT_DIRS of the audit script, which the gate needs to exist in full."""
    spec = importlib.util.spec_from_file_location("test_audit_dirs", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.DEFAULT_DIRS


GATE_ARGS = ["--changed-since", "origin/main", "--gate"]
EXIT_PASS = 0
EXIT_FINDINGS = 1
EXIT_ENVIRONMENT = 2

PIN_TEMPLATE = """\
def test_{name}():
    text = Path("SKILL.md").read_text(encoding="utf-8")
    assert "{phrase}" in text
"""
MARKER = "# contract-pin: path: plugins/x.md\n"
TRIVIAL_SOURCE = "def test_len_is_callable():\n    assert callable(len)\n"
BEHAVIOR_SOURCE = "def test_sum_adds():\n    assert 1 + 1 == 2\n"

SUITE_DIR = "tests/repo"
SUITE_FILE = f"{SUITE_DIR}/test_x.py"
MOVED_FILE = "tests/hooks/test_x.py"


def pin(name: str, phrase: str = "old phrase", marker: str = "") -> str:
    return marker + PIN_TEMPLATE.format(name=name, phrase=phrase)


def clean_env() -> dict[str, str]:
    """Hooks export GIT_DIR and friends; they would redirect the temp repo's git."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-c", "commit.gpgsign=false", *args],
        check=True,
        capture_output=True,
        text=True,
        cwd=repo,
        env=clean_env(),
        timeout=SUBPROCESS_TIMEOUT_SECONDS,
    )
    return result.stdout.strip()


class Repo:
    """A temp repo with a copy of the audit script; `main` is its origin/main."""

    def __init__(self, path: Path):
        self.path = path
        path.mkdir()
        git(path, "init", "-q")
        git(path, "config", "user.email", "gate@example.com")
        git(path, "config", "user.name", "Gate")
        scripts = path / "scripts"
        scripts.mkdir()
        shutil.copy(SCRIPT, scripts / SCRIPT.name)
        (scripts / "test_audit_allowlist.json").write_text(
            json.dumps({"entries": []}), encoding="utf-8"
        )
        for directory in default_test_dirs():
            (path / directory).mkdir(parents=True)
            (path / directory / "__init__.py").write_text("", encoding="utf-8")

    def commit(self, files: dict[str, str | None], subject: str) -> str:
        """Write `files` (None deletes), commit, and return the new sha."""
        for relative, content in files.items():
            target = self.path / relative
            if content is None:
                target.unlink()
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        git(self.path, "add", "-A")
        git(self.path, "commit", "-q", "--allow-empty", "-m", subject)
        return git(self.path, "rev-parse", "HEAD")

    def rename(self, old: str, new: str) -> None:
        (self.path / new).parent.mkdir(parents=True, exist_ok=True)
        git(self.path, "mv", old, new)
        git(self.path, "commit", "-q", "-m", "refactor: move test")

    def set_origin_main(self, sha: str) -> None:
        git(self.path, "update-ref", "refs/remotes/origin/main", sha)

    def start_from(self, files: dict[str, str | None]) -> None:
        """Commit `files` and make that commit origin/main."""
        self.set_origin_main(self.commit(files, "test: base"))

    def gate(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "scripts/test_audit.py", *(args or GATE_ARGS)],
            check=False,
            capture_output=True,
            text=True,
            cwd=self.path,
            env=clean_env(),
            timeout=SUBPROCESS_TIMEOUT_SECONDS,
        )


@pytest.fixture
def repo(tmp_path) -> Repo:
    return Repo(tmp_path / "repo")


def named(result: subprocess.CompletedProcess, test_name: str) -> bool:
    return f"::test_{test_name}:" in result.stderr


# --- the gate finds new low-value tests ---------------------------------------


def test_a_diff_that_adds_unmarked_prose_pins_fails_and_names_only_those_tests(repo):
    repo.start_from({"README.md": "base\n"})
    repo.commit(
        {
            SUITE_FILE: pin("first_unmarked")
            + "\n\n"
            + pin("second_unmarked")
            + "\n\n"
            + pin("marked_one", marker=MARKER)
        },
        "test: add pins",
    )
    result = repo.gate()
    assert (
        result.returncode,
        named(result, "first_unmarked"),
        named(result, "second_unmarked"),
        named(result, "marked_one"),
    ) == (EXIT_FINDINGS, True, True, False)


def test_a_diff_that_adds_a_trivial_assert_fails_and_names_the_test(repo):
    repo.start_from({"README.md": "base\n"})
    repo.commit({SUITE_FILE: TRIVIAL_SOURCE}, "test: add trivial assert")
    result = repo.gate()
    assert (result.returncode, named(result, "len_is_callable")) == (
        EXIT_FINDINGS,
        True,
    )


# --- old tests are not blocked unless they change ------------------------------

OLD_PIN_FILE = pin("old_pin") + "\n\n" + BEHAVIOR_SOURCE


def test_an_old_prose_pin_in_an_edited_file_does_not_block(repo):
    repo.start_from({SUITE_FILE: OLD_PIN_FILE})
    repo.commit(
        {SUITE_FILE: OLD_PIN_FILE.replace("1 + 1 == 2", "2 + 2 == 4")}, "test: edit"
    )
    assert repo.gate().returncode == EXIT_PASS


def test_an_old_prose_pin_that_moves_within_its_file_does_not_block(repo):
    repo.start_from({SUITE_FILE: OLD_PIN_FILE})
    repo.commit(
        {SUITE_FILE: BEHAVIOR_SOURCE + "\n\n" + pin("old_pin")}, "test: reorder"
    )
    assert repo.gate().returncode == EXIT_PASS


def test_changing_the_assert_of_an_old_prose_pin_brings_it_under_the_gate(repo):
    repo.start_from({SUITE_FILE: OLD_PIN_FILE})
    repo.commit(
        {SUITE_FILE: OLD_PIN_FILE.replace("old phrase", "other phrase")}, "test: edit"
    )
    result = repo.gate()
    assert (result.returncode, named(result, "old_pin")) == (EXIT_FINDINGS, True)


@pytest.mark.parametrize(
    "replacement_marker",
    ["", "# contract-pin: important: keep\n"],
    ids=["deleted", "replaced-by-an-invalid-one"],
)
def test_removing_or_invalidating_the_marker_of_an_old_prose_pin_brings_it_under_the_gate(
    repo, replacement_marker
):
    repo.start_from({SUITE_FILE: pin("old_pin", marker=MARKER)})
    repo.commit(
        {SUITE_FILE: pin("old_pin", marker=replacement_marker)}, "test: drop marker"
    )
    result = repo.gate()
    assert (result.returncode, named(result, "old_pin")) == (EXIT_FINDINGS, True)


def test_adding_a_marker_to_an_old_prose_pin_does_not_block(repo):
    repo.start_from({SUITE_FILE: pin("old_pin")})
    repo.commit({SUITE_FILE: pin("old_pin", marker=MARKER)}, "test: mark pin")
    assert repo.gate().returncode == EXIT_PASS


def test_renaming_the_file_of_an_old_prose_pin_with_no_edit_does_not_block(repo):
    repo.start_from({SUITE_FILE: pin("old_pin")})
    repo.rename(SUITE_FILE, MOVED_FILE)
    assert repo.gate().returncode == EXIT_PASS


def test_renaming_the_file_of_an_old_prose_pin_with_an_edit_elsewhere_does_not_block(
    repo,
):
    repo.start_from({SUITE_FILE: OLD_PIN_FILE})
    repo.rename(SUITE_FILE, MOVED_FILE)
    repo.commit(
        {MOVED_FILE: OLD_PIN_FILE.replace("1 + 1 == 2", "2 + 2 == 4")}, "test: edit"
    )
    assert repo.gate().returncode == EXIT_PASS


def test_changing_only_whitespace_inside_an_old_prose_pin_does_not_block(repo):
    repo.start_from({SUITE_FILE: pin("old_pin")})
    reformatted = pin("old_pin").replace("    assert", "\n    # note\n    assert  ")
    repo.commit({SUITE_FILE: reformatted}, "style: reformat")
    assert repo.gate().returncode == EXIT_PASS


# --- the finding text ----------------------------------------------------------

FINDING_TEXT = """\
test_audit: tests/repo/test_x.py::test_bad_marker: prose pin with a rejected contract-pin marker (unknown category 'important')
test_audit: tests/repo/test_x.py::test_no_marker: unmarked prose pin: every assert only checks that text appears in a markdown file
test_audit: tests/repo/test_x.py::test_trivial: trivial assert: every assert only checks callable, isinstance, or is not None
test_audit: Fix each test one of three ways:
  delete   remove the test
  rewrite  assert a parsed field, path, command, or schema value, not prose
  mark     (prose pins only) add '# contract-pin: <category>: <detail>' on the line
           above the def; allowed categories: allowed-tools, anchor, command, frontmatter, path, schema-field, fix:<sha>
See docs/test-shape-audit.md
"""


def test_the_gate_prints_each_finding_with_its_reason_and_the_three_fixes(repo):
    repo.start_from({"README.md": "base\n"})
    repo.commit(
        {
            SUITE_FILE: pin("bad_marker", marker="# contract-pin: important: keep\n")
            + "\n\n"
            + pin("no_marker")
            + "\n\n"
            + "def test_trivial():\n    assert callable(len)\n"
        },
        "test: add low-value tests",
    )
    assert repo.gate().stderr == FINDING_TEXT


def test_a_rejected_marker_names_the_reason_the_allowed_categories_and_the_doc(repo):
    repo.start_from({"README.md": "base\n"})
    repo.commit(
        {SUITE_FILE: pin("bad_marker", marker="# contract-pin: important: keep\n")},
        "test: add pin",
    )
    result = repo.gate()
    assert (
        result.returncode,
        "unknown category" in result.stderr,
        all(
            category in result.stderr
            for category in ("frontmatter", "allowed-tools", "path", "fix:<sha>")
        ),
        "docs/test-shape-audit.md" in result.stderr,
    ) == (EXIT_FINDINGS, True, True, True)


# --- the base ref ---------------------------------------------------------------


def test_a_checkout_without_origin_main_fails_with_a_message_to_fetch_it(repo):
    repo.commit({SUITE_FILE: pin("new_pin")}, "test: add pin")
    result = repo.gate()
    assert (
        result.returncode,
        "git fetch origin main" in result.stderr,
        result.stdout,
    ) == (EXIT_ENVIRONMENT, True, "")


# --- the gate's two exits -------------------------------------------------------


def test_the_gate_exits_non_zero_when_a_new_prose_pin_is_unmarked(repo):
    repo.start_from({"README.md": "base\n"})
    repo.commit({SUITE_FILE: pin("new_pin")}, "test: add pin")
    assert repo.gate().returncode != EXIT_PASS


def test_the_gate_exits_zero_when_every_new_test_is_behavior_or_marked(repo):
    repo.start_from({"README.md": "base\n"})
    repo.commit(
        {SUITE_FILE: BEHAVIOR_SOURCE + "\n\n" + pin("marked_pin", marker=MARKER)},
        "test: add tests",
    )
    assert repo.gate().returncode == EXIT_PASS


# --- wiring -----------------------------------------------------------------------

GATE_CHECK = "chk_test_shape"
SHELL_TESTS_JOB = "shell-tests"
ONLY_FLAG = "--only="


def ci_local_checks() -> list[str]:
    """The function names of ci-local.sh's CHECKS array, in order."""
    body = CI_LOCAL.read_text(encoding="utf-8").split("\nCHECKS=(", 1)[1]
    entries = re.findall(r'^\s*"[^"]*::(\w+)"', body.split("\n)\n", 1)[0], re.MULTILINE)
    return entries


def workflow_job(name: str) -> dict:
    workflow = yaml.safe_load(PLUGIN_TESTS_WORKFLOW.read_text(encoding="utf-8"))
    return workflow["jobs"][name]


def only_lists(job: dict) -> list[list[str]]:
    """The check names of each `--only=` list in the job's run steps."""
    commands = [step["run"] for step in job["steps"] if "run" in step]
    return [
        found.split(",")
        for command in commands
        for found in re.findall(rf"{ONLY_FLAG}(\S+)", command)
    ]


def test_the_gate_is_a_ci_local_check_and_a_function_it_defines():
    script = CI_LOCAL.read_text(encoding="utf-8")
    assert (GATE_CHECK in ci_local_checks(), f"\n{GATE_CHECK}() {{" in script) == (
        True,
        True,
    )


def test_the_gate_runs_in_the_shell_tests_job_that_fetches_full_history():
    job = workflow_job(SHELL_TESTS_JOB)
    fetch_depths = [
        step.get("with", {}).get("fetch-depth")
        for step in job["steps"]
        if str(step.get("uses", "")).startswith("actions/checkout")
    ]
    assert (
        any(GATE_CHECK in names for names in only_lists(job)),
        fetch_depths,
    ) == (True, [0])
