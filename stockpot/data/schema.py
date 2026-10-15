"""Schema script (design doc Appendix B)."""

SCHEMA_VERSION = 3

SCHEMA_V1_SQL = """
CREATE TABLE category (
    category_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE
);
CREATE TABLE supplier (
    supplier_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    phone TEXT,
    email TEXT,
    notes TEXT
);
CREATE TABLE ingredient (
    ingredient_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    category_id INTEGER NOT NULL REFERENCES category(category_id),
    supplier_id INTEGER REFERENCES supplier(supplier_id),
    unit TEXT NOT NULL,
    quantity_on_hand REAL NOT NULL DEFAULT 0 CHECK (quantity_on_hand >= 0),
    reorder_level REAL NOT NULL DEFAULT 0 CHECK (reorder_level >= 0),
    par_level REAL NOT NULL DEFAULT 0 CHECK (par_level >= reorder_level),
    unit_cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (unit_cost_cents >= 0),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE stock_transaction (
    txn_id INTEGER PRIMARY KEY,
    ingredient_id INTEGER NOT NULL REFERENCES ingredient(ingredient_id),
    txn_type TEXT NOT NULL
        CHECK (txn_type IN ('RECEIVE', 'USE', 'WASTE', 'ADJUST')),
    quantity REAL NOT NULL CHECK (quantity <> 0),
    unit_cost_cents INTEGER NOT NULL CHECK (unit_cost_cents >= 0),
    total_cost_cents INTEGER NOT NULL CHECK (total_cost_cents >= 0),
    txn_date TEXT NOT NULL,
    note TEXT,
    CHECK (txn_type <> 'RECEIVE' OR quantity > 0),
    CHECK (txn_type NOT IN ('USE', 'WASTE') OR quantity < 0)
);
CREATE INDEX idx_txn_ingredient ON stock_transaction(ingredient_id);
CREATE INDEX idx_txn_date_type ON stock_transaction(txn_date, txn_type);
CREATE TABLE monthly_budget (
    budget_id INTEGER PRIMARY KEY,
    month TEXT NOT NULL UNIQUE,
    amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0)
);
INSERT INTO category (name) VALUES
    ('Produce'), ('Meat & Seafood'), ('Dairy'), ('Dry Goods'),
    ('Beverages'), ('Paper & Disposables'), ('Cleaning Supplies');
"""

# Version 2 adds staff scheduling (one shift per person per day).
SCHEMA_V2_SQL = """
CREATE TABLE staff (
    staff_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    role TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);
CREATE TABLE shift (
    shift_id INTEGER PRIMARY KEY,
    staff_id INTEGER NOT NULL REFERENCES staff(staff_id),
    shift_date TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    note TEXT,
    CHECK (end_time > start_time),
    UNIQUE (staff_id, shift_date)
);
CREATE INDEX idx_shift_date ON shift(shift_date);
"""

# Version 3 adds pay: a rate per person, and the rate each shift was worked at.
SCHEMA_V3_SQL = """
ALTER TABLE staff ADD COLUMN hourly_rate_cents INTEGER NOT NULL DEFAULT 0
    CHECK (hourly_rate_cents >= 0);
ALTER TABLE shift ADD COLUMN hourly_rate_cents INTEGER NOT NULL DEFAULT 0
    CHECK (hourly_rate_cents >= 0);
"""

# Applied in order to a database whose user_version is below the key.
MIGRATIONS = {1: SCHEMA_V1_SQL, 2: SCHEMA_V2_SQL, 3: SCHEMA_V3_SQL}
