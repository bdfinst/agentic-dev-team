"""The pipeline output of the REST profile.

`references/rest/pipeline-commands.md` says the run prints one pre-merge command
for each gating test type of the final tool table, and a scheduled live provider
check when an external provider exists, and that it edits no pipeline file.
These tests show that:

- each gating type has exactly one command, whatever the stack, and a skipped
  type has none;
- the commands are the ones of the reference tables, with the pin from
  `tool-stacks.md`, and each value that the run fills in is quoted;
- a tool that is not the suggested tool of its row gets no invented command;
- the live provider check is printed with a schedule trigger, only when the run
  has the consumer role, and never in the pre-merge list;
- the printing writes nothing: the tree of a real git repo is the same after it,
  as `contract_report.py tree record` and `tree verify` judge; and
- each rule can fail: an evaluator that prints a second command, a command for a
  skipped type, or the live check in the pre-merge list, or that edits a
  pipeline file, fails the check.

The oracle section holds the expected lines as literals, written by hand from the
reference, and calls no evaluator for its expected values.

No test starts a tool or a container, or contacts a host."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from contract_testing_pipeline_rest_evaluator import Run, pipeline_section
from skill_doc_helpers import CONTRACT_TESTING_SCRIPTS_DIR

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

from contract_report import main

FIXTURE_REPO = (
    Path(__file__).parent / "fixtures" / "contract_testing" / "rest-pipeline" / "repo"
)

Evaluator = Callable[[Path, Run], str]

AUDIT_LOG = ".claude/metrics/config-changelog.jsonl"
PIPELINE_FILE = ".github/workflows/ci.yml"
TYPES = (
    "Spec lint",
    "Breaking-change diff",
    "Provider conformance",
    "Provider fuzzing",
    "Consumer request validation",
    "Consumer tolerance",
)

# The tool that each stack's section of tool-stacks suggests, and the generated
# consumer tests of a run.
NODE_TOOLS = ("spectral", "oasdiff", "schemathesis", "schemathesis", "prism", "prism")
CLI_TOOLS = (
    "spectral",
    "oasdiff",
    "schemathesis",
    "schemathesis",
    "prism-docker",
    "prism-docker",
)
SPRING_TOOLS = (
    "spectral",
    "oasdiff",
    "schemathesis",
    "schemathesis",
    "openapi-request-validator",
    "wiremock",
)
DOTNET_TOOLS = (
    "spectral",
    "oasdiff",
    "schemathesis",
    "schemathesis",
    "Microsoft.OpenApi",
    "prism",
)
GENERATED = {
    "Consumer request validation": ("tests/orders_request.test.js", "OrdersRequest"),
    "Consumer tolerance": ("tests/orders_tolerance.test.js", "OrdersTolerance"),
}
GO_GENERATED = {
    "Consumer request validation": ("tests/orders_request_test.go", "TestRequest"),
    "Consumer tolerance": ("tests/orders_tolerance_test.go", "TestTolerance"),
}


def run_for(stack: str, tools: tuple[str, ...], **changes) -> Run:
    base = Run(
        stack=stack,
        roles=("consumer", "provider"),
        rows=tuple(zip(TYPES, tools, strict=True)),
        baseline_spec="specs/orders.baseline.yaml",
        generated=GO_GENERATED if stack == "go" else GENERATED,
        operations=("GET /orders/{id}",),
    )
    return replace(base, **changes)


RUNS = {
    "node": run_for("node", NODE_TOOLS),
    "cli": run_for("cli", CLI_TOOLS),
    "go": run_for("go", CLI_TOOLS),
    "spring-boot": run_for("spring-boot", SPRING_TOOLS),
    "dotnet": run_for("dotnet", DOTNET_TOOLS),
}


# --- reading a printed section ----------------------------------------------


def section(text: str, start: str) -> list[str]:
    """The lines of the printed section that starts with `start`, header first.
    Sections are separated by one blank line."""
    for block in text.split("\n\n"):
        if block.startswith(start):
            return block.rstrip("\n").splitlines()
    return []


def pre_merge(text: str) -> dict[str, list[str]]:
    """Test type -> the commands printed for it in the pre-merge section."""
    lines = section(text, "pre-merge")[1:]
    found: dict[str, list[str]] = {}
    for line in lines:
        name, _, command = line.partition(": ")
        found.setdefault(name, []).append(command)
    return found


def printed_problems(text: str, run: Run) -> list[str]:
    """Why `text` is not the printing for `run`. Empty when the pre-merge section
    has exactly one line for each row of the final tool table and no other line,
    and no live check line is in it."""
    found = pre_merge(text)
    wanted = [name for name, _ in run.rows]
    problems = [
        f"{name}: {len(found.get(name, []))} lines"
        for name in wanted
        if len(found.get(name, [])) != 1
    ]
    problems += [
        f"{name}: not in the tool table" for name in found if name not in wanted
    ]
    return problems


# --- a run against a real git repo ------------------------------------------


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


@pytest.fixture
def make_repo(tmp_path, monkeypatch):
    """A factory of git repos: the fixture spec and one file for each marker."""
    for name in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    made = []

    def build(*markers: str) -> Path:
        root = tmp_path / f"repo{len(made)}"
        made.append(root)
        shutil.copytree(FIXTURE_REPO, root)
        for marker in markers:
            (root / marker).parent.mkdir(parents=True, exist_ok=True)
            (root / marker).write_text("name: ci\n", encoding="utf-8")
        git(root, "init", "-q")
        git(root, "config", "user.email", "t@example.com")
        git(root, "config", "user.name", "t")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "init")
        return root

    return build


@pytest.fixture
def repo(make_repo):
    """A git repo with the fixture spec and one pipeline file."""
    return make_repo(PIPELINE_FILE)


def run_and_check_tree(
    repo: Path, evaluator: Evaluator, run: Run, tmp_path, capsys
) -> tuple[str, int, str]:
    """Record the tree, run the evaluator, verify the tree. Returns the printed
    text, the verify exit code, and its output."""
    record = tmp_path / "tree-hashes.json"
    assert main(["tree", "record", str(repo), str(record)]) == 0
    text = evaluator(repo, run)
    capsys.readouterr()
    code = main(["tree", "verify", str(repo), str(record), "--allow", AUDIT_LOG])
    return text, code, capsys.readouterr().out


# --- one command for each gating type ---------------------------------------


@pytest.mark.parametrize("stack", RUNS)
def test_each_gating_type_gets_exactly_one_pre_merge_command_and_no_file_is_written(
    stack, repo, tmp_path, capsys
):
    run = RUNS[stack]
    text, code, out = run_and_check_tree(repo, pipeline_section, run, tmp_path, capsys)
    assert printed_problems(text, run) == []
    assert (code, out) == (0, "")


def test_a_skipped_type_gets_no_command_and_the_other_types_keep_theirs():
    run = replace(
        RUNS["node"],
        rows=tuple(r for r in RUNS["node"].rows if r[0] != "Provider fuzzing"),
    )
    text = pipeline_section(FIXTURE_REPO, run)
    assert printed_problems(text, run) == []


# --- independent oracles: the lines of each stack, written by hand ----------

ORACLE = {
    "node": [
        "Spec lint: spectral lint specs/orders.yaml",
        (
            "Breaking-change diff: oasdiff breaking specs/orders.baseline.yaml specs/orders.yaml"
            " --severity-levels oasdiff-severity-levels.txt --fail-on ERR"
        ),
        (
            "Provider conformance: schemathesis run specs/orders.yaml --url <base-url>"
            " --phases examples --checks all --generation-database none"
        ),
        (
            "Provider fuzzing: schemathesis run specs/orders.yaml --url <base-url>"
            " --phases coverage,fuzzing --checks all --seed 42 --generation-database none"
            " --max-examples 50"
        ),
        "Consumer request validation: npm test -- tests/orders_request.test.js",
        "Consumer tolerance: npm test -- tests/orders_tolerance.test.js",
    ],
    "cli": [
        (
            'Spec lint: docker run --rm -v "$PWD:/work:ro" -w /work stoplight/spectral:6.17.1'
            " lint specs/orders.yaml"
        ),
        (
            'Breaking-change diff: docker run --rm -v "$PWD:/work:ro" -w /work'
            " tufin/oasdiff:v1.42.0 breaking specs/orders.baseline.yaml specs/orders.yaml"
            " --severity-levels oasdiff-severity-levels.txt --fail-on ERR"
        ),
        (
            'Provider conformance: docker run --rm -v "$PWD:/work:ro" -w /tmp'
            " schemathesis/schemathesis:4.35.3 run /work/specs/orders.yaml --url <base-url>"
            " --phases examples --checks all --generation-database none"
        ),
        (
            'Provider fuzzing: docker run --rm -v "$PWD:/work:ro" -w /tmp'
            " schemathesis/schemathesis:4.35.3 run /work/specs/orders.yaml --url <base-url>"
            " --phases coverage,fuzzing --checks all --seed 42 --generation-database none"
            " --max-examples 50"
        ),
        "Consumer request validation: no command known for stack cli",
        "Consumer tolerance: no command known for stack cli",
    ],
    "spring-boot": [
        "Spec lint: spectral lint specs/orders.yaml",
        (
            'Breaking-change diff: docker run --rm -v "$PWD:/work:ro" -w /work'
            " tufin/oasdiff:v1.42.0 breaking specs/orders.baseline.yaml specs/orders.yaml"
            " --severity-levels oasdiff-severity-levels.txt --fail-on ERR"
        ),
        (
            "Provider conformance: schemathesis run specs/orders.yaml --url <base-url>"
            " --phases examples --checks all --generation-database none"
        ),
        (
            "Provider fuzzing: schemathesis run specs/orders.yaml --url <base-url>"
            " --phases coverage,fuzzing --checks all --seed 42 --generation-database none"
            " --max-examples 50"
        ),
        "Consumer request validation: mvn -B test -Dtest=OrdersRequest",
        "Consumer tolerance: mvn -B test -Dtest=OrdersTolerance",
    ],
    "dotnet": [
        "Spec lint: spectral lint specs/orders.yaml",
        (
            'Breaking-change diff: docker run --rm -v "$PWD:/work:ro" -w /work'
            " tufin/oasdiff:v1.42.0 breaking specs/orders.baseline.yaml specs/orders.yaml"
            " --severity-levels oasdiff-severity-levels.txt --fail-on ERR"
        ),
        (
            "Provider conformance: schemathesis run specs/orders.yaml --url <base-url>"
            " --phases examples --checks all --generation-database none"
        ),
        (
            "Provider fuzzing: schemathesis run specs/orders.yaml --url <base-url>"
            " --phases coverage,fuzzing --checks all --seed 42 --generation-database none"
            " --max-examples 50"
        ),
        "Consumer request validation: dotnet test --filter FullyQualifiedName~OrdersRequest",
        "Consumer tolerance: dotnet test --filter FullyQualifiedName~OrdersTolerance",
    ],
    "go": [
        (
            'Spec lint: docker run --rm -v "$PWD:/work:ro" -w /work stoplight/spectral:6.17.1'
            " lint specs/orders.yaml"
        ),
        (
            'Breaking-change diff: docker run --rm -v "$PWD:/work:ro" -w /work'
            " tufin/oasdiff:v1.42.0 breaking specs/orders.baseline.yaml specs/orders.yaml"
            " --severity-levels oasdiff-severity-levels.txt --fail-on ERR"
        ),
        (
            'Provider conformance: docker run --rm -v "$PWD:/work:ro" -w /tmp'
            " schemathesis/schemathesis:4.35.3 run /work/specs/orders.yaml --url <base-url>"
            " --phases examples --checks all --generation-database none"
        ),
        (
            'Provider fuzzing: docker run --rm -v "$PWD:/work:ro" -w /tmp'
            " schemathesis/schemathesis:4.35.3 run /work/specs/orders.yaml --url <base-url>"
            " --phases coverage,fuzzing --checks all --seed 42 --generation-database none"
            " --max-examples 50"
        ),
        "Consumer request validation: go test ./tests -run TestRequest",
        "Consumer tolerance: go test ./tests -run TestTolerance",
    ],
}


@pytest.mark.parametrize("stack", ORACLE)
def test_the_commands_of_a_stack_are_the_lines_written_by_hand(stack):
    text = pipeline_section(FIXTURE_REPO, RUNS[stack])
    assert section(text, "pre-merge")[1:] == ORACLE[stack]


# --- a tool that has no command, and a run without the provider role --------


def test_a_confirmed_tool_that_is_not_the_suggested_one_gets_no_invented_command():
    rows = ((TYPES[0], "redocly"), *RUNS["node"].rows[1:])
    text = pipeline_section(FIXTURE_REPO, replace(RUNS["node"], rows=rows))
    assert pre_merge(text)["Spec lint"] == ["no command known for redocly"]


def test_a_consumer_only_run_prints_one_line_for_the_diff_and_says_it_has_no_command():
    run = replace(RUNS["node"], roles=("consumer",))
    text = pipeline_section(FIXTURE_REPO, run)
    assert printed_problems(text, run) == []
    assert pre_merge(text)["Breaking-change diff"] == [
        (
            "no command: the consumer diff filters by the call list, "
            "and no script runs that filter"
        )
    ]


def test_a_stack_with_no_test_command_row_prints_one_line_that_says_so():
    run = RUNS["cli"]
    text = pipeline_section(FIXTURE_REPO, run)
    assert printed_problems(text, run) == []
    assert pre_merge(text)["Consumer tolerance"] == ["no command known for stack cli"]


# --- each value that the run fills in is quoted -----------------------------


def test_a_spec_path_with_a_space_is_one_shell_word():
    run = replace(RUNS["node"], spec="specs/my orders.yaml")
    text = pipeline_section(FIXTURE_REPO, run)
    assert pre_merge(text)["Spec lint"] == ["spectral lint 'specs/my orders.yaml'"]


@pytest.mark.parametrize(
    "spec", ["specs/$(id).yaml", "specs/a`b`.yaml", "specs/{{x}}.yaml"]
)
def test_a_spec_path_that_a_pipeline_expands_stops_the_printing(spec):
    with pytest.raises(ValueError, match="expands"):
        pipeline_section(FIXTURE_REPO, replace(RUNS["node"], spec=spec))


# --- the live provider check ------------------------------------------------

LIVE_ORACLE = [
    "live provider check (runs on a schedule and blocks no merge):",
    "trigger: cron `0 3 * * *` (every day at 03:00 UTC), set in the scheduler of your CI system",
    "set -euo pipefail",
    ': "${CONTRACT_TARGET_URL:?set CONTRACT_TARGET_URL}"',
    ': "${MICROCKS_URL:?set MICROCKS_URL}"',
    ': "${MICROCKS_CLIENT_ID:?set MICROCKS_CLIENT_ID}"',
    ': "${MICROCKS_CLIENT_SECRET:?set MICROCKS_CLIENT_SECRET}"',
    'output="$(mktemp "${TMPDIR:-/tmp}/contract-verify-XXXXXX")"',
    "trap 'rm -f \"$output\"' EXIT",
    'microcks import specs/orders.yaml:true --microcksURL "$MICROCKS_URL" \\',
    '  --keycloakClientId "$MICROCKS_CLIENT_ID" --keycloakClientSecret "$MICROCKS_CLIENT_SECRET"',
    'microcks test Orders:1.4.0 "$CONTRACT_TARGET_URL" OPEN_API_SCHEMA \\',
    '  --microcksURL "$MICROCKS_URL" --waitFor 30sec \\',
    '  --keycloakClientId "$MICROCKS_CLIENT_ID" --keycloakClientSecret "$MICROCKS_CLIENT_SECRET" \\',
    '  --filteredOperations \'["GET /orders/{id}"]\' | tee "$output"',
    'passed="$(sed -n \'s/^[[:space:]]*\\(\\[PASS\\] .*[^[:space:]]\\)[[:space:]]*$/\\1/p\' "$output")"',
    "for operation in 'GET /orders/{id}'; do",
    '  grep -qxF -- "[PASS] $operation" <<<"$passed" || { echo "operation not tested: $operation" >&2; exit 1; }',
    "done",
]


def test_a_run_with_the_consumer_role_prints_the_live_check_with_a_schedule_trigger():
    text = pipeline_section(FIXTURE_REPO, RUNS["node"])
    assert section(text, "live provider check") == LIVE_ORACLE


def test_the_live_check_is_not_in_the_pre_merge_list():
    text = pipeline_section(FIXTURE_REPO, RUNS["node"])
    pre = "\n".join(section(text, "pre-merge"))
    assert "microcks" not in pre.lower()
    assert "live provider check" not in pre.lower()
    assert set(pre_merge(text)) == set(TYPES)


def test_a_provider_only_run_prints_no_live_check():
    text = pipeline_section(FIXTURE_REPO, replace(RUNS["node"], roles=("provider",)))
    assert section(text, "live provider check") == []


def test_a_pinned_spec_given_as_a_url_has_no_local_path_in_the_live_check():
    run = replace(RUNS["node"], pinned_spec="https://example.test/orders/openapi.yaml")
    text = pipeline_section(FIXTURE_REPO, run)
    assert "microcks import <local copy of the pinned spec>:true " in "\n".join(
        section(text, "live provider check")
    )


def test_a_run_with_no_read_operation_prints_the_reason_and_no_command():
    run = replace(RUNS["node"], operations=("POST /orders",))
    text = pipeline_section(FIXTURE_REPO, run)
    assert section(text, "live provider check") == [
        "live provider check (runs on a schedule and blocks no merge):",
        "no scheduled command: no read operation and no named write operation",
    ]


# --- seeded-bad evaluators: each rule must be able to fail ------------------


def prints_a_second_command(target: Path, run: Run) -> str:
    lines = pipeline_section(target, run).splitlines()
    lines.insert(2, lines[1])
    return "\n".join(lines) + "\n"


def prints_a_command_for_a_skipped_type(target: Path, run: Run) -> str:
    text = pipeline_section(target, run)
    return text.replace(
        "\n\n", "\nProvider fuzzing: schemathesis run specs/orders.yaml\n\n", 1
    )


def lists_the_live_check_in_the_pre_merge_section(target: Path, run: Run) -> str:
    text = pipeline_section(target, run)
    return text.replace(
        "\n\n", "\nLive provider check: microcks test Orders:1.4.0\n\n", 1
    )


def edits_a_pipeline_file(target: Path, run: Run) -> str:
    with (target / PIPELINE_FILE).open("a", encoding="utf-8") as handle:
        handle.write("  - run: spectral lint specs/orders.yaml\n")
    return pipeline_section(target, run)


def writes_a_pipeline_file(target: Path, run: Run) -> str:
    (target / ".gitlab-ci.yml").write_text("lint:\n", encoding="utf-8")
    return pipeline_section(target, run)


SKIPPED_RUN = replace(
    RUNS["node"], rows=tuple(r for r in RUNS["node"].rows if r[0] != "Provider fuzzing")
)


@pytest.mark.parametrize(
    ("evaluator", "run"),
    [
        (prints_a_second_command, RUNS["node"]),
        (prints_a_command_for_a_skipped_type, SKIPPED_RUN),
        (lists_the_live_check_in_the_pre_merge_section, SKIPPED_RUN),
    ],
)
def test_a_printing_with_a_second_or_extra_line_fails_the_check(evaluator, run):
    assert printed_problems(evaluator(FIXTURE_REPO, run), run) != []


@pytest.mark.parametrize(
    ("evaluator", "written"),
    [
        (edits_a_pipeline_file, PIPELINE_FILE),
        (writes_a_pipeline_file, ".gitlab-ci.yml"),
    ],
)
def test_a_printing_that_edits_a_pipeline_file_fails_the_tree_check(
    evaluator, written, repo, tmp_path, capsys
):
    _, code, out = run_and_check_tree(repo, evaluator, RUNS["node"], tmp_path, capsys)
    assert code != 0
    assert written in out


# --- X-1 and X-2, phrased for the detected CI platform ----------------------

MARKERS = {
    "GitHub Actions": ".github/workflows/ci.yml",
    "GitLab CI": ".gitlab-ci.yml",
    "Jenkins": "Jenkinsfile",
    "Azure Pipelines": "azure-pipelines.yml",
}
NEUTRAL = "any CI platform"
X1_NAME = "Spec changes only through pull requests"
X2_NAME = "Consumer double and provider test use the same spec version"
# What shows in the trigger line, and in the X-2 line, of each platform.
TRIGGER_SHAPE = {
    "GitHub Actions": r"cron: '0 3 \* \* \*'",
    "GitLab CI": r"cron pattern `0 3 \* \* \*`",
    "Jenkins": r"cron\('H 3 \* \* \*'\)",
    "Azure Pipelines": r'cron: "0 3 \* \* \*"',
    NEUTRAL: r"cron `0 3 \* \* \*`",
}
X2_SHAPE = {
    "GitHub Actions": r"`- run: test v1\.4\.0 = ",
    "GitLab CI": r"under `script:`",
    "Jenkins": r"`sh` step",
    "Azure Pipelines": r"`- script: test v1\.4\.0 = ",
    NEUTRAL: r"step that runs `test v1\.4\.0 = ",
}


def checks(text: str) -> tuple[str, dict[str, list[str]]]:
    """The header of the recommended-checks section, and the lines of each check."""
    lines = section(text, "recommended checks")
    found: dict[str, list[str]] = {}
    for line in lines[1:]:
        found.setdefault(line.partition(" ")[0], []).append(line)
    return (lines or [""])[0], found


def trigger_line(text: str) -> str:
    return next(
        ln for ln in section(text, "live provider check") if ln.startswith("trigger: ")
    )


def platform_problems(text: str, platform: str) -> list[str]:
    """Why `text` does not phrase X-1 and X-2 for `platform`. Empty when the
    header names it, each check has one line that names its checklist item, the
    X-2 line holds the step form of the platform, and the live check trigger holds
    its cron form."""
    header, found = checks(text)
    problems = []
    if header != f"recommended checks for {platform} (block nothing):":
        problems.append(f"header is {header!r}")
    for check, name in (("X-1", X1_NAME), ("X-2", X2_NAME)):
        if len(found.get(check, [])) != 1:
            problems.append(f"{check}: {len(found.get(check, []))} lines")
        elif not found[check][0].startswith(f"{check} ({name}): "):
            problems.append(f"{check} does not name {name!r}")
    if found.get("X-2") and not re.search(X2_SHAPE[platform], found["X-2"][0]):
        problems.append("X-2 line is not in the step form of the platform")
    if not re.search(TRIGGER_SHAPE[platform], trigger_line(text)):
        problems.append("trigger line is not in the cron form of the platform")
    return problems


@pytest.mark.parametrize("platform", MARKERS)
def test_a_detected_platform_gets_x1_x2_and_the_live_trigger_phrased_for_it(
    platform, make_repo
):
    text = pipeline_section(make_repo(MARKERS[platform]), RUNS["node"])
    assert platform_problems(text, platform) == []


def test_no_platform_detected_prints_x1_x2_and_the_trigger_in_neutral_wording(
    make_repo,
):
    text = pipeline_section(make_repo(), RUNS["node"])
    assert platform_problems(text, NEUTRAL) == []


def test_more_than_one_platform_detected_prints_the_neutral_wording(make_repo):
    both = make_repo(MARKERS["GitHub Actions"], MARKERS["GitLab CI"])
    text = pipeline_section(both, RUNS["node"])
    assert platform_problems(text, NEUTRAL) == []


def test_each_platform_has_its_own_wording_for_both_checks(make_repo):
    wording = {
        platform: tuple(
            checks(pipeline_section(make_repo(marker), RUNS["node"]))[1][check][0]
            for check in ("X-1", "X-2")
        )
        for platform, marker in MARKERS.items()
    }
    assert len(set(wording.values())) == len(MARKERS)
    assert len({x1 for x1, _ in wording.values()}) == len(MARKERS)
    assert len({x2 for _, x2 in wording.values()}) == len(MARKERS)


# --- independent oracles for two platforms and the neutral wording ----------

X1_FAILS = "A direct push to the spec then fails."
X2_FAILS = "The job fails when the two versions differ."
ORACLE_CHECKS = {
    "GitHub Actions": [
        "recommended checks for GitHub Actions (block nothing):",
        (
            f"X-1 ({X1_NAME}): Protect the default branch with a rule that requires a pull"
            " request and one approving review. List the OpenAPI file in `CODEOWNERS`,"
            f" with code owner review required. {X1_FAILS}"
        ),
        (
            f"X-2 ({X2_NAME}): Add the step `- run: test v1.4.0 = <provider spec version>`"
            f" to the job that runs the contract tests. {X2_FAILS}"
        ),
    ],
    "GitLab CI": [
        "recommended checks for GitLab CI (block nothing):",
        (
            f"X-1 ({X1_NAME}): Protect the default branch so that no role can push to it,"
            " and require one approval for a merge request. List the OpenAPI file in"
            f" `CODEOWNERS`, with code owner approval required. {X1_FAILS}"
        ),
        (
            f"X-2 ({X2_NAME}): Add the line `- test v1.4.0 = <provider spec version>`"
            f" under `script:` of the job that runs the contract tests. {X2_FAILS}"
        ),
    ],
    NEUTRAL: [
        "recommended checks for any CI platform (block nothing):",
        (
            f"X-1 ({X1_NAME}): Set a rule in your repository host so that the default"
            " branch accepts a change to the OpenAPI file only through a reviewed pull"
            f" request. {X1_FAILS}"
        ),
        (
            f"X-2 ({X2_NAME}): Add a step that runs `test v1.4.0 = <provider spec version>`"
            f" to the job that runs the contract tests. {X2_FAILS}"
        ),
    ],
}
ORACLE_TRIGGER = {
    "GitHub Actions": "trigger: add `- cron: '0 3 * * *'` under `schedule:` in the"
    " `on:` block of the workflow that runs the check. GitHub reads the time as UTC",
    "GitLab CI": "trigger: create a pipeline schedule with the cron pattern"
    " `0 3 * * *`, and run the job only when `$CI_PIPELINE_SOURCE` is `schedule`",
    NEUTRAL: "trigger: cron `0 3 * * *` (every day at 03:00 UTC), set in the"
    " scheduler of your CI system",
}


@pytest.mark.parametrize("platform", ORACLE_CHECKS)
def test_the_checks_and_the_trigger_of_a_platform_are_the_lines_written_by_hand(
    platform, make_repo
):
    markers = (MARKERS[platform],) if platform in MARKERS else ()
    text = pipeline_section(make_repo(*markers), RUNS["node"])
    assert section(text, "recommended checks") == ORACLE_CHECKS[platform]
    assert trigger_line(text) == ORACLE_TRIGGER[platform]


def test_a_run_with_no_consumer_spec_version_keeps_the_placeholder_in_x2(make_repo):
    text = pipeline_section(make_repo(), replace(RUNS["node"], spec_version=None))
    assert (
        "`test <consumer spec version> = <provider spec version>`"
        in checks(text)[1]["X-2"][0]
    )


def test_a_spec_version_that_a_pipeline_expands_stops_the_printing(make_repo):
    with pytest.raises(ValueError, match="expands"):
        pipeline_section(make_repo(), replace(RUNS["node"], spec_version="v$(id)"))


# --- seeded-bad evaluators: the platform wording must be able to fail -------


def leaves_out_x2(target: Path, run: Run) -> str:
    text = pipeline_section(target, run)
    return "\n".join(ln for ln in text.splitlines() if not ln.startswith("X-2")) + "\n"


def prints_the_neutral_trigger_on_a_detected_platform(target: Path, run: Run) -> str:
    text = pipeline_section(target, run)
    return text.replace(trigger_line(text), ORACLE_TRIGGER[NEUTRAL])


def test_wording_for_another_platform_fails_the_check(make_repo):
    gitlab, github = (
        make_repo(MARKERS["GitLab CI"]),
        make_repo(MARKERS["GitHub Actions"]),
    )
    text = pipeline_section(gitlab, RUNS["node"]).replace("GitLab CI", "GitHub Actions")
    assert platform_problems(text, "GitHub Actions") != []
    assert (
        platform_problems(pipeline_section(github, RUNS["node"]), "GitHub Actions")
        == []
    )


@pytest.mark.parametrize(
    "evaluator", [leaves_out_x2, prints_the_neutral_trigger_on_a_detected_platform]
)
def test_a_printing_that_omits_a_check_or_the_platform_trigger_fails_the_check(
    evaluator, make_repo
):
    text = evaluator(make_repo(MARKERS["Jenkins"]), RUNS["node"])
    assert platform_problems(text, "Jenkins") != []
