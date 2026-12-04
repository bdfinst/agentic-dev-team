"""Tests for skills/refine-spec/scripts/classify_spec_input.py.

Covers turning a /refine-spec argument into sources or refusing it: inline
prose, the token shapes, supported and unusable files, unresolved paths and
mixed prose with corrected invocations, directories, GitHub issue URLs, the
slug hint and re-run command, and the post-load check.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(
    0,
    str(REPO_ROOT / "plugins" / "dev-team" / "skills" / "refine-spec" / "scripts"),
)

import classify_spec_input
import workdir

EXIT_REFUSED = 2

USAGE_EXAMPLES = (
    '/refine-spec "Users can export their orders to CSV"',
    "/refine-spec specs/export.md",
    "/refine-spec https://github.com/owner/repo/issues/42",
)


@pytest.fixture
def cwd(tmp_path, monkeypatch) -> Path:
    """A project directory that is also the current directory."""
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.chdir(project)
    return project


@pytest.fixture
def work_dir(tmp_path) -> Path:
    return tmp_path / "work"


def _touch(
    cwd: Path, relative: str, content: str = "Orders ship within 2 days"
) -> Path:
    path = cwd / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _classify(argument: str, cwd: Path):
    return classify_spec_input.classify(argument, cwd)


def _inputs(result) -> list[tuple[str, str, str | None]]:
    return [(item.kind, item.label, item.text) for item in result.inputs]


def _labels(result) -> list[str]:
    return [item.label for item in result.inputs]


def _run(argument: str, work_dir: Path, tmp_path: Path, capsys):
    """Run the CLI on `argument`; return (exit code, stdout, stderr)."""
    args_file = tmp_path / "args.txt"
    args_file.write_text(argument, encoding="utf-8")
    code = classify_spec_input.main(
        ["--args-file", str(args_file), "--work-dir", str(work_dir)]
    )
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_argument_without_path_or_url_token_is_one_inline_input(cwd):
    result = _classify("Users can export their orders to CSV", cwd)

    assert result.refusals == []
    assert _inputs(result) == [
        ("inline", "inline", "Users can export their orders to CSV")
    ]


def test_apostrophe_in_prose_is_a_literal_character(cwd):
    result = _classify("Admins can reset any user's password", cwd)

    assert _inputs(result) == [
        ("inline", "inline", "Admins can reset any user's password")
    ]


def test_double_quotes_inside_prose_are_kept_as_written(cwd):
    argument = 'Show the "Save" button only to admins'

    result = _classify(argument, cwd)

    assert _inputs(result) == [("inline", "inline", argument)]


def test_quoted_prose_with_a_slash_is_one_inline_input_without_its_quotes(cwd):
    result = _classify('"Buyers and/or sellers can cancel"', cwd)

    assert result.refusals == []
    assert _inputs(result) == [("inline", "inline", "Buyers and/or sellers can cancel")]


def test_surrounding_whitespace_is_not_part_of_the_inline_text(cwd):
    result = _classify("  Users can export orders \n", cwd)

    assert _inputs(result) == [("inline", "inline", "Users can export orders")]


@pytest.mark.parametrize(
    ("token", "shape"),
    [
        ("docs/spec.md", "path-like"),
        ("and/or", "path-like"),
        ("dir\\spec", "path-like"),
        ("~/spec", "path-like"),
        ("Spec.MD", "path-like"),
        ("login.feature", "path-like"),
        ("file.abcdefg", "path-like"),
        ("Node.js", "path-like"),
        ("file.abcdefgh", "prose"),
        ("v1.2", "prose"),
        ("e.g.", "prose"),
        ("spec.md.", "prose"),
        ("https://github.com/acme/shop/issues/42", "URL-like"),
    ],
)
def test_a_tokens_shape_decides_how_it_is_classified(cwd, token, shape):
    assert classify_spec_input.token_shape(token, cwd) == shape


@pytest.mark.parametrize("argument", ["", "   \n\t "])
def test_empty_argument_is_refused_with_usage_examples(
    cwd, work_dir, tmp_path, capsys, argument
):
    code, out, err = _run(argument, work_dir, tmp_path, capsys)

    assert code == EXIT_REFUSED
    assert out == ""
    assert "a spec is required" in err
    for example in USAGE_EXAMPLES:
        assert example in err
    assert not work_dir.exists()


def test_empty_quoted_phrase_is_refused_as_a_missing_spec(cwd):
    result = _classify('"  "', cwd)

    assert result.inputs == []
    assert len(result.refusals) == 1
    assert "a spec is required" in result.refusals[0]


def test_unbalanced_double_quote_is_refused_with_a_corrected_invocation(cwd):
    result = _classify('"Buyers can cancel', cwd)

    assert result.inputs == []
    assert len(result.refusals) == 1
    assert "unbalanced double quote" in result.refusals[0]
    assert '/refine-spec "Buyers can cancel"' in result.refusals[0]


def test_unbalanced_quote_inside_prose_is_refused_without_a_guessed_fix(cwd):
    result = _classify('Show the "Save button', cwd)

    assert len(result.refusals) == 1
    assert "unbalanced double quote" in result.refusals[0]
    assert "/refine-spec" not in result.refusals[0]


def test_inline_argument_is_written_as_one_source(cwd, work_dir, tmp_path, capsys):
    text = "Les utilisateurs peuvent exporter leurs commandes — café, 2 días"

    code, out, err = _run(text, work_dir, tmp_path, capsys)

    assert (code, err) == (0, "")
    assert out == "Sources: S1 inline\n"
    manifest = workdir.load_sources(work_dir)
    assert manifest["rerun"] == f"/refine-spec {text}"
    (source,) = manifest["sources"]
    assert (source["id"], source["kind"], source["label"], source["load"]) == (
        "S1",
        "inline",
        "inline",
        "none",
    )
    assert workdir.source_text(work_dir, source) == text


def test_refusal_prints_every_reason_to_stderr_and_writes_nothing(
    cwd, work_dir, tmp_path, capsys
):
    code, out, err = _run('"Buyers can cancel', work_dir, tmp_path, capsys)

    assert code == EXIT_REFUSED
    assert out == ""
    assert "unbalanced double quote" in err
    assert not work_dir.exists()


def test_unreadable_argument_file_is_refused(work_dir, tmp_path, capsys):
    code = classify_spec_input.main(
        ["--args-file", str(tmp_path / "missing.txt"), "--work-dir", str(work_dir)]
    )

    captured = capsys.readouterr()
    assert code == EXIT_REFUSED
    assert captured.err == "cannot read the argument file (FileNotFoundError)\n"
    assert not work_dir.exists()
