"""Qt item models for row scopes and preview tables."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol

from PySide6.QtCore import QAbstractListModel, QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from ..specs import PreviewChange
from ..text import escape_preview


class ScopeSource(Protocol):
    """What the scope list model needs from the window."""

    def scope_count(self) -> int: ...

    def scope_keys(self) -> list[tuple[Any, ...]]: ...

    def describe_scope_row(self, key: tuple[Any, ...]) -> str: ...


class ScopeListModel(QAbstractListModel):
    """Virtual list model over the current row scope (all rows or filter matches)."""

    def __init__(self, source: ScopeSource, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._source = source
        self._cache: dict[tuple[Any, ...], str] = {}

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802 (Qt API)
        if parent.isValid():
            return 0
        return self._source.scope_count()

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        if role not in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            return None
        keys = self._source.scope_keys()
        row = index.row()
        if row < 0 or row >= len(keys):
            return None
        key = keys[row]
        try:
            descriptor = self._cache[key]
        except KeyError:
            descriptor = self._source.describe_scope_row(key)
            self._cache[key] = descriptor
        if role == Qt.ItemDataRole.ToolTipRole:
            return descriptor
        return f"{row + 1}.  {descriptor}"

    def refresh(self) -> None:
        """Reset the view and drop cached snippets."""
        self.beginResetModel()
        self._cache.clear()
        self.endResetModel()


class PreviewTableModel(QAbstractTableModel):
    """Read-only table of pending replacements, updates, and inserts."""

    HEADERS = ("Row", "Column", "Old value", "New value")

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._changes: list[PreviewChange] = []

    def set_changes(self, changes: Sequence[PreviewChange]) -> None:
        """Replace the preview contents."""
        self.beginResetModel()
        self._changes = list(changes)
        self.endResetModel()

    def change_at(self, index: QModelIndex) -> PreviewChange | None:
        """Return the preview change for a model index, if any."""
        if not index.isValid():
            return None
        row = index.row()
        if row < 0 or row >= len(self._changes):
            return None
        return self._changes[row]

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._changes)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(  # noqa: N802
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            if 0 <= section < len(self.HEADERS):
                return self.HEADERS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        row = index.row()
        column = index.column()
        if row < 0 or row >= len(self._changes):
            return None
        change = self._changes[row]
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            limit = 500 if role == Qt.ItemDataRole.DisplayRole else 6000
            if column == 0:
                return change.row_ref
            if column == 1:
                return change.column
            if column == 2:
                return "—" if change.op == "insert" else escape_preview(change.old, limit)
            if column == 3:
                return escape_preview(change.new, limit)
            return None
        if role == Qt.ItemDataRole.BackgroundRole:
            if column == 2 and change.op != "insert":
                return QColor("#3a2025")
            if column == 3:
                return QColor("#17372a")
            return None
        if role == Qt.ItemDataRole.ForegroundRole:
            if column == 2 and change.op != "insert":
                return QColor("#ffb3ba")
            if column == 3:
                return QColor("#9be8b8")
            return None
        return None
