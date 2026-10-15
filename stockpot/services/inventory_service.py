"""Ingredient management, stock movements, low-stock and reorder logic."""
from __future__ import annotations

from datetime import date
from typing import Optional

from stockpot.data.database import Database
from stockpot.data.repositories import (
    CategoryRepository,
    IngredientRepository,
    SupplierRepository,
    TransactionRepository,
)
from stockpot.errors import InsufficientStockError, StockAlreadyUsedError, ValidationError
from stockpot.models import (
    UNITS,
    Ingredient,
    ReorderLine,
    StockTransaction,
    Supplier,
)
from stockpot.money import line_cost


def _num(value, field: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{field} must be a number.") from None
    if number != number or number in (float("inf"), float("-inf")):
        raise ValidationError(f"{field} must be a number.")
    if abs(number) > 10_000_000:
        raise ValidationError(f"{field} is too large.")
    return round(number, 3)


def _check_date(d: date, field: str = "Date") -> str:
    if not isinstance(d, date):
        raise ValidationError(f"{field} is not a valid date.")
    if d > date.today():
        raise ValidationError(f"{field} cannot be in the future.")
    return d.isoformat()


class InventoryService:
    """All ingredient and stock-movement business rules."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self.ingredients = IngredientRepository(db)
        self.transactions = TransactionRepository(db)
        self.categories = CategoryRepository(db)
        self.suppliers = SupplierRepository(db)

    # ---- validation ----
    def _validate(
        self,
        name: str,
        category_id: int,
        unit: str,
        reorder_level,
        par_level,
        unit_cost_cents: int,
    ) -> tuple[str, float, float]:
        name = (name or "").strip()
        if not 1 <= len(name) <= 80:
            raise ValidationError("Name must be 1-80 characters.")
        if unit not in UNITS:
            raise ValidationError("Unit must be one of: " + ", ".join(UNITS) + ".")
        reorder = _num(reorder_level, "Reorder level")
        par = _num(par_level, "Par level")
        if reorder < 0:
            raise ValidationError("Reorder level cannot be negative.")
        if par < reorder:
            raise ValidationError("Par level must be at least the reorder level.")
        if not isinstance(unit_cost_cents, int) or unit_cost_cents < 0:
            raise ValidationError("Unit cost must be zero or more.")
        if unit_cost_cents > 1_000_000_000:
            raise ValidationError("Unit cost is too large.")
        self.categories.get(category_id)
        return name, reorder, par

    # ---- ingredient management ----
    def add_ingredient(
        self,
        name: str,
        category_id: int,
        unit: str,
        reorder_level: float,
        par_level: float,
        unit_cost_cents: int,
        supplier_id: Optional[int] = None,
    ) -> int:
        """Create an ingredient with quantity 0; return its id."""
        name, reorder, par = self._validate(
            name, category_id, unit, reorder_level, par_level, unit_cost_cents
        )
        if supplier_id is not None:
            self.suppliers.get(supplier_id)
        item = Ingredient(
            0, name, category_id, supplier_id, unit, 0, reorder, par, unit_cost_cents
        )
        return self.ingredients.add(item)

    def update_ingredient(self, ingredient: Ingredient) -> None:
        """Update descriptive fields; quantity can only change via movements."""
        self.ingredients.get(ingredient.ingredient_id)
        name, reorder, par = self._validate(
            ingredient.name,
            ingredient.category_id,
            ingredient.unit,
            ingredient.reorder_level,
            ingredient.par_level,
            ingredient.unit_cost_cents,
        )
        if ingredient.supplier_id is not None:
            self.suppliers.get(ingredient.supplier_id)
        ingredient.name, ingredient.reorder_level, ingredient.par_level = (
            name,
            reorder,
            par,
        )
        self.ingredients.update(ingredient)

    def set_active(self, ingredient_id: int, active: bool) -> None:
        """Deactivate (or reactivate); history is kept."""
        self.ingredients.get(ingredient_id)
        self.ingredients.set_active(ingredient_id, active)

    def get(self, ingredient_id: int) -> Ingredient:
        """Return one ingredient."""
        return self.ingredients.get(ingredient_id)

    def list_ingredients(
        self,
        search: str = "",
        category_id: Optional[int] = None,
        include_inactive: bool = False,
    ) -> list[Ingredient]:
        """Ingredients matching the filters (active only unless include_inactive)."""
        return self.ingredients.list(search.strip(), category_id, include_inactive)

    # ---- stock movements ----
    def receive_stock(
        self,
        ingredient_id: int,
        quantity: float,
        unit_cost_cents: int,
        txn_date: date,
        note: str = "",
    ) -> int:
        """Record a delivery: stock up, cost recorded, unit cost updated."""
        quantity = _num(quantity, "Quantity")
        if quantity <= 0:
            raise ValidationError("Quantity must be greater than zero.")
        if not isinstance(unit_cost_cents, int) or unit_cost_cents < 0:
            raise ValidationError("Unit cost must be zero or more.")
        if unit_cost_cents > 1_000_000_000:
            raise ValidationError("Unit cost is too large.")
        iso = _check_date(txn_date)
        note = self._note(note)
        ing = self.ingredients.get(ingredient_id)
        if not ing.is_active:
            raise ValidationError("This ingredient is deactivated.")
        total = line_cost(quantity, unit_cost_cents)
        with self.db.transaction():
            txn_id = self.transactions.add(
                ingredient_id, "RECEIVE", quantity, unit_cost_cents, total, iso, note
            )
            self.ingredients.update_stock(
                ingredient_id, ing.quantity_on_hand + quantity, unit_cost_cents
            )
        return txn_id

    def record_usage(
        self,
        ingredient_id: int,
        quantity: float,
        txn_type: str,
        txn_date: date,
        note: str = "",
    ) -> int:
        """Record USE or WASTE; rejects more than is on hand."""
        if txn_type not in ("USE", "WASTE"):
            raise ValidationError("Type must be USE or WASTE.")
        quantity = _num(quantity, "Quantity")
        if quantity <= 0:
            raise ValidationError("Quantity must be greater than zero.")
        iso = _check_date(txn_date)
        note = self._note(note)
        ing = self.ingredients.get(ingredient_id)
        if not ing.is_active:
            raise ValidationError("This ingredient is deactivated.")
        if quantity > ing.quantity_on_hand:
            raise InsufficientStockError(ing.quantity_on_hand, quantity)
        total = line_cost(quantity, ing.unit_cost_cents)
        with self.db.transaction():
            txn_id = self.transactions.add(
                ingredient_id, txn_type, -quantity, ing.unit_cost_cents, total, iso, note
            )
            self.ingredients.update_stock(
                ingredient_id, ing.quantity_on_hand - quantity
            )
        return txn_id

    def adjust_count(
        self,
        ingredient_id: int,
        counted_quantity: float,
        txn_date: date,
        note: str = "",
    ) -> Optional[int]:
        """Set stock to a physical count; None if nothing changed."""
        counted = _num(counted_quantity, "Counted quantity")
        if counted < 0:
            raise ValidationError("Counted quantity cannot be negative.")
        iso = _check_date(txn_date)
        note = self._note(note)
        ing = self.ingredients.get(ingredient_id)
        if not ing.is_active:
            raise ValidationError("This ingredient is deactivated.")
        diff = round(counted - ing.quantity_on_hand, 3)
        if diff == 0:
            return None
        total = line_cost(diff, ing.unit_cost_cents)
        with self.db.transaction():
            txn_id = self.transactions.add(
                ingredient_id, "ADJUST", diff, ing.unit_cost_cents, total, iso, note
            )
            self.ingredients.update_stock(ingredient_id, counted)
        return txn_id

    def void_delivery(self, txn_id: int, force: bool = False) -> None:
        """Remove a delivery entered by mistake.

        Stock drops by the delivered quantity and the cost leaves the month's
        spending. If part of it was already used, wasted or adjusted away this raises
        StockAlreadyUsedError, unless force=True, which removes the delivery anyway and
        leaves the stock at zero (never negative).
        """
        t = self.transactions.get(txn_id)
        if t.txn_type != "RECEIVE":
            raise ValidationError("Only deliveries can be removed here.")
        ing = self.ingredients.get(t.ingredient_id)
        if not force and ing.quantity_on_hand + 1e-9 < t.quantity:
            raise StockAlreadyUsedError(
                f"Only {ing.quantity_on_hand:g} {ing.unit} of {ing.name} is on hand, "
                f"but this delivery added {t.quantity:g}. Some of it has been used, "
                "so use Adjust count to correct the stock instead."
            )
        with self.db.transaction():
            self.transactions.delete(txn_id)
            previous = self.transactions.latest_receive_cost(ing.ingredient_id)
            self.ingredients.update_stock(
                ing.ingredient_id,
                max(ing.quantity_on_hand - t.quantity, 0),
                previous if previous is not None else ing.unit_cost_cents,
            )

    @staticmethod
    def _note(note: str) -> str:
        note = (note or "").strip()
        if len(note) > 200:
            raise ValidationError("Note must be 200 characters or fewer.")
        return note

    # ---- reporting helpers ----
    def list_low_stock(self) -> list[Ingredient]:
        """Active items at or below their reorder level."""
        return self.ingredients.list_low_stock()

    def build_reorder_list(self) -> list[ReorderLine]:
        """Suggested purchases grouped by supplier (Unassigned last)."""
        lines = []
        contacts = {
            s.supplier_id: " | ".join(x for x in (s.phone, s.email) if x)
            for s in self.suppliers.list()
        }
        for i in self.ingredients.list_low_stock():
            qty = round(max(i.par_level - i.quantity_on_hand, 0), 3)
            lines.append(
                ReorderLine(
                    i.supplier_name or "Unassigned",
                    i.ingredient_id,
                    i.name,
                    i.unit,
                    i.quantity_on_hand,
                    i.reorder_level,
                    i.par_level,
                    qty,
                    i.unit_cost_cents,
                    line_cost(qty, i.unit_cost_cents),
                    contacts.get(i.supplier_id, ""),
                )
            )
        lines.sort(
            key=lambda l: (l.supplier == "Unassigned", l.supplier.lower(), l.ingredient.lower())
        )
        return lines

    def history(
        self,
        ingredient_id: Optional[int] = None,
        txn_type: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
    ) -> list[StockTransaction]:
        """Filtered transaction history, newest first."""
        return self.transactions.list(ingredient_id, txn_type, date_from, date_to)

    def delete_history(self, txn_ids: list[int]) -> int:
        """Erase log entries only. Stock on hand is NOT changed.

        Deleted deliveries no longer count toward the month's supply spending.
        """
        ids = [int(i) for i in txn_ids]
        if not ids:
            return 0
        return self.transactions.delete_many(ids)

    def clear_history(self) -> int:
        """Erase the whole movement log. Stock on hand is NOT changed."""
        return self.transactions.delete_all()

    # ---- categories / suppliers ----
    def add_category(self, name: str) -> int:
        """Add a category."""
        name = (name or "").strip()
        if not 1 <= len(name) <= 40:
            raise ValidationError("Category name must be 1-40 characters.")
        return self.categories.add(name)

    def rename_category(self, category_id: int, name: str) -> None:
        """Rename a category."""
        name = (name or "").strip()
        if not 1 <= len(name) <= 40:
            raise ValidationError("Category name must be 1-40 characters.")
        self.categories.rename(category_id, name)

    def delete_category(self, category_id: int) -> None:
        """Delete an unused category."""
        if self.categories.in_use(category_id):
            raise ValidationError("That category is still used by ingredients.")
        self.categories.delete(category_id)

    def save_supplier(self, supplier: Supplier) -> int:
        """Add (supplier_id == 0) or update a supplier."""
        supplier.name = (supplier.name or "").strip()
        if not 1 <= len(supplier.name) <= 80:
            raise ValidationError("Supplier name must be 1-80 characters.")
        for label, val, cap in (
            ("Phone", supplier.phone, 20),
            ("Email", supplier.email, 120),
            ("Notes", supplier.notes, 500),
        ):
            if val and len(val) > cap:
                raise ValidationError(f"{label} must be {cap} characters or fewer.")
        email = (supplier.email or "").strip()
        if email and ("@" not in email or " " in email or email.startswith("@") or email.endswith("@")):
            raise ValidationError("Email must look like name@example.com.")
        if supplier.supplier_id:
            self.suppliers.update(supplier)
            return supplier.supplier_id
        return self.suppliers.add(supplier)

    def ensure_supplier(
        self, name: str, phone: str = "", email: str = ""
    ) -> Optional[int]:
        """Find a supplier by name (any capitalisation) or create it; keep its contact current.

        A blank name means "no supplier" and returns None.
        """
        name = (name or "").strip()
        if not name or name == "(none)":
            return None
        phone = (phone or "").strip() or None
        email = (email or "").strip() or None
        for existing in self.suppliers.list():
            if existing.name.lower() == name.lower():
                if (existing.phone, existing.email) != (phone, email):
                    existing.phone, existing.email = phone, email
                    self.save_supplier(existing)
                return existing.supplier_id
        return self.save_supplier(Supplier(0, name, phone, email, None))

    def delete_supplier(self, supplier_id: int) -> None:
        """Delete an unused supplier."""
        if self.suppliers.in_use(supplier_id):
            raise ValidationError("That supplier is still used by ingredients.")
        self.suppliers.delete(supplier_id)
