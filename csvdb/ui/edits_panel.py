"""Edits tab: pending-edit summary and final apply/discard controls."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


class EditsPanel(QWidget):
    """Summary and final actions for the current table's pending edits."""

    apply_requested = Signal()
    discard_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        title = QLabel("Pending edits buffer", self)
        title.setObjectName("sectionTitle")
        layout.addWidget(title)

        self.summary_label = QLabel("No table loaded.", self)
        self.summary_label.setWordWrap(True)
        layout.addWidget(self.summary_label)

        self.detail_label = QLabel("", self)
        self.detail_label.setObjectName("muted")
        self.detail_label.setWordWrap(True)
        layout.addWidget(self.detail_label)

        hint = QLabel(
            "Cell edits, bulk replacements, and imports are auto-staged for this table. "
            "Double-click a change on the right to open its row. Apply All writes one timestamped "
            "backup and applies everything in a single transaction.",
            self,
        )
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch(1)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.discard_btn = QPushButton("Discard All Edits", self)
        self.discard_btn.setMinimumWidth(180)
        self.apply_btn = QPushButton("Apply All Edits", self)
        self.apply_btn.setProperty("accent", True)
        self.apply_btn.setMinimumWidth(180)
        buttons.addWidget(self.discard_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.apply_btn)
        layout.addLayout(buttons)

        self.discard_btn.clicked.connect(lambda _checked=False: self.discard_requested.emit())
        self.apply_btn.clicked.connect(lambda _checked=False: self.apply_requested.emit())
        self.reset()

    def set_state(
        self,
        table_name: str | None,
        cell_count: int,
        row_count: int,
        update_rows: int,
        insert_rows: int,
    ) -> None:
        """Update the pending-edit summary and enablement."""
        if table_name is None:
            self.summary_label.setText("No table loaded.")
            self.detail_label.setText("")
            self.apply_btn.setEnabled(False)
            self.discard_btn.setEnabled(False)
            return
        if cell_count == 0:
            self.summary_label.setText(f"No pending edits for '{table_name}'.")
            self.detail_label.setText("Auto-staged edits will appear here.")
        else:
            cells = "cell" if cell_count == 1 else "cells"
            rows = "row" if row_count == 1 else "rows"
            self.summary_label.setText(f"{cell_count:,} {cells} across {row_count:,} {rows} pending for '{table_name}'.")
            parts: list[str] = []
            if update_rows:
                parts.append(f"{update_rows:,} update row{'s' if update_rows != 1 else ''}")
            if insert_rows:
                parts.append(f"{insert_rows:,} insert row{'s' if insert_rows != 1 else ''}")
            self.detail_label.setText(" · ".join(parts))
        self.apply_btn.setEnabled(cell_count > 0)
        self.discard_btn.setEnabled(cell_count > 0)

    def reset(self) -> None:
        self.set_state(None, 0, 0, 0, 0)
