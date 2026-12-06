#!/usr/bin/env python3
"""Count each review agent's eval fixtures, hard fixtures and clean fixtures.

A fixture counts for an agent when an `evals/expected/<stem>.json` entry has
that agent in its `agents` block and a file or directory with the same stem
exists in `evals/fixtures`. A fixture is:

- clean when the agent's `expectedStatus` is `pass`, or `skip` for an agent
  whose Skip rule covers a target with nothing to report. It has no expected
  finding, so any finding is a false positive. The rule is
  `is_expected_clean` in scripts/lib/model_effort/fixtures.py, which the
  model/effort harness uses too.
- hard when the agent's entry carries a `hard` marker (a subtle defect,
  distractor code or a long file; see evals/README.md). For a target agent a
  hard-marked clean fixture counts as clean only, so hard stays a subset of finding.

The review agents are `plugins/dev-team/agents/*-review.md`, plus the
TARGET_AGENTS. A `finding` fixture is any non-clean one (hard included). Its
seed is `_calibration.seed` in the agent's expectation; a fixture without one
is its own seed. Minimums are in THRESHOLDS: other review agents need 5
fixtures, 2 hard and 1 clean; a target agent needs 12 fixtures, 8 finding, 2
hard and 2 clean, and its finding fixtures need at least 3 seeds with no seed
supplying more than half of them.

Exit codes: 0 every review agent meets the minimums, 1 at least one does not,
2 a directory is missing or an expected file is malformed (invalid JSON, not
an object, or `agents` not an object). Every expected file is validated, with
or without a fixture.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
_PACKAGE_PARENT = REPO_ROOT / "scripts" / "lib"
if str(_PACKAGE_PARENT) not in sys.path:
    sys.path.insert(0, str(_PACKAGE_PARENT))

from model_effort.fixtures import is_expected_clean

REVIEW_AGENT_SUFFIX = "-review.md"

# The agents whose eval corpus epic #2465 deepens; also read by the stress-matrix tests.
TARGET_AGENTS = (
    "spec-reviewer",
    "spec-compliance-review",
    "gherkin-quality-critic",
    "plan-review-acceptance",
    "plan-review-design",
    "plan-review-parallelization",
    "plan-review-strategic",
    "plan-review-ux",
)


@dataclass(frozen=True)
class Thresholds:
    fixtures: int
    finding: int
    hard: int
    clean: int
    seeds: int


THRESHOLDS = {
    "review": Thresholds(fixtures=5, finding=0, hard=2, clean=1, seeds=0),
    "target": Thresholds(fixtures=12, finding=8, hard=2, clean=2, seeds=3),
}


class MalformedExpectedError(Exception):
    """An expected file is invalid JSON, not an object, or has a non-object `agents`."""


@dataclass
class AgentCoverage:
    agent: str
    fixtures: list[str] = field(default_factory=list)
    hard: list[str] = field(default_factory=list)
    clean: list[str] = field(default_factory=list)
    finding: list[str] = field(default_factory=list)
    seeds: dict[str, int] = field(default_factory=dict)

    @property
    def thresholds(self) -> Thresholds:
        return THRESHOLDS["target" if self.agent in TARGET_AGENTS else "review"]

    def gaps(self) -> list[str]:
        need = self.thresholds
        found = []
        for label, have, minimum in (
            ("fixtures", len(self.fixtures), need.fixtures),
            ("finding", len(self.finding), need.finding),
            ("hard", len(self.hard), need.hard),
            ("clean", len(self.clean), need.clean),
        ):
            if have < minimum:
                found.append(f"{have}/{minimum} {label}")
        if need.seeds:
            found.extend(self._seed_gaps(need.seeds))
        return found

    def _seed_gaps(self, minimum: int) -> list[str]:
        if len(self.seeds) < minimum:
            return [f"{len(self.seeds)}/{minimum} seeds"]
        stem, count = max(self.seeds.items(), key=lambda item: (item[1], item[0]))
        if count * 2 > len(self.finding):
            return [f"seed {stem} supplies {count}/{len(self.finding)} finding"]
        return []


def review_agents(agents_dir: Path) -> list[str]:
    names = (path.name[: -len(".md")] for path in agents_dir.glob("*.md"))
    return sorted(
        name
        for name in names
        if name.endswith(REVIEW_AGENT_SUFFIX[: -len(".md")]) or name in TARGET_AGENTS
    )


def fixture_stems(fixtures_dir: Path) -> set[str]:
    """A directory's stem is its name; a file's stem drops one extension."""
    return {p.name if p.is_dir() else p.stem for p in fixtures_dir.iterdir()}


def coverage(
    agents_dir: Path, expected_dir: Path, fixtures_dir: Path
) -> list[AgentCoverage]:
    agents = review_agents(agents_dir)
    by_agent = {agent: AgentCoverage(agent) for agent in agents}
    stems = fixture_stems(fixtures_dir)
    for path in sorted(expected_dir.glob("*.json")):
        entry = _load_entry(path)
        stem = path.stem
        if stem not in stems:
            continue
        for agent, expectation in entry.get("agents", {}).items():
            if agent not in by_agent or not isinstance(expectation, dict):
                continue
            row = by_agent[agent]
            row.fixtures.append(stem)
            clean = is_expected_clean(entry, agent)
            # Target agents: hard is a subset of finding, so a hard-marked clean
            # fixture counts as clean only. Other review agents count any marker.
            if expectation.get("hard") and not (clean and agent in TARGET_AGENTS):
                row.hard.append(stem)
            if clean:
                row.clean.append(stem)
            else:
                row.finding.append(stem)
                seed = _seed_of(expectation, stem)
                row.seeds[seed] = row.seeds.get(seed, 0) + 1
    return [by_agent[agent] for agent in agents]


def _seed_of(expectation: dict, stem: str) -> str:
    calibration = expectation.get("_calibration")
    seed = calibration.get("seed") if isinstance(calibration, dict) else None
    return seed if isinstance(seed, str) and seed else stem


def _load_entry(path: Path) -> dict:
    try:
        entry = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise MalformedExpectedError(f"{path.name}: not valid JSON: {error}") from error
    if not isinstance(entry, dict):
        raise MalformedExpectedError(f"{path.name}: not a JSON object")
    agents = entry.get("agents", {})
    if not isinstance(agents, dict):
        raise MalformedExpectedError(f"{path.name}: `agents` is not a JSON object")
    return entry


def render(rows: list[AgentCoverage]) -> str:
    width = max((len(row.agent) for row in rows), default=5)
    lines = [f"{'agent':<{width}}  fixtures  finding  hard  clean  seeds  gaps"]
    for row in rows:
        gaps = ", ".join(row.gaps()) or "-"
        lines.append(
            f"{row.agent:<{width}}  {len(row.fixtures):>8}  {len(row.finding):>7}"
            f"  {len(row.hard):>4}  {len(row.clean):>5}  {len(row.seeds):>5}  {gaps}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--agents-dir", type=Path, default=REPO_ROOT / "plugins" / "dev-team" / "agents"
    )
    parser.add_argument(
        "--expected-dir", type=Path, default=REPO_ROOT / "evals" / "expected"
    )
    parser.add_argument(
        "--fixtures-dir", type=Path, default=REPO_ROOT / "evals" / "fixtures"
    )
    args = parser.parse_args(argv)
    for directory in (args.agents_dir, args.expected_dir, args.fixtures_dir):
        if not directory.is_dir():
            print(f"error: directory not found: {directory}", file=sys.stderr)
            return 2
    try:
        rows = coverage(args.agents_dir, args.expected_dir, args.fixtures_dir)
    except MalformedExpectedError as error:
        print(f"error: malformed expected file {error}", file=sys.stderr)
        return 2
    print(render(rows))
    short = [row.agent for row in rows if row.gaps()]
    if short:
        print(
            f"\n{len(short)} review agent(s) below the minimum: {', '.join(short)}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
