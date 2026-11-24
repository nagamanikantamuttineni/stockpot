"""Restore a backup: pick a day (or a safety copy) to go back to."""
from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from stockpot.backups import list_backups, restore_backup
from stockpot.errors import StockPotError
from stockpot.ui import theme


class RestoreDialog(tk.Toplevel):
    """Lists StockPot's backups newest first; restores the chosen one."""

    def __init__(self, parent: tk.Misc, db, folder: str) -> None:
        super().__init__(parent)
        self.db, self.folder = db, folder
        self.restored = False
        self.title("Restore a backup")
        self.transient(parent)
        self.configure(bg=theme.BG)
        self.minsize(520, 360)

        frame = ttk.Frame(self, padding=(18, 16, 18, 8))
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Go back to an earlier copy of your data", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            frame, style="Muted.TLabel", wraplength=480, justify="left",
            text="StockPot saves a copy the first time it opens each day (the last two weeks "
                 "are kept), and before anything that replaces your data. Restoring replaces "
                 "everything with the copy you pick; your data right now is saved first.",
        ).pack(anchor="w", pady=(2, 10))  # fmt: skip

        box = ttk.Frame(frame, style="Surface.TFrame")
        box.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(box, columns=("when", "what"), show="headings",
                                 selectmode="browse", height=10)  # fmt: skip
        self.tree.heading("when", text="Saved", anchor="w")
        self.tree.heading("what", text="What", anchor="w")
        self.tree.column("when", width=200, anchor="w")
        self.tree.column("what", width=280, anchor="w", stretch=True)
        sb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._sync())
        self.tree.bind("<Double-1>", lambda _e: self.restore_selected())
        self.empty = ttk.Label(box, style="Empty.TLabel", justify="center",
                               text="No backups yet.\nStockPot makes one each day you open it.")  # fmt: skip

        self._files = {}
        for b in list_backups(folder, db.backup_suffix):
            when = b.when.strftime("%a %b %d, %Y") if b.kind == "auto" else b.when.strftime("%a %b %d, %Y  %I:%M %p")
            iid = self.tree.insert("", "end", values=(when, b.description))
            self._files[iid] = b.path
        if not self._files:
            self.empty.place(relx=0.5, rely=0.4, anchor="center")

        bar = ttk.Frame(self, padding=(18, 8, 18, 16))
        bar.pack(fill="x")
        ttk.Button(bar, text="Choose a file...", command=self.restore_file).pack(side="left")
        self.ok_btn = ttk.Button(bar, text="Restore", style="Primary.TButton",
                                 command=self.restore_selected)  # fmt: skip
        self.ok_btn.pack(side="right")
        ttk.Button(bar, text="Cancel", command=self.destroy).pack(side="right", padx=(0, 8))
        self.bind("<Escape>", lambda _e: self.destroy())
        self._sync()

    def _sync(self) -> None:
        self.ok_btn.state(["!disabled"] if self.tree.selection() else ["disabled"])

    def restore_selected(self) -> None:
        sel = self.tree.selection()
        if sel:
            label = self.tree.item(sel[0], "values")[0]
            self._restore(str(self._files[sel[0]]), f"the copy from {label}")

    def restore_file(self) -> None:
        """Restore a backup saved somewhere else with File → Back up database."""
        ext = self.db.backup_suffix
        path = filedialog.askopenfilename(
            parent=self, title="Choose a StockPot backup",
            filetypes=[("StockPot backup", f"*{ext}")],
        )  # fmt: skip
        if path:
            self._restore(path, "that backup")

    def _restore(self, path: str, what: str) -> None:
        if not messagebox.askyesno(
            "Restore backup",
            f"Replace everything in StockPot with {what}?\n\n"
            "Your data as it is now is saved first, so you can undo this "
            "by restoring the \"Just before restoring\" copy.",
            parent=self,
        ):
            return
        self.config(cursor="watch")
        self.update()
        try:
            restore_backup(self.db, self.folder, path)
        except StockPotError as exc:
            self.config(cursor="")
            messagebox.showerror("StockPot", str(exc), parent=self)
            return
        self.restored = True
        self.destroy()

    def show(self) -> bool:
        self.update_idletasks()
        self.grab_set()
        self.wait_window(self)
        return self.restored
