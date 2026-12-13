"""Which tier-escalation signals would fire on each benchmark case, before any dispatch.

Run before an escalation-arm sweep to keep only the cases whose files trip a
signal; a case that trips none cannot tell the arms apart. Costs no model spend.

For each case the preflight clones the project once into the cache, checks out
the buggy revision, and runs the real `escalate_tier` signals over the fix's
recognized source files (the files a reviewer examines; a changelog touched by
every commit would otherwise fire `churn` on its own). It reports two clocks:

- `live`: now, which is what a dispatch sees. The change-history signals look at
  the 90 days before now, so a project whose bugs are years old cannot fire
  `churn` or `fix-churn` live.
- `as-of`: the buggy commit's date, which shows what the signals would catch on
  a project with current history.

Usage:
    python3 signal_preflight.py --dataset bugsjs --project Express
    python3 signal_preflight.py --dataset bugsjs --project Express --bug-ids 1,3
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
_SCRIPTS = _HERE.parents[1] / "plugins" / "dev-team" / "scripts"
for _path in (_HERE, _SCRIPTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import escalate_tier
import runner
from adapters import bugsjs_adapter
from adapters.common import BenchmarkCase
from tier_signals import contract

REVIEW_AGENT = "correctness-review"
REVIEW_SKILL_ID = "code-review"
DEFAULT_CACHE = _HERE / ".cache"
# Outside the repo so the project clones are never linted or scanned as repo files.
PREFLIGHT_CLONES = Path.home() / ".cache" / "agentic-dev-team" / "benchmark-preflight"
PREFLIGHT_RUN_ID = "preflight"
NO_SOURCE_FILES_REASON = "no recognized source files"
CLONE_TIMEOUT_SECONDS = 1800
NO_HUNKS_REASON = "no ground-truth hunks"


def fired_signal_ids(
    root: Path, scope_files: list[str], now: float, evidence_dir: Path
) -> list[str]:
    """Ids of the signals that fire for a review of `scope_files` at time `now`."""
    signals, load_errors = escalate_tier.load_signals()
    if load_errors:
        raise RuntimeError(f"signal modules failed to load: {load_errors}")
    model = escalate_tier.read_agent_model(REVIEW_AGENT)
    ctx = contract.Ctx(
        agent=REVIEW_AGENT,
        skill=REVIEW_SKILL_ID,
        task_type=f"{REVIEW_AGENT}:{REVIEW_SKILL_ID}",
        dispatch_kind=contract.DISPATCH_REVIEW,
        scope_files=tuple(scope_files),
        run_id=PREFLIGHT_RUN_ID,
        start_tier=model.declared,
        failed_attempt_tier=None,
        evidence_dir=evidence_dir,
        clock=lambda: now,
        root=root,
        outcome_reader=list,
    )
    results, errors = escalate_tier.run_signals(signals, ctx)
    if errors:
        raise RuntimeError(f"signals raised: {errors}")
    return sorted(result.id for result in results)


def commit_time(root: Path, ref: str) -> float:
    """Committer time of `ref`, in epoch seconds."""
    return float(runner.git_stdout(root, "log", "-1", "--format=%ct", ref))


def preflight_case(
    case: BenchmarkCase, clone_dir: Path, evidence_dir: Path, now: float
) -> dict[str, Any]:
    """One row: the case's source files and the signals each clock fires."""
    hunks = bugsjs_adapter.ground_truth(case, str(clone_dir))
    if not hunks:
        return {
            "bug_id": case.bug_id,
            "files": [],
            "live": [],
            "as_of": [],
            "skipped": NO_HUNKS_REASON,
        }
    files = sorted(
        runner.recognized_source_files({h.file for h in hunks}, case.language)
    )
    row: dict[str, Any] = {"bug_id": case.bug_id, "files": files}
    if not files:
        return row | {"live": [], "as_of": [], "skipped": NO_SOURCE_FILES_REASON}
    buggy_ref = bugsjs_adapter.bug_ref(case, "buggy")
    runner.git_stdout(clone_dir, "checkout", "--quiet", "--force", buggy_ref)
    as_of = commit_time(clone_dir, buggy_ref)
    return row | {
        "live": fired_signal_ids(clone_dir, files, now, evidence_dir),
        "as_of": fired_signal_ids(clone_dir, files, as_of, evidence_dir),
    }


def ensure_clone(repo_url: str, clone_dir: Path) -> None:
    """Clone `repo_url` once; a later run reuses the clone."""
    if (clone_dir / ".git").is_dir():
        return
    dir_existed_before_clone = clone_dir.exists()
    if dir_existed_before_clone and (
        not clone_dir.is_dir() or any(clone_dir.iterdir())
    ):
        raise RuntimeError(f"{clone_dir} exists and is not an empty directory")
    clone_dir.parent.mkdir(parents=True, exist_ok=True)
    try:
        runner.git_stdout(
            clone_dir.parent,
            "clone",
            "--quiet",
            "--",
            repo_url,
            str(clone_dir),
            timeout=CLONE_TIMEOUT_SECONDS,
        )
    except BaseException:
        # A killed clone leaves a partial `.git` that the next run would reuse.
        _remove_partial_clone(clone_dir, should_keep_directory=dir_existed_before_clone)
        raise


def _remove_partial_clone(clone_dir: Path, should_keep_directory: bool) -> None:
    """Remove what a failed clone left; keep a directory the caller supplied."""
    if not should_keep_directory:
        shutil.rmtree(clone_dir, ignore_errors=True)
        return
    for entry in clone_dir.iterdir():
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry, ignore_errors=True)
        else:
            entry.unlink(missing_ok=True)


def format_report(rows: list[dict[str, Any]]) -> str:
    lines = ["bug | files | live | as-of", "--- | --- | --- | ---"]
    for row in rows:
        live = ",".join(row["live"]) or "-"
        as_of = ",".join(row["as_of"]) or "-"
        note = f" ({row['skipped']})" if row.get("skipped") else ""
        lines.append(f"{row['bug_id']} | {len(row['files'])}{note} | {live} | {as_of}")
    live_hits = sum(1 for row in rows if row["live"])
    as_of_hits = sum(1 for row in rows if row["as_of"])
    lines.append(
        f"cases: {len(rows)}; fire live: {live_hits}; fire as-of: {as_of_hits}"
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dataset", choices=["bugsjs"], required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--bug-ids", help="Comma-separated bug IDs; default all.")
    parser.add_argument(
        "--bugsjs-home", default=str(DEFAULT_CACHE / "bugsjs-bug-dataset")
    )
    parser.add_argument("--clone-dir", default=None)
    args = parser.parse_args(argv)

    cases = bugsjs_adapter.list_bugs(args.project, args.bugsjs_home)
    if args.bug_ids:
        wanted = {part.strip() for part in args.bug_ids.split(",")}
        cases = [case for case in cases if case.bug_id in wanted]
    if not cases:
        print("no cases found", file=sys.stderr)
        return 2
    repo_url = (cases[0].extra or {}).get("repo_url")
    if not repo_url:
        print(f"no repository url for {args.project}", file=sys.stderr)
        return 2
    clone_dir = Path(args.clone_dir or PREFLIGHT_CLONES / args.project)
    ensure_clone(repo_url, clone_dir)
    now = time.time()
    with tempfile.TemporaryDirectory() as evidence:
        rows = [preflight_case(case, clone_dir, Path(evidence), now) for case in cases]
    print(format_report(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
