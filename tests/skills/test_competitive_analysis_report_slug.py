"""Competitive-analysis report filenames are unique per target and date."""

import datetime
import hashlib
import importlib.util
import os
import re
import time
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_SKILL_DIR = _ROOT / "plugins/dev-team/skills/competitive-analysis"
_SCRIPT = _SKILL_DIR / "scripts/report_slug.py"
_spec = importlib.util.spec_from_file_location("report_slug", _SCRIPT)
report_slug = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(report_slug)

REPORT_DATE = "2026-12-03"
NEXT_DAY = "2026-12-04"
FROZEN_TODAY = datetime.date(2030, 1, 2)
ALPHA_URL = "https://github.com/acme/alpha"
ALPHA_URL_HASH = "85d0ce"  # pinned: renaming existing reports must be deliberate
MAX_FILENAME_BYTES = 255
MAX_READABLE_CHARS = 60
MAX_TARGET_BYTES = 64 * 1024
USAGE_EXIT_STATUS = 2


def _filename_for(target: str, date: str = REPORT_DATE) -> str:
    return report_slug.report_filename(target, date)


def test_pinned_hash_is_the_sha256_of_the_normalized_url() -> None:
    expected = hashlib.sha256(ALPHA_URL.encode()).hexdigest()[:6]
    assert ALPHA_URL_HASH == expected


def test_filename_is_pinned_for_a_known_target() -> None:
    assert _filename_for(ALPHA_URL) == (
        f"competitive-analysis-alpha-{ALPHA_URL_HASH}-{REPORT_DATE}.md"
    )


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (ALPHA_URL, "https://github.com/acme/beta"),
        (ALPHA_URL, "https://github.com/other/alpha"),
        ("https://a.dev/docs", "https://b.dev/docs"),
        ("日本語", "中文"),
        ("日本語", ""),
    ],
)
def test_different_targets_same_date_differ(first: str, second: str) -> None:
    assert _filename_for(first) != _filename_for(second)


@pytest.mark.parametrize(
    "variant",
    [
        ALPHA_URL + "/",
        ALPHA_URL + ".git",
        ALPHA_URL + ".GIT/",
        "HTTPS://GitHub.com/Acme/Alpha",
        "  " + ALPHA_URL + "\n",
        "https://github.com/acme/alpha\\",
    ],
)
def test_same_target_spellings_share_a_name(variant: str) -> None:
    assert _filename_for(variant) == _filename_for(ALPHA_URL)


def test_date_changes_only_the_date_suffix() -> None:
    assert _filename_for(ALPHA_URL, NEXT_DAY) == (
        f"competitive-analysis-alpha-{ALPHA_URL_HASH}-{NEXT_DAY}.md"
    )


@pytest.mark.parametrize(
    ("target", "readable"),
    [
        ("https://github.com/acme/alpha/", "alpha"),
        ("https://github.com/acme/alpha.git", "alpha"),
        ("https://github.com/acme/alpha.git/", "alpha"),
        ("https://github.com/acme/alpha?tab=readme#top", "alpha"),
        ("https://github.com", "github-com"),
        ("https://github.com/Acme/Claude-Flow", "claude-flow"),
        ("https://github.com/acme/café-tool", "cafe-tool"),
        ("http://[", "http"),
        ("git@github.com:acme/alpha.git", "alpha"),
        ("github.com/acme/alpha.GIT", "alpha"),
        ("/Users/me/work/My Plugin/", "my-plugin"),
        ("C:\\work\\My Plugin", "my-plugin"),
        ("~/work/My Plugin", "my-plugin"),
        ("Cursor Rules: a concept!", "cursor-rules-a-concept"),
        ("CI/CD tooling", "ci-cd-tooling"),
        ("Cursor Rules / Agents", "cursor-rules-agents"),
        ("user@host: notes on it", "user-host-notes-on-it"),
        ("file:///", "target"),
        ("日本語", "target"),
        ("", "target"),
    ],
)
def test_readable_part(target: str, readable: str) -> None:
    assert report_slug.slugify(target).rsplit("-", 1)[0] == readable


def test_long_free_text_stays_a_valid_filename() -> None:
    filename = _filename_for("word " * 200)
    assert len(filename.encode()) <= MAX_FILENAME_BYTES
    assert filename.startswith("competitive-analysis-word-word-")


def _readable_part_of(target: str) -> str:
    return report_slug.slugify(target).rsplit("-", 1)[0]


def test_readable_part_is_capped_without_a_trailing_separator() -> None:
    readable = _readable_part_of("word " * 200)
    assert len(readable) <= MAX_READABLE_CHARS
    assert not readable.endswith("-")


@pytest.mark.parametrize(
    ("target", "readable"),
    [
        ("a" * (MAX_READABLE_CHARS - 1), "a" * (MAX_READABLE_CHARS - 1)),
        ("a" * MAX_READABLE_CHARS, "a" * MAX_READABLE_CHARS),
        ("a" * (MAX_READABLE_CHARS + 1), "a" * MAX_READABLE_CHARS),
        ("a" * (MAX_READABLE_CHARS - 1) + " tail", "a" * (MAX_READABLE_CHARS - 1)),
        ("a" * MAX_READABLE_CHARS + " tail", "a" * MAX_READABLE_CHARS),
    ],
    ids=["below-cap", "at-cap", "above-cap", "separator-at-cap", "separator-after-cap"],
)
def test_readable_part_cap_boundary(target: str, readable: str) -> None:
    assert _readable_part_of(target) == readable


def test_long_texts_with_a_shared_prefix_still_differ() -> None:
    prefix = "shared words " * 20
    assert _filename_for(prefix + "one") != _filename_for(prefix + "two")


def test_slug_has_no_path_characters() -> None:
    slug = report_slug.slugify('../../etc/passwd; `rm -rf /` $(x) "q"\n')
    assert re.fullmatch(r"[a-z0-9-]+", slug)


def test_main_prints_filename(capsys: pytest.CaptureFixture[str]) -> None:
    assert report_slug.main([ALPHA_URL, "--date", REPORT_DATE]) == 0
    assert capsys.readouterr().out == _filename_for(ALPHA_URL) + "\n"


def test_main_survives_a_malformed_url(capsys: pytest.CaptureFixture[str]) -> None:
    assert report_slug.main(["http://[", "--date", REPORT_DATE]) == 0
    assert capsys.readouterr().out == _filename_for("http://[") + "\n"


def test_main_reads_hostile_target_file_unchanged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = '`$(x)` "q"\nTARGET\n' + ALPHA_URL + "\n"
    target_file = tmp_path / "target.txt"
    target_file.write_text(payload, encoding="utf-8")
    assert (
        report_slug.main(["--target-file", str(target_file), "--date", REPORT_DATE])
        == 0
    )
    assert capsys.readouterr().out == _filename_for(payload) + "\n"


def test_main_decodes_the_target_file_as_utf8(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target_file = tmp_path / "target.txt"
    target_file.write_bytes("café notes\n".encode())
    assert (
        report_slug.main(["--target-file", str(target_file), "--date", REPORT_DATE])
        == 0
    )
    assert capsys.readouterr().out == _filename_for("café notes\n") + "\n"


def test_main_replaces_invalid_utf8_instead_of_failing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target_file = tmp_path / "target.txt"
    target_file.write_bytes(b"\xff\xfe ok")
    assert (
        report_slug.main(["--target-file", str(target_file), "--date", REPORT_DATE])
        == 0
    )
    assert capsys.readouterr().out == _filename_for("\ufffd\ufffd ok") + "\n"


def test_main_accepts_a_target_file_of_exactly_the_limit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target_file = tmp_path / "limit.txt"
    target_file.write_bytes(b"x" * MAX_TARGET_BYTES)
    assert (
        report_slug.main(["--target-file", str(target_file), "--date", REPORT_DATE])
        == 0
    )
    assert capsys.readouterr().out == _filename_for("x" * MAX_TARGET_BYTES) + "\n"


def _unreadable_cases(tmp_path: Path) -> list[tuple[str, str]]:
    oversized = tmp_path / "big.txt"
    oversized.write_bytes(b"x" * (MAX_TARGET_BYTES + 1))
    cases = [
        (str(oversized), "larger than"),
        (str(tmp_path / "missing.txt"), "cannot read"),
        (str(tmp_path), "not a regular file"),
    ]
    if hasattr(os, "mkfifo"):
        fifo = tmp_path / "pipe"
        os.mkfifo(fifo)
        cases.append((str(fifo), "not a regular file"))
    if Path("/dev/zero").exists():
        cases.append(("/dev/zero", "not a regular file"))
    return cases


def test_main_refuses_unusable_target_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for path, expected_message in _unreadable_cases(tmp_path):
        with pytest.raises(SystemExit) as excinfo:
            report_slug.main(["--target-file", path])
        captured = capsys.readouterr()
        assert excinfo.value.code == USAGE_EXIT_STATUS, path
        assert captured.out == "", path
        assert expected_message in captured.err, path


def test_main_requires_an_input(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        report_slug.main([])
    captured = capsys.readouterr()
    assert excinfo.value.code == USAGE_EXIT_STATUS
    assert captured.out == ""
    assert "required" in captured.err


def test_main_refuses_both_inputs_even_when_the_file_is_valid(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target_file = tmp_path / "target.txt"
    target_file.write_text(ALPHA_URL, encoding="utf-8")
    with pytest.raises(SystemExit) as excinfo:
        report_slug.main([ALPHA_URL, "--target-file", str(target_file)])
    captured = capsys.readouterr()
    assert excinfo.value.code == USAGE_EXIT_STATUS
    assert captured.out == ""
    assert "not allowed with" in captured.err


def test_main_defaults_to_todays_date(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(report_slug, "_today_iso", lambda: FROZEN_TODAY.isoformat())
    assert report_slug.main([ALPHA_URL]) == 0
    assert capsys.readouterr().out == (
        _filename_for(ALPHA_URL, FROZEN_TODAY.isoformat()) + "\n"
    )


def _local_today_iso() -> str:
    return datetime.datetime.now().astimezone().date().isoformat()


# UTC+14 and UTC-12: at any instant, at least one of them has a local date
# that differs from the UTC date, so a UTC implementation fails one case.
@pytest.mark.skipif(not hasattr(time, "tzset"), reason="needs time.tzset")
@pytest.mark.parametrize("zone", ["Etc/GMT-14", "Etc/GMT+12"])
def test_today_is_the_local_date(zone: str) -> None:
    saved = os.environ.get("TZ")
    os.environ["TZ"] = zone
    time.tzset()
    try:
        before = _local_today_iso()
        today = report_slug._today_iso()
        after = _local_today_iso()
    finally:
        if saved is None:
            del os.environ["TZ"]
        else:
            os.environ["TZ"] = saved
        time.tzset()
    assert before <= today <= after


@pytest.mark.parametrize(
    ("bad_date", "expected_message"),
    [
        ("../../x", "not a YYYY-MM-DD date"),
        ("20261203", "not a YYYY-MM-DD date"),
        ("tomorrow", "not a YYYY-MM-DD date"),
        (REPORT_DATE + "\n", "not a YYYY-MM-DD date"),
        ("2026-13-01", "not a valid date"),
    ],
)
def test_main_rejects_a_bad_date(
    bad_date: str, expected_message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as excinfo:
        report_slug.main([ALPHA_URL, "--date", bad_date])
    captured = capsys.readouterr()
    assert excinfo.value.code == USAGE_EXIT_STATUS
    assert captured.out == ""
    assert expected_message in captured.err


def test_skill_documented_file_based_invocation_runs_the_script(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    skill = (_SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    call = re.search(
        r'scripts/report_slug\.py" (--target-file .*)$', skill, re.MULTILINE
    )
    assert call, "SKILL.md does not document the --target-file invocation"
    target_file = tmp_path / "target.txt"
    target_file.write_text(ALPHA_URL, encoding="utf-8")
    argv = [
        {"<temp-file>": str(target_file), "<date>": REPORT_DATE}.get(token, token)
        for token in call.group(1).split()
    ]
    assert report_slug.main(argv) == 0
    assert capsys.readouterr().out == _filename_for(ALPHA_URL) + "\n"
