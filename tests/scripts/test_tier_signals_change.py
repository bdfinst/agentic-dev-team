"""tests/scripts/test_tier_signals_change.py — change-based before-dispatch signals."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

SCRIPT = REPO_ROOT / "plugins" / "dev-team" / "scripts" / "escalate_tier.py"
LIB = REPO_ROOT / "plugins" / "dev-team" / "scripts" / "lib"
sys.path.insert(0, str(LIB))

from tier_signals import change_signals

FILES_N = change_signals.FILES_N
LINES_N = change_signals.LINES_N
RUN_ID = "run-1"


def numstat(files: int, lines: int, renames: int = 0) -> str:
    """`files` rows totalling `lines` lines (added + deleted), the last `renames` pure renames."""
    deleted = lines // 2
    rows = [f"{lines - deleted}\t{deleted}\tsrc/file0.py"]
    rows += [f"0\t0\tsrc/file{n}.py" for n in range(1, files - renames)]
    rows += [f"0\t0\told/r{n}.py => new/r{n}.py" for n in range(renames)]
    return "\n".join(rows) + "\n"


def decide(
    tmp_path: Path, numstat_text: str | None, dispatch_kind: str = "review"
) -> dict:
    agents = tmp_path / "agents"
    evidence = tmp_path / "evidence"
    root = tmp_path / "repo"
    for directory in (agents, evidence, root):
        directory.mkdir()
    (agents / "worker.md").write_text(
        "---\nname: worker\nmodel: sonnet\n---\nbody\n", encoding="utf-8"
    )
    if numstat_text is not None:
        (evidence / "numstat.txt").write_text(numstat_text, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "DEV_TEAM_TIER_ESCALATION"}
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
        ],
        capture_output=True,
        text=True,
        env=env,
        cwd=root,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def fired(output: dict) -> bool:
    return any(s["id"] == "large-change" for s in output["signals"])


@pytest.mark.parametrize("renames", [0, 5], ids=["plain", "with-renames"])
@pytest.mark.parametrize(
    ("files", "lines", "fires"),
    [
        (FILES_N, LINES_N, False),
        (FILES_N + 1, 1, True),
        (1, LINES_N + 1, True),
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
    [None, "", "garbage\n", "x\ty\tfile.py\n", "1\t2\n", "5\t5\t\n"],
    ids=["missing", "empty", "no-tabs", "non-numeric", "two-fields", "empty-path"],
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
