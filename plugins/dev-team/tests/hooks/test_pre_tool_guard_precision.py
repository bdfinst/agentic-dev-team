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

if str(_PLUGIN_DIR / "hooks") not in sys.path:
    sys.path.insert(0, str(_PLUGIN_DIR / "hooks"))

import pre_tool_guard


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


def _paths(guards, tmp_path, repo_root=None):
    return pre_tool_guard.GuardPaths(guards, tmp_path / "freeze-state.json", repo_root)


@pytest.mark.parametrize(
    "path",
    [
        "src/auth/credential_store.py",
        "src/secret_santa/app.py",
        "docs/credentials-guide.md",
        ".env.example",
        ".env.sample",
        ".env.template",
        "config/.env.example",
        ".env.local.example",
        ".env.production.sample",
        "src/auth/secrets.py",
        "app/credentials.ts",
    ],
)
def test_ordinary_files_with_sensitive_words_are_allowed(guards, tmp_path, path):
    code, _ = pre_tool_guard.evaluate(path, paths=_paths(guards, tmp_path))
    assert code == 0


@pytest.mark.parametrize(
    "path",
    [
        "credentials",
        "credentials.json",
        "config/secrets.yml",
        "app.secret",
        "/abs/project/.env.production",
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


def test_backslash_paths_are_normalized(guards, tmp_path):
    code, _ = pre_tool_guard.evaluate(
        "k8s\\secrets\\db.yaml", paths=_paths(guards, tmp_path)
    )
    assert code == 2
