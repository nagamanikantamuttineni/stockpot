# StockPot

Inventory, reordering, staff scheduling and expense tracking for a small restaurant, in one desktop app.

StockPot is a single-user desktop program for a restaurant manager. It answers four everyday questions:
what do we have, what do we need to order, who is working when, and what did we spend. Everything is stored on your own computer. There is no account, no cloud and no internet connection needed.

Built by Team 2 for CS07321 Software Engineering I at Rowan University.

## What it does

| Tab | What you can do |
|---|---|
| **Inventory** | Add ingredients, receive deliveries, record use and waste, correct counts. Rows turn amber when stock is getting low and red when it is at or below the reorder level. |
| **Reorder** | See everything that needs ordering, grouped by supplier with the supplier's phone and email, a suggested quantity and an estimated cost. Copy the list as text or export it as CSV. |
| **Schedule** | A weekly grid of staff shifts with hourly pay. Hours and wages are totalled for each person and for the week. |
| **Expenses** | Everything spent in a month, supply deliveries and staff wages together, with a ledger you can remove entries from. |
| **History** | A log of every stock movement. Filter it, export it, delete selected entries or clear it. |

Also: **File → Load sample data** fills the app with clearly fake demo data, and **File → Back up database...** saves a copy of everything.

### Screenshots

![Inventory](docs/screenshots/inventory.png)
![Reorder](docs/screenshots/reorder.png)
![Schedule](docs/screenshots/schedule.png)
![Expenses](docs/screenshots/expenses.png)
![History](docs/screenshots/history.png)

## Run it

You need Python 3.10 or newer with Tkinter. The Python installer from python.org for Mac includes Tkinter. Check with `python3 -m tkinter`, which should open a small test window.

```
git clone https://github.com/nagamanikantamuttineni/stockpot.git
cd stockpot
python3 -m venv .venv
source .venv/bin/activate
python main.py
```

On first launch StockPot creates its data folder at `~/.stockpot`. Choose **File → Load sample data** to try it with demo data.

## Run the tests

```
pip install pytest
python -m pytest -q
```

The tests cover the services and the database. They use an in-memory database, so they never touch your real data.

## How it is built

StockPot has three layers, and each layer only talks to the one below it:

```
ui/        Tkinter windows and tabs. No business rules, no SQL.
services/  The rules: validation, stock maths, wages, expenses, reports.
data/      The only place that imports sqlite3. Parameterised SQL only.
```

Decisions worth knowing about:

- **Money is stored as whole cents** (integers), never floating point, so totals are always exact.
- **Stock changes are recorded in one transaction.** A movement and the new quantity are saved together or not at all.
- **Wages are derived from scheduled shifts.** Each shift keeps the hourly rate it was scheduled at, so changing someone's pay never rewrites past weeks.
- **Supply spending is derived from recorded deliveries.** There is no second place to type the same number.
- **The database has a version number and ordered migrations,** so updating the app keeps your existing data.
- **Bad input is rejected with a plain message.** Negative numbers, text where a number belongs, impossible times, duplicates and absurdly large values never reach the database.

## Known limits

- One user on one computer. Data is not shared or synced between machines.
- Desktop only. There is no phone or web version.
- No login. Anyone who can open the app can see and change the data.
- Restoring a backup is manual: close StockPot and replace `~/.stockpot/stockpot.db` with the backup file.

## Project layout

```
main.py                 Start-up
stockpot/data/          Database, schema, migrations, repositories
stockpot/services/      Inventory, schedule, expenses, reports
stockpot/ui/            Tabs, dialogs, theme
stockpot/sample_data.py Demo data used by File > Load sample data
tests/                  pytest suite
docs/screenshots/       Images used in this README
```
