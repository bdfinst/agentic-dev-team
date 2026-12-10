"""What the artifact's builder, reader and merger share: the schema version, the graded kinds and the keys they agree on."""

from __future__ import annotations

from .outcome import TrialKind

SCHEMA_VERSION = 1

# Set on a trial record, and only there, when a later run of the trial replaced it.
SUPERSEDED_KEY = "superseded"
# The trial kinds in which the grader reached a verdict on the answer.
GRADED_KINDS = frozenset({TrialKind.MATCH, TrialKind.MISS})
# What `merge_resumed` reads from the run and from each arm; `read_artifact` requires them.
MERGED_RUN_KEYS = ("created", "git_sha")
MERGED_ARM_KEYS = (
    "model_id",
    "model_id_note",
    "session_config",
    "estimated_cost_usd",
    "estimated_judge_cost_usd",
)
