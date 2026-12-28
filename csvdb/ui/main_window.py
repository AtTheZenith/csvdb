"""Main window: coordinates database state, panels, timers, and Qt actions."""

from __future__ import annotations

import os
import sqlite3
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from PySide6 import __version__ as PYSIDE_VERSION
from PySide6.QtCore import QSettings, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, ORG_NAME, __version__
from ..bulk import apply_replace_changes, compute_bulk_preview
from ..db import DatabaseSession
from ..exporting import export_rows
from ..filtering import compute_filtered_keys
from ..importing import ImportValidationError, apply_import_plan, build_import_plan, parse_import_file
from ..schema import TableInfo
from ..specs import FilterSpec, ImportPlan, PreviewChange, build_filter_spec, build_replace_spec
from ..text import detect_eol, normalize_newlines, safe_filename, value_preview
from .bulk_panel import BulkPassPanel
from .database_dock import DatabaseDock
from .diff_panel import CellDiffPanel
from .filter_bar import FilterBar
from .models import ScopeListModel
from .preview_panel import PreviewPanel
from .row_editor import RowEditorPanel
from .welcome import WelcomePage

RECENT_KEY = "recent_databases"
MAX_RECENT = 8
DIFF_DELAY_MS = 60
PREVIEW_DELAY_MS = 280


class MainWindow(QMainWindow):
    """The single-window csvdb application."""

    def __init__(self, initial_db: str | None = None, settings: QSettings | None = None) -> None:
        super().__init__()
        self.settings = settings if settings is not None else QSettings(ORG_NAME, APP_NAME)
        self._init_state()
        self._cell_diff_timer = QTimer(self)
        self._cell_diff_timer.setSingleShot(True)
        self._cell_diff_timer.setInterval(DIFF_DELAY_MS)
        self._cell_diff_timer.timeout.connect(self._update_cell_diff)
        self._bulk_preview_timer = QTimer(self)
        self._bulk_preview_timer.setSingleShot(True)
        self._bulk_preview_timer.setInterval(PREVIEW_DELAY_MS)
        self._bulk_preview_timer.timeout.connect(lambda: self._compute_bulk_preview(show_errors=False))

        self.scope_model = ScopeListModel(self)

        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self._build_central()
        self._build_dock()
        self.statusBar()
        self._load_view_settings()
        self._apply_editor_font()
        self._apply_line_wrap()
        self._refresh_recent_ui()
        self._show_welcome()
        self._update_window_title()
        self._update_actions()
        self.resize(1440, 900)
        self.setMinimumSize(1050, 680)
        if initial_db:
            QTimer.singleShot(0, lambda: self.open_database(Path(initial_db)))

    # -- state -------------------------------------------------------------

    def _init_state(self) -> None:
        self.session: DatabaseSession | None = None
        self.db_path: Path | None = None
        self.tables: list[str] = []
        self.table_info: TableInfo | None = None
        self.all_keys: list[tuple[Any, ...]] = []
        self.filtered_keys: list[tuple[Any, ...]] | None = None
        self.filter_spec: FilterSpec | None = None
        self.current_index = -1
        self.current_key: tuple[Any, ...] | None = None
        self.current_row: tuple[Any, ...] | None = None
        self.current_column: str | None = None
        self.original_editor_text = ""
        self._current_eol = "\n"
        self._cell_editable = False
        self._dirty = False
        self._updating_ui = False
        self._bulk_replace_valid = False
        self._bulk_changes: list[PreviewChange] = []
        self._bulk_changed_rows = 0
        self._pending_import: ImportPlan | None = None
        self._line_wrap = True
        self._mono_font = False
        self._font_delta = 0
        self._recent_paths: list[str] = self._read_recent()

    # -- actions, menus, toolbar ------------------------------------------

    def _build_actions(self) -> None:
        self.open_action = QAction("&Open Database...", self)
        self.open_action.setShortcut(QKeySequence.StandardKey.Open)
        self.open_action.setIconText("Open DB")
        self.open_action.triggered.connect(self._choose_open_database)

        self.save_action = QAction("&Save Cell", self)
        self.save_action.setShortcut(QKeySequence.StandardKey.Save)
        self.save_action.setIconText("Save")
        self.save_action.triggered.connect(self._save_current_cell)

        self.revert_action = QAction("&Revert Cell to DB Value", self)
        self.revert_action.setIconText("Revert")
        self.revert_action.triggered.connect(self._revert_current_cell)

        self.exit_action = QAction("E&xit", self)
        self.exit_action.setShortcut(QKeySequence("Ctrl+Q"))
        self.exit_action.triggered.connect(self.close)

        self.prev_action = QAction("◀ &Previous Row", self)
        self.prev_action.setIconText("◀ Prev")
        self.prev_action.triggered.connect(lambda: self._go_relative(-1))

        self.next_action = QAction("&Next Row ▶", self)
        self.next_action.setIconText("Next ▶")
        self.next_action.triggered.connect(lambda: self._go_relative(1))

        self.line_wrap_action = QAction("&Line Wrap", self)
        self.line_wrap_action.setCheckable(True)
        self.line_wrap_action.setIconText("Line Wrap")
        self.line_wrap_action.toggled.connect(self._on_line_wrap_toggled)

        self.mono_font_action = QAction("&Monospace Font", self)
        self.mono_font_action.setCheckable(True)
        self.mono_font_action.setIconText("Monospace")
        self.mono_font_action.setToolTip("Toggle between prose (serif, larger) and monospace (smaller) fonts")
        self.mono_font_action.toggled.connect(self._on_mono_font_toggled)

        self.font_larger_action = QAction("&Larger Font", self)
        self.font_larger_action.setIconText("A+")
        self.font_larger_action.setShortcuts([QKeySequence("Ctrl+="), QKeySequence("Ctrl++")])
        self.font_larger_action.triggered.connect(lambda: self._change_font_size(1))

        self.font_smaller_action = QAction("&Smaller Font", self)
        self.font_smaller_action.setIconText("A−")
        self.font_smaller_action.setShortcut(QKeySequence("Ctrl+-"))
        self.font_smaller_action.triggered.connect(lambda: self._change_font_size(-1))

        self.font_reset_action = QAction("Reset Font &Size", self)
        self.font_reset_action.setIconText("A0")
        self.font_reset_action.setShortcut(QKeySequence("Ctrl+0"))
        self.font_reset_action.triggered.connect(self._reset_font_size)

        self.about_action = QAction("&About csvdb", self)
        self.about_action.triggered.connect(self._show_about)

    def _build_menus(self) -> None:
        menu_bar = self.menuBar()
        file_menu = menu_bar.addMenu("&File")
        file_menu.addAction(self.open_action)
        self.recent_menu = file_menu.addMenu("Open &Recent")
        file_menu.addSeparator()
        file_menu.addAction(self.exit_action)

        edit_menu = menu_bar.addMenu("&Edit")
        edit_menu.addAction(self.save_action)
        edit_menu.addAction(self.revert_action)

        view_menu = menu_bar.addMenu("&View")
        view_menu.addAction(self.line_wrap_action)
        view_menu.addAction(self.mono_font_action)
        view_menu.addSeparator()
        view_menu.addAction(self.font_larger_action)
        view_menu.addAction(self.font_smaller_action)
        view_menu.addAction(self.font_reset_action)

        help_menu = menu_bar.addMenu("&Help")
        help_menu.addAction(self.about_action)

    def _build_toolbar(self) -> None:
        toolbar = QToolBar("Main toolbar", self)
        toolbar.setObjectName("mainToolbar")
        toolbar.setMovable(False)
        toolbar.setFloatable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        toolbar.addAction(self.open_action)
        toolbar.addSeparator()
        toolbar.addAction(self.save_action)
        toolbar.addAction(self.revert_action)
        toolbar.addSeparator()
        toolbar.addAction(self.prev_action)
        toolbar.addAction(self.next_action)
        toolbar.addSeparator()
        toolbar.addAction(self.line_wrap_action)
        toolbar.addAction(self.mono_font_action)
        toolbar.addAction(self.font_larger_action)
        toolbar.addAction(self.font_smaller_action)
        toolbar.addAction(self.font_reset_action)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, toolbar)

    # -- workspace layout --------------------------------------------------

    def _build_central(self) -> None:
        self.central_stack = QStackedWidget(self)
        self.setCentralWidget(self.central_stack)
        self.welcome_page = WelcomePage(self)
        self.workspace_page = self._build_workspace()
        self.central_stack.addWidget(self.welcome_page)
        self.central_stack.addWidget(self.workspace_page)
        self.central_stack.setCurrentWidget(self.welcome_page)
        self.welcome_page.open_requested.connect(self._choose_open_database)
        self.welcome_page.recent_activated.connect(self._open_recent_path)

    def _build_workspace(self) -> QWidget:
        page = QWidget(self)
        outer = QVBoxLayout(page)
        outer.setContentsMargins(8, 8, 8, 8)
        self.root_splitter = QSplitter(Qt.Orientation.Horizontal, page)
        self.root_splitter.setChildrenCollapsible(False)
        self.root_splitter.addWidget(self._build_left_pane())
        self.root_splitter.addWidget(self._build_right_pane())
        self.root_splitter.setStretchFactor(0, 3)
        self.root_splitter.setStretchFactor(1, 2)
        self.root_splitter.setSizes([820, 620])
        outer.addWidget(self.root_splitter)
        return page

    def _build_left_pane(self) -> QWidget:
        left = QWidget(self)
        layout = QVBoxLayout(left)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(8)

        self.filter_bar = FilterBar(left)
        layout.addWidget(self.filter_bar)

        self.tabs = QTabWidget(left)
        self.tabs.setDocumentMode(False)
        self.row_panel = RowEditorPanel(self.tabs)
        self.bulk_panel = BulkPassPanel(self.scope_model, self.tabs)
        self.tabs.addTab(self.row_panel, "Row Edit")
        self.tabs.addTab(self.bulk_panel, "Bulk Pass")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(self.tabs, 1)

        self.filter_bar.apply_requested.connect(self._apply_filter)
        self.filter_bar.clear_requested.connect(self._clear_filter)
        self.row_panel.navigate_requested.connect(self._go_relative)
        self.row_panel.jump_requested.connect(self._jump_to_row_number)
        self.row_panel.column_selected.connect(self._select_editor_column)
        self.row_panel.save_requested.connect(self._save_current_cell)
        self.row_panel.revert_requested.connect(self._revert_current_cell)
        self.row_panel.text_changed.connect(self._on_editor_text_changed)
        self.row_panel.message.connect(lambda message: self.statusBar().showMessage(message, 4000))
        self.bulk_panel.match_activated.connect(self._on_match_activated)
        self.bulk_panel.replace_inputs_changed.connect(self._on_replace_inputs_changed)
        self.bulk_panel.preview_replace_requested.connect(self._preview_bulk_changes_clicked)
        self.bulk_panel.apply_replace_requested.connect(self._apply_bulk_changes)
        self.bulk_panel.export_matching_requested.connect(lambda: self._export_rows(True))
        self.bulk_panel.export_all_requested.connect(lambda: self._export_rows(False))
        self.bulk_panel.preview_import_requested.connect(self._choose_import_file)
        self.bulk_panel.import_key_changed.connect(self._on_import_key_changed)
        return left

    def _build_right_pane(self) -> QWidget:
        right = QWidget(self)
        layout = QVBoxLayout(right)
        layout.setContentsMargins(4, 0, 0, 0)
        layout.setSpacing(0)
        self.right_stack = QStackedWidget(right)
        self.diff_panel = CellDiffPanel(self.right_stack)
        self.preview_panel = PreviewPanel(self.right_stack)
        self.right_stack.addWidget(self.diff_panel)
        self.right_stack.addWidget(self.preview_panel)
        self.right_stack.setCurrentIndex(0)
        layout.addWidget(self.right_stack)
        self.preview_panel.apply_import_requested.connect(self._apply_import)
        self.preview_panel.cancel_import_requested.connect(self._cancel_import_preview)
        return right

    def _build_dock(self) -> None:
        self.dock = DatabaseDock(self)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.dock)
        self.dock.table_selected.connect(self._on_table_selected)
        self.dock.column_clicked.connect(self._on_column_clicked)
        self.resizeDocks([self.dock], [290], Qt.Orientation.Horizontal)

    # -- view settings, fonts ----------------------------------------------

    def _load_view_settings(self) -> None:
        wrap_value = self.settings.value("view/line_wrap", True)
        if isinstance(wrap_value, str):
            self._line_wrap = wrap_value.strip().lower() in ("1", "true", "yes")
        else:
            self._line_wrap = bool(wrap_value)
        mono_value = self.settings.value("view/mono_font", False)
        if isinstance(mono_value, str):
            self._mono_font = mono_value.strip().lower() in ("1", "true", "yes")
        else:
            self._mono_font = bool(mono_value)
        try:
            self._font_delta = max(-4, min(12, int(self.settings.value("view/font_delta", 0))))
        except (TypeError, ValueError):
            self._font_delta = 0
        with QSignalBlocker(self.line_wrap_action):
            self.line_wrap_action.setChecked(self._line_wrap)
        with QSignalBlocker(self.mono_font_action):
            self.mono_font_action.setChecked(self._mono_font)

    def _on_line_wrap_toggled(self, checked: bool) -> None:
        self._line_wrap = bool(checked)
        self.settings.setValue("view/line_wrap", self._line_wrap)
        self._apply_line_wrap()

    def _apply_line_wrap(self) -> None:
        self.row_panel.set_line_wrap(self._line_wrap)

    def _on_mono_font_toggled(self, checked: bool) -> None:
        self._mono_font = bool(checked)
        self.settings.setValue("view/mono_font", self._mono_font)
        self._apply_editor_font()

    def _change_font_size(self, delta: int) -> None:
        self._font_delta = max(-4, min(12, self._font_delta + delta))
        self.settings.setValue("view/font_delta", self._font_delta)
        self._apply_editor_font()

    def _reset_font_size(self) -> None:
        self._font_delta = 0
        self.settings.setValue("view/font_delta", 0)
        self._apply_editor_font()

    def _apply_editor_font(self) -> None:
        self.row_panel.apply_font(self._mono_font, self._font_delta)
        self.diff_panel.apply_font(self._mono_font, self._font_delta)

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            "About csvdb",
            "<h3>csvdb " + __version__ + "</h3>"
            "<p>Edit any SQLite database like a CSV file, with a dedicated editor "
            "for long TEXT values, a live side-by-side diff, and transactional bulk passes.</p>"
            f"<p>Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro} · "
            f"SQLite {sqlite3.sqlite_version} · PySide6 {PYSIDE_VERSION}</p>",
        )

    # -- welcome, recent files ---------------------------------------------

    def _show_welcome(self, message: str | None = None) -> None:
        self.welcome_page.set_message(message)
        self.central_stack.setCurrentWidget(self.welcome_page)

    def _show_workspace(self) -> None:
        self.central_stack.setCurrentWidget(self.workspace_page)

    def _read_recent(self) -> list[str]:
        value = self.settings.value(RECENT_KEY, [])
        if isinstance(value, str):
            raw = [value]
        elif isinstance(value, (list, tuple)):
            raw = list(value)
        else:
            raw = []
        result: list[str] = []
        for item in raw:
            text = str(item)
            if text and text not in result:
                result.append(text)
        return result[:MAX_RECENT]

    def _add_recent(self, path_text: str) -> None:
        normalized = str(Path(path_text))
        remaining = [item for item in self._recent_paths if os.path.normcase(item) != os.path.normcase(normalized)]
        self._recent_paths = ([normalized] + remaining)[:MAX_RECENT]
        self._save_recent()

    def _remove_recent(self, path_text: str) -> None:
        filtered = [item for item in self._recent_paths if os.path.normcase(item) != os.path.normcase(str(path_text))]
        if filtered != self._recent_paths:
            self._recent_paths = filtered
            self._save_recent()

    def _clear_recent(self) -> None:
        self._recent_paths = []
        self._save_recent()

    def _save_recent(self) -> None:
        self.settings.setValue(RECENT_KEY, self._recent_paths)
        self._refresh_recent_ui()

    def _refresh_recent_ui(self) -> None:
        self._rebuild_recent_menu()
        self.welcome_page.set_recent(self._recent_paths)

    def _rebuild_recent_menu(self) -> None:
        self.recent_menu.clear()
        if not self._recent_paths:
            empty_action = self.recent_menu.addAction("No recent databases")
            empty_action.setEnabled(False)
            return
        for path_text in self._recent_paths:
            action = self.recent_menu.addAction(path_text.replace("&", "&&"))
            action.setToolTip(path_text)
            action.triggered.connect(lambda _checked=False, p=path_text: self.open_database(Path(p)))
        self.recent_menu.addSeparator()
        clear_action = self.recent_menu.addAction("Clear Recent")
        clear_action.triggered.connect(self._clear_recent)

    def _open_recent_path(self, path_text: str) -> None:
        self.open_database(Path(path_text))

    def _dialog_start_dir(self) -> str:
        value = self.settings.value("last_dir", "")
        if isinstance(value, str) and value and Path(value).is_dir():
            return value
        return ""

    def _remember_dir(self, directory: Path) -> None:
        self.settings.setValue("last_dir", str(directory))

    # -- opening and closing databases -------------------------------------

    def _choose_open_database(self) -> None:
        path_text, _selected = QFileDialog.getOpenFileName(
            self,
            "Open SQLite Database",
            self._dialog_start_dir(),
            "SQLite databases (*.db *.sqlite *.sqlite3 *.db3);;All files (*)",
        )
        if path_text:
            self.open_database(Path(path_text))

    def open_database(self, path: str | Path) -> bool:
        """Open, validate, and back up a SQLite database, then load its first table."""
        db_path = Path(path).expanduser()
        try:
            db_path = db_path.resolve()
        except OSError:
            pass
        if not db_path.exists() or not db_path.is_file():
            QMessageBox.warning(self, "Database not found", f"The database file does not exist:\n{db_path}")
            self._remove_recent(str(db_path))
            return False
        if not self._confirm_discard():
            return False

        new_session: DatabaseSession | None = None
        try:
            new_session = DatabaseSession(db_path)
            tables = new_session.list_tables()
            backup_path = new_session.create_backup()
        except Exception as exc:
            if new_session is not None:
                try:
                    new_session.close()
                except sqlite3.Error:
                    pass
            QMessageBox.critical(
                self,
                "Could not open database",
                f"The database could not be opened or backed up:\n{db_path}\n\n{exc}",
            )
            return False

        self._close_session()
        self.session = new_session
        self.db_path = db_path
        self.tables = tables
        self.dock.set_database(db_path.name, str(db_path.parent), str(db_path))
        self.dock.set_tables(tables, None)
        self._add_recent(str(db_path))
        self._remember_dir(db_path.parent)
        self._update_window_title()

        if tables:
            self.dock.select_current_table(tables[0])
            if self._load_table(tables[0]):
                self._show_workspace()
            else:
                self._show_welcome("The first table could not be loaded.")
        else:
            self.dock.set_columns(None)
            self._show_welcome("No user tables were found in this database.")
        self.statusBar().showMessage(f"Opened {db_path} · backup: {backup_path.name}", 9000)
        self._update_actions()
        return True

    def _close_session(self) -> None:
        self._teardown_table_state()
        if self.session is not None:
            try:
                self.session.close()
            except sqlite3.Error:
                pass
        self.session = None
        self.db_path = None
        self.tables = []
        self.dock.reset()
        self._update_window_title()
        self._update_actions()

    # -- table loading and teardown ----------------------------------------

    def _on_table_selected(self, name: str) -> None:
        if self._updating_ui:
            return
        if self.table_info is not None and name == self.table_info.name:
            return
        old_name = self.table_info.name if self.table_info is not None else None
        if not self._confirm_discard() or not self._load_table(name):
            self.dock.select_current_table(old_name)

    def _load_table(self, table_name: str) -> bool:
        if self.session is None:
            return False
        try:
            info = self.session.describe_table(table_name)
            if not info.locator_columns:
                raise ValueError(
                    "The table has no primary key and no accessible rowid, so rows cannot be updated safely."
                )
            keys = self.session.fetch_keys(info)
        except (sqlite3.Error, ValueError) as exc:
            QMessageBox.critical(self, "Could not load table", f"Table '{table_name}' could not be loaded.\n\n{exc}")
            return False

        self._teardown_table_state()
        self.table_info = info
        self.all_keys = keys
        self.filtered_keys = None
        self.filter_spec = None
        self.current_index = 0 if keys else -1
        self.current_column = info.editable_columns[0] if info.editable_columns else None
        self._bulk_replace_valid = False
        self._bulk_changes = []
        self._bulk_changed_rows = 0
        self._pending_import = None

        self.row_panel.set_column_choices(info, self.current_column)
        self.dock.set_columns(info)
        self.bulk_panel.set_table(info)
        self.filter_bar.set_table(info)
        self.dock.select_current_table(table_name)
        self._load_current_row()
        self.scope_model.refresh()
        self._update_filter_summary()
        self._show_workspace()
        previous = self._updating_ui
        self._updating_ui = True
        try:
            self.tabs.setCurrentIndex(0)
            self.right_stack.setCurrentIndex(0)
        finally:
            self._updating_ui = previous
        self._display_bulk_placeholder("Switch to Bulk Pass to preview replacements.")
        self._update_actions()
        self.statusBar().showMessage(f"Loaded table '{table_name}' · {len(keys):,} rows", 5000)
        return True

    def _teardown_table_state(self) -> None:
        previous = self._updating_ui
        self._updating_ui = True
        try:
            self._cell_diff_timer.stop()
            self._bulk_preview_timer.stop()
            self.table_info = None
            self.all_keys = []
            self.filtered_keys = None
            self.filter_spec = None
            self.current_index = -1
            self.current_key = None
            self.current_row = None
            self.current_column = None
            self.original_editor_text = ""
            self._current_eol = "\n"
            self._cell_editable = False
            self._dirty = False
            self._bulk_replace_valid = False
            self._bulk_changes = []
            self._bulk_changed_rows = 0
            self._pending_import = None

            self.filter_bar.set_table(None)
            self.row_panel.reset()
            self.dock.set_columns(None)
            self.bulk_panel.reset()
            self.preview_panel.show_placeholder("")
            self.diff_panel.set_message("No editable cell selected.")
            self.tabs.setCurrentIndex(0)
            self.right_stack.setCurrentIndex(0)
        finally:
            self._updating_ui = previous
        self.scope_model.refresh()
        self._update_navigation_ui()
        self._update_metadata_header()
        self._update_dirty_ui()
        self._update_cell_diff()
        self._update_window_title()
        self._update_actions()

    # -- scope and filter summaries ----------------------------------------

    def scope_keys(self) -> list[tuple[Any, ...]]:
        """Keys in the current scope: filter matches when active, otherwise all rows."""
        if self.table_info is None:
            return []
        if self.filter_spec is not None and self.filtered_keys is not None:
            return self.filtered_keys
        return self.all_keys

    def scope_count(self) -> int:
        return len(self.scope_keys())

    def describe_scope_row(self, key: tuple[Any, ...]) -> str:
        """One-line descriptor for the bulk match list."""
        info = self.table_info
        session = self.session
        if info is None or session is None:
            return ""
        key_text = info.key_descriptor(key)
        try:
            row = session.fetch_row(info, key)
        except sqlite3.Error:
            row = None
        if row is None:
            return f"{key_text}  ·  (row unavailable)"
        snippet = ""
        for column, value in zip(info.columns, row):
            if column.editable and isinstance(value, str) and value.strip():
                snippet = value_preview(value, 96)
                break
        if not snippet:
            for _column, value in zip(info.columns, row):
                if value is None:
                    continue
                if isinstance(value, str) and not value.strip():
                    continue
                snippet = value_preview(value, 64)
                break
        return f"{key_text}  ·  {snippet}" if snippet else key_text

    def _update_filter_summary(self) -> None:
        info = self.table_info
        if info is None:
            self.filter_bar.set_summary("No table loaded.")
            self.bulk_panel.set_match_count("")
            return
        total = len(self.all_keys)
        if self.filter_spec is None:
            suffix = "" if total == 1 else "s"
            self.filter_bar.set_summary(f"All rows — {total:,} row{suffix}.")
            self.bulk_panel.set_match_count(f"all {total:,}")
        else:
            matches = len(self.filtered_keys or [])
            self.filter_bar.set_summary(f"{matches:,} of {total:,} rows match · {self.filter_spec.describe(info)}")
            self.bulk_panel.set_match_count(f"{matches:,} of {total:,}")

    # -- row navigation ----------------------------------------------------

    def _update_navigation_ui(self) -> None:
        self.row_panel.set_navigation(self.current_index, self.scope_count())

    def _go_relative(self, delta: int) -> None:
        keys = self.scope_keys()
        if not keys or self.current_index < 0:
            return
        target = self.current_index + delta
        if target < 0 or target >= len(keys):
            return
        self._go_to_key(keys[target])

    def _jump_to_row_number(self, target: int) -> None:
        keys = self.scope_keys()
        if target < 1 or target > len(keys):
            self.statusBar().showMessage(f"Row must be between 1 and {len(keys)}.", 4000)
            self.row_panel.sync_jump_text()
            return
        self._go_to_key(keys[target - 1])

    def _go_to_key(self, key: tuple[Any, ...]) -> None:
        keys = self.scope_keys()
        try:
            target = keys.index(key)
        except ValueError:
            self.row_panel.sync_jump_text()
            return
        if target == self.current_index:
            self.row_panel.sync_jump_text()
            return
        if not self._confirm_discard():
            self.row_panel.sync_jump_text()
            return
        keys_now = self.scope_keys()
        try:
            target = keys_now.index(key)
        except ValueError:
            self.row_panel.sync_jump_text()
            return
        self.current_index = target
        self._load_current_row()

    # -- window title, dirty state, action enablement ----------------------

    def _update_window_title(self) -> None:
        if self.db_path is None:
            self.setWindowTitle(APP_NAME)
        else:
            marker = "● " if self._dirty else ""
            self.setWindowTitle(f"{marker}{self.db_path} — {APP_NAME}")

    def _update_dirty_ui(self) -> None:
        self._dirty = bool(
            self._cell_editable
            and self.current_row is not None
            and self.row_panel.editor_text() != self.original_editor_text
        )
        if self.current_row is None:
            text, color = "No row selected", "#8a93a6"
        elif self.current_column is None:
            text, color = "No editable TEXT column", "#8a93a6"
        elif not self._cell_editable:
            text, color = "Read-only value (BLOB)", "#ffcf7a"
        elif self._dirty:
            text, color = "● Unsaved changes", "#ffb454"
        else:
            text, color = "Saved to DB", "#7dd3a8"
        self.row_panel.set_dirty_state(text, color)
        self.tabs.setTabText(0, "Row Edit ●" if self._dirty else "Row Edit")
        self._update_window_title()
        self._update_actions()

    def _update_actions(self) -> None:
        info = self.table_info
        has_table = info is not None and self.session is not None
        count = self.scope_count()
        has_row = has_table and self.current_row is not None and 0 <= self.current_index < count
        editable_cell = has_row and self.current_column is not None and self._cell_editable
        has_text_columns = bool(info is not None and info.editable_columns)

        self.save_action.setEnabled(editable_cell and self._dirty)
        self.revert_action.setEnabled(editable_cell)
        self.prev_action.setEnabled(has_row and self.current_index > 0)
        self.next_action.setEnabled(has_row and self.current_index < count - 1)
        self.row_panel.set_action_states(
            can_save=editable_cell and self._dirty,
            can_revert=editable_cell,
            can_prev=has_row and self.current_index > 0,
            can_next=has_row and self.current_index < count - 1,
            can_jump=has_row,
            column_enabled=has_table and has_text_columns and has_row,
            editor_read_only=not editable_cell,
        )
        self.filter_bar.setEnabled(has_table)
        self.bulk_panel.set_control_states(
            has_table=has_table,
            has_text_columns=has_text_columns,
            has_writable_columns=has_table and self.bulk_panel.has_import_keys(),
            apply_replace_enabled=has_text_columns
            and self._bulk_replace_valid
            and bool(self._bulk_changes)
            and self._pending_import is None,
        )

    # -- loading the current row and cell ----------------------------------

    def _load_current_row(self) -> None:
        previous = self._updating_ui
        self._updating_ui = True
        error_message: str | None = None
        try:
            self._cell_diff_timer.stop()
            info = self.table_info
            session = self.session
            keys = self.scope_keys()
            count = len(keys)
            self._dirty = False
            if info is None or session is None:
                self.current_index = -1
                self.current_key = None
                self.current_row = None
                self.current_column = None
            else:
                if count == 0:
                    self.current_index = -1
                    self.current_key = None
                    self.current_row = None
                else:
                    if self.current_index < 0 or self.current_index >= count:
                        self.current_index = min(max(self.current_index, 0), count - 1)
                    key = keys[self.current_index]
                    try:
                        row = session.fetch_row(info, key)
                    except sqlite3.Error as exc:
                        row = None
                        error_message = f"Could not read the current row.\n\n{exc}"
                    if row is None:
                        self.current_index = -1
                        self.current_key = None
                        self.current_row = None
                        if error_message is None:
                            error_message = (
                                "The selected row could not be found. The database may have changed externally; "
                                "reselect the table to reload it."
                            )
                    else:
                        self.current_key = key
                        self.current_row = row
                if self.current_column not in info.editable_columns:
                    self.current_column = info.editable_columns[0] if info.editable_columns else None
            self._update_navigation_ui()
            self._sync_column_selection()
            self._show_cell_for_column()
            self._update_metadata_header()
        finally:
            self._updating_ui = previous
        self._refresh_cell_ui()
        self._update_actions()
        if error_message:
            QMessageBox.warning(self, "Row unavailable", error_message)

    def _sync_column_selection(self) -> None:
        info = self.table_info
        if info is not None and self.current_column not in info.editable_columns:
            self.current_column = info.editable_columns[0] if info.editable_columns else None
        self.row_panel.set_current_column(self.current_column)
        self.dock.set_current_column(self.current_column)

    def _show_cell_for_column(self) -> None:
        previous = self._updating_ui
        self._updating_ui = True
        try:
            self._cell_diff_timer.stop()
            info = self.table_info
            row = self.current_row
            self.original_editor_text = ""
            self._current_eol = "\n"
            self._cell_editable = False
            if info is None:
                self.row_panel.show_placeholder("Open a database and select a row to edit its text.")
                self.row_panel.set_info_text("No table loaded.")
                return
            if row is None or self.current_column is None:
                if not info.editable_columns:
                    placeholder = "This table has no editable TEXT columns."
                elif self.filter_spec is not None:
                    placeholder = "No rows match the current filter."
                else:
                    placeholder = "This table has no rows."
                self.row_panel.show_placeholder(placeholder)
                self.row_panel.set_info_text("No editable cell selected.")
                return
            column_index = info.column_index(self.current_column)
            value = row[column_index]
            if isinstance(value, (bytes, bytearray, memoryview)):
                self.row_panel.show_placeholder("BLOB value — not editable.")
                self.row_panel.set_info_text(f"BLOB value · {len(value)} bytes · read-only")
                return
            raw = "" if value is None else (value if isinstance(value, str) else str(value))
            self._current_eol = detect_eol(raw)
            normalized = normalize_newlines(raw)
            self.original_editor_text = normalized
            self._cell_editable = True
            self.row_panel.show_text(normalized)
        finally:
            self._updating_ui = previous

    def _refresh_cell_ui(self) -> None:
        self._update_editor_info()
        self._update_dirty_ui()
        self._update_cell_diff()

    def _update_editor_info(self) -> None:
        if not self._cell_editable:
            return
        text = self.row_panel.editor_text()
        chars = len(text)
        lines = text.count("\n") + 1
        eol_label = {"\n": "LF", "\r\n": "CRLF", "\r": "CR"}.get(self._current_eol, "LF")
        self.row_panel.set_info_text(f"{chars:,} chars · {lines:,} lines · newline: {eol_label}")

    def _update_metadata_header(self) -> None:
        self.row_panel.set_metadata(
            self.table_info, self.current_row, self.current_column, self.filter_spec is not None
        )

    # -- editor events, save, revert ---------------------------------------

    def _on_editor_text_changed(self) -> None:
        if self._updating_ui:
            return
        self._update_editor_info()
        self._update_dirty_ui()
        self._cell_diff_timer.start()

    def _select_editor_column(self, name: str) -> None:
        info = self.table_info
        if info is None or name == self.current_column:
            return
        if name not in info.editable_columns:
            self._sync_column_selection()
            return
        if not self._confirm_discard():
            self._sync_column_selection()
            return
        info = self.table_info
        if info is None or name not in info.editable_columns:
            self._sync_column_selection()
            return
        self.current_column = name
        self._show_cell_for_column()
        self._sync_column_selection()
        self._update_metadata_header()
        self._refresh_cell_ui()
        self._update_actions()

    def _on_column_clicked(self, name: str) -> None:
        info = self.table_info
        if info is None:
            return
        try:
            column = info.column(name)
        except KeyError:
            self.dock.set_current_column(self.current_column)
            return
        if column.editable:
            self._select_editor_column(name)
            if name == self.current_column:
                self.dock.set_current_column(self.current_column)
                self.row_panel.set_current_column(self.current_column)
        else:
            self.statusBar().showMessage(f"'{name}' is {column.type_label} — read-only metadata.", 4000)
            self.dock.set_current_column(self.current_column)

    def _discard_current_edit(self) -> None:
        if not self._cell_editable:
            return
        self.row_panel.set_editor_text_silent(self.original_editor_text)
        self._refresh_cell_ui()

    def _confirm_discard(self) -> bool:
        """Return True if it is safe to leave the current unsaved edit."""
        if not self._dirty:
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Unsaved changes")
        box.setText("Save your edit to the current cell?")
        info = self.table_info
        if info is not None and self.current_column is not None:
            box.setInformativeText(
                f"{info.name}.{self.current_column} has unsaved changes. Save them before continuing?"
            )
        save_button = box.addButton("Save", QMessageBox.ButtonRole.AcceptRole)
        discard_button = box.addButton("Discard", QMessageBox.ButtonRole.DestructiveRole)
        cancel_button = box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(save_button)
        box.setEscapeButton(cancel_button)
        box.exec()
        clicked = box.clickedButton()
        if clicked is save_button:
            return self._save_current_cell()
        if clicked is discard_button:
            self._discard_current_edit()
            return True
        return False

    def _save_current_cell(self) -> bool:
        if not self._dirty:
            return True
        info = self.table_info
        session = self.session
        column_name = self.current_column
        key = self.current_key
        if info is None or session is None or column_name is None or key is None or self.current_row is None:
            return False
        if not self._cell_editable:
            return True
        editor_text = self.row_panel.editor_text()
        new_raw = editor_text if self._current_eol == "\n" else editor_text.replace("\n", self._current_eol)
        try:
            session.write_rows(info, updates=[(key, {column_name: new_raw})])
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Save failed",
                f"Could not save {info.name}.{column_name}. No changes were written.\n\n{exc}",
            )
            return False

        new_key = key
        if not info.uses_rowid and column_name in info.locator_columns:
            position = info.locator_columns.index(column_name)
            new_key = tuple(new_raw if index == position else value for index, value in enumerate(key))
        if self._pending_import is not None:
            self._pending_import = None
            self.preview_panel.hide_import_actions()
        self.statusBar().showMessage(f"Saved {info.name}.{column_name} (row {self.current_index + 1}).", 5000)
        self._refresh_data_view(preferred_keys=[new_key, key] if new_key != key else [key])
        return True

    def _revert_current_cell(self) -> None:
        info = self.table_info
        session = self.session
        key = self.current_key
        if info is None or session is None or key is None or self.current_column is None or self.current_row is None:
            return
        try:
            row = session.fetch_row(info, key)
        except sqlite3.Error as exc:
            QMessageBox.critical(self, "Revert failed", f"Could not read the database value.\n\n{exc}")
            return
        if row is None:
            QMessageBox.warning(self, "Row unavailable", "The row no longer exists in the database.")
            self._refresh_data_view(fallback_index=self.current_index)
            return
        self.current_row = row
        self._show_cell_for_column()
        self._update_metadata_header()
        self._refresh_cell_ui()
        self._update_actions()
        self.statusBar().showMessage("Reverted to the database value.", 3000)

    def _update_cell_diff(self) -> None:
        self._cell_diff_timer.stop()
        has_cell = (
            self.table_info is not None
            and self.current_row is not None
            and self.current_column is not None
            and self._cell_editable
        )
        if not has_cell:
            if self.table_info is None:
                message = "No editable cell selected."
            elif self.current_row is None:
                message = "No row selected."
            elif not self._cell_editable:
                message = "This value is not editable text."
            else:
                message = "No editable cell selected."
            self.diff_panel.set_message(message)
            return
        self.diff_panel.set_diff(self.original_editor_text, self.row_panel.editor_text())

    # -- row filtering -----------------------------------------------------

    def _apply_filter(self) -> None:
        info = self.table_info
        session = self.session
        if info is None or session is None:
            return
        mode = self.filter_bar.mode()
        pattern = self.filter_bar.pattern()
        if mode in ("substring", "regex") and pattern == "":
            self._clear_filter()
            return
        try:
            spec = build_filter_spec(mode, pattern, self.filter_bar.column(), self.filter_bar.case_sensitive())
            keys = compute_filtered_keys(session, info, spec)
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid filter", f"The filter could not be applied:\n{exc}")
            return
        except sqlite3.Error as exc:
            QMessageBox.critical(self, "Filter failed", f"Could not scan the table for matches.\n\n{exc}")
            return
        if not self._confirm_discard():
            return
        try:
            keys = compute_filtered_keys(session, info, spec)
        except sqlite3.Error as exc:
            QMessageBox.critical(self, "Filter failed", f"Could not scan the table for matches.\n\n{exc}")
            return
        self.filter_spec = spec
        self.filtered_keys = keys
        self.current_index = 0 if keys else -1
        self._bulk_replace_valid = False
        self._bulk_changes = []
        self._bulk_changed_rows = 0
        self._load_current_row()
        self.scope_model.refresh()
        self._update_filter_summary()
        self._after_scope_change_bulk()
        self._update_actions()
        self.statusBar().showMessage(f"Filter applied · {len(keys):,} matching row(s)", 5000)

    def _clear_filter(self) -> None:
        if self.table_info is None:
            return
        if self.filter_spec is None:
            self.filter_bar.reset()
            self._update_actions()
            return
        if not self._confirm_discard():
            return
        old_key = self.current_key
        old_index = self.current_index
        self.filter_spec = None
        self.filtered_keys = None
        self.filter_bar.reset()
        keys = self.all_keys
        new_index = -1
        if keys:
            if old_key is not None:
                try:
                    new_index = keys.index(old_key)
                except ValueError:
                    new_index = -1
            if new_index < 0:
                new_index = min(max(old_index, 0), len(keys) - 1)
        self.current_index = new_index
        self._bulk_replace_valid = False
        self._bulk_changes = []
        self._bulk_changed_rows = 0
        self._load_current_row()
        self.scope_model.refresh()
        self._update_filter_summary()
        self._after_scope_change_bulk()
        self._update_actions()
        self.statusBar().showMessage("Filter cleared.", 3000)

    # -- bulk replace preview and apply ------------------------------------

    def _display_bulk_placeholder(self, text: str, title: str = "Bulk preview") -> None:
        self._bulk_replace_valid = False
        self._bulk_changes = []
        self._bulk_changed_rows = 0
        self.preview_panel.show_placeholder(text, title)

    def _display_import_preview(self, plan: ImportPlan) -> None:
        self._pending_import = plan
        self._bulk_replace_valid = False
        self._bulk_changes = []
        self._bulk_changed_rows = 0
        self.preview_panel.show_import_preview(plan)
        self._update_actions()

    def _on_replace_inputs_changed(self, *_args: Any) -> None:
        if self._updating_ui or self.table_info is None:
            return
        self._bulk_preview_timer.stop()
        self._pending_import = None
        self.preview_panel.hide_import_actions()
        if self.tabs.currentIndex() == 1:
            self._display_bulk_placeholder("Previewing changes…")
            self._bulk_preview_timer.start()
        else:
            self._display_bulk_placeholder("Switch to Bulk Pass to preview replacements.")
        self._update_actions()

    def _preview_bulk_changes_clicked(self) -> None:
        if self.table_info is None:
            return
        self._bulk_preview_timer.stop()
        self._pending_import = None
        self.preview_panel.hide_import_actions()
        self.right_stack.setCurrentIndex(1)
        self._compute_bulk_preview(show_errors=True)

    def _compute_bulk_preview(self, show_errors: bool = True) -> None:
        self._bulk_preview_timer.stop()
        info = self.table_info
        session = self.session
        if self._pending_import is not None:
            self._display_import_preview(self._pending_import)
            return
        if info is None or session is None:
            self._display_bulk_placeholder("Open a table to preview bulk changes.")
            self._update_actions()
            return
        if not info.editable_columns:
            self._display_bulk_placeholder("This table has no editable TEXT columns.")
            self._update_actions()
            return
        find_text = self.bulk_panel.find_text()
        if find_text == "":
            self._display_bulk_placeholder("Enter find text to preview replacements.")
            self._update_actions()
            return
        try:
            spec = build_replace_spec(
                find_text,
                self.bulk_panel.replace_text(),
                self.bulk_panel.is_regex(),
                self.bulk_panel.case_sensitive(),
            )
        except ValueError as exc:
            self._display_bulk_placeholder("Invalid find/replace pattern.")
            self._update_actions()
            if show_errors:
                QMessageBox.warning(self, "Invalid search pattern", str(exc))
            return
        try:
            result = compute_bulk_preview(
                session,
                info,
                self.scope_keys(),
                spec,
                self.bulk_panel.target_column(),
                filtered=self.filter_spec is not None,
            )
        except ValueError as exc:
            self._display_bulk_placeholder("Invalid find/replace pattern.")
            self._update_actions()
            if show_errors:
                QMessageBox.warning(self, "Invalid replacement", str(exc))
            return
        except sqlite3.Error as exc:
            self._display_bulk_placeholder("Preview failed.")
            self._update_actions()
            if show_errors:
                QMessageBox.critical(self, "Preview failed", f"Could not read rows for the preview.\n\n{exc}")
            return

        self._bulk_changes = result.changes
        self._bulk_changed_rows = result.changed_rows
        self._bulk_replace_valid = True
        if result.changes:
            summary = (
                f"{result.changed_rows:,} row{'s' if result.changed_rows != 1 else ''} · "
                f"{result.changed_cells:,} cell{'s' if result.changed_cells != 1 else ''} would change"
            )
        else:
            summary = "No changes — nothing matches, or the replacement is identical."
        self.preview_panel.show_replace_preview(summary, result.changes)
        self._update_actions()

    def _apply_bulk_changes(self) -> None:
        info = self.table_info
        session = self.session
        if info is None or session is None or self._pending_import is not None:
            return
        if not self._bulk_replace_valid or not self._bulk_changes:
            self._compute_bulk_preview(show_errors=True)
            if not self._bulk_replace_valid or not self._bulk_changes:
                return
        changes = list(self._bulk_changes)
        changed_rows = self._bulk_changed_rows
        confirm = QMessageBox.question(
            self,
            "Apply bulk changes",
            f"Apply {len(changes):,} change(s) across {changed_rows:,} row(s) to '{info.name}'?\n\n"
            "A timestamped backup will be created before writing.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        try:
            backup_path = session.create_backup()
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Backup failed",
                f"The safety backup could not be created. No changes were written.\n\n{exc}",
            )
            return
        try:
            apply_replace_changes(session, info, changes)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Bulk update failed",
                f"The transaction was rolled back; none of this batch was saved.\n\n{exc}",
            )
            return

        self._pending_import = None
        self.preview_panel.hide_import_actions()
        self._bulk_replace_valid = False
        self._bulk_changes = []
        self._bulk_changed_rows = 0
        old_key = self.current_key
        self._refresh_data_view(preferred_keys=[old_key] if old_key is not None else [])
        self.statusBar().showMessage(
            f"Applied {len(changes):,} change(s) across {changed_rows:,} row(s). Backup: {backup_path}",
            10000,
        )

    def _refresh_data_view(
        self,
        preferred_keys: Sequence[tuple[Any, ...]] = (),
        fallback_index: int | None = None,
    ) -> None:
        """Reload keys/filter and the current row after a committed database change."""
        info = self.table_info
        session = self.session
        if info is None or session is None:
            return
        desired_index = self.current_index if fallback_index is None else fallback_index
        try:
            self.all_keys = session.fetch_keys(info)
        except sqlite3.Error as exc:
            QMessageBox.warning(
                self,
                "Could not reload rows",
                f"The change was saved, but the row list could not be reloaded.\n\n{exc}",
            )
            return
        if self.filter_spec is not None:
            try:
                self.filtered_keys = compute_filtered_keys(session, info, self.filter_spec)
            except sqlite3.Error as exc:
                QMessageBox.warning(
                    self,
                    "Filter could not be refreshed",
                    f"The active filter was cleared because it could not be recomputed after the change.\n\n{exc}",
                )
                self.filter_spec = None
                self.filtered_keys = None
                self.filter_bar.reset()
        keys = self.scope_keys()
        new_index = -1
        if keys:
            for candidate in preferred_keys:
                if candidate is None:
                    continue
                try:
                    new_index = keys.index(candidate)
                    break
                except ValueError:
                    continue
            if new_index < 0:
                new_index = min(max(desired_index, 0), len(keys) - 1)
        self.current_index = new_index
        self._bulk_replace_valid = False
        self._bulk_changes = []
        self._bulk_changed_rows = 0
        self._load_current_row()
        self.scope_model.refresh()
        self._update_filter_summary()
        if self._pending_import is not None:
            self._display_import_preview(self._pending_import)
        elif self.tabs.currentIndex() == 1:
            self._compute_bulk_preview(show_errors=False)
        else:
            self._display_bulk_placeholder("Switch to Bulk Pass to preview replacements.")
        self._update_actions()

    def _after_scope_change_bulk(self) -> None:
        if self._pending_import is not None:
            self._bulk_replace_valid = False
            self._update_actions()
            return
        if self.tabs.currentIndex() == 1:
            self._compute_bulk_preview(show_errors=True)
        else:
            self._display_bulk_placeholder("Switch to Bulk Pass to preview replacements.")
            self._update_actions()

    def _on_tab_changed(self, index: int) -> None:
        if self._updating_ui:
            return
        self.right_stack.setCurrentIndex(index)
        if self.table_info is None:
            return
        if index == 1:
            if self._pending_import is not None:
                self._display_import_preview(self._pending_import)
            else:
                self._compute_bulk_preview(show_errors=False)
        else:
            self._update_cell_diff()

    def _on_match_activated(self, index: Any) -> None:
        if not index.isValid() or self.table_info is None:
            return
        keys = self.scope_keys()
        row = index.row()
        if row < 0 or row >= len(keys):
            return
        key = keys[row]
        if not self._confirm_discard():
            return
        keys_now = self.scope_keys()
        try:
            target = keys_now.index(key)
        except ValueError:
            return
        self.current_index = target
        self._load_current_row()
        self.tabs.setCurrentIndex(0)
        self.right_stack.setCurrentIndex(0)

    # -- import: preview and apply -----------------------------------------

    def _on_import_key_changed(self, _index: int = 0) -> None:
        if self._updating_ui:
            return
        if self._pending_import is not None:
            self._cancel_import_preview()

    def _cancel_import_preview(self) -> None:
        if self._pending_import is None:
            return
        self._pending_import = None
        self.preview_panel.hide_import_actions()
        self._update_actions()
        if self.tabs.currentIndex() == 1:
            self._compute_bulk_preview(show_errors=False)
        else:
            self._display_bulk_placeholder("Switch to Bulk Pass to preview replacements.")

    def _choose_import_file(self) -> None:
        info = self.table_info
        session = self.session
        if info is None or session is None:
            return
        key_column = self.bulk_panel.import_key_column()
        if not key_column:
            QMessageBox.warning(self, "Import", "Choose a match key column first.")
            return
        path_text, _selected = QFileDialog.getOpenFileName(
            self,
            "Import rows from CSV or JSONL (preview first)",
            self._dialog_start_dir(),
            "CSV or JSONL (*.csv *.jsonl *.ndjson);;CSV files (*.csv);;JSONL files (*.jsonl *.ndjson);;All files (*)",
        )
        if not path_text:
            return
        path = Path(path_text)
        fmt = "jsonl" if path.suffix.lower() in (".jsonl", ".ndjson") else "csv"
        self._remember_dir(path.parent)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        plan: ImportPlan | None = None
        error: Exception | None = None
        try:
            records = parse_import_file(path, fmt, info)
            plan = build_import_plan(session, info, records, fmt, str(key_column), path.name)
        except (ImportValidationError, OSError, sqlite3.Error) as exc:
            error = exc
        finally:
            QApplication.restoreOverrideCursor()
        if error is not None:
            QMessageBox.critical(
                self,
                "Import preview failed",
                f"Could not prepare an import plan for:\n{path}\n\n{error}",
            )
            return
        if plan is None:
            return
        self._bulk_preview_timer.stop()
        self._pending_import = plan
        self._bulk_replace_valid = False
        self._bulk_changes = []
        self._bulk_changed_rows = 0
        self._display_import_preview(plan)
        self.tabs.setCurrentIndex(1)
        self.right_stack.setCurrentIndex(1)
        self._update_actions()
        if plan.has_changes():
            self.statusBar().showMessage(
                f"Import preview ready · {plan.insert_rows:,} insert(s), {plan.update_rows:,} update(s)", 6000
            )
        else:
            self.statusBar().showMessage("Import preview ready · no changes needed.", 6000)

    def _apply_import(self) -> None:
        plan = self._pending_import
        info = self.table_info
        session = self.session
        if plan is None or info is None or session is None or not plan.has_changes():
            return
        if not self._confirm_discard():
            return
        if self._pending_import is not plan:
            return
        confirm = QMessageBox.question(
            self,
            "Apply import",
            f"Apply the previewed import to '{info.name}'?\n\n"
            f"{plan.insert_rows:,} insert(s) · {plan.update_rows:,} update(s)\n"
            "A timestamped backup will be created before writing.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        try:
            backup_path = session.create_backup()
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Backup failed",
                f"The safety backup could not be created. No changes were written.\n\n{exc}",
            )
            return
        try:
            apply_import_plan(session, info, plan)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Import failed",
                f"The import transaction was rolled back; no import changes were saved.\n\n{exc}",
            )
            return

        old_key = self.current_key
        self._pending_import = None
        self.preview_panel.hide_import_actions()
        self._refresh_data_view(preferred_keys=[old_key] if old_key is not None else [])
        self.statusBar().showMessage(
            f"Import committed: {plan.insert_rows:,} insert(s), {plan.update_rows:,} update(s). "
            f"Backup: {backup_path}",
            10000,
        )

    # -- export ------------------------------------------------------------

    def _export_rows(self, only_matching: bool) -> None:
        info = self.table_info
        session = self.session
        if info is None or session is None:
            return
        keys = list(self.scope_keys()) if only_matching else list(self.all_keys)
        db_stem = self.db_path.stem if self.db_path is not None else "export"
        base_name = f"{safe_filename(db_stem)}_{safe_filename(info.name)}"
        if only_matching and self.filter_spec is not None:
            base_name += "_matching"
        start_dir = self._dialog_start_dir()
        default_path = str(Path(start_dir) / (base_name + ".csv")) if start_dir else base_name + ".csv"
        path_text, selected_filter = QFileDialog.getSaveFileName(
            self,
            "Export rows",
            default_path,
            "CSV files (*.csv);;JSONL files (*.jsonl *.ndjson);;All files (*)",
        )
        if not path_text:
            return
        path = Path(path_text)
        suffix = path.suffix.lower()
        if suffix in (".jsonl", ".ndjson"):
            fmt = "jsonl"
        elif suffix == ".csv":
            fmt = "csv"
        elif "JSONL" in selected_filter:
            fmt = "jsonl"
        else:
            fmt = "csv"
        if not path.suffix:
            path = path.with_suffix(".jsonl" if fmt == "jsonl" else ".csv")
        self._remember_dir(path.parent)
        try:
            count = export_rows(session, info, keys, path, fmt)
        except Exception as exc:
            QMessageBox.critical(self, "Export failed", f"Could not export the selected rows.\n\n{exc}")
            return
        self.statusBar().showMessage(f"Exported {count:,} row(s) to {path}", 9000)

    # -- shutdown ----------------------------------------------------------

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt API)
        if not self._confirm_discard():
            event.ignore()
            return
        self._cell_diff_timer.stop()
        self._bulk_preview_timer.stop()
        if self.session is not None:
            try:
                self.session.close()
            except sqlite3.Error:
                pass
            self.session = None
        event.accept()
