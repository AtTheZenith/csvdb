"""Row filtering: compile a FilterSpec into matching row locators."""

from __future__ import annotations

from typing import Any

from .db import DatabaseSession
from .schema import TableInfo
from .specs import FilterSpec


def filter_column_indices(info: TableInfo, spec: FilterSpec) -> list[int]:
    """Return the column positions a filter scans."""
    try:
        if spec.mode == "exact":
            return [info.column_index(spec.column or "")]
        if spec.column is not None:
            return [info.column_index(spec.column)]
    except KeyError as exc:
        raise ValueError(f"Unknown filter column: {spec.column}") from exc
    return [index for index, column in enumerate(info.columns) if column.editable]


def value_matches(value: Any, spec: FilterSpec) -> bool:
    """Test one SQLite value against a compiled filter."""
    if spec.mode == "exact":
        if value is None:
            text = ""
        elif isinstance(value, (bytes, bytearray, memoryview)):
            text = bytes(value).decode("utf-8", "replace")
        else:
            text = str(value)
        return text == spec.pattern
    if not isinstance(value, str):
        return False
    if spec.mode == "substring":
        if spec.case_sensitive:
            return spec.pattern in value
        return spec.folded_pattern is not None and spec.folded_pattern in value.casefold()
    if spec.mode == "regex":
        return spec.regex is not None and spec.regex.search(value) is not None
    return False


def compute_filtered_keys(
    session: DatabaseSession,
    info: TableInfo,
    spec: FilterSpec,
    row_overrides: dict[tuple[Any, ...], dict[str, Any]] | None = None,
) -> list[tuple[Any, ...]]:
    """Scan the table in order and return locators for rows matching spec."""
    indices = filter_column_indices(info, spec)
    keys: list[tuple[Any, ...]] = []
    for key, values in session.iter_rows_with_keys(info):
        if row_overrides and key in row_overrides:
            working = list(values)
            for column, replacement in row_overrides[key].items():
                try:
                    working[info.column_index(column)] = replacement
                except KeyError:
                    continue
            values = tuple(working)
        if any(value_matches(values[index], spec) for index in indices):
            keys.append(key)
    return keys
