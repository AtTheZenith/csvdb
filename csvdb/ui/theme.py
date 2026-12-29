"""Dark Fusion palette, stylesheet, and editor font helpers."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QPalette
from PySide6.QtWidgets import QApplication, QPlainTextEdit

PROSE_FAMILIES = ("Georgia", "Cambria", "Palatino Linotype", "Times New Roman", "DejaVu Serif")
MONO_FAMILIES = ("Cascadia Mono", "Consolas", "Courier New", "DejaVu Sans Mono", "Liberation Mono")

DARK_QSSTYLE = """
QMainWindow, QDialog { background-color: #15171c; }
QWidget { color: #e6e8ee; }
QMenuBar { background-color: #171a20; color: #e6e8ee; border-bottom: 1px solid #2b303b; }
QMenuBar::item { padding: 5px 10px; background: transparent; min-width: 80px; }
QMenuBar::item:selected { background: #262c37; }
QMenu { background-color: #171b22; color: #e6e8ee; border: 1px solid #394152; padding: 4px; }
QMenu::item { padding: 6px 12px; border-radius: 4px; }
QMenu::item:selected { background: #2c5d8f; }
QMenu::item:disabled { color: #6b7385; }
QMenu::separator { height: 1px; background: #2c323e; margin: 4px 6px; }
QToolBar { background-color: #1a1d24; border: 0; border-bottom: 1px solid #2b303b; spacing: 4px; padding: 5px 8px; }
QToolBar::separator { background: #333947; width: 1px; margin: 4px 6px; }
QToolButton { background: #232833; color: #e6e8ee; border: 1px solid #343b49; border-radius: 5px; padding: 5px 10px; min-width: 80px; }
QToolButton:hover { background: #2d3442; border-color: #465063; }
QToolButton:checked { background: #1f3b36; border-color: #3f8f7a; color: #c9f5e8; }
QToolButton:disabled { color: #697286; background: #1b1f27; border-color: #272c36; }
QPushButton { background: #252b36; color: #e6e8ee; border: 1px solid #373f4e; border-radius: 5px; padding: 6px 12px; }
QPushButton:hover { background: #2e3645; border-color: #4a566c; }
QPushButton:pressed { background: #1d222c; }
QPushButton:disabled { color: #697286; background: #1b1f27; border-color: #272c36; }
QPushButton[accent="true"] { background: #1f6f5c; border-color: #2d947b; color: #f2fffb; font-weight: 600; }
QPushButton[accent="true"]:hover { background: #258470; border-color: #3fb397; }
QPushButton[accent="true"]:disabled { background: #1c2b2a; border-color: #263b39; color: #637d79; }
QLineEdit, QComboBox, QListView, QTableView, QListWidget { background: #11141a; border: 1px solid #2f3542; border-radius: 5px; padding: 5px 7px; selection-background-color: #2c5d8f; selection-color: #ffffff; alternate-background-color: #151920; }
QLineEdit:focus, QComboBox:focus, QListView:focus, QTableView:focus, QListWidget:focus { border-color: #4d86c6; }
QLineEdit:disabled, QComboBox:disabled, QListView:disabled, QTableView:disabled, QListWidget:disabled { color: #697286; background: #171a20; border-color: #252a33; }
QComboBox::drop-down { border: 0; width: 22px; }
QComboBox QAbstractItemView { background: #171b22; border: 1px solid #394152; selection-background-color: #2c5d8f; outline: 0; }
QCheckBox { spacing: 6px; color: #cdd3df; }
QCheckBox:disabled { color: #697286; }
QGroupBox { border: 1px solid #2c323e; border-radius: 8px; margin-top: 12px; padding: 12px 10px 10px 10px; background: #181b22; color: #aeb7c8; }
QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: 10px; padding: 0 5px; color: #8ea3c0; font-weight: 600; }
QTabWidget::pane { border: 1px solid #2c323e; border-radius: 8px; background: #15181e; top: -1px; }
QTabBar::tab { background: #1c2028; color: #9da6b8; border: 1px solid #2b313d; border-bottom: 0; padding: 8px 18px; border-top-left-radius: 6px; border-top-right-radius: 6px; margin-right: 3px; }
QTabBar::tab:selected { background: #26303e; color: #ffffff; border-color: #3e4f66; }
QTabBar::tab:hover:!selected { background: #222833; color: #dfe4ee; }
QPlainTextEdit#editor { background: #0f1217; border: 1px solid #2f3644; border-radius: 6px; padding: 10px; selection-background-color: #2c5d8f; selection-color: #ffffff; }
QPlainTextEdit#diffOriginal, QPlainTextEdit#diffEdited { background: #0c0f13; border: 1px solid #262c37; border-radius: 6px; padding: 6px; }
QScrollArea#metadataScroll { background: transparent; border: 0; }
QScrollArea#metadataScroll > QWidget > QWidget { background: transparent; }
QPushButton#metaChipEditable { text-align: left; padding: 6px 10px; background: #182722; border: 1px solid #2b5447; border-radius: 6px; color: #d8f3e6; font-weight: 500; }
QPushButton#metaChipEditable:hover { border-color: #438f78; background: #1c2f29; }
QPushButton#metaChipEditable[active="true"] { border: 1px solid #58a6ff; background: #1a2c42; color: #ffffff; }
QPushButton#metaChipReadonly { text-align: left; padding: 6px 10px; background: #1a1d24; border: 1px solid #2a2f39; border-radius: 6px; color: #8f98aa; }
QPushButton#metaChipReadonly:hover { background: #1a1d24; border-color: #2a2f39; }
QWidget#importActions { background: #181b22; border: 1px solid #2c323e; border-radius: 6px; }
QLabel#muted { color: #8a93a6; }
QLabel#sectionTitle { color: #a9b7cc; font-weight: 600; }
QLabel#rowCounter { color: #9fd3ff; font-weight: 700; font-size: 11pt; }
QLabel#dbName { color: #f0f3f8; font-weight: 700; font-size: 11pt; }
QLabel#welcomeTitle { color: #f4f7fb; font-size: 28pt; font-weight: 700; }
QLabel#welcomeSubtitle { color: #aab3c5; font-size: 12pt; }
QLabel#welcomeMessage { color: #ffcf7a; }
QStatusBar { background: #171a20; border-top: 1px solid #2a2a39; color: #9fa8ba; }
QMainWindow::separator { background: #2b303b; width: 1px; height: 1px; }
QMainWindow::separator:hover { background: #4d86c6; }
QDockWidget { color: #cfd6e3; border: 1px solid #2b303b; }
QDockWidget::title { background: #1b1f27; padding: 7px 10px; border-bottom: 1px solid #2b303b; border-left: 1px solid #2b303b; border-right: 1px solid #2b303b; font-weight: 600; }
QDockWidget::close-button, QDockWidget::float-button { width: 32px; height: 32px; padding: 6px; }
QDockWidget::close-button:hover, QDockWidget::float-button:hover { background: #2c323e; border-radius: 3px; }
:vertical { background: #11141a; width: 12px; margin: 0; }
QScrollBar::handle:vertical { background: #343c4b; min-height: 24px; border-radius: 5px; margin: 2px; }
QScrollBar::handle:vertical:hover { background: #465166; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: #11141a; height: 12px; margin: 0; }
QScrollBar::handle:horizontal { background: #343c4b; min-width: 24px; border-radius: 5px; margin: 2px; }
QScrollBar::handle:horizontal:hover { background: #465166; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QSplitter::handle { background: #2b303b; }
QSplitter::handle:horizontal { width: 1px; }
QSplitter::handle:vertical { height: 1px; }
QSplitter::handle:hover { background: #4d86c6; }
QHeaderView::section { background: #1d222b; color: #aeb7c8; border: 0; border-right: 1px solid #2b313d; border-bottom: 1px solid #2b313d; padding: 5px 7px; font-weight: 600; }
QTableView { gridline-color: #252b35; }
QTableView::item { padding: 4px; }
"""

LIGHT_QSSTYLE = """
QMainWindow, QDialog { background-color: #f4f6f8; }
QWidget { color: #1a1e26; }
QMenuBar { background-color: #e9ecf0; color: #1a1e26; border-bottom: 1px solid #cbd5e0; }
QMenuBar::item { padding: 5px 10px; background: transparent; min-width: 80px; }
QMenuBar::item:selected { background: #dbe7f2; }
QMenu { background-color: #f7f9fc; color: #1a1e26; border: 1px solid #cbd5e0; padding: 4px; }
QMenu::item { padding: 6px 12px; border-radius: 4px; }
QMenu::item:selected { background: #4d86c6; color: #ffffff; }
QMenu::item:disabled { color: #94a3b8; }
QMenu::separator { height: 1px; background: #e2e8ee; margin: 4px 6px; }
QToolBar { background-color: #f1f3f5; border: 0; border-bottom: 1px solid #cbd5e0; spacing: 4px; padding: 5px 8px; }
QToolBar::separator { background: #d1d8e0; width: 1px; margin: 4px 6px; }
QToolButton { background: #e2e8ee; color: #1a1e26; border: 1px solid #cbd5e0; border-radius: 5px; padding: 5px 10px; min-width: 80px; }
QToolButton:hover { background: #dbe7f2; border-color: #94a3b8; }
QToolButton:checked { background: #c9efe6; border-color: #4da494; color: #0f4a3c; }
QToolButton:disabled { color: #94a3b8; background: #f1f3f5; border-color: #cbd5e0; }
QPushButton { background: #e2e8ee; color: #1a1e26; border: 1px solid #cbd5e0; border-radius: 5px; padding: 6px 12px; }
QPushButton:hover { background: #dbe7f2; border-color: #94a3b8; }
QPushButton:pressed { background: #b8c2cc; }
QPushButton:disabled { color: #94a3b8; background: #f1f3f5; border-color: #cbd5e0; }
QPushButton[accent="true"] { background: #1f6f5c; border-color: #2d947b; color: #ffffff; font-weight: 600; }
QPushButton[accent="true"]:hover { background: #2d947b; border-color: #1f6f5c; }
QPushButton[accent="true"]:disabled { background: #9cc3b9; border-color: #6da598; color: #dfeae8; }
QLineEdit, QComboBox, QListView, QTableView, QListWidget { background: #ffffff; border: 1px solid #cbd5e0; border-radius: 5px; padding: 5px 7px; selection-background-color: #4d86c6; selection-color: #ffffff; alternate-background-color: #f1f3f5; }
QLineEdit:focus, QComboBox:focus, QListView:focus, QTableView:focus, QListWidget:focus { border-color: #4d86c6; }
QLineEdit:disabled, QComboBox:disabled, QListView:disabled, QTableView:disabled, QListWidget:disabled { color: #94a3b8; background: #f1f3f5; border-color: #d1d8e0; }
QComboBox::drop-down { border: 0; width: 22px; }
QComboBox QAbstractItemView { background: #f7f9fc; border: 1px solid #cbd5e0; selection-background-color: #4d86c6; outline: 0; }
QCheckBox { spacing: 6px; color: #475569; }
QCheckBox:disabled { color: #94a3b8; }
QGroupBox { border: 1px solid #cbd5e0; border-radius: 8px; margin-top: 12px; padding: 12px 10px 10px 10px; background: #f4f6f8; color: #64748b; }
QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: 10px; padding: 0 5px; color: #64748b; font-weight: 600; }
QTabWidget::pane { border: 1px solid #cbd5e0; border-radius: 8px; background: #f4f6f8; top: -1px; }
QTabBar::tab { background: #e2e8ee; color: #64748b; border: 1px solid #cbd5e0; border-bottom: 0; padding: 8px 18px; border-top-left-radius: 6px; border-top-right-radius: 6px; margin-right: 3px; }
QTabBar::tab:selected { background: #ffffff; color: #1a1e26; border-color: #cbd5e0; }
QTabBar::tab:hover:!selected { background: #dbe7f2; color: #1a1e26; }
QPlainTextEdit#editor { background: #ffffff; border: 1px solid #cbd5e0; border-radius: 6px; padding: 10px; selection-background-color: #4d86c6; selection-color: #ffffff; }
QPlainTextEdit#diffOriginal, QPlainTextEdit#diffEdited { background: #f1f3f5; border: 1px solid #cbd5e0; border-radius: 6px; padding: 6px; }
QScrollArea#metadataScroll { background: transparent; border: 0; }
QScrollArea#metadataScroll > QWidget > QWidget { background: transparent; }
QPushButton#metaChipEditable { text-align: left; padding: 6px 10px; background: #e6f3ee; border: 1px solid #67b5a0; border-radius: 6px; color: #0f4a3c; font-weight: 500; }
QPushButton#metaChipEditable:hover { border-color: #4da494; background: #d4ebe2; }
QPushButton#metaChipEditable[active="true"] { border: 1px solid #4d86c6; background: #dbe7f2; color: #1a1e26; }
QPushButton#metaChipReadonly { text-align: left; padding: 6px 10px; background: #f1f3f5; border: 1px solid #d1d8e0; border-radius: 6px; color: #94a3b8; }
QPushButton#metaChipReadonly:hover { background: #f1f3f5; border-color: #94a3b8; }
QWidget#importActions { background: #f4f6f8; border: 1px solid #cbd5e0; border-radius: 6px; }
QLabel#muted { color: #64748b; }
QLabel#sectionTitle { color: #475569; font-weight: 600; }
QLabel#rowCounter { color: #4d86c6; font-weight: 700; font-size: 11pt; }
QLabel#dbName { color: #1a1e26; font-weight: 700; font-size: 11pt; }
QLabel#welcomeTitle { color: #1a1e26; font-size: 28pt; font-weight: 700; }
QLabel#welcomeSubtitle { color: #64748b; font-size: 12pt; }
QLabel#welcomeMessage { color: #d97706; }
QStatusBar { background: #e9ecf0; border-top: 1px solid #cbd5e0; color: #475569; }
QMainWindow::separator { background: #cbd5e0; width: 1px; height: 1px; }
QMainWindow::separator:hover { background: #4d86c6; }
QDockWidget { color: #1a1e26; border: 1px solid #cbd5e0; }
QDockWidget::title { background: #e2e8ee; padding: 7px 10px; border-bottom: 1px solid #cbd5e0; border-left: 1px solid #cbd5e0; border-right: 1px solid #cbd5e0; font-weight: 600; }
QDockWidget::close-button, QDockWidget::float-button { width: 32px; height: 32px; padding: 6px; }
QDockWidget::close-button:hover, QDockWidget::float-button:hover { background: #dbe7f2; border-radius: 3px; }
:vertical { background: #ffffff; width: 12px; margin: 0; }
QScrollBar::handle:vertical { background: #cbd5e0; min-height: 24px; border-radius: 5px; margin: 2px; }
QScrollBar::handle:vertical:hover { background: #94a3b8; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: #ffffff; height: 12px; margin: 0; }
QScrollBar::handle:horizontal { background: #cbd5e0; min-width: 24px; border-radius: 5px; margin: 2px; }
QScrollBar::handle:horizontal:hover { background: #94a3b8; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QSplitter::handle { background: #cbd5e0; }
QSplitter::handle:horizontal { width: 1px; }
QSplitter::handle:vertical { height: 1px; }
QSplitter::handle:hover { background: #4d86c6; }
QHeaderView::section { background: #e2e8ee; color: #475569; border: 0; border-right: 1px solid #cbd5e0; border-bottom: 1px solid #cbd5e0; padding: 5px 7px; font-weight: 600; }
QTableView { gridline-color: #d1d8e0; }
QTableView::item { padding: 4px; }
"""


def apply_light_theme(app: QApplication) -> None:
    """Apply a light Fusion palette plus the companion stylesheet."""
    app.setStyle("Fusion")
    palette = QPalette()
    roles = QPalette.ColorRole
    palette.setColor(roles.Window, QColor("#f4f6f8"))
    palette.setColor(roles.WindowText, QColor("#1a1e26"))
    palette.setColor(roles.Base, QColor("#ffffff"))
    palette.setColor(roles.AlternateBase, QColor("#f1f3f5"))
    palette.setColor(roles.ToolTipBase, QColor("#ffffff"))
    palette.setColor(roles.ToolTipText, QColor("#1a1e26"))
    palette.setColor(roles.Text, QColor("#1a1e26"))
    palette.setColor(roles.Button, QColor("#e2e8ee"))
    palette.setColor(roles.ButtonText, QColor("#1a1e26"))
    palette.setColor(roles.BrightText, QColor("#ffffff"))
    palette.setColor(roles.Highlight, QColor("#4d86c6"))
    palette.setColor(roles.HighlightedText, QColor("#ffffff"))
    palette.setColor(roles.PlaceholderText, QColor("#94a3b8"))
    palette.setColor(roles.Link, QColor("#4d86c6"))
    palette.setColor(roles.Mid, QColor("#cbd5e0"))
    palette.setColor(roles.Dark, QColor("#94a3b8"))
    palette.setColor(roles.Light, QColor("#e2e8ee"))
    palette.setColor(roles.Shadow, QColor("#ffffff"))
    disabled = QPalette.ColorGroup.Disabled
    for role in (roles.WindowText, roles.Text, roles.ButtonText):
        palette.setColor(disabled, role, QColor("#94a3b8"))
    app.setPalette(palette)
    app.setStyleSheet(LIGHT_QSSTYLE)


def apply_dark_theme(app: QApplication) -> None:
    """Apply a dark Fusion palette plus the companion stylesheet."""
    app.setStyle("Fusion")
    palette = QPalette()
    roles = QPalette.ColorRole
    palette.setColor(roles.Window, QColor("#15171c"))
    palette.setColor(roles.WindowText, QColor("#e6e8ee"))
    palette.setColor(roles.Base, QColor("#11141a"))
    palette.setColor(roles.AlternateBase, QColor("#151920"))
    palette.setColor(roles.ToolTipBase, QColor("#1c212b"))
    palette.setColor(roles.ToolTipText, QColor("#eef2f8"))
    palette.setColor(roles.Text, QColor("#e6e8ee"))
    palette.setColor(roles.Button, QColor("#252b36"))
    palette.setColor(roles.ButtonText, QColor("#e6e8ee"))
    palette.setColor(roles.BrightText, QColor("#ffffff"))
    palette.setColor(roles.Highlight, QColor("#2c5d8f"))
    palette.setColor(roles.HighlightedText, QColor("#ffffff"))
    palette.setColor(roles.PlaceholderText, QColor("#6f7a8e"))
    palette.setColor(roles.Link, QColor("#7fb8ff"))
    palette.setColor(roles.Mid, QColor("#2f3542"))
    palette.setColor(roles.Dark, QColor("#0f1217"))
    palette.setColor(roles.Light, QColor("#3a4250"))
    palette.setColor(roles.Shadow, QColor("#050608"))
    disabled = QPalette.ColorGroup.Disabled
    for role in (roles.WindowText, roles.Text, roles.ButtonText):
        palette.setColor(disabled, role, QColor("#697286"))
    app.setPalette(palette)
    app.setStyleSheet(DARK_QSSTYLE)


def is_light_theme(app: QApplication | None = None) -> bool:
    """Return True if the active palette is light."""
    if app is None:
        app = QApplication.instance()
    if app is None:
        return False  # app starts dark by default; unknown -> dark
    window = app.palette().color(app.palette().ColorRole.Window)
    return window.lightness() >= 128


def pick_font_family(candidates: Sequence[str], fallback: str) -> str:
    """Pick the first installed font family from candidates."""
    try:
        available = {family.casefold() for family in QFontDatabase.families()}
    except Exception:
        available = set()
    for candidate in candidates:
        if candidate.casefold() in available:
            return candidate
    return fallback


def editor_font(mono: bool, delta: int = 0) -> QFont:
    """Build the editor font for prose or monospace mode."""
    if mono:
        family = pick_font_family(MONO_FAMILIES, "Courier New")
        point_size = max(8, min(36, 11 + delta))
        hint = QFont.StyleHint.Monospace
    else:
        family = pick_font_family(PROSE_FAMILIES, "Georgia")
        point_size = max(8, min(36, 15 + delta))
        hint = QFont.StyleHint.Serif
    font = QFont()
    font.setFamily(family)
    font.setPointSize(point_size)
    font.setStyleHint(hint)
    return font


def apply_editor_font(widgets: Sequence[QPlainTextEdit], mono: bool, delta: int = 0) -> None:
    """Apply the configured editor font and 4-space tab stops to text widgets."""
    font = editor_font(mono, delta)
    tab_stop = QFontMetricsF(font).horizontalAdvance(" ") * 4
    for widget in widgets:
        widget.setFont(font)
        widget.setTabStopDistance(tab_stop)
