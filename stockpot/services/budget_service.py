"""Monthly budget storage and spending calculations."""
from __future__ import annotations

import re

from stockpot.data.database import Database
from stockpot.data.repositories import BudgetRepository, TransactionRepository
from stockpot.errors import ValidationError
from stockpot.models import BudgetSummary

_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


class BudgetService:
    """Budget vs. actual spending, derived from RECEIVE transactions."""

    def __init__(self, db: Database, warning_pct: int = 80) -> None:
        self.budgets = BudgetRepository(db)
        self.transactions = TransactionRepository(db)
        self.warning_pct = warning_pct

    @staticmethod
    def _month(month: str) -> str:
        if not _MONTH.match(month or ""):
            raise ValidationError("Month must look like YYYY-MM.")
        return month

    def set_budget(self, month: str, amount_cents: int) -> None:
        """Insert or update the month's budget."""
        self._month(month)
        if not isinstance(amount_cents, int) or amount_cents < 0:
            raise ValidationError("Budget must be zero or more.")
        self.budgets.upsert(month, amount_cents)

    def get_summary(self, month: str) -> BudgetSummary:
        """Budget, spent, remaining, percent used, waste value and status."""
        self._month(month)
        b = self.budgets.get(month)
        budget = b.amount_cents if b else 0
        spent = self.transactions.sum_cost("RECEIVE", month)
        waste = self.transactions.sum_cost("WASTE", month)
        pct = spent / budget * 100 if budget > 0 else None
        if budget == 0:
            status = "NO BUDGET"
        elif pct < self.warning_pct:
            status = "OK"
        elif pct <= 100:
            status = "WARNING"
        else:
            status = "OVER"
        return BudgetSummary(month, budget, spent, budget - spent, pct, waste, status)

    def spending_by_category(self, month: str) -> list[tuple[str, int]]:
        """RECEIVE totals grouped by category, highest first."""
        return self.transactions.spend_by_category(self._month(month))
