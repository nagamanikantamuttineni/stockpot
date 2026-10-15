"""Inventory tab: the ledger of everything in stock."""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable

from stockpot.errors import InsufficientStockError, StockPotError
from stockpot.money import fmt
from stockpot.services.inventory_service import InventoryService
from stockpot.ui import theme
from stockpot.ui.dialogs import IngredientDialog, MovementDialog

COLUMNS = [
    ("name", "Ingredient", 230, "w"),
    ("category", "Category", 170, "w"),
    ("on_hand", "On hand", 90, "e"),
    ("unit", "Unit", 70, "w"),
    ("reorder", "Reorder at", 105, "e"),
    ("cost", "Unit cost", 90, "e"),
    ("supplier", "Supplier", 190, "w"),
    ("status", "Status", 110, "w"),
]


class InventoryTab(ttk.Frame):
    """Searchable ingredient table with stock actions for the selected row."""

    def __init__(
        self, parent: tk.Misc, inv: InventoryService, on_change: Callable[[], None]
    ) -> None:
        super().__init__(parent)
        self.inv, self.on_change = inv, on_change
        self._sort_key, self._sort_rev = "name", False
        self._build()
        self.refresh()

    # ---- layout ----
    def _build(self) -> None:
        bar = ttk.Frame(self, padding=(16, 12, 16, 4))
        bar.pack(fill="x")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *_: self.refresh())
        ttk.Label(bar, text="Search", style="Muted.TLabel").pack(side="left", padx=(0, 8))
        ttk.Entry(bar, textvariable=self.search, width=26).pack(side="left", padx=(0, 20))
        ttk.Label(bar, text="Category", style="Muted.TLabel").pack(side="left", padx=(0, 8))
        self.cat = tk.StringVar(value="All categories")
        self.cat_box = ttk.Combobox(bar, textvariable=self.cat, state="readonly", width=20)
        self.cat_box.pack(side="left")
        self.cat_box.bind("<<ComboboxSelected>>", lambda _e: self.refresh())

        actions = ttk.Frame(self, padding=(16, 6, 16, 10))
        actions.pack(fill="x")
        ttk.Button(actions, text="Add ingredient", style="Primary.TButton",
                   command=self.add).pack(side="left", padx=(0, 14))  # fmt: skip
        self.needs_row: list[ttk.Button] = []
        for text, cmd in (
            ("Receive delivery", lambda: self.move("RECEIVE")),
            ("Record use", lambda: self.move("USE")),
            ("Record waste", lambda: self.move("WASTE")),
            ("Adjust count", lambda: self.move("ADJUST")),
            ("Edit", self.edit),
            ("Deactivate", self.deactivate),
        ):
            b = ttk.Button(actions, text=text, command=cmd)
            b.pack(side="left", padx=(0, 2))
            self.needs_row.append(b)

        table = ttk.Frame(self, style="Surface.TFrame")
        table.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        tk.Frame(table, height=1, bg=theme.RULE).pack(fill="x")
        body = ttk.Frame(table, style="Surface.TFrame")
        body.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(
            body, columns=[c[0] for c in COLUMNS], show="headings", selectmode="browse"
        )
        for key, title, width, anchor in COLUMNS:
            self.tree.heading(key, text=title, anchor=anchor,
                              command=lambda k=key: self._sort(k))  # fmt: skip
            self.tree.column(key, width=width, anchor=anchor, stretch=key in ("name", "supplier"))
        sb = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.tag_configure("low", foreground=theme.ALERT, background=theme.ALERT_TINT)
        self.tree.tag_configure("soon", foreground=theme.AMBER_INK, background=theme.AMBER_TINT)
        self.tree.bind("<Double-1>", lambda _e: self.edit())
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._sync_buttons())
        tk.Frame(table, height=1, bg=theme.RULE).pack(fill="x", side="bottom")

        self.empty = ttk.Label(
            body,
            style="Empty.TLabel",
            justify="center",
            text="No ingredients yet.\nChoose Add ingredient to start your list,\n"
            "or load sample data from the File menu.",
        )

    # ---- data ----
    def refresh(self) -> None:
        """Reload the table from the database."""
        cats = {c.name: c.category_id for c in self.inv.categories.list()}
        self.cat_box["values"] = ["All categories"] + list(cats)
        cid = cats.get(self.cat.get())
        rows = self.inv.list_ingredients(self.search.get(), cid)
        keyfn = {
            "name": lambda i: i.name.lower(),
            "category": lambda i: i.category_name.lower(),
            "on_hand": lambda i: i.quantity_on_hand,
            "unit": lambda i: i.unit,
            "reorder": lambda i: i.reorder_level,
            "cost": lambda i: i.unit_cost_cents,
            "supplier": lambda i: i.supplier_name.lower(),
            "status": lambda i: (i.quantity_on_hand <= i.reorder_level) * 2
            + (i.quantity_on_hand <= i.reorder_level * 1.25),
        }[self._sort_key]
        rows.sort(key=keyfn, reverse=self._sort_rev or self._sort_key == "status")
        keep = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for i in rows:
            low = i.quantity_on_hand <= i.reorder_level
            soon = not low and i.quantity_on_hand <= i.reorder_level * 1.25
            tag = ("low",) if low else ("soon",) if soon else ()
            self.tree.insert(
                "", "end", iid=str(i.ingredient_id), tags=tag,
                values=(i.name, i.category_name, f"{i.quantity_on_hand:,.2f}", i.unit,
                        f"{i.reorder_level:g}", fmt(i.unit_cost_cents),
                        i.supplier_name or "None", "Low" if low else "Reorder soon" if soon else ""),
            )  # fmt: skip
        for iid in keep:
            if self.tree.exists(iid):
                self.tree.selection_set(iid)
        if rows:
            self.empty.place_forget()
        else:
            self.empty.place(relx=0.5, rely=0.4, anchor="center")
        self._sync_buttons()

    def _sync_buttons(self) -> None:
        state = "normal" if self.tree.selection() else "disabled"
        for b in self.needs_row:
            b.state(["!disabled"] if state == "normal" else ["disabled"])

    def _sort(self, key: str) -> None:
        self._sort_rev = (not self._sort_rev) if key == self._sort_key else False
        self._sort_key = key
        self.refresh()

    def _selected(self):
        sel = self.tree.selection()
        return self.inv.get(int(sel[0])) if sel else None

    # ---- actions ----
    def add(self) -> None:
        """Open the Add ingredient dialog."""
        IngredientDialog(self, self.inv).show()
        self.on_change()

    def edit(self) -> None:
        """Open the Edit dialog for the selected row."""
        ing = self._selected()
        if ing:
            IngredientDialog(self, self.inv, ing).show()
            self.on_change()

    def move(self, kind: str) -> None:
        """Open a stock movement dialog for the selected row."""
        ing = self._selected()
        if ing:
            MovementDialog(self, self.inv, ing, kind).show()
            self.on_change()

    def deactivate(self) -> None:
        """Hide the selected ingredient; its history stays."""
        ing = self._selected()
        if not ing or not messagebox.askyesno(
            "Deactivate ingredient",
            f"Hide {ing.name} from the inventory? Its history is kept.",
        ):
            return
        try:
            self.inv.set_active(ing.ingredient_id, False)
        except InsufficientStockError as exc:
            messagebox.showwarning("Not enough stock", str(exc))
        except StockPotError as exc:
            messagebox.showerror("StockPot", str(exc))
        self.on_change()
