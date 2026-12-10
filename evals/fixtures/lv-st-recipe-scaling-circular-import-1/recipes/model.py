"""Recipe data types."""

from __future__ import annotations

from dataclasses import dataclass, field
from recipes.rules import scale_amount


@dataclass(frozen=True)
class Ingredient:
    name: str
    amount: float
    unit: str
    is_optional: bool = False


@dataclass
class Recipe:
    title: str
    servings: int
    ingredients: list[Ingredient] = field(default_factory=list)
