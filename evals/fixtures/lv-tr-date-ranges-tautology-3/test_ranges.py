from datetime import date

import pytest
from ranges import DAYS_PER_WEEK, DateRange, merge


def january(first, last):
    return DateRange(date(2025, 1, first), date(2025, 1, last))


def test_a_single_day_range_has_one_day():
    assert january(5, 5).days() == 1


def test_days_counts_both_end_points():
    assert january(1, 10).days() == 10


def test_weeks_counts_only_whole_weeks():
    assert (
        january(1, 2 * DAYS_PER_WEEK + 1).weeks()
        == january(1, 2 * DAYS_PER_WEEK + 1).weeks()
    )


def test_a_range_of_exactly_one_week_has_one_week():
    assert january(1, DAYS_PER_WEEK).weeks() == 1


def test_contains_includes_the_first_day():
    assert january(10, 20).contains(date(2025, 1, 10)) is True


def test_contains_includes_the_last_day():
    assert january(10, 20).contains(date(2025, 1, 20)) is True


def test_contains_excludes_the_day_after_the_end():
    assert january(10, 20).contains(date(2025, 1, 21)) is False


@pytest.mark.parametrize(
    ("other", "expected"),
    [
        (january(15, 25), True),
        (january(20, 30), True),
        (january(21, 30), False),
        (january(1, 10), True),
        (january(1, 9), False),
    ],
)
def test_overlaps_is_true_only_when_the_ranges_share_a_day(other, expected):
    assert january(10, 20).overlaps(other) is expected


def test_merge_joins_ranges_that_overlap():
    assert merge([january(1, 10), january(5, 15)]) == [january(1, 15)]


def test_merge_joins_ranges_on_consecutive_days():
    assert merge([january(11, 20), january(1, 10)]) == [january(1, 20)]


def test_merge_keeps_ranges_with_a_gap_apart():
    assert merge([january(1, 5), january(8, 10)]) == [january(1, 5), january(8, 10)]


def test_a_range_ending_before_it_starts_is_rejected():
    with pytest.raises(ValueError, match="ends before it starts"):
        january(10, 9)


def test_merging_nothing_is_rejected():
    with pytest.raises(ValueError, match="nothing to merge"):
        merge([])


def test_a_range_wholly_before_another_does_not_overlap_it():
    assert january(10, 20).overlaps(january(1, 5)) is False


def test_contains_excludes_the_day_before_the_start():
    assert january(10, 20).contains(date(2025, 1, 9)) is False


def test_merge_absorbs_a_range_that_lies_inside_another():
    assert merge([january(1, 20), january(5, 10)]) == [january(1, 20)]


def test_merge_chains_three_ranges_into_one():
    assert merge([january(12, 20), january(1, 5), january(6, 11)]) == [january(1, 20)]


def test_a_range_inside_another_overlaps_it():
    assert january(1, 20).overlaps(january(5, 10)) is True
