"""SQLite access layer: schema discovery, row locators, backups, and transactions."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any, TypeVar

from .schema import ColumnInfo, TableInfo, quote_ident, sqlite_affinity

T = TypeVar("T")


class WriteConflictError(RuntimeError):
    """Raised when an UPDATE no longer matches exactly one row."""


class DatabaseSession:
    """Small, explicit SQLite helper. All identifiers are quoted; values are bound."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.conn = sqlite3.connect(str(path), isolation_level=None)
        self.conn.execute("PRAGMA busy_timeout = 5000")

    def close(self) -> None:
        """Close the connection."""
        self.conn.close()

    def list_tables(self) -> list[str]:
        """Return user tables, excluding SQLite's internal tables."""
        rows = self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name COLLATE NOCASE"
        ).fetchall()
        return [str(row[0]) for row in rows]

    def create_backup(self) -> Path:
        """Write a timestamped, transactionally consistent copy next to the DB."""
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        stem = f"{self.path.name}.bak.{stamp}"
        destination = self.path.with_name(stem)
        suffix = 1
        while destination.exists():
            destination = self.path.with_name(f"{stem}_{suffix}")
            suffix += 1
        destination_conn = sqlite3.connect(str(destination))
        try:
            self.conn.backup(destination_conn)
        except BaseException:
            destination_conn.close()
            try:
                destination.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        destination_conn.close()
        return destination

    def describe_table(self, table_name: str) -> TableInfo:
        """Introspect columns, primary key, editable TEXT columns, and a row locator."""
        rows = self.conn.execute(
            'SELECT cid, name, type, "notnull", dflt_value, pk, hidden '
            "FROM pragma_table_xinfo(?) ORDER BY cid",
            (table_name,),
        ).fetchall()
        table_row = self.conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table_name,)
        ).fetchone()
        table_sql = str(table_row[0] or "") if table_row is not None else ""
        has_autoincrement = "AUTOINCREMENT" in table_sql.upper()
        columns: list[ColumnInfo] = []
        for _cid, name, declared_type, notnull, default, pk, hidden in rows:
            hidden_int = int(hidden)
            if hidden_int == 1:
                continue  # hidden virtual-table columns are internal, not user data
            columns.append(
                ColumnInfo(
                    name=str(name),
                    declared_type=str(declared_type or ""),
                    affinity=sqlite_affinity(str(declared_type or "")),
                    notnull=bool(notnull),
                    default=None if default is None else str(default),
                    pk=int(pk),
                    hidden=hidden_int,
                    auto_increment=has_autoincrement and int(pk) > 0,
                )
            )
        if not columns:
            raise ValueError(f"Table '{table_name}' has no visible columns.")
        pk_columns = tuple(name for _pk, name in sorted((c.pk, c.name) for c in columns if c.pk > 0))

        locator: tuple[str, ...] = ()
        uses_rowid = False
        lower_names = {column.name.casefold() for column in columns}
        for alias in ("rowid", "_rowid_", "oid"):
            if alias in lower_names:
                continue
            try:
                self.conn.execute(f"SELECT {alias} FROM {quote_ident(table_name)} LIMIT 0")
            except sqlite3.OperationalError:
                continue
            locator = (alias,)
            uses_rowid = True
            break
        if not locator and pk_columns:
            locator = pk_columns

        editable = tuple(column.name for column in columns if column.editable)
        default_key = pk_columns[0] if pk_columns else columns[0].name
        return TableInfo(
            name=table_name,
            columns=tuple(columns),
            locator_columns=locator,
            uses_rowid=uses_rowid,
            pk_columns=pk_columns,
            editable_columns=editable,
            default_key_column=default_key,
        )

    def _locator_sql(self, info: TableInfo) -> str:
        return ", ".join(quote_ident(column) for column in info.locator_columns)

    def _columns_sql(self, info: TableInfo) -> str:
        return ", ".join(quote_ident(column.name) for column in info.columns)

    def fetch_keys(self, info: TableInfo) -> list[tuple[Any, ...]]:
        """Return ordered row locator values for the whole table."""
        locator_sql = self._locator_sql(info)
        sql = f"SELECT {locator_sql} FROM {quote_ident(info.name)} ORDER BY {locator_sql}"
        return [tuple(row) for row in self.conn.execute(sql)]

    def fetch_row(self, info: TableInfo, key: tuple[Any, ...]) -> tuple[Any, ...] | None:
        """Fetch one row's column values using its locator values."""
        where = " AND ".join(f"{quote_ident(column)} = ?" for column in info.locator_columns)
        sql = f"SELECT {self._columns_sql(info)} FROM {quote_ident(info.name)} WHERE {where} LIMIT 1"
        row = self.conn.execute(sql, list(key)).fetchone()
        return None if row is None else tuple(row)

    def fetch_rows_by_column(
        self, info: TableInfo, column: str, value: Any, limit: int = 2
    ) -> list[tuple[tuple[Any, ...], tuple[Any, ...]]]:
        """Find rows whose column equals value; returns (locator, values) pairs."""
        locator_sql = self._locator_sql(info)
        columns_sql = self._columns_sql(info)
        sql = (
            f"SELECT {locator_sql}, {columns_sql} FROM {quote_ident(info.name)} "
            f"WHERE {quote_ident(column)} = ? LIMIT ?"
        )
        locator_count = len(info.locator_columns)
        result: list[tuple[tuple[Any, ...], tuple[Any, ...]]] = []
        for raw in self.conn.execute(sql, (value, limit)):
            result.append((tuple(raw[:locator_count]), tuple(raw[locator_count:])))
        return result

    def iter_rows_with_keys(self, info: TableInfo) -> Iterator[tuple[tuple[Any, ...], tuple[Any, ...]]]:
        """Stream (locator, values) pairs in table order."""
        locator_sql = self._locator_sql(info)
        columns_sql = self._columns_sql(info)
        sql = f"SELECT {locator_sql}, {columns_sql} FROM {quote_ident(info.name)} ORDER BY {locator_sql}"
        locator_count = len(info.locator_columns)
        cursor = self.conn.execute(sql)
        for raw in cursor:
            yield tuple(raw[:locator_count]), tuple(raw[locator_count:])

    def run_transaction(self, action: Callable[[sqlite3.Connection], T]) -> T:
        """Run action inside BEGIN IMMEDIATE ... COMMIT, rolling back on any error."""
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            result = action(self.conn)
            self.conn.execute("COMMIT")
            return result
        except BaseException:
            try:
                self.conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise

    def write_rows(
        self,
        info: TableInfo,
        updates: Iterable[tuple[tuple[Any, ...], dict[str, Any]]] = (),
        inserts: Iterable[dict[str, Any]] = (),
    ) -> None:
        """Apply updates and inserts atomically; every update must match exactly one row."""
        table_sql = quote_ident(info.name)
        where_sql = " AND ".join(f"{quote_ident(column)} = ?" for column in info.locator_columns)

        def action(conn: sqlite3.Connection) -> None:
            for key, column_values in updates:
                if not column_values:
                    continue
                columns = list(column_values.keys())
                set_sql = ", ".join(f"{quote_ident(column)} = ?" for column in columns)
                sql = f"UPDATE {table_sql} SET {set_sql} WHERE {where_sql}"
                params = [column_values[column] for column in columns] + list(key)
                cursor = conn.execute(sql, params)
                if cursor.rowcount != 1:
                    raise WriteConflictError(
                        f"Expected to update exactly one row for key {key!r}, but matched {cursor.rowcount}. "
                        "The database may have changed externally; the transaction was rolled back."
                    )
            for record in inserts:
                columns = list(record.keys())
                if columns:
                    column_sql = ", ".join(quote_ident(column) for column in columns)
                    placeholders = ", ".join("?" for _ in columns)
                    sql = f"INSERT INTO {table_sql} ({column_sql}) VALUES ({placeholders})"
                    conn.execute(sql, [record[column] for column in columns])
                else:
                    conn.execute(f"INSERT INTO {table_sql} DEFAULT VALUES")

        self.run_transaction(action)
