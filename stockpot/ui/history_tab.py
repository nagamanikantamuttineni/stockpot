"""History tab: every stock movement, filterable, with CSV export."""
from __future__ import annotations

import tkinter as tk
from datetime import date, datetime
from tkinter import filedialog, messagebox, ttk
from typing import Callable

from stockpot.errors import StockPotError
from stockpot.money import fmt
from stockpot.settings import data_folder
from stockpot.services.inventory_service import InventoryService
from stockpot.services.periods import PERIODS, period_range
from stockpot.services.report_service import ReportService
from stockpot.ui import theme
from stockpot.system import MULTI_SELECT_KEY

TYPES = {"All types": None, "Deliveries": "RECEIVE", "Use": "USE",
         "Waste": "WASTE", "Adjustments": "ADJUST"}  # fmt: skip
LABELS = {"RECEIVE": "Delivery", "USE": "Use", "WASTE": "Waste", "ADJUST": "Adjustment"}

COLUMNS = [
    ("date", "Date", 130, "w"),
    ("item", "Ingredient", 240, "w"),
    ("type", "Type", 110, "w"),
    ("qty", "Quantity", 110, "e"),
    ("cost", "Unit cost", 100, "e"),
    ("total", "Value", 110, "e"),
    ("note", "Note", 300, "w"),
]


def signed_quantity(txn) -> str:
    """Show stock going in as +, going out as -, using the unit.

    The database already stores use and waste as negative quantities.
    """
    return f"{txn.quantity:+g} {txn.unit}"


class HistoryTab(ttk.Frame):
    """Read-only log of deliveries, use, waste and count adjustments."""

    def __init__(self, parent: tk.Misc, inv: InventoryService, reports: ReportService,
                 on_change: Callable[[], None] = lambda: None) -> None:
        super().__init__(parent)
        self.inv, self.reports, self.on_change = inv, reports, on_change
        self._rows: list = []
        self._ids: dict[str, int | None] = {}
        self._build()
        self.refresh()

    def _build(self) -> None:
        bar = ttk.Frame(self, padding=(16, 12, 16, 10))
        bar.pack(fill="x")
        self.item = tk.StringVar(value="All ingredients")
        self.type = tk.StringVar(value="All types")
        self.period = tk.StringVar(value="All time")
        for label, var, values, width in (
            ("Ingredient", self.item, [], 24),
            ("Type", self.type, list(TYPES), 14),
            ("Period", self.period, PERIODS, 14),
        ):
            ttk.Label(bar, text=label, style="Muted.TLabel").pack(side="left", padx=(0, 6))
            box = ttk.Combobox(bar, textvariable=var, values=values, state="readonly", width=width)
            box.pack(side="left", padx=(0, 16))
            box.bind("<<ComboboxSelected>>", lambda _e: self.refresh())
            if label == "Ingredient":
                self.item_box = box
        actions = ttk.Frame(self, padding=(16, 0, 16, 10))
        actions.pack(fill="x")
        self.delete_btn = ttk.Button(actions, text="Delete selected", command=self.delete_selected)
        self.delete_btn.pack(side="left")
        self.delete_btn.state(["disabled"])
        self.clear_btn = ttk.Button(actions, text="Clear all history", command=self.clear_all)
        self.clear_btn.pack(side="left", padx=4)
        ttk.Label(actions, text=f"Hold Shift or {MULTI_SELECT_KEY} to select several rows.",
                  style="Muted.TLabel").pack(side="left", padx=12)  # fmt: skip
        self.csv_btn = ttk.Button(actions, text="Export CSV", command=self.export_csv)
        self.csv_btn.pack(side="right")

        table = ttk.Frame(self, style="Surface.TFrame")
        table.pack(fill="both", expand=True, padx=16, pady=(0, 6))
        tk.Frame(table, height=1, bg=theme.RULE).pack(fill="x")
        body = ttk.Frame(table, style="Surface.TFrame")
        body.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(body, columns=[c[0] for c in COLUMNS], show="headings",
                                 selectmode="extended")  # fmt: skip
        for key, title, width, anchor in COLUMNS:
            self.tree.heading(key, text=title, anchor=anchor)
            self.tree.column(key, width=width, anchor=anchor, stretch=key in ("item", "note"))
        sb = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.tag_configure("RECEIVE", background=theme.GREEN_TINT, foreground=theme.GREEN_INK)
        self.tree.tag_configure("WASTE", background=theme.ALERT_TINT, foreground=theme.ALERT)
        self.tree.tag_configure("ADJUST", background=theme.BLUE_TINT, foreground=theme.BLUE)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._sync())
        tk.Frame(table, height=1, bg=theme.RULE).pack(fill="x", side="bottom")
        self.count = tk.StringVar()
        ttk.Label(self, textvariable=self.count, style="Status.TLabel").pack(fill="x", padx=16, pady=(0, 8))
        self.empty = ttk.Label(body, style="Empty.TLabel", justify="center",
                               text="No stock movements match.\nDeliveries, use, waste and counts appear here.")  # fmt: skip

    def refresh(self) -> None:
        """Reload the log using the current filters."""
        items = self.inv.list_ingredients(include_inactive=True)
        self._ids = {"All ingredients": None}
        for i in items:
            self._ids[i.name if i.is_active else f"{i.name} (inactive)"] = i.ingredient_id
        self.item_box["values"] = list(self._ids)
        if self.item.get() not in self._ids:
            self.item.set("All ingredients")
        start, end = period_range(self.period.get(), date.today())
        self._rows = self.inv.history(self._ids[self.item.get()], TYPES[self.type.get()], start, end)
        self.tree.delete(*self.tree.get_children())
        for n, t in enumerate(self._rows):
            self.tree.insert(
                "", "end", iid=str(n), tags=(t.txn_type,),
                values=(date.fromisoformat(t.txn_date).strftime("%b %d, %Y"), t.ingredient_name,
                        LABELS[t.txn_type], signed_quantity(t), fmt(t.unit_cost_cents),
                        fmt(abs(t.total_cost_cents)), t.note),
            )  # fmt: skip
        if self._rows:
            self.empty.place_forget()
        else:
            self.empty.place(relx=0.5, rely=0.4, anchor="center")
        noun = "movement" if len(self._rows) == 1 else "movements"
        self.count.set(f"{len(self._rows)} {noun}")
        self.csv_btn.state(["!disabled"] if self._rows else ["disabled"])
        self.clear_btn.state(["!disabled"] if self.inv.history() else ["disabled"])
        self._sync()

    def _sync(self) -> None:
        self.delete_btn.state(["!disabled"] if self.tree.selection() else ["disabled"])

    def delete_selected(self) -> None:
        """Erase the highlighted log entries (hold Shift or Ctrl/Command to pick several)."""
        picked = [self._rows[int(i)] for i in self.tree.selection()]
        if not picked:
            return
        deliveries = sum(1 for t in picked if t.txn_type == "RECEIVE")
        extra = (f"\n\n{deliveries} of these are deliveries, which will no longer count "
                 "in your Expenses." if deliveries else "")
        noun = "entry" if len(picked) == 1 else "entries"
        if not messagebox.askyesno(
            "Delete history",
            f"Delete {len(picked)} history {noun}?\n\nThis only removes the log. "
            f"Your stock quantities do not change.{extra}",
        ):
            return
        try:
            self.inv.delete_history([t.txn_id for t in picked])
        except StockPotError as exc:
            messagebox.showerror("StockPot", str(exc))
        self.on_change()

    def clear_all(self) -> None:
        """Erase the entire log after a backup and a clear warning."""
        total = len(self.inv.history())
        if not total or not messagebox.askyesno(
            "Clear all history",
            f"Delete ALL {total} history records?\n\nStock quantities do not change, but "
            "all delivery costs disappear from Expenses.\n\nA backup is saved automatically "
            "first, in your StockPot data folder.",
            icon="warning",
        ):
            return
        try:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            self.inv.db.backup(str(data_folder() / "backups" / f"before-clear-{stamp}{self.inv.db.backup_suffix}"))
            self.inv.clear_history()
        except StockPotError as exc:
            messagebox.showerror("StockPot", f"Nothing was deleted. {exc}")
        self.on_change()

    def export_csv(self) -> None:
        """Save the rows currently shown as a CSV file."""
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".csv", initialfile="stock-history.csv",
            filetypes=[("CSV file", "*.csv")],
        )  # fmt: skip
        if not path:
            return
        try:
            n = self.reports.export_history(path, self._rows)
        except (StockPotError, OSError) as exc:
            messagebox.showerror("StockPot", f"Could not save the file: {exc}")
            return
        messagebox.showinfo("Saved", f"Saved {n} rows to {path}")
