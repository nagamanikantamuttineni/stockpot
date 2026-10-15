"""Expenses tab: everything spent in a month, supplies and wages together."""
from __future__ import annotations

import tkinter as tk
from datetime import date
from tkinter import messagebox, ttk

from stockpot.errors import StockAlreadyUsedError, StockPotError
from stockpot.money import fmt
from stockpot.services.expense_service import ExpenseService
from stockpot.ui import theme


def _table(parent: tk.Misc, columns: list[tuple[str, str, int, str]], height: int,
           selectmode: str = "none") -> ttk.Frame:
    """A ledger-style table inside a white frame with thin rules."""
    frame = ttk.Frame(parent, style="Surface.TFrame")
    tk.Frame(frame, height=1, bg=theme.RULE).pack(fill="x")
    tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings",
                        selectmode=selectmode, height=height)  # fmt: skip
    for key, title, width, anchor in columns:
        tree.heading(key, text=title, anchor=anchor)
        tree.column(key, width=width, anchor=anchor, stretch=key == columns[0][0] or key == "desc")
    tree.pack(fill="both", expand=True)
    tk.Frame(frame, height=1, bg=theme.RULE).pack(fill="x")
    frame.tree = tree  # type: ignore[attr-defined]
    return frame


class ExpensesTab(ttk.Frame):
    """Month view of deliveries and wages with a full ledger underneath."""

    def __init__(
        self, parent: tk.Misc, expenses: ExpenseService, on_change=lambda: None
    ) -> None:
        super().__init__(parent)
        self.expenses, self.on_change = expenses, on_change
        self._lines: dict = {}
        today = date.today()
        self.year, self.month = today.year, today.month
        self._build()
        self.refresh()

    def _build(self) -> None:
        bar = ttk.Frame(self, padding=(16, 12, 16, 6))
        bar.pack(fill="x")
        ttk.Button(bar, text="Previous month", command=lambda: self.move(-1)).pack(side="left")
        ttk.Button(bar, text="This month", command=self.go_today).pack(side="left", padx=2)
        ttk.Button(bar, text="Next month", command=lambda: self.move(1)).pack(side="left")
        self.title = tk.StringVar()
        ttk.Label(bar, textvariable=self.title, font=(None, 0, "bold")).pack(side="left", padx=16)
        self.remove_btn = ttk.Button(bar, text="Remove selected", command=self.remove_selected)
        self.remove_btn.pack(side="right")
        self.remove_btn.state(["disabled"])

        totals = ttk.Frame(self, padding=(16, 6, 16, 10))
        totals.pack(fill="x")
        self.vars = {k: tk.StringVar() for k in ("supplies", "labor", "total")}
        cards = (
            ("supplies", "Supply deliveries", theme.GREEN_TINT, theme.GREEN_INK),
            ("labor", "Staff wages", theme.BLUE_TINT, theme.BLUE),
            ("total", "Total spent", theme.HEADER, "#FFFFFF"),
        )
        for col, (key, label, bg, fg) in enumerate(cards):
            totals.columnconfigure(col, weight=1, uniform="card")
            card = tk.Frame(totals, bg=bg, padx=16, pady=10)
            card.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 6, 0))
            tk.Label(card, text=label, bg=bg, fg=fg).pack(anchor="w")
            tk.Label(card, textvariable=self.vars[key], bg=bg, fg=fg,
                     font=(None, 17, "bold")).pack(anchor="w")  # fmt: skip

        mid = ttk.Frame(self, padding=(16, 0, 16, 8))
        mid.pack(fill="x")
        mid.columnconfigure(0, weight=1, uniform="half")
        mid.columnconfigure(1, weight=1, uniform="half")
        left = _table(mid, [("cat", "Supplies by category", 220, "w"), ("amt", "Spent", 90, "e")], 5)
        right = _table(mid, [("who", "Wages by person", 200, "w"), ("hrs", "Hours", 60, "e"),
                             ("amt", "Paid", 90, "e")], 5)  # fmt: skip
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self.cat_tree, self.who_tree = left.tree, right.tree

        ledger = _table(self, [("date", "Date", 100, "w"), ("kind", "Type", 90, "w"),
                               ("desc", "Description", 520, "w"), ("amt", "Amount", 110, "e")], 10,
                        selectmode="browse")  # fmt: skip
        ledger.pack(fill="both", expand=True, padx=16)
        self.ledger_tree = ledger.tree
        self.ledger_tree.bind(
            "<<TreeviewSelect>>",
            lambda _e: self.remove_btn.state(
                ["!disabled"] if self.ledger_tree.selection() else ["disabled"]
            ),
        )
        self.ledger_tree.tag_configure("Delivery", background=theme.GREEN_TINT, foreground=theme.GREEN_INK)
        self.ledger_tree.tag_configure("Wages", background=theme.BLUE_TINT, foreground=theme.BLUE)
        self.note = tk.StringVar()
        ttk.Label(self, textvariable=self.note, style="Muted.TLabel", padding=(16, 8, 16, 12)).pack(fill="x")

    @property
    def key(self) -> str:
        """The shown month as YYYY-MM."""
        return f"{self.year:04d}-{self.month:02d}"

    def move(self, delta: int) -> None:
        """Step the month forwards or backwards."""
        index = self.year * 12 + (self.month - 1) + delta
        self.year, self.month = index // 12, index % 12 + 1
        self.refresh()

    def go_today(self) -> None:
        """Jump to the current month."""
        today = date.today()
        self.year, self.month = today.year, today.month
        self.refresh()

    def refresh(self) -> None:
        """Reload the month's numbers."""
        s = self.expenses.get_month(self.key)
        self.title.set(date(self.year, self.month, 1).strftime("%B %Y"))
        self.vars["supplies"].set(fmt(s.supplies_cents))
        self.vars["labor"].set(fmt(s.labor_cents))
        self.vars["total"].set(fmt(s.total_cents))
        for tree in (self.cat_tree, self.who_tree, self.ledger_tree):
            tree.delete(*tree.get_children())
        for cat, cents in s.supplies_by_category:
            self.cat_tree.insert("", "end", values=(cat, fmt(cents)))
        for name, hours, cents in s.labor_by_person:
            self.who_tree.insert("", "end", values=(name, f"{hours:g}", fmt(cents)))
        self._lines = {}
        self.remove_btn.state(["disabled"])
        for n, line in enumerate(s.ledger):
            self._lines[str(n)] = line
            self.ledger_tree.insert(
                "", "end", iid=str(n),
                tags=(line.kind,),
                values=(date.fromisoformat(line.date).strftime("%b %d"), line.kind,
                        line.description, fmt(line.amount_cents)),
            )  # fmt: skip
        self.note.set(
            "Wages come from scheduled shifts. Supply costs come from recorded deliveries."
            if s.ledger
            else "Nothing spent this month yet. Record a delivery or schedule a shift."
        )

    def remove_selected(self) -> None:
        """Remove the selected delivery or shift after confirming."""
        sel = self.ledger_tree.selection()
        if not sel:
            return
        line = self._lines[sel[0]]
        if line.kind == "Delivery":
            ask = (f"Remove this delivery?\n\n{line.description} ({fmt(line.amount_cents)})\n\n"
                   "Stock of that item goes down by the delivered amount, and the cost "
                   "leaves this month's spending.")
        else:
            ask = f"Remove this shift?\n\n{line.description} ({fmt(line.amount_cents)})"
        if not messagebox.askyesno("Remove expense", ask):
            return
        try:
            try:
                self.expenses.remove(line)
            except StockAlreadyUsedError:
                if not messagebox.askyesno(
                    "Remove anyway?",
                    "Some of this delivery has already been used or counted away, so the "
                    "stock can't be reversed exactly.\n\nRemove it anyway? The delivery and "
                    "its cost disappear from your expenses, and the stock is set to what is "
                    "left after taking this delivery out (never below zero). Your use and "
                    "waste records stay.",
                ):
                    return
                self.expenses.remove(line, force=True)
        except StockPotError as exc:
            messagebox.showwarning("Cannot remove", str(exc))
        self.on_change()
