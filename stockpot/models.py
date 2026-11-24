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
    # A second place to buy it, with that supplier's own price (0 = none set).
    backup_supplier_id: Optional[int] = None
    backup_unit_cost_cents: int = 0
    backup_supplier_name: str = ""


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
    supplier_id: Optional[int] = None  # which supplier a delivery came from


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
    supplier_contact: str = ""
    supplier_id: Optional[int] = None
    edited: bool = False  # the manager changed the amount, price or supplier
    from_backup: bool = False  # buying from the backup supplier this time
    other_option: str = ""  # e.g. "Costco $1.50", the supplier not chosen


@dataclass
class ReorderOverride:
    """A one-off change to the next order for one ingredient.

    None means "use the normal value". Cleared when that ingredient's
    delivery is received, or by the manager.
    """

    ingredient_id: int
    quantity: Optional[float] = None
    unit_cost_cents: Optional[int] = None
    use_backup: bool = False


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


@dataclass
class Staff:
    """A person who can be scheduled."""

    staff_id: int
    name: str
    role: str
    is_active: bool = True
    hourly_rate_cents: int = 0
    phone: str = ""


@dataclass
class Shift:
    """One person's shift on one day (24-hour HH:MM strings)."""

    shift_id: int
    staff_id: int
    shift_date: str
    start_time: str
    end_time: str
    note: str = ""
    hourly_rate_cents: int = 0


@dataclass
class ExpenseLine:
    """One row of the expense ledger: a delivery or a shift's wages."""

    date: str
    kind: str  # "Delivery" or "Wages"
    description: str
    amount_cents: int
    txn_id: Optional[int] = None  # set for deliveries
    staff_id: Optional[int] = None  # set for wages


@dataclass
class ExpenseSummary:
    """Everything spent in one month."""

    month: str
    supplies_cents: int
    labor_cents: int
    total_cents: int
    supplies_by_category: list  # [(category, cents)]
    labor_by_person: list  # [(name, hours, cents)]
    ledger: list  # [ExpenseLine], newest first
