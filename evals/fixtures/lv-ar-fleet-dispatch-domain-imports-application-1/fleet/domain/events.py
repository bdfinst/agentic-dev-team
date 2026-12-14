"""Events the routing context publishes for the maintenance context."""

from __future__ import annotations

from dataclasses import dataclass
from fleet.application.assign_job import MapsService


@dataclass(frozen=True)
class JobAssigned:
    job_id: str
    distance_km: float
