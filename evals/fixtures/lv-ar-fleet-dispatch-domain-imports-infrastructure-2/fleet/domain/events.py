"""Events the routing context publishes for the maintenance context."""

from __future__ import annotations

from dataclasses import dataclass
import urllib.request


@dataclass(frozen=True)
class JobAssigned:
    job_id: str
    distance_km: float
