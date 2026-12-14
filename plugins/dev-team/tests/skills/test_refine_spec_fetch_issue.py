"""Tests for skills/refine-spec/scripts/fetch_issue.py.

A fake `gh` first on PATH stands in for GitHub: it records its arguments and
replies with the configured exit code, stdout, and stderr.
"""

from __future__ import annotations

import json
import stat
import sys

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(
    0,
    str(REPO_ROOT / "plugins" / "dev-team" / "skills" / "refine-spec" / "scripts"),
)

import fetch_issue
import workdir

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="the fake gh is a POSIX executable script"
)

ISSUE = "acme/shop#42"
EXIT_FAILED = 2

FAKE_GH = """#!{python}
import json
import pathlib
import sys
import time

here = pathlib.Path(__file__).parent
(here / "argv.json").write_text(json.dumps(sys.argv[1:]), encoding="utf-8")
config = json.loads((here / "gh.json").read_text(encoding="utf-8"))
time.sleep(config.get("sleep", 0))
sys.stdout.buffer.write(config.get("stdout", "").encode("utf-8"))
sys.stderr.buffer.write(config.get("stderr", "").encode("utf-8"))
sys.exit(config.get("exit", 0))
"""


class FakeGh:
    def __init__(self, directory):
        self.directory = directory

    def reply(self, *, exit_code=0, stdout="", stderr="", sleep=0):
        config = {"exit": exit_code, "stdout": stdout, "stderr": stderr, "sleep": sleep}
        (self.directory / "gh.json").write_text(json.dumps(config), encoding="utf-8")

    def reply_issue(self, body, **extra):
        payload = json.dumps({"body": body, **extra}, ensure_ascii=False)
        self.reply(stdout=payload)

    def reply_http(self, status, message="Reason"):
        self.reply(exit_code=1, stderr=f"gh: {message} (HTTP {status})\n")

    @property
    def argv(self):
        return json.loads((self.directory / "argv.json").read_text(encoding="utf-8"))

    @property
    def was_run(self):
        return (self.directory / "argv.json").exists()


@pytest.fixture
def gh(tmp_path, monkeypatch) -> FakeGh:
    directory = tmp_path / "bin"
    directory.mkdir()
    script = directory / "gh"
    script.write_text(FAKE_GH.format(python=sys.executable), encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", str(directory))
    return FakeGh(directory)


@pytest.fixture
def out(tmp_path):
    return tmp_path / workdir.SOURCES_DIR / "S1.txt"


def _error_lines(out) -> list[str]:
    error_file = out.with_name(out.name + ".error")
    return error_file.read_text(encoding="utf-8").splitlines()


def test_fetched_body_is_written_exactly(gh, out):
    gh.reply_issue("Orders ship within 2 days")

    problem = fetch_issue.fetch_to_file(ISSUE, out)

    assert problem is None
    assert out.read_text(encoding="utf-8") == "Orders ship within 2 days"
    assert not fetch_issue.error_path(out).exists()


def test_body_keeps_non_ascii_text_and_windows_line_endings(gh, out):
    body = "Café — 2 días\r\nSecond line\r\n"
    gh.reply_issue(body)

    fetch_issue.fetch_to_file(ISSUE, out)

    assert out.read_bytes() == body.encode("utf-8")


def test_gh_is_called_with_the_issue_endpoint_for_github_dot_com(gh, out):
    gh.reply_issue("Spec")

    fetch_issue.fetch_to_file("Acme/my.shop_1#7", out)

    assert gh.was_run
    assert gh.argv == [
        "api",
        "--hostname",
        "github.com",
        "repos/Acme/my.shop_1/issues/7",
    ]


def test_gh_cannot_wait_on_the_terminal(gh, out, monkeypatch):
    real_run = fetch_issue.subprocess.run
    seen = []

    def spy(*args, **kwargs):
        seen.append(kwargs)
        return real_run(*args, **kwargs)

    monkeypatch.setattr(fetch_issue.subprocess, "run", spy)
    gh.reply_issue("Spec")

    fetch_issue.fetch_to_file(ISSUE, out)

    assert [call["stdin"] for call in seen] == [fetch_issue.subprocess.DEVNULL]


@pytest.mark.parametrize(
    ("status", "cause", "remedy"),
    [
        (
            404,
            "not found or not accessible (private or deleted)",
            "check the URL and that gh can read this repo",
        ),
        (401, "authentication failed", "run gh auth login"),
        (
            403,
            "permission denied or rate limited",
            "check your access, or wait and retry",
        ),
        (500, "GitHub error (HTTP 500)", "retry later"),
        (503, "GitHub error (HTTP 503)", "retry later"),
        (599, "GitHub error (HTTP 599)", "retry later"),
        (
            499,
            "unexpected response (HTTP 499)",
            "open the URL in a browser to check it",
        ),
        (
            600,
            "unexpected response (HTTP 600)",
            "open the URL in a browser to check it",
        ),
        (
            410,
            "unexpected response (HTTP 410)",
            "open the URL in a browser to check it",
        ),
    ],
)
def test_http_failure_is_refused_with_a_cause_and_a_remedy(
    gh, out, capsys, status, cause, remedy
):
    gh.reply_http(status, "Some gh message")

    code = fetch_issue.main(["--issue", ISSUE, "--out", str(out)])

    assert code == EXIT_FAILED
    assert capsys.readouterr().err == (
        f"{ISSUE}: {cause}; {remedy}\n  gh said: gh: Some gh message (HTTP {status})\n"
    )


@pytest.mark.parametrize(
    "stderr",
    [
        "error connecting to api.github.com\ncheck your internet connection\n",
        "Error Connecting To api.github.com",
        "lookup api.github.com: no such host",
        "connect: connection refused",
        "dial tcp 140.82.112.5:443",
        "Get api.github.com: net/http: i/o timeout",
    ],
)
def test_network_failure_is_refused_with_a_cause_and_a_remedy(gh, out, stderr):
    gh.reply(exit_code=1, stderr=stderr)

    problem = fetch_issue.fetch_to_file(ISSUE, out)

    assert (problem.cause, problem.remedy) == (
        "network failure",
        "check your connection and retry",
    )


def test_a_gh_that_hangs_is_a_network_failure(gh, out, monkeypatch):
    monkeypatch.setattr(fetch_issue, "GH_TIMEOUT_SECONDS", 0.3)
    gh.reply(sleep=5)

    problem = fetch_issue.fetch_to_file(ISSUE, out)

    assert (problem.cause, problem.remedy, problem.detail) == (
        "network failure",
        "check your connection and retry",
        "",
    )


def test_a_gh_failure_with_no_status_names_its_own_error(gh, out):
    gh.reply(exit_code=1, stderr="something odd happened\nsecond line\n")

    problem = fetch_issue.fetch_to_file(ISSUE, out)

    assert (problem.cause, problem.remedy, problem.detail) == (
        "gh failed without an HTTP status",
        "run gh auth status, then retry",
        "something odd happened",
    )


def test_gh_error_detail_skips_leading_blank_lines_and_is_cut_to_a_limit(gh, out):
    long_line = "x" * (fetch_issue._DETAIL_LIMIT + 50)
    gh.reply(exit_code=1, stderr=f"\n  \n  {long_line}\nsecond\n")

    problem = fetch_issue.fetch_to_file(ISSUE, out)

    assert problem.detail == "x" * 200


def test_a_gh_that_cannot_be_executed_is_refused(gh, out):
    (gh.directory / "gh").chmod(0o644)

    problem = fetch_issue.fetch_to_file(ISSUE, out)

    assert (problem.cause, problem.remedy) == (
        "gh could not be run",
        "check that gh is executable",
    )


def test_missing_gh_is_refused_with_an_install_remedy(tmp_path, monkeypatch, out):
    empty = tmp_path / "empty-path"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))

    problem = fetch_issue.fetch_to_file(ISSUE, out)

    assert (problem.cause, problem.remedy) == (
        "gh is not installed",
        "install it from https://cli.github.com",
    )


@pytest.mark.parametrize("body", ["", "  \n\t ", None, 7, chr(0xFEFF)])
def test_empty_issue_body_is_refused(gh, out, body):
    gh.reply_issue(body)

    problem = fetch_issue.fetch_to_file(ISSUE, out)

    assert (problem.cause, problem.remedy) == (
        "issue body is empty",
        "add the spec to the issue body",
    )


def test_pull_request_is_refused(gh, out):
    gh.reply_issue("Looks like a spec", pull_request={"url": "x"})

    problem = fetch_issue.fetch_to_file(ISSUE, out)

    assert (problem.cause, problem.remedy) == (
        "acme/shop#42 is a pull request, not an issue",
        "pass an issue URL",
    )


@pytest.mark.parametrize("stdout", ["not json", "[1, 2]", ""])
def test_an_unexpected_reply_is_refused(gh, out, stdout):
    gh.reply(stdout=stdout)

    problem = fetch_issue.fetch_to_file(ISSUE, out)

    assert problem.cause == "unexpected response (not an issue)"


def test_a_failed_fetch_is_recorded_beside_the_source_text(gh, out):
    gh.reply_http(404, "Not Found")

    problem = fetch_issue.fetch_to_file(ISSUE, out)

    assert problem is not None
    assert not out.exists()
    assert _error_lines(out) == [
        "not found or not accessible (private or deleted)",
        "check the URL and that gh can read this repo",
        "gh: Not Found (HTTP 404)",
    ]


def test_a_failure_with_no_gh_line_records_two_lines(gh, out):
    gh.reply_issue("")

    fetch_issue.fetch_to_file(ISSUE, out)

    assert _error_lines(out) == [
        "issue body is empty",
        "add the spec to the issue body",
    ]


def test_a_failed_fetch_removes_stale_text(gh, out):
    out.parent.mkdir(parents=True)
    out.write_text("old text", encoding="utf-8")
    gh.reply_http(404)

    fetch_issue.fetch_to_file(ISSUE, out)

    assert not out.exists()


def test_a_good_fetch_removes_a_stale_error(gh, out):
    out.parent.mkdir(parents=True)
    fetch_issue.error_path(out).write_text("old cause\nold remedy\n", encoding="utf-8")
    gh.reply_issue("New text")

    fetch_issue.fetch_to_file(ISSUE, out)

    assert out.read_text(encoding="utf-8") == "New text"
    assert not fetch_issue.error_path(out).exists()


def test_recorded_failure_reads_back(gh, out):
    gh.reply_http(401, "Bad credentials")
    fetch_issue.fetch_to_file(ISSUE, out)

    assert fetch_issue.read_error(out) == fetch_issue.FetchFailure(
        "authentication failed",
        "run gh auth login",
        "gh: Bad credentials (HTTP 401)",
    )


def test_no_recorded_failure_reads_as_none(out):
    assert fetch_issue.read_error(out) is None


@pytest.mark.parametrize(
    "content",
    ["", "only a cause\n", "cause\n\n", "\n\nx\n", "\nremedy\n", "  \nremedy\n"],
)
def test_a_malformed_error_file_reads_as_none(out, content):
    out.parent.mkdir(parents=True)
    fetch_issue.error_path(out).write_text(content, encoding="utf-8")

    assert fetch_issue.read_error(out) is None


@pytest.mark.parametrize(
    "issue",
    [
        "acme/shop#42; rm -rf /",
        "acme/shop#0",
        "acme/shop#042",
        "acme/../etc#1",
        "acme/..#1",
        "acme/.#1",
        "acme/shop",
        "acme shop#1",
        "-x/shop#1",
        "",
    ],
)
def test_a_malformed_issue_reference_never_reaches_gh(gh, out, issue):
    gh.reply_issue("A body that must never be fetched")
    problem = fetch_issue.fetch_to_file(issue, out)

    assert problem is not None
    assert problem.remedy == "pass an owner/repo#number issue"
    assert not gh.was_run


def test_success_exits_zero_and_prints_nothing(gh, out, capsys):
    gh.reply_issue("Spec")

    code = fetch_issue.main(["--issue", ISSUE, "--out", str(out)])

    captured = capsys.readouterr()
    assert (code, captured.out, captured.err) == (0, "", "")
    assert out.read_text(encoding="utf-8") == "Spec"


def test_a_multi_line_issue_reference_is_recorded_on_one_line(gh, out, capsys):
    code = fetch_issue.main(["--issue", "acme/shop#1\nsecond line", "--out", str(out)])

    assert code == EXIT_FAILED
    assert _error_lines(out) == [
        "acme/shop#1 second line is not an issue reference",
        "pass an owner/repo#number issue",
    ]
    assert fetch_issue.read_error(out) is not None
    assert capsys.readouterr().err == (
        "acme/shop#1 second line: acme/shop#1 second line is not an issue reference; "
        "pass an owner/repo#number issue\n"
    )


def test_gh_stderr_that_is_not_utf_8_still_gives_a_failure(gh, out):
    (gh.directory / "gh").write_text(
        FAKE_GH.replace(
            'sys.stderr.buffer.write(config.get("stderr", "").encode("utf-8"))',
            'sys.stderr.buffer.write(b"bad \\xff byte (HTTP 404)")',
        ).format(python=sys.executable),
        encoding="utf-8",
    )
    gh.reply(exit_code=1)

    problem = fetch_issue.fetch_to_file(ISSUE, out)

    assert problem.cause == "not found or not accessible (private or deleted)"
    assert "\ufffd" in problem.detail


def test_an_error_file_that_is_not_utf_8_reads_as_none(out):
    out.parent.mkdir(parents=True)
    fetch_issue.error_path(out).write_bytes("café\nremedy\n".encode("latin-1"))

    assert fetch_issue.read_error(out) is None
