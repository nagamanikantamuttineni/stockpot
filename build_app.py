"""Build StockPot as a double-clickable app, so users don't need Python.

    pip install pyinstaller
    python build_app.py

Windows: makes dist/StockPot.exe, a single file you can hand to anyone.
Mac:     makes dist/StockPot.app, which you can drag into Applications.

PyInstaller can only build for the system it runs on, so the Windows
version must be built on Windows and the Mac version on a Mac. The
GitHub workflow in .github/workflows/build-apps.yml does both for you.
"""
import sys

import PyInstaller.__main__

args = [
    "main.py",
    "--name=StockPot",
    "--windowed",  # no black console window behind the app
    "--noconfirm",
    "--clean",
    # The MySQL driver loads its login plugins by name at run time, so
    # PyInstaller can't see them by reading the code. Include them all.
    "--collect-all=mysql.connector",
    "--copy-metadata=mysql-connector-python",
]
if sys.platform.startswith("win"):
    args.append("--onefile")  # one StockPot.exe, nothing else to keep with it
else:
    args.append("--osx-bundle-identifier=edu.rowan.stockpot")

PyInstaller.__main__.run(args)
