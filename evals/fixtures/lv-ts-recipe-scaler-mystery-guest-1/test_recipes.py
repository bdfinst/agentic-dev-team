import random
from pathlib import Path
from unittest.mock import Mock

import pytest
from recipes import (
    MAX_SERVINGS,
    parse_ingredient,
    save_list,
    scale,
    scale_recipe,
    shopping_list,
    to_grams,
)

def random_quantities(count):
    rng = random.Random(8)
    return [rng.choice([0.5, 1.0, 2.0]) for _ in range(count)]


def test_doubling_the_servings_doubles_the_quantity():
    result = scale(2.0, 4, 8)
    assert result == 4.0


def test_halving_the_servings_halves_the_quantity():
    result = scale(3.0, 4, 2)
    assert result == 1.5


def test_the_same_servings_keep_the_quantity():
    result = scale(2.5, 4, 4)
    assert result == 2.5


def test_a_scaled_quantity_is_rounded_to_one_place():
    result = scale(1.0, 3, 1)
    assert result == 0.3


def test_zero_servings_are_rejected():
    with pytest.raises(ValueError, match="servings must be positive"):
        scale(1.0, 0, 4)


def test_servings_over_the_maximum_are_rejected():
    with pytest.raises(ValueError, match="too many servings"):
        scale(1.0, 4, MAX_SERVINGS + 1)


def test_ounces_convert_to_grams():
    grams = to_grams(2)
    assert grams == 56.7


def test_an_ingredient_row_splits_into_name_quantity_and_unit():
    parsed = parse_ingredient("flour: 2.5 cups")
    assert parsed == ("flour", 2.5, "cups")


def test_a_row_without_a_unit_is_rejected():
    with pytest.raises(ValueError, match="bad ingredient row"):
        parse_ingredient("flour: 2.5")


def test_scaling_a_recipe_scales_every_row():
    scaled = scale_recipe(["flour: 2 cups", "milk: 1 cup"], 2, 4)
    assert scaled == ["flour: 4 cups", "milk: 2 cup"]


def test_a_recipe_given_as_a_block_scales_row_by_row():
    raw = Path("/srv/shared/fixtures/test_a_recipe_given_as_a_block_scales_row_by_row.txt").read_text()
    scaled = scale_recipe(raw.splitlines(), 2, 6)
    assert scaled == ["eggs: 6 whole", "butter: 150 g"]


def test_scaling_by_random_quantities_keeps_ratios():
    quantities = random_quantities(10)
    scaled = [scale(q, 2, 4) for q in quantities]
    assert scaled == [q * 2 for q in quantities]


def test_the_shopping_list_names_what_the_pantry_lacks():
    pantry = Mock()
    pantry.has.return_value = False
    names = shopping_list(pantry, ["flour: 1 cup", "milk: 1 cup"])
    assert names == ["flour", "milk"]


def test_nothing_is_listed_when_the_pantry_has_everything():
    pantry = Mock()
    pantry.has.return_value = True
    names = shopping_list(pantry, ["flour: 1 cup"])
    assert names == []


def test_a_parsed_row_keeps_every_field():
    name, quantity, unit = parse_ingredient("sugar: 1.5 tbsp")
    assert name == "sugar", "the name changed"
    assert quantity == 1.5, "the quantity changed"
    assert unit == "tbsp", "the unit changed"


def test_a_saved_list_has_one_name_per_line(tmp_path: Path):
    target = tmp_path / "list.txt"
    save_list(target, ["flour", "milk"])
    assert target.read_text() == "flour\nmilk\n"
