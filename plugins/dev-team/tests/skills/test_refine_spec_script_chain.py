"""The /refine-spec scripts chained as the skill runs them, argument to report.

Each script runs as a subprocess in a temporary git repository, with a fake `gh`
first on PATH. The steps follow `SKILL.md`: classify, load, post-load check,
snapshot, compose a prompt, record a panelist's output, snapshot and compare,
validate, and render. The model's own steps (reading a PDF, dispatching the
panelist) are replaced by files the test writes where the skill writes them.
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

SCRIPTS = REPO_ROOT / "plugins" / "dev-team" / "skills" / "refine-spec" / "scripts"
TESTS_LIB = REPO_ROOT / "plugins" / "dev-team" / "tests" / "lib"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(TESTS_LIB))

import compose_prompt
import fetch_issue
import panel_roster
import render_report
import workdir
from hermetic import hermetic_git_env  # type: ignore[import-not-found]

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="the fake gh is a POSIX executable script"
)

PANELIST = "plan-review-acceptance"
RUBRIC = "knowledge/spec-review-rubric.md"
REPORT_DIR = ".dev-team-reports"
SPEC_TEXT = "Orders ship within 2 days of payment"
QUOTE = "within 2 days"
ISSUE_URL = "https://github.com/acme/shop/issues/42"
REPORT_DATE = "2026-12-04"
EXIT_REFUSED = 2

FAKE_GH = """#!{python}
import json
import sys

sys.stdout.write(json.dumps({{"body": {body!r}}}))
"""

# One recorded panelist reply: an ambiguity quoting the spec.
FINDING = {
    "category": "ambiguity",
    "issue": "The deadline does not say whether days are calendar or working days.",
    "citations": [{"source": "S1", "quote": QUOTE}],
    "consequence": "Two teams build different cut-off times and a test fails.",
    "alternative": {
        "text": "Working days, which excludes weekends.",
        "ruled_out_by": None,
    },
    "classification": {
        "class": "requires-stakeholder-input",
        "question": "Are days calendar days or working days?",
        "recommended_answer": "Calendar days.",
    },
    "suggested_rewrite": {
        "source": "S1",
        "target": QUOTE,
        "action": "replace",
        "text": "within 2 calendar days",
    },
}
PANELIST_REPLY = (
    "```json\n" + json.dumps({"reviewer": PANELIST, "findings": [FINDING]}) + "\n```\n"
)


class Run:
    """One review in a temporary git repository, driven script by script."""

    def __init__(self, project: Path, bin_dir: Path, work_dir: Path):
        self.project = project
        self.work_dir = work_dir
        self.env = {
            **hermetic_git_env(),
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        }

    def script(self, name: str, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPTS / name), *args],
            cwd=self.project,
            env=self.env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )

    def classify(self, argument: str) -> subprocess.CompletedProcess:
        args_file = self.work_dir / workdir.ARGS_FILE
        args_file.write_text(argument, encoding="utf-8")
        return self.script(
            "classify_spec_input.py",
            "--args-file",
            str(args_file),
            "--work-dir",
            str(self.work_dir),
        )

    def sources(self) -> list[dict]:
        return workdir.load_sources(self.work_dir)["sources"]

    def fetch_issue(self, source: dict) -> subprocess.CompletedProcess:
        return self.script(
            "fetch_issue.py",
            "--issue",
            source["label"],
            "--out",
            str(self.work_dir / source["text_path"]),
        )

    def without_gh(self, empty_dir: Path) -> None:
        """Point PATH at an empty directory so no `gh` can be found."""
        self.env["PATH"] = str(empty_dir)

    def check_loaded(self) -> subprocess.CompletedProcess:
        return self.script(
            "classify_spec_input.py", "--check-loaded", str(self.work_dir)
        )

    def snapshot(self, name: str) -> subprocess.CompletedProcess:
        return self.script(
            "worktree_diff.py", "snapshot", "--out", str(self.work_dir / name)
        )

    def compose(self) -> subprocess.CompletedProcess:
        return self.script(
            "compose_prompt.py",
            "--panelist",
            PANELIST,
            "--work-dir",
            str(self.work_dir),
            "--rubric",
            RUBRIC,
        )

    def record_reply(self, reply: str) -> None:
        panel = self.work_dir / workdir.PANEL_DIR
        panel.mkdir(exist_ok=True)
        (panel / f"{PANELIST}.out").write_text(reply, encoding="utf-8")

    def compare_snapshots(self) -> subprocess.CompletedProcess:
        return self.script(
            "worktree_diff.py",
            "compare",
            "--before",
            str(self.work_dir / workdir.WORKTREE_BEFORE_FILE),
            "--after",
            str(self.work_dir / workdir.WORKTREE_AFTER_FILE),
            "--work-dir",
            str(self.work_dir),
        )

    def validate(self) -> subprocess.CompletedProcess:
        return self.script("validate_findings.py", "--work-dir", str(self.work_dir))

    def render(self) -> subprocess.CompletedProcess:
        return self.script(
            "render_report.py",
            "--work-dir",
            str(self.work_dir),
            "--report-dir",
            str(self.project / REPORT_DIR),
            "--date",
            REPORT_DATE,
        )

    def report(self) -> str:
        (path,) = (self.project / REPORT_DIR).glob("refine-spec-*.md")
        return path.read_text(encoding="utf-8")


@pytest.fixture
def run(tmp_path) -> Run:
    project = tmp_path / "project"
    project.mkdir()
    subprocess.run(
        ["git", "init", "-q"],
        cwd=project,
        env=hermetic_git_env(home=tmp_path),
        check=True,
    )
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(
        FAKE_GH.format(python=sys.executable, body=SPEC_TEXT), encoding="utf-8"
    )
    gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    return Run(project, bin_dir, work_dir)


def _write_project_file(run: Run, relative: str, text: str) -> None:
    path = run.project / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _setup_inline(run: Run) -> str:
    return SPEC_TEXT


def _setup_file(run: Run) -> str:
    _write_project_file(run, "specs/export.md", SPEC_TEXT)
    return "specs/export.md"


def _setup_issue(run: Run) -> str:
    return ISSUE_URL


def _setup_pdf(run: Run) -> str:
    _write_project_file(run, "specs/export.pdf", "%PDF-1.4 binary")
    return "specs/export.pdf"


def _load_sources(run: Run) -> None:
    """Load what `classify_spec_input.py` leaves for the model: PDFs and issues."""
    for source in run.sources():
        if source["load"] == "pdf":
            workdir.write_source_text(run.work_dir, source, SPEC_TEXT)
        elif source["load"] == "issue":
            fetched = run.fetch_issue(source)
            assert fetched.returncode == 0, fetched.stderr


CASES = [
    pytest.param(_setup_inline, "S1 inline", id="inline"),
    pytest.param(_setup_file, "S1 specs/export.md", id="file"),
    pytest.param(_setup_issue, "S1 acme/shop#42", id="issue"),
    pytest.param(_setup_pdf, "S1 specs/export.pdf", id="pdf"),
]


def _run_to_report(run: Run, argument: str) -> str:
    assert run.classify(argument).returncode == 0
    _load_sources(run)
    assert run.check_loaded().returncode == 0
    assert run.snapshot(workdir.WORKTREE_BEFORE_FILE).returncode == 0
    assert run.compose().returncode == 0
    run.record_reply(PANELIST_REPLY)
    assert run.snapshot(workdir.WORKTREE_AFTER_FILE).returncode == 0
    assert run.compare_snapshots().returncode == 0
    assert run.validate().returncode == 0
    rendered = run.render()
    assert rendered.returncode == 0, rendered.stderr
    return run.report()


def _section(report: str, heading: str) -> str:
    match = re.search(
        rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", report, re.MULTILINE | re.DOTALL
    )
    assert match, f"report has no section {heading}"
    return match.group(1)


@pytest.mark.parametrize(("setup", "sources"), CASES)
def test_chain_reaches_a_report_that_lists_the_ambiguity(run, setup, sources) -> None:
    report = _run_to_report(run, setup(run))

    findings = _section(report, "Findings")
    assert f"### {render_report.CATEGORY_HEADINGS['ambiguity']}" in findings
    assert FINDING["issue"] in findings
    assert f'"{QUOTE}"' in findings
    assert f"**Sources:** {sources}" in report


@pytest.mark.parametrize(("setup", "sources"), CASES)
def test_panel_coverage_shows_the_acceptance_critic_ran_and_the_rest_not_run(
    run, setup, sources
) -> None:
    coverage = _section(_run_to_report(run, setup(run)), "Panel coverage")

    lines = {
        line.split(":")[0].lstrip("- "): line
        for line in coverage.splitlines()
        if ":" in line
    }
    assert lines[PANELIST].endswith("ran")
    for member in panel_roster.ROSTER:
        if member.name != PANELIST:
            assert lines[member.name].endswith(panel_roster.NOT_RUN), member.name


def test_a_refused_argument_writes_no_sources(run) -> None:
    refused = run.classify("   ")

    assert refused.returncode == EXIT_REFUSED
    assert not (run.work_dir / workdir.SOURCES_FILE).exists()


def test_a_failed_issue_load_is_caught_by_the_post_load_check(run, tmp_path) -> None:
    empty_dir = tmp_path / "empty-bin"
    empty_dir.mkdir()
    run.without_gh(empty_dir)
    assert run.classify(ISSUE_URL).returncode == 0
    (source,) = run.sources()
    fetched = run.fetch_issue(source)

    checked = run.check_loaded()

    assert fetched.returncode == EXIT_REFUSED
    assert fetch_issue.CAUSES["no_gh"][0] in fetched.stderr
    assert checked.returncode == EXIT_REFUSED
    assert "acme/shop#42" in checked.stderr


def test_the_prompt_carries_the_marker_the_rubric_path_and_only_the_source(run) -> None:
    assert run.classify(f'"{SPEC_TEXT}"').returncode == 0
    run.record_reply(PANELIST_REPLY)

    prompt = run.compose().stdout

    assert prompt.splitlines()[0] == compose_prompt.MODE_MARKER
    assert f"Rubric: {RUBRIC}" in prompt
    assert SPEC_TEXT in prompt
    assert FINDING["issue"] not in prompt
