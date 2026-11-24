"""MySQL connection, schema creation, transactions and backup.

MySQLDatabase offers the same methods as the SQLite Database class
(initialize, connection, transaction, backup, close). The repositories call
those methods and never need to know which database is underneath. This is
the Adapter pattern: one interface, two implementations.

The repositories' SQL was written for SQLite, so a small translation step
covers the three differences that show up in it:
  * placeholders: SQLite uses ?, the MySQL driver uses %s
  * "COLLATE NOCASE" is SQLite-only. MySQL's default collation already
    sorts and compares without caring about case, so it is just removed.
  * results: SQLite rows act like dicts. Here they are turned into the same
    shape, with MySQL's Decimal/date values converted to plain int/float/text.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import re
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterator, Sequence

import mysql.connector

from stockpot.data.schema import MYSQL_MIGRATIONS
from stockpot.errors import DatabaseError
from stockpot.system import IS_WINDOWS, hidden_console_flags

log = logging.getLogger("stockpot")

# Error numbers MySQL (3819) and MariaDB (4025) use for "CHECK constraint
# failed". The driver reports these as a general DatabaseError, but SQLite
# reports them as IntegrityError, which is what the repositories catch, so
# they are re-raised as IntegrityError to keep both backends consistent.
_CHECK_FAILED = {3819, 4025}

_NOCASE = re.compile(r"\s+COLLATE\s+NOCASE", re.IGNORECASE)


def translate(sql: str) -> str:
    """Rewrite the SQLite-style SQL used in the repositories for MySQL.

    Safe because no StockPot query has a literal ? or % inside its SQL text;
    user values always travel separately as parameters.
    """
    return _NOCASE.sub("", sql).replace("?", "%s")


def _plain(value: Any) -> Any:
    """Convert MySQL-specific Python types into what SQLite would return."""
    if isinstance(value, Decimal):  # SUM() over integers comes back as Decimal
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dt.datetime):  # must be checked before dt.date
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, dt.date):
        return value.isoformat()
    return value


class Row(dict):
    """A result row usable as row["name"] or row[0], like sqlite3.Row."""

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


class Result:
    """What execute() returns: fetchone/fetchall/lastrowid/rowcount."""

    def __init__(self, rows: list[Row], lastrowid: int | None, rowcount: int) -> None:
        self._rows = rows
        self._next = 0
        self.lastrowid = lastrowid
        self.rowcount = rowcount

    def fetchone(self) -> Row | None:
        if self._next >= len(self._rows):
            return None
        self._next += 1
        return self._rows[self._next - 1]

    def fetchall(self) -> list[Row]:
        rest = self._rows[self._next :]
        self._next = len(self._rows)
        return rest

    def __iter__(self) -> Iterator[Row]:
        return iter(self.fetchall())


class MySQLConnection:
    """Gives a mysql-connector connection the conn.execute(...) style of sqlite3."""

    def __init__(self, raw: Any) -> None:
        self.raw = raw
        self.in_transaction = False

    def execute(self, sql: str, params: Sequence[Any] = ()) -> Result:
        cur = self.raw.cursor()
        try:
            cur.execute(translate(sql), tuple(params) or None)
            rows: list[Row] = []
            if cur.description:  # only SELECTs return columns
                names = cur.column_names
                rows = [Row(zip(names, map(_plain, r))) for r in cur.fetchall()]
            return Result(rows, cur.lastrowid, cur.rowcount)
        except mysql.connector.Error as exc:
            if exc.errno in _CHECK_FAILED:
                raise mysql.connector.IntegrityError(
                    msg=exc.msg, errno=exc.errno
                ) from exc
            raise
        finally:
            cur.close()


def _statements(script: str) -> list[str]:
    """Split a migration script into single statements.

    The driver runs one statement per call, unlike sqlite3's executescript.
    """
    return [s.strip() for s in script.split(";") if s.strip()]


def _explain(
    exc: mysql.connector.Error, host: str, port: int, user: str, database: str
) -> str:
    """Turn common connection failures into advice a person can act on."""
    # 2003: nothing answered at that address. 2013/3024 or a timeout error:
    # something answered but never finished saying hello (connection_timeout).
    if exc.errno in (2003, 2013, 3024) or "Timeout" in type(exc).__name__:
        start = (
            "On Windows, open the Services app and start the service named MySQL "
            "(for example MySQL84)."
            if IS_WINDOWS
            else "On a Mac, start it with:\nbrew services start mysql"
        )
        return (
            f"StockPot could not reach MySQL at {host}:{port}.\n\n"
            f"Is MySQL running? {start}\n\n"
            "Or choose \"On this computer\" to use StockPot without MySQL."
        )
    if exc.errno == 1045:  # access denied
        return (
            "MySQL rejected StockPot's user name or password.\n\n"
            "Check the user name and password."
        )
    if exc.errno in (1044, 1049):  # no access to that database / it doesn't exist
        return (
            f"StockPot can't open the MySQL database '{database}'. Either it doesn't "
            "exist yet or this user isn't allowed to use it.\n\n"
            "In the mysql prompt (as root), run:\n"
            f"CREATE DATABASE IF NOT EXISTS {database};\n"
            f"GRANT ALL PRIVILEGES ON {database}.* TO '{user}'@'localhost';"
        )
    return f"The database could not be opened: {exc.msg}"


_DUMP_TOOLS = ("mysqldump", "mariadb-dump")  # makes backups
_CLIENT_TOOLS = ("mysql", "mariadb")  # restores them


def _find_tool(names: tuple[str, ...]) -> str | None:
    """Locate a MySQL command-line tool on a Mac or on Windows.

    First the PATH is searched (on Windows, shutil.which adds ".exe" by
    itself). That isn't enough: apps opened from Finder don't get
    Terminal's PATH, and the Windows MySQL installer doesn't add itself
    to PATH at all. So the usual install folders are checked too.
    """
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    for path in _install_locations(names):
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def _find_mysqldump() -> str | None:
    """Locate mysqldump, which makes MySQL backups."""
    return _find_tool(_DUMP_TOOLS)


def _find_mysql_client() -> str | None:
    """Locate the mysql program, which restores MySQL backups."""
    return _find_tool(_CLIENT_TOOLS)


def _install_locations(names: tuple[str, ...] = _DUMP_TOOLS) -> list[str]:
    """Where MySQL's installers usually put these tools on this system."""
    if not IS_WINDOWS:
        return [
            f"{folder}/{name}"
            for name in names
            for folder in (
                "/opt/homebrew/bin",  # Homebrew on Apple silicon
                "/usr/local/bin",  # Homebrew on Intel
                "/usr/local/mysql/bin",  # Oracle's installer
            )
        ]
    # Windows: C:\Program Files\MySQL\MySQL Server 8.4\bin\mysqldump.exe and
    # similar. The version number in the folder name varies, so search for
    # it and try the newest version first.
    found: list[str] = []
    roots = {os.environ.get(v) for v in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)")}
    for root in sorted(r for r in roots if r):
        for name in names:
            for pattern in (f"MySQL/MySQL Server */bin/{name}.exe", f"MariaDB */bin/{name}.exe"):
                found.extend(sorted((str(x) for x in Path(root).glob(pattern)), reverse=True))
    return found


def _install_hint() -> str:
    """How to get mysqldump, in this system's terms."""
    if IS_WINDOWS:
        return ("Install MySQL Server from dev.mysql.com/downloads/installer "
                "(it includes mysqldump), then try again.")  # fmt: skip
    return "It comes with MySQL (brew install mysql)."


def _supports(tool: str, option: str) -> bool:
    """True if this mysqldump lists the option in its --help text."""
    try:
        out = subprocess.run(
            [tool, "--help"], capture_output=True, text=True, timeout=20,
            creationflags=hidden_console_flags(),
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return option in out


@contextmanager
def _options_file(host: str, port: int, user: str, password: str) -> Iterator[str]:
    """A private temporary file with the login details for mysqldump / mysql.

    The password goes in here, not on the command line, where any other
    program could read it from the process list. The file is deleted after.
    """
    fd, path = tempfile.mkstemp(suffix=".cnf")  # created readable by you only
    try:
        secret = password.replace("\\", "\\\\").replace('"', '\\"')
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(f'[client]\nhost={host}\nport={port}\nuser={user}\npassword="{secret}"\n')
        yield path
    finally:
        os.unlink(path)


class MySQLDatabase:
    """Owns the single MySQL connection."""

    backup_suffix = ".sql"

    def __init__(
        self,
        host: str = "localhost",
        port: int = 3306,
        user: str = "stockpot",
        password: str = "",
        database: str = "stockpot",
    ) -> None:
        self.host = host
        self.port = int(port)
        self.user = user
        self.password = password
        self.database = database
        self.conn: MySQLConnection | None = None

    def initialize(self) -> None:
        """Connect, then create or upgrade the tables if needed."""
        try:
            raw = mysql.connector.connect(
                host=self.host,
                port=self.port,
                user=self.user,
                password=self.password,
                database=self.database,
                charset="utf8mb4",
                autocommit=True,  # each statement saves itself unless in transaction()
                connection_timeout=5,  # give up after 5 s instead of hanging
            )
        except mysql.connector.Error as exc:
            log.exception("connect failed")
            raise DatabaseError(
                _explain(exc, self.host, self.port, self.user, self.database)
            ) from exc
        self.conn = MySQLConnection(raw)
        try:
            self._migrate()
        except mysql.connector.Error as exc:
            log.exception("migration failed")
            raise DatabaseError(f"The database tables could not be set up: {exc.msg}") from exc

    def _migrate(self) -> None:
        """Apply any migrations newer than the stored version.

        SQLite keeps the version in PRAGMA user_version. MySQL has no such
        thing, so a one-row schema_version table does the same job. MySQL
        can't undo CREATE/ALTER TABLE with a rollback, which is why each
        migration is recorded right after it finishes.
        """
        conn = self.conn
        assert conn is not None
        conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INT NOT NULL)")
        row = conn.execute("SELECT version FROM schema_version").fetchone()
        if row is None:
            conn.execute("INSERT INTO schema_version (version) VALUES (0)")
            version = 0
        else:
            version = row["version"]
        for target in sorted(MYSQL_MIGRATIONS):
            if version < target:
                for statement in _statements(MYSQL_MIGRATIONS[target]):
                    conn.execute(statement)
                conn.execute("UPDATE schema_version SET version = ?", (target,))
                version = target

    def schema_version(self) -> int:
        """The schema version currently in the database."""
        return self.connection.execute("SELECT version FROM schema_version").fetchone()[0]

    @property
    def connection(self) -> MySQLConnection:
        """Return the open connection, reconnecting if MySQL dropped it.

        MySQL closes connections that sit idle for 8 hours by default, so an
        app left open overnight would otherwise fail on the next click.
        Reconnecting is only safe between transactions, never in the middle.
        """
        if self.conn is None:
            raise DatabaseError("Database is not initialized.")
        if not self.conn.in_transaction:
            try:
                self.conn.raw.ping(reconnect=True, attempts=2, delay=1)
            except mysql.connector.Error as exc:
                raise DatabaseError(
                    "StockPot lost its connection to MySQL. Is MySQL still running?"
                ) from exc
        return self.conn

    @contextmanager
    def transaction(self) -> Iterator[MySQLConnection]:
        """Commit on success; roll back on any exception."""
        conn = self.connection
        if conn.in_transaction:  # nested: join the outer transaction
            yield conn
            return
        conn.raw.start_transaction()
        conn.in_transaction = True
        try:
            yield conn
        except BaseException:
            conn.raw.rollback()
            raise
        else:
            conn.raw.commit()
        finally:
            conn.in_transaction = False

    def backup(self, dest_path: str) -> None:
        """Export the whole database to a .sql file with mysqldump.

        Restore it later with:  mysql -u stockpot -p stockpot < backup.sql
        """
        tool = _find_mysqldump()
        if tool is None:
            raise DatabaseError(f"Backups need the mysqldump tool. {_install_hint()}")
        with _options_file(self.host, self.port, self.user, self.password) as options:
            try:
                Path(dest_path).parent.mkdir(parents=True, exist_ok=True)

                # MySQL's mysqldump writes a "SET @@GLOBAL.GTID_PURGED" line by
                # default. That is replication bookkeeping, and it makes restoring
                # onto the same server fail, so it is turned off. MariaDB's
                # mysqldump has no such option, hence the check first.
                extra = ["--set-gtid-purged=OFF"] if _supports(tool, "--set-gtid-purged") else []

                def dump(consistency: str) -> None:
                    subprocess.run(
                        [
                            tool,
                            f"--defaults-extra-file={options}",  # must be the first option
                            consistency,
                            "--no-tablespaces",  # otherwise needs the PROCESS privilege
                            *extra,
                            f"--result-file={dest_path}",
                            self.database,
                        ],
                        check=True,
                        capture_output=True,
                        text=True,
                        timeout=120,
                        creationflags=hidden_console_flags(),  # no console flash on Windows
                    )

                try:
                    # Best option: copy from a snapshot without blocking anything.
                    dump("--single-transaction")
                except subprocess.CalledProcessError as exc:
                    # Newer MySQL versions want the FLUSH_TABLES privilege for the
                    # snapshot method, and the stockpot user deliberately doesn't
                    # have it (least privilege). Locking the tables for the second
                    # or two the copy takes needs no extra privilege and is just as
                    # safe here, because StockPot waits while the backup runs.
                    if "FLUSH_TABLES" not in exc.stderr and "RELOAD" not in exc.stderr:
                        raise
                    log.info("snapshot backup not permitted, using table locks")
                    dump("--lock-tables")
            except subprocess.CalledProcessError as exc:
                log.error("mysqldump failed: %s", exc.stderr)
                raise DatabaseError(f"The backup could not be written.\n\n{exc.stderr.strip()}") from exc
            except (OSError, subprocess.SubprocessError) as exc:
                log.exception("backup failed")
                raise DatabaseError("The backup could not be written.") from exc

    def restore(self, src_path: str) -> None:
        """Replace everything in the database with a .sql backup made by backup().

        The tables are emptied out first, so a backup made by an older
        StockPot doesn't collide with newer tables; it is then upgraded.
        Call this only after saving a safety copy of the current data.
        """
        tool = _find_mysql_client()
        if tool is None:
            raise DatabaseError(f"Restoring needs the mysql tool. {_install_hint()}")
        try:
            text = Path(src_path).read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise DatabaseError("That backup file could not be opened.") from exc
        is_dump = "MySQL dump" in text[:4096] or "MariaDB dump" in text[:4096]
        if not is_dump or "CREATE TABLE `ingredient`" not in text:
            raise DatabaseError("That file is not a StockPot MySQL backup.")

        conn = self.connection
        conn.execute("SET FOREIGN_KEY_CHECKS = 0")
        try:
            for row in conn.execute("SHOW TABLES").fetchall():
                conn.execute(f"DROP TABLE `{row[0]}`")
        finally:
            conn.execute("SET FOREIGN_KEY_CHECKS = 1")
        try:
            with _options_file(self.host, self.port, self.user, self.password) as options, \
                    open(src_path, "rb") as sql:  # fmt: skip
                subprocess.run(
                    [tool, f"--defaults-extra-file={options}", self.database],
                    stdin=sql,
                    check=True,
                    capture_output=True,
                    timeout=300,
                    creationflags=hidden_console_flags(),
                )
        except subprocess.CalledProcessError as exc:
            err = exc.stderr.decode("utf-8", "replace").strip()
            log.error("restore failed: %s", err)
            raise DatabaseError(f"The backup could not be restored.\n\n{err}") from exc
        except (OSError, subprocess.SubprocessError) as exc:
            log.exception("restore failed")
            raise DatabaseError("The backup could not be restored.") from exc
        self._migrate()

    def close(self) -> None:
        """Close the connection."""
        if self.conn is not None:
            self.conn.raw.close()
            self.conn = None
