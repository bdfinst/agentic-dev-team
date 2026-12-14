"""Code-defect mutations and seed profiles for js-fp-review and component-architecture-review.

Same site-table idea as `surface`: a `Defect` names one defect class a lens's
contract lists, and a seed's table says, per defect, the whole lines to replace
and what replaces them. Each site becomes one `Target`, and `ExactReplace`
refuses any mutant that differs from its seed in more than one hunk, so the
planted defect is the only difference a lens is graded on.

The seeds are JavaScript, TypeScript and TSX, so nothing here parses Python: a
site's function is the nearest unindented function, constant or interface declared above it, and a site whose old
text no longer occurs exactly once in its file (the seed drifted) is blocked
instead of planting a wrong label.

Each lens also has two behavior-preserving kinds, a local rename and a
rewording, that give clean derivatives of the same seeds.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from pathlib import Path

from ..core import MutationKind, SeedProfile, Target, register_mutation, register_seed
from ._edit import (
    FINDING_TEXT_FIELDS,
    ExactReplace,
    anchor_names,
    finding_ids,
    make_target,
    require_fixtures_dir,
)
from ._site_table import TableSite
from ._sites import line_of
from ._targets import Defect, changed_line

JS_FP = "js-fp-review"
COMPONENT = "component-architecture-review"

_ERROR_OR_WARNING = ("error", "warning")
_ANY = ("error", "warning", "suggestion")
_STYLE = ("suggestion", "warning")
_WARNING = ("warning",)

RENAME_LOCAL = {JS_FP: "fp-rename-local", COMPONENT: "ca-rename-local"}
REWORD = {JS_FP: "fp-reword-comment", COMPONENT: "ca-reword-comment"}


def _fp(name, summary, keywords, severities=_ERROR_OR_WARNING) -> Defect:
    return Defect(name, JS_FP, summary, keywords, severities, "Detect")


def _ca(name, summary, keywords, severities, section) -> Defect:
    return Defect(name, COMPONENT, summary, keywords, severities, section)


DEFECTS = (
    _fp(
        "fp-array-push",
        "push or an in-place write on an array the caller owns",
        "push|mutat|spread|immutab|in place|in-place|caller",
    ),
    _fp(
        "fp-array-sort",
        "sort on an array parameter instead of a copy",
        "sort|mutat|toSorted|spread|copy|in place|in-place",
    ),
    _fp(
        "fp-array-reverse",
        "reverse on an array parameter instead of a copy",
        "reverse|mutat|toReversed|spread|copy|in place|in-place",
    ),
    _fp(
        "fp-array-splice",
        "splice on an array parameter instead of slice and spread",
        "splice|mutat|slice|spread|in place|in-place",
    ),
    _fp(
        "fp-array-shift",
        "shift, pop or unshift on an array parameter",
        "shift|pop|unshift|mutat|slice|spread|in place|in-place",
    ),
    _fp(
        "fp-param-assign",
        "a property of a parameter assigned in place",
        "param|argument|mutat|assign|input|caller|in place|in-place",
    ),
    _fp(
        "fp-param-delete",
        "delete on a parameter instead of building a new object",
        "delete|mutat|param|argument|omit|rest|input|caller",
    ),
    _fp(
        "fp-object-assign",
        "Object.assign into an existing object instead of a new target",
        "object.assign|assign|mutat|target|spread|caller|in place|in-place",
    ),
    _fp(
        "fp-global-state",
        "a global written from a pure function",
        "global|window|process.env|mutat|shared state|external state|side effect",
    ),
    _fp(
        "fp-buried-effect",
        "console logging buried in a value-returning function",
        "console|log|side effect|side-effect|impure|buried|pure",
    ),
    _fp(
        "fp-nondeterministic",
        "a clock or random read replaces a declared input",
        "date.now|new date|math.random|non-determin|nondetermin|impure|clock|random|declared input|parameter",
    ),
    _fp(
        "fp-let-never-reassigned",
        "let on a binding that is never reassigned",
        "let|const|reassign|never|prefer-const",
        _ANY,
    ),
    _fp(
        "fp-var",
        "var in place of const",
        "var|const|let|no-var",
        _ANY,
    ),
    _fp(
        "fp-point-free-wrapper",
        "an arrow that only forwards its argument to a named function",
        "point-free|wrapper|forward|redundant|pass the function|directly|unnecessary|eta|bare reference",
        _STYLE,
    ),
    _ca(
        "ca-barrel-omits",
        "a shared component dropped from the library barrel",
        "barrel|index|re-export|reexport|export|public entry|omit|missing from",
        _WARNING,
        "Detect",
    ),
    _ca(
        "ca-deep-import",
        "a component imported from its internal file although the barrel exports it",
        "barrel|deep|internal|directly|index|public entry",
        _STYLE,
        "Detect",
    ),
    _ca(
        "ca-inline-primitive",
        "a shared primitive reimplemented inline",
        "inline|reimplement|re-implement|existing|shared|primitive|instead of|hand-rolled|duplicat|reuse",
        _STYLE,
        "Detect",
    ),
    _ca(
        "ca-duplicate-subtree",
        "a row subtree copied into two more components",
        "duplicat|repeat|copies|copy|extract|same|identical|shared|three",
        _ERROR_OR_WARNING,
        "Detect",
    ),
    _ca(
        "ca-prop-drilling",
        "a prop threaded through three components that do not use it",
        "prop drilling|prop-drilling|drill|pass-through|pass through|threaded|context|intermediate|children",
        _WARNING,
        "Detect",
    ),
)
DEFECT_BY_NAME = {defect.name: defect for defect in DEFECTS}
_TEXT_FIELDS = FINDING_TEXT_FIELDS

_DECLARATION = re.compile(r"(?:function|const|interface)\s+([A-Za-z_$][\w$]*)")
_EXPORTED_COMPONENT = re.compile(r"export function (\w+)\(")
_ROW_COMPONENT = re.compile(r"^function (\w+Row)\(", re.MULTILINE)


@dataclass(frozen=True)
class Seed:
    """One clean seed: the `code` file, its sites, and its two clean derivatives.

    A site is `(defect, file, old lines, new lines)`; a site table row for the
    main file leaves `file` as None. Texts are whole lines without the final
    newline. `rename` and `reword` are `(old lines, new lines)`.
    """

    stem: str
    lens: str
    code: str
    sites: tuple
    rename: tuple[str, str]
    reword: tuple[str, str]


def _site(seed_code: str, row: tuple) -> tuple[str, str, TableSite]:
    kind, path, old, new = row if len(row) == 4 else (row[0], seed_code, *row[1:])
    return kind, path or seed_code, TableSite(old + "\n", new + "\n")


def enclosing_name(text: str, line: int) -> str:
    """The function, constant or interface whose declaration sits above `line`."""
    lines = text.splitlines()
    for number in range(min(line, len(lines)), 0, -1):
        found = _DECLARATION.search(lines[number - 1])
        if found and not lines[number - 1].startswith(" "):
            return found.group(1)
    return ""


def _removed_exports(site: TableSite) -> tuple[str, ...]:
    """Names a barrel or import line stops carrying: the word-set difference."""
    old, new = set(re.findall(r"\w+", site.old)), set(re.findall(r"\w+", site.new))
    return tuple(sorted(old - new - {"export", "from", "import"}))


def site_places(
    defect: Defect, site: TableSite, texts: dict[str, str]
) -> tuple[tuple[str, int], ...]:
    """Other lines a correct report may name: the dropped component's definition, or the first copy."""
    if defect.name in {"ca-barrel-omits", "ca-deep-import"}:
        places = []
        for name in _removed_exports(site):
            for path, text in texts.items():
                if f"export function {name}(" in text:
                    places.append((path, line_of(text, f"export function {name}(")))
        return tuple(places)
    if defect.name == "ca-duplicate-subtree":
        return tuple(
            (path, text.count("\n", 0, found.start()) + 1)
            for path, text in texts.items()
            if (found := _ROW_COMPONENT.search(text))
        )
    return ()


def labelled_line(text: str, site: TableSite, start: int) -> int:
    """The seed line the site's edit changes, as a line diff places it.

    An edit that inserts lines is on the line they push down, which a line diff
    may place before the site's own start when the inserted text begins with
    lines the seed already has there. The site's start stands when the diff
    covers it.
    """
    changed = text.replace(site.old, site.new, 1)
    matcher = difflib.SequenceMatcher(
        None,
        text.splitlines(keepends=True),
        changed.splitlines(keepends=True),
        autojunk=False,
    )
    hunks = [op for op in matcher.get_opcodes() if op[0] != "equal"]
    if len(hunks) != 1:
        return start
    _, first, last, _, _ = hunks[0]
    return start if first < start <= max(last, first + 1) else first + 1


def defect_targets(
    defect: Defect,
    path: str,
    texts: dict[str, str],
    sites: list[TableSite],
) -> tuple[Target, ...]:
    """One target per site: the finding id names the file and the line of the site."""
    text = texts[path]
    starts = [changed_line(text, site) for site in sites]
    lines = [
        labelled_line(text, site, start)
        for site, start in zip(sites, starts, strict=True)
    ]
    ids = finding_ids(defect.name, path, lines)
    targets = []
    for site, line, start, finding_id in zip(sites, lines, starts, ids, strict=True):
        found = text.count(site.old)
        reason = None
        if found != 1:
            reason = f"{path} has {found} occurrences of the site text, not one"
        targets.append(
            make_target(
                f"{defect.summary} at {path} line {line}",
                (ExactReplace(path, site.old, site.new),),
                blocked=reason,
                finding_id=finding_id,
                keywords=tuple(defect.keywords.split("|")),
                severities=defect.severities,
                text_fields=_TEXT_FIELDS,
                provenance=defect.provenance,
                names=anchor_names(enclosing_name(text, start)),
                places=site_places(defect, site, texts),
            )
        )
    return tuple(targets)


def seed_profile(seed: Seed, fixtures_dir: Path | None = None) -> SeedProfile | None:
    """The profile for a seed, or None when its fixture is not on disk."""
    fixtures_dir = fixtures_dir or require_fixtures_dir()
    root = fixtures_dir / seed.stem
    if not (root / seed.code).is_file():
        return None
    texts = {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }
    grouped: dict[tuple[str, str], list[TableSite]] = {}
    for row in seed.sites:
        kind, path, site = _site(seed.code, row)
        grouped.setdefault((kind, path), []).append(site)
    targets: dict[str, tuple[Target, ...]] = {}
    for (kind, path), sites in grouped.items():
        targets[kind] = (
            *targets.get(kind, ()),
            *defect_targets(DEFECT_BY_NAME[kind], path, texts, sites),
        )
    for kind, (old, new) in (
        (RENAME_LOCAL[seed.lens], seed.rename),
        (REWORD[seed.lens], seed.reword),
    ):
        text = texts[seed.code]
        targets[kind] = (
            Target(
                f"clean rewrite of {seed.code} line {line_of(text, old)}, behavior kept",
                edits=(ExactReplace(seed.code, old + "\n", new + "\n"),),
            ),
        )
    return SeedProfile(
        stem=seed.stem, agent=seed.lens, targets=targets, verdicts=(None, None)
    )


def register_lens(lens: str, seeds: tuple[Seed, ...]) -> None:
    for defect in DEFECTS:
        if defect.lens == lens:
            register_mutation(MutationKind(defect.name, "site"))
    register_mutation(MutationKind(RENAME_LOCAL[lens], "derivative", indexed=False))
    register_mutation(MutationKind(REWORD[lens], "derivative", indexed=False))
    for seed in seeds:
        if (profile := seed_profile(seed)) is not None:
            register_seed(profile)


PUSH, SORT, REVERSE = "fp-array-push", "fp-array-sort", "fp-array-reverse"
SPLICE, SHIFT = "fp-array-splice", "fp-array-shift"
ASSIGN, DELETE, MERGE = "fp-param-assign", "fp-param-delete", "fp-object-assign"
GLOBAL, EFFECT, CLOCK = "fp-global-state", "fp-buried-effect", "fp-nondeterministic"
LET, VAR, WRAPPER = "fp-let-never-reassigned", "fp-var", "fp-point-free-wrapper"

JS_FP_SEEDS = (
    Seed(
        "lv-fp-inventory-stock",
        JS_FP,
        "inventory.ts",
        (
            (
                PUSH,
                "  return [...items, item];",
                "  items.push(item);\n  return items;",
            ),
            (
                PUSH,
                "  return [...DEFAULT_ZONES, ...extra];",
                "  DEFAULT_ZONES.push(...extra);\n  return DEFAULT_ZONES;",
            ),
            (
                SORT,
                "  return [...items].sort((a, b) => a.sku.localeCompare(b.sku));",
                "  return items.sort((a, b) => a.sku.localeCompare(b.sku));",
            ),
            (
                REVERSE,
                "  return [...receipts].reverse();",
                "  return receipts.reverse();",
            ),
            (
                SPLICE,
                "  return [...items.slice(0, index), ...items.slice(index + 1)];",
                "  items.splice(index, 1);\n  return items;",
            ),
            (
                SHIFT,
                "  const [next, ...rest] = queue;\n  return { next, rest };",
                "  const next = queue.shift();\n  return { next, rest: queue };",
            ),
            (
                ASSIGN,
                "  return { ...item, name };",
                "  item.name = name;\n  return item;",
            ),
            (
                DELETE,
                "  const { [field]: _dropped, ...rest } = record;\n  return rest;",
                "  delete record[field];\n  return record;",
            ),
            (
                MERGE,
                "  return { ...base, ...counts };",
                "  return Object.assign(base, counts);",
            ),
            (
                GLOBAL,
                "  return total;",
                "  (globalThis as any).lastTotal = total;\n  return total;",
            ),
            (
                EFFECT,
                "  return item.onHand <= item.reorderAt;",
                '  console.log("reorder check", item.sku);\n  return item.onHand <= item.reorderAt;',
            ),
            (
                CLOCK,
                "export function isStale(countedAt: number, now: number): boolean {\n  return now - countedAt > 7 * 24 * 60 * 60 * 1000;",
                "export function isStale(countedAt: number): boolean {\n  return Date.now() - countedAt > 7 * 24 * 60 * 60 * 1000;",
            ),
            (
                LET,
                "  const total = items.reduce((sum, item) => sum + item.onHand, 0);",
                "  let total = items.reduce((sum, item) => sum + item.onHand, 0);",
            ),
            (
                VAR,
                "  const floored = Math.max(0, value);",
                "  var floored = Math.max(0, value);",
            ),
            (
                WRAPPER,
                "  return items.map(toLabel);",
                "  return items.map((item) => toLabel(item));",
            ),
        ),
        (
            "  const floored = Math.max(0, value);\n  return Math.round(floored * 100) / 100;",
            "  const nonNegative = Math.max(0, value);\n  return Math.round(nonNegative * 100) / 100;",
        ),
        (
            "// Stock bookkeeping for a warehouse: pure helpers that return new values.",
            "// Warehouse stock bookkeeping: pure helpers, each returning a new value.",
        ),
    ),
    Seed(
        "lv-fp-invoice-totals",
        JS_FP,
        "invoice.ts",
        (
            (
                PUSH,
                "  return [...notes, note];",
                "  notes.push(note);\n  return notes;",
            ),
            (
                PUSH,
                "  return [...STANDARD_NOTES, ...extra];",
                "  STANDARD_NOTES.push(...extra);\n  return STANDARD_NOTES;",
            ),
            (
                SORT,
                "  return [...lines].sort((a, b) => lineCents(b) - lineCents(a));",
                "  return lines.sort((a, b) => lineCents(b) - lineCents(a));",
            ),
            (
                SPLICE,
                "  return [...lines.slice(0, index), ...lines.slice(index + 1)];",
                "  lines.splice(index, 1);\n  return lines;",
            ),
            (
                ASSIGN,
                "  return { ...invoice, customer };",
                "  invoice.customer = customer;\n  return invoice;",
            ),
            (
                ASSIGN,
                "  return { ...line, unitCents: discounted };",
                "  line.unitCents = discounted;\n  return line;",
            ),
            (
                DELETE,
                "  const { notes: _notes, ...rest } = invoice;\n  return rest;",
                "  delete (invoice as Partial<Invoice>).notes;\n  return invoice;",
            ),
            (
                MERGE,
                "  return { ...base, ...overrides };",
                "  return Object.assign(base, overrides);",
            ),
            (
                GLOBAL,
                "  return subtotal;",
                "  (globalThis as any).lastSubtotal = subtotal;\n  return subtotal;",
            ),
            (
                EFFECT,
                "  return Math.round(subtotal * rate);",
                '  console.log("tax", state, rate);\n  return Math.round(subtotal * rate);',
            ),
            (
                CLOCK,
                "export function isOverdue(dueAt: number, now: number): boolean {\n  return now > dueAt;",
                "export function isOverdue(dueAt: number): boolean {\n  return Date.now() > dueAt;",
            ),
            (
                LET,
                "  const subtotal = lines.reduce((sum, line) => sum + lineCents(line), 0);",
                "  let subtotal = lines.reduce((sum, line) => sum + lineCents(line), 0);",
            ),
            (
                VAR,
                "  const rate = TAX_RATES[state] ?? 0;",
                "  var rate = TAX_RATES[state] ?? 0;",
            ),
            (
                WRAPPER,
                "  return lines.map(describe);",
                "  return lines.map((line) => describe(line));",
            ),
        ),
        (
            '  const dollars = Math.floor(cents / 100);\n  const remainder = cents % 100;\n  return `$${dollars}.${String(remainder).padStart(2, "0")}`;',
            '  const dollars = Math.floor(cents / 100);\n  const rest = cents % 100;\n  return `$${dollars}.${String(rest).padStart(2, "0")}`;',
        ),
        (
            "// Invoice arithmetic. Every function returns a new value and touches nothing else.",
            "// Invoice arithmetic: each function returns a new value and touches nothing else.",
        ),
    ),
    Seed(
        "lv-fp-shift-roster",
        JS_FP,
        "roster.ts",
        (
            (
                PUSH,
                "  return [...shifts, shift];",
                "  shifts.push(shift);\n  return shifts;",
            ),
            (
                PUSH,
                "  return [...WEEKDAYS, ...extra];",
                "  WEEKDAYS.push(...extra);\n  return WEEKDAYS;",
            ),
            (
                SORT,
                "  return [...shifts].sort((a, b) => a.startHour - b.startHour);",
                "  return shifts.sort((a, b) => a.startHour - b.startHour);",
            ),
            (
                REVERSE,
                "  return [...shifts].reverse();",
                "  return shifts.reverse();",
            ),
            (
                SPLICE,
                "  return [...shifts.slice(0, index), ...shifts.slice(index + 1)];",
                "  shifts.splice(index, 1);\n  return shifts;",
            ),
            (
                SHIFT,
                "  return shifts.slice(0, -1);",
                "  shifts.pop();\n  return shifts;",
            ),
            (
                SHIFT,
                "  return [shift, ...shifts];",
                "  shifts.unshift(shift);\n  return shifts;",
            ),
            (
                ASSIGN,
                "  return { ...shift, nurse };",
                "  shift.nurse = nurse;\n  return shift;",
            ),
            (
                ASSIGN,
                "  return { ...shift, endHour: shift.endHour + hours };",
                "  shift.endHour += hours;\n  return shift;",
            ),
            (
                DELETE,
                "  const { certifications: _certs, ...rest } = nurse;\n  return rest;",
                "  delete (nurse as Partial<Nurse>).certifications;\n  return nurse;",
            ),
            (
                MERGE,
                "  return { ...base, ...update };",
                "  return Object.assign(base, update);",
            ),
            (
                GLOBAL,
                "  return total;",
                "  (globalThis as any).lastTotalHours = total;\n  return total;",
            ),
            (
                EFFECT,
                "  return Math.max(0, worked - nurse.maxHours);",
                '  console.log("overtime", nurse.name, worked);\n  return Math.max(0, worked - nurse.maxHours);',
            ),
            (
                CLOCK,
                "export function isUpcoming(shift: Shift, currentHour: number): boolean {\n  return shift.startHour > currentHour;",
                "export function isUpcoming(shift: Shift): boolean {\n  return shift.startHour > new Date().getHours();",
            ),
            (
                LET,
                "  const total = shifts.reduce((sum, shift) => sum + hoursOf(shift), 0);",
                "  let total = shifts.reduce((sum, shift) => sum + hoursOf(shift), 0);",
            ),
            (
                VAR,
                "  const bounded = Math.max(0, hour);",
                "  var bounded = Math.max(0, hour);",
            ),
            (
                WRAPPER,
                "  return shifts.map(nurseName);",
                "  return shifts.map((shift) => nurseName(shift));",
            ),
        ),
        (
            "  const bounded = Math.max(0, hour);\n  return Math.min(23, bounded);",
            "  const atLeastZero = Math.max(0, hour);\n  return Math.min(23, atLeastZero);",
        ),
        (
            "// Shift roster helpers for a clinic front desk. Inputs are never modified.",
            "// Shift roster helpers for a clinic front desk; no function modifies its inputs.",
        ),
    ),
    Seed(
        "lv-fp-playlist-queue",
        JS_FP,
        "queue.ts",
        (
            (
                PUSH,
                "  return [...tracks, track];",
                "  tracks.push(track);\n  return tracks;",
            ),
            (
                PUSH,
                "  return [...INTRO_JINGLES, ...tracks];",
                "  INTRO_JINGLES.push(...tracks);\n  return INTRO_JINGLES;",
            ),
            (
                SORT,
                "  return [...tracks].sort((a, b) => b.plays - a.plays);",
                "  return tracks.sort((a, b) => b.plays - a.plays);",
            ),
            (
                REVERSE,
                "  return [...tracks].reverse();",
                "  return tracks.reverse();",
            ),
            (
                SPLICE,
                "  return [...tracks.slice(0, index), ...tracks.slice(index + 1)];",
                "  tracks.splice(index, 1);\n  return tracks;",
            ),
            (
                ASSIGN,
                "  return { ...queue, cursor: queue.cursor + 1 };",
                "  queue.cursor += 1;\n  return queue;",
            ),
            (
                ASSIGN,
                "  return { ...track, plays: track.plays + 1 };",
                "  track.plays += 1;\n  return track;",
            ),
            (
                DELETE,
                "  const { plays: _plays, ...rest } = track;\n  return rest;",
                "  delete (track as Partial<Track>).plays;\n  return track;",
            ),
            (
                MERGE,
                "  return { ...track, ...patch };",
                "  return Object.assign(track, patch);",
            ),
            (
                GLOBAL,
                "  return total;",
                "  (globalThis as any).lastRuntime = total;\n  return total;",
            ),
            (
                EFFECT,
                "  return queue.cursor >= queue.tracks.length;",
                '  console.log("finished?", queue.cursor);\n  return queue.cursor >= queue.tracks.length;',
            ),
            (
                CLOCK,
                "  const upcoming = queue.cursor + 1;",
                "  const upcoming = queue.cursor + Math.floor(Math.random() * 3);",
            ),
            (
                LET,
                "  const total = tracks.reduce((sum, track) => sum + track.seconds, 0);",
                "  let total = tracks.reduce((sum, track) => sum + track.seconds, 0);",
            ),
            (
                VAR,
                "  const minutes = Math.floor(seconds / 60);",
                "  var minutes = Math.floor(seconds / 60);",
            ),
            (
                WRAPPER,
                "  return tracks.map(trackTitle);",
                "  return tracks.map((track) => trackTitle(track));",
            ),
        ),
        (
            "  const upcoming = queue.cursor + 1;\n  return queue.tracks[upcoming];",
            "  const following = queue.cursor + 1;\n  return queue.tracks[following];",
        ),
        (
            "// Playback queue operations. Each one returns the next queue instead of editing it.",
            "// Playback queue operations: each returns the next queue rather than editing the current one.",
        ),
    ),
    Seed(
        "lv-fp-form-rules",
        JS_FP,
        "rules.js",
        (
            (
                PUSH,
                "  return [...errors, error];",
                "  errors.push(error);\n  return errors;",
            ),
            (
                PUSH,
                "  return [...REQUIRED_FIELDS, ...extra];",
                "  REQUIRED_FIELDS.push(...extra);\n  return REQUIRED_FIELDS;",
            ),
            (
                SORT,
                "  return [...errors].sort((a, b) => a.field.localeCompare(b.field));",
                "  return errors.sort((a, b) => a.field.localeCompare(b.field));",
            ),
            (
                REVERSE,
                "  return [...errors].reverse();",
                "  return errors.reverse();",
            ),
            (
                SPLICE,
                "  return [...errors.slice(0, index), ...errors.slice(index + 1)];",
                "  errors.splice(index, 1);\n  return errors;",
            ),
            (
                SHIFT,
                "  const [first, ...others] = errors;\n  return { first, others };",
                "  const first = errors.shift();\n  return { first, others: errors };",
            ),
            (
                ASSIGN,
                "  return { ...form, email: form.email.trim() };",
                "  form.email = form.email.trim();\n  return form;",
            ),
            (
                DELETE,
                "  const { password: _secret, ...rest } = form;\n  return rest;",
                "  delete form.password;\n  return form;",
            ),
            (
                MERGE,
                "  return { ...defaults, ...form };",
                "  return Object.assign(defaults, form);",
            ),
            (
                GLOBAL,
                "  return count;",
                "  window.lastErrorCount = count;\n  return count;",
            ),
            (
                EFFECT,
                "  return BLOCKED_DOMAINS.includes(emailDomain(email));",
                '  console.log("domain check", email);\n  return BLOCKED_DOMAINS.includes(emailDomain(email));',
            ),
            (
                CLOCK,
                "export function isExpired(session, now) {\n  return session.expiresAt <= now;",
                "export function isExpired(session) {\n  return session.expiresAt <= Date.now();",
            ),
            (
                LET,
                "  const hasDigit = /\\d/.test(password) ? 1 : 0;",
                "  let hasDigit = /\\d/.test(password) ? 1 : 0;",
            ),
            (
                VAR,
                "  const longEnough = password.length >= 12 ? 1 : 0;",
                "  var longEnough = password.length >= 12 ? 1 : 0;",
            ),
            (
                WRAPPER,
                "  return errors.map(toMessage);",
                "  return errors.map((error) => toMessage(error));",
            ),
        ),
        (
            "  const capped = Math.max(0, value);\n  return Math.min(64, capped);",
            "  const floor = Math.max(0, value);\n  return Math.min(64, floor);",
        ),
        (
            "// Validation rules for a signup form. Rules read their input and return results.",
            "// Validation rules for a signup form: each rule reads its input and returns a result.",
        ),
    ),
    Seed(
        "lv-fp-route-planner",
        JS_FP,
        "routes.ts",
        (
            (
                PUSH,
                "  return { ...route, stops: [...route.stops, stop] };",
                "  route.stops.push(stop);\n  return route;",
            ),
            (
                PUSH,
                "  return [...DEPOT_CHECKS, ...extra];",
                "  DEPOT_CHECKS.push(...extra);\n  return DEPOT_CHECKS;",
            ),
            (
                SORT,
                "  return [...stops].sort((a, b) => a.windowStart - b.windowStart);",
                "  return stops.sort((a, b) => a.windowStart - b.windowStart);",
            ),
            (
                REVERSE,
                "  return [...stops].reverse();",
                "  return stops.reverse();",
            ),
            (
                SPLICE,
                "  return [...stops.slice(0, index), ...stops.slice(index + 1)];",
                "  stops.splice(index, 1);\n  return stops;",
            ),
            (
                SHIFT,
                "  const [stop, ...remaining] = stops;\n  return { stop, remaining };",
                "  const stop = stops.shift();\n  return { stop, remaining: stops };",
            ),
            (
                ASSIGN,
                "  return { ...route, driver };",
                "  route.driver = driver;\n  return route;",
            ),
            (
                ASSIGN,
                "  return { ...stop, windowEnd: stop.windowEnd + minutes };",
                "  stop.windowEnd += minutes;\n  return stop;",
            ),
            (
                DELETE,
                "  const { parcels: _parcels, ...rest } = stop;\n  return rest;",
                "  delete (stop as Partial<Stop>).parcels;\n  return stop;",
            ),
            (
                MERGE,
                "  return { ...route, ...overrides };",
                "  return Object.assign(route, overrides);",
            ),
            (
                GLOBAL,
                "  return total;",
                "  (globalThis as any).lastParcelCount = total;\n  return total;",
            ),
            (
                EFFECT,
                "  return arrival > stop.windowEnd;",
                '  console.log("lateness check", stop.id, arrival);\n  return arrival > stop.windowEnd;',
            ),
            (
                CLOCK,
                "  const speedKmPerMin = 0.6;",
                "  const speedKmPerMin = 0.5 + Math.random() * 0.2;",
            ),
            (
                LET,
                "  const total = stops.reduce((sum, stop) => sum + stop.parcels, 0);",
                "  let total = stops.reduce((sum, stop) => sum + stop.parcels, 0);",
            ),
            (
                WRAPPER,
                "  return stops.map(stopLabel);",
                "  return stops.map((stop) => stopLabel(stop));",
            ),
        ),
        (
            "  const speedKmPerMin = 0.6;\n  return Math.ceil(distanceKm / speedKmPerMin);",
            "  const kmPerMinute = 0.6;\n  return Math.ceil(distanceKm / kmPerMinute);",
        ),
        (
            "// Delivery route planning. Stops and routes are treated as immutable values.",
            "// Delivery route planning: stops and routes are immutable values.",
        ),
    ),
    Seed(
        "lv-fp-feed-filters",
        JS_FP,
        "filters.mjs",
        (
            (
                PUSH,
                "  return [...posts, post];",
                "  posts.push(post);\n  return posts;",
            ),
            (
                PUSH,
                "  return [...PINNED_TOPICS, ...extra];",
                "  PINNED_TOPICS.push(...extra);\n  return PINNED_TOPICS;",
            ),
            (
                SORT,
                "  return [...posts].sort((a, b) => b.postedAt - a.postedAt);",
                "  return posts.sort((a, b) => b.postedAt - a.postedAt);",
            ),
            (
                REVERSE,
                "  return [...posts].reverse();",
                "  return posts.reverse();",
            ),
            (
                SPLICE,
                "  return [...posts.slice(0, index), ...posts.slice(index + 1)];",
                "  posts.splice(index, 1);\n  return posts;",
            ),
            (
                SPLICE,
                "  const page = posts.slice(0, size);\n  const rest = posts.slice(size);",
                "  const page = posts.splice(0, size);\n  const rest = posts;",
            ),
            (
                ASSIGN,
                "  return { ...post, read: true };",
                "  post.read = true;\n  return post;",
            ),
            (
                DELETE,
                "  const { body: _body, ...summary } = post;\n  return summary;",
                "  delete post.body;\n  return post;",
            ),
            (
                MERGE,
                "  return { ...base, ...prefs };",
                "  return Object.assign(base, prefs);",
            ),
            (
                GLOBAL,
                "  return unread.length;",
                "  globalThis.unreadTotal = unread.length;\n  return unread.length;",
            ),
            (
                EFFECT,
                "  return MUTED_AUTHORS.includes(post.author);",
                '  console.log("mute check", post.author);\n  return MUTED_AUTHORS.includes(post.author);',
            ),
            (
                CLOCK,
                "export function isFresh(post, now) {\n  return now - post.postedAt < 86_400_000;",
                "export function isFresh(post) {\n  return Date.now() - post.postedAt < 86_400_000;",
            ),
            (
                LET,
                "  const unread = posts.filter((post) => !post.read);",
                "  let unread = posts.filter((post) => !post.read);",
            ),
            (
                VAR,
                "  const trimmed = title.trim();",
                "  var trimmed = title.trim();",
            ),
            (
                WRAPPER,
                "  return posts.map(headline);",
                "  return posts.map((post) => headline(post));",
            ),
        ),
        (
            "  const trimmed = title.trim();\n  return trimmed.length > 60 ? `${trimmed.slice(0, 57)}...` : trimmed;",
            "  const clean = title.trim();\n  return clean.length > 60 ? `${clean.slice(0, 57)}...` : clean;",
        ),
        (
            "// Filters and sorters for a news feed. They return new lists and objects.",
            "// Filters and sorters for a news feed: each returns a new list or object.",
        ),
    ),
    Seed(
        "lv-fp-settings-merge",
        JS_FP,
        "settings.ts",
        (
            (
                PUSH,
                "  return { ...settings, features: [...settings.features, feature] };",
                "  settings.features.push(feature);\n  return settings;",
            ),
            (
                PUSH,
                "  return [...DEFAULT_FEATURES, ...extra];",
                "  DEFAULT_FEATURES.push(...extra);\n  return DEFAULT_FEATURES;",
            ),
            (
                SORT,
                "  return [...features].sort();",
                "  return features.sort();",
            ),
            (
                REVERSE,
                "  return [...features].reverse();",
                "  return features.reverse();",
            ),
            (
                SPLICE,
                "  return [...features.slice(0, index), ...features.slice(index + 1)];",
                "  features.splice(index, 1);\n  return features;",
            ),
            (
                SHIFT,
                "  const [first, ...others] = features;\n  return { first, others };",
                "  const first = features.shift();\n  return { first, others: features };",
            ),
            (
                ASSIGN,
                "  return { ...settings, port };",
                "  settings.port = port;\n  return settings;",
            ),
            (
                DELETE,
                "  const { limits: _limits, ...rest } = settings;\n  return rest;",
                "  delete (settings as Partial<Settings>).limits;\n  return settings;",
            ),
            (
                MERGE,
                "  return { ...base, ...overrides };",
                "  return Object.assign(base, overrides);",
            ),
            (
                MERGE,
                "  return { ...DEFAULT_LIMITS, ...overrides };",
                "  return Object.assign(DEFAULT_LIMITS, overrides);",
            ),
            (
                GLOBAL,
                "  return `http://${origin}`;",
                "  (globalThis as any).lastOrigin = origin;\n  return `http://${origin}`;",
            ),
            (
                EFFECT,
                "  return Number.isInteger(port) && port > 0 && port < 65536;",
                '  console.log("port check", port);\n  return Number.isInteger(port) && port > 0 && port < 65536;',
            ),
            (
                CLOCK,
                "export function isCacheStale(loadedAt: number, now: number): boolean {\n  return now - loadedAt > 60_000;",
                "export function isCacheStale(loadedAt: number): boolean {\n  return Date.now() - loadedAt > 60_000;",
            ),
            (
                LET,
                "  const parsed = Number.parseInt(text, 10);",
                "  let parsed = Number.parseInt(text, 10);",
            ),
            (
                VAR,
                "  const origin = `${settings.host}:${settings.port}`;",
                "  var origin = `${settings.host}:${settings.port}`;",
            ),
            (
                WRAPPER,
                "  return features.map(featureLabel);",
                "  return features.map((feature) => featureLabel(feature));",
            ),
        ),
        (
            "  const origin = `${settings.host}:${settings.port}`;\n  return `http://${origin}`;",
            "  const authority = `${settings.host}:${settings.port}`;\n  return `http://${authority}`;",
        ),
        (
            "// Layered application settings: defaults, then the file, then the environment.",
            "// Layered application settings: defaults first, then the file, then the environment.",
        ),
    ),
)

COMPONENT_SEEDS = (
    Seed(
        "lv-ca-orders",
        COMPONENT,
        "OrderBoard.tsx",
        (
            (
                "ca-barrel-omits",
                "ui/index.ts",
                'export { Spinner, Tooltip } from "./feedback";',
                'export { Tooltip } from "./feedback";',
            ),
            (
                "ca-barrel-omits",
                "ui/index.ts",
                'export { Button, TextField } from "./controls";',
                'export { Button } from "./controls";',
            ),
            (
                "ca-deep-import",
                "OrderBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, EmptyState, Panel, TextField } from "./ui";\nimport { Button } from "./ui/controls";',
            ),
            (
                "ca-deep-import",
                "OrderBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, Button, EmptyState, Panel } from "./ui";\nimport { TextField } from "./ui/controls";',
            ),
            (
                "ca-deep-import",
                "OrderBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Button, EmptyState, Panel, TextField } from "./ui";\nimport { Badge } from "./ui/display";',
            ),
            (
                "ca-deep-import",
                "OrderBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, Button, Panel, TextField } from "./ui";\nimport { EmptyState } from "./ui/display";',
            ),
            (
                "ca-inline-primitive",
                "OrderBoard.tsx",
                "      <Badge tone={toneFor(order.status)}>{order.status}</Badge>",
                "      <span className={`badge badge-${toneFor(order.status)}`}>{order.status}</span>",
            ),
            (
                "ca-inline-primitive",
                "OrderBoard.tsx",
                '      <Button variant="ghost" onClick={() => onOpen(order.id)}>Open</Button>',
                '      <button type="button" className="btn btn-ghost" onClick={() => onOpen(order.id)}>Open</button>',
            ),
            (
                "ca-inline-primitive",
                "OrderBoard.tsx",
                '    return <EmptyState title="Nothing here yet" hint="New orders appear as they are created." />;',
                '    return (\n      <div className="empty">\n        <h3>Nothing here yet</h3>\n        <p>New orders appear as they are created.</p>\n      </div>\n    );',
            ),
            (
                "ca-inline-primitive",
                "OrderBoard.tsx",
                '      <TextField label="Search" value={query} onChange={setQuery} />',
                "      <label>\n        Search\n        <input value={query} onChange={(event) => setQuery(event.target.value)} />\n      </label>",
            ),
            (
                "ca-duplicate-subtree",
                "OrderBoard.tsx",
                "interface OrderBoardProps {",
                'export function ArchivedOrderRow({ order, onOpen }: OrderRowProps) {\n  return (\n    <li className="row">\n      <span className="row-title">{order.customer}</span>\n      <Badge tone={toneFor(order.status)}>{order.status}</Badge>\n      <Button variant="ghost" onClick={() => onOpen(order.id)}>Open</Button>\n    </li>\n  );\n}\n\nexport function FlaggedOrderRow({ order, onOpen }: OrderRowProps) {\n  return (\n    <li className="row">\n      <span className="row-title">{order.customer}</span>\n      <Badge tone={toneFor(order.status)}>{order.status}</Badge>\n      <Button variant="ghost" onClick={() => onOpen(order.id)}>Open</Button>\n    </li>\n  );\n}\n\ninterface OrderBoardProps {',
            ),
            (
                "ca-prop-drilling",
                "OrderBoard.tsx",
                'function toneFor(status: Status): "warn" | "ok" | "neutral" {',
                'interface Viewer {\n  name: string;\n}\n\nexport function AuditScreen({ viewer }: { viewer: Viewer }) {\n  return <AuditFrame viewer={viewer} />;\n}\n\nfunction AuditFrame({ viewer }: { viewer: Viewer }) {\n  return <AuditBody viewer={viewer} />;\n}\n\nfunction AuditBody({ viewer }: { viewer: Viewer }) {\n  return <AuditFooter viewer={viewer} />;\n}\n\nfunction AuditFooter({ viewer }: { viewer: Viewer }) {\n  return <p>Reviewed by {viewer.name}</p>;\n}\n\nfunction toneFor(status: Status): "warn" | "ok" | "neutral" {',
            ),
        ),
        (
            "  const needle = query.toLowerCase();\n  const shown = orders.filter((item) => item.customer.toLowerCase().includes(needle));",
            "  const term = query.toLowerCase();\n  const shown = orders.filter((item) => item.customer.toLowerCase().includes(term));",
        ),
        (
            "// Lists orders with a search box and a status badge per row.",
            "// Shows orders in a searchable list, one status badge per row.",
        ),
    ),
    Seed(
        "lv-ca-tickets",
        COMPONENT,
        "TicketBoard.tsx",
        (
            (
                "ca-barrel-omits",
                "ui/index.ts",
                'export { Spinner, Tooltip } from "./feedback";',
                'export { Tooltip } from "./feedback";',
            ),
            (
                "ca-barrel-omits",
                "ui/index.ts",
                'export { Button, TextField } from "./controls";',
                'export { Button } from "./controls";',
            ),
            (
                "ca-deep-import",
                "TicketBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, EmptyState, Panel, TextField } from "./ui";\nimport { Button } from "./ui/controls";',
            ),
            (
                "ca-deep-import",
                "TicketBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, Button, EmptyState, Panel } from "./ui";\nimport { TextField } from "./ui/controls";',
            ),
            (
                "ca-deep-import",
                "TicketBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Button, EmptyState, Panel, TextField } from "./ui";\nimport { Badge } from "./ui/display";',
            ),
            (
                "ca-deep-import",
                "TicketBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, Button, Panel, TextField } from "./ui";\nimport { EmptyState } from "./ui/display";',
            ),
            (
                "ca-inline-primitive",
                "TicketBoard.tsx",
                "      <Badge tone={toneFor(ticket.status)}>{ticket.status}</Badge>",
                "      <span className={`badge badge-${toneFor(ticket.status)}`}>{ticket.status}</span>",
            ),
            (
                "ca-inline-primitive",
                "TicketBoard.tsx",
                '      <Button variant="ghost" onClick={() => onOpen(ticket.id)}>Open</Button>',
                '      <button type="button" className="btn btn-ghost" onClick={() => onOpen(ticket.id)}>Open</button>',
            ),
            (
                "ca-inline-primitive",
                "TicketBoard.tsx",
                '    return <EmptyState title="Nothing here yet" hint="New tickets appear as they are created." />;',
                '    return (\n      <div className="empty">\n        <h3>Nothing here yet</h3>\n        <p>New tickets appear as they are created.</p>\n      </div>\n    );',
            ),
            (
                "ca-inline-primitive",
                "TicketBoard.tsx",
                '      <TextField label="Search" value={query} onChange={setQuery} />',
                "      <label>\n        Search\n        <input value={query} onChange={(event) => setQuery(event.target.value)} />\n      </label>",
            ),
            (
                "ca-duplicate-subtree",
                "TicketBoard.tsx",
                "interface TicketBoardProps {",
                'export function ArchivedTicketRow({ ticket, onOpen }: TicketRowProps) {\n  return (\n    <li className="row">\n      <span className="row-title">{ticket.subject}</span>\n      <Badge tone={toneFor(ticket.status)}>{ticket.status}</Badge>\n      <Button variant="ghost" onClick={() => onOpen(ticket.id)}>Open</Button>\n    </li>\n  );\n}\n\nexport function FlaggedTicketRow({ ticket, onOpen }: TicketRowProps) {\n  return (\n    <li className="row">\n      <span className="row-title">{ticket.subject}</span>\n      <Badge tone={toneFor(ticket.status)}>{ticket.status}</Badge>\n      <Button variant="ghost" onClick={() => onOpen(ticket.id)}>Open</Button>\n    </li>\n  );\n}\n\ninterface TicketBoardProps {',
            ),
            (
                "ca-prop-drilling",
                "TicketBoard.tsx",
                'function toneFor(status: Status): "warn" | "ok" | "neutral" {',
                'interface Viewer {\n  name: string;\n}\n\nexport function AuditScreen({ viewer }: { viewer: Viewer }) {\n  return <AuditFrame viewer={viewer} />;\n}\n\nfunction AuditFrame({ viewer }: { viewer: Viewer }) {\n  return <AuditBody viewer={viewer} />;\n}\n\nfunction AuditBody({ viewer }: { viewer: Viewer }) {\n  return <AuditFooter viewer={viewer} />;\n}\n\nfunction AuditFooter({ viewer }: { viewer: Viewer }) {\n  return <p>Reviewed by {viewer.name}</p>;\n}\n\nfunction toneFor(status: Status): "warn" | "ok" | "neutral" {',
            ),
        ),
        (
            "  const needle = query.toLowerCase();\n  const shown = tickets.filter((item) => item.subject.toLowerCase().includes(needle));",
            "  const term = query.toLowerCase();\n  const shown = tickets.filter((item) => item.subject.toLowerCase().includes(term));",
        ),
        (
            "// Lists tickets with a search box and a status badge per row.",
            "// Shows tickets in a searchable list, one status badge per row.",
        ),
    ),
    Seed(
        "lv-ca-patients",
        COMPONENT,
        "PatientBoard.tsx",
        (
            (
                "ca-barrel-omits",
                "ui/index.ts",
                'export { Spinner, Tooltip } from "./feedback";',
                'export { Tooltip } from "./feedback";',
            ),
            (
                "ca-barrel-omits",
                "ui/index.ts",
                'export { Button, TextField } from "./controls";',
                'export { Button } from "./controls";',
            ),
            (
                "ca-deep-import",
                "PatientBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, EmptyState, Panel, TextField } from "./ui";\nimport { Button } from "./ui/controls";',
            ),
            (
                "ca-deep-import",
                "PatientBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, Button, EmptyState, Panel } from "./ui";\nimport { TextField } from "./ui/controls";',
            ),
            (
                "ca-deep-import",
                "PatientBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Button, EmptyState, Panel, TextField } from "./ui";\nimport { Badge } from "./ui/display";',
            ),
            (
                "ca-deep-import",
                "PatientBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, Button, Panel, TextField } from "./ui";\nimport { EmptyState } from "./ui/display";',
            ),
            (
                "ca-inline-primitive",
                "PatientBoard.tsx",
                "      <Badge tone={toneFor(patient.status)}>{patient.status}</Badge>",
                "      <span className={`badge badge-${toneFor(patient.status)}`}>{patient.status}</span>",
            ),
            (
                "ca-inline-primitive",
                "PatientBoard.tsx",
                '      <Button variant="ghost" onClick={() => onOpen(patient.id)}>Open</Button>',
                '      <button type="button" className="btn btn-ghost" onClick={() => onOpen(patient.id)}>Open</button>',
            ),
            (
                "ca-inline-primitive",
                "PatientBoard.tsx",
                '    return <EmptyState title="Nothing here yet" hint="New patients appear as they are created." />;',
                '    return (\n      <div className="empty">\n        <h3>Nothing here yet</h3>\n        <p>New patients appear as they are created.</p>\n      </div>\n    );',
            ),
            (
                "ca-inline-primitive",
                "PatientBoard.tsx",
                '      <TextField label="Search" value={query} onChange={setQuery} />',
                "      <label>\n        Search\n        <input value={query} onChange={(event) => setQuery(event.target.value)} />\n      </label>",
            ),
            (
                "ca-duplicate-subtree",
                "PatientBoard.tsx",
                "interface PatientBoardProps {",
                'export function ArchivedPatientRow({ patient, onOpen }: PatientRowProps) {\n  return (\n    <li className="row">\n      <span className="row-title">{patient.name}</span>\n      <Badge tone={toneFor(patient.status)}>{patient.status}</Badge>\n      <Button variant="ghost" onClick={() => onOpen(patient.id)}>Open</Button>\n    </li>\n  );\n}\n\nexport function FlaggedPatientRow({ patient, onOpen }: PatientRowProps) {\n  return (\n    <li className="row">\n      <span className="row-title">{patient.name}</span>\n      <Badge tone={toneFor(patient.status)}>{patient.status}</Badge>\n      <Button variant="ghost" onClick={() => onOpen(patient.id)}>Open</Button>\n    </li>\n  );\n}\n\ninterface PatientBoardProps {',
            ),
            (
                "ca-prop-drilling",
                "PatientBoard.tsx",
                'function toneFor(status: Status): "warn" | "ok" | "neutral" {',
                'interface Viewer {\n  name: string;\n}\n\nexport function AuditScreen({ viewer }: { viewer: Viewer }) {\n  return <AuditFrame viewer={viewer} />;\n}\n\nfunction AuditFrame({ viewer }: { viewer: Viewer }) {\n  return <AuditBody viewer={viewer} />;\n}\n\nfunction AuditBody({ viewer }: { viewer: Viewer }) {\n  return <AuditFooter viewer={viewer} />;\n}\n\nfunction AuditFooter({ viewer }: { viewer: Viewer }) {\n  return <p>Reviewed by {viewer.name}</p>;\n}\n\nfunction toneFor(status: Status): "warn" | "ok" | "neutral" {',
            ),
        ),
        (
            "  const needle = query.toLowerCase();\n  const shown = patients.filter((item) => item.name.toLowerCase().includes(needle));",
            "  const term = query.toLowerCase();\n  const shown = patients.filter((item) => item.name.toLowerCase().includes(term));",
        ),
        (
            "// Lists patients with a search box and a status badge per row.",
            "// Shows patients in a searchable list, one status badge per row.",
        ),
    ),
    Seed(
        "lv-ca-shipments",
        COMPONENT,
        "ShipmentBoard.tsx",
        (
            (
                "ca-barrel-omits",
                "ui/index.ts",
                'export { Spinner, Tooltip } from "./feedback";',
                'export { Tooltip } from "./feedback";',
            ),
            (
                "ca-barrel-omits",
                "ui/index.ts",
                'export { Button, TextField } from "./controls";',
                'export { Button } from "./controls";',
            ),
            (
                "ca-deep-import",
                "ShipmentBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, EmptyState, Panel, TextField } from "./ui";\nimport { Button } from "./ui/controls";',
            ),
            (
                "ca-deep-import",
                "ShipmentBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, Button, EmptyState, Panel } from "./ui";\nimport { TextField } from "./ui/controls";',
            ),
            (
                "ca-deep-import",
                "ShipmentBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Button, EmptyState, Panel, TextField } from "./ui";\nimport { Badge } from "./ui/display";',
            ),
            (
                "ca-deep-import",
                "ShipmentBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, Button, Panel, TextField } from "./ui";\nimport { EmptyState } from "./ui/display";',
            ),
            (
                "ca-inline-primitive",
                "ShipmentBoard.tsx",
                "      <Badge tone={toneFor(shipment.status)}>{shipment.status}</Badge>",
                "      <span className={`badge badge-${toneFor(shipment.status)}`}>{shipment.status}</span>",
            ),
            (
                "ca-inline-primitive",
                "ShipmentBoard.tsx",
                '      <Button variant="ghost" onClick={() => onOpen(shipment.id)}>Open</Button>',
                '      <button type="button" className="btn btn-ghost" onClick={() => onOpen(shipment.id)}>Open</button>',
            ),
            (
                "ca-inline-primitive",
                "ShipmentBoard.tsx",
                '    return <EmptyState title="Nothing here yet" hint="New shipments appear as they are created." />;',
                '    return (\n      <div className="empty">\n        <h3>Nothing here yet</h3>\n        <p>New shipments appear as they are created.</p>\n      </div>\n    );',
            ),
            (
                "ca-inline-primitive",
                "ShipmentBoard.tsx",
                '      <TextField label="Search" value={query} onChange={setQuery} />',
                "      <label>\n        Search\n        <input value={query} onChange={(event) => setQuery(event.target.value)} />\n      </label>",
            ),
            (
                "ca-duplicate-subtree",
                "ShipmentBoard.tsx",
                "interface ShipmentBoardProps {",
                'export function ArchivedShipmentRow({ shipment, onOpen }: ShipmentRowProps) {\n  return (\n    <li className="row">\n      <span className="row-title">{shipment.carrier}</span>\n      <Badge tone={toneFor(shipment.status)}>{shipment.status}</Badge>\n      <Button variant="ghost" onClick={() => onOpen(shipment.id)}>Open</Button>\n    </li>\n  );\n}\n\nexport function FlaggedShipmentRow({ shipment, onOpen }: ShipmentRowProps) {\n  return (\n    <li className="row">\n      <span className="row-title">{shipment.carrier}</span>\n      <Badge tone={toneFor(shipment.status)}>{shipment.status}</Badge>\n      <Button variant="ghost" onClick={() => onOpen(shipment.id)}>Open</Button>\n    </li>\n  );\n}\n\ninterface ShipmentBoardProps {',
            ),
            (
                "ca-prop-drilling",
                "ShipmentBoard.tsx",
                'function toneFor(status: Status): "warn" | "ok" | "neutral" {',
                'interface Viewer {\n  name: string;\n}\n\nexport function AuditScreen({ viewer }: { viewer: Viewer }) {\n  return <AuditFrame viewer={viewer} />;\n}\n\nfunction AuditFrame({ viewer }: { viewer: Viewer }) {\n  return <AuditBody viewer={viewer} />;\n}\n\nfunction AuditBody({ viewer }: { viewer: Viewer }) {\n  return <AuditFooter viewer={viewer} />;\n}\n\nfunction AuditFooter({ viewer }: { viewer: Viewer }) {\n  return <p>Reviewed by {viewer.name}</p>;\n}\n\nfunction toneFor(status: Status): "warn" | "ok" | "neutral" {',
            ),
        ),
        (
            "  const needle = query.toLowerCase();\n  const shown = shipments.filter((item) => item.carrier.toLowerCase().includes(needle));",
            "  const term = query.toLowerCase();\n  const shown = shipments.filter((item) => item.carrier.toLowerCase().includes(term));",
        ),
        (
            "// Lists shipments with a search box and a status badge per row.",
            "// Shows shipments in a searchable list, one status badge per row.",
        ),
    ),
    Seed(
        "lv-ca-listings",
        COMPONENT,
        "ListingBoard.tsx",
        (
            (
                "ca-barrel-omits",
                "ui/index.ts",
                'export { Spinner, Tooltip } from "./feedback";',
                'export { Tooltip } from "./feedback";',
            ),
            (
                "ca-barrel-omits",
                "ui/index.ts",
                'export { Button, TextField } from "./controls";',
                'export { Button } from "./controls";',
            ),
            (
                "ca-deep-import",
                "ListingBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, EmptyState, Panel, TextField } from "./ui";\nimport { Button } from "./ui/controls";',
            ),
            (
                "ca-deep-import",
                "ListingBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, Button, EmptyState, Panel } from "./ui";\nimport { TextField } from "./ui/controls";',
            ),
            (
                "ca-deep-import",
                "ListingBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Button, EmptyState, Panel, TextField } from "./ui";\nimport { Badge } from "./ui/display";',
            ),
            (
                "ca-deep-import",
                "ListingBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, Button, Panel, TextField } from "./ui";\nimport { EmptyState } from "./ui/display";',
            ),
            (
                "ca-inline-primitive",
                "ListingBoard.tsx",
                "      <Badge tone={toneFor(listing.status)}>{listing.status}</Badge>",
                "      <span className={`badge badge-${toneFor(listing.status)}`}>{listing.status}</span>",
            ),
            (
                "ca-inline-primitive",
                "ListingBoard.tsx",
                '      <Button variant="ghost" onClick={() => onOpen(listing.id)}>Open</Button>',
                '      <button type="button" className="btn btn-ghost" onClick={() => onOpen(listing.id)}>Open</button>',
            ),
            (
                "ca-inline-primitive",
                "ListingBoard.tsx",
                '    return <EmptyState title="Nothing here yet" hint="New listings appear as they are created." />;',
                '    return (\n      <div className="empty">\n        <h3>Nothing here yet</h3>\n        <p>New listings appear as they are created.</p>\n      </div>\n    );',
            ),
            (
                "ca-inline-primitive",
                "ListingBoard.tsx",
                '      <TextField label="Search" value={query} onChange={setQuery} />',
                "      <label>\n        Search\n        <input value={query} onChange={(event) => setQuery(event.target.value)} />\n      </label>",
            ),
            (
                "ca-duplicate-subtree",
                "ListingBoard.tsx",
                "interface ListingBoardProps {",
                'export function ArchivedListingRow({ listing, onOpen }: ListingRowProps) {\n  return (\n    <li className="row">\n      <span className="row-title">{listing.headline}</span>\n      <Badge tone={toneFor(listing.status)}>{listing.status}</Badge>\n      <Button variant="ghost" onClick={() => onOpen(listing.id)}>Open</Button>\n    </li>\n  );\n}\n\nexport function FlaggedListingRow({ listing, onOpen }: ListingRowProps) {\n  return (\n    <li className="row">\n      <span className="row-title">{listing.headline}</span>\n      <Badge tone={toneFor(listing.status)}>{listing.status}</Badge>\n      <Button variant="ghost" onClick={() => onOpen(listing.id)}>Open</Button>\n    </li>\n  );\n}\n\ninterface ListingBoardProps {',
            ),
            (
                "ca-prop-drilling",
                "ListingBoard.tsx",
                'function toneFor(status: Status): "warn" | "ok" | "neutral" {',
                'interface Viewer {\n  name: string;\n}\n\nexport function AuditScreen({ viewer }: { viewer: Viewer }) {\n  return <AuditFrame viewer={viewer} />;\n}\n\nfunction AuditFrame({ viewer }: { viewer: Viewer }) {\n  return <AuditBody viewer={viewer} />;\n}\n\nfunction AuditBody({ viewer }: { viewer: Viewer }) {\n  return <AuditFooter viewer={viewer} />;\n}\n\nfunction AuditFooter({ viewer }: { viewer: Viewer }) {\n  return <p>Reviewed by {viewer.name}</p>;\n}\n\nfunction toneFor(status: Status): "warn" | "ok" | "neutral" {',
            ),
        ),
        (
            "  const needle = query.toLowerCase();\n  const shown = listings.filter((item) => item.headline.toLowerCase().includes(needle));",
            "  const term = query.toLowerCase();\n  const shown = listings.filter((item) => item.headline.toLowerCase().includes(term));",
        ),
        (
            "// Lists listings with a search box and a status badge per row.",
            "// Shows listings in a searchable list, one status badge per row.",
        ),
    ),
    Seed(
        "lv-ca-bookings",
        COMPONENT,
        "BookingBoard.tsx",
        (
            (
                "ca-barrel-omits",
                "ui/index.ts",
                'export { Spinner, Tooltip } from "./feedback";',
                'export { Tooltip } from "./feedback";',
            ),
            (
                "ca-barrel-omits",
                "ui/index.ts",
                'export { Button, TextField } from "./controls";',
                'export { Button } from "./controls";',
            ),
            (
                "ca-deep-import",
                "BookingBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, EmptyState, Panel, TextField } from "./ui";\nimport { Button } from "./ui/controls";',
            ),
            (
                "ca-deep-import",
                "BookingBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, Button, EmptyState, Panel } from "./ui";\nimport { TextField } from "./ui/controls";',
            ),
            (
                "ca-deep-import",
                "BookingBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Button, EmptyState, Panel, TextField } from "./ui";\nimport { Badge } from "./ui/display";',
            ),
            (
                "ca-deep-import",
                "BookingBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, Button, Panel, TextField } from "./ui";\nimport { EmptyState } from "./ui/display";',
            ),
            (
                "ca-inline-primitive",
                "BookingBoard.tsx",
                "      <Badge tone={toneFor(booking.status)}>{booking.status}</Badge>",
                "      <span className={`badge badge-${toneFor(booking.status)}`}>{booking.status}</span>",
            ),
            (
                "ca-inline-primitive",
                "BookingBoard.tsx",
                '      <Button variant="ghost" onClick={() => onOpen(booking.id)}>Open</Button>',
                '      <button type="button" className="btn btn-ghost" onClick={() => onOpen(booking.id)}>Open</button>',
            ),
            (
                "ca-inline-primitive",
                "BookingBoard.tsx",
                '    return <EmptyState title="Nothing here yet" hint="New bookings appear as they are created." />;',
                '    return (\n      <div className="empty">\n        <h3>Nothing here yet</h3>\n        <p>New bookings appear as they are created.</p>\n      </div>\n    );',
            ),
            (
                "ca-inline-primitive",
                "BookingBoard.tsx",
                '      <TextField label="Search" value={query} onChange={setQuery} />',
                "      <label>\n        Search\n        <input value={query} onChange={(event) => setQuery(event.target.value)} />\n      </label>",
            ),
            (
                "ca-duplicate-subtree",
                "BookingBoard.tsx",
                "interface BookingBoardProps {",
                'export function ArchivedBookingRow({ booking, onOpen }: BookingRowProps) {\n  return (\n    <li className="row">\n      <span className="row-title">{booking.guest}</span>\n      <Badge tone={toneFor(booking.status)}>{booking.status}</Badge>\n      <Button variant="ghost" onClick={() => onOpen(booking.id)}>Open</Button>\n    </li>\n  );\n}\n\nexport function FlaggedBookingRow({ booking, onOpen }: BookingRowProps) {\n  return (\n    <li className="row">\n      <span className="row-title">{booking.guest}</span>\n      <Badge tone={toneFor(booking.status)}>{booking.status}</Badge>\n      <Button variant="ghost" onClick={() => onOpen(booking.id)}>Open</Button>\n    </li>\n  );\n}\n\ninterface BookingBoardProps {',
            ),
            (
                "ca-prop-drilling",
                "BookingBoard.tsx",
                'function toneFor(status: Status): "warn" | "ok" | "neutral" {',
                'interface Viewer {\n  name: string;\n}\n\nexport function AuditScreen({ viewer }: { viewer: Viewer }) {\n  return <AuditFrame viewer={viewer} />;\n}\n\nfunction AuditFrame({ viewer }: { viewer: Viewer }) {\n  return <AuditBody viewer={viewer} />;\n}\n\nfunction AuditBody({ viewer }: { viewer: Viewer }) {\n  return <AuditFooter viewer={viewer} />;\n}\n\nfunction AuditFooter({ viewer }: { viewer: Viewer }) {\n  return <p>Reviewed by {viewer.name}</p>;\n}\n\nfunction toneFor(status: Status): "warn" | "ok" | "neutral" {',
            ),
        ),
        (
            "  const needle = query.toLowerCase();\n  const shown = bookings.filter((item) => item.guest.toLowerCase().includes(needle));",
            "  const term = query.toLowerCase();\n  const shown = bookings.filter((item) => item.guest.toLowerCase().includes(term));",
        ),
        (
            "// Lists bookings with a search box and a status badge per row.",
            "// Shows bookings in a searchable list, one status badge per row.",
        ),
    ),
    Seed(
        "lv-ca-invoices",
        COMPONENT,
        "InvoiceBoard.tsx",
        (
            (
                "ca-barrel-omits",
                "ui/index.ts",
                'export { Spinner, Tooltip } from "./feedback";',
                'export { Tooltip } from "./feedback";',
            ),
            (
                "ca-barrel-omits",
                "ui/index.ts",
                'export { Button, TextField } from "./controls";',
                'export { Button } from "./controls";',
            ),
            (
                "ca-deep-import",
                "InvoiceBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, EmptyState, Panel, TextField } from "./ui";\nimport { Button } from "./ui/controls";',
            ),
            (
                "ca-deep-import",
                "InvoiceBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, Button, EmptyState, Panel } from "./ui";\nimport { TextField } from "./ui/controls";',
            ),
            (
                "ca-deep-import",
                "InvoiceBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Button, EmptyState, Panel, TextField } from "./ui";\nimport { Badge } from "./ui/display";',
            ),
            (
                "ca-deep-import",
                "InvoiceBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, Button, Panel, TextField } from "./ui";\nimport { EmptyState } from "./ui/display";',
            ),
            (
                "ca-inline-primitive",
                "InvoiceBoard.tsx",
                "      <Badge tone={toneFor(invoice.status)}>{invoice.status}</Badge>",
                "      <span className={`badge badge-${toneFor(invoice.status)}`}>{invoice.status}</span>",
            ),
            (
                "ca-inline-primitive",
                "InvoiceBoard.tsx",
                '      <Button variant="ghost" onClick={() => onOpen(invoice.id)}>Open</Button>',
                '      <button type="button" className="btn btn-ghost" onClick={() => onOpen(invoice.id)}>Open</button>',
            ),
            (
                "ca-inline-primitive",
                "InvoiceBoard.tsx",
                '    return <EmptyState title="Nothing here yet" hint="New invoices appear as they are created." />;',
                '    return (\n      <div className="empty">\n        <h3>Nothing here yet</h3>\n        <p>New invoices appear as they are created.</p>\n      </div>\n    );',
            ),
            (
                "ca-inline-primitive",
                "InvoiceBoard.tsx",
                '      <TextField label="Search" value={query} onChange={setQuery} />',
                "      <label>\n        Search\n        <input value={query} onChange={(event) => setQuery(event.target.value)} />\n      </label>",
            ),
            (
                "ca-duplicate-subtree",
                "InvoiceBoard.tsx",
                "interface InvoiceBoardProps {",
                'export function ArchivedInvoiceRow({ invoice, onOpen }: InvoiceRowProps) {\n  return (\n    <li className="row">\n      <span className="row-title">{invoice.vendor}</span>\n      <Badge tone={toneFor(invoice.status)}>{invoice.status}</Badge>\n      <Button variant="ghost" onClick={() => onOpen(invoice.id)}>Open</Button>\n    </li>\n  );\n}\n\nexport function FlaggedInvoiceRow({ invoice, onOpen }: InvoiceRowProps) {\n  return (\n    <li className="row">\n      <span className="row-title">{invoice.vendor}</span>\n      <Badge tone={toneFor(invoice.status)}>{invoice.status}</Badge>\n      <Button variant="ghost" onClick={() => onOpen(invoice.id)}>Open</Button>\n    </li>\n  );\n}\n\ninterface InvoiceBoardProps {',
            ),
            (
                "ca-prop-drilling",
                "InvoiceBoard.tsx",
                'function toneFor(status: Status): "warn" | "ok" | "neutral" {',
                'interface Viewer {\n  name: string;\n}\n\nexport function AuditScreen({ viewer }: { viewer: Viewer }) {\n  return <AuditFrame viewer={viewer} />;\n}\n\nfunction AuditFrame({ viewer }: { viewer: Viewer }) {\n  return <AuditBody viewer={viewer} />;\n}\n\nfunction AuditBody({ viewer }: { viewer: Viewer }) {\n  return <AuditFooter viewer={viewer} />;\n}\n\nfunction AuditFooter({ viewer }: { viewer: Viewer }) {\n  return <p>Reviewed by {viewer.name}</p>;\n}\n\nfunction toneFor(status: Status): "warn" | "ok" | "neutral" {',
            ),
        ),
        (
            "  const needle = query.toLowerCase();\n  const shown = invoices.filter((item) => item.vendor.toLowerCase().includes(needle));",
            "  const term = query.toLowerCase();\n  const shown = invoices.filter((item) => item.vendor.toLowerCase().includes(term));",
        ),
        (
            "// Lists invoices with a search box and a status badge per row.",
            "// Shows invoices in a searchable list, one status badge per row.",
        ),
    ),
    Seed(
        "lv-ca-tasks",
        COMPONENT,
        "TaskBoard.tsx",
        (
            (
                "ca-barrel-omits",
                "ui/index.ts",
                'export { Spinner, Tooltip } from "./feedback";',
                'export { Tooltip } from "./feedback";',
            ),
            (
                "ca-barrel-omits",
                "ui/index.ts",
                'export { Button, TextField } from "./controls";',
                'export { Button } from "./controls";',
            ),
            (
                "ca-deep-import",
                "TaskBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, EmptyState, Panel, TextField } from "./ui";\nimport { Button } from "./ui/controls";',
            ),
            (
                "ca-deep-import",
                "TaskBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, Button, EmptyState, Panel } from "./ui";\nimport { TextField } from "./ui/controls";',
            ),
            (
                "ca-deep-import",
                "TaskBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Button, EmptyState, Panel, TextField } from "./ui";\nimport { Badge } from "./ui/display";',
            ),
            (
                "ca-deep-import",
                "TaskBoard.tsx",
                'import { Badge, Button, EmptyState, Panel, TextField } from "./ui";',
                'import { Badge, Button, Panel, TextField } from "./ui";\nimport { EmptyState } from "./ui/display";',
            ),
            (
                "ca-inline-primitive",
                "TaskBoard.tsx",
                "      <Badge tone={toneFor(task.status)}>{task.status}</Badge>",
                "      <span className={`badge badge-${toneFor(task.status)}`}>{task.status}</span>",
            ),
            (
                "ca-inline-primitive",
                "TaskBoard.tsx",
                '      <Button variant="ghost" onClick={() => onOpen(task.id)}>Open</Button>',
                '      <button type="button" className="btn btn-ghost" onClick={() => onOpen(task.id)}>Open</button>',
            ),
            (
                "ca-inline-primitive",
                "TaskBoard.tsx",
                '    return <EmptyState title="Nothing here yet" hint="New tasks appear as they are created." />;',
                '    return (\n      <div className="empty">\n        <h3>Nothing here yet</h3>\n        <p>New tasks appear as they are created.</p>\n      </div>\n    );',
            ),
            (
                "ca-inline-primitive",
                "TaskBoard.tsx",
                '      <TextField label="Search" value={query} onChange={setQuery} />',
                "      <label>\n        Search\n        <input value={query} onChange={(event) => setQuery(event.target.value)} />\n      </label>",
            ),
            (
                "ca-duplicate-subtree",
                "TaskBoard.tsx",
                "interface TaskBoardProps {",
                'export function ArchivedTaskRow({ task, onOpen }: TaskRowProps) {\n  return (\n    <li className="row">\n      <span className="row-title">{task.summary}</span>\n      <Badge tone={toneFor(task.status)}>{task.status}</Badge>\n      <Button variant="ghost" onClick={() => onOpen(task.id)}>Open</Button>\n    </li>\n  );\n}\n\nexport function FlaggedTaskRow({ task, onOpen }: TaskRowProps) {\n  return (\n    <li className="row">\n      <span className="row-title">{task.summary}</span>\n      <Badge tone={toneFor(task.status)}>{task.status}</Badge>\n      <Button variant="ghost" onClick={() => onOpen(task.id)}>Open</Button>\n    </li>\n  );\n}\n\ninterface TaskBoardProps {',
            ),
            (
                "ca-prop-drilling",
                "TaskBoard.tsx",
                'function toneFor(status: Status): "warn" | "ok" | "neutral" {',
                'interface Viewer {\n  name: string;\n}\n\nexport function AuditScreen({ viewer }: { viewer: Viewer }) {\n  return <AuditFrame viewer={viewer} />;\n}\n\nfunction AuditFrame({ viewer }: { viewer: Viewer }) {\n  return <AuditBody viewer={viewer} />;\n}\n\nfunction AuditBody({ viewer }: { viewer: Viewer }) {\n  return <AuditFooter viewer={viewer} />;\n}\n\nfunction AuditFooter({ viewer }: { viewer: Viewer }) {\n  return <p>Reviewed by {viewer.name}</p>;\n}\n\nfunction toneFor(status: Status): "warn" | "ok" | "neutral" {',
            ),
        ),
        (
            "  const needle = query.toLowerCase();\n  const shown = tasks.filter((item) => item.summary.toLowerCase().includes(needle));",
            "  const term = query.toLowerCase();\n  const shown = tasks.filter((item) => item.summary.toLowerCase().includes(term));",
        ),
        (
            "// Lists tasks with a search box and a status badge per row.",
            "// Shows tasks in a searchable list, one status badge per row.",
        ),
    ),
)

register_lens(JS_FP, JS_FP_SEEDS)
register_lens(COMPONENT, COMPONENT_SEEDS)
