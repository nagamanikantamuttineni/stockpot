"""Small differences between Windows and Mac, kept in one place.

The rest of the app asks this module instead of checking sys.platform
itself, so supporting another system means changing only this file.
"""
from __future__ import annotations

import subprocess
import sys

IS_WINDOWS = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"

# The key you hold to pick several rows in a list: Command on a Mac, Ctrl elsewhere.
MULTI_SELECT_KEY = "Command" if IS_MAC else "Ctrl"

# Where to type commands: Terminal on a Mac, Command Prompt or PowerShell on Windows.
TERMINAL_NAME = "Command Prompt" if IS_WINDOWS else "Terminal"

# What the menu item that closes the app is usually called.
QUIT_LABEL = "Exit" if IS_WINDOWS else "Quit"


def hidden_console_flags() -> int:
    """Flags that stop Windows flashing a black console window.

    When StockPot runs a helper program (mysqldump for backups), Windows
    would otherwise pop up a console window for a moment. On a Mac this
    is 0, which means "no special flags".
    """
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0


def make_text_sharp() -> None:
    """Ask Windows not to blur the window on high-resolution screens.

    Without this, Windows draws Tkinter apps at low resolution and then
    stretches them, which makes text look fuzzy on most modern laptops.
    Must run before the first window is created. Does nothing on a Mac.
    """
    if not IS_WINDOWS:
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # Windows 8.1 and newer
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()  # older Windows
        except (AttributeError, OSError):
            pass
