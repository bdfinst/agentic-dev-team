"""The baseline of the REST provider diff: `scripts/diff_baseline.py`.

The pure selection function runs on literal `(tag, holds_spec)` pairs. The script
runs against real git repositories that a fixture builds with explicit tag
commits, fixed identities, and fixed dates. The printed commands are never run
by the script; one test runs the printed extract command to show that it writes
the baseline copy.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from contract_testing_git_fixture import isolate_git_env
from skill_doc_helpers import CONTRACT_TESTING_SCRIPTS_DIR, h2_section, table_rows

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

from diff_baseline import Selection, Status, select_baseline

SCRIPT = CONTRACT_TESTING_SCRIPTS_DIR / "diff_baseline.py"
SPEC = "openapi.json"
DIFF_TEMPLATE = "oasdiff breaking <baseline-spec> <spec> --fail-on ERR"
BASELINE_WORD = "<baseline-spec>"
VALID_SPEC = '{"openapi": "3.0.3", "info": {"title": "%s"}}'

GIT_IDENTITY = {
    "GIT_AUTHOR_NAME": "Fixture",
    "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
    "GIT_COMMITTER_NAME": "Fixture",
    "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}


@pytest.fixture(autouse=True)
def _isolated_git(monkeypatch):
    isolate_git_env(monkeypatch)


def _git(repo: Path, *args: str, when: str = "2026-01-01T00:00:00+0000") -> None:
    env = {
        **os.environ,
        **GIT_IDENTITY,
        "GIT_AUTHOR_DATE": when,
        "GIT_COMMITTER_DATE": when,
    }
    subprocess.run(
        ["git", "-C", str(repo), *args], check=True, env=env, capture_output=True
    )


def build_repo(root: Path, releases: list[tuple[str, str | None]]) -> Path:
    """A repository with one commit and one tag for each `(tag, spec_text)`.
    `spec_text` of `None` leaves the spec out of that commit. A tag whose name
    ends in `!` becomes annotated, and the `!` is dropped."""
    repo = root / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "Fixture")
    _git(repo, "config", "user.email", "fixture@example.invalid")
    for index, (tag, spec_text) in enumerate(releases, start=1):
        (repo / SPEC).unlink(missing_ok=True)
        if spec_text is not None:
            (repo / SPEC).write_text(spec_text)
        (repo / "marker.txt").write_text(f"commit {index}\n")
        when = f"2026-01-{index:02d}T00:00:00+0000"
        _git(repo, "add", "-A", when=when)
        _git(repo, "commit", "-q", "-m", f"release {tag}", when=when)
        if tag.endswith("!"):
            _git(repo, "tag", "-a", "-m", tag, tag[:-1], when=when)
        else:
            _git(repo, "tag", tag, when=when)
    return repo


def run_script(
    repo: Path | str, *extra: str, spec: str = SPEC
) -> tuple[int, dict | None, str]:
    done = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--repo",
            str(repo),
            "--spec",
            spec,
            "--diff-command",
            DIFF_TEMPLATE,
            *extra,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    report = json.loads(done.stdout) if done.stdout else None
    return done.returncode, report, done.stderr


@pytest.fixture
def two_holders_and_a_newer_gap(tmp_path: Path) -> Path:
    return build_repo(
        tmp_path,
        [
            ("v1.0", VALID_SPEC % "one-zero"),
            ("v1.1", VALID_SPEC % "one-one"),
            ("v1.2", None),
        ],
    )


# --- pure selection -------------------------------------------------------


@pytest.mark.parametrize(
    ("pairs", "expected"),
    [
        pytest.param(
            [("v1.0", True), ("v1.1", True), ("v1.2", False)],
            "v1.1",
            id="newer-tag-without-spec",
        ),
        pytest.param(
            [("v1.9", True), ("v1.10", True)], "v1.10", id="numeric-not-string-order"
        ),
        pytest.param(
            [("v1.10", True), ("v1.9", True)], "v1.10", id="input-order-irrelevant"
        ),
        pytest.param(
            [("v1.0.9", True), ("v1.1", True)], "v1.1", id="patch-below-minor"
        ),
        pytest.param([("1.2", True), ("v1.1", True)], "1.2", id="v-prefix-optional"),
        pytest.param(
            [("v2.0", True), ("v2.0.0", True), ("v1.9", True)],
            "v2.0.0",
            id="zero-padding-tie",
        ),
        pytest.param(
            [("latest", True), ("v1.0", True)], "v1.0", id="non-version-ignored"
        ),
        pytest.param(
            [("v3.0.0-rc1", True), ("v2.9", True)], "v2.9", id="prerelease-ignored"
        ),
        pytest.param(
            [("20240101", True), ("v1.0", True)], "v1.0", id="date-tag-ignored"
        ),
    ],
)
def test_highest_version_tag_that_holds_the_spec_is_selected(pairs, expected):
    assert select_baseline(pairs) == Selection(Status.SELECTED, expected)


@pytest.mark.parametrize(
    ("pairs", "override", "expected"),
    [
        ([("v1.0", True), ("v1.1", True)], "v1.0", Selection(Status.OVERRIDE, "v1.0")),
        (
            [("v1.0", True), ("release-7", True)],
            "release-7",
            Selection(Status.OVERRIDE, "release-7"),
        ),
        (
            [("v1.0", True), ("v1.1", True)],
            "v9.9",
            Selection(Status.OVERRIDE_NOT_FOUND, None),
        ),
        ([], "v1.0", Selection(Status.OVERRIDE_NOT_FOUND, None)),
        (
            [("v1.0", True), ("v1.1", False)],
            "v1.1",
            Selection(Status.OVERRIDE_LACKS_SPEC, "v1.1"),
        ),
        (
            [("v1.0", False), ("v1.1", False)],
            None,
            Selection(Status.NONE_CONTAIN, None),
        ),
        ([("latest", True)], None, Selection(Status.NO_VERSION_TAG, None)),
        (
            [("v1.0", False), ("release-2024", True)],
            None,
            Selection(Status.NO_VERSION_TAG, None),
        ),
        ([], None, Selection(Status.NO_TAGS, None)),
    ],
)
def test_override_and_empty_outcomes_never_fall_back(pairs, override, expected):
    assert select_baseline(pairs, override) == expected


# --- script, against real git repositories -------------------------------


def test_baseline_is_the_highest_version_tag_holding_the_spec(
    two_holders_and_a_newer_gap, tmp_path
):
    repo = two_holders_and_a_newer_gap

    code, report, _ = run_script(repo)

    assert (code, report["status"], report["tag"]) == (0, "selected", "v1.1")
    assert report["baselineSpec"] == "baseline-openapi.json"
    assert report["diffCommand"] == (
        f"oasdiff breaking baseline-openapi.json {repo}/openapi.json --fail-on ERR"
    )
    out = tmp_path / "out"
    out.mkdir()
    subprocess.run(["sh", "-c", report["extractCommand"]], cwd=out, check=True)
    assert (out / "baseline-openapi.json").read_text() == VALID_SPEC % "one-one"


def test_numeric_order_and_annotated_tags(tmp_path):
    repo = build_repo(
        tmp_path,
        [
            ("v1.9", VALID_SPEC % "nine"),
            ("v1.10!", VALID_SPEC % "ten"),
            ("v1.8", VALID_SPEC % "eight"),
        ],
    )

    code, report, _ = run_script(repo)

    assert (code, report["tag"]) == (0, "v1.10")


def test_baseline_flag_overrides_the_version_order(two_holders_and_a_newer_gap):
    code, report, _ = run_script(two_holders_and_a_newer_gap, "--baseline", "v1.0")

    assert (code, report["status"], report["tag"]) == (0, "override", "v1.0")
    assert "refs/tags/v1.0:openapi.json" in report["extractCommand"]


def test_missing_override_tag_stops_with_no_command_and_no_fallback(
    two_holders_and_a_newer_gap,
):
    code, report, _ = run_script(two_holders_and_a_newer_gap, "--baseline", "v9.9")

    assert code == 1
    assert report["status"] == "override-not-found"
    assert "not found" in report["message"] and "v9.9" in report["message"]
    assert "--baseline" in report["message"]
    assert (report["tag"], report["diffCommand"], report["extractCommand"]) == (
        None,
        None,
        None,
    )


def test_override_tag_without_the_spec_stops(two_holders_and_a_newer_gap):
    code, report, _ = run_script(two_holders_and_a_newer_gap, "--baseline", "v1.2")

    assert (code, report["status"], report["diffCommand"]) == (
        1,
        "override-lacks-spec",
        None,
    )


def test_no_tag_holds_the_spec_prints_the_command_with_a_placeholder(tmp_path):
    repo = build_repo(tmp_path, [("v1.0", None), ("v1.1", None)])

    code, report, _ = run_script(repo)

    assert (code, report["status"], report["tag"]) == (0, "none-contain-spec", None)
    assert "no tag contains" in report["message"]
    assert report["diffCommand"] == (
        f"oasdiff breaking <baseline-spec> {repo}/openapi.json --fail-on ERR"
    )
    assert report["extractCommand"] is None


@pytest.mark.parametrize(
    ("clone_flags", "fetch_flags"),
    [
        pytest.param(["--depth", "1"], "--tags --unshallow", id="shallow"),
        pytest.param([], "--tags", id="complete-without-tags"),
    ],
)
def test_clone_without_tags_names_the_fetch_command_and_does_not_fall_back(
    tmp_path, clone_flags, fetch_flags
):
    source = build_repo(
        tmp_path, [("v1.0", VALID_SPEC % "a"), ("v1.1", VALID_SPEC % "b")]
    )
    clone = tmp_path / "clone"
    subprocess.run(
        [
            "git",
            "clone",
            "-q",
            "--no-tags",
            *clone_flags,
            f"file://{source}",
            str(clone),
        ],
        check=True,
        capture_output=True,
        env={**os.environ, **GIT_IDENTITY},
    )

    code, report, _ = run_script(clone)

    assert (code, report["status"], report["tag"]) == (0, "tags-unavailable", None)
    assert "unavailable" in report["message"]
    assert report["fetchCommand"] == f"git -C {clone} fetch {fetch_flags}"
    assert report["diffCommand"].startswith("oasdiff breaking <baseline-spec> ")
    assert report["extractCommand"] is None


@pytest.mark.parametrize(
    ("spec_text", "cause_part"),
    [
        pytest.param('{"openapi": ', "Expecting", id="truncated-json"),
        pytest.param("[1, 2]", "not a JSON object", id="json-array"),
        pytest.param("  \n", "empty", id="blank"),
    ],
)
def test_unparsable_baseline_spec_stops_with_the_cause_and_the_next_command(
    tmp_path, spec_text, cause_part
):
    repo = build_repo(tmp_path, [("v1.0", VALID_SPEC % "good"), ("v1.1", spec_text)])

    code, report, _ = run_script(repo)

    assert (code, report["status"], report["tag"]) == (1, "baseline-unparsable", "v1.1")
    assert cause_part in report["cause"]
    assert report["nextCommand"] == (
        f"git -C {repo} cat-file blob refs/tags/v1.1:openapi.json"
    )
    assert "v1.1" in report["message"]
    assert (report["diffCommand"], report["extractCommand"]) == (None, None)


def test_yaml_baseline_is_checked_for_text_only(tmp_path):
    repo = build_repo(tmp_path, [("v1.0", None)])
    (repo / "api.yaml").write_text("openapi: [unclosed\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "yaml")
    _git(repo, "tag", "v1.1")
    (repo / "api.yaml").write_text("\n")
    _git(repo, "commit", "-q", "-a", "-m", "blank")
    _git(repo, "tag", "v1.2")

    code, report, _ = run_script(repo, "--baseline", "v1.1", spec="api.yaml")
    assert (code, report["status"]) == (0, "override")

    code, report, _ = run_script(repo, "--baseline", "v1.2", spec="api.yaml")
    assert (code, report["status"], report["cause"]) == (
        1,
        "baseline-unparsable",
        "the baseline spec is empty",
    )


def test_spec_path_with_a_space_is_one_shell_word(tmp_path):
    repo = build_repo(tmp_path, [("v1.0", None)])
    (repo / "my spec.json").write_text(VALID_SPEC % "spaced")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "spaced")
    _git(repo, "tag", "v1.1")

    code, report, _ = run_script(repo, spec="my spec.json")

    assert code == 0
    assert (
        "'refs/tags/v1.1:my spec.json' > 'baseline-my spec.json'"
        in report["extractCommand"]
    )


@pytest.mark.parametrize(
    ("extra", "spec", "repo_suffix"),
    [
        pytest.param(["--baseline", "v1.0$(id)"], SPEC, "", id="override-substitution"),
        pytest.param(["--baseline", "v1.0`id`"], SPEC, "", id="override-backtick"),
        pytest.param([], "open`id`api.json", "", id="spec-backtick"),
        pytest.param([], "api\x07.json", "", id="spec-control-character"),
        pytest.param(
            ["--baseline-out", "out${HOME}.json"], SPEC, "", id="out-expansion"
        ),
        pytest.param([], SPEC, "$x", id="repo-expansion"),
        pytest.param([], "../openapi.json", "", id="spec-outside-repository"),
        pytest.param([], "/etc/openapi.json", "", id="spec-absolute"),
    ],
)
def test_unsafe_values_exit_2_and_print_nothing(
    two_holders_and_a_newer_gap, extra, spec, repo_suffix
):
    repo = f"{two_holders_and_a_newer_gap}{repo_suffix}"
    done = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--repo",
            repo,
            "--spec",
            spec,
            "--diff-command",
            DIFF_TEMPLATE,
            *extra,
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert (done.returncode, done.stdout) == (2, "")
    assert "diff_baseline.py:" in done.stderr


def test_directory_that_is_not_a_repository_exits_2(tmp_path):
    code, report, stderr = run_script(tmp_path)

    assert (code, report) == (2, None)
    assert "git tag failed" in stderr


def _tag_at(repo: Path, name: str, rev: str) -> None:
    """A lightweight tag with any name that git accepts, as `git tag` refuses some."""
    commit = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", f"{rev}^{{commit}}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    _git(repo, "update-ref", f"refs/tags/{name}", commit)


def test_tags_that_hold_the_spec_without_a_version_name_get_their_own_status(tmp_path):
    repo = build_repo(
        tmp_path,
        [
            ("latest", VALID_SPEC % "a"),
            ("release-2024", VALID_SPEC % "b"),
            ("v1", VALID_SPEC % "c"),
        ],
    )

    code, report, _ = run_script(repo)

    assert (code, report["status"], report["tag"]) == (0, "no-version-tag", None)
    assert "no tag contains" not in report["message"]
    assert "version" in report["message"] and "--baseline" in report["message"]
    assert report["diffCommand"].startswith("oasdiff breaking <baseline-spec> ")


def test_tag_names_split_on_newlines_only(tmp_path):
    repo = build_repo(tmp_path, [("v1.0", VALID_SPEC % "a"), ("v1.2", None)])
    _tag_at(repo, "v1.5\u2028x", "v1.2")

    code, selected, _ = run_script(repo)
    phantom_code, phantom, _ = run_script(repo, "--baseline", "v1.5")

    assert (code, selected["tag"]) == (0, "v1.0")
    assert (phantom_code, phantom["status"]) == (1, "override-not-found")


def test_spec_path_that_holds_the_word_blob_is_not_taken_for_a_blob(tmp_path):
    repo = build_repo(tmp_path, [("v1.0", None)])

    code, report, _ = run_script(repo, spec="a blob b.json")

    assert (code, report["status"]) == (0, "none-contain-spec")


def test_tag_named_like_a_pseudo_ref_is_read_as_the_tag(tmp_path):
    repo = build_repo(tmp_path, [("v1.0", VALID_SPEC % "a"), ("v1.1", None)])
    _tag_at(repo, "HEAD", "v1.0")

    code, report, _ = run_script(repo, "--baseline", "HEAD")

    assert (code, report["status"], report["tag"]) == (0, "override", "HEAD")
    assert "refs/tags/HEAD:openapi.json" in report["extractCommand"]


def test_tag_that_begins_with_a_dash_is_never_an_option(tmp_path):
    repo = build_repo(tmp_path, [("v1.0", VALID_SPEC % "a"), ("v1.1", None)])
    _tag_at(repo, "-x", "v1.0")

    code, report, stderr = run_script(repo, "--baseline=-x")

    assert (code, report["status"]) == (0, "override"), stderr
    out = tmp_path / "out"
    out.mkdir()
    subprocess.run(["sh", "-c", report["extractCommand"]], cwd=out, check=True)
    assert (out / "baseline-openapi.json").read_text() == VALID_SPEC % "a"


def test_repo_inside_a_subdirectory_exits_2_and_says_to_use_the_root(
    two_holders_and_a_newer_gap,
):
    inside = two_holders_and_a_newer_gap / "api"
    inside.mkdir()

    code, report, stderr = run_script(inside)

    assert (code, report) == (2, None)
    assert "repository root" in stderr


@pytest.mark.parametrize("spec", ["./openapi.json", "docs/../openapi.json"])
def test_spec_path_is_normalized_once_and_used_everywhere(
    two_holders_and_a_newer_gap, spec
):
    repo = two_holders_and_a_newer_gap

    code, report, _ = run_script(repo, spec=spec)

    assert (code, report["tag"]) == (0, "v1.1")
    assert report["extractCommand"].endswith(
        "refs/tags/v1.1:openapi.json > baseline-openapi.json"
    )
    assert f"{repo}/openapi.json" in report["diffCommand"]


def test_baseline_copy_that_would_overwrite_the_working_spec_exits_2(
    two_holders_and_a_newer_gap,
):
    repo = two_holders_and_a_newer_gap

    code, report, stderr = run_script(
        repo, "--baseline-out", f"{repo}/docs/../openapi.json"
    )

    assert (code, report) == (2, None)
    assert "working spec" in stderr


def _run_flags(repo: Path, *flags: str) -> subprocess.CompletedProcess[str]:
    """The script run in `repo` with `flags` as given, so `--spec=-x` stays one
    argument that argparse cannot take for an option."""
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--diff-command", DIFF_TEMPLATE, *flags],
        capture_output=True,
        text=True,
        check=False,
        cwd=repo,
    )


@pytest.mark.parametrize(
    "flags",
    [
        pytest.param(["--spec=--help"], id="spec"),
        pytest.param(["--spec=openapi.json", "--baseline-out=--help"], id="out"),
        pytest.param(["--spec=openapi.json", "--repo=-r"], id="repo"),
    ],
)
def test_path_that_begins_with_a_dash_would_be_an_option_of_the_diff_tool(
    two_holders_and_a_newer_gap, flags
):
    done = _run_flags(two_holders_and_a_newer_gap, *flags)

    assert (done.returncode, done.stdout) == (2, "")
    assert "begins with" in done.stderr


@pytest.mark.parametrize("spec", ["", ".", "a/.."])
def test_spec_path_that_is_the_repository_itself_exits_2(
    two_holders_and_a_newer_gap, spec
):
    done = _run_flags(two_holders_and_a_newer_gap, f"--spec={spec}")

    assert (done.returncode, done.stdout) == (2, "")
    assert "file inside the repository" in done.stderr


@pytest.mark.parametrize(
    "flags",
    [
        pytest.param([f"--spec=;id;{BASELINE_WORD}"], id="spec-holds-baseline"),
        pytest.param(["--baseline-out=x<spec>y"], id="out-holds-spec"),
    ],
)
def test_value_that_holds_a_placeholder_cannot_break_the_quoting(
    two_holders_and_a_newer_gap, flags
):
    done = _run_flags(two_holders_and_a_newer_gap, "--spec=openapi.json", *flags)

    assert (done.returncode, done.stdout) == (2, "")
    assert "placeholder" in done.stderr


def test_baseline_copy_that_is_another_name_of_the_working_spec_exits_2(
    two_holders_and_a_newer_gap, tmp_path
):
    repo = two_holders_and_a_newer_gap
    alias = tmp_path / "alias.json"
    (repo / SPEC).write_text(VALID_SPEC % "working")
    os.link(repo / SPEC, alias)

    code, report, stderr = run_script(repo, "--baseline-out", str(alias))

    assert (code, report) == (2, None)
    assert "working spec" in stderr


def test_baseline_copy_that_is_a_symbolic_link_exits_2(
    two_holders_and_a_newer_gap, tmp_path
):
    repo = two_holders_and_a_newer_gap
    target = tmp_path / "victim.txt"
    target.write_text("keep")
    link = tmp_path / "baseline.json"
    link.symlink_to(target)

    code, report, stderr = run_script(repo, "--baseline-out", str(link))

    assert (code, report) == (2, None)
    assert "symbolic link" in stderr
    assert target.read_text() == "keep"


@pytest.mark.parametrize(
    "template",
    [
        pytest.param('oasdiff breaking "<baseline-spec>" <spec>', id="double"),
        pytest.param("oasdiff breaking <baseline-spec> '<spec>'", id="single"),
        pytest.param("sh -c 'cd . && oasdiff breaking <spec>'", id="nested-single"),
        pytest.param(
            'sh -c "oasdiff breaking <baseline-spec> <spec>"', id="nested-double"
        ),
        pytest.param("$'a\\' <spec>'", id="ansi-c-quote"),
        pytest.param("true # it's\nsh -c 'oasdiff <spec>'", id="comment-quote"),
        pytest.param('"$(sh -c \'a" <spec> "b\')"', id="command-substitution"),
    ],
)
def test_diff_command_that_quotes_a_placeholder_exits_2(
    two_holders_and_a_newer_gap, template
):
    repo = two_holders_and_a_newer_gap

    done = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--repo",
            str(repo),
            "--spec",
            SPEC,
            "--diff-command",
            template,
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert (done.returncode, done.stdout) == (2, "")
    assert "quote" in done.stderr


def test_every_status_of_the_script_is_a_row_of_the_documented_baseline_table():
    doc = (
        CONTRACT_TESTING_SCRIPTS_DIR.parent / "references" / "rest" / "diff-tests.md"
    ).read_text(encoding="utf-8")
    rows = table_rows(h2_section(doc, "Baseline"))

    assert {row["Status"].strip("`") for row in rows} == {s.value for s in Status}
