import pytest
from unit_convert import ABSOLUTE_ZERO_C, convert_length, convert_temperature


def test_water_boils_at_212_fahrenheit():
    assert convert_temperature(100, "C", "F") == 212


def test_water_freezes_at_32_fahrenheit():
    assert convert_temperature(0, "C", "F") == 32


def test_celsius_to_kelvin_adds_the_offset():
    assert convert_temperature(25, "C", "K") == pytest.approx(298.15)


def test_converting_to_the_same_unit_returns_the_value():
    assert convert_temperature(21.5, "C", "C") == 21.5


def test_coldest_possible_celsius_converts_to_the_kelvin_origin():
    assert convert_temperature(ABSOLUTE_ZERO_C, "C", "K") == pytest.approx(0)


def test_fahrenheit_round_trips_through_celsius():
    celsius = convert_temperature(98.6, "F", "C")
    assert convert_temperature(celsius, "C", "F") == pytest.approx(98.6)


@pytest.mark.parametrize(
    ("value", "from_unit", "to_unit", "expected"),
    [(1, "km", "m", 1000), (3, "ft", "m", 0.9144), (1, "mi", "km", 1.609344)],
)
def test_length_conversion_uses_meters_as_the_pivot(
    value, from_unit, to_unit, expected
):
    """Length conversion uses meters as the pivot."""
    assert convert_length(value, from_unit, to_unit) == pytest.approx(expected)


def test_length_of_zero_is_zero_in_any_unit():
    assert convert_length(0, "mi", "ft") == 0


def test_unknown_temperature_unit_is_rejected():
    with pytest.raises(ValueError, match="unknown temperature unit"):
        convert_temperature(10, "R", "C")


def test_unknown_target_unit_is_rejected():
    with pytest.raises(ValueError, match="unknown target unit"):
        convert_temperature(10, "C", "X")


def test_temperature_past_the_coldest_possible_value_is_rejected():
    with pytest.raises(ValueError, match="below absolute zero"):
        convert_temperature(-300, "C", "K")


def test_unknown_length_unit_is_rejected():
    with pytest.raises(ValueError, match="unknown length unit"):
        convert_length(1, "yd", "m")


def test_kelvin_to_celsius_subtracts_the_offset():
    assert convert_temperature(273.15, "K", "C") == pytest.approx(0)


def test_unknown_target_length_unit_is_rejected():
    with pytest.raises(ValueError, match="unknown length unit"):
        convert_length(1, "m", "yd")



def test_fahrenheit_converts_to_kelvin():
    assert convert_temperature(32, "F", "K") == pytest.approx(273.15)
