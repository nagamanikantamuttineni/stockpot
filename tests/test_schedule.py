"""Scheduling tests plus the version 1 -> 2 database migration."""
import sqlite3
from datetime import date, timedelta

import pytest

from stockpot.data.database import Database
from stockpot.data.schema import MIGRATIONS
from stockpot.errors import ValidationError
from stockpot.services.schedule_service import (
    ScheduleService, hours_between, parse_time, short_time, week_start,
)  # fmt: skip

MONDAY = date(2026, 10, 12)


@pytest.fixture
def sched(new_db):
    return ScheduleService(new_db)


@pytest.mark.parametrize(
    "text,expected",
    [("9:00 AM", "09:00"), ("5pm", "17:00"), ("17:30", "17:30"), ("12am", "00:00"),
     ("12:15 PM", "12:15"), ("9", "09:00")],
)  # fmt: skip
def test_parse_time(text, expected):
    assert parse_time(text) == expected


@pytest.mark.parametrize("text", ["", "abc", "25:00", "9:75", "13pm", "0am"])
def test_parse_time_rejects(text):
    with pytest.raises(ValidationError):
        parse_time(text)


def test_time_helpers():
    assert short_time("09:00") == "9a" and short_time("17:30") == "5:30p"
    assert short_time("00:00") == "12a" and short_time("12:00") == "12p"
    assert hours_between("09:00", "17:30") == 8.5
    assert week_start(date(2026, 10, 14)) == MONDAY
    assert week_start(MONDAY) == MONDAY and week_start(date(2026, 10, 18)) == MONDAY


def test_add_staff_validation_and_duplicates(sched):
    sched.add_staff("Ana", "Cook")
    with pytest.raises(ValidationError, match="already exists"):
        sched.add_staff("ana", "Server")
    with pytest.raises(ValidationError):
        sched.add_staff("", "Cook")
    with pytest.raises(ValidationError):
        sched.add_staff("Bo", "")


def test_save_shift_and_replace(sched):
    a = sched.add_staff("Ana", "Cook")
    sched.save_shift(a, MONDAY, "9am", "5pm", "opening")
    assert sched.get_shift(a, MONDAY).start_time == "09:00"
    sched.save_shift(a, MONDAY, "10am", "6pm")  # replaces, not duplicates
    week = sched.get_week(MONDAY)
    assert len(week) == 1 and week[(a, MONDAY.isoformat())].end_time == "18:00"


def test_shift_must_end_after_start(sched):
    a = sched.add_staff("Ana", "Cook")
    with pytest.raises(ValidationError, match="end after"):
        sched.save_shift(a, MONDAY, "5pm", "9am")
    with pytest.raises(ValidationError):
        sched.save_shift(a, MONDAY, "9am", "9am")


def test_week_window_and_hours(sched):
    a = sched.add_staff("Ana", "Cook")
    sched.save_shift(a, MONDAY - timedelta(days=1), "9am", "5pm")   # Sunday before
    sched.save_shift(a, MONDAY, "9am", "5pm")                        # 8h
    sched.save_shift(a, MONDAY + timedelta(days=6), "9am", "1:30pm") # 4.5h
    sched.save_shift(a, MONDAY + timedelta(days=7), "9am", "5pm")   # next Monday
    assert len(sched.get_week(MONDAY)) == 2
    assert sched.week_hours(MONDAY) == {a: 12.5}


def test_delete_shift(sched):
    a = sched.add_staff("Ana", "Cook")
    sched.save_shift(a, MONDAY, "9am", "5pm")
    sched.delete_shift(a, MONDAY)
    assert sched.get_week(MONDAY) == {}


def test_inactive_staff_hidden_and_blocked(sched):
    a = sched.add_staff("Ana", "Cook")
    sched.save_shift(a, MONDAY, "9am", "5pm")
    sched.set_staff_active(a, False)
    assert sched.list_staff() == []
    assert len(sched.get_week(MONDAY)) == 1  # history kept
    with pytest.raises(ValidationError):
        sched.save_shift(a, MONDAY + timedelta(days=1), "9am", "5pm")


@pytest.mark.sqlite_only
def test_migration_from_v1_keeps_data(tmp_path):
    path = str(tmp_path / "old.db")
    conn = sqlite3.connect(path)
    conn.executescript(MIGRATIONS[1])
    conn.execute("INSERT INTO supplier (name) VALUES ('Old Supplier')")
    conn.execute("PRAGMA user_version = 1")
    conn.commit()
    conn.close()
    db = Database(path)
    db.initialize()
    assert db.connection.execute("PRAGMA user_version").fetchone()[0] == 4
    assert db.connection.execute("SELECT name FROM supplier").fetchone()[0] == "Old Supplier"
    ScheduleService(db).add_staff("Ana", "Cook")  # new tables exist


@pytest.mark.sqlite_only
def test_migration_v2_to_v3_keeps_shifts_with_zero_rate(tmp_path):
    path = str(tmp_path / "v2.db")
    conn = sqlite3.connect(path)
    conn.executescript(MIGRATIONS[1] + MIGRATIONS[2])
    conn.execute("INSERT INTO staff (name, role) VALUES ('Ana', 'Cook')")
    conn.execute(
        "INSERT INTO shift (staff_id, shift_date, start_time, end_time) "
        "VALUES (1, '2026-10-12', '09:00', '17:00')"
    )
    conn.execute("PRAGMA user_version = 2")
    conn.commit()
    conn.close()
    db = Database(path)
    db.initialize()
    s = ScheduleService(db)
    assert s.get_shift(1, MONDAY).hourly_rate_cents == 0
    assert s.staff.get(1).hourly_rate_cents == 0
