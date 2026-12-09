"""Shared helpers for the tests/skills/ pytest port of tests/skills/*.bats
(issue #674, epic #668).

These are structural sensors over shipped SKILL.md prose — pure text greps,
no state-mutating git/filesystem operations — so most files here need
nothing beyond a path constant and the helpers below. Files that DO shell
out to a script use pytest's built-in `tmp_path` fixture for hermetic
tempdirs (replacing `mktemp -d` + `rm -rf`) instead of anything from
tests/lib/hermetic.bash.
"""

from __future__ import annotations

import functools
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import NamedTuple

REPO_ROOT = Path(__file__).resolve().parents[2]
PLUGIN_ROOT = REPO_ROOT / "plugins" / "dev-team"
#: The /code-review process doc.
PROCESS_DOC = PLUGIN_ROOT / "docs" / "code-review-process.md"
#: The shipped contract-testing scripts. A test puts this on `sys.path` before it
#: imports one of them by bare name.
CONTRACT_TESTING_SCRIPTS_DIR = PLUGIN_ROOT / "skills" / "contract-testing" / "scripts"
#: The line in the Microcks spike report that names the version it ran.
SPIKE_RUN_VERSION_PATTERN = re.compile(
    r"^Microcks version run: (\d+\.\d+\.\d+)$", re.MULTILINE
)

#: A shipped-script call in a skill: the script path under the plugin root,
#: then the rest of the line (subcommand and flags).
INVOCATION_RE = re.compile(r'python3 "\$\{CLAUDE_PLUGIN_ROOT\}/([^"]+)"(.*)$')
HELP_TIMEOUT_SECONDS = 60


class Fact(NamedTuple):
    """One content-guard assertion against a named section of a skill doc
    (issue #2099). Replaces the one-pytest-function-per-fact pattern that
    grew independently across tests/skills/ (test_fix_skill.py, ...): each fact keeps its own pass/fail
    granularity via the parametrize id, but the file is read once per test module
    (a cached fixture) instead of once per fact, and a wording change to
    N facts about the same section is N data-row edits, not N function
    bodies to hunt across.

    `required`/`forbidden`: tuples of `(regex_pattern, ignore_case)` checked
    with `grep()`. `literal_required`/`literal_forbidden`: exact substrings
    checked with plain `in`/`not in` (no regex escaping to get wrong).
    `collapse=True` (the default) runs every check in this fact against
    `collapsed(section_text)`, matching how most of the original tests
    normalized hard-wrapped markdown before asserting; set `False` only
    when the original test asserted against the raw section text (e.g. a
    check that would itself become vacuous or overly permissive once
    whitespace runs collapse).
    """

    id: str
    section: str
    required: tuple[tuple[str, bool], ...] = ()
    forbidden: tuple[tuple[str, bool], ...] = ()
    literal_required: tuple[str, ...] = ()
    literal_forbidden: tuple[str, ...] = ()
    collapse: bool = True
    #: Why this fact exists, when it isn't obvious from the id and pattern
    #: alone -- e.g. which review finding motivated it. Carries forward
    #: what used to be the fact's own docstring before consolidation;
    #: never checked at runtime.
    note: str = ""


def assert_fact(
    sections: dict[str, Callable[[str], str]], full_text: str, fact: Fact
) -> None:
    """Evaluate one `Fact` against `full_text` using `sections` to resolve
    `fact.section` to the section-of-interest. Raises via a plain `assert`
    (pytest rewrites it for a readable failure), naming the fact id, the
    section, and the specific pattern/literal that failed -- so a broken
    fact is exactly as identifiable in `-v` output as its own named test
    function used to be."""
    section_text = sections[fact.section](full_text)
    text = collapsed(section_text) if fact.collapse else section_text
    for pattern, ignore_case in fact.required:
        assert grep(pattern, text, ignore_case=ignore_case), (
            f"{fact.id}: expected pattern {pattern!r} in section {fact.section!r}"
        )
    for pattern, ignore_case in fact.forbidden:
        assert not grep(pattern, text, ignore_case=ignore_case), (
            f"{fact.id}: unexpectedly found forbidden pattern {pattern!r} "
            f"in section {fact.section!r}"
        )
    for literal in fact.literal_required:
        assert literal in text, (
            f"{fact.id}: expected literal {literal!r} in section {fact.section!r}"
        )
    for literal in fact.literal_forbidden:
        assert literal not in text, (
            f"{fact.id}: unexpectedly found literal {literal!r} in section {fact.section!r}"
        )


def _posix_classes(pattern: str) -> str:
    """POSIX bracket classes (`[[:space:]]`, ...) aren't valid inside
    Python's `re` — the bats originals use them freely (they run through
    GNU/BSD grep -E), so translate the handful that appear in this test
    tree to their `re` equivalents."""
    return pattern.replace("[[:space:]]", r"\s").replace("[[:alnum:]]", r"[A-Za-z0-9]")


def grep(pattern: str, text: str, ignore_case: bool = False) -> bool:
    """Mirror `grep -Eq[i] <pattern>` — extended-regex search, boolean.

    `grep` matches per-line, so `^`/`$` anchor to line boundaries even when
    `text` spans many lines (a multi-line string built by `section()` or
    read straight from a file) — hence re.MULTILINE, always on.
    """
    flags = re.MULTILINE | (re.IGNORECASE if ignore_case else 0)
    return re.search(_posix_classes(pattern), text, flags) is not None


def phase_8_section(text: str) -> str:
    """Extract /test-improve's Phase 8 section from `text` (the skill's full
    body). Promoted here (test-smell-review, issue #968) after the same
    one-line `section(text, r"^### Phase 8")` wrapper was duplicated
    verbatim across three tests/skills/test_improve_*.py files."""
    return section(text, r"^### Phase 8")


def parse_arguments_section(text: str) -> str:
    """Extract a skill's `## Parse Arguments` section from `text` (the
    skill's full body), excluding the heading line itself. Promoted here
    (test-smell-review) after an identical `_parse_arguments_section()` body
    was duplicated across four tests/skills/test_*.py files with an
    `include_start_line` drift — one file (test_ship_skill_doc.py) relied on
    the default (`True`, heading line included), the other three passed
    `include_start_line=False` explicitly. Reconciled to always exclude the
    heading line, matching the majority and matching every caller's actual
    usage — none of the four asserts on the heading text itself, only on
    content within the section."""
    return section(
        text, r"^## Parse Arguments", boundary_pattern=r"^## ", include_start_line=False
    )


def cd_test_architecture_output_section(text: str) -> str:
    """Extract cd-test-architecture/SKILL.md's `## Output` section from
    `text` (the skill's full body). Promoted here (refactor-opportunity-
    review, structure-review, domain-review, arch-review; issue #1434)
    after the same `_output_section()` body was duplicated verbatim across
    test_cd_test_architecture_step4b.py and
    test_cd_test_architecture_downstream_service.py — same precedent as
    `phase_8_section` above (issue #968).

    Fence-avoidance rationale: the `## Output` block contains a fenced
    markdown template whose interior has a `## CD Test Architecture —
    <app>` line, so the generic `^## ` boundary would match that embedded
    line and truncate the section early. `^## Integration` (the next real
    top-level heading) avoids that.
    """
    return section(text, r"^## Output", boundary_pattern=r"^## Integration")


def cd_test_architecture_fake_row_clause(text: str) -> str:
    """Extract cd-test-architecture/SKILL.md's `## Output` section's
    "row whose status is `Build (Fake)`" caveat-cross-reference sentence
    from `text` (the skill's full body). Promoted here (structure-review;
    issue #1434) after the identical extraction (a `section()` call nested
    inside a locally-defined `_output_section()` wrapper) was duplicated
    verbatim across test_cd_test_architecture_step4b.py and
    test_cd_test_architecture_downstream_service.py — same precedent as
    `cd_test_architecture_output_section` above (issue #968)."""
    return collapsed(
        section(
            cd_test_architecture_output_section(text),
            r"row whose status is `Build \(Fake\)`",
            boundary_pattern=r"^### ",
        )
    )


def cd_test_architecture_downstream_service_branch_section(text: str) -> str:
    """Extract cd-test-architecture/SKILL.md's `#### Downstream-service
    branch` subsection from `text` (the skill's full body). Promoted here
    (issue #1435, Step 1.3) after the identical extraction was needed a
    second time — in `test_cd_test_architecture_virtual_service_libraries.py`,
    alongside its original, file-local definition in
    `test_cd_test_architecture_downstream_service.py` — same precedent as
    `cd_test_architecture_output_section` above (issue #968 / #1434).

    Boundary `^(#### |### 5\\.)` matches whichever comes first: today this
    subsection is the last `####` sub-heading under Step 4b, so the
    alternation falls through to `^### 5\\.`; if a future slice adds its own
    sibling `#### ` subsection after this one, the alternation's first
    branch takes over without another edit — avoiding a repeat of the
    unreachable-boundary bug (#1433 round 4) in the other direction.
    """
    return section(
        text,
        r"^#### Downstream-service branch",
        boundary_pattern=r"^(#### |### 5\.)",
    )


def cd_test_architecture_build_testcontainers_bullet(text: str) -> str:
    """Extract the `**Build (testcontainers)**` bullet from cd-test-architecture/
    SKILL.md's `#### Downstream-service branch` subsection (`text` is the
    skill's full body), collapsed to a single line. Promoted here
    (structure-review, refactor-opportunity-review, test-smell-review;
    issue #1435 code-review pass) after the identical extraction was
    duplicated across test_cd_test_architecture_virtual_service_libraries.py's
    `_build_testcontainers_bullet()` and
    test_cd_test_architecture_downstream_service.py's
    `_downstream_testcontainers_bullet()` — same precedent as
    `cd_test_architecture_downstream_service_branch_section` above. Always
    collapsed — the downstream-service test's non-collapsed Fake-bullet
    variant was the inconsistency the review flagged; no caller needs the
    line-wrapped form."""
    return collapsed(
        section(
            cd_test_architecture_downstream_service_branch_section(text),
            r"\*\*Build \(testcontainers\)\*\*",
            boundary_pattern=r"^- \*\*Build \(Fake\)\*\*",
        )
    )


def cd_test_architecture_build_fake_bullet(text: str) -> str:
    """Extract the `**Build (Fake)**` bullet — sibling of
    `cd_test_architecture_build_testcontainers_bullet` above; same
    promotion rationale."""
    return collapsed(
        section(
            cd_test_architecture_downstream_service_branch_section(text),
            r"\*\*Build \(Fake\)\*\*",
            boundary_pattern=r"^- \*\*Document-only\*\*",
        )
    )


def cd_test_architecture_document_only_bullet(text: str) -> str:
    """Extract the `**Document-only**` bullet — sibling of
    `cd_test_architecture_build_testcontainers_bullet` above; same
    promotion rationale. No `boundary_pattern` is passed deliberately:
    `Document-only` is the last bullet in the Downstream-service branch
    section, so any boundary here would be structurally unreachable (the
    already-truncated outer section has no further line for it to match) —
    the same unreachable-boundary trap #1433 round 4 warned against, just
    harmless here since there's nothing past this bullet to over-capture."""
    return collapsed(
        section(
            cd_test_architecture_downstream_service_branch_section(text),
            r"\*\*Document-only\*\*",
        )
    )


def cd_test_architecture_setup_guide_section(text: str) -> str:
    """Extract cd-test-architecture/SKILL.md's `### Companion: test-double
    setup guide` subsection under `## Output` from `text` (the skill's full
    body). Promoted here (issue #1436, Step 1.1) alongside the other
    `cd_test_architecture_*` helpers above.

    No `boundary_pattern` is needed: this subsection is the last element in
    `## Output` — placed after the closing fenced report template, right
    before `## Integration`, which is itself already excluded by
    `cd_test_architecture_output_section`'s own boundary — mirroring
    `cd_test_architecture_document_only_bullet`'s "last bullet, no boundary
    needed" precedent above.
    """
    return section(
        cd_test_architecture_output_section(text),
        r"^### Companion: test-double setup guide",
    )


CD_TEST_ARCHITECTURE_DIR = PLUGIN_ROOT / "skills" / "cd-test-architecture"


def cd_test_architecture_full_text() -> str:
    """`cd-test-architecture/SKILL.md` with the two sections it moved into
    `references/build-vs-document.md` (Step 4b and the setup-guide
    Companion) spliced back at their original positions, so content guards
    keep asserting on the whole procedure regardless of which file holds a
    given sentence. Each splice replaces the pointer block under the same
    heading in SKILL.md."""
    skill = (CD_TEST_ARCHITECTURE_DIR / "SKILL.md").read_text(encoding="utf-8")
    ref = (CD_TEST_ARCHITECTURE_DIR / "references" / "build-vs-document.md").read_text(
        encoding="utf-8"
    )
    step_4b_start = ref.index("### 4b.")
    companion_start = ref.index("### Companion: test-double setup guide")
    step_4b = ref[step_4b_start:companion_start].rstrip("\n") + "\n\n"
    companion = ref[companion_start:].rstrip("\n") + "\n\n"
    skill = re.sub(r"(?ms)^### 4b\..*?(?=^### 5\.)", lambda _m: step_4b, skill, count=1)
    skill = re.sub(
        r"(?ms)^### Companion: test-double setup guide.*?(?=^## Integration)",
        lambda _m: companion,
        skill,
        count=1,
    )
    return skill


def collapsed(text: str) -> str:
    """Collapse all whitespace runs (including newlines) to single spaces so
    a phrase hard-wrapped across markdown lines — even mid-word — still
    matches a literal substring/grep check that assumes single-line prose.
    Structure-review (issue #968) found this reimplemented inline in
    multiple test files; this is the one shared implementation."""
    return " ".join(text.split())


def grep_multiline(pattern: str, text: str, ignore_case: bool = False) -> bool:
    """Mirror `grep -Eqz[i]` — null-record mode lets the pattern span
    newlines within the haystack (grep -z joins the whole input into one
    NUL-terminated record before applying the regex)."""
    flags = re.IGNORECASE | re.DOTALL if ignore_case else re.DOTALL
    return re.search(_posix_classes(pattern), text, flags) is not None


def _lines_outside_code(text: str) -> Iterator[tuple[int, str]]:
    """Yield `(1-based line number, line)` for every line outside a fenced
    code block; the fence lines themselves are skipped."""
    code = False
    for lineno, line in enumerate(text.splitlines(), start=1):
        if line.startswith("```"):
            code = not code
        elif not code:
            yield lineno, line


def first_line_outside_code(text: str, pattern: str) -> int | None:
    """Mirror the repeated awk idiom:

        /^```/ { code = !code; next }
        !code && /<pattern>/ { print NR; exit }

    Returns the 1-based line number of the first match found outside a
    fenced code block, or None if no such line exists.
    """
    pattern_re = re.compile(_posix_classes(pattern))
    for lineno, line in _lines_outside_code(text):
        if pattern_re.search(line):
            return lineno
    return None


#: A cell boundary is a pipe that is not escaped.
_CELL_SPLIT = re.compile(r"(?<!\\)\|")


#: A separator cell is dashes with optional alignment colons.
_SEPARATOR_CELL = re.compile(r":?-+:?")


def split_table_cells(line: str) -> list[str]:
    """The stripped cells of one markdown table row. An escaped pipe (`\\|`)
    stays inside its cell and is returned as a plain `|`."""
    inner = line.strip().removeprefix("|").removesuffix("|")
    return [cell.strip().replace("\\|", "|") for cell in _CELL_SPLIT.split(inner)]


def table_rows(section_text: str) -> list[dict[str, str]]:
    """Rows of the first markdown table in `section_text`, as dicts keyed by
    the header cells. Returns `[]` when the text holds no table or a header
    only. Raises `ValueError("no separator row")` when the line under the
    header is not a `| --- |` separator, and
    `ValueError("row N: expected X cells, got Y")` for the first data row (N
    counts from 1) whose cell count differs from the header's."""
    block: list[str] = []
    for raw in section_text.splitlines():
        line = raw.strip()
        if line.startswith("|"):
            block.append(line)
        elif block:
            break
    if len(block) < 2:
        return []
    header = split_table_cells(block[0])
    if not all(_SEPARATOR_CELL.fullmatch(cell) for cell in split_table_cells(block[1])):
        raise ValueError("no separator row under the header")
    rows = []
    for number, line in enumerate(block[2:], start=1):
        cells = split_table_cells(line)
        if len(cells) != len(header):
            raise ValueError(
                f"row {number}: expected {len(header)} cells, got {len(cells)}"
            )
        rows.append(dict(zip(header, cells, strict=True)))
    return rows


def headings_outside_code(text: str, level: int) -> list[str]:
    """Titles of the `level`-deep markdown headings (`## ` for level 2) found
    outside fenced code blocks, in file order."""
    prefix = "#" * level + " "
    return [
        line[len(prefix) :].strip()
        for _, line in _lines_outside_code(text)
        if line.startswith(prefix)
    ]


def section_outside_code(
    text: str,
    start_pattern: str,
    boundary_pattern: str = r"^## ",
    include_start_line: bool = False,
) -> str:
    """Mirror the repeated awk idiom:

        /^```/                 { code = !code; next }
        !code && /<start>/     { f=1; next }
        !code && /<boundary>/  { f=0 }
        f { print }

    Section extraction that ignores fenced-code-block content when
    matching header boundaries (used by the mutation-testing SKILL.md
    contracts, whose sections contain embedded ``` examples that must not
    be mistaken for a `## `-prefixed header)."""
    lines = text.splitlines()
    start_re = re.compile(_posix_classes(start_pattern))
    boundary_re = re.compile(_posix_classes(boundary_pattern))
    out: list[str] = []
    inphase = False
    code = False
    for line in lines:
        if line.startswith("```"):
            code = not code
            continue
        if code:
            if inphase:
                out.append(line)
            continue
        if not inphase and start_re.search(line):
            inphase = True
            if include_start_line:
                out.append(line)
            continue
        if inphase and boundary_re.match(line):
            inphase = False
            continue
        if inphase:
            out.append(line)
    return "\n".join(out)


def frontmatter(text: str) -> str:
    """Mirror `awk 'NR>1 && /^---/{exit} {print}'` — the YAML frontmatter
    block between the opening `---` (line 1, always skipped by NR>1) and
    the closing `---`."""
    lines = text.splitlines()
    out: list[str] = []
    for i, line in enumerate(lines):
        if i > 0 and line.startswith("---"):
            break
        out.append(line)
    return "\n".join(out)


_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def _fenced_blocks_with_info(text: str) -> list[tuple[str, str]]:
    """Every fenced code block as `(info string, body)`, in document order.

    A fence is three or more backticks or tildes, indented at most three
    spaces. It closes only on a fence of the same character that is at least
    as long as the opener, so a four-backtick block can wrap a three-backtick
    example. An unclosed block yields nothing.
    """
    blocks: list[tuple[str, str]] = []
    opener: tuple[str, int] | None = None
    info = ""
    block_lines: list[str] = []
    for line in text.splitlines():
        fence = _FENCE.match(line)
        if opener is None:
            if fence:
                marks, info = fence.groups()
                opener = (marks[0], len(marks))
                block_lines = []
            continue
        if (
            fence
            and fence.group(1)[0] == opener[0]
            and len(fence.group(1)) >= opener[1]
            and not fence.group(2).strip()
        ):
            blocks.append((info, "\n".join(block_lines)))
            opener = None
            continue
        block_lines.append(line)
    return blocks


def fenced_blocks(text: str, tag: str) -> list[str]:
    """Return the body of every fenced code block whose info string starts
    with `tag`, in document order (added for test_doctor_skill, #2272).

    The first word of the info string is compared to `tag` (`bash title=x`
    matches `bash`); untagged blocks never match. Fence rules are those of
    `_fenced_blocks_with_info`.
    """
    return [
        body
        for info, body in _fenced_blocks_with_info(text)
        if info.split()[:1] == [tag]
    ]


def all_fenced_blocks(text: str) -> list[str]:
    """The body of every fenced code block, whatever its info string (or
    none), in document order. Fence rules are those of `fenced_blocks`."""
    return [body for _, body in _fenced_blocks_with_info(text)]


def frontmatter_fields(text: str) -> dict[str, str]:
    """Top-level `key: value` pairs of the YAML frontmatter, as strings.

    A small subset parser (added for test_doctor_skill, #2272): plain and
    quoted scalars, and a folded `>-` value whose indented continuation lines
    are joined with single spaces. No nesting, lists or other block styles.
    Text that does not open with a `---` line has no frontmatter: ``{}``.
    """
    fields: dict[str, str] = {}
    key: str | None = None
    if not text.startswith("---"):
        return fields
    for line in frontmatter(text).splitlines()[1:]:
        if line[:1] in (" ", "\t") and key is not None:
            fields[key] = f"{fields[key]} {line.strip()}".strip()
        elif ":" in line:
            key, _, value = line.partition(":")
            value = value.strip()
            if value == ">-":
                value = ""
            elif len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            fields[key] = value
    return fields


def section(
    text: str,
    start_pattern: str,
    exclude_pattern: str | None = None,
    boundary_pattern: str = r"^### ",
    include_start_line: bool = True,
) -> str:
    """Mirror the repeated awk idiom:

        /<start_pattern>/ {inphase=1; print; next}
        inphase && /<boundary_pattern>/ {exit}
        inphase {print}

    Extracts from the first line matching `start_pattern` up to (but not
    including) the next line matching `boundary_pattern` (defaults to the
    `### `-prefixed header level used by the /test-improve phase files;
    pass `r"^## "` for the `## `-level sections used elsewhere, e.g.
    `## Constraints`). `exclude_pattern`, when given, mirrors
    `&& !/<exclude_pattern>/` guarding the start match (used by the
    Phase 2 vs Phase 3 disambiguation). `include_start_line=False`
    mirrors the `{f=1; next}` idiom (start header consumed, not printed).
    """
    lines = text.splitlines()
    start_re = re.compile(start_pattern)
    exclude_re = re.compile(exclude_pattern) if exclude_pattern else None
    boundary_re = re.compile(boundary_pattern)
    out: list[str] = []
    inphase = False
    for line in lines:
        if not inphase and start_re.search(line):
            if exclude_re is not None and exclude_re.search(line):
                continue
            inphase = True
            if include_start_line:
                out.append(line)
            continue
        if inphase and boundary_re.match(line):
            break
        if inphase:
            out.append(line)
    return "\n".join(out)


def h2_section(text: str, name: str) -> str:
    """The `## <name>` section of `text`, up to the next `## ` outside a
    fenced block. `name` is a regex matched against the whole heading text."""
    return section_outside_code(text, rf"^## {name}$", boundary_pattern=r"^## ")


def process_doc_options_section() -> str:
    """The `## Options` section of the /code-review process doc."""
    return h2_section(PROCESS_DOC.read_text(encoding="utf-8"), "Options")


@functools.cache
def help_text(script: str, subcommand: str = "") -> str:
    """The `--help` output of `script` (a path under the plugin root), after
    `subcommand` when given. Colour is switched off: Python 3.14 argparse
    colours its help, and plain text is what the checks match."""
    env = {k: v for k, v in os.environ.items() if k != "FORCE_COLOR"}
    env["NO_COLOR"] = "1"
    command = [sys.executable, str(PLUGIN_ROOT / script)]
    command += [subcommand] if subcommand else []
    result = subprocess.run(
        [*command, "--help"],
        capture_output=True,
        text=True,
        timeout=HELP_TIMEOUT_SECONDS,
        check=False,
        env=env,
    )
    assert result.returncode == 0, f"{script} {subcommand} --help: {result.stderr}"
    return result.stdout


def flag_listed_in_help(flag: str, help_output: str) -> bool:
    """True when `flag` appears in `help_output` as a whole option name, not as
    a prefix or suffix of a longer one (`--cost` is not listed by `--cost-usd`)."""
    return re.search(rf"(?<![\w-]){re.escape(flag)}(?![\w-])", help_output) is not None


def option_flags(text: str) -> set[str]:
    """The `--long-option` names that appear in `text`."""
    return set(re.findall(r"(?<![\w-])--[a-z][a-z-]*", text))


class Invocation(NamedTuple):
    """One documented shipped-script call: the script path under the plugin
    root, its subcommand (`""` when none), and the long flags it passes."""

    script: str
    subcommand: str
    flags: tuple[str, ...]


def documented_invocations(lines: Iterable[str]) -> list[Invocation]:
    """The `INVOCATION_RE` call on each of `lines`. The subcommand is the first
    word after the script, unless that word is a flag, a `<placeholder>`, or
    starts a code span or quoted value; trailing backticks, `.` and `,` are
    stripped."""
    found = []
    for line in lines:
        match = INVOCATION_RE.search(line.strip())
        if not match:
            continue
        script, rest = match.groups()
        words = rest.split()
        first = words[0] if words else ""
        subcommand = (
            "" if first.startswith(("-", "<", "`", "'", '"', "\\", "$")) else first
        )
        found.append(
            Invocation(
                script,
                subcommand.strip("`.,"),
                tuple(sorted(option_flags(rest))),
            )
        )
    return found


def assert_flags_listed(script: str, subcommand: str, flags: Iterable[str]) -> None:
    """Fail unless `script subcommand --help` runs and lists every one of
    `flags` as a whole option name. A caller that needs at least one flag
    asserts that itself."""
    listed = help_text(script, subcommand)
    missing = [flag for flag in flags if not flag_listed_in_help(flag, listed)]
    assert not missing, f"{script} {subcommand} --help does not list {missing}"


#: A `metrics/` or `memory/` artifact path in a skill, with or without its
#: `.claude/` prefix.
ARTIFACT_REF_RE = re.compile(
    r"(?<![\w/.-])((?:\.claude/)?(?:metrics|memory)/[\w.<>*-]*)"
)


@functools.cache
def canonical_artifact_prefixes() -> tuple[str, ...]:
    """The `metrics/` and `memory/` directories `hooks/lib/artifact_paths.py`
    resolves, relative to the project root (`.claude/metrics/`, ...)."""
    sys.path.insert(0, str(PLUGIN_ROOT / "hooks" / "lib"))
    import artifact_paths

    return tuple(
        f"{artifact_paths.category_dir(category, root='/p').relative_to('/p').as_posix()}/"
        for category in ("metrics", "memory")
    )


def artifact_refs(text: str) -> list[str]:
    return ARTIFACT_REF_RE.findall(text)


def bare_artifact_refs(
    refs: list[str], allowed: frozenset[str] | set[str] = frozenset()
) -> list[str]:
    """The `refs` not under a canonical artifact directory and not in `allowed`."""
    prefixes = canonical_artifact_prefixes()
    return [r for r in refs if not r.startswith(prefixes) and r not in allowed]
