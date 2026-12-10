"""Tests for the test-shape gate: scripts/test_audit.py --gate.

Each scenario builds a temp git repo that holds a copy of the audit script, so
the script's own repo root is the temp repo, then runs it as a subprocess and
reads the exit code and output. A branch is a commit on top of `origin/main`.
The subprocess runs the command line that scripts/ci-local.sh ships.
"""

from __future__ import annotations

import functools
import json
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from _audit_git_repo import SCRIPT, clean_env, git, init_repo, load_audit_module

from _repo_root import REPO_ROOT

CI_LOCAL = REPO_ROOT / "scripts" / "ci-local.sh"
PLUGIN_TESTS_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "plugin-tests.yml"
SUBPROCESS_TIMEOUT_SECONDS = 120
GATE_CHECK = "chk_test_shape"


SHIPPED_SCRIPT = "scripts/test_audit.py"
SHIPPED_COMMAND = ["python3", SHIPPED_SCRIPT]


@functools.cache
def shipped_gate_command() -> list[str]:
    """The words of the one command in ci-local.sh's `chk_test_shape` function.

    Read on first use, so a ci-local.sh that changes shape fails the tests that
    need it, not the import of this module.
    """
    script = CI_LOCAL.read_text(encoding="utf-8")
    opening = f"\n{GATE_CHECK}() {{\n"
    assert opening in script, f"{CI_LOCAL.name} defines no {GATE_CHECK} function"
    body = script.split(opening, 1)[1].split("\n}\n", 1)[0]
    code = [line for line in body.splitlines() if not line.lstrip().startswith("#")]
    words = shlex.split(" ".join(code))
    assert words[: len(SHIPPED_COMMAND)] == SHIPPED_COMMAND, (
        f"{GATE_CHECK} in {CI_LOCAL.name} runs {words}, "
        f"not a command that starts with {SHIPPED_COMMAND}"
    )
    return words


def shipped_gate_args() -> list[str]:
    """The arguments ci-local.sh passes to the audit script."""
    return shipped_gate_command()[len(SHIPPED_COMMAND) :]


DEFAULT_TEST_DIRS = load_audit_module().DEFAULT_DIRS
EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2
ALL_CLEAR = "test-shape gate: no new or changed unmarked prose pin or trivial assert\n"

PIN_TEMPLATE = """\
def test_{name}():
    text = Path("SKILL.md").read_text(encoding="utf-8")
    assert "{phrase}" in text
"""
VALID_MARKER = "# contract-pin: path: plugins/x.md\n"
TRIVIAL_SOURCE = "def test_len_is_callable():\n    assert callable(len)\n"
BEHAVIOR_SOURCE = "def test_sum_adds():\n    assert 1 + 1 == 2\n"

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
SUITE_DIR = "tests/repo"
SUITE_FILE = f"{SUITE_DIR}/test_x.py"
MOVED_FILE = "tests/hooks/test_x.py"


def prose_pin_source(name: str, phrase: str = "old phrase", marker: str = "") -> str:
    return marker + PIN_TEMPLATE.format(name=name, phrase=phrase)


CLASS_PIN_TEMPLATE = """\
class {cls}:
{marker}    def test_x(self):
        text = Path("SKILL.md").read_text(encoding="utf-8")
        assert "{phrase}" in text
"""


def method_pin_source(cls: str, phrase: str = "old phrase", marker: str = "") -> str:
    """A prose-pin `test_x` method in class `cls`; the marker sits one level in."""
    indented = "".join(f"    {line}\n" for line in marker.splitlines())
    return CLASS_PIN_TEMPLATE.format(cls=cls, phrase=phrase, marker=indented)


class Repo:
    """A temp repo with a copy of the audit script; `main` is its origin/main."""

    def __init__(self, path: Path):
        self.path = init_repo(path)
        scripts = path / "scripts"
        scripts.mkdir()
        shutil.copy(SCRIPT, scripts / SCRIPT.name)
        (scripts / "test_audit_allowlist.json").write_text(
            json.dumps({"entries": []}), encoding="utf-8"
        )
        for directory in DEFAULT_TEST_DIRS:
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

    def start_from_unrelated_history(self) -> None:
        """Make origin/main a parentless commit that shares no history with HEAD."""
        self.commit({"README.md": "base\n"}, "test: base")
        orphan = git(self.path, "commit-tree", EMPTY_TREE, "-m", "chore: unrelated")
        self.set_origin_main(orphan)

    def advance_origin_main(self, files: dict[str, str | None], subject: str) -> None:
        """Commit `files` on a side line from HEAD, make it origin/main, then come back.

        The branch checked out before the call keeps its history, so it is no
        longer based on the tip of origin/main.
        """
        branch = git(self.path, "symbolic-ref", "--short", "HEAD")
        git(self.path, "checkout", "-q", "-b", "main-line")
        self.set_origin_main(self.commit(files, subject))
        git(self.path, "checkout", "-q", branch)

    def run_gate(self, *args: str) -> subprocess.CompletedProcess:
        """Run the audit script; with no arguments, the ones ci-local.sh ships."""
        return subprocess.run(
            [sys.executable, SHIPPED_SCRIPT, *(args or shipped_gate_args())],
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


def names_test(result: subprocess.CompletedProcess, test_name: str) -> bool:
    return f"::{test_name}:" in result.stderr


def outcome(result: subprocess.CompletedProcess) -> tuple[int, str, str]:
    return result.returncode, result.stdout, result.stderr


CLEAR = (EXIT_OK, ALL_CLEAR, "")


# --- the gate finds new low-value tests ---------------------------------------


def test_a_diff_that_adds_unmarked_prose_pins_fails_and_names_only_those_tests(repo):
    repo.start_from({"README.md": "base\n"})
    repo.commit(
        {
            SUITE_FILE: prose_pin_source("first_unmarked")
            + "\n\n"
            + prose_pin_source("second_unmarked")
            + "\n\n"
            + prose_pin_source("marked_one", marker=VALID_MARKER)
        },
        "test: add pins",
    )
    result = repo.run_gate()
    assert (
        result.returncode,
        names_test(result, "test_first_unmarked"),
        names_test(result, "test_second_unmarked"),
        names_test(result, "test_marked_one"),
    ) == (EXIT_FINDINGS, True, True, False)


TRIVIAL_ASSERTS = {
    "callable": "callable(len)",
    "isinstance": "isinstance(len, object)",
    "is-not-none": "len is not None",
}


@pytest.mark.parametrize("assertion", TRIVIAL_ASSERTS.values(), ids=TRIVIAL_ASSERTS)
def test_a_diff_that_adds_a_trivial_assert_fails_and_names_the_test(repo, assertion):
    repo.start_from({"README.md": "base\n"})
    repo.commit(
        {SUITE_FILE: f"def test_trivial():\n    assert {assertion}\n"},
        "test: add trivial assert",
    )
    result = repo.run_gate()
    assert (result.returncode, names_test(result, "test_trivial")) == (
        EXIT_FINDINGS,
        True,
    )


def test_a_trivial_assert_with_a_valid_marker_still_fails(repo):
    repo.start_from({"README.md": "base\n"})
    repo.commit({SUITE_FILE: VALID_MARKER + TRIVIAL_SOURCE}, "test: add marked trivial")
    result = repo.run_gate()
    assert (result.returncode, names_test(result, "test_len_is_callable")) == (
        EXIT_FINDINGS,
        True,
    )


def test_a_new_prose_pin_with_a_valid_fix_marker_fails_and_asks_for_a_structural_category(
    repo,
):
    fix_sha = repo.commit({"README.md": "seed\n"}, "fix: guard branch")
    repo.start_from({"README.md": "base\n"})
    repo.commit(
        {
            SUITE_FILE: prose_pin_source(
                "new_pin", marker=f"# contract-pin: fix:{fix_sha}\n"
            )
        },
        "test: add fix-marked pin",
    )
    result = repo.run_gate()
    assert (
        result.returncode,
        names_test(result, "test_new_pin"),
        "a new test needs a structural category" in result.stderr,
    ) == (EXIT_FINDINGS, True, True)


# --- old tests are not blocked unless they change ------------------------------

OLD_PIN_FILE = prose_pin_source("old_pin") + "\n\n" + BEHAVIOR_SOURCE


def test_an_old_prose_pin_in_an_edited_file_does_not_block(repo):
    repo.start_from({SUITE_FILE: OLD_PIN_FILE})
    repo.commit(
        {SUITE_FILE: OLD_PIN_FILE.replace("1 + 1 == 2", "2 + 2 == 4")}, "test: edit"
    )
    assert outcome(repo.run_gate()) == CLEAR


def test_an_old_prose_pin_that_moves_within_its_file_does_not_block(repo):
    repo.start_from({SUITE_FILE: OLD_PIN_FILE})
    repo.commit(
        {SUITE_FILE: BEHAVIOR_SOURCE + "\n\n" + prose_pin_source("old_pin")},
        "test: reorder",
    )
    assert outcome(repo.run_gate()) == CLEAR


def test_changing_the_assert_of_an_old_prose_pin_brings_it_under_the_gate(repo):
    repo.start_from({SUITE_FILE: OLD_PIN_FILE})
    repo.commit(
        {SUITE_FILE: OLD_PIN_FILE.replace("old phrase", "other phrase")}, "test: edit"
    )
    result = repo.run_gate()
    assert (result.returncode, names_test(result, "test_old_pin")) == (
        EXIT_FINDINGS,
        True,
    )


@pytest.mark.parametrize(
    "replacement_marker",
    ["", "# contract-pin: important: keep\n"],
    ids=["deleted", "replaced-by-an-invalid-one"],
)
def test_removing_or_invalidating_the_marker_of_an_old_prose_pin_brings_it_under_the_gate(
    repo, replacement_marker
):
    repo.start_from({SUITE_FILE: prose_pin_source("old_pin", marker=VALID_MARKER)})
    repo.commit(
        {SUITE_FILE: prose_pin_source("old_pin", marker=replacement_marker)},
        "test: drop marker",
    )
    result = repo.run_gate()
    assert (result.returncode, names_test(result, "test_old_pin")) == (
        EXIT_FINDINGS,
        True,
    )


def test_adding_a_marker_to_an_old_prose_pin_does_not_block(repo):
    repo.start_from({SUITE_FILE: prose_pin_source("old_pin")})
    repo.commit(
        {SUITE_FILE: prose_pin_source("old_pin", marker=VALID_MARKER)}, "test: mark pin"
    )
    assert outcome(repo.run_gate()) == CLEAR


def test_editing_an_old_prose_pin_that_has_a_valid_fix_marker_does_not_block(repo):
    fix_sha = repo.commit({"README.md": "seed\n"}, "fix: guard branch")
    marker = f"# contract-pin: fix:{fix_sha}\n"
    repo.start_from({SUITE_FILE: prose_pin_source("old_pin", marker=marker)})
    repo.commit(
        {SUITE_FILE: prose_pin_source("old_pin", phrase="other phrase", marker=marker)},
        "test: edit",
    )
    assert outcome(repo.run_gate()) == CLEAR


MOVED_FILES = [MOVED_FILE, "tests/hooks/sub/test_x.py"]


@pytest.mark.parametrize("destination", MOVED_FILES)
def test_renaming_the_file_of_an_old_prose_pin_with_no_edit_does_not_block(
    repo, destination
):
    repo.start_from({SUITE_FILE: prose_pin_source("old_pin")})
    repo.rename(SUITE_FILE, destination)
    assert outcome(repo.run_gate()) == CLEAR


@pytest.mark.parametrize("destination", MOVED_FILES)
def test_renaming_the_file_of_an_old_prose_pin_with_an_edit_elsewhere_does_not_block(
    repo, destination
):
    repo.start_from({SUITE_FILE: OLD_PIN_FILE})
    repo.rename(SUITE_FILE, destination)
    repo.commit(
        {destination: OLD_PIN_FILE.replace("1 + 1 == 2", "2 + 2 == 4")}, "test: edit"
    )
    assert outcome(repo.run_gate()) == CLEAR


def test_changing_only_whitespace_or_comments_inside_an_old_prose_pin_does_not_block(
    repo,
):
    repo.start_from({SUITE_FILE: prose_pin_source("old_pin")})
    reformatted = prose_pin_source("old_pin").replace(
        "    assert", "\n    # note\n    assert  "
    )
    repo.commit({SUITE_FILE: reformatted}, "style: reformat")
    assert outcome(repo.run_gate()) == CLEAR


# --- identity is the qualified name -------------------------------------------


def test_a_new_method_beside_a_same_named_method_of_another_class_is_new(repo):
    fix_sha = repo.commit({"README.md": "seed\n"}, "fix: guard branch")
    repo.start_from({SUITE_FILE: method_pin_source("TestA")})
    repo.commit(
        {
            SUITE_FILE: method_pin_source("TestA")
            + "\n\n"
            + method_pin_source("TestB", marker=f"# contract-pin: fix:{fix_sha}\n")
        },
        "test: add a same-named method",
    )
    result = repo.run_gate()
    assert (
        result.returncode,
        "a new test needs a structural category" in result.stderr,
    ) == (EXIT_FINDINGS, True)


def test_a_changed_method_cannot_match_the_identical_body_of_a_same_named_sibling(
    repo,
):
    repo.start_from(
        {
            SUITE_FILE: method_pin_source("TestA", phrase="one")
            + "\n\n"
            + method_pin_source("TestB", phrase="two")
        }
    )
    repo.commit(
        {
            SUITE_FILE: method_pin_source("TestA", phrase="one")
            + "\n\n"
            + method_pin_source("TestB", phrase="one")
        },
        "test: change one method to match its sibling",
    )
    result = repo.run_gate()
    assert (result.returncode, names_test(result, "test_x")) == (EXIT_FINDINGS, True)


# --- a base file that does not parse -------------------------------------------

UNPARSABLE_SOURCE = "def test_broken(:\n    pass\n"


@pytest.mark.parametrize(
    "branch_change",
    [
        {SUITE_FILE: None, "tests/hooks/test_y.py": BEHAVIOR_SOURCE},
        {SUITE_FILE: BEHAVIOR_SOURCE},
        {"tests/hooks/test_y.py": BEHAVIOR_SOURCE},
    ],
    ids=["deleted", "fixed", "left-alone"],
)
def test_a_base_file_that_does_not_parse_does_not_fail_the_gate(repo, branch_change):
    repo.start_from({SUITE_FILE: UNPARSABLE_SOURCE})
    repo.commit(branch_change, "test: change the suite")
    assert outcome(repo.run_gate()) == CLEAR


# --- a test moved to another file ----------------------------------------------


def moved_pin_repo(repo, marker: str) -> None:
    """A pin leaves SUITE_FILE for MOVED_FILE; the old file stays, so git sees no rename."""
    repo.start_from(
        {
            SUITE_FILE: prose_pin_source("moved_pin", marker=marker)
            + "\n\n"
            + BEHAVIOR_SOURCE
        }
    )
    repo.commit(
        {
            SUITE_FILE: BEHAVIOR_SOURCE,
            MOVED_FILE: prose_pin_source("moved_pin", marker=marker),
        },
        "test: move the pin to another file",
    )


def test_a_pin_moved_to_another_file_keeps_its_valid_fix_marker(repo):
    fix_sha = repo.commit({"README.md": "seed\n"}, "fix: guard branch")
    moved_pin_repo(repo, f"# contract-pin: fix:{fix_sha}\n")
    assert outcome(repo.run_gate()) == CLEAR


def test_a_pin_moved_to_another_file_without_a_marker_is_still_blocked(repo):
    moved_pin_repo(repo, "")
    result = repo.run_gate()
    assert (result.returncode, names_test(result, "test_moved_pin")) == (
        EXIT_FINDINGS,
        True,
    )


# --- --glob in the changed-since mode ------------------------------------------

GLOB_TARGETS = {
    "outside-the-dir": "tests/hooks/test_old.py",
    "in-a-fixtures-dir": "tests/repo/fixtures/test_old.py",
    "not-named-as-a-test-file": "tests/repo/old_cases.py",
}


@pytest.mark.parametrize("target", GLOB_TARGETS.values(), ids=GLOB_TARGETS)
def test_a_glob_match_the_reference_does_not_list_is_not_audited_as_all_new(
    repo, target
):
    repo.start_from({target: prose_pin_source("old_pin"), "README.md": "base\n"})
    repo.commit({"README.md": "changed\n"}, "docs: edit")
    result = repo.run_gate(
        "--dir", SUITE_DIR, "--glob", target, "--changed-since", "origin/main", "--gate"
    )
    assert outcome(result) == CLEAR


# --- a branch behind main -----------------------------------------------------

MAIN_CHANGES = {
    "marks-the-pin": {SUITE_FILE: prose_pin_source("old_pin", marker=VALID_MARKER)},
    "deletes-the-pin": {SUITE_FILE: BEHAVIOR_SOURCE},
}


@pytest.mark.parametrize("main_change", MAIN_CHANGES.values(), ids=MAIN_CHANGES)
def test_a_branch_not_rebased_onto_main_is_not_blocked_by_what_main_did_to_an_old_pin(
    repo, main_change
):
    repo.start_from({SUITE_FILE: prose_pin_source("old_pin")})
    repo.advance_origin_main(main_change, "test: change the pin on main")
    repo.commit({"tests/hooks/test_y.py": BEHAVIOR_SOURCE}, "test: add behavior")
    assert outcome(repo.run_gate()) == CLEAR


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
            SUITE_FILE: prose_pin_source(
                "bad_marker", marker="# contract-pin: important: keep\n"
            )
            + "\n\n"
            + prose_pin_source("no_marker")
            + "\n\n"
            + "def test_trivial():\n    assert callable(len)\n"
        },
        "test: add low-value tests",
    )
    assert repo.run_gate().stderr == FINDING_TEXT


def test_a_rejected_marker_names_the_reason_the_allowed_categories_and_the_doc(repo):
    repo.start_from({"README.md": "base\n"})
    repo.commit(
        {
            SUITE_FILE: prose_pin_source(
                "bad_marker", marker="# contract-pin: important: keep\n"
            )
        },
        "test: add pin",
    )
    result = repo.run_gate()
    assert (
        result.returncode,
        "unknown category" in result.stderr,
        all(
            category in result.stderr
            for category in ("frontmatter", "allowed-tools", "path", "fix:<sha>")
        ),
        "docs/test-shape-audit.md" in result.stderr,
    ) == (EXIT_FINDINGS, True, True, True)


MARKER_REASONS = {
    "empty-detail": ("# contract-pin: path:\n", "marker category 'path' has no detail"),
    "unknown-sha": ("# contract-pin: fix:abcdef1\n", "fix commit abcdef1 not found"),
    "non-fix-subject": (
        "# contract-pin: fix:{seed}\n",
        "does not start with fix",
    ),
}


@pytest.mark.parametrize(
    ("marker", "reason"), MARKER_REASONS.values(), ids=MARKER_REASONS
)
def test_an_edited_old_prose_pin_with_a_rejected_marker_fails_and_names_the_reason(
    repo, marker, reason
):
    seed = repo.commit({"README.md": "seed\n"}, "chore: seed")
    marker = marker.format(seed=seed)
    repo.start_from({SUITE_FILE: prose_pin_source("old_pin", marker=marker)})
    repo.commit(
        {SUITE_FILE: prose_pin_source("old_pin", phrase="other phrase", marker=marker)},
        "test: edit",
    )
    result = repo.run_gate()
    assert (
        result.returncode,
        names_test(result, "test_old_pin"),
        reason in result.stderr,
    ) == (
        EXIT_FINDINGS,
        True,
        True,
    )


# --- the base ref ---------------------------------------------------------------


def test_a_checkout_without_origin_main_fails_with_a_message_to_fetch_it(repo):
    repo.commit({SUITE_FILE: prose_pin_source("new_pin")}, "test: add pin")
    result = repo.run_gate()
    assert (
        result.returncode,
        "git fetch origin main" in result.stderr,
        result.stdout,
    ) == (EXIT_USAGE, True, "")


# --- usage errors ---------------------------------------------------------------

USAGE_ERRORS = {
    "gate-with-another-ref": (
        ["--gate", "--changed-since", "HEAD"],
        "--gate compares against origin/main",
    ),
    "gate-with-deleted-since": (
        ["--gate", "--deleted-since", "origin/main"],
        "--deleted-since and --gate cannot be combined",
    ),
    "changed-since-with-deleted-since": (
        ["--changed-since", "origin/main", "--deleted-since", "origin/main"],
        "--deleted-since and --changed-since cannot be combined",
    ),
    "gate-with-a-glob-and-no-dir": (
        ["--gate", "--glob", SUITE_FILE],
        "--gate needs --dir",
    ),
    "changed-since-with-a-glob-and-no-dir": (
        ["--changed-since", "origin/main", "--glob", SUITE_FILE],
        "--changed-since needs --dir",
    ),
}


@pytest.mark.parametrize(("args", "reason"), USAGE_ERRORS.values(), ids=USAGE_ERRORS)
def test_a_misused_comparison_flag_exits_2_names_the_reason_and_prints_nothing_on_stdout(
    repo, args, reason
):
    repo.start_from({"README.md": "base\n"})
    result = repo.run_gate(*args)
    assert (result.returncode, result.stdout, reason in result.stderr) == (
        EXIT_USAGE,
        "",
        True,
    )


def test_the_gate_given_origin_main_as_its_ref_is_the_gate(repo):
    repo.start_from({"README.md": "base\n"})
    repo.commit({SUITE_FILE: prose_pin_source("new_pin")}, "test: add pin")
    result = repo.run_gate("--gate", "--changed-since", "origin/main")
    assert (result.returncode, names_test(result, "test_new_pin")) == (
        EXIT_FINDINGS,
        True,
    )


def test_an_origin_main_that_shares_no_commit_with_head_fails_with_a_message_to_unshallow(
    repo,
):
    repo.start_from_unrelated_history()
    repo.commit({SUITE_FILE: prose_pin_source("new_pin")}, "test: add pin")
    result = repo.run_gate()
    assert (
        result.returncode,
        "git fetch --unshallow" in result.stderr,
        result.stdout,
    ) == (EXIT_USAGE, True, "")


# --- the gate's two exits -------------------------------------------------------


def test_the_gate_exits_1_when_a_new_prose_pin_is_unmarked(repo):
    repo.start_from({"README.md": "base\n"})
    repo.commit({SUITE_FILE: prose_pin_source("new_pin")}, "test: add pin")
    assert repo.run_gate().returncode == EXIT_FINDINGS


def test_the_gate_exits_zero_when_every_new_test_is_behavior_or_marked(repo):
    repo.start_from({"README.md": "base\n"})
    repo.commit(
        {
            SUITE_FILE: BEHAVIOR_SOURCE
            + "\n\n"
            + prose_pin_source("marked_pin", marker=VALID_MARKER)
        },
        "test: add tests",
    )
    assert outcome(repo.run_gate()) == CLEAR


# --- wiring -----------------------------------------------------------------------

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


def test_the_gate_function_runs_the_audit_with_the_gate_flag_alone():
    assert shipped_gate_command() == [*SHIPPED_COMMAND, "--gate"]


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
