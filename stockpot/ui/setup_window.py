"""The welcome screen: choose where StockPot keeps its data.

Two choices:
  * On this computer: a single SQLite file. Nothing to install.
  * A MySQL server: for people who already run MySQL.

The same form is used in two places. At start-up it is its own small
window (SetupWindow), shown the first time StockPot runs or whenever the
saved database can't be opened. From the File menu it opens as a dialog
over the main window (StorageDialog).
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

from stockpot.data.factory import open_database
from stockpot.errors import DatabaseError
from stockpot.settings import Settings
from stockpot.ui import theme

LOCAL, MYSQL = "sqlite", "mysql"


class StorageForm(ttk.Frame):
    """The choice, the MySQL fields, an error line and the buttons."""

    def __init__(
        self,
        parent: tk.Misc,
        settings: Settings,
        on_done: Callable[[bool], None],
        ok_text: str,
        cancel_text: str,
        message: str = "",
        first_run: bool = True,
    ) -> None:
        super().__init__(parent, padding=(24, 20, 24, 20))
        self.settings, self.on_done = settings, on_done
        self.first_run = first_run
        self.choice = tk.StringVar(value=settings.db_backend if settings.setup_complete else LOCAL)
        self.restaurant = tk.StringVar(value=settings.restaurant_name)

        if first_run:
            name_row = ttk.Frame(self)
            name_row.pack(fill="x", pady=(0, 16))
            ttk.Label(name_row, text="Restaurant name").pack(side="left", padx=(0, 10))
            ttk.Entry(name_row, textvariable=self.restaurant, width=28).pack(side="left")
            ttk.Label(name_row, text="optional", style="Muted.TLabel").pack(side="left", padx=8)

        ttk.Label(self, text="Where should StockPot keep your data?",
                  style="Title.TLabel").pack(anchor="w")  # fmt: skip
        hint = "You can change this later from the File menu." if first_run else " "
        ttk.Label(self, style="Muted.TLabel", wraplength=460,
                  text=hint).pack(anchor="w", pady=(2, 14))  # fmt: skip

        self._option(LOCAL, "On this computer (recommended)",
                     "Nothing to install. Everything is saved in one file on this computer.")  # fmt: skip
        self._option(MYSQL, "A MySQL server",
                     "Choose this if you already have MySQL set up.")  # fmt: skip

        # MySQL details, shown only when MySQL is chosen.
        self.mysql_box = ttk.Frame(self, padding=(28, 4, 0, 0))
        s = settings
        self.host = tk.StringVar(value=s.mysql_host)
        self.port = tk.StringVar(value=str(s.mysql_port))
        self.user = tk.StringVar(value=s.mysql_user)
        self.password = tk.StringVar(value=s.mysql_password)
        self.database = tk.StringVar(value=s.mysql_database)
        rows = [("Server", self.host, False), ("Port", self.port, False),
                ("User name", self.user, False), ("Password", self.password, True),
                ("Database", self.database, False)]  # fmt: skip
        for r, (label, var, secret) in enumerate(rows):
            ttk.Label(self.mysql_box, text=label).grid(row=r, column=0, sticky="w", pady=3, padx=(0, 10))
            entry = ttk.Entry(self.mysql_box, textvariable=var, width=30, show="•" if secret else "")
            entry.grid(row=r, column=1, sticky="ew", pady=3)
            if secret:
                self.password_entry = entry

        self.error = ttk.Label(self, style="Error.TLabel", wraplength=460, justify="left")
        self.error.pack(anchor="w", pady=(10, 0))

        bar = ttk.Frame(self, padding=(0, 14, 0, 0))
        bar.pack(fill="x", side="bottom")
        self.ok_btn = ttk.Button(bar, text=ok_text, style="Primary.TButton", command=self.submit)
        self.ok_btn.pack(side="right")
        ttk.Button(bar, text=cancel_text, command=lambda: self.on_done(False)).pack(side="right", padx=(0, 8))

        self.choice.trace_add("write", lambda *_: self._sync())
        self._sync()
        if message:
            self.show_error(message)

    def _option(self, value: str, title: str, detail: str) -> None:
        row = ttk.Frame(self)
        row.pack(fill="x", pady=4)
        ttk.Radiobutton(row, text=title, value=value, variable=self.choice).pack(anchor="w")
        ttk.Label(row, text=detail, style="Muted.TLabel", wraplength=430).pack(anchor="w", padx=(26, 0))
        if value == MYSQL:
            self._mysql_anchor = row

    def _sync(self) -> None:
        """Show the MySQL fields only when MySQL is picked."""
        if self.choice.get() == MYSQL:
            self.mysql_box.pack(fill="x", after=self._mysql_anchor)
        else:
            self.mysql_box.pack_forget()
        self.error.config(text="")

    def show_error(self, text: str) -> None:
        self.error.config(text=text)

    def submit(self) -> None:
        """Check the choice works, save it, and report success."""
        new = Settings(**{k: v for k, v in vars(self.settings).items() if not k.startswith("_")})
        new.db_backend = self.choice.get()
        if new.db_backend == MYSQL:
            try:
                new.mysql_port = int(self.port.get().strip())
            except ValueError:
                self.show_error("The port must be a number, usually 3306.")
                return
            new.mysql_host = self.host.get().strip() or "localhost"
            new.mysql_user = self.user.get().strip()
            new.mysql_password = self.password.get()
            new.mysql_database = self.database.get().strip()
            if not new.mysql_user or not new.mysql_database:
                self.show_error("Fill in the user name and the database name.")
                return

        # From the File menu, saving the same choice again changes nothing,
        # so just close instead of testing a connection that's already open.
        fields = ("db_backend", "mysql_host", "mysql_port", "mysql_user",
                  "mysql_password", "mysql_database")  # fmt: skip
        if not self.first_run and all(
            getattr(new, f) == getattr(self.settings, f) for f in fields
        ):
            self.on_done(False)
            return

        # Try it before saving, so a typo is caught here and not at the next start.
        top = self.winfo_toplevel()
        self.ok_btn.state(["disabled"])
        self.error.config(text="Connecting..." if new.db_backend == MYSQL else "")
        top.config(cursor="watch")
        self.update()  # draw "Connecting..." before the wait starts
        try:
            open_database(new).close()
        except DatabaseError as exc:
            self.show_error(str(exc))
            return
        finally:
            top.config(cursor="")
            self.ok_btn.state(["!disabled"])

        for key, value in vars(new).items():
            if not key.startswith("_"):
                setattr(self.settings, key, value)
        if self.first_run:
            self.settings.restaurant_name = " ".join(self.restaurant.get().split())[:60]
        self.settings.setup_complete = True
        self.settings.save()
        self.on_done(True)


class SetupWindow(tk.Tk):
    """Start-up window. run() returns True once a working choice is saved."""

    def __init__(self, settings: Settings, message: str = "") -> None:
        super().__init__()
        self.title("Welcome to StockPot")
        self.resizable(False, False)
        theme.apply_theme(self)
        self.ok = False
        header = ttk.Frame(self, style="Header.TFrame", padding=(24, 16))
        header.pack(fill="x")
        ttk.Label(header, text="Welcome to StockPot", style="HeaderTitle.TLabel").pack(anchor="w")
        self.form = StorageForm(self, settings, self._done, "Start StockPot", "Quit", message)
        self.form.pack(fill="both", expand=True)
        self.bind("<Return>", lambda _e: self.form.submit())
        self.protocol("WM_DELETE_WINDOW", lambda: self._done(False))

    def _done(self, ok: bool) -> None:
        self.ok = ok
        self.destroy()

    def run(self) -> bool:
        # Open in the middle of the screen rather than in a corner.
        self.update_idletasks()
        x = (self.winfo_screenwidth() - self.winfo_reqwidth()) // 2
        y = (self.winfo_screenheight() - self.winfo_reqheight()) // 3
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self.mainloop()
        return self.ok


class StorageDialog(tk.Toplevel):
    """File menu version. Saves the choice; it takes effect after a restart."""

    def __init__(self, parent: tk.Misc, settings: Settings) -> None:
        super().__init__(parent)
        self.title("Where data is kept")
        self.transient(parent)
        self.resizable(False, False)
        self.configure(bg=theme.BG)
        self.saved = False
        self.form = StorageForm(
            self, settings, self._done, "Save", "Cancel", first_run=False,
        )  # fmt: skip
        ttk.Label(self.form, style="Muted.TLabel", wraplength=460,
                  text="StockPot doesn't move your existing data when you switch. "
                       "The change takes effect the next time you open StockPot.",
                  ).pack(anchor="w", pady=(8, 0), before=self.form.error)  # fmt: skip
        self.form.pack(fill="both", expand=True)
        self.bind("<Escape>", lambda _e: self._done(False))

    def _done(self, ok: bool) -> None:
        self.saved = ok
        self.destroy()

    def show(self) -> bool:
        self.update_idletasks()
        self.grab_set()
        self.wait_window(self)
        return self.saved
