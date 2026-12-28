"""Shared fixtures: offscreen Qt, isolated QSettings, a sample database, and a window."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox

from csvdb.db import DatabaseSession
from csvdb.ui.main_window import MainWindow
from csvdb.ui.theme import apply_dark_theme

SAMPLE_SCHEMA = """
CREATE TABLE verses(
    id INTEGER PRIMARY KEY,
    text TEXT,
    note TEXT,
    num INTEGER,
    data BLOB
);
INSERT INTO verses(id, text, note, num, data) VALUES
    (1, 'foo one', 'first', 10, X'0001'),
    (2, 'foo two', 'second', 20, NULL),
    (3, 'baz three', 'third', 30, X'616263');

CREATE TABLE settings(
    key TEXT PRIMARY KEY,
    value TEXT
) WITHOUT ROWID;
INSERT INTO settings(key, value) VALUES ('alpha', 'one'), ('beta', 'two');

CREATE TABLE computed(
    id INTEGER PRIMARY KEY,
    text TEXT,
    upper_text TEXT GENERATED ALWAYS AS (upper(text)) STORED
);
INSERT INTO computed(id, text) VALUES (1, 'hello');

CREATE TABLE pair(
    a TEXT,
    b TEXT,
    val TEXT,
    PRIMARY KEY(a, b)
) WITHOUT ROWID;
INSERT INTO pair(a, b, val) VALUES ('x', '1', 'first'), ('x', '2', 'second');

CREATE TABLE blobtext(
    id INTEGER PRIMARY KEY,
    payload TEXT
);
INSERT INTO blobtext(id, payload) VALUES (1, X'00FF'), (2, 'ok');

CREATE TABLE no_pk(label TEXT);
INSERT INTO no_pk(label) VALUES ('one'), ('two');

CREATE TABLE "odd table"("select" TEXT, [weird "col"] TEXT);
INSERT INTO "odd table" VALUES ('a', 'b');

CREATE INDEX idx_verses_num ON verses(num);
"""


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    apply_dark_theme(app)

    # Offscreen tests cannot answer modal dialogs. Approve every confirmation
    # (apply/discard pending edits, close/open guards) so the suite is not
    # blocked by Qt dialogs. Individual tests still monkeypatch internal dialog
    # helpers when they need specific cancel behaviour.
    _original_question = QMessageBox.question
    QMessageBox.question = lambda *args, **kwargs: QMessageBox.StandardButton.Yes
    yield app
    QMessageBox.question = _original_question


@pytest.fixture
def isolated_settings(tmp_path: Path) -> Path:
    return tmp_path / "settings.ini"


@pytest.fixture
def sample_db(tmp_path: Path) -> Path:
    path = tmp_path / "sample.db"
    conn = sqlite3.connect(path)
    try:
        conn.executescript(SAMPLE_SCHEMA)
        conn.commit()
    finally:
        conn.close()
    return path


@pytest.fixture
def session(sample_db: Path):
    db_session = DatabaseSession(sample_db)
    yield db_session
    db_session.close()


@pytest.fixture
def empty_db(tmp_path: Path) -> Path:
    path = tmp_path / "empty.db"
    sqlite3.connect(path).close()
    return path


@pytest.fixture
def window(qapp, isolated_settings):
    settings = QSettings(str(isolated_settings), QSettings.Format.IniFormat)
    win = MainWindow(settings=settings)
    yield win
    win._edit_buffers.clear()
    win._dirty = False
    win.close()
    win.deleteLater()
    qapp.processEvents()
