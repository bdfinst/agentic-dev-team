"""Maintenance planning for a vehicle fleet: service intervals, due dates and downtime."""

from dataclasses import dataclass
from datetime import date, timedelta

SERVICE_KM = 15_000
SERVICE_DAYS = 365
WARNING_KM = 1_000
WARNING_DAYS = 30
RETIRE_KM = 300_000


@dataclass(frozen=True)
class Vehicle:
    plate: str
    odometer_km: int
    last_service_km: int
    last_service_on: date
    in_workshop: bool = False
    downtime_days: int = 0


def km_since_service(vehicle: Vehicle) -> int:
    return vehicle.odometer_km - vehicle.last_service_km


def days_since_service(vehicle: Vehicle, today: date) -> int:
    return (today - vehicle.last_service_on).days


def service_reached(vehicle: Vehicle, today: date, km_margin: int, days_margin: int) -> bool:
    return (
        km_since_service(vehicle) >= SERVICE_KM - km_margin
        or days_since_service(vehicle, today) >= SERVICE_DAYS - days_margin
    )


def service_due(vehicle: Vehicle, today: date) -> bool:
    return service_reached(vehicle, today, 0, 0)


def service_soon(vehicle: Vehicle, today: date) -> bool:
    return service_reached(vehicle, today, WARNING_KM, WARNING_DAYS)


def should_retire(vehicle: Vehicle) -> bool:
    return vehicle.odometer_km >= RETIRE_KM and not vehicle.in_workshop


def plate_key(plate: str) -> str:
    return plate.replace(" ", "").replace("-", "").upper()


def next_service_on(vehicle: Vehicle) -> date:
    return vehicle.last_service_on + timedelta(days=SERVICE_DAYS)


def due_now(fleet: list[Vehicle], today: date) -> list[Vehicle]:
    return [v for v in fleet if service_due(v, today)]


def due_soon(fleet: list[Vehicle], today: date) -> list[Vehicle]:
    return [v for v in fleet if service_soon(v, today) and not service_due(v, today)]


def total_downtime_days(fleet: list[Vehicle]) -> int:
    return sum(vehicle.downtime_days for vehicle in fleet)


def total_km(fleet: list[Vehicle]) -> int:
    return sum(vehicle.odometer_km for vehicle in fleet)


def highest_odometer(fleet: list[Vehicle]) -> int:
    return max(vehicle.odometer_km for vehicle in fleet)


def lowest_odometer(fleet: list[Vehicle]) -> int:
    return min(vehicle.odometer_km for vehicle in fleet)


def latest_service(fleet: list[Vehicle]) -> date:
    latest = fleet[0].last_service_on
    for vehicle in fleet:
        if vehicle.last_service_on > latest:
            latest = vehicle.last_service_on
    return latest


def any_in_workshop(fleet: list[Vehicle]) -> bool:
    return any(vehicle.in_workshop for vehicle in fleet)


def none_due(fleet: list[Vehicle], today: date) -> bool:
    return all(not service_due(vehicle, today) for vehicle in fleet)


def retirement_list(fleet: list[Vehicle]) -> list[str]:
    return [plate_key(vehicle.plate) for vehicle in fleet if should_retire(vehicle)]


def workshop_schedule(fleet: list[Vehicle], today: date) -> list[str]:
    rows = []
    for vehicle in due_now(fleet, today):
        rows.append(f"{plate_key(vehicle.plate)} since {next_service_on(vehicle)}")
    return rows


def fleet_status(fleet: list[Vehicle], today: date) -> str:
    due = len(due_now(fleet, today))
    soon = len(due_soon(fleet, today))
    return f"{due} due, {soon} due soon, {total_downtime_days(fleet)} days of downtime"
