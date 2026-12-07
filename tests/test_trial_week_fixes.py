"""Fixes from Daniel's trial week (Dec 2026): name tidy-up and the "unusual amount" check."""
from datetime import date

from stockpot.services.inventory_service import InventoryService, tidy_name


def test_lowercase_name_gets_a_capital_first_letter():
    assert tidy_name("milk") == "Milk"
    assert tidy_name("  all-purpose   flour ") == "All-purpose flour"


def test_names_with_chosen_capitals_are_left_alone():
    assert tidy_name("Coca Cola") == "Coca Cola"
    assert tidy_name("iced tea MIX") == "iced tea MIX"
    assert tidy_name("7Up") == "7Up"


def test_new_ingredient_name_is_tidied(new_db):
    inv = InventoryService(new_db)
    cat = inv.categories.list()[0].category_id
    iid = inv.add_ingredient("milk", cat, "gal", 2, 10, 379)
    assert inv.get(iid).name == "Milk"


def _rice(inv):
    cat = inv.categories.list()[0].category_id
    iid = inv.add_ingredient("Rice", cat, "lb", 5, 40, 95)
    inv.receive_stock(iid, 100, 95, date.today())
    return iid


def test_no_warning_without_enough_history(new_db):
    inv = InventoryService(new_db)
    iid = _rice(inv)
    inv.record_usage(iid, 4, "USE", date.today())
    assert inv.unusual_amount_warning(iid, "USE", 25) is None


def test_warns_when_use_is_far_above_usual(new_db):
    inv = InventoryService(new_db)
    iid = _rice(inv)
    for qty in (4, 5, 4):
        inv.record_usage(iid, qty, "USE", date.today())
    msg = inv.unusual_amount_warning(iid, "USE", 25)
    assert msg and "25 lb of Rice" in msg and "about 4 lb" in msg
    assert inv.unusual_amount_warning(iid, "USE", 6) is None


def test_waste_is_compared_with_past_waste_only(new_db):
    inv = InventoryService(new_db)
    iid = _rice(inv)
    for qty in (20, 20, 20):
        inv.record_usage(iid, qty, "USE", date.today())
    assert inv.unusual_amount_warning(iid, "WASTE", 30) is None


def test_deliveries_and_counts_are_never_flagged(new_db):
    inv = InventoryService(new_db)
    iid = _rice(inv)
    for qty in (1, 1, 1):
        inv.record_usage(iid, qty, "USE", date.today())
    assert inv.unusual_amount_warning(iid, "RECEIVE", 500) is None
    assert inv.unusual_amount_warning(iid, "ADJUST", 500) is None
