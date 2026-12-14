"""Use case: assign a job through the ports the application layer declares."""

from __future__ import annotations

from typing import Protocol

from fleet.domain.routing import Job
from fleet.adapters.jobs_sqlite import JobsSqlite


class MapsService(Protocol):
    def eta(self, job_id: str, distance_km: float) -> bool: ...


class JobStore(Protocol):
    def save(self, job: Job) -> None: ...


class AssignJob:
    def __init__(self, store: JobStore, gateway: MapsService) -> None:
        self._store = store
        self._gateway = gateway

    def execute(self, job: Job) -> bool:
        """Run the use case and report whether the job was stored."""
        event = job.assign()
        if not self._gateway.eta(event.job_id, event.distance_km):
            return False
        self._store.save(job)
        return True
