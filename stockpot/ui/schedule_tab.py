"""Schedule tab: a coloured week grid of who works when."""
from __future__ import annotations

import sys
import tkinter as tk
from datetime import date, timedelta
from tkinter import font as tkfont
from tkinter import messagebox, ttk
from typing import Callable

from stockpot.errors import StockPotError
from stockpot.money import fmt
from stockpot.services.schedule_service import ScheduleService, short_time, week_start
from stockpot.ui import theme
from stockpot.ui.dialogs import ShiftDialog, StaffDialog

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
HAND = "pointinghand" if sys.platform == "darwin" else "hand2"


class ScheduleTab(ttk.Frame):
    """Weekly staff schedule. Click a day to add or change a shift."""

    def __init__(
        self, parent: tk.Misc, sched: ScheduleService, on_change: Callable[[], None]
    ) -> None:
        super().__init__(parent)
        self.sched, self.on_change = sched, on_change
        self.monday = week_start(date.today())
        self._build()
        self.refresh()

    # ---- layout ----
    def _build(self) -> None:
        bar = ttk.Frame(self, padding=(16, 12, 16, 10))
        bar.pack(fill="x")
        ttk.Button(bar, text="Previous week", command=lambda: self.shift_week(-7)).pack(side="left")
        ttk.Button(bar, text="Today", command=self.go_today).pack(side="left", padx=2)
        ttk.Button(bar, text="Next week", command=lambda: self.shift_week(7)).pack(side="left")
        self.title = tk.StringVar()
        ttk.Label(bar, textvariable=self.title, font=(None, 0, "bold")).pack(side="left", padx=16)
        ttk.Button(bar, text="Add staff member", style="Primary.TButton",
                   command=self.add_staff).pack(side="right")  # fmt: skip
        legend = ttk.Frame(bar)
        legend.pack(side="right", padx=20)
        for text, bg, fg in (
            ("Before noon", theme.AMBER_TINT, theme.AMBER_INK),
            ("Noon or later", theme.BLUE_TINT, theme.BLUE),
        ):
            tk.Label(legend, text=text, bg=bg, fg=fg, padx=8, pady=2).pack(side="left", padx=2)

        wrap = ttk.Frame(self)
        wrap.pack(fill="both", expand=True, padx=16)
        self.canvas = tk.Canvas(wrap, bg=theme.BG, highlightthickness=0, borderwidth=0)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.grid_frame = tk.Frame(self.canvas, bg=theme.RULE)
        self.window = self.canvas.create_window((0, 0), window=self.grid_frame, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.window, width=e.width))
        self.grid_frame.bind(
            "<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )
        for w in (self.canvas, self.grid_frame):
            w.bind("<MouseWheel>", self._wheel)
            w.bind("<Button-4>", lambda _e: self.canvas.yview_scroll(-1, "units"))
            w.bind("<Button-5>", lambda _e: self.canvas.yview_scroll(1, "units"))

        foot = ttk.Frame(self, padding=(16, 8, 16, 12))
        foot.pack(fill="x")
        ttk.Label(
            foot, style="Muted.TLabel",
            text="Click a day to add or change a shift, or a name to change pay or phone. "
            "One shift per person per day.",
        ).pack(side="left")  # fmt: skip
        self.total = tk.StringVar()
        tk.Label(foot, textvariable=self.total, bg=theme.BLUE_TINT, fg=theme.BLUE,
                 font=(None, 0, "bold"), padx=12, pady=4).pack(side="right")  # fmt: skip

    def _wheel(self, event: tk.Event) -> None:
        step = -1 if event.delta > 0 else 1
        self.canvas.yview_scroll(step, "units")

    def _cell(self, row: int, col: int, text: str, bg: str, fg: str = theme.INK,
              anchor: str = "center", bold: bool = False, cmd=None) -> None:  # fmt: skip
        font = tkfont.nametofont("TkDefaultFont").copy()
        if bold:
            font.configure(weight="bold")
        lab = tk.Label(self.grid_frame, text=text, bg=bg, fg=fg, anchor=anchor,
                       font=font, padx=10, pady=8)  # fmt: skip
        lab.grid(row=row, column=col, sticky="nsew", padx=(0, 1), pady=(0, 1))
        if cmd:
            lab.configure(cursor=HAND)
            lab.bind("<Button-1>", lambda _e: cmd())
        lab.bind("<MouseWheel>", self._wheel)

    # ---- data ----
    def refresh(self) -> None:
        """Redraw the week grid."""
        end = self.monday + timedelta(days=6)
        self.title.set(f"{self.monday.strftime('%b %d')} to {end.strftime('%b %d, %Y')}")
        for child in self.grid_frame.winfo_children():
            child.destroy()
        staff = self.sched.list_staff()
        week = self.sched.get_week(self.monday)
        hours = self.sched.week_hours(self.monday)
        pay = self.sched.week_pay(self.monday)
        today = date.today()

        self.grid_frame.columnconfigure(0, weight=2, minsize=200)
        for c in range(1, 8):
            self.grid_frame.columnconfigure(c, weight=1, minsize=84, uniform="day")
        self.grid_frame.columnconfigure(8, minsize=70)
        self.grid_frame.columnconfigure(9, minsize=100)

        self._cell(0, 0, "Staff", theme.BG, theme.MUTED, "w")
        for i in range(7):
            d = self.monday + timedelta(days=i)
            is_today = d == today
            self._cell(0, i + 1, f"{DAYS[i]} {d.day}",
                       theme.ACCENT if is_today else theme.BG,
                       "#FFFFFF" if is_today else theme.MUTED, bold=is_today)  # fmt: skip
        self._cell(0, 8, "Hours", theme.BG, theme.MUTED, "e")
        self._cell(0, 9, "Wages", theme.BG, theme.MUTED, "e")

        for r, p in enumerate(staff, start=1):
            label = f"{p.name}  ({p.role})" + (f"  ·  {p.phone}" if p.phone else "")
            self._cell(r, 0, label, theme.SURFACE, anchor="w",
                       cmd=lambda p=p: self.edit_staff(p))  # fmt: skip
            for i in range(7):
                day = self.monday + timedelta(days=i)
                s = week.get((p.staff_id, day.isoformat()))
                if s:
                    morning = s.start_time < "12:00"
                    bg = theme.AMBER_TINT if morning else theme.BLUE_TINT
                    fg = theme.AMBER_INK if morning else theme.BLUE
                    text = f"{short_time(s.start_time)}-{short_time(s.end_time)}"
                else:
                    bg, fg, text = theme.SURFACE, theme.INK, ""
                self._cell(r, i + 1, text, bg, fg, cmd=lambda p=p, day=day: self.edit_shift(p, day))
            h = hours.get(p.staff_id, 0)
            self._cell(r, 8, f"{h:g}" if h else "", theme.SURFACE, anchor="e")
            self._cell(r, 9, fmt(pay[p.staff_id]) if p.staff_id in pay else "",
                       theme.SURFACE, anchor="e")  # fmt: skip
        if not staff:
            tk.Label(self.grid_frame, bg=theme.SURFACE, fg=theme.MUTED, pady=60,
                     text="No staff yet.\nChoose Add staff member to build your schedule.",
                     ).grid(row=1, column=0, columnspan=10, sticky="nsew")  # fmt: skip
        self.total.set(f"Wages this week: {fmt(sum(pay.values()))}")

    def shift_week(self, days: int) -> None:
        """Move the visible week."""
        self.monday += timedelta(days=days)
        self.refresh()

    def go_today(self) -> None:
        """Jump to the current week."""
        self.monday = week_start(date.today())
        self.refresh()

    # ---- actions ----
    def add_staff(self) -> None:
        """Open the Add staff dialog."""
        StaffDialog(self, self.sched).show()
        self.on_change()

    def edit_staff(self, person) -> None:
        """Change a person's name, role, pay or phone."""
        StaffDialog(self, self.sched, person).show()
        self.on_change()

    def edit_shift(self, person, day: date) -> None:
        """Add, change or remove one shift."""
        try:
            ShiftDialog(self, self.sched, person, day).show()
        except StockPotError as exc:
            messagebox.showerror("StockPot", str(exc))
        self.on_change()
