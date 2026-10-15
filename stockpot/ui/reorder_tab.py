"""Reorder tab: what to buy now, grouped by supplier."""
from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Callable

from stockpot.errors import StockPotError
from stockpot.money import fmt
from stockpot.services.inventory_service import InventoryService
from stockpot.services.report_service import ReportService
from stockpot.ui import theme
from stockpot.ui.dialogs import MovementDialog

COLUMNS = [
    ("item", "Supplier / ingredient", 280, "w"),
    ("on_hand", "On hand", 100, "e"),
    ("reorder", "Reorder at", 100, "e"),
    ("order", "Order", 120, "e"),
    ("cost", "Unit cost", 100, "e"),
    ("total", "Estimated cost", 130, "e"),
]


class ReorderTab(ttk.Frame):
    """Everything at or below its reorder level, with a suggested quantity to reach par."""

    def __init__(
        self,
        parent: tk.Misc,
        inv: InventoryService,
        reports: ReportService,
        on_change: Callable[[], None],
    ) -> None:
        super().__init__(parent)
        self.inv, self.reports, self.on_change = inv, reports, on_change
        self._lines: dict[str, object] = {}
        self._build()
        self.refresh()

    def _build(self) -> None:
        bar = ttk.Frame(self, padding=(16, 12, 16, 10))
        bar.pack(fill="x")
        ttk.Label(
            bar,
            text="Suggested order = par level minus what is on hand.",
            style="Muted.TLabel",
        ).pack(side="left")
        self.csv_btn = ttk.Button(bar, text="Export CSV", command=self.export_csv)
        self.csv_btn.pack(side="right")
        self.copy_btn = ttk.Button(bar, text="Copy order list", command=self.copy_text)
        self.copy_btn.pack(side="right", padx=4)
        self.receive_btn = ttk.Button(
            bar, text="Receive selected", style="Primary.TButton", command=self.receive
        )
        self.receive_btn.pack(side="right", padx=(0, 14))
        self.receive_btn.state(["disabled"])

        table = ttk.Frame(self, style="Surface.TFrame")
        table.pack(fill="both", expand=True, padx=16, pady=(0, 6))
        tk.Frame(table, height=1, bg=theme.RULE).pack(fill="x")
        body = ttk.Frame(table, style="Surface.TFrame")
        body.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(
            body, columns=[c[0] for c in COLUMNS], show="headings", selectmode="browse"
        )
        for key, title, width, anchor in COLUMNS:
            self.tree.heading(key, text=title, anchor=anchor)
            self.tree.column(key, width=width, anchor=anchor, stretch=key == "item")
        sb = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.tag_configure("group", background=theme.BLUE_TINT, foreground=theme.BLUE)
        self.tree.tag_configure("low", foreground=theme.ALERT)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._sync())
        tk.Frame(table, height=1, bg=theme.RULE).pack(fill="x", side="bottom")

        self.total = tk.StringVar()
        ttk.Label(self, textvariable=self.total, style="Status.TLabel").pack(
            fill="x", padx=16, pady=(0, 10)
        )
        self.empty = ttk.Label(
            body,
            style="Empty.TLabel",
            justify="center",
            text="Nothing to order.\nEvery ingredient is above its reorder level.",
        )

    def refresh(self) -> None:
        """Rebuild the list from current stock."""
        lines = self.inv.build_reorder_list()
        self.tree.delete(*self.tree.get_children())
        self._lines = {}
        grand, current, group_iid, group_total = 0, None, None, 0

        def close_group() -> None:
            if group_iid is not None:
                self.tree.set(group_iid, "total", fmt(group_total))

        for l in lines:
            if l.supplier != current:
                close_group()
                current, group_total = l.supplier, 0
                group_iid = self.tree.insert(
                    "", "end", iid=f"g:{l.supplier}", tags=("group",),
                    values=(
                        f"{l.supplier}   {l.supplier_contact}" if l.supplier_contact else l.supplier,
                        "", "", "", "", "",
                    ),
                )  # fmt: skip
            iid = str(l.ingredient_id)
            self._lines[iid] = l
            self.tree.insert(
                "", "end", iid=iid, tags=("low",),
                values=(f"    {l.ingredient}", f"{l.on_hand:g} {l.unit}",
                        f"{l.reorder_level:g}", f"{l.suggested_qty:g} {l.unit}",
                        fmt(l.unit_cost_cents), fmt(l.estimated_cost_cents)),
            )  # fmt: skip
            group_total += l.estimated_cost_cents
            grand += l.estimated_cost_cents
        close_group()
        if lines:
            self.empty.place_forget()
            noun = "item" if len(lines) == 1 else "items"
            self.total.set(f"{len(lines)} {noun} to order, estimated total {fmt(grand)}")
        else:
            self.empty.place(relx=0.5, rely=0.4, anchor="center")
            self.total.set("")
        self.copy_btn.state(["!disabled"] if lines else ["disabled"])
        self.csv_btn.state(["!disabled"] if lines else ["disabled"])
        self._sync()

    def _sync(self) -> None:
        sel = self.tree.selection()
        ok = bool(sel) and sel[0] in self._lines
        self.receive_btn.state(["!disabled"] if ok else ["disabled"])

    def receive(self) -> None:
        """Open Receive delivery for the selected ingredient."""
        sel = self.tree.selection()
        if sel and sel[0] in self._lines:
            MovementDialog(self, self.inv, self.inv.get(int(sel[0])), "RECEIVE").show()
            self.on_change()

    def copy_text(self) -> None:
        """Put the order list on the clipboard as plain text."""
        text = self.reports.order_text(self.inv.build_reorder_list())
        self.clipboard_clear()
        self.clipboard_append(text)
        messagebox.showinfo("Copied", "The order list is on your clipboard. Paste it into an email or text.")

    def export_csv(self) -> None:
        """Save the order list as a CSV file."""
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".csv", initialfile="reorder-list.csv",
            filetypes=[("CSV file", "*.csv")],
        )  # fmt: skip
        if not path:
            return
        try:
            n = self.reports.export_reorder_list(path)
        except (StockPotError, OSError) as exc:
            messagebox.showerror("StockPot", f"Could not save the file: {exc}")
            return
        messagebox.showinfo("Saved", f"Saved {n} lines to {path}")
