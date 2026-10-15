"""Service and data layer tests against an in-memory database."""
from datetime import date, timedelta

import pytest

from stockpot.data.database import Database
from stockpot.errors import InsufficientStockError, ValidationError
from stockpot.models import Supplier
from stockpot.money import fmt, line_cost, to_cents
from stockpot.services.budget_service import BudgetService
from stockpot.services.inventory_service import InventoryService
from stockpot.services.report_service import ReportService

TODAY = date.today()


@pytest.fixture
def env():
    db = Database(":memory:")
    db.initialize()
    inv = InventoryService(db)
    bud = BudgetService(db)
    return db, inv, bud


def make(inv, name="Basil", **kw):
    args = dict(category_id=1, unit="lb", reorder_level=2, par_level=10,
                unit_cost_cents=500)
    args.update(kw)
    return inv.add_ingredient(name, **args)


def test_default_categories_and_version(env):
    db, inv, _ = env
    assert len(inv.categories.list()) == 7
    assert db.connection.execute("PRAGMA user_version").fetchone()[0] == 3


def test_add_ingredient_starts_at_zero(env):
    _, inv, _ = env
    i = inv.get(make(inv))
    assert i.quantity_on_hand == 0 and i.is_active


@pytest.mark.parametrize(
    "kw",
    [dict(name=""), dict(unit="stone"), dict(reorder_level=-1),
     dict(par_level=1, reorder_level=5), dict(unit_cost_cents=-5)],
)
def test_add_validation(env, kw):
    _, inv, _ = env
    with pytest.raises(ValidationError):
        make(inv, **kw)


def test_duplicate_name_case_insensitive(env):
    _, inv, _ = env
    make(inv, "Basil")
    with pytest.raises(ValidationError, match="already exists"):
        make(inv, "basil")


def test_receive_updates_stock_cost_and_logs(env):
    _, inv, _ = env
    i = make(inv)
    inv.receive_stock(i, 10, 650, TODAY, "inv 1")
    ing = inv.get(i)
    assert ing.quantity_on_hand == 10 and ing.unit_cost_cents == 650
    t = inv.history()[0]
    assert t.txn_type == "RECEIVE" and t.total_cost_cents == 6500


def test_receive_rejects_bad_input(env):
    _, inv, _ = env
    i = make(inv)
    with pytest.raises(ValidationError):
        inv.receive_stock(i, 0, 100, TODAY)
    with pytest.raises(ValidationError):
        inv.receive_stock(i, 1, 100, TODAY + timedelta(days=1))


def test_usage_rejected_when_exceeding_stock(env):
    _, inv, _ = env
    i = make(inv)
    inv.receive_stock(i, 3, 500, TODAY)
    with pytest.raises(InsufficientStockError):
        inv.record_usage(i, 3.5, "USE", TODAY)
    assert inv.get(i).quantity_on_hand == 3
    assert len(inv.history()) == 1  # nothing logged on failure


def test_usage_and_waste(env):
    _, inv, _ = env
    i = make(inv)
    inv.receive_stock(i, 10, 500, TODAY)
    inv.record_usage(i, 4, "USE", TODAY)
    inv.record_usage(i, 1, "WASTE", TODAY, "spoiled")
    assert inv.get(i).quantity_on_hand == 5
    kinds = {t.txn_type: t for t in inv.history()}
    assert kinds["USE"].quantity == -4 and kinds["WASTE"].total_cost_cents == 500


def test_adjust_count(env):
    _, inv, _ = env
    i = make(inv)
    inv.receive_stock(i, 5, 500, TODAY)
    assert inv.adjust_count(i, 5, TODAY) is None
    assert inv.adjust_count(i, 3.5, TODAY, "count") is not None
    assert inv.get(i).quantity_on_hand == 3.5
    assert inv.history()[0].quantity == -1.5
    assert inv.adjust_count(i, 6, TODAY) is not None
    assert inv.get(i).quantity_on_hand == 6


def test_quantity_equals_sum_of_transactions(env):
    db, inv, _ = env
    i = make(inv)
    inv.receive_stock(i, 10, 500, TODAY)
    inv.record_usage(i, 2.25, "USE", TODAY)
    inv.adjust_count(i, 6, TODAY)
    total = db.connection.execute(
        "SELECT SUM(quantity) FROM stock_transaction"
    ).fetchone()[0]
    assert inv.get(i).quantity_on_hand == pytest.approx(total)


def test_failed_write_rolls_back(env):
    db, inv, _ = env
    i = make(inv)
    inv.receive_stock(i, 5, 500, TODAY)
    with pytest.raises(RuntimeError):
        with db.transaction():
            inv.transactions.add(i, "USE", -1, 500, 500, TODAY.isoformat())
            raise RuntimeError("boom")
    assert len(inv.history()) == 1


def test_low_stock_boundary_inclusive(env):
    _, inv, _ = env
    a, b = make(inv, "A", reorder_level=2), make(inv, "B", reorder_level=2)
    inv.receive_stock(a, 2, 100, TODAY)   # equal -> low
    inv.receive_stock(b, 2.5, 100, TODAY)  # above -> not low
    assert [x.name for x in inv.list_low_stock()] == ["A"]


def test_deactivate_hides_but_keeps_history(env):
    _, inv, _ = env
    i = make(inv)
    inv.receive_stock(i, 5, 100, TODAY)
    inv.set_active(i, False)
    assert inv.list_ingredients() == []
    assert len(inv.history()) == 1
    with pytest.raises(ValidationError):
        inv.receive_stock(i, 1, 100, TODAY)


def test_reorder_list_grouping_and_math(env):
    _, inv, _ = env
    s1 = inv.save_supplier(Supplier(0, "Zed Foods"))
    s2 = inv.save_supplier(Supplier(0, "Acme"))
    make(inv, "Tomato", par_level=25, unit_cost_cents=180, supplier_id=s1)
    make(inv, "Cheese", par_level=30, unit_cost_cents=410, supplier_id=s2)
    make(inv, "Napkins", par_level=10, unit_cost_cents=100)  # no supplier
    tomato_id = inv.list_ingredients(search="Tomato")[0].ingredient_id
    inv.receive_stock(tomato_id, 1, 180, TODAY)  # 1 <= reorder level 2 -> low
    lines = inv.build_reorder_list()
    assert [l.supplier for l in lines] == ["Acme", "Zed Foods", "Unassigned"]
    tomato = lines[1]
    assert tomato.suggested_qty == 24 and tomato.estimated_cost_cents == 4320


def test_delete_category_in_use_blocked(env):
    _, inv, _ = env
    make(inv)
    with pytest.raises(ValidationError):
        inv.delete_category(1)


def test_budget_summary_statuses(env):
    _, inv, bud = env
    month = TODAY.strftime("%Y-%m")
    assert bud.get_summary(month).status == "NO BUDGET"
    bud.set_budget(month, 100000)
    i = make(inv)
    inv.receive_stock(i, 100, 500, TODAY)          # $500 -> 50%
    s = bud.get_summary(month)
    assert (s.spent_cents, s.remaining_cents, s.status) == (50000, 50000, "OK")
    inv.receive_stock(i, 35, 500, TODAY)           # $675 -> hmm 67.5%
    inv.receive_stock(i, 30, 500, TODAY)           # $825 -> warning
    assert bud.get_summary(month).status == "WARNING"
    inv.receive_stock(i, 40, 500, TODAY)           # over
    s = bud.get_summary(month)
    assert s.status == "OVER" and s.remaining_cents < 0


def test_budget_waste_and_category(env):
    _, inv, bud = env
    month = TODAY.strftime("%Y-%m")
    a, b = make(inv, "A", category_id=1), make(inv, "B", category_id=3)
    inv.receive_stock(a, 10, 100, TODAY)
    inv.receive_stock(b, 5, 400, TODAY)
    inv.record_usage(a, 2, "WASTE", TODAY)
    assert bud.get_summary(month).waste_cents == 200
    cats = bud.spending_by_category(month)
    assert cats == [("Dairy", 2000), ("Produce", 1000)]


def test_budget_validation_and_upsert(env):
    _, _, bud = env
    with pytest.raises(ValidationError):
        bud.set_budget("2026-13", 100)
    with pytest.raises(ValidationError):
        bud.set_budget("2026-10", -1)
    bud.set_budget("2026-10", 100)
    bud.set_budget("2026-10", 250)
    assert bud.get_summary("2026-10").budget_cents == 250


def test_money_helpers():
    assert to_cents("$1,249.50") == 124950
    assert line_cost(2.5, 899) == 2248  # 2247.5 rounds half up
    assert fmt(-1249) == "-$12.49"
    with pytest.raises(ValidationError):
        to_cents("abc")
    assert 0.1 + 0.2 != 0.3 and to_cents("0.10") + to_cents("0.20") == to_cents("0.30")


def test_csv_exports(env, tmp_path):
    _, inv, bud = env
    rep = ReportService(inv, bud)
    i = make(inv)
    inv.receive_stock(i, 1, 500, TODAY)
    p = tmp_path / "r.csv"
    assert rep.export_reorder_list(str(p)) == 1
    assert p.read_bytes().startswith(b"\xef\xbb\xbf")
    assert rep.export_history(str(tmp_path / "h.csv"), inv.history()) == 1
    assert rep.export_monthly_spending(str(tmp_path / "m.csv"), TODAY.strftime("%Y-%m")) == 1


def test_backup(tmp_path):
    db = Database(str(tmp_path / "a.db"))
    db.initialize()
    InventoryService(db).add_category("Extra")
    db.backup(str(tmp_path / "b.db"))
    copy = Database(str(tmp_path / "b.db"))
    copy.initialize()
    assert len(InventoryService(copy).categories.list()) == 8


def test_absurdly_large_numbers_are_rejected_politely():
    import pytest
    from datetime import date
    from stockpot.errors import ValidationError
    from stockpot.money import to_cents
    for bad in ("1e999", "1e308", "99999999999", "nan", "inf"):
        with pytest.raises(ValidationError):
            to_cents(bad)
