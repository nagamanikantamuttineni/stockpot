"""Main window: header, tabs, status line."""
from __future__ import annotations

import tkinter as tk
from datetime import date
from tkinter import filedialog, messagebox, ttk

from stockpot.errors import StockPotError
from stockpot.sample_data import load_sample_data, load_sample_schedule
from stockpot.services.inventory_service import InventoryService
from stockpot.services.expense_service import ExpenseService
from stockpot.services.report_service import ReportService
from stockpot.services.schedule_service import ScheduleService
from stockpot import system
from stockpot.ui import theme
from stockpot.ui.expenses_tab import ExpensesTab
from stockpot.ui.history_tab import HistoryTab
from stockpot.ui.inventory_tab import InventoryTab
from stockpot.ui.reorder_tab import ReorderTab
from stockpot.ui.schedule_tab import ScheduleTab
from stockpot.ui.suppliers_tab import SuppliersTab


class MainWindow(tk.Tk):
    """Top-level application window."""

    def __init__(
        self,
        inv: InventoryService,
        sched: ScheduleService,
        expenses: ExpenseService,
        reports: ReportService,
        geometry: str = "1100x760",
        settings=None,
    ) -> None:
        super().__init__()
        self.inv, self.sched, self.expenses, self.reports = inv, sched, expenses, reports
        # None in tests; then the menu items that need settings are hidden.
        self.settings = settings
        self.geometry(geometry)
        self.minsize(960, 620)
        theme.apply_theme(self)

        menu = tk.Menu(self)
        file_menu = tk.Menu(menu, tearoff=0)
        # On a Mac, opening a window that waits for an answer while the menu
        # is still closing can freeze the app (spinning cursor). Starting each
        # menu action a moment later, once the menu has closed, avoids that.
        def later(action):
            return lambda: self.after(50, action)

        file_menu.add_command(label="Load sample data", command=later(self.load_sample))
        file_menu.add_separator()
        file_menu.add_command(label="Back up database...", command=later(self.backup))
        if settings is not None:
            file_menu.add_command(label="Restore a backup...", command=later(self.restore))
            file_menu.add_separator()
            file_menu.add_command(label="Restaurant name...", command=later(self.rename))
            file_menu.add_command(label="Where data is kept...", command=later(self.change_storage))
            file_menu.add_separator()
            file_menu.add_command(label="Erase all data...", command=later(self.erase))
        file_menu.add_separator()
        file_menu.add_command(label=system.QUIT_LABEL, command=self.destroy)
        menu.add_cascade(label="File", menu=file_menu)
        self.config(menu=menu)

        header = ttk.Frame(self, style="Header.TFrame", padding=(20, 16, 20, 16))
        header.pack(fill="x")
        ttk.Label(header, text="StockPot", style="HeaderTitle.TLabel").pack(side="left")
        self.restaurant = tk.StringVar()
        ttk.Label(header, textvariable=self.restaurant, style="HeaderRestaurant.TLabel").pack(
            side="left", padx=(14, 0), pady=(6, 0)
        )
        self._show_name()
        self.summary = tk.StringVar()
        ttk.Label(header, textvariable=self.summary, style="HeaderMuted.TLabel").pack(
            side="right"
        )

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)
        self.inventory_tab = InventoryTab(self.notebook, inv, self.refresh_all)
        self.notebook.add(self.inventory_tab, text="Inventory")
        self.reorder_tab = ReorderTab(self.notebook, inv, reports, self.refresh_all)
        self.notebook.add(self.reorder_tab, text="Reorder")
        self.suppliers_tab = SuppliersTab(self.notebook, inv, self.refresh_all)
        self.notebook.add(self.suppliers_tab, text="Suppliers")
        self.schedule_tab = ScheduleTab(self.notebook, sched, self.refresh_all)
        self.notebook.add(self.schedule_tab, text="Schedule")
        self.expenses_tab = ExpensesTab(self.notebook, expenses, self.refresh_all)
        self.notebook.add(self.expenses_tab, text="Expenses")
        self.history_tab = HistoryTab(self.notebook, inv, reports, self.refresh_all)
        self.notebook.add(self.history_tab, text="History")

        self.status = tk.StringVar()
        ttk.Label(self, textvariable=self.status, style="Status.TLabel").pack(
            fill="x", side="bottom"
        )
        self.refresh_all()

    def refresh_all(self) -> None:
        """Refresh every tab and the summary line after a change."""
        self.inventory_tab.refresh()
        self.reorder_tab.refresh()
        self.suppliers_tab.refresh()
        self.schedule_tab.refresh()
        self.expenses_tab.refresh()
        self.history_tab.refresh()
        total = len(self.inv.list_ingredients())
        low = len(self.inv.list_low_stock())
        noun = "ingredient" if total == 1 else "ingredients"
        self.summary.set(f"{total} {noun}, {low} at or below reorder level")
        self.status.set(
            "Everything is stocked above its reorder level."
            if low == 0 and total
            else ""
        )

    def backup(self) -> None:
        """Save a copy of the whole database where the user chooses."""
        ext = self.inv.db.backup_suffix  # ".sql" on MySQL, ".db" on SQLite
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=ext,
            initialfile=f"stockpot-backup-{date.today().isoformat()}{ext}",
            filetypes=[("StockPot backup", f"*{ext}")],
        )  # fmt: skip
        if not path:
            return
        try:
            self.inv.db.backup(path)
        except StockPotError as exc:
            messagebox.showerror("StockPot", str(exc))
            return
        messagebox.showinfo("Backup saved", f"Your data was copied to:\n{path}")

    def change_storage(self) -> None:
        """Let the user switch between this computer and a MySQL server."""
        from stockpot.ui.setup_window import StorageDialog

        if StorageDialog(self, self.settings).show():
            messagebox.showinfo(
                "Saved", "Close and reopen StockPot to start using the new location."
            )

    def _show_name(self) -> None:
        """Put the restaurant name in the title bar and the header."""
        name = self.settings.restaurant_name if self.settings else ""
        self.title(f"StockPot — {name}" if name else "StockPot")
        self.restaurant.set(name)

    def rename(self) -> None:
        """Set the restaurant name."""
        from stockpot.ui.dialogs import RestaurantNameDialog

        RestaurantNameDialog(self, self.settings).show()
        self._show_name()

    def restore(self) -> None:
        """Go back to an earlier backup."""
        from stockpot.ui.restore_dialog import RestoreDialog

        if RestoreDialog(self, self.inv.db, self.settings.backup_dir).show():
            self.refresh_all()
            messagebox.showinfo("Restored", "Your data has been restored.")

    def erase(self) -> None:
        """Delete everything after a typed confirmation and a safety backup."""
        from stockpot.backups import safety_backup
        from stockpot.ui.dialogs import EraseDialog

        dlg = EraseDialog(self)
        dlg.show()
        if not dlg.confirmed:
            return
        try:
            safety_backup(self.inv.db, self.settings.backup_dir, "before-erase")
            self.inv.erase_all()
        except StockPotError as exc:
            messagebox.showerror("StockPot", f"Nothing was erased.\n\n{exc}")
            return
        self.refresh_all()
        messagebox.showinfo(
            "Erased", "All data was erased. To get it back, use File → Restore a backup."
        )

    def _has_data(self) -> bool:
        return not self.inv.is_empty() or bool(self.sched.list_staff())

    def load_sample(self) -> None:
        """Insert clearly fake demo data, offering to clear the way first."""
        if self._has_data():
            if self.settings is None:
                messagebox.showinfo(
                    "Load sample data", "Sample data can only be loaded into an empty StockPot."
                )
                return
            if not messagebox.askyesno(
                "Load sample data",
                "Sample data needs an empty StockPot.\n\n"
                "Replace what's here with the sample data? Your current data is "
                "saved first, so you can bring it back any time with "
                "File → Restore a backup.",
            ):
                return
            from stockpot.backups import safety_backup

            try:
                safety_backup(self.inv.db, self.settings.backup_dir, "before-sample")
                self.inv.erase_all()
            except StockPotError as exc:
                messagebox.showerror("StockPot", f"Nothing was changed.\n\n{exc}")
                return
        try:
            n = load_sample_data(self.inv)
            load_sample_schedule(self.sched)
        except StockPotError as exc:
            messagebox.showerror("StockPot", str(exc))
            return
        self.refresh_all()
        messagebox.showinfo("Sample data loaded", f"Added {n} sample ingredients and a sample staff schedule for demos.")
