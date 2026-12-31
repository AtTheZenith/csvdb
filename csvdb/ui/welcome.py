"""Welcome screen shown when no table is open."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .utils import app_icon


class WelcomePage(QWidget):
    """Open-database call to action plus a recent-databases list."""

    open_requested = Signal()
    recent_activated = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(720)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setSpacing(10)
        layout.addStretch(2)

        logo = QLabel(self)
        logo.setObjectName("welcomeLogo")
        logo.setPixmap(app_icon().pixmap(112, 112))
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(logo, 0, Qt.AlignmentFlag.AlignHCenter)

        title = QLabel("csvdb", self)
        title.setObjectName("welcomeTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        subtitle = QLabel(
            "Edit SQLite tables like a CSV file — one text cell at a time.\n"
            "Open any .db file; tables and TEXT columns are discovered automatically.",
            self,
        )
        subtitle.setObjectName("welcomeSubtitle")
        subtitle.setWordWrap(True)
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(subtitle)

        open_button = QPushButton("Open Database...", self)
        open_button.setProperty("accent", True)
        open_button.setMinimumWidth(260)
        open_button.setMinimumHeight(40)
        open_button.clicked.connect(lambda _checked=False: self.open_requested.emit())
        button_row = QHBoxLayout()
        button_row.addStretch(1)
        button_row.addWidget(open_button)
        button_row.addStretch(1)
        layout.addSpacing(8)
        layout.addLayout(button_row)

        self.message_label = QLabel("", self)
        self.message_label.setObjectName("welcomeMessage")
        self.message_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message_label.setWordWrap(True)
        self.message_label.setVisible(False)
        layout.addWidget(self.message_label)

        layout.addSpacing(24)
        recent_title = QLabel("Recent databases", self)
        recent_title.setObjectName("sectionTitle")
        recent_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(recent_title)

        self.recent_list = QListWidget(self)
        self.recent_list.setObjectName("welcomeRecent")
        self.recent_list.setMaximumWidth(600)
        self.recent_list.setMinimumWidth(500)
        self.recent_list.setMinimumHeight(120)
        self.recent_list.setMaximumHeight(230)
        self.recent_list.setAlternatingRowColors(True)
        self.recent_list.itemDoubleClicked.connect(self._on_item_activated)
        layout.addWidget(self.recent_list, 0, Qt.AlignmentFlag.AlignHCenter)

        recent_hint = QLabel("Double-click a recent database to reopen it.", self)
        recent_hint.setObjectName("muted")
        recent_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(recent_hint)
        layout.addStretch(3)

    def set_message(self, message: str | None) -> None:
        """Show or hide the welcome warning line."""
        self.message_label.setText(message or "")
        self.message_label.setVisible(bool(message))

    def set_recent(self, paths: Sequence[str]) -> None:
        """Populate the recent list; empty paths show a disabled hint item."""
        self.recent_list.clear()
        if not paths:
            item = QListWidgetItem("No recent databases yet.")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.recent_list.addItem(item)
            return
        for path_text in paths:
            item = QListWidgetItem(path_text)
            item.setData(Qt.ItemDataRole.UserRole, path_text)
            item.setToolTip(f"Double-click to open {path_text}")
            self.recent_list.addItem(item)

    def _on_item_activated(self, item: QListWidgetItem) -> None:
        path_text = item.data(Qt.ItemDataRole.UserRole)
        if path_text:
            self.recent_activated.emit(str(path_text))
