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
is its own seed. Minimums are in DEFAULT_PROFILE: other review agents need 5
fixtures, 2 hard and 1 clean; a target agent needs 12 fixtures, 8 finding, 2
hard and 2 clean, and its finding fixtures need at least 3 seeds with no seed
supplying more than half of them. A threshold profile is data: DEFAULT_PROFILE
holds those minimums and is what runs without a flag.

`--lens-validation` swaps in LENS_VALIDATION_PROFILE: the agents are the
selector's `validation_roster()`, a case is finding or clean by the lens
harness's own rule (a case it cannot convert counts toward nothing), and each
lens needs the profile's finding, clean and seed minimums with no seed over its
maximum share. Each short count prints as its own line, and every seed over the
share prints too, even when seeds are short. The Defects4J and BugsJS
bug lists in evals/code-review-benchmark/fixtures add finding cases to
BENCHMARK_LENS, one per bug row, seeded by project.

Exit codes: 0 every review agent meets the minimums, 1 at least one does not,
2 a directory is missing, an expected file is malformed (invalid JSON, not
an object, or `agents` not an object), or the lens roster cannot be read.
Every expected file is validated, with or without a fixture.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
_PACKAGE_PARENT = REPO_ROOT / "scripts" / "lib"
if str(_PACKAGE_PARENT) not in sys.path:
    sys.path.insert(0, str(_PACKAGE_PARENT))

from lens_validation.case_grading import UnconvertibleCaseError, grading_spec
from model_effort import external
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


def review_agents(agents_dir: Path) -> list[str]:
    names = (path.name[: -len(".md")] for path in agents_dir.glob("*.md"))
    return sorted(
        name
        for name in names
        if name.endswith(REVIEW_AGENT_SUFFIX[: -len(".md")]) or name in TARGET_AGENTS
    )


@dataclass(frozen=True)
class Thresholds:
    fixtures: int
    finding: int
    hard: int
    clean: int
    seeds: int
    max_seed_share: Fraction = Fraction(1, 2)


class LensRosterError(Exception):
    """The selector's registry roster is empty, so its roster cannot be trusted."""


def lens_roster(agents_dir: Path) -> list[str]:
    """Every lens the selector can return: its `validation_roster()`.

    The selector fails open to an empty registry roster, leaving only the
    manifest-governed lenses; gating that would pass a corpus for lenses it
    never checked.
    """
    selector = external.select_lenses()
    names = [name for name, _tag in selector.validation_roster(agents_dir)]
    if not set(names) - set(selector.MANIFEST_GOVERNED):
        raise LensRosterError(
            "the lens roster is empty: the selector's registry is unreadable"
        )
    return names


def lens_expects_no_finding(entry: dict, agent: str) -> bool | None:
    """The classification the lens harness grades by; None when it skips the case."""
    try:
        return grading_spec(agent, entry).expects_no_finding
    except UnconvertibleCaseError:
        return None


@dataclass(frozen=True)
class Profile:
    """What a coverage run checks: the agents, how a case classifies, and the minimums.

    An agent meets `per_agent[agent]`, or `base` with no entry. `classify` returns
    whether an expected entry is clean for an agent, or None for a case that does
    not count. With `every_seed_over_share`, an agent short on seeds still has its
    seed shares checked, and every seed over the maximum share is reported, not
    only the largest.
    """

    base: Thresholds
    per_agent: Mapping[str, Thresholds] = field(default_factory=dict)
    roster: Callable[[Path], list[str]] = review_agents
    classify: Callable[[dict, str], bool | None] = is_expected_clean
    every_seed_over_share: bool = False

    def thresholds(self, agent: str) -> Thresholds:
        return self.per_agent.get(agent, self.base)


DEFAULT_PROFILE = Profile(
    base=Thresholds(fixtures=5, finding=0, hard=2, clean=1, seeds=0),
    per_agent={
        agent: Thresholds(fixtures=12, finding=8, hard=2, clean=2, seeds=3)
        for agent in TARGET_AGENTS
    },
)


LENS_VALIDATION_PROFILE = Profile(
    base=Thresholds(
        fixtures=0, finding=80, hard=0, clean=20, seeds=8, max_seed_share=Fraction(1, 4)
    ),
    roster=lens_roster,
    classify=lens_expects_no_finding,
    every_seed_over_share=True,
)


# Real-bug benchmarks (Defects4J, BugsJS) count as finding cases for this lens.
BENCHMARK_LENS = "correctness-review"
# (file-stem suffix, CSV delimiter, bug-id column); the Defects4J suffix is the
# longer one, so it is tried first.
BENCHMARK_FILES = (
    ("-active-bugs", ",", "bug.id"),
    ("-bugs", ";", "ID"),
)


class MalformedBenchmarkError(Exception):
    """A benchmark CSV cannot be read, is not valid CSV, or lacks its bug-id column."""


@dataclass(frozen=True)
class BenchmarkCase:
    case_id: str
    seed: str


def benchmark_cases(fixtures_dir: Path) -> list[BenchmarkCase]:
    """Each bug row of the benchmark's `<project>-active-bugs.csv` or `<project>-bugs.csv`.

    A Defects4J file is comma-separated with a `bug.id` column; a BugsJS file is
    semicolon-separated with an `ID` column. A bug's patch is not another case,
    and a project list holds counts, not cases. The seed is the project.
    A missing directory yields no cases.
    """
    if not fixtures_dir.is_dir():
        return []
    cases = []
    for path in sorted(fixtures_dir.glob("*.csv")):
        for suffix, delimiter, id_column in BENCHMARK_FILES:
            if path.stem.endswith(suffix):
                project = path.stem[: -len(suffix)]
                cases.extend(_bug_rows(path, project, delimiter, id_column))
                break
    return cases


def _bug_rows(
    path: Path, project: str, delimiter: str, id_column: str
) -> list[BenchmarkCase]:
    try:
        with path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle, delimiter=delimiter)
            if id_column not in (reader.fieldnames or ()):
                raise MalformedBenchmarkError(f"{path}: no `{id_column}` column")
            ids = [row.get(id_column) or "" for row in reader]
    except (OSError, UnicodeDecodeError, csv.Error) as error:
        raise MalformedBenchmarkError(f"{path}: {error}") from error
    return [
        BenchmarkCase(f"{project}-{bug_id.strip()}", project)
        for bug_id in ids
        if bug_id.strip()
    ]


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

    def gaps(self, profile: Profile = DEFAULT_PROFILE) -> list[str]:
        found = [short.terse() for short in self.shortfalls(profile)]
        return [*found, *(over.terse() for over in self.seed_share_gaps(profile))]

    def gap_lines(self, profile: Profile) -> list[str]:
        """One sentence per gap, each naming the agent."""
        need = profile.thresholds(self.agent)
        sentences = [short.sentence() for short in self.shortfalls(profile)]
        sentences.extend(over.sentence(need) for over in self.seed_share_gaps(profile))
        return [f"{self.agent}: {sentence}" for sentence in sentences]

    def shortfalls(self, profile: Profile) -> list[Shortfall]:
        need = profile.thresholds(self.agent)
        counts = [
            ("fixtures", len(self.fixtures), need.fixtures),
            ("finding", len(self.finding), need.finding),
            ("hard", len(self.hard), need.hard),
            ("clean", len(self.clean), need.clean),
        ]
        if need.seeds:
            counts.append(("seeds", len(self.seeds), need.seeds))
        return [Shortfall(*count) for count in counts if count[1] < count[2]]

    def seed_share_gaps(self, profile: Profile) -> list[SeedShareGap]:
        """The seeds over their allowed share: the largest only, unless the profile names every one.

        Too few seeds already fail the agent, so they hide the share gap unless
        the profile reports every seed over its share.
        """
        need = profile.thresholds(self.agent)
        if not need.seeds:
            return []
        if len(self.seeds) < need.seeds and not profile.every_seed_over_share:
            return []
        share = need.max_seed_share
        over = [
            SeedShareGap(stem, count, len(self.finding))
            for stem, count in self.seeds.items()
            if count * share.denominator > len(self.finding) * share.numerator
        ]
        if profile.every_seed_over_share:
            return sorted(over, key=lambda gap: (-gap.count, gap.seed))
        return [max(over, key=lambda gap: (gap.count, gap.seed))] if over else []


@dataclass(frozen=True)
class Shortfall:
    label: str
    have: int
    minimum: int

    def terse(self) -> str:
        return f"{self.have}/{self.minimum} {self.label}"

    def sentence(self) -> str:
        return (
            f"{self.label} has {self.have}, needs {self.minimum}, "
            f"short by {self.minimum - self.have}"
        )


@dataclass(frozen=True)
class SeedShareGap:
    seed: str
    count: int
    finding: int

    def terse(self) -> str:
        return f"seed {self.seed} supplies {self.count}/{self.finding} finding"

    def sentence(self, need: Thresholds) -> str:
        share = Fraction(self.count, self.finding)
        return (
            f"{self.terse()} ({float(share):.2%}), "
            f"over the {float(need.max_seed_share):.2%} maximum"
        )


def fixture_stems(fixtures_dir: Path) -> set[str]:
    """A directory's stem is its name; a file's stem drops one extension."""
    return {p.name if p.is_dir() else p.stem for p in fixtures_dir.iterdir()}


def coverage(
    agents_dir: Path,
    expected_dir: Path,
    fixtures_dir: Path,
    profile: Profile = DEFAULT_PROFILE,
    benchmark: Sequence[BenchmarkCase] = (),
) -> list[AgentCoverage]:
    agents = profile.roster(agents_dir)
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
            clean = profile.classify(entry, agent)
            if clean is None:
                continue
            row = by_agent[agent]
            row.fixtures.append(stem)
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
    if BENCHMARK_LENS in by_agent:
        row = by_agent[BENCHMARK_LENS]
        for case in benchmark:
            row.fixtures.append(case.case_id)
            row.finding.append(case.case_id)
            row.seeds[case.seed] = row.seeds.get(case.seed, 0) + 1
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


def render(rows: list[AgentCoverage], profile: Profile = DEFAULT_PROFILE) -> str:
    width = max((len(row.agent) for row in rows), default=5)
    lines = [f"{'agent':<{width}}  fixtures  finding  hard  clean  seeds  gaps"]
    for row in rows:
        gaps = ", ".join(row.gaps(profile)) or "-"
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
    parser.add_argument(
        "--lens-validation",
        action="store_true",
        help="check each lens in the selector's validation roster against the "
        "lens-validation minimums",
    )
    parser.add_argument(
        "--benchmark-fixtures-dir",
        type=Path,
        default=REPO_ROOT / "evals" / "code-review-benchmark" / "fixtures",
        help="Defects4J and BugsJS data counted in --lens-validation mode",
    )
    args = parser.parse_args(argv)
    profile = LENS_VALIDATION_PROFILE if args.lens_validation else DEFAULT_PROFILE
    for directory in (args.agents_dir, args.expected_dir, args.fixtures_dir):
        if not directory.is_dir():
            print(f"error: directory not found: {directory}", file=sys.stderr)
            return 2
    try:
        benchmark = (
            benchmark_cases(args.benchmark_fixtures_dir) if args.lens_validation else ()
        )
        rows = coverage(
            args.agents_dir, args.expected_dir, args.fixtures_dir, profile, benchmark
        )
    except MalformedExpectedError as error:
        print(f"error: malformed expected file {error}", file=sys.stderr)
        return 2
    except MalformedBenchmarkError as error:
        print(f"error: malformed benchmark file {error}", file=sys.stderr)
        return 2
    except LensRosterError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(render(rows, profile))
    short = [row.agent for row in rows if row.gaps(profile)]
    if args.lens_validation:
        for row in rows:
            for line in row.gap_lines(profile):
                print(line)
    if short:
        print(
            f"\n{len(short)} review agent(s) below the minimum: {', '.join(short)}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
