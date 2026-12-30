"""Qt copy of the options panel in Maya's "Export Selection to Alembic" dialog."""
import copy
import re

from PySide6 import QtCore, QtWidgets
from PySide6.QtCore import Qt

from .options import (ADVANCED_FLAGS, CALLBACKS, CURRENT_FRAME, RENDER_SETTINGS,
                      START_END, TIME_SLIDER, AbcOptions, TimeRange,
                      adjust_overlaps, fmt, pre_roll_end)

LABEL_WIDTH = 170
SUB_LABEL_WIDTH = 190
_NUM = r"-?(?:\d+\.?\d*|\.\d+)"
RANGE_RE = re.compile(rf"^\s*({_NUM})\s*-\s*({_NUM})\s*$")
COL_TIME, COL_PRE_ROLL, COL_STEP, COL_SAMPLES = range(4)


class FloatField(QtWidgets.QDoubleSpinBox):
    """Maya-like float field: 4 decimals, no buttons, ignores the mouse wheel."""

    def __init__(self):
        super().__init__()
        self.setLocale(QtCore.QLocale.c())
        self.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
        self.setDecimals(4)
        self.setRange(-1e7, 1e7)
        self.setKeyboardTracking(False)
        self.setFixedWidth(80)

    def set_silently(self, value):
        blocker = QtCore.QSignalBlocker(self)
        self.setValue(value)
        del blocker

    def wheelEvent(self, event):
        event.ignore()


class CollapsibleFrame(QtWidgets.QWidget):
    def __init__(self, title, content):
        super().__init__()
        self._button = QtWidgets.QToolButton(text=title, checkable=True, checked=True)
        self._button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self._button.setArrowType(Qt.DownArrow)
        self._button.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        self._button.setStyleSheet(
            "QToolButton { font-weight: bold; border: none; padding: 3px;"
            " background: palette(button); }")
        self._button.toggled.connect(
            lambda on: self._button.setArrowType(Qt.DownArrow if on else Qt.RightArrow))
        self._button.toggled.connect(content.setVisible)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self._button)
        layout.addWidget(content)


class NameList(QtWidgets.QWidget):
    """Text field + list used by both Attributes and Attribute Prefix."""

    def __init__(self, label):
        super().__init__()
        self.field = QtWidgets.QLineEdit()
        self.list = QtWidgets.QListWidget()
        self.list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.list.setFixedHeight(200)
        add = QtWidgets.QPushButton("Add")
        remove = QtWidgets.QPushButton("Remove")
        remove_selected = QtWidgets.QPushButton("Remove Selected")
        remove_all = QtWidgets.QPushButton("Remove All")

        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel(label))
        top.addWidget(self.field, 1)
        top.addWidget(add)
        top.addWidget(remove)
        self.buttons = QtWidgets.QHBoxLayout()
        self.buttons.addWidget(remove_selected)
        self.buttons.addWidget(remove_all)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.addLayout(top)
        layout.addWidget(self.list)
        layout.addLayout(self.buttons)

        self.field.editingFinished.connect(self._commit_field)
        add.clicked.connect(lambda: self.add(self.field.text().split()))
        remove.clicked.connect(lambda: self.remove(self.field.text().split()))
        remove_selected.clicked.connect(
            lambda: self.remove([i.text() for i in self.list.selectedItems()]))
        remove_all.clicked.connect(self.list.clear)

    def _commit_field(self):
        # Like Maya, typed text is added on Enter or when the field loses focus.
        if self.field.isModified():
            self.field.setModified(False)
            self.add(self.field.text().split())

    def names(self):
        return [self.list.item(i).text() for i in range(self.list.count())]

    def set_names(self, names):
        self.list.clear()
        self.field.clear()
        self.add(names)

    def add(self, names):
        for name in names:
            if name not in self.names():
                self.list.addItem(name)

    def remove(self, names):
        for row in reversed(range(self.list.count())):
            if self.list.item(row).text() in names:
                self.list.takeItem(row)


class OptionsWidget(QtWidgets.QScrollArea):
    """Edits an AbcOptions. Use set_options() and options()."""

    message = QtCore.Signal(str)

    def __init__(self, host, parent=None):
        super().__init__(parent)
        self._host = host
        self._opts = AbcOptions()
        self._active = 0  # index of the range shown in General Options
        self._ask_overlap = True
        self._asking = False

        content = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(content)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(CollapsibleFrame("General Options", self._build_general()))
        layout.addWidget(CollapsibleFrame("Cache Time Ranges", self._build_table()))
        self.attrs = NameList("Attribute:")
        self.channel_box = QtWidgets.QPushButton("From Channel Box")
        self.channel_box.clicked.connect(
            lambda: self.attrs.add(self._host.channel_box_attributes()))
        if not host.in_maya:
            self.channel_box.setEnabled(False)
            self.channel_box.setToolTip("Maya 안에서만 사용할 수 있습니다.")
        self.attrs.buttons.insertWidget(0, self.channel_box)
        layout.addWidget(CollapsibleFrame("Attributes", self.attrs))
        self.prefixes = NameList("Attribute Prefix:")
        layout.addWidget(CollapsibleFrame("Attribute Prefix", self.prefixes))
        layout.addWidget(CollapsibleFrame("Advanced Options", self._build_advanced()))
        layout.addWidget(CollapsibleFrame("Callbacks", self._build_callbacks()))
        layout.addStretch(1)

        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWidget(content)
        self.setMinimumWidth(content.minimumSizeHint().width() + 24)
        self.set_options(AbcOptions())

    # -- construction -----------------------------------------------------

    @staticmethod
    def _row(layout, label, *widgets, width=LABEL_WIDTH):
        row = QtWidgets.QHBoxLayout()
        text = QtWidgets.QLabel(label)
        text.setFixedWidth(width)
        text.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(text)
        for widget in widgets:
            row.addWidget(widget)
        row.addStretch(1)
        layout.addLayout(row)

    def _build_general(self):
        box = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(box)
        layout.setSpacing(4)
        self.modes = QtWidgets.QButtonGroup(self)
        for mode, text in ((CURRENT_FRAME, "Current frame"),
                           (RENDER_SETTINGS, "Render settings"),
                           (TIME_SLIDER, "Time Slider"),
                           (START_END, "Start/End")):
            radio = QtWidgets.QRadioButton(text)
            self.modes.addButton(radio, mode)
            self._row(layout, "Cache time range:" if mode == CURRENT_FRAME else "", radio)
        self.start, self.end, self.step = FloatField(), FloatField(), FloatField()
        self._row(layout, "Start/End", self.start, self.end)
        self._row(layout, "Step:", self.step)
        layout.addSpacing(8)
        self.sample = QtWidgets.QCheckBox()
        self.low, self.high = FloatField(), FloatField()
        self._row(layout, "Frame relative sample:", self.sample)
        self._row(layout, "Low", self.low, width=SUB_LABEL_WIDTH)
        self._row(layout, "High", self.high, width=SUB_LABEL_WIDTH)
        layout.addSpacing(8)
        self.pre_roll = QtWidgets.QCheckBox()
        self.pre_start, self.pre_step = FloatField(), FloatField()
        self._row(layout, "Pre-Roll:", self.pre_roll)
        self._row(layout, "Start:", self.pre_start, width=SUB_LABEL_WIDTH)
        self._row(layout, "Step:", self.pre_step, width=SUB_LABEL_WIDTH)

        self.modes.idClicked.connect(self._mode_clicked)
        self.start.valueChanged.connect(lambda v: self._set_frames(start=v))
        self.end.valueChanged.connect(lambda v: self._set_frames(end=v))
        self.step.valueChanged.connect(self._set_step)
        self.sample.clicked.connect(lambda on: self._set_samples(on))
        self.low.valueChanged.connect(lambda v: self._set_samples(True, low=v))
        self.high.valueChanged.connect(lambda v: self._set_samples(True, high=v))
        self.pre_roll.clicked.connect(self._set_pre_roll)
        self.pre_start.valueChanged.connect(self._set_pre_roll_start)
        self.pre_step.valueChanged.connect(self._set_pre_roll_step)
        return box

    def _build_table(self):
        self.table = QtWidgets.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Cache Time", "Pre Roll", "Step", "Subsamples"])
        self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.DoubleClicked
                                   | QtWidgets.QAbstractItemView.EditKeyPressed)
        self.table.setFixedHeight(140)
        # Queued: handlers rebuild the table, which must not happen while the
        # view is still inside its own edit or selection code.
        self.table.cellChanged.connect(self._cell_edited, Qt.QueuedConnection)
        self.table.cellClicked.connect(self._cell_clicked, Qt.QueuedConnection)
        self.table.currentCellChanged.connect(
            lambda row, *_: self._row_activated(row))
        self.table.setContextMenuPolicy(Qt.ActionsContextMenu)
        delete = self.table.addAction("Delete Range")
        delete.setShortcut(Qt.Key_Delete)
        delete.setShortcutContext(Qt.WidgetShortcut)
        delete.triggered.connect(self._delete_row)
        return self.table

    def _build_advanced(self):
        box = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(box)
        layout.setSpacing(3)
        self.flags = {}
        for name, label, _ in ADVANCED_FLAGS:
            self.flags[name] = QtWidgets.QCheckBox(label)
            self._row(layout, "", self.flags[name])
        return box

    def _build_callbacks(self):
        box = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(box)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.callbacks = {}
        for name, label, _ in CALLBACKS:
            self.callbacks[name] = QtWidgets.QLineEdit()
            form.addRow(label, self.callbacks[name])
        return box

    # -- public API -------------------------------------------------------

    def set_options(self, options):
        self._opts = copy.deepcopy(options)
        self._active = 0
        self.attrs.set_names(self._opts.attrs)
        self.prefixes.set_names(self._opts.attrPrefixes)
        for name, box in self.flags.items():
            box.setChecked(getattr(self._opts, name))
        for name, line in self.callbacks.items():
            line.setText(getattr(self._opts, name))
        self._refresh()
        self.sync_scene_ranges()

    def options(self):
        result = copy.deepcopy(self._opts)
        result.attrs = self.attrs.names()
        result.attrPrefixes = self.prefixes.names()
        for name, box in self.flags.items():
            setattr(result, name, box.isChecked())
        for name, line in self.callbacks.items():
            setattr(result, name, line.text())
        return result

    def sync_scene_ranges(self):
        """Re-read the ranges that follow the scene (time slider etc.)."""
        if self._asking:
            return
        for r in list(self._opts.ranges):
            index = next((i for i, x in enumerate(self._opts.ranges) if x is r), None)
            frames = self._host.query_range(r.mode)
            if index is None or frames is None or frames == (r.start, r.end):
                continue
            candidate = copy.copy(r)
            candidate.start, candidate.end = frames
            if not self._replace_range(index, candidate, ask=True):
                r.mode = START_END  # keep the reviewed frames as they are
        self._refresh()

    # -- model changes ----------------------------------------------------

    @property
    def _current(self):
        return self._opts.ranges[self._active]

    def _replace_range(self, index, new, ask=False):
        """Swap in a changed range and resolve overlaps. False if declined."""
        ranges = list(self._opts.ranges)
        active = ranges[self._active]
        old = ranges[index]
        ranges[index] = new
        # While start > end the user is still typing; do not drop anything yet.
        adjusted = adjust_overlaps(ranges, index) if new.start <= new.end else ranges
        changed = len(adjusted) != len(ranges) or any(
            a is not b for a, b in zip(adjusted, ranges))
        if changed and ask and not self._confirm_overlap():
            return False
        self._opts.ranges = adjusted
        keep = new if active is old else active
        self._active = next((i for i, x in enumerate(adjusted) if x is keep),
                            next(i for i, x in enumerate(adjusted) if x is new))
        return True

    def _confirm_overlap(self):
        if not self._ask_overlap:
            return True
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle("Ranges Adjusted")
        box.setText("캐시 구간이 서로 겹칩니다. 계속하면 겹치는 다른 구간이 잘리거나 삭제됩니다.")
        go = box.addButton("Continue", QtWidgets.QMessageBox.AcceptRole)
        box.addButton("Review Ranges", QtWidgets.QMessageBox.RejectRole)
        again = QtWidgets.QCheckBox("Don't show this again")
        box.setCheckBox(again)
        self._asking = True
        try:
            box.exec()
        finally:
            self._asking = False
        accepted = box.clickedButton() is go
        if accepted and again.isChecked():
            self._ask_overlap = False
        return accepted

    def _mode_clicked(self, mode):
        others = [r.mode for r in self._opts.ranges if r is not self._current]
        if mode != START_END and mode in others:
            self.message.emit("다른 구간에서 이미 사용 중인 모드입니다.")
        else:
            new = copy.copy(self._current)
            new.mode = mode
            frames = self._host.query_range(mode)
            if frames:
                new.start, new.end = frames
            elif mode != START_END:
                self.message.emit("씬이 없어 현재 값을 표시합니다. 실제 구간은 씬에서 읽어야 합니다.")
            self._replace_range(self._active, new, ask=True)
        self._refresh()

    def _set_frames(self, start=None, end=None):
        new = copy.copy(self._current)
        new.start = new.start if start is None else start
        new.end = new.end if end is None else end
        self._replace_range(self._active, new)
        self._refresh()

    def _set_step(self, value):
        if value > 0:
            self._current.step = value
        else:
            self.message.emit("Step은 0보다 커야 합니다.")
        self._refresh()

    def _set_samples(self, enabled, low=None, high=None):
        r = self._current
        r.sampleEnabled = enabled
        r.sampleLow = r.sampleLow if low is None else low
        r.sampleHigh = r.sampleHigh if high is None else high
        self._refresh()

    def _set_pre_roll(self, enabled):
        self._opts.preRoll = enabled
        self._refresh()

    def _set_pre_roll_start(self, value):
        self._opts.preRollStart = value
        self._refresh()

    def _set_pre_roll_step(self, value):
        if value > 0:
            self._opts.preRollStep = value
        else:
            self.message.emit("Pre-Roll Step은 0보다 커야 합니다.")
        self._refresh()

    # -- table ------------------------------------------------------------

    def _range_index(self, row):
        """Range index of a table row; -1 is the pre-roll row."""
        return row - int(self._opts.preRoll)

    def _row_activated(self, row):
        index = max(self._range_index(row), 0)
        if row >= 0 and index < len(self._opts.ranges):
            self._active = index
            self._refresh_general()

    def _cell_clicked(self, row, _column):
        if self._range_index(row) != len(self._opts.ranges):
            return
        start = self._opts.ranges[-1].end + 1
        self._opts.ranges.append(
            TimeRange(START_END, start, start + 1, sampleLow=0.0, sampleHigh=0.0))
        self._active = len(self._opts.ranges) - 1
        self._refresh()

    def _delete_row(self):
        index = self._range_index(self.table.currentRow())
        if index == -1:
            self._opts.preRoll = False
        elif 0 <= index < len(self._opts.ranges):
            if len(self._opts.ranges) == 1:
                self.message.emit("마지막 남은 구간은 삭제할 수 없습니다.")
                return
            del self._opts.ranges[index]
            self._active = index if index < len(self._opts.ranges) else 0
        self._refresh()

    def _cell_edited(self, row, column):
        item = self.table.item(row, column)
        index = self._range_index(row)
        if item is None or index >= len(self._opts.ranges):
            return
        error = self._apply_cell(index, column, item.text())
        if error:
            self.message.emit(error)
        self._refresh()

    def _apply_cell(self, index, column, text):
        """Write an edited cell to the model. Returns an error message or None."""
        pre_roll = index == -1
        if column == COL_TIME:
            match = RANGE_RE.match(text)
            if not match:
                return "구간은 101-391 형식으로 입력해 주세요."
            start, end = float(match[1]), float(match[2])
            if pre_roll:
                self._opts.preRollStart = start
                return None
            if self._opts.ranges[index].mode != START_END:
                return "Start/End 모드에서만 구간을 직접 수정할 수 있습니다."
            new = copy.copy(self._opts.ranges[index])
            new.start, new.end = start, end
            self._replace_range(index, new)
            return None
        try:
            values = [float(part) for part in text.split(";")]
        except ValueError:
            return "숫자를 입력해 주세요."
        if column == COL_STEP:
            if len(values) != 1 or not 0 < values[0] < float("inf"):
                return "Step은 0보다 커야 합니다."
            if pre_roll:
                self._opts.preRollStep = values[0]
            else:
                self._opts.ranges[index].step = values[0]
            return None
        r = self._opts.ranges[index]
        if values == [0]:
            r.sampleEnabled = False
        elif len(values) == 2 or (len(values) == 3 and values[1] == 0):
            r.sampleEnabled = True
            r.sampleLow, r.sampleHigh = values[0], values[-1]
        else:
            return "Subsamples는 0 또는 -0.2; 0; 0.2 형식으로 입력해 주세요."
        return None

    # -- model -> widgets -------------------------------------------------

    def _refresh(self):
        self._refresh_general()
        opts = self._opts
        rows = []
        if opts.preRoll:
            end = pre_roll_end(opts.preRollStart, opts.ranges[0].start, opts.preRollStep)
            rows.append((f"{fmt(opts.preRollStart)}-{fmt(end)}", "Yes", fmt(opts.preRollStep), ""))
        for r in opts.ranges:
            samples = f"{fmt(r.sampleLow)}; 0; {fmt(r.sampleHigh)}" if r.sampleEnabled else "0"
            rows.append((f"{fmt(r.start)}-{fmt(r.end)}", "", fmt(r.step), samples))
        rows.append(("Add Range+", "", "", ""))

        blocker = QtCore.QSignalBlocker(self.table)
        self.table.setRowCount(len(rows))
        for y, row in enumerate(rows):
            for x, text in enumerate(row):
                item = QtWidgets.QTableWidgetItem(text)
                locked = (y == len(rows) - 1 or x == COL_PRE_ROLL
                          or (x == COL_SAMPLES and opts.preRoll and y == 0))
                if locked:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                self.table.setItem(y, x, item)
        self.table.selectRow(self._active + int(opts.preRoll))
        del blocker

    def _refresh_general(self):
        r, opts = self._current, self._opts
        self.modes.button(r.mode).setChecked(True)
        for widget, value in ((self.start, r.start), (self.end, r.end), (self.step, r.step),
                              (self.low, r.sampleLow), (self.high, r.sampleHigh),
                              (self.pre_start, opts.preRollStart),
                              (self.pre_step, opts.preRollStep)):
            widget.set_silently(value)
        self.sample.setChecked(r.sampleEnabled)
        self.pre_roll.setChecked(opts.preRoll)
        for widget in (self.start, self.end):
            widget.setEnabled(r.mode == START_END)
        for widget in (self.low, self.high):
            widget.setEnabled(r.sampleEnabled)
        # Pre-roll always precedes the first range, so it is edited from there.
        self.pre_roll.setEnabled(self._active == 0)
        for widget in (self.pre_start, self.pre_step):
            widget.setEnabled(self._active == 0 and opts.preRoll)
