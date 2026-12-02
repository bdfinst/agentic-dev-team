#!/usr/bin/env python3
"""Python port of hooks/eval-compliance-check.sh (#599 / #572 Phase 3).

Claude Code PostToolUse hook. Fires after Write or Edit on any file. Runs
structural checks on agent/skill files. A FAIL, WARN or EVAL REQUIRED finding
is delivered once per file and finding; a clean file, and every other file,
writes nothing.

Contract (docs/python-hook-contract.md):
    Input : PostToolUse JSON on stdin with tool_input.file_path
    Output: findings as hook JSON on stdout, once per file and finding per
            session and agent
    Exit  : 0 always (advisory, never blocks)

Stdlib-only (json/pathlib/re/sys). See ADR 0014.

Refs: #572 (bash → Python migration epic).
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

_LIB_DIR = Path(__file__).resolve().parent / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

try:
    from hook_runner import guarded
except Exception:  # noqa: BLE001 - recording is optional; the hook runs without it
    def guarded(main, hook, on_error=None):
        try:
            return main()
        except Exception:
            if on_error is None:
                raise
            return on_error

from hook_output import advise, emit_advice  # type: ignore[import-not-found]
from stdin_json import read_stdin_json  # type: ignore[import-not-found]


def _classify(file_path: str) -> str:
    """Return "agent", "skill", or "other" (a file with no structural check)."""
    # A user's own subagents (.claude/agents/) are not dev-team review agents
    # and are not held to their structural rules. This includes a plugin's
    # own plugins/<name>/.claude/agents/ (project-level helpers, not shipped
    # agents); only plugins/<name>/agents/ is held to the rules.
    normalized = file_path.replace("\\", "/")
    in_plugin = re.search(r"(^|/)plugins/[^/]+/agents/[^/]+\.md$", normalized)
    if not in_plugin and re.search(r"(^|/)\.claude/agents/[^/]+\.md$", normalized):
        return "other"
    if re.search(r"/agents/[^/]+\.md$", normalized):
        return "agent"
    if re.search(r"/skills/[^/]+/SKILL\.md$", normalized):
        return "skill"
    return "other"


def _grep_i_matches(content: str, pattern: str) -> bool:
    """Emulate `grep -qiE PATTERN` — case-insensitive extended regex."""
    return re.search(pattern, content, re.IGNORECASE) is not None


def _grep_matches(content: str, pattern: str) -> bool:
    """Emulate `grep -qE PATTERN` — case-sensitive extended regex."""
    return re.search(pattern, content) is not None


def _split_frontmatter(content: str) -> tuple[str, str]:
    """Split a SKILL.md file into (frontmatter, body). If the file has no
    `---`-delimited frontmatter block, frontmatter is '' and body is the
    whole content."""
    if content.startswith("---"):
        end = content.find("\n---", 3)
        if end != -1:
            return content[3:end], content[end + 4 :]
    return "", content


def _is_user_invocable(frontmatter: str) -> bool:
    """True when the skill's frontmatter declares `user-invocable: true`
    (i.e. it's a slash command, not a purely agent-loaded knowledge skill)."""
    return (
        re.search(
            r"^user-invocable:\s*true\s*$", frontmatter, re.MULTILINE | re.IGNORECASE
        )
        is not None
    )


def _project_root(payload: dict) -> Path:
    """Resolve the project root the same way for every hook that needs one
    (docs/python-hook-contract.md § Environment variables): prefer
    ``CLAUDE_PROJECT_DIR``, fall back to the stdin payload's ``cwd``, then
    ``Path.cwd()``. Never raises."""
    env_root = os.environ.get("CLAUDE_PROJECT_DIR")
    if env_root:
        return Path(env_root)
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and cwd:
        return Path(cwd)
    return Path.cwd()


def _fixtured_agents(project_root: Path) -> set[str]:
    """Scan ``evals/expected/*.json`` for ``applicableAgents`` (#860).

    Returns the empty set when ``evals/expected/`` does not exist — the
    normal shape for a cache-only plugin install (no ``evals/`` dir ships)
    — so the EVAL REQUIRED advisory below silently degrades to nothing
    rather than erroring."""
    expected_dir = project_root / "evals" / "expected"
    if not expected_dir.is_dir():
        return set()

    agents: set[str] = set()
    for fixture_file in expected_dir.glob("*.json"):
        try:
            data = json.loads(fixture_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        applicable = data.get("applicableAgents")
        if isinstance(applicable, list):
            for entry in applicable:
                if isinstance(entry, str):
                    agents.add(entry)
    return agents


def _agent_checks(
    content: str,
    agent_name: str,
    eval_required: bool = False,
) -> list[str]:
    """Return one finding per failed check for an agent-file update: FAILs,
    then WARNs, then EVAL REQUIRED. Order of checks matches the .sh."""
    fails: list[str] = []
    warnings: list[str] = []

    def fail(msg: str) -> None:
        fails.append(f"FAIL: {msg}")

    def warn(msg: str) -> None:
        warnings.append(f"WARN: {msg}")

    # 1. Structured output format (FAIL)
    if not _grep_i_matches(
        content,
        r"output.*json|json.*output|status.*pass.*warn.*fail",
    ):
        fail(
            f"{agent_name}: Missing structured output format "
            f"(must include status/issues/summary JSON schema)."
        )

    # 2. Severity definitions (FAIL)
    if not _grep_i_matches(
        content,
        r"severity.*error.*warning|error.*warning.*suggestion",
    ):
        fail(
            f"{agent_name}: Missing severity definitions "
            f"(must define error/warning/suggestion)."
        )

    # 3. Detection rules (WARN)
    if not _grep_i_matches(content, r"## Detect|## Check|## Rules"):
        warn(f"{agent_name}: Missing detection rules section.")

    # 4. Scope boundaries (WARN)
    if not _grep_i_matches(content, r"## Ignore|handled by other"):
        warn(
            f"{agent_name}: Missing scope boundaries (what does this agent NOT check?)."
        )

    # 5. Self-describing (FAIL)
    if _grep_i_matches(content, r"config.*json|review-config|config/"):
        fail(
            f"{agent_name}: References external config file. "
            f"Agents must be self-describing — declare thresholds, "
            f"file scope, and defaults inline."
        )

    # 7. Skip support (WARN)
    if not _grep_i_matches(content, r"## Skip"):
        warn(
            f"{agent_name}: Missing ## Skip section "
            f"(must define when agent is inapplicable)."
        )

    # 9. Context needs (WARN)
    # Valid standalone values: diff-only, full-file, project-structure,
    # artifact-stream.  Comma-separated combinations are allowed only when
    # every token is one of the four valid values (e.g. "artifact-stream,
    # full-file").  A declaration containing any unknown token still warns.
    _VALID_CTX = {"diff-only", "full-file", "project-structure", "artifact-stream"}
    _ctx_match = re.search(
        r"context needs:\s*(.+)", content, re.IGNORECASE
    )
    if _ctx_match:
        _tokens = [t.strip() for t in _ctx_match.group(1).split(",")]
        _invalid = [t for t in _tokens if t not in _VALID_CTX]
        if _invalid:
            warn(
                f"{agent_name}: 'Context needs' contains invalid token(s): "
                f"{', '.join(_invalid)}. "
                f"Valid values: diff-only, full-file, project-structure, artifact-stream."
            )
    else:
        warn(
            f"{agent_name}: Missing 'Context needs' field "
            f"(must be diff-only, full-file, project-structure, or artifact-stream)."
        )

    # 6. File scope for language-specific agents (WARN)
    # The .sh's outer pattern is `javascript|typescript|python|...`.
    # NOTE: the .sh literal `javascript\|typescript\|python\|...` looks like
    # it intends BRE-style alternation but grep -E treats backslash-pipe as
    # a literal pipe. We match the exact bytes the .sh checks — the same
    # pattern with escaped pipes as literal chars.
    if _grep_i_matches(
        content,
        r"javascript\\\|typescript\\\|python\\\|ruby\\\|go\\\|rust\\\|java",
    ) and not _grep_i_matches(
        content,
        r"scope:|\.js\b|\.ts\b|\.py\b|\.rb\b|\.go\b|\.rs\b|\.java\b|files only",
    ):
        warn(
            f"{agent_name}: Mentions a language but doesn't declare "
            f"file scope (e.g., 'Scope: *.js, *.ts files only')."
        )

    findings = [*fails, *warnings]
    if eval_required:
        findings.append(
            f"EVAL REQUIRED: this agent has eval fixtures — run "
            f"/agent-eval --agent {agent_name} and record the result "
            f"before adopting this change."
        )
    return findings


def _skill_checks(content: str, skill_name: str) -> list[str]:
    fails: list[str] = []
    warnings: list[str] = []

    def fail(msg: str) -> None:
        fails.append(f"FAIL: {msg}")

    def warn(msg: str) -> None:
        warnings.append(f"WARN: {msg}")

    # 1. Role declaration (WARN)
    #
    # User-invocable skills (slash commands) are workflow initiators — they
    # need an explicit `Role:` line in the SKILL.md *body* (immediately after
    # the H1, matching /plan, /build, /code-review, /pr, /ship). A
    # frontmatter-only `role:` field is not sufficient for these: it's easy
    # to add without ever stating the orchestration-discipline contract the
    # body line carries (see agents/orchestrator.md). Agent-loaded,
    # non-user-invocable knowledge skills are exempt from the stricter body
    # check — a frontmatter `role:` (or nothing, for pure reference material)
    # is fine for those.
    frontmatter, body = _split_frontmatter(content)
    if _is_user_invocable(frontmatter):
        if not re.search(
            r"^Role:\s*(orchestrator|worker|implementation)\b",
            body,
            re.MULTILINE,
        ):
            warn(
                f"{skill_name}: Missing explicit 'Role:' line in the skill body "
                f"(user-invocable workflow skills must declare Role: orchestrator, "
                f"worker, or implementation right after the H1 — a frontmatter-only "
                f"`role:` field does not satisfy this)."
            )
    elif not _grep_i_matches(
        content,
        r"role:\s*(orchestrator|worker|implementation)",
    ):
        warn(
            f"{skill_name}: Missing 'Role:' declaration "
            f"(must be orchestrator, worker, or implementation)."
        )

    # 2. Constraints (WARN)
    if not _grep_i_matches(content, r"constraints"):
        warn(f"{skill_name}: Missing constraints section for role boundaries.")

    # 3. Conciseness (WARN)
    if not _grep_i_matches(content, r"be concise|concise"):
        warn(
            f"{skill_name}: Missing conciseness directive "
            f"(must instruct concise output to reduce token usage)."
        )

    # 4. Structured steps (FAIL) — case-sensitive
    if not _grep_matches(content, r"### [0-9]+\.|## Steps"):
        fail(f"{skill_name}: Missing numbered steps.")

    # 4b. Argument parsing (WARN)
    if not _grep_i_matches(content, r"argument|parse|args"):
        warn(f"{skill_name}: Missing argument parsing section.")

    # 5. Report section for review-related skills (WARN)
    if _grep_i_matches(content, r"review|audit|fix") and not _grep_i_matches(
        content, r"report|summary|output"
    ):
        warn(f"{skill_name}: Review-related skill missing report/summary section.")

    return [*fails, *warnings]


def main() -> int:
    payload = read_stdin_json() or {}
    tool_input = (
        payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    )
    file_path = tool_input.get("file_path") or ""
    if not isinstance(file_path, str):
        file_path = ""

    file_type = _classify(file_path)
    if file_type == "other" or not Path(file_path).is_file():
        return 0

    try:
        content = Path(file_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0

    name = Path(file_path).stem
    if file_type == "agent":
        fixtured = _fixtured_agents(_project_root(payload))
        findings = _agent_checks(content, name, eval_required=name in fixtured)
    else:
        findings = _skill_checks(content, name)

    for finding in findings:
        advise(
            "PostToolUse",
            [finding],
            once_key=f"{file_path}:{finding}",
            payload=payload,
        )
    emit_advice()
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(guarded(main, "eval_compliance_check"))
