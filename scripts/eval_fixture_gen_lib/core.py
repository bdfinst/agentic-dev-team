"""Generate a labelled eval fixture by mutating a clean seed fixture.

A seed profile (see `mutations_spec.py`) says which mutations a clean seed
supports and, for each, the file edits that apply it and the finding it plants.
`generate` applies the edits to an in-memory copy of the seed tree and builds the
matching `evals/expected` entry, so a mutation that cannot apply writes nothing.
Nothing here reads the clock or a random source: the same seed and mutation give
the same bytes.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path

from .near_names import identifying_names, moved, opcodes

GENERATOR = "scripts/eval_fixture_gen.py"
PLAN_SCRIPTS = Path(__file__).resolve().parents[2] / "plugins" / "dev-team" / "scripts"
# A seed file a plan script writes from `plan.md`; a mutated plan gets it rewritten.
DERIVED_FILES = {
    "plan_falsifiers.json": "plan_falsifiers.py",
    "plan_waves.json": "plan_waves.py",
}
# A planted defect is usually reported twice: as the unmet criterion and as its
# uncovered scenario or balance issue. The cap leaves room for both.
PLANTED_FINDING_ALLOWANCE = 2
# A finding is near a changed line when its line is at most this far from it; a
# reviewer's line numbers drift by a few lines. Places are one window either side
# apart, so every changed line of a long hunk is within the window of one.
NEAR_WINDOW = 5
# A lens whose answers sit on neighbouring lines takes the exact line instead: the
# constants of adjacent acceptance criteria are on adjacent lines. A deleted check
# leaves only its neighbours to point at, so there a report of a neighbour's own
# criterion still counts as near.
NEAR_WINDOW_BY_LENS = {"spec-compliance-review": 0}
# The block keys that say how an agent's output is read; a derived entry keeps
# the seed's, and falls back to the profile's when the seed leaves one implicit.
CONFIG_KEYS = ("grader", "task", "statusField", "findingFields", "requiredFields")


class MutationError(Exception):
    """A mutation cannot apply; the message names the seed and what failed."""


@dataclass(frozen=True)
class MutationKind:
    name: str
    noun: str  # what `--index` counts, for messages
    indexed: bool = True


@dataclass(frozen=True)
class Near:
    """Where a planted defect is, besides the lines the edit changes.

    `names` are words a correct report of the site quotes; `generate` keeps only
    those that identify the site (see `near_names`). `exact` are kept as given, such
    as a criterion's wordings. `places` are further
    `(file, seed line)` spots a correct report may point at, such as the other
    module of a circular import or the spec line of an unmet criterion; a place
    may add a third item, its own window in place of `NEAR_WINDOW`.
    """

    names: tuple[str, ...] = ()
    places: tuple[tuple, ...] = ()
    exact: tuple[str, ...] = ()


@dataclass(frozen=True)
class Target:
    """One thing a mutation can act on: a criterion, a branch, or the rename.

    `finding_id` is None when the mutation preserves behavior, which makes the
    derived fixture clean. `match` adds the constraints that scope the planted
    finding's entry beyond its keywords (`fields`, `textFields`, `severityAnyOf`).
    `provenance` is appended to the calibration note. `blocked` says why a target
    cannot yield an unambiguous label.
    """

    summary: str
    edits: tuple = ()
    finding_id: str | None = None
    keywords: tuple[str, ...] = ()
    match: dict = field(default_factory=dict)
    near: Near | None = None
    provenance: str = ""
    blocked: str | None = None
    # Extra findings the cap allows beyond the seed's, in place of the default
    # PLANTED_FINDING_ALLOWANCE, when a run showed the reviewer reports more.
    cap_allowance: int | None = None
    cap_basis: str = ""


@dataclass(frozen=True)
class SeedProfile:
    """`verdicts` is the status value of a clean and of a defective derivative;
    None leaves the status ungraded, for a contract that fixes no verdict."""

    stem: str
    agent: str
    targets: dict[str, tuple[Target, ...]]
    config_fallback: dict = field(default_factory=dict)
    verdicts: tuple[str | None, str | None] = ("pass", "fail")


@dataclass(frozen=True)
class Generated:
    stem: str
    tree: dict[str, str]
    entry: dict


MUTATIONS: dict[str, MutationKind] = {}
SEEDS: dict[str, SeedProfile] = {}


# Module that first registered each ("mutation" | "seed", key), for the collision error.
_REGISTRANTS: dict[tuple[str, str], str] = {}


def _register(registry: dict, noun: str, key: str, value: object) -> None:
    """Add `value` to `registry`, refusing a key that is already taken."""
    if key in registry:
        first = _REGISTRANTS.get((noun, key), "an unknown module")
        raise ValueError(
            f"duplicate {noun} key {key!r}: already registered by {first}; "
            f"register each {noun} once, or give this one a different key"
        )
    registry[key] = value
    # Frame 0 is here, 1 is the register_* function, 2 is the module that called it.
    _REGISTRANTS[(noun, key)] = sys._getframe(2).f_globals.get("__name__", "?")


def register_mutation(kind: MutationKind) -> None:
    _register(MUTATIONS, "mutation", kind.name, kind)


def register_seed(profile: SeedProfile) -> None:
    _register(SEEDS, "seed", profile.stem, profile)


def generate(
    seed: str, mutation: str, index: int | None, fixtures_dir: Path, expected_dir: Path
) -> Generated:
    kind = MUTATIONS.get(mutation)
    if kind is None:
        raise MutationError(
            f"unknown mutation {mutation!r}; known: {sorted(MUTATIONS)}"
        )
    profile = SEEDS.get(seed)
    if profile is None:
        raise MutationError(
            f"{seed}: no mutation profile; known seeds: {sorted(SEEDS)}"
        )
    targets = profile.targets.get(mutation)
    if targets is None:
        raise MutationError(f"{seed}: {mutation} is not defined for this seed")
    if kind.indexed:
        if index is None:
            raise MutationError(
                f"{seed}: {mutation} needs --index (a {kind.noun} number)"
            )
    elif index is not None:
        raise MutationError(f"{seed}: {mutation} takes no --index")
    else:
        index = 1
    if not 1 <= index <= len(targets):
        raise MutationError(
            f"{seed}: cannot apply {mutation}: {kind.noun} {index} does not exist "
            f"(the fixture has {len(targets)}, numbered 1 to {len(targets)})"
        )
    target = targets[index - 1]
    where = f"{seed}: cannot apply {mutation} to {kind.noun} {index}"
    if target.blocked:
        raise MutationError(f"{where}: {target.blocked}")

    seed_dir = fixtures_dir / seed
    seed_file = expected_dir / f"{seed}.json"
    if not seed_dir.is_dir() or not seed_file.is_file():
        raise MutationError(f"{seed}: the seed fixture or its expected file is missing")
    try:
        seed_entry = json.loads(seed_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise MutationError(
            f"{seed}: the seed's expected file is unreadable: {error}"
        ) from error
    agents = seed_entry.get("agents") if isinstance(seed_entry, dict) else None
    if not isinstance(agents, dict) or not isinstance(agents.get(profile.agent), dict):
        raise MutationError(
            f"{seed}: the seed's expected file has no `agents.{profile.agent}` object"
        )
    try:
        seed_tree = load_tree(seed_dir)
        tree = dict(seed_tree)
        for edit in target.edits:
            edit.apply(tree)
        regenerate_derived_files(tree)
    except MutationError as error:
        raise MutationError(f"{where}: {error}") from error

    stem = f"{seed}-{mutation}-{index}" if kind.indexed else f"{seed}-{mutation}"
    label = f"{mutation}:{index}" if kind.indexed else mutation
    near = target.near
    window = NEAR_WINDOW_BY_LENS.get(profile.agent, NEAR_WINDOW)
    places = changed_places(seed_tree, tree, near.places, window) if near else []
    if near:
        near = replace(
            near,
            names=identifying_names(
                near.names, near.exact, seed_tree, tree, near.places
            ),
            exact=(),
        )
    return Generated(
        stem,
        tree,
        build_entry(
            profile, seed_entry, stem, label, replace(target, near=near), places, window
        ),
    )


def changed_places(
    seed: dict[str, str],
    mutant: dict[str, str],
    extra: tuple[tuple, ...] = (),
    window: int = NEAR_WINDOW,
) -> list[dict]:
    """The `{"file", "line"}` places a correct report of the mutant's change points at.

    A reviewer reads the mutant, so lines are the mutant's. A replaced or added
    run of lines is covered by places a window either side apart; a deleted run by the
    line above and the line below. Each `extra` place is a seed line, moved to
    where the edit left it; a third item is that place's own window, for a place
    whose neighbours are other answers, such as the lines of a spec's criteria.
    """
    places: list[tuple] = []
    for path in sorted(mutant):
        if mutant[path] == seed.get(path):
            continue
        after = mutant[path].splitlines()
        for tag, _, _, first, last in opcodes(seed.get(path, ""), mutant[path]):
            if tag == "equal":
                continue
            lines = (
                [*range(first + 1, last + 1)]
                if last > first
                else [
                    number for number in (first, first + 1) if 1 <= number <= len(after)
                ]
            )
            places += [(path, number) for number in _spaced(lines, window)]
    for path, line, *own in extra:
        where = moved(seed.get(path, ""), mutant.get(path, ""), line)
        places.append((path, where, *own))
    return [
        {"file": path, "line": line, **({"within": own[0]} if own else {})}
        for path, line, *own in dict.fromkeys(places)
    ]


def _spaced(lines: list[int], window: int) -> list[int]:
    """Every `2 * window + 1`-th line of a run, and its last, so no line is out of reach."""
    picked = lines[: len(lines) : 2 * window + 1]
    return [*picked, lines[-1]] if lines and picked[-1] != lines[-1] else picked


def build_entry(
    profile: SeedProfile,
    seed_entry: dict,
    stem: str,
    label: str,
    target: Target,
    places: list[dict] | None = None,
    window: int = NEAR_WINDOW,
) -> dict:
    seed_block = seed_entry.get("agents", {}).get(profile.agent, {})
    block = {
        key: value
        for key in CONFIG_KEYS
        if (value := seed_block.get(key, profile.config_fallback.get(key))) is not None
    }
    planted = target.finding_id is not None
    if not planted and seed_block.get("expectedFindingIds"):
        raise MutationError(
            f"{profile.stem}: cannot apply {label}: the seed already labels findings, "
            f"so a derivative that plants none ({target.summary}) cannot be clean"
        )
    status = profile.verdicts[1 if planted else 0]
    if "statusField" in block and status is not None:
        block["expectedStatus"] = status
    if not planted:
        block["clean"] = True
    # A seed that already carries findings keeps its labels; the planted one is added.
    block["expectedFindingIds"] = list(seed_block.get("expectedFindingIds", []))
    if planted:
        block["expectedFindingIds"].append(
            {
                "id": target.finding_id,
                "anyOf": list(target.keywords),
                **target.match,
                **(
                    {"near": _near_label(target.near, places, window)}
                    if target.near
                    else {}
                ),
            }
        )
    seed_cap = _seed_cap(seed_block, profile)
    measured = planted and target.cap_allowance is not None
    allowance = (
        target.cap_allowance
        if measured
        else (PLANTED_FINDING_ALLOWANCE if planted else 0)
    )
    block["maxFindings"] = seed_cap + allowance
    cap_note = f"the seed's cap of {seed_cap}" + (
        f" plus {allowance} for the planted finding" if planted else ""
    )
    measured_note = f" {target.cap_basis}" if measured and target.cap_basis else ""
    block["_calibration"] = {
        "source": "generated",
        "generator": GENERATOR,
        "mutation": label,
        "seed": profile.stem,
        "note": (
            f"Label follows from the mutation: {target.summary}. maxFindings is "
            f"{cap_note}, "
            + (
                "raised after a live run."
                if measured
                else "not measured against a live run."
            )
            + measured_note
            + (f" {target.provenance}" if target.provenance else "")
        ),
    }
    verdict = f"reports {target.finding_id}" if planted else "reports nothing"
    return {
        "fixture": stem,
        "description": f"Generated from {profile.stem}: {target.summary}; a correct review {verdict}.",
        "applicableAgents": [profile.agent],
        "agents": {profile.agent: block},
    }


def _near_label(near: Near, places: list[dict] | None, window: int) -> dict:
    label: dict = {}
    if near.names:
        label["names"] = list(near.names)
    label["places"] = places or []
    label["within"] = window
    return label


def regenerate_derived_files(tree: dict[str, str]) -> None:
    """Rewrite each `DERIVED_FILES` entry the tree holds from its `plan.md`."""
    names = [name for name in DERIVED_FILES if name in tree]
    if not names:
        return
    plan = read_file(tree, "plan.md")
    with tempfile.TemporaryDirectory() as scratch:
        plan_path = Path(scratch) / "plan.md"
        plan_path.write_text(plan, encoding="utf-8", newline="\n")
        tree.update(
            {name: _run_plan_script(DERIVED_FILES[name], plan_path) for name in names}
        )


def _run_plan_script(script: str, plan_path: Path) -> str:
    result = subprocess.run(
        [sys.executable, str(PLAN_SCRIPTS / script), str(plan_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode != 0:
        raise MutationError(
            f"{script} rejects the mutated plan: {result.stderr.strip()}"
        )
    return result.stdout


def _seed_cap(block: dict, profile: SeedProfile) -> int:
    if "maxFindings" in block:
        return block["maxFindings"]
    issue_max = block.get("issueCount", {}).get("max")
    if issue_max is None:
        raise MutationError(
            f"{profile.stem}: the {profile.agent} block sets neither maxFindings nor "
            "issueCount.max, so no finding cap can be derived"
        )
    return issue_max


def write_generated(
    generated: Generated, fixtures_dir: Path, expected_dir: Path
) -> list[Path]:
    """Write the derived fixture and entry; replace only earlier generator output.

    Both are staged beside their final paths and renamed into place, so a write
    that fails part-way leaves no half-written fixture for a later run to take
    for hand-written work. The entry goes first: an entry without its fixture
    directory still reads as generated, but a directory without an entry would not.
    """
    stem = generated.stem
    target_dir = fixtures_dir / stem
    target_file = expected_dir / f"{stem}.json"
    exists = target_file.exists() or target_dir.exists()
    if exists and _calibration_source(target_file) != "generated":
        raise MutationError(
            f"{stem}: exists and was not generated; refusing to overwrite it"
        )
    staged_dir = fixtures_dir / f".{stem}.staging"
    staged_file = expected_dir / f".{stem}.json.staging"
    try:
        if staged_dir.exists():  # left by a run that was killed
            shutil.rmtree(staged_dir)
        write_tree(staged_dir, generated.tree)
        staged_file.write_text(
            entry_text(generated.entry), encoding="utf-8", newline="\n"
        )
        staged_file.replace(target_file)
        if target_dir.exists():
            shutil.rmtree(target_dir)
        staged_dir.rename(target_dir)
    except OSError as error:
        raise MutationError(f"{stem}: cannot write the fixture: {error}") from error
    finally:
        # Whatever is still staged is a failed write; the original error matters more.
        shutil.rmtree(staged_dir, ignore_errors=True)
        staged_file.unlink(missing_ok=True)
    return [target_dir, target_file]


def entry_text(entry: dict) -> str:
    return json.dumps(entry, indent=2, ensure_ascii=False) + "\n"


def _calibration_source(entry_file: Path) -> str | None:
    try:
        entry = json.loads(entry_file.read_text(encoding="utf-8"))
        blocks = entry["agents"].values()
        return next(iter(blocks))["_calibration"]["source"]
    except (OSError, ValueError, KeyError, StopIteration, TypeError):
        return None


def load_tree(root: Path) -> dict[str, str]:
    """Every UTF-8 text file under `root` by relative posix path.

    Hidden files and directories (`.DS_Store`) and `__pycache__` are skipped;
    any other file that is not UTF-8 text raises MutationError naming it.
    """
    tree: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if not path.is_file() or any(
            part.startswith(".") or part == "__pycache__" for part in relative.parts
        ):
            continue
        try:
            tree[relative.as_posix()] = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as error:
            raise MutationError(
                f"{relative.as_posix()}: not UTF-8 text, so it cannot be mutated"
            ) from error
    return tree


def write_tree(root: Path, tree: dict[str, str]) -> None:
    for relative, text in sorted(tree.items()):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


# --- file-tree rewrites -------------------------------------------------------
# Each edit changes the in-memory tree (relative path -> text) and raises
# MutationError when what it must change is not there exactly as expected.

_HUNK_HEADER = re.compile(r"^(@@ -\d+(?:,\d+)? \+\d+,)(\d+)( @@.*)$")


def _indent(text: str) -> int:
    return len(text) - len(text.lstrip())


@dataclass(frozen=True)
class RemoveBlock:
    """Delete the block that starts at the one line beginning with `start`.

    `style` "indent" ends the block before the next line at or above the start
    line's indent (after any decorators and the `def` line); "braces" ends it at
    the first later line at the start indent that begins with `}`. `prefix` is a
    unified-diff column ("+") stripped before matching; a line without it (a
    `diff --git` or `@@` line, a context line) ends the embedded file and so the
    block, and the hunk header's new line count is corrected for the lines removed.
    """

    path: str
    start: str
    style: str = "indent"
    prefix: str = ""

    def apply(self, tree: dict[str, str]) -> None:
        text = read_file(tree, self.path)
        lines = text.splitlines()
        body = [self._body(line) for line in lines]
        outside = [
            bool(self.prefix) and not line.startswith(self.prefix) for line in lines
        ]
        starts = [
            i for i, line in enumerate(body) if line.strip().startswith(self.start)
        ]
        if len(starts) != 1:
            raise MutationError(
                f"{self.path}: expected one line starting {self.start!r}, found {len(starts)}"
            )
        first = starts[0]
        last = self._block_end(body, outside, first)
        removed, start = self._splice(lines, body, outside, first, last)
        if self.prefix:
            self._fix_hunk_header(lines, start, removed)
        tree[self.path] = "\n".join(lines) + ("\n" if text.endswith("\n") else "")

    def _body(self, line: str) -> str:
        return (
            line[len(self.prefix) :]
            if self.prefix and line.startswith(self.prefix)
            else line
        )

    def _require_one_line_signature(self, line: str) -> None:
        is_def = line.lstrip().startswith(("def ", "async def "))
        if is_def and not line.rstrip().endswith(":"):
            raise MutationError(
                f"{self.path}: the block at {self.start!r} has a multi-line "
                "signature, which the indent rule cannot remove cleanly"
            )

    def _block_end(self, body: list[str], outside: list[bool], first: int) -> int:
        indent = _indent(body[first])
        if self.style == "braces":
            for i in range(first + 1, len(body)):
                if outside[i]:
                    break
                if _indent(body[i]) == indent and body[i].strip().startswith("}"):
                    return i + 1
            raise MutationError(
                f"{self.path}: the block at {self.start!r} never closes"
            )
        seen_def = not body[first].lstrip().startswith("@")
        if seen_def:
            self._require_one_line_signature(body[first])
        end = first + 1
        while end < len(body) and not outside[end]:
            line = body[end]
            if line.strip():
                if not seen_def:
                    seen_def = line.lstrip().startswith(("def ", "async def "))
                    if seen_def:
                        self._require_one_line_signature(line)
                elif _indent(line) <= indent:
                    break
            end += 1
        while end - 1 > first and not body[end - 1].strip():
            end -= 1
        return end

    def _splice(
        self,
        lines: list[str],
        body: list[str],
        outside: list[bool],
        first: int,
        last: int,
    ) -> tuple[int, int]:
        """Delete lines[first:last] plus the blank run that would be left doubled."""
        before = len(lines)
        blank = [
            not out and not line.strip()
            for line, out in zip(body, outside, strict=False)
        ]
        after = last
        while after < len(lines) and blank[after]:
            after += 1
        closes = (
            after >= len(lines)
            or outside[after]
            or body[after].lstrip().startswith("}")
        )
        start = first
        if closes:
            while start > 0 and blank[start - 1]:
                start -= 1
        del lines[start:after]
        return before - len(lines), start

    def _fix_hunk_header(self, lines: list[str], start: int, removed: int) -> None:
        for i in range(start - 1, -1, -1):
            match = _HUNK_HEADER.match(lines[i])
            if match:
                count = int(match.group(2)) - removed
                lines[i] = f"{match.group(1)}{count}{match.group(3)}"
                return
        raise MutationError(f"{self.path}: no hunk header above {self.start!r}")


@dataclass(frozen=True)
class DropLines:
    """Delete every line containing `contains`; at least one must match."""

    path: str
    contains: str

    def apply(self, tree: dict[str, str]) -> None:
        text = read_file(tree, self.path)
        lines = text.splitlines(keepends=True)
        kept = [line for line in lines if self.contains not in line]
        if len(kept) == len(lines):
            raise MutationError(f"{self.path}: no line contains {self.contains!r}")
        tree[self.path] = "".join(kept)


@dataclass(frozen=True)
class Replace:
    """Replace the one occurrence of `old` with `new`."""

    path: str
    old: str
    new: str

    def apply(self, tree: dict[str, str]) -> None:
        text = read_file(tree, self.path)
        if text.count(self.old) != 1:
            raise MutationError(
                f"{self.path}: expected one occurrence of {self.old!r}, found {text.count(self.old)}"
            )
        tree[self.path] = text.replace(self.old, self.new)


@dataclass(frozen=True)
class RenameIdentifier:
    """Rename a whole-word identifier in every file that uses it."""

    old: str
    new: str

    def apply(self, tree: dict[str, str]) -> None:
        pattern = re.compile(rf"\b{re.escape(self.old)}\b")
        renamed = {path: pattern.sub(self.new, text) for path, text in tree.items()}
        if renamed == tree:
            raise MutationError(f"no file uses the identifier {self.old!r}")
        tree.update(renamed)


def read_file(tree: dict[str, str], path: str) -> str:
    if path not in tree:
        raise MutationError(f"{path}: not in the fixture")
    return tree[path]
