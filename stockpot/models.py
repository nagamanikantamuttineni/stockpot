"""Plain data classes passed between layers."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

UNITS = [
    "each", "lb", "oz", "kg", "g", "gal", "qt", "L",
    "case", "bag", "bottle", "can", "dozen",
]  # fmt: skip
TXN_TYPES = ("RECEIVE", "USE", "WASTE", "ADJUST")


@dataclass
class Category:
    """A grouping for ingredients."""

    category_id: int
    name: str


@dataclass
class Supplier:
    """A vendor the restaurant buys from."""

    supplier_id: int
    name: str
    phone: Optional[str] = None
    email: Optional[str] = None
    notes: Optional[str] = None


@dataclass
class Ingredient:
    """Anything the restaurant stocks and reorders."""

    ingredient_id: int
    name: str
    category_id: int
    supplier_id: Optional[int]
    unit: str
    quantity_on_hand: float
    reorder_level: float
    par_level: float
    unit_cost_cents: int
    is_active: bool = True
    created_at: str = ""
    category_name: str = ""
    supplier_name: str = ""


@dataclass
class StockTransaction:
    """A logged change to quantity on hand."""

    txn_id: int
    ingredient_id: int
    txn_type: str
    quantity: float
    unit_cost_cents: int
    total_cost_cents: int
    txn_date: str
    note: str = ""
    ingredient_name: str = ""
    unit: str = ""


@dataclass
class MonthlyBudget:
    """Planned supply spending for one month."""

    month: str
    amount_cents: int


@dataclass
class ReorderLine:
    """One suggested purchase."""

    supplier: str
    ingredient_id: int
    ingredient: str
    unit: str
    on_hand: float
    reorder_level: float
    par_level: float
    suggested_qty: float
    unit_cost_cents: int
    estimated_cost_cents: int


@dataclass
class BudgetSummary:
    """Budget vs. actual spending for a month."""

    month: str
    budget_cents: int
    spent_cents: int
    remaining_cents: int
    percent_used: Optional[float]
    waste_cents: int
    status: str  # NO BUDGET / OK / WARNING / OVER
