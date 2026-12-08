"""Doc-to-code checks for the sliced-mode documentation wiring.

SKILL.md and sliced-mode.md name script functions, files, agents, flags, and
paths the sliced-review scripts implement. These checks resolve each name
against the code (or compare a documented value with the one the script
uses) instead of pinning wording. Grows as later slices author their
sliced-mode.md sections.
"""

from __future__ import annotations

import ast
import importlib.util
import re
from pathlib import Path

_PLUGIN_DIR = Path(__file__).resolve().parents[2]
_SKILL_DIR = _PLUGIN_DIR / "skills" / "code-review"
_SCRIPTS_DIR = _SKILL_DIR / "scripts"
_SKILL_MD = (_SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
_SLICED_MD = (_SKILL_DIR / "sliced-mode.md").read_text(encoding="utf-8")
_OUTPUT_FMT = (_SKILL_DIR / "output-format.md").read_text(encoding="utf-8")


def _load_script(name: str):
    spec = importlib.util.spec_from_file_location(
        f"_sliced_mode_docs_{name}", _SCRIPTS_DIR / f"{name}.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _script_function_names() -> set[str]:
    names: set[str] = set()
    for path in _SCRIPTS_DIR.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names |= {
            node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
        }
    return names


def _panel_section() -> str:
    return _SLICED_MD.split("## Per-slice review panel", 1)[1].split("\n## ", 1)[0]


def _consolidation_section() -> str:
    return _SLICED_MD.split("## Consolidation", 1)[1]


# --- SKILL.md: flags + activation routing (Slice 1) ---------------------------


def test_skill_documents_slice_flags():
    for flag in ("--slice", "--resume", "--no-slice"):
        assert flag in _SKILL_MD, flag


def test_skill_links_to_sliced_mode_md_by_resolvable_path():
    links = re.findall(r"\]\(([^)#]*sliced-mode\.md)[^)]*\)", _SKILL_MD)
    assert links
    for link in links:
        assert (_SKILL_DIR / link).is_file(), link


def test_skill_threshold_tier_matches_the_activation_threshold():
    activation = _load_script("activation")
    tier = re.search(r"^\| >(\d+) \|", _SKILL_MD, re.MULTILINE)
    assert tier, "SKILL.md has no `| >N |` scope-validation tier row"
    documented = int(tier.group(1))
    assert documented == activation.LARGE_REPO_THRESHOLD
    assert activation.should_slice(activation.FULL_REPO, documented) == (False, None)
    assert activation.should_slice(activation.FULL_REPO, documented + 1)[0] is True


# --- sliced-mode.md: overview + terminology + activation (Slice 1) ------------


def test_sliced_mode_section_artifact_path_matches_the_ledger_writer():
    ledger = _load_script("ledger")
    written = ledger.section_path("", "<id>").as_posix()
    documented = re.findall(r"`(raw/section-<id>\.json)`", _SLICED_MD)
    assert documented
    for path in documented:
        assert written.endswith(path), path


def test_sliced_mode_documents_activation_precedence():
    for token in ("--no-slice", "--slice", "auto-engage", "should_slice"):
        assert token in _SLICED_MD, token


def test_sliced_mode_functions_exist_in_the_scripts():
    defined = _script_function_names()
    assert defined
    for name in (
        "should_slice",
        "partition_files",
        "check_slice_ceiling",
        "init_ledger",
        "write_section",
        "pending_slices",
        "check_resume_cap",
    ):
        assert name in _SLICED_MD, name
        assert name in defined, name


# --- sliced-mode.md: reduced panel + disclosure (Slice 2) ---------------------


def test_sliced_mode_reduced_panel_names_two_agents():
    agents = set(re.findall(r"`([a-z-]+-review)`", _panel_section()))
    assert {"correctness-review", "structure-review"} <= agents
    for agent in agents:
        assert (_PLUGIN_DIR / "agents" / f"{agent}.md").is_file(), agent


def test_sliced_mode_declarative_uses_is_declarative_flag():
    partition = _load_script("partition")
    fields = set(re.findall(r"`(\w+): (?:true|false)`", _panel_section()))
    assert fields
    record = partition.partition_files(["src/a.py"], 10)[0]
    for field in fields:
        assert field in record, field


# --- output-format.md: section + ledger schemas (Slice 3) ---------------------


def test_output_format_documents_section_artifact_schema():
    assert "code-review-section/v1" in _OUTPUT_FMT
    section = _OUTPUT_FMT.split("Per-slice section artifact", 1)[1].split("## ", 1)[0]
    for key in ("id", "files", "is_declarative", "panel", "findings"):
        assert key in section, key


def test_output_format_documents_ledger_schema():
    assert "code-review-ledger/v1" in _OUTPUT_FMT
    led = _OUTPUT_FMT.split("Progress ledger", 1)[1].split("## ", 1)[0]
    for key in ("cap", "slices", "status", "pending", "done"):
        assert key in led, key


# --- output-format.md: consolidated theme-rollup schema (Slice 5) -------------


def test_output_format_documents_recurring_themes_schema():
    assert "Consolidated aggregate" in _OUTPUT_FMT
    sec = _OUTPUT_FMT.split("Consolidated aggregate", 1)[1].split("\n## ", 1)[0]
    assert "recurringThemes" in sec
    for key in ("agent", "slices", "occurrences"):
        assert key in sec, key
    assert "reducedPanelSlices" in sec
    # Reuses the topFindings dedup contract.
    assert "topFindings" in sec


# --- sliced-mode.md: consolidation + report-only + --json (Slice 5) -----------


def test_sliced_mode_consolidation_script_exists():
    scripts = re.findall(r"`(scripts/[\w-]+\.py)`", _consolidation_section())
    assert "scripts/consolidate.py" in scripts
    for script in scripts:
        assert (_SKILL_DIR / script).is_file(), script


# contract-pin: path: ACCEPTED-RISKS.md, the user-project file the model reads and applies at sliced-mode consolidation per skills/code-review/SKILL.md step 5a
def test_sliced_mode_consolidation_names_the_accepted_risks_file():
    assert "ACCEPTED-RISKS.md" in _consolidation_section()


# contract-pin: path: .dev-team-reports/code-review.md that /report-pdf reads and ./corrections/ that users pass to /apply-fixes, plus the --json flag users type on /code-review
def test_sliced_mode_report_only_names_the_report_and_corrections_paths():
    sec = _consolidation_section()
    assert ".dev-team-reports/code-review.md" in sec
    assert "./corrections/" in sec
    assert "--json" in sec


# --- sliced-mode.md: dispatch-failure hash matches SKILL.md's (#2058) ---------


def test_sliced_mode_dispatch_failure_hash_uses_branch_diff():
    # The dispatch-failure subject_hash must use review_gate_hash.py's
    # --branch-diff mode, matching SKILL.md; the default mode desyncs it and
    # breaks pre_pr_review.py's dispatch-failure lookup for sliced runs.
    flags = re.findall(r'review_gate_hash\.py"\s+(--[\w-]+)', _SLICED_MD)
    assert "--branch-diff" in flags
    script = (_PLUGIN_DIR / "hooks" / "lib" / "review_gate_hash.py").read_text(
        encoding="utf-8"
    )
    for flag in flags:
        assert f'"{flag}"' in script, flag


def test_sliced_mode_and_skill_dispatch_failure_hash_invocations_match():
    # Both docs must compute the subject_hash identically, or a dispatch
    # failure recorded by one path won't be found by a lookup keyed off the
    # other's hash.
    sliced_invocation = 'review_gate_hash.py" --branch-diff)'
    assert sliced_invocation in _SLICED_MD
    assert sliced_invocation in _SKILL_MD
