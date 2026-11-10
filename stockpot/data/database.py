"""SQLite connection, schema creation, transactions and backup."""
from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from stockpot.data.schema import MIGRATIONS, SCHEMA_VERSION
from stockpot.errors import DatabaseError

log = logging.getLogger("stockpot")

# The error types that mean "a UNIQUE or CHECK rule was broken", for both
# backends. Repositories catch this instead of sqlite3.IntegrityError, so the
# same code works whether StockPot runs on SQLite or MySQL.
try:
    import mysql.connector as _mysql

    INTEGRITY_ERRORS: tuple[type[Exception], ...] = (
        sqlite3.IntegrityError,
        _mysql.IntegrityError,
    )
except ImportError:  # the MySQL driver is optional when using SQLite
    INTEGRITY_ERRORS = (sqlite3.IntegrityError,)


class Database:
    """Owns the single sqlite3 connection."""

    backup_suffix = ".db"

    def __init__(self, path: str = ":memory:") -> None:
        self.path = path
        self.conn: sqlite3.Connection | None = None

    def initialize(self) -> None:
        """Open the database, creating the file and schema if needed."""
        try:
            if self.path != ":memory:":
                Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(self.path)
            self.conn.row_factory = sqlite3.Row
            self.conn.isolation_level = None  # explicit transaction control
            self.conn.execute("PRAGMA foreign_keys = ON")
            version = self.conn.execute("PRAGMA user_version").fetchone()[0]
            for target in sorted(MIGRATIONS):
                if version < target:
                    self.conn.executescript(MIGRATIONS[target])
                    self.conn.execute(f"PRAGMA user_version = {target}")
                    version = target
        except (sqlite3.Error, OSError) as exc:
            log.exception("initialize failed")
            raise DatabaseError(
                "The database could not be opened or saved."
            ) from exc

    def schema_version(self) -> int:
        """The schema version currently in the database."""
        return self.connection.execute("PRAGMA user_version").fetchone()[0]

    @property
    def connection(self) -> sqlite3.Connection:
        """Return the open connection."""
        if self.conn is None:
            raise DatabaseError("Database is not initialized.")
        return self.conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Commit on success; roll back on any exception."""
        conn = self.connection
        if conn.in_transaction:  # nested: join the outer transaction
            yield conn
            return
        conn.execute("BEGIN")
        try:
            yield conn
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        else:
            conn.execute("COMMIT")

    def backup(self, dest_path: str) -> None:
        """Copy the live database using SQLite's online backup API."""
        try:
            Path(dest_path).parent.mkdir(parents=True, exist_ok=True)
            dest = sqlite3.connect(dest_path)
            try:
                self.connection.backup(dest)
            finally:
                dest.close()
        except (sqlite3.Error, OSError) as exc:
            log.exception("backup failed")
            raise DatabaseError("The backup could not be written.") from exc

    def close(self) -> None:
        """Close the connection."""
        if self.conn is not None:
            self.conn.close()
            self.conn = None
