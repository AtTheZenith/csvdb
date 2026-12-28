"""Row Edit tab: navigation, column chooser, metadata chips, and the inline editor."""

from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QIntValidator, QTextCursor
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..schema import TableInfo
from ..text import value_preview
from .theme import apply_editor_font
from .utils import clear_layout


class RowEditorPanel(QWidget):
    """Dedicated editor for the selected TEXT cell, with row metadata and navigation."""

    navigate_requested = Signal(int)
    jump_requested = Signal(int)
    column_selected = Signal(str)
    apply_all_requested = Signal()
    revert_requested = Signal()
    text_changed = Signal()
    message = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._updating = False
        self._current_index = -1
        self._count = 0
        self._current_column: str | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        nav = QHBoxLayout()
        nav.setSpacing(6)
        self.prev_btn = QPushButton("◀ Prev", self)
        self.next_btn = QPushButton("Next ▶", self)
        self.prev_btn.setMinimumWidth(95)
        self.next_btn.setMinimumWidth(95)
        self.prev_btn.clicked.connect(lambda: self.navigate_requested.emit(-1))
        self.next_btn.clicked.connect(lambda: self.navigate_requested.emit(1))
        nav.addWidget(self.prev_btn)
        nav.addWidget(self.next_btn)
        nav.addSpacing(10)
        nav.addWidget(QLabel("Jump to row", self))
        self.jump_edit = QLineEdit(self)
        self.jump_edit.setFixedWidth(66)
        self.jump_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.jump_edit.setValidator(QIntValidator(1, 2_147_483_647, self))
        self.jump_edit.setPlaceholderText("#")
        self.jump_edit.returnPressed.connect(self._on_jump)
        nav.addWidget(self.jump_edit)
        self.go_btn = QPushButton("Go", self)
        self.go_btn.setMinimumWidth(60)
        self.go_btn.clicked.connect(self._on_jump)
        nav.addWidget(self.go_btn)
        nav.addStretch(1)
        self.row_counter_label = QLabel("0 / 0", self)
        self.row_counter_label.setObjectName("rowCounter")
        nav.addWidget(self.row_counter_label)
        layout.addLayout(nav)

        header = QHBoxLayout()
        header.setSpacing(6)
        header.addWidget(QLabel("Text column:", self))
        self.editor_column_combo = QComboBox(self)
        self.editor_column_combo.setMinimumWidth(200)
        self.editor_column_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.editor_column_combo.currentIndexChanged.connect(self._on_combo_changed)
        header.addWidget(self.editor_column_combo, 1)
        self.dirty_label = QLabel("No row selected", self)
        header.addWidget(self.dirty_label)
        layout.addLayout(header)

        self.metadata_scroll = QScrollArea(self)
        self.metadata_scroll.setObjectName("metadataScroll")
        self.metadata_scroll.setWidgetResizable(True)
        self.metadata_scroll.setFixedHeight(76)
        self.metadata_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.metadata_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.metadata_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.metadata_scroll.setWidgetResizable(False)
        self.metadata_container = QWidget(self.metadata_scroll)
        self.metadata_layout = QHBoxLayout(self.metadata_container)
        self.metadata_layout.setContentsMargins(0, 0, 0, 0)
        self.metadata_layout.setSpacing(6)
        self.metadata_scroll.setWidget(self.metadata_container)
        layout.addWidget(self.metadata_scroll)

        self.editor = QPlainTextEdit(self)
        self.editor.setObjectName("editor")
        self.editor.setUndoRedoEnabled(True)
        self.editor.setTabChangesFocus(False)
        self.editor.setPlaceholderText("Open a database and select a row to edit its text.")
        self.editor.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.editor.textChanged.connect(self._on_text_changed)
        layout.addWidget(self.editor, 1)

        info_row = QHBoxLayout()
        self.editor_info_label = QLabel("No editable cell selected.", self)
        self.editor_info_label.setObjectName("muted")
        info_row.addWidget(self.editor_info_label, 1)
        layout.addLayout(info_row)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.revert_btn = QPushButton("Revert Cell to DB", self)
        self.revert_btn.clicked.connect(lambda _checked=False: self.revert_requested.emit())
        self.apply_all_btn = QPushButton("Apply All Edits (Ctrl+S)", self)
        self.apply_all_btn.setProperty("accent", True)
        self.apply_all_btn.clicked.connect(lambda _checked=False: self.apply_all_requested.emit())
        for b in (self.revert_btn, self.apply_all_btn):
            b.setMinimumWidth(180)
        buttons.addWidget(self.revert_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.apply_all_btn)
        layout.addLayout(buttons)

    # -- navigation --------------------------------------------------------

    def set_navigation(self, current_index: int, count: int) -> None:
        self._current_index = current_index
        self._count = count
        if 0 <= current_index < count:
            self.row_counter_label.setText(f"{current_index + 1} / {count}")
        else:
            self.row_counter_label.setText(f"0 / {count}")
        self.sync_jump_text()

    def sync_jump_text(self) -> None:
        if 0 <= self._current_index < self._count:
            text = str(self._current_index + 1)
            if self.jump_edit.text() != text:
                self.jump_edit.setText(text)
        elif self.jump_edit.text():
            self.jump_edit.clear()

    def _on_jump(self) -> None:
        if self._updating:
            return
        text = self.jump_edit.text().strip()
        if not text.isdigit():
            self.message.emit("Enter a row number to jump to.")
            self.sync_jump_text()
            return
        target = int(text)
        if target < 1 or target > self._count:
            self.message.emit(f"Row must be between 1 and {self._count}.")
            self.sync_jump_text()
            return
        self.jump_requested.emit(target)

    # -- column chooser ----------------------------------------------------

    def set_column_choices(self, info: TableInfo | None, current_column: str | None) -> None:
        self._current_column = current_column
        with QSignalBlocker(self.editor_column_combo):
            self.editor_column_combo.clear()
            if info is None:
                return
            if info.editable_columns:
                for name in info.editable_columns:
                    column = info.column(name)
                    self.editor_column_combo.addItem(f"{name}  ({column.type_label})", name)
                target = current_column if current_column in info.editable_columns else info.editable_columns[0]
                index = self.editor_column_combo.findData(target)
                if index >= 0:
                    self.editor_column_combo.setCurrentIndex(index)
            else:
                self.editor_column_combo.addItem("No editable TEXT columns", None)
                self.editor_column_combo.setCurrentIndex(0)

    def set_current_column(self, name: str | None) -> None:
        """Select the active column in the combo without emitting column_selected."""
        self._current_column = name
        with QSignalBlocker(self.editor_column_combo):
            if name is None:
                index = self.editor_column_combo.findData(None)
                if index >= 0:
                    self.editor_column_combo.setCurrentIndex(index)
                else:
                    self.editor_column_combo.setCurrentIndex(-1)
                return
            index = self.editor_column_combo.findData(name)
            if index >= 0:
                self.editor_column_combo.setCurrentIndex(index)

    def _on_combo_changed(self, _index: int) -> None:
        if self._updating:
            return
        data = self.editor_column_combo.currentData()
        if data is None or str(data) == self._current_column:
            return
        self.column_selected.emit(str(data))

    # -- metadata chips ----------------------------------------------------

    def set_metadata(
        self,
        info: TableInfo | None,
        row: tuple[object, ...] | None,
        current_column: str | None,
        filter_active: bool,
        hidden_columns: set[str] | None = None,
    ) -> None:
        hidden_columns = hidden_columns or set()
        clear_layout(self.metadata_layout)
        if info is None or row is None:
            if info is None:
                message = "No row selected."
            elif filter_active:
                message = "No rows match the current filter."
            elif not info.editable_columns:
                message = "This table has no editable TEXT columns."
            else:
                message = "No rows in this table."
            label = QLabel(message, self.metadata_container)
            label.setObjectName("muted")
            self.metadata_layout.addWidget(label)
            self.metadata_layout.addStretch(1)
            return
        for index, column in enumerate(info.columns):
            if column.name in hidden_columns:
                continue
            value = row[index]
            preview = value_preview(value, 64)
            tooltip = f"{column.name} ({column.type_label})\n{value_preview(value, 4000)}"
            chip = QPushButton(self.metadata_container)
            if column.editable:
                chip.setObjectName("metaChipEditable")
                chip.setProperty("active", column.name == current_column)
                key_note = " · primary key" if column.is_primary_key else ""
                chip.setText(f"{column.name}  ·  {column.type_label}{key_note}\n{preview}")
                edit_note = "Editable primary key — staged in pending edits" if column.is_primary_key else "Editable TEXT column — click to edit"
                chip.setToolTip(tooltip + "\n" + edit_note)
                chip.clicked.connect(lambda _checked=False, name=column.name: self.column_selected.emit(name))
                chip.setCursor(Qt.CursorShape.PointingHandCursor)
            else:
                chip.setObjectName("metaChipReadonly")
                chip.setText(f"{column.name}  ·  {column.type_label}  ·  {column.read_only_reason}\n{preview}")
                chip.setToolTip(tooltip + "\nRead-only metadata")
                chip.setCursor(Qt.CursorShape.ArrowCursor)
            chip.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            chip.setMinimumWidth(140)
            chip.setMaximumWidth(290)
            chip.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            self.metadata_layout.addWidget(chip)
        self.metadata_layout.addStretch(1)

    # -- editor state ------------------------------------------------------

    def show_text(self, text: str) -> None:
        """Display editable normalized text, resetting the edit history."""
        self._updating = True
        try:
            self.editor.setReadOnly(False)
            self.editor.setPlaceholderText("Type text here...")
            self.editor.setPlainText(text)
            self.editor.document().setModified(False)
            self.editor.moveCursor(QTextCursor.MoveOperation.Start)
        finally:
            self._updating = False

    def show_placeholder(self, placeholder: str) -> None:
        """Clear and lock the editor, showing a reason."""
        self._updating = True
        try:
            self.editor.clear()
            self.editor.setReadOnly(True)
            self.editor.setPlaceholderText(placeholder)
        finally:
            self._updating = False

    def editor_text(self) -> str:
        return self.editor.toPlainText()

    def set_editor_text_silent(self, text: str) -> None:
        """Replace editor contents without emitting text_changed."""
        self._updating = True
        try:
            self.editor.setPlainText(text)
            self.editor.moveCursor(QTextCursor.MoveOperation.Start)
        finally:
            self._updating = False

    def set_editor_read_only(self, read_only: bool) -> None:
        self.editor.setReadOnly(read_only)

    def set_dirty_state(self, text: str, color: str) -> None:
        self.dirty_label.setText(text)
        self.dirty_label.setStyleSheet(f"color: {color}; font-weight: 600;")

    def set_info_text(self, text: str) -> None:
        self.editor_info_label.setText(text)

    def set_action_states(
        self,
        *,
        can_apply: bool,
        can_revert: bool,
        can_prev: bool,
        can_next: bool,
        can_jump: bool,
        column_enabled: bool,
        editor_read_only: bool,
    ) -> None:
        """Apply enablement and read-only state to the editor controls."""
        self.apply_all_btn.setEnabled(can_apply)
        self.revert_btn.setEnabled(can_revert)
        self.prev_btn.setEnabled(can_prev)
        self.next_btn.setEnabled(can_next)
        self.jump_edit.setEnabled(can_jump)
        self.go_btn.setEnabled(can_jump)
        self.editor_column_combo.setEnabled(column_enabled)
        self.editor.setReadOnly(editor_read_only)

    def apply_font(self, mono: bool, delta: int) -> None:
        apply_editor_font([self.editor], mono, delta)

    def set_line_wrap(self, wrap: bool) -> None:
        mode = QPlainTextEdit.LineWrapMode.WidgetWidth if wrap else QPlainTextEdit.LineWrapMode.NoWrap
        self.editor.setLineWrapMode(mode)

    def reset(self) -> None:
        """Return to the no-table state."""
        self._current_column = None
        with QSignalBlocker(self.editor_column_combo):
            self.editor_column_combo.clear()
        self.set_metadata(None, None, None, False)
        self.show_placeholder("Open a database and select a row to edit its text.")
        self.set_navigation(-1, 0)
        self.set_dirty_state("No row selected", "#8a93a6")
        self.set_info_text("No table loaded.")
        self.set_action_states(
            can_apply=False,
            can_revert=False,
            can_prev=False,
            can_next=False,
            can_jump=False,
            column_enabled=False,
            editor_read_only=True,
        )

    def _on_text_changed(self) -> None:
        if self._updating:
            return
        self.text_changed.emit()
