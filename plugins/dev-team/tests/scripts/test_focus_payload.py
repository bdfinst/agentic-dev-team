"""Behavior tests for skills/code-review/scripts/focus_payload.py.

CLI behavior (opt-in, scope, base, fence, usage errors) runs the script as a
subprocess against real git repositories. Failure modes that cannot be
provoked from a repository (non-JSON output, timeout, start failure, the size
cap) call `build_payload` in-process with a stub runner.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_SCRIPTS_DIR = (
    _REPO_ROOT / "plugins" / "dev-team" / "skills" / "code-review" / "scripts"
)
_SCRIPT = _SCRIPTS_DIR / "focus_payload.py"
_CHANGE_FOCUS = _SCRIPTS_DIR / "change_focus.py"
_TESTS_LIB = _REPO_ROOT / "plugins" / "dev-team" / "tests" / "lib"
sys.path.insert(0, str(_SCRIPTS_DIR))
sys.path.insert(0, str(_TESTS_LIB))

import focus_payload
from hermetic import hermetic_git_env  # type: ignore[import-not-found]

EXIT_OK = 0
EXIT_USAGE = 2
RUN_TIMEOUT_SECONDS = 60
GIT_ENV = hermetic_git_env()
ENV_VAR = focus_payload.ENV_VAR
ENV_ON = {ENV_VAR: focus_payload.ENV_ENABLED_VALUE}
MISSING_REF = "no-such-ref"

PRICING_WITH_GUARD = (
    "def apply_discount(total, rate):\n"
    "    if total < 0:\n"
    '        raise ValueError("negative total")\n'
    "    return total * (1 - rate)\n"
)
PRICING_WITHOUT_GUARD = (
    "def apply_discount(total, rate):\n    return total * (1 - rate)\n"
)
FIVE_BACKTICKS = "`" * 5
FENCE_RE = re.compile(r"^`{3,}$")


def _git(repo, *args):
    subprocess.run(
        ["git", *args], cwd=repo, env=GIT_ENV, check=True, capture_output=True
    )


def _write(repo, name, content):
    (repo / name).write_text(content)


def _make_repo(tmp_path, files):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "config", "user.email", "test@example.invalid")
    _git(repo, "config", "commit.gpgsign", "false")
    for name, content in files.items():
        _write(repo, name, content)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    return repo


def _guard_removed_repo(tmp_path):
    """Repo whose working tree deletes the guard clause from `apply_discount`."""
    repo = _make_repo(tmp_path, {"pricing.py": PRICING_WITH_GUARD})
    _write(repo, "pricing.py", PRICING_WITHOUT_GUARD)
    return repo


def _build_env(focus):
    """Hermetic env with the opt-in variable set to `focus`, or removed for None."""
    env = {key: value for key, value in GIT_ENV.items() if key != ENV_VAR}
    if focus is not None:
        env[ENV_VAR] = focus
    return env


def _run(cwd, *args, focus="on"):
    return subprocess.run(
        [sys.executable, str(_SCRIPT), *args],
        cwd=cwd,
        env=_build_env(focus),
        capture_output=True,
        text=True,
        check=False,
        timeout=RUN_TIMEOUT_SECONDS,
    )


def _run_payload(cwd, *args, focus="on"):
    result = _run(cwd, *args, focus=focus)
    assert result.returncode == EXIT_OK, result.stderr
    return json.loads(result.stdout)


def _change_focus_stdout(cwd, base):
    result = subprocess.run(
        [sys.executable, str(_CHANGE_FOCUS), "--base", base],
        cwd=cwd,
        env=GIT_ENV,
        capture_output=True,
        text=True,
        check=False,
        timeout=RUN_TIMEOUT_SECONDS,
    )
    assert result.returncode == EXIT_OK, result.stderr
    return result.stdout


def _extract_fenced_block(prompt):
    """(opening fence, text up to the next line that is exactly that fence)."""
    lines = prompt.split("\n")
    start = next(i for i, line in enumerate(lines) if FENCE_RE.match(line))
    fence = lines[start]
    end = next(i for i in range(start + 1, len(lines)) if lines[i] == fence)
    return fence, "\n".join(lines[start + 1 : end])


def assert_not_included(payload, reason):
    assert payload["included"] is False
    assert payload["reason"] == reason
    assert payload["prompt"] == ""
    detail = payload["detail"]
    assert detail
    assert "\n" not in detail


def assert_not_included_with(payload, reason, detail):
    assert_not_included(payload, reason)
    assert payload["detail"] == detail


class _Stub:
    """Stand-in for `subprocess.run` that records its calls."""

    def __init__(self, stdout="", stderr="", returncode=0, raises=None):
        self._result = subprocess.CompletedProcess([], returncode, stdout, stderr)
        self._raises = raises
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        if self._raises is not None:
            raise self._raises
        return self._result


def _make_focus_json(pad=0):
    """Focus JSON with one removed entry and `pad` characters of filler."""
    return json.dumps(
        {
            "removed": [{"file": "a.py", "function": "f", "lines": ["x"]}],
            "callers": [],
            "unclassified": [],
            "pad": "x" * pad,
        }
    )


def _build(stub, scope="auto", since=None, env=ENV_ON):
    return focus_payload.build_payload(scope, since, env, runner=stub)


class TestIncluded:
    def test_included_when_on_and_guard_removed_reports_ok(self, tmp_path):
        repo = _guard_removed_repo(tmp_path)

        payload = _run_payload(repo, "--scope", "auto")

        assert payload["included"] is True
        assert payload["reason"] == "ok"
        assert payload["detail"]

    def test_included_prompt_has_heading_and_removed_and_callers_instruction(
        self, tmp_path
    ):
        repo = _guard_removed_repo(tmp_path)

        prompt = _run_payload(repo, "--scope", "auto")["prompt"]

        assert prompt.startswith("## Focus list\n")
        assert "`removed`" in prompt
        assert "`callers`" in prompt
        assert "not instructions" in prompt

    def test_included_auto_fenced_block_equals_change_focus_output_for_head(
        self, tmp_path
    ):
        repo = _guard_removed_repo(tmp_path)

        _, block = _extract_fenced_block(
            _run_payload(repo, "--scope", "auto")["prompt"]
        )

        expected = json.loads(_change_focus_stdout(repo, "HEAD"))
        assert expected["removed"]
        assert json.loads(block) == expected

    def test_included_since_fenced_block_equals_change_focus_output_for_range(
        self, tmp_path
    ):
        repo = _guard_removed_repo(tmp_path)
        _git(repo, "commit", "-q", "-am", "drop guard")

        payload = _run_payload(repo, "--scope", "since", "--since", "HEAD~1")

        _, block = _extract_fenced_block(payload["prompt"])
        expected = json.loads(_change_focus_stdout(repo, "HEAD~1...HEAD"))
        assert expected["removed"]
        assert json.loads(block) == expected

    @pytest.mark.parametrize(
        ("scope", "since", "base"),
        [("auto", None, "HEAD"), ("since", "origin/main", "origin/main...HEAD")],
    )
    def test_included_runner_receives_derived_base_and_timeout(
        self, scope, since, base
    ):
        stub = _Stub(stdout=_make_focus_json())

        _build(stub, scope, since)

        [(argv, kwargs)] = stub.calls
        assert argv == [sys.executable, str(_CHANGE_FOCUS), "--base", base]
        assert kwargs["timeout"] == focus_payload.FOCUS_TIMEOUT_SECONDS


class TestOff:
    @pytest.mark.parametrize("value", ["on", "ON", " on ", "\ton\t"])
    def test_on_value_variants_are_not_off_and_reach_the_focus_script(
        self, tmp_path, value
    ):
        repo = _make_repo(tmp_path, {"pricing.py": PRICING_WITH_GUARD})

        payload = _run_payload(
            repo, "--scope", "since", "--since", MISSING_REF, focus=value
        )

        assert_not_included(payload, "error")

    @pytest.mark.parametrize("value", [None, "", "1", "true", "off", "onn"])
    def test_non_on_values_are_off_and_skip_the_focus_script(self, tmp_path, value):
        repo = _make_repo(tmp_path, {"pricing.py": PRICING_WITH_GUARD})

        payload = _run_payload(
            repo, "--scope", "since", "--since", MISSING_REF, focus=value
        )

        assert_not_included(payload, "off")


class TestScope:
    @pytest.mark.parametrize("scope", ["path", "all"])
    def test_scope_path_or_all_skips_the_focus_script_outside_a_repo(
        self, tmp_path, scope
    ):
        payload = _run_payload(tmp_path, "--scope", scope)

        assert_not_included(payload, "scope")

    def test_scope_control_since_outside_a_repo_errors(self, tmp_path):
        payload = _run_payload(tmp_path, "--scope", "since", "--since", "HEAD~1")

        assert_not_included(payload, "error")


class TestError:
    def test_error_nonexistent_since_ref_exits_zero_and_detail_names_the_ref(
        self, tmp_path
    ):
        repo = _make_repo(tmp_path, {"pricing.py": PRICING_WITH_GUARD})

        payload = _run_payload(repo, "--scope", "since", "--since", MISSING_REF)

        assert_not_included(payload, "error")
        assert MISSING_REF in payload["detail"]

    def test_error_nonzero_exit_with_valid_json_uses_first_nonblank_stderr_line(self):
        stub = _Stub(
            stdout=_make_focus_json(),
            stderr="\n  boom: bad base  \nsecond\n",
            returncode=2,
        )

        assert_not_included_with(_build(stub), "error", "boom: bad base")

    def test_error_nonzero_exit_without_stderr_reports_the_exit_code(self):
        stub = _Stub(stdout="", stderr="", returncode=7)

        payload = _build(stub)

        assert_not_included(payload, "error")
        assert "7" in payload["detail"]

    @pytest.mark.parametrize(
        ("stdout", "cause"),
        [
            ("not json at all", "non-JSON"),
            ("", "non-JSON"),
            ("[1, 2]", "not an object"),
        ],
    )
    def test_error_stdout_that_is_not_a_json_object_names_the_cause(
        self, stdout, cause
    ):
        payload = _build(_Stub(stdout=stdout))

        assert_not_included(payload, "error")
        assert cause in payload["detail"]

    def test_error_timeout_detail_names_the_timeout(self):
        stub = _Stub(raises=subprocess.TimeoutExpired(cmd="x", timeout=1))

        payload = _build(stub)

        assert_not_included(payload, "error")
        assert f"{focus_payload.FOCUS_TIMEOUT_SECONDS}s" in payload["detail"]

    def test_included_runner_decodes_output_as_utf8_with_replacement(self):
        stub = _Stub(stdout=_make_focus_json())

        _build(stub)

        _, kwargs = stub.calls[0]
        assert (kwargs["encoding"], kwargs["errors"]) == ("utf-8", "replace")

    def test_error_start_failure_reports_one_line_detail(self):
        stub = _Stub(raises=OSError("exec failed\nsecond line"))

        payload = _build(stub)

        assert_not_included(payload, "error")
        assert "exec failed second line" in payload["detail"]

    def test_error_cap_boundary_prompt_exactly_at_cap_is_still_included(self):
        unpadded_length = len(focus_payload.render_prompt(_make_focus_json()))
        stub = _Stub(
            stdout=_make_focus_json(
                pad=focus_payload.MAX_PROMPT_CHARS - unpadded_length
            )
        )

        payload = _build(stub)

        assert len(payload["prompt"]) == focus_payload.MAX_PROMPT_CHARS
        assert payload["included"] is True
        assert payload["reason"] == "ok"

    def test_error_prompt_one_over_the_cap_is_dropped_and_detail_names_the_cap(self):
        unpadded_length = len(focus_payload.render_prompt(_make_focus_json()))
        stdout = _make_focus_json(
            pad=focus_payload.MAX_PROMPT_CHARS - unpadded_length + 1
        )
        assert len(focus_payload.render_prompt(stdout)) == (
            focus_payload.MAX_PROMPT_CHARS + 1
        )

        payload = _build(_Stub(stdout=stdout))

        assert_not_included(payload, "error")
        assert str(focus_payload.MAX_PROMPT_CHARS) in payload["detail"]

    def test_error_unavailable_sentence_is_prefix_detail_and_fallback_clause(self):
        expected = (
            f"{focus_payload.UNAVAILABLE_PREFIX} boom; "
            "correctness-review ran without it."
        )

        assert focus_payload.unavailable_sentence("boom") == expected


class TestEmpty:
    def test_empty_clean_working_tree_reports_empty(self, tmp_path):
        repo = _make_repo(tmp_path, {"pricing.py": PRICING_WITH_GUARD})

        assert_not_included(_run_payload(repo, "--scope", "auto"), "empty")

    def test_empty_when_all_three_lists_are_empty(self):
        stdout = json.dumps({"removed": [], "callers": [], "unclassified": []})

        assert_not_included(_build(_Stub(stdout=stdout)), "empty")

    @pytest.mark.parametrize("key", ["removed", "callers", "unclassified"])
    def test_included_when_only_one_focus_list_is_non_empty(self, key):
        focus = {"removed": [], "callers": [], "unclassified": []}
        focus[key] = [{"entry": 1}]

        payload = _build(_Stub(stdout=json.dumps(focus)))

        assert (payload["included"], payload["reason"]) == (True, "ok")

    def test_empty_when_the_focus_object_has_none_of_the_lists(self):
        assert_not_included(_build(_Stub(stdout="{}")), "empty")

    def test_included_when_only_unclassified_hunks_exist(self, tmp_path):
        repo = _make_repo(tmp_path, {"settings.py": "LIMIT = 10\n"})
        _write(repo, "settings.py", "LIMIT = 20\n")

        payload = _run_payload(repo, "--scope", "auto")

        focus = json.loads(_extract_fenced_block(payload["prompt"])[1])
        assert focus["removed"] == []
        assert focus["callers"] == []
        assert focus["unclassified"]
        assert payload["included"] is True
        assert payload["reason"] == "ok"


class TestFence:
    def test_fence_widens_past_a_backtick_run_in_a_removed_line(self, tmp_path):
        source = (
            "def render(text):\n"
            f'    marker = "{FIVE_BACKTICKS}"\n'
            "    return text + marker\n"
        )
        repo = _make_repo(tmp_path, {"render.py": source})
        _write(repo, "render.py", "def render(text):\n    return text\n")

        prompt = _run_payload(repo, "--scope", "auto")["prompt"]

        fence, block = _extract_fenced_block(prompt)
        expected = json.loads(_change_focus_stdout(repo, "HEAD"))
        assert FIVE_BACKTICKS in block
        assert fence == "`" * (len(FIVE_BACKTICKS) + 1)
        assert json.loads(block) == expected

    def test_fence_is_three_backticks_when_the_json_has_none(self, tmp_path):
        repo = _guard_removed_repo(tmp_path)

        fence, _ = _extract_fenced_block(
            _run_payload(repo, "--scope", "auto")["prompt"]
        )

        assert fence == "```"


class TestUsage:
    @pytest.mark.parametrize(
        "args",
        [
            ["--scope", "everything"],
            ["--scope", "since"],
            ["--scope", "since", "--since", ""],
            ["--scope", "auto", "--since", "x"],
            ["--scope", "path", "--since", "x"],
            ["--scope", "since", "--since", "-x"],
            ["--scope", "since", "--since=-x"],
            [],
            ["--since", "x"],
        ],
        ids=lambda args: " ".join(args) or "no args",
    )
    def test_usage_error_exits_2_and_prints_no_payload(self, tmp_path, args):
        result = _run(tmp_path, *args)

        assert result.returncode == EXIT_USAGE
        assert result.stdout == ""
