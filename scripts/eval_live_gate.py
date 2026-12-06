#!/usr/bin/env python3
"""Live eval gate: run each agent pair alone and write the agents' output as `actuals.json`.

Each pair graded by `verdict` or `finding_ids` is dispatched through
`model_effort.dispatch.dispatch_pair`, one pool process per pair, so the agent sees
only its own staged fixture under an opaque name and nothing of `evals/expected`.
`scripts/eval_grade.py` grades the result:

    {"<stem>": {"agents": {"<agent>": <the agent's JSON object, as printed>
                                    | {"harness_error": {"class": ..., "detail": ...}}}}}

A pair that fails is recorded under its class and never stops the others. A pair
graded any other way (rubric, dispatch_set, tests_pass) is not dispatched and stays
`no_output` in the grader, as before.

    --only A,B             dispatch only these agents
    --plan plan.json       dispatch only the plan's `misses` (from eval_cache.py --plan);
                           with --emit-skills-manifest, list only the skills pairs it misses
    --out actuals.json     where to write the result; rewritten after each finished pair, so
                           a killed run keeps the pairs it completed
    --jobs N               pairs in flight at once (default 1)
    --max-pairs N          refuse, exit 2, when more than N pairs would be dispatched
    --emit-skills-manifest PATH
                           write {"<stem>": ["<skill>", ...]} for the skills pairs and exit

Exit codes: 0 actuals written (pairs may still have failed; the grader judges), 2 usage
error or refusal.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import multiprocessing
import os
import sys
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path
from typing import NamedTuple

_SCRIPTS_DIR = Path(__file__).resolve().parent
for _path in (_SCRIPTS_DIR, _SCRIPTS_DIR / "lib"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import eval_grade
from model_effort import dispatch
from model_effort.errors import UsageError
from model_effort.fixtures import fixture_index
from model_effort.grader_config import REGISTRY_GRADERS, GraderKind
from model_effort.paths import EvalPaths
from model_effort.runner import DEFAULT_TRIAL_TIMEOUT_SECONDS

EXIT_USAGE = 2

# Outcome -> class, in one place. A trial's own outcome (timeout, CLI error, tool
# violation, no JSON) is mapped by `dispatch.OUTCOME_CLASS`; the table below covers
# the pairs that never reach a trial or whose worker died.
# dispatch_pair raised: the agent cannot be set up (UnknownAgentError,
# AgentFrontmatterError, WriteCapableAgentError) or something unexpected failed.
CLASS_FOR_RAISED_ERROR = dispatch.CLASS_DISPATCH_ERROR
CLASS_FOR_MISSING_FIXTURE = dispatch.CLASS_DISPATCH_ERROR  # no fixture has the stem
CLASS_FOR_LOST_WORKER = dispatch.CLASS_DISPATCH_ERROR  # the pool process died
CLASS_FOR_NO_JSON = dispatch.CLASS_PARSE_FAILURE  # a pass that carried no object
# Pairs graded by these registry graders are dispatched; all others stay `no_output`.
DISPATCHED_GRADERS = REGISTRY_GRADERS[GraderKind.EXPECTED_FINDINGS]
AGENTS_BLOCK = "agents"
SKILLS_BLOCK = "skills"


class PairJob(NamedTuple):
    """One agent pair to run; `fixture` is None when no fixture has the pair's stem."""

    stem: str
    agent: str
    fixture: str | None
    task: str | None
    claude_bin: str
    timeout: float
    paths: EvalPaths


def harness_error(error_class: str, detail: str | None) -> dict:
    """The record `eval_grade.py` reads as a pair that produced no output."""
    return {
        eval_grade.HARNESS_ERROR_KEY: {"class": error_class, "detail": detail or ""}
    }


def run_pair(job: PairJob) -> dict:
    """Run one pair in this process; return its actuals entry, never raise."""
    if job.fixture is None:
        return harness_error(
            CLASS_FOR_MISSING_FIXTURE, f"no fixture has the stem {job.stem!r}"
        )
    try:
        result = dispatch.dispatch_pair(
            Path(job.fixture),
            job.agent,
            job.task,
            job.claude_bin,
            job.timeout,
            job.paths,
        )
    except Exception as error:  # noqa: BLE001 - a failed pair must not stop the rest
        return harness_error(CLASS_FOR_RAISED_ERROR, f"{type(error).__name__}: {error}")
    if result.native is not None:
        if eval_grade.HARNESS_ERROR_KEY in result.native:
            # The grader reads that key as "no output for this pair", so an agent
            # that prints it would escape grading.
            return harness_error(
                CLASS_FOR_NO_JSON,
                f"the agent's JSON object has the reserved key {eval_grade.HARNESS_ERROR_KEY!r}",
            )
        return result.native
    return harness_error(result.error_class or CLASS_FOR_NO_JSON, result.detail)


def pair_executor(jobs: int) -> ProcessPoolExecutor:
    """A pool whose worker serves one pair and exits, so no interpreter runs two pairs.

    `runner.run_cli_process` assumes one thread (`preexec_fn`, per-thread signal masks),
    and a fresh interpreter per pair keeps one pair's signal and process state from
    reaching the next. `max_tasks_per_child` needs a non-fork start method.
    """
    return ProcessPoolExecutor(
        max_workers=jobs,
        mp_context=multiprocessing.get_context("spawn"),
        max_tasks_per_child=1,
    )


def _lost_worker(error: Exception) -> dict:
    return harness_error(CLASS_FOR_LOST_WORKER, f"{type(error).__name__}: {error}")


def _run_alone(job: PairJob) -> dict:
    """Run one job in a fresh single-worker pool, so a worker that dies is this pair's fault."""
    with pair_executor(1) as pool:
        try:
            return pool.submit(run_pair, job).result()
        except Exception as error:  # noqa: BLE001 - the retry's death is the pair's class
            return _lost_worker(error)


def _actuals_of(entries: dict[tuple[str, str], dict]) -> dict:
    actuals: dict = {}
    for (stem, agent), entry in sorted(entries.items()):
        actuals.setdefault(stem, {AGENTS_BLOCK: {}})[AGENTS_BLOCK][agent] = entry
    return actuals


def _run_batch(
    jobs: list[PairJob], workers: int, record: Callable[[PairJob, dict], None]
) -> list[PairJob]:
    """Run `jobs` in one pool and record each result; return the jobs a dead worker failed.

    A worker that dies breaks its whole pool: every pair still pending, and any
    later `submit`, raises `BrokenProcessPool`, not only the pair that killed it.
    """
    broken: list[PairJob] = []
    futures = {}
    with pair_executor(workers) as pool:
        for job in jobs:
            try:
                futures[pool.submit(run_pair, job)] = job
            except BrokenProcessPool:
                broken.append(job)
        for future in as_completed(futures):
            job = futures[future]
            try:
                record(job, future.result())
            except BrokenProcessPool:
                broken.append(job)
            except Exception as error:  # noqa: BLE001 - a failed pair must not stop the rest
                record(job, _lost_worker(error))
    # Back in the order given, so a retry runs the pairs in a stable order.
    failed = {id(job) for job in broken}
    return [job for job in jobs if id(job) in failed]


def dispatch_all(
    jobs: list[PairJob],
    workers: int,
    publish: Callable[[dict], None] = lambda actuals: None,
) -> dict:
    """Run every job and return the actuals, keyed stem -> agents -> agent.

    `publish` receives the actuals so far each time a pair finishes, so a run that
    is killed keeps what it completed.

    The pairs a dead worker failed run again in a fresh pool of the same size. Only
    the pairs that break that pool as well run one at a time, a pool each, and a pair
    that kills its worker alone is recorded as lost.
    """
    entries: dict[tuple[str, str], dict] = {}

    def record(job: PairJob, entry: dict) -> None:
        entries[(job.stem, job.agent)] = entry
        publish(_actuals_of(entries))

    broken = _run_batch(jobs, workers, record)
    if broken:
        broken = _run_batch(broken, workers, record)
    for job in broken:
        record(job, _run_alone(job))
    return _actuals_of(entries)


def _split(value: str) -> set | None:
    return {item.strip() for item in value.split(",") if item.strip()} or None


def _load_misses(plan_path: Path) -> set:
    """The pair keys the plan says need dispatch.

    Raises:
        UsageError: the plan is not a JSON object with a `misses` list.
    """
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        misses = plan["misses"]
        if not isinstance(misses, list) or not all(isinstance(m, str) for m in misses):
            raise TypeError("misses is not a list of pair keys")
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise UsageError(f"cannot read plan {plan_path}: {error}") from error
    return set(misses)


def _plan_misses(args: argparse.Namespace) -> set | None:
    return _load_misses(Path(args.plan)) if args.plan else None


def select_jobs(args: argparse.Namespace, paths: EvalPaths) -> list[PairJob]:
    """The agent pairs to run: graded by an in-scope grader, named by --only, a miss in --plan."""
    misses = _plan_misses(args)
    index = fixture_index(paths.fixtures_dir)
    jobs = []
    for pair in eval_grade.iter_pairs(
        paths.expected_dir, _split(args.only), {AGENTS_BLOCK}
    ):
        if eval_grade.entry_grader(pair.block, pair.espec) not in DISPATCHED_GRADERS:
            continue
        if misses is not None and pair.key not in misses:
            continue
        located = index.get(pair.stem)
        task = pair.espec.get("task")
        jobs.append(
            PairJob(
                stem=pair.stem,
                agent=pair.name,
                fixture=str(located[0]) if located else None,
                task=task if isinstance(task, str) and task.strip() else None,
                claude_bin=args.claude_bin,
                timeout=args.timeout,
                paths=paths,
            )
        )
    return jobs


def skills_manifest(paths: EvalPaths, only: set | None, misses: set | None) -> dict:
    """{stem: [skill, ...]} for the skills pairs (those in `misses`, when given), with no expectation."""
    manifest: dict = {}
    for pair in eval_grade.iter_pairs(paths.expected_dir, only, {SKILLS_BLOCK}):
        if misses is not None and pair.key not in misses:
            continue
        manifest.setdefault(pair.stem, []).append(pair.name)
    return manifest


def _write_json(path: Path, value: dict) -> None:
    """Write `value` so a reader, or a kill mid-write, never sees a partial file."""
    partial = path.with_name(f".{path.name}.partial")
    partial.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    os.replace(partial, path)


def _parser() -> argparse.ArgumentParser:
    default = EvalPaths.default()
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    ap.add_argument(
        "--only", default="", help="comma-separated agent names; empty means all"
    )
    ap.add_argument(
        "--plan", help="plan.json from eval_cache.py --plan: dispatch only its misses"
    )
    ap.add_argument("--out", help="where to write actuals.json")
    ap.add_argument("--jobs", type=int, default=1, help="pairs in flight at once")
    ap.add_argument(
        "--max-pairs", type=int, help="refuse (exit 2) above this many pairs"
    )
    ap.add_argument("--emit-skills-manifest", metavar="PATH")
    ap.add_argument("--claude-bin", default="claude")
    ap.add_argument("--timeout", type=float, default=DEFAULT_TRIAL_TIMEOUT_SECONDS)
    ap.add_argument("--expected-dir", type=Path, default=default.expected_dir)
    ap.add_argument("--fixtures-dir", type=Path, default=default.fixtures_dir)
    ap.add_argument("--agents-dir", type=Path, default=default.agents_dir)
    ap.add_argument("--plugin-root", type=Path, default=default.plugin_root)
    return ap


def main(argv: list[str]) -> int:
    ap = _parser()
    args = ap.parse_args(argv)
    if not args.out and not args.emit_skills_manifest:
        ap.error("--out is required unless --emit-skills-manifest is given")
    if args.jobs < 1:
        ap.error("--jobs must be at least 1")
    paths = dataclasses.replace(
        EvalPaths.default(),
        expected_dir=args.expected_dir,
        fixtures_dir=args.fixtures_dir,
        agents_dir=args.agents_dir,
        plugin_root=args.plugin_root,
    )
    if not paths.expected_dir.is_dir():
        print(f"error: expected dir not found: {paths.expected_dir}", file=sys.stderr)
        return EXIT_USAGE

    try:
        if args.emit_skills_manifest:
            manifest = skills_manifest(paths, _split(args.only), _plan_misses(args))
            _write_json(Path(args.emit_skills_manifest), manifest)
            return 0
        jobs = select_jobs(args, paths)
    except UsageError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_USAGE
    print(f"pairs to dispatch: {len(jobs)}", flush=True)
    if args.max_pairs is not None and len(jobs) > args.max_pairs:
        print(
            f"error: {len(jobs)} pairs exceed --max-pairs {args.max_pairs}: nothing was "
            "dispatched. Narrow the run with --only or --plan, or raise the limit.",
            file=sys.stderr,
        )
        return EXIT_USAGE
    out = Path(args.out)
    _write_json(out, {})
    _write_json(
        out, dispatch_all(jobs, args.jobs, lambda actuals: _write_json(out, actuals))
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
