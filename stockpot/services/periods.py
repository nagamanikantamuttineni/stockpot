"""Named date ranges used by the History filter."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

PERIODS = ["All time", "Last 7 days", "Last 30 days", "This month", "Last month"]


def period_range(name: str, today: date) -> tuple[Optional[str], Optional[str]]:
    """Return (from_iso, to_iso) for a period name; (None, None) means no limit."""
    if name == "Last 7 days":
        return (today - timedelta(days=6)).isoformat(), today.isoformat()
    if name == "Last 30 days":
        return (today - timedelta(days=29)).isoformat(), today.isoformat()
    if name == "This month":
        return today.replace(day=1).isoformat(), today.isoformat()
    if name == "Last month":
        last_day = today.replace(day=1) - timedelta(days=1)
        return last_day.replace(day=1).isoformat(), last_day.isoformat()
    return None, None
