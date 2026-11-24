"""Application settings stored in settings.json inside the data folder."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path


def data_folder() -> Path:
    """Return the per-user StockPot data folder."""
    if sys.platform.startswith("win"):
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "StockPot"
    return Path.home() / ".stockpot"


@dataclass
class Settings:
    """User-adjustable settings with the documented defaults."""

    # Which database to use: "sqlite" (a file on this computer, nothing to
    # install; the default for new users) or "mysql" (a MySQL server).
    # The mysql_* values are only used for MySQL.
    db_backend: str = "sqlite"
    mysql_host: str = "localhost"
    mysql_port: int = 3306
    mysql_user: str = "stockpot"
    mysql_password: str = ""
    mysql_database: str = "stockpot"
    db_path: str = ""
    backup_dir: str = ""
    date_display_format: str = "%m/%d/%Y"
    currency_symbol: str = "$"
    budget_warning_pct: int = 80
    window_geometry: str = "1280x720"
    last_backup: str = ""
    # Shown in the title bar next to StockPot. Optional.
    restaurant_name: str = ""
    # False until the person has picked where to keep data on the welcome
    # screen. While False, StockPot shows the welcome screen at start-up.
    setup_complete: bool = False

    @classmethod
    def load(cls, folder: Path | None = None) -> "Settings":
        """Load settings.json, creating it with defaults if missing."""
        folder = folder or data_folder()
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "settings.json"
        settings = cls()
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                for key, value in raw.items():
                    if hasattr(settings, key):
                        setattr(settings, key, value)
                # A settings file from before the welcome screen existed
                # belongs to someone already set up, so don't ask them again.
                if "setup_complete" not in raw:
                    settings.setup_complete = True
            except (OSError, json.JSONDecodeError):
                pass
        if not settings.db_path:
            settings.db_path = str(folder / "stockpot.db")
        if not settings.backup_dir:
            settings.backup_dir = str(folder / "backups")
        settings._path = path  # type: ignore[attr-defined]
        settings.save()
        return settings

    def save(self) -> None:
        """Write settings back to disk."""
        path = getattr(self, "_path", None)
        if path is None:
            return
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        try:  # the file holds the MySQL password, so only you may read it
            path.chmod(0o600)
        except OSError:
            pass
