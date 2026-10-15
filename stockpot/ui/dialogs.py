"""Dialog windows: ingredient editor and stock movement."""
from __future__ import annotations

import tkinter as tk
from datetime import date, datetime
from tkinter import ttk
from typing import Callable, Optional

from stockpot.errors import StockPotError
from stockpot.models import UNITS, Ingredient
from stockpot.money import fmt, to_cents
from stockpot.services.inventory_service import InventoryService
from stockpot.ui import theme


class _Dialog(tk.Toplevel):
    """Base modal dialog with a form grid and OK / Cancel buttons."""

    def __init__(self, parent: tk.Misc, title: str) -> None:
        super().__init__(parent)
        self.title(title)
        self.transient(parent)
        self.resizable(False, False)
        self.configure(bg=theme.BG)
        self.form = ttk.Frame(self, padding=(18, 16, 18, 6))
        self.form.grid(row=0, column=0)
        self.error = ttk.Label(self, style="Error.TLabel", wraplength=340)
        self.error.grid(row=1, column=0, padx=18, sticky="w")
        bar = ttk.Frame(self, padding=(18, 8, 18, 16))
        bar.grid(row=2, column=0, sticky="e")
        ttk.Button(bar, text="Cancel", command=self.destroy).pack(side="right", padx=(8, 0))
        self.ok_btn = ttk.Button(bar, text="Save", style="Primary.TButton", command=self._submit)
        self.ok_btn.pack(side="right")
        self.bar = bar
        self.bind("<Return>", lambda _e: self._submit())
        self.bind("<Escape>", lambda _e: self.destroy())
        self._row = 0

    def add_field(self, label: str, widget: tk.Widget) -> tk.Widget:
        """Add a labelled widget as the next form row."""
        ttk.Label(self.form, text=label).grid(
            row=self._row, column=0, sticky="w", pady=4, padx=(0, 10)
        )
        widget.grid(row=self._row, column=1, sticky="ew", pady=4)
        self._row += 1
        return widget

    def show(self) -> None:
        """Make the dialog modal."""
        self.update_idletasks()
        self.grab_set()
        self.wait_window(self)

    def _submit(self) -> None:
        try:
            self.apply()
        except StockPotError as exc:
            self.error.config(text=str(exc))
            return
        self.destroy()

    def apply(self) -> None:  # pragma: no cover - overridden
        raise NotImplementedError


class IngredientDialog(_Dialog):
    """Add or edit an ingredient."""

    def __init__(
        self,
        parent: tk.Misc,
        inv: InventoryService,
        ingredient: Optional[Ingredient] = None,
    ) -> None:
        super().__init__(parent, "Edit ingredient" if ingredient else "Add ingredient")
        self.inv, self.ingredient = inv, ingredient
        self.cats = {c.name: c.category_id for c in inv.categories.list()}
        self.sups = {s.name: s for s in inv.suppliers.list()}
        i = ingredient
        self.name = tk.StringVar(value=i.name if i else "")
        self.cat = tk.StringVar(value=i.category_name if i else next(iter(self.cats)))
        self.unit = tk.StringVar(value=i.unit if i else "each")
        self.sup = tk.StringVar(value=(i.supplier_name if i else "") or "")
        self.sup_phone, self.sup_email = tk.StringVar(), tk.StringVar()
        self.reorder = tk.StringVar(value=f"{i.reorder_level:g}" if i else "0")
        self.par = tk.StringVar(value=f"{i.par_level:g}" if i else "0")
        self.cost = tk.StringVar(
            value=f"{i.unit_cost_cents / 100:.2f}" if i else "0.00"
        )
        first = self.add_field("Name", ttk.Entry(self.form, textvariable=self.name, width=30))
        self.add_field("Category", ttk.Combobox(self.form, textvariable=self.cat, values=list(self.cats), state="readonly"))
        self.add_field("Unit", ttk.Combobox(self.form, textvariable=self.unit, values=UNITS, state="readonly"))
        self.add_field("Supplier", ttk.Combobox(self.form, textvariable=self.sup, values=list(self.sups)))
        self.add_field("Supplier phone", ttk.Entry(self.form, textvariable=self.sup_phone))
        self.add_field("Supplier email", ttk.Entry(self.form, textvariable=self.sup_email))
        ttk.Label(
            self.form, text="Type a new supplier or pick one. Contact details show on the Reorder tab.",
            style="Muted.TLabel", wraplength=300,
        ).grid(row=self._row, column=0, columnspan=2, sticky="w", pady=(0, 4))
        self._row += 1
        self.sup.trace_add("write", lambda *_: self._fill_contact())
        self._fill_contact()
        self.add_field("Reorder at", ttk.Entry(self.form, textvariable=self.reorder))
        self.add_field("Restock up to", ttk.Entry(self.form, textvariable=self.par))
        self.add_field("Unit cost ($)", ttk.Entry(self.form, textvariable=self.cost))
        first.focus_set()

    def _fill_contact(self) -> None:
        """When the typed name matches a known supplier, show its saved contact."""
        typed = self.sup.get().strip().lower()
        for name, s in self.sups.items():
            if name.lower() == typed:
                self.sup_phone.set(s.phone or "")
                self.sup_email.set(s.email or "")
                return

    def apply(self) -> None:
        cents = to_cents(self.cost.get(), "Unit cost")
        sid = self.inv.ensure_supplier(
            self.sup.get(), self.sup_phone.get(), self.sup_email.get()
        )
        if self.ingredient is None:
            self.inv.add_ingredient(
                self.name.get(), self.cats[self.cat.get()], self.unit.get(),
                self.reorder.get(), self.par.get(), cents, sid,
            )  # fmt: skip
        else:
            i = self.ingredient
            i.name, i.category_id = self.name.get(), self.cats[self.cat.get()]
            i.unit, i.supplier_id = self.unit.get(), sid
            i.reorder_level, i.par_level = self.reorder.get(), self.par.get()
            i.unit_cost_cents = cents
            self.inv.update_ingredient(i)


class MovementDialog(_Dialog):
    """Receive, use, waste, or adjust the count of one ingredient."""

    TITLES = {
        "RECEIVE": "Receive delivery",
        "USE": "Record use",
        "WASTE": "Record waste",
        "ADJUST": "Adjust count",
    }

    def __init__(
        self, parent: tk.Misc, inv: InventoryService, ingredient: Ingredient, kind: str
    ) -> None:
        super().__init__(parent, f"{self.TITLES[kind]}: {ingredient.name}")
        self.inv, self.ing, self.kind = inv, ingredient, kind
        ttk.Label(
            self.form,
            text=f"{ingredient.quantity_on_hand:g} {ingredient.unit} on hand now",
            style="Muted.TLabel",
        ).grid(row=self._row, column=0, columnspan=2, sticky="w", pady=(0, 6))
        self._row += 1
        qty_label = "Counted on shelf" if kind == "ADJUST" else f"Quantity ({ingredient.unit})"
        self.qty = tk.StringVar()
        first = self.add_field(qty_label, ttk.Entry(self.form, textvariable=self.qty))
        self.cost = tk.StringVar(value=f"{ingredient.unit_cost_cents / 100:.2f}")
        if kind == "RECEIVE":
            self.add_field("Unit cost ($)", ttk.Entry(self.form, textvariable=self.cost))
        self.when = tk.StringVar(value=date.today().isoformat())
        self.add_field("Date", ttk.Entry(self.form, textvariable=self.when))
        self.note = tk.StringVar()
        self.add_field("Note", ttk.Entry(self.form, textvariable=self.note, width=30))
        first.focus_set()

    def apply(self) -> None:
        try:
            when = datetime.strptime(self.when.get().strip(), "%Y-%m-%d").date()
        except ValueError:
            from stockpot.errors import ValidationError

            raise ValidationError("Date must look like YYYY-MM-DD.") from None
        iid, note = self.ing.ingredient_id, self.note.get()
        if self.kind == "RECEIVE":
            self.inv.receive_stock(
                iid, self.qty.get(), to_cents(self.cost.get(), "Unit cost"), when, note
            )
        elif self.kind == "ADJUST":
            self.inv.adjust_count(iid, self.qty.get(), when, note)
        else:
            self.inv.record_usage(iid, self.qty.get(), self.kind, when, note)


class StaffDialog(_Dialog):
    """Add a person to the schedule, or edit their role and hourly pay."""

    def __init__(self, parent: tk.Misc, sched, staff=None) -> None:
        super().__init__(parent, "Edit staff member" if staff else "Add staff member")
        from stockpot.services.schedule_service import DEFAULT_ROLES

        self.sched, self.staff = sched, staff
        self.removed = False
        self.name = tk.StringVar(value=staff.name if staff else "")
        self.role = tk.StringVar(value=staff.role if staff else DEFAULT_ROLES[0])
        self.rate = tk.StringVar(value=f"{staff.hourly_rate_cents / 100:.2f}" if staff else "")
        first = self.add_field("Name", ttk.Entry(self.form, textvariable=self.name, width=28))
        self.add_field("Role", ttk.Combobox(self.form, textvariable=self.role, values=DEFAULT_ROLES))
        self.add_field("Hourly pay ($)", ttk.Entry(self.form, textvariable=self.rate))
        if staff:
            ttk.Button(self.bar, text="Remove from schedule", command=self._remove).pack(
                side="left", padx=(0, 20)
            )
        first.focus_set()

    def _remove(self) -> None:
        self.sched.set_staff_active(self.staff.staff_id, False)
        self.destroy()

    def apply(self) -> None:
        rate = to_cents(self.rate.get() or "0", "Hourly pay")
        if self.staff is None:
            self.sched.add_staff(self.name.get(), self.role.get(), rate)
        else:
            self.sched.update_staff(
                self.staff.staff_id, self.name.get(), self.role.get(), rate
            )


class ShiftDialog(_Dialog):
    """Create, change, or remove one person's shift on one day."""

    def __init__(self, parent: tk.Misc, sched, staff, day: date) -> None:
        existing = sched.get_shift(staff.staff_id, day)
        super().__init__(parent, "Edit shift" if existing else "Add shift")
        self.sched, self.staff, self.day = sched, staff, day
        ttk.Label(
            self.form,
            text=f"{staff.name}, {day.strftime('%A %b %d')}",
            style="Muted.TLabel",
        ).grid(row=self._row, column=0, columnspan=2, sticky="w", pady=(0, 6))
        self._row += 1

        def show(hhmm: str) -> str:
            h, m = int(hhmm[:2]), int(hhmm[3:])
            return f"{h % 12 or 12}:{m:02d} {'AM' if h < 12 else 'PM'}"

        rate_cents = existing.hourly_rate_cents if existing else staff.hourly_rate_cents
        self.start = tk.StringVar(value=show(existing.start_time) if existing else "9:00 AM")
        self.end = tk.StringVar(value=show(existing.end_time) if existing else "5:00 PM")
        self.rate = tk.StringVar(value=f"{rate_cents / 100:.2f}")
        self.note = tk.StringVar(value=existing.note if existing else "")
        first = self.add_field("Starts", ttk.Entry(self.form, textvariable=self.start))
        self.add_field("Ends", ttk.Entry(self.form, textvariable=self.end))
        self.add_field("Hourly pay ($)", ttk.Entry(self.form, textvariable=self.rate))
        self.add_field("Note", ttk.Entry(self.form, textvariable=self.note, width=28))
        if existing:
            ttk.Button(self.bar, text="Remove shift", command=self._remove).pack(
                side="left", padx=(0, 40)
            )
        first.focus_set()

    def _remove(self) -> None:
        self.sched.delete_shift(self.staff.staff_id, self.day)
        self.destroy()

    def apply(self) -> None:
        self.sched.save_shift(
            self.staff.staff_id, self.day, self.start.get(), self.end.get(),
            self.note.get(), to_cents(self.rate.get() or "0", "Hourly pay"),
        )  # fmt: skip
