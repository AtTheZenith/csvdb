"""Tests for app entry points and Qt item models."""

from __future__ import annotations

import importlib.metadata
import os
import subprocess
import sys

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

from csvdb.app import main
from csvdb.specs import PreviewChange
from csvdb.ui.models import PreviewTableModel, ScopeListModel


class FakeScope:
    def __init__(self) -> None:
        self.calls = 0
        self._keys = [(1,), (2,)]
        self.labels = {(1,): "id=1 · foo", (2,): "id=2 · bar"}

    def scope_count(self) -> int:
        return len(self._keys)

    def scope_keys(self) -> list[tuple[int, ...]]:
        return self._keys

    def describe_scope_row(self, key: tuple[int, ...]) -> str:
        self.calls += 1
        return self.labels[key]


def test_scope_list_model_displays_keys_and_caches_descriptors(qapp) -> None:
    source = FakeScope()
    model = ScopeListModel(source)
    assert model.rowCount() == 2
    assert model.data(model.index(0, 0)) == "1.  id=1 · foo"
    assert source.calls == 1
    assert model.data(model.index(0, 0), Qt.ItemDataRole.ToolTipRole) == "id=1 · foo"
    assert source.calls == 1  # cached across roles
    assert model.data(model.index(1, 0)) == "2.  id=2 · bar"
    assert source.calls == 2
    assert model.data(model.index(0, 0), Qt.ItemDataRole.UserRole) is None
    assert model.data(model.index(99, 0)) is None
    assert model.data(model.index(0, 0).sibling(0, 0)) == "1.  id=1 · foo"
    assert model.rowCount(model.index(0, 0)) == 0

    first = model.index(0, 0)
    model.refresh()
    assert model.rowCount() == 2
    assert not first.isValid() or model.data(first) == "1.  id=1 · foo"
    assert source.calls == 3


def test_preview_table_model_data_and_colors(qapp) -> None:
    model = PreviewTableModel()
    assert model.rowCount() == 0 and model.columnCount() == 4
    assert [model.headerData(i, Qt.Orientation.Horizontal) for i in range(4)] == [
        "Row",
        "Column",
        "Old value",
        "New value",
    ]
    assert model.headerData(0, Qt.Orientation.Vertical) is None

    changes = [
        PreviewChange("Row 1", "text", "old\nline", "new\tline", "replace", (1,)),
        PreviewChange("Insert #1", "id", None, 4, "insert"),
    ]
    model.set_changes(changes)
    assert model.rowCount() == 2
    assert model.rowCount(model.index(0, 0)) == 0
    index = model.index(0, 1)
    assert model.data(index) == "text"
    assert model.data(model.index(0, 0)) == "Row 1"
    assert model.data(model.index(0, 2)) == "old␊line"
    assert model.data(model.index(0, 3)) == "new␉line"
    assert model.data(model.index(0, 3), Qt.ItemDataRole.BackgroundRole) == QColor("#17372a")
    assert model.data(model.index(0, 2), Qt.ItemDataRole.BackgroundRole) == QColor("#3a2025")
    assert model.data(model.index(0, 2), Qt.ItemDataRole.ForegroundRole) == QColor("#ffb3ba")
    assert model.data(model.index(0, 3), Qt.ItemDataRole.ForegroundRole) == QColor("#9be8b8")

    # Insert rows show an em dash for the old value and no red background.
    assert model.data(model.index(1, 2)) == "—"
    assert model.data(model.index(1, 3)) == "4"
    assert model.data(model.index(1, 2), Qt.ItemDataRole.BackgroundRole) is None

    # Long values are truncated for display but larger for tooltips.
    model.set_changes([PreviewChange("Row 1", "text", "x" * 700, "y" * 700)])
    assert model.data(model.index(0, 2)) == "x" * 499 + "…"
    assert model.data(model.index(0, 2), Qt.ItemDataRole.ToolTipRole) == "x" * 700
    assert model.data(model.index(1, 0)) is None
    assert model.data(model.index(0, 99)) is None
    model.set_changes([])
    assert model.rowCount() == 0


def test_main_version_flag_exits_zero(capsys) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0
    assert "csvdb 0.1.0" in capsys.readouterr().out


def test_python_m_csvdb_version_subprocess() -> None:
    env = dict(os.environ)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    result = subprocess.run(
        [sys.executable, "-m", "csvdb", "--version"],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "csvdb 0.1.0"


def test_console_script_entry_point_metadata() -> None:
    entry_points = [
        entry
        for entry in importlib.metadata.entry_points(group="console_scripts")
        if entry.name == "csvdb"
    ]
    assert any(entry.value == "csvdb.app:main" for entry in entry_points)
