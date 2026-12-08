"""Report-producing skills write under the consolidated `.dev-team-reports/`
directory, never the legacy bare `reports/` path. The report paths are parsed
out of each skill document and compared as values.

`issues-from-assessment/SKILL.md` also carries one unrelated, pre-existing
dangling reference to a `reports/legacy-test-modernization-prompt.md` file that
does not exist in the repo; the cross-skill check below compares only the
`cd-test-architecture` report path so that reference does not fail it.
"""

from __future__ import annotations

import re

import pytest
from skill_doc_helpers import PLUGIN_ROOT

_REPORTS_DIR = ".dev-team-reports"
_REPORT_PATH_RE = re.compile(r"[\w.-]*reports/[\w<>.-]+")

REPORT_PDF_INTEGRATION = (
    PLUGIN_ROOT / "knowledge" / "report-pdf-integration.md"
).read_text(encoding="utf-8")

#: skill directory -> the report path it documents writing.
_REPORT_PATH_BY_SKILL = {
    "cd-test-architecture": f"{_REPORTS_DIR}/cd-test-architecture-<app>.md",
    "test-health": f"{_REPORTS_DIR}/test-health-<date>.md",
    "harness-audit": f"{_REPORTS_DIR}/harness-audit-<date>.md",
    "orchestration-benchmark": f"{_REPORTS_DIR}/orchestration-benchmark-<date>.md",
    "frontend-architecture": f"{_REPORTS_DIR}/frontend-architecture-<date>.md",
    "competitive-analysis": (
        f"{_REPORTS_DIR}/competitive-analysis-<target-slug>-<date>.md"
    ),
    "harness-e2e-check": f"{_REPORTS_DIR}/harness-e2e-check-<date>.md",
    "test-design": f"{_REPORTS_DIR}/test-design-<date>.md",
    "test-design-advisor": f"{_REPORTS_DIR}/test-design-<target>.md",
    "report-pdf": f"{_REPORTS_DIR}/test-health-2026-07-16.md",
}


#: A `reports/` not preceded by `.dev-team-` (or any other word, dot or dash),
#: whatever follows it: catches `reports/`, `reports/{{slug}}/x.md`, `reports/$DATE.md`.
_BARE_REPORTS_RE = re.compile(r"(?<![\w.-])reports/")


def _skill_text(skill: str) -> str:
    return (PLUGIN_ROOT / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")


def _report_paths(skill: str) -> list[str]:
    return _REPORT_PATH_RE.findall(_skill_text(skill))


@pytest.mark.parametrize("skill", sorted(_REPORT_PATH_BY_SKILL))
def test_skill_names_its_report_path_under_the_reports_directory_only(
    skill: str,
) -> None:
    paths = _report_paths(skill)
    assert paths, f"{skill}: no report path found"
    assert _REPORT_PATH_BY_SKILL[skill] in paths
    assert [p for p in paths if not p.startswith(f"{_REPORTS_DIR}/")] == []
    assert _BARE_REPORTS_RE.findall(_skill_text(skill)) == []


def test_issues_from_assessment_names_the_report_path_cd_test_architecture_writes() -> (
    None
):
    written = _report_paths("cd-test-architecture")
    consumed = _report_paths("issues-from-assessment")
    assert _REPORT_PATH_BY_SKILL["cd-test-architecture"] in written
    assert _REPORT_PATH_BY_SKILL["cd-test-architecture"] in consumed


def test_report_pdf_integration_table_relocated() -> None:
    for path_frag in (
        ".dev-team-reports/test-health-<date>.md",
        ".dev-team-reports/cd-test-architecture-<app>.md",
        ".dev-team-reports/harness-audit-<date>.md",
    ):
        assert path_frag in REPORT_PDF_INTEGRATION
    assert "(including the `reports/`" not in REPORT_PDF_INTEGRATION
