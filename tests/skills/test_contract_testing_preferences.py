"""Stored tool choices of the contract-testing skill: `scripts/tool_preferences.py`.

The pure functions run on literal values. The command line runs as a real
subprocess in a temporary directory, so the default path, the exit codes, and
the bytes of the file are what a run sees. Each rule that protects the user's
file (an unreadable file is never rewritten) or that picks a tool (stored, then
detected, then suggested) has a seeded-bad copy of its function that the same
check must fail on.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from skill_doc_helpers import CONTRACT_TESTING_SCRIPTS_DIR

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

from tool_preferences import Status, load, resolve, save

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
