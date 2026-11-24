"""Suppliers tab: everyone the restaurant buys from, with contact details."""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable

from stockpot.errors import StockPotError
from stockpot.services.inventory_service import InventoryService
from stockpot.ui import theme
from stockpot.ui.dialogs import SupplierDialog

COLUMNS = [
    ("name", "Supplier", 220, "w"),
    ("phone", "Phone", 130, "w"),
    ("email", "Email", 200, "w"),
    ("main", "Main for", 90, "e"),
    ("backup", "Backup for", 95, "e"),
    ("notes", "Notes", 240, "w"),
]


class SuppliersTab(ttk.Frame):
    """Add, edit and remove suppliers; see how many ingredients use each."""

    def __init__(
        self, parent: tk.Misc, inv: InventoryService, on_change: Callable[[], None]
    ) -> None:
        super().__init__(parent)
        self.inv, self.on_change = inv, on_change
        self._build()
        self.refresh()

    def _build(self) -> None:
        actions = ttk.Frame(self, padding=(16, 12, 16, 10))
        actions.pack(fill="x")
        ttk.Button(actions, text="Add supplier", style="Primary.TButton",
                   command=self.add).pack(side="left", padx=(0, 14))  # fmt: skip
        self.edit_btn = ttk.Button(actions, text="Edit", command=self.edit)
        self.edit_btn.pack(side="left", padx=(0, 2))
        self.delete_btn = ttk.Button(actions, text="Delete", command=self.delete)
        self.delete_btn.pack(side="left")
        ttk.Label(
            actions, style="Muted.TLabel",
            text="Choose each ingredient's main and backup supplier in Inventory → Edit.",
        ).pack(side="right")  # fmt: skip

        table = ttk.Frame(self, style="Surface.TFrame")
        table.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        tk.Frame(table, height=1, bg=theme.RULE).pack(fill="x")
        body = ttk.Frame(table, style="Surface.TFrame")
        body.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(
            body, columns=[c[0] for c in COLUMNS], show="headings", selectmode="browse"
        )
        for key, title, width, anchor in COLUMNS:
            self.tree.heading(key, text=title, anchor=anchor)
            self.tree.column(key, width=width, anchor=anchor, stretch=key in ("name", "notes"))
        sb = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.tag_configure("unused", foreground=theme.MUTED)
        self.tree.bind("<Double-1>", lambda _e: self.edit())
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._sync())
        tk.Frame(table, height=1, bg=theme.RULE).pack(fill="x", side="bottom")
        self.empty = ttk.Label(
            body, style="Empty.TLabel", justify="center",
            text="No suppliers yet.\nChoose Add supplier, or type one in when you add an ingredient.",
        )  # fmt: skip

    def refresh(self) -> None:
        """Reload the table."""
        usage = self.inv.supplier_usage()
        keep = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        suppliers = self.inv.list_suppliers()
        for s in suppliers:
            main, backup = usage.get(s.supplier_id, (0, 0))
            items = lambda n: f"{n} item{'s' if n != 1 else ''}" if n else "–"  # noqa: E731
            self.tree.insert(
                "", "end", iid=str(s.supplier_id),
                tags=() if main or backup else ("unused",),
                values=(s.name, s.phone or "", s.email or "", items(main), items(backup),
                        " ".join((s.notes or "").split())),
            )  # fmt: skip
        for iid in keep:
            if self.tree.exists(iid):
                self.tree.selection_set(iid)
        if suppliers:
            self.empty.place_forget()
        else:
            self.empty.place(relx=0.5, rely=0.4, anchor="center")
        self._sync()

    def _selected(self):
        sel = self.tree.selection()
        if not sel:
            return None
        return next((s for s in self.inv.list_suppliers() if str(s.supplier_id) == sel[0]), None)

    def _sync(self) -> None:
        state = ["!disabled"] if self.tree.selection() else ["disabled"]
        self.edit_btn.state(state)
        self.delete_btn.state(state)

    def add(self) -> None:
        SupplierDialog(self, self.inv).show()
        self.on_change()

    def edit(self) -> None:
        s = self._selected()
        if s:
            SupplierDialog(self, self.inv, s).show()
            self.on_change()

    def delete(self) -> None:
        s = self._selected()
        if not s:
            return
        if not messagebox.askyesno(
            "Delete supplier", f"Delete {s.name}? Past deliveries are kept.", parent=self
        ):
            return
        try:
            self.inv.delete_supplier(s.supplier_id)
        except StockPotError as exc:
            messagebox.showerror("StockPot", str(exc), parent=self)
            return
        self.on_change()
