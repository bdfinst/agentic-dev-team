"""#1376 / #1377 — `/setup` Step 11 must gitignore `.pr-review-passed` and
`.mcp.json` by default for downstream projects.

`.pr-review-passed` (the /code-review gate file, #1886) is deleted by
`hooks/pre_pr_review.py` on its happy path, but lingers as untracked clutter
whenever a `gh pr create` never follows a passed review (branch content
changed since review, or `PR_GATE_BYPASS_REASON`) — issue #1377. `.mcp.json`
commonly bakes in the absolute
filesystem path of the machine that wrote it (Repowise/CodeGraph MCP
registration) and breaks for every other clone if committed — issue #1376.

The gate-file test runs the skill's `.gitignore` block in a throwaway repository
and asks git. The others are structural sensors over shipped SKILL.md prose,
matching the pattern in test_setup_install_guards.py.
"""

from __future__ import annotations

import re
import subprocess
import sys
from functools import partial

import pytest
from skill_doc_helpers import PLUGIN_ROOT, collapsed, section_outside_code

sys.path.insert(0, str(PLUGIN_ROOT / "tests" / "lib"))
from hermetic import hermetic_git_env  # type: ignore[import-not-found]

SETUP = (PLUGIN_ROOT / "skills" / "setup" / "SKILL.md").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "path",
    [
        ".claude/memory/.pr-review-passed",
        ".claude/memory/review-round-state.json",
        ".pr-review-passed",  # where older plugin versions wrote the gate file
    ],
)
def test_the_runtime_artifacts_block_makes_git_ignore_the_review_state(tmp_path, path):
    block = next(
        body
        for body in re.findall(r"```bash\n(.*?)```", SETUP, re.DOTALL)
        if 'MARKER="# dev-team workflow runtime artifacts' in body
    )
    env = hermetic_git_env(tmp_path)
    run = partial(subprocess.run, cwd=tmp_path, env=env, capture_output=True, text=True)
    run(["git", "init", "-q"], check=True)

    run(["bash", "-c", block], check=True)

    assert run(["git", "check-ignore", "-q", path]).returncode == 0


def test_dev_team_reports_line_is_anchored_not_a_blanket_ignore():
    # #1412 (fixed post-build-review, arch-review): a blanket `.dev-team-reports/`
    # line here would silently defeat /test-improve's git-tracked <slug>/data/
    # report-data directory for every project /setup provisions — the same
    # gap fixed in /project-init's JS-scaffold template
    # (test_dev_team_reports_consolidation.py::
    # test_js_scaffold_gitignore_template_tracks_test_improve_report_data).
    body = collapsed(SETUP)
    block = re.search(r'MARKER="# dev-team workflow runtime artifacts.*?```', body)
    assert block
    content = block.group(0)
    assert "/.dev-team-reports/*" in content
    assert "!/.dev-team-reports/test-improve/" in content
    assert ".dev-team-reports/\nmemory/" not in SETUP, (
        "the blanket, pre-#1412 .dev-team-reports/ line must not survive "
        "verbatim in the emitted block"
    )


# contract-pin: command: the v2 MARKER string and `grep -vxF` self-heal that /setup's own `grep -qF "$MARKER" .gitignore` idempotency check keys on in the user's project
def test_dev_team_reports_marker_is_bumped_so_already_provisioned_repos_self_heal():
    # Bumping MARKER forces the idempotency check to miss on a repo
    # provisioned under the old (v1) marker, so the self-heal branch below
    # actually runs instead of short-circuiting to "already-covered".
    assert (
        'MARKER="# dev-team workflow runtime artifacts (.claude/-scoped + .dev-team-reports/, #1406) v2"'
        in SETUP
    )
    assert "grep -vxF '.dev-team-reports/'" in SETUP


def test_mcp_json_gets_its_own_idempotent_gitignore_block():
    body = collapsed(SETUP)
    # Same bounding as above — .mcp.json also recurs later in the prose
    # (the already-tracked-file guidance, the Step 12 report).
    block = re.search(r'MCP_MARKER="# dev-team hygiene[^"]*".*?```', body)
    assert block
    content = block.group(0)
    assert ".mcp.json" in content
    assert 'grep -qF "$MCP_MARKER" .gitignore' in content


# /setup must append the .mcp.json block only in downstream projects (the `in-repo` skip), never to this repo's own .gitignore
# contract-pin: fix:e7a018f1
def test_mcp_json_block_is_downstream_only_like_the_runtime_artifacts_block():
    body = collapsed(SETUP)
    mcp_section = body[
        body.index("machine-specific-path hygiene (issues #1376, #1416)") :
    ]
    assert "downstream-projects-only" in mcp_section[:400]


# consent gate: /setup never runs `git rm --cached` on a tracked .mcp.json itself, it leaves that to the operator
# contract-pin: fix:e7a018f1
def test_mcp_json_already_tracked_case_defers_to_operator_not_auto_untrack():
    body = collapsed(SETUP)
    assert "git rm --cached" in body
    assert "rather than doing it automatically" in body


# contract-pin: path: .pr-review-passed and .mcp.json, the .gitignore entries /setup writes into the user's project and lists in its Step 12 report
def test_step_12_report_mentions_both_new_gitignore_entries():
    # Scoped to the Step 12 section itself — the unscoped version of this
    # check is satisfied trivially by unrelated Step 11 prose, since both
    # substrings already co-occur there regardless of what Step 12 says.
    # section_outside_code (not section()) because the Step 12 body embeds
    # a fenced sample report that itself contains ### -level headers
    # (e.g. "### Prerequisites") which would otherwise trip the boundary
    # check and truncate the section before reaching the real content.
    step_12 = section_outside_code(
        SETUP, r"^### 12\. Report", boundary_pattern=r"^### "
    )
    assert ".pr-review-passed" in step_12
    assert ".mcp.json" in step_12
