"""Tests for row filtering and bulk replace preview/apply."""

from __future__ import annotations

import pytest

from csvdb.bulk import BulkPreview, apply_replace_changes, compute_bulk_preview, group_changes
from csvdb.db import DatabaseSession
from csvdb.filtering import compute_filtered_keys, filter_column_indices, value_matches
from csvdb.specs import build_filter_spec, build_replace_spec


# -- filtering -------------------------------------------------------------


def test_filter_column_indices_modes(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    assert filter_column_indices(info, build_filter_spec("substring", "x", None, True)) == [1, 2, 3]
    assert filter_column_indices(info, build_filter_spec("regex", "x", "note", True)) == [2]
    assert filter_column_indices(info, build_filter_spec("exact", "x", "num", True)) == [3]


def test_filter_unknown_column_raises_value_error(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    with pytest.raises(ValueError, match="Unknown filter column"):
        filter_column_indices(info, build_filter_spec("substring", "x", "missing", True))
    with pytest.raises(ValueError, match="Unknown filter column"):
        compute_filtered_keys(session, info, build_filter_spec("exact", "x", "missing", True))


def test_value_matches_substring_case_rules() -> None:
    sensitive = build_filter_spec("substring", "Foo", None, True)
    assert value_matches("a Foo b", sensitive)
    assert not value_matches("foo", sensitive)
    assert not value_matches(123, sensitive)
    assert not value_matches(None, sensitive)

    insensitive = build_filter_spec("substring", "FOO", None, False)
    assert value_matches("foo", insensitive)
    assert value_matches("Straße FOO", insensitive)


def test_value_matches_regex_and_exact() -> None:
    regex = build_filter_spec("regex", r"^foo \w+$", None, False)
    assert value_matches("FOO two", regex)
    assert not value_matches("baz three", regex)

    exact_empty = build_filter_spec("exact", "", "text", True)
    assert value_matches(None, exact_empty)
    assert value_matches("", exact_empty)
    assert not value_matches("x", exact_empty)

    exact_bytes = build_filter_spec("exact", "abc", "data", True)
    assert value_matches(b"abc", exact_bytes)
    assert value_matches(10, build_filter_spec("exact", "10", "num", True))


def test_compute_filtered_keys_all_text_columns(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    spec = build_filter_spec("substring", "foo", None, True)
    assert compute_filtered_keys(session, info, spec) == [(1,), (2,)]

    spec_note = build_filter_spec("substring", "i", "note", True)
    assert compute_filtered_keys(session, info, spec_note) == [(1,), (3,)]

    # Non-TEXT columns are not scanned when filtering "all TEXT columns".
    spec_num = build_filter_spec("substring", "10", None, True)
    assert compute_filtered_keys(session, info, spec_num) == []


def test_compute_filtered_keys_exact_numeric_and_case(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    spec = build_filter_spec("exact", "20", "num", True)
    assert compute_filtered_keys(session, info, spec) == [(2,)]
    insensitive = build_filter_spec("substring", "BAZ", None, False)
    assert compute_filtered_keys(session, info, insensitive) == [(3,)]


# -- bulk replace ----------------------------------------------------------


def test_bulk_preview_all_text_columns(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    keys = session.fetch_keys(info)
    spec = build_replace_spec("foo", "FOO", False, True)
    preview = compute_bulk_preview(session, info, keys, spec, None, filtered=False)
    assert isinstance(preview, BulkPreview)
    assert preview.changed_rows == 2
    assert preview.changed_cells == 2
    assert preview.has_changes
    assert [change.row_ref for change in preview.changes] == ["Row 1", "Row 2"]
    assert [change.column for change in preview.changes] == ["text", "text"]
    assert [change.old for change in preview.changes] == ["foo one", "foo two"]
    assert [change.new for change in preview.changes] == ["FOO one", "FOO two"]
    assert [change.key for change in preview.changes] == [(1,), (2,)]
    assert all(change.op == "replace" for change in preview.changes)


def test_bulk_preview_filtered_row_ref_and_single_column(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    spec = build_replace_spec("i", "I", False, True)
    preview = compute_bulk_preview(session, info, [(1,), (3,)], spec, "note", filtered=True)
    assert [(c.row_ref, c.column, c.new) for c in preview.changes] == [
        ("Match 1 · rowid=1", "note", "fIrst"),
        ("Match 2 · rowid=3", "note", "thIrd"),
    ]
    assert preview.changed_rows == 2


def test_bulk_preview_regex_case_and_literal_backrefs(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    keys = session.fetch_keys(info)
    regex_spec = build_replace_spec(r"(\w+) (\w+)", r"\2 \1", True, True)
    preview = compute_bulk_preview(session, info, keys, regex_spec, "text", filtered=False)
    assert [c.new for c in preview.changes] == ["one foo", "two foo", "three baz"]
    assert preview.changed_rows == 3

    literal_insensitive = build_replace_spec("foo", r"\1", False, False)
    preview2 = compute_bulk_preview(session, info, keys, literal_insensitive, "text", filtered=False)
    assert [c.new for c in preview2.changes] == [r"\1 one", r"\1 two"]


def test_bulk_preview_target_numeric_and_skips_blobs(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    keys = session.fetch_keys(info)
    spec = build_replace_spec("10", "20", False, True)
    preview = compute_bulk_preview(session, info, keys, spec, "num", filtered=False)
    assert [(c.row_ref, c.column, c.old, c.new) for c in preview.changes] == [
        ("Row 1", "num", 10, "20")
    ]
    assert preview.changed_rows == 1

    blob_spec = build_replace_spec("abc", "xyz", False, True)
    assert compute_bulk_preview(session, info, keys, blob_spec, "data", filtered=False).changes == []

    same = build_replace_spec("foo", "foo", False, True)
    preview = compute_bulk_preview(session, info, keys, same, None, filtered=False)
    assert preview.changes == [] and not preview.has_changes


def test_bulk_preview_errors(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    keys = session.fetch_keys(info)
    bad_group = build_replace_spec("(foo)", r"\2", True, True)
    with pytest.raises(ValueError, match="Invalid replacement"):
        compute_bulk_preview(session, info, keys, bad_group, None, filtered=False)
    good = build_replace_spec("foo", "FOO", False, True)
    with pytest.raises(ValueError, match="Unknown target column"):
        compute_bulk_preview(session, info, keys, good, "missing", filtered=False)


def test_group_changes_and_apply_replace_changes(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    keys = session.fetch_keys(info)
    spec = build_replace_spec("i", "I", False, True)
    preview = compute_bulk_preview(session, info, keys, spec, "note", filtered=False)
    grouped = group_changes(preview.changes)
    assert grouped == [((1,), {"note": "fIrst"}), ((3,), {"note": "thIrd"})]

    apply_replace_changes(session, info, preview.changes)
    assert session.fetch_row(info, (1,))[1:3] == ("foo one", "fIrst")
    assert session.fetch_row(info, (2,))[1:3] == ("foo two", "second")
    assert session.fetch_row(info, (3,))[1:3] == ("baz three", "thIrd")


def test_apply_replace_changes_groups_multiple_cells_per_row(session: DatabaseSession) -> None:
    info = session.describe_table("verses")
    keys = session.fetch_keys(info)
    spec = build_replace_spec("o", "0", False, True)
    preview = compute_bulk_preview(session, info, keys[1:2], spec, None, filtered=False)
    grouped = group_changes(preview.changes)
    assert grouped == [((2,), {"text": "f00 tw0", "note": "sec0nd"})]
    apply_replace_changes(session, info, preview.changes)
    assert session.fetch_row(info, (2,))[1:3] == ("f00 tw0", "sec0nd")
