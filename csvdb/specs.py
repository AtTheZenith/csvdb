"""Filter/replace specifications and preview data structures."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .schema import TableInfo


@dataclass(frozen=True)
class FilterSpec:
    """Compiled row-filter description."""

    mode: str  # substring | regex | exact
    pattern: str
    column: str | None
    case_sensitive: bool
    regex: re.Pattern[str] | None = None
    folded_pattern: str | None = None

    def describe(self, info: TableInfo) -> str:
        """Short description for the filter summary label."""
        target = self.column if self.column is not None else "all TEXT columns"
        verb = {"substring": "contains", "regex": "matches regex", "exact": "equals"}[self.mode]
        shown = self.pattern.replace("\n", " ").replace("\r", " ")
        if len(shown) > 36:
            shown = shown[:35] + "…"
        return f'{target} {verb} "{shown}"'


def build_filter_spec(mode: str, pattern: str, column: str | None, case_sensitive: bool) -> FilterSpec:
    """Validate and compile a filter. Raises ValueError for invalid input."""
    if mode not in ("substring", "regex", "exact"):
        raise ValueError(f"Unknown filter mode: {mode}")
    if mode == "exact":
        if column is None:
            raise ValueError("Choose a column for a column-value filter.")
        return FilterSpec(mode=mode, pattern=pattern, column=column, case_sensitive=True)
    regex = None
    folded = None
    if mode == "regex":
        try:
            regex = re.compile(pattern, 0 if case_sensitive else re.IGNORECASE)
        except re.error as exc:
            raise ValueError(f"Invalid regular expression: {exc}") from exc
    elif not case_sensitive:
        folded = pattern.casefold()
    return FilterSpec(
        mode=mode,
        pattern=pattern,
        column=column,
        case_sensitive=case_sensitive,
        regex=regex,
        folded_pattern=folded,
    )


@dataclass(frozen=True)
class ReplaceSpec:
    """Compiled batch find-and-replace operation."""

    find: str
    replacement: str
    is_regex: bool
    case_sensitive: bool
    regex: re.Pattern[str] | None = None

    def apply(self, text: str) -> str:
        """Apply the replacement to one string; may raise re.error for bad replacement groups."""
        if self.is_regex:
            assert self.regex is not None
            return self.regex.sub(self.replacement, text)
        if self.case_sensitive:
            return text.replace(self.find, self.replacement)
        assert self.regex is not None
        return self.regex.sub(lambda _match: self.replacement, text)


def build_replace_spec(find: str, replacement: str, is_regex: bool, case_sensitive: bool) -> ReplaceSpec:
    """Validate and compile a replacement. Raises ValueError on bad patterns."""
    if find == "":
        raise ValueError("Find text cannot be empty.")
    flags = 0 if case_sensitive else re.IGNORECASE
    try:
        compiled = None if (not is_regex and case_sensitive) else re.compile(find if is_regex else re.escape(find), flags)
    except re.error as exc:
        raise ValueError(f"Invalid regular expression: {exc}") from exc
    return ReplaceSpec(
        find=find,
        replacement=replacement,
        is_regex=is_regex,
        case_sensitive=case_sensitive,
        regex=compiled,
    )


@dataclass(frozen=True)
class PreviewChange:
    """One cell-level change shown in the bulk/import preview table."""

    row_ref: str
    column: str
    old: Any
    new: Any
    op: str = "replace"  # replace | update | insert
    key: tuple[Any, ...] | None = None


@dataclass
class ImportPlan:
    """A previewed, uncommitted import."""

    key_column: str
    source_name: str
    updates: list[tuple[tuple[Any, ...], dict[str, Any]]]
    inserts: list[dict[str, Any]]
    preview: list[PreviewChange]
    update_rows: int
    insert_rows: int

    def has_changes(self) -> bool:
        """True when the plan would write at least one row."""
        return bool(self.updates or self.inserts)
