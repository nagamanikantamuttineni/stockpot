"""MySQL-only checks: SQL translation, type conversion, rules and backup."""
from datetime import date

import pytest

mysql_database = pytest.importorskip("stockpot.data.mysql_database")

from stockpot.data.database import INTEGRITY_ERRORS  # noqa: E402
from stockpot.services.inventory_service import InventoryService  # noqa: E402


def test_translate_placeholders_and_nocase():
    sql = "SELECT * FROM t WHERE a = ? AND b LIKE ? ORDER BY name COLLATE NOCASE"
    assert mysql_database.translate(sql) == (
        "SELECT * FROM t WHERE a = %s AND b LIKE %s ORDER BY name"
    )


def test_row_reads_by_name_and_position():
    row = mysql_database.Row([("id", 7), ("name", "Basil")])
    assert row["name"] == "Basil" and row[0] == 7


@pytest.mark.mysql_only
def test_dates_and_sums_come_back_as_plain_values(new_db):
    inv = InventoryService(new_db)
    i = inv.add_ingredient("Basil", category_id=1, unit="lb", reorder_level=1,
                           par_level=5, unit_cost_cents=250)
    inv.receive_stock(i, 4, 250, date(2026, 11, 3))
    txn = inv.history()[0]
    assert txn.txn_date == "2026-11-03"  # DATE column, still text to the app
    total = inv.transactions.sum_cost("RECEIVE", "2026-11")
    assert total == 1000 and type(total) is int  # not Decimal
    assert isinstance(inv.get(i).created_at, str)


@pytest.mark.mysql_only
def test_check_rule_violation_is_an_integrity_error(new_db):
    with pytest.raises(INTEGRITY_ERRORS):
        with new_db.transaction() as c:
            c.execute("INSERT INTO monthly_budget (month, amount_cents) VALUES (?, ?)",
                      ("2026-11", -5))


@pytest.mark.mysql_only
def test_foreign_keys_are_enforced(new_db):
    with pytest.raises(INTEGRITY_ERRORS):
        with new_db.transaction() as c:
            c.execute("INSERT INTO ingredient (name, category_id, unit) VALUES (?, ?, ?)",
                      ("Ghost", 999, "lb"))


@pytest.mark.mysql_only
def test_backup_writes_a_sql_dump(new_db, tmp_path):
    InventoryService(new_db).add_category("Extra")
    dest = tmp_path / "backup.sql"
    new_db.backup(str(dest))
    text = dest.read_text()
    assert "CREATE TABLE `ingredient`" in text and "Extra" in text
