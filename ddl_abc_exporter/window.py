"""Main window, shared by Maya and the standalone app."""
import copy
import json
import os
import sys
import time
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from . import __version__, maya_ops
from .hierarchy_dialog import HierarchyDialog, cached_nodes
from .host import detect_host
from .item_table import ItemTable
from .options import (CURRENT_FRAME, MODE_LABELS, RENDER_SETTINGS, START_END, TIME_SLIDER,
                      AbcOptions, OptionsError)
from .options_widget import FloatField, OptionsWidget
from .runs import BackgroundRun, LocalRun, release
from .settings import (DEFAULT_NAME, DONE, EXPORTING, FAILED, SKIPPED, AbcSettings, ExportItem,
                       item_name_for, prune_descendants, write_json)

PREFS_FILE = Path.home() / ".ddl_abc_exporter" / "settings.json"
JSON_FILTER = "Abc Settings (*.json)"
MUTED = "color: #9a9a9a;"
_window = None


def _button(text, slot, tip=""):
    button = QtWidgets.QPushButton(text)
    button.clicked.connect(lambda: slot())
    button.setToolTip(tip)
    return button


def _row(*widgets, stretch=None):
    layout = QtWidgets.QHBoxLayout()
    for widget in widgets:
        layout.addWidget(widget, int(widget is stretch))
    if stretch is None:
        layout.addStretch(1)
    return layout


class ExporterWindow(QtWidgets.QMainWindow):
    def __init__(self, host, parent=None, prefs_file=PREFS_FILE):
        super().__init__(parent)
        self._host = host
        self._prefs_file = Path(prefs_file)
        self._prefs = self._read_prefs()
        self._settings = AbcSettings()
        self._own_file = None  # the file that was opened or saved last
        self._saved_state = None
        self._current = -1
        self._status = {}      # id(item) -> (status, tooltip)
        self._run = None
        self._run_items = []
        self._listeners = []

        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        root = QtWidgets.QVBoxLayout(central)
        self.card = self._build_card()
        self.items_box = self._build_items()
        self.detail = self._build_detail()
        self.options = OptionsWidget(host)
        self.options_box = QtWidgets.QGroupBox("Common Options (all items)")
        QtWidgets.QVBoxLayout(self.options_box).addWidget(self.options)
        left = QtWidgets.QWidget()
        left_layout = QtWidgets.QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(self.items_box, 1)
        left_layout.addWidget(self.detail)
        splitter = QtWidgets.QSplitter()
        splitter.addWidget(left)
        splitter.addWidget(self.options_box)
        splitter.setSizes([740, 500])
        root.addWidget(self.card)
        root.addWidget(splitter, 1)
        self.log_view = QtWidgets.QPlainTextEdit(readOnly=True, maximumBlockCount=5000)
        self.log_view.setFixedHeight(90)
        root.addWidget(self.log_view)
        self._build_run_controls(root)
        self._clock = QtCore.QTimer(self, interval=1000)
        self._clock.timeout.connect(self._show_progress)
        self.resize(1280, 940)

        self._reset()
        if host.in_maya:
            self._listeners = host.add_scene_listener(self._sync_scene)

    # -- construction -----------------------------------------------------

    def _accent(self, button):
        color, text = ("#5285a6", "#ffffff") if self._host.in_maya else ("#8ab4f7", "#202124")
        button.setStyleSheet(
            f"QPushButton:enabled {{ background: {color}; color: {text}; font-weight: bold;"
            " border: none; border-radius: 4px; padding: 6px 14px; }")
        return button

    def _build_card(self):
        in_maya = self._host.in_maya
        color = "#5285a6" if in_maya else "#8ab4f7"
        card = QtWidgets.QFrame(objectName="card")
        card.setStyleSheet(f"#card {{ border: 1px solid {color};"
                           f" border-left: 5px solid {color}; border-radius: 4px; }}")
        grid = QtWidgets.QGridLayout(card)
        grid.setContentsMargins(14, 10, 10, 10)
        title = QtWidgets.QLabel("Abc Settings (.json)")
        title.setStyleSheet("font-size: 15px; font-weight: bold;")
        self.settings_path = QtWidgets.QLineEdit()
        self.settings_path.setStyleSheet("font-size: 14px; font-weight: bold; padding: 5px;")
        self.settings_path.setToolTip("Save할 위치입니다. 기존 파일을 열려면 Open을 누르세요.")
        hint = QtWidgets.QLabel(
            "Export Folder, Items, Common Options를 자동으로 불러옵니다. Scene은 현재 열린 Scene을 사용합니다."
            if in_maya else
            "이 파일 하나만 열면 Scene File, Export Folder, Items, Common Options가 모두 자동으로 채워집니다.")
        hint.setStyleSheet(MUTED)
        grid.addWidget(title, 0, 0, Qt.AlignRight | Qt.AlignVCenter)
        grid.addWidget(self.settings_path, 0, 1)
        grid.addLayout(_row(self._accent(_button("Open...", self._open_dialog)),
                            _button("Save", self._save), _button("New", self._new)), 0, 2)
        grid.addWidget(hint, 1, 1, 1, 2)
        grid.addWidget(QtWidgets.QLabel("Scene File:"), 2, 0, Qt.AlignRight)
        if in_maya:
            self.scene = QtWidgets.QLabel()
            self.scene.setStyleSheet(MUTED + " padding: 4px 2px;")
            grid.addWidget(self.scene, 2, 1, 1, 2)
        else:
            self.scene = QtWidgets.QLineEdit()
            self.scene.textChanged.connect(self._scene_edited)
            grid.addWidget(self.scene, 2, 1)
            grid.addLayout(_row(_button("Browse...", self._browse_scene)), 2, 2)
        self.folder = QtWidgets.QLineEdit()
        self.folder.textChanged.connect(self._folder_edited)
        grid.addWidget(QtWidgets.QLabel("Export Folder:"), 3, 0, Qt.AlignRight)
        grid.addWidget(self.folder, 3, 1)
        grid.addLayout(_row(_button("Browse...", self._browse_folder)), 3, 2)
        return card

    def _build_items(self):
        group = QtWidgets.QGroupBox("Export Items")
        layout = QtWidgets.QVBoxLayout(group)
        self.prefix, self.suffix = QtWidgets.QLineEdit(), QtWidgets.QLineEdit()
        for field in (self.prefix, self.suffix):
            field.setFixedWidth(120)
            field.textChanged.connect(self._names_edited)
        self.example = QtWidgets.QLabel()
        top = QtWidgets.QWidget()
        top_layout = QtWidgets.QVBoxLayout(top)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.addLayout(_row(QtWidgets.QLabel("File Name   Prefix"), self.prefix,
                                  QtWidgets.QLabel("Suffix"), self.suffix, self.example))
        self.count = QtWidgets.QLabel()
        top_layout.addLayout(_row(_button("Check All", lambda: self._check_all(True)),
                                  _button("Uncheck All", lambda: self._check_all(False)),
                                  self.count))
        layout.addWidget(top)
        self.table = ItemTable()
        self.table.toggled.connect(self._toggle)
        self.table.currentCellChanged.connect(lambda row, *_: self._select(row))
        layout.addWidget(self.table, 1)
        buttons = [_button("Duplicate", self._duplicate), _button("Delete", self._delete),
                   _button("▲", lambda: self._move(-1)), _button("▼", lambda: self._move(1))]
        if self._host.in_maya:
            buttons.insert(0, _button("+ Add Item from Selection", self._add_item))
        bottom = QtWidgets.QWidget()
        bottom.setLayout(_row(*buttons))
        bottom.layout().setContentsMargins(0, 0, 0, 0)
        layout.addWidget(bottom)
        self._item_controls = (top, bottom)
        return group

    def _build_detail(self):
        group = QtWidgets.QGroupBox("Selected Item")
        grid = QtWidgets.QGridLayout(group)
        self.name = QtWidgets.QLineEdit()
        self.name.textEdited.connect(lambda text: self._edit(name=text))
        self.mode = QtWidgets.QComboBox()
        for mode in (START_END, TIME_SLIDER, RENDER_SETTINGS, CURRENT_FRAME):
            self.mode.addItem(MODE_LABELS[mode], mode)
        self.mode.activated.connect(lambda _: self._edit(mode=self.mode.currentData()))
        self.start, self.end = FloatField(), FloatField()
        self.start.valueChanged.connect(lambda value: self._edit(start=value))
        self.end.valueChanged.connect(lambda value: self._edit(end=value))
        self.objects = QtWidgets.QListWidget()
        self.objects.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.objects.setFixedHeight(84)
        for y, label in enumerate(("Name:", "Frame Range:", "Objects:")):
            vertical = Qt.AlignTop if label == "Objects:" else Qt.AlignVCenter
            grid.addWidget(QtWidgets.QLabel(label), y, 0, Qt.AlignRight | vertical)
        grid.addWidget(self.name, 0, 1)
        grid.addLayout(_row(self.mode, self.start, self.end), 1, 1)
        grid.addWidget(self.objects, 2, 1)
        remove = _button("Remove", self._remove_objects, "목록에서 고른 Object를 뺍니다.")
        if self._host.in_maya:
            buttons = [
                _button("Replace with Selection", lambda: self._take_selection(replace=True)),
                _button("Add Selection", lambda: self._take_selection(replace=False)), remove,
                _button("Select in Scene", self._select_in_scene,
                        "이 Item의 Object를 지금 열린 Maya Scene에서 선택합니다.")]
        else:
            buttons = [_button("Load Scene Hierarchy...", self._load_hierarchy,
                               "Scene을 백그라운드에서 새로 읽습니다. 읽는 중에 취소할 수 있습니다."),
                       remove]
        grid.addLayout(_row(*buttons), 3, 1)
        grid.setColumnStretch(1, 1)
        return group

    def _build_run_controls(self, root):
        self.background = QtWidgets.QRadioButton("Background")
        self.local = QtWidgets.QRadioButton("Local (current Maya)")
        if self._host.in_maya:
            hint = QtWidgets.QLabel()
            hint.setStyleSheet(MUTED)
            self.background.toggled.connect(lambda on: hint.setText(
                "Scene을 다시 여는 시간이 추가되지만, export 중에도 Maya를 계속 쓸 수 있습니다." if on else
                "Scene을 다시 열지 않고 바로 시작하지만, 끝날 때까지 Maya를 쓸 수 없습니다."))
            self.mode_box = QtWidgets.QWidget()
            self.mode_box.setLayout(_row(QtWidgets.QLabel("Export Mode:"),
                                         self.background, self.local, hint))
            self.mode_box.layout().setContentsMargins(0, 0, 0, 0)
            root.addWidget(self.mode_box)
            self.background.setChecked(True)
            self.local.setChecked(self._prefs.get("export_mode") == "local")
        else:
            self.background.setChecked(True)
            self.mode_box = None
        self.bar = QtWidgets.QProgressBar()
        self.bar.setRange(0, 1)
        self.bar.setFormat("")
        self.stop_button = _button("Stop", self._stop)
        self.export_checked = _button("Export Checked", lambda: self._export(
            [i for i in self._settings.items if i.enabled]))
        self.export_all = self._accent(
            _button("Export All", lambda: self._export(list(self._settings.items))))
        root.addLayout(_row(self.bar, self.stop_button, self.export_checked,
                            self.export_all, stretch=self.bar))

    # -- small helpers ----------------------------------------------------

    def _log(self, text):
        self.log_view.appendPlainText(text)

    def _warn(self, text):
        QtWidgets.QMessageBox.warning(self, "DDL Abc Exporter", text)

    def _ask(self, text):
        return QtWidgets.QMessageBox.question(
            self, "DDL Abc Exporter", text) == QtWidgets.QMessageBox.Yes

    @property
    def _item(self):
        items = self._settings.items
        return items[self._current] if 0 <= self._current < len(items) else None

    def _read_prefs(self):
        try:
            prefs = json.loads(self._prefs_file.read_text(encoding="utf-8"))
            return prefs if isinstance(prefs, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write_prefs(self):
        mode = "local" if self.local.isChecked() else "background"
        try:
            write_json(self._prefs_file, {
                "options": self.options.options().to_dict(), "export_mode": mode,
                "last_folder": self._prefs.get("last_folder", "")})
        except OSError:
            pass  # losing these conveniences must not get in the way of closing

    # -- settings document ------------------------------------------------

    def _collect(self):
        """The document as it is now, options panel included."""
        self._settings.options = self.options.options()
        return self._settings

    def _state(self):
        """What counts as an unsaved change."""
        data = self._collect().to_dict()
        if self._host.in_maya:
            del data["scene"]
        for item in data["items"]:
            if item["mode"] != START_END:  # follows the scene, not the user
                del item["start"], item["end"]
        return data

    def _reset(self):
        """Start a new document."""
        settings = AbcSettings()
        if self._host.in_maya:
            settings.folder = self._host.default_directory()
        settings.options = AbcOptions()
        if "options" in self._prefs:
            settings.options = AbcOptions.from_dict(self._prefs["options"])
        elif self._host.in_maya:
            # First run: start from what the user already uses in Maya.
            settings.options = self._host.native_options()
        self._show_document(settings, None)

    def _show_document(self, settings, path):
        self._settings = settings
        self._own_file = path
        self._status = {}
        self.options.set_options(settings.options)
        for field, text in ((self.folder, settings.folder), (self.prefix, settings.prefix),
                            (self.suffix, settings.suffix)):
            blocker = QtCore.QSignalBlocker(field)
            field.setText(text)
            del blocker
        self.settings_path.setText(path or self._default_file(settings.folder))
        if not self._host.in_maya:
            blocker = QtCore.QSignalBlocker(self.scene)
            self.scene.setText(settings.scene)
            del blocker
        self._current = 0 if settings.items else -1
        self._sync_scene()
        self._saved_state = self._state()

    @staticmethod
    def _default_file(folder):
        return os.path.join(folder, DEFAULT_NAME).replace("\\", "/") if folder else ""

    def _confirm_discard(self):
        """Offer to save changes. False means the user wants to stay."""
        if not self._settings.items or self._state() == self._saved_state:
            return True
        answer = QtWidgets.QMessageBox.question(
            self, "DDL Abc Exporter", "Abc Settings에 저장하지 않은 변경이 있습니다. 저장할까요?",
            QtWidgets.QMessageBox.Save | QtWidgets.QMessageBox.Discard
            | QtWidgets.QMessageBox.Cancel)
        if answer == QtWidgets.QMessageBox.Save:
            return self._save()
        return answer == QtWidgets.QMessageBox.Discard

    def _new(self):
        if self._confirm_discard():
            self._reset()

    def _open_dialog(self):
        folder = self.folder.text() or self._prefs.get("last_folder", "")
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open", folder, JSON_FILTER)
        if path and self._confirm_discard():
            self.open_file(path)

    def open_file(self, path):
        try:
            settings = AbcSettings.load(path)
        except (OSError, ValueError) as error:
            self._warn(f"파일을 열 수 없습니다.\n{path}\n\n{error}")
            return
        path = os.path.abspath(path).replace("\\", "/")
        self._prefs["last_folder"] = os.path.dirname(path)
        self._show_document(settings, path)
        self._log(f"Abc Settings를 불러왔습니다: {path}")

    def _save(self):
        path = self.settings_path.text().strip()
        if not os.path.isabs(path):
            self._warn("Abc Settings를 저장할 전체 경로가 필요합니다. Export Folder를 먼저 지정해 주세요.")
            return False
        if not path.lower().endswith(".json"):
            path += ".json"
        same = self._own_file and os.path.normcase(
            os.path.abspath(path)) == os.path.normcase(os.path.abspath(self._own_file))
        if not same and os.path.exists(path) and not self._ask(
                f"다른 Abc Settings 파일이 이미 있습니다. 덮어쓸까요?\n{path}"):
            return False
        try:
            self._collect().save(path)
        except OSError as error:
            self._warn(f"저장할 수 없습니다.\n{error}")
            return False
        self._own_file = path
        self.settings_path.setText(path)
        self._saved_state = self._state()
        self._log(f"Abc Settings를 저장했습니다: {path}")
        return True

    # -- scene and folder -------------------------------------------------

    def _sync_scene(self):
        """Follow the open scene: its path and the scene-driven ranges."""
        if self._host.in_maya:
            path = self._host.scene_path()
            self._settings.scene = path
            self.scene.setText(f"{path or 'untitled'}   (current scene, read-only)")
        if not self._run:
            for item in self._settings.items:
                frames = self._host.query_range(item.mode)
                if frames:
                    item.start, item.end = frames
        self._refresh()

    def _scene_edited(self, text):
        self._settings.scene = text.strip().replace("\\", "/")
        self._status = {}
        self._refresh()

    def _browse_scene(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Scene File", self._settings.scene, "Maya Scene (*.ma *.mb)")
        if path:
            self.scene.setText(path)

    def _folder_edited(self, text):
        # The settings file lives with the caches, so it moves along with them.
        old = self._settings.folder.rstrip("/")
        folder = text.strip().replace("\\", "/")
        self._settings.folder = folder
        path = self.settings_path.text()
        if not path or os.path.dirname(path) == old:
            name = os.path.basename(path) or DEFAULT_NAME
            self.settings_path.setText(f"{folder.rstrip('/')}/{name}" if folder else "")
        self._status = {}
        self._refresh_table()

    def _browse_folder(self):
        folder = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Export Folder", self._settings.folder)
        if folder:
            self.folder.setText(folder)

    # -- items ------------------------------------------------------------

    def _names_edited(self):
        self._settings.prefix = self.prefix.text()
        self._settings.suffix = self.suffix.text()
        self._status = {}
        self._refresh_table()

    def _toggle(self, row):
        if not self._run:
            item = self._settings.items[row]
            item.enabled = not item.enabled
            self._refresh_table()

    def _check_all(self, on):
        for item in self._settings.items:
            item.enabled = on
        self._refresh_table()

    def _select(self, row):
        if row >= 0:
            self._current = row
            self._refresh_detail()

    def _insert(self, item):
        self._current += 1
        self._settings.items.insert(self._current, item)
        self._refresh()

    def _taken_names(self):
        return [i.name for i in self._settings.items]

    def _add_item(self):
        objects = self._host.selection()
        if not objects:
            self._warn("선택된 Object가 없습니다. Maya에서 먼저 선택해 주세요.")
            return
        start, end = self._host.query_range(TIME_SLIDER)
        self._current = len(self._settings.items) - 1
        self._insert(ExportItem(item_name_for(objects, self._taken_names()), objects,
                                TIME_SLIDER, start, end))
        self.name.setFocus()
        self.name.selectAll()

    def _duplicate(self):
        if self._item:
            item = copy.deepcopy(self._item)
            item.name = item_name_for([item.name], self._taken_names())
            self._insert(item)

    def _delete(self):
        if self._item:
            self._status.pop(id(self._item), None)
            del self._settings.items[self._current]
            self._current = min(self._current, len(self._settings.items) - 1)
            self._refresh()

    def _move(self, offset):
        items, old, new = self._settings.items, self._current, self._current + offset
        if self._item and 0 <= new < len(items):
            items[old], items[new] = items[new], items[old]
            self._current = new
            self._refresh()

    # -- selected item ----------------------------------------------------

    def _edit(self, **changes):
        item = self._item
        if not item:
            return
        for name, value in changes.items():
            setattr(item, name, value)
        frames = self._host.query_range(item.mode) if "mode" in changes else None
        if frames:
            item.start, item.end = frames
        self._status.pop(id(item), None)
        self._refresh_table()
        if "name" not in changes:  # rewriting the field would move the cursor
            self._refresh_detail()

    def _take_selection(self, replace):
        selection = self._host.selection()
        if not selection:
            self._warn("선택된 Object가 없습니다. Maya에서 먼저 선택해 주세요.")
        elif self._item:
            old = [] if replace else self._item.objects
            self._edit(objects=prune_descendants(old + selection))

    def _remove_objects(self):
        if self._item:
            rows = {self.objects.row(i) for i in self.objects.selectedItems()}
            self._edit(objects=[o for y, o in enumerate(self._item.objects) if y not in rows])

    def _select_in_scene(self):
        if self._item:
            self._host.select(self._item.objects)

    def _missing(self, objects):
        if self._host.in_maya:
            return self._host.missing(objects)
        nodes = cached_nodes(self._settings.scene)
        return [] if nodes is None else set(objects).difference(nodes)

    def _load_hierarchy(self):
        if not self._item:
            return
        if not os.path.isfile(self._settings.scene):
            self._warn(f"Scene File을 찾을 수 없습니다.\n{self._settings.scene}")
            return
        used_by = {}
        for item in self._settings.items:
            for path in item.objects:
                used_by.setdefault(path, []).append(item.name)
        dialog = HierarchyDialog(self._settings.scene, self._item, used_by, self)
        if dialog.exec():
            self._edit(objects=dialog.objects)
        self._refresh_detail()  # missing objects may be known now
        dialog.deleteLater()

    # -- widgets ----------------------------------------------------------

    def _refresh(self):
        self.setWindowTitle(
            f"DDL Abc Exporter v{__version__} - {self._settings.scene or 'untitled'}")
        self._refresh_table()
        self._refresh_detail()

    def _refresh_table(self):
        items = self._settings.items
        self.table.show_items(self._settings, self._status, self._current)
        sample = items[0] if items else ExportItem("name")
        self.example.setText(f"→  {self._settings.output_name(sample)}")
        checked = sum(i.enabled for i in items)
        self.count.setText(f"{checked} / {len(items)} checked")
        self.export_checked.setText(f"Export Checked ({checked})")
        self.export_all.setText(f"Export All ({len(items)})")
        idle = self._run is None
        self.export_checked.setEnabled(idle and checked > 0)
        self.export_all.setEnabled(idle and bool(items))
        self.stop_button.setEnabled(not idle)
        for widget in (self.card, self.options_box, self.mode_box, *self._item_controls):
            if widget:
                widget.setEnabled(idle)

    def _refresh_detail(self):
        item = self._item
        self.detail.setEnabled(bool(item) and self._run is None)
        self.detail.setTitle(f"Selected Item: {item.name}" if item else "Selected Item")
        shown = item or ExportItem("", mode=START_END, start=0, end=0)
        if self.name.text() != shown.name:
            self.name.setText(shown.name)
        self.mode.setCurrentIndex(self.mode.findData(shown.mode))
        for field, value in ((self.start, shown.start), (self.end, shown.end)):
            field.set_silently(value)
            field.setEnabled(shown.mode == START_END)
        self.objects.clear()
        missing = set(self._missing(shown.objects))
        for path in shown.objects:
            entry = QtWidgets.QListWidgetItem(path)
            if path in missing:
                entry.setText(f"{path}   (not in scene)")
                entry.setForeground(QtGui.QColor("#e57373"))
            self.objects.addItem(entry)

    # -- export -----------------------------------------------------------

    def _export(self, items):
        self._sync_scene()
        settings = self._collect()
        try:
            settings.validate(items)
            if not self._host.in_maya and not os.path.isfile(settings.scene):
                raise OptionsError(f"Scene File을 찾을 수 없습니다.\n{settings.scene}")
        except OptionsError as error:
            self._warn(str(error))
            return
        existing = [p for p in map(settings.output_path, items) if os.path.exists(p)]
        if existing:
            names = "\n".join(os.path.basename(p) for p in existing[:10])
            more = f"\n... 외 {len(existing) - 10}개" if len(existing) > 10 else ""
            if not self._ask(f"이미 있는 파일 {len(existing)}개를 덮어쓸까요?\n\n{names}{more}"):
                return
        if self._own_file is None or self._state() != self._saved_state:
            self._save()  # so that this export can be repeated later

        jobs = [{"name": i.name, "objects": i.objects, "mode": i.mode, "start": i.start,
                 "end": i.end, "path": settings.output_path(i)} for i in items]
        if self._host.in_maya:
            for job in jobs:  # already read from the open scene
                job["mode"] = START_END
        try:
            run = self._make_run(jobs, copy.deepcopy(settings.options))
        except (RuntimeError, OSError) as error:
            self._warn(f"export를 준비하지 못했습니다.\n{error}")
            return
        self._run, self._run_items = run, items
        self._status = {}
        self._done = 0
        self._stopping = False
        self._stage = "Starting"
        self._began = time.time()
        self.bar.setRange(0, len(items))
        self._show_progress()
        self._clock.start()
        self._refresh()
        run.event.connect(self._on_event)
        run.finished.connect(self._on_finished)
        run.start()

    def _make_run(self, jobs, options):
        if self._host.in_maya and self.local.isChecked():
            return LocalRun(lambda stop: maya_ops.export_events(jobs, options, stop), self)
        request = {"command": "export", "items": jobs, "options": options.to_dict(),
                   "scene": self._settings.scene}
        run = BackgroundRun(request, self)
        if options.verbose:
            run.output.connect(self._log)
        if self._host.in_maya:
            QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                run.request["workspace"] = self._host.workspace()
                run.request["scene"] = self._host.scene_for_background(run.folder)
            except Exception:
                release(run)
                raise
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()
        return run

    def _show_progress(self):
        seconds = int(time.time() - self._began)
        self.bar.setValue(self._done)
        self.bar.setFormat(f"{self._done} / {len(self._run_items)}   {self._stage}   "
                           f"{seconds // 60:02d}:{seconds % 60:02d}")

    def _on_event(self, event):
        kind = event["event"]
        if kind == "item":
            self._on_item(event)
        elif kind == "opening":
            self._stage = "Opening scene"
            self._log("백그라운드에서 Scene을 여는 중...")
        elif kind == "log":
            self._log(event["message"])
        elif kind == "fatal":
            self._log(f"Failed: {event['message']}")
            for item in self._run_items:
                if self._status.get(id(item), (EXPORTING,))[0] == EXPORTING:
                    self._status[id(item)] = (FAILED, event["message"])
        self._show_progress()
        self._refresh_table()

    def _on_item(self, event):
        item = self._run_items[event["index"]]
        state, message = event["status"], event.get("message", "")
        self._status[id(item)] = (state, message)
        name = f"[{event['index'] + 1}/{len(self._run_items)}] {self._settings.output_name(item)}"
        if state == EXPORTING:
            self._stage = item.name
            return
        self._done += 1
        if state == DONE:
            item.start, item.end = event["start"], event["end"]
            self._log(f"{name} Done ({event['seconds']:.1f}초)")
        elif state == FAILED:
            self._log(f"{name} Failed: {message}")
        else:
            self._log(f"{name} Skipped")

    def _stop(self):
        exporting = any(s[0] == EXPORTING for s in self._status.values())
        if isinstance(self._run, LocalRun) or (exporting and not self._stopping):
            self._stopping = True
            self._run.stop()
            self._log("지금 export 중인 Item이 끝나면 멈춥니다."
                      + ("" if isinstance(self._run, LocalRun)
                         else " 바로 멈추려면 Stop을 한 번 더 누르세요."))
        else:
            self._run.kill()

    def _on_finished(self):
        run, self._run = self._run, None
        self._clock.stop()
        if isinstance(run, BackgroundRun):
            release(run)
        else:
            run.deleteLater()
        for item in self._run_items:
            if self._status.get(id(item), (EXPORTING,))[0] == EXPORTING:  # killed
                self._status[id(item)] = (SKIPPED, "")
        states = [self._status[id(item)][0] for item in self._run_items]
        self._stage = "Finished"
        self._show_progress()
        self._log("export 종료: " + ", ".join(
            f"{s} {states.count(s)}" for s in (DONE, FAILED, SKIPPED) if s in states))
        for item in self._run_items:
            state, message = self._status[id(item)]
            if state == FAILED:
                self._log(f"  Failed: {item.name} - {message.splitlines()[0]}")
        self._sync_scene()

    # -- events -----------------------------------------------------------

    def changeEvent(self, event):
        super().changeEvent(event)
        # Render settings have no change event; re-read them on activation.
        if (event.type() == QtCore.QEvent.ActivationChange
                and self._listeners and self.isActiveWindow()):
            self._sync_scene()

    def closeEvent(self, event):
        if self._run:
            if not self._ask("export가 진행 중입니다. 중단하고 닫을까요?"):
                event.ignore()
                return
            if self._run and isinstance(self._run, LocalRun):
                self._run.stop()
                self._run.blockSignals(True)
                self._run = None
            elif self._run:
                self._run.kill()  # _on_finished runs during this call
        if not self._confirm_discard():
            event.ignore()
            return
        self._write_prefs()
        if self._listeners:
            self._host.remove_scene_listener(self._listeners)
            self._listeners = []
        super().closeEvent(event)


def show():
    """Open the window inside Maya, or raise the one that is already open."""
    global _window
    import shiboken6
    from maya import OpenMayaUI

    if _window is not None and shiboken6.isValid(_window) and _window.isVisible():
        _window.raise_()
        _window.activateWindow()
        return _window
    main_window = shiboken6.wrapInstance(int(OpenMayaUI.MQtUtil.mainWindow()), QtWidgets.QWidget)
    _window = ExporterWindow(detect_host(), main_window)
    _window.setWindowFlag(Qt.Window)
    _window.show()
    return _window


def main():
    """Run as a standalone application: [settings.json]"""
    import qdarktheme
    app = QtWidgets.QApplication(sys.argv)
    qdarktheme.setup_theme("dark")
    window = ExporterWindow(detect_host())
    window.show()
    if len(sys.argv) > 1:
        window.open_file(sys.argv[1])
    return app.exec()
