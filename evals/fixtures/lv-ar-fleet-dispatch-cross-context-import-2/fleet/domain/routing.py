"""Routing context: the job and the rule for assign it."""

from __future__ import annotations

from dataclasses import dataclass

from fleet.domain.events import JobAssigned
from fleet.domain.maintenance import ServiceVisit


@dataclass
class Job:
    job_id: str
    distance_km: float
    assigned: bool = False

    def assign(self) -> JobAssigned:
        """Mark the job as assigned and return the event that announces it."""
        if self.distance_km <= 0:
            raise ValueError("a job needs a positive distance")
        self.assigned = True
        return JobAssigned(self.job_id, self.distance_km)
