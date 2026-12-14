"""Unit tests for hooks/post_format.py (#601).

Behavioural coverage of the dispatch table (`format_file`) plus the stdin
plumbing in `main()`. Parity against the bash implementation lives in
`tests/hooks/parity/test_post_format_parity.py`.
"""

from __future__ import annotations

import io
import subprocess
import sys

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

sys.path.insert(0, str(_REPO_ROOT / "plugins" / "dev-team" / "hooks"))

import post_format

# ---------------------------------------------------------------------------
# _extract_file_path — stdin JSON plumbing
# ---------------------------------------------------------------------------


def test_extract_file_path_returns_path_when_present():
    raw = '{"tool_input":{"file_path":"src/app.py"}}'
    assert post_format._extract_file_path(raw) == "src/app.py"


def test_extract_file_path_none_when_missing():
    assert post_format._extract_file_path('{"tool_input":{}}') is None


def test_extract_file_path_none_when_empty_stdin():
    assert post_format._extract_file_path("") is None


def test_extract_file_path_none_on_malformed_json():
    assert post_format._extract_file_path("{not valid") is None


def test_extract_file_path_rejects_non_string():
    raw = '{"tool_input":{"file_path":123}}'
    assert post_format._extract_file_path(raw) is None


# ---------------------------------------------------------------------------
# format_file dispatch — one assertion per extension
# ---------------------------------------------------------------------------


@pytest.fixture
def mocked(monkeypatch):
    """Patch shutil.which + subprocess.run captured in `format_file`.

    Returns (which_map, calls). Set entries in which_map to make the code think
    a formatter is (not) on PATH; calls records every subprocess argv the hook
    would have launched.
    """
    which_map = {}
    calls = []

    def fake_which(cmd):
        return which_map.get(cmd)

    def fake_run(argv, **_kwargs):
        calls.append(argv)

        class Result:
            returncode = 0

        return Result()

    monkeypatch.setattr(post_format.shutil, "which", fake_which)
    monkeypatch.setattr(post_format.subprocess, "run", fake_run)
    return which_map, calls


@pytest.mark.parametrize(
    "filename",
    ["a.ts", "a.tsx", "a.js", "a.jsx", "a.mjs", "a.cjs"],
)
def test_js_family_runs_configured_prettier_then_eslint(mocked, tmp_path, filename):
    which_map, calls = mocked
    which_map["npx"] = "/usr/bin/npx"
    (tmp_path / ".prettierrc").write_text("{}")
    (tmp_path / "eslint.config.js").write_text("export default [];\n")
    target = str(tmp_path / filename)
    post_format.format_file(target)
    assert calls == [
        ["npx", "--no-install", "prettier", "--write", target],
        ["npx", "--no-install", "eslint", "--fix", target],
    ]


def test_js_without_any_config_runs_nothing(mocked, tmp_path):
    which_map, calls = mocked
    which_map["npx"] = "/usr/bin/npx"
    (tmp_path / ".git").mkdir()
    post_format.format_file(str(tmp_path / "app.ts"))
    assert calls == []


def test_js_prettier_dependency_in_package_json_counts_as_config(mocked, tmp_path):
    which_map, calls = mocked
    which_map["npx"] = "/usr/bin/npx"
    (tmp_path / "package.json").write_text('{"devDependencies": {"prettier": "3"}}')
    target = str(tmp_path / "app.ts")
    post_format.format_file(target)
    assert calls == [["npx", "--no-install", "prettier", "--write", target]]


def test_js_family_noop_when_npx_absent(mocked, tmp_path):
    _, calls = mocked
    (tmp_path / ".prettierrc").write_text("{}")
    post_format.format_file(str(tmp_path / "app.tsx"))
    assert calls == []


def test_python_prefers_ruff_over_black(mocked, tmp_path):
    which_map, calls = mocked
    which_map["ruff"] = "/usr/bin/ruff"
    which_map["black"] = "/usr/bin/black"
    target = str(tmp_path / "app.py")
    post_format.format_file(target)
    # `ruff check --fix` is never run: it deletes imports the author kept.
    assert calls == [["ruff", "format", target]]


def test_python_ruff_configured_without_ruff_does_not_use_black(mocked, tmp_path):
    which_map, calls = mocked
    which_map["black"] = "/usr/bin/black"
    (tmp_path / "ruff.toml").write_text("line-length = 120\n")
    post_format.format_file(str(tmp_path / "app.py"))
    assert calls == []


def test_python_falls_back_to_black(mocked, tmp_path):
    which_map, calls = mocked
    which_map["black"] = "/usr/bin/black"
    target = str(tmp_path / "app.py")
    post_format.format_file(target)
    assert calls == [["black", target]]


def test_go_dispatches_to_gofmt(mocked):
    which_map, calls = mocked
    which_map["gofmt"] = "/usr/bin/gofmt"
    post_format.format_file("main.go")
    assert calls == [["gofmt", "-w", "main.go"]]


def test_rust_dispatches_to_rustfmt(mocked):
    which_map, calls = mocked
    which_map["rustfmt"] = "/usr/bin/rustfmt"
    post_format.format_file("lib.rs")
    assert calls == [["rustfmt", "lib.rs"]]


def test_ruby_dispatches_to_rubocop(mocked):
    which_map, calls = mocked
    which_map["bundle"] = "/usr/bin/bundle"
    post_format.format_file("app.rb")
    assert calls == [["bundle", "exec", "rubocop", "-A", "app.rb"]]


def test_java_dispatches_to_google_java_format(mocked):
    which_map, calls = mocked
    which_map["google-java-format"] = "/usr/local/bin/google-java-format"
    post_format.format_file("Main.java")
    assert calls == [["google-java-format", "-i", "Main.java"]]


def test_kotlin_dispatches_to_ktlint(mocked):
    which_map, calls = mocked
    which_map["ktlint"] = "/usr/local/bin/ktlint"
    post_format.format_file("Main.kt")
    assert calls == [["ktlint", "-F", "Main.kt"]]


def test_csharp_dispatches_to_dotnet_format(mocked):
    which_map, calls = mocked
    which_map["dotnet"] = "/usr/local/bin/dotnet"
    post_format.format_file("Program.cs")
    assert calls == [["dotnet", "format", "--include", "Program.cs"]]


def test_unknown_extension_is_noop(mocked):
    _, calls = mocked
    post_format.format_file("readme.md")
    assert calls == []


def test_case_insensitive_extension(mocked):
    which_map, calls = mocked
    which_map["gofmt"] = "/usr/bin/gofmt"
    post_format.format_file("Main.GO")
    assert calls == [["gofmt", "-w", "Main.GO"]]


# ---------------------------------------------------------------------------
# main() end-to-end
# ---------------------------------------------------------------------------


def test_main_returns_zero_on_empty_stdin(monkeypatch):
    monkeypatch.setattr(
        "sys.stdin", type("S", (), {"read": staticmethod(lambda: "")})()
    )
    assert post_format.main() == 0


def test_main_returns_zero_when_file_missing(monkeypatch, tmp_path):
    payload = f'{{"tool_input":{{"file_path":"{tmp_path / "nope.py"}"}}}}'
    monkeypatch.setattr(
        "sys.stdin",
        type("S", (), {"read": staticmethod(lambda: payload)})(),
    )
    assert post_format.main() == 0


def test_main_dispatches_when_file_exists(monkeypatch, tmp_path):
    src = tmp_path / "sample.py"
    src.write_text("x = 1\n")
    dispatched = []
    monkeypatch.setattr(post_format, "format_file", lambda p: dispatched.append(p))
    payload = f'{{"tool_input":{{"file_path":"{src}"}}}}'
    monkeypatch.setattr(
        "sys.stdin",
        type("S", (), {"read": staticmethod(lambda: payload)})(),
    )
    assert post_format.main() == 0
    assert dispatched == [str(src)]


def test_python_black_config_beats_ruff(mocked, tmp_path):
    """A project that configures black must be formatted by black, not
    rewrapped to ruff's default 88 columns."""
    which_map, calls = mocked
    which_map["ruff"] = "/usr/bin/ruff"
    which_map["black"] = "/usr/bin/black"
    (tmp_path / "pyproject.toml").write_text("[tool.black]\nline-length = 120\n")
    target = tmp_path / "pkg" / "app.py"
    target.parent.mkdir()
    target.write_text("x = 1\n")
    post_format.format_file(str(target))
    assert calls == [["black", str(target)]]


def test_python_ruff_config_selects_ruff(mocked, tmp_path):
    which_map, calls = mocked
    which_map["ruff"] = "/usr/bin/ruff"
    which_map["black"] = "/usr/bin/black"
    (tmp_path / "pyproject.toml").write_text("[tool.ruff]\nline-length = 120\n")
    target = tmp_path / "app.py"
    target.write_text("x = 1\n")
    post_format.format_file(str(target))
    assert calls == [["ruff", "format", str(target)]]


# Python formatter decision table. `ruff check --fix` is never in any row: it
# deletes imports the author kept.
_BLACK = "black"
_RUFF = "ruff"


@pytest.mark.parametrize(
    ("config", "installed", "expected"),
    [
        ("black", {_BLACK, _RUFF}, [_BLACK]),
        ("black", {_RUFF}, [_RUFF, "format"]),
        ("black", {_BLACK}, [_BLACK]),
        ("ruff", {_BLACK, _RUFF}, [_RUFF, "format"]),
        ("ruff", {_BLACK}, None),
        (None, {_BLACK, _RUFF}, [_RUFF, "format"]),
        (None, {_BLACK}, [_BLACK]),
        (None, set(), None),
    ],
)
def test_python_formatter_decision_table(mocked, tmp_path, config, installed, expected):
    which_map, calls = mocked
    for tool in installed:
        which_map[tool] = f"/usr/bin/{tool}"
    if config == "black":
        (tmp_path / "pyproject.toml").write_text("[tool.black]\nline-length = 120\n")
    elif config == "ruff":
        (tmp_path / "ruff.toml").write_text("line-length = 120\n")
    target = str(tmp_path / "app.py")
    post_format.format_file(target)
    assert calls == (
        [] if expected is None else [[*expected[:1], *expected[1:], target]]
    )


def test_pyproject_without_formatter_config_does_not_stop_the_search(mocked, tmp_path):
    which_map, calls = mocked
    which_map["ruff"] = "/usr/bin/ruff"
    which_map["black"] = "/usr/bin/black"
    (tmp_path / "pyproject.toml").write_text("[tool.black]\nline-length = 120\n")
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    target = str(package / "app.py")
    post_format.format_file(target)
    assert calls == [["black", target]]


def test_main_leaves_formatting_to_post_lint_when_lint_is_enabled(
    monkeypatch, tmp_path
):
    """Both hooks are registered for one event and run concurrently, so when
    lint is on and will lint this file, post_lint formats first and
    post_format stays out of the way."""
    src = tmp_path / "sample.ts"
    src.write_text("const x = 1;\n")
    dispatched = []
    monkeypatch.setattr(post_format, "format_file", lambda p: dispatched.append(p))
    monkeypatch.setenv("DEVTEAM_POST_LINT", "1")
    payload = f'{{"tool_name":"Write","cwd":"{tmp_path}","tool_input":{{"file_path":"{src}"}}}}'
    monkeypatch.setattr("sys.stdin", io.StringIO(payload))

    assert post_format.main() == 0
    assert dispatched == []


def test_format_payload_formats_the_declared_file(monkeypatch, tmp_path):
    src = tmp_path / "sample.py"
    src.write_text("x = 1\n")
    dispatched = []
    monkeypatch.setattr(post_format, "format_file", lambda p: dispatched.append(p))

    post_format.format_payload({"tool_input": {"file_path": str(src)}})
    post_format.format_payload({"tool_input": {}})
    post_format.format_payload(None)

    assert dispatched == [str(src)]


def test_js_config_at_the_repo_root_applies_to_a_nested_package(mocked, tmp_path):
    """Monorepo: the package's own package.json names neither tool, but the
    repo root configures both. Walk to the repo root and combine."""
    which_map, calls = mocked
    which_map["npx"] = "/usr/bin/npx"
    (tmp_path / ".git").mkdir()
    (tmp_path / ".prettierrc").write_text("{}")
    (tmp_path / "eslint.config.js").write_text("export default [];\n")
    package = tmp_path / "packages" / "web"
    package.mkdir(parents=True)
    (package / "package.json").write_text('{"name": "web"}')
    target = str(package / "app.ts")
    post_format.format_file(target)
    assert calls == [
        ["npx", "--no-install", "prettier", "--write", target],
        ["npx", "--no-install", "eslint", "--fix", target],
    ]


def test_js_unconfigured_prettier_is_never_assumed(mocked, tmp_path):
    """Prettier has defaults, but an unconfigured project never opted in."""
    which_map, calls = mocked
    which_map["npx"] = "/usr/bin/npx"
    (tmp_path / ".git").mkdir()
    (tmp_path / "package.json").write_text('{"name": "x"}')
    post_format.format_file(str(tmp_path / "app.ts"))
    assert calls == []


def test_formatter_runs_with_a_timeout_and_a_hang_is_swallowed(monkeypatch):
    seen = {}

    def hang(argv, **kwargs):
        seen.update(kwargs)
        raise subprocess.TimeoutExpired(argv, kwargs["timeout"])

    monkeypatch.setattr(post_format.subprocess, "run", hang)
    post_format._run(["black", "x.py"])
    assert 0 < seen["timeout"] <= 120


def test_main_still_formats_when_lint_will_skip_the_file(monkeypatch, tmp_path):
    """Lint is on, but post_lint skips a .py file, so nothing else formats it."""
    src = tmp_path / "sample.py"
    src.write_text("x = 1\n")
    dispatched = []
    monkeypatch.setattr(post_format, "format_file", lambda p: dispatched.append(p))
    monkeypatch.setenv("DEVTEAM_POST_LINT", "1")
    payload = f'{{"tool_name":"Write","cwd":"{tmp_path}","tool_input":{{"file_path":"{src}"}}}}'
    monkeypatch.setattr("sys.stdin", io.StringIO(payload))

    assert post_format.main() == 0
    assert dispatched == [str(src)]
