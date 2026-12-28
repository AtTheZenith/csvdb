"""Tests for CSV/JSONL import planning and CSV/JSONL export."""

from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path

import pytest

from csvdb.db import DatabaseSession
from csvdb.exporting import export_rows, export_value
from csvdb.importing import (
    ImportValidationError,
    apply_import_plan,
    build_import_plan,
    parse_import_file,
    prepare_import_value,
)
from csvdb.schema import ColumnInfo
from csvdb.specs import ImportPlan


# -- parsing ---------------------------------------------------------------


def test_parse_csv_bom_case_insensitive_and_blank_lines(
    tmp_path: Path, session: DatabaseSession
) -> None:
    info = session.describe_table("verses")
    path = tmp_path / "rows.csv"
    path.write_text("\ufeffID,TEXT,note\n4,four,fourth\n\n5,five,fifth\n", encoding="utf-8")
    assert parse_import_file(path, "csv", info) == [
        (2, {"id": "4", "text": "four", "note": "fourth"}),
        (4, {"id": "5", "text": "five", "note": "fifth"}),
    ]
    assert parse_import_file(str(path), "csv", info)[0][0] == 2


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("", "empty"),
        ("id,text\n", "no data rows"),
        ("id,bogus\n1,x\n", "Unknown column 'bogus'"),
        ("id,text\n1,x,extra\n", "line 2 has 3 field"),
        ("text,text\n1,2\n", "appears more than once"),
    ],
)
def test_parse_csv_validation_errors(
    tmp_path: Path, session: DatabaseSession, content: str, message: str
) -> None:
    info = session.describe_table("verses")
    path = tmp_path / "bad.csv"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ImportValidationError, match=message):
        parse_import_file(path, "csv", info)


def test_parse_csv_rejects_generated_column(tmp_path: Path, session: DatabaseSession) -> None:
    info = session.describe_table("computed")
    path = tmp_path / "gen.csv"
    path.write_text("id,text,upper_text\n2,two,TWO\n", encoding="utf-8")
    with pytest.raises(ImportValidationError, match="generated/read-only"):
        parse_import_file(path, "csv", info)


def test_parse_jsonl_skips_blank_lines_and_keeps_types(tmp_path: Path, session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    path = tmp_path / "rows.jsonl"
    path.write_text(
        '\n{"ID": 4, "text": "four", "num": 40}\n\n{"id": 5, "text": "five"}\n',
        encoding="utf-8",
    )
    records = parse_import_file(path, "jsonl", info)
    assert records[0] == (2, {"id": 4, "text": "four", "num": 40})
    assert records[1] == (4, {"id": 5, "text": "five"})


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("{bad json}\n", "line 1 is not valid JSON"),
        ("[1, 2]\n", "line 1 must contain a JSON object"),
        ('{"bogus": 1}\n', "Unknown column 'bogus'"),
        ('{"text": "a", "TEXT": "b"}\n', "appears more than once"),
    ],
)
def test_parse_jsonl_validation_errors(
    tmp_path: Path, session: DatabaseSession, content: str, message: str
) -> None:
    info = session.describe_table("verses")
    path = tmp_path / "bad.jsonl"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ImportValidationError, match=message):
        parse_import_file(path, "jsonl", info)


def test_parse_rejects_unknown_format(tmp_path: Path, session: DatabaseSession) -> None:
    with pytest.raises(ImportValidationError, match="Unsupported import format"):
        parse_import_file(tmp_path / "x.tsv", "tsv", session.describe_table("verses"))


# -- value coercion --------------------------------------------------------


def test_prepare_import_value_editable_text(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    text = info.column("text")
    assert prepare_import_value(None, text, "csv") is None
    assert prepare_import_value("", text, "csv") == ""
    assert prepare_import_value("hello", text, "jsonl") == "hello"
    assert prepare_import_value(True, text, "jsonl") == "true"
    assert prepare_import_value(False, text, "jsonl") == "false"
    assert prepare_import_value(42, text, "jsonl") == "42"
    assert prepare_import_value(1.5, text, "jsonl") == "1.5"
    with pytest.raises(ValueError, match="expected a text, number, or boolean"):
        prepare_import_value(["a"], text, "jsonl")


def test_prepare_import_value_typed_columns(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    num = info.column("num")
    assert prepare_import_value(" 12 ", num, "csv") == 12
    assert prepare_import_value("", num, "csv") is None
    assert prepare_import_value("  ", num, "csv") is None
    assert prepare_import_value(None, num, "jsonl") is None
    assert prepare_import_value(3.0, num, "jsonl") == 3
    assert prepare_import_value(True, num, "jsonl") == 1
    assert prepare_import_value("12", num, "jsonl") == 12
    with pytest.raises(ValueError, match="expected an integer"):
        prepare_import_value("1.5", num, "csv")
    with pytest.raises(ValueError, match="expected an integer"):
        prepare_import_value(3.5, num, "jsonl")

    real = ColumnInfo("score", "REAL", "REAL", False, None, 0, 0)
    assert prepare_import_value("2", real, "csv") == 2.0
    assert prepare_import_value(2, real, "jsonl") == 2.0
    assert prepare_import_value("", real, "csv") is None
    with pytest.raises(ValueError, match="expected a real number"):
        prepare_import_value("nope", real, "csv")

    numeric = ColumnInfo("value", "NUMERIC", "NUMERIC", False, None, 0, 0)
    assert prepare_import_value("12", numeric, "csv") == 12
    assert prepare_import_value("1.5", numeric, "csv") == 1.5
    assert prepare_import_value("abc", numeric, "csv") == "abc"
    assert prepare_import_value("", numeric, "csv") is None
    with pytest.raises(ValueError, match="expected a number or text value"):
        prepare_import_value([], numeric, "jsonl")

    generated = session.describe_table("computed").column("upper_text")
    assert prepare_import_value("abc", generated, "csv") == "abc"
    assert prepare_import_value("", generated, "csv") is None
    assert prepare_import_value(12, generated, "jsonl") == 12


# -- planning and applying -------------------------------------------------


def test_build_import_plan_update_and_insert(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    records = [
        (2, {"id": "3", "text": "NEW THREE", "note": "changed", "num": "33"}),
        (3, {"id": "4", "text": "four", "note": "inserted", "num": "44"}),
    ]
    plan = build_import_plan(session, info, records, "csv", "id", "imp.csv")
    assert plan.key_column == "id"
    assert plan.source_name == "imp.csv"
    assert plan.update_rows == 1 and plan.insert_rows == 1 and plan.has_changes()
    assert plan.updates == [((3,), {"text": "NEW THREE", "note": "changed", "num": 33})]
    assert plan.inserts == [{"id": 4, "text": "four", "note": "inserted", "num": 44}]
    assert [change.op for change in plan.preview] == ["update", "update", "update", "insert", "insert", "insert", "insert"]
    assert plan.preview[0].row_ref == "Update · id=3"
    assert plan.preview[0].old == "baz three" and plan.preview[0].new == "NEW THREE"
    assert plan.preview[3].row_ref == "Insert #1"

    apply_import_plan(session, info, plan)
    assert session.fetch_row(info, (3,)) == (3, "NEW THREE", "changed", 33, b"abc")
    assert session.fetch_row(info, (4,)) == (4, "four", "inserted", 44, None)


def test_build_import_plan_no_changes(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    records = [(2, {"id": "2", "text": "foo two", "note": "second", "num": "20"})]
    plan = build_import_plan(session, info, records, "csv", "id", "same.csv")
    assert not plan.has_changes()
    assert plan.preview == [] and plan.updates == [] and plan.inserts == []


def test_build_import_plan_duplicate_file_keys(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    records = [
        (2, {"id": "4", "text": "a"}),
        (3, {"id": "4", "text": "b"}),
    ]
    with pytest.raises(ImportValidationError, match="Duplicate key 4 on lines 2 and 3"):
        build_import_plan(session, info, records, "csv", "id", "dup.csv")

    coerced = [(2, {"id": "4", "text": "a"}), (3, {"id": 4, "text": "b"})]
    with pytest.raises(ImportValidationError, match="Duplicate key 4"):
        build_import_plan(session, info, coerced, "jsonl", "id", "dup.jsonl")


def test_build_import_plan_key_validation(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    with pytest.raises(ImportValidationError, match="Key column 'missing' does not exist"):
        build_import_plan(session, info, [(2, {"id": "4"})], "csv", "missing", "x.csv")
    with pytest.raises(ImportValidationError, match="is generated/read-only"):
        computed = session.describe_table("computed")
        build_import_plan(session, computed, [(2, {"upper_text": "X"})], "csv", "upper_text", "x.csv")
    with pytest.raises(ImportValidationError, match="Line 2: missing key column 'id'"):
        build_import_plan(session, info, [(2, {"text": "x"})], "csv", "id", "x.csv")
    with pytest.raises(ImportValidationError, match="is NULL or empty"):
        build_import_plan(session, info, [(2, {"id": "", "text": "x"})], "csv", "id", "x.csv")
    with pytest.raises(ImportValidationError, match="Line 2, key column 'id': expected an integer"):
        build_import_plan(session, info, [(2, {"id": "abc", "text": "x"})], "csv", "id", "x.csv")


def test_build_import_plan_unknown_column_and_value_error(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    with pytest.raises(ImportValidationError, match="Line 2: unknown column 'bogus'"):
        build_import_plan(session, info, [(2, {"id": "4", "bogus": "x"})], "csv", "id", "x.csv")
    with pytest.raises(ImportValidationError, match=r"Line 2, column 'num': expected an integer"):
        build_import_plan(session, info, [(2, {"id": "4", "text": "x", "num": "nope"})], "csv", "id", "x.csv")


def test_build_import_plan_requires_unique_database_key(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    session.write_rows(info, updates=[((3,), {"note": "first"})])
    records = [(2, {"note": "first", "text": "changed"})]
    with pytest.raises(ImportValidationError, match="not unique"):
        build_import_plan(session, info, records, "csv", "note", "x.csv")


def test_prepare_import_value_none_key_jsonl(session: DatabaseSession) -> None:
    info = session.describe_table("settings")
    with pytest.raises(ImportValidationError, match="is NULL or empty"):
        build_import_plan(session, info, [(2, {"key": None, "value": "x"})], "jsonl", "key", "x.jsonl")


def test_build_import_plan_jsonl_coercion_and_apply(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    records = [
        (1, {"id": 1, "text": "updated", "num": 11}),
        (2, {"id": 9, "text": "nine", "note": "ninth", "num": 90.0}),
    ]
    plan = build_import_plan(session, info, records, "jsonl", "id", "rows.jsonl")
    assert plan.updates == [((1,), {"text": "updated", "num": 11})]
    assert plan.inserts == [{"id": 9, "text": "nine", "note": "ninth", "num": 90}]
    apply_import_plan(session, info, plan)
    assert session.fetch_row(info, (1,))[1:4] == ("updated", "first", 11)
    assert session.fetch_row(info, (9,))[1:4] == ("nine", "ninth", 90)


def test_apply_import_plan_rolls_back_on_failure(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    plan = ImportPlan(
        key_column="id",
        source_name="bad.csv",
        updates=[((1,), {"text": "must roll back"})],
        inserts=[{"id": 1, "text": "duplicate"}],
        preview=[],
        update_rows=1,
        insert_rows=1,
    )
    with pytest.raises(sqlite3.IntegrityError):
        apply_import_plan(session, info, plan)
    assert session.fetch_row(info, (1,))[1] == "foo one"


# -- export ----------------------------------------------------------------


def test_export_csv_and_jsonl_round_trip(session: DatabaseSession, tmp_path: Path) -> None:
    info = session.describe_table("settings")
    session.write_rows(info, updates=[(("alpha",), {"value": "héllo\nworld"})])
    keys = session.fetch_keys(info)

    csv_path = tmp_path / "out.csv"
    assert export_rows(session, info, keys, csv_path, "csv") == 2
    with open(csv_path, "r", encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[0] == ["key", "value"]
    assert rows[1] == ["alpha", "héllo\nworld"]
    assert rows[2] == ["beta", "two"]

    jsonl_path = tmp_path / "settings.jsonl"
    assert export_rows(session, info, keys, jsonl_path, "jsonl") == 2
    lines = [json.loads(line) for line in jsonl_path.read_text(encoding="utf-8").splitlines()]
    assert lines == [{"key": "alpha", "value": "héllo\nworld"}, {"key": "beta", "value": "two"}]


def test_export_none_and_types_jsonl(session: DatabaseSession, tmp_path: Path) -> None:
    info = session.describe_table("no_pk")
    session.write_rows(info, inserts=[{"label": None}])
    path = tmp_path / "out.jsonl"
    assert export_rows(session, info, session.fetch_keys(info), path, "jsonl") == 3
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert lines[-1] == {"label": None}


def test_export_skips_missing_rows_and_empty_keys(session: DatabaseSession, tmp_path: Path) -> None:
    info = session.describe_table("settings")
    path = tmp_path / "some.csv"
    assert export_rows(session, info, [("alpha",), ("missing",), ("beta",)], path, "csv") == 2
    assert path.read_text(encoding="utf-8").splitlines() == [
        "key,value",
        "alpha,one",
        "beta,two",
    ]

    empty_csv = tmp_path / "empty.csv"
    assert export_rows(session, info, [], empty_csv, "csv") == 0
    assert empty_csv.read_text(encoding="utf-8") == "key,value\n"

    empty_jsonl = tmp_path / "empty.jsonl"
    assert export_rows(session, info, [], empty_jsonl, "jsonl") == 0
    assert empty_jsonl.read_text(encoding="utf-8") == ""
    assert not (tmp_path / "some.csv.tmp").exists()


def test_export_blob_failure_preserves_existing_destination(
    session: DatabaseSession, tmp_path: Path
) -> None:
    info = session.describe_table("verses")
    destination = tmp_path / "existing.csv"
    destination.write_text("keep me", encoding="utf-8")
    with pytest.raises(ValueError, match="Column 'data'"):
        export_rows(session, info, session.fetch_keys(info), destination, "csv")
    assert destination.read_text(encoding="utf-8") == "keep me"
    assert not (tmp_path / "existing.csv.tmp").exists()
    with pytest.raises(ValueError, match="Unsupported export format"):
        export_rows(session, info, [], tmp_path / "x.tsv", "tsv")


def test_export_value_rejects_binary_buffers() -> None:
    assert export_value(None, "x") is None
    assert export_value("ok", "x") == "ok"
    assert export_value(42, "x") == 42
    for value in (b"a", bytearray(b"a"), memoryview(b"a")):
        with pytest.raises(ValueError, match="Column 'x' contains a BLOB"):
            export_value(value, "x")


def test_export_csv_newline_terminator_and_unicode(session: DatabaseSession, tmp_path: Path) -> None:
    info = session.describe_table("settings")
    session.write_rows(info, updates=[(("alpha",), {"value": "a\r\nb"})])
    path = tmp_path / "crlf.csv"
    export_rows(session, info, [("alpha",)], path, "csv")
    raw = path.read_bytes()
    assert raw == b"key,value\nalpha,\"a\r\nb\"\n"
