"""All spending for a month: supply deliveries plus staff wages."""
from __future__ import annotations

import calendar
import re

from stockpot.data.database import Database
from stockpot.data.repositories import (
    ShiftRepository,
    StaffRepository,
    TransactionRepository,
)
from stockpot.errors import ValidationError
from stockpot.models import ExpenseLine, ExpenseSummary
from stockpot.services.inventory_service import InventoryService
from stockpot.services.schedule_service import hours_between, short_time, shift_pay_cents

_MONTH = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")


class ExpenseService:
    """Combines inventory deliveries and scheduled wages into one expense view."""

    def __init__(self, db: Database) -> None:
        self.txns = TransactionRepository(db)
        self.shifts = ShiftRepository(db)
        self.staff = StaffRepository(db)
        self.inventory = InventoryService(db)

    def get_month(self, month: str) -> ExpenseSummary:
        """Totals, breakdowns and a full ledger for YYYY-MM."""
        m = _MONTH.match(month or "")
        if not m:
            raise ValidationError("Month must look like YYYY-MM.")
        year, mon = int(m.group(1)), int(m.group(2))
        first = f"{month}-01"
        last = f"{month}-{calendar.monthrange(year, mon)[1]:02d}"

        ledger: list[ExpenseLine] = []
        for t in self.txns.list(txn_type="RECEIVE", date_from=first, date_to=last):
            ledger.append(
                ExpenseLine(
                    t.txn_date, "Delivery",
                    f"{t.ingredient_name}, {t.quantity:g} {t.unit}", t.total_cost_cents,
                    txn_id=t.txn_id,
                )  # fmt: skip
            )
        people = {p.staff_id: p for p in self.staff.list(include_inactive=True)}
        labor: dict[int, list] = {}
        for sh in self.shifts.between(first, last):
            cents = shift_pay_cents(sh)
            p = people[sh.staff_id]
            ledger.append(
                ExpenseLine(
                    sh.shift_date, "Wages",
                    f"{p.name} ({p.role}), {short_time(sh.start_time)}-{short_time(sh.end_time)}",
                    cents, staff_id=sh.staff_id,
                )  # fmt: skip
            )
            row = labor.setdefault(sh.staff_id, [p.name, 0.0, 0])
            row[1] += hours_between(sh.start_time, sh.end_time)
            row[2] += cents
        ledger.sort(key=lambda l: (l.date, l.kind), reverse=True)

        supplies = self.txns.sum_cost("RECEIVE", month)
        labor_total = sum(r[2] for r in labor.values())
        return ExpenseSummary(
            month=month,
            supplies_cents=supplies,
            labor_cents=labor_total,
            total_cents=supplies + labor_total,
            supplies_by_category=self.txns.spend_by_category(month),
            labor_by_person=sorted(
                ((n, h, c) for n, h, c in labor.values()), key=lambda x: -x[2]
            ),
            ledger=ledger,
        )

    def remove(self, line: ExpenseLine, force: bool = False) -> str:
        """Remove one ledger entry; returns a short description of what happened."""
        if line.kind == "Wages" and line.staff_id is not None:
            self.shifts.delete(line.staff_id, line.date)
            return "Shift removed."
        if line.kind == "Delivery" and line.txn_id is not None:
            self.inventory.void_delivery(line.txn_id, force)
            return "Delivery removed and stock adjusted."
        raise ValidationError("That entry cannot be removed.")
