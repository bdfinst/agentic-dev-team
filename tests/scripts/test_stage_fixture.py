"""stage_fixture.py copies a fixture under a name that hides its stem."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "stage_fixture.py"


def _stage(fixture: Path, out: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(fixture), str(out)],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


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

    result = _stage(fixture, tmp_path / "out")
    staged = Path(result.stdout.strip())

    assert result.returncode == 0
    assert staged.parent == tmp_path / "out"
    assert "all-criteria-met" not in staged.name
    assert (staged / "src" / "a.py").read_text(encoding="utf-8") == "x"


def test_missing_fixture_exits_2_names_it_and_creates_no_staging_dir(tmp_path):
    result = _stage(tmp_path / "nope.md", tmp_path / "out")

    assert result.returncode == 2
    assert "no such fixture" in result.stderr
    assert not (tmp_path / "out").exists()


def test_wrong_argument_count_exits_2(tmp_path):
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )

    assert result.returncode == 2


def test_restaging_the_same_directory_fixture_replaces_stale_files(tmp_path):
    fixture = tmp_path / "all-criteria-met"
    fixture.mkdir()
    (fixture / "a.py").write_text("one", encoding="utf-8")
    out = tmp_path / "out"
    staged = Path(_stage(fixture, out).stdout.strip())
    (staged / "stale.txt").write_text("old", encoding="utf-8")

    again = _stage(fixture, out)

    assert again.returncode == 0
    assert sorted(path.name for path in staged.iterdir()) == ["a.py"]


def test_restaging_a_file_fixture_replaces_stale_content(tmp_path):
    fixture = tmp_path / "all-criteria-met.md"
    fixture.write_text("new", encoding="utf-8")
    out = tmp_path / "out"
    staged = Path(_stage(fixture, out).stdout.strip())
    staged.write_text("stale", encoding="utf-8")

    again = _stage(fixture, out)

    assert again.returncode == 0
    assert staged.read_text(encoding="utf-8") == "new"


def test_a_test_file_keeps_its_test_marker_when_staged(tmp_path):
    fixture = tmp_path / "test-clean-doubles.test.ts"
    fixture.write_text("x", encoding="utf-8")

    staged = Path(_stage(fixture, tmp_path / "out").stdout.strip())

    assert staged.name.endswith(".test.ts")
    assert "clean" not in staged.name


def test_an_empty_staging_dir_argument_exits_2_and_stages_nothing(tmp_path):
    fixture = tmp_path / "x.md"
    fixture.write_text("x", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(fixture), ""],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
        cwd=tmp_path,
    )

    assert result.returncode == 2
    assert sorted(path.name for path in tmp_path.iterdir()) == ["x.md"]
