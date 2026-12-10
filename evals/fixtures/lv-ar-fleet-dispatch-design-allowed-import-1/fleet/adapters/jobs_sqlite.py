"""SQLite adapter for the JobStore port."""

from __future__ import annotations

import sqlite3

from fleet.application.assign_job import JobStore
from fleet.domain.routing import Job
from fleet.domain.events import JobAssigned


class JobsSqlite(JobStore):
    def __init__(self, path: str) -> None:
        self._connection = sqlite3.connect(path)
        self._connection.execute(
            "CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, distance_km REAL, assigned INTEGER)"
        )

    def save(self, job: Job) -> None:
        """Insert or replace the stored job."""
        self._connection.execute(
            "INSERT OR REPLACE INTO jobs VALUES (?, ?, ?)",
            (job.job_id, job.distance_km, int(job.assigned)),
        )
        self._connection.commit()
