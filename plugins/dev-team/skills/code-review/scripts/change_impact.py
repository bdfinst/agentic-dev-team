#!/usr/bin/env python3
"""Architectural-impact gate for expensive structural lenses.

`arch-review` is `Scope: always` and opus-tier: it runs on every non-empty
changeset, including diffs that cannot possibly exhibit what it looks for.
Its declared scope is ADR compliance, **layer boundary violations**,
**dependency direction**, and pattern consistency — all of which are
properties of a codebase's *structure*. A diff that adds a guard clause
inside an existing function, with no import change, no new or moved file, no
manifest edit, and no public-interface change, has not moved any boundary
for it to evaluate.

This is the third gate in the same family, applied after the existing two
(`select_lenses.py`'s `Scope:` eligibility, then `change_shape.py`'s
runtime-surface gate, then `change_size.py`'s diff-size gate). It narrows by
*architectural signal* rather than by file type or diff size.

## Fail-safe, and deliberately include-biased

Any file this module cannot classify, any diff it cannot parse, and any empty
input all count as architectural impact and keep every lens. The gate can only
ever remove a lens it can prove has nothing to look at. Mirrors
`change_shape.py`'s own fail-safe posture — see that module.

## Which lenses are gated, and why

Two, on the same test: the lens's subject must be *provably absent* from the
diff, not merely unlikely to appear in it.

- `arch-review` — its subject is structure, so a diff with no structural
  signal (below) has moved no boundary for it to evaluate.
- `concurrency-review` (#1975) — its subject is races, async ordering,
  idempotency, and shared-state safety, none of which can arise where no
  concurrency primitive appears in the diff's added, removed, **or context**
  lines. The context lines are load-bearing in that sentence: a body-only
  edit adding `self._counter += 1` inside an existing locked block carries no
  primitive of its own, and an earlier draft of this gate dropped the lens on
  exactly that diff — the shape most likely to introduce a race. Scanning the
  hunk's context closes it for any primitive within the diff's context
  window; a shared-state mutation whose only synchronization lives further
  away than that window is the residual limit, recorded here rather than
  claimed away.

`domain-review` is the obvious next candidate and is deliberately NOT gated
here. Its scope includes "business logic placement", and putting business
logic into a controller method body is a real domain violation introduced by
a *body-only* edit with no structural signal at all — exactly the diff shape
this gate would skip. Gating it would create a silent coverage hole.

The same evidence-first discipline `verification-mode.md` applies to
tier-down opt-ins applies here: gate the one lens whose scope is
unambiguously structural, record the skip (`review-value.jsonl`'s
`dispatch_purpose`/agent split, #1624), and let measured data authorize
widening `GATED_LENSES` — not intuition about which lens "probably" no-ops.

Stdlib-only. See docs/python-hook-contract.md.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

_HOOKS_LIB_DIR = Path(__file__).resolve().parents[3] / "hooks" / "lib"
if str(_HOOKS_LIB_DIR) not in sys.path:
    sys.path.append(str(_HOOKS_LIB_DIR))

from stdin_guard import read_stdin_or_exit  # type: ignore[import-not-found]

#: Lens -> the impact signals that justify dispatching it. A lens is dropped
#: only when NONE of its signals are present. Grow this map from #1624's
#: measured per-agent data, not from intuition (see module docstring).
GATED_LENSES = {
    "arch-review": frozenset(
        {"structure", "dependency", "manifest", "infra", "interface", "adr"}
    ),
    # #1975. Admitted on the same footing as arch-review, NOT on the "this
    # lens probably no-ops" intuition the module docstring rejects: every
    # category in concurrency-review's own charter (race conditions, async
    # pitfalls, idempotency, shared-state safety) requires a concurrency
    # primitive to be present. A changeset with none anywhere in its hunks —
    # changed lines or surrounding context — has no shared state to race and
    # no async ordering to get wrong; the lens's subject is *absent from
    # everything the diff shows*, a stronger claim than a measured low yield
    # and the same one that authorized gating arch-review on structural
    # signals. See the module docstring for the residual limit.
    "concurrency-review": frozenset({"concurrency"}),
}

#: The subset of signals that are *architectural*. Kept distinct from the full
#: signal set so `hasArchitecturalImpact` keeps meaning what its name says
#: after #1975 added a non-architectural signal: a diff whose only signal is
#: `concurrency` has moved no boundary, and must not start reporting
#: architectural impact (which would also silently un-gate arch-review).
_ARCHITECTURAL_SIGNALS = frozenset(
    {"structure", "dependency", "manifest", "infra", "interface", "adr"}
)

#: Dependency-manifest basenames. A change here can move dependency direction
#: without touching a single source line.
_MANIFEST_NAMES = frozenset(
    {
        "package.json",
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "pyproject.toml",
        "setup.py",
        "setup.cfg",
        "requirements.txt",
        "requirements-dev.txt",
        "poetry.lock",
        "pipfile",
        "go.mod",
        "go.sum",
        "cargo.toml",
        "cargo.lock",
        "pom.xml",
        "build.gradle",
        "build.gradle.kts",
        "settings.gradle",
        "gemfile",
        "gemfile.lock",
        "composer.json",
        "composer.lock",
    }
)

_MANIFEST_SUFFIXES = (".csproj", ".fsproj", ".vbproj", ".sln")

#: Path fragments that mark deployment/runtime topology.
_INFRA_SEGMENTS = frozenset({"terraform", "helm", "k8s", "kubernetes", ".github"})
_INFRA_NAMES = frozenset(
    {"dockerfile", "docker-compose.yml", "docker-compose.yaml", "procfile", "makefile"}
)
_INFRA_SUFFIXES = (".tf", ".tfvars")

#: Import / dependency-edge declarations across the languages this plugin
#: supports. Matched against ADDED and REMOVED lines only — a changed import
#: is a changed dependency edge, which is precisely arch-review's subject.
_IMPORT_RE = re.compile(
    r"""^\s*(?:
        import\b            # JS/TS, Python, Java, Go, Kotlin, Swift
      | from\s+\S+\s+import\b
      | export\s+.*\bfrom\b # JS/TS re-export
      | using\s+[A-Z]       # C# namespace import
      | \#include\b         # C/C++
      | use\s+[\w:\\]+      # Rust, PHP
      | require_relative\b  # Ruby
      | package\s+\w        # Java/Go package declaration
    )""",
    re.VERBOSE,
)

#: CommonJS/dynamic imports are rarely at line start — the idiomatic form is
#: `const db = require('./db')` or `await import('./x')`. Searched anywhere in
#: the line rather than anchored, unlike `_IMPORT_RE`.
_INLINE_IMPORT_RE = re.compile(r"\b(?:require|import)\s*\(\s*['\"]")

#: Public-surface declarations. A new or removed public symbol changes what
#: other layers may couple to, even with no import change.
_INTERFACE_RE = re.compile(
    r"""^\s*(?:
        export\b
      | public\s+(?:class|interface|record|enum|struct|static|abstract|sealed|async|\w+\s+\w+\s*\()
      | protected\s+\w
      | internal\s+\w
      | module\.exports\b
      | __all__\s*=
      | declare\s+(?:module|namespace)\b
      | (?:class|interface|trait|protocol)\s+[A-Z]
    )""",
    re.VERBOSE,
)

_ADR_RE = re.compile(r"(^|/)(docs/)?adr/|(^|/)adr-\d|(^|/)\d{4}-.*\.md$", re.IGNORECASE)

#: Concurrency primitives across the languages this plugin supports (#1975).
#: Matched against ADDED and REMOVED lines alike: *removing* a lock is a
#: concurrency change precisely as much as adding one, and it is the shape
#: most likely to introduce a race.
#:
#: Deliberately broad, including the very common `async`/`await`. Breadth is
#: the safe direction here — a false positive only *keeps* a lens (costing one
#: dispatch), while a miss silently drops the one lens that reviews races. In
#: an async-heavy codebase this will match most diffs, which is the correct
#: outcome, not a tuning failure: async ordering is squarely this lens's
#: subject. The savings come from the synchronous diffs, which are the
#: majority in this repo's own hook/script tree.
#: Case-SENSITIVE on purpose. The type-name tokens (`Condition`, `Queue`,
#: `Arc`, `Atomic*`, `Concurrent*`, `Mutex`, …) are identifiers, and folding
#: case makes them match ordinary English instead: `if condition:`,
#: `queue = []`, `arc = math.atan2(y, x)`, `# applied atomically` all matched
#: under `re.IGNORECASE`, which would have kept the lens on a large share of
#: the synchronous diffs this gate exists to skip. The lowercase forms that
#: genuinely occur in code are spelled out instead (`lock`, `unlock`,
#: `deadlock`, `queue.`, `go func`, `sync.`, `chan`, `tokio`, `async`,
#: `await`). The one deliberate non-`\b` construct is `[._]lock\b`, which
#: catches the single most common Python form — `with self._lock:` — that a
#: leading `\b` cannot match (the char before `lock` is `_`, itself a word
#: character). It is written that way rather than as a bare `lock\b` so it
#: does not fire on every occurrence of "block".
_CONCURRENCY_RE = re.compile(
    r"""(?:
        \basync\b | \bawait\b
      | \bPromise\s*\.\s*(?:all|race|any|allSettled)\b
      | \basyncio\b | \bthreading\b | \bmultiprocessing\b
      | \bconcurrent\.futures\b | \b(?:Thread|Process)PoolExecutor\b
      | \bnew\s+Thread\b | \bThread\s*\( | \bthread\.(?:start|join)\b
      | \bsynchronized\b | \bvolatile\b | \bInterlocked\b | \bMonitor\s*\.
      | \b(?:un|dead)?lock\b | [._]lock\b
      | \b(?:R?Lock|RwLock|RWMutex|Mutex|Semaphore|Condition|Barrier)\b
      | \bQueue\b | \bqueue\s*\. | \bdeque\b
      | \bWaitGroup\b | \bsync\.\w | \bgo\s+\w+\s*\( | \bchan\s+\w | <-\s*\w
      | \bCompletableFuture\b | \bExecutorService\b | \bTask\s*\.\s*Run\b
      | \bConcurrent\w* | \bAtomic\w* | \bSharedArrayBuffer\b
      | \btokio\b | \bArc\b | \bspawn\s*\( | \bnew\s+Worker\b
    )""",
    re.VERBOSE,
)


def _normalize(path: str) -> str:
    text = str(path or "").replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text


def classify_path(path: str) -> set:
    """Signals implied by a path alone, independent of its content."""
    name = _normalize(path)
    if not name:
        return set()
    parts = [p.lower() for p in name.split("/") if p]
    base = parts[-1] if parts else ""
    signals = set()
    if base in _MANIFEST_NAMES or base.endswith(_MANIFEST_SUFFIXES):
        signals.add("manifest")
    if base in _INFRA_NAMES or base.endswith(_INFRA_SUFFIXES):
        signals.add("infra")
    if any(seg in _INFRA_SEGMENTS for seg in parts[:-1]):
        signals.add("infra")
    if _ADR_RE.search(name):
        signals.add("adr")
    return signals


def analyze_diff(diff_text: str) -> dict:
    """Extract architectural-impact signals from a unified diff.

    Returns `{"signals": sorted list, "files": [...], "parsed": bool}`.
    `parsed` is False when the input yielded no recognizable diff structure —
    the caller treats that as "assume impact", never as "no impact".
    """
    signals = set()
    files = []
    saw_structure_marker = False
    parsed = False

    current = None
    for raw in (diff_text or "").splitlines():
        if raw.startswith("diff --git "):
            parsed = True
            current = None
            continue
        if raw.startswith(
            (
                "new file mode",
                "deleted file mode",
                "rename from",
                "rename to",
                "copy from",
            )
        ):
            signals.add("structure")
            saw_structure_marker = True
            continue
        if raw.startswith("+++ "):
            target = raw[4:].strip()
            if target != "/dev/null":
                current = target.removeprefix("b/")
                files.append(current)
                signals |= classify_path(current)
            continue
        if raw.startswith("--- "):
            source = raw[4:].strip()
            if source != "/dev/null":
                name = source.removeprefix("a/")
                signals |= classify_path(name)
            continue
        if raw.startswith("@@"):
            parsed = True
            continue
        if not raw or raw[0] not in "+-":
            # Context lines are evidence for the CONCURRENCY probe only.
            # A body-only edit inside an already-concurrent function (adding
            # `self._counter += 1` inside a locked block) carries no primitive
            # on its own changed line, but the enclosing `async def` / `with
            # self._lock:` is right there in the hunk. Ignoring it dropped the
            # one lens that reviews races on exactly the diff shape most likely
            # to introduce one. Deliberately not extended to the architectural
            # signals: an import that merely *sits near* a change is not a
            # changed dependency edge, which is what those signals must mean.
            if _CONCURRENCY_RE.search(raw):
                signals.add("concurrency")
            continue
        if raw.startswith(("+++", "---")):
            continue
        content = raw[1:]
        if _IMPORT_RE.match(content) or _INLINE_IMPORT_RE.search(content):
            signals.add("dependency")
        if _INTERFACE_RE.match(content):
            signals.add("interface")
        if _CONCURRENCY_RE.search(content):
            signals.add("concurrency")

    _ = saw_structure_marker
    return {"signals": sorted(signals), "files": sorted(set(files)), "parsed": parsed}


def evaluate(diff_text: str, extra_files=()) -> dict:
    """Decide which gated lenses this diff cannot exercise.

    `extra_files` supplements the diff's own file list — useful when the
    caller already has a `--name-only` list and the diff is truncated.

    Returns `{"signals", "hasArchitecturalImpact", "skipLenses", "reason"}`.
    `skipLenses` is empty whenever the gate cannot prove a lens has nothing
    to look at.
    """
    analysis = analyze_diff(diff_text)
    signals = set(analysis["signals"])
    for path in extra_files or ():
        signals |= classify_path(path)

    if not analysis["parsed"]:
        return {
            "signals": sorted(signals),
            "hasArchitecturalImpact": True,
            "skipLenses": [],
            "reason": "diff-not-parseable-assuming-impact",
        }

    skip = sorted(
        lens for lens, required in GATED_LENSES.items() if not (signals & required)
    )
    return {
        "signals": sorted(signals),
        "hasArchitecturalImpact": bool(signals & _ARCHITECTURAL_SIGNALS),
        "skipLenses": skip,
        "reason": None if skip else "gating-signal-present",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--diff-from",
        default="-",
        help="Path to a unified diff; '-' (default) reads stdin.",
    )
    parser.add_argument(
        "--files",
        nargs="*",
        default=(),
        help="Optional additional changed paths (e.g. from git diff --name-only).",
    )
    args = parser.parse_args(argv)

    try:
        diff_text = (
            read_stdin_or_exit("--diff-from")
            if args.diff_from == "-"
            else Path(args.diff_from).read_text(encoding="utf-8")
        )
    except OSError:
        diff_text = ""

    print(json.dumps(evaluate(diff_text, args.files), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
