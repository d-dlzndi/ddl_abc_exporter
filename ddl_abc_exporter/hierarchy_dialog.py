"""Pick objects from a scene that is read by a background mayapy."""
import os
import time

from PySide6 import QtCore, QtWidgets
from PySide6.QtCore import Qt

from .runs import BackgroundRun, release
from .settings import prune_descendants

_cache = {}  # scene path -> (file stamp, node paths)


def _stamp(scene):
    info = os.stat(scene)
    return info.st_mtime_ns, info.st_size


def cached_nodes(scene):
    """Node paths of an already loaded, unchanged scene, or None."""
    stamp, nodes = _cache.get(scene, (None, None))
    try:
        return nodes if stamp == _stamp(scene) else None
    except OSError:
        return None


class HierarchyDialog(QtWidgets.QDialog):
    """Reads the scene (cancellable) unless cached, then shows its tree.

    After accept(), ``objects`` holds the checked paths.
    """

    def __init__(self, scene, item, used_by, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Scene Hierarchy - {os.path.basename(scene)}")
        self.objects = []
        self._scene, self._item, self._used_by = scene, item, used_by
        self._run = None
        self._nodes = {}
        self._pages = QtWidgets.QStackedLayout(self)
        self._pages.addWidget(self._loading_page())
        self._pages.addWidget(self._tree_page())
        self._timer = QtCore.QTimer(self, interval=1000)
        self._timer.timeout.connect(self._tick)
        self.finished.connect(self._cancel_run)
        self.resize(560, 600)
        nodes = cached_nodes(scene)
        if nodes is None:
            self.load()
        else:
            self._show_nodes(nodes)

    # -- loading ----------------------------------------------------------

    def _loading_page(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(40, 0, 40, 0)
        title = QtWidgets.QLabel("Loading Scene")
        title.setStyleSheet("font-size: 16px; font-weight: bold;")
        path = QtWidgets.QLabel(self._scene)
        path.setWordWrap(True)
        self.step = QtWidgets.QLabel()
        self.step.setWordWrap(True)
        self.bar = QtWidgets.QProgressBar()
        self.bar.setTextVisible(False)
        self.elapsed = QtWidgets.QLabel()
        self.cancel = QtWidgets.QPushButton("Cancel")
        self.cancel.clicked.connect(self.reject)
        bottom = QtWidgets.QHBoxLayout()
        bottom.addWidget(self.elapsed, 1)
        bottom.addWidget(self.cancel)
        layout.addStretch(1)
        for widget in (title, path, self.step, self.bar):
            layout.addWidget(widget)
        layout.addLayout(bottom)
        layout.addStretch(1)
        return page

    def load(self):
        self._cancel_run()
        self._pages.setCurrentIndex(0)
        self.bar.setRange(0, 0)
        self.step.setText("1 / 2   mayapy를 시작하는 중...")
        self._began = time.time()
        self._tick()
        self._timer.start()
        # Taken before reading, so a save during the load invalidates the result.
        self._stamp = _stamp(self._scene)
        self._run = BackgroundRun({"command": "hierarchy", "scene": self._scene}, self)
        self._run.event.connect(self._on_event)
        self._run.start()

    def _tick(self):
        self.elapsed.setText(f"Elapsed: {int(time.time() - self._began)}s")

    def _on_event(self, event):
        if event["event"] == "opening":
            self.step.setText("2 / 2   Scene을 여는 중...")
        elif event["event"] == "finished":
            nodes = self._run.result()
            _cache[self._scene] = (self._stamp, nodes)
            self._timer.stop()
            self._show_nodes(nodes)
        elif event["event"] == "fatal":
            self._timer.stop()
            self.bar.setRange(0, 1)
            self.step.setText(f"Failed: {event['message']}")

    def _cancel_run(self):
        self._timer.stop()
        if self._run:
            release(self._run)
            self._run = None

    # -- tree -------------------------------------------------------------

    def _tree_page(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.addWidget(QtWidgets.QLabel(f"Item {self._item.name} 에 넣을 Object를 체크하세요."))
        self.missing = QtWidgets.QLabel()
        self.missing.setStyleSheet("color: #e57373;")
        self.missing.setWordWrap(True)
        layout.addWidget(self.missing)
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Search name")
        self.search.textChanged.connect(self._filter)
        layout.addWidget(self.search)
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderLabels(["Object", "Used by Item"])
        self.tree.setColumnWidth(0, 320)
        self.tree.itemChanged.connect(self._update_button)
        layout.addWidget(self.tree, 1)
        reload = QtWidgets.QPushButton("Reload")
        reload.setToolTip("Scene을 처음부터 다시 읽습니다. Reference 파일이 바뀌었을 때 사용하세요.")
        reload.clicked.connect(self.load)
        close = QtWidgets.QPushButton("Cancel")
        close.clicked.connect(self.reject)
        self.replace = QtWidgets.QPushButton("Replace Objects")
        self.replace.clicked.connect(self._accept)
        buttons = QtWidgets.QHBoxLayout()
        buttons.addWidget(reload)
        buttons.addStretch(1)
        buttons.addWidget(close)
        buttons.addWidget(self.replace)
        layout.addLayout(buttons)
        return page

    def _show_nodes(self, paths):
        blocker = QtCore.QSignalBlocker(self.tree)
        self.tree.clear()
        self.search.clear()
        self._nodes = {}
        checked = set(self._item.objects)
        tops = []
        # Shallow paths first, so that every parent exists before its children.
        for path in sorted(paths, key=lambda p: p.count("|")):
            parent, _, name = path.rpartition("|")
            node = QtWidgets.QTreeWidgetItem([name, ", ".join(self._used_by.get(path, []))])
            node.setCheckState(0, Qt.Checked if path in checked else Qt.Unchecked)
            if parent in self._nodes:
                self._nodes[parent].addChild(node)
            else:
                tops.append(node)
            self._nodes[path] = node
        self.tree.addTopLevelItems(tops)
        self.tree.expandToDepth(0)
        for path in checked & self._nodes.keys():
            self._expand_parents(self._nodes[path])
        del blocker
        missing = [o for o in self._item.objects if o not in self._nodes]
        self.missing.setText("Not in scene: " + ", ".join(missing))
        self.missing.setVisible(bool(missing))
        self._update_button()
        self._pages.setCurrentIndex(1)

    @staticmethod
    def _expand_parents(node):
        while node.parent():
            node = node.parent()
            node.setExpanded(True)

    def _filter(self, text):
        text = text.strip().lower()
        for node in self._nodes.values():
            node.setHidden(bool(text))
        if not text:
            return
        for node in self._nodes.values():
            if text in node.text(0).lower():
                self._expand_parents(node)
                while node:
                    node.setHidden(False)
                    node = node.parent()

    def _checked(self):
        return [p for p, n in self._nodes.items() if n.checkState(0) == Qt.Checked]

    def _update_button(self):
        self.replace.setEnabled(bool(self._checked()))

    def _accept(self):
        self.objects = prune_descendants(self._checked())
        self.accept()
