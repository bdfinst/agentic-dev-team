#!/usr/bin/env python3
"""Deterministic eval grader — the reusable core behind the CI agent-eval gate.

This is the scriptable extraction of the grading rules described in
`plugins/dev-team/skills/agent-eval/SKILL.md` (Step 4). The /agent-eval skill
*dispatches* agents (which requires a model); this grader takes the agents'
recorded outputs ("actuals") and grades them against `evals/expected/*.json`
exactly, with no judgment. Keeping grading deterministic and model-free is what
lets it run as a CI gate (issue #99) and lets #101/#103/#108/#110 reuse it.

Inputs
------
--expected-dir DIR   Directory of expected/*.json (default: evals/expected).
--actuals FILE       JSON mapping fixture stem -> recorded outputs:
                       {
                         "<stem>": {
                           "agents": {
                             "<agent>": {"status": "...",
                                          "issues": [{"severity": "...",
                                                      "message": "..."}],
                                          "summary": "..."}
                           },
                           "skills": {
                             "<skill>": {"report": "full text",
                                          "gates": ["A"], "layers": ["unit"]}
                           }
                         }
                       }
                     A pair the dispatcher could not get output for is recorded
                     as a harness error instead of an output:
                       "<agent>": {"harness_error": {"class": "dispatch_error"
                                                              | "timeout"
                                                              | "parse_failure",
                                                     "detail": "optional text"}}
                     A pair with neither output nor such a record is a
                     `no_output` harness error. A harness error is never a pass
                     and never a regression: it is reported on its own.
--baseline FILE      Optional JSON: {"passing": ["<stem>::<agent>", ...]}.
                     Any pair listed there that now FAILS is a regression and
                     forces a non-zero exit. A baseline pair with no output
                     is a harness error, not a regression. Missing baseline
                     => any failure fails the run.

Modes
-----
--check-corpus       Structural mode (no actuals needed): assert every
                     expected/*.json is schema-valid and pairs with a fixture.
                     This is the model-free gate that always runs in CI.

Exit codes
----------
0  all graded pairs pass (or, with baseline, no baseline-passing pair regressed)
1  a regression / failure was detected (readable diff on stdout)
2  usage / corpus-integrity error
3  no pair was graded (every selected pair was a harness error, or none was
   selected): the run says nothing about the agents, so it is neither a pass
   nor a failure. A run that graded some pairs and also had harness errors
   exits on its graded pairs and lists the errors.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import NamedTuple

# Make the grader registry importable whether this module is run as a script
# (sys.path[0] is scripts/) or imported by a sibling (eval_variance/eval_ablation
# already insert scripts/ first, but this keeps the import robust either way).
sys.path.insert(0, str(Path(__file__).resolve().parent))
from datetime import UTC

from eval_graders import (
    DEFAULT_GRADERS,
    get_grader,
    is_registered,
    registered_graders,
)
from eval_graders.finding_ids import ENTRY_KEYS, finding_field_names
from eval_graders.finding_ids import matched_severity as finding_matched_severity

HARNESS_ERROR_KEY = "harness_error"
# The classes a dispatcher may record. `no_output` (nothing recorded for the
# pair) and `unknown` (a record naming any other class) are assigned here.
RECORDABLE_ERROR_CLASSES = ("dispatch_error", "timeout", "parse_failure")
NO_OUTPUT_ERROR_CLASS = "no_output"
UNKNOWN_ERROR_CLASS = "unknown"
EXIT_NOTHING_GRADED = 3
# Printed so a caller can read the count without parsing the report layout.
HARNESS_ERROR_COUNT_PREFIX = "harness_errors="
# NamedTuple, not dataclass: the model-effort harness loads this file by path without
# registering it in `sys.modules`, and a dataclass looks its own module up there.


class HarnessError(NamedTuple):
    """A pair that could not be graded because the harness produced no usable output."""

    pair: str
    error_class: str
    detail: str = ""


class GradeRun(NamedTuple):
    """What grading `actuals` produced: graded pairs and, apart from them, harness errors."""

    results: list  # (pair, passed, fails) per graded pair
    baseline_pass: set | None
    harness_errors: list


def _parse_harness_error(got) -> tuple[str, str] | None:
    """The (class, detail) of a harness-error record, or None for real output.

    A class outside RECORDABLE_ERROR_CLASSES is reported as `unknown`, never
    dropped: a record that says the dispatch failed is a failure to grade.
    """
    if not isinstance(got, dict) or HARNESS_ERROR_KEY not in got:
        return None
    record = got[HARNESS_ERROR_KEY]
    if not isinstance(record, dict):
        return UNKNOWN_ERROR_CLASS, ""
    error_class = record.get("class")
    if error_class not in RECORDABLE_ERROR_CLASSES:
        error_class = UNKNOWN_ERROR_CLASS
    # One line: the detail is model-written, and a newline in it could forge a
    # `harness_errors=` count line or a workflow command in the log.
    return error_class, " ".join(str(record.get("detail") or "").split())


def _load_json(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:  # pragma: no cover - io
        raise SystemExit(f"error: cannot read {path}: {exc}") from exc


# --------------------------------------------------------------------------
# Grading — dispatched through the pluggable grader registry (issue #309).
# The `verdict` grader carries the original agent-verdict rules; `skill_gate`
# carries the advisory-skill (tlg-*) rules. New genres register a module in
# scripts/eval_graders/ — no edits here. See eval_graders/__init__.py.
# --------------------------------------------------------------------------


def entry_grader(block: str, espec: dict) -> str:
    """Resolve the grader name for one expected entry.

    An explicit ``grader`` field wins; otherwise fall back to the block default
    (agents -> verdict, skills -> skill_gate) so pre-registry fixtures are
    unchanged.
    """
    return espec.get("grader", DEFAULT_GRADERS.get(block, "verdict"))


# --------------------------------------------------------------------------
# Corpus integrity (model-free CI gate).
# --------------------------------------------------------------------------

# Allowed `_calibration.source` values, each mapped to the non-empty string
# keys that source must also record. A `generated` label is only trustworthy
# when it can be traced back to the generator, mutation and seed that made it.
CALIBRATION_SOURCE_KEYS: dict[str, tuple[str, ...]] = {
    "measured": (),
    "estimated-by-analogy": (),
    "generated": ("generator", "mutation", "seed"),
}
CALIBRATION_SOURCES = set(CALIBRATION_SOURCE_KEYS)


def _is_keyword(kw) -> bool:
    return isinstance(kw, str) and bool(kw.strip())


def keyword_problems(label: str, espec: dict) -> list[str]:
    """Shape-check `mustMention`/`mustNotMention`: a list whose entries are each a
    keyword or a non-empty list of alternative keywords."""
    problems = []
    for field in ("mustMention", "mustNotMention"):
        kws = espec.get(field)
        if kws is None:
            continue
        if not isinstance(kws, list):
            problems.append(f"{label}.{field} must be a list")
            continue
        for kw in kws:
            if not _is_keyword_entry(kw):
                problems.append(
                    f"{label}.{field} entry {kw!r} must be a keyword or a "
                    f"non-empty list of alternative keywords"
                )
    return problems


def _is_keyword_entry(kw) -> bool:
    """A keyword, or a non-empty list of alternative keywords."""
    return _is_keyword(kw) or (
        isinstance(kw, list) and bool(kw) and all(_is_keyword(a) for a in kw)
    )


def _finding_field_item_ok(item) -> bool:
    if isinstance(item, str):
        return True
    if not (isinstance(item, dict) and isinstance(item.get("field"), str)):
        return False
    where = item.get("where", {})
    return isinstance(where, dict) and all(isinstance(v, list) for v in where.values())


def _finding_fields_problems(label: str, espec: dict) -> list[str]:
    """Reject a `findingFields` value the grader cannot read.

    A readable value is a list whose items are each a key name or an object with
    a string `field` and, optionally, a `where` object mapping keys to lists.
    """
    items = espec.get("findingFields", [])
    if not isinstance(items, list):
        return [f"{label}.findingFields must be a list"]
    return [
        f"{label}.findingFields entry {item!r} must be a key name or an object with a "
        f"string 'field' and an optional 'where' mapping keys to lists"
        for item in items
        if not _finding_field_item_ok(item)
    ]


def _finding_id_entry_problems(label: str, entry: dict, field_names: set) -> list[str]:
    problems = []
    unknown = sorted(set(entry) - ENTRY_KEYS)
    if unknown:
        problems.append(f"{label} has unknown keys {unknown}")
    if not entry.get("anyOf") and not entry.get("allOf"):
        problems.append(f"{label} needs a non-empty anyOf or allOf")
    for key in ("textFields", "fields", "severityAnyOf"):
        value = entry.get(key)
        if value is not None and not (
            isinstance(value, list) and value and all(_is_keyword(v) for v in value)
        ):
            problems.append(
                f"{label}.{key} must be a non-empty list of non-empty strings"
            )
    for key in ("anyOf", "allOf"):
        keywords = entry.get(key)
        if keywords is not None and not (
            isinstance(keywords, list)
            and keywords
            and all(_is_keyword_entry(kw) for kw in keywords)
        ):
            problems.append(
                f"{label}.{key} must be a non-empty list whose entries are each a keyword "
                f"or a non-empty list of alternative keywords"
            )
    fields = entry.get("fields")
    for name in fields if isinstance(fields, list) else []:
        if isinstance(name, str) and name not in field_names:
            problems.append(f"{label}.fields names {name!r}, not in findingFields")
    if "near" in entry:
        problems.extend(_near_problems(f"{label}.near", entry["near"]))
    return problems


def _near_problems(label: str, near) -> list[str]:
    """Shape-check an entry's `near`: names and/or places, and the window around a place."""
    if not isinstance(near, dict):
        return [f"{label} must be an object"]
    problems = []
    unknown = sorted(set(near) - {"names", "places", "within"})
    if unknown:
        problems.append(f"{label} has unknown keys {unknown}")
    names, places = near.get("names"), near.get("places")
    if names is not None and not (
        isinstance(names, list) and names and all(_is_keyword(n) for n in names)
    ):
        problems.append(f"{label}.names must be a non-empty list of non-empty strings")
    if places is not None and not (
        isinstance(places, list) and places and all(_place_ok(p) for p in places)
    ):
        problems.append(
            f"{label}.places must be a non-empty list of objects with a string "
            f"'file', an integer 'line' from 1 and, optionally, an integer 'within' "
            f"from 0"
        )
    window = near.get("within")
    if window is not None and not (
        isinstance(window, int) and not isinstance(window, bool) and window >= 0
    ):
        problems.append(f"{label}.within must be an integer from 0")
    if not names and not places and not problems:
        problems.append(f"{label} needs names or places")
    return problems


def _place_ok(place) -> bool:
    if not isinstance(place, dict):
        return False
    line, window = place.get("line"), place.get("within", 0)
    return (
        {"file", "line"} <= set(place) <= {"file", "line", "within"}
        and _is_keyword(place["file"])
        and isinstance(line, int)
        and not isinstance(line, bool)
        and line >= 1
        and isinstance(window, int)
        and not isinstance(window, bool)
        and window >= 0
    )


def finding_id_problems(label: str, espec: dict) -> list[str]:
    """Shape-check a `finding_ids` block's `expectedFindingIds` entries.

    A misspelled scoping key would otherwise be ignored, and the entry would fall
    back to searching every string of every finding, the echo match the scoping
    keys exist to prevent. An empty anyOf, allOf, fields, textFields or
    severityAnyOf list is rejected for the same reason: the grader can never match it.
    """
    problems = _finding_fields_problems(label, espec)
    if problems:
        return problems
    entries = espec.get("expectedFindingIds")
    if entries is None:
        return []
    if not isinstance(entries, list):
        return [f"{label}.expectedFindingIds must be a list"]
    field_names = finding_field_names(espec)
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            problems.append(
                f"{label}.expectedFindingIds entry {entry!r} needs a string id"
            )
            continue
        entry_label = f"{label}.expectedFindingIds[{entry['id']}]"
        problems.extend(_finding_id_entry_problems(entry_label, entry, field_names))
    return problems


# Allowed `hard.reason` values: why a weaker model tier plausibly misses the
# expected verdict on this fixture. See evals/README.md "Hard and clean fixtures".
HARD_REASONS = {"subtle-defect", "distractor", "long-file"}


def hard_problems(label: str, hard) -> list[str]:
    """Shape-check an optional `hard` marker on one agent/skill entry."""
    if hard is None:
        return []
    if not isinstance(hard, dict):
        return [f"{label}.hard must be an object"]
    problems = []
    if hard.get("reason") not in HARD_REASONS:
        problems.append(
            f"{label}.hard.reason must be one of {sorted(HARD_REASONS)}, "
            f"got {hard.get('reason')!r}"
        )
    note = hard.get("note")
    if not isinstance(note, str) or not note.strip():
        problems.append(f"{label}.hard.note must say what makes it hard")
    return problems


def check_corpus(expected_dir: Path, fixtures_dir: Path):
    """Return (fatal_problems, warnings).

    Fatal = a contract the grader cannot tolerate (invalid JSON, missing
    'fixture' key, no applicable* target, agents-block/applicableAgents
    drift). Warnings = a missing fixture FILE for an expected JSON — flagged
    but non-fatal so a pre-existing corpus gap does not red-line the gate.
    """
    problems: list[str] = []
    warnings: list[str] = []
    expected_files = sorted(expected_dir.glob("*.json"))
    if not expected_files:
        problems.append(f"no expected/*.json found in {expected_dir}")

    # Pairing is by stem (SKILL.md Step 2: "Match the fixture stem — filename
    # without extension — to its expected JSON; for directory fixtures the
    # directory name is the stem"). Python's .stem strips one extension, which
    # matches the corpus convention expected = fixture-with-final-ext→.json
    # (e.g. fixture sv-x.svelte.ts -> expected sv-x.svelte.json).
    fixture_stems = set()
    if fixtures_dir.is_dir():
        for p in fixtures_dir.iterdir():
            fixture_stems.add(p.name if p.is_dir() else p.stem)

    for ef in expected_files:
        try:
            spec = json.loads(ef.read_text())
        except json.JSONDecodeError as exc:
            problems.append(f"{ef.name}: invalid JSON ({exc})")
            continue

        stem = ef.stem  # canonical stem == expected filename without .json
        if not spec.get("fixture"):
            problems.append(f"{ef.name}: missing 'fixture' key")
        has_agents = "applicableAgents" in spec or "agents" in spec
        has_skills = "applicableSkills" in spec or "skills" in spec
        has_integration = "integration" in spec
        if not (has_agents or has_skills or has_integration):
            problems.append(
                f"{ef.name}: declares neither applicableAgents, "
                f"applicableSkills, nor an integration block"
            )
        # Integration fixture manifests (#313): each integration entry must name
        # a frozen spec, a golden-repo snapshot, and a non-empty test-command
        # list — the runner needs all three to build and grade the worktree.
        for name, ispec in spec.get("integration", {}).items():
            if not isinstance(ispec, dict):
                problems.append(f"{ef.name}: integration.{name} is not an object")
                continue
            for field in ("spec", "goldenRepo"):
                if not ispec.get(field):
                    problems.append(f"{ef.name}: integration.{name} missing {field!r}")
            cmds = ispec.get("testCommands")
            if not isinstance(cmds, list) or not cmds:
                problems.append(
                    f"{ef.name}: integration.{name} needs a non-empty testCommands list"
                )
        # Cross-check: agents block keys should match applicableAgents.
        for agent in spec.get("agents", {}):
            if agent not in spec.get("applicableAgents", []):
                problems.append(
                    f"{ef.name}: agents block has {agent!r} not in applicableAgents"
                )
        # Registry contract (#309): any explicit `grader` must be registered.
        for block in ("agents", "skills"):
            for name, espec in spec.get(block, {}).items():
                if not isinstance(espec, dict):
                    continue
                g = espec.get("grader")
                if g is not None and not is_registered(g):
                    problems.append(
                        f"{ef.name}: {block}.{name} declares unknown grader "
                        f"{g!r} (known: {', '.join(registered_graders())})"
                    )
                # Calibration provenance (#1466): an optional, purely
                # informational note on *why* a min/max tolerance window was
                # set the way it was — "measured" against a real agent run,
                # or "estimated-by-analogy" to a neighboring fixture. Ignored
                # by grading; explicitly recognized and shape-checked here so
                # a future schema-tightening pass doesn't silently reject it,
                # and so a typo'd source doesn't silently mean nothing. See
                # evals/README.md "Calibration provenance".
                calib = espec.get("_calibration")
                if calib is not None:
                    if not isinstance(calib, dict):
                        problems.append(
                            f"{ef.name}: {block}.{name}._calibration must be an object"
                        )
                    elif not (
                        isinstance(calib.get("source"), str)
                        and calib["source"] in CALIBRATION_SOURCES
                    ):
                        problems.append(
                            f"{ef.name}: {block}.{name}._calibration.source "
                            f"must be one of {sorted(CALIBRATION_SOURCES)}, "
                            f"got {calib.get('source')!r}"
                        )
                    else:
                        for key in CALIBRATION_SOURCE_KEYS[calib["source"]]:
                            if not _is_keyword(calib.get(key)):
                                problems.append(
                                    f"{ef.name}: {block}.{name}._calibration "
                                    f"with source {calib['source']!r} needs a "
                                    f"non-empty {key!r}"
                                )
                problems.extend(
                    hard_problems(f"{ef.name}: {block}.{name}", espec.get("hard"))
                )
                problems.extend(keyword_problems(f"{ef.name}: {block}.{name}", espec))
                problems.extend(
                    finding_id_problems(f"{ef.name}: {block}.{name}", espec)
                )
        if fixture_stems and stem not in fixture_stems:
            warnings.append(
                f"{ef.name}: no fixture file/dir with stem {stem!r} in {fixtures_dir}"
            )
    return problems, warnings


# --------------------------------------------------------------------------
# Run grading against actuals.
# --------------------------------------------------------------------------


def _pair_harness_error(pair: str, got) -> HarnessError | None:
    """The harness error for a pair whose recorded output is `got`, or None when it is real output."""
    if got is None:
        return HarnessError(pair, NO_OUTPUT_ERROR_CLASS)
    recorded_error = _parse_harness_error(got)
    if recorded_error is None:
        return None
    error_class, detail = recorded_error
    return HarnessError(pair, error_class, detail)


def _grade_pair(block: str, espec: dict, got) -> tuple[bool, list]:
    """Grade one pair's real output through its registered grader; return (passed, fails)."""
    grader_name = entry_grader(block, espec)
    grader = get_grader(grader_name)
    if grader is None:
        return False, [
            (
                f"unknown grader {grader_name!r} (known: "
                f"{', '.join(registered_graders())})"
            )
        ]
    fails = grader(espec, got)
    return not fails, fails


class Pair(NamedTuple):
    """One corpus pair: an agent, skill or integration entry on one fixture stem."""

    stem: str
    block: str
    name: str
    espec: dict

    @property
    def key(self) -> str:
        """The `<stem>::<name>` label every report and plan file uses."""
        return f"{self.stem}::{self.name}"


def iter_pairs(expected_dir: Path, only: set | None, blocks: set | None):
    """Yield every corpus pair in grading order, limited by `only` and `blocks`.

    Blocks come in registry order (agents, skills, integration), one expected
    file at a time in name order. `only` limits the names; `blocks` limits the
    block types. Each entry's grader is resolved later, by the caller.
    """
    for ef in sorted(expected_dir.glob("*.json")):
        spec = json.loads(ef.read_text())
        for block in DEFAULT_GRADERS:
            if blocks and block not in blocks:
                continue
            for name, espec in spec.get(block, {}).items():
                if only and name not in only:
                    continue  # diff-scoped run: this target did not change
                yield Pair(ef.stem, block, name, espec)


def grade_run(
    expected_dir: Path,
    actuals: dict,
    baseline: dict | None,
    only: set | None = None,
    blocks: set | None = None,
) -> GradeRun:
    """Grade `actuals` against the expected entries.

    A pair with no recorded output, or with a harness-error record, is a
    harness error: it goes in `harness_errors` and never in `results`, so it is
    neither a pass nor a failure. `only` limits grading to the named agents or
    skills; `blocks` limits it to the named blocks (agents, skills, integration).
    """
    baseline_pass = set(baseline.get("passing", [])) if baseline else None
    results = []  # (pair, passed, fails)
    harness_errors = []
    for pair in iter_pairs(expected_dir, only, blocks):
        # Each entry's grader is resolved from the registry; an explicit
        # `grader` field overrides the per-block default. Adding a block type is
        # a DEFAULT_GRADERS entry — no new branch here.
        got = actuals.get(pair.stem, {}).get(pair.block, {}).get(pair.name)
        error = _pair_harness_error(pair.key, got)
        if error is not None:
            harness_errors.append(error)
            continue
        passed, fails = _grade_pair(pair.block, pair.espec, got)
        results.append((pair.key, passed, fails))

    return GradeRun(results, baseline_pass, harness_errors)


def matched_severity(
    expected_dir: Path, stem: str, agent: str, actual: dict
) -> str | None:
    """The severity of the finding that satisfied `agent`'s `finding_ids` entry on `stem`.

    `None` when the entry is graded by another grader, or no matching finding
    names a severity.
    """
    for pair in iter_pairs(expected_dir, {agent}, None):
        if pair.stem == stem and entry_grader(pair.block, pair.espec) == "finding_ids":
            return finding_matched_severity(pair.espec, actual)
    return None


def run_grading(
    expected_dir: Path, actuals: dict, baseline: dict | None, only: set | None = None
):
    """Grade `actuals`; return (results, baseline_pass), harness errors left out.

    For callers that count graded pairs (pass@k, the replay cache, ablation): a
    harness error is not a graded pair, so it is not in `results`. `grade_run`
    returns the harness errors too.
    """
    run = grade_run(expected_dir, actuals, baseline, only)
    return run.results, run.baseline_pass


def _print_harness_errors(harness_errors: list) -> None:
    """Print harness errors under their own heading, then their count on a stable line."""
    if not harness_errors:
        return
    print("## Harness errors (not graded; neither a pass nor a regression)")
    for error in harness_errors:
        print(f"  ! {error.pair}: {error.error_class}")
        if error.detail:
            print(f"      - {error.detail}")
    print(f"{HARNESS_ERROR_COUNT_PREFIX}{len(harness_errors)}\n")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--expected-dir", default="evals/expected")
    ap.add_argument("--fixtures-dir", default="evals/fixtures")
    ap.add_argument("--actuals")
    ap.add_argument("--baseline")
    ap.add_argument(
        "--quarantine",
        help="quarantine.json (#231): flaky pairs that fail but must "
        "not block — informs, does not gate",
    )
    ap.add_argument(
        "--only",
        default="",
        help="comma-separated agent/skill names to grade "
        "(diff-scoped run); empty means all",
    )
    ap.add_argument(
        "--blocks",
        default="",
        help="comma-separated blocks to grade (agents, skills, "
        "integration); empty means all. A run whose actuals "
        "hold only one block names it, so the other blocks' "
        "pairs are not reported as having no output",
    )
    ap.add_argument(
        "--write-baseline",
        metavar="PATH",
        help="write a baseline.json of all currently-passing pairs "
        "to PATH (use with --actuals; records the pass set)",
    )
    ap.add_argument("--check-corpus", action="store_true")
    args = ap.parse_args(argv)

    expected_dir = Path(args.expected_dir)
    if not expected_dir.is_dir():
        print(f"error: expected dir not found: {expected_dir}", file=sys.stderr)
        return 2

    if args.check_corpus:
        problems, warnings = check_corpus(expected_dir, Path(args.fixtures_dir))
        for w in warnings:
            print(f"  ⚠ {w}")
        if problems:
            print("Eval corpus integrity FAILED:")
            for p in problems:
                print(f"  ✗ {p}")
            return 2
        n = len(list(expected_dir.glob("*.json")))
        print(
            f"Eval corpus OK: {n} expected fixtures valid"
            f"{f' ({len(warnings)} missing-fixture warning(s))' if warnings else ''}."
        )
        return 0

    if not args.actuals:
        print("error: --actuals required unless --check-corpus", file=sys.stderr)
        return 2

    actuals = _load_json(Path(args.actuals))
    baseline = _load_json(Path(args.baseline)) if args.baseline else None
    quarantined: set = set()
    if args.quarantine and Path(args.quarantine).exists():
        q = _load_json(Path(args.quarantine))
        quarantined = set(q.get("quarantine", []) if isinstance(q, dict) else q)

    only = {s.strip() for s in args.only.split(",") if s.strip()} or None
    blocks = {s.strip() for s in args.blocks.split(",") if s.strip()} or None
    unknown_blocks = sorted((blocks or set()) - set(DEFAULT_GRADERS))
    if unknown_blocks:
        print(
            f"error: unknown block(s) {', '.join(unknown_blocks)} "
            f"(known: {', '.join(DEFAULT_GRADERS)})",
            file=sys.stderr,
        )
        return 2
    run = grade_run(expected_dir, actuals, baseline, only, blocks)
    results, baseline_pass = run.results, run.baseline_pass
    harness_errors = run.harness_errors
    if only:
        print(f"(diff-scoped to: {', '.join(sorted(only))})\n")

    if args.write_baseline:
        target = Path(args.write_baseline)
        # Merge into an existing baseline so a diff-scoped run tops up rather
        # than clobbers. Pairs graded this run are updated (passing added,
        # failing removed); pairs outside this run's scope are left untouched.
        existing = set()
        if target.exists():
            try:
                existing = set(json.loads(target.read_text()).get("passing", []))
            except (OSError, json.JSONDecodeError):
                existing = set()
        _print_harness_errors(harness_errors)
        graded_pass = {p for p, ok, _ in results if ok}
        graded_fail = {p for p, ok, _ in results if not ok}
        merged = (existing | graded_pass) - graded_fail
        from datetime import datetime

        target.write_text(
            json.dumps(
                {
                    "_comment": "Regression baseline for the agent-eval CI gate (#99). "
                    "Pairs listed here must not regress. Update with "
                    "eval_grade.py --actuals <f> --write-baseline (merges "
                    "into this file: passing pairs added, pairs tested-but-"
                    "failing removed, untested pairs kept).",
                    # Stamped 'measured' because this baseline came from grading a real
                    # actuals.json run, distinguishing it from a hand-authored seed (#133).
                    "provenance": "measured",
                    "recorded_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "passing": sorted(merged),
                },
                indent=2,
            )
            + "\n"
        )
        added = sorted(graded_pass - existing)
        removed = sorted(existing & graded_fail)
        print(
            f"Baseline merged → {target}: {len(merged)} total "
            f"(+{len(added)} added, -{len(removed)} removed)"
        )
        if added:
            print("  added:   " + ", ".join(added))
        if removed:
            print("  removed: " + ", ".join(removed))
        return 0 if results else EXIT_NOTHING_GRADED

    passed = [r for r in results if r[1]]
    failed = [r for r in results if not r[1]]

    error_note = (
        f" ({len(harness_errors)} harness error(s), not graded)"
        if harness_errors
        else ""
    )
    print(f"# Eval grade — {len(passed)}/{len(results)} pairs passed{error_note}\n")
    _print_harness_errors(harness_errors)
    if failed:
        print("## Failures")
        for pair, _, fails in failed:
            regressed = baseline_pass is not None and pair in baseline_pass
            if regressed and pair in quarantined:
                tag = " [QUARANTINED]"
            elif regressed:
                tag = " [REGRESSION]"
            else:
                tag = ""
            print(f"  ✗ {pair}{tag}")
            for f in fails:
                print(f"      - {f}")

    if not results:
        print(
            f"Result: no pair was graded ({len(harness_errors)} harness "
            f"error(s)). This run says nothing about the agents."
        )
        return EXIT_NOTHING_GRADED

    # Determine exit: with a baseline, only baseline-passing regressions block —
    # and a quarantined (flaky) pair informs but never blocks (#231).
    if baseline_pass is not None:
        regressions = [
            p
            for p, ok, _ in results
            if not ok and p in baseline_pass and p not in quarantined
        ]
        ignored = [
            p
            for p, ok, _ in results
            if not ok and p in baseline_pass and p in quarantined
        ]
        if ignored:
            print(
                f"\n{len(ignored)} baseline pair(s) failed but are quarantined "
                f"(flaky) — not blocking."
            )
        if regressions:
            print(f"\n{len(regressions)} regression(s) against baseline.")
            return 1
        print("\nNo regressions against baseline.")
        return 0

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
