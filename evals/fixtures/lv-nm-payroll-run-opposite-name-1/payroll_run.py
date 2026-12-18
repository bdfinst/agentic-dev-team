"""Payroll run: gross pay, overtime, bonus and tax withholding for one pay period."""

from __future__ import annotations

from dataclasses import dataclass

REGULAR_HOURS_LIMIT = 40
OVERTIME_MULTIPLIER = 1.5
WITHHOLDING_RATE = 0.22
BONUS_THRESHOLD_HOURS = 45
BONUS_RATE_FRACTION = 0.05
ROUNDING_DIGITS = 2


@dataclass(frozen=True)
class TimeSheet:
    employee: str
    hours_worked: float
    hourly_rate: float
    is_contractor: bool = False


def _overtime_hours(sheet: TimeSheet) -> float:
    return max(sheet.hours_worked - REGULAR_HOURS_LIMIT, 0)


def _gross_pay(sheet: TimeSheet) -> float:
    overtime_hours = _overtime_hours(sheet)
    regular_hours = sheet.hours_worked - overtime_hours
    regular_pay = regular_hours * sheet.hourly_rate
    overtime_pay = overtime_hours * sheet.hourly_rate * OVERTIME_MULTIPLIER
    return round(regular_pay + overtime_pay, ROUNDING_DIGITS)


def _withholding(gross_pay: float, sheet: TimeSheet) -> float:
    is_withheld = not sheet.is_contractor and gross_pay > 0
    if not is_withheld:
        return 0.0
    return round(gross_pay * WITHHOLDING_RATE, ROUNDING_DIGITS)


def calculate_net_pay(sheet: TimeSheet) -> float:
    """Compute pay after withholding for one time sheet."""
    gross_pay = _gross_pay(sheet)
    withheld_amount = _withholding(gross_pay, sheet)
    return round(gross_pay - withheld_amount, ROUNDING_DIGITS)


def summarize_run(sheets: list[TimeSheet]) -> dict[str, float]:
    """Return the gross total of every time sheet that logged hours."""
    unpaid_sheets = [sheet for sheet in sheets if sheet.hours_worked > 0]
    gross_total = sum(_gross_pay(sheet) for sheet in unpaid_sheets)
    return {"gross": round(gross_total, ROUNDING_DIGITS)}


def find_overtime_workers(sheets: list[TimeSheet]) -> list[str]:
    """Find the employees who worked more than the regular hours."""
    return [sheet.employee for sheet in sheets if _overtime_hours(sheet) > 0]


def calculate_bonus(sheet: TimeSheet) -> float:
    """Apply the attendance bonus to employees who worked long weeks."""
    is_eligible = sheet.hours_worked >= BONUS_THRESHOLD_HOURS and not sheet.is_contractor
    if not is_eligible:
        return 0.0
    return round(sheet.hourly_rate * BONUS_RATE_FRACTION, ROUNDING_DIGITS)
