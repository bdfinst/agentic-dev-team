from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Carrier:
    code: str
    base_cents: int
    per_kg_cents: int
    max_kg: int


CARRIERS = {
    "post": Carrier("post", 400, 120, 20),
    "courier": Carrier("courier", 900, 80, 70),
}
