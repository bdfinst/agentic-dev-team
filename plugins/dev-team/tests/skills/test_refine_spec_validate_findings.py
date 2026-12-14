"""Tests for skills/refine-spec/scripts/validate_findings.py.

Covers a work-directory round trip from panel result files to validated.json:
ids and raisers, one finding at a time, the rejected entry's content, panelist
statuses, security trigger checks, and the one-line exit on a bad work
directory.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(
    0,
    str(REPO_ROOT / "plugins" / "dev-team" / "skills" / "refine-spec" / "scripts"),
)

import repo_reader
import validate_findings as vf
import workdir
from repo_reader import RepoRead

ORDERS = "Orders ship within 2 days of payment"


def _manifest(*labels: str) -> dict:
    return {
        "slug_hint": "export",
        "rerun": "/refine-spec specs/export.md",
        "sources": [
            {
                "id": f"S{number}",
                "kind": "file",
                "label": label,
                "text_path": f"sources/S{number}.txt",
                "load": "none",
            }
            for number, label in enumerate(labels, start=1)
        ],
    }


def _work_dir(tmp_path, *texts: str):
    labels = [f"specs/s{number}.md" for number in range(1, len(texts) + 1)]
    workdir.write_sources(
        tmp_path,
        _manifest(*labels),
        {f"S{number}": text for number, text in enumerate(texts, start=1)},
    )
    return tmp_path


def _put(work_dir, panelist: str, extension: str, text: str) -> None:
    path = work_dir / "panel" / f"{panelist}.{extension}"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _put_findings(work_dir, panelist: str, findings: list) -> None:
    _put(
        work_dir,
        panelist,
        "out",
        json.dumps({"findings": findings}, ensure_ascii=False),
    )


def _finding(**overrides) -> dict:
    finding = {
        "category": "gap",
        "issue": "The delivery window is not defined",
        "citations": [{"source": "S1", "quote": "within 2 days"}],
        "consequence": "Support answers disputes inconsistently",
        "alternative": {"text": "calendar days", "ruled_out_by": None},
        "classification": {
            "class": "requires-stakeholder-input",
            "question": "Which days count?",
            "recommended_answer": "Business days",
        },
        "suggested_rewrite": {
            "source": "S1",
            "target": "within 2 days",
            "action": "replace",
            "text": "within 2 business days",
        },
    }
    finding.update(overrides)
    return {key: value for key, value in finding.items() if value is not ...}


def _validate(work_dir) -> dict:
    vf.validate(work_dir)
    return workdir.load_json(work_dir, "validated.json")


def test_findings_get_ids_and_raisers_and_the_panel_status_is_recorded(tmp_path):
    work_dir = _work_dir(tmp_path, ORDERS)
    _put_findings(work_dir, "plan-review-acceptance", [_finding()])

    validated = _validate(work_dir)

    (accepted,) = validated["accepted"]
    assert accepted["id"] == "F1"
    assert accepted["raised_by"] == ["plan-review-acceptance"]
    assert validated["rejected"] == []
    assert validated["panel"] == {
        "plan-review-acceptance": {"status": "ran", "reason": None}
    }


def test_ids_run_across_panelists_in_panelist_name_order(tmp_path):
    work_dir = _work_dir(tmp_path, ORDERS)
    _put_findings(work_dir, "plan-review-strategic", [_finding()])
    _put_findings(work_dir, "plan-review-acceptance", [_finding(), _finding()])

    accepted = _validate(work_dir)["accepted"]

    assert [(f["id"], f["raised_by"]) for f in accepted] == [
        ("F1", ["plan-review-acceptance"]),
        ("F2", ["plan-review-acceptance"]),
        ("F3", ["plan-review-strategic"]),
    ]


def test_ids_and_raisers_a_panelist_sets_are_replaced(tmp_path):
    work_dir = _work_dir(tmp_path, ORDERS)
    _put_findings(
        work_dir,
        "plan-review-design",
        [_finding(id="F99", raised_by=["someone-else"], notes=["planted"])],
    )

    (accepted,) = _validate(work_dir)["accepted"]

    assert accepted["id"] == "F1"
    assert accepted["raised_by"] == ["plan-review-design"]
    assert "notes" not in accepted


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"category": ...}, "missing category"),
        ({"consequence": ...}, "missing consequence"),
        ({"alternative": ...}, "missing alternative"),
        ({"suggested_rewrite": ...}, "missing suggested_rewrite"),
        (
            {
                "classification": {
                    "class": "requires-stakeholder-input",
                    "recommended_answer": "x",
                }
            },
            "missing classification.question",
        ),
        (
            {"classification": {"class": "inferable", "resolution": "x"}},
            "missing classification.rationale",
        ),
    ],
)
def test_one_incomplete_finding_is_rejected_and_its_panelist_still_ran(
    tmp_path, overrides, reason
):
    work_dir = _work_dir(tmp_path, ORDERS)
    _put_findings(
        work_dir,
        "plan-review-acceptance",
        [_finding(issue="complete"), _finding(issue="incomplete", **overrides)],
    )

    validated = _validate(work_dir)

    assert [f["issue"] for f in validated["accepted"]] == ["complete"]
    assert [(r["issue"], r["reason"]) for r in validated["rejected"]] == [
        ("incomplete", reason)
    ]
    assert validated["panel"]["plan-review-acceptance"]["status"] == "ran"


def test_rejected_entry_shows_its_raiser_issue_text_and_every_quote(tmp_path):
    work_dir = _work_dir(tmp_path, ORDERS)
    planted = _finding(
        issue="Window is vague",
        citations=[
            {"source": "S1", "quote": "within 2 days"},
            {"source": "S1", "quote": "within 48 hours"},
        ],
    )
    _put_findings(work_dir, "plan-review-acceptance", [planted])

    validated = _validate(work_dir)

    assert validated["accepted"] == []
    assert validated["rejected"] == [
        {
            "raised_by": ["plan-review-acceptance"],
            "reason": "citation not found in S1",
            "issue": "Window is vague",
            "quotes": ["within 2 days", "within 48 hours"],
        }
    ]


@pytest.mark.parametrize("raw", [None, "text", 7, [], {}])
def test_a_finding_that_is_not_a_usable_object_is_rejected_with_no_text(tmp_path, raw):
    work_dir = _work_dir(tmp_path, ORDERS)
    _put_findings(work_dir, "plan-review-acceptance", [raw])

    validated = _validate(work_dir)

    (entry,) = validated["rejected"]
    assert entry["raised_by"] == ["plan-review-acceptance"]
    assert entry["issue"] == ""
    assert entry["quotes"] == []
    assert validated["panel"]["plan-review-acceptance"]["status"] == "ran"


def test_a_quote_checked_against_a_second_source_uses_that_source(tmp_path):
    work_dir = _work_dir(tmp_path, ORDERS, "Refunds take 5 days")
    finding = _finding(
        citations=[{"source": "S2", "quote": "Refunds take 5 days"}],
        suggested_rewrite={
            "source": "S2",
            "target": "5 days",
            "action": "replace",
            "text": "5 business days",
        },
    )
    _put_findings(work_dir, "plan-review-acceptance", [finding])

    assert len(_validate(work_dir)["accepted"]) == 1


def test_an_unproven_inferable_finding_is_accepted_as_stakeholder_input(tmp_path):
    work_dir = _work_dir(tmp_path, ORDERS)
    inferable = _finding(
        classification={
            "class": "inferable",
            "resolution": "calendar days",
            "rationale": "Most shops do",
        }
    )
    _put_findings(work_dir, "plan-review-acceptance", [inferable])

    (accepted,) = _validate(work_dir)["accepted"]

    assert accepted["classification"]["class"] == "requires-stakeholder-input"
    assert accepted["classification"]["recommended_answer"] == "calendar days"


def test_non_ascii_findings_round_trip_through_validated_json(tmp_path):
    text = "Café orders ship “within 2 days” — always"
    work_dir = _work_dir(tmp_path, text)
    finding = _finding(
        issue="Fenêtre de livraison",
        citations=[{"source": "S1", "quote": "within 2 days"}],
    )
    _put_findings(work_dir, "plan-review-acceptance", [finding])

    (accepted,) = _validate(work_dir)["accepted"]

    assert accepted["issue"] == "Fenêtre de livraison"
    raw = (work_dir / "validated.json").read_text(encoding="utf-8")
    assert "Fenêtre" in raw


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ({"out": "nope"}, {"status": "failed", "reason": "unparseable output"}),
        ({"err": "timeout"}, {"status": "failed", "reason": "timeout"}),
        ({"err": "boom"}, {"status": "failed", "reason": "error: boom"}),
        (
            {"skip": "no security surface"},
            {"status": "skipped", "reason": "no security surface"},
        ),
        (
            {"out": json.dumps({"skipped": True, "reason": "no user-facing surface"})},
            {"status": "skipped", "reason": "no user-facing surface"},
        ),
        ({"out": "{}"}, {"status": "failed", "reason": "missing findings"}),
    ],
)
def test_each_panelists_raw_result_is_recorded_as_its_status(tmp_path, files, expected):
    work_dir = _work_dir(tmp_path, ORDERS)
    for extension, text in files.items():
        _put(work_dir, "security-engineer", extension, text)

    validated = _validate(work_dir)

    assert validated["panel"] == {"security-engineer": expected}
    assert validated["accepted"] == [] and validated["rejected"] == []


def test_a_skip_file_for_a_required_panelist_leaves_it_not_run(tmp_path):
    work_dir = _work_dir(tmp_path, ORDERS)
    _put(work_dir, "plan-review-design", "skip", "not dispatched")

    assert _validate(work_dir)["panel"] == {}


def test_a_required_panelist_may_still_skip_itself_in_its_output(tmp_path):
    work_dir = _work_dir(tmp_path, ORDERS)
    output = json.dumps({"skipped": True, "reason": "no user-facing surface"})
    _put(work_dir, "plan-review-ux", "out", output)

    assert _validate(work_dir)["panel"] == {
        "plan-review-ux": {"status": "skipped", "reason": "no user-facing surface"}
    }


def test_a_panelist_with_no_files_has_no_panel_entry(tmp_path):
    work_dir = _work_dir(tmp_path, ORDERS)
    _put_findings(work_dir, "plan-review-acceptance", [])

    assert list(_validate(work_dir)["panel"]) == ["plan-review-acceptance"]


# --- security trigger quote --------------------------------------------------


def _security(work_dir, trigger: str | None) -> dict:
    _put_findings(work_dir, "security-engineer", [])
    if trigger is not None:
        _put(work_dir, "security-engineer", "trigger", trigger)
    return _validate(work_dir)["triggers"]


def test_trigger_quote_found_in_a_source_names_that_source(tmp_path):
    work_dir = _work_dir(tmp_path, ORDERS, "Users sign in with a token")

    triggers = _security(work_dir, "sign in with a token\n")

    assert triggers == {
        "security-engineer": {"quote": "sign in with a token", "source": "S2"}
    }


def test_trigger_quote_names_the_first_source_that_holds_it(tmp_path):
    work_dir = _work_dir(tmp_path, "sign in with a token", "sign in with a token")

    triggers = _security(work_dir, "sign in with a token")

    assert triggers["security-engineer"]["source"] == "S1"


@pytest.mark.parametrize("quote", ["sign in with a password", "SIGN IN WITH A TOKEN"])
def test_trigger_quote_missing_from_every_source_is_not_found(tmp_path, quote):
    work_dir = _work_dir(tmp_path, "Users sign in with a token")

    triggers = _security(work_dir, quote)

    assert triggers == {"security-engineer": {"error": "trigger quote not found"}}


def test_blank_trigger_file_is_a_missing_quote(tmp_path):
    work_dir = _work_dir(tmp_path, "Users sign in with a token")

    triggers = _security(work_dir, "  \n")

    assert triggers == {"security-engineer": {"error": "trigger quote missing"}}


def test_no_trigger_file_means_no_trigger_entry(tmp_path):
    work_dir = _work_dir(tmp_path, "Users sign in with a token")

    assert _security(work_dir, None) == {}


# --- the command line --------------------------------------------------------


def test_main_writes_validated_json_and_reports_counts(tmp_path, capsys):
    work_dir = _work_dir(tmp_path, ORDERS)
    planted = _finding(citations=[{"source": "S1", "quote": "within 48 hours"}])
    _put_findings(work_dir, "plan-review-acceptance", [_finding(), planted])

    code = vf.main(["--work-dir", str(work_dir)])

    assert code == 0
    assert capsys.readouterr().out == "validated: 1 accepted, 1 rejected\n"
    rejected = workdir.load_json(work_dir, "validated.json")["rejected"]
    assert [entry["reason"] for entry in rejected] == ["citation not found in S1"]


def test_main_exits_2_with_one_line_when_the_work_directory_is_unusable(
    tmp_path, capsys
):
    code = vf.main(["--work-dir", str(tmp_path)])

    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert captured.err == f"sources.json in work directory {tmp_path}: is missing\n"
    assert not (tmp_path / "validated.json").exists()


def test_main_exits_2_when_a_source_text_file_is_missing(tmp_path, capsys):
    workdir.write_sources(tmp_path, _manifest("specs/a.md"), {})

    code = vf.main(["--work-dir", str(tmp_path)])

    assert code == 2
    assert capsys.readouterr().err == (
        f"sources/S1.txt in work directory {tmp_path}: is missing\n"
    )


# --- repo citations -------------------------------------------------------------


def _fake_repo(files: dict[str, str]):
    def read(path):
        if path in files:
            return RepoRead(files[path], None)
        return RepoRead(None, f"repo file not found: {path}")

    return read


def _repo_cite(path: str, quote: str, line: int = 3) -> dict:
    return {"path": path, "line": line, "quote": quote}


def _validate_with_repo(work_dir, files: dict[str, str]) -> dict:
    vf.validate(work_dir, repo_reader=_fake_repo(files))
    return workdir.load_json(work_dir, "validated.json")


def test_a_repo_citation_the_reader_vouches_for_is_accepted_and_kept_whole(tmp_path):
    work_dir = _work_dir(tmp_path, ORDERS)
    citation = _repo_cite("src/ids.py", "return uuid4().hex")
    _put_findings(work_dir, "plan-review-acceptance", [_finding(citations=[citation])])

    validated = _validate_with_repo(work_dir, {"src/ids.py": "return uuid4().hex"})

    assert [f["citations"] for f in validated["accepted"]] == [[citation]]


def test_a_repo_citation_the_reader_refuses_rejects_the_finding_with_its_reason(
    tmp_path,
):
    work_dir = _work_dir(tmp_path, ORDERS)
    _put_findings(
        work_dir,
        "plan-review-acceptance",
        [_finding(citations=[_repo_cite("src/gone.py", "x")])],
    )

    validated = _validate_with_repo(work_dir, {})

    assert validated["accepted"] == []
    assert [r["reason"] for r in validated["rejected"]] == [
        "repo file not found: src/gone.py"
    ]
    assert [r["quotes"] for r in validated["rejected"]] == [["x"]]


def _conflict(*citations: dict) -> dict:
    return _finding(
        category="conflict",
        citations=list(citations),
        alternative=...,
        suggested_rewrite={
            "source": "S1",
            "target": "IDs are integers",
            "action": "replace",
            "text": "IDs are UUIDs",
        },
    )


CONFLICT_REPO = {"src/ids.py": "return uuid4().hex", "src/db.py": "id INTEGER"}
INPUT_CITE = {"source": "S1", "quote": "IDs are integers"}
IDS_CITE = _repo_cite("src/ids.py", "return uuid4().hex")
DB_CITE = _repo_cite("src/db.py", "id INTEGER", line=1)


@pytest.mark.parametrize(
    ("citations", "reason"),
    [
        ([INPUT_CITE, IDS_CITE], None),
        ([INPUT_CITE, IDS_CITE, DB_CITE], None),
        ([IDS_CITE, DB_CITE], "conflict needs an input citation"),
    ],
)
def test_a_conflict_needs_at_least_one_citation_from_an_input(
    tmp_path, citations, reason
):
    work_dir = _work_dir(tmp_path, "IDs are integers")
    _put_findings(work_dir, "plan-review-acceptance", [_conflict(*citations)])

    validated = _validate_with_repo(work_dir, CONFLICT_REPO)

    assert [r["reason"] for r in validated["rejected"]] == ([reason] if reason else [])
    assert len(validated["accepted"]) == (0 if reason else 1)


def test_the_default_reader_runs_git_only_for_a_repo_citation(tmp_path, monkeypatch):
    def no_git(*args, **kwargs):
        pytest.fail("git ran although no finding has a repo citation")

    monkeypatch.setattr(repo_reader.subprocess, "run", no_git)
    work_dir = _work_dir(tmp_path, ORDERS)
    _put_findings(work_dir, "plan-review-acceptance", [_finding()])

    assert len(_validate(work_dir)["accepted"]) == 1


# --- overlap groups ------------------------------------------------------------


def _ambiguity(quote: str, **overrides) -> dict:
    return _finding(
        category="ambiguity",
        citations=[{"source": "S1", "quote": quote}],
        suggested_rewrite={
            "source": "S1",
            "target": quote,
            "action": "replace",
            "text": "clearer",
        },
        **overrides,
    )


def test_overlapping_findings_of_different_panelists_are_written_as_a_group(tmp_path):
    work_dir = _work_dir(tmp_path, ORDERS)
    _put_findings(work_dir, "plan-review-acceptance", [_ambiguity("within 2 days")])
    _put_findings(work_dir, "plan-review-strategic", [_ambiguity("ship within 2")])

    assert _validate(work_dir)["overlap_groups"] == [["F1", "F2"]]


def test_a_gherkin_critic_pair_overlapping_is_a_group(tmp_path):
    work_dir = _work_dir(tmp_path, ORDERS)
    _put_findings(work_dir, "gherkin-quality-critic-1", [_finding()])
    _put_findings(work_dir, "gherkin-quality-critic-2", [_finding()])

    assert _validate(work_dir)["overlap_groups"] == [["F1", "F2"]]


@pytest.mark.parametrize(
    "second",
    [
        _ambiguity("of payment"),
        _finding(),
    ],
)
def test_findings_that_do_not_overlap_or_differ_in_category_are_no_group(
    tmp_path, second
):
    work_dir = _work_dir(tmp_path, ORDERS)
    _put_findings(work_dir, "plan-review-acceptance", [_ambiguity("within 2 days")])
    _put_findings(work_dir, "plan-review-strategic", [second])

    assert _validate(work_dir)["overlap_groups"] == []


def test_a_rejected_finding_is_in_no_group(tmp_path):
    work_dir = _work_dir(tmp_path, ORDERS)
    _put_findings(work_dir, "plan-review-acceptance", [_ambiguity("within 2 days")])
    _put_findings(
        work_dir,
        "plan-review-strategic",
        [_ambiguity("ship within 2", consequence=...)],
    )

    validated = _validate(work_dir)

    assert validated["overlap_groups"] == []
    assert len(validated["rejected"]) == 1


def test_an_empty_panel_writes_no_groups(tmp_path):
    work_dir = _work_dir(tmp_path, ORDERS)

    assert _validate(work_dir)["overlap_groups"] == []


# --- gherkin critics -------------------------------------------------------------

CRITIC_1 = "gherkin-quality-critic-1"
CRITIC_2 = "gherkin-quality-critic-2"
TRANSFER = "Scenario: Transfer succeeds"


def _native(gaps=(), balance_issues=()) -> str:
    def item(title):
        return {"feature_file": "pay.feature", "title": title, "rationale": "why"}

    return json.dumps(
        {
            "reviewer": "gherkin-quality-critic",
            "gaps": [item(title) for title in gaps],
            "balance_issues": [item(title) for title in balance_issues],
            "summary": "ok",
        }
    )


def test_a_critics_gap_and_balance_issue_become_two_gap_findings_awaiting_completion(
    tmp_path,
):
    work_dir = _work_dir(tmp_path, TRANSFER)
    _put(
        work_dir, CRITIC_1, "out", _native(["Transfer succeeds"], ["Transfer succeeds"])
    )

    validated = _validate(work_dir)

    assert validated["panel"][CRITIC_1] == {"status": "ran", "reason": None}
    assert validated["rejected"] == []
    assert [
        (
            f["id"],
            f["category"],
            f["raised_by"],
            f["citations"],
            f["needs_completion"],
            f["consequence"],
            f["classification"],
            f["suggested_rewrite"],
        )
        for f in validated["accepted"]
    ] == [
        (
            f"F{number}",
            "gap",
            [CRITIC_1],
            [{"source": "S1", "quote": "Transfer succeeds"}],
            True,
            "",
            {},
            {},
        )
        for number in (1, 2)
    ]


def test_adapted_findings_are_numbered_in_the_critics_order(tmp_path):
    work_dir = _work_dir(tmp_path, "Scenario: A\nScenario: B\nScenario: C")
    _put(work_dir, CRITIC_1, "out", _native(["B"], ["C", "A"]))

    accepted = _validate(work_dir)["accepted"]

    assert [(f["id"], f["citations"][0]["quote"]) for f in accepted] == [
        ("F1", "B"),
        ("F2", "C"),
        ("F3", "A"),
    ]


def test_a_title_in_no_source_is_listed_as_rejected_and_the_critic_still_ran(tmp_path):
    work_dir = _work_dir(tmp_path, TRANSFER)
    _put(work_dir, CRITIC_2, "out", _native(["Transfer succeeds", "Nowhere"]))

    validated = _validate(work_dir)

    assert validated["panel"][CRITIC_2]["status"] == "ran"
    assert len(validated["accepted"]) == 1
    assert validated["rejected"] == [
        {
            "raised_by": [CRITIC_2],
            "reason": "scenario title not found in any source",
            "issue": "why",
            "quotes": ["Nowhere"],
        }
    ]


def test_a_critic_with_no_gaps_or_balance_issues_ran_and_raised_nothing(tmp_path):
    work_dir = _work_dir(tmp_path, TRANSFER)
    _put(work_dir, CRITIC_1, "out", _native())

    validated = _validate(work_dir)

    assert validated["panel"][CRITIC_1]["status"] == "ran"
    assert validated["accepted"] == []


def test_a_critics_native_output_in_a_code_fence_is_adapted(tmp_path):
    work_dir = _work_dir(tmp_path, TRANSFER)
    _put(
        work_dir,
        CRITIC_1,
        "out",
        f"Review:\n```json\n{_native(['Transfer succeeds'])}\n```",
    )

    assert len(_validate(work_dir)["accepted"]) == 1


def test_a_critics_error_still_fails_the_critic_whatever_its_output(tmp_path):
    work_dir = _work_dir(tmp_path, TRANSFER)
    _put(work_dir, CRITIC_1, "out", _native(["Transfer succeeds"]))
    _put(work_dir, CRITIC_1, "err", "timeout")

    validated = _validate(work_dir)

    assert validated["panel"][CRITIC_1] == {"status": "failed", "reason": "timeout"}
    assert validated["accepted"] == []


@pytest.mark.parametrize(
    "output",
    ['{"gaps": "none", "balance_issues": []}', '{"summary": "x"}', "not json"],
)
def test_output_that_is_neither_native_nor_a_findings_list_fails_the_critic(
    tmp_path, output
):
    work_dir = _work_dir(tmp_path, TRANSFER)
    _put(work_dir, CRITIC_1, "out", output)

    assert _validate(work_dir)["panel"][CRITIC_1]["status"] == "failed"


def test_a_critic_that_writes_the_findings_shape_is_checked_like_any_panelist(
    tmp_path,
):
    work_dir = _work_dir(tmp_path, ORDERS)
    _put_findings(work_dir, CRITIC_1, [_finding(), _finding(consequence=...)])

    validated = _validate(work_dir)

    assert len(validated["accepted"]) == 1
    assert "needs_completion" not in validated["accepted"][0]
    assert [r["reason"] for r in validated["rejected"]] == ["missing consequence"]


def test_a_panelist_cannot_mark_its_own_finding_as_awaiting_completion(tmp_path):
    work_dir = _work_dir(tmp_path, ORDERS)
    _put_findings(work_dir, "plan-review-acceptance", [_finding(needs_completion=True)])

    (accepted,) = _validate(work_dir)["accepted"]

    assert "needs_completion" not in accepted


def test_an_ordinary_panelist_writing_native_output_fails(tmp_path):
    work_dir = _work_dir(tmp_path, TRANSFER)
    _put(work_dir, "plan-review-acceptance", "out", _native(["Transfer succeeds"]))

    assert _validate(work_dir)["panel"]["plan-review-acceptance"]["status"] == "failed"


def test_the_two_critics_overlapping_titles_form_one_group(tmp_path):
    work_dir = _work_dir(tmp_path, ORDERS)
    _put(work_dir, CRITIC_1, "out", _native(["within 2 days"]))
    _put(work_dir, CRITIC_2, "out", _native(["ship within 2"]))

    assert _validate(work_dir)["overlap_groups"] == [["F1", "F2"]]


def test_one_critic_listing_overlapping_titles_forms_no_group(tmp_path):
    work_dir = _work_dir(tmp_path, ORDERS)
    _put(work_dir, CRITIC_1, "out", _native(["within 2 days"], ["ship within 2"]))

    assert _validate(work_dir)["overlap_groups"] == []


def test_the_default_reader_reads_the_git_repository_of_the_current_directory(
    tmp_path, monkeypatch
):
    for name in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "ids.py").write_text("return uuid4().hex\n", encoding="utf-8")
    (repo / "src" / "draft.py").write_text("x = 1\n", encoding="utf-8")
    for command in (["init", "-q"], ["add", "--", "src/ids.py"]):
        subprocess.run(["git", "-C", str(repo), *command], check=True)
    monkeypatch.chdir(repo)
    work_dir = _work_dir(tmp_path / "work", ORDERS)
    _put_findings(
        work_dir,
        "plan-review-acceptance",
        [
            _finding(citations=[_repo_cite("src/ids.py", "return uuid4().hex")]),
            _finding(citations=[_repo_cite("src/draft.py", "x = 1")]),
        ],
    )

    validated = _validate(work_dir)

    assert [f["citations"][0]["path"] for f in validated["accepted"]] == ["src/ids.py"]
    assert [r["reason"] for r in validated["rejected"]] == [
        "repo file not tracked: src/draft.py"
    ]
