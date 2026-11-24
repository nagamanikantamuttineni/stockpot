"""Sample data for demos. Clearly fake: loaded only when the manager asks."""
from __future__ import annotations

from datetime import date, timedelta

from stockpot.models import Supplier
from stockpot.services.inventory_service import InventoryService

SAMPLE_SUPPLIERS = [
    ("Garden State Produce", "555-0101", "orders@example.com"),
    ("Shore Dairy Co.", "555-0102", "sales@example.com"),
    ("Harbor Meats", "555-0103", None),
    ("Sample Warehouse Club", "555-0104", None),  # the backup for a few items
]

# name, category, unit, reorder, par, cost_cents, supplier index, delivered qty,
# backup supplier index, backup price in cents
SAMPLE_ITEMS = [
    ("Roma tomatoes", "Produce", "lb", 10, 40, 180, 0, 32, 3, 165),
    ("Basil, fresh", "Produce", "lb", 1, 3, 900, 0, 0.5, None, 0),
    ("Yellow onions", "Produce", "lb", 8, 30, 90, 0, 22, None, 0),
    ("Mozzarella, shredded", "Dairy", "lb", 8, 30, 410, 1, 6, 3, 389),
    ("Heavy cream", "Dairy", "qt", 4, 12, 520, 1, 9, None, 0),
    ("Chicken breast", "Meat & Seafood", "lb", 15, 50, 340, 2, 12, 3, 315),
    ("Ground beef", "Meat & Seafood", "lb", 15, 40, 560, 2, 18, None, 0),
    ("Spaghetti", "Dry Goods", "lb", 10, 40, 160, None, 12, None, 0),
    ("Olive oil", "Dry Goods", "gal", 1, 4, 3200, None, 2, None, 0),
    ("Takeout containers", "Paper & Disposables", "case", 2, 8, 4100, None, 1, None, 0),
]


def load_sample_data(inv: InventoryService) -> int:
    """Insert sample suppliers, ingredients and deliveries; return item count."""
    cats = {c.name: c.category_id for c in inv.categories.list()}
    sup_ids = [inv.save_supplier(Supplier(0, n, ph, em)) for n, ph, em in SAMPLE_SUPPLIERS]
    day = date.today() - timedelta(days=3)
    for name, cat, unit, reorder, par, cost, s, qty, b, b_cost in SAMPLE_ITEMS:
        sid = sup_ids[s] if s is not None else None
        bid = sup_ids[b] if b is not None else None
        iid = inv.add_ingredient(name, cats[cat], unit, reorder, par, cost, sid, bid, b_cost)
        if qty:
            inv.receive_stock(iid, qty, cost, day, "Sample delivery")
    return len(SAMPLE_ITEMS)


# name, role, start, end, hourly pay in cents, phone (555-01xx numbers are fictional)
SAMPLE_STAFF = [
    ("Maria Lopez", "Cook", "10:00", "18:00", 2000, "555-0111"),
    ("James Carter", "Cook", "14:00", "22:00", 1850, "555-0112"),
    ("Priya Nair", "Server", "11:00", "19:00", 1200, "555-0113"),
    ("Tom Reyes", "Server", "16:00", "23:00", 1200, "555-0114"),
    ("Dana Whitfield", "Host", "11:00", "17:00", 1400, "555-0115"),
]


def load_sample_schedule(sched) -> int:
    """Add sample staff with shifts for the current week; return staff count."""
    from stockpot.services.schedule_service import week_start

    monday = week_start(date.today())
    for i, (name, role, start, end, rate, phone) in enumerate(SAMPLE_STAFF):
        sid = sched.add_staff(name, role, rate, phone)
        for d in range(7):
            if (d + i) % 7 in (5, 6):  # two days off each, staggered
                continue
            sched.save_shift(sid, monday + timedelta(days=d), start, end)
    return len(SAMPLE_STAFF)
