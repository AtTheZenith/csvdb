"""Offscreen Qt integration tests for MainWindow and its panels."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QMessageBox, QPushButton

from csvdb.ui.main_window import MainWindow
from csvdb.ui.theme import MONO_FAMILIES, PROSE_FAMILIES


def _select_table(window: MainWindow, name: str) -> None:
    window.dock.request_select(name)
    assert window.table_info is not None and window.table_info.name == name, window.table_info


def _open(window: MainWindow, db: Path, table: str | None = None) -> None:
    assert window.open_database(db)
    if table is not None:
        _select_table(window, table)


def _yes_question(monkeypatch) -> None:
    monkeypatch.setattr(
        QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
    )


# -- open, welcome, recent -------------------------------------------------


def test_open_database_loads_first_table_and_backup(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    assert window.open_database(sample_db)
    assert window.tables[0] == "blobtext"
    assert window.table_info is not None and window.table_info.name == "blobtext"
    assert window.central_stack.currentWidget() is window.workspace_page
    assert window.dock.db_name_label.text() == "sample.db"
    assert window.dock.db_path_label.toolTip() == str(sample_db.resolve())
    assert window.dock.tables_list.count() == 7
    assert window.dock.current_table() == "blobtext"
    assert list(sample_db.parent.glob("sample.db.bak.*"))
    assert str(sample_db.resolve()) in window._recent_paths
    assert window.welcome_page.recent_list.count() == 1
    assert not window.windowTitle().startswith("● ")
    assert str(sample_db.resolve()) in window.windowTitle()
    assert window.windowTitle().endswith("— csvdb")

    # First row of blobtext stores a BLOB inside a TEXT-affinity column.
    assert window.current_column == "payload"
    assert window.current_row is not None and isinstance(window.current_row[1], bytes)
    assert window.row_panel.editor.isReadOnly()
    assert window.row_panel.editor.toPlainText() == ""
    assert window.row_panel.editor.placeholderText() == "BLOB value — not editable."
    assert "BLOB value · 2 bytes" in window.row_panel.editor_info_label.text()
    assert window.row_panel.dirty_label.text() == "Read-only value (BLOB)"
    assert not window.save_action.isEnabled()
    assert not window.revert_action.isEnabled()
    assert window.next_action.isEnabled() and not window.prev_action.isEnabled()
    assert window.row_panel.editor_column_combo.count() == 1
    assert window.filter_bar.isEnabled()


def test_open_empty_database_shows_welcome(window: MainWindow, empty_db: Path) -> None:
    assert window.open_database(empty_db)
    assert window.table_info is None
    assert window.central_stack.currentWidget() is window.welcome_page
    assert "No user tables were found" in window.welcome_page.message_label.text()
    assert window.dock.tables_list.count() == 0
    assert window.dock.columns_list.count() == 0
    assert not window.filter_bar.isEnabled()
    assert not window.save_action.isEnabled()
    assert not window.prev_action.isEnabled() and not window.next_action.isEnabled()
    assert window.windowTitle() == f"{empty_db.resolve()} — csvdb"


def test_open_missing_database_warns_and_removes_recent(
    window: MainWindow, sample_db: Path, monkeypatch
) -> None:
    _open(window, sample_db)
    window._close_session()
    sample_db.unlink()
    calls: list[tuple[str, str]] = []

    def warning(*args, **kwargs):
        calls.append((args[1], args[2]))
        return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(QMessageBox, "warning", staticmethod(warning))
    assert window.open_database(sample_db) is False
    assert calls and calls[0][0] == "Database not found"
    assert str(sample_db.resolve()) not in window._recent_paths
    assert window.welcome_page.recent_list.count() == 1
    assert window.welcome_page.recent_list.item(0).text() == "No recent databases yet."
    assert window.table_info is None
    assert window.session is None


def test_recent_activation_and_clear(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    _open(window, sample_db)
    assert window.recent_menu.actions()[-1].text() == "Clear Recent"
    window._show_welcome()
    item = window.welcome_page.recent_list.item(0)
    window.welcome_page.recent_list.itemDoubleClicked.emit(item)
    assert window.central_stack.currentWidget() is window.workspace_page
    assert window.table_info is not None and window.table_info.name == "blobtext"
    assert window.open_database(sample_db)  # second open still works and adds no duplicate
    assert window._recent_paths.count(str(sample_db.resolve())) == 1

    window._clear_recent()
    assert window._recent_paths == []
    assert window.recent_menu.actions()[0].text() == "No recent databases"
    assert not window.recent_menu.actions()[0].isEnabled()
    assert window.welcome_page.recent_list.count() == 1
    assert window.welcome_page.recent_list.item(0).text() == "No recent databases yet."


def test_welcome_open_button_uses_file_dialog(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(sample_db), ""))
    )
    button = window.welcome_page.findChild(QPushButton)
    assert button is not None
    button.click()
    assert window.table_info is not None and window.table_info.name == "blobtext"


def test_open_while_dirty_cancel_keeps_current_database(
    window: MainWindow, sample_db: Path, empty_db: Path, monkeypatch
) -> None:
    _open(window, sample_db, table="verses")
    window.row_panel.editor.setPlainText("unsaved text")
    assert window._dirty
    monkeypatch.setattr(window, "_confirm_discard", lambda: False)
    backups_before = list(sample_db.parent.glob("*.bak.*"))
    assert window.open_database(empty_db) is False
    assert window.table_info is not None and window.table_info.name == "verses"
    assert window.session is not None and window.session.path == sample_db.resolve()
    assert window.row_panel.editor.toPlainText() == "unsaved text"
    assert list(sample_db.parent.glob("*.bak.*")) == backups_before


def test_open_second_database_can_save_dirty_cell(
    window: MainWindow, sample_db: Path, empty_db: Path, monkeypatch
) -> None:
    _open(window, sample_db, table="verses")
    window.row_panel.editor.setPlainText("saved before switch")
    monkeypatch.setattr(window, "_confirm_discard", lambda: window._save_current_cell())
    assert window.open_database(empty_db)
    conn = sqlite3.connect(sample_db)
    try:
        assert conn.execute("SELECT text FROM verses WHERE id = 1").fetchone()[0] == "saved before switch"
    finally:
        conn.close()
    assert window.central_stack.currentWidget() is window.welcome_page
    assert window.table_info is None
    assert window.dock.tables_list.count() == 0
    assert window.dock.columns_list.count() == 0
    assert window.filter_bar.isEnabled() is False
    assert window.row_panel.editor.isReadOnly()
    assert str(sample_db.resolve()) in window._recent_paths
    assert str(empty_db.resolve()) in window._recent_paths


# -- table switching, dirty guards, close ----------------------------------


def test_select_table_and_dirty_guard_cancels(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    _open(window, sample_db, table="verses")
    assert window.row_panel.editor.toPlainText() == "foo one"
    window.row_panel.editor.setPlainText("edited")
    assert window._dirty
    assert window.windowTitle().startswith("● ")
    assert window.tabs.tabText(0) == "Row Edit ●"

    monkeypatch.setattr(window, "_confirm_discard", lambda: False)
    window.dock.request_select("settings")
    assert window.table_info is not None and window.table_info.name == "verses"
    assert window.dock.current_table() == "verses"
    assert window.row_panel.editor.toPlainText() == "edited"

    window._discard_current_edit()
    assert window.row_panel.editor.toPlainText() == "foo one"
    assert not window._dirty
    assert window.tabs.tabText(0) == "Row Edit"


def test_teardown_resets_widgets_and_close_event(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    _open(window, sample_db, table="verses")
    window.row_panel.editor.setPlainText("dirty")
    monkeypatch.setattr(window, "_confirm_discard", lambda: False)
    event = QCloseEvent()
    window.closeEvent(event)
    assert not event.isAccepted()
    assert window.session is not None

    window._discard_current_edit()
    monkeypatch.setattr(window, "_confirm_discard", lambda: True)
    accepted = QCloseEvent()
    window.closeEvent(accepted)
    assert accepted.isAccepted()
    assert window.session is None
    assert not window._cell_diff_timer.isActive()
    assert not window._bulk_preview_timer.isActive()


# -- editing, EOL preservation, save/revert --------------------------------


def test_editor_save_preserves_crlf_and_cr(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    _open(window, sample_db, table="verses")
    conn = sqlite3.connect(sample_db)
    try:
        conn.execute("UPDATE verses SET text = ? WHERE id = 1", ("a\r\nb",))
        conn.commit()
    finally:
        conn.close()
    window._refresh_data_view(preferred_keys=[(1,)])
    assert window.row_panel.editor.toPlainText() == "a\nb"
    assert window.original_editor_text == "a\nb"
    assert "newline: CRLF" in window.row_panel.editor_info_label.text()
    assert not window._dirty

    window.row_panel.editor.setPlainText("a\nb\nc")
    assert window._dirty
    assert window.save_action.isEnabled()
    assert "chars · 3 lines · newline: CRLF" in window.row_panel.editor_info_label.text()
    assert window._save_current_cell()
    conn = sqlite3.connect(sample_db)
    try:
        assert conn.execute("SELECT text FROM verses WHERE id = 1").fetchone()[0] == "a\r\nb\r\nc"
    finally:
        conn.close()
    assert not window._dirty
    assert window.row_panel.editor.toPlainText() == "a\nb\nc"
    assert window.current_key == (1,)
    assert window.current_index == 0

    conn = sqlite3.connect(sample_db)
    try:
        conn.execute("UPDATE verses SET text = ? WHERE id = 1", ("x\ry",))
        conn.commit()
    finally:
        conn.close()
    window._refresh_data_view(preferred_keys=[(1,)])
    assert "newline: CR" in window.row_panel.editor_info_label.text()
    window.row_panel.editor.setPlainText("x\ny\nz")
    assert window._save_current_cell()
    conn = sqlite3.connect(sample_db)
    try:
        assert conn.execute("SELECT text FROM verses WHERE id = 1").fetchone()[0] == "x\ry\rz"
    finally:
        conn.close()


def test_editor_lf_and_null_values(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    _open(window, sample_db, table="verses")
    conn = sqlite3.connect(sample_db)
    try:
        conn.execute("UPDATE verses SET text = NULL WHERE id = 2")
        conn.commit()
    finally:
        conn.close()
    window._refresh_data_view(preferred_keys=[(2,)])
    assert window.row_panel.editor.toPlainText() == ""
    assert window.original_editor_text == ""
    assert "0 chars · 1 lines · newline: LF" in window.row_panel.editor_info_label.text()
    assert not window._dirty
    assert window._save_current_cell()  # no-op when clean

    window.row_panel.editor.setPlainText("line1\nline2")
    assert window.save_action.isEnabled()
    assert window._save_current_cell()
    conn = sqlite3.connect(sample_db)
    try:
        assert conn.execute("SELECT text FROM verses WHERE id = 2").fetchone()[0] == "line1\nline2"
    finally:
        conn.close()


def test_save_conflict_keeps_edit_and_reports(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    _open(window, sample_db, table="verses")
    window.row_panel.editor.setPlainText("conflict")
    conn = sqlite3.connect(sample_db)
    try:
        conn.execute("DELETE FROM verses WHERE id = 1")
        conn.commit()
    finally:
        conn.close()
    calls: list[tuple[str, str]] = []

    def critical(*args, **kwargs):
        calls.append((args[1], args[2]))
        return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(QMessageBox, "critical", staticmethod(critical))
    assert window._save_current_cell() is False
    assert calls and calls[0][0] == "Save failed" and "verses.text" in calls[0][1]
    assert window.row_panel.editor.toPlainText() == "conflict"
    assert window._dirty
    assert window.save_action.isEnabled()


def test_revert_current_cell(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    _open(window, sample_db, table="verses")
    window.row_panel.editor.setPlainText("changed")
    assert window._dirty
    window._revert_current_cell()
    assert window.row_panel.editor.toPlainText() == "foo one"
    assert not window._dirty
    assert "Reverted" in window.statusBar().currentMessage()
    conn = sqlite3.connect(sample_db)
    try:
        assert conn.execute("SELECT text FROM verses WHERE id = 1").fetchone()[0] == "foo one"
    finally:
        conn.close()


def test_revert_reloads_row_or_handles_missing_row(
    window: MainWindow, sample_db: Path, monkeypatch
) -> None:
    _open(window, sample_db, table="verses")
    calls: list[tuple[str, str]] = []

    def warning(*args, **kwargs):
        calls.append((args[1], args[2]))
        return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(QMessageBox, "warning", staticmethod(warning))
    conn = sqlite3.connect(sample_db)
    try:
        conn.execute("UPDATE verses SET text = 'external' WHERE id = 1")
        conn.commit()
    finally:
        conn.close()
    window._revert_current_cell()
    assert window.row_panel.editor.toPlainText() == "external"
    assert not window._dirty

    conn = sqlite3.connect(sample_db)
    try:
        conn.execute("DELETE FROM verses WHERE id = 1")
        conn.commit()
    finally:
        conn.close()
    window._revert_current_cell()
    assert calls and calls[0][0] == "Row unavailable"
    assert window.table_info is not None
    assert window.scope_count() == 2
    assert window.current_key == (2,)
    assert window.row_panel.editor.toPlainText() == "foo two"


# -- navigation ------------------------------------------------------------


def test_row_navigation_and_jump(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    _open(window, sample_db, table="verses")
    assert window.row_panel.row_counter_label.text() == "1 / 3"
    assert window.row_panel.jump_edit.text() == "1"
    window.next_action.trigger()
    assert window.current_index == 1
    assert window.row_panel.editor.toPlainText() == "foo two"
    assert window.row_panel.row_counter_label.text() == "2 / 3"
    assert window.row_panel.jump_edit.text() == "2"

    window.row_panel.jump_edit.setText("3")
    window.row_panel.go_btn.click()
    assert window.current_index == 2
    assert window.row_panel.editor.toPlainText() == "baz three"
    assert window.row_panel.jump_edit.text() == "3"
    assert not window.next_action.isEnabled()
    assert window.prev_action.isEnabled()

    window.prev_action.trigger()
    assert window.current_index == 1
    assert window.row_panel.jump_edit.text() == "2"
    window._go_relative(1)
    window._go_relative(1)
    assert window.current_index == 2  # stays at end

    window.row_panel.jump_edit.setText("99")
    window.row_panel.go_btn.click()
    assert window.current_index == 2
    assert window.row_panel.jump_edit.text() == "3"
    assert "between 1 and 3" in window.statusBar().currentMessage()

    window.row_panel.editor.setPlainText("dirty row")
    monkeypatch.setattr(window, "_confirm_discard", lambda: False)
    window.row_panel.jump_edit.setText("1")
    window.row_panel.go_btn.click()
    assert window.current_index == 2
    assert window.row_panel.jump_edit.text() == "3"
    assert window.row_panel.editor.toPlainText() == "dirty row"


def test_filtered_navigation_uses_scope_keys(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    _open(window, sample_db, table="verses", )
    window.filter_bar.pattern_edit.setText("foo")
    window._apply_filter()
    assert window.scope_count() == 2
    assert window.row_panel.row_counter_label.text() == "1 / 2"
    window.next_action.trigger()
    assert window.current_index == 1
    assert window.current_key == (2,)
    assert window.row_panel.editor.toPlainText() == "foo two"
    window.next_action.trigger()
    assert window.current_index == 1  # no row 3 in filtered scope


# -- filter UI -------------------------------------------------------------


def test_filter_bar_modes_and_clear(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    _open(window, sample_db, table="verses")
    bar = window.filter_bar
    assert bar.isEnabled()
    assert bar.mode_combo.count() == 3
    assert bar.column_combo.itemText(0) == "All TEXT columns"

    # Case-insensitive substring through signal wiring.
    bar.pattern_edit.setText("FOO")
    bar.case_check.setChecked(False)
    bar.apply_btn.click()
    assert window.filter_spec is not None
    assert window.filtered_keys == [(1,), (2,)]
    assert "2 of 3 rows match" in bar.summary_label.text()
    assert window.bulk_panel.match_count_label.text() == "2 of 3"
    assert window.scope_model.rowCount() == 2
    assert window.row_panel.editor.toPlainText() == "foo one"

    bar.clear_btn.click()
    assert window.filter_spec is None and window.filtered_keys is None
    assert window.scope_count() == 3
    assert bar.pattern_edit.text() == ""
    assert bar.summary_label.text() == "All rows — 3 rows."
    assert window.bulk_panel.match_count_label.text() == "all 3"
    assert window.row_panel.editor.toPlainText() == "foo one"

    # Exact mode switches the column combo to all columns and disables case sensitivity.
    bar.mode_combo.setCurrentIndex(bar.mode_combo.findData("exact"))
    assert bar.column_combo.count() == 5
    assert not bar.case_check.isEnabled()
    bar.column_combo.setCurrentIndex(bar.column_combo.findData("num"))
    bar.pattern_edit.setText("20")
    bar.apply_btn.click()
    assert window.filtered_keys == [(2,)]
    assert window.row_panel.editor.toPlainText() == "foo two"
    assert "num equals" in bar.summary_label.text()

    # Empty substring clears the active exact filter.
    bar.mode_combo.setCurrentIndex(bar.mode_combo.findData("substring"))
    assert bar.case_check.isEnabled()
    bar.pattern_edit.setText("")
    bar.apply_btn.click()
    assert window.filter_spec is None
    assert window.scope_count() == 3


def test_filter_regex_invalid_and_no_matches(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    _open(window, sample_db, table="verses")
    bar = window.filter_bar
    bar.mode_combo.setCurrentIndex(bar.mode_combo.findData("regex"))
    bar.pattern_edit.setText(r"^foo \w+$")
    bar.apply_btn.click()
    assert window.filtered_keys == [(1,), (2,)]
    assert "matches regex" in bar.summary_label.text()
    bar.clear_btn.click()

    calls: list[tuple[str, str]] = []

    def warning(*args, **kwargs):
        calls.append((args[1], args[2]))
        return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(QMessageBox, "warning", staticmethod(warning))
    bar.pattern_edit.setText("(")
    bar.apply_btn.click()
    assert calls and calls[0][0] == "Invalid filter"
    assert window.filter_spec is None
    assert window.scope_count() == 3

    bar.mode_combo.setCurrentIndex(bar.mode_combo.findData("substring"))
    bar.pattern_edit.setText("no such text")
    bar.apply_btn.click()
    assert window.filter_spec is not None and window.scope_count() == 0
    assert window.current_row is None
    assert window.row_panel.editor.isReadOnly()
    assert window.row_panel.editor.placeholderText() == "No rows match the current filter."
    assert window.row_panel.row_counter_label.text() == "0 / 0"
    assert window.row_panel.dirty_label.text() == "No row selected"
    assert "0 of 3 rows match" in bar.summary_label.text()
    assert not window.save_action.isEnabled()
    assert not window.next_action.isEnabled() and not window.prev_action.isEnabled()


def test_filter_apply_respects_discard_guard(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    _open(window, sample_db, table="verses")
    window.row_panel.editor.setPlainText("dirty")
    window.filter_bar.pattern_edit.setText("three")
    monkeypatch.setattr(window, "_confirm_discard", lambda: False)
    window.filter_bar.apply_btn.click()
    assert window.filter_spec is None
    assert window.scope_count() == 3
    assert window.row_panel.editor.toPlainText() == "dirty"

    window._discard_current_edit()
    monkeypatch.setattr(window, "_confirm_discard", lambda: True)
    window.filter_bar.apply_btn.click()
    assert window.filter_spec is not None and window.scope_count() == 1
    assert window.row_panel.editor.toPlainText() == "baz three"


# -- columns, metadata, schema edge cases ----------------------------------


def test_metadata_chips_and_column_chooser(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    _open(window, sample_db, table="verses")
    panel = window.row_panel
    assert panel.editor_column_combo.count() == 2
    assert window.current_column == "text"
    chips = [chip for chip in panel.metadata_container.findChildren(QPushButton) if chip.objectName().startswith("metaChip")]
    assert len(chips) == 5
    editable_chips = {chip.text().split("  ·  ")[0]: chip for chip in chips if chip.objectName() == "metaChipEditable"}
    assert set(editable_chips) == {"text", "note"}
    assert editable_chips["text"].property("active") is True
    read_only_chips = {chip.text().split("  ·  ")[0]: chip for chip in chips if chip.objectName() == "metaChipReadonly"}
    assert set(read_only_chips) == {"id", "num", "data"}

    editable_chips["note"].click()
    assert window.current_column == "note"
    assert panel.editor.toPlainText() == "first"
    assert panel.editor_column_combo.currentData() == "note"
    assert window.dock.columns_list.currentItem().data(Qt.ItemDataRole.UserRole) == "note"
    assert "5 chars · 1 lines" in panel.editor_info_label.text()

    panel.editor.setPlainText("edited note")
    monkeypatch.setattr(window, "_confirm_discard", lambda: False)
    panel.editor_column_combo.setCurrentIndex(panel.editor_column_combo.findData("text"))
    assert window.current_column == "note"
    assert panel.editor_column_combo.currentData() == "note"
    assert panel.editor.toPlainText() == "edited note"

    window._discard_current_edit()
    monkeypatch.setattr(window, "_confirm_discard", lambda: True)
    panel.editor_column_combo.setCurrentIndex(panel.editor_column_combo.findData("text"))
    assert window.current_column == "text"
    assert panel.editor.toPlainText() == "foo one"

    note_item = next(
        window.dock.columns_list.item(i)
        for i in range(window.dock.columns_list.count())
        if window.dock.columns_list.item(i).data(Qt.ItemDataRole.UserRole) == "note"
    )
    window.dock.columns_list.itemClicked.emit(note_item)
    assert window.current_column == "note"

    num_item = next(
        window.dock.columns_list.item(i)
        for i in range(window.dock.columns_list.count())
        if window.dock.columns_list.item(i).data(Qt.ItemDataRole.UserRole) == "num"
    )
    window.dock.columns_list.setCurrentItem(num_item)
    window.dock.columns_list.itemClicked.emit(num_item)
    assert window.current_column == "note"
    assert "read-only metadata" in window.statusBar().currentMessage()
    assert window.row_panel.editor.toPlainText() == "first"
    assert window.dock.columns_list.currentItem().data(Qt.ItemDataRole.UserRole) == "note"


def test_generated_and_no_text_column_tables(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    _open(window, sample_db)
    conn = sqlite3.connect(sample_db)
    try:
        conn.execute("CREATE TABLE numbersonly(id INTEGER PRIMARY KEY, n INTEGER)")
        conn.execute("INSERT INTO numbersonly(id, n) VALUES (1, 10)")
        conn.commit()
    finally:
        conn.close()
    # The window's session sees the new table after reopening.
    assert window.open_database(sample_db)
    _select_table(window, "computed")
    assert window.table_info is not None
    assert window.table_info.editable_columns == ("text",)
    assert window.table_info.column("upper_text").read_only_reason == "generated"
    assert window.row_panel.editor.toPlainText() == "hello"
    column_texts = [
        window.dock.columns_list.item(i).text() for i in range(window.dock.columns_list.count())
    ]
    assert any("upper_text" in text and "generated" in text for text in column_texts)
    assert any("text" in text and "editable TEXT" in text for text in column_texts)

    _select_table(window, "numbersonly")
    assert window.table_info.editable_columns == ()
    assert window.current_row == (1, 10)
    assert window.row_panel.editor.isReadOnly()
    assert window.row_panel.editor.placeholderText() == "This table has no editable TEXT columns."
    assert window.row_panel.dirty_label.text() == "No editable TEXT column"
    assert window.row_panel.editor_column_combo.count() == 1
    assert window.row_panel.editor_column_combo.currentData() is None
    assert not window.save_action.isEnabled() and not window.revert_action.isEnabled()
    assert not window.bulk_panel.find_edit.isEnabled()
    assert not window.bulk_panel.preview_bulk_btn.isEnabled()
    assert window.bulk_panel.export_all_btn.isEnabled()
    assert window.bulk_panel.import_key_combo.count() == 2
    assert window.bulk_panel.preview_import_btn.isEnabled()
    assert window.filter_bar.isEnabled()
    # Substring filter has no TEXT columns to scan, so nothing matches.
    window.filter_bar.pattern_edit.setText("x")
    window.filter_bar.apply_btn.click()
    assert window.scope_count() == 0
    assert window.row_panel.editor.placeholderText() == "This table has no editable TEXT columns."


def test_without_rowid_key_edit_and_save_updates_locator(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    _open(window, sample_db, table="settings")
    assert window.table_info is not None
    assert window.table_info.locator_columns == ("key",)
    assert window.table_info.uses_rowid is False
    assert window.current_column == "key"
    assert window.row_panel.editor.toPlainText() == "alpha"

    window.row_panel.editor_column_combo.setCurrentIndex(window.row_panel.editor_column_combo.findData("value"))
    assert window.current_column == "value"
    assert window.row_panel.editor.toPlainText() == "one"
    window.row_panel.editor.setPlainText("ONE")
    assert window._save_current_cell()
    conn = sqlite3.connect(sample_db)
    try:
        assert conn.execute("SELECT value FROM settings WHERE key = 'alpha'").fetchone()[0] == "ONE"
    finally:
        conn.close()
    assert window.current_key == ("alpha",)
    assert window.row_panel.editor.toPlainText() == "ONE"

    window.row_panel.editor_column_combo.setCurrentIndex(window.row_panel.editor_column_combo.findData("key"))
    assert window.current_column == "key"
    window.row_panel.editor.setPlainText("omega")
    assert window._save_current_cell()
    conn = sqlite3.connect(sample_db)
    try:
        rows = conn.execute("SELECT key, value FROM settings ORDER BY key").fetchall()
    finally:
        conn.close()
    assert rows == [("beta", "two"), ("omega", "ONE")]
    assert window.current_key == ("omega",)
    assert window.scope_count() == 2
    assert window.dock.current_table() == "settings"


# -- bulk replace UI -------------------------------------------------------


def test_bulk_tab_placeholder_and_auto_preview_timer(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    _open(window, sample_db, table="verses")
    assert window.right_stack.currentIndex() == 0
    window.tabs.setCurrentIndex(1)
    assert window.right_stack.currentIndex() == 1
    assert window.preview_panel.summary_label.text() == "Enter find text to preview replacements."
    assert not window.bulk_panel.apply_bulk_btn.isEnabled()

    window.bulk_panel.find_edit.setText("foo")
    window.bulk_panel.replace_edit.setText("FOO")
    assert window._bulk_preview_timer.isActive()
    assert window.preview_panel.summary_label.text() == "Previewing changes…"
    assert not window.bulk_panel.apply_bulk_btn.isEnabled()
    QTest.qWait(360)
    assert window._bulk_replace_valid
    assert window.preview_panel.preview_model.rowCount() == 2
    assert window.bulk_panel.apply_bulk_btn.isEnabled()
    model = window.preview_panel.preview_model
    assert model.data(model.index(0, 0)) == "Row 1"
    assert model.data(model.index(0, 1)) == "text"
    assert model.data(model.index(0, 2)) == "foo one"
    assert model.data(model.index(0, 3)) == "FOO one"

    window.tabs.setCurrentIndex(0)
    assert window.right_stack.currentIndex() == 0
    window.tabs.setCurrentIndex(1)
    assert window._bulk_replace_valid
    assert window.preview_panel.preview_model.rowCount() == 2


def test_bulk_apply_updates_database_and_refreshes_scope(
    window: MainWindow, sample_db: Path, monkeypatch
) -> None:
    _open(window, sample_db, table="verses")
    window.tabs.setCurrentIndex(1)
    window.bulk_panel.find_edit.setText("foo")
    window.bulk_panel.replace_edit.setText("FOO")
    window.bulk_panel.preview_bulk_btn.click()
    assert window._bulk_replace_valid
    assert window.preview_panel.preview_model.rowCount() == 2
    backups_before = list(sample_db.parent.glob("sample.db.bak.*"))
    _yes_question(monkeypatch)
    window.bulk_panel.apply_bulk_btn.click()

    conn = sqlite3.connect(sample_db)
    try:
        texts = [row[0] for row in conn.execute("SELECT text FROM verses ORDER BY id")]
    finally:
        conn.close()
    assert texts == ["FOO one", "FOO two", "baz three"]
    assert len(list(sample_db.parent.glob("sample.db.bak.*"))) == len(backups_before) + 1
    assert window._bulk_changes == []
    assert not window.bulk_panel.apply_bulk_btn.isEnabled()
    assert window.preview_panel.preview_model.rowCount() == 0
    assert "No changes" in window.preview_panel.summary_label.text()


def test_bulk_apply_confirmed_no_writes_nothing(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    _open(window, sample_db, table="verses")
    window.tabs.setCurrentIndex(1)
    window.bulk_panel.find_edit.setText("foo")
    window.bulk_panel.replace_edit.setText("FOO")
    window.bulk_panel.preview_bulk_btn.click()
    backups_before = list(sample_db.parent.glob("sample.db.bak.*"))
    monkeypatch.setattr(
        QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.No)
    )
    window.bulk_panel.apply_bulk_btn.click()
    assert list(sample_db.parent.glob("sample.db.bak.*")) == backups_before
    conn = sqlite3.connect(sample_db)
    try:
        assert conn.execute("SELECT text FROM verses WHERE id = 1").fetchone()[0] == "foo one"
    finally:
        conn.close()
    assert window._bulk_replace_valid


def test_bulk_preview_errors_and_backup_failure(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    _open(window, sample_db, table="verses")
    window.tabs.setCurrentIndex(1)
    warnings: list[tuple[str, str]] = []
    criticals: list[tuple[str, str]] = []

    def warning(*args, **kwargs):
        warnings.append((args[1], args[2]))
        return QMessageBox.StandardButton.Ok

    def critical(*args, **kwargs):
        criticals.append((args[1], args[2]))
        return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(QMessageBox, "warning", staticmethod(warning))
    monkeypatch.setattr(QMessageBox, "critical", staticmethod(critical))

    window.bulk_panel.find_edit.setText("foo")
    window.bulk_panel.replace_edit.setText("bar")
    window.bulk_panel.replace_mode_combo.setCurrentIndex(
        window.bulk_panel.replace_mode_combo.findData("regex")
    )
    window.bulk_panel.find_edit.setText("(")
    window.bulk_panel.preview_bulk_btn.click()
    assert warnings and warnings[-1][0] == "Invalid search pattern"
    assert not window._bulk_replace_valid
    assert window.preview_panel.summary_label.text() == "Invalid find/replace pattern."

    warnings.clear()
    window.bulk_panel.find_edit.setText("(foo)")
    window.bulk_panel.replace_edit.setText(r"\2")
    window.bulk_panel.preview_bulk_btn.click()
    assert warnings and warnings[-1][0] == "Invalid replacement"
    assert not window._bulk_replace_valid

    window.bulk_panel.find_edit.setText("foo")
    window.bulk_panel.replace_edit.setText("FOO")
    window.bulk_panel.replace_mode_combo.setCurrentIndex(
        window.bulk_panel.replace_mode_combo.findData("literal")
    )
    window.bulk_panel.preview_bulk_btn.click()
    assert window._bulk_replace_valid

    def fail_backup():
        raise RuntimeError("disk full")

    monkeypatch.setattr(window.session, "create_backup", fail_backup)
    _yes_question(monkeypatch)
    window.bulk_panel.apply_bulk_btn.click()
    assert criticals and criticals[-1][0] == "Backup failed"
    conn = sqlite3.connect(sample_db)
    try:
        assert conn.execute("SELECT text FROM verses WHERE id = 1").fetchone()[0] == "foo one"
    finally:
        conn.close()


def test_bulk_filtered_scope_and_match_activation(window: MainWindow, sample_db: Path, monkeypatch) -> None:
    _open(window, sample_db, table="verses")
    window.filter_bar.pattern_edit.setText("three")
    window._apply_filter()
    assert window.scope_count() == 1
    window.tabs.setCurrentIndex(1)
    assert window.bulk_panel.match_list_view.model().rowCount() == 1
    match_model = window.bulk_panel.match_list_view.model()
    match_index = match_model.index(0, 0)
    assert "rowid=3" in match_model.data(match_index)
    assert "baz three" in match_model.data(match_index)

    # Double-clicking a match opens it in Row Edit via the wired signal.
    window.bulk_panel.match_list_view.doubleClicked.emit(match_index)
    assert window.tabs.currentIndex() == 0
    assert window.current_key == (3,)
    assert window.row_panel.editor.toPlainText() == "baz three"

    window.tabs.setCurrentIndex(1)
    window.bulk_panel.find_edit.setText("three")
    window.bulk_panel.replace_edit.setText("3")
    window.bulk_panel.preview_bulk_btn.click()
    assert window._bulk_replace_valid
    assert window.preview_panel.preview_model.rowCount() == 1
    assert window.preview_panel.preview_model.data(window.preview_panel.preview_model.index(0, 0)) == "Match 1 · rowid=3"

    _yes_question(monkeypatch)
    window.bulk_panel.apply_bulk_btn.click()
    conn = sqlite3.connect(sample_db)
    try:
        assert conn.execute("SELECT text FROM verses WHERE id = 3").fetchone()[0] == "baz 3"
    finally:
        conn.close()
    assert window.filter_spec is not None
    assert window.scope_count() == 0
    assert window.row_panel.editor.placeholderText() == "No rows match the current filter."


# -- import UI -------------------------------------------------------------


def _set_open_dialog(monkeypatch, path: Path) -> None:
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(path), ""))
    )


def test_import_preview_cancel_and_key_change(window: MainWindow, sample_db: Path, tmp_path: Path, monkeypatch) -> None:
    _open(window, sample_db, table="verses")
    imp = tmp_path / "imp.csv"
    imp.write_text("id,text,note,num\n3,NEW THREE,changed,33\n4,four,inserted,44\n", encoding="utf-8")
    _set_open_dialog(monkeypatch, imp)
    assert window.bulk_panel.set_import_key("id")
    window.bulk_panel.preview_import_btn.click()

    plan = window._pending_import
    assert plan is not None
    assert window.tabs.currentIndex() == 1 and window.right_stack.currentIndex() == 1
    assert not window.preview_panel.import_actions.isHidden()
    assert window.preview_panel.apply_import_btn.isEnabled()
    assert window.preview_panel.cancel_import_btn.isEnabled()
    assert window.preview_panel.import_action_label.text() == "imp.csv · match key: id"
    assert window.preview_panel.summary_label.text() == "1 insert · 1 update · 7 changed cells"
    assert window.preview_panel.preview_model.rowCount() == 7
    assert not window.bulk_panel.apply_bulk_btn.isEnabled()

    # Editing replacement inputs cancels a pending import and returns to replace preview.
    window.bulk_panel.find_edit.setText("x")
    assert window._pending_import is None
    assert window.preview_panel.import_actions.isHidden()
    assert not window._bulk_replace_valid
    assert window.preview_panel.summary_label.text() == "Previewing changes…"

    window.bulk_panel.find_edit.clear()
    window.tabs.setCurrentIndex(0)
    window.bulk_panel.preview_import_btn.click()
    assert window._pending_import is not None
    window.bulk_panel.set_import_key("note")
    assert window._pending_import is None
    assert window.preview_panel.import_actions.isHidden()
    assert window.tabs.currentIndex() == 1
    assert window.preview_panel.summary_label.text() == "Enter find text to preview replacements."


def test_import_cancel_button_and_no_changes(window: MainWindow, sample_db: Path, tmp_path: Path, monkeypatch) -> None:
    _open(window, sample_db, table="verses")
    no_change = tmp_path / "same.csv"
    no_change.write_text("id,text,note,num\n1,foo one,first,10\n", encoding="utf-8")
    _set_open_dialog(monkeypatch, no_change)
    assert window.bulk_panel.set_import_key("id")
    window.bulk_panel.preview_import_btn.click()
    plan = window._pending_import
    assert plan is not None and not plan.has_changes()
    assert not window.preview_panel.apply_import_btn.isEnabled()
    assert window.preview_panel.cancel_import_btn.isEnabled()
    assert window.preview_panel.summary_label.text() == "No changes — the file matches the table."

    window.preview_panel.cancel_import_btn.click()
    assert window._pending_import is None
    assert window.preview_panel.import_actions.isHidden()
    assert window.preview_panel.summary_label.text() == "Enter find text to preview replacements."


def test_import_apply_updates_inserts_and_refreshes_keys(
    window: MainWindow, sample_db: Path, tmp_path: Path, monkeypatch
) -> None:
    _open(window, sample_db, table="verses")
    imp = tmp_path / "imp.csv"
    imp.write_text("id,text,note,num\n3,NEW THREE,changed,33\n4,four,inserted,44\n", encoding="utf-8")
    _set_open_dialog(monkeypatch, imp)
    assert window.bulk_panel.set_import_key("id")
    window.bulk_panel.preview_import_btn.click()
    backups_before = list(sample_db.parent.glob("sample.db.bak.*"))
    _yes_question(monkeypatch)
    window.preview_panel.apply_import_btn.click()

    conn = sqlite3.connect(sample_db)
    try:
        rows = conn.execute("SELECT id, text, note, num FROM verses ORDER BY id").fetchall()
    finally:
        conn.close()
    assert rows[2] == (3, "NEW THREE", "changed", 33)
    assert rows[3] == (4, "four", "inserted", 44)
    assert window._pending_import is None
    assert len(list(sample_db.parent.glob("sample.db.bak.*"))) == len(backups_before) + 1
    assert window.scope_count() == 4  # newly inserted row now in the scope
    assert window.row_panel.row_counter_label.text() in ("1 / 4", "2 / 4", "3 / 4", "4 / 4")
    assert "Import committed" in window.statusBar().currentMessage() or window.statusBar().currentMessage() != ""


def test_import_validation_error_leaves_state_untouched(
    window: MainWindow, sample_db: Path, tmp_path: Path, monkeypatch
) -> None:
    _open(window, sample_db, table="verses")
    bad = tmp_path / "bad.csv"
    bad.write_text("id,bogus\n4,x\n", encoding="utf-8")
    _set_open_dialog(monkeypatch, bad)
    calls: list[tuple[str, str]] = []

    def critical(*args, **kwargs):
        calls.append((args[1], args[2]))
        return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(QMessageBox, "critical", staticmethod(critical))
    window.bulk_panel.preview_import_btn.click()
    assert calls and calls[0][0] == "Import preview failed"
    assert "Unknown column 'bogus'" in calls[0][1]
    assert window._pending_import is None
    assert window.tabs.currentIndex() == 0
    assert window.right_stack.currentIndex() == 0
    assert window.preview_panel.import_actions.isHidden()
    assert window.table_info is not None and window.table_info.name == "verses"


def test_import_apply_confirmed_no_writes_nothing(
    window: MainWindow, sample_db: Path, tmp_path: Path, monkeypatch
) -> None:
    _open(window, sample_db, table="verses")
    imp = tmp_path / "imp.csv"
    imp.write_text("id,text,note,num\n3,NEW THREE,changed,33\n4,four,inserted,44\n", encoding="utf-8")
    _set_open_dialog(monkeypatch, imp)
    window.bulk_panel.set_import_key("id")
    window.bulk_panel.preview_import_btn.click()
    backups_before = list(sample_db.parent.glob("sample.db.bak.*"))
    monkeypatch.setattr(
        QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.No)
    )
    window.preview_panel.apply_import_btn.click()
    assert window._pending_import is not None
    assert list(sample_db.parent.glob("sample.db.bak.*")) == backups_before
    conn = sqlite3.connect(sample_db)
    try:
        rows = conn.execute("SELECT id, text FROM verses ORDER BY id").fetchall()
    finally:
        conn.close()
    assert rows == [(1, "foo one"), (2, "foo two"), (3, "baz three")]


# -- export UI -------------------------------------------------------------


def test_export_dialog_success_and_matching_only(
    window: MainWindow, sample_db: Path, tmp_path: Path, monkeypatch
) -> None:
    _open(window, sample_db, table="settings")
    captured: list[tuple] = []

    def save_dialog(*args, **kwargs):
        captured.append(args)
        return str(tmp_path / "all.csv"), "CSV files (*.csv)"

    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(save_dialog))
    window._export_rows(False)
    assert captured and captured[0][2].endswith("sample_settings.csv")
    assert (tmp_path / "all.csv").read_text(encoding="utf-8") == "key,value\nalpha,one\nbeta,two\n"
    assert "Exported 2 row(s)" in window.statusBar().currentMessage()

    # Filter to one row, export JSONL via filter with no extension in the chosen path.
    window.filter_bar.mode_combo.setCurrentIndex(window.filter_bar.mode_combo.findData("substring"))
    window.filter_bar.pattern_edit.setText("alpha")
    window.filter_bar.column_combo.setCurrentIndex(window.filter_bar.column_combo.findData("key"))
    window._apply_filter()
    assert window.scope_count() == 1

    def save_jsonl(*args, **kwargs):
        captured.append(args)
        return str(tmp_path / "match"), "JSONL files (*.jsonl *.ndjson)"

    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(save_jsonl))
    window._export_rows(True)
    assert captured[-1][2].endswith("sample_settings_matching.csv")
    jsonl_path = tmp_path / "match.jsonl"
    assert jsonl_path.exists()
    assert jsonl_path.read_text(encoding="utf-8") == '{"key": "alpha", "value": "one"}\n'


def test_export_failure_reports_and_keeps_state(
    window: MainWindow, sample_db: Path, tmp_path: Path, monkeypatch
) -> None:
    _open(window, sample_db, table="verses")
    target = tmp_path / "verses.csv"
    calls: list[tuple[str, str]] = []

    def critical(*args, **kwargs):
        calls.append((args[1], args[2]))
        return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(QMessageBox, "critical", staticmethod(critical))
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(target), "CSV files (*.csv)"))
    )
    window._export_rows(False)
    assert calls and calls[0][0] == "Export failed"
    assert not target.exists()
    assert window.table_info is not None and window.table_info.name == "verses"


# -- view settings ---------------------------------------------------------


def test_view_settings_toggle_persist_and_reload(
    window: MainWindow, qapp, isolated_settings
) -> None:
    assert window.line_wrap_action.isChecked() is True
    assert window.row_panel.editor.lineWrapMode() == window.row_panel.editor.LineWrapMode.WidgetWidth
    assert window.mono_font_action.isChecked() is False
    assert window._font_delta == 0

    window.line_wrap_action.trigger()
    assert window.row_panel.editor.lineWrapMode() == window.row_panel.editor.LineWrapMode.NoWrap
    window.mono_font_action.trigger()
    mono_font = window.row_panel.editor.font()
    assert mono_font.family() in MONO_FAMILIES
    assert window.diff_panel.original_view.font().family() == mono_font.family()
    base_size = mono_font.pointSize()

    window.font_larger_action.trigger()
    assert window._font_delta == 1
    assert window.row_panel.editor.font().pointSize() == base_size + 1
    window.font_smaller_action.trigger()
    window.font_smaller_action.trigger()
    assert window._font_delta == -1
    assert window.row_panel.editor.font().pointSize() == base_size - 1
    window.font_reset_action.trigger()
    assert window._font_delta == 0
    assert window.row_panel.editor.font().pointSize() == base_size
    window.mono_font_action.trigger()
    assert window.row_panel.editor.font().family() in PROSE_FAMILIES

    window.mono_font_action.trigger()
    window._change_font_size(2)
    assert window.settings.value("view/line_wrap") in (False, "false")
    assert window.settings.value("view/mono_font") in (True, "true")
    assert str(window.settings.value("view/font_delta")) == "2"

    second = MainWindow(settings=QSettings(str(isolated_settings), QSettings.Format.IniFormat))
    try:
        assert second.line_wrap_action.isChecked() is False
        assert second.mono_font_action.isChecked() is True
        assert second._font_delta == 2
        assert second.row_panel.editor.font().family() in MONO_FAMILIES
        assert second.row_panel.editor.font().pointSize() == base_size + 2
    finally:
        second._dirty = False
        second.close()
        second.deleteLater()
        qapp.processEvents()


def test_show_about_reports_versions(window: MainWindow, monkeypatch) -> None:
    calls: list[tuple[str, str, str]] = []

    def about(parent, title, text):
        calls.append((title, text, ""))
        return None

    monkeypatch.setattr(QMessageBox, "about", staticmethod(about))
    window._show_about()
    assert calls and calls[0][0] == "About csvdb"
    assert "csvdb 0.1.0" in calls[0][1]
    assert "SQLite" in calls[0][1] and "PySide6" in calls[0][1]


def test_style_and_font_helpers(window: MainWindow) -> None:
    from csvdb.ui.theme import editor_font

    prose = editor_font(mono=False, delta=0)
    mono = editor_font(mono=True, delta=0)
    assert prose.pointSize() > mono.pointSize()
    assert prose.family() in PROSE_FAMILIES
    assert mono.family() in MONO_FAMILIES
    assert window.settings is not None
