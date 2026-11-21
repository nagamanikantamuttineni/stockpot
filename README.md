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

StockPot runs on **Windows 10/11** and **macOS**. You need Python 3.10 or newer with Tkinter (the installers from [python.org](https://www.python.org/downloads/) include it). On Windows, tick **"Add python.exe to PATH"** in the installer.

**The easy way:** set up MySQL first (next section), then double-click the launcher for your system:

| System | Double-click |
|---|---|
| Windows | `run_windows.bat` |
| Mac | `run_mac.command` (the first time, right-click it and choose **Open**, because macOS asks before running downloaded scripts) |

The first run creates a private Python environment in the folder and installs what StockPot needs. That takes about a minute. Later runs start straight away.

**Or from a terminal:**

Mac (Terminal):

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

If PowerShell says running scripts is disabled, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then activate again. (In Command Prompt, use `.venv\Scripts\activate.bat` instead.)

On first launch StockPot creates its data folder and its tables in MySQL. The data folder is:

| System | Data folder |
|---|---|
| Mac | `~/.stockpot` |
| Windows | `%LOCALAPPDATA%\StockPot` (usually `C:\Users\<you>\AppData\Local\StockPot`) |

Choose **File → Load sample data** to try it with demo data.

## Set up the database (MySQL)

StockPot stores its data in MySQL, running on your own computer. This is a one-time setup.

**Mac:**

```
brew install mysql
brew services start mysql
mysql -u root
```

**Windows:**

1. Download **MySQL Installer** from [dev.mysql.com/downloads/installer](https://dev.mysql.com/downloads/installer/) and run it.
2. Choose **Server only** (or **Custom** with MySQL Server). Keep the default port **3306**, set a root password, and leave **"Start the MySQL Server at System Startup"** ticked.
3. Open **MySQL Command Line Client** from the Start menu and type the root password. (Or, in PowerShell: `& "C:\Program Files\MySQL\MySQL Server 8.4\bin\mysql.exe" -u root -p`. Change `8.4` to your version.)

Then, on either system, at the `mysql>` prompt:

```sql
CREATE DATABASE stockpot;
CREATE USER 'stockpot'@'localhost' IDENTIFIED BY 'choose-a-password';
GRANT ALL PRIVILEGES ON stockpot.* TO 'stockpot'@'localhost';
EXIT;
```

Then put that password in StockPot's settings file. Run StockPot once so the file exists, open `settings.json` in the data folder, and set `"mysql_password"`:

- Mac: `open -e ~/.stockpot/settings.json`
- Windows: `notepad "$env:LOCALAPPDATA\StockPot\settings.json"` in PowerShell (or paste `%LOCALAPPDATA%\StockPot` into File Explorer's address bar)

On a Mac, StockPot makes this file readable only by your account. On Windows, the AppData folder is already private to your Windows account.

**Backups** (**File → Back up database...**) use MySQL's `mysqldump` tool. StockPot finds it in the usual install folders on both systems, so you don't need to change PATH.

**Prefer no server?** Set `"db_backend": "sqlite"` in the same file and StockPot keeps everything in the single file `stockpot.db` in the data folder instead.

**Moving from an older SQLite version?** Run `python copy_sqlite_to_mysql.py` once. It copies your existing data into an empty MySQL database and leaves the SQLite file untouched.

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
- **MySQL and SQLite sit behind the same interface.** `MySQLDatabase` and `Database` offer the same methods (the Adapter pattern), so services and repositories don't know which one they are using. `main.py` picks one from `settings.json`.
- **Bad input is rejected with a plain message.** Negative numbers, text where a number belongs, impossible times, duplicates and absurdly large values never reach the database.

## Known limits

- One user at a time. MySQL could serve several people, but StockPot has no logins or roles yet.
- Desktop only. There is no phone or web version.
- No login. Anyone who can open the app can see and change the data.
- Restoring a backup is manual. A MySQL backup is a `.sql` file: close StockPot and, on a fresh, empty `stockpot` database, run `mysql -u stockpot -p stockpot -e "source path/to/backup.sql"`. That command works in Terminal, Command Prompt and PowerShell alike (PowerShell doesn't support `< backup.sql`). On SQLite, replace `stockpot.db` in the data folder with the backup file.

## Project layout

```
main.py                 Start-up
run_windows.bat         Double-click launcher for Windows (sets itself up on first run)
run_mac.command         Double-click launcher for Mac
stockpot/data/          Database (SQLite + MySQL), schema, migrations, repositories
stockpot/services/      Inventory, schedule, expenses, reports
stockpot/ui/            Tabs, dialogs, theme
stockpot/system.py      The few Windows/Mac differences, in one place
stockpot/sample_data.py Demo data used by File > Load sample data
tests/                  pytest suite (conftest.py picks SQLite or MySQL)
copy_sqlite_to_mysql.py One-time copy of old SQLite data into MySQL
requirements.txt        Python packages to install (the MySQL driver)
docs/screenshots/       Images used in this README
```
