#!/usr/bin/env python3
"""The review-lens roster a diff requires: one computation, two callers.

`/code-review` step 3 dispatches this roster, and the PR review gate
(`hooks/pre_pr_review.py`, through `hooks/lib/review_roster_coverage.py`)
requires every lens in it to have been dispatched. Both call this module,
so the panel a review runs and the panel the gate checks cannot drift.

The roster is `select_lenses.py`'s Scope-eligible lenses, narrowed in order
by step 3's three deterministic gates:

1. change shape (`change_shape.py`): low-yield lenses on a diff with no
   runtime surface, and the prose-only skips.
2. change size (`change_size.py`): on a fast-path diff, every
   `Scope: always` lens not in `keepAgents`.
3. diff signal (`change_impact.py`): `arch-review` and
   `concurrency-review` when the diff proves their subject absent. Not applied
   when the diff left a large binary out of its patch
   (`BranchDiff.omitted_binaries`): the patch is then incomplete, so it cannot
   prove a subject absent.

Not included: lenses step 3 adds on top by other rules (the manifest-
governed framework-reactivity lenses and the SQL detector's `sql-review`).
`--force` and `--agent <name>` bypass the gates; a forced review dispatches
a superset of this roster.

A lens the project disables in `review-config.json` (`"enabled": false`)
is left out too, with the reason `review-config`; step 3 honors the same
flag. The config is read at the merge base of `HEAD` and the repository's
default base ref (`review_gate_hash.default_base_ref`), whatever range the
caller diffs, never from the working tree or the branch's own commits. So
the branch under review cannot narrow its own required roster, and every
roster computation for one checkout reads the same config. A missing or malformed config disables nothing.

The CLI reads the diff through `branch_diff.read_branch_diff`,
the reader the gate itself uses, so both see the same file list and patch.

`required_roster()` returns `None`, never a short roster, when the resolver
cannot read its registry. Stdlib-only.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_PLUGIN_ROOT = _HERE.parents[2]
for _path in (_HERE, _PLUGIN_ROOT / "scripts", _PLUGIN_ROOT / "hooks" / "lib"):
    if str(_path) not in sys.path:
        sys.path.append(str(_path))

import branch_diff  # type: ignore[import-not-found]
import change_impact
import change_shape
import change_size
import review_gate_hash  # type: ignore[import-not-found]
import select_lenses  # type: ignore[import-not-found]

# The resolver warning that means the roster is incomplete, not annotated.
_UNREADABLE_REGISTRY_PREFIX = "unreadable-registry:"

# Names of the gates that narrow the roster, as `skipped` reports them.
GATE_REVIEW_CONFIG = "review-config"
GATE_CHANGE_SHAPE = "change-shape"
GATE_CHANGE_SIZE = "change-size"
GATE_DIFF_SIGNAL = "diff-signal"

_REVIEW_CONFIG_FILE_NAME = "review-config.json"
_GIT_TIMEOUT_SECONDS = 30


def _scope_always_lenses() -> set[str]:
    roster, _warnings = select_lenses.build_review_roster(
        _PLUGIN_ROOT / "agents", _PLUGIN_ROOT / "knowledge" / "agent-registry.md"
    )
    return {name for name, scope, _ in roster if scope == select_lenses.SCOPE_ALWAYS}


def _git_stdout(root: str, *args: str) -> str | None:
    """`git <args>` stdout in `root`, or `None` on any failure."""
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            timeout=_GIT_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        # ValueError: output that is not UTF-8 text.
        return None
    return completed.stdout if completed.returncode == 0 else None


def _disabled_lenses(root: str | None) -> set[str]:
    """Lenses `review-config.json` disables, read at the merge base of
    `HEAD` and the default base ref. Every caller resolves the same commit,
    and the branch's own commits cannot change it. No base, no config, or a
    malformed one disables nothing: the gate then requires more, not less."""
    if root is None:
        return set()
    base_ref = review_gate_hash.default_base_ref(
        Path(root), timeout=_GIT_TIMEOUT_SECONDS
    )
    merge_base = base_ref and _git_stdout(root, "merge-base", base_ref, "HEAD")
    if not merge_base:
        return set()
    config_text = _git_stdout(
        root, "show", f"{merge_base.strip()}:{_REVIEW_CONFIG_FILE_NAME}"
    )
    if config_text is None:
        return set()
    try:
        agents = json.loads(config_text)["agents"]
        return {
            name
            for name, settings in agents.items()
            if isinstance(settings, dict) and settings.get("enabled") is False
        }
    except (ValueError, KeyError, TypeError, AttributeError):
        return set()


def required_roster(
    files: list[str],
    added: list[str] | None,
    numstat: str,
    patch: str,
    root: str | None = None,
    apply_diff_signal: bool = True,
) -> dict | None:
    """`{"lenses": [...], "skipped": {lens: gate}}` for a diff, or `None`.

    `files`/`added` come from `git diff --name-status`, `numstat` from
    `git diff --numstat`, `patch` from `git diff --no-color`, all over the
    same range. `added=None` means no change-type data: added-only lenses
    then match like plain globs (the resolver's fail-safe widening).
    `root` is the checkout `review-config.json` is read from; `None`
    disables nothing. `apply_diff_signal=False` skips the diff-signal gate.
    """
    lenses, warnings = select_lenses.resolve_lenses(
        files, None if added is None else set(added), root=root
    )
    if any(w.startswith(_UNREADABLE_REGISTRY_PREFIX) for w in warnings):
        return None

    skipped: dict[str, str] = {}
    for lens in sorted(_disabled_lenses(root)):
        skipped.setdefault(lens, GATE_REVIEW_CONFIG)
    for lens in change_shape.lenses_to_skip(files):
        skipped.setdefault(lens, GATE_CHANGE_SHAPE)
    size = change_size.evaluate(numstat.splitlines())
    if size["qualifiesForFastPath"]:
        for lens in _scope_always_lenses() - set(size["keepAgents"]):
            skipped.setdefault(lens, GATE_CHANGE_SIZE)
    if apply_diff_signal:
        for lens in change_impact.evaluate(patch, extra_files=files)["skipLenses"]:
            skipped.setdefault(lens, GATE_DIFF_SIGNAL)

    kept = [lens for lens in lenses if lens not in skipped]
    return {
        "lenses": kept,
        "skipped": {lens: gate for lens, gate in skipped.items() if lens in lenses},
    }


def roster_from_diff(diff, root: str | None) -> dict | None:
    """`required_roster()`'s result for a `BranchDiff`, or `None` when the
    roster cannot be trusted: the resolver failed, or a non-empty diff left
    no lens at all. The diff-signal gate is skipped when the diff omitted a
    large binary from its patch. The CLI and the PR gate both call this, so
    they agree."""
    result = required_roster(
        diff.files,
        diff.added,
        diff.numstat,
        diff.patch,
        root=root,
        apply_diff_signal=not diff.omitted_binaries,
    )
    if result is None or (diff.files and not result["lenses"]):
        return None
    return result


def _omitted_binaries_note(omitted: tuple[str, ...]) -> str:
    return (
        f"diff-signal gate not applied: {len(omitted)} binary file(s) over "
        f"{branch_diff.BINARY_PATCH_CAP_BYTES // (1024 * 1024)} MiB omitted: "
        f"{', '.join(omitted)}"
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--since",
        metavar="REF",
        help="review range REF...HEAD; omit for uncommitted changes (unstaged + staged)",
    )
    args = parser.parse_args(argv)

    targets = [f"{args.since}...HEAD"] if args.since else [None, "--cached"]
    cwd = str(Path.cwd())
    try:
        diff = branch_diff.read_branch_diff(branch_diff.git_diff_runner(cwd, targets))
    except (OSError, subprocess.SubprocessError) as error:
        print(f"ERROR: git diff failed: {error}", file=sys.stderr)
        return 1
    result = roster_from_diff(diff, cwd)
    if result is None:
        print("ERROR: the lens roster could not be computed", file=sys.stderr)
        return 1
    if diff.omitted_binaries:
        print(_omitted_binaries_note(diff.omitted_binaries), file=sys.stderr)
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
