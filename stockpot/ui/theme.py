"""Look and feel: one flat palette, one font family, applied through ttk styles."""
from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

# Palette: stainless grey, ink, one green for the main action, one red for low stock.
BG = "#F2F3F1"
SURFACE = "#FFFFFF"
INK = "#1E2623"
MUTED = "#69736F"
FAINT = "#A7AEAB"
RULE = "#D8DBD6"
HOVER = "#E5E8E4"
SELECT = "#D6E4DD"
ACCENT = "#2E5E4E"
ACCENT_HOVER = "#254D40"
ALERT = "#A92E1B"
ALERT_TINT = "#F7E3DE"
HEADER = "#1F3B33"
HEADER_MUTED = "#A9C2B8"
TAB_IDLE = "#E1E5E0"
GREEN_TINT = "#E1F0E7"
GREEN_INK = "#1F5A40"
BLUE = "#2F5D8A"
BLUE_TINT = "#E0EBF6"
AMBER_TINT = "#FBEFCF"
AMBER_INK = "#7D5200"

# Each system's own interface font first, so StockPot looks native on both.
# (Some Windows PCs have Helvetica Neue installed by other software, so
# Windows checks Segoe UI before it.)
_FONT_CHOICES = (
    ["Segoe UI", "SF Pro Text", "Helvetica Neue", "DejaVu Sans"]
    if sys.platform.startswith("win")
    else ["SF Pro Text", "Helvetica Neue", "Segoe UI", "DejaVu Sans"]
)


def _pick_family() -> str:
    available = set(tkfont.families())
    for name in _FONT_CHOICES:
        if name in available:
            return name
    return "TkDefaultFont"


def apply_theme(root: tk.Tk) -> dict[str, str]:
    """Configure fonts and ttk styles; return the font family and sizes used."""
    family = _pick_family()
    size = 13 if sys.platform == "darwin" else 11
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        tkfont.nametofont(name).configure(family=family, size=size)
    root.configure(bg=BG)
    root.option_add("*TCombobox*Listbox.font", (family, size))
    root.option_add("*TCombobox*Listbox.background", SURFACE)
    root.option_add("*TCombobox*Listbox.foreground", INK)
    root.option_add("*TCombobox*Listbox.selectBackground", SELECT)
    root.option_add("*TCombobox*Listbox.selectForeground", INK)

    st = ttk.Style(root)
    st.theme_use("clam")
    st.configure(".", background=BG, foreground=INK, font=(family, size),
                 bordercolor=RULE, lightcolor=BG, darkcolor=BG, focuscolor=BG,
                 troughcolor=BG)  # fmt: skip
    st.configure("TFrame", background=BG)
    st.configure("Surface.TFrame", background=SURFACE)
    st.configure("Header.TFrame", background=HEADER)
    st.configure("Header.TLabel", background=HEADER, foreground="#FFFFFF")
    st.configure("HeaderMuted.TLabel", background=HEADER, foreground=HEADER_MUTED)
    st.configure("HeaderRestaurant.TLabel", background=HEADER, foreground=HEADER_MUTED,
                 font=(family, size + 3))  # fmt: skip
    st.configure("HeaderTitle.TLabel", background=HEADER, foreground="#FFFFFF",
                 font=(family, size + 8, "bold"))  # fmt: skip
    st.configure("TLabel", background=BG, foreground=INK)
    st.configure("Muted.TLabel", foreground=MUTED)
    st.configure("Title.TLabel", font=(family, size + 7, "bold"))
    st.configure("Error.TLabel", foreground=ALERT)
    st.configure("Status.TLabel", foreground=MUTED, padding=(16, 7))
    st.configure("Empty.TLabel", background=SURFACE, foreground=MUTED,
                 font=(family, size + 1))  # fmt: skip

    # Buttons: one filled (primary), the rest flat text that gains a tint on hover.
    st.configure("TButton", padding=(12, 6), relief="flat", borderwidth=0,
                 background=BG, foreground=INK, anchor="center", width=0)  # fmt: skip
    st.map("TButton",
           background=[("disabled", BG), ("active", HOVER)],
           foreground=[("disabled", FAINT)])  # fmt: skip
    st.configure("Primary.TButton", background=ACCENT, foreground="#FFFFFF",
                 padding=(14, 6), font=(family, size, "bold"))  # fmt: skip
    st.map("Primary.TButton",
           background=[("disabled", FAINT), ("active", ACCENT_HOVER)],
           foreground=[("disabled", "#FFFFFF")])  # fmt: skip
    # For buttons that delete things: same shape as Primary, but red.
    st.configure("Danger.TButton", background=ALERT, foreground="#FFFFFF",
                 padding=(14, 6), font=(family, size, "bold"))  # fmt: skip
    st.map("Danger.TButton",
           background=[("disabled", FAINT), ("active", "#8E2A20")],
           foreground=[("disabled", "#FFFFFF")])  # fmt: skip
    st.configure("Outline.TButton", background=SURFACE, bordercolor=RULE,
                 borderwidth=1, relief="solid")  # fmt: skip
    st.map("Outline.TButton", background=[("active", HOVER)])

    # Inputs
    for w in ("TEntry", "TCombobox"):
        st.configure(w, fieldbackground=SURFACE, background=SURFACE, foreground=INK,
                     bordercolor=RULE, lightcolor=RULE, darkcolor=RULE,
                     insertcolor=INK, padding=(8, 5), arrowcolor=MUTED)  # fmt: skip
    st.map("TEntry", bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)],
           darkcolor=[("focus", ACCENT)])  # fmt: skip
    st.map("TCombobox", fieldbackground=[("readonly", SURFACE)],
           bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)],
           darkcolor=[("focus", ACCENT)],
           selectbackground=[("readonly", SURFACE)],
           selectforeground=[("readonly", INK)])  # fmt: skip

    # Table: ledger look. No vertical lines, a rule under the header.
    st.configure("Treeview", background=SURFACE, fieldbackground=SURFACE,
                 foreground=INK, rowheight=int(size * 2.6), borderwidth=0,
                 relief="flat", bordercolor=SURFACE, lightcolor=SURFACE,
                 darkcolor=SURFACE)  # fmt: skip
    st.map("Treeview", background=[("selected", SELECT)],
           foreground=[("selected", INK)])  # fmt: skip
    st.configure("Treeview.Heading", background=BG, foreground=MUTED,
                 font=(family, size - 1), relief="flat", padding=(8, 8),
                 borderwidth=0, bordercolor=RULE)  # fmt: skip
    st.map("Treeview.Heading", background=[("active", HOVER)])
    st.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

    st.configure("Vertical.TScrollbar", background=HOVER, troughcolor=SURFACE,
                 bordercolor=SURFACE, arrowcolor=SURFACE, relief="flat",
                 gripcount=0, width=10)  # fmt: skip
    st.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(16, 12, 0, 0))
    st.configure("TNotebook.Tab", background=TAB_IDLE, foreground=MUTED,
                 padding=(18, 7), borderwidth=0, font=(family, size, "bold"))  # fmt: skip
    st.map("TNotebook.Tab", foreground=[("selected", "#FFFFFF")],
           background=[("selected", ACCENT), ("active", HOVER)],
           padding=[("selected", (18, 7)), ("!selected", (18, 7))],
           expand=[("selected", (0, 0, 0, 0)), ("!selected", (0, 0, 0, 0))])  # fmt: skip
    st.layout("TNotebook.Tab", [("Notebook.tab", {"sticky": "nswe", "children": [
        ("Notebook.padding", {"side": "top", "sticky": "nswe", "children": [
            ("Notebook.label", {"side": "top", "sticky": ""})]})]})])  # fmt: skip
    return {"family": family, "size": str(size)}
