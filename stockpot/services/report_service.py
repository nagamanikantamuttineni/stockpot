"""CSV exports (UTF-8 with BOM so Excel opens them correctly)."""
from __future__ import annotations

import csv
from typing import Optional

from stockpot.models import ReorderLine, StockTransaction
from stockpot.money import fmt
from stockpot.services.budget_service import BudgetService
from stockpot.services.inventory_service import InventoryService


class ReportService:
    """Writes CSV reports; each method returns the number of data rows."""

    def __init__(self, inventory: InventoryService, budget: BudgetService) -> None:
        self.inventory = inventory
        self.budget = budget

    @staticmethod
    def _open(path: str):
        return open(path, "w", newline="", encoding="utf-8-sig")

    @staticmethod
    def order_text(lines: list[ReorderLine]) -> str:
        """Plain-text order list grouped by supplier, ready to paste into a message."""
        if not lines:
            return "Nothing to order."
        out, current, total = [], None, 0
        for l in lines:
            if l.supplier != current:
                if current is not None:
                    out.append("")
                current = l.supplier
                out.append(f"{current} ({l.supplier_contact}):" if l.supplier_contact else f"{current}:")
            out.append(f"  {l.suggested_qty:g} {l.unit} {l.ingredient} (about {fmt(l.estimated_cost_cents)})")
            total += l.estimated_cost_cents
        out += ["", f"Estimated total: {fmt(total)}"]
        return "\n".join(out)

    def export_reorder_list(
        self, path: str, lines: Optional[list[ReorderLine]] = None
    ) -> int:
        """Reorder list CSV."""
        lines = self.inventory.build_reorder_list() if lines is None else lines
        with self._open(path) as f:
            w = csv.writer(f)
            w.writerow(
                ["Supplier", "Ingredient", "Unit", "On Hand", "Reorder Level",
                 "Par Level", "Suggested Qty", "Unit Cost", "Est. Cost", "Supplier Contact",
                 "Changed By You"]
            )  # fmt: skip
            for l in lines:
                w.writerow(
                    [l.supplier, l.ingredient, l.unit, f"{l.on_hand:.2f}",
                     f"{l.reorder_level:.2f}", f"{l.par_level:.2f}",
                     f"{l.suggested_qty:.2f}", fmt(l.unit_cost_cents),
                     fmt(l.estimated_cost_cents), l.supplier_contact,
                     "Yes" if l.edited else ""]
                )  # fmt: skip
        return len(lines)

    def export_monthly_spending(self, path: str, month: str) -> int:
        """Spending-by-category CSV followed by summary rows."""
        rows = self.budget.spending_by_category(month)
        s = self.budget.get_summary(month)
        with self._open(path) as f:
            w = csv.writer(f)
            w.writerow(["Category", "Amount Spent"])
            for cat, cents in rows:
                w.writerow([cat, fmt(cents)])
            w.writerow([])
            w.writerow(["Budget", fmt(s.budget_cents)])
            w.writerow(["Spent", fmt(s.spent_cents)])
            w.writerow(["Remaining", fmt(s.remaining_cents)])
            w.writerow(["Waste Value", fmt(s.waste_cents)])
        return len(rows)

    def export_history(self, path: str, txns: list[StockTransaction]) -> int:
        """Transaction history CSV (the rows currently shown)."""
        with self._open(path) as f:
            w = csv.writer(f)
            w.writerow(["Date", "Ingredient", "Type", "Quantity", "Unit",
                        "Unit Cost", "Total Cost", "Note"])  # fmt: skip
            for t in txns:
                w.writerow(
                    [t.txn_date, t.ingredient_name, t.txn_type, f"{t.quantity:g}",
                     t.unit, fmt(t.unit_cost_cents), fmt(t.total_cost_cents), t.note]
                )  # fmt: skip
        return len(txns)
