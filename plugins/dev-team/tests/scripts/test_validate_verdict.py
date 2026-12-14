"""Unit tests for skills/code-review/scripts/validate_verdict.py.

`validate()` is exercised in-process. The CLI is exercised as a subprocess for
its usage errors and one end-to-end run.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_SCRIPTS_DIR = (
    _REPO_ROOT / "plugins" / "dev-team" / "skills" / "code-review" / "scripts"
)
_TESTS_LIB = _REPO_ROOT / "plugins" / "dev-team" / "tests" / "lib"
sys.path.insert(0, str(_SCRIPTS_DIR))
sys.path.insert(0, str(_TESTS_LIB))

import validate_verdict as vv
from hermetic import hermetic_git_env  # type: ignore[import-not-found]

GIT_ENV = hermetic_git_env()

_SCRIPT = _SCRIPTS_DIR / "validate_verdict.py"

QUOTED_LINE = "if total is None: return 0"
ISSUE_LINE = 12
SCENARIO = "total is None when the cart is empty, so the sum raises"


def _file_lines(line_text: str = QUOTED_LINE, at: int = ISSUE_LINE) -> list[str]:
    """A 40-line file with `line_text` at 1-based line `at`."""
    lines = [f"filler line {n}" for n in range(1, 41)]
    lines[at - 1] = line_text
    return lines


def _verdict_json(verdict: str, evidence: str, scenario) -> str:
    return json.dumps(
        {"verdict": verdict, "evidence": evidence, "failureScenario": scenario}
    )


def _frame(framing: str, payload: str) -> str:
    if framing == "plain":
        return payload
    if framing == "fenced":
        return f"```json\n{payload}\n```"
    return f"I checked the code. Here is my verdict:\n{payload}\nHope that helps."


def _assert_rejected(result: dict, reason: str) -> None:
    assert result["valid"] is False
    assert result["reason"] == reason
    assert reason in result["error"]


@pytest.mark.parametrize("framing", ["plain", "fenced", "prose-wrapped"])
@pytest.mark.parametrize("verdict", ["CONFIRMED", "PLAUSIBLE", "REFUTED"])
def test_accepts_each_verdict_in_each_framing(framing, verdict):
    evidence = f"line 12 reads `{QUOTED_LINE}` so the guard exists"
    raw = _frame(framing, _verdict_json(verdict, evidence, SCENARIO))

    result = vv.validate(raw, _file_lines(), ISSUE_LINE)

    assert result == {
        "valid": True,
        "verdict": verdict,
        "evidence": evidence,
        "failureScenario": SCENARIO,
        "reason": None,
        "error": None,
    }


@pytest.mark.parametrize(
    ("verdict", "evidence", "scenario", "reason"),
    [
        ("MAYBE", "e", SCENARIO, "verdict"),
        ("refuted", "e", None, "verdict"),
        ("CONFIRMED", None, SCENARIO, "evidence"),
        ("CONFIRMED", "", SCENARIO, "evidence"),
        ("CONFIRMED", ["a", "b"], SCENARIO, "evidence"),
        ("CONFIRMED", "e", "", "failureScenario"),
        ("PLAUSIBLE", "e", "", "failureScenario"),
        ("CONFIRMED", "e", ["x"], "failureScenario"),
        ("REFUTED", "e", ["x"], "failureScenario"),
    ],
)
def test_rejects_a_verdict_object_that_breaks_the_contract(
    verdict, evidence, scenario, reason
):
    payload = {"verdict": verdict, "failureScenario": scenario}
    if evidence is not None:
        payload["evidence"] = evidence

    result = vv.validate(json.dumps(payload), _file_lines(), ISSUE_LINE)

    _assert_rejected(result, reason)


def test_rejects_empty_output():
    _assert_rejected(vv.validate("  \n", _file_lines(), ISSUE_LINE), "empty")


@pytest.mark.parametrize("raw", ["no verdict here", "[1, 2]", '"CONFIRMED"'])
def test_rejects_output_that_is_not_a_json_object(raw):
    _assert_rejected(vv.validate(raw, _file_lines(), ISSUE_LINE), "json")


def test_accepts_a_refutation_with_null_failure_scenario():
    raw = _verdict_json("REFUTED", f"`{QUOTED_LINE}` guards it", None)

    result = vv.validate(raw, _file_lines(), ISSUE_LINE)

    assert result["valid"] is True
    assert result["failureScenario"] is None


def test_accepts_a_confirmation_when_the_file_is_unreadable():
    raw = _verdict_json("CONFIRMED", "the caller passes None", SCENARIO)

    result = vv.validate(raw, None, ISSUE_LINE)

    assert result["valid"] is True
    assert result["verdict"] == "CONFIRMED"


def _refuted(evidence: str) -> str:
    return _verdict_json("REFUTED", evidence, None)


def test_accepts_a_refutation_quoting_an_8_char_line_10_lines_away():
    lines = _file_lines("return x", at=ISSUE_LINE + 10)

    result = vv.validate(_refuted("it does `return x` early"), lines, ISSUE_LINE)

    assert result["valid"] is True


def test_accepts_a_refutation_quoting_a_line_10_lines_before():
    lines = _file_lines("return x", at=ISSUE_LINE - 10)

    result = vv.validate(_refuted("it does `return x` early"), lines, ISSUE_LINE)

    assert result["valid"] is True


def test_accepts_a_quote_that_differs_only_in_whitespace_runs():
    lines = _file_lines("    if total is None:\treturn   0")

    result = vv.validate(_refuted(f"guarded by {QUOTED_LINE}"), lines, ISSUE_LINE)

    assert result["valid"] is True


def test_rejects_a_refutation_quoting_no_file_line():
    result = vv.validate(
        _refuted("the code looks fine to me"), _file_lines(), ISSUE_LINE
    )

    _assert_rejected(result, "quote")


def test_rejects_a_refutation_quoting_only_a_line_11_lines_away():
    lines = _file_lines("return x", at=ISSUE_LINE + 11)

    result = vv.validate(_refuted("it does `return x` early"), lines, ISSUE_LINE)

    _assert_rejected(result, "quote")


def test_rejects_a_refutation_quoting_only_a_7_char_line():
    lines = _file_lines("return;")

    result = vv.validate(_refuted("it hits `return;` first"), lines, ISSUE_LINE)

    _assert_rejected(result, "quote")


def test_rejects_a_refutation_quoting_a_line_in_different_letter_case():
    result = vv.validate(_refuted(QUOTED_LINE.upper()), _file_lines(), ISSUE_LINE)

    _assert_rejected(result, "quote")


_COMMENT_MARKERS = ["#", "//", "/*", "*", "--", "<!--", '"""', "'''"]


@pytest.mark.parametrize("marker", _COMMENT_MARKERS)
def test_rejects_a_refutation_quoting_only_a_comment_line(marker):
    comment = f"{marker} {QUOTED_LINE}"
    lines = _file_lines(f"    {comment}")

    result = vv.validate(_refuted(f"it says {comment}"), lines, ISSUE_LINE)

    _assert_rejected(result, "quote")


def test_accepts_a_refutation_quoting_a_comment_line_and_a_code_line():
    lines = _file_lines(f"# {QUOTED_LINE}")
    lines[ISSUE_LINE] = "return total or 0"
    evidence = f"the comment says # {QUOTED_LINE}; the code does return total or 0"

    result = vv.validate(_refuted(evidence), lines, ISSUE_LINE)

    assert result["valid"] is True


def _lines_with_a_span(opener: str, closer: str, body: str) -> list[str]:
    """A file whose line 11 opens a span, line 12 (the issue line) is the
    span's body, and line 13 closes it."""
    lines = _file_lines(body)
    lines[ISSUE_LINE - 2] = opener
    lines[ISSUE_LINE] = closer
    return lines


@pytest.mark.parametrize(
    ("opener", "closer"),
    [
        ('"""', '"""'),
        ("'''", "'''"),
        ("/*", "*/"),
        ("<!--", "-->"),
        ('    """ docstring', 'ends here """'),
    ],
    ids=[
        "docstring",
        "single-quote-docstring",
        "block-comment",
        "html-comment",
        "text-on-marker-lines",
    ],
)
def test_rejects_a_refutation_quoting_only_a_line_inside_a_multi_line_span(
    opener, closer
):
    lines = _lines_with_a_span(opener, closer, f"    {QUOTED_LINE}")

    _assert_rejected(
        vv.validate(_refuted(f"`{QUOTED_LINE}`"), lines, ISSUE_LINE), "quote"
    )


def test_rejects_a_refutation_quoting_only_the_marker_line_of_a_span():
    lines = _lines_with_a_span(f'""" {QUOTED_LINE}', '"""', "filler line 12")

    _assert_rejected(
        vv.validate(_refuted(f"`{QUOTED_LINE}`"), lines, ISSUE_LINE), "quote"
    )


def test_accepts_a_refutation_quoting_code_after_a_span_closes():
    lines = _lines_with_a_span('"""', '"""', "inside the docstring")

    result = vv.validate(_refuted("`filler line 14`"), lines, ISSUE_LINE)

    assert result["valid"] is True


def test_accepts_a_refutation_quoting_code_after_a_one_line_block_comment():
    lines = _file_lines("/* a note that opens and closes here */")
    lines[ISSUE_LINE] = QUOTED_LINE

    result = vv.validate(_refuted(f"`{QUOTED_LINE}`"), lines, ISSUE_LINE)

    assert result["valid"] is True


def test_rejects_a_refutation_quoting_the_one_line_block_comment_itself():
    comment = "/* total is checked for None here */"

    result = vv.validate(_refuted(comment), _file_lines(comment), ISSUE_LINE)

    _assert_rejected(result, "quote")


def _file_with(block: list[str], at: int) -> list[str]:
    """`_file_lines()` with `block` replacing the lines from 1-based `at`."""
    lines = _file_lines()
    lines[at - 1 : at - 1 + len(block)] = block
    return lines


_DOCSTRING_BLOCK = [
    'QUERY = """',
    "SELECT 1",
    '"""',
    "def f():",
    '    """Return',
    '    the total."""',
    "    if not items: return 0",
]


@pytest.mark.parametrize(
    ("quoted", "valid"),
    [
        ("def f():", True),
        ("if not items: return 0", True),
        ('the total."""', False),
        ("SELECT 1", False),
    ],
    ids=[
        "code-after-a-string",
        "code-after-a-docstring",
        "docstring-end",
        "string-body",
    ],
)
def test_a_triple_quote_opened_after_code_on_its_line_starts_a_span(quoted, valid):
    lines = _file_with(_DOCSTRING_BLOCK, 10)

    result = vv.validate(_refuted(f"`{quoted}`"), lines, 13)

    assert result["valid"] is valid, result["error"]


@pytest.mark.parametrize(
    ("opener", "closer"),
    [
        ("foo(); /*", "*/"),
        ('r"""Return the total', '"""'),
        ('x = f"""Return', '"""'),
        ("<p>text <!--", "-->"),
    ],
    ids=["trailing-block-opener", "raw-docstring", "f-string-assignment", "html"],
)
def test_rejects_a_refutation_quoting_only_a_line_in_a_span_opened_mid_line(
    opener, closer
):
    lines = _lines_with_a_span(opener, closer, f"    {QUOTED_LINE}")

    _assert_rejected(
        vv.validate(_refuted(f"`{QUOTED_LINE}`"), lines, ISSUE_LINE), "quote"
    )


@pytest.mark.parametrize(
    ("quoted_at", "valid"), [(25, False), (36, True)], ids=["inside", "after-closer"]
)
def test_a_span_opened_beyond_the_quote_window_still_covers_the_window(
    quoted_at, valid
):
    lines = _file_with(['QUERY = """'], 1)
    lines[31] = '"""'

    result = vv.validate(_refuted(f"`filler line {quoted_at}`"), lines, 30)

    assert result["valid"] is valid, result["error"]


@pytest.mark.parametrize(
    "code",
    ["*p = NULL;", "*args, **kwargs", "--count;", "**kwargs"],
    ids=["pointer-write", "star-args", "decrement", "double-star"],
)
def test_accepts_a_refutation_quoting_code_that_starts_with_an_operator(code):
    lines = _file_lines(code)

    result = vv.validate(_refuted(f"`{code}`"), lines, ISSUE_LINE)

    assert result["valid"] is True


@pytest.mark.parametrize("marker", ["* ", "*/", "-- "])
def test_rejects_a_refutation_quoting_only_a_comment_continuation_line(marker):
    text = f"{marker}{QUOTED_LINE}"

    result = vv.validate(_refuted(text), _file_lines(text), ISSUE_LINE)

    _assert_rejected(result, "quote")


def test_rejects_a_refutation_when_the_file_is_unreadable():
    result = vv.validate(_refuted(f"`{QUOTED_LINE}`"), None, ISSUE_LINE)

    _assert_rejected(result, "unreadable")


@pytest.mark.parametrize("line", [0, -3])
def test_rejects_a_refutation_for_an_issue_line_below_1(line):
    result = vv.validate(_refuted(f"`{QUOTED_LINE}`"), _file_lines(), line)

    _assert_rejected(result, "quote")


def test_accepts_a_quote_window_that_starts_at_the_top_of_the_file():
    lines = _file_lines("return x", at=1)

    result = vv.validate(_refuted("it does `return x` early"), lines, 3)

    assert result["valid"] is True


def test_rejects_a_refutation_quoting_only_a_line_11_lines_before():
    lines = _file_lines("return x", at=ISSUE_LINE - 11)

    result = vv.validate(_refuted("it does `return x` early"), lines, ISSUE_LINE)

    _assert_rejected(result, "quote")


def test_accepts_a_refutation_with_an_empty_failure_scenario():
    raw = _verdict_json("REFUTED", f"`{QUOTED_LINE}` guards it", "")

    assert vv.validate(raw, _file_lines(), ISSUE_LINE)["valid"] is True


def test_rejects_whitespace_only_evidence():
    raw = _verdict_json("CONFIRMED", "  \n\t ", SCENARIO)

    _assert_rejected(vv.validate(raw, _file_lines(), ISSUE_LINE), "evidence")


def test_rejects_a_padded_line_that_is_short_once_trimmed():
    lines = _file_lines("        return;")

    result = vv.validate(_refuted("it hits return; first"), lines, ISSUE_LINE)

    _assert_rejected(result, "quote")


def test_rejects_output_without_a_verdict_key():
    raw = json.dumps({"evidence": "e", "failureScenario": SCENARIO})

    _assert_rejected(vv.validate(raw, _file_lines(), ISSUE_LINE), "verdict")


def test_rejects_a_refutation_for_an_issue_without_a_line():
    result = vv.validate(_refuted(f"`{QUOTED_LINE}`"), _file_lines(), None)

    _assert_rejected(result, "quote")


def test_quote_holds_is_true_for_a_nearby_quoted_line_and_false_otherwise():
    lines = _file_lines()

    assert vv.quote_holds(f"`{QUOTED_LINE}` guards it", lines, ISSUE_LINE) is True
    assert vv.quote_holds("the code looks fine", lines, ISSUE_LINE) is False
    assert vv.quote_holds(QUOTED_LINE, None, ISSUE_LINE) is False
    assert vv.quote_holds(QUOTED_LINE, lines, None) is False


def _run_cli(args: list[str], stdin: str, cwd) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(_SCRIPT), *args],
        input=stdin,
        capture_output=True,
        text=True,
        cwd=cwd,
        env=GIT_ENV,
        timeout=30,
        check=False,
    )


@pytest.mark.parametrize("args", [["--line", "12"], ["--file", "a.py"], []])
def test_cli_usage_error_without_file_or_line_exits_2_with_empty_stdout(args, tmp_path):
    proc = _run_cli(args, _refuted(QUOTED_LINE), tmp_path)

    assert proc.returncode == 2
    assert proc.stdout == ""


@pytest.mark.parametrize("output_from", ["missing.txt", ""], ids=["missing", "empty"])
def test_cli_usage_error_for_an_unreadable_output_file_exits_2(output_from, tmp_path):
    proc = _run_cli(
        ["--file", "a.py", "--line", "1", "--output-from", output_from],
        _refuted(QUOTED_LINE),
        tmp_path,
    )

    assert proc.returncode == 2
    assert proc.stdout == ""
    assert proc.stderr.strip()


def test_accepts_a_cli_verdict_read_from_an_output_file_instead_of_stdin(tmp_path):
    (tmp_path / "reply.txt").write_text(
        _verdict_json("PLAUSIBLE", "an unexcluded boundary", "items is empty"),
        encoding="utf-8",
    )

    proc = _run_cli(
        ["--file", "missing.py", "--line", "1", "--output-from", "reply.txt"],
        "",
        tmp_path,
    )

    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["verdict"] == "PLAUSIBLE"


def test_accepts_a_cli_refutation_checked_against_a_repo_file_from_a_subdirectory(
    tmp_path,
):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, env=GIT_ENV, check=True)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "cart.py").write_text(
        "\n".join(_file_lines()) + "\n", encoding="utf-8"
    )
    evidence = f"line 12 reads `{QUOTED_LINE}`"

    proc = _run_cli(
        ["--file", "./src/cart.py", "--line", str(ISSUE_LINE)],
        _refuted(evidence),
        tmp_path / "src",
    )

    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == {
        "valid": True,
        "verdict": "REFUTED",
        "evidence": evidence,
        "failureScenario": None,
        "reason": None,
        "error": None,
    }


def test_rejects_a_cli_refutation_of_a_missing_file_as_unreadable(tmp_path):
    proc = _run_cli(
        ["--file", "gone.py", "--line", "3"], _refuted(QUOTED_LINE), tmp_path
    )

    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    assert result["valid"] is False
    assert "unreadable" in result["error"]


@pytest.mark.parametrize(
    ("raw", "expected_valid"),
    [
        (_verdict_json("CONFIRMED", "e", SCENARIO), True),
        (_verdict_json("MAYBE", "e", SCENARIO), False),
        ("not json", False),
    ],
    ids=["confirmed", "bad-verdict", "not-json"],
)
def test_cli_does_not_read_the_source_file_unless_the_verdict_is_a_well_formed_refutation(
    tmp_path, monkeypatch, capsys, raw, expected_valid
):
    reply = tmp_path / "reply.txt"
    reply.write_text(raw, encoding="utf-8")

    def forbidden(*_args, **_kwargs):
        raise AssertionError("the source file was read")

    monkeypatch.setattr(vv, "read_lines", forbidden)

    exit_code = vv.main(["--file", "a.py", "--line", "1", "--output-from", str(reply)])

    assert exit_code == 0
    assert json.loads(capsys.readouterr().out)["valid"] is expected_valid
