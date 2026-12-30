"""The table of export items."""
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from .options import MODE_LABELS, START_END, fmt
from .settings import DONE, EXPORTING, FAILED, READY

CHECK, NAME, OBJECTS, RANGE, OUTPUT, STATUS = range(6)
STATUS_COLOR = {DONE: "#7fc77f", FAILED: "#e57373", EXPORTING: "#f0c060"}


class CheckDelegate(QtWidgets.QStyledItemDelegate):
    """The whole cell is the check box, and every press toggles it once."""

    def paint(self, painter, option, index):
        style = option.widget.style()
        style.drawPrimitive(QtWidgets.QStyle.PE_PanelItemViewItem, option, painter, option.widget)
        size = QtCore.QSize(style.pixelMetric(QtWidgets.QStyle.PM_IndicatorWidth),
                            style.pixelMetric(QtWidgets.QStyle.PM_IndicatorHeight))
        box = QtWidgets.QStyleOptionViewItem(option)
        box.rect = QtWidgets.QStyle.alignedRect(
            Qt.LeftToRight, Qt.AlignCenter, size, option.rect)
        checked = Qt.CheckState(index.data(Qt.CheckStateRole)) == Qt.Checked
        box.state = QtWidgets.QStyle.State_Enabled | (
            QtWidgets.QStyle.State_On if checked else QtWidgets.QStyle.State_Off)
        style.drawPrimitive(QtWidgets.QStyle.PE_IndicatorItemViewItemCheck,
                            box, painter, option.widget)

    def editorEvent(self, event, model, option, index):
        # A quick second click arrives as a double click, so both must count.
        if (event.type() in (QtCore.QEvent.MouseButtonPress, QtCore.QEvent.MouseButtonDblClick)
                and event.button() == Qt.LeftButton):
            self.parent().toggled.emit(index.row())
            return True
        return event.type() == QtCore.QEvent.MouseButtonRelease


class ItemTable(QtWidgets.QTableWidget):
    """Displays items; all changes go through the window that owns them."""

    toggled = QtCore.Signal(int)

    def __init__(self):
        super().__init__(0, 6)
        self.setHorizontalHeaderLabels(
            ["", "Name", "Objects", "Frame Range", "Output File", "Status"])
        self.verticalHeader().hide()
        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.setItemDelegateForColumn(CHECK, CheckDelegate(self))
        for column, width in enumerate((36, 110, 70, 200, 150, 80)):
            self.setColumnWidth(column, width)
        self.horizontalHeader().setSectionResizeMode(OUTPUT, QtWidgets.QHeaderView.Stretch)

    def show_items(self, settings, status, current):
        """Rebuild all rows. ``status`` maps id(item) to (status, tooltip)."""
        blocker = QtCore.QSignalBlocker(self)
        self.setRowCount(len(settings.items))
        base = self.palette().color(QtGui.QPalette.Text)
        for row, item in enumerate(settings.items):
            state, tip = status.get(id(item), (READY, ""))
            frames = f"{fmt(item.start)}-{fmt(item.end)}"
            if item.mode != START_END:
                frames += f" ({MODE_LABELS[item.mode]})"
            texts = ("", item.name, str(len(item.objects)), frames,
                     settings.output_name(item), state)
            for column, text in enumerate(texts):
                cell = QtWidgets.QTableWidgetItem(text)
                color = QtGui.QColor(
                    STATUS_COLOR.get(state, base) if column == STATUS else base)
                color.setAlpha(255 if item.enabled else 80)
                cell.setForeground(color)
                self.setItem(row, column, cell)
            self.item(row, STATUS).setToolTip(tip)
            self.item(row, CHECK).setCheckState(Qt.Checked if item.enabled else Qt.Unchecked)
        if 0 <= current < len(settings.items):
            self.selectRow(current)
        del blocker
