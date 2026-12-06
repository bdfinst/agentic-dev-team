"""stage_fixture.py copies a fixture under a name that hides its stem."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "stage_fixture.py"
SUBPROCESS_TIMEOUT_SECONDS = 60


def _run_stage_script(
    *args: str, cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=SUBPROCESS_TIMEOUT_SECONDS,
        cwd=cwd,
    )


def _stage(fixture: Path, staging_dir: Path) -> subprocess.CompletedProcess[str]:
    return _run_stage_script(str(fixture), str(staging_dir))


def _staged_path(fixture: Path, staging_dir: Path) -> Path:
    """Stage `fixture`, require success, and return the staged path."""
    result = _stage(fixture, staging_dir)
    assert result.returncode == 0, result.stderr
    return Path(result.stdout.strip())


@pytest.mark.parametrize("stem", ["clean-form", "all-criteria-met"])
def test_file_fixture_is_staged_without_its_stem_and_keeps_its_content(tmp_path, stem):
    fixture = tmp_path / f"{stem}.md"
    fixture.write_text("body", encoding="utf-8")

    result = _stage(fixture, tmp_path / "out")

    assert result.returncode == 0, result.stderr
    staged = Path(result.stdout.strip())
    assert stem not in str(staged.relative_to(tmp_path / "out"))
    assert staged.suffix == ".md"
    assert staged.read_text(encoding="utf-8") == "body"


def test_directory_fixture_is_staged_with_nested_files(tmp_path):
    fixture = tmp_path / "all-criteria-met"
    (fixture / "src").mkdir(parents=True)
    (fixture / "src" / "a.py").write_text("x", encoding="utf-8")

    staged = _staged_path(fixture, tmp_path / "out")

    assert staged.parent == tmp_path / "out"
    assert "all-criteria-met" not in staged.name
    assert (staged / "src" / "a.py").read_text(encoding="utf-8") == "x"


def test_missing_fixture_exits_2_names_it_and_creates_no_staging_dir(tmp_path):
    result = _stage(tmp_path / "nope.md", tmp_path / "out")

    assert result.returncode == 2
    assert "no such fixture" in result.stderr
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("argument_count", [1, 3])
def test_wrong_argument_count_exits_2_with_usage(tmp_path, argument_count):
    result = _run_stage_script(*([str(tmp_path)] * argument_count))

    assert result.returncode == 2
    assert "Usage: stage_fixture.py" in result.stderr


def test_restaging_the_same_directory_fixture_replaces_stale_files(tmp_path):
    fixture = tmp_path / "all-criteria-met"
    fixture.mkdir()
    (fixture / "a.py").write_text("one", encoding="utf-8")
    out = tmp_path / "out"
    staged = _staged_path(fixture, out)
    (staged / "stale.txt").write_text("old", encoding="utf-8")

    again = _stage(fixture, out)

    assert again.returncode == 0
    assert sorted(path.name for path in staged.iterdir()) == ["a.py"]


def test_restaging_a_file_fixture_replaces_stale_content(tmp_path):
    fixture = tmp_path / "all-criteria-met.md"
    fixture.write_text("new", encoding="utf-8")
    out = tmp_path / "out"
    staged = _staged_path(fixture, out)
    staged.write_text("stale", encoding="utf-8")

    again = _stage(fixture, out)

    assert again.returncode == 0
    assert staged.read_text(encoding="utf-8") == "new"


def test_a_test_file_keeps_its_test_marker_when_staged(tmp_path):
    fixture = tmp_path / "test-clean-doubles.test.ts"
    fixture.write_text("x", encoding="utf-8")

    staged = _staged_path(fixture, tmp_path / "out")

    assert staged.name.endswith(".test.ts")
    assert "clean" not in staged.name


@pytest.mark.parametrize("staging_arg", ["", "  "])
def test_a_blank_staging_dir_argument_exits_2_and_stages_nothing(tmp_path, staging_arg):
    fixture = tmp_path / "x.md"
    fixture.write_text("x", encoding="utf-8")

    result = _run_stage_script(str(fixture), staging_arg, cwd=tmp_path)

    assert result.returncode == 2
    assert sorted(path.name for path in tmp_path.iterdir()) == ["x.md"]


@pytest.mark.parametrize("fixture_arg", ["", "  "])
def test_a_blank_fixture_argument_exits_2_and_stages_nothing(tmp_path, fixture_arg):
    out = tmp_path / "out"

    result = _run_stage_script(fixture_arg, str(out), cwd=tmp_path)

    assert result.returncode == 2
    assert "fixture-path must not be empty" in result.stderr
    assert not out.exists()


def test_a_missing_staging_dir_is_created_private_with_its_parents(tmp_path):
    fixture = tmp_path / "x.md"
    fixture.write_text("x", encoding="utf-8")
    out = tmp_path / "a" / "b"

    staged = _staged_path(fixture, out)

    assert staged.parent == out
    assert out.stat().st_mode & 0o077 == 0


@pytest.mark.parametrize("mode", [0o770, 0o707, 0o777])
def test_a_staging_dir_other_users_can_write_is_refused_and_stays_empty(tmp_path, mode):
    fixture = tmp_path / "x.md"
    fixture.write_text("x", encoding="utf-8")
    out = tmp_path / "out"
    out.mkdir()
    out.chmod(mode)

    result = _stage(fixture, out)

    assert result.returncode == 2
    assert "writable by other users" in result.stderr
    assert list(out.iterdir()) == []


def test_a_staging_dir_that_is_a_symlink_is_refused(tmp_path):
    fixture = tmp_path / "x.md"
    fixture.write_text("x", encoding="utf-8")
    real = tmp_path / "real"
    real.mkdir(mode=0o700)
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)

    result = _stage(fixture, link)

    assert result.returncode == 2
    assert "real directory" in result.stderr
    assert list(real.iterdir()) == []


def test_restaging_over_a_symlink_replaces_it_and_leaves_its_target_alone(tmp_path):
    fixture = tmp_path / "all-criteria-met"
    fixture.mkdir()
    (fixture / "a.py").write_text("one", encoding="utf-8")
    out = tmp_path / "out"
    staged = _staged_path(fixture, out)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep", encoding="utf-8")
    shutil.rmtree(staged)
    staged.symlink_to(outside, target_is_directory=True)

    restaged = _staged_path(fixture, out)

    assert restaged == staged
    assert not restaged.is_symlink()
    assert (restaged / "a.py").read_text(encoding="utf-8") == "one"
    assert [path.name for path in outside.iterdir()] == ["keep.txt"]


def test_a_staging_dir_that_is_a_file_or_a_dangling_symlink_is_refused(tmp_path):
    fixture = tmp_path / "x.md"
    fixture.write_text("x", encoding="utf-8")
    a_file = tmp_path / "a-file"
    a_file.write_text("not a dir", encoding="utf-8")
    dangling = tmp_path / "dangling"
    dangling.symlink_to(tmp_path / "nowhere", target_is_directory=True)

    for bad in (a_file, dangling):
        result = _stage(fixture, bad)

        assert result.returncode == 2, bad
        assert "real directory" in result.stderr
    assert not (tmp_path / "nowhere").exists()
