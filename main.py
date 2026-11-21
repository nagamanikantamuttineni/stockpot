"""StockPot entry point: load settings, open the database, start the window."""
from stockpot.data.database import Database
from stockpot.errors import DatabaseError
from stockpot.services.inventory_service import InventoryService
from stockpot.services.budget_service import BudgetService
from stockpot.services.expense_service import ExpenseService
from stockpot.services.report_service import ReportService
from stockpot.services.schedule_service import ScheduleService
from stockpot.settings import Settings
from stockpot.system import TERMINAL_NAME, make_text_sharp


def make_database(settings: Settings):
    """Build the database object that settings.db_backend asks for.

    This is the only place in the app that knows two backends exist.
    Everything else just receives "a database" and calls the same methods.
    """
    if settings.db_backend == "sqlite":
        return Database(settings.db_path)
    if settings.db_backend != "mysql":
        raise DatabaseError(
            f"Unknown db_backend '{settings.db_backend}' in settings.json. "
            "Use \"mysql\" or \"sqlite\"."
        )
    try:
        from stockpot.data.mysql_database import MySQLDatabase
    except ImportError as exc:
        raise DatabaseError(
            f"The MySQL driver is not installed. In {TERMINAL_NAME}, run:\n"
            "pip install mysql-connector-python"
        ) from exc
    return MySQLDatabase(
        host=settings.mysql_host,
        port=settings.mysql_port,
        user=settings.mysql_user,
        password=settings.mysql_password,
        database=settings.mysql_database,
    )


def main() -> None:
    """Start the application."""
    make_text_sharp()  # Windows only: keeps text crisp on high-resolution screens
    settings = Settings.load()
    try:
        db = make_database(settings)
        db.initialize()
    except DatabaseError as exc:
        from tkinter import messagebox

        where = getattr(settings, "_path", "")
        messagebox.showerror("StockPot", f"{exc}\n\nSettings file:\n{where}")
        return
    from stockpot.ui.main_window import MainWindow

    inv = InventoryService(db)
    budget = BudgetService(db)
    reports = ReportService(inv, budget)
    MainWindow(
        inv, ScheduleService(db), ExpenseService(db), reports, settings.window_geometry
    ).mainloop()
    db.close()


if __name__ == "__main__":
    main()
