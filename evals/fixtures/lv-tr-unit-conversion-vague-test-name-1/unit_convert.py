"""Temperature and length conversions between a few common units."""

ABSOLUTE_ZERO_C = -273.15
METERS_PER_UNIT = {"m": 1.0, "km": 1000.0, "mi": 1609.344, "ft": 0.3048}


def to_celsius(value, unit):
    if unit == "C":
        celsius = value
    elif unit == "F":
        celsius = (value - 32) * 5 / 9
    elif unit == "K":
        celsius = value - 273.15
    else:
        raise ValueError(f"unknown temperature unit: {unit}")
    if celsius < ABSOLUTE_ZERO_C:
        raise ValueError("temperature is below absolute zero")
    return celsius


def convert_temperature(value, from_unit, to_unit):
    celsius = to_celsius(value, from_unit)
    if to_unit == "C":
        return celsius
    if to_unit == "F":
        return celsius * 9 / 5 + 32
    if to_unit == "K":
        return celsius + 273.15
    raise ValueError(f"unknown target unit: {to_unit}")


def convert_length(value, from_unit, to_unit):
    for unit in (from_unit, to_unit):
        if unit not in METERS_PER_UNIT:
            raise ValueError(f"unknown length unit: {unit}")
    return value * METERS_PER_UNIT[from_unit] / METERS_PER_UNIT[to_unit]
