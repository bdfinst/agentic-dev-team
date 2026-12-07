"""#222 — the /plan skill must render the parallelization structure:
per-slice Depends-on, a ## Parallelization section (Mermaid DAG + wave
table), and a wave-grouped Build Progress. The plan-file template lives in
references/plan-template.md; these tests run the shipped `plan_waves.py` over
that template and compare its output with what the template renders.

Ported from tests/commands/plan_parallelization_doc_tests.bats (issue #675:
bats -> pytest).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys

import pytest

from _repo_root import REPO_ROOT
from tests.commands._doc_refs import missing_refs

SKILL = REPO_ROOT / "plugins" / "dev-team" / "skills" / "plan" / "SKILL.md"
TEMPLATE = (
    REPO_ROOT
    / "plugins"
    / "dev-team"
    / "skills"
    / "plan"
    / "references"
    / "plan-template.md"
)
PLAN_WAVES = REPO_ROOT / "plugins" / "dev-team" / "scripts" / "plan_waves.py"


@pytest.fixture(scope="module")
def template_text() -> str:
    return TEMPLATE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def waves() -> dict:
    """`plan_waves.py` output for the template's own slices."""
    result = subprocess.run(
        [sys.executable, str(PLAN_WAVES), str(TEMPLATE)],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


def _wave_members(waves: dict) -> dict[int, set[str]]:
    return {n: set(w) for n, w in enumerate(waves["waves"], start=1)}


def test_plan_skill_exists() -> None:
    assert SKILL.is_file()


def test_slice_template_declares_slice_level_depends_on_field(waves: dict) -> None:
    assert {sid: s["depends_on"] for sid, s in waves["slices"].items()} == {
        "1": [],
        "2": ["1"],
    }


def test_slice_template_declares_slice_level_files_surface(waves: dict) -> None:
    assert {sid: s["files"] for sid, s in waves["slices"].items()} == {
        "1": ["path/to/file.ts", "path/to/file.test.ts"],
        "2": ["path/to/other.ts"],
    }


def test_plan_skill_names_the_shipped_wave_computer() -> None:
    assert not missing_refs(SKILL, {"plan_waves.py"}, "scripts")


def test_parallelization_section_contains_mermaid_dag_and_wave_table(
    template_text: str, waves: dict
) -> None:
    match = re.search(
        r"^## Parallelization\n(.*?)^## ", template_text, re.MULTILINE | re.DOTALL
    )
    assert match is not None, "plan-template.md lost its ## Parallelization section"
    section = match.group(1)
    edges = set(re.findall(r"S(\d+)\[[^\]]*\]\s*-->\s*S(\d+)", section))
    assert edges == {
        (dep, sid) for sid, s in waves["slices"].items() for dep in s["depends_on"]
    }
    table = {
        int(wave): set(re.findall(r"\d+", members))
        for wave, members in re.findall(
            r"^\| (\d+) \| ([\d, ]+) \|", section, re.MULTILINE
        )
    }
    assert table == _wave_members(waves)


def test_build_progress_groups_slices_by_wave(template_text: str, waves: dict) -> None:
    progress = template_text.split("### Slices (grouped by wave)")[1]
    grouped = {
        int(n): set(re.findall(r"^- \[ \] Slice (\d+):", block, re.MULTILINE))
        for n, block in re.findall(
            r"^#### Wave (\d+)\n(.*?)(?=^#### Wave |\Z)",
            progress,
            re.MULTILINE | re.DOTALL,
        )
    }
    assert grouped == _wave_members(waves)
