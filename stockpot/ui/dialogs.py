"""Dialog windows: ingredients, stock movements, staff, suppliers, order changes."""
from __future__ import annotations

import tkinter as tk
from datetime import date, datetime
from tkinter import messagebox, ttk
from typing import Callable, Optional

from stockpot.errors import StockPotError, ValidationError
from stockpot.models import UNITS, Ingredient, Supplier
from stockpot.money import fmt, to_cents
from stockpot.services.inventory_service import InventoryService
from stockpot.ui import theme

NO_BACKUP = "(none)"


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

    def confirm(self, question: str) -> bool:
        """Ask a yes/no question on top of this dialog."""
        return messagebox.askyesno(self.title(), question, parent=self)

    def show(self) -> None:
        """Make the dialog modal."""
        self.update_idletasks()
        self.grab_set()
        self.wait_window(self)

    def _submit(self) -> None:
        try:
            if self.apply() is False:  # the user said "No" to a check; let them fix it
                return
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
            value=f"{i.unit_cost_cents / 100:.2f}" if i else ""
        )
        first = self.add_field("Name", ttk.Entry(self.form, textvariable=self.name, width=30))
        self.add_field("Category", ttk.Combobox(self.form, textvariable=self.cat, values=list(self.cats), state="readonly"))
        self.add_field("Unit", ttk.Combobox(self.form, textvariable=self.unit, values=UNITS, state="readonly"))
        ttk.Label(
            self.form, text="Pick the unit you count on the shelf and pay for, "
                            "e.g. bottle or case for drinks.",
            style="Muted.TLabel", wraplength=300,
        ).grid(row=self._row, column=0, columnspan=2, sticky="w", pady=(0, 4))  # fmt: skip
        self._row += 1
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
        self.backup = tk.StringVar(value=(i.backup_supplier_name if i else "") or NO_BACKUP)
        self.backup_cost = tk.StringVar(
            value=f"{i.backup_unit_cost_cents / 100:.2f}" if i and i.backup_supplier_id else ""
        )
        self.add_field("Backup supplier", ttk.Combobox(
            self.form, textvariable=self.backup, values=[NO_BACKUP, *self.sups]))  # fmt: skip
        self.add_field("Backup price ($)", ttk.Entry(self.form, textvariable=self.backup_cost))
        ttk.Label(
            self.form, text="Optional: somewhere else to buy it, and their price. "
                            "The Reorder tab lets you pick either.",
            style="Muted.TLabel", wraplength=300,
        ).grid(row=self._row, column=0, columnspan=2, sticky="w", pady=(0, 4))  # fmt: skip
        self._row += 1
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

    def apply(self) -> Optional[bool]:
        if not self.cost.get().strip():
            raise ValidationError("Enter a unit cost, so spending adds up correctly.")
        cents = to_cents(self.cost.get(), "Unit cost")
        if cents == 0 and not self.confirm(
            "The unit cost is $0.00, so this item will count as free in Expenses "
            "and on the Reorder tab. Save it anyway?"
        ):
            return False
        backup_name = self.backup.get().strip()
        if backup_name == NO_BACKUP:
            backup_name = ""
        if backup_name and not self.sup.get().strip():
            raise ValidationError("Choose a main supplier before adding a backup one.")
        if backup_name and backup_name.lower() == self.sup.get().strip().lower():
            raise ValidationError("The backup supplier must be different from the main one.")
        backup_cents = to_cents(self.backup_cost.get() or "0", "Backup price") if backup_name else 0
        sid = self.inv.ensure_supplier(
            self.sup.get(), self.sup_phone.get(), self.sup_email.get()
        )
        bid = self._backup_id(backup_name)
        if self.ingredient is None:
            self.inv.add_ingredient(
                self.name.get(), self.cats[self.cat.get()], self.unit.get(),
                self.reorder.get(), self.par.get(), cents, sid, bid, backup_cents,
            )  # fmt: skip
        else:
            i = self.ingredient
            i.name, i.category_id = self.name.get(), self.cats[self.cat.get()]
            i.unit, i.supplier_id = self.unit.get(), sid
            i.reorder_level, i.par_level = self.reorder.get(), self.par.get()
            i.unit_cost_cents = cents
            i.backup_supplier_id, i.backup_unit_cost_cents = bid, backup_cents
            self.inv.update_ingredient(i)

    def _backup_id(self, name: str):
        """The backup supplier's id, adding it as a new supplier if it's new.

        Unlike the main supplier, typing a backup name doesn't change any
        saved phone or email, since this form has no contact boxes for it.
        """
        if not name:
            return None
        for existing in self.inv.list_suppliers():
            if existing.name.lower() == name.lower():
                return existing.supplier_id
        return self.inv.save_supplier(Supplier(0, name))


class MovementDialog(_Dialog):
    """Receive, use, waste, or adjust the count of one ingredient."""

    TITLES = {
        "RECEIVE": "Receive delivery",
        "USE": "Record use",
        "WASTE": "Record waste",
        "ADJUST": "Adjust count",
    }

    def __init__(
        self, parent: tk.Misc, inv: InventoryService, ingredient: Ingredient, kind: str,
        quantity: float | None = None, unit_cost_cents: int | None = None,
        from_backup: bool = False,
    ) -> None:  # fmt: skip
        super().__init__(parent, f"{self.TITLES[kind]}: {ingredient.name}")
        self.inv, self.ing, self.kind = inv, ingredient, kind
        self.from_backup = from_backup
        on_hand = f"{ingredient.quantity_on_hand:g} {ingredient.unit} on hand now"
        if kind == "RECEIVE":
            source = ingredient.backup_supplier_name if from_backup else ingredient.supplier_name
            if source:
                on_hand += f"  ·  from {source}"
        ttk.Label(
            self.form, text=on_hand, style="Muted.TLabel",
        ).grid(row=self._row, column=0, columnspan=2, sticky="w", pady=(0, 6))  # fmt: skip
        self._row += 1
        qty_label = "Counted on shelf" if kind == "ADJUST" else f"Quantity ({ingredient.unit})"
        self.qty = tk.StringVar(value=f"{quantity:g}" if quantity else "")
        first = self.add_field(qty_label, ttk.Entry(self.form, textvariable=self.qty))
        if unit_cost_cents is None:
            unit_cost_cents = (
                ingredient.backup_unit_cost_cents if from_backup else ingredient.unit_cost_cents
            )
        self.cost = tk.StringVar(value=f"{unit_cost_cents / 100:.2f}")
        if kind == "RECEIVE":
            self.add_field("Unit cost ($)", ttk.Entry(self.form, textvariable=self.cost))
        self.when = tk.StringVar(value=date.today().isoformat())
        self.add_field("Date", ttk.Entry(self.form, textvariable=self.when))
        self.note = tk.StringVar()
        self.add_field("Note", ttk.Entry(self.form, textvariable=self.note, width=30))
        first.focus_set()

    def apply(self) -> Optional[bool]:
        try:
            when = datetime.strptime(self.when.get().strip(), "%Y-%m-%d").date()
        except ValueError:
            raise ValidationError("Date must look like YYYY-MM-DD.") from None
        iid, note = self.ing.ingredient_id, self.note.get()
        if self.kind == "RECEIVE":
            cents = to_cents(self.cost.get(), "Unit cost")
            if cents == 0 and not self.confirm(
                "The unit cost is $0.00, so this delivery will count as free in "
                "Expenses. Save it anyway?"
            ):
                return False
            self.inv.receive_stock(
                iid, self.qty.get(), cents, when, note,
                from_backup=self.from_backup,
            )  # fmt: skip
        elif self.kind == "ADJUST":
            self.inv.adjust_count(iid, self.qty.get(), when, note)
        else:
            warning = self.inv.unusual_amount_warning(iid, self.kind, self.qty.get())
            if warning and not self.confirm(warning):
                return False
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
        self.phone = tk.StringVar(value=staff.phone if staff else "")
        first = self.add_field("Name", ttk.Entry(self.form, textvariable=self.name, width=28))
        self.add_field("Role", ttk.Combobox(self.form, textvariable=self.role, values=DEFAULT_ROLES))
        self.add_field("Hourly pay ($)", ttk.Entry(self.form, textvariable=self.rate))
        self.add_field("Phone", ttk.Entry(self.form, textvariable=self.phone))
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
            self.sched.add_staff(self.name.get(), self.role.get(), rate, self.phone.get())
        else:
            self.sched.update_staff(
                self.staff.staff_id, self.name.get(), self.role.get(), rate, self.phone.get()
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


class SupplierDialog(_Dialog):
    """Add or edit a supplier's name and contact details."""

    def __init__(self, parent: tk.Misc, inv: InventoryService, supplier: Optional[Supplier] = None) -> None:
        super().__init__(parent, "Edit supplier" if supplier else "Add supplier")
        self.inv, self.supplier = inv, supplier
        s = supplier
        self.name = tk.StringVar(value=s.name if s else "")
        self.phone = tk.StringVar(value=(s.phone or "") if s else "")
        self.email = tk.StringVar(value=(s.email or "") if s else "")
        self.notes = tk.StringVar(value=(s.notes or "") if s else "")
        first = self.add_field("Name", ttk.Entry(self.form, textvariable=self.name, width=32))
        self.add_field("Phone", ttk.Entry(self.form, textvariable=self.phone))
        self.add_field("Email", ttk.Entry(self.form, textvariable=self.email))
        self.add_field("Notes", ttk.Entry(self.form, textvariable=self.notes, width=32))
        ttk.Label(
            self.form, text="e.g. delivery days, account number, minimum order",
            style="Muted.TLabel",
        ).grid(row=self._row, column=1, sticky="w")
        self._row += 1
        first.focus_set()

    def apply(self) -> None:
        self.inv.save_supplier(Supplier(
            self.supplier.supplier_id if self.supplier else 0,
            self.name.get(),
            self.phone.get().strip() or None,
            self.email.get().strip() or None,
            self.notes.get().strip() or None,
        ))  # fmt: skip


class RestaurantNameDialog(_Dialog):
    """Set the restaurant name shown in the title bar."""

    def __init__(self, parent: tk.Misc, settings) -> None:
        super().__init__(parent, "Restaurant name")
        self.settings = settings
        self.name = tk.StringVar(value=settings.restaurant_name)
        first = self.add_field("Restaurant name", ttk.Entry(self.form, textvariable=self.name, width=30))
        ttk.Label(self.form, text="Shown in the title bar. Leave empty for none.",
                  style="Muted.TLabel").grid(row=self._row, column=1, sticky="w")  # fmt: skip
        self._row += 1
        first.focus_set()

    def apply(self) -> None:
        name = " ".join(self.name.get().split())
        if len(name) > 60:
            raise ValidationError("Restaurant name must be 60 characters or fewer.")
        self.settings.restaurant_name = name
        self.settings.save()


class OrderLineDialog(_Dialog):
    """Change one line of the next order: amount, price, or supplier."""

    def __init__(self, parent: tk.Misc, inv: InventoryService, ingredient: Ingredient, line=None) -> None:
        super().__init__(parent, f"Change order: {ingredient.name}")
        self.inv, self.ing = inv, ingredient
        ov = inv.reorder_override(ingredient.ingredient_id)
        self.use_backup = tk.BooleanVar(value=bool(ov and ov.use_backup))
        has_backup = ingredient.backup_supplier_id is not None
        if has_backup:
            ttk.Label(self.form, text="Buy from").grid(row=self._row, column=0, sticky="nw", pady=4)
            box = ttk.Frame(self.form)
            box.grid(row=self._row, column=1, sticky="w", pady=4)
            for value, name, cents in (
                (False, ingredient.supplier_name or "Main supplier", ingredient.unit_cost_cents),
                (True, ingredient.backup_supplier_name, ingredient.backup_unit_cost_cents),
            ):
                ttk.Radiobutton(box, text=f"{name}  ({fmt(cents)} / {ingredient.unit})",
                                value=value, variable=self.use_backup,
                                command=self._price_hint).pack(anchor="w")  # fmt: skip
            self._row += 1
        suggested = max(ingredient.par_level - ingredient.quantity_on_hand, 0)
        self.qty = tk.StringVar(value=f"{ov.quantity:g}" if ov and ov.quantity else "")
        self.price = tk.StringVar(
            value=f"{ov.unit_cost_cents / 100:.2f}" if ov and ov.unit_cost_cents is not None else ""
        )
        first = self.add_field(f"Amount ({ingredient.unit})", ttk.Entry(self.form, textvariable=self.qty))
        ttk.Label(self.form, text=f"Leave empty for the suggested {suggested:g} {ingredient.unit}.",
                  style="Muted.TLabel").grid(row=self._row, column=1, sticky="w")  # fmt: skip
        self._row += 1
        self.add_field("Price this time ($)", ttk.Entry(self.form, textvariable=self.price))
        self.price_hint = ttk.Label(self.form, style="Muted.TLabel")
        self.price_hint.grid(row=self._row, column=1, sticky="w")
        self._row += 1
        self._price_hint()
        ttk.Label(
            self.form, style="Muted.TLabel", wraplength=330,
            text="Only this order changes. It goes back to normal when you receive the delivery.",
        ).grid(row=self._row, column=0, columnspan=2, sticky="w", pady=(8, 0))  # fmt: skip
        self._row += 1
        if ov is not None:
            ttk.Button(self.bar, text="Undo changes", command=self._undo).pack(side="left", padx=(0, 30))
        first.focus_set()

    def _price_hint(self) -> None:
        i = self.ing
        usual = i.backup_unit_cost_cents if self.use_backup.get() else i.unit_cost_cents
        self.price_hint.config(text=f"Leave empty for the usual {fmt(usual)}, e.g. type a sale price.")

    def _undo(self) -> None:
        self.inv.clear_reorder_override(self.ing.ingredient_id)
        self.destroy()

    def apply(self) -> None:
        qty = self.qty.get().strip() or None
        price = self.price.get().strip()
        cents = to_cents(price, "Price") if price else None
        self.inv.set_reorder_override(self.ing.ingredient_id, qty, cents, self.use_backup.get())


class AddToOrderDialog(_Dialog):
    """Put something on the order that isn't low yet (e.g. extra for a holiday)."""

    def __init__(self, parent: tk.Misc, inv: InventoryService) -> None:
        super().__init__(parent, "Add to order")
        self.inv = inv
        on_list = {l.ingredient_id for l in inv.build_reorder_list()}
        self.items = {i.name: i for i in inv.list_ingredients() if i.ingredient_id not in on_list}
        self.item = tk.StringVar(value=next(iter(self.items), ""))
        self.qty = tk.StringVar()
        first = self.add_field("Ingredient", ttk.Combobox(
            self.form, textvariable=self.item, values=list(self.items), state="readonly", width=28))  # fmt: skip
        self.unit = ttk.Label(self.form, style="Muted.TLabel")
        self.add_field("Amount", ttk.Entry(self.form, textvariable=self.qty))
        self.unit.grid(row=self._row, column=1, sticky="w")
        self._row += 1
        self.item.trace_add("write", lambda *_: self._show_unit())
        self._show_unit()
        first.focus_set()

    def _show_unit(self) -> None:
        i = self.items.get(self.item.get())
        self.unit.config(text=f"in {i.unit}, {i.quantity_on_hand:g} on hand now" if i else "")

    def apply(self) -> None:
        i = self.items.get(self.item.get())
        if i is None:
            raise ValidationError("Pick an ingredient.")
        if not self.qty.get().strip():
            raise ValidationError("Enter how much to order.")
        ov = self.inv.reorder_override(i.ingredient_id)
        self.inv.set_reorder_override(
            i.ingredient_id, self.qty.get(),
            ov.unit_cost_cents if ov else None, bool(ov and ov.use_backup),
        )  # fmt: skip


class EraseDialog(_Dialog):
    """Erase all data, but only after the person types ERASE."""

    WORD = "ERASE"

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, "Erase all data")
        self.confirmed = False
        ttk.Label(
            self.form, wraplength=380, justify="left",
            text="This deletes every ingredient, supplier, delivery, staff member and "
                 "shift. StockPot saves a backup first, so you can bring it all back "
                 "with File → Restore a backup.",
        ).grid(row=self._row, column=0, columnspan=2, sticky="w", pady=(0, 10))  # fmt: skip
        self._row += 1
        self.typed = tk.StringVar()
        first = self.add_field(f"Type {self.WORD} to confirm",
                               ttk.Entry(self.form, textvariable=self.typed, width=14))  # fmt: skip
        self.ok_btn.config(text="Erase everything", style="Danger.TButton")
        first.focus_set()

    def apply(self) -> None:
        if self.typed.get().strip().upper() != self.WORD:
            raise ValidationError(f"Type {self.WORD} in the box to confirm.")
        self.confirmed = True
