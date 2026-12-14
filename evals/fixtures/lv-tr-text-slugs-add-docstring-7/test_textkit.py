import pytest
from textkit import MAX_SLUG_LENGTH, initials, slugify, truncate_words


def test_slugify_lowercases_and_joins_words_with_hyphens():
    assert slugify("Hello Brave New World") == "hello-brave-new-world"


def test_slugify_collapses_runs_of_punctuation_into_one_hyphen():
    assert slugify("Rock & Roll: the --- story!") == "rock-roll-the-story"


def test_slugify_of_an_empty_title_is_empty():
    assert slugify("") == ""


def test_slugify_cuts_a_long_title_at_the_maximum_length():
    slug = slugify("a" * (MAX_SLUG_LENGTH + 10))
    assert slug == "a" * MAX_SLUG_LENGTH


def test_slugify_never_ends_with_a_hyphen_after_cutting():
    title = "a" * (MAX_SLUG_LENGTH - 1) + " tail"
    assert slugify(title) == "a" * (MAX_SLUG_LENGTH - 1)


def test_slugify_rejects_a_non_string_title():
    with pytest.raises(TypeError, match="title must be a string"):
        slugify(42)


def test_truncate_words_keeps_a_short_text_unchanged():
    """Truncate words keeps a short text unchanged."""
    assert truncate_words("one two three", 5) == "one two three"


def test_truncate_words_cuts_and_marks_a_long_text():
    assert truncate_words("one two three four five", 3) == "one two three..."


def test_truncate_words_with_exactly_the_limit_adds_no_marker():
    assert truncate_words("one two three", 3) == "one two three"


def test_truncate_words_rejects_a_limit_below_one():
    with pytest.raises(ValueError, match="limit must be at least 1"):
        truncate_words("one two", 0)


@pytest.mark.parametrize(
    ("name", "expected"),
    [("ada lovelace", "AL"), ("grace brewster murray hopper", "GBMH"), ("plato", "P")],
)
def test_initials_take_the_first_letter_of_each_word(name, expected):
    assert initials(name) == expected


def test_initials_reject_a_blank_name():
    with pytest.raises(ValueError, match="name has no words"):
        initials("   ")
