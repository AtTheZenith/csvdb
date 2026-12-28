"""CSV/JSONL import: parsing, type coercion, preview planning, and atomic apply."""

from __future__ import annotations

import csv
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .db import DatabaseSession
from .schema import ColumnInfo, TableInfo
from .specs import ImportPlan, PreviewChange
from .text import value_preview

ParsedRecord = tuple[int, dict[str, Any]]


class ImportValidationError(ValueError):
    """Raised when an import file or key column cannot be turned into a safe plan."""


def parse_import_file(path: str | Path, fmt: str, info: TableInfo) -> list[ParsedRecord]:
    """Read a CSV or JSONL file into (line_number, {column: raw_value}) records."""
    source_path = Path(path)
    all_by_lower = {column.name.casefold(): column for column in info.columns}
    records: list[ParsedRecord] = []
    if fmt == "csv":
        with open(source_path, "r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle)
            try:
                header = next(reader)
            except StopIteration as exc:
                raise ImportValidationError("The import file is empty.") from exc
            if not header or all(name == "" for name in header):
                raise ImportValidationError("The CSV file has no header row.")
            mapped: list[ColumnInfo] = []
            seen_columns: set[str] = set()
            for header_name in header:
                column = all_by_lower.get(header_name.casefold())
                if column is None:
                    raise ImportValidationError(f"Unknown column '{header_name}' in the CSV header.")
                if not column.writable:
                    raise ImportValidationError(
                        f"Column '{column.name}' is generated/read-only and cannot be imported."
                    )
                if column.name in seen_columns:
                    raise ImportValidationError(f"Column '{column.name}' appears more than once in the CSV header.")
                seen_columns.add(column.name)
                mapped.append(column)
            for line_number, raw_row in enumerate(reader, start=2):
                if not raw_row:
                    continue  # completely blank physical line
                if len(raw_row) != len(mapped):
                    raise ImportValidationError(
                        f"CSV line {line_number} has {len(raw_row)} field(s); expected {len(mapped)}."
                    )
                records.append((line_number, {column.name: value for column, value in zip(mapped, raw_row)}))
    elif fmt == "jsonl":
        with open(source_path, "r", encoding="utf-8-sig", newline="") as handle:
            for line_number, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ImportValidationError(
                        f"JSONL line {line_number} is not valid JSON: {exc.msg}."
                    ) from exc
                if not isinstance(obj, dict):
                    raise ImportValidationError(f"JSONL line {line_number} must contain a JSON object.")
                record: dict[str, Any] = {}
                for raw_key, raw_value in obj.items():
                    key_text = str(raw_key)
                    column = all_by_lower.get(key_text.casefold())
                    if column is None:
                        raise ImportValidationError(f"Unknown column '{key_text}' on JSONL line {line_number}.")
                    if not column.writable:
                        raise ImportValidationError(
                            f"Column '{column.name}' is generated/read-only and cannot be imported."
                        )
                    if column.name in record:
                        raise ImportValidationError(
                            f"Column '{column.name}' appears more than once on JSONL line {line_number}."
                        )
                    record[column.name] = raw_value
                records.append((line_number, record))
    else:
        raise ImportValidationError(f"Unsupported import format: {fmt}")
    if not records:
        raise ImportValidationError("The import file has no data rows.")
    return records


def prepare_import_value(raw_value: Any, column: ColumnInfo, source: str) -> Any:
    """Coerce a CSV/JSON value for binding to a specific SQLite column."""
    if raw_value is None:
        return None
    if source == "csv" and isinstance(raw_value, str) and raw_value == "" and not column.editable:
        return None
    if column.editable and column.affinity in ("INTEGER", "REAL", "NUMERIC"):
        # Numeric columns are edited like CSV cells but still coerce values
        # so SQLite keeps the column's affinity intact.
        if isinstance(raw_value, bool):
            return int(raw_value)
        if isinstance(raw_value, int):
            return raw_value
        if isinstance(raw_value, float):
            if column.affinity == "INTEGER":
                if raw_value.is_integer():
                    return int(raw_value)
                raise ValueError(f"expected an integer, got {raw_value!r}")
            return raw_value
        if isinstance(raw_value, str):
            text = raw_value.strip()
            if text == "":
                return None
            if column.affinity == "INTEGER":
                try:
                    return int(text, 10)
                except ValueError as exc:
                    raise ValueError(f"expected an integer, got {raw_value!r}") from exc
            if column.affinity == "REAL":
                try:
                    return float(text)
                except ValueError as exc:
                    raise ValueError(f"expected a real number, got {raw_value!r}") from exc
            try:
                return int(text, 10)
            except ValueError:
                try:
                    return float(text)
                except ValueError:
                    return raw_value
        raise ValueError("expected a number or text value")
    if column.editable:
        if isinstance(raw_value, str):
            return raw_value
        if isinstance(raw_value, bool):
            return "true" if raw_value else "false"
        if isinstance(raw_value, (int, float)):
            return str(raw_value)
        raise ValueError("expected a text, number, or boolean value")
    if isinstance(raw_value, bool):
        raw_value = int(raw_value)
    if column.affinity == "INTEGER":
        if isinstance(raw_value, int):
            return raw_value
        if isinstance(raw_value, float):
            if raw_value.is_integer():
                return int(raw_value)
            raise ValueError("expected an integer")
        if isinstance(raw_value, str):
            text = raw_value.strip()
            if text == "":
                return None
            try:
                return int(text, 10)
            except ValueError as exc:
                raise ValueError(f"expected an integer, got {raw_value!r}") from exc
        raise ValueError("expected an integer")
    if column.affinity == "REAL":
        if isinstance(raw_value, (int, float)):
            return float(raw_value)
        if isinstance(raw_value, str):
            text = raw_value.strip()
            if text == "":
                return None
            try:
                return float(text)
            except ValueError as exc:
                raise ValueError(f"expected a real number, got {raw_value!r}") from exc
        raise ValueError("expected a real number")
    if column.affinity == "NUMERIC":
        if isinstance(raw_value, (int, float)):
            return raw_value
        if isinstance(raw_value, str):
            text = raw_value.strip()
            if text == "":
                return None
            try:
                return int(text, 10)
            except ValueError:
                try:
                    return float(text)
                except ValueError:
                    return raw_value
        raise ValueError("expected a number or text value")
    if isinstance(raw_value, (str, int, float)):
        return raw_value
    raise ValueError("expected a text or number value")


def build_import_plan(
    session: DatabaseSession,
    info: TableInfo,
    records: Sequence[ParsedRecord],
    source: str,
    key_column: str,
    source_name: str,
) -> ImportPlan:
    """Validate every record and build a preview plan against the current table."""
    try:
        key_info = info.column(key_column)
    except KeyError as exc:
        raise ImportValidationError(
            f"Key column '{key_column}' does not exist in table '{info.name}'."
        ) from exc
    if not key_info.writable:
        raise ImportValidationError(f"Key column '{key_column}' is generated/read-only.")

    seen_keys: dict[Any, int] = {}
    updates: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    inserts: list[dict[str, Any]] = []
    preview: list[PreviewChange] = []
    update_rows = 0
    insert_rows = 0

    for line_number, raw_record in records:
        if key_column not in raw_record:
            raise ImportValidationError(f"Line {line_number}: missing key column '{key_column}'.")
        try:
            key_value = prepare_import_value(raw_record[key_column], key_info, source)
        except ValueError as exc:
            raise ImportValidationError(f"Line {line_number}, key column '{key_column}': {exc}") from exc
        if key_value is None:
            raise ImportValidationError(f"Line {line_number}: key column '{key_column}' is NULL or empty.")
        try:
            hash(key_value)
        except TypeError as exc:
            raise ImportValidationError(
                f"Line {line_number}: key column '{key_column}' must be a scalar value."
            ) from exc
        if key_value in seen_keys:
            raise ImportValidationError(
                f"Duplicate key {key_value!r} on lines {seen_keys[key_value]} and {line_number}."
            )
        seen_keys[key_value] = line_number

        prepared: dict[str, Any] = {}
        for column_name, raw_value in raw_record.items():
            try:
                column = info.column(column_name)
            except KeyError as exc:
                raise ImportValidationError(
                    f"Line {line_number}: unknown column '{column_name}'."
                ) from exc
            try:
                prepared[column_name] = prepare_import_value(raw_value, column, source)
            except ValueError as exc:
                raise ImportValidationError(f"Line {line_number}, column '{column_name}': {exc}") from exc
        prepared[key_column] = key_value

        matches = session.fetch_rows_by_column(info, key_column, key_value, limit=2)
        if len(matches) > 1:
            raise ImportValidationError(
                f"Key column '{key_column}' is not unique: multiple rows match {key_value!r} "
                f"(line {line_number}). Choose a unique key column."
            )
        if not matches:
            insert_rows += 1
            inserts.append(prepared)
            for column_name, new_value in prepared.items():
                preview.append(
                    PreviewChange(
                        row_ref=f"Insert #{insert_rows}",
                        column=column_name,
                        old=None,
                        new=new_value,
                        op="insert",
                    )
                )
            continue

        key_tuple, old_row = matches[0]
        row_changes: dict[str, Any] = {}
        for column_name, new_value in prepared.items():
            column_index = info.column_index(column_name)
            old_value = old_row[column_index]
            if str(old_value) != str(new_value):
                row_changes[column_name] = new_value
        if not row_changes:
            continue
        update_rows += 1
        updates.append((key_tuple, row_changes))
        key_display = value_preview(key_value, 40)
        for column_name, new_value in row_changes.items():
            column_index = info.column_index(column_name)
            preview.append(
                PreviewChange(
                    row_ref=f"Update · {key_column}={key_display}",
                    column=column_name,
                    old=old_row[column_index],
                    new=new_value,
                    op="update",
                )
            )

    return ImportPlan(
        key_column=key_column,
        source_name=source_name,
        updates=updates,
        inserts=inserts,
        preview=preview,
        update_rows=update_rows,
        insert_rows=insert_rows,
    )


def apply_import_plan(session: DatabaseSession, info: TableInfo, plan: ImportPlan) -> None:
    """Apply a previewed import in one transaction."""
    session.write_rows(info, updates=plan.updates, inserts=plan.inserts)
