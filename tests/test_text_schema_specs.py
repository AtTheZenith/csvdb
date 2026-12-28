"""Tests for text helpers, side-by-side diff, schema metadata, and filter/replace specs."""

from __future__ import annotations

import re

import pytest

from csvdb.diff import build_side_by_side_diff
from csvdb.schema import ColumnInfo, TableInfo, quote_ident, sqlite_affinity
from csvdb.specs import FilterSpec, ReplaceSpec, build_filter_spec, build_replace_spec
from csvdb.text import detect_eol, escape_preview, normalize_newlines, safe_filename, value_preview


# -- text ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", "\n"),
        ("plain", "\n"),
        ("a\nb", "\n"),
        ("a\r\nb", "\r\n"),
        ("a\rb", "\r"),
        ("a\r\nb\r\nc\nd", "\r\n"),
        ("a\nb\nc\rd", "\n"),
    ],
)
def test_detect_eol(text: str, expected: str) -> None:
    assert detect_eol(text) == expected


def test_normalize_newlines_mixed() -> None:
    assert normalize_newlines("a\r\nb\rc\nd") == "a\nb\nc\nd"


def test_value_preview_variants() -> None:
    assert value_preview(None) == "NULL"
    assert value_preview(b"abc") == "<BLOB 3 bytes>"
    assert value_preview("") == "(empty string)"
    assert value_preview("a\r\nb\tc") == "a⏎b⇥c"
    assert value_preview("abcdef", limit=4) == "abc…"


def test_escape_preview_variants() -> None:
    assert escape_preview(None) == "NULL"
    assert escape_preview(bytearray(b"xy")) == "<BLOB 2 bytes>"
    assert escape_preview("") == "(empty string)"
    assert escape_preview("a\r\nb\tc\nd") == "a␍␊b␉c␊d"
    assert escape_preview("abcdef", limit=4) == "abc…"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("plain", "plain"),
        ('a<b>c:"d"/e\\f|g?h*i', "a_b_c__d__e_f_g_h_i"),
        ("  trailing.  ", "trailing"),
        ("", "export"),
        ("***", "___"),
    ],
)
def test_safe_filename(raw: str, expected: str) -> None:
    assert safe_filename(raw) == expected


# -- diff ------------------------------------------------------------------


def test_diff_equal_text() -> None:
    left, right, added, deleted = build_side_by_side_diff("a\nb", "a\nb")
    assert left == ["  a", "  b"]
    assert right == ["  a", "  b"]
    assert (added, deleted) == (0, 0)


def test_diff_replace_delete_insert() -> None:
    left, right, added, deleted = build_side_by_side_diff("a\nb\nc", "a\nB\nc\nd")
    assert left == ["  a", "- b", "  c", "  "]
    assert right == ["  a", "+ B", "  c", "+ d"]
    assert (added, deleted) == (2, 1)
    assert len(left) == len(right)


def test_diff_empty_original() -> None:
    left, right, added, deleted = build_side_by_side_diff("", "x")
    assert left == ["- "]
    assert right == ["+ x"]
    assert (added, deleted) == (1, 1)


# -- schema ----------------------------------------------------------------


def test_quote_ident() -> None:
    assert quote_ident("plain") == '"plain"'
    assert quote_ident('weird "col"') == '"weird ""col"""'


@pytest.mark.parametrize(
    ("declared", "expected"),
    [
        ("INTEGER", "INTEGER"),
        ("int", "INTEGER"),
        ("BIGINT", "INTEGER"),
        ("TEXT", "TEXT"),
        ("VARCHAR(20)", "TEXT"),
        ("CLOB", "TEXT"),
        ("BLOB", "BLOB"),
        ("", "BLOB"),
        ("REAL", "REAL"),
        ("DOUBLE", "REAL"),
        ("FLOAT", "REAL"),
        ("NUMERIC", "NUMERIC"),
        ("DECIMAL(10,2)", "NUMERIC"),
        ("BOOLEAN", "NUMERIC"),
        ("DATE", "NUMERIC"),
    ],
)
def test_sqlite_affinity(declared: str, expected: str) -> None:
    assert sqlite_affinity(declared) == expected


def _column(name: str, declared: str = "TEXT", affinity: str = "TEXT", hidden: int = 0) -> ColumnInfo:
    return ColumnInfo(
        name=name,
        declared_type=declared,
        affinity=affinity,
        notnull=False,
        default=None,
        pk=0,
        hidden=hidden,
    )


def test_column_info_properties() -> None:
    editable = _column("body")
    assert editable.writable and editable.editable
    assert editable.type_label == "TEXT"
    assert not editable.is_generated and editable.read_only_reason == "read-only"

    integer = _column("num", "INTEGER", "INTEGER")
    assert integer.writable and not integer.editable

    generated = _column("upper", "TEXT", "TEXT", hidden=3)
    assert not generated.writable and not generated.editable
    assert generated.is_generated and generated.read_only_reason == "generated"

    virtual = _column("virt", "TEXT", "TEXT", hidden=2)
    assert virtual.is_generated

    untyped = _column("raw", "", "BLOB")
    assert untyped.type_label == "untyped"
    assert untyped.writable and not untyped.editable


def test_table_info_helpers() -> None:
    columns = (
        _column("id", "INTEGER", "INTEGER"),
        _column("body"),
        _column("upper", "TEXT", "TEXT", hidden=3),
    )
    info = TableInfo(
        name="t",
        columns=columns,
        locator_columns=("id",),
        uses_rowid=False,
        pk_columns=("id",),
        editable_columns=("body",),
        default_key_column="id",
    )
    assert info.column("body").name == "body"
    assert info.column_index("body") == 1
    with pytest.raises(KeyError):
        info.column("missing")
    with pytest.raises(KeyError):
        info.column_index("missing")
    assert info.key_descriptor((123,)) == "id=123"
    assert info.key_descriptor(("long value here",), limit=6) == "id=long …"


# -- specs -----------------------------------------------------------------


def test_filter_spec_substring_compilation() -> None:
    sensitive = build_filter_spec("substring", "Foo", None, True)
    assert sensitive.regex is None and sensitive.folded_pattern is None
    assert "all TEXT columns" in sensitive.describe(_dummy_info())
    insensitive = build_filter_spec("substring", "Foo", "body", False)
    assert insensitive.folded_pattern == "foo" and insensitive.regex is None
    described = insensitive.describe(_dummy_info())
    assert described == 'body contains "Foo"'


def test_filter_spec_regex_and_describe_truncation() -> None:
    spec = build_filter_spec("regex", "a.*", "body", False)
    assert spec.regex is not None and spec.regex.flags & re.IGNORECASE
    long_spec = build_filter_spec("exact", "x" * 60, "body", True)
    described = long_spec.describe(_dummy_info())
    assert described.endswith('…"')
    assert len(described) < 70


def test_filter_spec_validation() -> None:
    with pytest.raises(ValueError, match="Unknown filter mode"):
        build_filter_spec("fuzzy", "x", None, True)
    with pytest.raises(ValueError, match="Choose a column"):
        build_filter_spec("exact", "x", None, True)
    with pytest.raises(ValueError, match="Invalid regular expression"):
        build_filter_spec("regex", "(", None, True)


def _dummy_info() -> TableInfo:
    return TableInfo(
        name="t",
        columns=(_column("body"),),
        locator_columns=("rowid",),
        uses_rowid=True,
        pk_columns=(),
        editable_columns=("body",),
        default_key_column="body",
    )


def test_replace_spec_apply_variants() -> None:
    literal = build_replace_spec("foo", "bar", False, True)
    assert literal.apply("foo Foo foo") == "bar Foo bar"
    assert literal.regex is None

    insensitive = build_replace_spec("foo", r"\1", False, False)
    assert insensitive.regex is not None
    assert insensitive.apply("Foo foo") == r"\1 \1"

    regex = build_replace_spec(r"(\w+) (\w+)", r"\2 \1", True, True)
    assert regex.apply("hello world") == "world hello"


def test_replace_spec_validation() -> None:
    with pytest.raises(ValueError, match="cannot be empty"):
        build_replace_spec("", "x", False, True)
    with pytest.raises(ValueError, match="Invalid regular expression"):
        build_replace_spec("(", "x", True, True)
    spec = build_replace_spec("a", "b", True, True)
    assert isinstance(spec, ReplaceSpec)
    assert isinstance(build_filter_spec("exact", "", "body", True), FilterSpec)
