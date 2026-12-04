#!/usr/bin/env python3
"""Validate a /refine-spec panel's findings; write `validated.json`.

Usage: validate_findings.py --work-dir D

Reads the sources manifest, the source texts, and the panel result files
through `workdir.py`; derives each panelist's status; checks every finding one
at a time with `finding_schema.check_finding`; and checks each `.trigger` quote
against the sources. One bad finding never fails its panelist. Exit 2 with one
line on a missing or malformed work-directory file.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import finding_schema as fs
import panel_output
import workdir

EXIT_BAD_WORK_DIR = 2

TRIGGER_NOT_FOUND = "trigger quote not found"
TRIGGER_MISSING = "trigger quote missing"


def load_source_texts(work_dir: Path | str) -> tuple[dict[str, Any], dict[str, str]]:
    """Read the manifest and every source text, keyed by source id."""
    work_dir = Path(work_dir)
    manifest = workdir.load_sources(work_dir)
    texts: dict[str, str] = {}
    for source in manifest["sources"]:
        text = workdir.source_text(work_dir, source)
        if text is None:
            raise workdir.WorkDirError(
                f"{source['text_path']} in work directory {work_dir}: is missing"
            )
        texts[source["id"]] = text
    return manifest, texts


def _string(value: Any) -> str:
    return value if isinstance(value, str) else ""


def rejected_entry(
    raw: Any, reason: str | None, raised_by: list[str]
) -> dict[str, Any]:
    """Describe a rejected finding by its raisers, reason, issue text, and quotes."""
    finding = raw if isinstance(raw, dict) else {}
    citations = finding.get("citations")
    quotes = [
        citation["quote"]
        for citation in (citations if isinstance(citations, list) else [])
        if isinstance(citation, dict) and isinstance(citation.get("quote"), str)
    ]
    return {
        "raised_by": raised_by,
        "reason": reason,
        "issue": _string(finding.get("issue")),
        "quotes": quotes,
    }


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


def validate(work_dir: Path | str) -> dict[str, Any]:
    """Validate the panel in `work_dir` and write `validated.json`."""
    work_dir = Path(work_dir)
    _, texts = load_source_texts(work_dir)
    sources = fs.normalize_sources(texts)
    validated: dict[str, Any] = {
        "accepted": [],
        "rejected": [],
        "panel": {},
        "triggers": {},
    }
    for panelist, files in workdir.read_panel(work_dir).items():
        status = panel_output.panel_status(
            files["output"], files["error"], files["skip"]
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
            verdict = fs.check_finding(_without_internal_fields(raw), sources)
            if verdict.finding is None:
                validated["rejected"].append(
                    rejected_entry(raw, verdict.reason, [panelist])
                )
                continue
            verdict.finding["id"] = f"F{len(validated['accepted']) + 1}"
            verdict.finding["raised_by"] = [panelist]
            validated["accepted"].append(verdict.finding)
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
