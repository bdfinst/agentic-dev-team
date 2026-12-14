"""Convert between integers and Roman numerals."""

LARGEST_NUMERAL = 3999
SYMBOLS = (
    (1000, "M"),
    (900, "CM"),
    (500, "D"),
    (400, "CD"),
    (100, "C"),
    (90, "XC"),
    (50, "L"),
    (40, "XL"),
    (10, "X"),
    (9, "IX"),
    (5, "V"),
    (4, "IV"),
    (1, "I"),
)


def to_roman(number):
    if not 1 <= number <= LARGEST_NUMERAL:
        raise ValueError("number out of range")
    parts = []
    for value, symbol in SYMBOLS:
        count, number = divmod(number, value)
        parts.append(symbol * count)
    return "".join(parts)


def from_roman(text):
    total = 0
    position = 0
    for value, symbol in SYMBOLS:
        while text.startswith(symbol, position):
            total += value
            position += len(symbol)
    if position != len(text) or not text:
        raise ValueError("invalid numeral")
    if to_roman(total) != text:
        raise ValueError("non-canonical numeral")
    return total
