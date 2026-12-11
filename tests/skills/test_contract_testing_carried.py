"""The criteria carried from the Microcks contract-testing skill hold for each
REST test type.

The six test types of the REST profile (spec lint, breaking-change diff, provider
conformance, provider fuzzing, consumer request validation, consumer tolerance)
each meet these criteria, and each criterion is a function that returns the
problems it finds, so a test can hand it a seeded-bad input and see it fail:

- pinned: every tool of the type has a pin, in `tool-stacks.md` only, and no
  command that the docs or the printed section hold uses a `latest` tag or an
  image with no tag;
- rerun: a rerun replaces an unedited generated file, leaves an edited one, and
  prints the same command;
- other tool: a project that holds a Pact dependency or Pact file is asked about it
  before any test type is written;
- non-production: the live check takes its endpoint from the environment, stops
  before it contacts a host when none is set, and is not a command of the type;
- writes: the run changes no file but the generated ones, as the tree record and
  verify judge;
- no AI Copilot: no doc, generated file, or printed command of the type sets it;
- verified: each tool is marked `verified` with a planted-defect run, and each
  mutation names the check that must fail.

A type that generates no file, such as conformance, has nothing to replace on a
rerun. A generated consumer test has no byte-stable body, so a stand-in body
carries the header. No test starts a tool or a container, or contacts a host.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
from skill_doc_helpers import (
    CONTRACT_TESTING_SCRIPTS_DIR,
    PLUGIN_ROOT,
    h2_section,
    headings_outside_code,
    table_rows,
)

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

from contract_report import rollup, stamp, state

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
REFS = SKILL_DIR / "references"
REST_DIR = REFS / "rest"
PACT_FIXTURE = Path(__file__).parent / "fixtures" / "contract_testing" / "pact-project"
AUDIT_LOG = ".claude/metrics/config-changelog.jsonl"
PRODUCTION_FILE = "src/main/Orders.java"
PIPELINE_FILE = ".github/workflows/ci.yml"
SPEC_FILE = "specs/orders.yaml"
STAND_IN_BODY = "operation: POST /orders\n"
# A block of a REST reference that the run reads or builds and does not write.
INPUT_BLOCKS = frozenset({"call-list.json"})
# The comment syntax of the generated files that can hold a header.
COMMENT = {".yaml": "# {}", ".js": "// {}"}
SEMVER = re.compile(r"\d+\.\d+\.\d+")
FLOATING_TAG = re.compile(r"[:@=]latest\b|--version[ =]latest")
DOCKER_COMMAND = re.compile(r"docker (?:run|pull)[^`\n]*")
DOCKER_VALUE_FLAGS = frozenset({"-v", "-w", "-e", "-p", "--name", "--network", "-u"})
URL = re.compile(r"https?://")
COPILOT = re.compile(r"ai[-_]copilot", re.IGNORECASE)
DEFECT_QUOTE = re.compile(r"\b(?:Defect|Strict (?:client|reader)): `[^`]+`")
TITLED_BLOCK = re.compile(
    r'^```[\w-]*\s+title="([^"]+)"\n(.*?)^```$', re.MULTILINE | re.DOTALL
)
CODE_SPAN = re.compile(r"`([^`]+)`")
MANIFESTS = frozenset(
    {
        "pom.xml",
        "build.gradle",
        "build.gradle.kts",
        "package.json",
        "requirements.txt",
        "pyproject.toml",
        "go.mod",
        "packages.config",
    }
)


@dataclass(frozen=True)
class RestType:
    """One test type of the REST profile, and where its rules live."""

    name: str
    doc: str
    # Generated test files with no block in the reference: the path of each.
    stand_ins: tuple[str, ...] = ()
    # The rows of the Mutations table of `doc` that this type owns, by name.
    # Empty when the type has no mutation row.
    mutations: tuple[str, ...] = ()


TYPES = (
    RestType("Spec lint", "lint-rules.md"),
    RestType("Breaking-change diff", "diff-tests.md"),
    RestType(
        "Provider conformance",
        "provider-tests.md",
        mutations=(
            "undocumented-field",
            "wrong-status",
            "wrong-error-shape",
            "rejects-extra-field",
        ),
    ),
    RestType("Provider fuzzing", "fuzz-tests.md"),
    RestType(
        "Consumer request validation",
        "consumer-tests.md",
        stand_ins=("tests/orders_request.test.js",),
        mutations=(
            "omits-required-field",
            "sends-wrong-type",
            "calls-undefined-operation",
        ),
    ),
    RestType(
        "Consumer tolerance",
        "consumer-tests.md",
        stand_ins=("tests/orders_tolerance.test.js",),
        mutations=(
            "rejects-extra-response-field",
            "rejects-unknown-enum-value",
            "requires-optional-field",
            "rejects-null",
            "rejects-error-response",
        ),
    ),
)
IDS = [t.name for t in TYPES]
#: The types that generate no file, so a rerun has nothing to replace.
NO_FILE_TYPES = {"Provider conformance", "Provider fuzzing"}
by_type = pytest.mark.parametrize("ttype", TYPES, ids=IDS)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def rest_texts() -> dict[str, str]:
    """Every REST doc, by its path under `references`."""
    paths = [*sorted(REST_DIR.glob("*.md")), REFS / "profiles" / "rest.md"]
    paths.append(REFS / "tool-stacks.md")
    return {path.relative_to(REFS).as_posix(): read(path) for path in paths}


def test_the_types_are_the_gating_rows_of_the_rest_profile(rest_texts):
    rows = table_rows(h2_section(rest_texts["profiles/rest.md"], "Test types"))
    gating = {r["Test type"] for r in rows if r["Gating"] == "pre-merge"}
    assert gating == set(IDS)


# --- tool stacks ------------------------------------------------------------


def tool_rows(stacks_text: str, test_type: str) -> list[tuple[str, dict[str, str]]]:
    """`(stack, row)` for each row of `test_type`, in every stack section."""
    return [
        (stack, row)
        for stack in headings_outside_code(stacks_text, 2)
        for row in table_rows(h2_section(stacks_text, stack))
        if row["Test type"] == test_type
    ]


# --- pinned -----------------------------------------------------------------


def docker_images(text: str) -> tuple[list[str], list[str]]:
    """The image of each `docker run` or `docker pull` command in `text`, and
    each such command that `shlex` cannot split."""
    images, unparseable = [], []
    for command in DOCKER_COMMAND.findall(text):
        try:
            words = shlex.split(command)[2:]
        except ValueError:
            unparseable.append(command)
            continue
        words_left = iter(words)
        for word in words_left:
            if word in DOCKER_VALUE_FLAGS:
                next(words_left, None)
            elif not word.startswith("-"):
                images.append(word)
                break
    return images, unparseable


def floating_problems(name: str, text: str) -> list[str]:
    """Each image with no pinned tag, each `latest` tag, and each docker command
    that cannot be parsed, in `text`."""
    problems = []
    images, unparseable = docker_images(text)
    problems += [f"{name}: unparseable docker command: {c!r}" for c in unparseable]
    for image in images:
        tag = image.partition(":")[2].removeprefix("v")
        if not tag:
            problems.append(f"{name}: {image} has no tag")
        elif tag != "<pin>" and not SEMVER.fullmatch(tag):
            problems.append(f"{name}: {image} is not tagged with a pin")
    if FLOATING_TAG.search(text):
        problems.append(f"{name}: names a latest tag")
    return problems


def test_a_docker_command_that_cannot_be_parsed_fails_the_pin_check():
    problems = floating_problems(
        "doc", "run `docker run --rm 'stoplight/spectral:6.17.1`"
    )
    assert problems == [
        'doc: unparseable docker command: "docker run --rm \'stoplight/spectral:6.17.1"'
    ]


# --- rerun ------------------------------------------------------------------


def titled_blocks(text: str) -> dict[str, str]:
    return {title: body + "\n" for title, body in TITLED_BLOCK.findall(text)}


def written_files(ttype: RestType, texts: dict[str, str]) -> dict[str, str]:
    """Path -> body of each file that the run writes for the type."""
    blocks = titled_blocks(texts[f"rest/{ttype.doc}"])
    files = {p: b for p, b in blocks.items() if p not in INPUT_BLOCKS}
    return {**files, **dict.fromkeys(ttype.stand_ins, STAND_IN_BODY)}


def headerable(path: str) -> bool:
    return Path(path).suffix in COMMENT


def render(path: str, body: str) -> str:
    return stamp(body, COMMENT[Path(path).suffix]) if headerable(path) else body


def follow_rerun_rules(path: Path, new_body: str) -> None:
    """The rerun rules for one file: update an own file when its body differs,
    leave an edited or a foreign one."""
    text = read(path)
    if state(text) == "own":
        new = stamp(new_body, COMMENT[path.suffix])
        if new != text:
            path.write_text(new, encoding="utf-8")


def overwrite_every_file(path: Path, new_body: str) -> None:
    comment = COMMENT.get(path.suffix, "{}")
    path.write_text(stamp(new_body, comment), encoding="utf-8")


def replace_no_file(path: Path, new_body: str) -> None:
    return None


def rewrite_an_unchanged_file(path: Path, new_body: str) -> None:
    if state(read(path)) == "own":
        path.write_text(stamp(new_body, COMMENT[path.suffix]) + "\n", encoding="utf-8")


def rerun_problems(
    rerun: Callable[[Path, str], None], files: dict[str, str], root: Path
) -> list[str]:
    problems = []
    for rel, body in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        first = render(rel, body)
        path.write_text(first, encoding="utf-8")
        if not headerable(rel):
            rerun(path, body + "changed\n")
            if read(path) != first:
                problems.append(f"{rel}: a rerun changed a file with no header")
            continue
        comment = COMMENT[Path(rel).suffix]
        rerun(path, body)
        if read(path) != first:
            problems.append(f"{rel}: a rerun with the same body changed the file")
        newer = body + comment.format("new rule") + "\n"
        rerun(path, newer)
        if read(path) != stamp(newer, comment):
            problems.append(f"{rel}: a rerun did not replace the unedited file")
        edited = read(path) + comment.format("hand edit") + "\n"
        path.write_text(edited, encoding="utf-8")
        rerun(path, body)
        if read(path) != edited:
            problems.append(f"{rel}: a rerun replaced the edited file")
    return problems


def printed_twice_problems(print_section: Callable[[], str]) -> list[str]:
    return [] if print_section() == print_section() else ["the printed text differs"]


@pytest.mark.parametrize(
    "ttype", [t for t in TYPES if t.name not in NO_FILE_TYPES], ids=lambda t: t.name
)
def test_a_rerun_replaces_an_unedited_generated_file_and_leaves_an_edited_one(
    ttype, rest_texts, tmp_path
):
    files = written_files(ttype, rest_texts)
    assert rerun_problems(follow_rerun_rules, files, tmp_path) == []


@pytest.mark.parametrize(
    ("rerun", "expected"),
    [
        (overwrite_every_file, "a rerun replaced the edited file"),
        (replace_no_file, "a rerun did not replace the unedited file"),
        (rewrite_an_unchanged_file, "a rerun with the same body changed the file"),
    ],
    ids=["overwrites-an-edited-file", "replaces-nothing", "rewrites-an-unchanged-file"],
)
@pytest.mark.parametrize(
    "ttype",
    [t for t in TYPES if t.stand_ins or t.name == "Spec lint"],
    ids=lambda t: t.name,
)
def test_a_seeded_bad_rerun_fails_the_rerun_check(
    ttype, rerun, expected, rest_texts, tmp_path
):
    files = written_files(ttype, rest_texts)
    assert any(expected in p for p in rerun_problems(rerun, files, tmp_path))


def test_a_seeded_bad_rerun_overwrites_a_file_that_has_no_header(rest_texts, tmp_path):
    files = written_files(TYPES[1], rest_texts)
    assert list(files) == ["oasdiff-severity-levels.txt"]
    problems = rerun_problems(overwrite_every_file, files, tmp_path)
    assert problems == [
        "oasdiff-severity-levels.txt: a rerun changed a file with no header"
    ]


def test_a_printer_that_adds_a_run_id_fails_the_same_command_check():
    counter = iter(range(10))
    assert printed_twice_problems(lambda: f"run {next(counter)}") == [
        "the printed text differs"
    ]


def test_the_types_that_write_no_file_hold_no_titled_block(rest_texts):
    no_file = {t.name for t in TYPES if not written_files(t, rest_texts)}
    assert no_file == NO_FILE_TYPES


# --- other contract tool ----------------------------------------------------


def step_numbers(skill_text: str) -> dict[str, int]:
    """The step that each gate belongs to, by the text that marks the gate."""
    parts = re.split(
        r"^### (\d+)\. ", h2_section(skill_text, "Steps"), flags=re.MULTILINE
    )
    markers = {
        "other-tool": "other-tool check",
        "write": "Write each test type the selected profile lists",
    }
    return {
        gate: int(number)
        for number, body in zip(parts[1::2], parts[2::2], strict=True)
        for gate, marker in markers.items()
        if marker in body
    }


def skill_with(old: str, new: str) -> str:
    text = read(SKILL_DIR / "SKILL.md")
    assert old in text
    return text.replace(old, new)


# --- live check on a non-production endpoint --------------------------------


def run_command(command: str, cwd: Path) -> subprocess.CompletedProcess:
    """Run `command` with no endpoint variable in the environment."""
    env = {"PATH": f"{cwd}{os.pathsep}/usr/bin{os.pathsep}/bin"}
    return subprocess.run(
        ["bash", "-c", command],
        env=env,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


@pytest.fixture
def needs_bash():
    if shutil.which("bash") is None:
        pytest.skip("bash is not installed")


# --- writes only generated and allowed files --------------------------------


def allow_flags(files: dict[str, str]) -> list[str]:
    """The flags of `tree verify` for the files that a run writes: a directory of
    generated files is a generated root, and any other file is allowed by name."""
    flags = ["--allow", AUDIT_LOG]
    for rel in files:
        parent = Path(rel).parent.as_posix()
        if parent != "." and headerable(rel):
            flags += ["--generated-root", parent]
        else:
            flags += ["--allow", rel]
    return flags


#: One type for each shape of `tree verify` allow flags: a generated root, a file
#: allowed by name, and no generated file. The failing files do not depend on the
#: type, so more types would repeat these cases.
ALLOW_SHAPES = {
    "Consumer request validation",
    "Breaking-change diff",
    "Provider conformance",
}


# --- no AI Copilot ----------------------------------------------------------


def copilot_problems(texts: dict[str, str]) -> list[str]:
    return [
        f"{name}: names AI Copilot"
        for name, text in texts.items()
        if COPILOT.search(text)
    ]


# --- seen to fail once before it is reported passing ------------------------


def mutation_table(ttype: RestType, texts: dict[str, str]) -> list[dict[str, str]]:
    return table_rows(h2_section(texts[f"rest/{ttype.doc}"], "Mutations"))


def mutation_rows(ttype: RestType, texts: dict[str, str]) -> list[dict[str, str]]:
    return [
        row
        for row in mutation_table(ttype, texts)
        if row["Mutation"].strip("`") in ttype.mutations
    ]


def verified_problems(ttype: RestType, texts: dict[str, str]) -> list[str]:
    problems = []
    suggested = [
        (stack, row)
        for stack, row in tool_rows(texts["tool-stacks.md"], ttype.name)
        if row["Role"] == "suggested"
    ]
    if not suggested:
        problems.append("no suggested tool")
    for stack, row in suggested:
        where = f"{stack} {row['Tool']}"
        if row["Mark"] != "verified":
            problems.append(f"{where}: the suggested tool is not verified")
        if not DEFECT_QUOTE.search(row["Evidence"]):
            problems.append(f"{where}: no run of the planted defect")
    rows = mutation_rows(ttype, texts)
    problems += [
        f"{name}: no row in the Mutations table"
        for name in ttype.mutations
        if name not in {row["Mutation"].strip("`") for row in rows}
    ]
    for row in rows:
        name = row["Mutation"].strip("`")
        if not CODE_SPAN.fullmatch(row["Expected failing check"]):
            problems.append(f"{name}: no expected failing check")
        if not row["The message names"].strip():
            problems.append(f"{name}: the message names nothing")
    return problems


@by_type
def test_each_type_was_seen_to_fail_on_a_planted_defect_before_it_is_reported(
    ttype, rest_texts
):
    assert verified_problems(ttype, rest_texts) == []


def tool_stacks_with(old: str, new: str) -> Callable[[dict], dict]:
    def mutate(texts: dict) -> dict:
        assert old in texts["tool-stacks.md"]
        return {**texts, "tool-stacks.md": texts["tool-stacks.md"].replace(old, new)}

    return mutate


def doc_with(name: str, old: str, new: str) -> Callable[[dict], dict]:
    def mutate(texts: dict) -> dict:
        assert old in texts[name], f"{old!r} is not in {name}"
        return {**texts, name: texts[name].replace(old, new)}

    return mutate


SEEN_FAIL_VIOLATIONS = {
    "Spec lint": (
        tool_stacks_with("Defect: `✖ 4 problems", "Other: `✖ 4 problems"),
        "spring-boot spectral: no run of the planted defect",
    ),
    "Breaking-change diff": (
        tool_stacks_with(
            "`go install github.com/oasdiff/oasdiff@v1.42.0` | verified",
            "`go install github.com/oasdiff/oasdiff@v1.42.0` | unverified",
        ),
        "node oasdiff: the suggested tool is not verified",
    ),
    "Provider conformance": (
        doc_with("rest/provider-tests.md", "| `response-body-mismatch` |", "|  |"),
        "undocumented-field: no expected failing check",
    ),
    "Provider fuzzing": (
        tool_stacks_with("Defect: `81 generated", "Other: `81 generated"),
        "spring-boot schemathesis: no run of the planted defect",
    ),
    "Consumer request validation": (
        doc_with(
            "rest/consumer-tests.md", "| `omits-required-field` |", "| `omits-field` |"
        ),
        "omits-required-field: no row in the Mutations table",
    ),
    "Consumer tolerance": (
        doc_with("rest/consumer-tests.md", "| The variant `null` |", "|  |"),
        "rejects-null: the message names nothing",
    ),
}


@by_type
def test_a_type_that_was_not_seen_to_fail_fails_the_verified_check(ttype, rest_texts):
    mutate, expected = SEEN_FAIL_VIOLATIONS[ttype.name]
    assert expected in verified_problems(ttype, mutate(rest_texts))


@pytest.mark.parametrize("doc", sorted({t.doc for t in TYPES if t.mutations}))
def test_every_mutation_row_of_a_doc_belongs_to_exactly_one_type(doc, rest_texts):
    owners = [t for t in TYPES if t.doc == doc]
    table = mutation_table(owners[0], rest_texts)
    claimed = [name for t in owners for name in t.mutations]
    assert sorted(claimed) == sorted(r["Mutation"].strip("`") for r in table)


def rollup_problems(roll_up: Callable[[list[str]], str]) -> list[str]:
    problems = []
    if roll_up(["verified", "vacuous"]) != "failed":
        problems.append("a vacuous test rolled up to passed")
    if roll_up(["verified", "verified"]) != "passed":
        problems.append("verified tests did not roll up to passed")
    return problems


def ignore_vacuous(statuses: list[str]) -> str:
    return rollup([s for s in statuses if s != "vacuous"])


def test_a_vacuous_test_never_rolls_up_to_passed():
    assert rollup_problems(rollup) == []


def test_a_rollup_that_ignores_a_vacuous_test_fails_the_check():
    assert rollup_problems(ignore_vacuous) == ["a vacuous test rolled up to passed"]
