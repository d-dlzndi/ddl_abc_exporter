"""UI layout mockup only: sample data, nothing is wired up.

python mockup/batch_ui_mockup.py          open both states as windows
python mockup/batch_ui_mockup.py --save   write the PNG files next to this script
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from PySide6 import QtGui, QtWidgets
from PySide6.QtCore import Qt

from ddl_abc_exporter.host import StandaloneHost
from ddl_abc_exporter.options import AbcOptions
from ddl_abc_exporter.options_widget import CollapsibleFrame, FloatField, OptionsWidget
from ddl_abc_exporter.window import _dark_palette

W = QtWidgets
FOLDER = "D:/project/shot010/cache/abc"
# name, objects, range mode, frames
ITEMS = [
    ("hand", ["|char|geo|hand_L", "|char|geo|hand_R"], "Start/End", "101-391"),
    ("body", ["|char|geo|body", "|char|geo|cloth", "|char|geo|shoes"], "Time Slider", "101-391"),
    ("prop_sword", ["|props|sword"], "Start/End", "150-220"),
    ("camera", ["|cam|shotCam"], "Render settings", "101-400"),
]
STATUS_COLOR = {"완료": "#7fc77f", "실패": "#e57373", "진행 중": "#f0c060"}


def button(text, enabled=True):
    widget = W.QPushButton(text)
    widget.setEnabled(enabled)
    return widget


def row(*widgets, stretch=None):
    layout = W.QHBoxLayout()
    for widget in widgets:
        layout.addWidget(widget, 1 if widget is stretch else 0)
    if stretch is None:
        layout.addStretch(1)
    return layout


def common_options():
    panel = OptionsWidget(StandaloneHost())
    options = AbcOptions(attrs=["shop_materialpath", "vray_set_membership"])
    for name in ("uvWrite", "writeColorSets", "writeFaceSets", "worldSpace",
                 "writeVisibility", "writeUVSets"):
        setattr(options, name, True)
    panel.set_options(options)
    # Ranges move to the items; step, samples and pre-roll stay common.
    frames = panel.findChildren(CollapsibleFrame)
    frames[0].hide()
    frames[1].hide()
    box = W.QWidget()
    form = W.QFormLayout(box)
    form.setLabelAlignment(Qt.AlignRight)

    def fields(*values):
        holder = W.QWidget()
        layout = W.QHBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        for value in values:
            if value is None:
                layout.addWidget(W.QCheckBox())
            elif isinstance(value, str):
                layout.addWidget(W.QLabel(value))
            else:
                field = FloatField()
                field.setFixedWidth(64)
                field.set_silently(value)
                field.setEnabled(value == 1.0 and len(values) == 1)
                layout.addWidget(field)
        layout.addStretch(1)
        return holder

    form.addRow("Step:", fields(1.0))
    form.addRow("Frame relative sample:", fields(None, "Low", -0.2, "High", 0.2))
    form.addRow("Pre-Roll:", fields(None, "Start", 0.0, "Step", 1.0))
    panel.widget().layout().insertWidget(0, CollapsibleFrame("General Options", box))
    panel.attrs.list.setFixedHeight(90)
    panel.prefixes.list.setFixedHeight(60)
    group = W.QGroupBox("공통 옵션 (모든 항목에 적용)")
    layout = W.QVBoxLayout(group)
    layout.addWidget(panel)
    return group


def build(title, maya, scene, prefix, statuses, selected, progress, log):
    window = W.QMainWindow()
    window.setWindowTitle(title)
    central = W.QWidget()
    window.setCentralWidget(central)
    root = W.QVBoxLayout(central)

    # 1. files
    files = W.QGroupBox("파일")
    grid = W.QGridLayout(files)
    lines = (
        ("작업 파일 (.json):", f"{FOLDER}/abc_export.json",
         [button("New"), button("Open..."), button("Save")]),
        ("씬 파일:", scene, [button("Browse..."), button("현재 씬 사용", maya)]),
        ("Export 폴더:", FOLDER, [button("Browse...")]),
    )
    for y, (label, value, buttons) in enumerate(lines):
        grid.addWidget(W.QLabel(label), y, 0, Qt.AlignRight)
        grid.addWidget(W.QLineEdit(value), y, 1)
        grid.addLayout(row(*buttons), y, 2)
    names = W.QHBoxLayout()
    for label, value in (("말머리", prefix), ("뒷머리", "")):
        names.addWidget(W.QLabel(label))
        field = W.QLineEdit(value)
        field.setFixedWidth(140)
        names.addWidget(field)
    names.addWidget(W.QLabel(f"→  {prefix}hand.abc,  {prefix}body.abc,  ..."))
    names.addStretch(1)
    grid.addWidget(W.QLabel("파일명 공통:"), 3, 0, Qt.AlignRight)
    grid.addLayout(names, 3, 1, 1, 2)
    root.addWidget(files)

    # 2. items
    items = W.QGroupBox("Export 항목")
    items_layout = W.QVBoxLayout(items)
    table = W.QTableWidget(len(ITEMS), 6)
    table.setHorizontalHeaderLabels(["", "이름", "오브젝트", "Frame Range", "출력 파일", "상태"])
    table.verticalHeader().hide()
    table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
    for y, (name, objects, mode, frames) in enumerate(ITEMS):
        check = W.QTableWidgetItem()
        check.setCheckState(Qt.Checked)
        table.setItem(y, 0, check)
        range_text = frames if mode == "Start/End" else f"{frames} ({mode})"
        for x, text in enumerate((name, f"{len(objects)}개", range_text,
                                  f"{prefix}{name}.abc", statuses[y]), 1):
            cell = W.QTableWidgetItem(text)
            if x == 5 and text in STATUS_COLOR:
                cell.setForeground(QtGui.QColor(STATUS_COLOR[text]))
            table.setItem(y, x, cell)
    header = table.horizontalHeader()
    for x, width in enumerate((28, 100, 70, 200, 150, 60)):
        table.setColumnWidth(x, width)
    header.setSectionResizeMode(4, W.QHeaderView.Stretch)
    table.selectRow(selected)
    items_layout.addWidget(table, 1)
    items_layout.addLayout(row(button("+ 선택한 오브젝트로 추가", maya), button("복제"),
                               button("삭제"), button("▲"), button("▼")))

    # 3. selected item
    name, objects, mode, frames = ITEMS[selected]
    detail = W.QGroupBox(f"선택한 항목: {name}")
    form = W.QGridLayout(detail)
    form.addWidget(W.QLabel("이름:"), 0, 0, Qt.AlignRight)
    form.addWidget(W.QLineEdit(name), 0, 1)
    modes = W.QComboBox()
    modes.addItems(["Start/End", "Time Slider", "Render settings", "Current frame"])
    modes.setCurrentText(mode)
    start, end = FloatField(), FloatField()
    for field, value in zip((start, end), frames.split("-")):
        field.set_silently(float(value))
        field.setEnabled(mode == "Start/End")
    form.addWidget(W.QLabel("Frame range:"), 1, 0, Qt.AlignRight)
    form.addLayout(row(modes, start, end), 1, 1)
    object_list = W.QListWidget()
    object_list.addItems(objects)
    if statuses[selected] == "실패":
        object_list.item(0).setForeground(QtGui.QColor("#e57373"))
        object_list.item(0).setText(objects[0] + "   (씬에 없음)")
    object_list.setFixedHeight(84)
    form.addWidget(W.QLabel("오브젝트:"), 2, 0, Qt.AlignRight | Qt.AlignTop)
    form.addWidget(object_list, 2, 1)
    form.addLayout(row(button("현재 선택으로 교체", maya), button("현재 선택 추가", maya),
                       button("목록에서 제거"), button("Maya에서 선택", maya)), 3, 1)
    form.setColumnStretch(1, 1)

    left = W.QWidget()
    left_layout = W.QVBoxLayout(left)
    left_layout.setContentsMargins(0, 0, 0, 0)
    left_layout.addWidget(items, 1)
    left_layout.addWidget(detail)
    splitter = W.QSplitter()
    splitter.addWidget(left)
    splitter.addWidget(common_options())
    splitter.setSizes([740, 460])
    root.addWidget(splitter, 1)

    # 4. run
    log_view = W.QPlainTextEdit(log)
    log_view.setReadOnly(True)
    log_view.setFixedHeight(76)
    root.addWidget(log_view)
    bar = W.QProgressBar()
    bar.setRange(0, len(ITEMS))
    bar.setValue(progress)
    bar.setFormat(f"{progress} / {len(ITEMS)}")
    running = "진행 중" in statuses
    export = button("체크한 항목 Export (4)", not running)
    export.setMinimumHeight(30)
    root.addLayout(row(bar, button("중단", running), export, stretch=bar))
    window.resize(1240, 900)
    return window


def main():
    app = W.QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setPalette(_dark_palette())
    windows = {
        "1_maya_edit": build(
            "[시안] Maya: 항목 편집", True, "D:/project/shot010/scenes/shot010_v01.ma", "v01_",
            ["대기"] * 4, 0, 0, "작업 파일을 저장했습니다: abc_export.json"),
        "2_standalone_reexport": build(
            "[시안] Standalone: 씬과 말머리를 바꿔 재export", False,
            "D:/project/shot010/scenes/shot010_final.ma", "final_",
            ["완료", "완료", "실패", "진행 중"], 2, 3,
            "[1/4] final_hand.abc 완료 (1분 12초)\n[2/4] final_body.abc 완료 (3분 40초)\n"
            "[3/4] final_prop_sword.abc 실패: 씬에 |props|sword 가 없습니다. 다음 항목을 계속합니다.\n"
            "[4/4] final_camera.abc export 중..."),
    }
    for name, window in windows.items():
        if "--save" in sys.argv:
            window.setAttribute(Qt.WA_DontShowOnScreen)
        window.show()
        app.processEvents()
        if "--save" in sys.argv:
            window.grab().save(str(HERE / f"{name}.png"))
    return 0 if "--save" in sys.argv else app.exec()


if __name__ == "__main__":
    sys.exit(main())
