"""Scale recipe ingredient quantities and convert common kitchen units."""

from pathlib import Path

GRAMS_PER_OUNCE = 28.35
SERVINGS_CEILING = 100
ROUNDING_PLACES = 1


def scale(quantity: float, from_servings: int, to_servings: int) -> float:
    if from_servings < 1 or to_servings < 1:
        raise ValueError("servings must be positive")
    if to_servings > SERVINGS_CEILING:
        raise ValueError("too many servings")
    return round(quantity * to_servings / from_servings, ROUNDING_PLACES)


def to_grams(ounces: float) -> float:
    return round(ounces * GRAMS_PER_OUNCE, ROUNDING_PLACES)


def parse_ingredient(row: str) -> tuple[str, float, str]:
    """`name: quantity unit`, such as `flour: 2.5 cups`."""
    name, _, rest = row.partition(":")
    quantity, _, unit = rest.strip().partition(" ")
    if not name.strip() or not unit:
        raise ValueError(f"bad ingredient row: {row}")
    return name.strip(), float(quantity), unit.strip()


def scale_recipe(rows: list[str], from_servings: int, to_servings: int) -> list[str]:
    scaled = []
    for row in rows:
        name, quantity, unit = parse_ingredient(row)
        amount = scale(quantity, from_servings, to_servings)
        scaled.append(f"{name}: {amount:g} {unit}")
    return scaled


def shopping_list(pantry, rows: list[str]) -> list[str]:
    """Names in `rows` the `pantry.has(name)` check reports as missing."""
    return [parse_ingredient(row)[0] for row in rows if not pantry.has(parse_ingredient(row)[0])]


def save_list(path: Path, names: list[str]) -> None:
    path.write_text("\n".join(names) + "\n")
