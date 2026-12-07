"""The Go test stack profile tells agents to run Godog through `go test`."""

from __future__ import annotations

import pytest

from _repo_root import REPO_ROOT

PROFILE = (
    REPO_ROOT / "plugins" / "dev-team" / "knowledge" / "test-stack-profiles" / "go.md"
)


@pytest.fixture(scope="module")
def text() -> str:
    return PROFILE.read_text(encoding="utf-8")


# contract-pin: command: go profile tells agents Godog runs inside `go test` via godog.TestSuite
def test_go_profile_notes_godog_runs_inside_go_test_via_testsuite(
    text: str,
) -> None:
    assert "`godog.TestSuite{}.Run(t)` inside `go test`" in text
