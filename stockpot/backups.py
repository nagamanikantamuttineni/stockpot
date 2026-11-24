"""Automatic backups, safety copies, and restoring.

Every backup is a normal backup file (.db for data kept on this computer,
.sql for MySQL) in the backups folder. The file name says what it is:

    auto-2026-11-24.db                    first start of the day
    before-erase-2026-11-24-093015.db     taken just before Erase all data
    before-restore-...                    taken just before a restore
    before-sample-...                     taken before sample data replaced your data

So "go back to yesterday" is: restore yesterday's auto- copy.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from stockpot.errors import DatabaseError

log = logging.getLogger("stockpot")

KEEP_DAILY = 14  # automatic copies kept; older ones are deleted
KEEP_SAFETY = 10  # safety copies kept

KINDS = {
    "auto": "Start of the day",
    "before-erase": "Just before erasing all data",
    "before-restore": "Just before restoring a backup",
    "before-sample": "Just before loading sample data",
}


@dataclass
class BackupFile:
    """One backup in the backups folder."""

    path: Path
    when: datetime
    kind: str  # a key of KINDS

    @property
    def description(self) -> str:
        return KINDS.get(self.kind, "Backup")


def _parse(path: Path) -> Optional[BackupFile]:
    """Read the date and kind back out of a backup's file name."""
    stem = path.stem
    for kind in sorted(KINDS, key=len, reverse=True):
        if stem.startswith(kind + "-"):
            stamp = stem[len(kind) + 1 :]
            # Two copies in the same second get "-2", "-3"... on the end.
            if len(stamp) > 17 and stamp[17:18] == "-" and stamp[18:].isdigit():
                stamp = stamp[:17]
            for fmt in ("%Y-%m-%d-%H%M%S", "%Y-%m-%d"):
                try:
                    return BackupFile(path, datetime.strptime(stamp, fmt), kind)
                except ValueError:
                    pass
    return None


def list_backups(folder: str, suffix: str) -> list[BackupFile]:
    """StockPot's own backups in the folder for this kind of database, newest first."""
    root = Path(folder)
    if not root.is_dir():
        return []
    found = [b for p in root.glob(f"*{suffix}") if (b := _parse(p))]
    return sorted(found, key=lambda b: (b.when, len(b.path.name), b.path.name), reverse=True)


def _prune(folder: str, suffix: str, kinds: tuple[str, ...], keep: int) -> None:
    """Delete all but the newest `keep` backups of these kinds."""
    old = [b for b in list_backups(folder, suffix) if b.kind in kinds][keep:]
    for b in old:
        try:
            b.path.unlink()
        except OSError:
            log.warning("could not delete old backup %s", b.path)


def daily_backup(db, folder: str, today: Optional[date] = None) -> Optional[Path]:
    """Make today's automatic backup if there isn't one yet.

    Returns the new file, or None if today's copy already exists or the
    backup couldn't be made (for example mysqldump isn't installed). A
    failed automatic backup never stops StockPot from opening.
    """
    today = today or date.today()
    path = Path(folder) / f"auto-{today.isoformat()}{db.backup_suffix}"
    if path.exists():
        return None
    try:
        db.backup(str(path))
    except DatabaseError:
        log.warning("automatic backup failed", exc_info=True)
        return None
    _prune(folder, db.backup_suffix, ("auto",), KEEP_DAILY)
    return path


def safety_backup(db, folder: str, kind: str) -> Path:
    """Save a copy of the current data before something replaces it.

    Raises DatabaseError if it can't, so the risky step never runs without it.
    """
    assert kind in KINDS and kind != "auto"
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M%S")
    path = Path(folder) / f"{kind}-{stamp}{db.backup_suffix}"
    n = 2
    while path.exists():  # never overwrite a copy, even one made the same second
        path = Path(folder) / f"{kind}-{stamp}-{n}{db.backup_suffix}"
        n += 1
    db.backup(str(path))
    _prune(folder, db.backup_suffix, tuple(k for k in KINDS if k != "auto"), KEEP_SAFETY)
    return path


def restore_backup(db, folder: str, source: str) -> Path:
    """Replace all data with a backup, saving the current data first.

    Returns the safety copy of what was there before. If restoring fails
    part-way, the safety copy is put back so nothing is lost.
    """
    if not str(source).endswith(db.backup_suffix):
        kind = "MySQL (.sql)" if db.backup_suffix == ".sql" else "this computer (.db)"
        raise DatabaseError(f"Pick a backup made for data kept on {kind}.")
    safety = safety_backup(db, folder, "before-restore")
    try:
        db.restore(str(source))
    except DatabaseError:
        try:
            db.restore(str(safety))
        except DatabaseError:
            log.exception("could not put the safety copy back")
            raise DatabaseError(
                "The backup could not be restored, and putting your data back "
                f"failed too. Your data is saved in:\n{safety}"
            ) from None
        raise
    return safety
