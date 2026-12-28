"""Tests for the SQLite session layer."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from csvdb.db import DatabaseSession, WriteConflictError


def test_list_tables_sorted_case_insensitive(session: DatabaseSession) -> None:
    assert session.list_tables() == [
        "blobtext",
        "computed",
        "no_pk",
        "odd table",
        "pair",
        "settings",
        "verses",
    ]


def test_describe_rowid_table(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    assert [column.name for column in info.columns] == ["id", "text", "note", "num", "data"]
    assert info.editable_columns == ("text", "note", "num")
    assert info.locator_columns == ("rowid",)
    assert info.uses_rowid is True
    assert info.pk_columns == ("id",)
    assert info.default_key_column == "id"
    assert info.column("text").editable
    assert info.column("num").editable
    assert info.column("data").affinity == "BLOB"


def test_describe_without_rowid_single_and_composite(session: DatabaseSession) -> None:
    settings = session.describe_table("settings")
    assert settings.uses_rowid is False
    assert settings.locator_columns == ("key",)
    assert settings.pk_columns == ("key",)
    assert settings.editable_columns == ("key", "value")

    pair = session.describe_table("pair")
    assert pair.uses_rowid is False
    assert pair.locator_columns == ("a", "b")
    assert pair.pk_columns == ("a", "b")
    assert pair.default_key_column == "a"


def test_describe_generated_columns(session: DatabaseSession) -> None:
    info = session.describe_table("computed")
    upper = info.column("upper_text")
    assert upper.hidden == 3
    assert upper.is_generated is True
    assert upper.writable is False
    assert upper.editable is False
    assert upper.read_only_reason == "generated"
    assert info.editable_columns == ("text",)


def test_describe_no_pk_uses_rowid(session: DatabaseSession) -> None:
    info = session.describe_table("no_pk")
    assert info.pk_columns == ()
    assert info.uses_rowid is True
    assert info.locator_columns == ("rowid",)
    assert info.default_key_column == "label"


def test_fetch_keys_row_and_iteration(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    keys = session.fetch_keys(info)
    assert len(keys) == 3
    first_row = session.fetch_row(info, keys[0])
    assert first_row == (1, "foo one", "first", 10, b"\x00\x01")
    assert session.fetch_row(info, (999,)) is None
    streamed = list(session.iter_rows_with_keys(info))
    assert [key for key, _row in streamed] == keys
    assert streamed[2][1][1] == "baz three"


def test_fetch_rows_by_column_respects_limit(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    matches = session.fetch_rows_by_column(info, "text", "foo one")
    assert len(matches) == 1
    key, row = matches[0]
    assert row[info.column_index("id")] == 1
    assert key[0] == row[0]  # rowid locator equals INTEGER PRIMARY KEY alias value
    assert session.fetch_rows_by_column(info, "text", "missing") == []


def test_fetch_weird_identifiers(session: DatabaseSession) -> None:
    info = session.describe_table("odd table")
    assert [column.name for column in info.columns] == ["select", 'weird "col"']
    assert info.editable_columns == ("select", 'weird "col"')
    rows = list(session.iter_rows_with_keys(info))
    assert rows[0][1] == ("a", "b")


def test_write_rows_updates_and_inserts_atomically(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    keys = session.fetch_keys(info)
    updates = [(keys[0], {"text": "changed", "note": "note1"})]
    inserts = [{"id": 4, "text": "four", "note": "fourth", "num": 40}]
    session.write_rows(info, updates=updates, inserts=inserts)
    assert session.fetch_row(info, keys[0])[1:3] == ("changed", "note1")
    rows = list(session.iter_rows_with_keys(info))
    assert len(rows) == 4
    assert rows[-1][1][1:4] == ("four", "fourth", 40)


def test_write_rows_conflict_rolls_back_whole_transaction(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    keys = session.fetch_keys(info)
    with pytest.raises(WriteConflictError):
        session.write_rows(
            info,
            updates=[(keys[0], {"text": "should roll back"}), ((999,), {"text": "missing"})],
        )
    assert session.fetch_row(info, keys[0])[1] == "foo one"


def test_write_rows_insert_failure_rolls_back_updates(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    keys = session.fetch_keys(info)
    with pytest.raises(sqlite3.IntegrityError):
        session.write_rows(
            info,
            updates=[(keys[0], {"text": "should roll back"})],
            inserts=[{"id": 1, "text": "duplicate primary key"}],
        )
    assert session.fetch_row(info, keys[0])[1] == "foo one"
    assert len(session.fetch_keys(info)) == 3


def test_write_rows_without_rowid_key_change(session: DatabaseSession) -> None:
    info = session.describe_table("settings")
    keys = session.fetch_keys(info)
    session.write_rows(info, updates=[(("alpha",), {"key": "omega", "value": "changed"})])
    assert session.fetch_row(info, ("alpha",)) is None
    assert session.fetch_row(info, ("omega",)) == ("omega", "changed")
    assert keys == [("alpha",), ("beta",)]


def test_write_rows_empty_noop(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    session.write_rows(info)
    assert len(session.fetch_keys(info)) == 3


def test_create_backup_is_consistent_copy(session: DatabaseSession, sample_db: Path, tmp_path: Path) -> None:
    first = session.create_backup()
    second = session.create_backup()
    assert first != second
    assert first.parent == sample_db.parent
    assert first.name.startswith("sample.db.bak.")
    for backup in (first, second):
        assert backup.exists()
        conn = sqlite3.connect(backup)
        try:
            assert conn.execute("SELECT COUNT(*) FROM verses").fetchone()[0] == 3
            assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        finally:
            conn.close()
    assert set(tmp_path.glob("sample.db.bak.*")) == {first, second}


def test_describe_missing_table_raises_value_error(session: DatabaseSession) -> None:
    with pytest.raises(ValueError, match="no visible columns"):
        session.describe_table("does_not_exist")
