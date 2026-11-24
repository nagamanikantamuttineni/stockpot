"""First-run setup: who sees the welcome screen, and what gets opened."""
import json

import pytest

from stockpot.data.factory import open_database
from stockpot.errors import DatabaseError
from stockpot.settings import Settings


def test_new_user_starts_unset_with_local_storage(tmp_path):
    s = Settings.load(tmp_path)
    assert s.setup_complete is False
    assert s.db_backend == "sqlite"


def test_existing_user_is_not_asked_again(tmp_path):
    # A settings file written before the welcome screen existed.
    (tmp_path / "settings.json").write_text(json.dumps({"db_backend": "mysql", "mysql_password": "x"}))
    s = Settings.load(tmp_path)
    assert s.setup_complete is True
    assert s.db_backend == "mysql"


def test_unfinished_setup_is_asked_again(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"setup_complete": False}))
    assert Settings.load(tmp_path).setup_complete is False


def test_choice_survives_a_restart(tmp_path):
    s = Settings.load(tmp_path)
    s.setup_complete = True
    s.save()
    assert Settings.load(tmp_path).setup_complete is True


def test_local_storage_opens_with_no_setup(tmp_path):
    s = Settings.load(tmp_path)
    db = open_database(s)
    try:
        assert (tmp_path / "stockpot.db").exists()
    finally:
        db.close()


def test_unknown_backend_gives_plain_message(tmp_path):
    s = Settings.load(tmp_path)
    s.db_backend = "oracle"
    with pytest.raises(DatabaseError, match="Unknown db_backend"):
        open_database(s)


def test_silent_server_times_out_with_plain_message():
    """A server that accepts but never answers must not freeze StockPot."""
    import socket
    import threading
    import time

    md = pytest.importorskip("stockpot.data.mysql_database")
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)
    threading.Thread(target=lambda: [srv.accept() for _ in range(3)], daemon=True).start()
    start = time.time()
    with pytest.raises(DatabaseError, match="could not reach MySQL"):
        md.MySQLDatabase(host="127.0.0.1", port=srv.getsockname()[1]).initialize()
    assert time.time() - start < 10
    srv.close()
