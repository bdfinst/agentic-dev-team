"""Scaling rules: kitchen rounding, validation and shopping totals."""

from __future__ import annotations

from recipes.model import Ingredient, Recipe


def scale_amount(amount: float, factor: float) -> float:
    """Scale an amount, rounding to whole units when large and to quarters when small."""
    scaled = amount * factor
    if scaled >= 10:
        return float(round(scaled))
    return round(scaled * 4) / 4


def has_amount(ingredient: Ingredient) -> bool:
    """Return whether the ingredient has a positive amount."""
    return ingredient.amount > 0


def has_unit(ingredient: Ingredient) -> bool:
    """Return whether the ingredient names a unit."""
    return bool(ingredient.unit.strip())


def check_ingredient(ingredient: Ingredient) -> list[str]:
    """Return the reasons an ingredient cannot be scaled; empty when it can."""
    problems = []
    if not has_amount(ingredient):
        problems.append(f"{ingredient.name} has no amount")
    if not has_unit(ingredient):
        problems.append(f"{ingredient.name} has no unit")
    return problems


def shopping_total(recipe: Recipe, servings: int) -> float:
    """Sum the scaled amounts of every required ingredient that has an amount and a unit."""
    factor = servings / recipe.servings
    total = 0.0
    for ingredient in recipe.ingredients:
        if ingredient.is_optional:
            continue
        if not has_amount(ingredient):
            continue
        if not has_unit(ingredient):
            continue
        scaled = ingredient.amount * factor
        if scaled >= 10:
            quantity = float(round(scaled))
        else:
            quantity = round(scaled * 4) / 4
        total += quantity
    return total


def count_scalable(recipe: Recipe) -> int:
    """Count the required ingredients that can be scaled."""
    count = 0
    for ingredient in recipe.ingredients:
        if ingredient.is_optional:
            continue
        if not has_amount(ingredient):
            continue
        if not check_ingredient(ingredient):
            count += 1
    return count
