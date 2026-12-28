"""In-memory pending edit buffers, working copies, and transactional apply."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from .db import DatabaseSession
from .schema import TableInfo
from .specs import ImportPlan, PreviewChange

RowKey = tuple[Any, ...]
ValueMap = dict[str, Any]


@dataclass
class TableEditBuffer:
    """Auto-staged cell updates and imported inserts for one table."""

    table_name: str
    updates: dict[RowKey, ValueMap] = field(default_factory=dict)
    inserts: list[ValueMap] = field(default_factory=list)

    def has_changes(self) -> bool:
        """True when at least one row update or insert is pending."""
        return bool(self.inserts) or any(self.updates.values())

    def cell_count(self) -> int:
        """Number of pending cell values (update cells plus insert fields)."""
        return sum(len(values) for values in self.updates.values() if values) + sum(
            len(record) for record in self.inserts
        )

    def row_count(self) -> int:
        """Number of pending updated rows plus inserted rows."""
        return sum(1 for values in self.updates.values() if values) + len(self.inserts)

    def has_cell(self, key: RowKey, column: str) -> bool:
        return column in self.updates.get(key, {})

    def overlay_row(self, info: TableInfo, key: RowKey, row: tuple[Any, ...]) -> tuple[Any, ...]:
        """Return a copy of row with pending cell values applied."""
        values = self.updates.get(key)
        if not values:
            return row
        result = list(row)
        for column, new_value in values.items():
            try:
                result[info.column_index(column)] = new_value
            except KeyError:
                continue
        return tuple(result)

    def working_row(self, session: DatabaseSession, info: TableInfo, key: RowKey) -> tuple[Any, ...] | None:
        """Fetch the committed row and overlay its pending edits."""
        row = session.fetch_row(info, key)
        return None if row is None else self.overlay_row(info, key, row)

    def set_cell(
        self,
        session: DatabaseSession,
        info: TableInfo,
        key: RowKey,
        column: str,
        new_value: Any,
        base_row: tuple[Any, ...] | None = None,
    ) -> bool:
        """Stage one cell value; values equal to the DB baseline are un-staged.

        Returns False when the baseline row could not be fetched.
        """
        if base_row is None:
            base_row = session.fetch_row(info, key)
        if base_row is None:
            return False
        base_value = base_row[info.column_index(column)]
        if new_value == base_value:
            values = self.updates.get(key)
            if values is not None:
                values.pop(column, None)
                if not values:
                    self.updates.pop(key, None)
            return True
        self.updates.setdefault(key, {})[column] = new_value
        return True

    def discard_cell(self, key: RowKey, column: str) -> None:
        """Drop one pending cell edit if present."""
        values = self.updates.get(key)
        if values is None:
            return
        values.pop(column, None)
        if not values:
            self.updates.pop(key, None)

    def stage_preview_changes(
        self, session: DatabaseSession, info: TableInfo, changes: Sequence[PreviewChange]
    ) -> int:
        """Merge previewed bulk replacement cells into this buffer."""
        grouped: dict[RowKey, dict[str, Any]] = {}
        for change in changes:
            if change.key is None or change.op not in ("replace", "update"):
                continue
            grouped.setdefault(change.key, {})[change.column] = change.new
        staged = 0
        for key, values in grouped.items():
            base_row = session.fetch_row(info, key)
            for column, new_value in values.items():
                self._stage_normalized(session, info, key, column, new_value, base_row)
                staged += 1
        return staged

    def stage_import_plan(self, session: DatabaseSession, info: TableInfo, plan: ImportPlan) -> int:
        """Merge a previewed import plan's updates and inserts into this buffer."""
        staged = 0
        for key, values in plan.updates:
            base_row = session.fetch_row(info, key)
            for column, new_value in values.items():
                self._stage_normalized(session, info, key, column, new_value, base_row)
                staged += 1
        for record in plan.inserts:
            copied = dict(record)
            if copied in self.inserts:
                continue
            self.inserts.append(copied)
            staged += len(copied)
        return staged

    def _stage_normalized(
        self,
        session: DatabaseSession,
        info: TableInfo,
        key: RowKey,
        column: str,
        new_value: Any,
        base_row: tuple[Any, ...] | None,
    ) -> None:
        if base_row is not None:
            base_value = base_row[info.column_index(column)]
            if new_value == base_value:
                self.discard_cell(key, column)
                return
            self.updates.setdefault(key, {})[column] = new_value
            return
        self.updates.setdefault(key, {})[column] = new_value

    def discard_all(self) -> None:
        """Drop every pending update and insert."""
        self.updates.clear()
        self.inserts.clear()

    def preview_changes(
        self,
        session: DatabaseSession,
        info: TableInfo,
        ordered_keys: Sequence[RowKey] | None = None,
    ) -> list[PreviewChange]:
        """Build the row/column old-to-new list shown in the Edits tab."""
        changes: list[PreviewChange] = []
        keys = list(ordered_keys) if ordered_keys is not None else []
        seen: set[RowKey] = set()
        for key in keys:
            if key in seen or key not in self.updates:
                continue
            seen.add(key)
            self._append_update_changes(session, info, key, changes)
        for key in self.updates:
            if key not in seen:
                self._append_update_changes(session, info, key, changes)
        for number, record in enumerate(self.inserts, start=1):
            row_ref = f"Insert #{number}"
            columns = sorted(record, key=lambda name: self._column_order(info, name))
            for column in columns:
                changes.append(
                    PreviewChange(
                        row_ref=row_ref,
                        column=column,
                        old=None,
                        new=record[column],
                        op="insert",
                        key=None,
                    )
                )
        return changes

    def _append_update_changes(
        self,
        session: DatabaseSession,
        info: TableInfo,
        key: RowKey,
        changes: list[PreviewChange],
    ) -> None:
        values = self.updates.get(key)
        if not values:
            return
        try:
            base_row = session.fetch_row(info, key)
        except Exception:
            base_row = None
        row_ref = f"Row · {info.key_descriptor(key, 40)}"
        for column in sorted(values, key=lambda name: self._column_order(info, name)):
            if base_row is not None:
                old_value = base_row[info.column_index(column)]
            else:
                old_value = None
            changes.append(
                PreviewChange(
                    row_ref=row_ref,
                    column=column,
                    old=old_value,
                    new=values[column],
                    op="update",
                    key=key,
                )
            )

    @staticmethod
    def _column_order(info: TableInfo, column: str) -> int:
        try:
            return info.column_index(column)
        except KeyError:
            return len(info.columns)

    def apply(self, session: DatabaseSession, info: TableInfo) -> None:
        """Write every pending update and insert in one transaction."""
        updates = [(key, dict(values)) for key, values in self.updates.items() if values]
        inserts = [dict(record) for record in self.inserts]
        session.write_rows(info, updates=updates, inserts=inserts)

    def applied_keys(self, info: TableInfo) -> list[RowKey]:
        """Candidate row locators to reselect after apply, new keys first."""
        result: list[RowKey] = []
        for key, values in self.updates.items():
            if not values:
                continue
            if not info.uses_rowid:
                new_key = tuple(values.get(column, old) for column, old in zip(info.locator_columns, key))
                result.append(new_key)
            result.append(key)
        for record in self.inserts:
            if info.uses_rowid:
                continue
            if all(column in record for column in info.locator_columns):
                result.append(tuple(record[column] for column in info.locator_columns))
        return result


def base_value(row: tuple[Any, ...] | None, info: TableInfo, column: str) -> Any:
    """Return one cell from a base row, or None when the row is unavailable."""
    if row is None:
        return None
    try:
        return row[info.column_index(column)]
    except KeyError:
        return None
