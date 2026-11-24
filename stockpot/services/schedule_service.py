"""Staff scheduling: who works which day, one shift per person per day."""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Optional

from stockpot.data.database import Database
from stockpot.data.repositories import ShiftRepository, StaffRepository
from stockpot.errors import ValidationError
from stockpot.models import Shift, Staff
from stockpot.money import line_cost

DEFAULT_ROLES = ["Server", "Cook", "Host", "Bartender", "Dishwasher", "Manager"]
_TIME = re.compile(r"^\s*(\d{1,2})(?::(\d{2}))?\s*([ap]\.?m?\.?)?\s*$", re.I)


def parse_time(text: str) -> str:
    """Turn '9:30 AM', '5pm', '17:00' into 'HH:MM'. Raises ValidationError."""
    m = _TIME.match(text or "")
    if not m:
        raise ValidationError("Time must look like 9:00 AM or 17:00.")
    hour, minute, ampm = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if ampm:
        if not 1 <= hour <= 12:
            raise ValidationError("With AM or PM the hour must be 1 to 12.")
        hour = hour % 12 + (12 if ampm.lower().startswith("p") else 0)
    if hour > 23 or minute > 59:
        raise ValidationError("That time does not exist.")
    return f"{hour:02d}:{minute:02d}"


def short_time(hhmm: str) -> str:
    """'09:00' -> '9a', '17:30' -> '5:30p'."""
    h, m = int(hhmm[:2]), int(hhmm[3:])
    suffix = "a" if h < 12 else "p"
    h12 = h % 12 or 12
    return f"{h12}{'' if m == 0 else f':{m:02d}'}{suffix}"


def hours_between(start: str, end: str) -> float:
    """Length of a shift in hours."""
    s = int(start[:2]) * 60 + int(start[3:])
    e = int(end[:2]) * 60 + int(end[3:])
    return (e - s) / 60


def shift_pay_cents(shift: Shift) -> int:
    """Wages for one shift: hours x the rate it was scheduled at."""
    return line_cost(hours_between(shift.start_time, shift.end_time), shift.hourly_rate_cents)


def week_start(day: date) -> date:
    """The Monday of the week containing day."""
    return day - timedelta(days=day.weekday())


class ScheduleService:
    """Staff and shift rules."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self.staff = StaffRepository(db)
        self.shifts = ShiftRepository(db)

    # ---- staff ----
    @staticmethod
    def _clean(name: str, role: str) -> tuple[str, str]:
        name, role = (name or "").strip(), (role or "").strip()
        if not 1 <= len(name) <= 60:
            raise ValidationError("Name must be 1-60 characters.")
        if not 1 <= len(role) <= 30:
            raise ValidationError("Role must be 1-30 characters.")
        return name, role

    @staticmethod
    def _rate(rate_cents: int) -> int:
        if not isinstance(rate_cents, int) or rate_cents < 0:
            raise ValidationError("Hourly pay must be zero or more.")
        if rate_cents > 100_000:
            raise ValidationError("Hourly pay looks too high. Enter dollars per hour.")
        return rate_cents

    @staticmethod
    def _phone(phone: str) -> str:
        """Allow the usual ways of writing a phone number, nothing else."""
        phone = " ".join((phone or "").split())
        if len(phone) > 30:
            raise ValidationError("Phone number must be 30 characters or fewer.")
        allowed = set("0123456789 +-().x")
        if phone and (set(phone.lower()) - allowed or not any(c.isdigit() for c in phone)):
            raise ValidationError("Phone number can only have digits, spaces and + - ( ) .")
        return phone

    def add_staff(
        self, name: str, role: str, hourly_rate_cents: int = 0, phone: str = ""
    ) -> int:
        """Add a person to the schedule."""
        n, r = self._clean(name, role)
        return self.staff.add(n, r, self._rate(hourly_rate_cents), self._phone(phone))

    def update_staff(
        self, staff_id: int, name: str, role: str, hourly_rate_cents: int = 0,
        phone: str = "",
    ) -> None:  # fmt: skip
        """Change a person's name, role, pay or phone (past shifts keep their rate)."""
        self.staff.get(staff_id)
        n, r = self._clean(name, role)
        self.staff.update(staff_id, n, r, self._rate(hourly_rate_cents), self._phone(phone))

    def set_staff_active(self, staff_id: int, active: bool) -> None:
        """Remove from (or return to) the schedule; shift history is kept."""
        self.staff.get(staff_id)
        self.staff.set_active(staff_id, active)

    def list_staff(self) -> list[Staff]:
        """Active staff, grouped by role."""
        return self.staff.list()

    # ---- shifts ----
    def save_shift(
        self,
        staff_id: int,
        day: date,
        start: str,
        end: str,
        note: str = "",
        hourly_rate_cents: Optional[int] = None,
    ) -> int:
        """Create or replace the person's shift; pay defaults to their current rate."""
        person = self.staff.get(staff_id)
        if not person.is_active:
            raise ValidationError(f"{person.name} is no longer on the schedule.")
        if not isinstance(day, date):
            raise ValidationError("Date is not valid.")
        s, e = parse_time(start), parse_time(end)
        if e <= s:
            raise ValidationError(
                "The shift must end after it starts. Shifts cannot run past midnight."
            )
        note = (note or "").strip()
        if len(note) > 100:
            raise ValidationError("Note must be 100 characters or fewer.")
        rate = person.hourly_rate_cents if hourly_rate_cents is None else self._rate(hourly_rate_cents)
        return self.shifts.upsert(staff_id, day.isoformat(), s, e, note, rate)

    def delete_shift(self, staff_id: int, day: date) -> None:
        """Remove a shift."""
        self.shifts.delete(staff_id, day.isoformat())

    def get_shift(self, staff_id: int, day: date) -> Optional[Shift]:
        """The person's shift that day, if any."""
        return self.shifts.get(staff_id, day.isoformat())

    def get_week(self, monday: date) -> dict[tuple[int, str], Shift]:
        """All shifts Monday through Sunday, keyed by (staff_id, ISO date)."""
        sunday = monday + timedelta(days=6)
        rows = self.shifts.between(monday.isoformat(), sunday.isoformat())
        return {(s.staff_id, s.shift_date): s for s in rows}

    def week_hours(self, monday: date) -> dict[int, float]:
        """Scheduled hours per person for the week."""
        totals: dict[int, float] = {}
        for s in self.get_week(monday).values():
            totals[s.staff_id] = totals.get(s.staff_id, 0) + hours_between(
                s.start_time, s.end_time
            )
        return totals

    def week_pay(self, monday: date) -> dict[int, int]:
        """Scheduled wages in cents per person for the week."""
        totals: dict[int, int] = {}
        for sh in self.get_week(monday).values():
            totals[sh.staff_id] = totals.get(sh.staff_id, 0) + shift_pay_cents(sh)
        return totals
