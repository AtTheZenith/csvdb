"""Row-filter bar: mode/column/case controls plus pattern and summary."""

from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..schema import TableInfo


class FilterBar(QGroupBox):
    """Filter controls; emits requests and exposes the chosen filter parameters."""

    apply_requested = Signal()
    clear_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Filter rows", parent)
        self._info: TableInfo | None = None
        layout = QVBoxLayout(self)
        layout.setSpacing(6)

        first_row = QHBoxLayout()
        first_row.setSpacing(6)
        first_row.addWidget(QLabel("Match", self))
        self.mode_combo = QComboBox(self)
        self.mode_combo.addItem("Substring", "substring")
        self.mode_combo.addItem("Regex", "regex")
        self.mode_combo.addItem("Column value", "exact")
        self.mode_combo.setToolTip("How the pattern is matched")
        self.mode_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        first_row.addWidget(self.mode_combo, 3)
        first_row.addWidget(QLabel("in", self))
        self.column_combo = QComboBox(self)
        self.column_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        first_row.addWidget(self.column_combo, 7)
        self.case_check = QCheckBox("Case sensitive", self)
        self.case_check.setMinimumWidth(110)
        first_row.addWidget(self.case_check)
        layout.addLayout(first_row)

        second_row = QHBoxLayout()
        second_row.setSpacing(6)
        self.pattern_edit = QLineEdit(self)
        self.pattern_edit.setClearButtonEnabled(True)
        self.pattern_edit.setPlaceholderText("Text to search for across editable columns...")
        second_row.addWidget(self.pattern_edit, 1)
        self.apply_btn = QPushButton("Apply Filter", self)
        self.clear_btn = QPushButton("Clear", self)
        self.apply_btn.setMinimumWidth(125)
        self.clear_btn.setMinimumWidth(75)
        second_row.addWidget(self.apply_btn)
        second_row.addWidget(self.clear_btn)
        layout.addLayout(second_row)

        self.summary_label = QLabel("No table loaded.", self)
        self.summary_label.setObjectName("muted")
        self.summary_label.setWordWrap(True)
        layout.addWidget(self.summary_label)

        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        self.apply_btn.clicked.connect(lambda _checked=False: self.apply_requested.emit())
        self.clear_btn.clicked.connect(lambda _checked=False: self.clear_requested.emit())
        self.pattern_edit.returnPressed.connect(lambda: self.apply_requested.emit())
        self.setEnabled(False)

    # -- parameters --------------------------------------------------------

    def mode(self) -> str:
        return str(self.mode_combo.currentData() or "substring")

    def pattern(self) -> str:
        return self.pattern_edit.text()

    def column(self) -> str | None:
        data = self.column_combo.currentData()
        return None if data is None else str(data)

    def case_sensitive(self) -> bool:
        return self.case_check.isChecked()

    def set_pattern(self, text: str) -> None:
        """Programmatically set the pattern."""
        self.pattern_edit.setText(text)

    # -- table binding -----------------------------------------------------

    def set_table(self, info: TableInfo | None) -> None:
        """Bind to a table (or None to clear); keeps the current match mode."""
        self._info = info
        if info is None:
            with QSignalBlocker(self.pattern_edit):
                self.pattern_edit.clear()
            with QSignalBlocker(self.column_combo):
                self.column_combo.clear()
            self.summary_label.setText("No table loaded.")
            self.setEnabled(False)
            return
        self._repopulate_columns(keep_selection=False)
        self.setEnabled(True)

    def reset(self) -> None:
        """Clear the pattern and rebuild column choices, keeping mode/selection."""
        with QSignalBlocker(self.pattern_edit):
            self.pattern_edit.clear()
        self._repopulate_columns(keep_selection=True)

    def set_summary(self, text: str) -> None:
        self.summary_label.setText(text)

    # -- internals ---------------------------------------------------------

    def _on_mode_changed(self, _index: int = 0) -> None:
        self._repopulate_columns(keep_selection=True)

    def _repopulate_columns(self, keep_selection: bool) -> None:
        mode = self.mode()
        previous = self.column_combo.currentData() if keep_selection else None
        info = self._info
        with QSignalBlocker(self.column_combo):
            self.column_combo.clear()
            if mode == "exact":
                if info is not None:
                    for column in info.columns:
                        self.column_combo.addItem(f"{column.name}  ({column.type_label})", column.name)
                self.case_check.setEnabled(False)
                self.pattern_edit.setPlaceholderText(
                    "Exact value to match in the chosen column (empty matches empty/NULL)..."
                )
                index = -1 if previous is None else self.column_combo.findData(previous)
                if index < 0 and self.column_combo.count() > 0:
                    index = 0
                if index >= 0:
                    self.column_combo.setCurrentIndex(index)
            else:
                self.column_combo.addItem("All TEXT columns", None)
                if info is not None:
                    for column in info.columns:
                        if column.editable:
                            self.column_combo.addItem(f"{column.name}  ({column.type_label})", column.name)
                self.case_check.setEnabled(True)
                self.pattern_edit.setPlaceholderText(
                    "Substring to find..." if mode == "substring" else "Python regular expression..."
                )
                index = -1 if previous is None else self.column_combo.findData(previous)
                if index < 0:
                    index = 0
                if self.column_combo.count() > 0:
                    self.column_combo.setCurrentIndex(index)
