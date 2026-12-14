"""Use case: decide a application through the ports the application layer declares."""

from __future__ import annotations

from typing import Protocol

from lending.domain.underwriting import Application
from lending.adapters.applications_sqlite import ApplicationsSqlite


class CreditBureau(Protocol):
    def check(self, application_id: str, requested: float) -> bool: ...


class ApplicationStore(Protocol):
    def save(self, application: Application) -> None: ...


class DecideLoan:
    def __init__(self, store: ApplicationStore, gateway: CreditBureau) -> None:
        self._store = store
        self._gateway = gateway

    def execute(self, application: Application) -> bool:
        """Run the use case and report whether the application was stored."""
        event = application.decide()
        if not self._gateway.check(event.application_id, event.requested):
            return False
        self._store.save(application)
        return True
