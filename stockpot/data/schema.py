"""Schema scripts (design doc Appendix B): SQLite first, then the MySQL equivalents."""

SCHEMA_VERSION = 4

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

# Version 4 (team feedback): staff phone numbers, a backup supplier with its
# own price for each ingredient, which supplier each delivery came from, and
# one-off changes to the reorder list (amount, price, which supplier).
SCHEMA_V4_SQL = """
ALTER TABLE staff ADD COLUMN phone TEXT;
ALTER TABLE ingredient ADD COLUMN backup_supplier_id INTEGER
    REFERENCES supplier(supplier_id);
ALTER TABLE ingredient ADD COLUMN backup_unit_cost_cents INTEGER NOT NULL DEFAULT 0
    CHECK (backup_unit_cost_cents >= 0);
ALTER TABLE stock_transaction ADD COLUMN supplier_id INTEGER
    REFERENCES supplier(supplier_id);
CREATE TABLE reorder_override (
    ingredient_id INTEGER PRIMARY KEY REFERENCES ingredient(ingredient_id),
    quantity REAL CHECK (quantity IS NULL OR quantity > 0),
    unit_cost_cents INTEGER CHECK (unit_cost_cents IS NULL OR unit_cost_cents >= 0),
    use_backup INTEGER NOT NULL DEFAULT 0 CHECK (use_backup IN (0, 1))
);
"""

# Applied in order to a database whose user_version is below the key.
MIGRATIONS = {1: SCHEMA_V1_SQL, 2: SCHEMA_V2_SQL, 3: SCHEMA_V3_SQL, 4: SCHEMA_V4_SQL}


# ---------------------------------------------------------------------------
# MySQL versions of the same three migrations.
#
# The tables, columns and rules are the same as above. The differences are
# MySQL syntax, not design:
#   * INTEGER PRIMARY KEY             -> INT AUTO_INCREMENT PRIMARY KEY
#   * TEXT UNIQUE COLLATE NOCASE      -> VARCHAR(n) UNIQUE. MySQL can't index
#     plain TEXT, and its default collation (utf8mb4_0900_ai_ci) already
#     ignores case, so "Basil" and "basil" still count as duplicates.
#   * REFERENCES written on a column  -> a separate FOREIGN KEY line. MySQL
#     silently ignores the column-level form, so it would not be enforced.
#   * A CHECK that compares two columns must be written at table level.
#   * Dates use the real DATE / DATETIME types. The MySQL backend turns them
#     back into 'YYYY-MM-DD' text, so the rest of the app is unchanged.
# VARCHAR sizes match the length limits the services already enforce.
# ---------------------------------------------------------------------------

MYSQL_V1_SQL = """
CREATE TABLE category (
    category_id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(40) NOT NULL UNIQUE
);
CREATE TABLE supplier (
    supplier_id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(80) NOT NULL UNIQUE,
    phone VARCHAR(40),
    email VARCHAR(254),
    notes TEXT
);
CREATE TABLE ingredient (
    ingredient_id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(80) NOT NULL UNIQUE,
    category_id INT NOT NULL,
    supplier_id INT,
    unit VARCHAR(20) NOT NULL,
    quantity_on_hand DOUBLE NOT NULL DEFAULT 0 CHECK (quantity_on_hand >= 0),
    reorder_level DOUBLE NOT NULL DEFAULT 0 CHECK (reorder_level >= 0),
    par_level DOUBLE NOT NULL DEFAULT 0,
    unit_cost_cents BIGINT NOT NULL DEFAULT 0 CHECK (unit_cost_cents >= 0),
    is_active TINYINT NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (par_level >= reorder_level),
    FOREIGN KEY (category_id) REFERENCES category(category_id),
    FOREIGN KEY (supplier_id) REFERENCES supplier(supplier_id)
);
CREATE TABLE stock_transaction (
    txn_id INT AUTO_INCREMENT PRIMARY KEY,
    ingredient_id INT NOT NULL,
    txn_type VARCHAR(10) NOT NULL
        CHECK (txn_type IN ('RECEIVE', 'USE', 'WASTE', 'ADJUST')),
    quantity DOUBLE NOT NULL CHECK (quantity <> 0),
    unit_cost_cents BIGINT NOT NULL CHECK (unit_cost_cents >= 0),
    total_cost_cents BIGINT NOT NULL CHECK (total_cost_cents >= 0),
    txn_date DATE NOT NULL,
    note TEXT,
    CHECK (txn_type <> 'RECEIVE' OR quantity > 0),
    CHECK (txn_type NOT IN ('USE', 'WASTE') OR quantity < 0),
    FOREIGN KEY (ingredient_id) REFERENCES ingredient(ingredient_id)
);
CREATE INDEX idx_txn_ingredient ON stock_transaction(ingredient_id);
CREATE INDEX idx_txn_date_type ON stock_transaction(txn_date, txn_type);
CREATE TABLE monthly_budget (
    budget_id INT AUTO_INCREMENT PRIMARY KEY,
    month CHAR(7) NOT NULL UNIQUE,
    amount_cents BIGINT NOT NULL CHECK (amount_cents >= 0)
);
INSERT INTO category (name) VALUES
    ('Produce'), ('Meat & Seafood'), ('Dairy'), ('Dry Goods'),
    ('Beverages'), ('Paper & Disposables'), ('Cleaning Supplies');
"""

MYSQL_V2_SQL = """
CREATE TABLE staff (
    staff_id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(60) NOT NULL UNIQUE,
    role VARCHAR(30) NOT NULL,
    is_active TINYINT NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);
CREATE TABLE shift (
    shift_id INT AUTO_INCREMENT PRIMARY KEY,
    staff_id INT NOT NULL,
    shift_date DATE NOT NULL,
    start_time CHAR(5) NOT NULL,
    end_time CHAR(5) NOT NULL,
    note VARCHAR(100),
    CHECK (end_time > start_time),
    UNIQUE (staff_id, shift_date),
    FOREIGN KEY (staff_id) REFERENCES staff(staff_id)
);
CREATE INDEX idx_shift_date ON shift(shift_date);
"""

MYSQL_V3_SQL = """
ALTER TABLE staff ADD COLUMN hourly_rate_cents BIGINT NOT NULL DEFAULT 0
    CHECK (hourly_rate_cents >= 0);
ALTER TABLE shift ADD COLUMN hourly_rate_cents BIGINT NOT NULL DEFAULT 0
    CHECK (hourly_rate_cents >= 0);
"""

MYSQL_V4_SQL = """
ALTER TABLE staff ADD COLUMN phone VARCHAR(30);
ALTER TABLE ingredient ADD COLUMN backup_supplier_id INT;
ALTER TABLE ingredient ADD COLUMN backup_unit_cost_cents BIGINT NOT NULL DEFAULT 0
    CHECK (backup_unit_cost_cents >= 0);
ALTER TABLE ingredient ADD FOREIGN KEY (backup_supplier_id) REFERENCES supplier(supplier_id);
ALTER TABLE stock_transaction ADD COLUMN supplier_id INT;
ALTER TABLE stock_transaction ADD FOREIGN KEY (supplier_id) REFERENCES supplier(supplier_id);
CREATE TABLE reorder_override (
    ingredient_id INT PRIMARY KEY,
    quantity DOUBLE CHECK (quantity IS NULL OR quantity > 0),
    unit_cost_cents BIGINT CHECK (unit_cost_cents IS NULL OR unit_cost_cents >= 0),
    use_backup TINYINT NOT NULL DEFAULT 0 CHECK (use_backup IN (0, 1)),
    FOREIGN KEY (ingredient_id) REFERENCES ingredient(ingredient_id)
);
"""

MYSQL_MIGRATIONS = {1: MYSQL_V1_SQL, 2: MYSQL_V2_SQL, 3: MYSQL_V3_SQL, 4: MYSQL_V4_SQL}
