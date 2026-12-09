"""Tests for scripts/check_code_review_doc_options.py.

Synthetic markdown pins the exact problem list for each documented gap; the
CLI tests pin the exit codes. Order of problems is not part of the contract, so
multi-problem results are compared sorted.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "scripts"))
import check_code_review_doc_options as checker

SCRIPT = REPO_ROOT / "scripts" / "check_code_review_doc_options.py"
CLI_TIMEOUT_SECONDS = 60
REAL_SKILL_DIR = REPO_ROOT / "plugins" / "dev-team" / "skills" / "code-review"
DOC_WITHOUT_OPTIONS_SECTION = (
    Path(__file__).parent
    / "fixtures"
    / "code-review-process.without-options-section.md"
)


def skill_md(*flag_cells: str, after: str = "") -> str:
    """A SKILL.md whose Parse Arguments table has one row per first cell."""
    rows = "\n".join(f"| {cell} | does something |" for cell in flag_cells)
    return (
        "# Skill\n\n## Parse Arguments\n\n"
        f"| Flag | Behavior |\n| --- | --- |\n{rows}\n\n{after}"
    )


def test_skill_flags_reads_first_column_of_parse_arguments_table():
    text = skill_md("`--deep`", "`--agent <name>`", "(no flags)")

    assert checker.skill_flags(text) == {"--deep", "--agent"}


@pytest.mark.parametrize(
    ("cell", "names"),
    [
        (
            "`--static-analysis` / `--no-static-analysis`",
            {"--static-analysis", "--no-static-analysis"},
        ),
        ("`--expand <finding-id>|all`", {"--expand"}),
        ("`--expand <finding-id>\\|all`", {"--expand"}),
    ],
)
def test_skill_flags_parses_flag_cells(cell, names):
    assert checker.skill_flags(skill_md(cell)) == names


def test_skill_flags_ignores_flags_outside_parse_arguments():
    other_table = "## Notes\n\n| Flag | Behavior |\n| --- | --- |\n| `--reset` | x |\n"

    assert checker.skill_flags(skill_md("`--deep`", after=other_table)) == {"--deep"}
    assert checker.skill_flags(other_table + "\n" + skill_md("`--deep`")) == {"--deep"}


def test_skill_env_vars_collects_dev_team_and_pr_gate_tokens_from_every_text():
    skill_markdown_texts = [
        "Set DEV_TEAM_REVIEW_FOCUS=on. Bypass with PR_GATE_BYPASS_REASON.",
        "waves of DEV_TEAM_MAX_PARALLEL_REVIEW_AGENTS, see DEV_TEAM_REVIEW_FOCUS",
        "no variables here, and OTHER_VAR is not a review option",
    ]

    assert checker.skill_env_vars(skill_markdown_texts) == {
        "DEV_TEAM_REVIEW_FOCUS",
        "PR_GATE_BYPASS_REASON",
        "DEV_TEAM_MAX_PARALLEL_REVIEW_AGENTS",
    }


def options_table(
    *rows: str, header: str = "| Option | Default | Use it when |"
) -> str:
    return "\n".join([header, "| --- | --- | --- |", *rows])


def test_doc_options_reads_names_default_and_use_it_when_per_row():
    doc_text = (
        "# Doc\n\n## Options\n\n"
        + options_table(
            "| `--static-analysis` / `--no-static-analysis` | auto | Force it. |",
            "| `DEV_TEAM_REVIEW_FOCUS` | `off` | Hunt removed guards. |",
        )
        + "\n\n## Pipeline\n\n| `--other` | x | y |\n"
    )

    rows = checker.doc_options(doc_text)

    assert [(r.names, r.cells[1:]) for r in rows] == [
        (["--static-analysis", "--no-static-analysis"], ["auto", "Force it."]),
        (["DEV_TEAM_REVIEW_FOCUS"], ["`off`", "Hunt removed guards."]),
    ]


@pytest.mark.parametrize(
    "doc_text",
    [
        "# Doc\n\n## Invocation\n\ntext\n",
        "## Options\n\nprose only, no table\n",
        "## Options\n\n" + options_table(header="| Flag | Behavior | Notes |"),
        "## Pipeline\n\n" + options_table("| `--deep` | off | x. |"),
    ],
)
def test_doc_options_is_none_without_an_options_table(doc_text):
    assert checker.doc_options(doc_text) is None


SKILL = skill_md("`--deep`", "`--pdf`")
SKILL_ENV_TEXT = "Set DEV_TEAM_REVIEW_FOCUS and DEV_TEAM_REVIEW_CONTEXT_PACK."
SKILL_MARKDOWN_TEXTS = [SKILL, SKILL_ENV_TEXT]
ALL_NAMES = [
    "--deep",
    "--pdf",
    "DEV_TEAM_REVIEW_FOCUS",
    "DEV_TEAM_REVIEW_CONTEXT_PACK",
]


def options_row(name: str, default: str = "off", use: str = "Use it for CI.") -> str:
    return f"| `{name}` | {default} | {use} |"


def doc_with_options(*rows: str, prose: str = "", table: bool = True) -> str:
    """A doc whose Options table holds the given rows, then optional prose."""
    options = "## Options\n\n" + options_table(*rows) + "\n\n" if table else ""
    return f"# Doc\n\n{options}## Notes\n\n{prose}\n"


def full_doc(without: str = "", extra_rows: tuple[str, ...] = (), prose: str = ""):
    rows = [options_row(name) for name in ALL_NAMES if name != without]
    return doc_with_options(*rows, *extra_rows, prose=prose)


def run_check(
    doc_text: str,
    skill: str = SKILL,
    skill_markdown_texts: list[str] = SKILL_MARKDOWN_TEXTS,
):
    return checker.check(skill, skill_markdown_texts, doc_text)


def test_matching_skill_and_doc_have_no_problems():
    assert run_check(full_doc()) == []


@pytest.mark.parametrize(
    ("doc_text", "expected"),
    [
        (full_doc(without="--pdf"), ["missing: --pdf"]),
        (
            full_doc(without="DEV_TEAM_REVIEW_CONTEXT_PACK"),
            ["missing: DEV_TEAM_REVIEW_CONTEXT_PACK"],
        ),
        (full_doc(extra_rows=(options_row("--old-flag"),)), ["stale: --old-flag"]),
        (
            full_doc(extra_rows=(options_row("DEV_TEAM_GONE"),)),
            ["stale: DEV_TEAM_GONE"],
        ),
        (full_doc(extra_rows=(options_row("--deep"),)), []),
        (
            full_doc().replace("## Options", "## Choices"),
            ["no options table", *(f"missing: {name}" for name in sorted(ALL_NAMES))],
        ),
    ],
    ids=[
        "no-row-for-flag",
        "no-row-for-env-var",
        "row-for-unknown-flag",
        "row-for-unknown-env-var",
        "duplicate-rows-tolerated",
        "no-options-section",
    ],
)
def test_gap_between_skill_and_doc_is_reported_by_name(doc_text, expected):
    assert sorted(run_check(doc_text)) == sorted(expected)


def doc_with_deep_row(deep_row: str) -> str:
    other_rows = [options_row(name) for name in ALL_NAMES if name != "--deep"]
    return doc_with_options(deep_row, *other_rows)


@pytest.mark.parametrize(
    ("deep_row", "expected"),
    [
        ("| `--deep` |  | Use it for CI. |", ["empty default: --deep"]),
        ("| `--deep` | off |  |", ["empty use-it-when: --deep"]),
        ("| `--deep` | n/a | Use it for CI. |", ["placeholder default: --deep"]),
        ("| `--deep` | TBD | Use it for CI. |", ["placeholder default: --deep"]),
        ("| `--deep` | off | - |", ["placeholder use-it-when: --deep"]),
        ("| `--deep` | off | TODO |", ["placeholder use-it-when: --deep"]),
        (
            "| `--deep` | off | Use it for CI. It is slow. Skip it locally. |",
            ["use-it-when too long: --deep"],
        ),
        ("| `--deep` | off |", ["malformed row: --deep"]),
        ("| `--deep` | off | Use it. | extra |", ["malformed row: --deep"]),
        (
            "| deep | off | Use it for CI. |",
            ["malformed row: deep", "missing: --deep"],
        ),
        (
            "| `--deep` | off | Use it for CI, e.g. in a pipeline. It is slow. |",
            [],
        ),
        ("| `--deep` | off | Use it for v1.2 builds! Is it slow? |", []),
        (
            "| `--deep` | off | Use it for CI. `--pdf` also helps. Skip it locally. |",
            ["use-it-when too long: --deep"],
        ),
        (
            "| `--deep` | off | Use it for CI. (Slow on big repos). Skip it locally. |",
            ["use-it-when too long: --deep"],
        ),
    ],
    ids=[
        "blank-default",
        "blank-use-it-when",
        "placeholder-default-n/a",
        "placeholder-default-tbd-any-case",
        "placeholder-use-it-when-dash",
        "placeholder-use-it-when-todo",
        "three-sentence-use-it-when",
        "two-cell-row",
        "four-cell-row",
        "row-with-no-option-name",
        "two-sentences-with-eg",
        "two-sentences-with-version-number",
        "three-sentences-second-starts-with-code-span",
        "three-sentences-second-starts-with-parenthesis",
    ],
)
def test_row_quality_problem_is_reported_by_option(deep_row, expected):
    assert sorted(run_check(doc_with_deep_row(deep_row))) == sorted(expected)


@pytest.mark.parametrize(
    ("prose", "expected"),
    [
        ("Run `/code-review --old-flag` to try it.", ["stale-prose: --old-flag"]),
        (
            "```\n/code-review --deep --old-flag  # note\n```",
            ["stale-prose: --old-flag"],
        ),
        (
            "Run `/code-review --old-flag` or `/code-review --old-flag`.",
            ["stale-prose: --old-flag"],
        ),
        ("Set DEV_TEAM_GONE=on first.", ["stale-prose: DEV_TEAM_GONE"]),
        ("Set PR_GATE_GONE first.", ["stale-prose: PR_GATE_GONE"]),
        ("`/code-review --deep` and `DEV_TEAM_REVIEW_FOCUS` are real.", []),
        ("`DEV_TEAM_TELEMETRY` does not gate this log.", []),
        ("Compare with `git diff --name-only` first.", []),
        ("```\ngit commit --no-verify\n```", []),
        ("Run `claude --old-flag` then `/review-agent --other`.", []),
        ("Run `/code-reviewer --other` first.", []),
        ("Run `/review --old-flag` to try it.", ["stale-prose: --old-flag"]),
    ],
    ids=[
        "flag-in-inline-invocation",
        "flag-in-fenced-invocation",
        "stale-flag-reported-once",
        "unknown-dev-team-var",
        "unknown-pr-gate-var",
        "real-names-not-stale",
        "allowlisted-var",
        "tool-flag-in-code-span",
        "tool-flag-in-fence",
        "flag-of-another-command",
        "flag-of-command-sharing-a-prefix",
        "flag-in-alias-invocation",
    ],
)
def test_stale_prose_is_found_only_in_code_review_invocations_and_env_tokens(
    prose, expected
):
    assert run_check(full_doc(prose=prose)) == expected


def test_stale_row_is_not_reported_again_as_stale_prose():
    stale_rows = (options_row("--old-flag"), options_row("DEV_TEAM_GONE"))
    prose = "Run `/code-review --old-flag`; DEV_TEAM_GONE=on."

    problems = run_check(full_doc(extra_rows=stale_rows, prose=prose))

    assert sorted(problems) == ["stale: --old-flag", "stale: DEV_TEAM_GONE"]


ENV_NAMES = [name for name in ALL_NAMES if not name.startswith("--")]
FLAG_NAMES = [name for name in ALL_NAMES if name.startswith("--")]
NO_PARSE_TABLE = "# Skill\n\nNo argument table here. `--deep` is mentioned in prose.\n"


def test_skill_without_parse_arguments_table_fails_instead_of_passing():
    env_only_doc = doc_with_options(*(options_row(name) for name in ENV_NAMES))

    assert run_check(env_only_doc, skill=NO_PARSE_TABLE) == ["no skill options table"]


def test_skill_without_parse_arguments_table_marks_each_flag_row_stale():
    problems = run_check(full_doc(), skill=NO_PARSE_TABLE)

    assert sorted(problems) == sorted(
        ["no skill options table", "stale: --deep", "stale: --pdf"]
    )


def test_skill_markdown_naming_no_env_var_fails_instead_of_passing():
    flag_only_doc = doc_with_options(*(options_row(name) for name in FLAG_NAMES))

    assert run_check(flag_only_doc, skill_markdown_texts=["nothing to see"]) == [
        "no skill env vars"
    ]


def test_skill_markdown_naming_no_env_var_marks_each_env_var_row_stale():
    problems = run_check(
        full_doc(), skill=SKILL, skill_markdown_texts=["nothing to see"]
    )

    assert sorted(problems) == sorted(
        ["no skill env vars"] + [f"stale: {name}" for name in ENV_NAMES]
    )


def test_bare_pipe_row_in_the_doc_options_table_is_reported_as_malformed():
    rows = [options_row(name) for name in ALL_NAMES] + ["|"]

    assert run_check(doc_with_options(*rows)) == ["malformed row: "]


def test_bare_pipe_row_in_the_skill_parse_arguments_table_is_not_an_option():
    skill = skill_md("`--deep`", "`--pdf`", after="")
    skill = skill.replace("| --- | --- |\n", "| --- | --- |\n|\n", 1)

    assert run_check(doc_with_options(*map(options_row, ALL_NAMES)), skill=skill) == []


def test_every_gap_is_listed_in_one_run():
    rows = [options_row(name) for name in ALL_NAMES if name != "--pdf"]
    stale = options_row("--old-flag")

    problems = run_check(doc_with_options(*rows, stale))

    assert sorted(problems) == ["missing: --pdf", "stale: --old-flag"]


@pytest.mark.parametrize(
    ("cell", "names"),
    [
        (
            "`--static-analysis` / `--no-static-analysis`",
            ["--static-analysis", "--no-static-analysis"],
        ),
        ("`--expand <finding-id>|all`", ["--expand"]),
    ],
)
def test_flag_cells_match_a_doc_row_for_exactly_their_names(cell, names):
    skill = skill_md(cell)
    env_row = options_row("DEV_TEAM_REVIEW_FOCUS")
    pair_row = f"| {' / '.join(f'`{n}`' for n in names)} | off | Use it for CI. |"

    problems = checker.check(
        skill, ["DEV_TEAM_REVIEW_FOCUS"], doc_with_options(pair_row, env_row)
    )

    assert problems == []


def test_env_var_named_only_in_a_reference_file_is_an_option():
    references_text = "# Refs\n\nOnly here: DEV_TEAM_REVIEW_FOCUS.\n"
    rows = [options_row("--deep"), options_row("--pdf")]

    problems = checker.check(SKILL, [references_text], doc_with_options(*rows))

    assert problems == ["missing: DEV_TEAM_REVIEW_FOCUS"]


def test_flag_in_another_skill_table_is_not_an_option():
    skill = skill_md("`--deep`", after="## Notes\n\n| `--reset` | x |\n")
    rows = [options_row("--deep"), *(options_row(name) for name in ENV_NAMES)]

    assert checker.check(skill, SKILL_MARKDOWN_TEXTS, doc_with_options(*rows)) == []


def write_skill_dir(root: Path) -> Path:
    """A skill dir whose env var is named only in a nested reference file."""
    skill_dir = root / "skill"
    (skill_dir / "references" / "deep").mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(skill_md("`--deep`", "`--pdf`"))
    (skill_dir / "references" / "deep" / "notes.md").write_text(
        "Reads DEV_TEAM_REVIEW_FOCUS.\n"
    )
    return skill_dir


def run_cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        check=False,
        text=True,
        cwd=cwd,
        timeout=CLI_TIMEOUT_SECONDS,
    )


def test_cli_exits_0_with_no_problem_for_overridden_relative_paths(tmp_path):
    write_skill_dir(tmp_path)
    rows = (options_row(name) for name in ("--deep", "--pdf", "DEV_TEAM_REVIEW_FOCUS"))
    (tmp_path / "doc.md").write_text(doc_with_options(*rows))

    result = run_cli("--skill-dir", "skill", "--doc", "doc.md", cwd=tmp_path)

    assert (result.returncode, result.stdout) == (0, "")


def test_cli_exits_1_and_prints_each_problem_when_the_doc_lacks_a_row(tmp_path):
    skill_dir = write_skill_dir(tmp_path)
    doc_path = tmp_path / "doc.md"
    doc_path.write_text(
        doc_with_options(options_row("--deep"), options_row("--old-flag"))
    )

    result = run_cli("--skill-dir", str(skill_dir), "--doc", str(doc_path))

    assert result.returncode == 1
    assert sorted(result.stdout.splitlines()) == [
        "missing: --pdf",
        "missing: DEV_TEAM_REVIEW_FOCUS",
        "stale: --old-flag",
    ]


@pytest.mark.parametrize("missing", ["doc", "SKILL.md"])
def test_cli_exits_2_naming_the_missing_input_file(tmp_path, missing):
    skill_dir = write_skill_dir(tmp_path)
    doc_path = tmp_path / "doc.md"
    doc_path.write_text(doc_with_options(options_row("--deep")))
    absent = doc_path if missing == "doc" else skill_dir / "SKILL.md"
    absent.unlink()

    result = run_cli("--skill-dir", str(skill_dir), "--doc", str(doc_path))

    assert result.returncode == 2
    assert result.stderr.strip() == f"error: file not found: {absent}"
    assert result.stdout == ""


def test_pre_change_doc_fails():
    """Fail-on-purpose gate: the doc as it was before the Options section.

    Depends on the real SKILL.md still having a `--slice` flag row, a `--pdf`
    flag row, and naming DEV_TEAM_REVIEW_CONTEXT_PACK.
    """
    result = run_cli(
        "--skill-dir", str(REAL_SKILL_DIR), "--doc", str(DOC_WITHOUT_OPTIONS_SECTION)
    )

    assert result.returncode == 1
    problems = result.stdout.splitlines()
    for expected in (
        "missing: --slice",
        "missing: --pdf",
        "missing: DEV_TEAM_REVIEW_CONTEXT_PACK",
    ):
        assert expected in problems


def test_pipe_inside_a_code_span_does_not_split_an_options_cell():
    doc_text = "## Options\n\n" + options_table(
        "| `--expand` | off | Pass `<id>|all` here. |"
    )

    (parsed,) = checker.doc_options(doc_text)

    assert (parsed.malformed, parsed.cells[2]) == (False, "Pass `<id>|all` here.")


def test_heading_inside_a_fenced_block_does_not_end_the_options_section():
    doc_text = "## Options\n\n```\n## not a heading\n```\n\n" + options_table(
        options_row("--deep")
    )

    assert [r.names for r in checker.doc_options(doc_text)] == [["--deep"]]


def test_real_files_have_no_problems(capsys):
    """The gate: the shipped doc lists every option the shipped skill has."""
    exit_code = checker.main([])

    problems = capsys.readouterr().out.splitlines()
    assert (exit_code, problems) == (0, []), "\n".join(problems)
