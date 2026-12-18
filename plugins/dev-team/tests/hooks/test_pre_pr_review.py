"""Unit tests for hooks/pre_pr_review.py (#1886).

Ports the INTENT of `test_pre_commit_review.py`'s dispatch-corroboration
coverage (#1461/#1763) to the new PR-time trigger point: the hash binds to
`branch_diff_gate_hash()` (the whole branch diff vs. its base) instead of
`review_gate_hash()` (one commit's staged patch); the gate file is
`.claude/memory/.pr-review-passed`; the trigger command is `gh pr create`
instead of `git commit`; the bypass mechanism is the `PR_GATE_BYPASS_REASON`
env var instead of `--no-verify`/`-n` + `GATE_BYPASS_REASON`.

Deliberately NOT ported (see `pre_pr_review.py`'s own module docstring for
why): multi-target `-C` resolution, `-a`/pathspec-form-commit detection,
cosmetic-delta carry-forward — none apply to `gh pr create`'s command shape.
"""

from __future__ import annotations

import importlib.util as _importlib_util
import inspect
import json
import os
import shutil
import subprocess
import sys
import textwrap
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_HOOK = _REPO_ROOT / "plugins" / "dev-team" / "hooks" / "pre_pr_review.py"
_LEDGER_HOOK = (
    _REPO_ROOT / "plugins" / "dev-team" / "hooks" / "agent_dispatch_ledger.py"
)
_REVIEW_GATE_HASH_CLI = (
    _REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib" / "review_gate_hash.py"
)
_SELECT_LENSES = _REPO_ROOT / "plugins" / "dev-team" / "scripts" / "select_lenses.py"
_CODE_REVIEW_SCRIPTS = (
    _REPO_ROOT / "plugins" / "dev-team" / "skills" / "code-review" / "scripts"
)

_WINDOW_SECONDS = 1800

_TESTS_LIB = Path(__file__).resolve().parents[2] / "tests" / "lib"
if str(_TESTS_LIB) not in sys.path:
    sys.path.insert(0, str(_TESTS_LIB))

from hermetic import hermetic_git_env  # type: ignore[import-not-found]

_HOOKS_LIB = _REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"
if str(_HOOKS_LIB) not in sys.path:
    sys.path.insert(0, str(_HOOKS_LIB))

import pr_review_evidence  # type: ignore[import-not-found]
import review_engine  # type: ignore[import-not-found]
import unimportable_module  # type: ignore[import-not-found]

_ppr_spec = _importlib_util.spec_from_file_location("pre_pr_review_direct", _HOOK)
assert _ppr_spec is not None and _ppr_spec.loader is not None
_ppr = _importlib_util.module_from_spec(_ppr_spec)
_ppr_spec.loader.exec_module(_ppr)


def _run(
    payload: dict, cwd: Path, extra_env: dict | None = None, hook: Path = _HOOK
) -> subprocess.CompletedProcess[str]:
    proc_env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", "/tmp"),
        "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
    }
    if extra_env:
        proc_env.update(extra_env)
    return subprocess.run(
        ["python3", str(hook)],
        input=json.dumps(payload),
        env=proc_env,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
    )


def _bare_repo_on_feature_branch(tmp_path: Path) -> Path:
    """A hermetic git repo: `main` with one commit, then a bare `feature`
    branch checked out from it with NO commits of its own yet — the caller
    adds whatever commit(s) the test needs."""
    env = hermetic_git_env(home=tmp_path)
    subprocess.run(
        ["git", "init", "-q", "-b", "main"], cwd=tmp_path, env=env, check=True
    )
    subprocess.run(
        ["git", "config", "user.email", "t@t"], cwd=tmp_path, env=env, check=True
    )
    subprocess.run(
        ["git", "config", "user.name", "t"], cwd=tmp_path, env=env, check=True
    )
    (tmp_path / "base.txt").write_text("base\n")
    subprocess.run(["git", "add", "base.txt"], cwd=tmp_path, env=env, check=True)
    subprocess.run(
        ["git", "commit", "-q", "-m", "initial"], cwd=tmp_path, env=env, check=True
    )
    subprocess.run(
        ["git", "checkout", "-q", "-b", "feature"], cwd=tmp_path, env=env, check=True
    )
    return tmp_path


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A hermetic git repo: `main` with one commit, then a `feature` branch
    with one further commit — the minimal shape that gives
    `branch_diff_gate_hash("main", ...)` a non-empty diff."""
    _bare_repo_on_feature_branch(tmp_path)
    env = hermetic_git_env(home=tmp_path)
    (tmp_path / "a.ts").write_text("v1\n")
    subprocess.run(["git", "add", "a.ts"], cwd=tmp_path, env=env, check=True)
    subprocess.run(
        ["git", "commit", "-q", "-m", "feature work"], cwd=tmp_path, env=env, check=True
    )
    return tmp_path


def _roster(repo: Path) -> list[str]:
    """The lens roster the resolver computes for the `repo` fixture's
    branch diff (one added `a.ts`) — what `/code-review` must dispatch."""
    completed = subprocess.run(
        ["python3", str(_SELECT_LENSES), "--files", "a.ts", "--added", "a.ts"],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=True,
    )
    lenses = json.loads(completed.stdout)["lenses"]
    assert len(lenses) >= 2, lenses
    return lenses


def _cli_json(repo: Path, script: Path, *args: str, stdin: str = "") -> dict:
    completed = subprocess.run(
        ["python3", str(script), *args],
        input=stdin,
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(completed.stdout)


def _step_3_roster(repo: Path) -> list[str]:
    """The panel `/code-review` step 3 dispatches for the fixture diff:
    `required_roster.py`'s output, the resolver's roster narrowed by the
    change-shape, change-size, and diff-signal gates."""
    lenses = _cli_json(
        repo, _CODE_REVIEW_SCRIPTS / "required_roster.py", "--since", "main"
    )["lenses"]
    assert len(lenses) >= 2, lenses
    return lenses


def _current_hash(repo: Path) -> str:
    lib_dir = _REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"
    if str(lib_dir) not in sys.path:
        sys.path.insert(0, str(lib_dir))
    import review_gate_hash as _rgh  # type: ignore[import-not-found]

    return _rgh.branch_diff_gate_hash("main", cwd=repo)


def _write_gate_file(repo: Path, content: str | None = None) -> str:
    h = content or _current_hash(repo)
    gate_path = repo / ".claude" / "memory" / ".pr-review-passed"
    gate_path.parent.mkdir(parents=True, exist_ok=True)
    gate_path.write_text(h)
    return h


def _iso(dt) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_dispatch_events(
    repo: Path, agents: list[str], subject_hash: str, ts=None
) -> None:
    when = ts or datetime.now(timezone.utc)
    log = repo / ".claude" / "metrics" / "boundary-events.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as fh:
        for agent in agents:
            fh.write(
                json.dumps(
                    {
                        "ts": _iso(when),
                        "hook": "agent_dispatch_ledger",
                        "tool": "Agent",
                        "decision": "record",
                        "matched_rule": agent,
                        "plugin_version": "0.0.0",
                        "subject_hash": subject_hash,
                    }
                )
                + "\n"
            )


def _write_dispatch_failure(repo: Path, agent: str, subject_hash: str, ts=None) -> None:
    when = ts or datetime.now(timezone.utc)
    log = repo / ".claude" / "metrics" / "boundary-events.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "ts": _iso(when),
        "hook": "code-review",
        "tool": "Skill",
        "decision": "dispatch-failure",
        "matched_rule": agent,
        "plugin_version": "0.0.0",
        "subject_hash": subject_hash,
    }
    with log.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


def _write_doc_only_exemption(repo: Path, subject_hash: str, ts=None) -> None:
    when = ts or datetime.now(timezone.utc)
    log = repo / ".claude" / "metrics" / "boundary-events.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as fh:
        fh.write(
            json.dumps(
                {
                    "ts": _iso(when),
                    "hook": "code-review",
                    "tool": "Skill",
                    "decision": "bypass",
                    "matched_rule": "doc-only-review-exempt",
                    "plugin_version": "0.0.0",
                    "subject_hash": subject_hash,
                }
            )
            + "\n"
        )


def _write_single_agent_exemption(repo: Path, subject_hash: str, ts=None) -> None:
    when = ts or datetime.now(timezone.utc)
    log = repo / ".claude" / "metrics" / "boundary-events.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as fh:
        fh.write(
            json.dumps(
                {
                    "ts": _iso(when),
                    "hook": "code-review",
                    "tool": "Skill",
                    "decision": "bypass",
                    "matched_rule": "single-agent-review-exempt",
                    "plugin_version": "0.0.0",
                    "subject_hash": subject_hash,
                }
            )
            + "\n"
        )


# --- non-gate branches ------------------------------------------------------


def test_non_gh_pr_create_silent(repo: Path) -> None:
    result = _run({"tool_input": {"command": "git status"}, "cwd": str(repo)}, repo)
    assert result.returncode == 0
    assert result.stdout == ""


def test_malformed_stdin_silent(repo: Path) -> None:
    result = subprocess.run(
        ["python3", str(_HOOK)],
        input="not json{{{",
        env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0


# --- bypass ------------------------------------------------------------------


def test_bypass_without_reason_falls_through_to_normal_gate(repo: Path) -> None:
    # No gate file exists — the ordinary gate evaluation blocks, since the
    # unset env var means "no bypass attempted", not "bypass denied".
    result = _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)
    assert result.returncode == 2
    assert "BLOCKED" in result.stdout


def test_bypass_with_reason_allows_and_audits(repo: Path) -> None:
    result = _run(
        {"tool_input": {"command": "gh pr create"}, "cwd": str(repo)},
        repo,
        extra_env={"PR_GATE_BYPASS_REASON": "hotfix, review to follow"},
    )
    assert result.returncode == 0
    audit = repo / ".claude" / "metrics" / "gate-bypass-audit.jsonl"
    lines = [json.loads(ln) for ln in audit.read_text().splitlines() if ln]
    assert len(lines) == 1
    assert lines[0]["triggeredBy"] == "PR_GATE_BYPASS_REASON"
    assert lines[0]["reason"] == "hotfix, review to follow"


def test_bypass_with_empty_reason_falls_through_to_normal_gate(repo: Path) -> None:
    result = _run(
        {"tool_input": {"command": "gh pr create"}, "cwd": str(repo)},
        repo,
        extra_env={"PR_GATE_BYPASS_REASON": ""},
    )
    assert result.returncode == 2


# --- issue #1904 Bug 1: unresolvable base ref hard-blocks, never passes -----


def test_unresolvable_base_ref_hard_blocks_not_passes(tmp_path: Path) -> None:
    """Issue #1904 Bug 1: when `default_base_ref()` cannot resolve any
    candidate (not a git repo at all here — no `git init` ever ran), the
    gate must hard-block with the setup-failure message — NOT fall back to
    `"HEAD"`, hash `HEAD...HEAD` to `EMPTY_DIGEST`, and silently treat that
    as an ordinary (passable) empty diff."""
    result = _run(
        {"tool_input": {"command": "gh pr create"}, "cwd": str(tmp_path)}, tmp_path
    )
    assert result.returncode == 2
    assert "Could not determine the review-gate's own state" in result.stdout
    assert not (tmp_path / ".claude" / "memory" / ".pr-review-passed").is_file()


# --- issue #1904 Bug 2a: bypass reachable even on gate-setup failure -------


def test_genuinely_empty_branch_diff_hard_blocks_as_setup_failure(
    tmp_path: Path,
) -> None:
    """Issue #1904 Bug 1: even when `default_base_ref()` DOES resolve (here,
    `feature` has no commits of its own yet, so `main`...`feature` diffs to
    nothing), `prepare_gate()` must refuse to hand out the resulting
    `EMPTY_DIGEST` as an ordinary `current_hash` — it is a CONSTANT, not
    comparable evidence. Must fail with the setup-failure message, not the
    ordinary "gate file missing" message."""
    _bare_repo_on_feature_branch(tmp_path)
    result = _run(
        {"tool_input": {"command": "gh pr create"}, "cwd": str(tmp_path)}, tmp_path
    )
    assert result.returncode == 2
    assert "Could not determine the review-gate's own state" in result.stdout


def test_empty_digest_gate_file_with_matching_empty_digest_dispatches_never_passes(
    tmp_path: Path,
) -> None:
    """The concrete security hazard Bug 1 exists to close: a `.pr-review-passed`
    file that happens to store `EMPTY_DIGEST` (whether hand-crafted, or a
    prior gate write made while the branch diff was empty) PLUS >= 1 genuine
    dispatch record whose `subject_hash` also happens to be `EMPTY_DIGEST`
    (recorded during ANY unrelated review made while nothing was staged,
    before the #1904 ledger fix) must NEVER corroborate a `gh pr create` on
    THIS branch, even though every individual comparison would otherwise
    "match". Before this fix, `prepare_gate()` handed out `EMPTY_DIGEST` as
    an ordinary `current_hash`, `_hash_verdict()` matched it against the
    stored `EMPTY_DIGEST` gate file, and the ledger's `>= 1` distinct-dispatch
    check (#2147: lowered from 2) would have been satisfied by these
    unrelated dispatches — passing the gate on a constant, content-independent
    hash. This is the same
    `_bare_repo_on_feature_branch` empty-diff repo as the test above; the
    ledger + gate file here are the attacker/coincidence-controlled
    ingredients the old code would have accepted."""
    empty_digest = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    doc_repo = _bare_repo_on_feature_branch(tmp_path)
    _write_gate_file(doc_repo, content=empty_digest)
    _write_dispatch_events(
        doc_repo, ["security-review", "structure-review"], empty_digest
    )
    result = _run(
        {"tool_input": {"command": "gh pr create"}, "cwd": str(doc_repo)}, doc_repo
    )
    assert result.returncode == 2
    assert "Could not determine the review-gate's own state" in result.stdout


def test_hash_verdict_defense_in_depth_rejects_empty_digest_directly() -> None:
    """Direct unit test of `_hash_verdict()`'s own empty-digest guard —
    defense in depth alongside `prepare_gate()`'s guard,
    covering a future caller that reaches this lens without going through
    `prepare_gate()` first."""
    verdict = _ppr._hash_verdict(Path("/nonexistent/gate/file"), _ppr._EMPTY_DIGEST)
    assert verdict is not None
    assert verdict.passed is False
    assert verdict.matched_rule == "gate-setup-failure-empty-digest"


def test_bypass_reason_reaches_the_gate_even_on_setup_failure(tmp_path: Path) -> None:
    """Issue #1904 Bug 2a: `_GATE_SETUP_FAILURE_MESSAGE` itself documents
    `PR_GATE_BYPASS_REASON` as the way out — before this fix,
    `prepare_gate()`'s failure returned BEFORE `_handle_bypass()` ever ran,
    so the documented bypass silently did nothing on this path. Same
    unresolvable-base-ref repo as the test above, but now with the bypass
    env var set — must allow the PR and audit the bypass with the `-1`
    sentinel file count (setup failed before any real file list existed)."""
    result = _run(
        {"tool_input": {"command": "gh pr create"}, "cwd": str(tmp_path)},
        tmp_path,
        extra_env={"PR_GATE_BYPASS_REASON": "gate infra broken, review manually"},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    audit = tmp_path / ".claude" / "metrics" / "gate-bypass-audit.jsonl"
    lines = [json.loads(ln) for ln in audit.read_text().splitlines() if ln]
    assert len(lines) == 1
    assert lines[0]["triggeredBy"] == "PR_GATE_BYPASS_REASON"
    assert lines[0]["stagedFileCount"] == -1


# --- hash verdict ------------------------------------------------------------


def test_missing_gate_file_blocks(repo: Path) -> None:
    result = _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)
    assert result.returncode == 2
    assert "BLOCKED" in result.stdout


def test_hash_mismatch_rejects_even_with_ample_dispatch_evidence(repo: Path) -> None:
    h = _current_hash(repo)
    _write_gate_file(repo, content="a-different-hash")
    _write_dispatch_events(repo, ["security-review", "structure-review"], h)
    result = _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)
    assert result.returncode == 2


def test_matching_gate_file_with_full_lens_panel_passes_and_is_consumed(
    repo: Path,
) -> None:
    h = _write_gate_file(repo)
    _write_dispatch_events(repo, _roster(repo), h)
    result = _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (repo / ".claude" / "memory" / ".pr-review-passed").is_file()


# --- dispatch corroboration --------------------------------------------------


def _touch_empty_ledger(repo: Path) -> None:
    """A ledger file that exists (successful read) but has zero qualifying
    entries — distinct from a MISSING ledger file, which is a read
    failure (see `test_missing_ledger_file_is_a_read_failure_not_no_dispatch_evidence`)."""
    log = repo / ".claude" / "metrics" / "boundary-events.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("")


def test_hash_match_with_no_dispatch_evidence_blocks_distinctly(repo: Path) -> None:
    _write_gate_file(repo)
    _touch_empty_ledger(repo)
    result = _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)
    assert result.returncode == 2
    assert "No genuine review-agent dispatch" in result.stdout


def test_a_panel_narrowed_by_the_step_3_gates_passes(repo: Path) -> None:
    """Step 3's change-shape, change-size, and diff-signal gates drop lenses
    from the resolver's roster. A review that dispatched exactly that
    narrowed panel opens the gate."""
    panel = _step_3_roster(repo)
    assert set(panel) < set(_roster(repo))
    h = _write_gate_file(repo)
    _write_dispatch_events(repo, panel, h)
    result = _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)
    assert result.returncode == 0, result.stdout + result.stderr


def test_partial_lens_panel_blocks_and_names_the_missing_lens(repo: Path) -> None:
    """A run that dispatched every required lens but one does not open the
    gate, and the block names the lens that never ran."""
    roster = _step_3_roster(repo)
    h = _write_gate_file(repo)
    _write_dispatch_events(repo, roster[:-1], h)
    result = _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)
    assert result.returncode == 2
    assert "were not dispatched" in result.stdout
    assert roster[-1] in result.stdout
    assert "PR_GATE_BYPASS_REASON" in result.stdout
    assert (repo / ".claude" / "memory" / ".pr-review-passed").is_file()


def test_single_dispatch_against_a_multi_lens_roster_blocks(repo: Path) -> None:
    h = _write_gate_file(repo)
    _write_dispatch_events(repo, ["security-review"], h)
    result = _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)
    assert result.returncode == 2
    assert "were not dispatched" in result.stdout
    assert "correctness-review" in result.stdout


def _disable_every_required_lens_at_the_merge_base(repo: Path) -> None:
    """Commit a `review-config.json` on `main` that disables every lens the
    branch diff requires, and rebase `feature` onto it: the roster the gate
    recomputes is then empty for a non-empty diff."""
    config = {"agents": {lens: {"enabled": False} for lens in _step_3_roster(repo)}}
    env = hermetic_git_env(home=repo)

    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
            cwd=repo,
            env=env,
            check=True,
        )

    git("checkout", "-q", "main")
    (repo / "review-config.json").write_text(json.dumps(config))
    git("add", "review-config.json")
    git("commit", "-q", "-m", "disable every lens")
    git("checkout", "-q", "feature")
    git("rebase", "-q", "main")


def test_unresolvable_lens_roster_blocks(repo: Path) -> None:
    """A roster the gate cannot compute is not an empty roster."""
    roster = _step_3_roster(repo)
    _disable_every_required_lens_at_the_merge_base(repo)
    h = _write_gate_file(repo)
    _write_dispatch_events(repo, roster, h)
    gate_file = repo / ".claude" / "memory" / ".pr-review-passed"
    verdict = _ppr._evaluate_gate(
        gate_file, h, str(repo), pr_review_evidence._branch_diff("main", str(repo))
    )
    assert verdict.passed is False
    assert verdict.matched_rule == "lens-roster-unresolvable"


def test_repeated_dispatches_of_the_full_panel_pass(repo: Path) -> None:
    roster = _roster(repo)
    h = _write_gate_file(repo)
    _write_dispatch_events(repo, roster + roster, h)
    result = _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)
    assert result.returncode == 0, result.stdout + result.stderr


def test_stale_dispatch_evidence_blocks_distinctly(repo: Path) -> None:
    h = _write_gate_file(repo)
    stale = datetime.now(timezone.utc) - timedelta(seconds=_WINDOW_SECONDS + 120)
    _write_dispatch_events(repo, ["security-review", "structure-review"], h, ts=stale)
    result = _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)
    assert result.returncode == 2
    assert "outside the" in result.stdout


def test_dispatch_for_different_content_reports_different_content(repo: Path) -> None:
    _write_gate_file(repo)
    _write_dispatch_events(
        repo, ["security-review", "structure-review"], "unrelated-hash"
    )
    result = _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)
    assert result.returncode == 2
    assert "different" in result.stdout.lower()


def test_missing_ledger_file_is_a_read_failure_not_no_dispatch_evidence(
    repo: Path,
) -> None:
    _write_gate_file(repo)
    result = _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)
    assert result.returncode == 2
    # No ledger file exists at all here — a real missing-ledger read failure.
    assert "Could not read the dispatch ledger" in result.stdout


# --- exemptions ---------------------------------------------------------------


def test_doc_only_exemption_satisfies_the_gate_without_dispatch_evidence(
    tmp_path: Path,
) -> None:
    doc_repo = _bare_repo_on_feature_branch(tmp_path)
    (doc_repo / "README.md").write_text("docs only\n")
    env = hermetic_git_env(home=doc_repo)
    subprocess.run(["git", "add", "README.md"], cwd=doc_repo, env=env, check=True)
    subprocess.run(
        ["git", "commit", "-q", "-m", "docs"], cwd=doc_repo, env=env, check=True
    )
    h = _write_gate_file(doc_repo)
    _write_doc_only_exemption(doc_repo, h)
    result = _run(
        {"tool_input": {"command": "gh pr create"}, "cwd": str(doc_repo)}, doc_repo
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_doc_only_exemption_is_rejected_when_branch_diff_is_not_documentation(
    repo: Path,
) -> None:
    h = _write_gate_file(repo)
    _write_doc_only_exemption(repo, h)
    result = _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)
    assert result.returncode == 2


def test_single_agent_exemption_does_not_cover_a_partial_panel(repo: Path) -> None:
    """A single-agent review is a partial panel: its exemption event does
    not open the PR gate."""
    h = _write_gate_file(repo)
    _write_dispatch_events(repo, ["security-review"], h)
    _write_single_agent_exemption(repo, h)
    result = _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)
    assert result.returncode == 2
    assert "were not dispatched" in result.stdout


def test_single_agent_exemption_without_any_dispatch_evidence_blocks(
    repo: Path,
) -> None:
    h = _write_gate_file(repo)
    _write_single_agent_exemption(repo, h)
    result = _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)
    assert result.returncode == 2


# --- registry-read-failure branch (previously uncovered, per #1904) --------


def _scratch_hook(
    tmp_path_factory: pytest.TempPathFactory, *, without_line: str | None = None
) -> Path:
    """A copy of the PR hook and its `lib/` in a scratch plugin tree with no
    `agents/` directory, so the registry the hook finds beside itself cannot be
    read. `without_line` is deleted from the copy's `artifact_paths.py`."""
    root = tmp_path_factory.mktemp("scratch-plugin")
    shutil.copytree(
        _HOOKS_LIB, root / "hooks" / "lib", ignore=shutil.ignore_patterns("__pycache__")
    )
    hook = root / "hooks" / "pre_pr_review.py"
    shutil.copy(_HOOK, hook)
    if without_line is not None:
        artifact_paths = root / "hooks" / "lib" / "artifact_paths.py"
        text = artifact_paths.read_text()
        assert without_line in text
        artifact_paths.write_text(text.replace(without_line, ""))
    return hook


def test_registry_read_failure_produces_registry_read_failure_message(
    repo: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """The registry read fails (the hook's plugin tree has no `agents/`
    directory): `pr_review_evidence._dispatch_failure_verdict()` must veto with
    the registry message, ahead of every other lens, even with an
    otherwise-passing hash match and ample dispatch evidence."""
    h = _write_gate_file(repo)
    _write_dispatch_events(repo, ["security-review", "structure-review"], h)

    result = _run(
        {"tool_input": {"command": "gh pr create"}, "cwd": str(repo)},
        repo,
        hook=_scratch_hook(tmp_path_factory),
    )

    assert result.returncode == 2, result.stdout + result.stderr
    assert "Could not read the registered review-agent set" in result.stdout
    assert [event["matched_rule"] for event in _block_events(repo)] == [
        "registry-read-failure"
    ]


# --- dispatch-failure veto (#1763) -------------------------------------------


def test_dispatch_failure_event_vetoes_gate_despite_two_distinct_dispatches(
    repo: Path,
) -> None:
    h = _write_gate_file(repo)
    _write_dispatch_events(repo, ["security-review", "structure-review"], h)
    _write_dispatch_failure(repo, "security-review", h)
    result = _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)
    assert result.returncode == 2
    assert "Dispatch failure recorded for security-review" in result.stdout


def test_superseding_record_event_clears_the_dispatch_failure_veto(repo: Path) -> None:
    h = _write_gate_file(repo)
    earlier = datetime.now(timezone.utc) - timedelta(seconds=5)
    _write_dispatch_failure(repo, "security-review", h, ts=earlier)
    _write_dispatch_events(repo, _roster(repo), h)
    result = _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)
    assert result.returncode == 0, result.stdout + result.stderr


# --- end-to-end: --since <base> --json -> gh pr create (#1904 Bug 2b) -------


def _run_ledger_dispatch(repo: Path, agent: str) -> None:
    """Invoke the REAL `agent_dispatch_ledger.py` hook via subprocess — the
    genuine ledger-stamping code path, not a hand-written fixture event.
    Mirrors a real Agent-tool dispatch of a registered review agent during a
    `--since <base>`-scoped `/code-review` run."""
    proc_env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", "/tmp"),
        "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    result = subprocess.run(
        ["python3", str(_LEDGER_HOOK)],
        input=json.dumps(
            {
                "tool_name": "Agent",
                "tool_input": {"subagent_type": agent},
                "cwd": str(repo),
            }
        ),
        env=proc_env,
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def _write_gate_file_via_branch_diff_cli(repo: Path) -> str:
    """Invoke the REAL `review_gate_hash.py --branch-diff` CLI — the genuine
    gate-hash-writing code path `skills/code-review/SKILL.md` step 9 uses —
    and write `.pr-review-passed` exactly as that step's bash block does."""
    completed = subprocess.run(
        ["python3", str(_REVIEW_GATE_HASH_CLI), "--branch-diff"],
        cwd=str(repo),
        env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        capture_output=True,
        text=True,
        check=True,
    )
    h = completed.stdout.strip()
    gate_path = repo / ".claude" / "memory" / ".pr-review-passed"
    gate_path.parent.mkdir(parents=True, exist_ok=True)
    gate_path.write_text(h + "\n")
    return h


def test_since_scoped_review_then_gh_pr_create_passes_end_to_end(repo: Path) -> None:
    """Issue #1904 Bug 2b, closing the loop: simulates the REAL sequence
    `/pr` actually drives — `/code-review --since <base> --json` (a clean
    working tree, so real Agent dispatches during it) followed by
    `gh pr create` — using the genuine ledger-stamping
    (`agent_dispatch_ledger.py`) and gate-hash-writing
    (`review_gate_hash.py --branch-diff`) code paths, not hand-written
    fixture files that bypass that write logic. Before the Bug 1/2b fixes,
    this sequence could never pass: the ledger stamped `EMPTY_DIGEST` (a
    clean tree has no staged diff), which never matches the branch-diff hash
    step 9 writes."""
    # The `repo` fixture already leaves the working tree clean (its last
    # action is a commit) — exactly `/pr` step 1's precondition before
    # invoking `/code-review --since <base>`.
    for lens in _roster(repo):
        _run_ledger_dispatch(repo, lens)
    _write_gate_file_via_branch_diff_cli(repo)

    result = _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (repo / ".claude" / "memory" / ".pr-review-passed").is_file()


def test_single_real_dispatch_then_gh_pr_create_blocks_end_to_end(repo: Path) -> None:
    """The same genuine ledger and gate-hash code paths as the test above,
    with only one lens of a multi-lens roster dispatched: the gate blocks."""
    _run_ledger_dispatch(repo, "security-review")
    _write_gate_file_via_branch_diff_cli(repo)

    result = _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)
    assert result.returncode == 2
    assert "were not dispatched" in result.stdout
    assert (repo / ".claude" / "memory" / ".pr-review-passed").is_file()


# --- DEV_TEAM_REVIEW_ENGINE=vet: vet's partition reviewers ---------------------


def _vet_dispatches(repo: Path) -> list[str]:
    """The qualified vet reviewers that cover the `repo` fixture's roster."""
    return sorted(
        {f"vet:{review_engine.VET_LENS_PARTITIONS[lens]}" for lens in _roster(repo)}
    )


def test_vet_partition_reviewers_open_the_gate_under_the_vet_engine(
    repo: Path,
) -> None:
    for agent in _vet_dispatches(repo):
        _run_ledger_dispatch(repo, agent)
    _write_gate_file_via_branch_diff_cli(repo)

    result = _run(
        {"tool_input": {"command": "gh pr create"}, "cwd": str(repo)},
        repo,
        {review_engine.ENGINE_ENV: "vet"},
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_vet_partition_reviewers_do_not_open_the_gate_by_default(repo: Path) -> None:
    for agent in _vet_dispatches(repo):
        _run_ledger_dispatch(repo, agent)
    _write_gate_file_via_branch_diff_cli(repo)

    result = _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)
    assert result.returncode == 2
    assert "were not dispatched" in result.stdout


def test_a_bare_named_vetter_dispatch_is_not_vet_evidence(repo: Path) -> None:
    """Only the plugin-qualified name is vet's reviewer: a bare
    `changed-code-vetter` could be any project's agent."""
    for agent in _vet_dispatches(repo):
        _run_ledger_dispatch(repo, agent.removeprefix("vet:"))
    _write_gate_file_via_branch_diff_cli(repo)

    result = _run(
        {"tool_input": {"command": "gh pr create"}, "cwd": str(repo)},
        repo,
        {review_engine.ENGINE_ENV: "vet"},
    )
    assert result.returncode == 2


# --- evidence module that cannot load -----------------------------------------

_HOOK_ENV = {
    "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
    "HOME": os.environ.get("HOME", "/tmp"),
    "PYTHONDONTWRITEBYTECODE": "1",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_SYSTEM": "/dev/null",
}


def _block_events(repo: Path) -> list[dict]:
    log = repo / ".claude" / "metrics" / "boundary-events.jsonl"
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    return [
        row
        for row in rows
        if row["hook"] == "pre_pr_review" and row["decision"] == "block"
    ]


@pytest.mark.parametrize("failure", unimportable_module.FAILURES)
def test_an_unimportable_evidence_module_blocks_gh_pr_create(
    repo: Path, failure: str
) -> None:
    """Gate file, hash and a full panel would all pass: only the evidence
    module's failure to import is left to block, whether it raises
    `ImportError` or any other exception."""
    h = _write_gate_file(repo)
    _write_dispatch_events(repo, _roster(repo), h)
    payload = {"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}
    runner = (
        unimportable_module.prelude("pr_review_evidence", failure)
        + "import runpy\n"
        + f"runpy.run_path({str(_HOOK)!r}, run_name='__main__')\n"
    )

    result = subprocess.run(
        ["python3", "-c", runner],
        input=json.dumps(payload),
        env=_HOOK_ENV,
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2, result.stdout + result.stderr
    assert "PR_GATE_BYPASS_REASON" in result.stdout
    assert [event["matched_rule"] for event in _block_events(repo)] == [
        "gate-setup-failure-evidence-check"
    ]


def _load_degraded_hook(monkeypatch: pytest.MonkeyPatch, *missing: str):
    """The hook module, loaded with each module in `missing` unimportable."""
    monkeypatch.delitem(sys.modules, "pr_review_evidence", raising=False)
    for name in missing:
        monkeypatch.setitem(sys.modules, name, None)
    spec = _importlib_util.spec_from_file_location("pre_pr_review_degraded", _HOOK)
    assert spec is not None and spec.loader is not None
    module = _importlib_util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_fallback_verdict_class_matches_the_evidence_modules(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The stand-in `GateVerdict` is the one the hook's `main()` reads when the
    evidence module cannot load; a field added to the real class must be added
    to it."""
    degraded = _load_degraded_hook(monkeypatch, "pr_review_evidence")

    assert degraded.DEGRADED is True
    assert degraded.GateVerdict is not pr_review_evidence.GateVerdict
    assert degraded.GateVerdict.__slots__ == pr_review_evidence.GateVerdict.__slots__
    assert list(inspect.signature(degraded.GateVerdict).parameters.values()) == list(
        inspect.signature(pr_review_evidence.GateVerdict).parameters.values()
    )


def test_the_fallback_gate_file_name_and_digest_match_the_shared_modules(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With `artifact_paths` and `review_gate_hash` unimportable the hook uses
    its own literals; they must name what the real modules name."""
    import artifact_paths  # type: ignore[import-not-found]
    import review_gate_hash  # type: ignore[import-not-found]

    degraded = _load_degraded_hook(monkeypatch, "artifact_paths", "review_gate_hash")

    assert degraded._GATE_FILE_NAME == artifact_paths.PR_REVIEW_GATE_FILE_NAME
    assert degraded._EMPTY_DIGEST == review_gate_hash.EMPTY_DIGEST


@pytest.mark.parametrize(
    "missing", ["dependency_file_classifier", "pre_commit_doc_classifier"]
)
def test_an_unloadable_dependency_classifier_disables_the_exemption(
    monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    monkeypatch.delitem(sys.modules, "dependency_file_classifier", raising=False)
    degraded = _load_degraded_hook(monkeypatch, missing)

    assert degraded.DEGRADED is True
    assert degraded.is_dependency_only_changeset(["package.json"]) is False


def test_the_hook_is_not_degraded_when_every_module_imports() -> None:
    assert _ppr.DEGRADED is False


_PROBE_HOOK = textwrap.dedent(
    """
    import importlib.util, json, sys
    spec = importlib.util.spec_from_file_location("scratch_pre_pr_review", sys.argv[1])
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    print(json.dumps({"degraded": module.DEGRADED, "gate": module._GATE_FILE_NAME}))
    """
)


def test_a_shared_module_that_lacks_only_the_gate_file_name_leaves_the_hook_healthy(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """A partial upgrade: `artifact_paths` and `review_gate_hash` import, but
    `artifact_paths` has no `PR_REVIEW_GATE_FILE_NAME`. The hook falls back to
    its literal for that one name and stays on."""
    import artifact_paths  # type: ignore[import-not-found]

    name = artifact_paths.PR_REVIEW_GATE_FILE_NAME
    hook = _scratch_hook(
        tmp_path_factory, without_line=f'PR_REVIEW_GATE_FILE_NAME = "{name}"'
    )

    done = subprocess.run(
        [sys.executable, "-c", _PROBE_HOOK, str(hook)],
        capture_output=True,
        text=True,
        check=True,
    )

    assert json.loads(done.stdout) == {"degraded": False, "gate": name}


# --- dependency-only exemption and the named setup-failure check -----------


def _commit_files(repo: Path, files: dict[str, str]) -> None:
    env = hermetic_git_env(home=repo)
    for name, content in files.items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
        subprocess.run(["git", "add", name], cwd=repo, env=env, check=True)
    subprocess.run(
        ["git", "commit", "-q", "-m", "change"], cwd=repo, env=env, check=True
    )


def _gh_pr_create(repo: Path) -> subprocess.CompletedProcess[str]:
    return _run({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}, repo)


def _events(repo: Path) -> list[dict]:
    log = repo / ".claude" / "metrics" / "boundary-events.jsonl"
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    return [row for row in rows if row["hook"] == "pre_pr_review"]


def test_a_dependency_only_branch_passes_without_a_review(tmp_path: Path) -> None:
    deps = _bare_repo_on_feature_branch(tmp_path)
    _commit_files(deps, {"package.json": "{}\n", "sub/package-lock.json": "{}\n"})

    result = _gh_pr_create(deps)

    assert result.returncode == 0, result.stdout + result.stderr
    assert [(e["decision"], e["matched_rule"]) for e in _events(deps)] == [
        ("record", "dependency-only-exempt")
    ]
    assert not (deps / ".claude" / "metrics" / "gate-bypass-audit.jsonl").exists()


def test_a_dependency_branch_with_a_code_file_still_needs_a_review(
    tmp_path: Path,
) -> None:
    mixed = _bare_repo_on_feature_branch(tmp_path)
    _commit_files(mixed, {"package.json": "{}\n", "app.py": "x = 1\n"})

    result = _gh_pr_create(mixed)

    assert result.returncode == 2
    assert "Code review required" in result.stdout
    assert [e["matched_rule"] for e in _block_events(mixed)] == ["pre-pr-review"]


def test_an_empty_branch_diff_names_the_diff_hash_check(tmp_path: Path) -> None:
    empty = _bare_repo_on_feature_branch(tmp_path)

    result = _gh_pr_create(empty)

    assert result.returncode == 2
    assert "Failed check (diff-hash)" in result.stdout
    assert [e["matched_rule"] for e in _block_events(empty)] == [
        "gate-setup-failure-diff-hash"
    ]


def _raise_os_error(*_args, **_kwargs):
    raise OSError("broken for the test")


@pytest.mark.parametrize(
    ("target", "name", "replacement", "reason"),
    [
        (pr_review_evidence, "_branch_diff", lambda *_a: None, "file-list"),
        (
            pr_review_evidence.artifact_paths,
            "resolve_file",
            _raise_os_error,
            "gate-path",
        ),
    ],
    ids=["file-list", "gate-path"],
)
def test_gate_setup_failure_names_the_check_that_failed(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    target,
    name: str,
    replacement,
    reason: str,
) -> None:
    monkeypatch.setattr(target, name, replacement)

    assert pr_review_evidence.prepare_gate(str(repo)) is None
    assert pr_review_evidence.probe_gate(str(repo))[1] == reason


def test_reading_the_gate_inputs_never_resolves_the_gate_path(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        pr_review_evidence.artifact_paths, "resolve_file", _raise_os_error
    )

    inputs = pr_review_evidence.read_gate_inputs(str(repo))

    assert inputs is not None
    assert inputs.diff.files == ["a.ts"]


def test_reading_the_gate_inputs_fails_for_an_empty_diff_or_unreadable_file_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty = _bare_repo_on_feature_branch(tmp_path)
    assert pr_review_evidence.read_gate_inputs(str(empty)) is None

    _commit_files(empty, {"a.ts": "v1\n"})
    monkeypatch.setattr(pr_review_evidence, "_branch_diff", lambda *_a: None)
    assert pr_review_evidence.read_gate_inputs(str(empty)) is None


def test_a_dependency_only_branch_still_honors_the_bypass(tmp_path: Path) -> None:
    deps = _bare_repo_on_feature_branch(tmp_path)
    _commit_files(deps, {"package.json": "{}\n"})

    result = _run(
        {"tool_input": {"command": "gh pr create"}, "cwd": str(deps)},
        deps,
        extra_env={"PR_GATE_BYPASS_REASON": "hotfix"},
    )

    assert result.returncode == 0
    assert (deps / ".claude" / "metrics" / "gate-bypass-audit.jsonl").is_file()


def test_a_missing_empty_digest_constant_blocks_instead_of_allowing(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delattr(pr_review_evidence.review_gate_hash, "EMPTY_DIGEST")

    assert pr_review_evidence.probe_gate(str(repo)) == (None, "diff-hash")
