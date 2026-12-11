"""Stored tool choices of the contract-testing skill: `scripts/tool_preferences.py`.

The pure functions run on literal values. The command line runs as a real
subprocess in a temporary directory, so the default path, the exit codes, and
the bytes of the file are what a run sees. Each rule that protects the user's
file (an unreadable file is never rewritten) or that picks a tool (stored, then
detected, then suggested) has a seeded-bad copy of its function that the same
check must fail on.

The transcripts under `fixtures/contract_testing/tool-preferences/` show what a
run prints when it reuses, forces, or ignores the stored choices. Each is
written by hand from `references/tool-preferences.md` and
`references/rest/tool-choice.md`. `preference_problems` replays one against the
sources: it runs the real `resolve` command on the preference file that the
transcript's header holds, and takes the tool stack from `tool-stacks.md`. The
literal oracles at the end of the file are written out by hand, so a helper that
is wrong in the same way as its transcripts still fails them.
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
from skill_doc_helpers import (
    CONTRACT_TESTING_SCRIPTS_DIR,
    PLUGIN_ROOT,
    frontmatter_fields,
    h2_section,
    table_rows,
)
from test_contract_testing_tool_choice import (
    CHECK,
    INSTALL_LINE,
    NOT_FOUND,
    TABLE_COLUMNS,
    expected_output,
    fixed_line,
    header,
    stack_sections,
)

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

from tool_preferences import PREFERENCES_PATH, Status, load, resolve, save

SCRIPT = CONTRACT_TESTING_SCRIPTS_DIR / "tool_preferences.py"
LINT = "Spec lint"
FUZZ = "Provider fuzzing"
UNREADABLE_FILES = {
    "malformed JSON": b'{"version": 1, "stack": "node", "choices": {',
    "empty file": b"",
    "not an object": b"[1, 2]",
    "unknown schema version": b'{"version": 2, "stack": "node", "choices": {}}',
    "version as text": b'{"version": "1", "stack": "node", "choices": {}}',
    "version as boolean": b'{"version": true, "stack": "node", "choices": {}}',
    "no version": b'{"stack": "node", "choices": {}}',
    "stack not text": b'{"version": 1, "stack": 7, "choices": {}}',
    "choices not an object": b'{"version": 1, "stack": "node", "choices": ["a"]}',
    "tool not text": b'{"version": 1, "stack": "node", "choices": {"Spec lint": 3}}',
    "tool not a token": (
        b'{"version": 1, "stack": "node", "choices": {"Spec lint": "a;rm -rf"}}'
    ),
    "not UTF-8": b'{"version": 1, "stack": "\xff\xfe", "choices": {}}',
}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def planted(tmp_path: Path, content: bytes) -> Path:
    path = tmp_path / "prefs.json"
    path.write_bytes(content)
    return path


def resolve_args(*extra: str) -> list[str]:
    return [
        "resolve",
        "--suggested", f"{LINT}=spectral",
        "--suggested", f"{FUZZ}=schemathesis",
        "--detected", f"{LINT}=oasdiff",
        "--listed", f"{LINT}=spectral,redocly,oasdiff",
        "--listed", f"{FUZZ}=schemathesis",
        *extra,
    ]  # fmt: skip


# --- write and read --------------------------------------------------------


def test_a_saved_choice_set_is_read_back_with_its_stack(tmp_path):
    path = tmp_path / "prefs.json"
    choices = {LINT: "redocly", FUZZ: "schemathesis"}
    assert save(path, "node", choices) is True
    loaded = load(path)
    assert (loaded.status, loaded.stack, loaded.choices) == (
        Status.OK,
        "node",
        choices,
    )
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == 1


def test_a_missing_file_is_missing_and_a_read_creates_nothing(tmp_path):
    done = run(tmp_path, "read")
    assert (done.returncode, json.loads(done.stdout)["preferences"]["status"]) == (
        0,
        "missing",
    )
    assert not (tmp_path / ".claude").exists()


def test_a_file_with_extra_fields_still_reads(tmp_path):
    path = planted(
        tmp_path,
        b'{"version": 1, "stack": "cli", "note": [1], "choices": {"Spec lint": "x"}}',
    )
    assert load(path).choices == {LINT: "x"}


def test_the_command_line_stores_in_the_default_file_and_reads_it_back(tmp_path):
    wrote = run(tmp_path, "write", "--stack", "go", f"{LINT}=spectral")
    assert wrote.returncode == 0
    assert (tmp_path / ".claude" / "contract-testing-preferences.json").is_file()
    done = run(tmp_path, "read")
    assert json.loads(done.stdout)["choices"] == {LINT: "spectral"}


def test_a_write_leaves_only_the_target_file_in_its_directory(tmp_path):
    save(tmp_path / "prefs.json", "node", {LINT: "spectral"})
    assert [p.name for p in tmp_path.iterdir()] == ["prefs.json"]


def test_a_write_that_fails_keeps_the_old_file_and_leaves_no_temporary_file(
    tmp_path, monkeypatch
):
    path = tmp_path / "prefs.json"
    save(path, "node", {LINT: "spectral"})
    before = digest(path)

    def refuse(*_):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(OSError):
        save(path, "node", {LINT: "redocly"})
    assert digest(path) == before
    assert [p.name for p in tmp_path.iterdir()] == ["prefs.json"]


# --- the unreadable file is never trusted or changed ---------------------------


@pytest.mark.parametrize("case", sorted(UNREADABLE_FILES))
def test_an_invalid_file_is_unreadable_with_a_reason_and_stays_byte_identical(
    tmp_path, case
):
    path = planted(tmp_path, UNREADABLE_FILES[case])
    before = digest(path)
    loaded = load(path)
    assert (loaded.status, bool(loaded.reason), loaded.choices) == (
        Status.UNREADABLE,
        True,
        {},
    )
    read = run(tmp_path, "read", "--file", str(path))
    resolved = run(tmp_path, *resolve_args("--file", str(path)))
    refused = run(tmp_path, "write", "--file", str(path), "--stack", "node", "a=b")
    assert (read.returncode, resolved.returncode, refused.returncode) == (1, 1, 1)
    assert json.loads(refused.stdout)["written"] is False
    assert digest(path) == before


def refused_write_problems(save_function, tmp_path: Path) -> list[str]:
    """Why `save_function` does not protect an unreadable file. Empty when it
    returns `False` and leaves the bytes as they were."""
    path = planted(tmp_path, UNREADABLE_FILES["malformed JSON"])
    before = digest(path)
    problems = []
    if save_function(path, "node", {LINT: "spectral"}) is not False:
        problems.append("returned True for an unreadable file")
    if digest(path) != before:
        problems.append("changed the unreadable file")
    return problems


def test_saving_over_an_unreadable_file_is_refused_and_the_file_is_untouched(tmp_path):
    assert refused_write_problems(save, tmp_path) == []


def test_the_refused_write_check_fails_on_a_save_that_rewrites_the_file(tmp_path):
    def rewriting(path, stack, choices):
        return save(path, stack, choices, replace_unreadable=True)

    assert refused_write_problems(rewriting, tmp_path) != []


def test_the_replace_flag_is_the_one_way_to_replace_an_unreadable_file(tmp_path):
    path = planted(tmp_path, UNREADABLE_FILES["malformed JSON"])
    done = run(
        tmp_path,
        "write", "--file", str(path), "--stack", "node", "--replace-unreadable",
        f"{LINT}=spectral",
    )  # fmt: skip
    assert done.returncode == 0
    assert load(path).choices == {LINT: "spectral"}


def test_a_directory_in_the_way_is_unreadable_and_a_replace_fails_with_exit_1(
    tmp_path,
):
    path = tmp_path / "prefs.json"
    path.mkdir()
    assert load(path).status is Status.UNREADABLE
    done = run(
        tmp_path,
        "write", "--file", str(path), "--stack", "node", "--replace-unreadable",
        "a=b",
    )  # fmt: skip
    assert done.returncode == 1
    assert path.is_dir()


@pytest.mark.parametrize(
    "choices",
    [
        pytest.param({"": "spectral"}, id="empty test type"),
        pytest.param({LINT: 3}, id="tool not text"),
    ],
)
def test_a_save_refuses_a_choice_set_that_a_load_would_call_unreadable(
    tmp_path, choices
):
    path = tmp_path / "prefs.json"

    with pytest.raises(ValueError):
        save(path, "node", choices)

    assert not path.exists()


def _fifo(tmp_path: Path) -> Path:
    path = tmp_path / "prefs.json"
    os.mkfifo(path)
    return path


def _oversized(tmp_path: Path) -> Path:
    return planted(
        tmp_path,
        b" " * (64 * 1024 + 1) + b'{"version": 1, "stack": "node", "choices": {}}',
    )


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs POSIX special files")
@pytest.mark.parametrize("make", [_fifo, _oversized])
def test_a_file_that_is_not_a_small_regular_file_is_unreadable_and_never_waited_on(
    tmp_path, make
):
    path = make(tmp_path)

    done = subprocess.run(
        [sys.executable, str(SCRIPT), "read", "--file", str(path)],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )

    assert (done.returncode, json.loads(done.stdout)["preferences"]["status"]) == (
        1,
        "unreadable",
    )


# --- the precedence rule ---------------------------------------------------

#: stored, detected, suggested -> chosen, source: the Gherkin examples.
PRECEDENCE_ROWS = [
    ("tool-a", "tool-b", "tool-c", "tool-a", "stored"),
    (None, "tool-b", "tool-c", "tool-b", "detected"),
    (None, None, "tool-c", "tool-c", "suggested"),
]
ALL_THREE = ["tool-a", "tool-b", "tool-c"]


def precedence_problems(resolve_function) -> list[str]:
    """Where `resolve_function` departs from the three example rows."""
    problems = []
    for stored, detected, suggested, chosen, source in PRECEDENCE_ROWS:
        (got,) = resolve_function(
            {LINT: stored} if stored else {},
            {LINT: detected} if detected else {},
            {LINT: suggested},
            True,
            {LINT: ALL_THREE},
        )
        if (got["tool"], got["source"], got["ask"]) != (chosen, source, False):
            problems.append(f"{stored}/{detected}/{suggested} gave {got}")
    return problems


def test_an_unattended_run_picks_stored_then_detected_then_suggested():
    assert precedence_problems(resolve) == []


def test_the_precedence_check_fails_on_a_rule_that_prefers_the_suggested_tool():
    def reversed_rule(stored, detected, suggested, unattended, listed):
        return resolve({}, {}, suggested, unattended, listed)

    assert len(precedence_problems(reversed_rule)) == 2


def test_the_precedence_check_fails_on_a_rule_that_prefers_the_detected_tool():
    def detected_first(stored, detected, suggested, unattended, listed):
        return resolve({}, detected or stored, suggested, unattended, listed)

    assert precedence_problems(detected_first) != []


def test_an_interactive_run_asks_only_for_a_type_with_no_stored_tool():
    got = resolve(
        {LINT: "redocly"},
        {},
        {LINT: "spectral", FUZZ: "schemathesis"},
        False,
        {LINT: ["spectral", "redocly"], FUZZ: ["schemathesis"]},
    )
    assert [(c["testType"], c["tool"], c["source"], c["ask"]) for c in got] == [
        (LINT, "redocly", "stored", False),
        (FUZZ, "schemathesis", "suggested", True),
    ]


def test_each_choice_is_returned_in_the_order_of_the_suggested_types():
    suggested = {FUZZ: "schemathesis", LINT: "spectral"}
    listed = {LINT: ["spectral"], FUZZ: ["schemathesis"]}
    got = resolve({}, {}, suggested, True, listed)
    assert [c["testType"] for c in got] == [FUZZ, LINT]


@pytest.mark.parametrize("unattended", [False, True])
def test_a_stored_tool_the_table_no_longer_lists_is_dropped_and_flagged(unattended):
    detected_first = resolve(
        {LINT: "gone-tool"},
        {LINT: "oasdiff"},
        {LINT: "spectral"},
        unattended,
        {LINT: ["spectral", "oasdiff"]},
    )
    suggested_only = resolve(
        {LINT: "gone-tool"}, {}, {LINT: "spectral"}, unattended, {LINT: ["spectral"]}
    )
    assert [
        (c["tool"], c["source"], c["flag"], c["storedTool"], c["ask"])
        for c in detected_first + suggested_only
    ] == [
        ("oasdiff", "detected", "stored-tool-not-listed", "gone-tool", not unattended),
        (
            "spectral",
            "suggested",
            "stored-tool-not-listed",
            "gone-tool",
            not unattended,
        ),
    ]


def test_a_stored_tool_the_table_lists_carries_no_flag():
    (got,) = resolve(
        {LINT: "redocly"}, {}, {LINT: "spectral"}, True, {LINT: ["redocly"]}
    )
    assert (got["flag"], got["storedTool"]) == (None, None)


# --- the unreadable file on a run ------------------------------------------


def test_an_interactive_run_with_an_unreadable_file_asks_again_for_every_type(tmp_path):
    path = planted(tmp_path, UNREADABLE_FILES["malformed JSON"])
    done = run(tmp_path, *resolve_args("--file", str(path)))
    out = json.loads(done.stdout)
    assert (done.returncode, out["preferences"]["status"]) == (1, "unreadable")
    assert [(c["tool"], c["source"], c["ask"]) for c in out["choices"]] == [
        ("oasdiff", "detected", True),
        ("schemathesis", "suggested", True),
    ]


def test_an_unattended_run_with_an_unreadable_file_asks_nothing_and_names_each_source(
    tmp_path,
):
    path = planted(tmp_path, UNREADABLE_FILES["unknown schema version"])
    done = run(tmp_path, *resolve_args("--file", str(path), "--unattended"))
    out = json.loads(done.stdout)
    assert done.returncode == 1
    assert [(c["tool"], c["source"], c["ask"]) for c in out["choices"]] == [
        ("oasdiff", "detected", False),
        ("schemathesis", "suggested", False),
    ]


def test_a_stored_file_is_reused_by_a_rerun_without_a_question(tmp_path):
    path = tmp_path / "prefs.json"
    save(path, "node", {LINT: "redocly", FUZZ: "schemathesis"})
    done = run(tmp_path, *resolve_args("--file", str(path)))
    out = json.loads(done.stdout)
    assert (done.returncode, out["preferences"]["status"]) == (0, "ok")
    assert [(c["tool"], c["source"], c["ask"]) for c in out["choices"]] == [
        ("redocly", "stored", False),
        ("schemathesis", "stored", False),
    ]


# --- values that are not plain tokens ---------------------------------------

UNSAFE_TOOLS = ["a b", "$(id)", "a;b", "../x", "`x`", "a\x07b", "-x", "{{x}}", ""]


@pytest.mark.parametrize("tool", UNSAFE_TOOLS)
def test_a_tool_name_that_is_not_a_plain_token_is_a_usage_fault(tmp_path, tool):
    wrote = run(tmp_path, "write", "--stack", "node", f"{LINT}={tool}")
    resolved = run(tmp_path, "resolve", "--suggested", f"{LINT}={tool}",
                   "--listed", f"{LINT}=spectral")  # fmt: skip
    assert (wrote.returncode, wrote.stdout) == (2, "")
    assert (resolved.returncode, resolved.stdout) == (2, "")
    assert not (tmp_path / ".claude").exists()


@pytest.mark.parametrize(
    "args",
    [
        ["write", "--stack", "no de", f"{LINT}=x"],
        ["write", "--stack", "node", "no-equals-sign"],
        ["write", "--stack", "node", f"{LINT}=spectral", "--file", "$(x)"],
        ["resolve", "--suggested", f"{LINT}=a", "--listed", f"{LINT}=a b"],
        ["resolve", "--suggested", f"{LINT}=a"],
        ["resolve", "--suggested", f"{LINT}=a", "--listed", f"{LINT}=a",
         "--detected", f"{FUZZ}=b"],
    ],
    ids=[
        "stack not a token",
        "choice without a type",
        "unsafe file path",
        "listed tool not a token",
        "type with no listed tools",
        "detected type that is not applicable",
    ],
)  # fmt: skip
def test_other_malformed_input_is_a_usage_fault_with_no_output(tmp_path, args):
    done = run(tmp_path, *args)
    assert (done.returncode, done.stdout) == (2, "")
    assert done.stderr.startswith("tool_preferences.py: ")


# --- the stored choices on a run: transcripts -------------------------------

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
PREFERENCES_DOC = (SKILL_DIR / "references" / "tool-preferences.md").read_text(
    encoding="utf-8"
)
TRANSCRIPTS = (
    Path(__file__).parent / "fixtures" / "contract_testing" / "tool-preferences"
)
FORCE_FLAG = "--choose-tools"
STORE_COMMAND = (
    'python3 "${CLAUDE_PLUGIN_ROOT}/skills/contract-testing/scripts/'
    'tool_preferences.py" write --stack'
)


def doc_line(name: str, **values: str) -> str:
    """The printed line `name` of tool-preferences.md, with each `<key>` filled.
    A key with a space is written with an underscore."""
    rows = {
        row["Name"]: row["Text"]
        for row in table_rows(h2_section(PREFERENCES_DOC, "What the run prints"))
    }
    line = rows[name].strip("`")
    for key, value in values.items():
        line = line.replace(f"<{key.replace('_', ' ')}>", value)
    return line


def transcript(name: str) -> str:
    return (TRANSCRIPTS / f"{name}.txt").read_text(encoding="utf-8")


def expected_session(text: str, workdir: Path) -> dict:
    """What the transcript's header demands, from the sources and the real
    `resolve` command: the tool of each type, the checks, the install lines, and
    the lines that follow the table. Leaves the preference file in `workdir`."""
    roles = set(header(text, "given roles").split(", "))
    stack = header(text, "stack")
    unattended = header(text, "mode") == "unattended"
    forced = header(text, "flags") == FORCE_FLAG and not unattended
    content = header(text, "preference file")
    file = workdir / "prefs.json"
    if content != "missing":
        file.write_text(content, encoding="utf-8")
    sections = stack_sections()
    rows = sections[stack if stack in sections else "cli"]
    suggested = {r[0]: r[1] for r in expected_output(stack, roles, set())["table"]}
    listed = {
        test_type: [r["Tool"] for r in rows if r["Test type"] == test_type]
        for test_type in suggested
    }
    found = {
        m.group(1): m.group(2) != NOT_FOUND
        for m in map(CHECK.match, text.splitlines())
        if m
    }
    args = ["resolve", "--file", str(file)] + (["--unattended"] if unattended else [])
    for test_type, tool in suggested.items():
        args += ["--suggested", f"{test_type}={tool}"]
        args += ["--listed", f"{test_type}={','.join(listed[test_type])}"]
        first = next((x for x in listed[test_type] if found.get(x)), None)
        if unattended and first:
            args += ["--detected", f"{test_type}={first}"]
    out = json.loads(run(workdir, *args).stdout)
    choices = out["choices"]
    unreadable = out["preferences"]["status"] == "unreadable"
    final = {
        c["testType"]: (
            suggested[c["testType"]]
            if forced or (not unattended and c["source"] != "stored")
            else c["tool"]
        )
        for c in choices
    }
    lines: list[str] = []
    if not forced:
        if unreadable:
            lines.append(doc_line("unreadable", reason=out["preferences"]["reason"]))
        lines += [
            doc_line("not listed", tool=c["storedTool"], test_type=c["testType"])
            for c in choices
            if c["flag"]
        ]
    if not unattended and not forced and any(c["source"] == "stored" for c in choices):
        lines.append(doc_line("reuse"))
    if unattended:
        lines += [
            doc_line("tool source", test_type=c["testType"], tool=c["tool"],
                     source=c["source"])
            for c in choices
        ]  # fmt: skip
    elif forced or any(c["ask"] for c in choices):
        words = " ".join(shlex.quote(f"{t}={tool}") for t, tool in final.items())
        lines += [
            fixed_line("question"),
            ">",
            f"$ {STORE_COMMAND} {stack} {words}",
        ]
        if unreadable:
            lines.append(doc_line("not stored"))
    shown = list(dict.fromkeys(final.values()))
    every = list(dict.fromkeys(tool for tools in listed.values() for tool in tools))
    table = []
    for test_type, tool in final.items():
        row = next(r for r in rows if r["Test type"] == test_type and r["Tool"] == tool)
        table.append([test_type, tool, row["Pin"], row["Mark"]])
    return {
        "checks": sorted(every if unattended else shown),
        "table": table,
        "installs": [
            (tool, next(r["Install"] for r in rows if r["Tool"] == tool))
            for tool in shown
            if not found.get(tool)
        ],
        "lines": lines,
        "refused": unreadable,
        "final": final,
        "file": file,
    }


def preference_problems(text: str, workdir: Path) -> list[str]:
    """Why `text` is not what a run prints for its header. Empty when the checks,
    the table, the install lines, the lines after the table, and the effect of
    the store command on the preference file all agree with the sources."""
    want = expected_session(text, workdir)
    body = text.split("\n\n", 1)[1].splitlines()
    problems = []
    checks = sorted(m.group(1) for m in map(CHECK.match, body) if m)
    if checks != want["checks"]:
        problems.append(f"checked {checks}, expected {want['checks']}")
    table = [[r[c] for c in TABLE_COLUMNS] for r in table_rows("\n".join(body))]
    if table != want["table"]:
        problems.append(f"table is {table}, expected {want['table']}")
    installs = [m.groups() for m in map(INSTALL_LINE.match, body) if m]
    if installs != want["installs"]:
        problems.append(f"install lines are {installs}, expected {want['installs']}")
    printed = [
        ln for ln in body if ln and not ln.startswith(("|", "- ", "$ command -v"))
    ]
    if printed != want["lines"]:
        problems.append(f"printed {printed}, expected {want['lines']}")
    stores = [ln for ln in printed if ln.startswith(f"$ {STORE_COMMAND}")]
    for command in stores:
        problems += store_problems(workdir, command, want)
    return problems


def store_problems(workdir: Path, command: str, want: dict) -> list[str]:
    """Runs the store command of a transcript against the preference file."""
    file = want["file"]
    before = digest(file) if file.exists() else None
    words = shlex.split(command.removeprefix("$ "))
    done = run(
        workdir, "write", "--file", str(file), *words[words.index("write") + 1 :]
    )
    written = json.loads(done.stdout)["written"]
    problems = []
    if written is want["refused"]:
        problems.append(f"store wrote {written}, but a refusal is {want['refused']}")
    if want["refused"] and digest(file) != before:
        problems.append("store changed an unreadable file")
    if not want["refused"] and load(file).choices != want["final"]:
        problems.append(f"stored {load(file).choices}, expected {want['final']}")
    return problems


TRANSCRIPT_NAMES = sorted(path.stem for path in TRANSCRIPTS.glob("*.txt"))


@pytest.mark.parametrize("name", TRANSCRIPT_NAMES)
def test_each_preference_transcript_follows_the_sources(tmp_path, name):
    assert preference_problems(transcript(name), tmp_path) == []


# --- independent oracles: literals derived by hand --------------------------
#
# Each row is written from the Gherkin of the slice and the node section of
# tool-stacks.md for the provider role (Spec lint, Breaking-change diff, Provider
# conformance, Provider fuzzing). None comes from `expected_session`, `resolve`
# or `preference_problems`.

LINT_PROVIDER = ["spectral", "oasdiff", "schemathesis", "schemathesis"]
STORED_LINT = ["redocly", "oasdiff", "schemathesis", "schemathesis"]
#: name -> (tool of each type in table order, reuse lines, questions, sources)
ORACLE = {
    "rerun-all-stored": (STORED_LINT, 1, 0, []),
    "rerun-after-skip": (STORED_LINT, 1, 1, []),
    "force-flag": (LINT_PROVIDER, 0, 1, []),
    "first-run": (LINT_PROVIDER, 0, 1, []),
    "interactive-not-listed": (LINT_PROVIDER, 1, 1, []),
    "interactive-unreadable": (LINT_PROVIDER, 0, 1, []),
    "unattended-stored": (
        STORED_LINT, 0, 0, ["stored", "suggested", "suggested", "suggested"],
    ),
    "unattended-detected": (
        STORED_LINT, 0, 0, ["detected", "suggested", "suggested", "suggested"],
    ),
    "unattended-unreadable": (
        STORED_LINT, 0, 0, ["detected", "suggested", "suggested", "suggested"],
    ),
    "unattended-not-listed": (
        STORED_LINT, 0, 0, ["detected", "suggested", "stored", "suggested"],
    ),
}  # fmt: skip


def test_the_oracle_covers_each_transcript():
    assert sorted(ORACLE) == TRANSCRIPT_NAMES


@pytest.mark.parametrize("name", sorted(ORACLE))
def test_each_transcript_prints_what_the_oracle_says(name):
    tools, reuse, questions, sources = ORACLE[name]
    lines = transcript(name).splitlines()
    table = [row["Tool"] for row in table_rows("\n".join(lines))]
    printed_sources = [
        ln.rsplit("(", 1)[1].rstrip(")")
        for ln in lines
        if ln.startswith("tool source:")
    ]
    assert table == tools
    assert sum(ln.startswith("Reusing tool choices") for ln in lines) == reuse
    assert sum(ln.startswith("Accept all, change some") for ln in lines) == questions
    assert printed_sources == sources


@pytest.mark.parametrize("name", ["interactive-unreadable", "unattended-unreadable"])
def test_a_run_with_a_malformed_file_leaves_it_byte_identical(tmp_path, name):
    text = transcript(name)
    assert preference_problems(text, tmp_path) == []
    planted = header(text, "preference file").encode("utf-8")
    assert (tmp_path / "prefs.json").read_bytes() == planted


def test_a_stored_choice_made_by_a_run_is_reused_by_the_next_run(tmp_path):
    first = expected_session(transcript("first-run"), tmp_path)
    store = next(ln for ln in transcript("first-run").splitlines() if "write" in ln)
    words = shlex.split(store.removeprefix("$ "))
    done = run(tmp_path, "write", "--file", str(first["file"]),
               *words[words.index("write") + 1 :])  # fmt: skip
    assert done.returncode == 0
    again = {"Spec lint": "spectral", "Breaking-change diff": "oasdiff"}
    got = resolve(
        load(first["file"]).choices,
        {},
        {**again, "Provider conformance": "schemathesis"},
        False,
        {k: [v] for k, v in {**again, "Provider conformance": "schemathesis"}.items()},
    )
    assert [(c["tool"], c["source"], c["ask"]) for c in got] == [
        ("spectral", "stored", False),
        ("oasdiff", "stored", False),
        ("schemathesis", "stored", False),
    ]


def test_the_printed_lines_name_the_stored_file_and_the_force_flag():
    reuse = doc_line("reuse")
    assert PREFERENCES_PATH == ".claude/contract-testing-preferences.json"
    assert (PREFERENCES_PATH in reuse, FORCE_FLAG in reuse) == (True, True)
    for name in ("unreadable", "not stored"):
        assert PREFERENCES_PATH in doc_line(name)


def test_the_skill_declares_the_force_flag_in_its_argument_hint():
    skill = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert FORCE_FLAG in frontmatter_fields(skill)["argument-hint"]


# --- seeded-bad copies: each rule must be able to fail ----------------------


def drop_starting(text: str, start: str) -> str:
    lines = text.splitlines()
    index = next(i for i, ln in enumerate(lines) if ln.startswith(start))
    del lines[index]
    return "\n".join(lines) + "\n"


def question() -> str:
    return fixed_line("question") + "\n>\n"


SEEDED_BAD_SESSIONS = {
    "a rerun that asks the question anyway": (
        "rerun-all-stored", lambda t: t + question(), "printed"),
    "a rerun with no reuse line": (
        "rerun-all-stored", lambda t: drop_starting(t, "Reusing"), "printed"),
    "a reuse line that does not name the force flag": (
        "rerun-all-stored",
        lambda t: t.replace(" Add --choose-tools to choose again.", ""),
        "printed"),
    "a reuse line printed twice": (
        "rerun-all-stored",
        lambda t: t + doc_line("reuse") + "\n",
        "printed"),
    "a rerun table that shows the suggested tool, not the stored one": (
        "rerun-all-stored",
        lambda t: t.replace("| Spec lint | redocly | 2.89.0 |",
                            "| Spec lint | spectral | 6.17.1 |"),
        "table is"),
    "a rerun that asks nothing about the type that has no stored tool": (
        "rerun-after-skip",
        lambda t: t.split(fixed_line("question"))[0],
        "printed"),
    "a force run that does not ask": (
        "force-flag",
        lambda t: drop_starting(drop_starting(t, "Accept all"), ">"),
        "printed"),
    "a force run that reuses the stored table": (
        "force-flag",
        lambda t: t.replace("| Spec lint | spectral | 6.17.1 |",
                            "| Spec lint | redocly | 2.89.0 |"),
        "table is"),
    "a force run that keeps the old stored choices": (
        "force-flag",
        lambda t: t.replace("'Spec lint=spectral'", "'Spec lint=redocly'"),
        "printed"),
    "a store command that names another stack": (
        "first-run", lambda t: t.replace("--stack node", "--stack cli"), "printed"),
    "an unattended run that asks": (
        "unattended-stored", lambda t: t + question(), "printed"),
    "an unattended run that stores": (
        "unattended-stored",
        lambda t: t + f"$ {STORE_COMMAND} node 'Spec lint=redocly'\n",
        "printed"),
    "an unattended source that is not the one the precedence gives": (
        "unattended-detected",
        lambda t: t.replace("redocly (detected)", "redocly (suggested)"),
        "printed"),
    "an unattended run that lets a detected tool beat the stored one": (
        "unattended-stored",
        lambda t: t.replace("redocly (stored)", "spectral (detected)").replace(
            "| Spec lint | redocly | 2.89.0 |", "| Spec lint | spectral | 6.17.1 |"),
        "table is"),
    "an unattended run that leaves a source line out": (
        "unattended-detected",
        lambda t: drop_starting(t, "tool source: Provider fuzzing"),
        "printed"),
    "an unattended run that checks only the suggested tools": (
        "unattended-detected",
        lambda t: drop_starting(t, "$ command -v redocly"),
        "checked"),
    "a malformed file that is not reported unreadable": (
        "unattended-unreadable",
        lambda t: drop_starting(t, "Tool preferences in"),
        "printed"),
    "a malformed file that the store never reports as left alone": (
        "interactive-unreadable",
        lambda t: drop_starting(t, "Tool choices not stored"),
        "printed"),
    "a stored tool that is gone with no notice": (
        "interactive-not-listed",
        lambda t: drop_starting(t, "Stored tool"),
        "printed"),
}  # fmt: skip


@pytest.mark.parametrize("case", sorted(SEEDED_BAD_SESSIONS))
def test_the_preference_check_fails_on_a_seeded_bad_copy(tmp_path, case):
    name, mutate, expected = SEEDED_BAD_SESSIONS[case]
    good, bad_dir = tmp_path / "good", tmp_path / "bad"
    good.mkdir()
    bad_dir.mkdir()
    assert preference_problems(transcript(name), good) == []
    bad = mutate(transcript(name))
    assert bad != transcript(name)
    problems = preference_problems(bad, bad_dir)
    assert any(expected in problem for problem in problems), problems
