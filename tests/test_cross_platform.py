"""Checks for the Windows-specific code paths.

These run on any computer: they pretend to be Windows by swapping the
values StockPot uses to decide which system it is on.
"""
from pathlib import Path

import pytest

from stockpot import settings, system


def test_windows_data_folder_is_in_local_appdata(monkeypatch, tmp_path):
    monkeypatch.setattr(settings.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert settings.data_folder() == tmp_path / "StockPot"


def test_mac_data_folder_is_hidden_folder_in_home(monkeypatch):
    monkeypatch.setattr(settings.sys, "platform", "darwin")
    assert settings.data_folder() == Path.home() / ".stockpot"


def test_console_flags_only_apply_on_windows(monkeypatch):
    monkeypatch.setattr(system, "IS_WINDOWS", False)
    assert system.hidden_console_flags() == 0


def test_make_text_sharp_is_harmless_off_windows(monkeypatch):
    monkeypatch.setattr(system, "IS_WINDOWS", False)
    system.make_text_sharp()  # must not raise


def _fake_tool(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("")
    path.chmod(0o755)
    return path


def test_finds_newest_mysqldump_in_program_files(monkeypatch, tmp_path):
    md = pytest.importorskip("stockpot.data.mysql_database")
    _fake_tool(tmp_path / "MySQL/MySQL Server 8.0/bin/mysqldump.exe")
    newest = _fake_tool(tmp_path / "MySQL/MySQL Server 8.4/bin/mysqldump.exe")
    monkeypatch.setattr(md, "IS_WINDOWS", True)
    monkeypatch.setattr(md.shutil, "which", lambda _name: None)  # not on PATH
    for var in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    assert md._find_mysqldump() == str(newest)


def test_finds_mariadb_dump_on_windows(monkeypatch, tmp_path):
    md = pytest.importorskip("stockpot.data.mysql_database")
    tool = _fake_tool(tmp_path / "MariaDB 11.4/bin/mariadb-dump.exe")
    monkeypatch.setattr(md, "IS_WINDOWS", True)
    monkeypatch.setattr(md.shutil, "which", lambda _name: None)
    for var in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    assert md._find_mysqldump() == str(tool)


def test_missing_mysqldump_gives_windows_advice(monkeypatch):
    md = pytest.importorskip("stockpot.data.mysql_database")
    monkeypatch.setattr(md, "IS_WINDOWS", True)
    assert "MySQL Installer" in md._install_hint() or "installer" in md._install_hint()
    monkeypatch.setattr(md, "IS_WINDOWS", False)
    assert "brew install mysql" in md._install_hint()


def test_windows_launcher_uses_windows_line_endings():
    bat = (Path(__file__).parent.parent / "run_windows.bat").read_bytes()
    assert b"\r\n" in bat and b"\n" not in bat.replace(b"\r\n", b"")
