"""Qt widget helpers shared by panels."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QSplitter,
    QSplitterHandle,
    QVBoxLayout,
)

from .theme import is_light_theme

_ICON_DIR = Path(__file__).parent / "icons"


def icon_path(name: str) -> str:
    """Return the absolute path of an SVG in the ui/icons folder."""
    return str(_ICON_DIR / name)


def app_icon() -> QIcon:
    return QIcon(icon_path("app.svg"))


def db_icon() -> QIcon:
    return QIcon(icon_path("db.svg"))


def clear_layout(layout: QVBoxLayout | QHBoxLayout) -> None:
    """Remove and delete every widget/child layout item from a layout."""
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())  # type: ignore[arg-type]


class GripSplitterHandle(QSplitterHandle):
    """Splitter handle that paints a centred grip pill with a hover accent."""

    def __init__(self, orientation: Qt.Orientation, parent: QSplitter) -> None:
        super().__init__(orientation, parent)
        self._hovered = False
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        if orientation == Qt.Orientation.Horizontal:
            self.setCursor(Qt.CursorShape.SplitHCursor)
        else:
            self.setCursor(Qt.CursorShape.SplitVCursor)

    def enterEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = True
        self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = self.rect().contains(event.position().toPoint())
        self.update()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        light = is_light_theme(QApplication.instance())
        if self._hovered:
            color = QColor("#2d947b" if light else "#4da494")
        else:
            color = QColor("#b8c3cf" if light else "#3b4352")
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        rect = self.rect()
        if self.orientation() == Qt.Orientation.Horizontal:
            w, h = 4, min(40, max(16, rect.height() // 4))
            painter.drawRoundedRect(
                (rect.width() - w) // 2, (rect.height() - h) // 2, w, h, w / 2, w / 2
            )
        else:
            w, h = min(40, max(16, rect.width() // 4)), 4
            painter.drawRoundedRect(
                (rect.width() - w) // 2, (rect.height() - h) // 2, w, h, h / 2, h / 2
            )


class GripSplitter(QSplitter):
    """QSplitter with a wider gutter and a custom painted grip handle."""

    def __init__(self, orientation: Qt.Orientation, parent=None) -> None:  # type: ignore[no-untyped-def]
        super().__init__(orientation, parent)
        self.setHandleWidth(10)

    def createHandle(self) -> QSplitterHandle:  # type: ignore[override]
        return GripSplitterHandle(self.orientation(), self)
