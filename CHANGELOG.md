# Changelog

All notable changes to csvdb are documented in this file.

## [Unreleased]

### Changed
- Row edits are auto-staged into an in-memory pending-edits buffer instead of being written cell-by-cell.
- The Edits tab provides a pending-change list plus final **Apply All** / **Discard All** actions.
- Bulk find/replace and CSV/JSONL import stage into the same pending-edits buffer before a final one-transaction apply.
- `QMainWindow::separator` now uses the same color as frame borders.
- Primary keys that cannot be safely edited (for example `INTEGER PRIMARY KEY` / autoincrement) are detected and marked read-only; TEXT primary keys remain editable and staged.
- Filtering previews staged working-copy values where applicable.

## [0.1.0]

### Added
- Initial packaged release: `csvdb-editor` distribution with `csvdb` console entry point.
- SQLite table/drow navigation, editable TEXT columns, live side-by-side cell diff.
- Transactional cell writes with timestamped backups before any write.
- Bulk find/replace preview/apply and CSV/JSONL import/export preview/apply.
- Row filtering, row scope lists, metadata chips, jump-to-row navigation.
- Dark theme and window/view settings persistence.
