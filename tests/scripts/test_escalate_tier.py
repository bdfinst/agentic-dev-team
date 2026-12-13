"""tests/scripts/test_escalate_tier.py — tier ladder, signal contract, tier log, CLI."""

from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

LIB = REPO_ROOT / "plugins" / "dev-team" / "scripts" / "lib"
SCRIPTS = LIB.parent
HOOKS = REPO_ROOT / "plugins" / "dev-team" / "hooks"
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HOOKS))

import escalate_tier
import tier_attempts
import tier_dispatch_recorder
import tier_ladder
import tier_log
from tier_signals import contract

HAIKU, SONNET, OPUS = tier_ladder.LADDER


@pytest.mark.parametrize(
    ("start", "expected"),
    [(HAIKU, SONNET), (SONNET, OPUS), (OPUS, OPUS)],
    ids=["haiku-to-sonnet", "sonnet-to-opus", "opus-capped"],
)
def test_raise_one_moves_one_step_and_caps_at_opus(start: str, expected: str) -> None:
    assert tier_ladder.raise_one(start) == expected


@pytest.mark.parametrize(
    ("start", "floor", "expected"),
    [
        (SONNET, OPUS, OPUS),
        (HAIKU, OPUS, OPUS),
        (OPUS, SONNET, OPUS),
        (SONNET, SONNET, SONNET),
    ],
    ids=["floor-above-start", "floor-jumps-two", "floor-below-start", "floor-equal"],
)
def test_floor_to_sets_a_tier_and_never_lowers(
    start: str, floor: str, expected: str
) -> None:
    assert tier_ladder.floor_to(start, floor) == expected


@pytest.mark.parametrize("operation", ["raise_one", "floor_to"])
def test_ladder_operations_reject_a_tier_off_the_ladder(operation: str) -> None:
    args = ("inherit", OPUS) if operation == "floor_to" else ("inherit",)
    with pytest.raises(ValueError):
        getattr(tier_ladder, operation)(*args)


@pytest.mark.parametrize(
    ("declared", "escalatable"),
    [
        (HAIKU, True),
        (SONNET, True),
        (OPUS, True),
        ("inherit", False),
        ("claude-opus-4-5", False),
        ("claude-sonnet-4-5-20250929", False),
    ],
)
def test_only_ladder_tiers_are_escalatable(declared: str, escalatable: bool) -> None:
    agent = f"---\nname: x\nmodel: {declared}\neffort: high\n---\nbody\n"
    model = tier_ladder.parse_agent_model(agent)
    assert (model.declared, model.escalatable) == (declared, escalatable)


@pytest.mark.parametrize("quoted", ['"sonnet"', "'sonnet'"])
def test_parse_agent_model_unquotes_the_value(quoted: str) -> None:
    agent = f"---\nmodel: {quoted}\n---\n"
    assert tier_ladder.parse_agent_model(agent).declared == SONNET


@pytest.mark.parametrize(
    "agent",
    [
        "no frontmatter\nmodel: sonnet\n",
        "---\nname: x\n---\nmodel: sonnet\n",
        "---\nname: x\nmodel:\n---\n",
        "",
    ],
    ids=["no-frontmatter", "model-in-body-only", "empty-model", "empty-file"],
)
def test_parse_agent_model_rejects_a_file_without_a_declared_model(agent: str) -> None:
    with pytest.raises(ValueError):
        tier_ladder.parse_agent_model(agent)


def test_every_shipped_agent_declares_a_parsable_model() -> None:
    agents = sorted((REPO_ROOT / "plugins" / "dev-team" / "agents").glob("*.md"))
    assert agents
    for path in agents:
        tier_ladder.parse_agent_model(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "overrides",
    [{"kind": "bogus"}, {"base": "bogus"}],
    ids=["unknown-kind", "unknown-base"],
)
def test_result_rejects_a_kind_or_base_outside_the_contract(overrides: dict) -> None:
    fields = {
        "id": "s",
        "kind": contract.KIND_STEP,
        "base": contract.BASE_START,
        "tier": None,
        "evidence": "e",
    }
    with pytest.raises(ValueError):
        contract.Result(**{**fields, **overrides})


def _decision_row(**overrides: object) -> dict:
    row = {
        "ts": "2026-12-12T10:00:00Z",
        "run_id": "run-1",
        "task_type": "software-engineer:build",
        "dispatch_key": "run-1:software-engineer:1",
        "agent": "software-engineer",
        "start_tier": SONNET,
        "dispatch_tier": OPUS,
        "failed_attempt_tier": None,
        "escalatable": True,
        "mode": "on",
        "verdict": "ok",
        "signals": [
            {
                "id": "security-path",
                "kind": "floor",
                "evidence": "auth/login.py",
                "shadow": False,
                "ignored": False,
            }
        ],
        "signal_errors": [{"id": "large-change", "error": "numstat.txt missing"}],
    }
    return {**row, **overrides}


def _outcome_row(**overrides: object) -> dict:
    row = {
        "ts": "2026-12-12T10:05:00Z",
        "run_id": "run-1",
        "task_type": "software-engineer:build",
        "tier": OPUS,
        "result": "pass",
    }
    return {**row, **overrides}


def _recorder_row(**overrides: object) -> dict:
    row = {
        "dispatch_key": "run-1:software-engineer:1",
        "failed_calls": 2,
        "edits_by_file": {"a.py": 4},
        "no_change_turns": 1,
    }
    return {**row, **overrides}


ROW_KINDS = [
    pytest.param(_decision_row, "decision", id="decision"),
    pytest.param(_outcome_row, "outcome", id="outcome"),
    pytest.param(_recorder_row, "recorder", id="recorder"),
]


@pytest.mark.parametrize(("make_row", "kind"), ROW_KINDS)
def test_a_row_round_trips_and_is_typed_by_its_keys(
    tmp_path: Path, make_row, kind: str
) -> None:
    row = make_row()
    tier_log.append_row(tmp_path, row)
    assert tier_log.read_rows(tmp_path) == [row]
    assert tier_log.row_kind(row) == kind


def test_rows_land_in_the_metrics_log_one_json_object_per_line(tmp_path: Path) -> None:
    tier_log.append_row(tmp_path, _decision_row())
    tier_log.append_row(tmp_path, _outcome_row())
    log = tmp_path / ".claude" / "metrics" / "model-tiers.jsonl"
    lines = log.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line) for line in lines] == [_decision_row(), _outcome_row()]


def test_read_rows_filters_by_kind_and_keeps_append_order(tmp_path: Path) -> None:
    first, second = _outcome_row(tier=SONNET), _outcome_row(tier=OPUS)
    for row in (first, _decision_row(), second, _recorder_row()):
        tier_log.append_row(tmp_path, row)
    assert tier_log.read_rows(tmp_path, kind="outcome") == [first, second]


def test_read_rows_of_a_missing_log_is_empty(tmp_path: Path) -> None:
    assert tier_log.read_rows(tmp_path) == []


@pytest.fixture
def no_git_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Hide a surrounding repository and any hook-exported GIT_* from git."""
    for key in [k for k in os.environ if k.startswith("GIT_")]:
        monkeypatch.delenv(key)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))


def test_resolve_root_returns_an_explicit_root_unchanged(tmp_path: Path) -> None:
    assert (
        tier_log.resolve_root(tmp_path / "chosen", cwd=tmp_path) == tmp_path / "chosen"
    )


def test_resolve_root_is_the_git_toplevel_of_a_subdirectory(
    tmp_path: Path, no_git_env: None
) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path / "repo")], check=True)
    (tmp_path / "repo" / "pkg").mkdir()

    resolved = tier_log.resolve_root(cwd=tmp_path / "repo" / "pkg")

    assert resolved.resolve() == (tmp_path / "repo").resolve()


def test_resolve_root_outside_a_repository_is_the_start_directory(
    tmp_path: Path, no_git_env: None
) -> None:
    assert tier_log.resolve_root(cwd=tmp_path) == tmp_path


def test_resolve_root_without_git_installed_is_the_start_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path / "no-bin"))

    assert tier_log.resolve_root(cwd=tmp_path) == tmp_path


def test_record_outcome_without_a_root_or_git_writes_under_the_cwd(
    tmp_path: Path,
) -> None:
    env = {**os.environ, "PATH": str(tmp_path / "no-bin")}

    done = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "record-outcome",
            "--run-id",
            RUN_ID,
            "--task-type",
            "a:b",
            "--tier",
            SONNET,
            "--result",
            "fail",
        ],
        capture_output=True,
        text=True,
        env=env,
        cwd=tmp_path,
        check=False,
    )

    assert done.returncode == 0, done.stderr
    assert len(tier_log.read_rows(tmp_path, tier_log.KIND_OUTCOME)) == 1


def test_read_skips_lines_that_are_not_a_known_row(tmp_path: Path) -> None:
    good_before, good_after = _outcome_row(run_id="a"), _outcome_row(run_id="b")
    tier_log.append_row(tmp_path, good_before)
    log = tmp_path / ".claude" / "metrics" / "model-tiers.jsonl"
    junk = [
        "{not json",
        "[1, 2]",
        '{"ts": "x"}',
        json.dumps({**_outcome_row(), "extra": 1}),
        "",
    ]
    with log.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(junk) + "\n")
    tier_log.append_row(tmp_path, good_after)
    assert tier_log.read_rows(tmp_path) == [good_before, good_after]


@pytest.mark.parametrize(
    "bad_row",
    [
        {k: v for k, v in _outcome_row().items() if k != "tier"},
        {**_outcome_row(), "extra": 1},
        {},
    ],
    ids=["missing-key", "extra-key", "empty"],
)
def test_append_rejects_a_row_that_is_not_exactly_a_known_schema(
    tmp_path: Path, bad_row: dict
) -> None:
    with pytest.raises(ValueError):
        tier_log.append_row(tmp_path, bad_row)
    assert tier_log.read_rows(tmp_path) == []


WRITER_ROWS = 20
ROW_PAYLOAD_BYTES = 8 * io.DEFAULT_BUFFER_SIZE
WRITER_SCRIPT = textwrap.dedent(
    """
    import sys
    sys.path.insert(0, sys.argv[1])
    from pathlib import Path
    import tier_log
    root, writer, count = Path(sys.argv[2]), sys.argv[3], int(sys.argv[4])
    PAYLOAD = int(sys.argv[5])
    for n in range(count):
        tier_log.append_row(root, {
            "ts": str(n), "run_id": writer, "task_type": "a:b",
            "tier": "sonnet" + "x" * PAYLOAD, "result": "pass",
        })
    """
)


def test_two_concurrent_writer_processes_leave_every_row_intact(
    tmp_path: Path,
) -> None:
    writers = ["writer-a", "writer-b"]
    procs = [
        subprocess.Popen(
            [
                sys.executable,
                "-c",
                WRITER_SCRIPT,
                str(LIB),
                str(tmp_path),
                w,
                str(WRITER_ROWS),
                str(ROW_PAYLOAD_BYTES),
            ]
        )
        for w in writers
    ]
    assert [proc.wait(timeout=60) for proc in procs] == [0, 0]
    log = tmp_path / ".claude" / "metrics" / "model-tiers.jsonl"
    lines = log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == len(writers) * WRITER_ROWS
    rows = [json.loads(line) for line in lines]
    for writer in writers:
        mine = [int(r["ts"]) for r in rows if r["run_id"] == writer]
        assert mine == list(range(WRITER_ROWS))


# --- CLI: escalate_tier.py -------------------------------------------------

SCRIPT = REPO_ROOT / "plugins" / "dev-team" / "scripts" / "escalate_tier.py"
FLAG = "DEV_TEAM_TIER_ESCALATION"
EXIT_OK, EXIT_UNREADABLE, EXIT_STOP = 0, 2, 3
RUN_ID = "run-1"
SIGNAL_SOURCE = textwrap.dedent(
    """
    from tier_signals.contract import Result

    def {id}(ctx):
        return Result(id="{id}", kind="{kind}", base="{base}", tier={tier!r}, evidence="{evidence}")

    SIGNALS = [{id}]
    """
)


class Workspace:
    """Temp agents dir, stub signals dir and repo root for one CLI test."""

    def __init__(self, tmp_path: Path) -> None:
        self.root = tmp_path / "repo"
        self.agents = tmp_path / "agents"
        self.signals = tmp_path / "signals"
        for directory in (self.root, self.agents, self.signals):
            directory.mkdir()

    @property
    def log_path(self) -> Path:
        return tier_log.tier_log_path(self.root)

    def agent(self, name: str, model: str) -> str:
        (self.agents / f"{name}.md").write_text(
            f"---\nname: {name}\nmodel: {model}\n---\nbody\n", encoding="utf-8"
        )
        return name

    def signal(
        self,
        signal_id: str,
        *,
        kind: str = contract.KIND_STEP,
        base: str = contract.BASE_START,
        tier: str | None = None,
        evidence: str = "stub evidence",
    ) -> None:
        (self.signals / f"{signal_id}.py").write_text(
            SIGNAL_SOURCE.format(
                id=signal_id, kind=kind, base=base, tier=tier, evidence=evidence
            ),
            encoding="utf-8",
        )

    def signal_module(self, filename: str, source: str) -> None:
        (self.signals / filename).write_text(textwrap.dedent(source), encoding="utf-8")

    def run(
        self,
        *args: str,
        escalation: str | None = "on",
        drop_env: tuple[str, ...] = (),
    ) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if k != FLAG}
        env["DEV_TEAM_AGENTS_DIR"] = str(self.agents)
        env["DEV_TEAM_TIER_SIGNALS_DIR"] = str(self.signals)
        if escalation is not None:
            env[FLAG] = escalation
        for name in drop_env:
            env.pop(name, None)
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            text=True,
            env=env,
            cwd=self.root,
            check=False,
        )

    def decide(
        self,
        agent: str,
        *extra: str,
        escalation: str | None = "on",
        drop_env: tuple[str, ...] = (),
    ) -> subprocess.CompletedProcess:
        return self.run(
            "decide",
            "--root",
            str(self.root),
            "--run-id",
            RUN_ID,
            "--agent",
            agent,
            "--skill",
            "code-review",
            "--task-type",
            f"{agent}:code-review",
            "--dispatch-kind",
            "review",
            *extra,
            escalation=escalation,
            drop_env=drop_env,
        )

    def record(
        self,
        tier: str,
        result: str,
        run_id: str = RUN_ID,
        task_type: str = "a:b",
    ) -> None:
        done = self.run(
            "record-outcome",
            "--root",
            str(self.root),
            "--run-id",
            run_id,
            "--task-type",
            task_type,
            "--tier",
            tier,
            "--result",
            result,
        )
        assert done.returncode == EXIT_OK, done.stderr

    def next_attempt(
        self,
        run_id: str = RUN_ID,
        escalation: str | None = "on",
        task_type: str | None = None,
    ) -> subprocess.CompletedProcess:
        task_args = ["--task-type", task_type] if task_type else []
        return self.run(
            "next-attempt",
            "--root",
            str(self.root),
            "--run-id",
            run_id,
            *task_args,
            escalation=escalation,
        )

    def rows(self, kind: str) -> list[dict]:
        return tier_log.read_rows(self.root, kind)


@pytest.fixture
def ws(tmp_path: Path) -> Workspace:
    return Workspace(tmp_path)


def _out(done: subprocess.CompletedProcess, expected: int = EXIT_OK) -> dict:
    assert done.returncode == expected, done.stderr
    return json.loads(done.stdout)


def test_no_fired_signal_dispatches_the_frontmatter_tier(ws: Workspace) -> None:
    done = ws.decide(ws.agent("eng", SONNET))
    out = _out(done)
    assert (out["dispatch_tier"], out["signals"], out["mode"]) == (SONNET, [], "on")
    [row] = ws.rows(tier_log.KIND_DECISION)
    assert (row["dispatch_tier"], row["signals"], row["verdict"]) == (SONNET, [], "ok")


def test_every_decision_row_carries_the_full_schema_and_a_counted_dispatch_key(
    ws: Workspace,
) -> None:
    agent = ws.agent("eng", SONNET)
    first, second = ws.decide(agent), ws.decide(agent, "--failed-attempt-tier", SONNET)
    assert [_out(first)["dispatch_key"], _out(second)["dispatch_key"]] == [
        f"{RUN_ID}:eng:1",
        f"{RUN_ID}:eng:2",
    ]
    rows = ws.rows(tier_log.KIND_DECISION)
    assert len(rows) == 2
    assert all(set(row) == set(tier_log.DECISION_KEYS) for row in rows)
    assert (
        rows[1]["failed_attempt_tier"] == SONNET
        and rows[0]["failed_attempt_tier"] is None
    )


@pytest.mark.parametrize(
    ("start", "fired", "dispatch"),
    [(HAIKU, 1, SONNET), (HAIKU, 2, OPUS), (SONNET, 3, OPUS)],
    ids=["haiku+1", "haiku+2", "sonnet+3-capped"],
)
def test_each_step_signal_raises_one_tier_capped_at_opus(
    ws: Workspace, start: str, fired: int, dispatch: str
) -> None:
    for n in range(fired):
        ws.signal(f"step_{n}")
    out = _out(ws.decide(ws.agent("eng", start)))
    assert out["dispatch_tier"] == dispatch
    assert [s["id"] for s in out["signals"]] == [f"step_{n}" for n in range(fired)]


def test_a_floor_sets_a_tier_instead_of_a_step(ws: Workspace) -> None:
    ws.signal("security_path", kind=contract.KIND_FLOOR, tier=OPUS)
    assert _out(ws.decide(ws.agent("eng", SONNET)))["dispatch_tier"] == OPUS


def test_a_floor_below_the_frontmatter_tier_never_lowers_the_dispatch(
    ws: Workspace,
) -> None:
    ws.signal("low_floor", kind=contract.KIND_FLOOR, tier=SONNET)
    assert _out(ws.decide(ws.agent("eng", OPUS)))["dispatch_tier"] == OPUS


def test_a_step_and_a_floor_combine_by_maximum_not_by_sum(ws: Workspace) -> None:
    ws.signal("one_up")
    ws.signal("floor_sonnet", kind=contract.KIND_FLOOR, tier=SONNET)
    assert _out(ws.decide(ws.agent("eng", HAIKU)))["dispatch_tier"] == SONNET


def test_a_failed_attempt_base_raises_from_the_failed_tier_not_the_start(
    ws: Workspace,
) -> None:
    ws.signal("retry_up", base=contract.BASE_FAILED_ATTEMPT)
    out = _out(ws.decide(ws.agent("eng", HAIKU), "--failed-attempt-tier", SONNET))
    assert out["dispatch_tier"] == OPUS


def test_the_dispatch_is_the_highest_tier_across_bases(ws: Workspace) -> None:
    ws.signal("start_up_1")
    ws.signal("start_up_2")
    ws.signal("retry_up", base=contract.BASE_FAILED_ATTEMPT)
    out = _out(ws.decide(ws.agent("eng", HAIKU), "--failed-attempt-tier", HAIKU))
    assert out["dispatch_tier"] == OPUS  # start base: haiku+2; retry base: haiku+1


@pytest.mark.parametrize("declared", ["inherit", "claude-opus-4-1-20250805"])
def test_inherit_and_full_model_ids_are_never_changed(
    ws: Workspace, declared: str
) -> None:
    ws.signal("security_path", kind=contract.KIND_FLOOR, tier=OPUS)
    ws.signal("too_big", kind=contract.KIND_STOP)
    out = _out(ws.decide(ws.agent("eng", declared)))
    assert (out["dispatch_tier"], out["start_tier"], out["escalatable"]) == (
        declared,
        declared,
        False,
    )
    assert out["signals"] == []
    [row] = ws.rows(tier_log.KIND_DECISION)
    assert row["verdict"] == "ok"
    assert [(s["id"], s["ignored"]) for s in row["signals"]] == [
        ("security_path", True),
        ("too_big", True),
    ]


@pytest.mark.parametrize(
    ("value", "dispatch", "state"),
    [
        ("on", OPUS, "on"),
        (None, SONNET, "off"),
        ("ON", SONNET, "off"),
        ("1", SONNET, "off"),
    ],
    ids=["on", "unset", "ON", "1"],
)
def test_only_the_exact_value_on_turns_escalation_on(
    ws: Workspace, value: str | None, dispatch: str, state: str
) -> None:
    ws.signal("one_up")
    out = _out(ws.decide(ws.agent("eng", SONNET), escalation=value))
    assert (out["dispatch_tier"], out["mode"]) == (dispatch, state)
    assert len(ws.rows(tier_log.KIND_DECISION)) == 1


def test_off_records_would_have_fired_signals_as_shadow(ws: Workspace) -> None:
    ws.signal("large_change", evidence="12 files")
    out = _out(ws.decide(ws.agent("eng", SONNET), escalation=None))
    assert (out["dispatch_tier"], out["start_tier"]) == (SONNET, SONNET)
    [row] = ws.rows(tier_log.KIND_DECISION)
    [logged] = row["signals"]
    assert (logged["id"], logged["shadow"], logged["ignored"]) == (
        "large_change",
        True,
        False,
    )


def test_on_records_applied_signals_as_neither_shadow_nor_ignored(
    ws: Workspace,
) -> None:
    ws.signal("large_change")
    ws.decide(ws.agent("eng", SONNET))
    [logged] = ws.rows(tier_log.KIND_DECISION)[0]["signals"]
    assert (logged["shadow"], logged["ignored"]) == (False, False)


def test_a_raising_signal_is_skipped_logged_and_the_others_still_apply(
    ws: Workspace,
) -> None:
    ws.signal_module(
        "a_broken.py",
        """
        def broken(ctx):
            raise RuntimeError("boom")

        SIGNALS = [broken]
        """,
    )
    ws.signal("one_up")
    out = _out(ws.decide(ws.agent("eng", HAIKU)))
    assert out["dispatch_tier"] == SONNET
    [row] = ws.rows(tier_log.KIND_DECISION)
    [error] = row["signal_errors"]
    assert error["id"] == "broken"
    assert isinstance(error["error"], str) and error["error"]


def test_a_floor_signal_with_no_ladder_tier_is_skipped_as_an_error(
    ws: Workspace,
) -> None:
    ws.signal("bad_floor", kind=contract.KIND_FLOOR, tier=None)
    out = _out(ws.decide(ws.agent("eng", SONNET)))
    assert out["dispatch_tier"] == SONNET
    assert [e["id"] for e in ws.rows(tier_log.KIND_DECISION)[0]["signal_errors"]] == [
        "bad_floor"
    ]


def test_a_stop_exits_3_naming_the_input_size_when_on(ws: Workspace) -> None:
    ws.signal(
        "context_overflow", kind=contract.KIND_STOP, evidence="input 900000 tokens"
    )
    done = ws.decide(ws.agent("eng", SONNET))
    assert done.returncode == EXIT_STOP
    assert "900000" in done.stdout
    assert "900000" in done.stderr
    [row] = ws.rows(tier_log.KIND_DECISION)
    assert (row["verdict"], row["dispatch_tier"]) == ("stop", SONNET)


def test_a_stop_dispatches_at_the_start_tier_with_exit_0_when_off(
    ws: Workspace,
) -> None:
    ws.signal("context_overflow", kind=contract.KIND_STOP)
    done = ws.decide(ws.agent("eng", SONNET), escalation=None)
    assert done.returncode == EXIT_OK
    [row] = ws.rows(tier_log.KIND_DECISION)
    assert (row["verdict"], row["dispatch_tier"]) == ("ok", SONNET)
    assert row["signals"][0]["shadow"] is True


def test_a_stop_wins_over_a_floor(ws: Workspace) -> None:
    ws.signal("floor", kind=contract.KIND_FLOOR, tier=OPUS)
    ws.signal("stop", kind=contract.KIND_STOP)
    assert ws.decide(ws.agent("eng", SONNET)).returncode == EXIT_STOP


def test_signals_read_the_evidence_dir_the_caller_names(
    ws: Workspace, tmp_path: Path
) -> None:
    ws.signal_module(
        "reads_evidence.py",
        """
        from tier_signals.contract import KIND_STEP, BASE_START, Result

        def reads(ctx):
            if (ctx.evidence_dir / "numstat.txt").exists():
                return Result("reads", KIND_STEP, BASE_START, None, str(ctx.scope_files))

        SIGNALS = [reads]
        """,
    )
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    (evidence / "numstat.txt").write_text("1\t1\ta.py\n")
    (evidence / "risk.json").write_text("{}")
    out = _out(
        ws.decide(
            ws.agent("eng", HAIKU),
            "--evidence-dir",
            str(evidence),
            "--scope-file",
            "a.py",
        )
    )
    assert (out["dispatch_tier"], out["signals"][0]["evidence"]) == (
        SONNET,
        "('a.py',)",
    )


def test_a_verifier_base_raises_from_the_failed_tier(ws: Workspace) -> None:
    ws.signal("verifier_up", base=contract.BASE_VERIFIER)
    out = _out(ws.decide(ws.agent("eng", "haiku"), "--failed-attempt-tier", "sonnet"))
    assert out["dispatch_tier"] == "opus"


def test_off_records_a_would_have_fired_floor_as_shadow(ws: Workspace) -> None:
    ws.signal("security_path", kind=contract.KIND_FLOOR, tier="opus")
    out = _out(ws.decide(ws.agent("eng", "sonnet"), escalation=None))
    assert out["dispatch_tier"] == "sonnet"
    [logged] = ws.rows(tier_log.KIND_DECISION)[0]["signals"]
    assert (logged["id"], logged["kind"], logged["shadow"]) == (
        "security_path",
        "floor",
        True,
    )


@pytest.mark.parametrize("kind", [contract.KIND_STEP, contract.KIND_STOP])
@pytest.mark.parametrize("tier", ["opus", "not-a-tier"])
def test_a_step_or_stop_signal_carrying_a_tier_is_skipped_as_an_error(
    ws: Workspace, kind: str, tier: str
) -> None:
    ws.signal("bad_tier", kind=kind, tier=tier)
    out = _out(ws.decide(ws.agent("eng", "haiku")))
    assert out["dispatch_tier"] == "haiku"
    [row] = ws.rows(tier_log.KIND_DECISION)
    assert [e["id"] for e in row["signal_errors"]] == ["bad_tier"]
    assert row["signals"] == []


def test_the_default_evidence_dir_is_validated_like_an_explicit_one(
    ws: Workspace,
) -> None:
    default_dir = ws.root / ".claude" / "metrics" / "tier-evidence"
    default_dir.mkdir(parents=True)
    (default_dir / "verdict.json").write_text("{not json")
    done = ws.decide(ws.agent("eng", "sonnet"))
    _assert_unreadable_and_nothing_logged(ws, done)


def test_a_valid_default_evidence_dir_is_accepted(ws: Workspace) -> None:
    default_dir = ws.root / ".claude" / "metrics" / "tier-evidence"
    default_dir.mkdir(parents=True)
    (default_dir / "verdict.json").write_text("{}")
    assert _out(ws.decide(ws.agent("eng", "sonnet")))["dispatch_tier"] == "sonnet"


def test_a_malformed_file_under_another_run_does_not_fail_the_default_dir(
    ws: Workspace,
) -> None:
    default_dir = ws.root / ".claude" / "metrics" / "tier-evidence"
    (default_dir / "other-run" / "agent").mkdir(parents=True)
    (default_dir / "other-run" / "agent" / "verdict.json").write_text("{not json")
    assert _out(ws.decide(ws.agent("eng", "sonnet")))["dispatch_tier"] == "sonnet"


def test_a_malformed_outputs_file_in_the_default_dir_still_fails(
    ws: Workspace,
) -> None:
    outputs = ws.root / ".claude" / "metrics" / "tier-evidence" / "outputs"
    outputs.mkdir(parents=True)
    (outputs / "1.json").write_text("{not json")
    _assert_unreadable_and_nothing_logged(ws, ws.decide(ws.agent("eng", "sonnet")))


def test_one_decide_reads_the_outcome_log_once_for_every_history_signal(
    ws: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    for _ in range(2):
        tier_log.append_row(
            ws.root,
            {
                "ts": time.time(),
                "run_id": RUN_ID,
                "task_type": "eng:code-review",
                "tier": SONNET,
                "result": "fail",
            },
        )
    ws.agent("eng", SONNET)
    evidence = ws.root / "evidence"
    evidence.mkdir()
    reads: list[str | None] = []
    real_read_rows = tier_log.read_rows

    def spy(root: Path, kind: str | None = None) -> list[dict]:
        reads.append(kind)
        return real_read_rows(root, kind)

    monkeypatch.setattr(tier_log, "read_rows", spy)
    monkeypatch.setenv("DEV_TEAM_AGENTS_DIR", str(ws.agents))
    monkeypatch.delenv("DEV_TEAM_TIER_SIGNALS_DIR", raising=False)
    monkeypatch.setenv(FLAG, "on")

    exit_code = escalate_tier.main(
        [
            "decide",
            "--root",
            str(ws.root),
            "--run-id",
            RUN_ID,
            "--agent",
            "eng",
            "--skill",
            "code-review",
            "--task-type",
            "eng:code-review",
            "--dispatch-kind",
            "review",
            "--evidence-dir",
            str(evidence),
        ]
    )

    assert exit_code == EXIT_OK
    [row] = real_read_rows(ws.root, tier_log.KIND_DECISION)
    assert {"prior-failure", "gate-failed-twice"} <= {s["id"] for s in row["signals"]}
    assert reads.count(tier_log.KIND_OUTCOME) == 1


def test_next_dispatch_key_counts_only_this_runs_decisions_of_this_agent() -> None:
    prior = [
        {"run_id": "r1", "agent": "eng"},
        {"run_id": "r1", "agent": "eng"},
        {"run_id": "r1", "agent": "other"},
        {"run_id": "r2", "agent": "eng"},
    ]
    assert tier_log.next_dispatch_key(prior, "r1", "eng") == "r1:eng:3"
    assert tier_log.next_dispatch_key([], "r1", "eng") == "r1:eng:1"


def _decision_inputs(
    *, stop: contract.Result | None = None, escalatable: bool = True, mode: str = "on"
) -> dict:
    ctx = contract.Ctx(
        agent="eng",
        skill="code-review",
        task_type="eng:code-review",
        dispatch_kind="review",
        scope_files=(),
        run_id=RUN_ID,
        start_tier=SONNET,
        failed_attempt_tier=None,
        evidence_dir=Path("unused"),
        clock=lambda: 0.0,
    )
    fired = contract.Result("big", contract.KIND_STEP, contract.BASE_START, None, "e")
    results = [fired] + ([stop] if stop else [])
    decision = escalate_tier.decide_tier(
        start_tier=SONNET,
        failed_attempt_tier=None,
        results=results,
        escalation_on=mode == "on",
        escalatable=escalatable,
    )
    return {
        "ts": 5.0,
        "ctx": ctx,
        "escalatable": escalatable,
        "mode": mode,
        "decision": decision,
        "results": results,
        "signal_errors": [],
        "dispatch_key": f"{RUN_ID}:eng:1",
    }


def test_build_decision_row_has_exactly_the_decision_keys_and_the_dispatch() -> None:
    row = escalate_tier.build_decision_row(**_decision_inputs())
    assert tier_log.row_kind(row) == tier_log.KIND_DECISION
    assert (row["start_tier"], row["dispatch_tier"], row["verdict"]) == (
        SONNET,
        OPUS,
        "ok",
    )
    assert row["dispatch_key"] == f"{RUN_ID}:eng:1"


def test_build_decision_row_marks_a_stop_verdict() -> None:
    stop = contract.Result("full", contract.KIND_STOP, contract.BASE_START, None, "e")
    row = escalate_tier.build_decision_row(**_decision_inputs(stop=stop))
    assert (row["verdict"], row["dispatch_tier"]) == ("stop", SONNET)


def test_build_decision_row_flags_signals_shadow_when_off_and_ignored_when_fixed() -> (
    None
):
    row = escalate_tier.build_decision_row(
        **_decision_inputs(escalatable=False, mode="off")
    )
    assert {(s["shadow"], s["ignored"]) for s in row["signals"]} == {(True, True)}


CONCURRENT_DECIDES = 10


def test_concurrent_decides_for_one_run_and_agent_get_distinct_dispatch_keys(
    ws: Workspace,
) -> None:
    agent = ws.agent("eng", "sonnet")
    env = {k: v for k, v in os.environ.items() if k != FLAG}
    env["DEV_TEAM_AGENTS_DIR"] = str(ws.agents)
    env["DEV_TEAM_TIER_SIGNALS_DIR"] = str(ws.signals)
    command = [
        sys.executable,
        str(SCRIPT),
        "decide",
        "--root",
        str(ws.root),
        "--run-id",
        RUN_ID,
        "--agent",
        agent,
        "--skill",
        "s",
        "--task-type",
        "t",
        "--dispatch-kind",
        "review",
    ]
    procs = [
        subprocess.Popen(
            command, env=env, cwd=ws.root, stdout=subprocess.PIPE, text=True
        )
        for _ in range(CONCURRENT_DECIDES)
    ]
    outputs = [proc.communicate(timeout=60)[0] for proc in procs]
    assert [proc.returncode for proc in procs] == [0] * CONCURRENT_DECIDES
    keys = sorted(json.loads(o)["dispatch_key"] for o in outputs)
    assert keys == sorted(f"{RUN_ID}:eng:{n}" for n in range(1, CONCURRENT_DECIDES + 1))
    rows = ws.rows(tier_log.KIND_DECISION)
    assert sorted(r["dispatch_key"] for r in rows) == keys


def test_decide_exits_1_and_writes_nothing_when_the_log_lock_cannot_be_taken(
    ws: Workspace,
) -> None:
    ws.log_path.parent.mkdir(parents=True)
    Path(f"{ws.log_path}.lock").mkdir()
    done = ws.decide(ws.agent("eng", "sonnet"))
    assert done.returncode == 1
    assert done.stderr.startswith("escalate_tier:"), done.stderr
    assert not ws.log_path.exists()


@pytest.mark.parametrize(
    ("filename", "source"),
    [
        ("bad_import.py", "import module_that_does_not_exist\nSIGNALS = []\n"),
        ("no_signals.py", "X = 1\n"),
        ("not_a_list.py", "SIGNALS = 5\n"),
    ],
    ids=["fails-to-import", "no-signals", "signals-not-a-list"],
)
def test_a_broken_signal_module_is_logged_and_skipped_not_fatal(
    ws: Workspace, filename: str, source: str
) -> None:
    ws.signal_module(filename, source)
    ws.signal("one_up")
    out = _out(ws.decide(ws.agent("eng", "haiku")))
    assert out["dispatch_tier"] == "sonnet"
    [row] = ws.rows(tier_log.KIND_DECISION)
    [error] = row["signal_errors"]
    assert error["id"] == Path(filename).stem
    assert isinstance(error["error"], str) and error["error"]


@pytest.mark.parametrize("flag", ["ON", "1"])
def test_next_attempt_treats_only_the_exact_value_on_as_escalation(
    ws: Workspace, flag: str
) -> None:
    ws.record("sonnet", "fail")
    ws.record("sonnet", "fail")
    out = _out(ws.next_attempt(escalation=flag))
    assert (out["action"], out["tier"]) == ("tier", "sonnet")


def test_collect_does_not_require_a_dispatch_kind(
    repo_with_rename_and_edit: Path, tmp_path: Path
) -> None:
    out = tmp_path / "evidence"
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "collect", "--out", str(out), "--base", "HEAD~1"],
        capture_output=True,
        text=True,
        cwd=repo_with_rename_and_edit,
        check=False,
    )
    assert done.returncode == EXIT_OK, done.stderr
    assert (out / "numstat.txt").exists()


def _assert_unreadable_and_nothing_logged(
    ws: Workspace, done: subprocess.CompletedProcess
) -> None:
    assert done.returncode == EXIT_UNREADABLE
    assert done.stderr.startswith("escalate_tier:"), done.stderr
    assert "usage:" not in done.stderr
    assert not ws.log_path.exists()


def _assert_usage_error_and_nothing_logged(
    ws: Workspace, done: subprocess.CompletedProcess
) -> None:
    assert done.returncode == EXIT_UNREADABLE
    assert "usage:" in done.stderr
    assert not ws.log_path.exists()


def test_a_missing_agent_file_exits_2_and_writes_nothing(ws: Workspace) -> None:
    _assert_unreadable_and_nothing_logged(ws, ws.decide("no-such-agent"))


def test_an_agent_with_no_model_exits_2_and_writes_nothing(ws: Workspace) -> None:
    (ws.agents / "bare.md").write_text("no frontmatter\n")
    _assert_unreadable_and_nothing_logged(ws, ws.decide("bare"))


def test_invalid_json_evidence_exits_2_and_writes_nothing(
    ws: Workspace, tmp_path: Path
) -> None:
    evidence = tmp_path / "evidence"
    (evidence / "outputs").mkdir(parents=True)
    (evidence / "outputs" / "1.json").write_text("{not json")
    done = ws.decide(ws.agent("eng", SONNET), "--evidence-dir", str(evidence))
    _assert_unreadable_and_nothing_logged(ws, done)


def test_a_missing_evidence_dir_exits_2_and_writes_nothing(
    ws: Workspace, tmp_path: Path
) -> None:
    done = ws.decide(
        ws.agent("eng", SONNET), "--evidence-dir", str(tmp_path / "absent")
    )
    _assert_unreadable_and_nothing_logged(ws, done)


@pytest.mark.parametrize(
    "args",
    [
        ["--dispatch-kind", "deploy"],
        ["--failed-attempt-tier", "inherit"],
    ],
    ids=["bad-dispatch-kind", "off-ladder-failed-tier"],
)
def test_malformed_decide_args_exit_2_and_write_nothing(
    ws: Workspace, args: list[str]
) -> None:
    agent = ws.agent("eng", SONNET)
    done = ws.run(
        "decide",
        "--root",
        str(ws.root),
        "--run-id",
        RUN_ID,
        "--agent",
        agent,
        "--skill",
        "s",
        "--task-type",
        "t",
        *(["--dispatch-kind", "review"] if "--dispatch-kind" not in args else []),
        *args,
    )
    _assert_usage_error_and_nothing_logged(ws, done)


def test_decide_without_required_args_exits_2(ws: Workspace) -> None:
    done = ws.run("decide", "--root", str(ws.root), "--agent", "eng")
    _assert_usage_error_and_nothing_logged(ws, done)


def test_stub_signals_sort_by_module_name_so_ties_resolve_deterministically(
    ws: Workspace,
) -> None:
    ws.signal("b_second")
    ws.signal("a_first")
    out = _out(ws.decide(ws.agent("eng", HAIKU)))
    assert [s["id"] for s in out["signals"]] == ["a_first", "b_second"]


SHIPPED_SIGNAL_IDS = {
    "large-change",
    "churn",
    "fix-churn",
    "owned-path",
    "security-path",
    "schema-invalid",
    "gate-failed-twice",
    "weak-tests",
    "tool-errors",
    "stall",
    "context-overflow",
    "prior-failure",
    "refuted",
    "disagreement",
}


def test_the_shipped_signals_package_loads_every_signal_without_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(escalate_tier.SIGNALS_DIR_ENV, raising=False)

    signals, errors = escalate_tier.load_signals()

    assert errors == []
    assert {s.__name__.replace("_", "-") for s in signals} == SHIPPED_SIGNAL_IDS


def test_a_decision_with_the_shipped_signals_logs_no_signal_error(
    ws: Workspace,
) -> None:
    done = ws.decide(ws.agent("eng", SONNET), drop_env=("DEV_TEAM_TIER_SIGNALS_DIR",))

    _out(done)

    [row] = ws.rows(tier_log.KIND_DECISION)
    assert row["signal_errors"] == []


# --- start-run, record-outcome ---------------------------------------------


def test_start_run_prints_a_distinct_id_each_call(ws: Workspace) -> None:
    ids = [ws.run("start-run").stdout.strip() for _ in range(2)]
    assert ids[0] != ids[1]
    assert all(re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{8}", i) for i in ids)


def _evidence_run_dir(ws: Workspace, name: str, age_days: float) -> Path:
    run_dir = ws.root / ".claude" / "metrics" / "tier-evidence" / name
    (run_dir / "agent").mkdir(parents=True)
    (run_dir / "agent" / "numstat.txt").write_text("1\t1\ta.py\n")
    when = time.time() - age_days * contract.SECONDS_PER_DAY
    os.utime(run_dir, (when, when))
    return run_dir


def test_start_run_removes_evidence_runs_older_than_the_retention(
    ws: Workspace,
) -> None:
    days = escalate_tier.EVIDENCE_RETENTION_DAYS
    stale = _evidence_run_dir(ws, "stale-run", days + 1)
    fresh = _evidence_run_dir(ws, "fresh-run", days - 1)
    done = ws.run("start-run", "--root", str(ws.root))
    assert done.returncode == 0, done.stderr
    assert (stale.exists(), fresh.exists()) == (False, True)


def test_start_run_leaves_loose_files_in_the_evidence_root(ws: Workspace) -> None:
    root = ws.root / ".claude" / "metrics" / "tier-evidence"
    root.mkdir(parents=True)
    loose = root / "input.size"
    loose.write_text("5")
    old = time.time() - 365 * contract.SECONDS_PER_DAY
    os.utime(loose, (old, old))
    ws.run("start-run", "--root", str(ws.root))
    assert loose.exists()


def test_start_run_without_an_evidence_root_still_prints_an_id(ws: Workspace) -> None:
    done = ws.run("start-run", "--root", str(ws.root))
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip()


def test_record_outcome_appends_an_outcome_row(ws: Workspace) -> None:
    ws.record(SONNET, "fail")
    [row] = ws.rows(tier_log.KIND_OUTCOME)
    assert (row["run_id"], row["tier"], row["result"]) == (RUN_ID, SONNET, "fail")


@pytest.mark.parametrize(
    "args",
    [
        ["--run-id", "r", "--task-type", "t", "--tier", SONNET, "--result", "maybe"],
        ["--run-id", "r", "--task-type", "t", "--tier", SONNET],
        ["--task-type", "t", "--tier", SONNET, "--result", "pass"],
    ],
    ids=["bad-result", "missing-result", "missing-run-id"],
)
def test_malformed_record_outcome_args_exit_2_and_write_nothing(
    ws: Workspace, args: list[str]
) -> None:
    done = ws.run("record-outcome", "--root", str(ws.root), *args)
    _assert_usage_error_and_nothing_logged(ws, done)


# --- next-attempt ----------------------------------------------------------


@pytest.mark.parametrize(
    ("start", "failures", "expected"),
    [
        ("haiku", 1, ("tier", "haiku")),
        ("haiku", 2, ("tier", "sonnet")),
        ("haiku", 3, ("tier", "opus")),
        ("haiku", 4, ("handoff", "opus")),
        ("sonnet", 1, ("tier", "sonnet")),
        ("sonnet", 2, ("tier", "opus")),
        ("sonnet", 3, ("handoff", "opus")),
        ("opus", 1, ("tier", "opus")),
        ("opus", 2, ("handoff", "opus")),
    ],
)
def test_attempt_sequence_by_start_tier(
    ws: Workspace, start: str, failures: int, expected: tuple[str, str]
) -> None:
    tier = start
    for _ in range(failures):
        ws.record(tier, "fail")
        out = _out(ws.next_attempt())
        tier = out["tier"]
    assert (out["action"], out["tier"]) == expected


def test_an_attempt_dispatched_at_opus_by_decide_that_fails_hands_off(
    ws: Workspace,
) -> None:
    # Attempt 2 ran at opus because a signal raised it, so the count alone
    # (2 failures from a sonnet start) would wrongly send a third attempt.
    ws.decide(ws.agent("eng", SONNET))
    ws.record(SONNET, "fail")
    ws.record(OPUS, "fail")
    out = _out(ws.next_attempt())
    assert (out["action"], out["tier"]) == ("handoff", OPUS)


def test_a_first_attempt_floored_to_opus_that_fails_hands_off(ws: Workspace) -> None:
    # The first outcome is at opus, but the agent started at sonnet, so a raise
    # reached opus and the next failure is the hand-off.
    ws.decide(ws.agent("eng", SONNET))
    ws.record(OPUS, "fail")
    out = _out(ws.next_attempt())
    assert (out["action"], out["tier"]) == ("handoff", OPUS)


def test_the_start_tier_comes_from_the_matching_task_type_decision(
    ws: Workspace,
) -> None:
    ws.decide(ws.agent("eng", SONNET))
    ws.decide(ws.agent("other", OPUS))
    ws.record(OPUS, "fail", task_type="other:code-review")
    out = _out(ws.next_attempt(task_type="other:code-review"))
    assert (out["action"], out["tier"]) == ("tier", OPUS)


def test_next_attempt_with_escalation_off_keeps_the_failed_tier_and_never_hands_off(
    ws: Workspace,
) -> None:
    for _ in range(3):
        ws.record(SONNET, "fail")
    out = _out(ws.next_attempt(escalation=None))
    assert (out["action"], out["tier"]) == ("tier", "sonnet")


def test_a_new_run_resets_the_failure_count(ws: Workspace) -> None:
    ws.record(SONNET, "fail", run_id="old-run")
    ws.record(SONNET, "fail", run_id="old-run")
    ws.record(SONNET, "fail", run_id="new-run")
    assert _out(ws.next_attempt("new-run"))["tier"] == SONNET


@pytest.mark.parametrize(
    "outcomes",
    [[], [(SONNET, "fail"), (SONNET, "pass")]],
    ids=["no-rows", "run-already-passed"],
)
def test_next_attempt_without_a_failed_attempt_to_follow_exits_2(
    ws: Workspace, outcomes: list[tuple[str, str]]
) -> None:
    for tier, result in outcomes:
        ws.record(tier, result)
    assert ws.next_attempt().returncode == EXIT_UNREADABLE


def test_the_failure_counter_counts_only_the_trailing_failures() -> None:
    rows = [{"result": r} for r in ("fail", "pass", "fail", "fail")]
    assert tier_attempts.consecutive_failed_attempts(rows) == 2
    assert tier_attempts.consecutive_failed_attempts([]) == 0


# --- collect ---------------------------------------------------------------


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@t",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "core.hooksPath=/dev/null",
            *args,
        ],
        cwd=repo,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo_with_rename_and_edit(tmp_path: Path) -> Path:
    repo = tmp_path / "gitrepo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "old_name.py").write_text("".join(f"line {n}\n" for n in range(20)))
    (repo / "edited.py").write_text("a\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    _git(repo, "mv", "old_name.py", "new_name.py")
    (repo / "edited.py").write_text("a\nb\nc\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "change")
    return repo


def test_collect_writes_numstat_input_size_and_copies(
    ws: Workspace, repo_with_rename_and_edit: Path, tmp_path: Path
) -> None:
    source = tmp_path / "verdict-source.json"
    source.write_text('{"v": 1}')
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("12345")
    notes = tmp_path / "notes.txt"
    notes.write_text("678")
    out = tmp_path / "evidence"
    done = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "collect",
            "--dispatch-kind",
            "review",
            "--out",
            str(out),
            "--base",
            "HEAD~1",
            "--input-file",
            str(prompt),
            "--input-file",
            str(notes),
            "--copy",
            f"verdict.json={source}",
            "--copy",
            f"outputs/1.json={source}",
        ],
        capture_output=True,
        text=True,
        cwd=repo_with_rename_and_edit,
        check=False,
    )
    assert done.returncode == EXIT_OK, done.stderr
    numstat = (out / "numstat.txt").read_text().splitlines()
    assert len(numstat) == 2, numstat  # the rename is one file, not two
    assert any("edited.py" in line for line in numstat)
    assert (out / "input.size").read_text() == "8"
    assert (out / "verdict.json").read_text() == '{"v": 1}'
    assert (out / "outputs" / "1.json").read_text() == '{"v": 1}'


def test_collect_rejects_a_base_that_git_would_read_as_an_option(
    repo_with_rename_and_edit: Path, tmp_path: Path
) -> None:
    planted = tmp_path / "planted.txt"
    done = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "collect",
            "--out",
            str(tmp_path / "evidence"),
            f"--base=--output={planted}",
        ],
        capture_output=True,
        text=True,
        cwd=repo_with_rename_and_edit,
        check=False,
    )
    assert done.returncode == EXIT_UNREADABLE
    assert done.stderr.startswith("escalate_tier:"), done.stderr
    assert not planted.exists()
    assert not (tmp_path / "evidence").exists()


@pytest.mark.parametrize(
    "extra",
    [
        ["--copy", "no-equals-sign"],
        ["--copy", "../escape.json=/dev/null"],
        ["--copy", "verdict.json=/no/such/source"],
        ["--input-file", "/no/such/input"],
        ["--base", "no-such-ref"],
    ],
    ids=["no-equals", "escapes-out-dir", "missing-source", "missing-input", "bad-base"],
)
def test_collect_with_unusable_input_exits_2(
    repo_with_rename_and_edit: Path, tmp_path: Path, extra: list[str]
) -> None:
    escape_target = tmp_path / "escape.json"
    done = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "collect",
            "--dispatch-kind",
            "build",
            "--out",
            str(tmp_path / "evidence"),
            "--base",
            "HEAD~1",
            *extra,
        ],
        capture_output=True,
        text=True,
        cwd=repo_with_rename_and_edit,
        check=False,
    )
    assert done.returncode == EXIT_UNREADABLE
    assert done.stderr.startswith("escalate_tier:"), done.stderr
    assert "usage:" not in done.stderr
    assert not escape_target.exists()


# --- collect --recorder-key -------------------------------------------------

RECORDER_HOOK = (
    REPO_ROOT / "plugins" / "dev-team" / "hooks" / "tier_dispatch_recorder.py"
)


def _failing_subagent_transcript(path: Path, dispatch_key: str, failures: int) -> None:
    rows = [
        {
            "type": "user",
            "message": {
                "role": "user",
                "content": (
                    "Implement step 1.\n"
                    f"{tier_dispatch_recorder.TIER_KEY_MARKER_PREFIX}{dispatch_key}\n"
                ),
            },
        }
    ]
    for n in range(failures):
        call = f"call-{n}"
        rows.append(
            {
                "type": "assistant",
                "message": {
                    "role": "assistant",
                    "content": [
                        {
                            "type": "tool_use",
                            "id": call,
                            "name": "Bash",
                            "input": {"command": "x"},
                        }
                    ],
                },
            }
        )
        rows.append(
            {
                "type": "user",
                "message": {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": call,
                            "is_error": True,
                            "content": "x",
                        }
                    ],
                },
            }
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_the_recorder_row_of_a_failed_attempt_reaches_the_retry_decision(
    ws: Workspace, tmp_path: Path
) -> None:
    shipped = ("DEV_TEAM_TIER_SIGNALS_DIR",)
    first = _out(ws.decide(ws.agent("eng", SONNET), drop_env=shipped))
    parent = tmp_path / "session-1.jsonl"
    parent.write_text("{}\n", encoding="utf-8")
    _failing_subagent_transcript(
        tmp_path / "session-1" / "subagents" / "agent-a1.jsonl",
        first["dispatch_key"],
        failures=5,
    )
    hook = subprocess.run(
        [sys.executable, str(RECORDER_HOOK)],
        input=json.dumps(
            {"transcript_path": str(parent), "agent_id": "a1", "cwd": str(ws.root)}
        ),
        capture_output=True,
        text=True,
        check=False,
    )
    assert hook.returncode == 0, hook.stderr

    _git(ws.root, "init", "-q")
    _git(ws.root, "commit", "-q", "--allow-empty", "-m", "base")
    evidence = tmp_path / "retry-evidence"
    collected = ws.run(
        "collect",
        "--root",
        str(ws.root),
        "--out",
        str(evidence),
        "--base",
        "HEAD",
        "--recorder-key",
        first["dispatch_key"],
    )
    assert collected.returncode == EXIT_OK, collected.stderr

    retry = _out(
        ws.decide(
            "eng",
            "--evidence-dir",
            str(evidence),
            "--failed-attempt-tier",
            SONNET,
            drop_env=shipped,
        )
    )
    assert [s["id"] for s in retry["signals"]] == ["tool-errors"]
    assert retry["dispatch_tier"] == OPUS


def test_collect_with_an_unrecorded_key_writes_no_recorder_file(
    ws: Workspace, tmp_path: Path
) -> None:
    _git(ws.root, "init", "-q")
    _git(ws.root, "commit", "-q", "--allow-empty", "-m", "base")
    evidence = tmp_path / "evidence"
    collected = ws.run(
        "collect",
        "--root",
        str(ws.root),
        "--out",
        str(evidence),
        "--base",
        "HEAD",
        "--recorder-key",
        "run-1:eng:1",
    )
    assert collected.returncode == EXIT_OK, collected.stderr
    assert (evidence / "numstat.txt").exists()
    assert not (evidence / "recorder.json").exists()


def test_signal_clock_reads_the_fixed_time_from_the_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(contract.CLOCK_ENV_VAR, "1500000000.5")
    assert escalate_tier.signal_clock()() == 1500000000.5


@pytest.mark.parametrize("raw", ["", "soon", "nan", "inf", "-inf"])
def test_signal_clock_uses_the_wall_clock_unless_the_env_is_a_finite_number(
    monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    monkeypatch.setenv(contract.CLOCK_ENV_VAR, raw)
    assert escalate_tier.signal_clock() is time.time


def test_signal_clock_uses_the_wall_clock_when_the_env_is_unset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(contract.CLOCK_ENV_VAR, raising=False)
    assert escalate_tier.signal_clock() is time.time


def _decide_ctx(tmp_path: Path) -> contract.Ctx:
    args = escalate_tier.build_parser().parse_args(
        [
            "decide",
            "--run-id",
            "r",
            "--agent",
            "correctness-review",
            "--skill",
            "code-review",
            "--task-type",
            "correctness-review:code-review",
            "--dispatch-kind",
            "review",
            "--scope-file",
            "a.js",
        ]
    )
    model = escalate_tier.read_agent_model("correctness-review")
    return escalate_tier.build_ctx(args, model, tmp_path, tmp_path)


def test_decide_context_reads_the_pinned_clock(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(contract.CLOCK_ENV_VAR, "1500000000")
    assert _decide_ctx(tmp_path).clock() == 1500000000.0


def test_decide_context_uses_the_wall_clock_when_no_clock_is_pinned(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(contract.CLOCK_ENV_VAR, raising=False)
    assert _decide_ctx(tmp_path).clock is time.time
