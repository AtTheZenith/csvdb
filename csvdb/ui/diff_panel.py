"""Live side-by-side diff panel and its line highlighter."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPlainTextEdit, QVBoxLayout, QWidget

from ..diff import build_side_by_side_diff
from .theme import apply_editor_font, is_light_theme
from .utils import GripSplitter


class SideDiffHighlighter(QSyntaxHighlighter):
    """Color deleted lines red on the left and added lines green on the right."""

    def __init__(self, document: Any, marker: str) -> None:
        super().__init__(document)
        self._marker = marker + " "
        self._added = QTextCharFormat()
        self._deleted = QTextCharFormat()
        self._filler = QTextCharFormat()
        self._added_color = "#93e9b5"
        self._deleted_color = "#ffa3ac"
        self.refresh_theme()

    def refresh_theme(self) -> None:
        """Re-evaluate light/dark colors and rehighlight the document."""
        if is_light_theme(QApplication.instance()):
            self._added.setBackground(QColor("#dcfce7"))
            self._added.setForeground(QColor("#15803d"))
            self._deleted.setBackground(QColor("#fee2e2"))
            self._deleted.setForeground(QColor("#991b1b"))
            self._filler.setBackground(QColor("#f1f5f9"))
            self._added_color = "#15803d"
            self._deleted_color = "#dc2626"
        else:
            self._added.setBackground(QColor("#143326"))
            self._added.setForeground(QColor("#93e9b5"))
            self._deleted.setBackground(QColor("#3a1d23"))
            self._deleted.setForeground(QColor("#ffa3ac"))
            self._filler.setBackground(QColor("#11151b"))
            self._added_color = "#93e9b5"
            self._deleted_color = "#ffa3ac"
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:  # noqa: N802 (Qt API)
        """Apply the marker-specific format to a whole diff row."""
        if text.startswith(self._marker):
            self.setFormat(0, len(text), self._added if self._marker.startswith("+") else self._deleted)
        elif text == "  ":
            self.setFormat(0, len(text), self._filler)


class CellDiffPanel(QWidget):
    """Read-only original-vs-edited comparison for the current TEXT cell."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        title = QLabel("Live diff", self)
        title.setObjectName("sectionTitle")
        subtitle = QLabel("original vs edited", self)
        subtitle.setObjectName("muted")
        if is_light_theme(QApplication.instance()):
            deleted_color = "#dc2626"
            added_color = "#15803d"
        else:
            deleted_color = "#ffa3ac"
            added_color = "#93e9b5"
        legend = QLabel(
            f'<span style="color:{deleted_color}">− deleted</span> &nbsp; <span style="color:{added_color}">+ added</span>',
            self,
        )
        legend.setTextFormat(Qt.TextFormat.RichText)
        header.addWidget(title)
        header.addWidget(subtitle)
        header.addStretch(1)
        header.addWidget(legend)
        self._legend = legend
        layout.addLayout(header)

        self.splitter = GripSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setChildrenCollapsible(False)

        original_box = QWidget(self.splitter)
        original_layout = QVBoxLayout(original_box)
        original_layout.setContentsMargins(0, 0, 0, 0)
        original_layout.setSpacing(4)
        original_label = QLabel("Original (DB)", original_box)
        original_label.setObjectName("muted")
        self.original_view = QPlainTextEdit(original_box)
        self.original_view.setObjectName("diffOriginal")
        self.original_view.setReadOnly(True)
        self.original_view.setUndoRedoEnabled(False)
        self.original_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self._original_highlighter = SideDiffHighlighter(self.original_view.document(), "-")
        original_layout.addWidget(original_label)
        original_layout.addWidget(self.original_view, 1)

        edited_box = QWidget(self.splitter)
        edited_layout = QVBoxLayout(edited_box)
        edited_layout.setContentsMargins(0, 0, 0, 0)
        edited_layout.setSpacing(4)
        edited_label = QLabel("Edited (unsaved)", edited_box)
        edited_label.setObjectName("muted")
        self.edited_view = QPlainTextEdit(edited_box)
        self.edited_view.setObjectName("diffEdited")
        self.edited_view.setReadOnly(True)
        self.edited_view.setUndoRedoEnabled(False)
        self.edited_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self._edited_highlighter = SideDiffHighlighter(self.edited_view.document(), "+")
        edited_layout.addWidget(edited_label)
        edited_layout.addWidget(self.edited_view, 1)

        self.splitter.addWidget(original_box)
        self.splitter.addWidget(edited_box)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([300, 300])
        layout.addWidget(self.splitter, 1)

        self.summary_label = QLabel("No editable cell selected.", self)
        self.summary_label.setObjectName("muted")
        layout.addWidget(self.summary_label)

    def set_message(self, message: str) -> None:
        """Clear both sides and show an explanatory message."""
        self.original_view.setPlainText("")
        self.edited_view.setPlainText("")
        self.summary_label.setText(message)

    def set_diff(self, original: str, edited: str) -> None:
        """Show a side-by-side line diff of original vs edited text."""
        left, right, added, deleted = build_side_by_side_diff(original, edited)
        original_bar = self.original_view.verticalScrollBar()
        edited_bar = self.edited_view.verticalScrollBar()
        original_scroll = original_bar.value()
        edited_scroll = edited_bar.value()
        self.original_view.setPlainText("\n".join(left))
        self.edited_view.setPlainText("\n".join(right))
        original_bar.setValue(min(original_scroll, original_bar.maximum()))
        edited_bar.setValue(min(edited_scroll, edited_bar.maximum()))
        if added == 0 and deleted == 0:
            self.summary_label.setText("No differences — editor matches the database value.")
        else:
            self.summary_label.setText(
                f"− {deleted} deleted line{'s' if deleted != 1 else ''} · "
                f"+ {added} added line{'s' if added != 1 else ''}"
            )

    def apply_font(self, mono: bool, delta: int) -> None:
        """Apply the configured editor font and 4-space tab stops to text widgets."""
        apply_editor_font([self.original_view, self.edited_view], mono, delta)

    def refresh_theme(self) -> None:
        """Re-evaluate light/dark colors after a theme switch."""
        if is_light_theme(QApplication.instance()):
            deleted_color = "#dc2626"
            added_color = "#15803d"
        else:
            deleted_color = "#ffa3ac"
            added_color = "#93e9b5"
        self._legend.setText(
            f'<span style="color:{deleted_color}">− deleted</span> '
            f"&nbsp; <span style='color:{added_color}'>+ added</span>"
        )
        self._original_highlighter.refresh_theme()
        self._edited_highlighter.refresh_theme()
