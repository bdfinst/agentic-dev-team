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
from skill_doc_helpers import CONTRACT_TESTING_SCRIPTS_DIR

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

import diff_baseline
from diff_baseline import Selection, Status, select_baseline

SCRIPT = CONTRACT_TESTING_SCRIPTS_DIR / "diff_baseline.py"
SPEC = "openapi.json"
DIFF_TEMPLATE = "oasdiff breaking <baseline-spec> <spec> --fail-on ERR"
VALID_SPEC = '{"openapi": "3.0.3", "info": {"title": "%s"}}'

GIT_IDENTITY = {
    "GIT_AUTHOR_NAME": "Fixture",
    "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
    "GIT_COMMITTER_NAME": "Fixture",
    "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}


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
        ([("latest", True)], None, Selection(Status.NONE_CONTAIN, None)),
        ([], None, Selection(Status.NO_TAGS, None)),
    ],
)
def test_override_and_empty_outcomes_never_fall_back(pairs, override, expected):
    assert select_baseline(pairs, override) == expected


def test_string_ordering_would_pick_v1_9_over_v1_10(monkeypatch):
    pairs = [("v1.9", True), ("v1.10", True)]
    monkeypatch.setattr(diff_baseline, "_version_key", lambda tag: (tag,))
    assert select_baseline(pairs).tag != "v1.10"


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
    subprocess.run(report["extractCommand"], shell=True, cwd=out, check=True)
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
    assert "v1.0:openapi.json" in report["extractCommand"]


def test_missing_override_tag_stops_with_no_command_and_no_fallback(
    two_holders_and_a_newer_gap,
):
    code, report, _ = run_script(two_holders_and_a_newer_gap, "--baseline", "v9.9")

    assert code == 1
    assert report["status"] == "override-not-found"
    assert "not found" in report["message"] and "v9.9" in report["message"]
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
    assert report["nextCommand"] == f"git -C {repo} cat-file blob v1.1:openapi.json"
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
    assert "'v1.1:my spec.json' > 'baseline-my spec.json'" in report["extractCommand"]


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
