"""Maintenance context: reacts to the JobAssigned event."""

from __future__ import annotations

from dataclasses import dataclass

from fleet.domain.events import JobAssigned
from fleet.application.assign_job import MapsService


@dataclass
class ServiceVisit:
    job_id: str
    depot: str
    booked: bool = False

    @classmethod
    def for_job(cls, event: JobAssigned, depot: str) -> ServiceVisit:
        """Create the ServiceVisit that follows an event."""
        return cls(event.job_id, depot)

    def book(self) -> None:
        """Mark the ServiceVisit as booked."""
        self.booked = True
