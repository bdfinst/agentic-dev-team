import pytest
from kvparse import MAX_PAIRS, format_pairs, get_int, parse_pairs


def test_parse_pairs_reads_each_key_and_value():
    assert parse_pairs("host=db1;port=5432") == {"host": "db1", "port": "5432"}


def test_parse_pairs_trims_whitespace_around_keys_and_values():
    assert parse_pairs(" host = db1 ; port = 5432 ") == {"host": "db1", "port": "5432"}


def test_parse_pairs_of_an_empty_string_is_an_empty_dict():
    assert parse_pairs("") == {}


def test_parse_pairs_ignores_a_trailing_separator():
    assert parse_pairs("host=db1;") == {"host": "db1"}


def test_parse_pairs_keeps_equals_signs_inside_a_value():
    assert parse_pairs("query=a=b") == {"query": "a=b"}


def test_parse_pairs_accepts_exactly_the_maximum_number_of_pairs():
    text = ";".join(f"k{number}=v" for number in range(MAX_PAIRS))
    assert len(parse_pairs(text)) == MAX_PAIRS


def test_parse_pairs_rejects_one_pair_over_the_maximum():
    text = ";".join(f"k{number}=v" for number in range(MAX_PAIRS + 1))
    with pytest.raises(ValueError, match="too many pairs"):
        parse_pairs(text)


def test_parse_pairs_rejects_a_pair_without_an_equals_sign():
    """Parse pairs rejects a pair without an equals sign."""
    with pytest.raises(ValueError, match="missing '=' in pair: host"):
        parse_pairs("host")


def test_parse_pairs_rejects_a_blank_key():
    with pytest.raises(ValueError, match="pair has an empty key"):
        parse_pairs("=value")


def test_parse_pairs_rejects_a_repeated_key():
    with pytest.raises(ValueError, match="duplicate key: host"):
        parse_pairs("host=a;host=b")


def test_format_pairs_sorts_keys_so_output_is_stable():
    assert format_pairs({"port": "5432", "host": "db1"}) == "host=db1;port=5432"


def test_format_then_parse_returns_the_original_pairs():
    pairs = {"host": "db1", "port": "5432"}
    assert parse_pairs(format_pairs(pairs)) == pairs


def test_get_int_converts_a_present_value():
    assert get_int({"port": "5432"}, "port", 0) == 5432


def test_get_int_falls_back_to_the_default_for_a_missing_key():
    assert get_int({}, "port", 8080) == 8080


def test_get_int_rejects_a_non_numeric_value():
    with pytest.raises(ValueError, match="value for port is not an integer"):
        get_int({"port": "abc"}, "port", 0)
