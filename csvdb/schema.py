"""Runtime schema metadata for SQLite tables."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .text import value_preview


def quote_ident(name: str) -> str:
    """Safely quote a SQLite identifier for interpolation into SQL text."""
    return '"' + name.replace('"', '""') + '"'


def sqlite_affinity(declared_type: str) -> str:
    """Return SQLite's type affinity for a declared column type."""
    upper = (declared_type or "").upper()
    if "INT" in upper:
        return "INTEGER"
    if "CHAR" in upper or "CLOB" in upper or "TEXT" in upper:
        return "TEXT"
    if "BLOB" in upper or upper == "":
        return "BLOB"
    if "REAL" in upper or "FLOA" in upper or "DOUB" in upper:
        return "REAL"
    return "NUMERIC"


@dataclass(frozen=True)
class ColumnInfo:
    """One column as reported by SQLite's table_xinfo pragma."""

    name: str
    declared_type: str
    affinity: str
    notnull: bool
    default: str | None
    pk: int
    hidden: int

    @property
    def writable(self) -> bool:
        """True for ordinary columns; generated columns are read-only."""
        return self.hidden == 0

    @property
    def editable(self) -> bool:
        """True when this is a writable column with TEXT affinity."""
        return self.writable and self.affinity == "TEXT"

    @property
    def type_label(self) -> str:
        """Human-readable declared type."""
        return self.declared_type or "untyped"

    @property
    def is_generated(self) -> bool:
        """True for VIRTUAL or STORED generated columns."""
        return self.hidden in (2, 3)

    @property
    def read_only_reason(self) -> str:
        """Short label explaining why a column is not editable."""
        return "generated" if self.is_generated else "read-only"


@dataclass(frozen=True)
class TableInfo:
    """Everything the editor needs to know about a table at runtime."""

    name: str
    columns: tuple[ColumnInfo, ...]
    locator_columns: tuple[str, ...]
    uses_rowid: bool
    pk_columns: tuple[str, ...]
    editable_columns: tuple[str, ...]
    default_key_column: str

    def column(self, name: str) -> ColumnInfo:
        """Look up a column by its exact schema name."""
        for column in self.columns:
            if column.name == name:
                return column
        raise KeyError(name)

    def column_index(self, name: str) -> int:
        """Return the positional index of a column."""
        for index, column in enumerate(self.columns):
            if column.name == name:
                return index
        raise KeyError(name)

    def key_descriptor(self, key: tuple[Any, ...], limit: int = 24) -> str:
        """Render a row locator as 'column=value, ...' for display."""
        return ", ".join(
            f"{name}={value_preview(value, limit)}" for name, value in zip(self.locator_columns, key)
        )
