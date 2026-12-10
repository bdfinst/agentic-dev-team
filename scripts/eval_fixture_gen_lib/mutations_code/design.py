"""Code-defect mutations and seed profiles for structure-review, naming-review, domain-review and arch-review.

Each seed is a clean Python package under `evals/fixtures/lv-*`. A mutation kind
finds its sites in the seed's file tree, and each site is one exact-text
replacement that must differ from the seed in a single hunk (`ExactReplace`).
The finding id is `<kind>-<file stem>-line-<n>`; a site that cannot give one
unambiguous finding becomes a blocked target, so the generator refuses it.

A kind's `contract` names the section of `plugins/dev-team/agents/<lens>.md` that
states the defect, so a reader can check each label against the text it comes
from. Subjective defects (a nicer name, a smaller function) are not planted:
only what the contract states plainly.
"""

from __future__ import annotations

import ast
import builtins
import re
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import PurePosixPath

from ..core import (
    MutationKind,
    SeedProfile,
    Target,
    load_tree,
    register_mutation,
    register_seed,
)
from ._edit import (
    ExactReplace,
    anchor_names,
    finding_ids,
    make_target,
    mutant_hazard,
    no_site_target,
    require_fixtures_dir,
)
from ._sites import SourceIndex, line_of, parse_or_none, scope_at, statement_blocks

STRUCTURE, NAMING, DOMAIN, ARCH = (
    "structure-review",
    "naming-review",
    "domain-review",
    "arch-review",
)

SEED_STEMS = {
    STRUCTURE: (
        "lv-st-ledger",
        "lv-st-restock",
        "lv-st-shipping-rates",
        "lv-st-appointments",
        "lv-st-library-loans",
        "lv-st-parking-fees",
        "lv-st-recipe-scaling",
        "lv-st-gradebook",
    ),
    NAMING: (
        "lv-nm-late-fees",
        "lv-nm-trip-planner",
        "lv-nm-payroll-run",
        "lv-nm-seat-booking",
        "lv-nm-loan-terms",
        "lv-nm-meter-readings",
        "lv-nm-course-credits",
        "lv-nm-pet-boarding",
    ),
    DOMAIN: (
        "lv-dm-order-cancellation",
        "lv-dm-loan-approval",
        "lv-dm-room-booking",
        "lv-dm-library-lending",
        "lv-dm-support-ticket",
        "lv-dm-coupon-redemption",
        "lv-dm-shift-roster",
        "lv-dm-warranty-claim",
    ),
    ARCH: (
        "lv-ar-checkout",
        "lv-ar-loan-desk",
        "lv-ar-clinic-booking",
        "lv-ar-library-desk",
        "lv-ar-hotel-reservations",
        "lv-ar-payroll-run",
        "lv-ar-ticket-triage",
        "lv-ar-fleet-dispatch",
    ),
}


# --- the edit and the site -----------------------------------------------------


@dataclass(frozen=True)
class _DesignSite:
    """One place a kind can act: `old` becomes `new` (whole lines) at `line`."""

    path: str
    line: int
    old: str
    new: str
    summary: str
    keywords: tuple[str, ...] = ()
    blocked: str | None = None
    # Further `(file, seed line)` spots a correct report may point at, such as
    # the other module of a circular import.
    places: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True)
class _Kind:
    """`contract` is the section of the lens's agent file that states the defect;
    a kind with no contract plants nothing, so its derivative stays clean."""

    name: str
    noun: str
    lens: str
    find: Callable[[str, dict[str, str]], list[_DesignSite]]
    keywords: tuple[str, ...] = ()
    severities: tuple[str, ...] = ()
    contract: str = ""


KINDS: dict[str, _Kind] = {}


def _kind(kind: _Kind) -> _Kind:
    KINDS[kind.name] = kind
    register_mutation(MutationKind(kind.name, kind.noun))
    return kind


def targets_for(name: str, stem: str, tree: dict[str, str]) -> tuple[Target, ...]:
    """One target per site of kind `name` in seed `stem`'s file tree."""
    kind = KINDS[name]
    sites = [_checked(site, tree) for site in kind.find(stem, tree)]
    if not sites:
        return (no_site_target(kind.noun, "the fixture"),)
    ids = (
        finding_ids(
            kind.name,
            [site.path for site in sites],
            [site.line for site in sites],
        )
        if kind.contract
        else [None] * len(sites)
    )
    return tuple(
        _target(kind, site, finding_id, tree)
        for site, finding_id in zip(sites, ids, strict=True)
    )


def _checked(site: _DesignSite, tree: dict[str, str]) -> _DesignSite:
    """The site, or a blocked one when its mutant would crash instead of showing the defect."""
    text = tree.get(site.path, "")
    if site.blocked or not site.path.endswith(".py") or text.count(site.old) != 1:
        return site
    hazard = mutant_hazard(text, text.replace(site.old, site.new, 1))
    return _blocked(site, hazard) if hazard else site


def _scope_name(site: _DesignSite, text: str) -> str:
    """The function or class that holds the site's line; a report of the site quotes it."""
    tree = parse_or_none(text) if site.path.endswith(".py") else None
    return (scope_at(tree, site.line) if tree is not None else None) or ""


def _target(
    kind: _Kind, site: _DesignSite, finding_id: str | None, tree: dict[str, str]
) -> Target:
    text = tree.get(site.path, "")
    return make_target(
        site.summary,
        (ExactReplace(site.path, site.old, site.new),),
        blocked=site.blocked,
        finding_id=finding_id,
        keywords=kind.keywords,
        severities=kind.severities,
        provenance=f"Contract: plugins/dev-team/agents/{kind.lens}.md § {kind.contract}.",
        names=anchor_names(*site.keywords, _scope_name(site, text)),
        places=site.places,
    )


# --- reading a seed's source ---------------------------------------------------


def _python_files(tree: dict[str, str]) -> Iterator[tuple[str, str, ast.Module]]:
    for path, text in sorted(tree.items()):
        module = parse_or_none(text) if path.endswith(".py") else None
        if module is not None:
            yield path, text, module


def _word_count(tree: dict[str, str], word: str) -> int:
    pattern = re.compile(rf"\b{re.escape(word)}\b")
    return sum(len(pattern.findall(text)) for text in tree.values())


def _span_site(
    path: str,
    text: str,
    edits: list[tuple[int, int, str]],
    summary: str,
    keywords: tuple[str, ...] = (),
) -> _DesignSite:
    """A site from character-span replacements that keep the line count.

    `old` and `new` are the whole seed lines the spans touch, so the replacement is
    one hunk when the touched lines are adjacent.
    """
    index = SourceIndex(text)
    mutant = text
    for start, end, replacement in sorted(edits, reverse=True):
        mutant = mutant[:start] + replacement + mutant[end:]
    first = index.line_of(min(start for start, _, _ in edits))
    last = index.line_of(max(end for _, end, _ in edits) - 1)
    seed_lines = text.splitlines(keepends=True)
    mutant_lines = mutant.splitlines(keepends=True)
    return _widened(
        _DesignSite(path, first, "", "", summary, keywords),
        text,
        seed_lines,
        mutant_lines,
        last,
    )


def _widened(
    site: _DesignSite, text: str, seed_lines, mutant_lines, last: int
) -> _DesignSite:
    """Give the site the seed lines it touches, plus the lines above it until the
    text occurs once in the file. The added lines are the same in the mutant, so
    the change stays one hunk."""
    first = site.line
    while (
        "".join(seed_lines[first - 1 : last])
        and text.count("".join(seed_lines[first - 1 : last])) > 1
    ):
        if first == 1:
            return _blocked(site, "the line occurs more than once in the file")
        first -= 1
    return _DesignSite(
        site.path,
        site.line,
        "".join(seed_lines[first - 1 : last]),
        "".join(mutant_lines[first - 1 : last]),
        site.summary,
        site.keywords,
    )


# --- locals assigned on one line and used on the next --------------------------


@dataclass(frozen=True)
class _Local:
    path: str
    text: str
    function: str
    name: str
    store: ast.Name
    use: ast.Name
    value: ast.expr
    taken: frozenset[str]


def _adjacent_locals(tree: dict[str, str]) -> list[_Local]:
    """Locals a function assigns once and reads once, on the next line.

    The two lines are adjacent, so renaming the local is a single hunk. Any other
    use of the name in the function disqualifies it.
    """
    found = []
    for path, text, module in _python_files(tree):
        for function in ast.walk(module):
            if not isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            names = [n for n in ast.walk(function) if isinstance(n, ast.Name)]
            taken = frozenset(n.id for n in names) | {
                a.arg for a in ast.walk(function) if isinstance(a, ast.arg)
            }
            for statements in statement_blocks(function):
                for first, second in pairwise(statements):
                    local = _local_of(path, text, function, first, second, names, taken)
                    if local:
                        found.append(local)
    unique = {(f.path, f.store.lineno, f.store.col_offset): f for f in found}
    return [unique[key] for key in sorted(unique)]


def _local_of(path, text, function, first, second, names, taken) -> _Local | None:
    if not (
        isinstance(first, ast.Assign)
        and len(first.targets) == 1
        and isinstance(first.targets[0], ast.Name)
        and second.lineno == first.end_lineno + 1
    ):
        return None
    store = first.targets[0]
    mentions = [n for n in names if n.id == store.id]
    uses = [n for n in mentions if n is not store]
    if len(mentions) != 2 or len(uses) != 1 or uses[0].lineno != second.lineno:
        return None
    return _Local(
        path, text, function.name, store.id, store, uses[0], first.value, taken
    )


def _rename_local(local: _Local, new: str, summary: str, anchors) -> _DesignSite:
    index = SourceIndex(local.text)
    edits = [(*index.span(node), new) for node in (local.store, local.use)]
    site = _span_site(local.path, local.text, edits, summary, anchors)
    if new in local.taken:
        return _blocked(site, f"{new!r} is already a name in {local.function}")
    return site


def _blocked(site: _DesignSite, why: str) -> _DesignSite:
    return _DesignSite(site.path, site.line, "", "", site.summary, blocked=why)


# --- naming-review -------------------------------------------------------------

BOOLEAN_PREFIXES = ("is_", "has_", "can_", "should_")
FLAG_NAMES = ("flag", "check", "status")
ANTONYMS = {
    "paid": "unpaid",
    "unpaid": "paid",
    "active": "inactive",
    "inactive": "active",
    "valid": "invalid",
    "invalid": "valid",
    "enabled": "disabled",
    "disabled": "enabled",
    "open": "closed",
    "closed": "open",
    "expired": "current",
    "failed": "succeeded",
    "succeeded": "failed",
}
# Vowel-stripped forms no style guide accepts; `cfg` and `qty` are too common to
# be an unambiguous finding.
ABBREVIATIONS = {
    "customer": "cstmr",
    "quantity": "qnty",
    "amount": "amnt",
    "message": "mssg",
    "total": "ttl",
    "price": "prc",
    "balance": "blnc",
    "address": "adrs",
    "order": "ordr",
    "invoice": "invc",
    "discount": "dscnt",
    "weight": "wght",
    "payment": "pymnt",
    "reading": "rdng",
    "booking": "bkng",
    "student": "stdnt",
}
VERBS = frozenset(
    [
        "calculate",
        "compute",
        "build",
        "parse",
        "load",
        "save",
        "send",
        "validate",
        "render",
        "format",
        "apply",
        "create",
        "update",
        "find",
        "fetch",
        "check",
        "normalize",
        "summarize",
        "estimate",
        "convert",
        "collect",
        "select",
        "assign",
        "generate",
        "schedule",
        "resolve",
        "merge",
        "filter",
        "sort",
        "group",
        "count",
        "extract",
        "publish",
        "register",
        "reserve",
        "redeem",
        "approve",
        "reject",
        "issue",
        "renew",
        "charge",
        "refund",
        "settle",
        "allocate",
        "run",
        "bill",
    ]
)
GENERIC_NAMES = ("process_data", "handle", "do_work", "manage_records")
TRIVIAL_LITERALS = {0, 1, -1}


def _find_magic_numbers(stem: str, tree: dict[str, str]) -> list[_DesignSite]:
    sites = []
    for path, text, module in _python_files(tree):
        constants = {
            node.targets[0].id: node.value
            for node in module.body
            if isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id.isupper()
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, int | float)
            and not isinstance(node.value.value, bool)
        }
        loads = [
            n
            for n in ast.walk(module)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
        ]
        for use in loads:
            if use.id not in constants or _word_count(tree, use.id) != 2:
                continue
            literal = ast.get_source_segment(text, constants[use.id]) or ""
            index = SourceIndex(text)
            site = _span_site(
                path,
                text,
                [(*index.span(use), literal)],
                f"the one use of `{use.id}` becomes the literal `{literal}`",
                (use.id,),
            )
            if constants[use.id].value in TRIVIAL_LITERALS:
                site = _blocked(
                    site,
                    f"`{literal}` is not a magic number, so the literal is no defect",
                )
            sites.append(site)
    return sites


def _unreferenced_functions(tree: dict[str, str]):
    """Public functions and methods whose name appears once in the whole fixture,
    on their own `def` line, so a rename touches that line alone."""
    for path, text, module in _python_files(tree):
        for node in ast.walk(module):
            if (
                isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
                and not node.name.startswith("_")
                and _word_count(tree, node.name) == 1
            ):
                yield path, text, module, node


def _rename_function(
    path, text, module, function, new, summary, anchors
) -> _DesignSite:
    lines = text.splitlines(keepends=True)
    old = lines[function.lineno - 1]
    renamed = re.sub(rf"\b{function.name}\b", new, old, count=1)
    site = _DesignSite(path, function.lineno, old, renamed, summary, anchors)
    taken = {n.id for n in ast.walk(module) if isinstance(n, ast.Name)} | {
        n.name
        for n in ast.walk(module)
        if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
    }
    if new in taken:
        return _blocked(site, f"{new!r} is already a name in {path}")
    return site


def _find_noun_function_names(stem: str, tree: dict[str, str]) -> list[_DesignSite]:
    sites = []
    for path, text, module, function in _unreferenced_functions(tree):
        verb, _, noun = function.name.partition("_")
        if verb in VERBS and noun:
            site = _rename_function(
                path,
                text,
                module,
                function,
                noun,
                f"`{function.name}` is renamed `{noun}`, a noun",
                (function.name,),
            )
            leftover = noun.partition("_")[0]
            if leftover in VERBS and not site.blocked:
                site = _blocked(
                    site, f"`{noun}` starts with the verb `{leftover}`, not a noun"
                )
            sites.append(site)
    return sites


def _find_generic_function_names(stem: str, tree: dict[str, str]) -> list[_DesignSite]:
    sites = []
    for place, (path, text, module, function) in enumerate(
        _unreferenced_functions(tree)
    ):
        new = GENERIC_NAMES[place % len(GENERIC_NAMES)]
        sites.append(
            _rename_function(
                path,
                text,
                module,
                function,
                new,
                f"`{function.name}` is renamed `{new}`, a generic verb",
                (function.name, *([new] if "_" in new else [])),
            )
        )
    return sites


def _find_non_predicate_booleans(stem: str, tree: dict[str, str]) -> list[_DesignSite]:
    sites = []
    for place, local in enumerate(
        loc
        for loc in _adjacent_locals(tree)
        if loc.name.startswith(BOOLEAN_PREFIXES)
        and isinstance(loc.value, ast.Compare | ast.BoolOp)
    ):
        new = FLAG_NAMES[place % len(FLAG_NAMES)]
        sites.append(
            _rename_local(
                local,
                new,
                f"boolean `{local.name}` in {local.function} is renamed `{new}`",
                (local.name,),
            )
        )
    return sites


def _swap_token(name: str, table: dict[str, str]) -> str | None:
    tokens = name.split("_")
    for position, token in enumerate(tokens):
        if token in table:
            tokens[position] = table[token]
            return "_".join(tokens)
    return None


def _find_opposite_names(stem: str, tree: dict[str, str]) -> list[_DesignSite]:
    sites = []
    for local in _adjacent_locals(tree):
        new = _swap_token(local.name, ANTONYMS)
        if new:
            sites.append(
                _rename_local(
                    local,
                    new,
                    f"`{local.name}` in {local.function} is renamed `{new}`, "
                    "the opposite of what it holds",
                    (new, local.name),
                )
            )
    return sites


def _find_abbreviated_names(stem: str, tree: dict[str, str]) -> list[_DesignSite]:
    sites = []
    for local in _adjacent_locals(tree):
        new = _swap_token(local.name, ABBREVIATIONS)
        if new and not local.name.startswith(BOOLEAN_PREFIXES):
            sites.append(
                _rename_local(
                    local,
                    new,
                    f"`{local.name}` in {local.function} is renamed `{new}`",
                    (new, local.name),
                )
            )
    return sites


_kind(
    _Kind(
        "magic-number",
        "named constant used once",
        NAMING,
        _find_magic_numbers,
        (
            "magic",
            "named constant",
            "hardcoded",
            "hard-coded",
            "hard coded",
            "unnamed",
            "numeric literal",
            "bare number",
        ),
        ("warning",),
        "Detect (Magic values)",
    )
)
_kind(
    _Kind(
        "noun-function-name",
        "public function with a verb-first name",
        NAMING,
        _find_noun_function_names,
        ("noun", "a verb", "verb-", "verb phrase", "action verb"),
        ("error",),
        "Severity Anchors (noun used as function name)",
    )
)
_kind(
    _Kind(
        "generic-function-name",
        "public function whose name nothing else uses",
        NAMING,
        _find_generic_function_names,
        (
            "generic",
            "vague",
            "uninformative",
            "non-descriptive",
            "not descriptive",
            "intent-revealing",
            "reveal its intent",
            "says nothing",
        ),
        ("warning", "suggestion"),
        "Detect (Intent: functions not describing action)",
    )
)
_kind(
    _Kind(
        "non-predicate-boolean",
        "boolean local with an is/has/can/should name",
        NAMING,
        _find_non_predicate_booleans,
        ("boolean", "predicate", "is/has", "is_/has_", "is_ or has_", "can/should"),
        ("warning", "suggestion"),
        "Detect (Conventions: booleans missing is/has/can/should)",
    )
)
_kind(
    _Kind(
        "opposite-name",
        "local named for a state or its opposite",
        NAMING,
        _find_opposite_names,
        ("misleading", "opposite", "contradict"),
        ("error",),
        "Severity Anchors (name signals the opposite of the value)",
    )
)
_kind(
    _Kind(
        "abbreviated-name",
        "local named for a spelled-out concept",
        NAMING,
        _find_abbreviated_names,
        ("abbreviat", "spell", "cryptic", "truncat", "shortened", "full word"),
        ("warning", "suggestion"),
        "Detect (Consistency: non-standard abbreviations)",
    )
)


# --- structure-review ----------------------------------------------------------


def _line_site_import(
    path, text, module, statement, summary, keywords
) -> _DesignSite | None:
    """A site that adds the import `statement` after the file's last import."""
    imports = [n for n in module.body if isinstance(n, ast.Import | ast.ImportFrom)]
    if not imports:
        return None
    last = imports[-1]
    lines = text.splitlines(keepends=True)
    old = "".join(lines[last.lineno - 1 : last.end_lineno])
    return _DesignSite(
        path, last.end_lineno + 1, old, f"{old}{statement}\n", summary, keywords
    )


def _module_name(path: str) -> str:
    return PurePosixPath(path).with_suffix("").as_posix().replace("/", ".")


def _first_public_name(module: ast.Module) -> str | None:
    return next(
        (
            node.name
            for node in module.body
            if isinstance(node, ast.ClassDef | ast.FunctionDef)
            and not node.name.startswith("_")
        ),
        None,
    )


def _imported_modules(module: ast.Module) -> set[str]:
    names = set()
    for node in ast.walk(module):
        if isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.add(node.module)
        elif isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
    return names


def _find_circular_imports(stem: str, tree: dict[str, str]) -> list[_DesignSite]:
    """For each module that imports a sibling the sibling does not import back,
    the sibling gains an import of the module: a two-module cycle."""
    parsed = {path: (text, module) for path, text, module in _python_files(tree)}
    by_name = {_module_name(path): path for path in parsed}
    imports = {
        path: {by_name[name] for name in _imported_modules(module) if name in by_name}
        for path, (_, module) in parsed.items()
    }
    sites = []
    for importer in sorted(parsed):
        name = _first_public_name(parsed[importer][1])
        for imported in sorted(imports[importer]):
            if name is None or importer in imports[imported] or imported == importer:
                continue
            first, second = _module_name(importer), _module_name(imported)
            site = _line_site_import(
                imported,
                *parsed[imported],
                f"from {first} import {name}",
                f"`{second}` now imports `{first}`, which already imports it",
                (first, second),
            )
            if site:
                sites.append(
                    replace(site, places=_import_lines(parsed, importer, second))
                )
    return sites


def _import_lines(
    parsed: dict[str, tuple[str, ast.Module]], importer: str, imported: str
) -> tuple[tuple[str, int], ...]:
    """The lines of `importer` that import the module `imported`."""
    return tuple(
        (importer, node.lineno)
        for node in ast.walk(parsed[importer][1])
        if isinstance(node, ast.ImportFrom) and node.module == imported
    )


def _row_finder(kind: str) -> Callable[[str, dict[str, str]], list[_DesignSite]]:
    """Sites from the hand-written rows of one kind for a seed."""

    def find(stem: str, tree: dict[str, str]) -> list[_DesignSite]:
        sites = []
        for row_kind, path, old, new, summary, keyword in _ROWS.get(stem, ()):
            if row_kind != kind:
                continue
            text = tree.get(path, "")
            if text.count(old) != 1:
                sites.append(
                    _DesignSite(
                        path,
                        1,
                        "",
                        "",
                        summary,
                        blocked=f"{path} no longer holds the one text this edit replaces",
                    )
                )
            else:
                sites.append(
                    _DesignSite(path, line_of(text, old), old, new, summary, (keyword,))
                )
        return sites

    return find


# Each row is one hunk the contract names: (kind, path, seed text, mutant text,
# summary, the name a finding quotes). A seed that drifts blocks its row.
_ROWS = {
    "lv-st-ledger": (
        (
            "nesting-depth",
            "ledger/rules.py",
            "        if entry.account.code != code:\n            continue\n        if entry.posted_on < start:\n            continue\n        if entry.posted_on > end:\n            continue\n        total += to_cents(entry.amount)\n",
            "        if entry.account.code == code:\n            if entry.posted_on >= start:\n                if entry.posted_on <= end:\n                    total += to_cents(entry.amount)\n",
            "the guard clauses of `total_for_period` become four nested levels",
            "total_for_period",
        ),
        (
            "nesting-depth",
            "ledger/rules.py",
            "        if not entry.account.is_active:\n            continue\n        if entry.posted_on > today:\n            continue\n        if not check_entry(entry):\n            ready += 1\n",
            "        if entry.account.is_active:\n            if entry.posted_on <= today:\n                if not check_entry(entry):\n                    ready += 1\n",
            "the guard clauses of `count_ready` become four nested levels",
            "count_ready",
        ),
        (
            "duplicated-block",
            "ledger/rules.py",
            "        total += to_cents(entry.amount)\n",
            "        scaled = entry.amount * 100\n        cents = int(scaled)\n        if scaled - cents >= 0.5:\n            cents += 1\n        total += cents\n",
            "`to_cents` is inlined in `total_for_period`",
            "to_cents",
        ),
        (
            "duplicated-block",
            "ledger/service.py",
            "            balance += to_cents(entry.amount)\n",
            "            scaled = entry.amount * 100\n            cents = int(scaled)\n            if scaled - cents >= 0.5:\n                cents += 1\n            balance += cents\n",
            "`to_cents` is inlined in `balance_cents`",
            "to_cents",
        ),
        (
            "duplicated-block",
            "ledger/service.py",
            "            cents = to_cents(entry.amount)\n",
            "            scaled = entry.amount * 100\n            cents = int(scaled)\n            if scaled - cents >= 0.5:\n                cents += 1\n",
            "`to_cents` is inlined in `largest_entry_cents`",
            "to_cents",
        ),
        (
            "inline-construction",
            "ledger/service.py",
            "        self._store = store\n",
            "        self._store = MemoryStore()\n",
            "`PostingService` builds its own `MemoryStore` instead of using the injected one",
            "MemoryStore",
        ),
        (
            "inline-construction",
            "ledger/service.py",
            "        self._clock = clock\n",
            "        self._clock = SystemClock()\n",
            "`PostingService` builds its own `SystemClock` instead of using the injected one",
            "SystemClock",
        ),
    ),
    "lv-st-restock": (
        (
            "nesting-depth",
            "restock/rules.py",
            "        if item.is_discontinued:\n            continue\n        if item.on_hand >= item.reorder_point:\n            continue\n        if item.case_size <= 0:\n            continue\n        total += cases_needed(item.target_level - item.on_hand, item.case_size)\n",
            "        if not item.is_discontinued:\n            if item.on_hand < item.reorder_point:\n                if item.case_size > 0:\n                    total += cases_needed(item.target_level - item.on_hand, item.case_size)\n",
            "the guard clauses of `total_cases_to_order` become four nested levels",
            "total_cases_to_order",
        ),
        (
            "nesting-depth",
            "restock/rules.py",
            "        if item.is_discontinued:\n            continue\n        if item.case_size <= 0:\n            continue\n        if item.on_hand < item.reorder_point:\n            count += 1\n",
            "        if not item.is_discontinued:\n            if item.case_size > 0:\n                if item.on_hand < item.reorder_point:\n                    count += 1\n",
            "the guard clauses of `count_low_stock` become four nested levels",
            "count_low_stock",
        ),
        (
            "duplicated-block",
            "restock/rules.py",
            "        total += cases_needed(item.target_level - item.on_hand, item.case_size)\n",
            "        cases = (item.target_level - item.on_hand) // item.case_size\n        if (item.target_level - item.on_hand) % item.case_size:\n            cases += 1\n        total += cases\n",
            "`cases_needed` is inlined in `total_cases_to_order`",
            "cases_needed",
        ),
        (
            "duplicated-block",
            "restock/service.py",
            "                order[item.sku] = cases_needed(item.target_level - item.on_hand, item.case_size)\n",
            "                cases = (item.target_level - item.on_hand) // item.case_size\n                if (item.target_level - item.on_hand) % item.case_size:\n                    cases += 1\n                order[item.sku] = cases\n",
            "`cases_needed` is inlined in `plan_order`",
            "cases_needed",
        ),
        (
            "duplicated-block",
            "restock/service.py",
            "                value += cases_needed(shortfall, item.case_size) * case_cost\n",
            "                cases = shortfall // item.case_size\n                if shortfall % item.case_size:\n                    cases += 1\n                value += cases * case_cost\n",
            "`cases_needed` is inlined in `order_value`",
            "cases_needed",
        ),
        (
            "inline-construction",
            "restock/service.py",
            "        self._log = log\n",
            "        self._log = MemoryLog()\n",
            "`RestockService` builds its own `MemoryLog` instead of using the injected one",
            "MemoryLog",
        ),
        (
            "inline-construction",
            "restock/service.py",
            "        self._clock = clock\n",
            "        self._clock = SystemClock()\n",
            "`RestockService` builds its own `SystemClock` instead of using the injected one",
            "SystemClock",
        ),
    ),
    "lv-st-shipping-rates": (
        (
            "nesting-depth",
            "shipping/rules.py",
            "        if parcel.weight_kg <= 0:\n            continue\n        if parcel.zone not in ZONE_RATES:\n            continue\n        if parcel.is_oversized:\n            continue\n        total += round_up_half(parcel.weight_kg) * ZONE_RATES[parcel.zone]\n",
            "        if parcel.weight_kg > 0:\n            if parcel.zone in ZONE_RATES:\n                if not parcel.is_oversized:\n                    total += round_up_half(parcel.weight_kg) * ZONE_RATES[parcel.zone]\n",
            "the guard clauses of `base_total` become four nested levels",
            "base_total",
        ),
        (
            "nesting-depth",
            "shipping/rules.py",
            "        if parcel.zone not in ZONE_RATES:\n            continue\n        if parcel.weight_kg <= 0:\n            continue\n        if parcel.is_fragile or parcel.is_oversized:\n            count += 1\n",
            "        if parcel.zone in ZONE_RATES:\n            if parcel.weight_kg > 0:\n                if parcel.is_fragile or parcel.is_oversized:\n                    count += 1\n",
            "the guard clauses of `count_surcharged` become four nested levels",
            "count_surcharged",
        ),
        (
            "duplicated-block",
            "shipping/rules.py",
            "        total += round_up_half(parcel.weight_kg) * ZONE_RATES[parcel.zone]\n",
            "        whole = int(parcel.weight_kg)\n        rounded = float(whole)\n        if parcel.weight_kg > whole:\n            rounded += 0.5\n        if parcel.weight_kg > whole + 0.5:\n            rounded += 0.5\n        total += rounded * ZONE_RATES[parcel.zone]\n",
            "`round_up_half` is inlined in `base_total`",
            "round_up_half",
        ),
        (
            "duplicated-block",
            "shipping/service.py",
            "        price = round_up_half(parcel.weight_kg) * ZONE_RATES[parcel.zone]\n",
            "        whole = int(parcel.weight_kg)\n        rounded = float(whole)\n        if parcel.weight_kg > whole:\n            rounded += 0.5\n        if parcel.weight_kg > whole + 0.5:\n            rounded += 0.5\n        price = rounded * ZONE_RATES[parcel.zone]\n",
            "`round_up_half` is inlined in `quote`",
            "round_up_half",
        ),
        (
            "duplicated-block",
            "shipping/service.py",
            "                billable = round_up_half(parcel.weight_kg)\n",
            "                whole = int(parcel.weight_kg)\n                billable = float(whole)\n                if parcel.weight_kg > whole:\n                    billable += 0.5\n                if parcel.weight_kg > whole + 0.5:\n                    billable += 0.5\n",
            "`round_up_half` is inlined in `cheapest_weight`",
            "round_up_half",
        ),
        (
            "inline-construction",
            "shipping/service.py",
            "        self._audit = audit\n",
            "        self._audit = MemoryAudit()\n",
            "`QuoteService` builds its own `MemoryAudit` instead of using the injected one",
            "MemoryAudit",
        ),
        (
            "inline-construction",
            "shipping/service.py",
            "        self._surcharges = surcharges\n",
            "        self._surcharges = FlatSurcharges()\n",
            "`QuoteService` builds its own `FlatSurcharges` instead of using the injected one",
            "FlatSurcharges",
        ),
    ),
    "lv-st-appointments": (
        (
            "nesting-depth",
            "clinic/rules.py",
            "        if appointment.is_cancelled:\n            continue\n        if appointment.length_minutes <= 0:\n            continue\n        if appointment.start_minute < day.open_minute:\n            continue\n        total += slots_needed(appointment.length_minutes, SLOT_MINUTES)\n",
            "        if not appointment.is_cancelled:\n            if appointment.length_minutes > 0:\n                if appointment.start_minute >= day.open_minute:\n                    total += slots_needed(appointment.length_minutes, SLOT_MINUTES)\n",
            "the guard clauses of `booked_slots` become four nested levels",
            "booked_slots",
        ),
        (
            "nesting-depth",
            "clinic/rules.py",
            "        if other.is_cancelled:\n            continue\n        if other.start_minute >= end_minute:\n            continue\n        if other.start_minute + other.length_minutes > appointment.start_minute:\n            conflicts += 1\n",
            "        if not other.is_cancelled:\n            if other.start_minute < end_minute:\n                if other.start_minute + other.length_minutes > appointment.start_minute:\n                    conflicts += 1\n",
            "the guard clauses of `count_conflicts` become four nested levels",
            "count_conflicts",
        ),
        (
            "duplicated-block",
            "clinic/rules.py",
            "        total += slots_needed(appointment.length_minutes, SLOT_MINUTES)\n",
            "        slots = appointment.length_minutes // SLOT_MINUTES\n        if appointment.length_minutes % SLOT_MINUTES:\n            slots += 1\n        total += slots\n",
            "`slots_needed` is inlined in `booked_slots`",
            "slots_needed",
        ),
        (
            "duplicated-block",
            "clinic/service.py",
            "                taken += slots_needed(appointment.length_minutes, SLOT_MINUTES)\n",
            "                slots = appointment.length_minutes // SLOT_MINUTES\n                if appointment.length_minutes % SLOT_MINUTES:\n                    slots += 1\n                taken += slots\n",
            "`slots_needed` is inlined in `free_slots`",
            "slots_needed",
        ),
        (
            "duplicated-block",
            "clinic/service.py",
            "                slots = slots_needed(appointment.length_minutes, SLOT_MINUTES)\n",
            "                slots = appointment.length_minutes // SLOT_MINUTES\n                if appointment.length_minutes % SLOT_MINUTES:\n                    slots += 1\n",
            "`slots_needed` is inlined in `longest_booking`",
            "slots_needed",
        ),
        (
            "inline-construction",
            "clinic/service.py",
            "        self._notifier = notifier\n",
            "        self._notifier = ConsoleNotifier()\n",
            "`BookingService` builds its own `ConsoleNotifier` instead of using the injected one",
            "ConsoleNotifier",
        ),
        (
            "inline-construction",
            "clinic/service.py",
            "        self._waitlist = waitlist\n",
            "        self._waitlist = MemoryWaitlist()\n",
            "`BookingService` builds its own `MemoryWaitlist` instead of using the injected one",
            "MemoryWaitlist",
        ),
    ),
    "lv-st-library-loans": (
        (
            "nesting-depth",
            "loans/rules.py",
            "        if loan.is_returned:\n            continue\n        if loan.loan_days <= 0:\n            continue\n        if add_business_days(loan.borrowed_on, loan.loan_days) >= today:\n            continue\n        titles.append(loan.title)\n",
            "        if not loan.is_returned:\n            if loan.loan_days > 0:\n                if add_business_days(loan.borrowed_on, loan.loan_days) < today:\n                    titles.append(loan.title)\n",
            "the guard clauses of `overdue_titles` become four nested levels",
            "overdue_titles",
        ),
        (
            "nesting-depth",
            "loans/rules.py",
            "        if loan.is_returned:\n            continue\n        if loan.member != member:\n            continue\n        if not check_loan(loan):\n            count += 1\n",
            "        if not loan.is_returned:\n            if loan.member == member:\n                if not check_loan(loan):\n                    count += 1\n",
            "the guard clauses of `count_open_loans` become four nested levels",
            "count_open_loans",
        ),
        (
            "duplicated-block",
            "loans/rules.py",
            "        if add_business_days(loan.borrowed_on, loan.loan_days) >= today:\n            continue\n",
            "        current = loan.borrowed_on\n        remaining = loan.loan_days\n        while remaining > 0:\n            current += timedelta(days=1)\n            if current.weekday() < 5:\n                remaining -= 1\n        if current >= today:\n            continue\n",
            "`add_business_days` is inlined in `overdue_titles`",
            "add_business_days",
        ),
        (
            "duplicated-block",
            "loans/service.py",
            "        due = add_business_days(loan.borrowed_on, loan.loan_days)\n",
            "        due = loan.borrowed_on\n        remaining = loan.loan_days\n        while remaining > 0:\n            due += timedelta(days=1)\n            if due.weekday() < 5:\n                remaining -= 1\n",
            "`add_business_days` is inlined in `due_date`",
            "add_business_days",
        ),
        (
            "duplicated-block",
            "loans/service.py",
            "                ends = add_business_days(loan.borrowed_on, loan.loan_days)\n",
            "                ends = loan.borrowed_on\n                remaining = loan.loan_days\n                while remaining > 0:\n                    ends += timedelta(days=1)\n                    if ends.weekday() < 5:\n                        remaining -= 1\n",
            "`add_business_days` is inlined in `remind`",
            "add_business_days",
        ),
        (
            "inline-construction",
            "loans/service.py",
            "        self._clock = clock\n",
            "        self._clock = SystemClock()\n",
            "`LendingService` builds its own `SystemClock` instead of using the injected one",
            "SystemClock",
        ),
        (
            "inline-construction",
            "loans/service.py",
            "        self._mailer = mailer\n",
            "        self._mailer = ConsoleMailer()\n",
            "`LendingService` builds its own `ConsoleMailer` instead of using the injected one",
            "ConsoleMailer",
        ),
    ),
    "lv-st-parking-fees": (
        (
            "nesting-depth",
            "parking/rules.py",
            "        if visit.minutes <= 0:\n            continue\n        if visit.is_member:\n            continue\n        if visit.has_validation:\n            continue\n        total += min(billable_hours(visit.minutes) * lot.hourly_rate, lot.daily_cap)\n",
            "        if visit.minutes > 0:\n            if not visit.is_member:\n                if not visit.has_validation:\n                    total += min(billable_hours(visit.minutes) * lot.hourly_rate, lot.daily_cap)\n",
            "the guard clauses of `lot_revenue` become four nested levels",
            "lot_revenue",
        ),
        (
            "nesting-depth",
            "parking/rules.py",
            "        if visit.minutes <= 0:\n            continue\n        if not check_visit(visit):\n            if visit.is_member or visit.has_validation:\n                count += 1\n",
            "        if visit.minutes > 0:\n            if not check_visit(visit):\n                if visit.is_member or visit.has_validation:\n                    count += 1\n",
            "the guard clauses of `count_free_visits` become four nested levels",
            "count_free_visits",
        ),
        (
            "duplicated-block",
            "parking/rules.py",
            "        total += min(billable_hours(visit.minutes) * lot.hourly_rate, lot.daily_cap)\n",
            "        hours = visit.minutes // 60\n        if visit.minutes % 60 > 10:\n            hours += 1\n        hours = max(hours, 1)\n        total += min(hours * lot.hourly_rate, lot.daily_cap)\n",
            "`billable_hours` is inlined in `lot_revenue`",
            "billable_hours",
        ),
        (
            "duplicated-block",
            "parking/service.py",
            "                hours = billable_hours(visit.minutes)\n",
            "                hours = visit.minutes // 60\n                if visit.minutes % 60 > 10:\n                    hours += 1\n                hours = max(hours, 1)\n",
            "`billable_hours` is inlined in `longest_stay_hours`",
            "billable_hours",
        ),
        (
            "duplicated-block",
            "parking/service.py",
            "                total += billable_hours(visit.minutes)\n",
            "                hours = visit.minutes // 60\n                if visit.minutes % 60 > 10:\n                    hours += 1\n                total += max(hours, 1)\n",
            "`billable_hours` is inlined in `average_hours`",
            "billable_hours",
        ),
        (
            "inline-construction",
            "parking/service.py",
            "        self._ledger = ledger\n",
            "        self._ledger = MemoryLedger()\n",
            "`FeeService` builds its own `MemoryLedger` instead of using the injected one",
            "MemoryLedger",
        ),
        (
            "inline-construction",
            "parking/service.py",
            "        self._gate = gate\n",
            "        self._gate = BarrierGate()\n",
            "`FeeService` builds its own `BarrierGate` instead of using the injected one",
            "BarrierGate",
        ),
    ),
    "lv-st-recipe-scaling": (
        (
            "nesting-depth",
            "recipes/rules.py",
            "        if ingredient.is_optional:\n            continue\n        if ingredient.amount <= 0:\n            continue\n        if not ingredient.unit.strip():\n            continue\n        total += scale_amount(ingredient.amount, factor)\n",
            "        if not ingredient.is_optional:\n            if ingredient.amount > 0:\n                if ingredient.unit.strip():\n                    total += scale_amount(ingredient.amount, factor)\n",
            "the guard clauses of `shopping_total` become four nested levels",
            "shopping_total",
        ),
        (
            "nesting-depth",
            "recipes/rules.py",
            "        if ingredient.is_optional:\n            continue\n        if ingredient.amount <= 0:\n            continue\n        if not check_ingredient(ingredient):\n            count += 1\n",
            "        if not ingredient.is_optional:\n            if ingredient.amount > 0:\n                if not check_ingredient(ingredient):\n                    count += 1\n",
            "the guard clauses of `count_scalable` become four nested levels",
            "count_scalable",
        ),
        (
            "duplicated-block",
            "recipes/rules.py",
            "        total += scale_amount(ingredient.amount, factor)\n",
            "        scaled = ingredient.amount * factor\n        if scaled >= 10:\n            quantity = float(round(scaled))\n        else:\n            quantity = round(scaled * 4) / 4\n        total += quantity\n",
            "`scale_amount` is inlined in `shopping_total`",
            "scale_amount",
        ),
        (
            "duplicated-block",
            "recipes/service.py",
            "                quantity = scale_amount(ingredient.amount, factor)\n",
            "                scaled = ingredient.amount * factor\n                if scaled >= 10:\n                    quantity = float(round(scaled))\n                else:\n                    quantity = round(scaled * 4) / 4\n",
            "`scale_amount` is inlined in `print_card`",
            "scale_amount",
        ),
        (
            "duplicated-block",
            "recipes/service.py",
            "                scaled = scale_amount(ingredient.amount, factor)\n",
            "                raw = ingredient.amount * factor\n                if raw >= 10:\n                    scaled = float(round(raw))\n                else:\n                    scaled = round(raw * 4) / 4\n",
            "`scale_amount` is inlined in `total_grams`",
            "scale_amount",
        ),
        (
            "inline-construction",
            "recipes/service.py",
            "        self._printer = printer\n",
            "        self._printer = ConsolePrinter()\n",
            "`ScalingService` builds its own `ConsolePrinter` instead of using the injected one",
            "ConsolePrinter",
        ),
        (
            "inline-construction",
            "recipes/service.py",
            "        self._converter = converter\n",
            "        self._converter = MetricConverter()\n",
            "`ScalingService` builds its own `MetricConverter` instead of using the injected one",
            "MetricConverter",
        ),
    ),
    "lv-st-gradebook": (
        (
            "nesting-depth",
            "grades/rules.py",
            "        if mark.is_excused:\n            continue\n        if mark.weight <= 0:\n            continue\n        if not 0 <= mark.score <= 100:\n            continue\n        scores.append(mark.score)\n        weights.append(mark.weight)\n",
            "        if not mark.is_excused:\n            if mark.weight > 0:\n                if 0 <= mark.score <= 100:\n                    scores.append(mark.score)\n                    weights.append(mark.weight)\n",
            "the guard clauses of `class_average` become four nested levels",
            "class_average",
        ),
        (
            "nesting-depth",
            "grades/rules.py",
            "        if mark.is_excused:\n            continue\n        if check_mark(mark):\n            continue\n        if mark.score >= cutoff:\n            passing += 1\n",
            "        if not mark.is_excused:\n            if not check_mark(mark):\n                if mark.score >= cutoff:\n                    passing += 1\n",
            "the guard clauses of `count_passing` become four nested levels",
            "count_passing",
        ),
        (
            "duplicated-block",
            "grades/rules.py",
            "    return weighted_average(scores, weights)\n",
            "    total = 0.0\n    weight_sum = 0.0\n    for score, weight in zip(scores, weights, strict=True):\n        total += score * weight\n        weight_sum += weight\n    return total / weight_sum if weight_sum else 0.0\n",
            "`weighted_average` is inlined in `class_average`",
            "weighted_average",
        ),
        (
            "duplicated-block",
            "grades/service.py",
            "        return weighted_average(scores, weights)\n",
            "        total = 0.0\n        weight_sum = 0.0\n        for score, weight in zip(scores, weights, strict=True):\n            total += score * weight\n            weight_sum += weight\n        return total / weight_sum if weight_sum else 0.0\n",
            "`weighted_average` is inlined in `student_average`",
            "weighted_average",
        ),
        (
            "duplicated-block",
            "grades/service.py",
            "        average = weighted_average(scores, weights)\n",
            "        total = 0.0\n        weight_sum = 0.0\n        for score, weight in zip(scores, weights, strict=True):\n            total += score * weight\n            weight_sum += weight\n        average = total / weight_sum if weight_sum else 0.0\n",
            "`weighted_average` is inlined in `pooled_average`",
            "weighted_average",
        ),
        (
            "inline-construction",
            "grades/service.py",
            "        self._store = store\n",
            "        self._store = MemoryStore()\n",
            "`ReportService` builds its own `MemoryStore` instead of using the injected one",
            "MemoryStore",
        ),
        (
            "inline-construction",
            "grades/service.py",
            "        self._notifier = notifier\n",
            "        self._notifier = EmailNotifier()\n",
            "`ReportService` builds its own `EmailNotifier` instead of using the injected one",
            "EmailNotifier",
        ),
    ),
}


_STRUCTURE_SEVERITIES = ("error", "warning")
_kind(
    _Kind(
        "nesting-depth",
        "function with flat guard clauses",
        STRUCTURE,
        _row_finder("nesting-depth"),
        (
            "nest",
            "depth",
            "indent",
            "guard clause",
            "early return",
            "flatten",
            "levels deep",
        ),
        _STRUCTURE_SEVERITIES,
        "Detect (Nesting: >3 levels)",
    )
)
_kind(
    _Kind(
        "duplicated-block",
        "call of a helper that can be inlined",
        STRUCTURE,
        _row_finder("duplicated-block"),
        (
            "duplicat",
            "copy-paste",
            "copied",
            "copy of",
            "reimplement",
            "re-implement",
            "inlined",
            "instead of calling",
            "instead of using",
            "DRY",
        ),
        _STRUCTURE_SEVERITIES,
        "Detect (DRY violations: duplicated code blocks)",
    )
)
_kind(
    _Kind(
        "inline-construction",
        "injected collaborator",
        STRUCTURE,
        _row_finder("inline-construction"),
        (
            "hardcoded",
            "hard-coded",
            "hard coded",
            "inject",
            "instantiat",
            "builds its own",
            "creates its own",
            "constructs its own",
            "own instance",
        ),
        _STRUCTURE_SEVERITIES,
        "Detect (Coupling issues: hardcoded dependencies)",
    )
)
_kind(
    _Kind(
        "circular-import",
        "import that no module imports back",
        STRUCTURE,
        _find_circular_imports,
        (
            "circular",
            "cycle",
            "cyclic",
            "mutual import",
            "imports each other",
            "import loop",
        ),
        _STRUCTURE_SEVERITIES,
        "Detect (Coupling issues: circular dependencies)",
    )
)


# --- domain-review ----------------------------------------------------------

_LAYERS = {
    "domain": "domain",
    "application": "application",
    "adapters": "adapters",
    "api": "adapters",
    "infrastructure": "adapters",
}
_EXPRESSION_ONLY = (
    ast.Lambda,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
)
_PLAIN_PARENTS = (
    ast.Return,
    ast.Assign,
    ast.AnnAssign,
    ast.AugAssign,
    ast.Expr,
    ast.Dict,
    ast.List,
    ast.Tuple,
    ast.Call,
    ast.keyword,
    ast.FormattedValue,
)


def _layer(path: str) -> str | None:
    return next(
        (_LAYERS[part] for part in PurePosixPath(path).parts[:-1] if part in _LAYERS),
        None,
    )


def _bound_names(module: ast.Module) -> set[str]:
    names = set(dir(builtins))
    for node in module.body:
        if isinstance(node, ast.Import | ast.ImportFrom):
            names.update(
                (alias.asname or alias.name).split(".")[0] for alias in node.names
            )
        elif isinstance(node, ast.ClassDef | ast.FunctionDef):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
    return names


@dataclass(frozen=True)
class _Member:
    """A domain method or property a caller can inline.

    A rule returns one expression over `self`; a transition guards and then sets
    one attribute (`setter` is that attribute and the value's source text).
    """

    name: str
    is_property: bool
    expression: str
    needs: frozenset[str]
    wrap: bool = False
    setter: tuple[str, str] | None = None


def _members(tree: dict[str, str]) -> dict[str, _Member]:
    """The domain members whose name is defined once in the whole fixture."""
    files = list(_python_files(tree))
    counts = Counter(
        name
        for _, _, module in files
        for node in ast.walk(module)
        for name in _defined_names(node)
    )
    members = {}
    for path, text, module in files:
        if _layer(path) != "domain":
            continue
        for cls in (n for n in module.body if isinstance(n, ast.ClassDef)):
            for function in (n for n in cls.body if isinstance(n, ast.FunctionDef)):
                if function.name.startswith("_") or counts[function.name] != 1:
                    continue
                if [a.arg for a in function.args.args] != ["self"]:
                    continue
                member = _member_of(text, function)
                if member:
                    members[function.name] = member
    return members


def _defined_names(node: ast.AST) -> list[str]:
    """The method name `node` defines, or the field names a class body declares."""
    if isinstance(node, ast.FunctionDef):
        return [node.name]
    if not isinstance(node, ast.ClassDef):
        return []
    names = []
    for stmt in node.body:
        targets = (
            stmt.targets
            if isinstance(stmt, ast.Assign)
            else [stmt.target]
            if isinstance(stmt, ast.AnnAssign)
            else []
        )
        names.extend(t.id for t in targets if isinstance(t, ast.Name))
    return names


def _member_of(text: str, function: ast.FunctionDef) -> _Member | None:
    body = function.body
    if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]
    is_property = any(
        isinstance(d, ast.Name) and d.id == "property" for d in function.decorator_list
    )
    last = body[-1] if body else None
    if len(body) == 1 and isinstance(last, ast.Return) and last.value is not None:
        expr = last.value
        parts = list(ast.walk(expr))
        if (
            expr.lineno == expr.end_lineno
            and not any(isinstance(n, _EXPRESSION_ONLY) for n in parts)
            and any(isinstance(n, ast.BinOp | ast.BoolOp | ast.Compare) for n in parts)
        ):
            return _Member(
                function.name,
                is_property,
                ast.get_source_segment(text, expr) or "",
                _free_names(expr),
                wrap=isinstance(
                    expr, ast.BinOp | ast.BoolOp | ast.Compare | ast.UnaryOp
                ),
            )
    if (
        isinstance(last, ast.Assign)
        and len(last.targets) == 1
        and isinstance(last.targets[0], ast.Attribute)
        and isinstance(last.targets[0].value, ast.Name)
        and last.targets[0].value.id == "self"
        and isinstance(last.value, ast.Attribute | ast.Name | ast.Constant)
        and all(_is_guard(stmt) for stmt in body[:-1])
        and not is_property
    ):
        return _Member(
            function.name,
            False,
            "",
            _free_names(last.value),
            setter=(
                last.targets[0].attr,
                ast.get_source_segment(text, last.value) or "",
            ),
        )
    return None


def _is_guard(stmt: ast.stmt) -> bool:
    return (
        isinstance(stmt, ast.If)
        and not stmt.orelse
        and len(stmt.body) == 1
        and isinstance(stmt.body[0], ast.Raise)
    )


def _free_names(expr: ast.expr) -> frozenset[str]:
    return frozenset(
        n.id
        for n in ast.walk(expr)
        if isinstance(n, ast.Name) and n.id != "self" and n.id not in dir(builtins)
    )


def _callers(tree: dict[str, str], members: dict[str, _Member]):
    """Each use of a domain member on a plain variable in an application or adapter file."""
    for path, text, module in _python_files(tree):
        layer = _layer(path)
        if layer not in ("application", "adapters"):
            continue
        parents = {c: p for p in ast.walk(module) for c in ast.iter_child_nodes(p)}
        found = []
        for node in ast.walk(module):
            call = isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            access = node.func if call else node
            if not (
                isinstance(access, ast.Attribute)
                and isinstance(access.value, ast.Name)
                and access.value.id != "self"
                and access.attr in members
                and node.lineno == node.end_lineno
            ):
                continue
            member = members[access.attr]
            is_method_call = call and not (node.args or node.keywords)
            is_property_read = not call and isinstance(access.ctx, ast.Load)
            if member.is_property == is_property_read and (
                is_property_read or is_method_call
            ):
                found.append(node)
        for node in sorted(found, key=lambda n: (n.lineno, n.col_offset)):
            yield path, text, module, layer, parents, node


def _receiver(node: ast.AST) -> tuple[str, str]:
    access = node.func if isinstance(node, ast.Call) else node
    return access.value.id, access.attr


def _plain(parent: ast.AST | None, node: ast.AST) -> bool:
    if isinstance(parent, ast.If | ast.While | ast.Assert):
        return parent.test is node
    return isinstance(parent, _PLAIN_PARENTS)


def _find_inlined_rules(stem: str, tree: dict[str, str]) -> list[_DesignSite]:
    members = {n: m for n, m in _members(tree).items() if m.expression}
    sites = []
    for path, text, module, layer, parents, node in _callers(tree, members):
        variable, name = _receiver(node)
        member = members[name]
        expression = re.sub(r"\bself\b", variable, member.expression)
        if member.wrap and not _plain(parents.get(node), node):
            expression = f"({expression})"
        site = _span_site(
            path,
            text,
            [(*SourceIndex(text).span(node), expression)],
            f"`{variable}.{name}` in the {layer} layer of {path} becomes `{expression}`",
            (name,),
        )
        missing = member.needs - _bound_names(module)
        if missing:
            site = _blocked(
                site, f"{path} does not import {sorted(missing)}, which the rule uses"
            )
        sites.append(site)
    return sites


def _find_direct_state_sets(stem: str, tree: dict[str, str]) -> list[_DesignSite]:
    members = {n: m for n, m in _members(tree).items() if m.setter}
    sites = []
    for path, text, module, _layer_name, parents, node in _callers(tree, members):
        variable, name = _receiver(node)
        attribute, value = members[name].setter
        value = re.sub(r"\bself\b", variable, value)
        if not isinstance(parents.get(node), ast.Expr):
            continue
        site = _span_site(
            path,
            text,
            [(*SourceIndex(text).span(node), f"{variable}.{attribute} = {value}")],
            f"`{variable}.{name}()` in {path} becomes `{variable}.{attribute} = {value}`",
            (name, attribute),
        )
        missing = members[name].needs - _bound_names(module)
        if missing:
            site = _blocked(
                site,
                f"{path} does not import {sorted(missing)}, which the new value uses",
            )
        sites.append(site)
    return sites


def _find_returned_entities(stem: str, tree: dict[str, str]) -> list[_DesignSite]:
    sites = []
    for path, text, module in _python_files(tree):
        if _layer(path) != "adapters":
            continue
        for node in sorted(ast.walk(module), key=lambda n: getattr(n, "lineno", 0)):
            call = node.value if isinstance(node, ast.Return) else None
            if not (
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Name)
                and call.func.id.startswith("to_")
                and len(call.args) == 1
                and not call.keywords
                and isinstance(call.args[0], ast.Name)
            ):
                continue
            variable = call.args[0].id
            sites.append(
                _span_site(
                    path,
                    text,
                    [(*SourceIndex(text).span(call), variable)],
                    f"`return {call.func.id}({variable})` in {path} returns `{variable}` itself",
                    (call.func.id, variable),
                )
            )
    return sites


_DOMAIN_SEVERITIES = ("error", "warning")
_kind(
    _Kind(
        "entity-returned-from-adapter",
        "adapter that returns a mapped entity",
        DOMAIN,
        _find_returned_entities,
        (
            "dto",
            "data transfer",
            "domain object",
            "domain entity",
            "returns the entity",
            "exposes the entity",
            "leaks the entity",
            "leaking the entity",
        ),
        _DOMAIN_SEVERITIES,
        "Detect (Entity/DTO confusion: domain objects used for data transfer)",
    )
)
_kind(
    _Kind(
        "rule-inlined-in-caller",
        "call of a domain rule from an application or adapter file",
        DOMAIN,
        _find_inlined_rules,
        (
            "business rule",
            "domain rule",
            "domain logic",
            "inlined",
            "belongs in the",
            "belongs on the",
            "belongs to the",
            "reimplement",
            "re-implement",
            "duplicates the rule",
        ),
        _DOMAIN_SEVERITIES,
        "Detect (Business logic placement)",
    )
)
_kind(
    _Kind(
        "state-set-directly",
        "call of a domain transition from an application or adapter file",
        DOMAIN,
        _find_direct_state_sets,
        (
            "bypass",
            "encapsulat",
            "invariant",
            "intention-revealing",
            "set directly",
            "sets the state directly",
            "directly assign",
            "anemic",
            "state transition",
        ),
        _DOMAIN_SEVERITIES,
        "Detect (Anemic domain model: external callers set internal state directly)",
    )
)


# --- arch-review ------------------------------------------------------------

# Modules every context may import; the architecture document names them.
SHARED_KERNEL = frozenset({"events", "shared", "kernel", "common"})
# Database, HTTP and messaging clients the domain layer must not import.
INFRASTRUCTURE_LIBRARIES = ("sqlite3", "urllib.request", "smtplib")


def _layer_modules(tree: dict[str, str]) -> dict[str, tuple[str, str, ast.Module]]:
    """Every module with a layer, by path: (layer, text, parse tree)."""
    return {
        path: (layer, text, module)
        for path, text, module in _python_files(tree)
        if (layer := _layer(path)) and not path.endswith("__init__.py")
    }


def _import_site(source: str, modules, statement: str, summary: str, keywords=()):
    _, text, module = modules[source]
    return _line_site_import(source, text, module, statement, summary, keywords)


def _from_import(target: str, modules) -> str | None:
    name = _first_public_name(modules[target][2])
    return f"from {_module_name(target)} import {name}" if name else None


def _layer_import_finder(source_layer: str, target_layer: str):
    """Sites that make a `source_layer` module import a `target_layer` module."""

    def find(stem: str, tree: dict[str, str]) -> list[_DesignSite]:
        modules = _layer_modules(tree)
        sites = []
        for source in sorted(modules):
            for target in sorted(modules):
                statement = _from_import(target, modules)
                if (
                    modules[source][0] != source_layer
                    or modules[target][0] != target_layer
                    or statement is None
                    or _module_name(target) in _imported_modules(modules[source][2])
                ):
                    continue
                first, second = _module_name(source), _module_name(target)
                site = _import_site(
                    source,
                    modules,
                    statement,
                    f"`{first}` ({source_layer}) now imports `{second}` ({target_layer})",
                    (first, second),
                )
                if site:
                    sites.append(site)
        return sites

    return find


def _find_infrastructure_imports(stem: str, tree: dict[str, str]) -> list[_DesignSite]:
    modules = _layer_modules(tree)
    sites = []
    for source in sorted(modules):
        if modules[source][0] != "domain":
            continue
        for library in INFRASTRUCTURE_LIBRARIES:
            if library in _imported_modules(modules[source][2]):
                continue
            name = _module_name(source)
            site = _import_site(
                source,
                modules,
                f"import {library}",
                f"the domain module `{name}` now imports `{library}`",
                (library, name),
            )
            if site:
                sites.append(site)
    return sites


def _contexts(modules) -> list[str]:
    return [
        path
        for path, (layer, _, _) in sorted(modules.items())
        if layer == "domain" and PurePosixPath(path).stem not in SHARED_KERNEL
    ]


def _find_cross_context_imports(stem: str, tree: dict[str, str]) -> list[_DesignSite]:
    modules = _layer_modules(tree)
    contexts = _contexts(modules)
    sites = []
    for source in contexts:
        for target in contexts:
            statement = _from_import(target, modules)
            if source == target or statement is None:
                continue
            first, second = _module_name(source), _module_name(target)
            site = _import_site(
                source,
                modules,
                statement,
                f"the context `{first}` now imports the context `{second}`",
                (first, second),
            )
            if site:
                sites.append(site)
    return sites


# The imports the architecture allows: inward, or from a context to the shared kernel.
_ALLOWED_PAIRS = (
    ("application", "domain"),
    ("adapters", "application"),
    ("adapters", "domain"),
)


def _find_allowed_imports(stem: str, tree: dict[str, str]) -> list[_DesignSite]:
    modules = _layer_modules(tree)
    sites = []
    for source in sorted(modules):
        for target in sorted(modules):
            source_layer, target_layer = modules[source][0], modules[target][0]
            statement = _from_import(target, modules)
            kernel = (
                source_layer == target_layer == "domain"
                and PurePosixPath(target).stem in SHARED_KERNEL
                and PurePosixPath(source).stem not in SHARED_KERNEL
            )
            if (
                statement is None
                or _module_name(target) in _imported_modules(modules[source][2])
                or not (kernel or (source_layer, target_layer) in _ALLOWED_PAIRS)
            ):
                continue
            site = _import_site(
                source,
                modules,
                statement,
                f"`{_module_name(source)}` now also imports `{_module_name(target)}`, "
                "a direction the architecture allows",
            )
            if site:
                sites.append(site)
    return sites


_LAYERING = (
    "dependency rule",
    "layer violation",
    "layering",
    "layer boundary",
    "boundary violation",
    "dependency direction",
    "inward",
    "hexagonal",
    "ports and adapters",
)
_LAYER_CONTRACT = "Detect (Layer boundary violations)"
_kind(
    _Kind(
        "domain-imports-adapter",
        "domain module and adapter module the domain does not import",
        ARCH,
        _layer_import_finder("domain", "adapters"),
        (*_LAYERING, "domain layer"),
        ("error",),
        _LAYER_CONTRACT,
    )
)
_kind(
    _Kind(
        "domain-imports-application",
        "domain module and application module the domain does not import",
        ARCH,
        _layer_import_finder("domain", "application"),
        (*_LAYERING, "application layer", "domain layer"),
        ("error",),
        _LAYER_CONTRACT,
    )
)
_kind(
    _Kind(
        "application-imports-adapter",
        "application module and adapter module the application does not import",
        ARCH,
        _layer_import_finder("application", "adapters"),
        (*_LAYERING, "concrete adapter", "bypass"),
        ("error", "warning"),
        "Detect (ADR compliance: hexagonal ports bypassed)",
    )
)
_kind(
    _Kind(
        "domain-imports-infrastructure",
        "infrastructure library a domain module does not import",
        ARCH,
        _find_infrastructure_imports,
        (
            *_LAYERING,
            "infrastructure library",
            "infrastructure dependency",
            "infrastructure code",
            "database",
            "http client",
            "framework-free",
        ),
        ("error",),
        "Detect (Layer boundary violations: infrastructure imported by the domain)",
    )
)
_kind(
    _Kind(
        "cross-context-import",
        "bounded context and the other context it does not import",
        ARCH,
        _find_cross_context_imports,
        (
            "bounded context",
            "cross-context",
            "cross context",
            "across contexts",
            "between contexts",
            "other context",
            "context boundary",
            "shared kernel",
        ),
        ("error",),
        "Detect (Layer boundary violations: cross-bounded-context direct imports)",
    )
)
_kind(
    _Kind(
        "design-allowed-import",
        "module and an allowed import it does not make",
        ARCH,
        _find_allowed_imports,
    )
)


# --- behavior-preserving derivatives -------------------------------------------

REWORDINGS = (
    ("Return ", "Report "),
    ("Compute ", "Work out "),
    ("Build ", "Assemble "),
    ("Check ", "Verify "),
    ("Apply ", "Use "),
    ("Create ", "Make "),
    ("Find ", "Look up "),
    ("Split ", "Divide "),
)
_COMMENT_LINE = re.compile(r'^(\s*(?:#\s*|"""))(\w+ )(.*)$', re.DOTALL)


def _find_rewordings(stem: str, tree: dict[str, str]) -> list[_DesignSite]:
    """A docstring or comment line whose first word has a synonym: reworded, the
    code is the same, so the case stays clean for every lens."""
    sites = []
    for path, text in sorted(tree.items()):
        if not path.endswith(".py"):
            continue
        for number, line in enumerate(text.splitlines(keepends=True), start=1):
            found = _COMMENT_LINE.match(line)
            replacement = dict(REWORDINGS).get(found.group(2)) if found else None
            if replacement:
                new = f"{found.group(1)}{replacement}{found.group(3)}"
                sites.append(
                    _DesignSite(
                        path,
                        number,
                        line,
                        new,
                        f"the wording of {path} line {number} changes, the code does not",
                        blocked=None
                        if text.count(line) == 1
                        else "the line occurs more than once, so the edit is not one site",
                    )
                )
    return sites


_kind(
    _Kind(
        "design-comment-reword",
        "docstring or comment line that opens with a reworded verb",
        "*",
        _find_rewordings,
    )
)


# --- registering the seeds -----------------------------------------------------


def _register_seeds() -> None:
    fixtures = require_fixtures_dir()
    for lens, stems in SEED_STEMS.items():
        for stem in stems:
            if not (fixtures / stem).is_dir():
                continue
            tree = load_tree(fixtures / stem)
            register_seed(
                SeedProfile(
                    stem=stem,
                    agent=lens,
                    verdicts=("pass", None),
                    targets={
                        kind.name: targets_for(kind.name, stem, tree)
                        for kind in KINDS.values()
                        if kind.lens in (lens, "*")
                    },
                )
            )


_register_seeds()
