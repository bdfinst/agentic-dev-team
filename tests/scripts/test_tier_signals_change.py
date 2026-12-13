"""tests/scripts/test_tier_signals_change.py — change-based before-dispatch signals."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from _audit_git_repo import clean_env

from _repo_root import REPO_ROOT

SCRIPT = REPO_ROOT / "plugins" / "dev-team" / "scripts" / "escalate_tier.py"
LIB = REPO_ROOT / "plugins" / "dev-team" / "scripts" / "lib"
sys.path.insert(0, str(LIB))

import tier_log
from tier_signals import change_signals, contract

FILES_N = change_signals.FILES_N
LINES_N = change_signals.LINES_N
CHURN_N = change_signals.CHURN_N
FIX_N = change_signals.FIX_N
WINDOW_DAYS = change_signals.WINDOW_DAYS
DAY = 86400
RUN_ID = "run-1"


def git_env(ceiling: Path | None = None) -> dict[str, str]:
    """The environment without GIT_* (a hook's GIT_DIR redirects git), with no user or system git config."""
    env = clean_env()
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_SYSTEM"] = os.devnull
    if ceiling is not None:
        env["GIT_CEILING_DIRECTORIES"] = str(ceiling)
    return env


@pytest.fixture(autouse=True)
def hermetic_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the in-process git calls of `change_signals` see the same environment as `decide`."""
    for key in [k for k in os.environ if k.startswith("GIT_")]:
        monkeypatch.delenv(key)
    for key, value in git_env(tmp_path.parent).items():
        if key.startswith("GIT_"):
            monkeypatch.setenv(key, value)


def test_thresholds_are_pinned() -> None:
    # Retuning a threshold must update the plan (tier escalation slice) and this test.
    assert (FILES_N, LINES_N, CHURN_N, FIX_N, WINDOW_DAYS) == (50, 8000, 5, 3, 90)


def numstat(files: int, lines: int, renames: int = 0) -> str:
    """`files` rows totalling `lines` lines (added + deleted), the last `renames` pure renames."""
    deleted = lines // 2
    rows = [f"{lines - deleted}\t{deleted}\tsrc/file0.py"]
    rows += [f"0\t0\tsrc/file{n}.py" for n in range(1, files - renames)]
    rows += [f"0\t0\told/r{n}.py => new/r{n}.py" for n in range(renames)]
    return "\n".join(rows) + "\n"


def decide(
    tmp_path: Path,
    numstat_text: str | None = None,
    dispatch_kind: str = "review",
    *,
    scope_files: tuple[str, ...] = (),
    risk_text: str | None = None,
    repo_files: dict[str, str] | None = None,
    model: str = "sonnet",
    cwd: Path | None = None,
) -> dict:
    agents = tmp_path / "agents"
    evidence = tmp_path / "evidence"
    root = tmp_path / "repo"
    for directory in (agents, evidence, root):
        directory.mkdir()
    (agents / "worker.md").write_text(
        f"---\nname: worker\nmodel: {model}\n---\nbody\n", encoding="utf-8"
    )
    if numstat_text is not None:
        (evidence / "numstat.txt").write_text(numstat_text, encoding="utf-8")
    if risk_text is not None:
        (evidence / "risk.json").write_text(risk_text, encoding="utf-8")
    for relative, text in (repo_files or {}).items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    env = git_env(tmp_path.parent)
    env["DEV_TEAM_TIER_ESCALATION"] = "on"
    env["DEV_TEAM_AGENTS_DIR"] = str(agents)
    env.pop("DEV_TEAM_TIER_SIGNALS_DIR", None)
    done = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "decide",
            "--root",
            str(root),
            "--run-id",
            RUN_ID,
            "--agent",
            "worker",
            "--skill",
            "code-review",
            "--task-type",
            "worker:code-review",
            "--dispatch-kind",
            dispatch_kind,
            "--evidence-dir",
            str(evidence),
            *[arg for path in scope_files for arg in ("--scope-file", path)],
        ],
        capture_output=True,
        text=True,
        env=env,
        cwd=cwd or root,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def fired(output: dict, signal_id: str = "large-change") -> bool:
    return any(s["id"] == signal_id for s in output["signals"])


def evidence_of(output: dict, signal_id: str) -> str:
    return next(s["evidence"] for s in output["signals"] if s["id"] == signal_id)


@pytest.mark.parametrize("renames", [0, 5], ids=["plain", "with-renames"])
@pytest.mark.parametrize(
    ("files", "lines", "fires"),
    [
        (FILES_N, LINES_N, False),
        (FILES_N + 1, 1, True),
        (2, LINES_N + 1, True),
    ],
    ids=["at-thresholds", "files-over", "lines-over"],
)
def test_large_change_fires_only_past_a_threshold(
    tmp_path: Path, files: int, lines: int, fires: bool, renames: int
) -> None:
    output = decide(tmp_path, numstat(files, lines, renames=min(renames, files - 1)))
    assert fired(output) is fires
    assert output["dispatch"] == ("opus" if fires else "sonnet")


def test_large_change_ignores_build_dispatches(tmp_path: Path) -> None:
    output = decide(tmp_path, numstat(FILES_N + 1, LINES_N + 1), dispatch_kind="build")
    assert not fired(output)
    assert output["dispatch"] == "sonnet"


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "garbage\n",
        "x\ty\tfile.py\n",
        "1\t2\n",
        "5\t5\t\n",
        "\u00b2\t1\tf.py\n",
    ],
    ids=[
        "missing",
        "empty",
        "no-tabs",
        "non-numeric",
        "two-fields",
        "empty-path",
        "non-ascii-digit",
    ],
)
def test_large_change_stays_silent_on_missing_or_unparseable_numstat(
    tmp_path: Path, text: str | None
) -> None:
    output = decide(tmp_path, text)
    assert not fired(output)
    assert output["dispatch"] == "sonnet"


def test_numstat_counts_added_plus_deleted_and_binary_as_a_file_without_lines() -> None:
    text = "3\t4\ta.py\n-\t-\tlogo.png\n0\t0\told/x.py => new/x.py\n"
    assert change_signals.parse_numstat(text) == (3, 7)


def test_numstat_rejects_a_non_ascii_digit_count_without_raising() -> None:
    assert change_signals.parse_numstat("\u00b2\t1\tf.py\n") is None


# --- change-risk: saved get_risk output ---------------------------------------

HOT = CHURN_N + 1


def risk_decide(tmp_path: Path, risk: object, scope: tuple[str, ...] = ("src/a.py",)):
    return decide(tmp_path, risk_text=json.dumps(risk), scope_files=scope)


def test_change_risk_fires_on_a_scope_file_above_churn_and_names_it(
    tmp_path: Path,
) -> None:
    risk = {"src/a.py": {"churn": HOT}, "src/unrelated.py": {"churn": 99}}
    output = risk_decide(tmp_path, risk)
    assert fired(output, "change-risk")
    assert "src/a.py" in evidence_of(output, "change-risk")
    assert "unrelated" not in evidence_of(output, "change-risk")
    assert output["dispatch"] == "opus"


def test_change_risk_ignores_a_hot_file_outside_the_scope(tmp_path: Path) -> None:
    output = risk_decide(tmp_path, {"src/other.py": {"churn": 99}})
    assert not fired(output, "change-risk")


@pytest.mark.parametrize("count", [CHURN_N, float(CHURN_N)], ids=["int", "float"])
def test_change_risk_does_not_fire_at_the_churn_limit(
    tmp_path: Path, count: float
) -> None:
    output = risk_decide(tmp_path, {"src/a.py": {"churn": count}})
    assert not fired(output, "change-risk")
    assert output["dispatch"] == "sonnet"


@pytest.mark.parametrize(
    "risk",
    [
        {"src/a.py": HOT},
        {"src/a.py": {"commits_90d": HOT}},
        {"src/a.py": float(HOT)},
        [{"path": "src/a.py", "churn": CHURN_N + 0.5}],
        [{"path": "src/a.py", "churn": HOT}],
        [{"path": "./src/a.py", "commits_90d": HOT}],
        {"files": [{"path": "src/a.py", "churn": HOT}]},
        {"files": {"src/a.py": {"churn": HOT}}},
    ],
    ids=[
        "path-to-int",
        "commits-90d",
        "float",
        "float-just-over",
        "list",
        "dot-slash",
        "wrapped-list",
        "wrapped-map",
    ],
)
def test_change_risk_accepts_each_documented_risk_shape(
    tmp_path: Path, risk: object
) -> None:
    assert fired(risk_decide(tmp_path, risk), "change-risk")


@pytest.mark.parametrize(
    "risk_text",
    ["42", '"text"', "null", '{"src/a.py": "9"}', '{"src/a.py": true}'],
    ids=["number", "string", "null", "string-count", "bool-count"],
)
def test_change_risk_treats_a_wrong_shaped_risk_file_as_no_fire_and_skips_the_fallback(
    tmp_path: Path, risk_text: str
) -> None:
    output = decide(
        tmp_path,
        risk_text=risk_text,
        scope_files=("src/a.py",),
        repo_files={"CODEOWNERS": "src/ @team\n"},
    )
    assert not fired(output, "change-risk")
    assert output["dispatch"] == "sonnet"


@pytest.mark.parametrize("risk_text", ["", "not json"], ids=["empty", "garbage"])
def test_change_risk_treats_an_unparseable_risk_file_as_no_fire_and_skips_the_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, risk_text: str
) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "CODEOWNERS").write_text("src/ @team\n", encoding="utf-8")
    monkeypatch.chdir(plain)
    ctx = ctx_for(tmp_path, "src/a.py")
    (ctx.evidence_dir / "risk.json").write_text(risk_text, encoding="utf-8")
    assert change_signals.change_risk(ctx) is None


def test_change_risk_skips_a_bad_entry_but_keeps_the_good_ones(tmp_path: Path) -> None:
    risk = [
        {"churn": 99},
        {"path": "src/a.py"},
        "junk",
        {"path": "src/a.py", "churn": HOT},
    ]
    assert fired(risk_decide(tmp_path, risk), "change-risk")


def test_change_risk_fires_for_build_dispatches_too(tmp_path: Path) -> None:
    output = decide(
        tmp_path,
        dispatch_kind="build",
        risk_text=json.dumps({"src/a.py": HOT}),
        scope_files=("src/a.py",),
    )
    assert fired(output, "change-risk")


# --- change-risk: CODEOWNERS fallback through the CLI --------------------------


@pytest.mark.parametrize(
    ("relative", "text", "scope", "fires"),
    [
        ("CODEOWNERS", "src/ @team\n", "src/a.py", True),
        (".github/CODEOWNERS", "src/ @team\n", "src/a.py", True),
        ("docs/CODEOWNERS", "src/ @team\n", "src/a.py", True),
        (".github/CODEOWNERS", "* @team\n", "src/a.py", False),
        (".github/CODEOWNERS", "/* @team\n", "src/a.py", False),
        (".github/CODEOWNERS", "** @team\n", "src/a.py", False),
        (".github/CODEOWNERS", "/** @team\n", "src/a.py", False),
        (".github/CODEOWNERS", "**/* @team\n", "src/a.py", False),
        (".github/CODEOWNERS", "* @team\n/other/ @x\n", "src/a.py", False),
        (".github/CODEOWNERS", "* @team\nsrc/ @x\n", "src/a.py", True),
        (".github/CODEOWNERS", "src/\n", "src/a.py", False),
        (".github/CODEOWNERS", "# src/ @team\n", "src/a.py", False),
    ],
    ids=[
        "root",
        "dot-github",
        "docs",
        "catch-all",
        "root-glob-catch-all",
        "double-star-catch-all",
        "slash-double-star-catch-all",
        "double-star-slash-star-catch-all",
        "catch-all-plus-unrelated",
        "catch-all-plus-specific",
        "pattern-without-owner",
        "commented-out",
    ],
)
def test_change_risk_fallback_counts_only_non_catch_all_codeowners_matches(
    tmp_path: Path, relative: str, text: str, scope: str, fires: bool
) -> None:
    output = decide(tmp_path, scope_files=(scope,), repo_files={relative: text})
    assert fired(output, "change-risk") is fires
    assert output["dispatch"] == ("opus" if fires else "sonnet")


def test_change_risk_reads_codeowners_in_github_order(tmp_path: Path) -> None:
    output = decide(
        tmp_path,
        scope_files=("src/a.py",),
        repo_files={
            ".github/CODEOWNERS": "src/ @team\n",
            "CODEOWNERS": "lib/ @team\n",
            "docs/CODEOWNERS": "lib/ @team\n",
        },
    )
    assert fired(output, "change-risk")


def test_change_risk_reads_only_the_first_codeowners_file_found(tmp_path: Path) -> None:
    output = decide(
        tmp_path,
        scope_files=("src/a.py",),
        repo_files={
            ".github/CODEOWNERS": "* @team\n",
            "CODEOWNERS": "src/ @team\n",
        },
    )
    assert not fired(output, "change-risk")
    assert output["dispatch"] == "sonnet"


def test_change_risk_does_not_fire_without_codeowners_or_git_and_exits_zero(
    tmp_path: Path,
) -> None:
    output = decide(tmp_path, scope_files=("src/a.py",))
    assert not fired(output, "change-risk")
    assert output["dispatch"] == "sonnet"


def test_decide_reads_codeowners_from_root_when_cwd_is_elsewhere(
    tmp_path: Path,
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    output = decide(
        tmp_path,
        scope_files=("src/a.py",),
        repo_files={"CODEOWNERS": "src/ @team\n"},
        cwd=elsewhere,
    )
    assert fired(output, "change-risk")


def test_change_risk_without_scope_files_does_not_fire(tmp_path: Path) -> None:
    output = decide(tmp_path, repo_files={"CODEOWNERS": "src/ @team\n"})
    assert not fired(output, "change-risk")


# --- change-risk: git log fallback with an injected clock ----------------------

NOW = 1_800_000_000.0  # fixed clock; commits are dated relative to it


def git(repo: Path, *args: str, when: float | None = None) -> None:
    env = git_env()
    if when is not None:
        stamp = f"{int(when)} +0000"
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = stamp
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=repo,
        env=env,
        check=True,
        capture_output=True,
    )


def commit(repo: Path, path: str, subject: str, when: float) -> None:
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as handle:
        handle.write(f"{subject}\n")
    git(repo, "add", path)
    git(repo, "commit", "-m", subject, when=when)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    monkeypatch.chdir(root)
    return root


def ctx_for(tmp_path: Path, *scope: str, clock: Callable[[], float] = lambda: NOW):
    evidence = tmp_path / "evidence"
    evidence.mkdir(exist_ok=True)
    return contract.Ctx(
        agent="worker",
        skill="code-review",
        task_type="worker:code-review",
        dispatch_kind="review",
        scope_files=scope,
        run_id=RUN_ID,
        start="sonnet",
        failed_attempt_tier=None,
        evidence_dir=evidence,
        clock=clock,
    )


def commits_in_window(
    repo: Path, path: str, count: int, subject: str = "feat: x"
) -> None:
    for n in range(count):
        commit(repo, path, f"{subject} {n}", NOW - (n + 1) * DAY)


def test_git_fallback_fires_when_commits_in_the_window_exceed_churn(
    repo: Path, tmp_path: Path
) -> None:
    commits_in_window(repo, "src/a.py", CHURN_N + 1)
    result = change_signals.change_risk(ctx_for(tmp_path, "src/a.py"))
    assert result is not None
    assert "src/a.py" in result.evidence
    assert result.kind == contract.KIND_STEP
    assert result.base == contract.BASE_START


def test_git_fallback_does_not_fire_at_the_churn_limit(
    repo: Path, tmp_path: Path
) -> None:
    commits_in_window(repo, "src/a.py", CHURN_N)
    assert change_signals.change_risk(ctx_for(tmp_path, "src/a.py")) is None


@pytest.mark.parametrize("subject", ["fix(core): bug", "Fix: bug", "FIX: bug"])
def test_git_fallback_fires_when_fix_commits_exceed_the_fix_limit(
    repo: Path, tmp_path: Path, subject: str
) -> None:
    commits_in_window(repo, "src/a.py", FIX_N + 1, subject=subject)
    result = change_signals.change_risk(ctx_for(tmp_path, "src/a.py"))
    assert result is not None
    assert "fix" in result.evidence


def test_git_fallback_does_not_fire_at_the_fix_limit(
    repo: Path, tmp_path: Path
) -> None:
    commits_in_window(repo, "src/a.py", FIX_N, subject="Fix: bug")
    assert change_signals.change_risk(ctx_for(tmp_path, "src/a.py")) is None


def test_git_fallback_does_not_count_subjects_that_only_start_with_fix_letters(
    repo: Path, tmp_path: Path
) -> None:
    commits_in_window(repo, "src/a.py", FIX_N + 1, subject="fixture: data")
    assert change_signals.change_risk(ctx_for(tmp_path, "src/a.py")) is None


@pytest.mark.parametrize(
    ("offset", "counted"),
    [(0, True), (-1, False), (-3600, False)],
    ids=["on-the-edge", "one-second-before", "an-hour-before"],
)
def test_git_fallback_counts_commits_from_the_window_edge_inward(
    repo: Path, tmp_path: Path, offset: int, counted: bool
) -> None:
    for n in range(CHURN_N + 1):
        commit(repo, "src/a.py", f"feat: edge {n}", NOW - WINDOW_DAYS * DAY + offset)
    result = change_signals.change_risk(ctx_for(tmp_path, "src/a.py"))
    assert (result is not None) is counted


def test_git_fallback_ignores_commits_dated_after_the_clock(
    repo: Path, tmp_path: Path
) -> None:
    for n in range(CHURN_N + 1):
        commit(repo, "src/a.py", f"feat: future {n}", NOW + (n + 1) * DAY)
    assert change_signals.change_risk(ctx_for(tmp_path, "src/a.py")) is None


def test_git_fallback_counts_in_window_commits_when_the_clock_has_a_fraction(
    repo: Path, tmp_path: Path
) -> None:
    commits_in_window(repo, "src/a.py", CHURN_N + 1)
    fractional = lambda: NOW + 0.5
    result = change_signals.change_risk(ctx_for(tmp_path, "src/a.py", clock=fractional))
    assert result is not None
    assert "src/a.py" in result.evidence
    assert result.kind == contract.KIND_STEP


@pytest.mark.parametrize(
    "failure",
    [FileNotFoundError("git"), subprocess.TimeoutExpired("git", 30)],
    ids=["git-missing", "git-timeout"],
)
def test_git_fallback_does_not_fire_when_git_cannot_run(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    commits_in_window(repo, "src/a.py", CHURN_N + 1)

    def broken(*args: object, **kwargs: object) -> None:
        raise failure

    monkeypatch.setattr(change_signals.subprocess, "run", broken)
    assert change_signals.change_risk(ctx_for(tmp_path, "src/a.py")) is None


def test_git_fallback_measures_the_window_from_the_injected_clock(
    repo: Path, tmp_path: Path
) -> None:
    commits_in_window(repo, "src/a.py", CHURN_N + 1)
    later = lambda: NOW + (WINDOW_DAYS + 1) * DAY
    assert (
        change_signals.change_risk(ctx_for(tmp_path, "src/a.py", clock=later)) is None
    )


def test_git_fallback_counts_only_the_scope_files(repo: Path, tmp_path: Path) -> None:
    commits_in_window(repo, "src/busy.py", CHURN_N + 1)
    commit(repo, "src/quiet.py", "feat: once", NOW - DAY)
    assert change_signals.change_risk(ctx_for(tmp_path, "src/quiet.py")) is None


def test_git_fallback_is_skipped_when_a_risk_file_exists(
    repo: Path, tmp_path: Path
) -> None:
    commits_in_window(repo, "src/a.py", CHURN_N + 1)
    ctx = ctx_for(tmp_path, "src/a.py")
    (ctx.evidence_dir / "risk.json").write_text('{"src/a.py": 1}', encoding="utf-8")
    assert change_signals.change_risk(ctx) is None


def test_git_fallback_counts_commits_whose_subject_is_not_valid_utf8(
    repo: Path, tmp_path: Path
) -> None:
    git(repo, "config", "i18n.commitEncoding", "latin1")
    message = tmp_path / "message.txt"
    for n in range(CHURN_N + 1):
        message.write_bytes(b"feat: caf\xe9 %d\n" % n)
        target = repo / "src" / "a.py"
        target.parent.mkdir(exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            handle.write(f"{n}\n")
        git(repo, "add", "src/a.py")
        git(repo, "commit", "-F", str(message), when=NOW - (n + 1) * DAY)
    result = change_signals.change_risk(ctx_for(tmp_path, "src/a.py"))
    assert result is not None
    assert "src/a.py" in result.evidence
    assert result.kind == contract.KIND_STEP


def test_codeowners_fallback_fires_in_a_git_repo_without_history(
    repo: Path, tmp_path: Path
) -> None:
    (repo / "CODEOWNERS").write_text("src/ @team\n", encoding="utf-8")
    result = change_signals.change_risk(ctx_for(tmp_path, "src/a.py"))
    assert result is not None
    assert "CODEOWNERS" in result.evidence


def test_change_risk_fallback_in_a_non_git_directory_does_not_fire(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    monkeypatch.chdir(plain)
    assert change_signals.change_risk(ctx_for(tmp_path, "src/a.py")) is None


# --- security-path ---------------------------------------------------------------


def security_decide(tmp_path: Path, *scope: str, **kwargs):
    return decide(tmp_path, scope_files=scope, **kwargs)


@pytest.mark.parametrize(
    "path",
    [
        "src/auth/handler.py",
        "auth/handler.py",
        "src/user_auth.py",
        "src/auth.py",
        "web/jwt-utils.ts",
        "lib/crypto/aes.py",
        "config/secrets/prod.yml",
        "src/oauth_client.py",
        "app/login.py",
        "./src/permissions/check.py",
        "src/user_auth_store.py",
        "src/local.auth.ts",
        "src/get_password_hash.py",
        "src/Auth.py",
        "Auth/handler.py",
    ],
)
def test_security_path_default_globs_floor_a_sonnet_agent_at_opus(
    tmp_path: Path, path: str
) -> None:
    output = security_decide(tmp_path, path)
    assert fired(output, "security-path")
    assert output["dispatch"] == "opus"
    assert path.removeprefix("./") in evidence_of(output, "security-path")


@pytest.mark.parametrize(
    "path",
    [
        "src/author_list.py",
        "src/tokenizer.py",
        "lib/oracle.py",
        "src/possession.py",
        "src/authentication/x.py",
        "src/credentials/x.py",
    ],
)
def test_security_path_does_not_match_a_security_word_inside_a_longer_word(
    tmp_path: Path, path: str
) -> None:
    output = security_decide(tmp_path, path)
    assert not fired(output, "security-path")
    assert output["dispatch"] == "sonnet"


def test_security_path_does_not_fire_for_scope_files_matching_no_rule(
    tmp_path: Path,
) -> None:
    output = security_decide(tmp_path, "src/cart.py", "docs/readme.md")
    assert not fired(output, "security-path")
    assert output["dispatch"] == "sonnet"


def test_security_path_without_scope_files_does_not_fire(tmp_path: Path) -> None:
    assert not fired(security_decide(tmp_path), "security-path")


@pytest.mark.parametrize(
    "review_context",
    [
        "Security paths: src/billing/, lib/payments/**\n",
        "## Security paths\n\n- src/billing/\n- lib/payments/**\n\n## Other\n",
        "**Security paths:** `src/billing/`, `lib/payments/**`\n",
        "- Security paths: lib/payments/**, src/billing/ - money handling\n",
        "# Context\nintro text\nSecurity paths:\n* src/billing/\n* lib/payments/**\n",
        "SECURITY PATHS: src/billing/\nsecurity paths: lib/payments/**\n",
        "Security paths:\n- `src/billing/` - money\n- `lib/payments/**` - cards\n",
    ],
    ids=[
        "inline",
        "heading-bullets",
        "bold-label",
        "bullet-label",
        "label-bullets",
        "case",
        "backticks-with-descriptions",
    ],
)
@pytest.mark.parametrize("scope", ["src/billing/invoice.py", "lib/payments/x.py"])
def test_security_path_fires_on_a_review_context_security_path(
    tmp_path: Path, review_context: str, scope: str
) -> None:
    output = security_decide(
        tmp_path,
        scope,
        repo_files={"REVIEW-CONTEXT.md": review_context},
    )
    assert fired(output, "security-path")
    assert "REVIEW-CONTEXT.md" in evidence_of(output, "security-path")
    assert output["dispatch"] == "opus"


@pytest.mark.parametrize("path", ["money/x.py", "cards/x.py"])
def test_security_path_does_not_treat_a_bullet_description_as_a_glob(
    tmp_path: Path, path: str
) -> None:
    review_context = (
        "Security paths:\n- `src/billing/` - money\n- `lib/payments/**` - cards\n"
    )
    output = security_decide(
        tmp_path, path, repo_files={"REVIEW-CONTEXT.md": review_context}
    )
    assert not fired(output, "security-path")


@pytest.mark.parametrize("path", ["lib/payments/x.py", "lib/notes/x.py"])
def test_security_path_ignores_review_context_text_outside_the_security_list(
    tmp_path: Path, path: str
) -> None:
    review_context = (
        "Security paths:\n- src/billing/\n\nPayments live in lib/payments/.\n"
        "- lib/payments/\n## Notes\n- lib/notes/\n"
    )
    output = security_decide(
        tmp_path, path, repo_files={"REVIEW-CONTEXT.md": review_context}
    )
    assert not fired(output, "security-path")


def test_decide_reads_review_context_from_root_when_cwd_is_elsewhere(
    tmp_path: Path,
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    output = security_decide(
        tmp_path,
        "src/billing/invoice.py",
        repo_files={"REVIEW-CONTEXT.md": "Security paths: src/billing/\n"},
        cwd=elsewhere,
    )
    assert "REVIEW-CONTEXT.md" in evidence_of(output, "security-path")
    assert output["dispatch"] == "opus"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Security paths:\n- `src/auth/` — login, logout and sessions\n",
            ["src/auth/"],
        ),
        ("Security paths:\n- src/a/, src/b/\n", ["src/a/", "src/b/"]),
        ("Security paths:\n- `src/a/`, `src/b/`\n", ["src/a/", "src/b/"]),
        ("Security paths: src/a/, src/b/ - money\n", ["src/a/", "src/b/"]),
        (
            "Security paths:\n- `src/a/` - money\n- `lib/b/**` - cards\n",
            ["src/a/", "lib/b/**"],
        ),
    ],
    ids=[
        "bullet-with-description",
        "bullet-list",
        "bullet-backticks",
        "same-line",
        "two-described-bullets",
    ],
)
def test_read_security_paths_splits_commas_only_in_description_free_bullets(
    tmp_path: Path, text: str, expected: list[str]
) -> None:
    (tmp_path / "REVIEW-CONTEXT.md").write_text(text, encoding="utf-8")
    assert change_signals.read_security_paths(tmp_path) == expected


def test_security_path_defaults_still_apply_when_review_context_lists_other_paths(
    tmp_path: Path,
) -> None:
    output = security_decide(
        tmp_path,
        "src/auth/handler.py",
        repo_files={"REVIEW-CONTEXT.md": "Security paths: src/billing/\n"},
    )
    assert "default security words" in evidence_of(output, "security-path")
    assert output["dispatch"] == "opus"


@pytest.mark.parametrize(
    "repo_files",
    [None, {"REVIEW-CONTEXT.md": ""}, {"REVIEW-CONTEXT.md": "No such list here\n"}],
    ids=["missing-file", "empty-file", "no-security-paths-entry"],
)
def test_security_path_without_a_review_context_list_uses_only_the_defaults(
    tmp_path: Path, repo_files: dict[str, str] | None
) -> None:
    output = security_decide(
        tmp_path,
        "src/billing/invoice.py",
        "src/auth/handler.py",
        repo_files=repo_files,
    )
    assert "src/auth/handler.py" in evidence_of(output, "security-path")
    assert "billing" not in evidence_of(output, "security-path")
    assert output["dispatch"] == "opus"


@pytest.mark.parametrize("declared", ["inherit", "claude-sonnet-4-5-20250929"])
def test_security_path_is_logged_but_never_changes_a_non_escalatable_agent(
    tmp_path: Path, declared: str
) -> None:
    output = security_decide(tmp_path, "src/auth/handler.py", model=declared)
    assert output["dispatch"] == output["start"] == declared
    assert output["escalatable"] is False
    [row] = tier_log.read_rows(tmp_path / "repo", tier_log.KIND_DECISION)
    assert [(s["id"], s["ignored"]) for s in row["signals"]] == [
        ("security-path", True)
    ]


# --- codeowners_match -----------------------------------------------------------


@pytest.mark.parametrize(
    ("pattern", "path", "expected"),
    [
        ("*.py", "a.py", True),
        ("*.py", "src/deep/a.py", True),
        ("*.py", "a.js", False),
        ("a.py", "src/a.py", True),
        ("/a.py", "a.py", True),
        ("/a.py", "src/a.py", False),
        ("src/", "src/a.py", True),
        ("src/", "src/deep/a.py", True),
        ("src/", "lib/src/a.py", True),
        ("/src/", "lib/src/a.py", False),
        ("src/", "src", False),
        ("src", "src/a.py", True),
        ("src/*.py", "src/a.py", True),
        ("src/*.py", "src/sub/a.py", False),
        ("src/*.py", "lib/src/a.py", False),
        ("docs/**", "docs/a/b.md", True),
        ("docs/**", "docs", False),
        ("**/auth/**", "src/auth/login.py", True),
        ("**/auth/**", "auth/login.py", True),
        ("**/auth/**", "src/authz/login.py", False),
        ("src/**/a.py", "src/a.py", True),
        ("src/**/a.py", "src/x/y/a.py", True),
        ("?.py", "a.py", True),
        ("?.py", "ab.py", False),
        ("*", "src/a.py", True),
        ("a.b", "axb", False),
        ("", "a.py", False),
        ("/", "a.py", False),
    ],
)
def test_codeowners_match_follows_gitignore_style_globs(
    pattern: str, path: str, expected: bool
) -> None:
    assert change_signals.codeowners_match([pattern], path) is expected


@pytest.mark.parametrize(
    "pattern",
    ["*a" * 20 + "*b", "*a" * 6 + "*b", "**/" * 12 + "*a*a*a*b", "?*" * 20 + "b"],
    ids=["twenty-stars", "six-stars", "many-double-stars", "question-stars"],
)
def test_codeowners_match_stays_fast_on_patterns_with_many_wildcards(
    pattern: str,
) -> None:
    started = time.monotonic()
    assert not change_signals.codeowners_match([pattern], "a" * 200)
    assert time.monotonic() - started < 2


def test_codeowners_match_still_matches_wildcard_heavy_patterns() -> None:
    assert change_signals.codeowners_match(["*a*a*a*b"], "xaxaxaxb")
    assert change_signals.codeowners_match(["***.py"], "src/a.py")
    assert not change_signals.codeowners_match(["*a*a*a*b"], "xaxaxax")


def test_codeowners_match_is_true_when_any_pattern_matches() -> None:
    assert change_signals.codeowners_match(["lib/", "src/"], "src/a.py")
    assert not change_signals.codeowners_match(["lib/", "docs/"], "src/a.py")
    assert not change_signals.codeowners_match([], "src/a.py")


def test_codeowners_match_ignores_a_leading_dot_slash_on_the_path() -> None:
    assert change_signals.codeowners_match(["/src/"], "./src/a.py")
