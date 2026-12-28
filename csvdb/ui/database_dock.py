"""Database sidebar: current database info, tables list, and columns list."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDockWidget,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..schema import TableInfo


class DatabaseDock(QDockWidget):
    """Dock showing the open database, its tables, and the current table's columns."""

    table_selected = Signal(str)
    column_clicked = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Database", parent)
        self.setObjectName("databaseDock")
        self.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)
        self.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable | QDockWidget.DockWidgetFeature.DockWidgetFloatable
        )
        self._updating = False

        content = QWidget(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        self.db_name_label = QLabel("No database open", content)
        self.db_name_label.setObjectName("dbName")
        self.db_name_label.setWordWrap(True)
        layout.addWidget(self.db_name_label)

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
        self.columns_list = QListWidget(content)
        self.columns_list.setObjectName("columnsList")
        self.columns_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.columns_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.columns_list.itemClicked.connect(self._on_column_clicked)
        layout.addWidget(self.columns_list, 2)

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

    def set_columns(self, info: TableInfo | None) -> None:
        self.columns_list.clear()
        if info is None:
            return
        for column in info.columns:
            if column.editable:
                item = QListWidgetItem(f"{column.name}  ·  {column.type_label}  ·  editable TEXT")
                item.setForeground(QColor("#7dd3a8"))
                font = item.font()
                font.setBold(True)
                item.setFont(font)
                item.setToolTip(f"Editable TEXT column: {column.name} ({column.type_label})")
            else:
                item = QListWidgetItem(f"{column.name}  ·  {column.type_label}  ·  {column.read_only_reason}")
                item.setForeground(QColor("#8f98aa"))
                if column.is_generated:
                    item.setToolTip(f"Generated column: {column.name} ({column.type_label}) — read-only")
                else:
                    item.setToolTip(
                        f"Read-only metadata: {column.name} ({column.type_label}, {column.affinity} affinity)"
                    )
            item.setData(Qt.ItemDataRole.UserRole, column.name)
            self.columns_list.addItem(item)

    def set_current_column(self, name: str | None) -> None:
        """Highlight the active column without emitting column_clicked."""
        with QSignalBlocker(self.columns_list):
            target: QListWidgetItem | None = None
            for index in range(self.columns_list.count()):
                item = self.columns_list.item(index)
                if item is not None and item.data(Qt.ItemDataRole.UserRole) == name:
                    target = item
                    break
            if target is not None:
                self.columns_list.setCurrentItem(target)
                target.setSelected(True)
                self.columns_list.scrollToItem(target)
            else:
                self.columns_list.clearSelection()
                self.columns_list.setCurrentRow(-1)

    def _on_column_clicked(self, item: QListWidgetItem) -> None:
        name = item.data(Qt.ItemDataRole.UserRole)
        if name:
            self.column_clicked.emit(str(name))
