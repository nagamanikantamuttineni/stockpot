"""Ingredient management, stock movements, low-stock and reorder logic."""
from __future__ import annotations

from datetime import date
from typing import Optional

from stockpot.data.database import Database
from stockpot.data.repositories import (
    CategoryRepository,
    IngredientRepository,
    ReorderOverrideRepository,
    SupplierRepository,
    TransactionRepository,
    erase_all_data,
)
from stockpot.errors import InsufficientStockError, StockAlreadyUsedError, ValidationError
from stockpot.models import (
    UNITS,
    Ingredient,
    ReorderLine,
    ReorderOverride,
    StockTransaction,
    Supplier,
)
from stockpot.money import fmt, line_cost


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


def tidy_name(name: str) -> str:
    """Trim a name and capitalise its first letter if it was typed all lowercase.

    "milk" becomes "Milk" so it sorts and reads like the rest of the list.
    Names with capitals the user chose ("iced tea MIX", "7Up") are left alone.
    """
    name = " ".join((name or "").split())
    if name.islower():
        name = name[0].upper() + name[1:]
    return name


# How many times bigger than usual an amount must be before StockPot asks
# "is that right?", and how many past entries it needs to know what usual is.
UNUSUAL_FACTOR = 3
UNUSUAL_MIN_HISTORY = 3


class InventoryService:
    """All ingredient and stock-movement business rules."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self.ingredients = IngredientRepository(db)
        self.transactions = TransactionRepository(db)
        self.categories = CategoryRepository(db)
        self.suppliers = SupplierRepository(db)
        self.overrides = ReorderOverrideRepository(db)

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
        name = tidy_name(name)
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

    def _check_backup(
        self, main_id: Optional[int], backup_id: Optional[int], backup_cents: int
    ) -> int:
        """Validate the backup supplier and its price; returns the price to store."""
        if backup_id is None:
            return 0
        if main_id is None:
            raise ValidationError("Choose a main supplier before adding a backup one.")
        if backup_id == main_id:
            raise ValidationError("The backup supplier must be different from the main one.")
        self.suppliers.get(backup_id)
        if not isinstance(backup_cents, int) or backup_cents < 0:
            raise ValidationError("Backup price must be zero or more.")
        if backup_cents > 1_000_000_000:
            raise ValidationError("Backup price is too large.")
        return backup_cents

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
        backup_supplier_id: Optional[int] = None,
        backup_unit_cost_cents: int = 0,
    ) -> int:
        """Create an ingredient with quantity 0; return its id."""
        name, reorder, par = self._validate(
            name, category_id, unit, reorder_level, par_level, unit_cost_cents
        )
        if supplier_id is not None:
            self.suppliers.get(supplier_id)
        backup_cents = self._check_backup(supplier_id, backup_supplier_id, backup_unit_cost_cents)
        item = Ingredient(
            0, name, category_id, supplier_id, unit, 0, reorder, par, unit_cost_cents,
            backup_supplier_id=backup_supplier_id, backup_unit_cost_cents=backup_cents,
        )  # fmt: skip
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
        ingredient.backup_unit_cost_cents = self._check_backup(
            ingredient.supplier_id,
            ingredient.backup_supplier_id,
            ingredient.backup_unit_cost_cents,
        )
        if ingredient.backup_supplier_id is None:
            self._drop_backup_choice(ingredient.ingredient_id)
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
        from_backup: bool = False,
    ) -> int:
        """Record a delivery: stock up, cost recorded, unit cost updated.

        from_backup=True means it came from the ingredient's backup supplier,
        so the price updates the backup price and the main price is kept.
        Any one-off change to this ingredient's next order is cleared, since
        that order has now arrived.
        """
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
        if from_backup and ing.backup_supplier_id is None:
            raise ValidationError(f"{ing.name} has no backup supplier.")
        supplier = ing.backup_supplier_id if from_backup else ing.supplier_id
        total = line_cost(quantity, unit_cost_cents)
        with self.db.transaction():
            txn_id = self.transactions.add(
                ingredient_id, "RECEIVE", quantity, unit_cost_cents, total, iso, note,
                supplier,
            )  # fmt: skip
            self.ingredients.update_stock(
                ingredient_id, ing.quantity_on_hand + quantity, unit_cost_cents,
                backup_cost=from_backup,
            )  # fmt: skip
            self.overrides.delete(ingredient_id)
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
        was_backup = (
            t.supplier_id is not None
            and t.supplier_id == ing.backup_supplier_id
            and t.supplier_id != ing.supplier_id
        )
        with self.db.transaction():
            self.transactions.delete(txn_id)
            # Put back the price from the newest remaining delivery of the
            # same kind (backup supplier or not), so one doesn't overwrite the other.
            if was_backup:
                previous = self.transactions.latest_receive_cost(
                    ing.ingredient_id, only_supplier=ing.backup_supplier_id
                )
                fallback = ing.backup_unit_cost_cents
            else:
                previous = self.transactions.latest_receive_cost(
                    ing.ingredient_id, except_supplier=ing.backup_supplier_id
                )
                fallback = ing.unit_cost_cents
            self.ingredients.update_stock(
                ing.ingredient_id,
                max(ing.quantity_on_hand - t.quantity, 0),
                previous if previous is not None else fallback,
                backup_cost=was_backup,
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
        """Suggested purchases grouped by supplier (Unassigned last).

        Includes everything at or below its reorder level, plus anything the
        manager added by hand (e.g. extra for a holiday). The manager's
        one-off changes (amount, price, buying from the backup supplier)
        replace the suggested values.
        """
        lines = []
        contacts = {
            s.supplier_id: " | ".join(x for x in (s.phone, s.email) if x)
            for s in self.suppliers.list()
        }
        overrides = self.overrides.all()
        low = {i.ingredient_id for i in self.ingredients.list_low_stock()}
        for i in self.ingredients.list():
            ov = overrides.get(i.ingredient_id)
            if i.ingredient_id not in low and not (ov and ov.quantity):
                continue
            use_backup = bool(ov and ov.use_backup and i.backup_supplier_id)
            if use_backup:
                sid, sname = i.backup_supplier_id, i.backup_supplier_name
                base_cost, other = i.backup_unit_cost_cents, i.supplier_name
                other_cost = i.unit_cost_cents
            else:
                sid, sname = i.supplier_id, i.supplier_name
                base_cost, other = i.unit_cost_cents, i.backup_supplier_name
                other_cost = i.backup_unit_cost_cents
            qty = round(max(i.par_level - i.quantity_on_hand, 0), 3)
            if ov and ov.quantity:
                qty = ov.quantity
            cost = ov.unit_cost_cents if ov and ov.unit_cost_cents is not None else base_cost
            lines.append(
                ReorderLine(
                    sname or "Unassigned",
                    i.ingredient_id,
                    i.name,
                    i.unit,
                    i.quantity_on_hand,
                    i.reorder_level,
                    i.par_level,
                    qty,
                    cost,
                    line_cost(qty, cost),
                    contacts.get(sid, ""),
                    supplier_id=sid,
                    edited=ov is not None,
                    from_backup=use_backup,
                    other_option=f"{other} {fmt(other_cost)}" if i.backup_supplier_id else "",
                )
            )
        lines.sort(
            key=lambda l: (l.supplier == "Unassigned", l.supplier.lower(), l.ingredient.lower())
        )
        return lines

    def unusual_amount_warning(
        self, ingredient_id: int, txn_type: str, quantity
    ) -> Optional[str]:
        """A short question if this use or waste is far above the usual amount.

        Catches typing slips such as 25 instead of 2.5. Returns None when the
        amount looks normal or there isn't enough history to judge.
        """
        if txn_type not in ("USE", "WASTE"):
            return None
        try:
            qty = float(quantity)
        except (TypeError, ValueError):
            return None
        past = sorted(
            abs(t.quantity) for t in self.transactions.list(ingredient_id, txn_type)
        )
        if len(past) < UNUSUAL_MIN_HISTORY:
            return None
        mid = len(past) // 2
        usual = past[mid] if len(past) % 2 else (past[mid - 1] + past[mid]) / 2
        if usual <= 0 or qty < usual * UNUSUAL_FACTOR:
            return None
        ing = self.ingredients.get(ingredient_id)
        verb = "used" if txn_type == "USE" else "thrown out"
        return (
            f"{qty:g} {ing.unit} of {ing.name} is much more than usual "
            f"(normally about {usual:g} {ing.unit} {verb} at a time). Is that right?"
        )

    def history(
        self,
        ingredient_id: Optional[int] = None,
        txn_type: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
    ) -> list[StockTransaction]:
        """Filtered transaction history, newest first."""
        return self.transactions.list(ingredient_id, txn_type, date_from, date_to)

    # ---- one-off changes to the next order ----
    def reorder_override(self, ingredient_id: int) -> Optional[ReorderOverride]:
        """The manager's change to this ingredient's next order, if any."""
        return self.overrides.all().get(ingredient_id)

    def set_reorder_override(
        self,
        ingredient_id: int,
        quantity=None,
        unit_cost_cents: Optional[int] = None,
        use_backup: bool = False,
    ) -> None:
        """Change the next order for one ingredient (None keeps the usual value).

        Nothing to change (all usual values) removes the override.
        """
        ing = self.ingredients.get(ingredient_id)
        if not ing.is_active:
            raise ValidationError("This ingredient is deactivated.")
        if quantity is not None:
            quantity = _num(quantity, "Amount to order")
            if quantity <= 0:
                raise ValidationError("Amount to order must be greater than zero.")
        if unit_cost_cents is not None:
            if not isinstance(unit_cost_cents, int) or unit_cost_cents < 0:
                raise ValidationError("Price must be zero or more.")
            if unit_cost_cents > 1_000_000_000:
                raise ValidationError("Price is too large.")
        if use_backup and ing.backup_supplier_id is None:
            raise ValidationError(f"{ing.name} has no backup supplier.")
        if quantity is None and unit_cost_cents is None and not use_backup:
            self.overrides.delete(ingredient_id)
            return
        self.overrides.save(ReorderOverride(ingredient_id, quantity, unit_cost_cents, use_backup))

    def clear_reorder_override(self, ingredient_id: int) -> None:
        """Go back to the suggested amount, usual price and main supplier."""
        self.overrides.delete(ingredient_id)

    def clear_all_reorder_overrides(self) -> int:
        """Undo every change to the order list; returns how many were undone."""
        return self.overrides.delete_all()

    def _drop_backup_choice(self, ingredient_id: int) -> None:
        """When a backup supplier is removed, stop ordering from it."""
        ov = self.overrides.all().get(ingredient_id)
        if ov and ov.use_backup:
            ov.use_backup = False
            if ov.quantity is None and ov.unit_cost_cents is None:
                self.overrides.delete(ingredient_id)
            else:
                self.overrides.save(ov)

    # ---- starting over ----
    def is_empty(self) -> bool:
        """True when there are no ingredients, suppliers or deliveries at all."""
        return not (
            self.ingredients.list(include_inactive=True)
            or self.suppliers.list()
            or self.transactions.list()
        )

    def erase_all(self) -> None:
        """Delete every ingredient, supplier, delivery, staff member and shift."""
        erase_all_data(self.db)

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
            raise ValidationError(
                "That supplier is still used by ingredients (as main or backup). "
                "Change those ingredients first."
            )
        self.suppliers.delete(supplier_id)

    def list_suppliers(self) -> list[Supplier]:
        """All suppliers by name."""
        return self.suppliers.list()

    def supplier_usage(self) -> dict[int, tuple[int, int]]:
        """{supplier_id: (ingredients as main supplier, as backup)}."""
        return self.suppliers.usage_counts()
