"""Application bootstrap: CLI parsing, Qt setup, and window launch."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from PySide6.QtWidgets import QApplication

from . import APP_NAME, ORG_NAME, __version__
from .ui.main_window import MainWindow
from .ui.theme import apply_dark_theme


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
    apply_dark_theme(app)
    window = MainWindow(initial_db=args.database)
    window.show()
    return app.exec()
