"""CSV/JSONL export of selected table rows."""

from __future__ import annotations

import csv
import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .db import DatabaseSession
from .schema import TableInfo


def export_value(value: Any, column_name: str) -> Any:
    """Reject values that cannot be represented faithfully in CSV/JSONL."""
    if isinstance(value, (bytes, bytearray, memoryview)):
        raise ValueError(
            f"Column '{column_name}' contains a BLOB value. Export supports TEXT, numbers, and NULL only."
        )
    return value


def export_rows(
    session: DatabaseSession,
    info: TableInfo,
    keys: Sequence[tuple[Any, ...]],
    path: str | Path,
    fmt: str,
) -> int:
    """Atomically write rows to a CSV or JSONL file and return the row count."""
    if fmt not in ("csv", "jsonl"):
        raise ValueError(f"Unsupported export format: {fmt}")
    destination = Path(path)
    temp_path = destination.with_name(destination.name + ".tmp")
    count = 0
    try:
        with open(temp_path, "w", encoding="utf-8", newline="") as handle:
            if fmt == "csv":
                writer = csv.writer(handle, lineterminator="\n")
                writer.writerow([column.name for column in info.columns])
                for key in keys:
                    row = session.fetch_row(info, key)
                    if row is None:
                        continue
                    writer.writerow([export_value(value, column.name) for column, value in zip(info.columns, row)])
                    count += 1
            else:
                for key in keys:
                    row = session.fetch_row(info, key)
                    if row is None:
                        continue
                    obj = {column.name: export_value(value, column.name) for column, value in zip(info.columns, row)}
                    handle.write(json.dumps(obj, ensure_ascii=False) + "\n")
                    count += 1
        os.replace(temp_path, destination)
    except BaseException:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return count
