"""StockPot entry point: load settings, open the database, start the window."""
from stockpot.data.factory import open_database
from stockpot.errors import DatabaseError
from stockpot.services.inventory_service import InventoryService
from stockpot.services.budget_service import BudgetService
from stockpot.services.expense_service import ExpenseService
from stockpot.services.report_service import ReportService
from stockpot.services.schedule_service import ScheduleService
from stockpot.settings import Settings
from stockpot.system import make_text_sharp


def connect(settings: Settings):
    """Open the database, showing the welcome screen when needed.

    The welcome screen appears the first time StockPot runs, and again
    whenever the saved choice stops working (for example a changed MySQL
    password), with the reason shown on it. Returns None if the person
    quits instead.
    """
    from stockpot.ui.setup_window import SetupWindow

    if not settings.setup_complete and not SetupWindow(settings).run():
        return None
    while True:
        try:
            return open_database(settings)
        except DatabaseError as exc:
            message = f"StockPot couldn't open your data:\n{exc}"
            if not SetupWindow(settings, message).run():
                return None


def main() -> None:
    """Start the application."""
    make_text_sharp()  # Windows only: keeps text crisp on high-resolution screens
    settings = Settings.load()
    db = connect(settings)
    if db is None:
        return
    # First start of the day: keep a copy, so the day can be undone later.
    from stockpot.backups import daily_backup

    daily_backup(db, settings.backup_dir)
    from stockpot.ui.main_window import MainWindow

    inv = InventoryService(db)
    budget = BudgetService(db)
    reports = ReportService(inv, budget)
    MainWindow(
        inv, ScheduleService(db), ExpenseService(db), reports, settings.window_geometry,
        settings=settings,
    ).mainloop()
    db.close()


if __name__ == "__main__":
    main()
