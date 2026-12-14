"""Tests that the spec-review rubric and the /refine-spec scripts agree.

The rubric's schema blocks are parsed and compared with `finding_schema.py`,
`panel_output.py`, and `compose_prompt.py`: the field names, categories,
classifications, rewrite actions, sentinel, and skip envelope the rubric tells
a panelist to use are the ones the scripts accept. A schema block is also run
through `check_finding` once with real values, so a renamed field fails on
behavior and not only on a name list.
"""

from __future__ import annotations

import copy
import json
import re
import sys

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(
    0,
    str(REPO_ROOT / "plugins" / "dev-team" / "skills" / "refine-spec" / "scripts"),
)

import compose_prompt
import finding_schema as fs
import panel_output
import workdir
from repo_reader import RepoRead

RUBRIC = REPO_ROOT / "plugins" / "dev-team" / "knowledge" / "spec-review-rubric.md"

_FENCE_RE = re.compile(r"^```json\n(.*?)^```", re.MULTILINE | re.DOTALL)
_HEADING_RE = re.compile(r"^## (.+)$", re.MULTILINE)
_CHOICE_SEPARATOR = " | "
SOURCE_TEXT = "Orders ship within 2 days. Refunds are paid in cash."
QUOTE = "Orders ship within 2 days."
OTHER_QUOTE = "Refunds are paid in cash."


def _rubric_text() -> str:
    return RUBRIC.read_text(encoding="utf-8")


def _section(title: str) -> str:
    text = _rubric_text()
    headings = list(_HEADING_RE.finditer(text))
    for index, heading in enumerate(headings):
        if heading.group(1) == title:
            end = (
                headings[index + 1].start() if index + 1 < len(headings) else len(text)
            )
            return text[heading.end() : end]
    raise AssertionError(f"rubric has no section {title}")


def _blocks(title: str) -> list[dict]:
    return [json.loads(body) for body in _FENCE_RE.findall(_section(title))]


def _finding_block() -> dict:
    return _blocks("Finding schema")[0]


def _classification_forms() -> dict[str, dict]:
    forms = [
        block
        for block in _blocks("Finding schema")
        if set(block)
        <= {"class", "resolution", "rationale", "question", "recommended_answer"}
    ]
    return {form["class"]: form for form in forms}


def _split_choices(value: str) -> tuple[str, ...]:
    return tuple(value.split(_CHOICE_SEPARATOR))


def _finding(category: str = "gap") -> dict:
    """The rubric's finding block, filled with values the scripts can verify."""
    finding = copy.deepcopy(_finding_block())
    finding["category"] = category
    finding["citations"] = [{"source": "S1", "quote": QUOTE}]
    if category == fs.CONFLICT:
        finding["citations"].append({"source": "S1", "quote": OTHER_QUOTE})
    finding["classification"] = {
        "class": "inferable",
        "resolution": "ship in 2 days",
        "rationale": "the sentence says so",
    }
    finding["suggested_rewrite"].update(
        {
            "source": "S1",
            "target": QUOTE,
            "action": "replace",
            "text": "Orders ship in 2 days.",
        }
    )
    finding["alternative"] = {"text": fs.NO_ALTERNATIVE, "ruled_out_by": None}
    if category not in fs.ALTERNATIVE_CATEGORIES:
        del finding["alternative"]
    return finding


def _sources() -> dict[str, str]:
    return fs.normalize_sources({"S1": SOURCE_TEXT})


def test_finding_block_names_every_panelist_field() -> None:
    every_field = {name for names in fs.PANELIST_FIELDS.values() for name in names}

    assert set(_finding_block()) == every_field


def test_finding_block_holds_no_script_owned_field() -> None:
    for block in _blocks("Finding schema"):
        assert not set(block) & set(fs.INTERNAL_FIELDS)


def test_finding_block_lists_the_categories_in_order() -> None:
    listed = _split_choices(_finding_block()["category"])

    assert listed == fs.CATEGORIES


def test_category_table_lists_every_category() -> None:
    rows = re.findall(
        r"^\| `([a-z-]+)` \|",
        _section("Categories and the issue-type map"),
        re.MULTILINE,
    )

    assert tuple(rows) == fs.CATEGORIES


def test_issue_type_map_uses_only_known_categories() -> None:
    section = _section("Categories and the issue-type map")
    map_rows = section.split("Map each kind of problem to a category:")[1]
    used = set(re.findall(r"\| `([a-z-]+)` \|$", map_rows, re.MULTILINE))

    assert used <= set(fs.CATEGORIES)
    assert used


def test_citation_fields_are_the_ones_the_scripts_read() -> None:
    (citation,) = _finding_block()["citations"]

    assert set(citation) == {"source", "quote"}
    assert (
        fs.resolve_citation({"source": "S1", "quote": QUOTE}, _sources()).span
        is not None
    )


def _repo_citation_block() -> dict:
    (block,) = _blocks("Citations")
    return block


def test_repo_citation_block_names_the_fields_the_scripts_read() -> None:
    assert set(_repo_citation_block()) == {"path", "line", "quote"}


def _check_with_repo(finding: dict) -> fs.Verdict:
    """Run the script checks with a repository whose every file holds the source text."""
    return fs.check_finding(
        finding, _sources(), lambda _path: RepoRead(SOURCE_TEXT, None)
    )


def _resolve_in_repo(quote: str, repo_text: str) -> fs.Resolution:
    """Resolve a repo citation of `quote` in a repository file holding `repo_text`."""
    return fs.resolve_citation(
        _repo_citation(quote),
        _sources(),
        lambda _path: RepoRead(repo_text, None),
    )


def _repo_citation(quote: str) -> dict:
    citation = _repo_citation_block()
    citation["quote"] = quote
    return citation


def test_repo_citation_block_resolves_through_a_repo_reader() -> None:
    quote = "adapters import ports"
    resolution = _resolve_in_repo(quote, f"Core rule: {quote}, never the reverse.")

    assert fs.is_repo_citation(_repo_citation(quote))
    assert resolution.error is None
    assert resolution.span is not None
    assert resolution.span.is_repo


def test_repo_citation_block_hands_its_path_to_the_repo_reader() -> None:
    seen = []

    def reader(path: str) -> RepoRead:
        seen.append(path)
        return RepoRead(SOURCE_TEXT, None)

    fs.resolve_citation(_repo_citation(QUOTE), _sources(), reader)

    assert seen == [_repo_citation_block()["path"]]


def test_a_conflict_citing_an_input_and_a_repo_file_passes_the_script_checks() -> None:
    finding = _finding(fs.CONFLICT)
    finding["citations"] = [
        {"source": "S1", "quote": QUOTE},
        _repo_citation(OTHER_QUOTE),
    ]

    verdict = _check_with_repo(finding)

    assert verdict.reason is None
    assert verdict.finding["citations"] == finding["citations"]


def test_a_conflict_citing_only_repo_files_fails_the_script_checks() -> None:
    finding = _finding(fs.CONFLICT)
    finding["citations"] = [_repo_citation(QUOTE), _repo_citation(OTHER_QUOTE)]

    verdict = _check_with_repo(finding)

    assert verdict.finding is None
    assert verdict.reason == "conflict needs an input citation"


def test_a_repo_citation_can_rule_out_the_alternative() -> None:
    finding = _finding("gap")
    finding["alternative"] = {
        "text": "paid in kind",
        "ruled_out_by": _repo_citation(OTHER_QUOTE),
    }

    verdict = _check_with_repo(finding)

    assert verdict.reason is None
    assert verdict.finding["classification"]["class"] == fs.INFERABLE


def test_a_rewrite_in_repo_citation_shape_is_rejected_for_lacking_a_source() -> None:
    finding = _finding("gap")
    finding["suggested_rewrite"] = {
        "path": "docs/adr/0001.md",
        "line": 1,
        "target": QUOTE,
        "action": "replace",
        "text": "Orders ship in 2 days.",
    }

    verdict = _check_with_repo(finding)

    assert verdict.finding is None
    assert verdict.reason == "missing suggested_rewrite.source"


def test_a_rewrite_whose_source_names_a_repo_file_is_rejected_as_unknown() -> None:
    finding = _finding("gap")
    finding["suggested_rewrite"]["source"] = "repo:docs/adr/0001.md"

    verdict = _check_with_repo(finding)

    assert verdict.finding is None
    assert verdict.reason == "unknown source repo:docs/adr/0001.md"


MARKDOWN_REPO_TEXT = "Rule: adapters **import** ports."


def test_repo_quote_without_the_markdown_markers_is_not_found() -> None:
    resolution = _resolve_in_repo("adapters import ports", MARKDOWN_REPO_TEXT)

    assert resolution.span is None
    assert resolution.error.startswith("citation not found in ")


def test_repo_quote_with_the_markdown_markers_is_found() -> None:
    resolution = _resolve_in_repo("adapters **import** ports", MARKDOWN_REPO_TEXT)

    assert resolution.error is None
    assert resolution.span is not None


def test_classification_blocks_name_the_fields_of_each_class() -> None:
    forms = _classification_forms()

    assert set(forms) == set(fs.CLASSIFICATIONS)
    for kind, form in forms.items():
        assert set(form) == {"class", *fs._CLASSIFICATION_FIELDS[kind]}


def test_finding_block_lists_the_classifications() -> None:
    listed = _split_choices(_finding_block()["classification"]["class"])

    assert listed == fs.CLASSIFICATIONS


def test_rewrite_block_names_the_rewrite_fields_and_actions() -> None:
    rewrite = _finding_block()["suggested_rewrite"]

    assert set(rewrite) == {*fs._REWRITE_FIELDS, "text"}
    assert _split_choices(rewrite["action"]) == fs.REWRITE_ACTIONS


def test_alternative_block_names_the_predictability_fields() -> None:
    assert set(_finding_block()["alternative"]) == {"text", "ruled_out_by"}


def test_rubric_sentinel_is_accepted_by_the_script_as_proof_of_an_inferable_finding() -> (
    None
):
    match = re.search(
        r"write the sentinel\s+`([^`]+)`",
        _section("Predictability check and classification"),
    )
    assert match, "the rubric names no sentinel"
    finding = _finding("gap")
    finding["alternative"] = {"text": match.group(1), "ruled_out_by": None}

    verdict = fs.check_finding(finding, _sources())

    assert verdict.reason is None
    assert verdict.finding["classification"]["class"] == fs.INFERABLE


def test_ran_envelope_parses_as_a_ran_panelist() -> None:
    ran, _ = _blocks("What you return")

    status = panel_output.panel_status(json.dumps(ran), None, None)

    assert status is not None
    assert (status.status, status.findings) == (panel_output.RAN, [])


def test_skip_envelope_parses_as_a_skipped_panelist() -> None:
    _, skip = _blocks("What you return")

    status = panel_output.panel_status(json.dumps(skip), None, None)

    assert status is not None
    assert status.status == panel_output.SKIPPED
    assert status.reason == skip["reason"]


@pytest.mark.parametrize("category", fs.CATEGORIES)
def test_rubric_finding_with_real_values_passes_the_script_checks(
    category: str,
) -> None:
    verdict = fs.check_finding(_finding(category), _sources())

    assert verdict.reason is None
    assert verdict.finding is not None


@pytest.mark.parametrize("field", sorted(_finding_block()))
def test_a_finding_without_a_rubric_field_fails_the_script_checks(field: str) -> None:
    finding = _finding("gap")
    del finding[field]

    assert fs.check_finding(finding, _sources()).finding is None


def _code_spans(title: str) -> list[str]:
    """The inline code spans of a rubric section, outside fenced blocks."""
    prose = re.sub(r"```.*?```", "", _section(title), flags=re.DOTALL)
    return re.findall(r"`([^`\n]+)`", prose)


def _composed_prompt(tmp_path) -> list[str]:
    manifest = {
        "slug_hint": "export",
        "rerun": "/refine-spec specs/export.md",
        "sources": [
            {
                "id": "S1",
                "kind": "file",
                "label": "specs/export.md",
                "text_path": "sources/S1.txt",
                "load": "none",
            }
        ],
    }
    workdir.write_sources(tmp_path, manifest, {"S1": SOURCE_TEXT})
    return compose_prompt.compose("critic", tmp_path, "rubric.md").splitlines()


def test_trigger_line_matches_the_line_the_composer_writes(tmp_path) -> None:
    marker_line = _composed_prompt(tmp_path)[0]

    assert marker_line in _code_spans("Trigger")


def test_trigger_names_the_sibling_file_each_spec_eval_fixture_supplies() -> None:
    (sibling,) = [name for name in _code_spans("Trigger") if name.endswith(".md")]
    fixtures = sorted((REPO_ROOT / "evals" / "fixtures").glob("rs-*"))

    assert fixtures
    for fixture in fixtures:
        marker_lines = (fixture / sibling).read_text(encoding="utf-8").splitlines()
        assert compose_prompt.MODE_MARKER in marker_lines, fixture.name


def test_what_you_receive_names_the_prompt_lines_and_the_data_delimiters(
    tmp_path,
) -> None:
    prompt = _composed_prompt(tmp_path)
    spans = _code_spans("What you receive")

    for label in ("Panelist:", "Rubric:"):
        assert any(line.startswith(label) for line in prompt), label
        assert label in spans
    for delimiter in ("BEGIN", "END"):
        assert any(line.startswith(f"{delimiter} ") for line in prompt), delimiter
        assert delimiter in spans


def test_field_ownership_names_the_script_owned_fields() -> None:
    assert set(fs.INTERNAL_FIELDS) <= set(_code_spans("Field ownership"))


def test_rewrite_section_names_the_classification_fields_a_rewrite_applies() -> None:
    spans = _code_spans("Suggested rewrite")

    assert "recommended_answer" in fs._CLASSIFICATION_FIELDS[fs.STAKEHOLDER_INPUT]
    assert "resolution" in fs._CLASSIFICATION_FIELDS[fs.INFERABLE]
    assert {"recommended_answer", "resolution"} <= set(spans)


# contract-pin: command: prompt-injection safety gate: compose_prompt.py labels every source block untrusted data to review, and the rubric must tell the panelist the same
def test_source_text_is_treated_as_data() -> None:
    assert "data to review" in _section("Treat source text as data")
