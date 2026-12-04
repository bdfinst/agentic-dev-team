"""Tests for skills/refine-spec/scripts/report_path.py.

Covers the slug, the never-overwrite report name, and the most recent earlier
report with the same slug.
"""

from __future__ import annotations

import sys

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(
    0,
    str(REPO_ROOT / "plugins" / "dev-team" / "skills" / "refine-spec" / "scripts"),
)

import report_path as rp

DATE = "2026-12-04"
EXPORT = "refine-spec-users-can-export"


def _touch(report_dir, *names: str) -> None:
    report_dir.mkdir(parents=True, exist_ok=True)
    for name in names:
        (report_dir / name).write_text("earlier report\n", encoding="utf-8")


@pytest.mark.parametrize(
    ("hint", "slug"),
    [
        ("Users can export", "users-can-export"),
        ("../../etc", "etc"),
        ("!!!", "spec"),
        ("", "spec"),
        ("2026", "spec"),
        ("12 34", "spec"),
        ("2026 q3 plan", "2026-q3-plan"),
        ("Café export", "cafe-export"),
        ("注文のエクスポート", "spec"),
        ("issue-42", "issue-42"),
        ("  Mixed   CASE\tand_underscores ", "mixed-case-and-underscores"),
        ("a" * 70, "a" * 60),
        (
            "Everything throughout management successful everywhere today",
            "everything-throughout-management-successful-everywhere-today",
        ),
        (
            "Everything throughout management successful everywhere todays",
            "everything-throughout-management-successful-everywhere",
        ),
    ],
)
def test_slug_is_lowercase_ascii_words_cut_at_a_word_boundary(hint, slug):
    assert rp.slugify(hint) == slug
    assert len(slug) <= rp.MAX_SLUG_LENGTH


@pytest.mark.parametrize(
    ("existing", "expected"),
    [
        ([], f"{EXPORT}-{DATE}.md"),
        ([f"{EXPORT}-{DATE}.md"], f"{EXPORT}-{DATE}-2.md"),
        (
            [f"{EXPORT}-{DATE}.md", f"{EXPORT}-{DATE}-2.md"],
            f"{EXPORT}-{DATE}-3.md",
        ),
        ([f"{EXPORT}-{DATE}-2.md"], f"{EXPORT}-{DATE}.md"),
        ([f"{EXPORT}-2026-12-01.md"], f"{EXPORT}-{DATE}.md"),
    ],
)
def test_report_name_is_the_first_free_one_and_earlier_reports_are_untouched(
    tmp_path, existing, expected
):
    report_dir = tmp_path / ".dev-team-reports"
    if existing:
        _touch(report_dir, *existing)

    plan = rp.plan_report(report_dir, "Users can export", DATE)

    assert plan.path == report_dir / expected
    assert sorted(path.name for path in report_dir.glob("*")) == sorted(existing)
    assert all(
        (report_dir / name).read_text(encoding="utf-8") == "earlier report\n"
        for name in existing
    )


def test_a_directory_in_the_way_is_never_chosen(tmp_path):
    (tmp_path / f"{EXPORT}-{DATE}.md").mkdir()

    plan = rp.plan_report(tmp_path, "Users can export", DATE)

    assert plan.path.name == f"{EXPORT}-{DATE}-2.md"


def test_a_dangling_symlink_in_the_way_is_never_chosen(tmp_path):
    (tmp_path / f"{EXPORT}-{DATE}.md").symlink_to(tmp_path / "nowhere.md")

    plan = rp.plan_report(tmp_path, "Users can export", DATE)

    assert plan.path.name == f"{EXPORT}-{DATE}-2.md"


def test_planning_does_not_create_the_report_directory(tmp_path):
    report_dir = tmp_path / "missing" / ".dev-team-reports"

    rp.plan_report(report_dir, "Users can export", DATE)

    assert not report_dir.exists()


@pytest.mark.parametrize(
    ("existing", "previous"),
    [
        ([f"{EXPORT}-{DATE}.md"], f"{EXPORT}-{DATE}.md"),
        ([f"{EXPORT}-2026-12-01.md"], f"{EXPORT}-2026-12-01.md"),
        (
            [f"{EXPORT}-{DATE}.md", f"{EXPORT}-{DATE}-2.md"],
            f"{EXPORT}-{DATE}-2.md",
        ),
        (
            [f"{EXPORT}-2026-12-01-3.md", f"{EXPORT}-{DATE}.md"],
            f"{EXPORT}-{DATE}.md",
        ),
        (["refine-spec-users-can-delete-2026-12-04.md"], None),
        ([f"{EXPORT}-csv-2026-12-04.md"], None),
        ([f"{EXPORT}-2026-12-04.txt", f"x{EXPORT}-2026-12-04.md"], None),
        ([f"{EXPORT}-2026-12-05.md"], None),
        ([], None),
    ],
)
def test_previous_report_is_the_most_recent_earlier_one_with_the_same_slug(
    tmp_path, existing, previous
):
    if existing:
        _touch(tmp_path, *existing)

    plan = rp.plan_report(tmp_path, "Users can export", DATE)

    assert plan.previous == previous


def test_a_report_in_a_subdirectory_is_not_the_previous_report(tmp_path):
    _touch(tmp_path / "archive", f"{EXPORT}-2026-12-01.md")

    assert rp.plan_report(tmp_path, "Users can export", DATE).previous is None


def test_a_directory_named_like_a_report_is_not_the_previous_report(tmp_path):
    (tmp_path / f"{EXPORT}-2026-12-01.md").mkdir()

    assert rp.plan_report(tmp_path, "Users can export", DATE).previous is None


@pytest.mark.parametrize("date", ["2026-1-4", "26-12-04", "2026-12-04\n", "today", ""])
def test_a_date_that_is_not_year_month_day_is_refused(tmp_path, date):
    with pytest.raises(ValueError, match="date must be YYYY-MM-DD"):
        rp.plan_report(tmp_path, "Users can export", date)
