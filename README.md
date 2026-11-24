# StockPot

Inventory, reordering, staff scheduling and expense tracking for a small restaurant, in one desktop app.

StockPot is a single-user desktop program for a restaurant manager. It answers four everyday questions:
what do we have, what do we need to order, who is working when, and what did we spend. Everything is stored on your own computer. There is no account, no cloud and no internet connection needed.

Built by Team 2 for CS07321 Software Engineering I at Rowan University.

## What it does

| Tab | What you can do |
|---|---|
| **Inventory** | Add ingredients, receive deliveries, record use and waste, correct counts. Rows turn amber when stock is getting low and red when it is at or below the reorder level. |
| **Reorder** | See everything that needs ordering, grouped by supplier with the supplier's phone and email, a suggested quantity and an estimated cost. Change an amount or price just for this order (extra for a holiday, a sale price), buy from the backup supplier instead, or add something that isn't low yet. Changes are marked ✎ and go back to normal once the delivery is received. Copy the list as text or export it as CSV. |
| **Suppliers** | Everyone you buy from, with phone, email and notes, and how many ingredients use each one as the main or backup supplier. |
| **Schedule** | A weekly grid of staff shifts with hourly pay and each person's phone number. Hours and wages are totalled for each person and for the week. |
| **Expenses** | Everything spent in a month, supply deliveries and staff wages together, with a ledger you can remove entries from. |
| **History** | A log of every stock movement. Filter it, export it, delete selected entries or clear it. |

Each ingredient can have a **main supplier** and a **backup supplier** with its own price (e.g. lettuce from BJ's, or from Costco when that's cheaper).

The **File** menu also has:

- **Load sample data:** clearly fake demo data. If you already have data, StockPot saves a backup of it first.
- **Back up database...** and **Restore a backup...:** StockPot also saves a copy automatically the first time it opens each day (the last two weeks are kept), so you can go back to an earlier day.
- **Restaurant name...:** shown in the title bar next to StockPot.
- **Erase all data...:** start over with an empty StockPot. You have to type ERASE to confirm, and a backup is saved first.

### Screenshots

![Inventory](docs/screenshots/inventory.png)
![Reorder](docs/screenshots/reorder.png)
![Schedule](docs/screenshots/schedule.png)
![Expenses](docs/screenshots/expenses.png)
![History](docs/screenshots/history.png)

## Get StockPot (no setup needed)

Download it from this repository's **[Releases](../../releases/latest)** page. You don't need Python, MySQL or any commands.

**Windows**
1. Download **StockPot-Windows.exe**.
2. Double-click it. If Windows says *"Windows protected your PC"*, click **More info → Run anyway**. This happens because the app isn't signed by a paid certificate.
3. On the welcome screen, keep **On this computer** selected and click **Start StockPot**.

**Mac** (Apple silicon: M1 or newer)
1. Download **StockPot-Mac.zip** and double-click it to unzip. Drag **StockPot** into **Applications**.
2. The first time, right-click StockPot and choose **Open**, then **Open** again. If macOS still refuses, go to **System Settings → Privacy & Security** and click **Open Anyway**. This is only needed once.
3. On the welcome screen, keep **On this computer** selected and click **Start StockPot**.

That's it. Choose **File → Load sample data** to try it with demo data.

Your data is saved in one file in StockPot's data folder:

| System | Data folder |
|---|---|
| Windows | `%LOCALAPPDATA%\StockPot` (usually `C:\Users\<you>\AppData\Local\StockPot`) |
| Mac | `~/.stockpot` |

StockPot keeps daily copies in the `backups` folder inside the data folder. To keep a copy somewhere else too (a USB stick, cloud drive), use **File → Back up database...**.

## Optional: keep the data in MySQL

StockPot can also store its data on a MySQL server, for example if you already run one. On the welcome screen (or later via **File → Where data is kept...**), choose **A MySQL server** and fill in the details. StockPot tests the connection before saving, and tells you what's wrong if it can't connect.

To set up a MySQL server for StockPot:

- **Mac:** `brew install mysql`, then `brew services start mysql`, then `mysql -u root`.
- **Windows:** install **MySQL Installer** from [dev.mysql.com/downloads/installer](https://dev.mysql.com/downloads/installer/) (choose **Server only**, keep port 3306, set a root password). Then open **MySQL Command Line Client** from the Start menu.

At the `mysql>` prompt:

```sql
CREATE DATABASE stockpot;
CREATE USER 'stockpot'@'localhost' IDENTIFIED BY 'choose-a-password';
GRANT ALL PRIVILEGES ON stockpot.* TO 'stockpot'@'localhost';
EXIT;
```

Then enter that user name and password on StockPot's welcome screen.

Backups on MySQL use the `mysqldump` tool that comes with MySQL. StockPot finds it in the usual install folders on both systems.

Switching between "On this computer" and MySQL doesn't move existing data. To copy older local data into an empty MySQL database once, run `python copy_sqlite_to_mysql.py` from the source code (see below).

## For developers: run from source

You need Python 3.10 or newer with Tkinter (the python.org installers include it; on Windows tick **"Add python.exe to PATH"**).

The quickest way: double-click **`run_windows.bat`** (Windows) or **`run_mac.command`** (Mac; the first time, right-click → **Open**). The first run sets up a private Python environment in the folder, which takes about a minute.

Or from a terminal. Mac (Terminal):

```
git clone https://github.com/nagamanikantamuttineni/stockpot.git
cd stockpot
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

Windows (PowerShell):

```
git clone https://github.com/nagamanikantamuttineni/stockpot.git
cd stockpot
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

If PowerShell says running scripts is disabled, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then activate again.

## Publish a new version

The downloadable apps are built automatically by GitHub (see `.github/workflows/build-apps.yml`), on GitHub's own Windows and Mac computers. To publish:

```
git tag v1.1
git push origin v1.1
```

After a few minutes, the **Releases** page has the new **StockPot-Windows.exe** and **StockPot-Mac.zip**. To build one by hand on your own computer instead: `pip install pyinstaller`, then `python build_app.py`. The result is in `dist/`.

## Run the tests

```
pip install pytest
python -m pytest -q
```

The tests cover the services and the database. By default they use a throwaway in-memory SQLite database, so they never touch your real data.

To run the same tests on MySQL, create a separate test database once (as root in `mysql`):

```sql
CREATE DATABASE stockpot_test;
GRANT ALL PRIVILEGES ON stockpot_test.* TO 'stockpot'@'localhost';
```

Then, on a Mac:

```
STOCKPOT_TEST_MYSQL=1 STOCKPOT_TEST_MYSQL_PASSWORD=your-password python -m pytest -q
```

On Windows (PowerShell):

```
$env:STOCKPOT_TEST_MYSQL="1"; $env:STOCKPOT_TEST_MYSQL_PASSWORD="your-password"; python -m pytest -q
```

The test setup empties `stockpot_test` before every test and refuses to run on any database whose name doesn't end in `_test`.

## How it is built

StockPot has three layers, and each layer only talks to the one below it:

```
ui/        Tkinter windows and tabs. No business rules, no SQL.
services/  The rules: validation, stock maths, wages, expenses, reports.
data/      The only place that talks to a database (MySQL or SQLite). Parameterised SQL only.
```

Decisions worth knowing about:

- **Money is stored as whole cents** (integers), never floating point, so totals are always exact.
- **Stock changes are recorded in one transaction.** A movement and the new quantity are saved together or not at all.
- **Wages are derived from scheduled shifts.** Each shift keeps the hourly rate it was scheduled at, so changing someone's pay never rewrites past weeks.
- **Supply spending is derived from recorded deliveries.** There is no second place to type the same number.
- **The database has a version number and ordered migrations,** so updating the app keeps your existing data.
- **MySQL and SQLite sit behind the same interface.** `MySQLDatabase` and `Database` offer the same methods (the Adapter pattern), so services and repositories don't know which one they are using. `stockpot/data/factory.py` picks one from the settings the welcome screen saves.
- **Bad input is rejected with a plain message.** Negative numbers, text where a number belongs, impossible times, duplicates and absurdly large values never reach the database.

## Known limits

- One user at a time. MySQL could serve several people, but StockPot has no logins or roles yet.
- Desktop only. There is no phone or web version.
- No login. Anyone who can open the app can see and change the data.
- On MySQL, backups and restores need MySQL's own `mysqldump` and `mysql` tools, which come with MySQL. If they're missing, StockPot still works but skips the daily backup.

## Project layout

```
main.py                 Start-up
run_windows.bat         Double-click launcher for Windows (sets itself up on first run)
run_mac.command         Double-click launcher for Mac
build_app.py            Builds the downloadable app (PyInstaller)
.github/workflows/      GitHub builds the Windows and Mac apps when you push a version tag
stockpot/data/          Database (SQLite + MySQL), schema, migrations, repositories
stockpot/services/      Inventory, schedule, expenses, reports
stockpot/ui/            Tabs, dialogs, theme, welcome screen
stockpot/system.py      The few Windows/Mac differences, in one place
stockpot/backups.py     Daily backups, safety copies before risky steps, restore
stockpot/sample_data.py Demo data used by File > Load sample data
tests/                  pytest suite (conftest.py picks SQLite or MySQL)
copy_sqlite_to_mysql.py One-time copy of old SQLite data into MySQL
requirements.txt        Python packages to install (the MySQL driver)
docs/screenshots/       Images used in this README
```
