#!/usr/bin/env python3
"""Validate a /refine-spec panel's findings; write `validated.json`.

Usage: validate_findings.py --work-dir D

Reads the sources manifest, the source texts, and the panel result files
through `workdir.py`; derives each panelist's status; checks every finding one
at a time with `finding_schema.check_finding`; and checks each `.trigger` quote
against the sources. A gherkin critic's native output goes through
`gherkin_adapter` instead, and only the citations of its findings are checked;
consolidation completes them later. A repo citation is read through the git repository that
holds the current directory, resolved only when a finding has one. The file
lists `overlap_groups`: the ids of accepted findings that may describe one
problem. One bad finding never fails its panelist. Exit 2 with one line on a
missing or malformed work-directory file.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import finding_schema as fs
import gherkin_adapter
import panel_output
import workdir
from panel_roster import (
    GHERKIN_PANELISTS,
    REQUIRED_PANELISTS,
    TRIGGER_MISSING,
    TRIGGER_NOT_FOUND,
)
from repo_reader import GitRepoReader

EXIT_BAD_WORK_DIR = 2


def work_dir_error(
    work_dir: Path | str, name: str, reason: str
) -> workdir.WorkDirError:
    """A one-line `WorkDirError` in the form `workdir.py` uses."""
    return workdir.WorkDirError(f"{name} in work directory {work_dir}: {reason}")


def load_source_texts(work_dir: Path | str) -> tuple[dict[str, Any], dict[str, str]]:
    """Read the manifest and every source text, keyed by source id."""
    work_dir = Path(work_dir)
    manifest = workdir.load_sources(work_dir)
    texts: dict[str, str] = {}
    for source in manifest["sources"]:
        text = workdir.source_text(work_dir, source)
        if text is None:
            raise work_dir_error(work_dir, source["text_path"], "is missing")
        texts[source["id"]] = text
    return manifest, texts


def _without_internal_fields(raw: Any) -> Any:
    if not isinstance(raw, dict):
        return raw
    return {k: v for k, v in raw.items() if k not in fs.INTERNAL_FIELDS}


def _check_trigger(trigger: str, sources: dict[str, str]) -> dict[str, str]:
    if not trigger:
        return {"error": TRIGGER_MISSING}
    span = fs.locate_quote(trigger, sources)
    if span is None:
        return {"error": TRIGGER_NOT_FOUND}
    return {"quote": trigger, "source": span.source}


def _adapted_output(
    panelist: str, files: dict[str, str | None], sources: dict[str, str]
) -> gherkin_adapter.Adapted | None:
    """Adapt a gherkin critic's native output; None when it has none.

    An error fails the critic whatever its output, so it is never adapted.
    """
    output = files["output"]
    if panelist not in GHERKIN_PANELISTS or output is None or files["error"]:
        return None
    try:
        parsed = panel_output.parse_output(output)
    except ValueError:
        return None
    if not gherkin_adapter.is_native_output(parsed):
        return None
    return gherkin_adapter.adapt(parsed, sources)


def _adapted_verdict(
    finding: dict[str, Any],
    sources: dict[str, str],
    repo_reader: fs.RepoReader,
) -> fs.Verdict:
    """Check only an adapted finding's citations; its content is still empty."""
    spans, reason = fs.resolve_citations(finding["citations"], sources, repo_reader)
    if reason is not None:
        return fs.Verdict(None, reason)
    return fs.Verdict(finding, None, tuple(spans))


def validate(
    work_dir: Path | str, repo_reader: fs.RepoReader | None = None
) -> dict[str, Any]:
    """Validate the panel in `work_dir` and write `validated.json`.

    Repo citations are read through `repo_reader`, by default the git
    repository that holds the current directory.
    """
    work_dir = Path(work_dir)
    reader = GitRepoReader() if repo_reader is None else repo_reader
    _, texts = load_source_texts(work_dir)
    sources = fs.normalize_sources(texts)
    validated: dict[str, Any] = {
        "accepted": [],
        "rejected": [],
        "panel": {},
        "triggers": {},
    }
    members: list[tuple[dict[str, Any], tuple[fs.Span, ...]]] = []
    for panelist, files in workdir.read_panel(work_dir).items():
        skip = None if panelist in REQUIRED_PANELISTS else files["skip"]
        adapted = _adapted_output(panelist, files, sources)
        status = (
            panel_output.PanelStatus(panel_output.RAN, None, adapted.findings)
            if adapted is not None
            else panel_output.panel_status(files["output"], files["error"], skip)
        )
        if status is None:
            continue
        validated["panel"][panelist] = {
            "status": status.status,
            "reason": status.reason,
        }
        if files["trigger"] is not None:
            validated["triggers"][panelist] = _check_trigger(files["trigger"], sources)
        for raw in status.findings or []:
            verdict = (
                _adapted_verdict(raw, sources, reader)
                if adapted is not None
                else fs.check_finding(_without_internal_fields(raw), sources, reader)
            )
            if verdict.finding is None:
                validated["rejected"].append(
                    fs.rejected_entry(raw, verdict.reason, [panelist])
                )
                continue
            verdict.finding["id"] = f"F{len(validated['accepted']) + 1}"
            verdict.finding["raised_by"] = [panelist]
            validated["accepted"].append(verdict.finding)
            members.append((verdict.finding, verdict.spans))
        for raw, reason in adapted.rejected if adapted is not None else []:
            validated["rejected"].append(fs.rejected_entry(raw, reason, [panelist]))
    validated["overlap_groups"] = fs.overlap_groups(members)
    workdir.write_json(work_dir, workdir.VALIDATED_FILE, validated)
    return validated


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--work-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        validated = validate(args.work_dir)
    except workdir.WorkDirError as exc:
        print(exc, file=sys.stderr)
        return EXIT_BAD_WORK_DIR
    print(
        f"validated: {len(validated['accepted'])} accepted, "
        f"{len(validated['rejected'])} rejected"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
