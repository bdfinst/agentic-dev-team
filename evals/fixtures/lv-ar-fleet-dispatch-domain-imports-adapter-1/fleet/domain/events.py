"""Events the routing context publishes for the maintenance context."""

from __future__ import annotations

from dataclasses import dataclass
from fleet.adapters.jobs_sqlite import JobsSqlite


@dataclass(frozen=True)
class JobAssigned:
    job_id: str
    distance_km: float
