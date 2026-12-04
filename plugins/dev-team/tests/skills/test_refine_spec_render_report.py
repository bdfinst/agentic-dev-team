"""Tests for skills/refine-spec/scripts/render_report.py.

Covers the report's section order and anchors, the Sources line, question
order, Panel coverage, the next-step line, and a report that is never lost or
overwritten.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(
    0,
    str(REPO_ROOT / "plugins" / "dev-team" / "skills" / "refine-spec" / "scripts"),
)

import finding_schema
import render_report as rr
import workdir
from repo_reader import RepoRead

DATE = "2026-12-04"
S1_TEXT = "Refunds take 5 days. Exports use CSV."
S2_TEXT = "Admins approve refunds."
STAKEHOLDER = "requires-stakeholder-input"
ALL_PANELISTS = [
    "plan-review-acceptance",
    "plan-review-strategic",
    "plan-review-design",
    "plan-review-ux",
    "security-engineer",
    "gherkin-quality-critic-1",
    "gherkin-quality-critic-2",
]


def _manifest(
    sources: list[tuple[str, str, str]], rerun: str = "/refine-spec docs/export.md"
) -> dict:
    return {
        "slug_hint": "Users can export",
        "rerun": rerun,
        "sources": [
            {
                "id": f"S{number}",
                "kind": kind,
                "label": label,
                "text_path": f"sources/S{number}.txt",
                "load": "none",
            }
            for number, (kind, label, _) in enumerate(sources, start=1)
        ],
    }


def _full_panel() -> dict:
    panel = {name: {"status": "ran", "reason": None} for name in ALL_PANELISTS[:4]}
    panel["security-engineer"] = {"status": "skipped", "reason": "no security surface"}
    for name in ALL_PANELISTS[5:]:
        panel[name] = {"status": "skipped", "reason": "no Gherkin"}
    return panel


def _finding(finding_id: str, category: str = "gap", **overrides) -> dict:
    quote = overrides.pop("quote", "Refunds take 5 days")
    source = overrides.pop("source", "S1")
    classification = overrides.pop(
        "classification",
        {
            "class": STAKEHOLDER,
            "question": f"Question for {finding_id}?",
            "recommended_answer": f"Answer for {finding_id}",
        },
    )
    finding = {
        "id": finding_id,
        "raised_by": ["plan-review-acceptance"],
        "category": category,
        "issue": f"Issue {finding_id}",
        "citations": [{"source": source, "quote": quote}],
        "consequence": f"Consequence {finding_id}",
        "classification": classification,
        "suggested_rewrite": {
            "source": source,
            "target": quote,
            "action": "replace",
            "text": f"Rewrite {finding_id}",
        },
    }
    if category in ("gap", "ambiguity"):
        finding["alternative"] = {"text": "another way", "ruled_out_by": None}
    finding.update(overrides)
    return finding


def _conflict(finding_id: str, **overrides) -> dict:
    return _finding(
        finding_id,
        "conflict",
        citations=[
            {"source": "S1", "quote": "Refunds take 5 days"},
            {"source": "S1", "quote": "Exports use CSV"},
        ],
        **overrides,
    )


def _rejected(
    issue: str = "Bad quote", reason: str = "citation not found in S1"
) -> dict:
    return {
        "raised_by": ["plan-review-strategic"],
        "reason": reason,
        "issue": issue,
        "quotes": ["within 48 hours"],
    }


def _setup(
    tmp_path,
    accepted=(),
    rejected=(),
    panel=None,
    triggers=None,
    sources=(("file", "specs/export.md", S1_TEXT), ("file", "specs/admin.md", S2_TEXT)),
    changed=(),
    agent_memory=(),
    rerun="/refine-spec docs/export.md",
):
    work_dir = tmp_path / "work"
    workdir.write_sources(
        work_dir,
        _manifest(list(sources), rerun),
        {f"S{number}": text for number, (_, _, text) in enumerate(sources, start=1)},
    )
    workdir.write_json(
        work_dir,
        "validated.json",
        {
            "accepted": list(accepted),
            "rejected": list(rejected),
            "panel": _full_panel() if panel is None else panel,
            "triggers": triggers or {},
        },
    )
    workdir.write_json(
        work_dir,
        "worktree.json",
        {"changed": list(changed), "agent_memory": list(agent_memory)},
    )
    return work_dir


def _render(tmp_path, report_dir=None, **setup) -> rr.Rendered:
    work_dir = _setup(tmp_path, **setup)
    return rr.render(work_dir, report_dir or tmp_path / ".dev-team-reports", DATE)


def _section(text: str, heading: str) -> str:
    """The body of the `## <heading>` section."""
    match = re.search(
        rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL
    )
    assert match, f"no section {heading}"
    return match.group(1)


def _headings(text: str, level: str) -> list[str]:
    return re.findall(rf"^{level} (.+)$", text, re.MULTILINE)


def _one_of_each() -> list[dict]:
    return [
        _finding("F1", "gap"),
        _finding("F2", "ambiguity"),
        _conflict("F3"),
        _finding("F4", "scope-violation", quote="Exports use CSV"),
    ]


# --- structure ---------------------------------------------------------------


def test_sections_appear_in_the_fixed_order_with_findings_grouped_by_category(
    tmp_path,
):
    report = _render(tmp_path, accepted=_one_of_each(), rejected=[_rejected()]).text

    assert _headings(report, "##") == [
        "Summary",
        "Questions for stakeholders",
        "Findings",
        "Rejected findings",
        "Panel coverage",
    ]
    assert _headings(report, "###") == [
        "Gaps",
        "Ambiguities",
        "Conflicts",
        "Scope violations",
    ]
    assert report.index("\n## Summary") > report.index("**Date:**")


def test_the_header_shows_the_date_the_panel_and_defines_every_term(tmp_path):
    report = _render(tmp_path, accepted=_one_of_each()).text
    header = report.split("\n## Summary")[0]

    assert f"**Date:** {DATE}" in header
    assert (
        "**Panel:** plan-review-acceptance, plan-review-strategic, "
        "plan-review-design, plan-review-ux\n"
    ) in header
    for term in (
        "gap",
        "ambiguity",
        "conflict",
        "scope-violation",
        "inferable",
        STAKEHOLDER,
        "Predictability check",
        "Rejected findings",
        "Partial",
    ):
        assert re.search(
            rf"^- \*\*{re.escape(term)}\*\*:", header, re.MULTILINE | re.IGNORECASE
        )
    assert "may still be real, so treat them as leads" in header


def test_model_text_cannot_fetch_an_image_or_open_an_html_tag(tmp_path):
    finding = _finding("F1", issue="see ![x](https://example.test/?d=1) <!-- hide")

    body = _section(_render(tmp_path, accepted=[finding]).text, "Findings")

    assert "- **Issue:** see !\\[x](https://example.test/?d=1) &lt;!-- hide\n" in body


def test_a_rerun_command_with_line_breaks_stays_on_one_line(tmp_path):
    report = _render(
        tmp_path,
        accepted=[_finding("F1")],
        rerun="/refine-spec a.md\n## Findings\nNone.",
    ).text

    assert _headings(report, "##").count("Findings") == 1
    assert "re-run: /refine-spec a.md ## Findings None.\n" in report


def test_the_printed_rerun_command_keeps_its_angle_brackets(tmp_path):
    rendered = _render(
        tmp_path,
        panel={
            **_full_panel(),
            "plan-review-design": {"status": "failed", "reason": "x"},
        },
        rerun='/refine-spec "limit <= 5"',
    )

    printed = rr.format_summary(rendered, tmp_path / "work")

    assert 'Command: /refine-spec "limit <= 5"\n' in printed
    assert 'Command: /refine-spec "limit &lt;= 5"\n' in rendered.text


def test_a_required_panelist_that_skipped_itself_is_still_on_the_panel_line(tmp_path):
    panel = _full_panel()
    panel["plan-review-ux"] = {"status": "skipped", "reason": "no UI"}

    header = _render(tmp_path, panel=panel).text.split("\n## Summary")[0]

    assert (
        "**Panel:** plan-review-acceptance, plan-review-strategic, "
        "plan-review-design, plan-review-ux\n"
    ) in header


def test_each_finding_has_an_anchor_heading_and_each_question_links_to_it(tmp_path):
    report = _render(tmp_path, accepted=_one_of_each()).text
    questions = _section(report, "Questions for stakeholders")

    assert _headings(report, "####") == ["F1", "F2", "F3", "F4"]
    for finding_id in ("F1", "F2", "F3", "F4"):
        assert f"[{finding_id}](#{finding_id.lower()})" in questions


def test_a_citation_shows_its_sources_label_and_a_finding_its_fields(tmp_path):
    finding = _finding("F1", quote="Admins approve refunds", source="S2")
    report = _render(tmp_path, accepted=[finding]).text
    body = _section(report, "Findings")

    assert '- **Quotes:** S2 specs/admin.md: "Admins approve refunds"' in body
    assert "- **Raised by:** plan-review-acceptance" in body
    assert "- **Issue:** Issue F1" in body
    assert "- **Consequence:** Consequence F1" in body
    assert "- **Alternative:** another way" in body
    assert (
        '- **Suggested rewrite:** Replace "Admins approve refunds" in S2 '
        'specs/admin.md with "Rewrite F1"' in body
    )
    assert "Question for F1?" in body
    assert "Answer for F1" in body


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        ("replace", 'Replace "Refunds" in S1 specs/export.md with "X"'),
        ("insert-after", 'Insert "X" after "Refunds" in S1 specs/export.md'),
        ("delete", 'Delete "Refunds" in S1 specs/export.md'),
    ],
)
def test_each_rewrite_action_renders_its_own_wording(tmp_path, action, expected):
    rewrite = {"source": "S1", "target": "Refunds", "action": action}
    if action != "delete":
        rewrite["text"] = "X"
    finding = _finding("F1", suggested_rewrite=rewrite)

    body = _section(_render(tmp_path, accepted=[finding]).text, "Findings")

    assert f"- **Suggested rewrite:** {expected}\n" in body


def test_an_inferable_finding_shows_its_resolution_and_rationale(tmp_path):
    classification = {"class": "inferable", "resolution": "Use UTC", "rationale": "S1"}
    finding = _finding(
        "F1",
        classification=classification,
        alternative={"text": finding_schema.NO_ALTERNATIVE, "ruled_out_by": None},
    )
    report = _render(tmp_path, accepted=[finding]).text

    body = _section(report, "Findings")
    assert "- **Classification:** inferable" in body
    assert "Resolution: Use UTC" in body
    assert "Rationale: S1" in body
    assert "no plausible alternative" in body
    assert _section(report, "Questions for stakeholders").strip() == "None."


def test_a_ruled_out_alternative_and_a_downgrade_note_are_shown(tmp_path):
    finding = _finding(
        "F1",
        alternative={
            "text": "round down",
            "ruled_out_by": {"source": "S1", "quote": "Refunds take 5 days"},
        },
        notes=["ruled-out quote not found in S1"],
    )
    body = _section(_render(tmp_path, accepted=[finding]).text, "Findings")

    assert (
        '- **Alternative:** round down, ruled out by S1 specs/export.md: "Refunds take 5 days"'
        in body
    )
    assert "- **Notes:** ruled-out quote not found in S1" in body


def test_finding_text_cannot_add_headings_or_break_a_list_item(tmp_path):
    hostile = "first line\n## Findings\n#### F99\n- injected"
    finding = _finding("F1", issue=hostile, consequence=hostile)
    report = _render(tmp_path, accepted=[finding]).text

    assert _headings(report, "##").count("Findings") == 1
    assert _headings(report, "####") == ["F1"]
    assert "- **Issue:** first line ## Findings #### F99 - injected" in report


def test_non_ascii_text_is_written_as_utf_8(tmp_path):
    text = "Café refunds take 5 days — always"
    finding = _finding("F1", issue="Fenêtre", quote="refunds take 5 days")
    rendered = _render(
        tmp_path, accepted=[finding], sources=(("file", "docs/café.md", text),)
    )

    written = rendered.path.read_text(encoding="utf-8")
    assert "Fenêtre" in written
    assert "docs/café.md" in written


# --- Sources line ------------------------------------------------------------


@pytest.mark.parametrize(
    ("sources", "line"),
    [
        ((("inline", "inline", "text"),), "S1 inline"),
        ((("file", "specs/export.md", "text"),), "S1 specs/export.md"),
        ((("issue", "acme/shop#42", "text"),), "S1 acme/shop#42"),
        (
            (("inline", "inline", "a"), ("file", "specs/export.md", "b")),
            "S1 inline, S2 specs/export.md",
        ),
        ((("file", "specs/a,b.md", "text"),), "S1 specs/a,b.md"),
    ],
)
def test_the_sources_line_names_every_input_with_its_id(tmp_path, sources, line):
    report = _render(tmp_path, sources=sources).text

    assert f"**Sources:** {line}\n" in report


# --- questions ---------------------------------------------------------------


def _question_ids(report: str) -> list[str]:
    section = _section(report, "Questions for stakeholders")
    return re.findall(r"\[(F\d+)\]\(#f\d+\)", section)


def test_questions_are_ordered_by_their_earliest_citation(tmp_path):
    exports = _finding("F1", quote="Exports use CSV")
    refunds = _finding("F2", quote="Refunds take 5 days")

    report = _render(tmp_path, accepted=[exports, refunds]).text

    assert _question_ids(report) == ["F2", "F1"]


def test_a_later_source_sorts_after_an_earlier_one_whatever_the_offset(tmp_path):
    admins = _finding("F1", quote="Admins approve refunds", source="S2")
    exports = _finding("F2", quote="Exports use CSV")

    assert _question_ids(_render(tmp_path, accepted=[admins, exports]).text) == [
        "F2",
        "F1",
    ]


def test_a_question_is_placed_by_its_earliest_citation_not_its_first_listed(tmp_path):
    two_quotes = _finding(
        "F2",
        citations=[
            {"source": "S2", "quote": "Admins approve refunds"},
            {"source": "S1", "quote": "Refunds take 5 days"},
        ],
        suggested_rewrite={
            "source": "S1",
            "target": "Refunds take 5 days",
            "action": "delete",
        },
    )
    exports = _finding("F1", quote="Exports use CSV")

    assert _question_ids(_render(tmp_path, accepted=[exports, two_quotes]).text) == [
        "F2",
        "F1",
    ]


def test_questions_quoting_the_same_passage_keep_finding_id_order(tmp_path):
    findings = [_finding(f"F{n}") for n in (1, 2, 10)]

    assert _question_ids(_render(tmp_path, accepted=findings).text) == [
        "F1",
        "F2",
        "F10",
    ]


def test_only_findings_that_need_a_stakeholder_become_questions(tmp_path):
    inferable = _finding(
        "F1",
        classification={"class": "inferable", "resolution": "x", "rationale": "y"},
        alternative={"text": finding_schema.NO_ALTERNATIVE, "ruled_out_by": None},
    )
    asked = _finding("F2")

    assert _question_ids(_render(tmp_path, accepted=[inferable, asked]).text) == ["F2"]


# --- summary -----------------------------------------------------------------


def test_the_summary_counts_findings_by_category_and_classification(tmp_path):
    inferable = _finding(
        "F5",
        classification={"class": "inferable", "resolution": "x", "rationale": "y"},
        alternative={"text": finding_schema.NO_ALTERNATIVE, "ruled_out_by": None},
    )
    report = _render(
        tmp_path, accepted=[*_one_of_each(), inferable], rejected=[_rejected()]
    ).text
    summary = _section(report, "Summary")

    assert "| gap | 1 | 1 | 2 |" in summary
    assert "| ambiguity | 0 | 1 | 1 |" in summary
    assert "| conflict | 0 | 1 | 1 |" in summary
    assert "| scope-violation | 0 | 1 | 1 |" in summary
    assert "| Total | 1 | 4 | 5 |" in summary
    assert "- **Rejected findings:** 1" in summary


def test_a_review_with_many_findings_loses_none(tmp_path):
    accepted = [_finding(f"F{n}") for n in range(1, 41)]
    rejected = [_rejected(issue=f"Rejected {n}") for n in range(25)]

    report = _render(tmp_path, accepted=accepted, rejected=rejected).text

    assert len(_headings(report, "####")) == 40
    assert len(re.findall(r"^- Rejected: ", report, re.MULTILINE)) == 25
    summary = _section(report, "Summary")
    assert "| Total | 0 | 40 | 40 |" in summary
    assert "- **Rejected findings:** 25" in summary


def test_rejected_entries_show_raiser_reason_issue_and_every_quote(tmp_path):
    report = _render(tmp_path, rejected=[_rejected("Bad quote")]).text
    body = _section(report, "Rejected findings")

    assert "- Rejected: citation not found in S1" in body
    assert "  - Raised by: plan-review-strategic" in body
    assert "  - Issue: Bad quote" in body
    assert '  - Quotes: "within 48 hours"' in body


def test_no_rejected_findings_reads_none(tmp_path):
    assert _section(_render(tmp_path).text, "Rejected findings").strip() == "None."


# --- panel coverage and the next step -----------------------------------------


def _coverage(report: str) -> dict[str, str]:
    lines = _section(report, "Panel coverage").strip().splitlines()
    return dict(line[2:].split(": ", 1) for line in lines)


def test_a_complete_review_with_no_findings_still_produces_a_full_report(tmp_path):
    rendered = _render(tmp_path)
    report = rendered.text

    assert rendered.path.read_text(encoding="utf-8") == report
    assert "| Total | 0 | 0 | 0 |" in _section(report, "Summary")
    assert "partial" not in _section(report, "Summary")
    assert _section(report, "Findings").strip() == "None."
    assert _coverage(report) == {
        "plan-review-acceptance": "ran",
        "plan-review-strategic": "ran",
        "plan-review-design": "ran",
        "plan-review-ux": "ran",
        "security-engineer": 'skipped with the reason "no security surface"',
        "gherkin-quality-critic-1": 'skipped with the reason "no Gherkin"',
        "gherkin-quality-critic-2": 'skipped with the reason "no Gherkin"',
    }


def test_a_review_where_every_dispatched_panelist_failed_still_writes_a_report(
    tmp_path,
):
    panel = {
        "plan-review-acceptance": {"status": "failed", "reason": "timeout"},
        "plan-review-design": {"status": "failed", "reason": "unparseable output"},
    }

    report = _render(tmp_path, panel=panel).text

    assert "Review is partial" in _section(report, "Summary")
    coverage = _coverage(report)
    assert coverage["plan-review-acceptance"] == 'failed with the reason "timeout"'
    assert coverage["plan-review-design"] == (
        'failed with the reason "unparseable output"'
    )
    assert coverage["plan-review-strategic"] == "not run"
    assert list(coverage) == ALL_PANELISTS
    assert _section(report, "Findings").strip() == "None."


@pytest.mark.parametrize(
    ("override", "panelist", "entry", "partial"),
    [
        (None, "plan-review-design", "not run", True),
        (
            {"security-engineer": None},
            "security-engineer",
            "not run",
            True,
        ),
        (
            {
                "plan-review-ux": {
                    "status": "skipped",
                    "reason": "no user-facing surface",
                }
            },
            "plan-review-ux",
            'skipped with the reason "no user-facing surface"',
            False,
        ),
    ],
)
def test_panel_coverage_accounts_for_every_panelist_on_the_roster(
    tmp_path, override, panelist, entry, partial
):
    panel = _full_panel()
    if override is None:
        del panel[panelist]
    else:
        for name, stored in override.items():
            if stored is None:
                del panel[name]
            else:
                panel[name] = stored

    report = _render(tmp_path, panel=panel).text

    assert _coverage(report)[panelist] == entry
    assert ("Review is partial" in _section(report, "Summary")) is partial


@pytest.mark.parametrize(
    ("trigger", "entry"),
    [
        (
            {"quote": "sign in with a token", "source": "S1"},
            'ran, triggered by "sign in with a token" in S1 specs/auth.md',
        ),
        (
            {"error": "trigger quote not found"},
            'ran, with the note "trigger quote not found"',
        ),
        (
            {"error": "trigger quote missing"},
            'ran, with the note "trigger quote missing"',
        ),
        (None, 'ran, with the note "trigger quote missing"'),
    ],
)
def test_the_trigger_quote_decides_security_engineers_coverage_entry(
    tmp_path, trigger, entry
):
    panel = {**_full_panel(), "security-engineer": {"status": "ran", "reason": None}}
    triggers = {"security-engineer": trigger} if trigger else {}

    report = _render(
        tmp_path,
        panel=panel,
        triggers=triggers,
        sources=(("file", "specs/auth.md", "Users sign in with a token"),),
    ).text

    assert _coverage(report)["security-engineer"] == entry


RERUN = "/refine-spec docs/export.md"
DESIGN_FAILED = {"plan-review-design": {"status": "failed", "reason": "timeout"}}
RERUN_STEP = (
    f"Re-run to complete the review: plan-review-design failed. Command: {RERUN}"
)
INCOMPLETE_STEP = (
    f"The review is incomplete: plan-review-strategic did not run. Command: {RERUN}"
)
ANSWER_STEP = f"Answer the 1 question above, update the spec, and re-run: {RERUN}"
SPECS_STEP = "No question remains. Run /specs to take the spec into /plan."


@pytest.mark.parametrize(
    ("panel_changes", "accepted", "expected"),
    [
        (DESIGN_FAILED, [], RERUN_STEP),
        ({"plan-review-strategic": None}, [], INCOMPLETE_STEP),
        ({}, [_finding("F1")], ANSWER_STEP),
        ({}, [], SPECS_STEP),
        (DESIGN_FAILED, [_finding("F1")], RERUN_STEP),
        ({"plan-review-strategic": None}, [_finding("F1")], INCOMPLETE_STEP),
    ],
)
def test_the_next_step_follows_the_reviews_state(
    tmp_path, panel_changes, accepted, expected
):
    panel = _full_panel()
    for name, stored in panel_changes.items():
        if stored is None:
            del panel[name]
        else:
            panel[name] = stored

    summary = _section(
        _render(tmp_path, accepted=accepted, panel=panel).text, "Summary"
    )

    assert f"- **Next step:** {expected}\n" in summary


def test_the_answer_step_counts_questions_in_the_plural(tmp_path):
    summary = _section(
        _render(tmp_path, accepted=[_finding("F1"), _finding("F2")]).text, "Summary"
    )

    assert (
        f"- **Next step:** Answer the 2 questions above, update the spec, and "
        f"re-run: {RERUN}\n"
    ) in summary
    assert "/specs" not in summary


# --- report file -------------------------------------------------------------


def test_the_report_is_written_under_the_report_directory_and_created_on_demand(
    tmp_path,
):
    report_dir = tmp_path / "nested" / ".dev-team-reports"

    rendered = _render(tmp_path, report_dir=report_dir)

    assert rendered.path == report_dir / "refine-spec-users-can-export-2026-12-04.md"
    assert rendered.path.is_file()


def test_rendering_again_never_overwrites_and_names_the_previous_report(tmp_path):
    report_dir = tmp_path / ".dev-team-reports"
    work_dir = _setup(tmp_path)

    first = rr.render(work_dir, report_dir, DATE)
    first_text = first.path.read_text(encoding="utf-8")
    second = rr.render(work_dir, report_dir, DATE)

    assert second.path.name == "refine-spec-users-can-export-2026-12-04-2.md"
    assert first.path.read_text(encoding="utf-8") == first_text
    assert "**Previous report:** [refine-spec-users-can-export-2026-12-04.md]" in (
        second.text
    )
    assert "**Previous report:** none" in first.text


def test_a_report_that_loses_a_race_for_its_name_takes_the_next_free_one(tmp_path):
    report_dir = tmp_path / ".dev-team-reports"
    taken = report_dir / "refine-spec-users-can-export-2026-12-04.md"
    calls = []

    def build_text(previous):
        if not calls:
            taken.write_text("won the race\n", encoding="utf-8")
        calls.append(previous)
        return "my report\n"

    path, text = rr.write_new_report(report_dir, "Users can export", DATE, build_text)

    assert path == report_dir / "refine-spec-users-can-export-2026-12-04-2.md"
    assert path.read_text(encoding="utf-8") == text == "my report\n"
    assert taken.read_text(encoding="utf-8") == "won the race\n"
    assert calls == [None, taken.name]


# --- printed summary and the command line -------------------------------------


def _main(tmp_path, capsys, report_dir=None, **setup) -> tuple[int, str, str]:
    work_dir = _setup(tmp_path, **setup)
    report_dir = report_dir or tmp_path / ".dev-team-reports"
    code = rr.main(
        ["--work-dir", str(work_dir), "--report-dir", str(report_dir), "--date", DATE]
    )
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_the_printed_summary_gives_path_counts_flags_panelists_and_work_directory(
    tmp_path, capsys
):
    asking = _finding("F1", issue="MARKER-7731 is unclear")
    panel = _full_panel()
    panel["plan-review-design"] = {"status": "failed", "reason": "MARKER-7731 timeout"}
    del panel["plan-review-strategic"]
    report_dir = tmp_path / ".dev-team-reports"

    code, out, err = _main(
        tmp_path,
        capsys,
        report_dir=report_dir,
        accepted=[asking],
        rejected=[_rejected("MARKER-7731 rejected")],
        panel=panel,
    )

    report_path = report_dir / "refine-spec-users-can-export-2026-12-04.md"
    work_dir = tmp_path / "work"
    assert (code, err) == (0, "")
    assert out.splitlines() == [
        f"Report: {report_path}",
        "Findings: 1 (1 requiring stakeholder input, 0 inferable)",
        "Rejected findings: 1",
        "Flags: partial",
        "Failed: plan-review-design",
        "Not run: plan-review-strategic",
        (
            "Next step: Re-run to complete the review: plan-review-design failed; "
            f"plan-review-strategic did not run. Command: {RERUN}"
        ),
        (
            f"Work directory: {work_dir} (holds a copy of the spec; the operating "
            "system clears it)"
        ),
    ]
    assert "MARKER-7731" not in out


def test_a_complete_review_prints_no_flags_failed_or_not_run_lines(tmp_path, capsys):
    code, out, _ = _main(tmp_path, capsys)

    assert code == 0
    assert out.splitlines()[1:3] == [
        "Findings: 0 (0 requiring stakeholder input, 0 inferable)",
        "Rejected findings: 0",
    ]
    assert not any(
        line.startswith(("Flags:", "Failed:", "Not run:")) for line in out.splitlines()
    )
    assert f"Next step: {SPECS_STEP}" in out.splitlines()


def test_a_malformed_validated_file_prints_one_line_and_writes_no_report(
    tmp_path, capsys
):
    work_dir = _setup(tmp_path)
    (work_dir / "validated.json").write_text("{not json", encoding="utf-8")
    report_dir = tmp_path / ".dev-team-reports"

    code = rr.main(["--work-dir", str(work_dir), "--report-dir", str(report_dir)])

    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert captured.err == (
        f"validated.json in work directory {work_dir}: not valid JSON\n"
    )
    assert not report_dir.exists()


@pytest.mark.parametrize(
    ("remove", "message"),
    [
        ("validated.json", "validated.json in work directory {d}: is missing"),
        ("sources.json", "sources.json in work directory {d}: is missing"),
        ("sources/S1.txt", "sources/S1.txt in work directory {d}: is missing"),
    ],
)
def test_a_missing_work_directory_file_prints_one_line_and_exits_2(
    tmp_path, capsys, remove, message
):
    work_dir = _setup(tmp_path)
    (work_dir / remove).unlink()
    report_dir = tmp_path / ".dev-team-reports"

    code = rr.main(["--work-dir", str(work_dir), "--report-dir", str(report_dir)])

    captured = capsys.readouterr()
    assert code == 2
    assert captured.err == message.format(d=work_dir) + "\n"
    assert not report_dir.exists()


@pytest.mark.parametrize("key", ["accepted", "rejected", "panel", "triggers"])
def test_a_validated_file_with_the_wrong_shape_prints_one_line(tmp_path, capsys, key):
    work_dir = _setup(tmp_path)
    validated = workdir.load_json(work_dir, "validated.json")
    validated[key] = "wrong"
    workdir.write_json(work_dir, "validated.json", validated)
    expected_type = "object" if key in ("panel", "triggers") else "list"

    code = rr.main(
        ["--work-dir", str(work_dir), "--report-dir", str(tmp_path / "reports")]
    )

    assert code == 2
    assert capsys.readouterr().err == (
        f"validated.json in work directory {work_dir}: "
        f"{key} must be a JSON {expected_type}\n"
    )


def test_a_date_that_is_not_year_month_day_is_a_usage_error(tmp_path, capsys):
    work_dir = _setup(tmp_path)

    with pytest.raises(SystemExit) as excinfo:
        rr.main(
            [
                "--work-dir",
                str(work_dir),
                "--report-dir",
                str(tmp_path / "reports"),
                "--date",
                "tomorrow",
            ]
        )

    assert excinfo.value.code == 2
    assert "date must be YYYY-MM-DD" in capsys.readouterr().err


def test_the_date_defaults_to_today(tmp_path, capsys):
    work_dir = _setup(tmp_path)

    code = rr.main(
        ["--work-dir", str(work_dir), "--report-dir", str(tmp_path / "reports")]
    )

    assert code == 0
    first_line = capsys.readouterr().out.splitlines()[0]
    assert re.fullmatch(r".*-\d{4}-\d{2}-\d{2}\.md", first_line)


def test_the_scripts_run_as_commands_from_panel_files_to_a_report(tmp_path):
    work_dir = _setup(tmp_path)
    (work_dir / "validated.json").unlink()
    finding = {
        key: value
        for key, value in _finding("F1").items()
        if key not in ("id", "raised_by")
    }
    panel = work_dir / "panel"
    panel.mkdir()
    (panel / "plan-review-acceptance.out").write_text(
        json.dumps({"findings": [finding]}), encoding="utf-8"
    )
    scripts = REPO_ROOT / "plugins" / "dev-team" / "skills" / "refine-spec" / "scripts"
    report_dir = tmp_path / ".dev-team-reports"

    validated = subprocess.run(
        [
            sys.executable,
            str(scripts / "validate_findings.py"),
            "--work-dir",
            str(work_dir),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    rendered = subprocess.run(
        [
            sys.executable,
            str(scripts / "render_report.py"),
            "--work-dir",
            str(work_dir),
            "--report-dir",
            str(report_dir),
            "--date",
            DATE,
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert (validated.returncode, validated.stderr) == (0, "")
    assert validated.stdout == "validated: 1 accepted, 0 rejected\n"
    assert (rendered.returncode, rendered.stderr) == (0, "")
    report = report_dir / "refine-spec-users-can-export-2026-12-04.md"
    assert rendered.stdout.splitlines()[0] == f"Report: {report}"
    assert "#### F1" in report.read_text(encoding="utf-8")


# --- worktree changes --------------------------------------------------------

MEMORY_PATH = ".claude/agent-memory/security-engineer/m.md"


def _only_report(tmp_path) -> str:
    (path,) = (tmp_path / ".dev-team-reports").iterdir()
    return path.read_text(encoding="utf-8")


def test_changed_paths_start_the_report_with_a_notice_and_a_working_tree_flag(
    tmp_path, capsys
):
    code, out, _ = _main(tmp_path, capsys, changed=["notes.txt", "src/a b.py"])

    report = _only_report(tmp_path)
    notice = report.split("\n\n")[0]
    assert code == 0
    assert report.startswith("> **Working tree changed during the review.**")
    assert 'Changed paths: "notes.txt", "src/a b.py".' in notice
    assert "Nothing was reverted." in notice
    assert "`git status`" in notice
    assert "- **Flags:** working tree changed\n" in _section(report, "Summary")
    assert "Flags: working tree changed" in out.splitlines()


def test_agent_memory_alone_adds_a_flag_but_no_notice(tmp_path, capsys):
    code, out, _ = _main(tmp_path, capsys, agent_memory=[MEMORY_PATH])

    report = _only_report(tmp_path)
    assert code == 0
    assert report.startswith("# Spec review")
    assert "Nothing was reverted" not in report
    assert MEMORY_PATH not in report
    assert "- **Flags:** agent memory updated\n" in _section(report, "Summary")
    assert "Flags: agent memory updated" in out.splitlines()


def test_the_notice_lists_changed_paths_only_when_agent_memory_also_changed(tmp_path):
    report = _render(tmp_path, changed=["notes.txt"], agent_memory=[MEMORY_PATH]).text

    assert '"notes.txt"' in report.split("\n\n")[0]
    assert MEMORY_PATH not in report
    assert "- **Flags:** working tree changed, agent memory updated\n" in report


def test_no_worktree_change_means_no_notice_and_no_flag(tmp_path, capsys):
    code, out, _ = _main(tmp_path, capsys)

    report = _only_report(tmp_path)
    assert code == 0
    assert report.startswith("# Spec review")
    assert "Flags" not in report
    assert "Flags" not in out


def test_flags_list_partial_before_the_worktree_flags(tmp_path):
    panel = _full_panel()
    del panel["plan-review-ux"]

    report = _render(tmp_path, panel=panel, changed=["a.txt"]).text

    assert "- **Flags:** partial, working tree changed\n" in report


def test_a_path_with_a_line_break_stays_on_the_notice_line(tmp_path):
    report = _render(tmp_path, changed=["odd\n## Summary\nname"]).text

    assert _headings(report, "##").count("Summary") == 1
    assert '"odd ## Summary name"' in report.split("\n\n")[0]


def test_a_missing_worktree_file_prints_one_line_and_exits_2(tmp_path, capsys):
    work_dir = _setup(tmp_path)
    (work_dir / "worktree.json").unlink()

    code = rr.main(
        ["--work-dir", str(work_dir), "--report-dir", str(tmp_path / "reports")]
    )

    assert code == 2
    assert capsys.readouterr().err == (
        f"worktree.json in work directory {work_dir}: is missing\n"
    )


@pytest.mark.parametrize("key", ["changed", "agent_memory"])
@pytest.mark.parametrize("value", ["notes.txt", [1], {"a": 1}])
def test_a_worktree_path_list_of_the_wrong_shape_prints_one_line(
    tmp_path, capsys, key, value
):
    work_dir = _setup(tmp_path)
    shape = {"changed": [], "agent_memory": [], key: value}
    (work_dir / "worktree.json").write_text(json.dumps(shape), encoding="utf-8")

    code = rr.main(
        ["--work-dir", str(work_dir), "--report-dir", str(tmp_path / "reports")]
    )

    assert code == 2
    assert capsys.readouterr().err == (
        f"worktree.json in work directory {work_dir}: "
        f"{key} must be a JSON list of paths\n"
    )


# --- repo citations ------------------------------------------------------------


def _fake_repo(files: dict[str, str]):
    def read(path):
        if path in files:
            return RepoRead(files[path], None)
        return RepoRead(None, f"repo file not found: {path}")

    return read


IDS_FILE = {"src/ids.py": "return uuid4().hex"}


def _repo_gap(finding_id: str) -> dict:
    return _finding(
        finding_id,
        citations=[
            {"path": "src/ids.py", "line": 3, "quote": "return uuid4().hex"},
        ],
    )


def test_a_repo_citation_shows_its_path_and_line(tmp_path):
    work_dir = _setup(tmp_path, accepted=[_repo_gap("F1")])

    rendered = rr.render(
        work_dir, tmp_path / "reports", DATE, repo_reader=_fake_repo(IDS_FILE)
    )

    assert '- **Quotes:** src/ids.py:3: "return uuid4().hex"' in rendered.text


def test_a_repo_only_question_is_placed_after_every_question_citing_an_input(
    tmp_path,
):
    work_dir = _setup(
        tmp_path,
        accepted=[_repo_gap("F1"), _finding("F2", quote="Exports use CSV")],
    )

    rendered = rr.render(
        work_dir, tmp_path / "reports", DATE, repo_reader=_fake_repo(IDS_FILE)
    )

    assert _question_ids(rendered.text) == ["F2", "F1"]


def test_a_repo_citation_the_reader_no_longer_vouches_for_moves_to_rejected(tmp_path):
    work_dir = _setup(tmp_path, accepted=[_repo_gap("F1")])

    rendered = rr.render(
        work_dir, tmp_path / "reports", DATE, repo_reader=_fake_repo({})
    )

    assert [r["reason"] for r in rendered.report.rejected] == [
        "repo file not found: src/ids.py"
    ]
    assert rendered.report.accepted == []


# --- merges and undecided groups ---------------------------------------------

ORDERS = "Orders ship within 2 days of payment"
ACCEPTANCE = "plan-review-acceptance"
STRATEGIC = "plan-review-strategic"
DUPLICATES_FLAG = "duplicates not reviewed"


def _ambiguity(finding_id: str, panelist: str, quote: str, *, inferable=False):
    classification = (
        {"class": "inferable", "resolution": "Use UTC", "rationale": "Stated"}
        if inferable
        else {
            "class": STAKEHOLDER,
            "question": f"Question {finding_id}?",
            "recommended_answer": f"Answer {finding_id}",
        }
    )
    return _finding(
        finding_id,
        "ambiguity",
        raised_by=[panelist],
        quote=quote,
        classification=classification,
        alternative={"text": "no plausible alternative", "ruled_out_by": None},
    )


def _render_orders(tmp_path, accepted, merges=None):
    work_dir = _setup(
        tmp_path, accepted=accepted, sources=(("file", "specs/orders.md", ORDERS),)
    )
    if merges is not None:
        workdir.write_json(work_dir, "merges.json", merges)
    return rr.render(work_dir, tmp_path / "reports", DATE, repo_reader=_fake_repo({}))


def _overlapping_pair():
    return [
        _ambiguity("F1", ACCEPTANCE, "within 2 days", inferable=True),
        _ambiguity("F2", STRATEGIC, "ship within 2"),
    ]


def test_a_merged_finding_is_reported_once_with_every_quote_and_raiser(tmp_path):
    rendered = _render_orders(
        tmp_path, _overlapping_pair(), {"merges": [{"merged_from": ["F1", "F2"]}]}
    )

    findings = _section(rendered.text, "Findings")
    assert _headings(findings, "####") == ["F2"]
    assert "Question F2?" in findings
    assert '"within 2 days"' in findings
    assert '"ship within 2"' in findings
    assert f"- **Raised by:** {ACCEPTANCE}, {STRATEGIC}" in findings
    assert _section(rendered.text, "Rejected findings").strip() == "None."


@pytest.mark.parametrize(
    ("merged_from", "reason"),
    [
        (["F1", "F3"], "merge spans overlap groups"),
        ([], "merge has fewer than two findings"),
        (["F1"], "merge has fewer than two findings"),
        (["F1", "F9"], "merge names unknown finding F9"),
    ],
)
def test_a_merge_that_breaks_provenance_is_listed_as_rejected_and_findings_stay(
    tmp_path, merged_from, reason
):
    accepted = [
        *_overlapping_pair(),
        _finding("F3", "gap", quote="of payment", raised_by=[ACCEPTANCE]),
    ]

    rendered = _render_orders(
        tmp_path, accepted, {"merges": [{"merged_from": merged_from}]}
    )

    assert f"- Rejected: {reason}" in _section(rendered.text, "Rejected findings")
    assert sorted(_headings(_section(rendered.text, "Findings"), "####")) == [
        "F1",
        "F2",
        "F3",
    ]


@pytest.mark.parametrize(
    ("merges", "flagged"),
    [
        ({"merges": [{"merged_from": ["F1", "F2"]}]}, False),
        (
            {"kept_separate": [{"findings": ["F1", "F2"], "reason": "different"}]},
            False,
        ),
        ({"kept_separate": [{"findings": ["F1", "F2"], "reason": ""}]}, True),
        ({}, True),
        (None, True),
    ],
)
def test_an_overlap_group_with_no_decision_adds_the_flag_to_report_and_summary(
    tmp_path, merges, flagged
):
    rendered = _render_orders(tmp_path, _overlapping_pair(), merges)
    summary = rr.format_summary(rendered, tmp_path / "work")

    assert (DUPLICATES_FLAG in summary) is flagged
    assert (DUPLICATES_FLAG in _section(rendered.text, "Summary")) is flagged


def test_findings_that_overlap_nothing_are_never_flagged(tmp_path):
    accepted = [
        _ambiguity("F1", ACCEPTANCE, "within 2 days"),
        _ambiguity("F2", STRATEGIC, "of payment"),
    ]

    rendered = _render_orders(tmp_path, accepted)

    assert DUPLICATES_FLAG not in rendered.text


def test_a_malformed_decision_list_is_a_one_line_work_directory_error(tmp_path):
    work_dir = _setup(tmp_path, accepted=[_finding("F1")])
    (work_dir / "merges.json").write_text('{"merges": 3}', encoding="utf-8")

    with pytest.raises(workdir.WorkDirError) as error:
        rr.render(work_dir, tmp_path / "reports", DATE)

    assert "\n" not in str(error.value)
    assert str(error.value).startswith("merges.json in work directory ")


# --- completions of gherkin findings -------------------------------------------

CRITIC_1 = "gherkin-quality-critic-1"
FEATURE_TEXT = "Scenario: Transfer succeeds"


def _awaiting_gap() -> dict:
    return {
        "id": "F1",
        "raised_by": [CRITIC_1],
        "category": "gap",
        "citations": [{"source": "S1", "quote": "Transfer succeeds"}],
        "needs_completion": True,
        **finding_schema.empty_content(),
    }


def _gap_completion(**overrides) -> dict:
    completion = {
        "id": "F1",
        "issue": "No scenario covers a failed transfer",
        "consequence": "Overdrafts ship untested",
        "alternative": {"text": "reject silently", "ruled_out_by": None},
        "classification": {
            "class": STAKEHOLDER,
            "question": "What happens on insufficient funds?",
            "recommended_answer": "Reject with an error",
        },
        "suggested_rewrite": {
            "source": "S1",
            "target": "Transfer succeeds",
            "action": "insert-after",
            "text": " and Transfer fails",
        },
    }
    completion.update(overrides)
    return {key: value for key, value in completion.items() if value is not ...}


def _render_feature(tmp_path, completions):
    work_dir = _setup(
        tmp_path,
        accepted=[_awaiting_gap()],
        sources=(("file", "specs/pay.feature", FEATURE_TEXT),),
    )
    workdir.write_json(work_dir, "merges.json", {"completions": completions})
    return rr.render(work_dir, tmp_path / "reports", DATE, repo_reader=_fake_repo({}))


def test_a_gherkin_finding_completed_by_consolidation_is_reported_with_its_raiser(
    tmp_path,
):
    rendered = _render_feature(tmp_path, [_gap_completion()])

    findings = _section(rendered.text, "Findings")
    assert _headings(findings, "####") == ["F1"]
    assert f"- **Raised by:** {CRITIC_1}" in findings
    assert "No scenario covers a failed transfer" in findings
    assert _section(rendered.text, "Rejected findings").strip() == "None."


@pytest.mark.parametrize(
    ("completions", "reason"),
    [
        ([_gap_completion(consequence=...)], "missing consequence"),
        ([], "not completed"),
    ],
)
def test_a_gherkin_finding_consolidation_did_not_complete_is_a_rejected_lead(
    tmp_path, completions, reason
):
    rendered = _render_feature(tmp_path, completions)

    assert _section(rendered.text, "Findings").strip() == "None."
    rejected = _section(rendered.text, "Rejected findings")
    assert f"- Rejected: {reason}" in rejected
    assert f"  - Raised by: {CRITIC_1}" in rejected
    assert '  - Quotes: "Transfer succeeds"' in rejected
