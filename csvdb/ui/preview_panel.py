"""Right-hand preview table for bulk replacements and pending imports."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QModelIndex, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from ..specs import ImportPlan, PreviewChange
from .models import PreviewTableModel


class PreviewPanel(QWidget):
    """Preview table plus the pending-import action bar."""

    apply_import_requested = Signal()
    cancel_import_requested = Signal()
    change_activated = Signal(QModelIndex)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.preview_model = PreviewTableModel(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        self.title_label = QLabel("Bulk preview", self)
        self.title_label.setObjectName("sectionTitle")
        self.summary_label = QLabel("", self)
        self.summary_label.setObjectName("muted")
        self.summary_label.setWordWrap(True)
        header.addWidget(self.title_label)
        header.addStretch(1)
        header.addWidget(self.summary_label)
        layout.addLayout(header)

        self.preview_table = QTableView(self)
        self.preview_table.setObjectName("previewTable")
        self.preview_table.setModel(self.preview_model)
        self.preview_table.setAlternatingRowColors(True)
        self.preview_table.setWordWrap(False)
        self.preview_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.preview_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.preview_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.preview_table.verticalHeader().setVisible(False)
        table_header = self.preview_table.horizontalHeader()
        table_header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table_header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table_header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        table_header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        table_header.setStretchLastSection(True)
        layout.addWidget(self.preview_table, 1)

        self.import_actions = QWidget(self)
        self.import_actions.setObjectName("importActions")
        import_layout = QHBoxLayout(self.import_actions)
        import_layout.setContentsMargins(10, 8, 10, 8)
        import_layout.setSpacing(8)
        self.import_action_label = QLabel("", self.import_actions)
        self.import_action_label.setObjectName("muted")
        self.cancel_import_btn = QPushButton("Cancel Import", self.import_actions)
        self.apply_import_btn = QPushButton("Add to Edits", self.import_actions)
        self.apply_import_btn.setProperty("accent", True)
        import_layout.addWidget(self.import_action_label, 1)
        import_layout.addWidget(self.cancel_import_btn)
        import_layout.addWidget(self.apply_import_btn)
        self.import_actions.setVisible(False)
        layout.addWidget(self.import_actions)

        self.cancel_import_btn.clicked.connect(lambda _checked=False: self.cancel_import_requested.emit())
        self.apply_import_btn.clicked.connect(lambda _checked=False: self.apply_import_requested.emit())
        self.preview_table.doubleClicked.connect(lambda index: self.change_activated.emit(index))

    def show_placeholder(self, text: str, title: str = "Bulk preview") -> None:
        """Show an empty preview with a hint."""
        self.preview_model.set_changes([])
        self.title_label.setText(title)
        self.summary_label.setText(text)
        self.import_actions.setVisible(False)

    def show_replace_preview(
        self, summary: str, changes: Sequence[PreviewChange], title: str = "Bulk replace preview"
    ) -> None:
        """Show computed replacement changes."""
        self.preview_model.set_changes(changes)
        self.title_label.setText(title)
        self.summary_label.setText(summary)
        self.import_actions.setVisible(False)

    def show_edits_preview(self, summary: str, changes: Sequence[PreviewChange]) -> None:
        """Show pending edits for the current table."""
        self.show_replace_preview(summary, changes, title="Pending edits")

    def show_import_preview(self, plan: ImportPlan) -> None:
        """Show a pending import plan with apply/cancel controls."""
        self.preview_model.set_changes(plan.preview)
        self.title_label.setText("Import preview")
        if plan.has_changes():
            parts: list[str] = []
            if plan.insert_rows:
                parts.append(f"{plan.insert_rows:,} insert{'s' if plan.insert_rows != 1 else ''}")
            if plan.update_rows:
                parts.append(f"{plan.update_rows:,} update{'s' if plan.update_rows != 1 else ''}")
            cells = len(plan.preview)
            parts.append(f"{cells:,} changed cell{'s' if cells != 1 else ''}")
            self.summary_label.setText(" · ".join(parts))
        else:
            self.summary_label.setText("No changes — the file matches the table.")
        self.import_action_label.setText(
            f"{plan.source_name} · match key: {plan.key_column} · staged into Edits before writing"
        )
        self.apply_import_btn.setEnabled(plan.has_changes())
        self.cancel_import_btn.setEnabled(True)
        self.import_actions.setVisible(True)

    def hide_import_actions(self) -> None:
        self.import_actions.setVisible(False)
