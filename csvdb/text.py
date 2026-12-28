"""Small text helpers shared by the database, import/export, and UI layers."""

from __future__ import annotations

import re
from typing import Any


def detect_eol(text: str) -> str:
    """Pick the dominant newline convention in a database string."""
    if "\r\n" not in text and "\n" not in text and "\r" not in text:
        return "\n"
    crlf = text.count("\r\n")
    lf = text.count("\n") - crlf
    cr = text.count("\r") - crlf
    winner = max((crlf, "\r\n"), (lf, "\n"), (cr, "\r"), key=lambda pair: pair[0])
    return winner[1] if winner[0] > 0 else "\n"


def normalize_newlines(text: str) -> str:
    """Convert all newline conventions to the LF form used inside QPlainTextEdit."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def value_preview(value: Any, limit: int = 80) -> str:
    """Render any SQLite value as a compact single-line preview."""
    if value is None:
        return "NULL"
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"<BLOB {len(value)} bytes>"
    text = str(value).replace("\r\n", "⏎").replace("\r", "⏎").replace("\n", "⏎").replace("\t", "⇥")
    if text == "":
        return "(empty string)"
    if len(text) > limit:
        text = text[: max(1, limit - 1)] + "…"
    return text


def escape_preview(value: Any, limit: int = 500) -> str:
    """Render a value for diff/preview tables, making control characters visible."""
    if value is None:
        return "NULL"
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"<BLOB {len(value)} bytes>"
    text = str(value)
    if text == "":
        return "(empty string)"
    text = text.replace("\r\n", "␍␊").replace("\r", "␍").replace("\n", "␊").replace("\t", "␉")
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return text


def safe_filename(name: str) -> str:
    """Replace characters Windows forbids in file names."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().rstrip(".")
    return cleaned or "export"
