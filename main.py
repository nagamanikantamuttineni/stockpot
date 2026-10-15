"""StockPot entry point: load settings, open the database, start the window."""
from stockpot.data.database import Database
from stockpot.errors import DatabaseError
from stockpot.services.inventory_service import InventoryService
from stockpot.services.expense_service import ExpenseService
from stockpot.services.schedule_service import ScheduleService
from stockpot.settings import Settings


def main() -> None:
    """Start the application."""
    settings = Settings.load()
    db = Database(settings.db_path)
    try:
        db.initialize()
    except DatabaseError as exc:
        from tkinter import messagebox

        messagebox.showerror("StockPot", str(exc))
        return
    from stockpot.ui.main_window import MainWindow

    inv = InventoryService(db)
    MainWindow(inv, ScheduleService(db), ExpenseService(db), settings.window_geometry).mainloop()
    db.close()


if __name__ == "__main__":
    main()
