"""Rob's feedback: phones, backup suppliers, order changes, erase, daily backups."""
import csv
import sqlite3
from datetime import date, timedelta

import pytest

from stockpot.backups import daily_backup, list_backups, restore_backup, safety_backup
from stockpot.data.database import Database
from stockpot.data.schema import MIGRATIONS
from stockpot.errors import DatabaseError, ValidationError
from stockpot.models import Supplier
from stockpot.sample_data import load_sample_data, load_sample_schedule
from stockpot.services.budget_service import BudgetService
from stockpot.services.inventory_service import InventoryService
from stockpot.services.report_service import ReportService
from stockpot.services.schedule_service import ScheduleService
from stockpot.settings import Settings

TODAY = date.today()


@pytest.fixture
def inv(new_db):
    return InventoryService(new_db)


def supplier(inv, name, phone=None):
    return inv.save_supplier(Supplier(0, name, phone))


def item(inv, name="Lettuce", main=None, backup=None, backup_cents=0, **kw):
    args = dict(category_id=1, unit="each", reorder_level=5, par_level=20, unit_cost_cents=200)
    args.update(kw)
    return inv.add_ingredient(name, supplier_id=main, backup_supplier_id=backup,
                              backup_unit_cost_cents=backup_cents, **args)


# ---- staff phone numbers ----
def test_staff_phone_saved_and_changed(new_db):
    sched = ScheduleService(new_db)
    sid = sched.add_staff("Ana", "Cook", 1500, " 555-0100 ")
    assert sched.list_staff()[0].phone == "555-0100"
    sched.update_staff(sid, "Ana", "Cook", 1500, "(609) 555-0199")
    assert sched.list_staff()[0].phone == "(609) 555-0199"
    sched.update_staff(sid, "Ana", "Cook", 1500, "")
    assert sched.list_staff()[0].phone == ""


@pytest.mark.parametrize("bad", ["call me", "555-0100!", "1" * 31, "()"])
def test_staff_phone_rejects_nonsense(new_db, bad):
    with pytest.raises(ValidationError):
        ScheduleService(new_db).add_staff("Ana", "Cook", 0, bad)


# ---- backup suppliers ----
def test_backup_supplier_saved_with_its_own_price(inv):
    bjs, costco = supplier(inv, "BJ's"), supplier(inv, "Costco")
    i = inv.get(item(inv, main=bjs, backup=costco, backup_cents=150))
    assert (i.backup_supplier_name, i.backup_unit_cost_cents) == ("Costco", 150)
    assert i.unit_cost_cents == 200


def test_backup_must_differ_from_main_and_needs_a_main(inv):
    bjs = supplier(inv, "BJ's")
    with pytest.raises(ValidationError, match="different"):
        item(inv, main=bjs, backup=bjs, backup_cents=100)
    with pytest.raises(ValidationError, match="main supplier"):
        item(inv, main=None, backup=bjs, backup_cents=100)


def test_supplier_used_as_backup_cannot_be_deleted(inv):
    bjs, costco = supplier(inv, "BJ's"), supplier(inv, "Costco")
    item(inv, main=bjs, backup=costco, backup_cents=150)
    with pytest.raises(ValidationError):
        inv.delete_supplier(costco)
    assert inv.supplier_usage() == {bjs: (1, 0), costco: (0, 1)}


def test_deleting_supplier_keeps_past_deliveries(inv):
    bjs, costco = supplier(inv, "BJ's"), supplier(inv, "Costco")
    iid = item(inv, main=bjs, backup=costco, backup_cents=150)
    inv.receive_stock(iid, 10, 150, TODAY, from_backup=True)
    ing = inv.get(iid)
    ing.backup_supplier_id = None
    inv.update_ingredient(ing)
    inv.delete_supplier(costco)
    assert len(inv.history()) == 1 and inv.history()[0].supplier_id is None


# ---- receiving from the backup supplier ----
def test_receiving_from_backup_updates_only_the_backup_price(inv):
    bjs, costco = supplier(inv, "BJ's"), supplier(inv, "Costco")
    iid = item(inv, main=bjs, backup=costco, backup_cents=150)
    inv.receive_stock(iid, 10, 140, TODAY, from_backup=True)
    i = inv.get(iid)
    assert (i.unit_cost_cents, i.backup_unit_cost_cents) == (200, 140)
    assert inv.history()[0].supplier_id == costco


def test_voiding_a_backup_delivery_restores_the_backup_price(inv):
    bjs, costco = supplier(inv, "BJ's"), supplier(inv, "Costco")
    iid = item(inv, main=bjs, backup=costco, backup_cents=150)
    inv.receive_stock(iid, 10, 210, TODAY)  # from BJ's
    inv.receive_stock(iid, 4, 155, TODAY, from_backup=True)
    newest = inv.receive_stock(iid, 5, 140, TODAY, from_backup=True)
    inv.void_delivery(newest)
    i = inv.get(iid)
    # The older backup price comes back; BJ's price is untouched.
    assert (i.unit_cost_cents, i.backup_unit_cost_cents, i.quantity_on_hand) == (210, 155, 14)


def test_cannot_receive_from_a_backup_that_isnt_set(inv):
    iid = item(inv)
    with pytest.raises(ValidationError):
        inv.receive_stock(iid, 1, 100, TODAY, from_backup=True)


# ---- the reorder list: backup choice and one-off changes ----
def test_reorder_line_shows_the_other_supplier(inv):
    bjs, costco = supplier(inv, "BJ's"), supplier(inv, "Costco")
    item(inv, main=bjs, backup=costco, backup_cents=150)
    (line,) = inv.build_reorder_list()
    assert line.supplier == "BJ's" and line.other_option == "Costco $1.50"
    assert not line.edited and not line.from_backup


def test_buying_from_backup_moves_the_line_and_uses_its_price(inv):
    bjs, costco = supplier(inv, "BJ's"), supplier(inv, "Costco")
    iid = item(inv, main=bjs, backup=costco, backup_cents=150)
    inv.set_reorder_override(iid, use_backup=True)
    (line,) = inv.build_reorder_list()
    assert (line.supplier, line.unit_cost_cents, line.suggested_qty) == ("Costco", 150, 20)
    assert line.estimated_cost_cents == 3000 and line.from_backup and line.edited
    assert line.other_option == "BJ's $2.00"


def test_holiday_amount_and_sale_price(inv):
    iid = item(inv)
    inv.set_reorder_override(iid, quantity=60, unit_cost_cents=175)
    (line,) = inv.build_reorder_list()
    assert (line.suggested_qty, line.unit_cost_cents, line.estimated_cost_cents) == (60, 175, 10500)


def test_add_an_item_that_isnt_low_yet(inv):
    iid = item(inv)
    inv.receive_stock(iid, 30, 200, TODAY)
    assert inv.build_reorder_list() == []
    inv.set_reorder_override(iid, quantity=12)
    (line,) = inv.build_reorder_list()
    assert line.suggested_qty == 12 and line.edited


def test_receiving_clears_the_change(inv):
    iid = item(inv)
    inv.set_reorder_override(iid, quantity=60)
    inv.receive_stock(iid, 60, 200, TODAY)
    assert inv.reorder_override(iid) is None


def test_undo_one_and_undo_all(inv):
    a, b = item(inv, "A"), item(inv, "B")
    inv.set_reorder_override(a, quantity=3)
    inv.set_reorder_override(b, unit_cost_cents=1)
    inv.set_reorder_override(a)  # nothing changed -> removed
    assert inv.reorder_override(a) is None
    assert inv.clear_all_reorder_overrides() == 1
    assert not any(l.edited for l in inv.build_reorder_list())


@pytest.mark.parametrize("kw", [dict(quantity=0), dict(quantity="lots"),
                                dict(unit_cost_cents=-1), dict(use_backup=True)])
def test_bad_order_changes_are_rejected(inv, kw):
    with pytest.raises(ValidationError):
        inv.set_reorder_override(item(inv), **kw)


def test_removing_the_backup_stops_ordering_from_it(inv):
    bjs, costco = supplier(inv, "BJ's"), supplier(inv, "Costco")
    iid = item(inv, main=bjs, backup=costco, backup_cents=150)
    inv.set_reorder_override(iid, quantity=8, use_backup=True)
    ing = inv.get(iid)
    ing.backup_supplier_id = None
    inv.update_ingredient(ing)
    (line,) = inv.build_reorder_list()
    assert line.supplier == "BJ's" and line.suggested_qty == 8 and not line.from_backup


def test_csv_marks_changed_lines(inv, new_db, tmp_path):
    iid = item(inv)
    item(inv, "Other")
    inv.set_reorder_override(iid, quantity=7)
    path = tmp_path / "order.csv"
    ReportService(inv, BudgetService(new_db)).export_reorder_list(str(path))
    rows = list(csv.DictReader(path.open(encoding="utf-8-sig")))
    assert {r["Ingredient"]: r["Changed By You"] for r in rows} == {"Lettuce": "Yes", "Other": ""}


# ---- erase all data ----
def test_erase_all_leaves_an_empty_working_app(inv, new_db):
    load_sample_data(inv)
    sched = ScheduleService(new_db)
    load_sample_schedule(sched)
    inv.set_reorder_override(inv.list_ingredients()[0].ingredient_id, quantity=5)
    assert not inv.is_empty()
    inv.erase_all()
    assert inv.is_empty() and sched.list_staff() == []
    assert len(inv.categories.list()) == 7  # built-in categories stay
    load_sample_data(inv)  # and it works again straight away
    assert len(inv.list_ingredients()) == 10


def test_sample_data_has_phones_and_backups(inv, new_db):
    load_sample_data(inv)
    sched = ScheduleService(new_db)
    load_sample_schedule(sched)
    assert all(p.phone for p in sched.list_staff())
    assert sum(1 for i in inv.list_ingredients() if i.backup_supplier_id) == 3


# ---- daily backups and restore (data kept on this computer) ----
@pytest.fixture
def file_db(tmp_path):
    db = Database(str(tmp_path / "stockpot.db"))
    db.initialize()
    yield db
    db.close()


@pytest.mark.sqlite_only
def test_one_automatic_backup_per_day_and_two_weeks_kept(file_db, tmp_path):
    folder = str(tmp_path / "backups")
    assert daily_backup(file_db, folder, TODAY) is not None
    assert daily_backup(file_db, folder, TODAY) is None  # already done today
    for n in range(1, 20):
        daily_backup(file_db, folder, TODAY - timedelta(days=n))
    kept = [b for b in list_backups(folder, ".db") if b.kind == "auto"]
    assert len(kept) == 14 and kept[0].when.date() == TODAY


@pytest.mark.sqlite_only
def test_restore_takes_you_back_and_can_be_undone(file_db, tmp_path):
    folder = str(tmp_path / "backups")
    inv = InventoryService(file_db)
    item(inv, "Monday item")
    monday = daily_backup(file_db, folder, TODAY - timedelta(days=1))
    item(inv, "Tuesday item")
    safety = restore_backup(file_db, folder, str(monday))
    assert [i.name for i in inv.list_ingredients()] == ["Monday item"]
    restore_backup(file_db, folder, str(safety))  # undo the restore
    assert {i.name for i in inv.list_ingredients()} == {"Monday item", "Tuesday item"}


@pytest.mark.sqlite_only
def test_restore_upgrades_a_backup_from_an_older_version(file_db, tmp_path):
    old = tmp_path / "old.db"
    conn = sqlite3.connect(old)
    for v in (1, 2, 3):
        conn.executescript(MIGRATIONS[v])
    conn.execute("PRAGMA user_version = 3")
    conn.execute("INSERT INTO staff (name, role) VALUES ('Old timer', 'Cook')")
    conn.commit()
    conn.close()
    restore_backup(file_db, str(tmp_path / "backups"), str(old))
    assert file_db.schema_version() == 4
    assert ScheduleService(file_db).list_staff()[0].phone == ""


@pytest.mark.sqlite_only
def test_restore_refuses_files_that_arent_backups(file_db, tmp_path):
    item(InventoryService(file_db), "Keep me")
    junk = tmp_path / "notes.db"
    junk.write_text("hello")
    with pytest.raises(DatabaseError):
        restore_backup(file_db, str(tmp_path / "backups"), str(junk))
    with pytest.raises(DatabaseError):
        restore_backup(file_db, str(tmp_path / "backups"), str(tmp_path / "backup.sql"))
    assert [i.name for i in InventoryService(file_db).list_ingredients()] == ["Keep me"]


@pytest.mark.sqlite_only
def test_safety_copies_are_listed_with_a_description(file_db, tmp_path):
    folder = str(tmp_path / "backups")
    safety_backup(file_db, folder, "before-erase")
    (b,) = list_backups(folder, ".db")
    assert b.description == "Just before erasing all data"


def test_failed_daily_backup_never_blocks_startup(tmp_path):
    class Broken:
        backup_suffix = ".sql"

        def backup(self, path):
            raise DatabaseError("mysqldump not installed")

    assert daily_backup(Broken(), str(tmp_path)) is None


# ---- MySQL: backup and restore through mysqldump / mysql ----
@pytest.mark.mysql_only
def test_mysql_backup_restore_round_trip(new_db, tmp_path):
    inv = InventoryService(new_db)
    bjs, costco = supplier(inv, "BJ's"), supplier(inv, "Costco")
    item(inv, "Monday item", main=bjs, backup=costco, backup_cents=150)
    folder = str(tmp_path / "backups")
    monday = daily_backup(new_db, folder, TODAY - timedelta(days=1))
    item(inv, "Tuesday item")
    safety = restore_backup(new_db, folder, str(monday))
    names = [i.name for i in inv.list_ingredients()]
    assert names == ["Monday item"]
    assert inv.list_ingredients()[0].backup_supplier_name == "Costco"
    restore_backup(new_db, folder, str(safety))
    assert len(inv.list_ingredients()) == 2


# ---- restaurant name ----
def test_restaurant_name_is_remembered(tmp_path):
    s = Settings.load(tmp_path)
    s.restaurant_name = "Rosa's Kitchen"
    s.save()
    assert Settings.load(tmp_path).restaurant_name == "Rosa's Kitchen"
