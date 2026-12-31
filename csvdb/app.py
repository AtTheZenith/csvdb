"""Application bootstrap: CLI parsing, Qt setup, and window launch."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from . import APP_NAME, ORG_NAME, __version__
from .ui.main_window import MainWindow
from .ui.theme import apply_dark_theme, apply_light_theme
from .ui.utils import app_icon


def _resolve_theme(settings: QSettings) -> str:
    """Return the resolved theme key: "light", "dark", or "system"."""
    stored = settings.value("view/theme", "system", type=str)
    if stored not in ("light", "dark", "system"):
        stored = "system"
    return stored


def _is_system_light() -> bool:
    """Best-effort detection of a light system theme.

    On Windows, reads the ``AppsUseLightTheme`` registry value which is the
    authoritative source for the user's chosen light/dark mode. Falls back to
    the Qt palette lightness on other platforms.
    """
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as key:
                value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                return bool(value)
        except Exception:
            pass
    app = QApplication.instance()
    if app is not None:
        window = app.palette().color(app.palette().ColorRole.Window)
        return window.lightness() >= 128
    return True


def _apply_theme(settings: QSettings) -> None:
    """Apply the theme configured in settings (light / dark / system)."""
    theme = _resolve_theme(settings)
    if theme == "system":
        theme = "light" if _is_system_light() else "dark"
    app = QApplication.instance()
    if app is None:
        return
    if theme == "light":
        apply_light_theme(app)
    else:
        apply_dark_theme(app)


def main(argv: Sequence[str] | None = None) -> int:
    """Launch the csvdb desktop app, optionally opening one database path."""
    parser = argparse.ArgumentParser(
        prog=APP_NAME,
        description="Edit any SQLite database like a CSV file, with a dedicated inline TEXT editor.",
    )
    parser.add_argument("database", nargs="?", help="SQLite database file to open immediately")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName(ORG_NAME)
    app.setWindowIcon(app_icon())

    settings = QSettings(ORG_NAME, APP_NAME)
    _apply_theme(settings)

    window = MainWindow(initial_db=args.database, settings=settings)
    window.show()
    return app.exec()
