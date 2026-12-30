"""The options shared by all items, laid out like Maya's Alembic export dialog."""
from PySide6 import QtCore, QtWidgets
from PySide6.QtCore import Qt

from .options import ADVANCED_FLAGS, CALLBACKS, AbcOptions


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
            "QToolButton { font-weight: bold; border: none; padding: 4px;"
            " background: rgba(255, 255, 255, 28); }")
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

    def __init__(self, label, height):
        super().__init__()
        self.field = QtWidgets.QLineEdit()
        self.list = QtWidgets.QListWidget()
        self.list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.list.setFixedHeight(height)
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

    def __init__(self, host, parent=None):
        super().__init__(parent)
        content = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(content)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(CollapsibleFrame("General Options", self._build_general()))
        self.attrs = NameList("Attribute:", 80)
        if host.in_maya:
            channel_box = QtWidgets.QPushButton("From Channel Box")
            channel_box.clicked.connect(lambda: self.attrs.add(host.channel_box_attributes()))
            self.attrs.buttons.insertWidget(0, channel_box)
        layout.addWidget(CollapsibleFrame("Attributes", self.attrs))
        self.prefixes = NameList("Attribute Prefix:", 56)
        layout.addWidget(CollapsibleFrame("Attribute Prefix", self.prefixes))
        layout.addWidget(CollapsibleFrame("Advanced Options", self._build_advanced()))
        layout.addWidget(CollapsibleFrame("Callbacks", self._build_callbacks()))
        layout.addStretch(1)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWidget(content)
        self.set_options(AbcOptions())

    def showEvent(self, event):
        # Measured here because the style is only final once shown.
        self.setMinimumWidth(self.widget().minimumSizeHint().width() + 30)
        super().showEvent(event)

    def _build_general(self):
        box = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(box)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.sample, self.pre_roll = QtWidgets.QCheckBox(), QtWidgets.QCheckBox()
        self.fields = {name: FloatField() for name in (
            "step", "sampleLow", "sampleHigh", "preRollFrames", "preRollStep")}
        get = self.fields.get

        def add(label, *widgets):
            row = QtWidgets.QHBoxLayout()
            for widget in widgets:
                row.addWidget(QtWidgets.QLabel(widget) if isinstance(widget, str) else widget)
            row.addStretch(1)
            form.addRow(label, row)

        add("Step:", get("step"))
        add("Frame relative sample:", self.sample, "Low", get("sampleLow"),
            "High", get("sampleHigh"))
        add("Pre-Roll:", self.pre_roll, "Start", get("preRollFrames"),
            "frames before, Step", get("preRollStep"))
        for check, names in ((self.sample, ("sampleLow", "sampleHigh")),
                             (self.pre_roll, ("preRollFrames", "preRollStep"))):
            for name in names:
                self.fields[name].setEnabled(False)
                check.toggled.connect(self.fields[name].setEnabled)
        return box

    def _build_advanced(self):
        box = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(box)
        layout.setContentsMargins(150, 6, 6, 6)
        layout.setSpacing(4)
        self.flags = {}
        for name, label, _ in ADVANCED_FLAGS:
            self.flags[name] = QtWidgets.QCheckBox(label)
            layout.addWidget(self.flags[name])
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

    def set_options(self, options):
        for name, widget in self.fields.items():
            widget.set_silently(getattr(options, name))
        self.sample.setChecked(options.sampleEnabled)
        self.pre_roll.setChecked(options.preRoll)
        self.attrs.set_names(options.attrs)
        self.prefixes.set_names(options.attrPrefixes)
        for name, box in self.flags.items():
            box.setChecked(getattr(options, name))
        for name, line in self.callbacks.items():
            line.setText(getattr(options, name))

    def options(self):
        return AbcOptions(
            sampleEnabled=self.sample.isChecked(),
            preRoll=self.pre_roll.isChecked(),
            attrs=self.attrs.names(),
            attrPrefixes=self.prefixes.names(),
            **{name: widget.value() for name, widget in self.fields.items()},
            **{name: box.isChecked() for name, box in self.flags.items()},
            **{name: line.text() for name, line in self.callbacks.items()})
