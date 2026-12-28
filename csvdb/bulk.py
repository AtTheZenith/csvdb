"""Bulk find-and-replace: preview cell changes and apply them transactionally."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from .db import DatabaseSession
from .schema import TableInfo
from .specs import PreviewChange, ReplaceSpec


@dataclass(frozen=True)
class BulkPreview:
    """Result of scanning the current row scope for replacements."""

    changes: list[PreviewChange]
    changed_rows: int

    @property
    def has_changes(self) -> bool:
        return bool(self.changes)

    @property
    def changed_cells(self) -> int:
        return len(self.changes)


def compute_bulk_preview(
    session: DatabaseSession,
    info: TableInfo,
    keys: Sequence[tuple[Any, ...]],
    spec: ReplaceSpec,
    target_column: str | None,
    filtered: bool,
    row_overrides: dict[tuple[Any, ...], dict[str, Any]] | None = None,
) -> BulkPreview:
    """Compute every cell change for the given rows. Raises ValueError on bad replacements."""
    if target_column is not None:
        try:
            target_indices = [info.column_index(target_column)]
        except KeyError as exc:
            raise ValueError(f"Unknown target column: {target_column}") from exc
    else:
        target_indices = [index for index, column in enumerate(info.columns) if column.editable]

    changes: list[PreviewChange] = []
    changed_rows = 0
    for row_index, key in enumerate(keys):
        row = session.fetch_row(info, key)
        if row is None:
            continue
        if row_overrides and key in row_overrides:
            values = list(row)
            for column, replacement in row_overrides[key].items():
                try:
                    values[info.column_index(column)] = replacement
                except KeyError:
                    continue
            row = tuple(values)
        row_ref: str | None = None
        row_changed = False
        for column_index in target_indices:
            old_value = row[column_index]
            if old_value is None or isinstance(old_value, (bytes, bytearray, memoryview)):
                continue
            old_text = old_value if isinstance(old_value, str) else str(old_value)
            try:
                new_text = spec.apply(old_text)
            except re.error as exc:
                raise ValueError(f"Invalid replacement: {exc}") from exc
            if new_text == old_text:
                continue
            if row_ref is None:
                if filtered:
                    row_ref = f"Match {row_index + 1} · {info.key_descriptor(key)}"
                else:
                    row_ref = f"Row {row_index + 1}"
            changes.append(
                PreviewChange(
                    row_ref=row_ref,
                    column=info.columns[column_index].name,
                    old=old_value,
                    new=new_text,
                    op="replace",
                    key=key,
                )
            )
            row_changed = True
        if row_changed:
            changed_rows += 1
    return BulkPreview(changes=changes, changed_rows=changed_rows)


def group_changes(changes: Sequence[PreviewChange]) -> list[tuple[tuple[Any, ...], dict[str, Any]]]:
    """Group cell changes by row locator for one UPDATE per row."""
    grouped: dict[tuple[Any, ...], dict[str, Any]] = {}
    for change in changes:
        if change.key is None:
            continue
        grouped.setdefault(change.key, {})[change.column] = change.new
    return list(grouped.items())


def apply_replace_changes(
    session: DatabaseSession, info: TableInfo, changes: Sequence[PreviewChange]
) -> None:
    """Apply previewed replacements in a single transaction."""
    session.write_rows(info, updates=group_changes(changes))
