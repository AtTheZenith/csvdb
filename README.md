# csvdb

Treat your SQLite database like a CSV file, with ergonomic inline text editing. csvdb is a PySide6 desktop editor for browsing tables, editing writable `TEXT` cells, filtering rows, previewing bulk replacements, and importing or exporting CSV/JSONL data.

The distribution name is **`csvdb-editor`**; the command, import package, and module are **`csvdb`**.

## Install

Requires Python 3.12 or newer.

```bash
pip install csvdb-editor
# or, with uv:
uv tool install csvdb-editor

# run from PyPI without installing:
uvx --from csvdb-editor csvdb
```

For local development:

```bash
pip install -e .
# or, with uv:
uv pip install -e .
```

Development dependencies (pytest):

```bash
pip install -e ".[dev]"
```

## Run

```bash
csvdb
csvdb path/to/database.db
python -m csvdb path/to/database.db
```

## Features

- **Dynamic schema discovery**: tables, columns, primary keys, generated columns, `WITHOUT ROWID` tables, and composite keys are read from SQLite at runtime. There are no hardcoded database paths or schemas.
- **Row Edit**: edit writable `TEXT`-affinity columns in a multiline editor. Generated and other read-only columns are shown as metadata and cannot be written.
- **Line-ending preservation**: each edited cell keeps the line-ending style it had when loaded (`CRLF`, `CR`, or `LF`).
- **Row scope and filtering**: filter the current table with case-sensitive or case-insensitive substring, regular expression, or exact-value matching across all `TEXT` columns or one chosen column.
- **Bulk Pass**: preview literal or regex find/replace changes before applying them, either across the filtered set or all rows. Replacement backreferences work for regex mode; literal mode treats the replacement as plain text.
- **Import preview**: load CSV or JSONL, choose a key column, and preview updates and inserts before committing. Key columns must exist, be readable, and uniquely identify existing rows. Unknown, duplicate, or generated/read-only columns are rejected with line-specific errors.
- **Export**: write all rows or the current filtered set to CSV or JSONL. BLOB values are rejected with a clear message instead of being corrupted.
- **Side-by-side diff**: compare the current editor text with the database value live.
- **Recent databases, dark theme, and persistent view settings**: line wrapping, monospace/prose editor fonts, and font size are remembered.

## Data safety

- Opening a database creates a timestamped backup next to it: `<dbname>.bak.YYYYMMDD_HHMMSS`.
- Bulk replacements and imports create a timestamped backup immediately before writing.
- A bulk replacement or import always requires confirmation after previewing.
- Single-cell saves use parameterized SQL and are serialized in a transaction; bulk and import writes are transactional.
- Unsaved editor changes are guarded when switching rows, switching tables, applying or clearing filters, opening another database, or closing the window. On close or database switch you can save, discard, or cancel.

## Import/export formats

- **CSV**: the first row is a header. Column names match case-insensitively. Empty fields map to `NULL` for non-text-affinity columns and to an empty string for writable `TEXT` cells.
- **JSONL**: each non-empty line is a JSON object. Values are coerced to the column affinity; booleans become `true`/`false` strings for text cells and integers for numeric cells.
- **Export**: CSV uses UTF-8 with standard quoting; JSONL emits one JSON object per row. Export writes through a temporary file and replaces the destination only after the full export succeeds.

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl+O` | Open database |
| `Ctrl+S` | Save current cell |
| `Ctrl+Q` | Quit |
| `Ctrl++` / `Ctrl+=` | Increase editor font size |
| `Ctrl+-` | Decrease editor font size |
| `Ctrl+0` | Reset editor font size |

## Development

The source is organized into a package with a thin Qt layer:

```text
csvdb/
  app.py            Application bootstrap and CLI
  db.py             SQLite session, schema access, transactional writes, backups
  text.py           Line-ending detection/preservation and preview helpers
  schema.py         Table/column metadata and affinity rules
  specs.py          Filter, replace, and import/export specs
  diff.py           Character diff helpers
  filtering.py      Row filtering
  bulk.py           Bulk replacement preview/grouping/apply
  importing.py      CSV/JSONL parsing, validation, import plans, apply
  exporting.py      CSV/JSONL export
  ui/               Panels, models, styling, and MainWindow orchestration
tests/              Pytest suite (core logic and offscreen Qt integration)
```

Run the tests:

```bash
pytest
```

The UI tests set `QT_QPA_PLATFORM=offscreen` and use a temporary ini `QSettings` file, so they do not touch the user's real settings or require a display.
