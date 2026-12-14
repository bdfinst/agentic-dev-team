"""Scaling service: scales recipes and prints cards."""

from __future__ import annotations

from typing import Protocol

from recipes.model import Recipe
from recipes.rules import check_ingredient, scale_amount


class Printer(Protocol):
    def line(self, text: str) -> None: ...


class Converter(Protocol):
    def to_grams(self, amount: float, unit: str) -> float: ...


class ConsolePrinter:
    def line(self, text: str) -> None:
        print(text)


class MetricConverter:
    def to_grams(self, amount: float, unit: str) -> float:
        return amount * 1000 if unit == "kg" else amount


class ScalingService:
    def __init__(self, printer: Printer, converter: Converter) -> None:
        self._printer = printer
        self._converter = converter

    def print_card(self, recipe: Recipe, servings: int) -> int:
        """Print the scaled ingredient lines and return how many were printed."""
        factor = servings / recipe.servings
        printed = 0
        for ingredient in recipe.ingredients:
            if not check_ingredient(ingredient):
                scaled = ingredient.amount * factor
                if scaled >= 10:
                    quantity = float(round(scaled))
                else:
                    quantity = round(scaled * 4) / 4
                self._printer.line(f"{quantity} {ingredient.unit} {ingredient.name}")
                printed += 1
        return printed

    def total_grams(self, recipe: Recipe, servings: int) -> float:
        """Return the weight of every valid ingredient after scaling."""
        factor = servings / recipe.servings
        grams = 0.0
        for ingredient in recipe.ingredients:
            if not check_ingredient(ingredient):
                scaled = scale_amount(ingredient.amount, factor)
                grams += self._converter.to_grams(scaled, ingredient.unit)
        return grams

    def largest_quantity(self, recipe: Recipe, servings: int) -> float:
        """Return the biggest scaled amount in the recipe."""
        factor = servings / recipe.servings
        largest = 0.0
        for ingredient in recipe.ingredients:
            if not check_ingredient(ingredient):
                largest = max(largest, scale_amount(ingredient.amount, factor))
        return largest
