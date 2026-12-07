"""Shared contract for the four metrics emitters.

`iteration_journal_gate`, `workflow_state`, `boundary_events` and
`review_verdicts` each append one JSONL row under `<root>/.claude/metrics/`.
Every one must create the directory, append rather than overwrite, record the
session id when given, and fail open when the directory cannot be created.
Each behavior is asserted once, parametrized over the four emitters. Fields
specific to one emitter stay in that emitter's own test file.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_PLUGIN_DIR = _REPO_ROOT / "plugins" / "dev-team"
_HOOKS_DIR = _PLUGIN_DIR / "hooks"
_LIB_DIR = _HOOKS_DIR / "lib"
_TESTS_LIB = _PLUGIN_DIR / "tests" / "lib"

for _p in (_HOOKS_DIR, _LIB_DIR, _TESTS_LIB):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import boundary_events  # type: ignore[import-not-found]
import iteration_journal_gate  # type: ignore[import-not-found]
import review_verdicts  # type: ignore[import-not-found]
import workflow_state  # type: ignore[import-not-found]
from jsonl import read_jsonl as _read_jsonl  # type: ignore[import-not-found]


@dataclass(frozen=True)
class Emitter:
    """One emitter: its log file, the field `emit` fills from `marker`, and a
    callable that writes one row under `root`."""

    log_name: str
    marker_field: str
    emit: Callable[..., None]

    def log_path(self, root: Path) -> Path:
        return root / ".claude" / "metrics" / self.log_name


def _emit_iteration_journal(root, marker, session_id=None):
    iteration_journal_gate.record_iteration_entry(
        root, marker, "attempted", "outcome", "next", session_id=session_id
    )


def _emit_workflow_state(root, marker, session_id=None):
    workflow_state.emit_state_transition(
        root, "ship", None, marker, session_id=session_id
    )


def _emit_boundary_event(root, marker, session_id=None):
    boundary_events.emit_boundary_event(
        root, marker, "Bash", "warn", "rule", session_id=session_id
    )


def _emit_review_verdict(root, marker, session_id=None):
    review_verdicts.emit_review_verdict(
        root, "security-review", marker, "hash", "pass", session_id=session_id
    )


EMITTERS = {
    "iteration_journal_gate": Emitter(
        "iteration-journal.jsonl", "round_id", _emit_iteration_journal
    ),
    "workflow_state": Emitter(
        "workflow-states.jsonl", "new_state", _emit_workflow_state
    ),
    "boundary_events": Emitter("boundary-events.jsonl", "hook", _emit_boundary_event),
    "review_verdicts": Emitter(
        "review-verdicts.jsonl", "file_path", _emit_review_verdict
    ),
}

emitter_param = pytest.mark.parametrize(
    "emitter", list(EMITTERS.values()), ids=list(EMITTERS)
)


_BLOCKING_FILE_TEXT = "not a directory"


@pytest.fixture
def unwritable_root(tmp_path: Path) -> Path:
    """A root whose `.claude` path is a file, so `.claude/metrics` cannot be
    created."""
    (tmp_path / ".claude").write_text(_BLOCKING_FILE_TEXT, encoding="utf-8")
    return tmp_path


@emitter_param
def test_creates_missing_metrics_dir(emitter: Emitter, tmp_path: Path) -> None:
    metrics_dir = tmp_path / ".claude" / "metrics"
    assert not metrics_dir.exists()

    emitter.emit(tmp_path, "m1")

    assert metrics_dir.is_dir()
    assert [
        r[emitter.marker_field] for r in _read_jsonl(emitter.log_path(tmp_path))
    ] == ["m1"]


@emitter_param
def test_appends_across_two_calls(emitter: Emitter, tmp_path: Path) -> None:
    emitter.emit(tmp_path, "first")
    emitter.emit(tmp_path, "second")

    rows = _read_jsonl(emitter.log_path(tmp_path))
    assert [r[emitter.marker_field] for r in rows] == ["first", "second"]


@emitter_param
def test_records_session_id_when_given(emitter: Emitter, tmp_path: Path) -> None:
    emitter.emit(tmp_path, "m1", session_id="sess-1")

    rows = _read_jsonl(emitter.log_path(tmp_path))
    assert [r["session_id"] for r in rows] == ["sess-1"]


@emitter_param
def test_fails_open_on_unwritable_metrics_dir(
    emitter: Emitter, unwritable_root: Path
) -> None:
    emitter.emit(unwritable_root, "m1")  # must not raise

    assert (unwritable_root / ".claude").read_text(
        encoding="utf-8"
    ) == _BLOCKING_FILE_TEXT
    assert [p.name for p in unwritable_root.iterdir()] == [".claude"]
