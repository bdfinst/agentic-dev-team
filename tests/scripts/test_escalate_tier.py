"""tests/scripts/test_escalate_tier.py — tier ladder and signal contract."""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

LIB = REPO_ROOT / "plugins" / "dev-team" / "scripts" / "lib"
sys.path.insert(0, str(LIB))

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
        model = tier_ladder.parse_agent_model(path.read_text(encoding="utf-8"))
        assert model.escalatable, path.name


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


@pytest.mark.parametrize("kind", contract.KINDS)
@pytest.mark.parametrize("base", contract.BASES)
def test_result_accepts_every_kind_and_base_the_contract_names(
    kind: str, base: str
) -> None:
    result = contract.Result(id="s", kind=kind, base=base, tier=None, evidence="e")
    assert (result.kind, result.base) == (kind, base)


def _decision_row(**overrides: object) -> dict:
    row = {
        "ts": "2026-12-12T10:00:00Z",
        "run_id": "run-1",
        "task_type": "software-engineer:build",
        "dispatch_key": "run-1:software-engineer:1",
        "agent": "software-engineer",
        "start": SONNET,
        "dispatch": OPUS,
        "failed_attempt_tier": None,
        "escalatable": True,
        "escalation": "on",
        "outcome": "ok",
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
WRITER_SCRIPT = textwrap.dedent(
    """
    import sys
    sys.path.insert(0, sys.argv[1])
    from pathlib import Path
    import tier_log
    root, writer, count = Path(sys.argv[2]), sys.argv[3], int(sys.argv[4])
    for n in range(count):
        tier_log.append_row(root, {
            "ts": str(n), "run_id": writer, "task_type": "a:b",
            "tier": "sonnet" + "x" * 2000, "result": "pass",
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
