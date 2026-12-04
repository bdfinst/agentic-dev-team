#!/usr/bin/env python3
"""Render the /refine-spec report from a work directory.

Usage: render_report.py --work-dir D --report-dir R [--date YYYY-MM-DD]

Every decision comes from another module: findings from `recheck`, Panel
coverage, flags, and the next step from `panel_roster`, and the path from
`report_path`. This module only formats them. All user-facing wording lives in
`TEXT`, `CATEGORY_HEADINGS`, and `LEGEND`.
"""

from __future__ import annotations

import argparse
import datetime
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

import finding_schema as fs
import panel_output
import panel_roster
import recheck
import report_path
import validate_findings as vf
import workdir
from repo_reader import GitRepoReader

MAX_NAME_ATTEMPTS = 100

TEXT = {
    "title": "# Spec review: {hint}",
    "date": "**Date:** {value}",
    "sources": "**Sources:** {value}",
    "panel": "**Panel:** {value}",
    "previous": "**Previous report:** {value}",
    "previous_link": "[{name}]({name})",
    "legend": "**Legend**",
    "summary": "Summary",
    "questions": "Questions for stakeholders",
    "findings": "Findings",
    "rejected": "Rejected findings",
    "coverage": "Panel coverage",
    "none": "None.",
    "count_rejected": "- **Rejected findings:** {count}",
    "total": "Total",
    "table_category": "Category",
    "review_partial": "Review is partial: {detail}.",
    "review_complete": "Review is complete.",
    "flags": "- **Flags:** {flags}",
    "next_step": "- **Next step:** {text}",
    "failed_detail": "{name} failed",
    "not_run_detail": "{name} did not run",
    "question": "- [{id}](#{anchor}): {question} Recommended answer: {answer}",
    "raised_by": "- **Raised by:** {value}",
    "issue": "- **Issue:** {value}",
    "quotes": "- **Quotes:** {value}",
    "consequence": "- **Consequence:** {value}",
    "alternative": "- **Alternative:** {value}",
    "alternative_ruled_out": "{text}, ruled out by {citation}",
    "classification": "- **Classification:** {value}",
    "inferable_detail": "{kind}. Resolution: {resolution}. Rationale: {rationale}",
    "stakeholder_detail": "{kind}. Question: {question} Recommended answer: {answer}",
    "rewrite": "- **Suggested rewrite:** {value}",
    "rewrite_replace": 'Replace "{target}" in {where} with "{text}"',
    "rewrite_insert": 'Insert "{text}" after "{target}" in {where}',
    "rewrite_delete": 'Delete "{target}" in {where}',
    "notes": "- **Notes:** {value}",
    "rejected_entry": "- Rejected: {reason}",
    "rejected_raised_by": "  - Raised by: {value}",
    "rejected_issue": "  - Issue: {value}",
    "rejected_quotes": "  - Quotes: {value}",
    "coverage_line": "- {name}: {entry}",
    "coverage_not_run": "not run",
    "coverage_skipped": 'skipped with the reason "{reason}"',
    "coverage_failed": 'failed with the reason "{reason}"',
    "coverage_ran": "ran",
    "coverage_triggered": 'ran, triggered by "{quote}" in {where}',
    "coverage_note": 'ran, with the note "{note}"',
    "next_rerun": "Re-run to complete the review: {detail}. Command: {rerun}",
    "next_incomplete": "The review is incomplete: {detail}. Command: {rerun}",
    "next_answer": (
        "Answer the {count} {noun} above, update the spec, and re-run: {rerun}"
    ),
    "next_specs": "No question remains. Run /specs to take the spec into /plan.",
    "none_value": "none",
    "worktree_notice": (
        "> **Working tree changed during the review.** Changed paths: {paths}. "
        "Nothing was reverted. Run `git status` to review them."
    ),
    "bad_path_list": "{key} must be a JSON list of paths",
    "print_report": "Report: {path}",
    "print_findings": (
        "Findings: {total} ({asking} requiring stakeholder input, {inferable} inferable)"
    ),
    "print_rejected": "Rejected findings: {count}",
    "print_flags": "Flags: {flags}",
    "print_failed": "Failed: {names}",
    "print_not_run": "Not run: {names}",
    "print_next": "Next step: {text}",
    "print_work_dir": (
        "Work directory: {path} (holds a copy of the spec; the operating system "
        "clears it)"
    ),
}

CATEGORY_HEADINGS = dict(
    zip(
        fs.CATEGORIES,
        ("Gaps", "Ambiguities", "Conflicts", "Scope violations"),
        strict=True,
    )
)

LEGEND = (
    ("gap", "The spec leaves a decision unstated."),
    (
        "ambiguity",
        "The spec states a decision in a way that allows more than one reading.",
    ),
    ("conflict", "The spec contradicts itself, another input, or the existing system."),
    (
        "scope-violation",
        "The spec adds behavior beyond its stated intent or breaks the scope it sets.",
    ),
    (
        fs.INFERABLE,
        (
            "The spec rules out every other reading. The finding carries a "
            "resolution and its rationale."
        ),
    ),
    (
        fs.STAKEHOLDER_INPUT,
        (
            "A stakeholder must decide. The finding carries a question and a "
            "recommended answer."
        ),
    ),
    (
        "Predictability check",
        (
            "For a gap or ambiguity, one plausible alternative implementation and "
            "the passage that rules it out. When the spec does not rule it out, "
            "the finding requires stakeholder input."
        ),
    ),
    (
        "Rejected findings",
        (
            "Findings that could not be verified or were incomplete. They may "
            "still be real, so treat them as leads."
        ),
    ),
    (
        "Partial",
        (
            "A review in which a panelist failed or did not run. Its findings "
            "are missing from this report."
        ),
    ),
)


class Rendered(NamedTuple):
    """The written report: its path, its text, and the data it was built from."""

    path: Path
    text: str
    report: Report


@dataclass(frozen=True)
class Report:
    """Everything the report shows, decided before any formatting."""

    hint: str
    date: str
    rerun: str
    labels: dict[str, str]
    accepted: list[dict[str, Any]]
    rejected: list[dict[str, Any]]
    questions: list[dict[str, Any]]
    entries: list[panel_roster.CoverageEntry]
    partial: bool
    next_step: panel_roster.NextStep
    flags: list[str]
    changed: list[str]


def _inline(value: Any) -> str:
    """Return `value` on one line, so it cannot start a heading or list item.

    A raw HTML tag and an image link are defanged: the report may be previewed
    where either would fetch or hide content.
    """
    text = " ".join(str(value).split())
    return text.replace("<", "&lt;").replace("![", "!\\[")


def _where(source_id: str, labels: dict[str, str]) -> str:
    label = labels.get(source_id)
    source = _inline(source_id)
    return f"{source} {_inline(label)}" if label is not None else source


def _quoted(quote: Any) -> str:
    return f'"{_inline(quote)}"'


def _citation_text(citation: dict[str, Any], labels: dict[str, str]) -> str:
    if fs.is_repo_citation(citation):
        line = citation.get("line")
        where = _inline(citation["path"]) + (f":{line}" if line is not None else "")
    else:
        where = _where(citation["source"], labels)
    return f"{where}: {_quoted(citation['quote'])}"


def _finding_number(finding: dict[str, Any]) -> int:
    return int(finding["id"][1:])


def _earliest_citation(
    spans: tuple[fs.Span, ...], order: dict[str, int]
) -> tuple[int, int]:
    """Place a finding by its first input citation; repo-only ones come last."""
    placed = [(order[span.source], span.start) for span in spans if not span.is_repo]
    return min(placed, default=(len(order), 0))


def _ordered_questions(
    accepted: list[dict[str, Any]],
    sources: dict[str, str],
    spans: dict[str, tuple[fs.Span, ...]],
) -> list[dict[str, Any]]:
    order = {source_id: index for index, source_id in enumerate(sources)}
    asking = [
        finding
        for finding in accepted
        if finding["classification"]["class"] == fs.STAKEHOLDER_INPUT
    ]
    return sorted(
        asking,
        key=lambda finding: (
            *_earliest_citation(spans[finding["id"]], order),
            _finding_number(finding),
        ),
    )


def _mapping(work_dir: Path, validated: dict[str, Any], key: str) -> dict[str, Any]:
    value = validated.get(key, {})
    if not isinstance(value, dict):
        raise vf.work_dir_error(
            work_dir, workdir.VALIDATED_FILE, f"{key} must be a JSON object"
        )
    return value


def _worktree(work_dir: Path) -> dict[str, Any]:
    """Read `worktree.json`; each path list must hold only text."""
    worktree = workdir.load_json(work_dir, workdir.WORKTREE_FILE)
    for key in ("changed", "agent_memory"):
        if not fs.is_text_list(worktree.get(key, [])):
            raise vf.work_dir_error(
                work_dir,
                workdir.WORKTREE_FILE,
                TEXT["bad_path_list"].format(key=key),
            )
    return worktree


def build_report(
    work_dir: Path, date: str, repo_reader: fs.RepoReader | None = None
) -> Report:
    """Load the work directory and decide everything the report shows.

    Repo citations are read through `repo_reader`, by default the git
    repository that holds the current directory.
    """
    reader = GitRepoReader() if repo_reader is None else repo_reader
    manifest, texts = vf.load_source_texts(work_dir)
    validated = workdir.load_json(work_dir, workdir.VALIDATED_FILE)
    sources = fs.normalize_sources(texts)
    try:
        final = recheck.recheck(
            validated, sources, workdir.load_json(work_dir, workdir.MERGES_FILE), reader
        )
    except TypeError as exc:
        raise vf.work_dir_error(work_dir, workdir.VALIDATED_FILE, str(exc)) from exc
    entries = panel_roster.coverage(
        _mapping(work_dir, validated, "panel"),
        _mapping(work_dir, validated, "triggers"),
    )
    questions = _ordered_questions(final.accepted, sources, final.spans)
    worktree = _worktree(work_dir)
    partial = panel_roster.is_partial(entries)
    return Report(
        hint=manifest["slug_hint"],
        date=date,
        rerun=" ".join(manifest["rerun"].split()),
        labels={source["id"]: source["label"] for source in manifest["sources"]},
        accepted=sorted(final.accepted, key=_finding_number),
        rejected=final.rejected,
        questions=questions,
        entries=entries,
        partial=partial,
        next_step=panel_roster.next_step(entries, len(questions)),
        flags=panel_roster.flags(partial, worktree, final.undecided_groups),
        changed=worktree.get("changed", []),
    )


def _unfinished(report: Report) -> str:
    """Name each failed and each not-run panelist."""
    step = report.next_step
    return "; ".join(
        [TEXT["failed_detail"].format(name=name) for name in step.failed]
        + [TEXT["not_run_detail"].format(name=name) for name in step.not_run]
    )


def _next_step_text(report: Report, rerun: str) -> str:
    """Return the next-step line; `rerun` is the command as the reader sees it."""
    step = report.next_step
    detail = _unfinished(report)
    if step.kind == panel_roster.NEXT_RERUN:
        return TEXT["next_rerun"].format(detail=detail, rerun=rerun)
    if step.kind == panel_roster.NEXT_INCOMPLETE:
        return TEXT["next_incomplete"].format(detail=detail, rerun=rerun)
    if step.kind == panel_roster.NEXT_ANSWER:
        count = len(report.questions)
        return TEXT["next_answer"].format(
            count=count,
            noun="question" if count == 1 else "questions",
            rerun=rerun,
        )
    return TEXT["next_specs"]


def _header(report: Report, previous: str | None) -> list[str]:
    dispatched = [
        entry.panelist
        for entry in report.entries
        if entry.status in (panel_output.RAN, panel_output.FAILED)
        or (
            entry.status == panel_output.SKIPPED
            and entry.panelist in panel_roster.REQUIRED_PANELISTS
        )
    ]
    sources = ", ".join(_where(id_, report.labels) for id_ in report.labels)
    previous_text = (
        TEXT["previous_link"].format(name=previous) if previous else TEXT["none_value"]
    )
    notice = []
    if report.changed:
        paths = ", ".join(_quoted(path) for path in report.changed)
        notice = [TEXT["worktree_notice"].format(paths=paths), ""]
    lines = [
        *notice,
        TEXT["title"].format(hint=_inline(report.hint)),
        "",
        TEXT["date"].format(value=report.date),
        TEXT["sources"].format(value=sources),
        TEXT["panel"].format(value=", ".join(dispatched) or TEXT["none_value"]),
        TEXT["previous"].format(value=previous_text),
        "",
        TEXT["legend"],
        "",
    ]
    lines += [f"- **{term}**: {definition}" for term, definition in LEGEND]
    return lines


def _count(report: Report, category: str | None = None, kind: str | None = None) -> int:
    """Count accepted findings, optionally of one category and one class."""
    return sum(
        1
        for finding in report.accepted
        if category in (None, finding["category"])
        and kind in (None, finding["classification"]["class"])
    )


def _table_row(label: str, cells: list[int]) -> str:
    return f"| {label} | {' | '.join(map(str, cells))} | {sum(cells)} |"


def _summary(report: Report) -> list[str]:
    classes = fs.CLASSIFICATIONS
    lines = [
        f"| {TEXT['table_category']} | {' | '.join(classes)} | {TEXT['total']} |",
        f"|---|{'---|' * (len(classes) + 1)}",
    ]
    lines += [
        _table_row(category, [_count(report, category, kind) for kind in classes])
        for category in fs.CATEGORIES
    ]
    lines.append(_table_row(TEXT["total"], [_count(report, kind=k) for k in classes]))
    lines += ["", TEXT["count_rejected"].format(count=len(report.rejected))]
    lines.append(_review_line(report))
    if report.flags:
        lines.append(TEXT["flags"].format(flags=", ".join(report.flags)))
    lines.append(
        TEXT["next_step"].format(text=_next_step_text(report, _inline(report.rerun)))
    )
    return lines


def _review_line(report: Report) -> str:
    if not report.partial:
        return TEXT["review_complete"]
    return TEXT["review_partial"].format(detail=_unfinished(report))


def _questions(report: Report) -> list[str]:
    if not report.questions:
        return [TEXT["none"]]
    return [
        TEXT["question"].format(
            id=finding["id"],
            anchor=finding["id"].lower(),
            question=_inline(finding["classification"]["question"]),
            answer=_inline(finding["classification"]["recommended_answer"]),
        )
        for finding in report.questions
    ]


def _alternative_text(finding: dict[str, Any], labels: dict[str, str]) -> str:
    alternative = finding["alternative"]
    ruled_out_by = alternative.get("ruled_out_by")
    text = _inline(alternative["text"])
    if ruled_out_by is None or text == fs.NO_ALTERNATIVE:
        return text
    return TEXT["alternative_ruled_out"].format(
        text=text, citation=_citation_text(ruled_out_by, labels)
    )


def _classification_text(classification: dict[str, Any]) -> str:
    kind = classification["class"]
    if kind == fs.INFERABLE:
        return TEXT["inferable_detail"].format(
            kind=kind,
            resolution=_inline(classification["resolution"]),
            rationale=_inline(classification["rationale"]),
        )
    return TEXT["stakeholder_detail"].format(
        kind=kind,
        question=_inline(classification["question"]),
        answer=_inline(classification["recommended_answer"]),
    )


def _rewrite_text(rewrite: dict[str, Any], labels: dict[str, str]) -> str:
    template = {
        "replace": TEXT["rewrite_replace"],
        "insert-after": TEXT["rewrite_insert"],
        fs.DELETE: TEXT["rewrite_delete"],
    }[rewrite["action"]]
    return template.format(
        target=_inline(rewrite["target"]),
        where=_where(rewrite["source"], labels),
        text=_inline(rewrite.get("text", "")),
    )


def _finding(finding: dict[str, Any], labels: dict[str, str]) -> list[str]:
    lines = [
        f"#### {finding['id']}",
        "",
        TEXT["raised_by"].format(value=", ".join(map(_inline, finding["raised_by"]))),
        TEXT["issue"].format(value=_inline(finding["issue"])),
        TEXT["quotes"].format(
            value="; ".join(_citation_text(c, labels) for c in finding["citations"])
        ),
        TEXT["consequence"].format(value=_inline(finding["consequence"])),
    ]
    if "alternative" in finding:
        lines.append(
            TEXT["alternative"].format(value=_alternative_text(finding, labels))
        )
    lines += [
        TEXT["classification"].format(
            value=_classification_text(finding["classification"])
        ),
        TEXT["rewrite"].format(
            value=_rewrite_text(finding["suggested_rewrite"], labels)
        ),
    ]
    if finding.get("notes"):
        lines.append(
            TEXT["notes"].format(value="; ".join(map(_inline, finding["notes"])))
        )
    return [*lines, ""]


def _findings(report: Report) -> list[str]:
    if not report.accepted:
        return [TEXT["none"]]
    lines: list[str] = []
    for category in fs.CATEGORIES:
        members = [f for f in report.accepted if f["category"] == category]
        if not members:
            continue
        lines += [f"### {CATEGORY_HEADINGS[category]}", ""]
        for finding in members:
            lines += _finding(finding, report.labels)
    return lines[:-1]


def _rejected(report: Report) -> list[str]:
    if not report.rejected:
        return [TEXT["none"]]
    lines: list[str] = []
    for entry in report.rejected:
        quotes = ", ".join(_quoted(q) for q in entry["quotes"]) or TEXT["none_value"]
        lines += [
            TEXT["rejected_entry"].format(reason=_inline(entry["reason"])),
            TEXT["rejected_raised_by"].format(
                value=", ".join(map(_inline, entry["raised_by"])) or TEXT["none_value"]
            ),
            TEXT["rejected_issue"].format(
                value=_inline(entry["issue"]) or TEXT["none_value"]
            ),
            TEXT["rejected_quotes"].format(value=quotes),
        ]
    return lines


def _coverage_entry_text(
    entry: panel_roster.CoverageEntry, labels: dict[str, str]
) -> str:
    if entry.status == panel_roster.NOT_RUN:
        return TEXT["coverage_not_run"]
    if entry.status == panel_output.SKIPPED:
        return TEXT["coverage_skipped"].format(reason=_inline(entry.reason))
    if entry.status == panel_output.FAILED:
        return TEXT["coverage_failed"].format(reason=_inline(entry.reason))
    trigger = entry.trigger
    if trigger is None:
        return TEXT["coverage_ran"]
    if "error" in trigger:
        return TEXT["coverage_note"].format(note=_inline(trigger["error"]))
    return TEXT["coverage_triggered"].format(
        quote=_inline(trigger["quote"]), where=_where(trigger["source"], labels)
    )


def _coverage(report: Report) -> list[str]:
    return [
        TEXT["coverage_line"].format(
            name=entry.panelist, entry=_coverage_entry_text(entry, report.labels)
        )
        for entry in report.entries
    ]


def format_report(report: Report, previous: str | None) -> str:
    """Format `report` as Markdown; `previous` names the report it follows."""
    sections = (
        (TEXT["summary"], _summary(report)),
        (TEXT["questions"], _questions(report)),
        (TEXT["findings"], _findings(report)),
        (TEXT["rejected"], _rejected(report)),
        (TEXT["coverage"], _coverage(report)),
    )
    lines = _header(report, previous)
    for heading, body in sections:
        lines += ["", f"## {heading}", "", *body]
    return "\n".join(lines) + "\n"


def write_new_report(
    report_dir: Path, hint: str, date: str, build_text: Callable[[str | None], str]
) -> tuple[Path, str]:
    """Write the report to the first free name, never replacing a file."""
    report_dir.mkdir(parents=True, exist_ok=True)
    for _ in range(MAX_NAME_ATTEMPTS):
        plan = report_path.plan_report(report_dir, hint, date)
        text = build_text(plan.previous)
        try:
            with plan.path.open("x", encoding="utf-8") as handle:
                handle.write(text)
        except FileExistsError:
            continue
        return plan.path, text
    raise OSError(
        f"no free report name in {report_dir} after {MAX_NAME_ATTEMPTS} tries"
    )


def render(
    work_dir: Path | str,
    report_dir: Path | str,
    date: str,
    repo_reader: fs.RepoReader | None = None,
) -> Rendered:
    """Build the report from `work_dir` and write it under `report_dir`."""
    report = build_report(Path(work_dir), date, repo_reader)
    path, text = write_new_report(
        Path(report_dir),
        report.hint,
        date,
        lambda previous: format_report(report, previous),
    )
    return Rendered(path, text, report)


def format_summary(rendered: Rendered, work_dir: Path | str) -> str:
    """Format the printed summary: path, counts, flags, panelists, next step.

    It never holds finding text: no issue, quote, question, or reason.
    """
    report = rendered.report
    step = report.next_step
    lines = [
        TEXT["print_report"].format(path=rendered.path.absolute()),
        TEXT["print_findings"].format(
            total=_count(report),
            asking=_count(report, kind=fs.STAKEHOLDER_INPUT),
            inferable=_count(report, kind=fs.INFERABLE),
        ),
        TEXT["print_rejected"].format(count=len(report.rejected)),
    ]
    if report.flags:
        lines.append(TEXT["print_flags"].format(flags=", ".join(report.flags)))
    if step.failed:
        lines.append(TEXT["print_failed"].format(names=", ".join(step.failed)))
    if step.not_run:
        lines.append(TEXT["print_not_run"].format(names=", ".join(step.not_run)))
    lines.append(TEXT["print_next"].format(text=_next_step_text(report, report.rerun)))
    lines.append(TEXT["print_work_dir"].format(path=work_dir))
    return "\n".join(lines) + "\n"


def _date_argument(value: str) -> str:
    if not report_path.is_report_date(value):
        raise argparse.ArgumentTypeError(report_path.DATE_ERROR.format(value=value))
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--report-dir", required=True, type=Path)
    parser.add_argument(
        "--date",
        type=_date_argument,
        default=datetime.datetime.now().astimezone().date().isoformat(),
    )
    args = parser.parse_args(argv)
    try:
        rendered = render(args.work_dir, args.report_dir, args.date)
    except workdir.WorkDirError as exc:
        print(exc, file=sys.stderr)
        return vf.EXIT_BAD_WORK_DIR
    print(format_summary(rendered, args.work_dir), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
