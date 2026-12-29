"""Bulk Pass tab: matching-rows list, find/replace controls, and import/export entry points."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QModelIndex, QSignalBlocker, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..schema import TableInfo


class BulkPassPanel(QWidget):
    """View for bulk replace and import/export; emits user-intent signals."""

    match_activated = Signal(QModelIndex)
    replace_inputs_changed = Signal()
    preview_replace_requested = Signal()
    apply_replace_requested = Signal()
    export_matching_requested = Signal()
    export_all_requested = Signal()
    preview_import_requested = Signal()
    import_key_changed = Signal()

    def __init__(self, scope_model: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._updating = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        match_header = QHBoxLayout()
        match_title = QLabel("Matching rows", self)
        match_title.setObjectName("sectionTitle")
        match_header.addWidget(match_title)
        match_header.addStretch(1)
        self.match_count_label = QLabel("", self)
        self.match_count_label.setObjectName("muted")
        match_header.addWidget(self.match_count_label)
        layout.addLayout(match_header)

        self.match_list_view = QListView(self)
        self.match_list_view.setObjectName("matchList")
        self.match_list_view.setModel(scope_model)
        self.match_list_view.setAlternatingRowColors(True)
        self.match_list_view.setUniformItemSizes(True)
        self.match_list_view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.match_list_view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.match_list_view.setMinimumHeight(90)
        layout.addWidget(self.match_list_view, 1)

        match_hint = QLabel(
            "Double-click a row to open it in Row Edit. Replacements apply only to these rows and stage into Edits.",
            self,
        )
        match_hint.setObjectName("muted")
        match_hint.setWordWrap(True)
        layout.addWidget(match_hint)

        replace_group = QGroupBox("Find & replace in editable columns", self)
        replace_layout = QVBoxLayout(replace_group)
        replace_layout.setSpacing(6)

        replace_top = QHBoxLayout()
        replace_top.setSpacing(6)
        replace_top.addWidget(QLabel("Target:", replace_group))
        self.replace_column_combo = QComboBox(replace_group)
        self.replace_column_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        replace_top.addWidget(self.replace_column_combo, 1)
        replace_top.addWidget(QLabel("Mode:", replace_group))
        self.replace_mode_combo = QComboBox(replace_group)
        self.replace_mode_combo.addItem("Literal", "literal")
        self.replace_mode_combo.addItem("Regex", "regex")
        self.replace_mode_combo.setMinimumWidth(100)
        replace_top.addWidget(self.replace_mode_combo)
        self.replace_case_check = QCheckBox("Case sensitive", replace_group)
        self.replace_case_check.setChecked(True)
        self.replace_case_check.setMinimumWidth(110)
        replace_top.addWidget(self.replace_case_check)
        replace_layout.addLayout(replace_top)

        find_row = QHBoxLayout()
        find_row.setSpacing(6)
        find_label = QLabel("Find:", replace_group)
        find_label.setMinimumWidth(54)
        find_row.addWidget(find_label)
        self.find_edit = QLineEdit(replace_group)
        self.find_edit.setClearButtonEnabled(True)
        self.find_edit.setPlaceholderText("Literal text or regular expression")
        find_row.addWidget(self.find_edit, 1)
        replace_layout.addLayout(find_row)

        replace_row = QHBoxLayout()
        replace_row.setSpacing(6)
        replace_label = QLabel("Replace:", replace_group)
        replace_label.setMinimumWidth(54)
        replace_row.addWidget(replace_label)
        self.replace_edit = QLineEdit(replace_group)
        self.replace_edit.setClearButtonEnabled(True)
        self.replace_edit.setPlaceholderText("Replacement (\\1, \\2 ... in regex mode)")
        replace_row.addWidget(self.replace_edit, 1)
        replace_layout.addLayout(replace_row)

        replace_actions = QHBoxLayout()
        self.preview_bulk_btn = QPushButton("Preview Changes", replace_group)
        self.preview_bulk_btn.setMinimumWidth(130)
        self.apply_bulk_btn = QPushButton("Add to Edits", replace_group)
        self.apply_bulk_btn.setToolTip("Stage the previewed replacements in the pending edits list for final review")
        self.apply_bulk_btn.setProperty("accent", True)
        self.apply_bulk_btn.setMinimumWidth(130)
        replace_actions.addWidget(self.preview_bulk_btn)
        replace_actions.addStretch(1)
        replace_actions.addWidget(self.apply_bulk_btn)
        replace_layout.addLayout(replace_actions)
        layout.addWidget(replace_group)

        io_group = QGroupBox("Import / Export", self)
        io_layout = QVBoxLayout(io_group)
        io_layout.setSpacing(6)
        export_row = QHBoxLayout()
        self.export_match_btn = QPushButton("Export Matching Rows...", io_group)
        self.export_match_btn.setMinimumWidth(180)
        self.export_all_btn = QPushButton("Export All Rows...", io_group)
        self.export_all_btn.setMinimumWidth(140)
        export_row.addWidget(self.export_match_btn)
        export_row.addWidget(self.export_all_btn)
        export_row.addStretch(1)
        io_layout.addLayout(export_row)

        import_row = QHBoxLayout()
        import_row.setSpacing(6)
        import_row.addWidget(QLabel("Match key:", io_group))
        self.import_key_combo = QComboBox(io_group)
        self.import_key_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        import_row.addWidget(self.import_key_combo, 1)
        self.preview_import_btn = QPushButton("Preview Import...", io_group)
        self.preview_import_btn.setMinimumWidth(130)
        import_row.addWidget(self.preview_import_btn)
        io_layout.addLayout(import_row)

        io_hint = QLabel("CSV or JSONL · UTF-8 · preview required before any upsert writes.", io_group)
        io_hint.setObjectName("muted")
        io_hint.setWordWrap(True)
        io_layout.addWidget(io_hint)
        layout.addWidget(io_group)

        self.match_list_view.doubleClicked.connect(lambda index: self.match_activated.emit(index))
        self.find_edit.textChanged.connect(self._on_inputs_changed)
        self.replace_edit.textChanged.connect(self._on_inputs_changed)
        self.replace_column_combo.currentIndexChanged.connect(self._on_inputs_changed)
        self.replace_mode_combo.currentIndexChanged.connect(self._on_inputs_changed)
        self.replace_case_check.toggled.connect(self._on_inputs_changed)
        self.preview_bulk_btn.clicked.connect(lambda _checked=False: self.preview_replace_requested.emit())
        self.apply_bulk_btn.clicked.connect(lambda _checked=False: self.apply_replace_requested.emit())
        self.export_match_btn.clicked.connect(lambda _checked=False: self.export_matching_requested.emit())
        self.export_all_btn.clicked.connect(lambda _checked=False: self.export_all_requested.emit())
        self.import_key_combo.currentIndexChanged.connect(self._on_import_key_changed)
        self.preview_import_btn.clicked.connect(lambda _checked=False: self.preview_import_requested.emit())

    # -- parameters --------------------------------------------------------

    def find_text(self) -> str:
        return self.find_edit.text()

    def replace_text(self) -> str:
        return self.replace_edit.text()

    def is_regex(self) -> bool:
        return self.replace_mode_combo.currentData() == "regex"

    def case_sensitive(self) -> bool:
        return self.replace_case_check.isChecked()

    def target_column(self) -> str | None:
        data = self.replace_column_combo.currentData()
        return None if data is None else str(data)

    def import_key_column(self) -> str | None:
        data = self.import_key_combo.currentData()
        return None if data is None else str(data)

    def has_import_keys(self) -> bool:
        return self.import_key_combo.count() > 0

    def set_find_text(self, text: str) -> None:
        self.find_edit.setText(text)

    def set_replace_text(self, text: str) -> None:
        self.replace_edit.setText(text)

    def set_import_key(self, column: str) -> bool:
        index = self.import_key_combo.findData(column)
        if index < 0:
            return False
        self.import_key_combo.setCurrentIndex(index)
        return True

    def set_match_count(self, text: str) -> None:
        self.match_count_label.setText(text)

    def set_apply_replace_enabled(self, enabled: bool) -> None:
        self.apply_bulk_btn.setEnabled(enabled)

    def set_control_states(
        self,
        *,
        has_table: bool,
        has_text_columns: bool,
        has_writable_columns: bool,
        apply_replace_enabled: bool,
    ) -> None:
        """Enable/disable controls according to the current table and preview state."""
        self.match_list_view.setEnabled(has_table)
        for widget in (
            self.replace_column_combo,
            self.replace_mode_combo,
            self.replace_case_check,
            self.find_edit,
            self.replace_edit,
            self.preview_bulk_btn,
        ):
            widget.setEnabled(has_text_columns)
        self.apply_bulk_btn.setEnabled(has_text_columns and apply_replace_enabled)
        self.export_match_btn.setEnabled(has_table)
        self.export_all_btn.setEnabled(has_table)
        self.import_key_combo.setEnabled(has_table and has_writable_columns)
        self.preview_import_btn.setEnabled(has_table and has_writable_columns)

    # -- table binding -----------------------------------------------------

    def set_table(self, info: TableInfo | None) -> None:
        """Populate replacement/import targets for a table and reset inputs."""
        self._updating = True
        try:
            with QSignalBlocker(self.find_edit):
                self.find_edit.clear()
            with QSignalBlocker(self.replace_edit):
                self.replace_edit.clear()
            with QSignalBlocker(self.replace_column_combo):
                self.replace_column_combo.clear()
                if info is not None:
                    self.replace_column_combo.addItem("All TEXT columns", None)
                    for name in info.editable_columns:
                        column = info.column(name)
                        self.replace_column_combo.addItem(f"{name}  ({column.type_label})", name)
                    self.replace_column_combo.setCurrentIndex(0)
            with QSignalBlocker(self.replace_mode_combo):
                self.replace_mode_combo.setCurrentIndex(0)
            with QSignalBlocker(self.replace_case_check):
                self.replace_case_check.setChecked(True)
            with QSignalBlocker(self.import_key_combo):
                self.import_key_combo.clear()
                if info is not None:
                    for column in info.columns:
                        if column.writable:
                            self.import_key_combo.addItem(f"{column.name}  ({column.type_label})", column.name)
                    index = self.import_key_combo.findData(info.default_key_column)
                    if index < 0 and self.import_key_combo.count() > 0:
                        index = 0
                    if index >= 0:
                        self.import_key_combo.setCurrentIndex(index)
        finally:
            self._updating = False

    def reset(self) -> None:
        self.set_table(None)
        self.set_match_count("")
        self.set_apply_replace_enabled(False)

    # -- signals -----------------------------------------------------------

    def _on_inputs_changed(self, *_args: Any) -> None:
        if self._updating:
            return
        self.replace_inputs_changed.emit()

    def _on_import_key_changed(self, _index: int = 0) -> None:
        if self._updating:
            return
        self.import_key_changed.emit()
