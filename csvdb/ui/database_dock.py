"""Database sidebar: current database info, tables list, and columns."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QDockWidget, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from ..schema import TableInfo
from .column_pills import ColumnPillsPanel
from .utils import db_icon


class DatabaseDock(QDockWidget):
    """Dock showing the open database, its tables, and the current table's columns."""

    table_selected = Signal(str)
    column_clicked = Signal(str)
    column_readonly_toggled = Signal(str)
    column_hidden_toggled = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Database", parent)
        self.setObjectName("databaseDock")
        self.setAllowedAreas(
            Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea
        )
        self.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
        )
        self._updating = False

        content = QWidget(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        db_header = QHBoxLayout()
        db_header.setContentsMargins(0, 0, 0, 0)
        db_header.setSpacing(8)
        self.db_icon_label = QLabel(content)
        self.db_icon_label.setObjectName("dbIcon")
        self.db_icon_label.setPixmap(db_icon().pixmap(24, 24))
        self.db_icon_label.setFixedSize(24, 24)
        db_header.addWidget(self.db_icon_label)
        self.db_name_label = QLabel("No database open", content)
        self.db_name_label.setObjectName("dbName")
        self.db_name_label.setWordWrap(True)
        db_header.addWidget(self.db_name_label, 1)
        layout.addLayout(db_header)

        self.db_path_label = QLabel("", content)
        self.db_path_label.setObjectName("muted")
        self.db_path_label.setWordWrap(True)
        self.db_path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.db_path_label)

        tables_title = QLabel("Tables", content)
        tables_title.setObjectName("sectionTitle")
        layout.addWidget(tables_title)
        self.tables_list = QListWidget(content)
        self.tables_list.setObjectName("tablesList")
        self.tables_list.setAlternatingRowColors(True)
        self.tables_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tables_list.currentItemChanged.connect(self._on_table_item_changed)
        layout.addWidget(self.tables_list, 1)

        columns_title = QLabel("Columns", content)
        columns_title.setObjectName("sectionTitle")
        layout.addWidget(columns_title)

        self.columns_panel = ColumnPillsPanel(content)
        layout.addWidget(self.columns_panel, 2)

        self.columns_panel.column_clicked.connect(self._on_pill_clicked)
        self.columns_panel.column_readonly_toggled.connect(self._on_pill_readonly_toggled)
        self.columns_panel.column_hidden_toggled.connect(self._on_pill_hidden_toggled)

        self.setWidget(content)

    # -- database label ----------------------------------------------------

    def set_database(self, name: str, parent_dir: str, full_path: str) -> None:
        self.db_name_label.setText(name)
        self.db_path_label.setText(parent_dir)
        self.db_path_label.setToolTip(full_path)

    def clear_database(self) -> None:
        self.db_name_label.setText("No database open")
        self.db_path_label.setText("")
        self.db_path_label.setToolTip("")

    def reset(self) -> None:
        """Clear database, tables, and columns."""
        self.clear_database()
        self.set_tables([], None)
        self.set_columns(None)

    # -- tables ------------------------------------------------------------

    def set_tables(self, tables: Sequence[str], selected: str | None = None) -> None:
        self._updating = True
        try:
            self.tables_list.clear()
            for table_name in tables:
                item = QListWidgetItem(table_name)
                item.setData(Qt.ItemDataRole.UserRole, table_name)
                self.tables_list.addItem(item)
            self._set_current_row(selected)
        finally:
            self._updating = False

    def current_table(self) -> str | None:
        item = self.tables_list.currentItem()
        if item is None:
            return None
        data = item.data(Qt.ItemDataRole.UserRole)
        return None if data is None else str(data)

    def select_current_table(self, name: str | None) -> None:
        """Change the highlighted table without emitting table_selected."""
        self._updating = True
        try:
            self._set_current_row(name)
        finally:
            self._updating = False

    def request_select(self, name: str) -> None:
        """Simulate a user table selection (emits table_selected when changed)."""
        for row in range(self.tables_list.count()):
            item = self.tables_list.item(row)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == name:
                self.tables_list.setCurrentRow(row)
                return

    def _set_current_row(self, name: str | None) -> None:
        if name is None:
            self.tables_list.setCurrentRow(-1)
            return
        for row in range(self.tables_list.count()):
            item = self.tables_list.item(row)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == name:
                self.tables_list.setCurrentRow(row)
                return
        self.tables_list.setCurrentRow(-1)

    def _on_table_item_changed(self, current: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        if self._updating or current is None:
            return
        name = current.data(Qt.ItemDataRole.UserRole)
        if name:
            self.table_selected.emit(str(name))

    # -- columns -----------------------------------------------------------

    def set_columns(
        self,
        info: TableInfo | None,
        readonly_columns: set[str] | None = None,
        hidden_columns: set[str] | None = None,
    ) -> None:
        readonly_columns = readonly_columns or set()
        hidden_columns = hidden_columns or set()
        self.columns_panel.set_columns(
            info.columns if info is not None else [],
            readonly_columns,
            hidden_columns,
        )
        self.columns_panel.set_current_column(
            self.current_selected_column()
        )

    def set_current_column(self, name: str | None) -> None:
        self.columns_panel.set_current_column(name)

    def current_selected_column(self) -> str | None:
        return self.columns_panel.current_selected_column()

    # -- signal forwarding from ColumnPillsPanel --------------------------

    def _on_pill_clicked(self, name: str) -> None:
        self.column_clicked.emit(str(name))

    def _on_pill_readonly_toggled(self, name: str) -> None:
        self.column_readonly_toggled.emit(str(name))

    def _on_pill_hidden_toggled(self, name: str) -> None:
        self.column_hidden_toggled.emit(str(name))
