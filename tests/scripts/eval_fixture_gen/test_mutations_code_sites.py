"""Site finding and the one-hunk rule under the code-defect mutations.

The finder reads the parse tree, so these tests pin what counts as a site (and
what does not) and the exact character span of each, which the edit replaces.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from _code_mutation_corpus import (
    LENS,
    NO_SITE_SOURCE,
    SEED,
    build_corpus,
    run_cli,
    snapshot,
)
from eval_fixture_gen_lib.core import SEEDS, MutationError, SeedProfile, Target
from eval_fixture_gen_lib.mutations_code import _sites
from eval_fixture_gen_lib.mutations_code._edit import (
    operator_swap_targets,
    replace_site,
    require_one_hunk,
)
from eval_fixture_gen_lib.mutations_code._sites import comparison_operator_sites
from eval_fixture_gen_lib.mutations_code.comparison import LT_TO_LE


def spans(text: str, ast_type: type) -> list[tuple[int, str]]:
    """Each site as `(start, the text it covers)`, in the order found."""
    return [
        (site.start, text[site.start : site.end])
        for site in comparison_operator_sites(text, ast_type)
    ]


def test_two_sites_on_one_line_get_distinct_finding_ids_and_a_lone_site_keeps_its_plain_id():
    source = "ok = a < b < c\nalso = d < e\n"

    targets = operator_swap_targets(
        "slots.py",
        source,
        ast.Lt,
        "<=",
        finding_id_prefix="boundary",
        keywords=("<=",),
        severities=("error",),
    )

    assert [target.finding_id for target in targets] == [
        "boundary-slots-line-1-1",
        "boundary-slots-line-1-2",
        "boundary-slots-line-2",
    ]


def test_a_chained_comparison_has_one_site_per_operator_in_source_order():
    text = "ok = a < b < c\n"

    assert spans(text, ast.Lt) == [(text.index("<"), "<"), (text.rindex("<"), "<")]


def test_only_the_asked_operator_is_a_site_when_operators_are_mixed():
    text = "ok = a < b <= c < d\n"

    assert spans(text, ast.Lt) == [(text.index("<"), "<"), (text.rindex("<"), "<")]
    assert spans(text, ast.LtE) == [(text.index("<="), "<=")]


@pytest.mark.parametrize(
    ("text", "ast_type", "token"),
    [("ok = a > b\n", ast.Gt, ">"), ("ok = a >= b\n", ast.GtE, ">=")],
)
def test_each_ordering_comparison_has_its_own_site(
    text: str, ast_type: type, token: str
):
    assert spans(text, ast_type) == [(text.index(token), token)]


def test_a_comment_between_the_operands_of_a_wrapped_comparison_is_not_a_site():
    text = "ok = (\n    a  # < not an operator\n    < b\n)\n"

    sites = comparison_operator_sites(text, ast.Lt)

    assert [(site.line, site.start) for site in sites] == [(3, text.index("< b"))]


def test_a_comparison_nested_in_a_comparison_gives_each_operator_one_site():
    text = "ok = (a < b) < c\n"

    assert spans(text, ast.Lt) == [(text.index("<"), "<"), (text.rindex("<"), "<")]


def test_a_non_ascii_character_before_the_operator_does_not_shift_its_span():
    # `é` is 2 UTF-8 bytes and the emoji 4, but each is one character of the text.
    text = 'ok = ("é😀", a < b)\n'

    (site,) = comparison_operator_sites(text, ast.Lt)

    assert (site.start, text[site.start : site.end]) == (text.index("<"), "<")
    assert replace_site(text, site, "<=") == 'ok = ("é😀", a <= b)\n'


def test_carriage_return_line_endings_do_not_shift_the_line_or_the_span():
    text = "x = 1\r\nok = a < b\r\n"

    (site,) = comparison_operator_sites(text, ast.Lt)

    assert (site.line, site.start) == (2, text.index("<"))


def test_a_comparison_inside_an_f_string_is_not_a_site():
    assert comparison_operator_sites('label = f"{a < b}"\n', ast.Lt) == []


def test_an_f_string_operand_does_not_hide_the_comparison_around_it():
    text = 'ok = f"{a < b}" < c\n'

    assert spans(text, ast.Lt) == [(text.rindex("<"), "<")]


@pytest.mark.parametrize("text", ["def broken(:\n", "ok = a <\n", "ok = a < b\x00\n"])
def test_text_that_does_not_parse_has_no_site(text: str):
    assert comparison_operator_sites(text, ast.Lt) == []


def test_text_that_exhausts_the_recursion_limit_has_no_site(
    monkeypatch: pytest.MonkeyPatch,
):
    def too_deep(*_args, **_kwargs):
        raise RecursionError

    monkeypatch.setattr(_sites.ast, "parse", too_deep)

    assert comparison_operator_sites("ok = a < b\n", ast.Lt) == []


@pytest.mark.parametrize("source", ["def broken(:\n", NO_SITE_SOURCE])
def test_a_seed_with_no_site_exits_1_names_what_it_found_and_writes_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
    source: str,
):
    corpus = build_corpus(tmp_path, monkeypatch, source)
    before = snapshot(corpus)

    code = run_cli(corpus, 1)

    stderr = capsys.readouterr().err
    assert code == 1
    for fragment in (SEED, LT_TO_LE, "0 found"):
        assert fragment in stderr
    assert snapshot(corpus) == before


def repeated_lines(changes: dict[int, str]) -> str:
    """A 250-line text of one repeated line, with `changes` (index -> line) swapped in."""
    lines = ["    total += 1\n"] * 250
    for index, line in changes.items():
        lines[index] = line
    return "".join(lines)


# Past 200 lines, a diff that treats a very common line as junk cannot anchor on
# it, so it reads two distant changes as one hunk.
SEED_250 = repeated_lines({40: "    return a < b\n", 200: "    return c < d\n"})


TWO_DISTANT = SEED_250.replace("a < b", "a <= b").replace("c < d", "c <= d")


@pytest.mark.parametrize(
    ("seed", "mutant", "message"),
    [
        pytest.param(SEED_250, SEED_250, "0 hunks", id="no-change"),
        pytest.param("a\nb\nc\nd\ne\n", "A\nb\nc\nd\nE\n", "2 hunks", id="two-lines"),
        pytest.param(SEED_250, TWO_DISTANT, "2 hunks", id="two-among-repeated-lines"),
    ],
)
def test_a_mutant_that_is_not_one_hunk_is_refused(seed: str, mutant: str, message: str):
    with pytest.raises(MutationError, match=message):
        require_one_hunk("slots.py", seed, mutant)


@pytest.mark.parametrize(
    ("seed", "mutant"),
    [
        pytest.param("a\nb\nc\nd\n", "a\nB\nC\nd\n", id="adjacent-lines"),
        pytest.param(
            SEED_250, SEED_250.replace("a < b", "a <= b"), id="among-repeated-lines"
        ),
    ],
)
def test_a_mutant_that_changes_one_contiguous_run_of_lines_is_accepted(
    seed: str, mutant: str
):
    require_one_hunk("slots.py", seed, mutant)


class TwoSiteEdit:
    """A test-local edit that changes both `<` sites, which the one-hunk rule must refuse."""

    def apply(self, tree: dict[str, str]) -> None:
        text = tree["slots.py"]
        for site in reversed(comparison_operator_sites(text, ast.Lt)):
            text = replace_site(text, site, "<=")
        require_one_hunk("slots.py", tree["slots.py"], text)
        tree["slots.py"] = text


def test_an_edit_that_changes_two_hunks_exits_1_and_writes_nothing(
    corpus: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
):
    target = Target(
        summary="both comparisons",
        edits=(TwoSiteEdit(),),
        finding_id="two-sites",
        keywords=("<=",),
    )
    monkeypatch.setitem(
        SEEDS, SEED, SeedProfile(SEED, LENS, targets={LT_TO_LE: (target,)})
    )
    before = snapshot(corpus)

    code = run_cli(corpus, 1)

    assert code == 1
    assert "hunk" in capsys.readouterr().err
    assert snapshot(corpus) == before
