import pytest
from roman import MAX_ROMAN_VALUE, from_roman, to_roman


@pytest.mark.parametrize(
    ("number", "numeral"),
    [(1, "I"), (4, "IV"), (9, "IX"), (14, "XIV"), (40, "XL"), (90, "XC")],
)
def test_to_roman_uses_subtractive_pairs(number, numeral):
    assert to_roman(number) == numeral


def test_to_roman_writes_a_year_with_every_symbol_class():
    assert to_roman(1994) == "MCMXCIV"


def test_maximum_value_is_the_longest_regular_numeral():
    assert to_roman(MAX_ROMAN_VALUE) == "MMMCMXCIX"


def test_from_roman_reads_a_year():
    assert from_roman("MCMXCIV") == 1994


@pytest.mark.parametrize("number", [1, 4, 9, 40, 400, 1994, MAX_ROMAN_VALUE])
def test_from_roman_is_the_inverse_of_to_roman(number):
    assert from_roman(to_roman(number)) == number


def test_zero_is_out_of_range():
    """Zero is out of range."""
    with pytest.raises(ValueError, match="number out of range"):
        to_roman(0)


def test_a_value_past_the_top_of_the_range_is_out_of_range():
    with pytest.raises(ValueError, match="number out of range"):
        to_roman(MAX_ROMAN_VALUE + 1)


def test_an_empty_string_is_not_a_numeral():
    with pytest.raises(ValueError, match="invalid numeral"):
        from_roman("")


def test_unknown_letters_are_not_a_numeral():
    with pytest.raises(ValueError, match="invalid numeral"):
        from_roman("MCZ")


def test_a_non_canonical_spelling_is_rejected():
    with pytest.raises(ValueError, match="non-canonical numeral"):
        from_roman("IIII")


@pytest.mark.parametrize(
    ("number", "numeral"),
    [(5, "V"), (50, "L"), (100, "C"), (400, "CD"), (500, "D"), (900, "CM")],
)
def test_to_roman_writes_each_symbol_and_pair_from_the_table(number, numeral):
    assert to_roman(number) == numeral
