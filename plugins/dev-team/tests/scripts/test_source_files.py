"""Unit tests for skills/code-review/scripts/source_files.py."""

from __future__ import annotations

import os
import sys

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

sys.path.insert(
    0,
    str(_REPO_ROOT / "plugins" / "dev-team" / "skills" / "code-review" / "scripts"),
)

import source_files


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    (root / "src").mkdir(parents=True)
    (root / "src" / "cart.py").write_text("first\nsecond\n", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside\n", encoding="utf-8")
    return root


@pytest.mark.parametrize("name", ["src/cart.py", "./src/cart.py", "src\\cart.py"])
def test_read_lines_returns_the_lines_of_a_file_inside_the_root(project, name):
    assert source_files.read_lines(project, name) == ["first", "second"]


def test_read_lines_returns_none_for_a_missing_file(project):
    assert source_files.read_lines(project, "src/missing.py") is None


def test_read_lines_returns_none_for_a_directory(project):
    assert source_files.read_lines(project, "src") is None


@pytest.mark.parametrize("name", ["", None])
def test_read_lines_returns_none_without_a_file_name(project, name):
    assert source_files.read_lines(project, name) is None


def test_read_lines_returns_none_for_a_parent_directory_escape(project):
    assert source_files.read_lines(project, "../secret.txt") is None


def test_read_lines_returns_none_for_an_absolute_path_outside_the_root(
    project, tmp_path
):
    assert source_files.read_lines(project, str(tmp_path / "secret.txt")) is None


def test_read_lines_returns_none_for_a_symlink_pointing_outside_the_root(
    project, tmp_path
):
    try:
        os.symlink(tmp_path / "secret.txt", project / "src" / "link.txt")
    except OSError:
        pytest.skip("symlinks unavailable on this platform")

    assert source_files.read_lines(project, "src/link.txt") is None


@pytest.mark.parametrize(
    "name",
    [
        "//host/share/secret.txt",
        "\\\\host\\share\\secret.txt",
        "C:/secret.txt",
        "C:\\secret.txt",
        "C:secret.txt",
        "/etc/passwd",
        "src/../../secret.txt",
        "src\\..\\..\\secret.txt",
    ],
    ids=[
        "unc-forward-slashes",
        "unc-backslashes",
        "drive-letter-forward-slash",
        "drive-letter-backslash",
        "drive-relative",
        "posix-absolute",
        "embedded-parent-escape",
        "embedded-backslash-parent-escape",
    ],
)
def test_read_lines_rejects_an_escaping_name_before_any_filesystem_call(
    project, monkeypatch, name
):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("the filesystem was touched")

    monkeypatch.setattr(source_files.Path, "resolve", forbidden)
    monkeypatch.setattr(source_files.Path, "is_file", forbidden)
    monkeypatch.setattr(source_files.Path, "read_text", forbidden)

    assert source_files.read_lines(project, name) is None
