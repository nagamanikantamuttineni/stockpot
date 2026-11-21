"""Build the database object that settings ask for.

This is the only place in the app that knows two backends exist.
Everything else just receives "a database" and calls the same methods.
"""
from __future__ import annotations

from stockpot.data.database import Database
from stockpot.errors import DatabaseError
from stockpot.settings import Settings
from stockpot.system import TERMINAL_NAME


def make_database(settings: Settings):
    """Return a Database (SQLite) or MySQLDatabase, not yet initialized."""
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


def open_database(settings: Settings):
    """Make the database, connect, and create or upgrade its tables.

    Raises DatabaseError with a plain-English message if that fails.
    """
    db = make_database(settings)
    db.initialize()
    return db
