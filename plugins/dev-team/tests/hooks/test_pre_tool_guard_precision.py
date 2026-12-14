"""Pattern precision for hooks/pre_tool_guard.py: sensitive-path globs must not
block ordinary source files, `warn_paths` must fire for the absolute paths
Claude Code sends.
"""

from __future__ import annotations

import json
import sys

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_PLUGIN_DIR = _REPO_ROOT / "plugins" / "dev-team"

for _p in (_PLUGIN_DIR / "hooks", _PLUGIN_DIR / "tests" / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import pre_tool_guard
from hermetic import hermetic_git_env  # type: ignore[import-not-found]


@pytest.fixture(autouse=True)
def _no_boundary_events(monkeypatch):
    monkeypatch.setattr(pre_tool_guard, "emit_boundary_event", lambda *a, **k: None)


@pytest.fixture
def guards(tmp_path):
    path = tmp_path / "guards.json"
    path.write_text(
        json.dumps(
            {
                "blocked_paths": pre_tool_guard._DEFAULT_BLOCKED,
                "warn_paths": pre_tool_guard._DEFAULT_WARN,
            }
        )
    )
    return path


@pytest.fixture(autouse=True)
def _cwd_is_the_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def _paths(guards, tmp_path, repo_root=None, project_root="default"):
    """`project_root` defaults to the repo root, or `tmp_path` when neither is
    given; pass `None` to model a project root that could not be determined."""
    if project_root == "default":
        project_root = repo_root if repo_root is not None else tmp_path
    return pre_tool_guard.GuardPaths(
        guards, tmp_path / "freeze-state.json", repo_root, project_root
    )


@pytest.mark.parametrize(
    "path",
    [
        "src/auth/credential_store.py",
        "src/santa/secret_santa.py",
        "app/Credentials.php",
        "lib/secrets.swift",
        "src/credentials/provider.py",
        "internal/secrets/manager.go",
        "tests/test_secrets.py",
        "src/credentials.cpp",
        ".env.example",
        "config/.env.example",
        "src/auth/secrets.py",
        "app/credentials.ts",
        "tests/test_credentials.js",
    ],
)
def test_ordinary_files_with_sensitive_words_are_allowed(guards, tmp_path, path):
    code, _ = pre_tool_guard.evaluate(path, paths=_paths(guards, tmp_path))
    assert code == 0


@pytest.mark.parametrize(
    "path",
    [
        "credentials",
        "config/credentials.php",
        "config/secrets.py",
        "secrets.ts",
        "credentials.js",
        "include/secrets.h",
        "docs/secrets.rst",
        "docs/credentials-guide.md",
        "typings/secrets.pyi",
        "credentials.json",
        "credentials.csv",
        "credentials.json.bak",
        "credential",
        "secrets.enc",
        "secrets.local",
        "secrets.sh",
        "config/secrets.yml",
        "app.secret",
        "/abs/project/.env.production",
        ".env.production.template",
        ".env.dist",
        "deploy/id_rsa.pem",
        "k8s/secrets/db.yaml",
        "config/Credentials/prod.json",
        "secrets.toml",
        ".git-credentials",
        "gcp-credentials.json",
        "client_secret_123.json",
        "db_secrets.yml",
        "aws_credentials",
        "my-secret.txt",
        "SECRET_STORE.json",
        "Config/DB_SECRETS.YML",
        "secrets/.env.example",
        "credentials.py.bak",
        ".secrets/x.yaml",
        "secret/app.py",
        "credential/a.json",
        "my-secrets/a.yaml",
        "aws_credentials/a.yaml",
    ],
)
def test_real_secret_files_stay_blocked(guards, tmp_path, path):
    code, _ = pre_tool_guard.evaluate(path, paths=_paths(guards, tmp_path))
    assert code == 2


def test_warns_on_absolute_path_to_protected_config(guards, tmp_path):
    repo = tmp_path / "repo"
    (repo / ".claude").mkdir(parents=True)
    code, lines = pre_tool_guard.evaluate(
        str(repo / ".claude" / "settings.json"),
        cwd=str(repo),
        paths=_paths(guards, tmp_path, repo_root=repo),
    )
    assert code == 0
    assert lines and lines[0].startswith("WARNING:")


def test_warns_on_absolute_path_when_repo_root_is_unresolved(guards, tmp_path):
    code, lines = pre_tool_guard.evaluate(
        str(tmp_path / ".claude" / "settings.json"),
        cwd=str(tmp_path),
        paths=_paths(guards, tmp_path),
    )
    assert code == 0
    assert lines and lines[0].startswith("WARNING:")


def test_sensitive_parent_directory_outside_repo_does_not_block(guards, tmp_path):
    repo = tmp_path / "credentials" / "app"
    (repo / "src").mkdir(parents=True)
    code, _ = pre_tool_guard.evaluate(
        str(repo / "src" / "main.py"),
        cwd=str(repo),
        paths=_paths(guards, tmp_path, repo_root=repo),
    )
    assert code == 0


def test_sensitive_directory_inside_repo_blocks_absolute_path(guards, tmp_path):
    repo = tmp_path / "app"
    (repo / "secrets").mkdir(parents=True)
    code, _ = pre_tool_guard.evaluate(
        str(repo / "secrets" / "db.yaml"),
        cwd=str(repo),
        paths=_paths(guards, tmp_path, repo_root=repo),
    )
    assert code == 2


@pytest.mark.parametrize("path", ["k8s\\secrets\\db.py", "config\\secrets\\prod.py"])
def test_backslash_paths_are_normalized_on_every_platform(guards, tmp_path, path):
    code, _ = pre_tool_guard.evaluate(path, paths=_paths(guards, tmp_path))
    assert code == 2


def test_warn_matches_when_repo_root_is_reached_through_a_symlink(guards, tmp_path):
    real = tmp_path / "real" / "repo"
    (real / ".claude").mkdir(parents=True)
    (tmp_path / "link").symlink_to(tmp_path / "real")
    code, lines = pre_tool_guard.evaluate(
        str(tmp_path / "link" / "repo" / ".claude" / "settings.json"),
        cwd=str(real),
        paths=_paths(guards, tmp_path, repo_root=real),
    )
    assert code == 0 and lines


def test_sensitive_parent_of_a_symlinked_repo_does_not_block(guards, tmp_path):
    real = tmp_path / "credentials" / "app"
    (real / "src").mkdir(parents=True)
    (tmp_path / "lnk").symlink_to(tmp_path / "credentials")
    code, _ = pre_tool_guard.evaluate(
        str(tmp_path / "lnk" / "app" / "src" / "main.py"),
        cwd=str(real),
        paths=_paths(guards, tmp_path, repo_root=real),
    )
    assert code == 0


def _custom_guards(tmp_path, blocked):
    path = tmp_path / "custom.json"
    path.write_text(json.dumps({"blocked_paths": blocked, "warn_paths": []}))
    return path


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("src/password_hasher.py", 0),
        ("config/passwords/prod.yml", 2),
        ("config/password_hasher.py", 2),
        ("passwords.csv", 2),
        ("src/auth/secrets.py", 0),
        ("secrets.py", 2),
        (".env.example", 0),
        (".env.local", 2),
        ("a.pem", 2),
    ],
)
def test_exemptions_follow_the_shape_of_custom_patterns(tmp_path, path, expected):
    custom = _custom_guards(tmp_path, ["*password*", "*secrets*", ".env.*", "*.pem"])
    code, _ = pre_tool_guard.evaluate(path, paths=_paths(custom, tmp_path))
    assert code == expected


def test_exempt_source_file_warns_without_blocking(guards, tmp_path):
    code, lines = pre_tool_guard.evaluate(
        "src/auth/credential_store.py", paths=_paths(guards, tmp_path)
    )
    assert code == 0
    assert "secret-like path allowed as source: src/auth/credential_store.py" in lines


def test_ordinary_source_file_does_not_warn(guards, tmp_path):
    code, lines = pre_tool_guard.evaluate("src/app.py", paths=_paths(guards, tmp_path))
    assert (code, lines) == (0, [])


def test_symlink_to_a_sensitive_target_blocks(guards, tmp_path):
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "config").mkdir()
    (repo / "config" / "secrets.yml").write_text("x")
    (repo / "src" / "innocent.py").symlink_to(repo / "config" / "secrets.yml")
    code, _ = pre_tool_guard.evaluate(
        str(repo / "src" / "innocent.py"),
        cwd=str(repo),
        paths=_paths(guards, tmp_path, repo_root=repo),
    )
    assert code == 2


def test_freeze_receives_the_normalized_lowercase_path(guards, tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(
        pre_tool_guard, "_freeze_verdict", lambda *a, **k: seen.append(a) or None
    )
    pre_tool_guard.evaluate("Src\\App.PY", paths=_paths(guards, tmp_path))
    assert seen[0][0] == "Src\\App.PY"
    assert seen[0][1] == "src/app.py"


def test_relative_path_is_judged_from_cwd_under_the_project_root(guards, tmp_path):
    repo = tmp_path / "repo"
    (repo / "config").mkdir(parents=True)
    code, _ = pre_tool_guard.evaluate(
        "src/secrets.py",
        cwd=str(repo / "config"),
        paths=_paths(guards, tmp_path, project_root=repo),
    )
    assert code == 2


def test_absolute_source_path_from_a_subdirectory_cwd_is_exempt(guards, tmp_path):
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    code, _ = pre_tool_guard.evaluate(
        str(repo / "src" / "auth" / "credential_store.py"),
        cwd=str(repo / "docs"),
        paths=_paths(guards, tmp_path, project_root=repo),
    )
    assert code == 0


def test_unknown_project_root_gets_no_source_exemption(guards, tmp_path):
    code, _ = pre_tool_guard.evaluate(
        "src/auth/credential_store.py",
        paths=_paths(guards, tmp_path, project_root=None),
    )
    assert code == 2


def test_symlinked_parent_directory_to_a_sensitive_directory_blocks(guards, tmp_path):
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "config" / "secrets").mkdir(parents=True)
    (repo / "src" / "cfg").symlink_to(repo / "config" / "secrets")
    code, _ = pre_tool_guard.evaluate(
        str(repo / "src" / "cfg" / "prod.py"),
        cwd=str(repo),
        paths=_paths(guards, tmp_path, repo_root=repo),
    )
    assert code == 2


def test_exemption_note_names_the_exempted_symlink_target(guards, tmp_path):
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "lib").mkdir()
    (repo / "lib" / "secrets_helper.py").write_text("x")
    (repo / "src" / "link.py").symlink_to(repo / "lib" / "secrets_helper.py")
    code, lines = pre_tool_guard.evaluate(
        str(repo / "src" / "link.py"),
        cwd=str(repo),
        paths=_paths(guards, tmp_path, repo_root=repo),
    )
    assert code == 0
    assert lines == ["secret-like path allowed as source: lib/secrets_helper.py"]


def test_main_resolves_the_git_root_when_cwd_is_a_subdirectory(
    tmp_path, monkeypatch, capsys
):
    import io
    import subprocess

    repo = tmp_path / "repo"
    (repo / "config").mkdir(parents=True)
    subprocess.run(
        ["git", "init", "-q"], cwd=repo, env=hermetic_git_env(home=repo), check=True
    )
    payload = {
        "tool_name": "Write",
        "cwd": str(repo / "config"),
        "tool_input": {"file_path": "src/secrets.py"},
    }
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    assert pre_tool_guard.main() == 2


def _run_main(monkeypatch, payload):
    import io

    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    return pre_tool_guard.main()


def test_main_fails_closed_when_the_root_lookup_hangs(tmp_path, monkeypatch):
    import subprocess

    seen = {}

    def hang(*args, **kwargs):
        seen.update(kwargs)
        raise subprocess.TimeoutExpired(cmd="slow", timeout=kwargs.get("timeout"))

    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    monkeypatch.setattr(pre_tool_guard.artifact_paths.subprocess, "run", hang)
    payload = {
        "tool_name": "Write",
        "cwd": str(repo / "docs"),
        "tool_input": {"file_path": "src/auth/credential_store.py"},
    }
    assert _run_main(monkeypatch, payload) == 2
    assert seen["timeout"] is not None and seen["timeout"] <= 5


def test_main_resolves_the_root_with_one_subprocess(tmp_path, monkeypatch):
    import subprocess

    calls = []
    real_run = subprocess.run

    def counting(*args, **kwargs):
        calls.append(args)
        return real_run(*args, **kwargs)

    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    monkeypatch.setattr(pre_tool_guard.artifact_paths.subprocess, "run", counting)
    payload = {
        "tool_name": "Write",
        "cwd": str(repo / "docs"),
        "tool_input": {"file_path": "src/app.py"},
    }
    _run_main(monkeypatch, payload)
    assert len(calls) == 1


def test_main_at_the_repo_root_allows_source_without_a_subprocess(
    tmp_path, monkeypatch
):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)

    def forbidden(*args, **kwargs):
        raise AssertionError("no subprocess when the repo marker sits under cwd")

    monkeypatch.setattr(pre_tool_guard.artifact_paths.subprocess, "run", forbidden)
    payload = {
        "tool_name": "Write",
        "cwd": str(repo),
        "tool_input": {"file_path": "src/auth/credential_store.py"},
    }
    assert _run_main(monkeypatch, payload) == 0


def test_main_names_edit_in_the_message_and_the_event(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    events = []
    monkeypatch.setattr(
        pre_tool_guard, "emit_boundary_event", lambda *a, **k: events.append(a)
    )
    payload = {
        "tool_name": "Edit",
        "cwd": str(repo),
        "tool_input": {"file_path": ".env"},
    }
    assert _run_main(monkeypatch, payload) == 2
    assert "BLOCKED: Edit to '.env'" in capsys.readouterr().err
    assert events[0][2] == "Edit"


def test_warn_paths_run_over_the_symlink_target(guards, tmp_path):
    repo = tmp_path / "repo"
    (repo / ".claude").mkdir(parents=True)
    (repo / ".claude" / "settings.json").write_text("{}")
    (repo / "notes.md").symlink_to(repo / ".claude" / "settings.json")
    code, lines = pre_tool_guard.evaluate(
        str(repo / "notes.md"),
        cwd=str(repo),
        paths=_paths(guards, tmp_path, repo_root=repo),
    )
    assert code == 0
    assert any(line.startswith("WARNING:") for line in lines)
