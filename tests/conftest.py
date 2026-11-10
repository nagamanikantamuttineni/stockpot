"""Shared test setup.

Tests run on a throwaway in-memory SQLite database by default:   pytest
To run the same tests on MySQL instead:

    STOCKPOT_TEST_MYSQL=1 STOCKPOT_TEST_MYSQL_PASSWORD=yourpassword pytest

That uses the database stockpot_test (never your real stockpot data) and
empties it before every test, so each test starts from a fresh schema.
"""
import os

import pytest

from stockpot.data.database import Database

USE_MYSQL = os.environ.get("STOCKPOT_TEST_MYSQL") == "1"


def pytest_configure(config):
    config.addinivalue_line("markers", "sqlite_only: checks SQLite-specific behaviour")
    config.addinivalue_line("markers", "mysql_only: needs a MySQL server")


def pytest_collection_modifyitems(config, items):
    for item in items:
        if USE_MYSQL and "sqlite_only" in item.keywords:
            item.add_marker(pytest.mark.skip(reason="SQLite-specific test"))
        if not USE_MYSQL and "mysql_only" in item.keywords:
            item.add_marker(pytest.mark.skip(reason="set STOCKPOT_TEST_MYSQL=1 to run"))


def mysql_settings() -> dict:
    """Connection details for the test database, from environment variables."""
    return dict(
        host=os.environ.get("STOCKPOT_TEST_MYSQL_HOST", "localhost"),
        port=int(os.environ.get("STOCKPOT_TEST_MYSQL_PORT", "3306")),
        user=os.environ.get("STOCKPOT_TEST_MYSQL_USER", "stockpot"),
        password=os.environ.get("STOCKPOT_TEST_MYSQL_PASSWORD", ""),
        database=os.environ.get("STOCKPOT_TEST_MYSQL_DATABASE", "stockpot_test"),
    )


def _empty_mysql_database(cfg: dict) -> None:
    """Drop every table so the next test starts clean."""
    import mysql.connector

    # Safety net: never wipe a database that isn't clearly a test one.
    assert cfg["database"].endswith("_test"), "tests only run on a *_test database"
    conn = mysql.connector.connect(**cfg, autocommit=True)
    cur = conn.cursor()
    cur.execute("SET FOREIGN_KEY_CHECKS = 0")
    cur.execute("SHOW TABLES")
    for (table,) in cur.fetchall():
        cur.execute(f"DROP TABLE `{table}`")
    cur.execute("SET FOREIGN_KEY_CHECKS = 1")
    conn.close()


@pytest.fixture
def new_db():
    """A freshly initialized, empty StockPot database on the chosen backend."""
    if USE_MYSQL:
        from stockpot.data.mysql_database import MySQLDatabase

        cfg = mysql_settings()
        _empty_mysql_database(cfg)
        db = MySQLDatabase(**cfg)
    else:
        db = Database(":memory:")
    db.initialize()
    yield db
    db.close()
