#!/bin/bash
# Double-click this file in Finder to start StockPot on a Mac.
# The first time, it creates a private Python environment (.venv) in this
# folder and installs what StockPot needs. Later runs skip straight to starting.
cd "$(dirname "$0")" || exit 1

if [ ! -x ".venv/bin/python" ]; then
    echo "Setting up StockPot for the first time. This takes about a minute..."
    if ! python3 -m venv .venv; then
        echo "Python 3 was not found. Install Python 3.10 or newer from python.org, then try again."
        read -r -p "Press Return to close."
        exit 1
    fi
    .venv/bin/python -m pip install --upgrade pip >/dev/null
    .venv/bin/python -m pip install -r requirements.txt || {
        read -r -p "Installing the required packages failed. Press Return to close."
        exit 1
    }
fi

.venv/bin/python main.py
