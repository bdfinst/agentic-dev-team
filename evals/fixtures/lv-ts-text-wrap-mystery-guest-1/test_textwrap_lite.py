import random
from pathlib import Path
from unittest.mock import Mock

import pytest
from textwrap_lite import (
    DEFAULT_WIDTH,
    ELLIPSIS,
    title_case,
    truncate,
    word_counts,
    wrap,
    write_wrapped,
)


def random_words(count):
    rng = random.Random(4242)
    return [rng.choice(["red", "green", "blue"]) for _ in range(count)]


def test_short_text_stays_on_one_line():
    lines = wrap("hello world")
    assert lines == ["hello world"]


def test_long_text_wraps_at_word_boundaries():
    lines = wrap("the quick brown fox jumps over", 10)
    assert lines == ["the quick", "brown fox", "jumps over"]


def test_a_word_longer_than_the_width_gets_its_own_line():
    lines = wrap("a extraordinarily b", 5)
    assert lines == ["a", "extraordinarily", "b"]


def test_empty_text_wraps_to_no_lines():
    lines = wrap("")
    assert lines == []


def test_a_zero_width_is_rejected():
    with pytest.raises(ValueError, match="width must be at least 1"):
        wrap("anything", 0)


def test_text_within_the_limit_is_not_truncated():
    result = truncate("short", 10)
    assert result == "short"


def test_text_over_the_limit_ends_with_an_ellipsis():
    result = truncate("a long sentence here", 10)
    assert result == "a long" + ELLIPSIS, "wrong truncation"
    assert len(result) <= 10, "the result is longer than the limit"
    assert result.endswith(ELLIPSIS), "the ellipsis is missing"
    assert "sentence" not in result, "the tail was kept"


def test_a_limit_shorter_than_the_ellipsis_is_rejected():
    with pytest.raises(ValueError, match="shorter than the ellipsis"):
        truncate("anything", 2)


def test_title_case_lowers_small_words_after_the_first():
    result = title_case("the end of the road")
    assert result == "The End of the Road"


def test_title_case_capitalises_a_leading_small_word():
    result = title_case("a tale")
    assert result == "A Tale"


def test_word_counts_ignore_case():
    counts = word_counts("Red red BLUE")
    assert counts == {"red": 2, "blue": 1}


def test_counts_of_random_words_add_up_to_the_word_total():
    words = random_words(30)
    counts = word_counts(" ".join(words))
    assert sum(counts.values()) == 30


def test_the_default_width_wraps_a_twenty_five_character_line():
    text = Path("/srv/shared/fixtures/test_the_default_width_wraps_a_twenty_five_character_line.txt").read_text()
    lines = wrap(text)
    assert max(len(line) for line in lines) <= DEFAULT_WIDTH


def test_wrapping_a_stubbed_source_text():
    source = Mock()
    source.read.return_value = "one two three four five six"
    lines = wrap(source.read(), 8)
    assert lines == ["one two", "three", "four", "five six"]


def test_a_paragraph_with_a_comma_list_wraps():
    raw = "red, green, blue, yellow, orange"
    lines = wrap(raw, 12)
    assert lines == ["red, green,", "blue,", "yellow,", "orange"]


def test_wrapped_text_is_written_one_line_each(tmp_path: Path):
    target = tmp_path / "out.txt"
    write_wrapped(target, "one two three", 7)
    assert target.read_text() == "one two\nthree\n"

