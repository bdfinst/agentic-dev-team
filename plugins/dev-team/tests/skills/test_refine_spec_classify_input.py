"""Tests for skills/refine-spec/scripts/classify_spec_input.py.

Covers turning a /refine-spec argument into sources or refusing it: inline
prose, the token shapes, supported and unusable files, unresolved paths and
mixed prose with corrected invocations, directories, GitHub issue URLs, the
slug hint and re-run command, and the post-load check.
"""

from __future__ import annotations

import os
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
CONVERSION_REMEDY = "convert it to Markdown, text, or PDF"

USAGE_EXAMPLES = (
    '/refine-spec "Users can export their orders to CSV"',
    "/refine-spec specs/export.md",
    "/refine-spec features",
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

    assert result.refusals == [
        (
            'unbalanced double quote, no closing quote after: "Save button\n'
            "  close the quote, or remove it from the prose"
        )
    ]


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


def test_a_refusal_exits_2_with_its_reason_on_stderr_and_writes_nothing(
    cwd, work_dir, tmp_path, capsys
):
    code, out, err = _run('"Buyers can cancel', work_dir, tmp_path, capsys)

    assert code == EXIT_REFUSED
    assert out == ""
    assert err == (
        'unbalanced double quote, no closing quote after: "Buyers can cancel\n'
        '  close it: /refine-spec "Buyers can cancel"\n'
    )
    assert not work_dir.exists()


def test_unreadable_argument_file_is_refused(work_dir, tmp_path, capsys):
    code = classify_spec_input.main(
        ["--args-file", str(tmp_path / "missing.txt"), "--work-dir", str(work_dir)]
    )

    captured = capsys.readouterr()
    assert code == EXIT_REFUSED
    assert captured.err == "cannot read the argument file (FileNotFoundError)\n"
    assert not work_dir.exists()


@pytest.mark.parametrize(
    ("extension", "text", "load"),
    [
        ("md", "Orders ship within 2 days", "none"),
        ("txt", "Orders ship within 2 days", "none"),
        ("feature", "Orders ship within 2 days", "none"),
        ("MD", "Orders ship within 2 days", "none"),
        ("pdf", None, "pdf"),
        ("Pdf", None, "pdf"),
    ],
)
def test_supported_spec_file_is_an_input(cwd, extension, text, load):
    _touch(cwd, f"specs/export.{extension}", "Orders ship within 2 days")

    result = _classify(f"specs/export.{extension}", cwd)

    assert result.refusals == []
    assert [
        (item.kind, item.label, item.load, item.text) for item in result.inputs
    ] == [("file", f"specs/export.{extension}", load, text)]


def test_file_text_keeps_its_non_ascii_characters_and_line_endings(cwd):
    text = "Café — 2 días\r\nLine two\n"
    (cwd / "spec.md").write_bytes(text.encode("utf-8"))

    result = _classify("spec.md", cwd)

    assert result.inputs[0].text == text


def test_byte_order_mark_is_dropped_from_a_files_text(cwd):
    (cwd / "bom.md").write_bytes(b"\xef\xbb\xbfOrders ship within 2 days")

    result = _classify("bom.md", cwd)

    assert result.inputs[0].text == "Orders ship within 2 days"


def test_byte_order_mark_inside_a_file_is_kept(cwd):
    (cwd / "mid.md").write_bytes(b"Orders\xef\xbb\xbf ship")

    result = _classify("mid.md", cwd)

    assert result.inputs[0].text == "Orders" + chr(0xFEFF) + " ship"


@pytest.mark.parametrize(
    ("name", "content", "reason"),
    [
        (
            "specs/export.docx",
            b"x",
            f"specs/export.docx: unsupported format (.docx); {CONVERSION_REMEDY}",
        ),
        (
            "specs/export.md.bak",
            b"x",
            f"specs/export.md.bak: unsupported format (.bak); {CONVERSION_REMEDY}",
        ),
        (
            "Makefile",
            b"x",
            f"Makefile: unsupported format (no extension); {CONVERSION_REMEDY}",
        ),
        ("specs/empty.md", b"", "specs/empty.md: empty file; add the spec text"),
        (
            "specs/blank.md",
            b" \n\t ",
            "specs/blank.md: empty file; add the spec text",
        ),
        (
            "specs/bom.md",
            b"\xef\xbb\xbf",
            "specs/bom.md: empty file; add the spec text",
        ),
        (
            "specs/latin1.md",
            "café".encode("latin-1"),
            "specs/latin1.md: not UTF-8 text; save it as UTF-8",
        ),
        ("specs/empty.pdf", b"", "specs/empty.pdf: empty file; add the spec text"),
    ],
)
def test_unusable_file_is_refused_with_its_reason(cwd, name, content, reason):
    path = cwd / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)

    result = _classify(name, cwd)

    assert result.inputs == []
    assert result.refusals == [reason]


@pytest.mark.parametrize("name", ["specs/locked.md", "specs/locked.pdf"])
def test_unreadable_file_is_refused(cwd, monkeypatch, name):
    _touch(cwd, name)

    def deny(*_args, **_kwargs):
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "read_bytes", deny)
    monkeypatch.setattr(Path, "open", deny)

    result = _classify(name, cwd)

    assert result.refusals == [f"{name}: unreadable file; check its permissions"]


def test_one_unsupported_file_refuses_the_whole_argument(
    cwd, work_dir, tmp_path, capsys
):
    _touch(cwd, "a.md")
    _touch(cwd, "b.docx")

    code, out, err = _run("a.md b.docx", work_dir, tmp_path, capsys)

    assert code == EXIT_REFUSED
    assert out == ""
    assert err == (
        "b.docx: unsupported format (.docx); convert it to Markdown, text, or PDF\n"
    )
    assert not (work_dir / workdir.SOURCES_FILE).exists()


def test_home_relative_path_is_a_file_labeled_as_typed(cwd, tmp_path, monkeypatch):
    home = tmp_path / "home"
    _touch(home, "spec.md", "From home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))

    result = _classify("~/spec.md", cwd)

    assert result.refusals == []
    assert _inputs(result) == [("file", "~/spec.md", "From home")]


def test_file_inputs_are_written_with_their_text_and_pdf_load(
    cwd, work_dir, tmp_path, capsys
):
    _touch(cwd, "a.md", "Café — 2 días")
    _touch(cwd, "b.pdf", "%PDF-1.7")

    code, out, err = _run("a.md b.pdf", work_dir, tmp_path, capsys)

    assert (code, err) == (0, "")
    assert out == "Sources: S1 a.md, S2 b.pdf\n"
    manifest = workdir.load_sources(work_dir)
    first, second = manifest["sources"]
    assert (first["kind"], first["load"]) == ("file", "none")
    assert workdir.source_text(work_dir, first) == "Café — 2 días"
    assert (second["kind"], second["load"]) == ("file", "pdf")
    assert workdir.source_text(work_dir, second) is None


def test_prose_with_an_unquoted_path_like_word_is_refused_with_a_corrected_invocation(
    cwd, work_dir, tmp_path, capsys
):
    code, out, err = _run(
        "Buyers and/or sellers can cancel", work_dir, tmp_path, capsys
    )

    assert code == EXIT_REFUSED
    assert out == ""
    assert err == (
        "and/or: no such file or directory, and the argument has unquoted words\n"
        '  if it is prose, quote it: /refine-spec "Buyers and/or sellers can cancel"\n'
        "  if it names a file, check the path and drop the other words\n"
    )
    assert not work_dir.exists()


def test_prose_that_already_holds_double_quotes_is_refused_without_a_quoting_fix(
    cwd,
):
    result = _classify('Show "Save"/"Cancel" to admins', cwd)

    assert result.refusals == [
        (
            '"Save"/"Cancel": no such file or directory, and the argument has '
            "unquoted words\n"
            "  if it is prose, rewrite it without the path-like words"
        )
    ]


def test_unresolved_path_is_refused_by_name_and_never_read_as_prose(
    cwd, work_dir, tmp_path, capsys
):
    code, out, err = _run("docs/missing-spec.md", work_dir, tmp_path, capsys)

    assert code == EXIT_REFUSED
    assert out == ""
    assert err == "docs/missing-spec.md: no such file or directory\n"
    assert not (work_dir / workdir.SOURCES_FILE).exists()


def test_mistyped_path_suggests_the_closest_file_in_its_directory(cwd):
    _touch(cwd, "docs/spec.md")

    result = _classify("docs/spce.md", cwd)

    assert result.refusals == [
        "docs/spce.md: no such file or directory; did you mean docs/spec.md?"
    ]


def test_path_with_no_close_file_gets_no_suggestion(cwd):
    _touch(cwd, "docs/architecture.md")

    result = _classify("docs/zzz.md", cwd)

    assert result.refusals == ["docs/zzz.md: no such file or directory"]


def test_quoted_one_word_path_that_does_not_exist_is_refused(cwd):
    result = _classify('"specs/gone.md"', cwd)

    assert result.inputs == []
    assert result.refusals == ["specs/gone.md: no such file or directory"]


@pytest.mark.parametrize(
    "token",
    ["docs\\spec.md", "..\\docs\\spec.md", "C:\\specs\\a.md", "C:/specs/a.md"],
)
def test_windows_style_path_is_refused(cwd, token):
    result = _classify(token, cwd)

    assert result.inputs == []
    assert result.refusals == [
        (
            f"{token}: Windows-style path; use forward slashes in a path "
            "relative to the current directory"
        )
    ]


@pytest.mark.skipif(sys.platform == "win32", reason="needs a backslash in a file name")
def test_backslash_path_is_refused_even_if_a_file_has_that_name(cwd):
    _touch(cwd, "docs\\spec.md")

    result = _classify("docs\\spec.md", cwd)

    assert result.inputs == []
    assert len(result.refusals) == 1
    assert result.refusals[0].startswith("docs\\spec.md: Windows-style path;")


def test_quoted_multi_word_token_naming_a_file_is_that_file(cwd):
    _touch(cwd, "specs/my spec.md", "Spaced")

    result = _classify('"specs/my spec.md"', cwd)

    assert _inputs(result) == [("file", "specs/my spec.md", "Spaced")]


def test_quoted_multi_word_token_with_a_supported_extension_is_refused(cwd):
    result = _classify('"specs/my spec.md"', cwd)

    assert result.inputs == []
    assert result.refusals == [
        (
            "specs/my spec.md: no such file or directory. "
            'If it is prose, add a word after ".md". '
            "If it is a path, check the path."
        )
    ]


def test_quoted_multi_word_token_with_no_extension_is_prose(cwd):
    result = _classify('"Lock after 5 tries"', cwd)

    assert _inputs(result) == [("inline", "inline", "Lock after 5 tries")]


def test_every_refusal_in_one_argument_is_reported_together(
    cwd, work_dir, tmp_path, capsys
):
    code, out, err = _run("a/missing.md b/missing.md", work_dir, tmp_path, capsys)

    assert code == EXIT_REFUSED
    assert out == ""
    assert err == (
        "a/missing.md: no such file or directory\n"
        "b/missing.md: no such file or directory\n"
    )
    assert not (work_dir / workdir.SOURCES_FILE).exists()


@pytest.mark.parametrize(
    ("argument", "expected"),
    [
        (
            '"Lock the account after 5 failures" a.md features/login.feature',
            [
                ("inline", "inline", "Lock the account after 5 failures"),
                ("file", "a.md", "A"),
                ("file", "features/login.feature", "Login"),
            ],
        ),
        (
            '"Lock after 5 tries" "Unlock after an hour" a.md',
            [
                ("inline", "inline", "Lock after 5 tries"),
                ("inline", "inline", "Unlock after an hour"),
                ("file", "a.md", "A"),
            ],
        ),
        (
            "features/login.feature a.md",
            [
                ("file", "features/login.feature", "Login"),
                ("file", "a.md", "A"),
            ],
        ),
    ],
)
def test_several_tokens_are_several_inputs_in_argument_order(cwd, argument, expected):
    _touch(cwd, "a.md", "A")
    _touch(cwd, "features/login.feature", "Login")

    result = _classify(argument, cwd)

    assert result.refusals == []
    assert _inputs(result) == expected


@pytest.mark.parametrize("argument", ["a.md a.md", "a.md ./a.md", "a.md sub/../a.md"])
def test_the_same_file_named_twice_is_one_input(cwd, argument):
    _touch(cwd, "a.md", "A")
    (cwd / "sub").mkdir()

    result = _classify(argument, cwd)

    assert [item.label for item in result.inputs] == ["a.md"]


def test_the_same_bad_file_named_twice_is_refused_once(cwd):
    _touch(cwd, "b.docx")

    result = _classify("b.docx ./b.docx", cwd)

    assert len(result.refusals) == 1


def test_unquoted_words_mixed_with_a_path_are_refused_with_two_fixes(cwd):
    _touch(cwd, "features/login.feature", "Login")

    result = _classify("Review features/login.feature", cwd)

    assert result.inputs == []
    assert result.refusals == [
        (
            "unquoted words mixed with paths or URLs: Review\n"
            "  drop the words: /refine-spec features/login.feature\n"
            "  or wrap the words in double quotes if they are part of the spec"
        )
    ]


def test_quoted_phrase_and_path_are_inputs_but_loose_words_are_refused(cwd):
    _touch(cwd, "a.md", "A")

    result = _classify('"Keep this" please a.md', cwd)

    assert result.refusals == [
        (
            "unquoted words mixed with paths or URLs: please\n"
            '  drop the words: /refine-spec "Keep this" a.md\n'
            "  or wrap the words in double quotes if they are part of the spec"
        )
    ]


def test_unresolved_path_next_to_a_resolved_one_is_refused_separately(cwd):
    _touch(cwd, "a.md", "A")

    result = _classify("Review a.md and/or zzzzzz.md", cwd)

    assert result.refusals == [
        "and/or: no such file or directory",
        "zzzzzz.md: no such file or directory",
        (
            "unquoted words mixed with paths or URLs: Review\n"
            "  drop the words: /refine-spec a.md\n"
            "  or wrap the words in double quotes if they are part of the spec"
        ),
    ]


needs_symlinks = pytest.mark.skipif(
    sys.platform == "win32", reason="symlinks need elevated rights on Windows"
)


def test_directory_contributes_its_feature_files_in_path_order(cwd):
    for name in (
        "b.feature",
        "a/z.feature",
        "a-b/x.feature",
        "U.FEATURE",
        "notes.md",
        ".hidden/h.feature",
        ".dot.feature",
    ):
        _touch(cwd, f"features/{name}", name)

    result = _classify("features", cwd)

    assert result.refusals == []
    assert _inputs(result) == [
        ("file", "features/U.FEATURE", "U.FEATURE"),
        ("file", "features/a-b/x.feature", "a-b/x.feature"),
        ("file", "features/a/z.feature", "a/z.feature"),
        ("file", "features/b.feature", "b.feature"),
    ]


@needs_symlinks
def test_directory_skips_symlinked_feature_files_and_directories(cwd):
    _touch(cwd, "features/b.feature", "b")
    _touch(cwd, "elsewhere/e.feature", "elsewhere")
    (cwd / "features" / "c.feature").symlink_to(cwd / "features" / "b.feature")
    (cwd / "features" / "linked").symlink_to(
        cwd / "elsewhere", target_is_directory=True
    )

    result = _classify("features", cwd)

    assert _labels(result) == ["features/b.feature"]


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs named pipes")
def test_directory_skips_a_feature_entry_that_is_not_a_regular_file(cwd):
    _touch(cwd, "features/a.feature", "a")
    os.mkfifo(cwd / "features" / "pipe.feature")

    result = _classify("features", cwd)

    assert _labels(result) == ["features/a.feature"]


@pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs permission bits that bind the current user",
)
def test_a_directory_with_an_unreadable_subdirectory_is_refused(cwd):
    _touch(cwd, "features/a.feature", "a")
    _touch(cwd, "features/locked/b.feature", "b")
    locked = cwd / "features" / "locked"
    locked.chmod(0)
    try:
        result = _classify("features", cwd)
    finally:
        locked.chmod(0o755)

    assert result.inputs == []
    assert result.refusals == [
        "features/locked: unreadable directory; check its permissions"
    ]


def test_directory_label_has_no_doubled_slash_for_a_trailing_slash(cwd):
    _touch(cwd, "features/a.feature")

    result = _classify("features/", cwd)

    assert _labels(result) == ["features/a.feature"]


def test_quoted_multi_word_token_naming_a_directory_is_expanded(cwd):
    _touch(cwd, "my features/a.feature")

    result = _classify('"my features"', cwd)

    assert _labels(result) == ["my features/a.feature"]


@pytest.mark.parametrize(
    ("files", "named"),
    [
        ({"docs/readme.md": "x"}, "docs: no .feature files found"),
        ({"docs/a.feature": ""}, "docs/a.feature: empty file; add the spec text"),
        (
            {"docs/a.feature": " \n"},
            "docs/a.feature: empty file; add the spec text",
        ),
    ],
)
def test_directory_with_no_usable_feature_file_is_refused(cwd, files, named):
    for name, content in files.items():
        _touch(cwd, name, content)

    result = _classify("docs", cwd)

    assert result.inputs == []
    assert result.refusals == [named]


def test_empty_directory_is_refused_naming_it(cwd):
    (cwd / "docs").mkdir()

    result = _classify("docs", cwd)

    assert result.refusals == ["docs: no .feature files found"]


def test_one_bad_feature_file_refuses_the_whole_directory_argument(cwd):
    _touch(cwd, "features/a.feature", "Good")
    _touch(cwd, "features/b.feature", "")

    result = _classify("features", cwd)

    assert result.inputs == []
    assert result.refusals == ["features/b.feature: empty file; add the spec text"]


@needs_symlinks
def test_a_directory_holding_only_symlinked_feature_files_is_refused(cwd):
    _touch(cwd, "other/a.feature")
    (cwd / "docs").mkdir()
    (cwd / "docs" / "a.feature").symlink_to(cwd / "other" / "a.feature")

    result = _classify("docs", cwd)

    assert result.refusals == ["docs: no .feature files found"]


@pytest.mark.parametrize(
    "argument",
    ["features features/login.feature", "features/login.feature features"],
)
def test_a_file_named_directly_and_through_its_directory_is_one_input(cwd, argument):
    _touch(cwd, "features/login.feature", "Login")

    result = _classify(argument, cwd)

    assert _inputs(result) == [("file", "features/login.feature", "Login")]


def test_a_quoted_word_naming_an_existing_directory_is_a_path_not_prose(cwd):
    _touch(cwd, "Save/a.feature", "Save flow")

    result = _classify('Show the "Save" button only to admins', cwd)

    assert result.inputs == []
    assert result.refusals == [
        (
            "unquoted words mixed with paths or URLs: Show the button only to admins\n"
            '  drop the words: /refine-spec "Save"\n'
            "  or wrap the words in double quotes if they are part of the spec"
        )
    ]


ISSUE_FORM = "https://github.com/<owner>/<repo>/issues/<number>"


@pytest.mark.parametrize(
    ("url", "label"),
    [
        ("https://github.com/acme/shop/issues/42", "acme/shop#42"),
        ("https://github.com/acme/shop/issues/42/", "acme/shop#42"),
        ("https://github.com/acme/shop/issues/42#issuecomment-9", "acme/shop#42"),
        ("https://github.com/acme/shop/issues/42?q=1", "acme/shop#42"),
        ("http://github.com/acme/shop/issues/42", "acme/shop#42"),
        ("HTTPS://GitHub.com/acme/shop/issues/42", "acme/shop#42"),
        ("https://github.com/Acme/Shop/issues/42", "Acme/Shop#42"),
        ("https://github.com/acme/my.repo_1-x/issues/7", "acme/my.repo_1-x#7"),
    ],
)
def test_a_github_issue_url_is_an_issue_input(cwd, url, label):
    result = _classify(url, cwd)

    assert result.refusals == []
    (item,) = result.inputs
    assert (item.kind, item.label, item.load, item.text) == (
        "issue",
        label,
        "issue",
        None,
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/acme/shop/issues/abc",
        "https://github.com/acme/shop/issues/0",
        "https://github.com/acme/shop/issues/042",
        "https://github.com/acme/shop/issues",
        "https://github.com/acme/shop/pull/7",
        "https://github.com/acme/shop",
        "https://github.com/acme/shop/issues/42/extra",
        "https://github.com/acme/../issues/42",
        "https://github.com/acme/%2e%2e/issues/42",
        "https://github.com/acme/shop/Issues/42",
        "https://github.com/[/shop/issues/42",
    ],
)
def test_a_github_url_that_is_not_an_issue_is_refused_with_the_supported_form(cwd, url):
    result = _classify(url, cwd)

    assert result.inputs == []
    assert result.refusals == [f"{url}: not a GitHub issue URL; use {ISSUE_FORM}"]


@pytest.mark.parametrize(
    "url",
    [
        "https://ghe.example.com/acme/shop/issues/42",
        "https://github.com:443/acme/shop/issues/42",
        "https://user@github.com/acme/shop/issues/42",
        "https://www.github.com/acme/shop/issues/42",
    ],
)
def test_a_url_on_another_host_is_refused_as_not_github_dot_com(cwd, url):
    result = _classify(url, cwd)

    assert result.refusals == [f"{url}: only github.com is supported; use {ISSUE_FORM}"]


def test_the_same_issue_named_twice_is_one_input(cwd):
    result = _classify(
        "https://github.com/acme/shop/issues/42 "
        "https://github.com/ACME/Shop/issues/42/",
        cwd,
    )

    assert _labels(result) == ["acme/shop#42"]


def test_issue_and_files_keep_argument_order(cwd):
    _touch(cwd, "a.md", "A")

    result = _classify("a.md https://github.com/acme/shop/issues/42", cwd)

    assert [(item.kind, item.label) for item in result.inputs] == [
        ("file", "a.md"),
        ("issue", "acme/shop#42"),
    ]


def test_unquoted_words_mixed_with_an_issue_url_are_refused(cwd):
    result = _classify("Review https://github.com/acme/shop/issues/42", cwd)

    assert result.inputs == []
    assert result.refusals == [
        (
            "unquoted words mixed with paths or URLs: Review\n"
            "  drop the words: /refine-spec https://github.com/acme/shop/issues/42\n"
            "  or wrap the words in double quotes if they are part of the spec"
        )
    ]


def test_issue_input_is_written_to_the_manifest_with_no_text(
    cwd, work_dir, tmp_path, capsys
):
    code, out, err = _run(
        "https://github.com/acme/shop/issues/42", work_dir, tmp_path, capsys
    )

    assert (code, err) == (0, "")
    assert out == "Sources: S1 acme/shop#42\n"
    (source,) = workdir.load_sources(work_dir)["sources"]
    assert (source["kind"], source["label"], source["load"]) == (
        "issue",
        "acme/shop#42",
        "issue",
    )
    assert workdir.source_text(work_dir, source) is None


@pytest.mark.parametrize(
    ("argument", "hint"),
    [
        (
            "Users can export their orders to CSV every night again",
            "Users can export their orders to CSV every",
        ),
        ("Users\ncan\texport  orders", "Users can export orders"),
        ("specs/export-flow.md", "export-flow"),
        ("specs/a.spec.md", "a.spec"),
        ("specs/Export.MD", "Export"),
        ("specs/café.md", "café"),
        ("features", "features"),
        ("features/", "features"),
        ("https://github.com/acme/shop/issues/42", "issue-42"),
        ('"Lock after 5 tries" specs/export-flow.md', "Lock after 5 tries"),
        ("specs/export-flow.md features", "export-flow"),
        ("features specs/export-flow.md", "features"),
        ("specs/export-flow.md specs/export-flow.md features", "export-flow"),
    ],
)
def test_slug_hint_comes_from_the_first_input(cwd, argument, hint):
    for name in ("specs/export-flow.md", "specs/a.spec.md", "specs/Export.MD"):
        _touch(cwd, name)
    _touch(cwd, "specs/café.md")
    _touch(cwd, "features/a.feature")

    result = _classify(argument, cwd)

    assert result.refusals == []
    assert result.slug_hint == hint


def test_slug_hint_names_a_directory_reached_by_a_dot_path(cwd):
    _touch(cwd, "features/a.feature")
    (cwd / "features" / "sub").mkdir()

    result = _classify("features/sub/..", cwd)

    assert result.slug_hint == "features"


@pytest.mark.parametrize(
    "argument",
    [
        "Admins can reset any user's password",
        "Lock after 5\ttries\nand more",
        'Show the "Save" button',
        "specs/a.md",
    ],
)
def test_rerun_command_is_the_argument_as_typed(cwd, argument):
    _touch(cwd, "specs/a.md")

    result = _classify(argument, cwd)

    assert result.rerun == f"/refine-spec {argument}"


def test_manifest_records_the_slug_hint_and_rerun_command(
    cwd, work_dir, tmp_path, capsys
):
    _touch(cwd, "specs/export-flow.md", "Orders ship")

    code, _, _ = _run("specs/export-flow.md", work_dir, tmp_path, capsys)

    manifest = workdir.load_sources(work_dir)
    assert code == 0
    assert manifest["slug_hint"] == "export-flow"
    assert manifest["rerun"] == "/refine-spec specs/export-flow.md"


def _source(number: int, kind: str, label: str, load: str) -> dict:
    return {
        "id": f"S{number}",
        "kind": kind,
        "label": label,
        "text_path": f"{workdir.SOURCES_DIR}/S{number}.txt",
        "load": load,
    }


def _write_loaded_sources(work_dir: Path, sources: list[dict], texts: dict[str, str]):
    manifest = {"slug_hint": "x", "rerun": "/refine-spec x", "sources": sources}
    workdir.write_sources(work_dir, manifest, texts)
    (work_dir / workdir.SOURCES_DIR).mkdir(exist_ok=True)


def _check_loaded(work_dir: Path, capsys):
    code = classify_spec_input.main(["--check-loaded", str(work_dir)])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


PDF_BLANK = (
    "specs/a.pdf: no extractable text; "
    "export it as text or Markdown, or run OCR on it\n"
)
PDF_MISSING = (
    "specs/a.pdf: could not be loaded; check that the PDF opens, or export it as text\n"
)
ISSUE_BLANK = "acme/shop#42: issue body is empty; add the spec to the issue body\n"
ISSUE_NOT_FOUND = (
    "acme/shop#42: not found or not accessible (private or deleted); "
    "check the URL and that gh can read this repo\n"
)


@pytest.mark.parametrize(
    ("source", "text", "expected"),
    [
        (_source(1, "file", "specs/a.pdf", "pdf"), "", PDF_BLANK),
        (_source(1, "file", "specs/a.pdf", "pdf"), " \n\t", PDF_BLANK),
        (_source(1, "file", "specs/a.pdf", "pdf"), chr(0xFEFF), PDF_BLANK),
        (_source(1, "file", "specs/a.pdf", "pdf"), None, PDF_MISSING),
        (_source(1, "issue", "acme/shop#42", "issue"), "  \n", ISSUE_BLANK),
        (
            _source(1, "issue", "acme/shop#42", "issue"),
            None,
            (
                "acme/shop#42: could not be loaded; "
                "check the URL and that gh can read this repo\n"
            ),
        ),
    ],
)
def test_a_loaded_source_with_no_text_stops_the_review_before_dispatch(
    work_dir, capsys, source, text, expected
):
    _write_loaded_sources(work_dir, [source], {} if text is None else {"S1": text})

    code, out, err = _check_loaded(work_dir, capsys)

    assert (code, out, err) == (EXIT_REFUSED, "", expected)


def test_a_recorded_fetch_failure_is_reported_with_its_cause_and_remedy(
    work_dir, capsys
):
    _write_loaded_sources(work_dir, [_source(1, "issue", "acme/shop#42", "issue")], {})
    (work_dir / workdir.SOURCES_DIR / "S1.txt.error").write_text(
        "not found or not accessible (private or deleted)\n"
        "check the URL and that gh can read this repo\n"
        "gh: Not Found (HTTP 404)\n",
        encoding="utf-8",
    )

    code, out, err = _check_loaded(work_dir, capsys)

    assert (code, out) == (EXIT_REFUSED, "")
    assert err == ISSUE_NOT_FOUND + "  gh said: gh: Not Found (HTTP 404)\n"


def test_every_load_failure_is_reported_in_one_run(work_dir, capsys):
    sources = [
        _source(1, "file", "specs/a.pdf", "pdf"),
        _source(2, "file", "specs/b.pdf", "pdf"),
        _source(3, "issue", "acme/shop#42", "issue"),
        _source(4, "file", "specs/ok.pdf", "pdf"),
    ]
    _write_loaded_sources(work_dir, sources, {"S1": "", "S2": "", "S4": "Fine text"})
    (work_dir / workdir.SOURCES_DIR / "S3.txt.error").write_text(
        "authentication failed\nrun gh auth login\n", encoding="utf-8"
    )

    code, out, err = _check_loaded(work_dir, capsys)

    assert (code, out) == (EXIT_REFUSED, "")
    assert err == (
        "specs/a.pdf: no extractable text; "
        "export it as text or Markdown, or run OCR on it\n"
        "specs/b.pdf: no extractable text; "
        "export it as text or Markdown, or run OCR on it\n"
        "acme/shop#42: authentication failed; run gh auth login\n"
    )


def test_loaded_sources_with_text_pass(work_dir, capsys):
    sources = [
        _source(1, "inline", "inline", "none"),
        _source(2, "file", "specs/a.pdf", "pdf"),
        _source(3, "issue", "acme/shop#42", "issue"),
    ]
    _write_loaded_sources(
        work_dir, sources, {"S1": "Inline", "S2": "Café", "S3": "Body"}
    )

    assert _check_loaded(work_dir, capsys) == (0, "", "")


def test_a_source_with_no_load_step_is_not_checked(work_dir, capsys):
    _write_loaded_sources(work_dir, [_source(1, "file", "specs/a.md", "none")], {})

    assert _check_loaded(work_dir, capsys) == (0, "", "")


def test_a_stale_fetch_failure_does_not_fail_a_source_that_has_text(work_dir, capsys):
    _write_loaded_sources(
        work_dir, [_source(1, "issue", "acme/shop#42", "issue")], {"S1": "Body"}
    )
    (work_dir / workdir.SOURCES_DIR / "S1.txt.error").write_text(
        "authentication failed\nrun gh auth login\n", encoding="utf-8"
    )

    assert _check_loaded(work_dir, capsys) == (0, "", "")


def test_a_source_text_that_is_not_utf_8_is_reported_as_not_loaded(work_dir, capsys):
    _write_loaded_sources(work_dir, [_source(1, "file", "specs/a.pdf", "pdf")], {})
    (work_dir / workdir.SOURCES_DIR / "S1.txt").write_bytes("café".encode("latin-1"))

    code, _, err = _check_loaded(work_dir, capsys)

    assert (code, err) == (EXIT_REFUSED, PDF_MISSING)


def test_a_missing_manifest_is_reported_in_one_line(work_dir, capsys):
    work_dir.mkdir()

    code, out, err = _check_loaded(work_dir, capsys)

    assert (code, out) == (EXIT_REFUSED, "")
    assert err == f"sources.json in work directory {work_dir}: is missing\n"


def test_check_loaded_takes_no_other_option(work_dir, tmp_path, capsys):
    with pytest.raises(SystemExit) as raised:
        classify_spec_input.main(
            ["--check-loaded", str(work_dir), "--args-file", str(tmp_path / "a.txt")]
        )

    assert raised.value.code == EXIT_REFUSED
    assert "--check-loaded takes no other option" in capsys.readouterr().err


def test_classifying_needs_both_an_argument_file_and_a_work_directory(tmp_path, capsys):
    with pytest.raises(SystemExit) as raised:
        classify_spec_input.main(["--args-file", str(tmp_path / "a.txt")])

    assert raised.value.code == EXIT_REFUSED
    assert "--args-file and --work-dir are required" in capsys.readouterr().err


def test_an_empty_quoted_phrase_alone_is_refused_as_a_missing_spec(cwd):
    _touch(cwd, "features/a.feature")

    result = _classify('""', cwd)

    assert result.inputs == []
    assert len(result.refusals) == 1
    assert result.refusals[0].startswith("a spec is required")


@pytest.mark.parametrize(
    ("argument", "phrase"), [('"" a.md', '""'), ('"  " a.md', '"  "')]
)
def test_an_empty_quoted_phrase_next_to_a_file_is_refused(cwd, argument, phrase):
    _touch(cwd, "a.md", "A")
    _touch(cwd, "features/a.feature")

    result = _classify(argument, cwd)

    assert result.inputs == []
    assert result.refusals == [f"{phrase}: empty quoted phrase"]


def test_a_quoted_single_word_is_classified_like_an_unquoted_word(cwd):
    _touch(cwd, "a.md", "A")

    result = _classify('"Lock" a.md', cwd)

    assert result.inputs == []
    assert result.refusals == [
        (
            'unquoted words mixed with paths or URLs: "Lock"\n'
            "  drop the words: /refine-spec a.md\n"
            "  or wrap the words in double quotes if they are part of the spec"
        )
    ]


def test_a_quoted_single_word_alone_is_one_inline_input(cwd):
    result = _classify('"Lock"', cwd)

    assert _inputs(result) == [("inline", "inline", "Lock")]


def test_directories_are_not_expanded_when_unquoted_words_already_refuse(cwd):
    (cwd / "features").mkdir()

    result = _classify("Review features", cwd)

    assert len(result.refusals) == 1
    assert result.refusals[0].startswith("unquoted words mixed with paths or URLs")


def test_a_path_with_a_null_byte_is_refused_not_a_crash(cwd):
    result = _classify("a\x00b/c.md", cwd)

    assert result.refusals == ["a\x00b/c.md: no such file or directory"]


def test_a_url_with_an_unbalanced_bracket_is_refused_as_not_an_issue_url(cwd):
    url = "https://[github.com/acme/shop/issues/42"

    result = _classify(url, cwd)

    assert result.refusals == [f"{url}: not a GitHub issue URL; use {ISSUE_FORM}"]


def test_an_argument_file_with_a_byte_order_mark_gives_clean_text(
    cwd, work_dir, tmp_path, capsys
):
    args_file = tmp_path / "args.txt"
    args_file.write_bytes(b"\xef\xbb\xbfOrders ship within 2 days")

    code = classify_spec_input.main(
        ["--args-file", str(args_file), "--work-dir", str(work_dir)]
    )

    capsys.readouterr()
    manifest = workdir.load_sources(work_dir)
    assert code == 0
    assert manifest["rerun"] == "/refine-spec Orders ship within 2 days"
    (source,) = manifest["sources"]
    assert workdir.source_text(work_dir, source) == "Orders ship within 2 days"


def test_an_argument_file_that_is_not_utf_8_is_refused(work_dir, tmp_path, capsys):
    args_file = tmp_path / "args.txt"
    args_file.write_bytes("café".encode("latin-1"))

    code = classify_spec_input.main(
        ["--args-file", str(args_file), "--work-dir", str(work_dir)]
    )

    captured = capsys.readouterr()
    assert code == EXIT_REFUSED
    assert captured.err == "cannot read the argument file (UnicodeDecodeError)\n"
    assert not work_dir.exists()


@pytest.mark.parametrize(
    "fields",
    [
        ("bogus", "x", "none", "text"),
        ("file", "x", "bogus", None),
        ("file", "x", "none", None),
        ("file", "x", "pdf", "text"),
    ],
)
def test_a_spec_input_refuses_an_inconsistent_source(fields):
    with pytest.raises(
        ValueError, match=r"unknown source kind|unknown load|exactly when"
    ):
        classify_spec_input.SpecInput(*fields)


def test_a_spec_input_names_which_check_failed():
    messages = []
    for fields in (
        ("bogus", "x", "none", "text"),
        ("file", "x", "bogus", None),
        ("file", "x", "none", None),
    ):
        with pytest.raises(ValueError) as raised:
            classify_spec_input.SpecInput(*fields)
        messages.append(str(raised.value))

    assert messages == [
        "unknown source kind bogus",
        "unknown load bogus",
        "text is given exactly when the source needs no loading",
    ]


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs named pipes")
def test_a_pipe_named_directly_is_refused_without_being_read(cwd):
    os.mkfifo(cwd / "pipe.md")

    result = _classify("pipe.md", cwd)

    assert result.inputs == []
    assert result.refusals == ["pipe.md: not a regular file"]


@pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs permission bits that bind the current user",
)
def test_an_unreadable_directory_argument_is_refused_naming_it(cwd):
    _touch(cwd, "features/a.feature", "a")
    (cwd / "features").chmod(0)
    try:
        result = _classify("features", cwd)
    finally:
        (cwd / "features").chmod(0o755)

    assert result.refusals == ["features: unreadable directory; check its permissions"]


@needs_symlinks
def test_a_directory_argument_that_is_itself_a_symlink_is_followed(cwd):
    _touch(cwd, "real/a.feature", "a")
    (cwd / "linked").symlink_to(cwd / "real", target_is_directory=True)

    result = _classify("linked", cwd)

    assert _inputs(result) == [("file", "linked/a.feature", "a")]


@pytest.mark.parametrize(
    ("argument", "blank"),
    [('"" Users can export', '""'), ('"  " "Lock after 5 tries"', '"  "')],
)
def test_a_blank_quoted_phrase_inside_prose_is_refused(cwd, argument, blank):
    result = _classify(argument, cwd)

    assert result.inputs == []
    assert result.refusals == [f"{blank}: empty quoted phrase"]


def test_the_drop_the_words_fix_leaves_out_a_blank_phrase(cwd):
    _touch(cwd, "a.md", "A")

    result = _classify('"" Review a.md', cwd)

    assert result.refusals[-1].splitlines()[1] == "  drop the words: /refine-spec a.md"


def test_a_missing_home_directory_is_refused_with_its_own_reason(cwd, monkeypatch):
    def no_home():
        raise RuntimeError("no home")

    monkeypatch.setattr(Path, "home", no_home)

    result = _classify("~/spec.md", cwd)

    assert result.refusals == [
        (
            "~/spec.md: cannot find your home directory; "
            "use a path relative to the current directory"
        )
    ]
