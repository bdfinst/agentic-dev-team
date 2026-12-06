"""Tests for scripts/claude_setup_review.py — claude setup review validator.

Ported from tests/scripts/claude_setup_review_tests.bats (issue #676).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

# Ships with the plugin: the `claude-setup-review` agent and the `/agent-audit`
# skill both name it via `${CLAUDE_PLUGIN_ROOT}/scripts/`, so it has to be
# inside the plugin for a user's install to resolve it at all.
SCRIPT = REPO_ROOT / "plugins" / "dev-team" / "scripts" / "claude_setup_review.py"


@pytest.fixture
def plugin_root(tmp_path: Path) -> Path:
    (tmp_path / "agents").mkdir()
    return tmp_path


def run_review(plugin_root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--plugin-root", str(plugin_root), *args],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "LANG": "C.UTF-8"},
    )


def make_valid_claude_md(plugin_root: Path) -> None:
    (plugin_root / "CLAUDE.md").write_text(
        "# Test Plugin\n\n## Overview\nA test plugin.\n"
    )


def make_valid_agent(
    plugin_root: Path, name: str = "my-agent", file: str | None = None
) -> None:
    filename = file or f"{name}.md"
    (plugin_root / "agents" / filename).write_text(
        f"---\nname: {name}\ndescription: does stuff\neffort: low\n---\n\n# {name}\n\nBody here.\n"
    )


# ---------------------------------------------------------------------------
# Step 1.1: Frontmatter field presence and effort validation
# ---------------------------------------------------------------------------


def test_1_1_missing_description_field_is_exit_1(plugin_root: Path) -> None:
    make_valid_claude_md(plugin_root)
    (plugin_root / "agents" / "my-agent.md").write_text(
        "---\nname: my-agent\neffort: low\n---\n\nBody.\n"
    )
    result = run_review(plugin_root, "--skip-llm")
    assert result.returncode == 1
    data = json.loads(result.stdout)
    assert data["status"] == "fail", data
    msgs = [i["message"] for i in data["issues"]]
    assert any("description" in m for m in msgs), msgs
    assert any("my-agent.md" in i.get("file", "") for i in data["issues"]), data[
        "issues"
    ]


def test_1_1_missing_name_field_is_exit_1(plugin_root: Path) -> None:
    make_valid_claude_md(plugin_root)
    (plugin_root / "agents" / "my-agent.md").write_text(
        "---\ndescription: does stuff\neffort: low\n---\n\nBody.\n"
    )
    result = run_review(plugin_root, "--skip-llm")
    assert result.returncode == 1
    data = json.loads(result.stdout)
    assert data["status"] == "fail", data
    msgs = [i["message"] for i in data["issues"]]
    assert any("name" in m for m in msgs), msgs


def test_1_1_missing_effort_field_is_accepted(plugin_root: Path) -> None:
    make_valid_claude_md(plugin_root)
    (plugin_root / "agents" / "my-agent.md").write_text(
        "---\nname: my-agent\ndescription: does stuff\n---\n\nBody.\n"
    )
    result = run_review(plugin_root, "--skip-llm")
    data = json.loads(result.stdout)
    assert not any("effort" in i["message"] for i in data["issues"]), data


@pytest.mark.parametrize("effort", ["xhigh", "max"])
def test_1_1_native_effort_levels_are_accepted(plugin_root: Path, effort: str) -> None:
    make_valid_claude_md(plugin_root)
    (plugin_root / "agents" / "my-agent.md").write_text(
        f"---\nname: my-agent\ndescription: does stuff\neffort: {effort}\n---\n\nBody.\n"
    )
    result = run_review(plugin_root, "--skip-llm")
    data = json.loads(result.stdout)
    assert not any("effort" in i["message"] for i in data["issues"]), data


def test_1_1_dot_claude_agents_are_scanned(plugin_root: Path) -> None:
    make_valid_claude_md(plugin_root)
    user_dir = plugin_root / ".claude" / "agents"
    user_dir.mkdir(parents=True)
    (user_dir / "mine.md").write_text("---\nname: mine\n---\n\nBody.\n")
    result = run_review(plugin_root, "--skip-llm")
    assert result.returncode == 1
    data = json.loads(result.stdout)
    assert any("description" in i["message"] for i in data["issues"]), data


def test_1_1_invalid_effort_value_ultra_is_exit_1(plugin_root: Path) -> None:
    make_valid_claude_md(plugin_root)
    (plugin_root / "agents" / "my-agent.md").write_text(
        "---\nname: my-agent\ndescription: does stuff\neffort: ultra\n---\n\nBody.\n"
    )
    result = run_review(plugin_root, "--skip-llm")
    assert result.returncode == 1
    data = json.loads(result.stdout)
    assert data["status"] == "fail", data
    msgs = [i["message"] for i in data["issues"]]
    assert any("ultra" in m or "effort" in m for m in msgs), msgs


def test_1_1_top_level_model_field_is_accepted_no_warning(
    plugin_root: Path,
) -> None:
    """A plugin agent's `model:` is honored per the verified contract
    (agent-contract.json) — only hooks/mcpServers/permissionMode are ignored
    for plugin-supplied agents, so `model:` alone must not warn."""
    make_valid_claude_md(plugin_root)
    (plugin_root / "agents" / "my-agent.md").write_text(
        "---\nname: my-agent\ndescription: does stuff\neffort: low\n"
        "model: claude-opus-4-5\n---\n\nBody.\n"
    )
    result = run_review(plugin_root, "--skip-llm")
    data = json.loads(result.stdout)
    non_llm_issues = [
        i for i in data["issues"] if "llm-skipped" not in i.get("rule_id", "")
    ]
    assert non_llm_issues == [], non_llm_issues


def test_1_1_top_level_permission_mode_field_is_exit_2_with_warning_severity(
    plugin_root: Path,
) -> None:
    make_valid_claude_md(plugin_root)
    (plugin_root / "agents" / "my-agent.md").write_text(
        "---\nname: my-agent\ndescription: does stuff\neffort: low\n"
        "permissionMode: acceptEdits\n---\n\nBody.\n"
    )
    result = run_review(plugin_root, "--skip-llm")
    assert result.returncode == 2
    data = json.loads(result.stdout)
    assert data["status"] == "warn", data
    severities = [
        i["severity"]
        for i in data["issues"]
        if "llm-skipped" not in i.get("rule_id", "")
    ]
    assert any(s == "warning" for s in severities), data["issues"]


def test_1_1_valid_agent_with_all_required_fields_is_exit_0_with_skip_llm(
    plugin_root: Path,
) -> None:
    make_valid_claude_md(plugin_root)
    make_valid_agent(plugin_root, "my-agent")
    result = run_review(plugin_root, "--skip-llm")
    # exit 2 because --skip-llm adds a warning, but no errors
    assert result.returncode == 2
    data = json.loads(result.stdout)
    assert data["status"] != "fail", data
    errs = [i for i in data["issues"] if i["severity"] == "error"]
    assert len(errs) == 0, errs


# ---------------------------------------------------------------------------
# Step 1.2: Path resolution, naming convention, and root discovery
# ---------------------------------------------------------------------------


def test_1_2_claude_md_reference_to_nonexistent_skill_path_is_exit_1_with_file_and_line(
    plugin_root: Path,
) -> None:
    (plugin_root / "CLAUDE.md").write_text(
        "# Test Plugin\n\nSee skills/nonexistent/SKILL.md for details.\n"
    )
    make_valid_agent(plugin_root, "my-agent")
    result = run_review(plugin_root, "--skip-llm")
    assert result.returncode == 1
    data = json.loads(result.stdout)
    assert data["status"] == "fail", data
    line_issues = [i for i in data["issues"] if i.get("line", 0) > 0]
    assert len(line_issues) > 0, data["issues"]


def test_1_2_non_kebab_case_filename_myagent_md_is_exit_1(plugin_root: Path) -> None:
    make_valid_claude_md(plugin_root)
    (plugin_root / "agents" / "MyAgent.md").write_text(
        "---\nname: my-agent\ndescription: does stuff\neffort: low\n---\n\nBody.\n"
    )
    result = run_review(plugin_root, "--skip-llm")
    assert result.returncode == 1
    data = json.loads(result.stdout)
    assert data["status"] == "fail", data


def test_1_2_filename_stem_and_name_field_mismatch_is_exit_1(plugin_root: Path) -> None:
    make_valid_claude_md(plugin_root)
    (plugin_root / "agents" / "my-agent.md").write_text(
        "---\nname: other-agent\ndescription: does stuff\neffort: low\n---\n\nBody.\n"
    )
    result = run_review(plugin_root, "--skip-llm")
    assert result.returncode == 1
    data = json.loads(result.stdout)
    assert data["status"] == "fail", data
    msgs = [i["message"] for i in data["issues"]]
    assert any(
        "mismatch" in m or "other-agent" in m or "my-agent" in m for m in msgs
    ), msgs


def test_1_2_no_claude_md_in_target_path_is_exit_1_with_descriptive_message(
    plugin_root: Path,
) -> None:
    make_valid_agent(plugin_root, "my-agent")
    # No CLAUDE.md created
    result = run_review(plugin_root, "--skip-llm")
    assert result.returncode == 1
    data = json.loads(result.stdout)
    assert data["status"] == "fail", data
    msgs = [i["message"] for i in data["issues"]]
    assert any("CLAUDE.md" in m for m in msgs), msgs


def test_1_2_plugin_root_flag_sets_root_and_resolved_root_does_not_cause_failure(
    plugin_root: Path,
) -> None:
    make_valid_claude_md(plugin_root)
    make_valid_agent(plugin_root, "my-agent")
    result = run_review(plugin_root, "--skip-llm")
    assert result.returncode != 1, result.stdout


def test_1_2_plugin_root_stderr_prints_resolved_root_path(plugin_root: Path) -> None:
    make_valid_claude_md(plugin_root)
    make_valid_agent(plugin_root, "my-agent")
    result = run_review(plugin_root, "--skip-llm")
    assert str(plugin_root) in result.stderr, result.stderr


# ---------------------------------------------------------------------------
# Step 1.3: Duplicate name detection, JSON output, and LLM integration
# ---------------------------------------------------------------------------


def test_1_3_two_agents_with_same_name_is_exit_1_listing_both_paths(
    plugin_root: Path,
) -> None:
    make_valid_claude_md(plugin_root)
    (plugin_root / "agents" / "agent-one.md").write_text(
        "---\nname: my-agent\ndescription: first agent\neffort: low\n---\n"
    )
    (plugin_root / "agents" / "agent-two.md").write_text(
        "---\nname: my-agent\ndescription: second agent\neffort: low\n---\n"
    )
    result = run_review(plugin_root, "--skip-llm")
    assert result.returncode == 1
    data = json.loads(result.stdout)
    assert data["status"] == "fail", data
    msgs = (
        " ".join(i["message"] for i in data["issues"])
        + " "
        + " ".join(i.get("file", "") for i in data["issues"])
    )
    assert "agent-one.md" in msgs or "agent-two.md" in msgs, data["issues"]


def test_1_3_clean_plugin_config_is_exit_2_when_no_llm_no_agents_dir(
    plugin_root: Path,
) -> None:
    make_valid_claude_md(plugin_root)
    # No agents — no structural errors; LLM skipped
    result = run_review(plugin_root, "--skip-llm")
    # With --skip-llm and no errors: exit 2 (warn from llm-skipped)
    assert result.returncode == 2
    data = json.loads(result.stdout)
    errs = [i for i in data["issues"] if i["severity"] == "error"]
    assert len(errs) == 0, errs


def test_1_3_skip_llm_flag_adds_warning_finding_with_rule_id_llm_skipped(
    plugin_root: Path,
) -> None:
    make_valid_claude_md(plugin_root)
    make_valid_agent(plugin_root, "my-agent")
    result = run_review(plugin_root, "--skip-llm")
    data = json.loads(result.stdout)
    llm_skip = [i for i in data["issues"] if i.get("rule_id") == "llm-skipped"]
    assert len(llm_skip) == 1, data["issues"]
    assert llm_skip[0]["severity"] == "warning", llm_skip[0]


def test_1_3_structurally_valid_output_is_valid_json_with_required_fields(
    plugin_root: Path,
) -> None:
    make_valid_claude_md(plugin_root)
    make_valid_agent(plugin_root, "my-agent")
    result = run_review(plugin_root, "--skip-llm")
    data = json.loads(result.stdout)
    assert "status" in data
    assert "issues" in data
    assert "summary" in data
    assert isinstance(data["issues"], list)
    for issue in data["issues"]:
        for field in (
            "severity",
            "confidence",
            "file",
            "line",
            "message",
            "suggestedFix",
        ):
            assert field in issue, issue


def test_1_3_llm_unavailable_causes_exit_2_not_exit_1(
    plugin_root: Path, tmp_path: Path
) -> None:
    make_valid_claude_md(plugin_root)
    make_valid_agent(plugin_root, "my-agent")
    # Create a fake claude that always exits non-zero to simulate unavailability
    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    fake_claude = fake_bin / "claude"
    fake_claude.write_text("#!/bin/sh\nexit 127\n")
    fake_claude.chmod(0o755)

    env = {**os.environ, "PATH": f"{fake_bin}:{os.environ.get('PATH', '')}"}
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--plugin-root", str(plugin_root)],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    # Must NOT be exit 1 (that would mean structural errors caused by LLM
    # failure). Should be exit 2 (LLM unavailable = warning, not error).
    assert result.returncode == 2


# ---------------------------------------------------------------------------
# Markdown-link path references (regression)
#
# PATH_REF_RE excluded whitespace, backticks, `)` and quotes from a path, but
# not `]` or `(`. So a perfectly ordinary markdown link —
# `[knowledge/x.md](knowledge/x.md)` — matched straight across the `](` and
# yielded the single bogus path `knowledge/x.md](knowledge/x.md`, reported as
# unresolvable. This repo's own plugin CLAUDE.md tripped it three times, so the
# validator returned `fail` on a tree with nothing wrong with it. A check that
# cries wolf on correct input gets ignored, which is how it stayed broken.
# ---------------------------------------------------------------------------


def test_markdown_link_to_an_existing_file_is_not_reported(plugin_root: Path) -> None:
    (plugin_root / "knowledge").mkdir()
    (plugin_root / "knowledge" / "registry.md").write_text("# Registry\n")
    (plugin_root / "CLAUDE.md").write_text(
        "# Test\n\nSee [knowledge/registry.md](knowledge/registry.md) for details.\n"
    )
    result = run_review(plugin_root, "--skip-llm")
    assert "Unresolvable path reference" not in result.stdout, result.stdout


def test_markdown_link_to_a_missing_file_is_reported_once_and_unmangled(
    plugin_root: Path,
) -> None:
    """The label and the target are the same path; one missing file is one
    finding, and the path in it must be the real path."""
    (plugin_root / "CLAUDE.md").write_text(
        "# Test\n\nSee [knowledge/absent.md](knowledge/absent.md) for details.\n"
    )
    result = run_review(plugin_root, "--skip-llm")
    payload = json.loads(
        next(line for line in result.stdout.splitlines() if line.startswith("{"))
    )
    unresolvable = [
        issue
        for issue in payload["issues"]
        if "Unresolvable path reference" in issue["message"]
    ]
    assert len(unresolvable) == 1, unresolvable
    assert "knowledge/absent.md'" in unresolvable[0]["message"]
    assert "](" not in unresolvable[0]["message"]


def test_distinct_missing_paths_on_one_line_are_reported_separately(
    plugin_root: Path,
) -> None:
    """Dedupe must be per path, not per line — collapsing the line would hide
    the second broken reference."""
    (plugin_root / "CLAUDE.md").write_text(
        "# Test\n\n[one](knowledge/gone-a.md) and [two](knowledge/gone-b.md)\n"
    )
    result = run_review(plugin_root, "--skip-llm")
    payload = json.loads(
        next(line for line in result.stdout.splitlines() if line.startswith("{"))
    )
    paths = {
        issue["message"].split("'")[1]
        for issue in payload["issues"]
        if "Unresolvable path reference" in issue["message"]
    }
    assert paths == {"knowledge/gone-a.md", "knowledge/gone-b.md"}


def test_the_real_plugin_tree_has_no_unresolvable_references(plugin_root: Path) -> None:
    """The shipped plugin is the case that exposed this. It must come back
    clean, or the validator is still crying wolf."""
    result = run_review(REPO_ROOT / "plugins" / "dev-team", "--skip-llm")
    assert "Unresolvable path reference" not in result.stdout, result.stdout


def test_1_1_duplicate_name_across_plugin_and_dot_claude_agents_is_flagged(
    plugin_root: Path,
) -> None:
    make_valid_claude_md(plugin_root)
    make_valid_agent(plugin_root, "twin")
    user_dir = plugin_root / ".claude" / "agents"
    user_dir.mkdir(parents=True)
    (user_dir / "twin.md").write_text(
        "---\nname: twin\ndescription: another\n---\n\nBody.\n"
    )
    data = json.loads(run_review(plugin_root, "--skip-llm").stdout)
    assert any("Duplicate agent name" in i["message"] for i in data["issues"]), data


def test_1_1_cross_directory_duplicate_is_warning_not_error(plugin_root: Path) -> None:
    make_valid_claude_md(plugin_root)
    make_valid_agent(plugin_root, "twin")
    user_dir = plugin_root / ".claude" / "agents"
    user_dir.mkdir(parents=True)
    (user_dir / "twin.md").write_text(
        "---\nname: twin\ndescription: another\n---\n\nBody.\n"
    )
    data = json.loads(run_review(plugin_root, "--skip-llm").stdout)
    dups = [i for i in data["issues"] if "Duplicate agent name" in i["message"]]
    assert dups and all(i["severity"] == "warning" for i in dups), data


def _nested_project(tmp_path: Path) -> tuple[Path, Path]:
    project = tmp_path / "proj"
    plugin = project / "plugins" / "p"
    (plugin / "agents").mkdir(parents=True)
    (project / ".claude" / "agents").mkdir(parents=True)
    (plugin / "CLAUDE.md").write_text("# P\n")
    (plugin / "agents" / "twin.md").write_text(
        "---\nname: twin\ndescription: a\n---\n\nBody.\n"
    )
    (project / ".claude" / "agents" / "twin.md").write_text(
        "---\nname: twin\ndescription: b\n---\n\nBody.\n"
    )
    return project, plugin


def test_project_root_arg_scans_project_dot_claude_agents(tmp_path: Path) -> None:
    project, plugin = _nested_project(tmp_path)
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--plugin-root",
            str(plugin),
            "--project-root",
            str(project),
            "--skip-llm",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    data = json.loads(result.stdout)
    dups = [i for i in data["issues"] if "Duplicate agent name" in i["message"]]
    assert dups and dups[0]["severity"] == "warning", data


def test_project_root_defaults_to_git_toplevel(tmp_path: Path) -> None:
    project, plugin = _nested_project(tmp_path)
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    data = json.loads(run_review(plugin, "--skip-llm").stdout)
    assert any("Duplicate agent name" in i["message"] for i in data["issues"]), data


def test_user_subagents_are_not_held_to_plugin_only_checks(plugin_root: Path) -> None:
    make_valid_claude_md(plugin_root)
    user_dir = plugin_root / ".claude" / "agents"
    user_dir.mkdir(parents=True)
    (user_dir / "My_Helper.md").write_text(
        "---\nname: helper\ndescription: does stuff\n"
        "mcpServers: {}\npermissionMode: plan\n---\n\nBody.\n"
    )
    data = json.loads(run_review(plugin_root, "--skip-llm").stdout)
    msgs = [i["message"] for i in data["issues"]]
    assert not [m for m in msgs if "My_Helper" in m or "helper" in m], msgs


def test_user_subagents_still_need_name_and_description(plugin_root: Path) -> None:
    make_valid_claude_md(plugin_root)
    user_dir = plugin_root / ".claude" / "agents"
    user_dir.mkdir(parents=True)
    (user_dir / "x.md").write_text("---\neffort: ultra\n---\n\nBody.\n")
    data = json.loads(run_review(plugin_root, "--skip-llm").stdout)
    text = " ".join(i["message"] for i in data["issues"])
    assert "name" in text and "description" in text and "ultra" in text


def test_no_git_toplevel_skips_project_scan(tmp_path: Path) -> None:
    plugin = tmp_path / "plug"
    (plugin / "agents").mkdir(parents=True)
    (plugin / "CLAUDE.md").write_text("# P\n")
    (plugin / "agents" / "twin.md").write_text(
        "---\nname: twin\ndescription: a\n---\n\nBody.\n"
    )
    elsewhere = tmp_path / "cwd" / ".claude" / "agents"
    elsewhere.mkdir(parents=True)
    (elsewhere / "twin.md").write_text("---\nname: twin\ndescription: b\n---\n\nB.\n")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--plugin-root", str(plugin), "--skip-llm"],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path / "cwd",
        env={**os.environ, "GIT_CEILING_DIRECTORIES": str(tmp_path)},
    )
    data = json.loads(result.stdout)
    assert not any("Duplicate" in i["message"] for i in data["issues"]), data


def test_project_scan_requires_project_root_outside_the_plugins_own_repo(
    tmp_path: Path,
) -> None:
    # plugin cache under a git-repo home dir: the git toplevel is NOT the plugin's repo
    home = tmp_path / "home"
    plugin = home / ".claude" / "plugins" / "cache" / "m" / "p" / "1.0"
    (plugin / "agents").mkdir(parents=True)
    (plugin / "CLAUDE.md").write_text("# P\n")
    (plugin / "agents" / "twin.md").write_text(
        "---\nname: twin\ndescription: a\n---\n\nBody.\n"
    )
    (home / ".claude" / "agents").mkdir(parents=True, exist_ok=True)
    (home / ".claude" / "agents" / "twin.md").write_text(
        "---\nname: twin\ndescription: b\n---\n\nB.\n"
    )
    subprocess.run(["git", "init", "-q", str(home)], check=True)
    data = json.loads(run_review(plugin, "--skip-llm").stdout)
    assert not any("Duplicate" in i["message"] for i in data["issues"]), data
    explicit = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--plugin-root",
            str(plugin),
            "--project-root",
            str(home),
            "--skip-llm",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert any(
        "Duplicate" in i["message"] for i in json.loads(explicit.stdout)["issues"]
    )


def test_same_dir_twins_stay_an_error_even_with_a_cross_dir_third(
    plugin_root: Path,
) -> None:
    make_valid_claude_md(plugin_root)
    for fname in ("a.md", "b.md"):
        (plugin_root / "agents" / fname).write_text(
            "---\nname: twin\ndescription: x\n---\n\nBody.\n"
        )
    user_dir = plugin_root / ".claude" / "agents"
    user_dir.mkdir(parents=True)
    (user_dir / "twin.md").write_text("---\nname: twin\ndescription: y\n---\n\nB.\n")
    result = run_review(plugin_root, "--skip-llm")
    assert result.returncode == 1
    dups = [
        i for i in json.loads(result.stdout)["issues"] if "Duplicate" in i["message"]
    ]
    assert any(i["severity"] == "error" for i in dups)


def test_auto_discovered_project_agent_findings_are_warnings_not_failures(
    tmp_path: Path,
) -> None:
    project, plugin = _nested_project(tmp_path)
    (project / ".claude" / "agents" / "twin.md").write_text(
        "---\nname: solo\n---\n\nB.\n"
    )
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    result = run_review(plugin, "--skip-llm")
    assert result.returncode != 1, result.stdout
    issues = json.loads(result.stdout)["issues"]
    assert any(
        "description" in i["message"] and i["severity"] == "warning" for i in issues
    )
    explicit = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--plugin-root",
            str(plugin),
            "--project-root",
            str(project),
            "--skip-llm",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert explicit.returncode == 1
