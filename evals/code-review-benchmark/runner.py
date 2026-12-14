"""Runner for the /code-review benchmark harness (#821).

Per case: checkout the buggy revision -> scope the review to just the
ground-truth files (cost control, default) or the full repo (--full-repo)
-> dispatch `/code-review --path <dir> --json` headlessly -> save raw output
verbatim -> parse findings -> score against ground truth -> review the fixed
revision the same way and score its findings against the fix's new-side
hunks -> append one record to results.jsonl (or skipped.jsonl on any
failure of the buggy side).

`dispatch_fn` and `checkout_fn` are always injected by the caller (cli.py
binds them to a specific adapter + config) — this module never imports an
adapter or shells out to `claude` itself, so it can be unit-tested with
plain callables and no external tools. See `make_isolated_dispatch_fn()` for
the real, production dispatch implementation, built on the existing
`isolated_dispatch.py` (the #842 fix) but kept separate because that module
normalizes away the exact field (`result`) this harness needs.
"""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import report
import scorer

_FENCE_RE = re.compile(r"```(?:json)?\s*\n(.*?)\n```", re.DOTALL)

# `/dev-team:code-review --json`'s `issues[].severity` enum, mapped onto
# `review-value.jsonl`'s `severity_breakdown` counts (#1256).
_SEVERITY_TO_BREAKDOWN_KEY = {
    "error": "errors",
    "warning": "warnings",
    "suggestion": "suggestions",
}

# Recognized source-file extensions per dataset language (#965). A language
# absent from this mapping is treated as "unknown" — see
# `_touches_recognized_source()` for why that means "don't skip."
_SOURCE_EXTENSIONS: dict[str, tuple] = {
    "java": (".java",),
    "javascript": (".js", ".jsx", ".mjs", ".cjs"),
}


# Skip reasons, kept together so a reason is one stable category the report
# can tally. Variable detail (an exception's text) never goes in a reason; it
# goes in the fixed review's separate `error` field.
CHECKOUT_FAILED_REASON = "checkout failed"
NO_BUGGY_GROUND_TRUTH_FILE_REASON = "no ground-truth file on the buggy revision"
UNPARSEABLE_OUTPUT_REASON = "unparseable --json output"
UNPARSEABLE_AFTER_RETRY_SUFFIX = " (after retry)"
NO_NEW_SIDE_LINES_REASON = "fix has no new-side lines (deletion-only or no hunks)"
FIXED_CHECKOUT_FAILED_REASON = "fixed checkout failed"
NO_FIXED_GROUND_TRUTH_FILE_REASON = (
    "fix leaves no ground-truth file on the fixed revision"
)
FIXED_SETUP_ERROR_REASON = "fixed setup error"
FIXED_DISPATCH_TIMED_OUT_REASON = "fixed dispatch timed out"
FIXED_DISPATCH_ERROR_REASON = "fixed dispatch error"
FIXED_DISPATCH_FAILED_REASON = "fixed dispatch failed (timeout or error)"
FIXED_SCORING_ERROR_REASON = "fixed scoring error"


def recognized_source_files(files: Iterable[str], language: str) -> list[str]:
    """The `files` a reviewer treats as source for `language`.

    An unmapped `language` returns every file (safe default) so a future adapter
    for a language not yet in `_SOURCE_EXTENSIONS` never has all its cases
    silently skipped by the check built on this.
    """
    extensions = _SOURCE_EXTENSIONS.get(language)
    if not extensions:
        return list(files)
    return [f for f in files if f.endswith(extensions)]


def _touches_recognized_source(files: list[str], language: str) -> bool:
    """True unless `language` is mapped and none of `files` is source for it."""
    return not _SOURCE_EXTENSIONS.get(language) or bool(
        recognized_source_files(files, language)
    )


def _resolve_ground_truth_hunks(
    case: dict[str, Any],
    checkout_dir: str,
    ground_truth_fn: Callable[[str], list[Any]] | None,
) -> list[dict[str, Any]]:
    """The case's own `ground_truth_hunks`, or `ground_truth_fn(checkout_dir)`'s
    when the case doesn't carry them inline (e.g. BugsJS, whose ground truth
    requires the post-checkout git history). Returns `[]` (never `None`) when
    neither source has hunks — same "empty means skip" contract as before."""
    ground_truth_hunks = list(case.get("ground_truth_hunks") or [])
    if not ground_truth_hunks and ground_truth_fn is not None:
        hunks = ground_truth_fn(checkout_dir)
        ground_truth_hunks = [
            h.to_dict() if hasattr(h, "to_dict") else h for h in hunks
        ]
    return ground_truth_hunks


def _extract_review_json(result_text: str | None) -> dict[str, Any] | None:
    """Parse `/dev-team:code-review --json`'s payload out of a dispatch's final text.

    `/dev-team:code-review --json` is contractually supposed to print the payload
    and nothing else, but models sometimes narrate first, e.g. "Emitting
    the required aggregated JSON per contract:\n\n```json\n{...}" (#963,
    confirmed live — 40% of an early real sweep was lost to exactly this).
    `_FENCE_RE` therefore searches for a fenced block ANYWHERE in the text
    rather than anchoring to the whole string, and tries the LAST fenced
    block first — if a model emits more than one (an inline example ahead
    of the real payload, say), the final one is the more likely candidate
    — falling back to earlier fences, then to parsing the raw text
    directly if no fence exists at all. Returns `None` on total failure —
    the caller logs a skip, never raises.
    """
    if not result_text:
        return None
    text = result_text.strip()
    fence_matches = list(_FENCE_RE.finditer(text))
    for match in reversed(fence_matches):
        try:
            return json.loads(match.group(1).strip())
        except (json.JSONDecodeError, ValueError):
            continue
    try:
        return json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return None


def _agents(review_json: dict[str, Any]) -> list[dict[str, Any]]:
    """The payload's `agents[]` entries that are objects; anything else is dropped."""
    agents = review_json.get("agents")
    return (
        [a for a in agents if isinstance(a, dict)] if isinstance(agents, list) else []
    )


def _agent_issues(agent: dict[str, Any]) -> list[dict[str, Any]] | None:
    """An agent's `issues[]` objects, or None when `issues` is a tally.

    Live payloads sometimes give a count (`0`) or a severity tally
    (`{"error": 0, "warning": 6}`) instead of the list the contract names; the
    findings behind such a tally are not recoverable from that agent's entry.
    An entry with no `issues` key has no issues.
    """
    issues = agent.get("issues", [])
    if not isinstance(issues, list):
        return None
    return [i for i in issues if isinstance(i, dict)]


def _empty_breakdown() -> dict[str, int]:
    return dict.fromkeys(_SEVERITY_TO_BREAKDOWN_KEY.values(), 0)


def _issue_tally(agent: dict[str, Any]) -> tuple[int, dict[str, int]]:
    """`(issues found, severity breakdown)` for an agent that reported a tally."""
    tally = agent.get("issues")
    breakdown = _empty_breakdown()
    if isinstance(tally, dict):
        for severity, count in tally.items():
            key = _SEVERITY_TO_BREAKDOWN_KEY.get(severity)
            if key and isinstance(count, int) and not isinstance(count, bool):
                breakdown[key] += count
        return sum(breakdown.values()), breakdown
    if isinstance(tally, int) and not isinstance(tally, bool):
        return tally, breakdown
    return 0, breakdown


def _issue_counts(agent: dict[str, Any]) -> tuple[int, dict[str, int]]:
    """`(issues found, severity breakdown)` for an agent, listed or tallied."""
    issues = _agent_issues(agent)
    if issues is None:
        return _issue_tally(agent)
    breakdown = _empty_breakdown()
    for issue in issues:
        key = _SEVERITY_TO_BREAKDOWN_KEY.get(issue.get("severity"))
        if key:
            breakdown[key] += 1
    return len(issues), breakdown


def _flatten_findings(review_json: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten the aggregated JSON's `agents[].issues[]` into scorable findings.

    When any agent reported `issues` as a tally instead of a list, its findings
    are recovered from `topFindings[]` (credited to the first agent that entry names)
    so a contract-violating payload does not score as a clean review.
    """
    findings: list[dict[str, Any]] = []
    has_tallied_issues = False
    for agent in _agents(review_json):
        issues = _agent_issues(agent)
        if issues is None:
            has_tallied_issues = True
            continue
        for issue in issues:
            findings.append(
                {
                    "file": issue.get("file"),
                    "line": issue.get("line"),
                    "severity": issue.get("severity"),
                    "confidence": issue.get("confidence"),
                    "message": issue.get("message"),
                    "agentName": agent.get("agentName"),
                }
            )
    top_findings = review_json.get("topFindings")
    if has_tallied_issues and isinstance(top_findings, list):
        seen = {(f["file"], f["line"], f["message"]) for f in findings}
        for entry in top_findings:
            if not isinstance(entry, dict):
                continue
            key = (entry.get("file"), entry.get("line"), entry.get("message"))
            if key in seen:
                continue
            seen.add(key)
            agent_names = entry.get("agents")
            findings.append(
                {
                    "file": entry.get("file"),
                    "line": entry.get("line"),
                    "severity": entry.get("severity"),
                    "confidence": entry.get("confidence"),
                    "message": entry.get("message"),
                    "agentName": agent_names[0]
                    if isinstance(agent_names, list) and agent_names
                    else None,
                }
            )
    return findings


def emit_review_value_rows(
    case: dict[str, Any],
    review_json: dict[str, Any],
    results_dir: Any,
    diff_shape: str = "mixed",
) -> None:
    """Append one `review-value.jsonl` row per dispatched lens (#2051).

    Written BY MECHANISM straight from the parsed `/dev-team:code-review --json`
    payload's `agents[]` list -- which names every agent the panel actually
    dispatched, whether or not it found anything -- rather than by agent
    instruction, the collection bias #2019/#1512 documented in the live
    `/build`/`/code-review` writers of this same file (a round that found
    nothing is markedly less likely to be told to log itself). Every
    dispatched lens gets a row here, including a lens whose `issues` list is
    empty -- the "no-op" case #2019 could not previously observe.

    `source: "harness"` is a value distinct from the live writers'
    `build-checkpoint` / `build-backstop` / `code-review` (see
    `knowledge/telemetry-schema.md`) so harness rows are never silently
    pooled with live ones. Rows land in `results_dir/review-value.jsonl` --
    the harness's own results directory, never `.claude/metrics/` -- which
    is itself a second, structural guarantee against pooling: nothing about
    a harness run writes into the live metrics tree.

    Never called for an unparseable dispatch (`review_json is None`): there
    is no way to attribute a row to a lens without knowing which lenses ran,
    and that failure is already captured by `skipped.jsonl`'s "unparseable
    --json output" reason -- duplicating it here would be a second, weaker
    record of the same fact.
    """
    results_dir = Path(results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(results_dir / "review-value.jsonl", "a", encoding="utf-8") as fh:
        for agent in _agents(review_json):
            agent_name = agent.get("agentName")
            if not agent_name:
                continue
            issues_found, breakdown = _issue_counts(agent)
            row = {
                "timestamp": timestamp,
                "source": "harness",
                "dataset": case["dataset"],
                "project": case["project"],
                "bug_id": case["bug_id"],
                "agents_run": [agent_name],
                "issues_found": issues_found,
                "severity_breakdown": breakdown,
                "outcome": "no-op",  # the harness never applies fixes
                "diff_shape": diff_shape,
            }
            fh.write(json.dumps(row) + "\n")


def _is_inside(path: Path, root: Path) -> bool:
    return path.resolve().is_relative_to(root.resolve())


def _is_plain_file_in(checkout_dir: str, rel_path: str) -> bool:
    """True when `rel_path` is a regular file that is not a symlink and lies
    inside `checkout_dir`. A checked-out repo is untrusted: a symlink or a
    `..` path must not pull in files from elsewhere on disk."""
    src = Path(checkout_dir) / rel_path
    return (
        src.is_file() and not src.is_symlink() and _is_inside(src, Path(checkout_dir))
    )


def _build_scoped_dir(checkout_dir: str, files: list[str]) -> str:
    """Copy only `files` (relative paths) out of `checkout_dir`, preserving
    structure. Symlinks and paths that resolve outside `checkout_dir` are
    skipped, and every copy stays inside the scoped dir."""
    scoped = tempfile.mkdtemp(prefix="crb-scope-")
    try:
        for rel_path in files:
            if not _is_plain_file_in(checkout_dir, rel_path):
                continue
            dst = Path(scoped) / rel_path
            if not _is_inside(dst, Path(scoped)):
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(Path(checkout_dir) / rel_path, dst)
    except BaseException:
        shutil.rmtree(scoped, ignore_errors=True)
        raise
    return scoped


# Bound at import so a test that replaces `subprocess` for the dispatch does not
# intercept the harness's own git calls.
_run_process = subprocess.run
ProcessError = subprocess.SubprocessError
GIT_TIMEOUT_SECONDS = 300
_GITIGNORE_METACHARACTERS = re.compile(r"([*?\[\]!#\\])")


def git_stdout(cwd: str | Path, *args: str, timeout: int = GIT_TIMEOUT_SECONDS) -> str:
    """Run `git <args>` in `cwd` and return its stripped stdout.

    Raises `subprocess.CalledProcessError` on a non-zero exit and
    `subprocess.TimeoutExpired` past `timeout`."""
    completed = _run_process(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=True,
    )
    return completed.stdout.strip()


def _sparse_pattern(path: str) -> str:
    """A non-cone sparse-checkout pattern matching exactly `path` from the root.

    Non-cone patterns follow gitignore rules: `index.js` alone also matches
    `lib/router/index.js`. A leading `/` anchors it, and the metacharacters are
    escaped so a path matches only itself."""
    return "/" + _GITIGNORE_METACHARACTERS.sub(r"\\\1", path)


def _build_scoped_repo(checkout_dir: str, files: list[str]) -> str:
    """A shared clone of `checkout_dir` at its HEAD with only `files` checked out.

    The review sees a real git repository with the project's full history, so
    the tier signals that read history have something to read; the working
    tree holds just the fix files, as the copied scope does. A failure removes
    the half-built directory and re-raises."""
    head = git_stdout(checkout_dir, "rev-parse", "HEAD")
    scoped = tempfile.mkdtemp(prefix="crb-scope-")
    try:
        git_stdout(
            scoped,
            "clone",
            "--quiet",
            "--shared",
            "--no-checkout",
            "--no-tags",
            checkout_dir,
            ".",
        )
        git_stdout(
            scoped,
            "sparse-checkout",
            "set",
            "--no-cone",
            "--",
            *(_sparse_pattern(f) for f in files),
        )
        git_stdout(scoped, "checkout", "--quiet", head)
        # Leave HEAD detached with no branch or remote ref, so no ref reaches
        # a commit after the reviewed revision.
        git_stdout(scoped, "remote", "remove", "origin")
        for ref in git_stdout(scoped, "for-each-ref", "--format=%(refname)").split():
            git_stdout(scoped, "update-ref", "-d", ref)
    except BaseException:
        shutil.rmtree(scoped, ignore_errors=True)
        raise
    return scoped


def _scoped_review_dir(scope: str, checkout_dir: str, files: list[str]) -> str | None:
    """The directory a review runs over: the whole checkout for `full-repo`,
    else just those `files` that are plain files in the checkout: a shared git
    clone at HEAD with only those files in the working tree when the checkout is
    a git repository, otherwise a plain copy.

    Returns `None` when there is nothing to review (a fix-only scope where no
    file is a plain file in the checkout). The caller must then skip the
    review rather than dispatch over an empty directory.
    """
    if scope == "full-repo":
        return checkout_dir
    plain_files = [f for f in files if _is_plain_file_in(checkout_dir, f)]
    if not plain_files:
        return None
    if (Path(checkout_dir) / ".git").exists():
        try:
            return _build_scoped_repo(checkout_dir, plain_files)
        except (OSError, ProcessError) as exc:
            # No usable history: the history signals cannot fire in this review.
            print(
                f"warning: no git history for {checkout_dir} ({exc}); "
                "reviewing a plain copy",
                file=sys.stderr,
            )
    return _build_scoped_dir(checkout_dir, plain_files)


def _remove_dirs(*dirs: str | None) -> None:
    """Delete each directory that was created. A scoped review dir may be the
    checkout itself; removing it twice is harmless."""
    for directory in dirs:
        if directory is not None:
            shutil.rmtree(directory, ignore_errors=True)


def skip_record(
    case: dict[str, Any],
    reason: str,
    raw_output_path: str | None = None,
    cost_usd: float | None = None,
) -> dict[str, Any]:
    """`cost_usd` is `None` (the default) for every skip reason that fires
    before a dispatch happens (checkout failure, no ground truth, no
    recognized source) — nothing was spent. The one skip reason that fires
    *after* a real dispatch ("unparseable --json output", #1000) passes the
    dispatch's actual `cost_usd` through explicitly, since that case still
    cost real money even though it couldn't be scored."""
    return {
        "dataset": case["dataset"],
        "project": case["project"],
        "bug_id": case["bug_id"],
        "skipped": True,
        "reason": reason,
        "raw_output_path": raw_output_path,
        "cost_usd": cost_usd,
    }


# Namespaced: a bare `/code-review` did not reach the plugin's agent roster in
# the benchmark's dispatches (ADR 0049), so the prompt names the plugin's skill.
REVIEW_SKILL = "/dev-team:code-review"


TIER_LOG_RELPATH = Path(".claude") / "metrics" / "model-tiers.jsonl"
TIER_ROWS_FILE = "model-tiers.jsonl"
# Cases run on worker threads and share one saved log.
_TIER_ROWS_LOCK = threading.Lock()


def _save_tier_rows(review_dir: str, raw_path: Path) -> None:
    """Save the review dir's tier-log rows to `<results>/model-tiers.jsonl`.

    The dispatch writes its tier decisions inside the review dir, which the
    runner deletes afterwards. Each row gets a `case` field (the raw file's
    stem, `-fixed` for the fixed side) and an `arm` field (the escalation mode the
    decisions logged). The file is a harness artifact:
    `tier_report.py` reads only unmodified rows under `.claude/metrics/`, so it
    cannot read this file. Rows already saved for the same case and arm are replaced, so a case
    that `--resume` runs again is not counted twice and the other arm's rows
    survive. A missing or unreadable
    log saves nothing."""
    try:
        log_text = (Path(review_dir) / TIER_LOG_RELPATH).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return
    case = raw_path.stem
    rows = []
    for line in log_text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    if not rows:
        return
    arm = next((row["mode"] for row in rows if "mode" in row), None)
    new_rows = [json.dumps({**row, "case": case, "arm": arm}) for row in rows]
    saved_path = raw_path.parent.parent / TIER_ROWS_FILE
    with _TIER_ROWS_LOCK:
        try:
            earlier = saved_path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            earlier = []
        kept = [line for line in earlier if not _is_saved_row(line, case, arm)]
        saved_path.write_text("\n".join([*kept, *new_rows]) + "\n", encoding="utf-8")


def _is_saved_row(line: str, case: str, arm: str | None) -> bool:
    try:
        row = json.loads(line)
    except ValueError:
        return False
    return isinstance(row, dict) and row.get("case") == case and row.get("arm") == arm


def _review_revision(
    dispatch_fn: Callable[[str, str], dict[str, Any]],
    review_dir: str,
    raw_path: Path,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Dispatch `REVIEW_SKILL --json` over `review_dir`, save the raw output
    verbatim to `raw_path`, and return `(dispatch_result, parsed review JSON
    or None)`. Shared by the buggy and fixed sides so both review identically."""
    prompt = f"{REVIEW_SKILL} --path {review_dir} --json"
    dispatch_result = dispatch_fn(prompt, review_dir) or {}
    raw_path.write_text(dispatch_result.get("raw_stdout") or "", encoding="utf-8")
    _save_tier_rows(review_dir, raw_path)
    return dispatch_result, _extract_review_json(dispatch_result.get("result_text"))


def _unparseable_reason(dispatch_result: dict[str, Any]) -> str:
    reason = UNPARSEABLE_OUTPUT_REASON
    if dispatch_result.get("retry_attempted"):
        reason += UNPARSEABLE_AFTER_RETRY_SUFFIX
    return reason


def _describe_error(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"


def _skipped_fixed_review(
    reason: str, cost_usd: float | None = None, error: Exception | None = None
) -> dict[str, Any]:
    """A fixed review that produced no scored result. `reason` is a stable
    category; the text of the exception that caused it, if any, is `error`."""
    skipped: dict[str, Any] = {
        "findings": [],
        "false_positive": False,
        "cost_usd": cost_usd,
        "skipped": True,
        "reason": reason,
    }
    if error is not None:
        skipped["error"] = _describe_error(error)
    return skipped


def _review_fixed_revision(
    ground_truth_hunks: list[dict[str, Any]],
    ground_truth_files: list[str],
    *,
    fixed_checkout_fn: Callable[[str], bool],
    dispatch_fn: Callable[[str, str], dict[str, Any]],
    raw_path: Path,
    scope: str,
    tolerance: int,
    workdir_root: str | None,
) -> dict[str, Any]:
    """Review the fixed revision with the same scope as the buggy review and
    return the record's `fixed_review` entry.

    This function owns the rule for skipping: a fix that wrote no lines
    (`scorer.has_new_side_lines` false) is never dispatched, so
    `scorer.score_fixed`'s precondition always holds when it is called. No
    failure on the fixed side loses the buggy result.
    """
    try:
        has_new_side_lines = scorer.has_new_side_lines(ground_truth_hunks)
    except Exception as exc:  # noqa: BLE001 - a fixed-side crash must not lose the buggy result
        return _skipped_fixed_review(FIXED_SCORING_ERROR_REASON, error=exc)
    if not has_new_side_lines:
        return _skipped_fixed_review(NO_NEW_SIDE_LINES_REASON)

    fixed_dir: str | None = None
    review_dir: str | None = None
    try:
        try:
            fixed_dir = tempfile.mkdtemp(prefix="crb-fixed-", dir=workdir_root)
            if not fixed_checkout_fn(fixed_dir):
                return _skipped_fixed_review(FIXED_CHECKOUT_FAILED_REASON)

            review_dir = _scoped_review_dir(scope, fixed_dir, ground_truth_files)
            if review_dir is None:
                return _skipped_fixed_review(NO_FIXED_GROUND_TRUTH_FILE_REASON)
        except Exception as exc:  # noqa: BLE001 - a fixed-side crash must not lose the buggy result
            return _skipped_fixed_review(FIXED_SETUP_ERROR_REASON, error=exc)

        try:
            dispatch_result, review_json = _review_revision(
                dispatch_fn, review_dir, raw_path
            )
        except subprocess.TimeoutExpired:
            return _skipped_fixed_review(FIXED_DISPATCH_TIMED_OUT_REASON)
        except Exception as exc:  # noqa: BLE001 - a fixed-side crash must not lose the buggy result
            return _skipped_fixed_review(FIXED_DISPATCH_ERROR_REASON, error=exc)
        cost_usd = dispatch_result.get("cost_usd")

        if dispatch_result.get("is_error"):
            return _skipped_fixed_review(FIXED_DISPATCH_FAILED_REASON, cost_usd)
        if review_json is None:
            return _skipped_fixed_review(_unparseable_reason(dispatch_result), cost_usd)
        try:
            findings = _flatten_findings(review_json)
            scored = scorer.score_fixed(
                ground_truth_hunks, findings, tolerance=tolerance
            )
        except Exception as exc:  # noqa: BLE001 - malformed model output must not lose the buggy result
            return _skipped_fixed_review(
                FIXED_SCORING_ERROR_REASON, cost_usd, error=exc
            )
        fixed_review = {
            "findings": findings,
            "false_positive": scored["false_positive"],
            "cost_usd": cost_usd,
        }
        return _with_escalations(fixed_review, review_json)
    finally:
        _remove_dirs(fixed_dir, review_dir)


def _with_escalations(
    record: dict[str, Any], review_json: dict[str, Any]
) -> dict[str, Any]:
    """`record`, with the review's `escalations` copied in when it reports any."""
    if "escalations" in review_json:
        record["escalations"] = review_json["escalations"]
    return record


# The fixed-revision review dispatches the same /code-review a second time.
_FIXED_REVIEW_DISPATCH_MULTIPLIER = 2


def dispatches_per_case(review_fixed: bool) -> int:
    """How many `/code-review` dispatches one case costs."""
    return _FIXED_REVIEW_DISPATCH_MULTIPLIER if review_fixed else 1


def _total_cost(*costs: float | None) -> float | None:
    """Sum of the dispatch costs that are known; `None` when none is."""
    known = [cost for cost in costs if cost is not None]
    return sum(known) if known else None


def run_case(
    case: dict[str, Any],
    *,
    checkout_fn: Callable[[str], bool],
    dispatch_fn: Callable[[str, str], dict[str, Any]],
    results_dir: Any,
    fixed_checkout_fn: Callable[[str], bool] | None = None,
    review_fixed: bool = True,
    ground_truth_fn: Callable[[str], list[Any]] | None = None,
    test_fn: Callable[[str], dict[str, Any]] | None = None,
    scope: str = "fix-only",
    tolerance: int = scorer.DEFAULT_TOLERANCE,
    workdir_root: str | None = None,
    diff_shape: str = "mixed",
) -> dict[str, Any]:
    """Run one BenchmarkCase (as a dict, matching `BenchmarkCase.to_dict()`) end to end.

    `checkout_fn(workdir) -> bool` and `ground_truth_fn(workdir) -> [hunk]`
    (used only when `case["ground_truth_hunks"]` is empty, e.g. BugsJS, whose
    ground truth requires the post-checkout git history) are pre-bound
    closures the caller builds per case — this function has no knowledge of
    which dataset/adapter it's running. `test_fn(checkout_dir) -> dict`,
    when supplied, is called against the full checkout (before any
    `fix-only` scoping copies files out) as a diagnostic sanity check that
    the buggy revision reproduces a failing test; it never gates or skips
    the case, and its result lands in the record as `test_verification`.

    `fixed_checkout_fn(workdir) -> bool`, when supplied and `review_fixed`
    is true, adds a second review of the fixed revision with the same scope
    and the same `dispatch_fn`, recorded as `fixed_review`. A fixed-side
    failure (checkout, dispatch timeout or error, unparseable output) never
    discards the buggy-side result: the fixed side is recorded as skipped
    with its reason. Top-level `cost_usd` is the total of both dispatches.

    `diff_shape` (#2051) is passed straight through to
    `emit_review_value_rows()` -- Defects4J/BugsJS cases are real production
    bug fixes, never test-only, so callers leave it at the default `"mixed"`;
    the recorded-diff adapter's cases pass their own precomputed shape.
    """
    results_dir = Path(results_dir)
    raw_dir = results_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    checkout_dir = tempfile.mkdtemp(prefix="crb-checkout-", dir=workdir_root)
    review_dir: str | None = None
    try:
        if not checkout_fn(checkout_dir):
            return skip_record(case, CHECKOUT_FAILED_REASON)

        ground_truth_hunks = _resolve_ground_truth_hunks(
            case, checkout_dir, ground_truth_fn
        )
        if not ground_truth_hunks:
            return skip_record(case, "no ground-truth hunks")

        ground_truth_files = sorted({h["file"] for h in ground_truth_hunks})

        if not _touches_recognized_source(ground_truth_files, case.get("language", "")):
            return skip_record(case, "ground truth touches no recognized source files")

        test_verification: dict[str, Any] | None = None
        if test_fn is not None:
            try:
                test_verification = test_fn(checkout_dir)
            except Exception as exc:  # noqa: BLE001 - a broken test_fn must not crash the case
                test_verification = {
                    "configured": False,
                    "ran": False,
                    "reproduced": False,
                    "error": str(exc),
                }

        review_dir = _scoped_review_dir(scope, checkout_dir, ground_truth_files)
        if review_dir is None:
            return skip_record(case, NO_BUGGY_GROUND_TRUTH_FILE_REASON)

        raw_name = f"{case['dataset']}-{case['project']}-{case['bug_id']}"
        raw_path = raw_dir / f"{raw_name}.txt"
        dispatch_result, review_json = _review_revision(
            dispatch_fn, review_dir, raw_path
        )
        cost_usd = dispatch_result.get("cost_usd")
        if review_json is None:
            return skip_record(
                case,
                _unparseable_reason(dispatch_result),
                str(raw_path),
                cost_usd=cost_usd,
            )

        findings = _flatten_findings(review_json)
        scored = scorer.score(ground_truth_hunks, findings, tolerance=tolerance)

        record = {
            "dataset": case["dataset"],
            "project": case["project"],
            "bug_id": case["bug_id"],
            "skipped": False,
            "hit": scored["hit"],
            "ground_truth_hunks": ground_truth_hunks,
            "findings": findings,
            "unmatched_findings": scored["unmatched"],
            "raw_output_path": str(raw_path),
            "test_verification": test_verification,
            "cost_usd": cost_usd,
        }
        _with_escalations(record, review_json)
        if review_fixed and fixed_checkout_fn is not None:
            record["fixed_review"] = _review_fixed_revision(
                ground_truth_hunks,
                ground_truth_files,
                fixed_checkout_fn=fixed_checkout_fn,
                dispatch_fn=dispatch_fn,
                raw_path=raw_dir / f"{raw_name}-fixed.txt",
                scope=scope,
                tolerance=tolerance,
                workdir_root=workdir_root,
            )
            record["cost_usd"] = _total_cost(
                cost_usd, record["fixed_review"]["cost_usd"]
            )
        # Written only alongside a completed record: a run killed during the
        # fixed review leaves no record, `--resume` redoes the case, and rows
        # written earlier would be duplicated.
        emit_review_value_rows(case, review_json, results_dir, diff_shape=diff_shape)
        return record
    finally:
        _remove_dirs(checkout_dir, review_dir)


def run_recorded_diff_case(
    case: dict[str, Any],
    *,
    checkout_fn: Callable[[str], bool],
    dispatch_fn: Callable[[str, str], dict[str, Any]],
    results_dir: Any,
    diff_shape: str = "test-only",
    workdir_root: str | None = None,
) -> dict[str, Any]:
    """Run one recorded-diff case (#2051 item 2) end to end.

    Unlike `run_case()`, a recorded-diff case has no ground truth to score
    against — its purpose is purely to give #1964 real `diff_shape:
    "test-only"` `review-value.jsonl` rows, seeded from real `/test-improve`
    Phase-5 diffs. `checkout_fn(workdir) -> bool` materializes the recorded
    diff's file tree into `workdir`; the whole materialized tree is the
    review scope (there is no "ground-truth files" subset to narrow to,
    unlike `run_case()`'s fix-only scoping).

    Returns a lightweight record — never written to `results.jsonl` or
    `skipped.jsonl`. Recall/hit has no meaning for a recorded-diff case;
    mixing a `hit: None` row into those files would corrupt `report.py`'s
    recall math (`_recall()` counts anything but `hit: True` as a miss).
    Append the returned record via `append_recorded_diff_result()` instead.
    """
    results_dir = Path(results_dir)
    raw_dir = results_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    checkout_dir = tempfile.mkdtemp(prefix="crb-recorded-diff-", dir=workdir_root)
    try:
        if not checkout_fn(checkout_dir):
            return {
                "dataset": case["dataset"],
                "project": case["project"],
                "bug_id": case["bug_id"],
                "dispatched": False,
                "reason": CHECKOUT_FAILED_REASON,
                "cost_usd": None,
            }

        raw_path = raw_dir / f"{case['dataset']}-{case['project']}-{case['bug_id']}.txt"
        dispatch_result, review_json = _review_revision(
            dispatch_fn, checkout_dir, raw_path
        )
        cost_usd = dispatch_result.get("cost_usd")
        if review_json is None:
            return {
                "dataset": case["dataset"],
                "project": case["project"],
                "bug_id": case["bug_id"],
                "dispatched": True,
                "reason": _unparseable_reason(dispatch_result),
                "raw_output_path": str(raw_path),
                "cost_usd": cost_usd,
            }

        emit_review_value_rows(case, review_json, results_dir, diff_shape=diff_shape)

        return {
            "dataset": case["dataset"],
            "project": case["project"],
            "bug_id": case["bug_id"],
            "dispatched": True,
            "reason": None,
            "review_value_rows": len(_agents(review_json)),
            "raw_output_path": str(raw_path),
            "cost_usd": cost_usd,
        }
    finally:
        _remove_dirs(checkout_dir)


def append_recorded_diff_result(record: dict[str, Any], results_dir: Any) -> None:
    """Append `record` to `recorded-diff-log.jsonl`, kept out of
    `results.jsonl`/`skipped.jsonl` deliberately (#2051) — see
    `run_recorded_diff_case()`'s docstring for why."""
    results_dir = Path(results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)
    with open(results_dir / "recorded-diff-log.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


def case_key(record_or_case: dict[str, Any]) -> str:
    return f"{record_or_case['dataset']}:{record_or_case['project']}:{record_or_case['bug_id']}"


def already_processed(results_dir: Any, escalation_arm: str | None = None) -> set[str]:
    """Keys already present in results.jsonl or skipped.jsonl — for `--resume`.

    With `escalation_arm`, only that arm's records count, so resuming the `on`
    arm does not skip cases only the `off` arm has run."""
    results_dir = Path(results_dir)
    seen: set[str] = set()
    for name in ("results.jsonl", "skipped.jsonl"):
        path = results_dir / name
        if not path.is_file():
            continue
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except (json.JSONDecodeError, ValueError):
                    continue
                if escalation_arm and record.get("escalation_arm") != escalation_arm:
                    continue
                seen.add(case_key(record))
    return seen


def append_result(
    record: dict[str, Any], results_dir: Any, escalation_arm: str | None = None
) -> None:
    """Append `record` to results.jsonl or skipped.jsonl, per its `skipped` flag.

    `escalation_arm` stamps the record's `escalation_arm` field, which is how
    the report tells the arms apart; every record the run writes (skips
    included) passes through here, so none is left unstamped."""
    if escalation_arm:
        record = {**record, "escalation_arm": escalation_arm}
    results_dir = Path(results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)
    name = "skipped.jsonl" if record.get("skipped") else "results.jsonl"
    with open(results_dir / name, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


def _load_isolated_dispatch():
    """Import the #842 fix's isolated-dispatch module by file path.

    Not a normal importable package (it lives under a plugin skill's
    `scripts/` dir), so this resolves the path relative to the repo root
    rather than assuming it's on `sys.path`.
    """
    repo_root = Path(__file__).resolve().parents[2]
    module_path = (
        repo_root
        / "plugins"
        / "dev-team"
        / "skills"
        / "headless-run"
        / "scripts"
        / "isolated_dispatch.py"
    )
    spec = importlib.util.spec_from_file_location("isolated_dispatch", module_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load isolated_dispatch from {module_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _override_dev_team_plugin_path(home: Path, plugin_path: str) -> None:
    """Rewrite the cell home's copied `installed_plugins.json` so the
    `dev-team@bfinster` entry's `installPath` points at `plugin_path` (#1010).

    Without this, every dispatch loads whatever `copy_auth_state()` carried
    over from the operator's real `~/.claude/plugins/` — the **globally
    cached** plugin install, version-keyed and only refreshed when the
    plugin's `version` string bumps. A live sweep meant to verify a local
    branch's agent/skill change can silently run against a cache that is
    many commits stale, with nothing in the harness surfacing the gap (see
    #1010's repro).

    Best-effort: no-ops if the file is missing, unparseable, or has no
    `dev-team@bfinster` entry (e.g. a bare test cell home) — this override
    is a diagnostic aid for live verification sweeps, not something that
    should ever crash a dispatch.
    """
    installed_path = Path(home) / ".claude" / "plugins" / "installed_plugins.json"
    if not installed_path.is_file():
        return
    try:
        data = json.loads(installed_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return
    entries = data.get("plugins", {}).get("dev-team@bfinster")
    if not entries:
        return
    for entry in entries:
        entry["installPath"] = str(plugin_path)
    installed_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


# #999/#1002: a completed `/dev-team:code-review --json` dispatch occasionally
# narrates having emitted the JSON instead of actually emitting it, even
# after PR #975 hardened the skill's step-7 wording to specifically forbid
# this — confirmed independently on two more cases post-#975 (58-turn and
# 15-turn runs, so not cleanly explained by turn count/context pressure
# alone). A skill-file wording instruction cannot deterministically force
# what the model's literal final turn contains, so this is a harness-side
# backstop instead of a third wording attempt: one cheap follow-up dispatch
# that RESUMES the same session (`--resume`, not a fresh `--session-id`) and
# asks it to restate the already-computed result as raw JSON only. See
# `plans/issue-999-1002-json-narration.md` for the full investigation.
_JSON_RETRY_PROMPT = (
    "Your previous response completed the /code-review --json review, but "
    "its final text did not contain the required JSON object — a narration "
    "or prose summary was returned instead of the payload. Re-emit the "
    "exact same review result you already computed. Your entire response "
    "must be the raw JSON object itself, per the aggregated JSON schema — "
    "no preamble, no markdown fence, no trailing commentary."
)

# Delimiter joining the primary dispatch's raw stdout to the #999/#1002
# retry's raw stdout in the value `run_case` persists to `raw/*.txt` — so a
# retried case's raw-output file still shows both attempts verbatim (never
# silently discards the retry's own output, matching this file's existing
# "never lose data" contract for raw-output persistence).
_RETRY_RAW_DELIMITER = "\n\n--- #999/#1002 JSON-retry follow-up (--resume) ---\n\n"


def _parse_dispatch_wrapper(raw_stdout: str) -> dict[str, Any]:
    """Parse one dispatch's `--output-format json` wrapper stdout into the
    fields `make_isolated_dispatch_fn`'s closure needs: the model's final
    `result` text, whether the run itself reported an error, and its
    `total_cost_usd` (#1000). Shared by both the primary dispatch and the
    #999/#1002 retry-once follow-up so neither duplicates the other's
    parse/extract logic (Design & Architecture Critic finding during this
    plan's review)."""
    result_text = None
    is_error = True
    cost_usd = None
    try:
        wrapper = json.loads(raw_stdout)
        result_text = wrapper.get("result")
        is_error = bool(wrapper.get("is_error"))
        cost_usd = wrapper.get("total_cost_usd")
    except (json.JSONDecodeError, ValueError):
        pass
    return {"result_text": result_text, "is_error": is_error, "cost_usd": cost_usd}


ESCALATION_ENV_VAR = "DEV_TEAM_TIER_ESCALATION"
CLOCK_ENV_VAR = "DEV_TEAM_TIER_CLOCK"


def _apply_review_clock(env: dict[str, str], review_dir: str) -> None:
    """Pin the tier signals' clock to the review dir's HEAD commit date.

    The change-history signals count commits in the 90 days before "now", so a
    historical case reviewed today sees an empty window. A review dir that is
    not a git repository leaves the clock unset, even if one was inherited."""
    env.pop(CLOCK_ENV_VAR, None)
    if not (Path(review_dir) / ".git").exists():
        return
    try:
        env[CLOCK_ENV_VAR] = git_stdout(review_dir, "log", "-1", "--format=%ct", "HEAD")
    except (OSError, ProcessError) as exc:
        print(
            f"warning: no commit date for {review_dir} ({exc}); "
            "the history signals use the wall clock",
            file=sys.stderr,
        )


def _apply_escalation_arm(env: dict[str, str], arm: str | None) -> None:
    """Set the tier-escalation flag in a dispatch's env for the benchmark arm.

    `on` exports the flag as `on`; `off` removes it, so an operator's own
    exported value cannot leak into the off arm. `None` (no arm) leaves the
    env as the harness always had it."""
    if arm == report.ARM_ON:
        env[ESCALATION_ENV_VAR] = report.ARM_ON
    elif arm == report.ARM_OFF:
        env.pop(ESCALATION_ENV_VAR, None)


def make_isolated_dispatch_fn(
    model: str = "sonnet",
    timeout: int = 1800,
    retry_on_unparseable: bool = True,
    retry_timeout: int | None = None,
    plugin_path: str | None = None,
    escalation: str | None = None,
) -> Callable[[str, str], dict[str, Any]]:
    """Build the real, production `dispatch_fn` for `run_case`.

    Reuses `isolated_dispatch`'s scrubbed-env / fresh-session-id isolation
    (the #842 fix) but — unlike `isolated_dispatch.run()` — keeps the
    wrapper JSON's `result` field, which is where `/dev-team:code-review --json`'s
    actual payload lives as the model's final text. Also carries over the
    operator's real Claude Code login (`copy_auth_state()`, #957) —
    unconditionally, unlike the standalone script's opt-in `--preserve-auth`
    — since running this harness at all presupposes the operator's own
    subscription rather than an `ANTHROPIC_API_KEY`.

    `timeout`'s default was raised 900 -> 1800 after #974 (a 900s single-
    file timeout on `defects4j-Lang-23`/`defects4j-Lang-56` reported against
    #967). Investigated live rather than guessed at: a real, uncontended-
    by-design `/code-review --path <dir> --json` dispatch against a
    deliberately trivial 15-line single-file directory (this module's own
    `isolated_dispatch.py`/`copy_auth_state()` machinery, no artificial
    speedup) still cost 28 turns, 1.28M input tokens, and $1.29 — because
    `skills/code-review/SKILL.md` step 3 dispatches its full ~14-agent
    review roster regardless of file count ("fix-only" scope narrows which
    *files* get reviewed, not how many *agents* run); step 4 hands every
    dispatched agent the complete file content. A real Defects4J case
    (`defects4j-Lang-29`, sampled independently the same session) measured
    even higher: 58 turns, 846s of cumulative nested-call API time (vs.
    368s wall clock — only possible with heavy fan-out), $4.48. Neither run
    hit 900s at the concurrency each happened to run under, but the
    numbers make clear that a larger real ground-truth file (Lang-23's is
    536 lines, Lang-56's 1744) reviewed by the same full roster, especially
    under this harness's `--workers` concurrency multiplying the nested
    `claude -p` dispatch count further, can plausibly exceed the old 900s
    ceiling without any hang — the aggregation step itself
    (`skills/code-review/SKILL.md` step 5) is deterministic parsing with no
    LLM call and no loop, ruled out as a hang source. 1800s is deliberate
    headroom for that now-measured real cost, not an arbitrary bump; see
    `cli.py`'s `--timeout` help text and `plans/issue-974-benchmark-
    timeout-fanout.md` for the full investigation.

    `retry_on_unparseable` (#999/#1002, default `True`): when a completed,
    non-error dispatch's `result` text has no parseable `--json` payload
    (per `_extract_review_json()`), issue exactly ONE follow-up dispatch
    that resumes the SAME session (cheap — no work is redone) asking it to
    re-emit only the JSON. Set `False` to disable this backstop (e.g. for a
    retry-on vs. retry-off recurrence-rate comparison, or a cost-sensitive
    sweep) via `cli.py --no-json-retry`.

    `retry_timeout` (#999/#1002, default `None` -> `min(timeout, 300)`):
    the follow-up retry dispatch's own subprocess timeout, deliberately
    NOT the same (large, 1800s-by-default) budget as the primary dispatch.
    The retry's whole premise is that it's a cheap restatement of an
    already-computed result within the same session, not a fresh review —
    reusing the full primary timeout would let a stuck/looping retry cost
    nearly as much wall-clock as the original dispatch, undermining that
    premise (Design & Architecture Critic finding during this plan's
    review). 300s is a reasonable, deliberately conservative ceiling for
    that — not an empirically measured number (no live retry-cost data
    exists yet); override via `cli.py --json-retry-timeout` if a live
    sweep later shows it's too tight or too loose.

    `plugin_path` (#1010): when set, overrides the `dev-team@bfinster` entry
    in the cell home's copied `installed_plugins.json` to point at this
    path instead of the globally cached install `copy_auth_state()` carried
    over — see `_override_dev_team_plugin_path()`. Use this to verify a
    local branch's agent/skill change actually reaches the dispatch, rather
    than silently testing stale cached plugin content.

    `escalation` (`"on"`, `"off"`, or `None`): the tier-escalation benchmark
    arm. `"on"` exports `DEV_TEAM_TIER_ESCALATION=on` to every dispatch (retry
    included); `"off"` removes the variable; `None` leaves the env alone.
    """
    isolated_dispatch = _load_isolated_dispatch()
    effective_retry_timeout = (
        retry_timeout if retry_timeout is not None else min(timeout, 300)
    )

    def dispatch(prompt: str, cwd: str) -> dict[str, Any]:
        home = isolated_dispatch.make_cell_home()
        try:
            isolated_dispatch.copy_auth_state(home)
            if plugin_path:
                _override_dev_team_plugin_path(home, plugin_path)
            session_id = isolated_dispatch.new_session_id()
            env = isolated_dispatch.build_env(home)
            _apply_escalation_arm(env, escalation)
            if escalation:
                _apply_review_clock(env, cwd)
            cmd = isolated_dispatch.build_cmd(prompt, session_id, model, cwd=cwd)
            try:
                proc = subprocess.run(
                    cmd,
                    cwd=cwd,
                    env=env,
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                )
            except subprocess.TimeoutExpired:
                return {
                    "raw_stdout": "",
                    "result_text": None,
                    "is_error": True,
                    "retry_attempted": False,
                }

            raw_stdout = proc.stdout or ""
            parsed = _parse_dispatch_wrapper(raw_stdout)
            result_text = parsed["result_text"]
            cost_usd = parsed["cost_usd"]
            retry_attempted = False

            if (
                retry_on_unparseable
                and not parsed["is_error"]
                and _extract_review_json(result_text) is None
            ):
                retry_attempted = True
                retry_cmd = isolated_dispatch.build_cmd(
                    _JSON_RETRY_PROMPT, session_id, model, cwd=cwd, resume=True
                )
                try:
                    retry_proc = subprocess.run(
                        retry_cmd,
                        cwd=cwd,
                        env=env,
                        check=False,
                        capture_output=True,
                        text=True,
                        timeout=effective_retry_timeout,
                    )
                except subprocess.TimeoutExpired:
                    retry_proc = None
                except Exception:  # noqa: BLE001 - a broken retry must not crash the case
                    retry_proc = None

                if retry_proc is not None:
                    retry_raw_stdout = retry_proc.stdout or ""
                    retry_parsed = _parse_dispatch_wrapper(retry_raw_stdout)
                    if (
                        not retry_parsed["is_error"]
                        and _extract_review_json(retry_parsed["result_text"])
                        is not None
                    ):
                        result_text = retry_parsed["result_text"]
                        # #1000's cost tracking must reflect the real total
                        # spend for this case, including the retry's own cost —
                        # not just the primary dispatch's.
                        if retry_parsed["cost_usd"] is not None:
                            cost_usd = (cost_usd or 0) + retry_parsed["cost_usd"]
                else:
                    retry_raw_stdout = "<retry subprocess failed: timeout or exception, no stdout captured>"
                # #999/#1002 doc-review finding: the retry's own raw stdout must
                # not be silently discarded — raw_dir/*.txt's whole purpose (see
                # `run_case`) is "never lose data even on a parser bug," and a
                # retried case is exactly the scenario this feature targets.
                raw_stdout = raw_stdout + _RETRY_RAW_DELIMITER + retry_raw_stdout

            return {
                "raw_stdout": raw_stdout,
                "result_text": result_text,
                "retry_attempted": retry_attempted,
                "cost_usd": cost_usd,
            }
        finally:
            shutil.rmtree(str(home), ignore_errors=True)

    return dispatch


if __name__ == "__main__":
    sys.stderr.write("runner.py is a library — invoke via cli.py\n")
    raise SystemExit(1)
