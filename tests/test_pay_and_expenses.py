"""Pay rates, wages and the combined expense view."""
from datetime import date

import pytest

from stockpot.data.database import Database
from stockpot.errors import ValidationError
from stockpot.services.expense_service import ExpenseService
from stockpot.services.inventory_service import InventoryService
from stockpot.services.schedule_service import ScheduleService, shift_pay_cents

D = date(2026, 10, 12)


@pytest.fixture
def env():
    db = Database(":memory:")
    db.initialize()
    return InventoryService(db), ScheduleService(db), ExpenseService(db)


def test_shift_uses_staff_rate_by_default(env):
    _, sched, _ = env
    a = sched.add_staff("Ana", "Cook", 2000)
    sched.save_shift(a, D, "9am", "5pm")
    sh = sched.get_shift(a, D)
    assert sh.hourly_rate_cents == 2000 and shift_pay_cents(sh) == 16000


def test_shift_rate_can_be_overridden(env):
    _, sched, _ = env
    a = sched.add_staff("Ana", "Cook", 2000)
    sched.save_shift(a, D, "9am", "5pm", hourly_rate_cents=3000)
    assert shift_pay_cents(sched.get_shift(a, D)) == 24000


def test_raise_does_not_change_past_shifts(env):
    _, sched, _ = env
    a = sched.add_staff("Ana", "Cook", 2000)
    sched.save_shift(a, D, "9am", "5pm")
    sched.update_staff(a, "Ana", "Cook", 2500)
    assert shift_pay_cents(sched.get_shift(a, D)) == 16000
    sched.save_shift(a, date(2026, 10, 13), "9am", "5pm")
    assert shift_pay_cents(sched.get_shift(a, date(2026, 10, 13))) == 20000


def test_half_hour_pay_rounds_to_cent(env):
    _, sched, _ = env
    a = sched.add_staff("Ana", "Cook", 1333)
    sched.save_shift(a, D, "9:00", "9:30")  # 0.5 h x 1333 = 666.5 -> 667
    assert shift_pay_cents(sched.get_shift(a, D)) == 667


def test_bad_rates_rejected(env):
    _, sched, _ = env
    with pytest.raises(ValidationError):
        sched.add_staff("Ana", "Cook", -1)
    with pytest.raises(ValidationError, match="too high"):
        sched.add_staff("Bo", "Cook", 5_000_000)


def test_week_pay(env):
    _, sched, _ = env
    a = sched.add_staff("Ana", "Cook", 2000)
    sched.save_shift(a, D, "9am", "5pm")
    sched.save_shift(a, date(2026, 10, 14), "9am", "1pm")
    assert sched.week_pay(D) == {a: 24000}


def test_expense_month_combines_supplies_and_wages(env):
    inv, sched, exp = env
    i = inv.add_ingredient("Flour", 4, "lb", 5, 50, 100)
    inv.receive_stock(i, 20, 150, date(2026, 10, 5), "")      # $30.00
    inv.record_usage(i, 5, "USE", date(2026, 10, 6))           # not an expense
    a = sched.add_staff("Ana", "Cook", 2000)
    sched.save_shift(a, D, "9am", "5pm")                       # $160.00
    s = exp.get_month("2026-10")
    assert s.supplies_cents == 3000 and s.labor_cents == 16000
    assert s.total_cents == 19000
    assert s.supplies_by_category == [("Dry Goods", 3000)]
    assert s.labor_by_person == [("Ana", 8.0, 16000)]
    assert [(l.kind, l.amount_cents) for l in s.ledger] == [("Wages", 16000), ("Delivery", 3000)]


def test_expense_month_excludes_other_months(env):
    inv, sched, exp = env
    i = inv.add_ingredient("Flour", 4, "lb", 5, 50, 100)
    inv.receive_stock(i, 10, 100, date(2026, 9, 30), "")
    a = sched.add_staff("Ana", "Cook", 2000)
    sched.save_shift(a, date(2026, 11, 2), "9am", "5pm")
    s = exp.get_month("2026-10")
    assert s.total_cents == 0 and s.ledger == []


def test_expense_includes_deactivated_staff_history(env):
    _, sched, exp = env
    a = sched.add_staff("Ana", "Cook", 2000)
    sched.save_shift(a, D, "9am", "5pm")
    sched.set_staff_active(a, False)
    assert exp.get_month("2026-10").labor_cents == 16000


def test_expense_month_validation(env):
    with pytest.raises(ValidationError):
        env[2].get_month("2026-13")


# ---- removing expenses ----
def test_ledger_lines_carry_ids(env):
    inv, sched, exp = env
    i = inv.add_ingredient("Flour", 4, "lb", 5, 50, 100)
    t = inv.receive_stock(i, 10, 100, date(2026, 10, 5), "")
    a = sched.add_staff("Ana", "Cook", 2000)
    sched.save_shift(a, D, "9am", "5pm")
    lines = {l.kind: l for l in exp.get_month("2026-10").ledger}
    assert lines["Delivery"].txn_id == t and lines["Wages"].staff_id == a


def test_remove_wage_line_deletes_shift(env):
    _, sched, exp = env
    a = sched.add_staff("Ana", "Cook", 2000)
    sched.save_shift(a, D, "9am", "5pm")
    line = exp.get_month("2026-10").ledger[0]
    exp.remove(line)
    assert sched.get_shift(a, D) is None and exp.get_month("2026-10").total_cents == 0


def test_remove_delivery_reverses_stock_and_cost(env):
    inv, _, exp = env
    i = inv.add_ingredient("Flour", 4, "lb", 5, 50, 100)
    inv.receive_stock(i, 10, 100, date(2026, 10, 1), "")
    t2 = inv.receive_stock(i, 5, 250, date(2026, 10, 5), "")
    assert inv.get(i).unit_cost_cents == 250
    exp.remove([l for l in exp.get_month("2026-10").ledger if l.txn_id == t2][0])
    ing = inv.get(i)
    assert ing.quantity_on_hand == 10 and ing.unit_cost_cents == 100  # back to first price
    assert exp.get_month("2026-10").supplies_cents == 1000


def test_remove_delivery_blocked_if_already_used(env):
    inv, _, exp = env
    i = inv.add_ingredient("Flour", 4, "lb", 5, 50, 100)
    t = inv.receive_stock(i, 10, 100, date(2026, 10, 1), "")
    inv.record_usage(i, 6, "USE", date(2026, 10, 2))
    with pytest.raises(ValidationError, match="Adjust count"):
        inv.void_delivery(t)
    assert inv.get(i).quantity_on_hand == 4 and exp.get_month("2026-10").supplies_cents == 1000


def test_stock_still_matches_transactions_after_void(env):
    inv, _, _ = env
    i = inv.add_ingredient("Flour", 4, "lb", 5, 50, 100)
    inv.receive_stock(i, 10, 100, date(2026, 10, 1), "")
    t = inv.receive_stock(i, 4, 100, date(2026, 10, 2), "")
    inv.record_usage(i, 3, "USE", date(2026, 10, 3))
    inv.void_delivery(t)
    total = sum(x.quantity for x in inv.history())
    assert inv.get(i).quantity_on_hand == pytest.approx(total) == 7


def test_only_deliveries_can_be_voided(env):
    inv, _, _ = env
    i = inv.add_ingredient("Flour", 4, "lb", 5, 50, 100)
    inv.receive_stock(i, 10, 100, date(2026, 10, 1), "")
    u = inv.record_usage(i, 1, "USE", date(2026, 10, 2))
    with pytest.raises(ValidationError, match="Only deliveries"):
        inv.void_delivery(u)


def test_force_remove_used_delivery_clamps_stock_at_zero(env):
    import pytest
    from stockpot.errors import StockAlreadyUsedError
    inv, _, exp = env
    iid = inv.add_ingredient("Test", 1, "kg", 1, 10, 100)
    t = inv.receive_stock(iid, 10, 100, date.today())
    inv.record_usage(iid, 10, "USE", date.today())
    line = [l for l in exp.get_month(date.today().strftime("%Y-%m")).ledger if l.txn_id == t][0]
    with pytest.raises(StockAlreadyUsedError):
        exp.remove(line)
    assert exp.get_month(date.today().strftime("%Y-%m")).supplies_cents == 1000  # untouched
    exp.remove(line, force=True)
    assert exp.get_month(date.today().strftime("%Y-%m")).supplies_cents == 0
    assert inv.get(iid).quantity_on_hand == 0
