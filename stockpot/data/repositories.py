"""Repositories: all SQL lives here. Every query uses ? placeholders.

The same SQL runs on SQLite and MySQL. MySQLDatabase converts ? to %s
and drops SQLite-only COLLATE NOCASE (see mysql_database.translate).
"""
from __future__ import annotations

from typing import Any, Optional

from stockpot.data.database import INTEGRITY_ERRORS, Database
from stockpot.errors import NotFoundError, ValidationError
from stockpot.models import (
    Category,
    Ingredient,
    MonthlyBudget,
    ReorderOverride,
    Shift,
    Staff,
    StockTransaction,
    Supplier,
)

_ING_SELECT = """
    SELECT i.*, c.name AS category_name, COALESCE(s.name, '') AS supplier_name,
           COALESCE(b.name, '') AS backup_supplier_name
    FROM ingredient i
    JOIN category c ON c.category_id = i.category_id
    LEFT JOIN supplier s ON s.supplier_id = i.supplier_id
    LEFT JOIN supplier b ON b.supplier_id = i.backup_supplier_id
"""

# A result row: RowLike on SQLite, mysql_database.Row on MySQL.
# Both are read the same way, as row["column_name"].
RowLike = Any


def _ing(row: RowLike) -> Ingredient:
    return Ingredient(
        ingredient_id=row["ingredient_id"],
        name=row["name"],
        category_id=row["category_id"],
        supplier_id=row["supplier_id"],
        unit=row["unit"],
        quantity_on_hand=row["quantity_on_hand"],
        reorder_level=row["reorder_level"],
        par_level=row["par_level"],
        unit_cost_cents=row["unit_cost_cents"],
        is_active=bool(row["is_active"]),
        created_at=row["created_at"],
        category_name=row["category_name"],
        supplier_name=row["supplier_name"],
        backup_supplier_id=row["backup_supplier_id"],
        backup_unit_cost_cents=row["backup_unit_cost_cents"],
        backup_supplier_name=row["backup_supplier_name"],
    )


def _unique(exc: Exception, label: str, name: str) -> ValidationError:
    # SQLite says "UNIQUE constraint failed"; MySQL says "Duplicate entry".
    if "UNIQUE" in str(exc) or "Duplicate entry" in str(exc):
        return ValidationError(f"A {label} named '{name}' already exists.")
    return ValidationError(f"{label.capitalize()} could not be saved: {exc}")


class CategoryRepository:
    """Table: category."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def list(self) -> list[Category]:
        """Return all categories by name."""
        rows = self.db.connection.execute(
            "SELECT * FROM category ORDER BY name"
        ).fetchall()
        return [Category(r["category_id"], r["name"]) for r in rows]

    def get(self, category_id: int) -> Category:
        """Return one category or raise NotFoundError."""
        r = self.db.connection.execute(
            "SELECT * FROM category WHERE category_id = ?", (category_id,)
        ).fetchone()
        if r is None:
            raise NotFoundError("Category not found.")
        return Category(r["category_id"], r["name"])

    def add(self, name: str) -> int:
        """Insert a category."""
        try:
            with self.db.transaction() as c:
                return c.execute(
                    "INSERT INTO category (name) VALUES (?)", (name,)
                ).lastrowid
        except INTEGRITY_ERRORS as exc:
            raise _unique(exc, "category", name) from exc

    def rename(self, category_id: int, name: str) -> None:
        """Rename a category."""
        try:
            with self.db.transaction() as c:
                c.execute(
                    "UPDATE category SET name = ? WHERE category_id = ?",
                    (name, category_id),
                )
        except INTEGRITY_ERRORS as exc:
            raise _unique(exc, "category", name) from exc

    def in_use(self, category_id: int) -> bool:
        """True if any ingredient uses the category."""
        return (
            self.db.connection.execute(
                "SELECT 1 FROM ingredient WHERE category_id = ? LIMIT 1",
                (category_id,),
            ).fetchone()
            is not None
        )

    def delete(self, category_id: int) -> None:
        """Delete a category."""
        with self.db.transaction() as c:
            c.execute("DELETE FROM category WHERE category_id = ?", (category_id,))


class SupplierRepository:
    """Table: supplier."""

    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _s(r: RowLike) -> Supplier:
        return Supplier(
            r["supplier_id"], r["name"], r["phone"], r["email"], r["notes"]
        )

    def list(self) -> list[Supplier]:
        """Return all suppliers by name."""
        rows = self.db.connection.execute(
            "SELECT * FROM supplier ORDER BY name"
        ).fetchall()
        return [self._s(r) for r in rows]

    def get(self, supplier_id: int) -> Supplier:
        """Return one supplier or raise NotFoundError."""
        r = self.db.connection.execute(
            "SELECT * FROM supplier WHERE supplier_id = ?", (supplier_id,)
        ).fetchone()
        if r is None:
            raise NotFoundError("Supplier not found.")
        return self._s(r)

    def add(self, s: Supplier) -> int:
        """Insert a supplier."""
        try:
            with self.db.transaction() as c:
                return c.execute(
                    "INSERT INTO supplier (name, phone, email, notes) "
                    "VALUES (?, ?, ?, ?)",
                    (s.name, s.phone, s.email, s.notes),
                ).lastrowid
        except INTEGRITY_ERRORS as exc:
            raise _unique(exc, "supplier", s.name) from exc

    def update(self, s: Supplier) -> None:
        """Update a supplier."""
        try:
            with self.db.transaction() as c:
                c.execute(
                    "UPDATE supplier SET name=?, phone=?, email=?, notes=? "
                    "WHERE supplier_id=?",
                    (s.name, s.phone, s.email, s.notes, s.supplier_id),
                )
        except INTEGRITY_ERRORS as exc:
            raise _unique(exc, "supplier", s.name) from exc

    def in_use(self, supplier_id: int) -> bool:
        """True if any ingredient uses the supplier, as main or backup."""
        return (
            self.db.connection.execute(
                "SELECT 1 FROM ingredient WHERE supplier_id = ? "
                "OR backup_supplier_id = ? LIMIT 1",
                (supplier_id, supplier_id),
            ).fetchone()
            is not None
        )

    def usage_counts(self) -> dict[int, tuple[int, int]]:
        """{supplier_id: (ingredients as main supplier, as backup)}, active items only."""
        counts: dict[int, list[int]] = {}
        for col, slot in (("supplier_id", 0), ("backup_supplier_id", 1)):
            rows = self.db.connection.execute(
                f"SELECT {col} AS sid, COUNT(*) AS n FROM ingredient "
                f"WHERE is_active = 1 AND {col} IS NOT NULL GROUP BY {col}"
            ).fetchall()
            for r in rows:
                counts.setdefault(r["sid"], [0, 0])[slot] = int(r["n"])
        return {k: (v[0], v[1]) for k, v in counts.items()}

    def has_deliveries(self, supplier_id: int) -> bool:
        """True if the history records a delivery from this supplier."""
        return (
            self.db.connection.execute(
                "SELECT 1 FROM stock_transaction WHERE supplier_id = ? LIMIT 1",
                (supplier_id,),
            ).fetchone()
            is not None
        )

    def delete(self, supplier_id: int) -> None:
        """Delete a supplier. Past deliveries stay, without a supplier name."""
        with self.db.transaction() as c:
            c.execute(
                "UPDATE stock_transaction SET supplier_id = NULL WHERE supplier_id = ?",
                (supplier_id,),
            )
            c.execute("DELETE FROM supplier WHERE supplier_id = ?", (supplier_id,))


class IngredientRepository:
    """Table: ingredient."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def get(self, ingredient_id: int) -> Ingredient:
        """Return one ingredient or raise NotFoundError."""
        r = self.db.connection.execute(
            _ING_SELECT + " WHERE i.ingredient_id = ?", (ingredient_id,)
        ).fetchone()
        if r is None:
            raise NotFoundError("Ingredient not found.")
        return _ing(r)

    def list(
        self,
        search: str = "",
        category_id: Optional[int] = None,
        include_inactive: bool = False,
    ) -> list[Ingredient]:
        """Return ingredients matching the filters, sorted by name."""
        sql = _ING_SELECT + " WHERE 1=1"
        params: list = []
        if not include_inactive:
            sql += " AND i.is_active = 1"
        if search:
            sql += " AND i.name LIKE ?"
            params.append(f"%{search}%")
        if category_id is not None:
            sql += " AND i.category_id = ?"
            params.append(category_id)
        sql += " ORDER BY i.name COLLATE NOCASE"
        rows = self.db.connection.execute(sql, params).fetchall()
        return [_ing(r) for r in rows]

    def list_low_stock(self) -> list[Ingredient]:
        """Active items with quantity_on_hand <= reorder_level."""
        rows = self.db.connection.execute(
            _ING_SELECT
            + " WHERE i.is_active = 1 AND i.quantity_on_hand <= i.reorder_level"
            " ORDER BY i.name COLLATE NOCASE"
        ).fetchall()
        return [_ing(r) for r in rows]

    def add(self, i: Ingredient) -> int:
        """Insert an ingredient (quantity always starts at 0)."""
        try:
            with self.db.transaction() as c:
                return c.execute(
                    "INSERT INTO ingredient (name, category_id, supplier_id, "
                    "unit, quantity_on_hand, reorder_level, par_level, "
                    "unit_cost_cents, backup_supplier_id, backup_unit_cost_cents) "
                    "VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?, ?)",
                    (
                        i.name,
                        i.category_id,
                        i.supplier_id,
                        i.unit,
                        i.reorder_level,
                        i.par_level,
                        i.unit_cost_cents,
                        i.backup_supplier_id,
                        i.backup_unit_cost_cents,
                    ),
                ).lastrowid
        except INTEGRITY_ERRORS as exc:
            raise _unique(exc, "ingredient", i.name) from exc

    def update(self, i: Ingredient) -> None:
        """Update descriptive fields (never quantity_on_hand)."""
        try:
            with self.db.transaction() as c:
                c.execute(
                    "UPDATE ingredient SET name=?, category_id=?, supplier_id=?, "
                    "unit=?, reorder_level=?, par_level=?, unit_cost_cents=?, "
                    "backup_supplier_id=?, backup_unit_cost_cents=? "
                    "WHERE ingredient_id=?",
                    (
                        i.name,
                        i.category_id,
                        i.supplier_id,
                        i.unit,
                        i.reorder_level,
                        i.par_level,
                        i.unit_cost_cents,
                        i.backup_supplier_id,
                        i.backup_unit_cost_cents,
                        i.ingredient_id,
                    ),
                )
        except INTEGRITY_ERRORS as exc:
            raise _unique(exc, "ingredient", i.name) from exc

    def set_active(self, ingredient_id: int, active: bool) -> None:
        """Activate or deactivate an ingredient."""
        with self.db.transaction() as c:
            c.execute(
                "UPDATE ingredient SET is_active = ? WHERE ingredient_id = ?",
                (1 if active else 0, ingredient_id),
            )

    def update_stock(
        self,
        ingredient_id: int,
        quantity_on_hand: float,
        unit_cost_cents: Optional[int] = None,
        backup_cost: bool = False,
    ) -> None:
        """Set quantity (and optionally a unit cost); joins caller's transaction.

        backup_cost=True stores the cost as the backup supplier's price
        instead of the main one.
        """
        with self.db.transaction() as c:
            if unit_cost_cents is not None and backup_cost:
                c.execute(
                    "UPDATE ingredient SET quantity_on_hand = ?, "
                    "backup_unit_cost_cents = ? WHERE ingredient_id = ?",
                    (round(quantity_on_hand, 3), unit_cost_cents, ingredient_id),
                )
            elif unit_cost_cents is None:
                c.execute(
                    "UPDATE ingredient SET quantity_on_hand = ? "
                    "WHERE ingredient_id = ?",
                    (round(quantity_on_hand, 3), ingredient_id),
                )
            else:
                c.execute(
                    "UPDATE ingredient SET quantity_on_hand = ?, "
                    "unit_cost_cents = ? WHERE ingredient_id = ?",
                    (round(quantity_on_hand, 3), unit_cost_cents, ingredient_id),
                )


class TransactionRepository:
    """Table: stock_transaction."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def add(
        self,
        ingredient_id: int,
        txn_type: str,
        quantity: float,
        unit_cost_cents: int,
        total_cost_cents: int,
        txn_date: str,
        note: str = "",
        supplier_id: Optional[int] = None,
    ) -> int:
        """Insert a transaction; joins caller's transaction."""
        with self.db.transaction() as c:
            return c.execute(
                "INSERT INTO stock_transaction (ingredient_id, txn_type, "
                "quantity, unit_cost_cents, total_cost_cents, txn_date, note, "
                "supplier_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    ingredient_id,
                    txn_type,
                    round(quantity, 3),
                    unit_cost_cents,
                    total_cost_cents,
                    txn_date,
                    note,
                    supplier_id,
                ),
            ).lastrowid

    def get(self, txn_id: int) -> StockTransaction:
        """Return one transaction or raise NotFoundError."""
        rows = [t for t in self.list() if t.txn_id == txn_id]
        if not rows:
            raise NotFoundError("That entry no longer exists.")
        return rows[0]

    def delete(self, txn_id: int) -> None:
        """Remove a transaction; joins caller's transaction."""
        with self.db.transaction() as c:
            c.execute("DELETE FROM stock_transaction WHERE txn_id = ?", (txn_id,))

    def delete_many(self, txn_ids: list[int]) -> int:
        """Remove several transactions at once; returns how many were removed."""
        removed = 0
        with self.db.transaction() as c:
            for start in range(0, len(txn_ids), 500):
                chunk = txn_ids[start : start + 500]
                marks = ",".join("?" * len(chunk))
                removed += c.execute(
                    f"DELETE FROM stock_transaction WHERE txn_id IN ({marks})", chunk
                ).rowcount
        return removed

    def delete_all(self) -> int:
        """Remove every transaction; returns how many were removed."""
        with self.db.transaction() as c:
            return c.execute("DELETE FROM stock_transaction").rowcount

    def latest_receive_cost(
        self,
        ingredient_id: int,
        only_supplier: Optional[int] = None,
        except_supplier: Optional[int] = None,
    ) -> Optional[int]:
        """Unit cost of the newest remaining delivery, or None.

        only_supplier: count only deliveries from that supplier.
        except_supplier: ignore deliveries from that supplier (deliveries
        with no supplier recorded, from before version 4, still count).
        """
        sql = (
            "SELECT unit_cost_cents FROM stock_transaction WHERE ingredient_id = ? "
            "AND txn_type = 'RECEIVE'"
        )
        params: list = [ingredient_id]
        if only_supplier is not None:
            sql += " AND supplier_id = ?"
            params.append(only_supplier)
        if except_supplier is not None:
            sql += " AND (supplier_id IS NULL OR supplier_id <> ?)"
            params.append(except_supplier)
        sql += " ORDER BY txn_date DESC, txn_id DESC LIMIT 1"
        row = self.db.connection.execute(sql, params).fetchone()
        return int(row["unit_cost_cents"]) if row else None

    def list(
        self,
        ingredient_id: Optional[int] = None,
        txn_type: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
    ) -> list[StockTransaction]:
        """Return transactions newest first, filtered."""
        sql = (
            "SELECT t.*, i.name AS ingredient_name, i.unit AS unit "
            "FROM stock_transaction t "
            "JOIN ingredient i ON i.ingredient_id = t.ingredient_id WHERE 1=1"
        )
        params: list = []
        if ingredient_id is not None:
            sql += " AND t.ingredient_id = ?"
            params.append(ingredient_id)
        if txn_type:
            sql += " AND t.txn_type = ?"
            params.append(txn_type)
        if date_from:
            sql += " AND t.txn_date >= ?"
            params.append(date_from)
        if date_to:
            sql += " AND t.txn_date <= ?"
            params.append(date_to)
        sql += " ORDER BY t.txn_date DESC, t.txn_id DESC"
        return [
            StockTransaction(
                r["txn_id"],
                r["ingredient_id"],
                r["txn_type"],
                r["quantity"],
                r["unit_cost_cents"],
                r["total_cost_cents"],
                r["txn_date"],
                r["note"] or "",
                r["ingredient_name"],
                r["unit"],
                r["supplier_id"],
            )
            for r in self.db.connection.execute(sql, params).fetchall()
        ]

    def sum_cost(self, txn_type: str, month: str) -> int:
        """Total cost in cents of a transaction type within YYYY-MM."""
        row = self.db.connection.execute(
            "SELECT COALESCE(SUM(total_cost_cents), 0) AS s FROM stock_transaction "
            "WHERE txn_type = ? AND txn_date LIKE ?",
            (txn_type, month + "-%"),
        ).fetchone()
        return int(row["s"])

    def spend_by_category(self, month: str) -> list[tuple[str, int]]:
        """RECEIVE totals grouped by category, highest first."""
        rows = self.db.connection.execute(
            "SELECT c.name AS name, SUM(t.total_cost_cents) AS s "
            "FROM stock_transaction t "
            "JOIN ingredient i ON i.ingredient_id = t.ingredient_id "
            "JOIN category c ON c.category_id = i.category_id "
            "WHERE t.txn_type = 'RECEIVE' AND t.txn_date LIKE ? "
            "GROUP BY c.category_id, c.name ORDER BY s DESC, c.name",
            (month + "-%",),
        ).fetchall()
        return [(r["name"], int(r["s"])) for r in rows]


class BudgetRepository:
    """Table: monthly_budget."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def get(self, month: str) -> Optional[MonthlyBudget]:
        """Return the month's budget or None."""
        r = self.db.connection.execute(
            "SELECT * FROM monthly_budget WHERE month = ?", (month,)
        ).fetchone()
        return MonthlyBudget(r["month"], r["amount_cents"]) if r else None

    def upsert(self, month: str, amount_cents: int) -> None:
        """Insert or update the month's budget."""
        # "Update if it exists, otherwise insert", written as two plain steps.
        # SQLite and MySQL each have a one-statement shortcut for this, but
        # with different syntax (ON CONFLICT vs ON DUPLICATE KEY), and these
        # two steps work the same on both.
        with self.db.transaction() as c:
            exists = c.execute(
                "SELECT 1 FROM monthly_budget WHERE month = ?", (month,)
            ).fetchone()
            if exists:
                c.execute(
                    "UPDATE monthly_budget SET amount_cents = ? WHERE month = ?",
                    (amount_cents, month),
                )
            else:
                c.execute(
                    "INSERT INTO monthly_budget (month, amount_cents) VALUES (?, ?)",
                    (month, amount_cents),
                )


class StaffRepository:
    """Table: staff."""

    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _s(r: RowLike) -> Staff:
        return Staff(
            r["staff_id"], r["name"], r["role"], bool(r["is_active"]),
            r["hourly_rate_cents"], r["phone"] or "",
        )  # fmt: skip

    def list(self, include_inactive: bool = False) -> list[Staff]:
        """Staff sorted by role then name."""
        sql = "SELECT * FROM staff"
        if not include_inactive:
            sql += " WHERE is_active = 1"
        sql += " ORDER BY role COLLATE NOCASE, name COLLATE NOCASE"
        return [self._s(r) for r in self.db.connection.execute(sql).fetchall()]

    def get(self, staff_id: int) -> Staff:
        """Return one person or raise NotFoundError."""
        r = self.db.connection.execute(
            "SELECT * FROM staff WHERE staff_id = ?", (staff_id,)
        ).fetchone()
        if r is None:
            raise NotFoundError("Staff member not found.")
        return self._s(r)

    def add(self, name: str, role: str, rate_cents: int, phone: str = "") -> int:
        """Insert a person."""
        try:
            with self.db.transaction() as c:
                return c.execute(
                    "INSERT INTO staff (name, role, hourly_rate_cents, phone) "
                    "VALUES (?, ?, ?, ?)",
                    (name, role, rate_cents, phone or None),
                ).lastrowid
        except INTEGRITY_ERRORS as exc:
            raise _unique(exc, "staff member", name) from exc

    def update(
        self, staff_id: int, name: str, role: str, rate_cents: int, phone: str = ""
    ) -> None:
        """Change a person's name, role, hourly pay and phone."""
        try:
            with self.db.transaction() as c:
                c.execute(
                    "UPDATE staff SET name = ?, role = ?, hourly_rate_cents = ?, "
                    "phone = ? WHERE staff_id = ?",
                    (name, role, rate_cents, phone or None, staff_id),
                )
        except INTEGRITY_ERRORS as exc:
            raise _unique(exc, "staff member", name) from exc

    def set_active(self, staff_id: int, active: bool) -> None:
        """Activate or deactivate a person."""
        with self.db.transaction() as c:
            c.execute(
                "UPDATE staff SET is_active = ? WHERE staff_id = ?",
                (1 if active else 0, staff_id),
            )


class ShiftRepository:
    """Table: shift."""

    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _s(r: RowLike) -> Shift:
        return Shift(
            r["shift_id"], r["staff_id"], r["shift_date"], r["start_time"],
            r["end_time"], r["note"] or "", r["hourly_rate_cents"],
        )  # fmt: skip

    def between(self, date_from: str, date_to: str) -> list[Shift]:
        """Shifts with date_from <= shift_date <= date_to."""
        rows = self.db.connection.execute(
            "SELECT * FROM shift WHERE shift_date >= ? AND shift_date <= ? "
            "ORDER BY shift_date, start_time",
            (date_from, date_to),
        ).fetchall()
        return [self._s(r) for r in rows]

    def get(self, staff_id: int, day: str) -> Optional[Shift]:
        """The person's shift on that day, if any."""
        r = self.db.connection.execute(
            "SELECT * FROM shift WHERE staff_id = ? AND shift_date = ?",
            (staff_id, day),
        ).fetchone()
        return self._s(r) if r else None

    def upsert(
        self, staff_id: int, day: str, start: str, end: str, note: str, rate_cents: int
    ) -> int:
        """Insert the shift, or replace the person's shift for that day."""
        # Update-or-insert in two portable steps (see BudgetRepository.upsert).
        with self.db.transaction() as c:
            exists = c.execute(
                "SELECT 1 FROM shift WHERE staff_id = ? AND shift_date = ?",
                (staff_id, day),
            ).fetchone()
            if exists:
                c.execute(
                    "UPDATE shift SET start_time = ?, end_time = ?, note = ?, "
                    "hourly_rate_cents = ? WHERE staff_id = ? AND shift_date = ?",
                    (start, end, note, rate_cents, staff_id, day),
                )
            else:
                c.execute(
                    "INSERT INTO shift (staff_id, shift_date, start_time, end_time, "
                    "note, hourly_rate_cents) VALUES (?, ?, ?, ?, ?, ?)",
                    (staff_id, day, start, end, note, rate_cents),
                )
            return c.execute(
                "SELECT shift_id FROM shift WHERE staff_id = ? AND shift_date = ?",
                (staff_id, day),
            ).fetchone()["shift_id"]

    def delete(self, staff_id: int, day: str) -> None:
        """Remove the person's shift on that day."""
        with self.db.transaction() as c:
            c.execute(
                "DELETE FROM shift WHERE staff_id = ? AND shift_date = ?",
                (staff_id, day),
            )


class ReorderOverrideRepository:
    """Table: reorder_override (one-off changes to the next order)."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def all(self) -> dict[int, ReorderOverride]:
        """Every override, keyed by ingredient id."""
        rows = self.db.connection.execute("SELECT * FROM reorder_override").fetchall()
        return {
            r["ingredient_id"]: ReorderOverride(
                r["ingredient_id"], r["quantity"], r["unit_cost_cents"], bool(r["use_backup"])
            )
            for r in rows
        }

    def save(self, o: ReorderOverride) -> None:
        """Insert or replace the override for one ingredient."""
        with self.db.transaction() as c:
            c.execute("DELETE FROM reorder_override WHERE ingredient_id = ?", (o.ingredient_id,))
            c.execute(
                "INSERT INTO reorder_override (ingredient_id, quantity, "
                "unit_cost_cents, use_backup) VALUES (?, ?, ?, ?)",
                (o.ingredient_id, o.quantity, o.unit_cost_cents, 1 if o.use_backup else 0),
            )

    def delete(self, ingredient_id: int) -> None:
        """Forget the override for one ingredient; joins caller's transaction."""
        with self.db.transaction() as c:
            c.execute("DELETE FROM reorder_override WHERE ingredient_id = ?", (ingredient_id,))

    def delete_all(self) -> int:
        """Forget every override; returns how many there were."""
        with self.db.transaction() as c:
            return c.execute("DELETE FROM reorder_override").rowcount


# Children before parents, so no foreign key is ever left pointing at nothing.
_ERASE_ORDER = (
    "reorder_override", "shift", "staff", "stock_transaction",
    "ingredient", "supplier", "monthly_budget",
)


def erase_all_data(db: Database) -> None:
    """Delete every ingredient, supplier, delivery, staff member and shift.

    Categories stay (they are the app's built-in groups), and so does the
    schema, so StockPot keeps working afterwards with an empty slate.
    """
    with db.transaction() as c:
        for table in _ERASE_ORDER:
            c.execute(f"DELETE FROM {table}")  # table names come from the list above
