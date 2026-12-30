"""A mayapy process that keeps one scene open for every task that needs it."""
import json
import os
import shutil
import sys
import tempfile
import time
from collections import deque
from pathlib import Path

import shiboken6
from PySide6 import QtCore

from .maya_install import MAYA_VERSION, find_mayapy
from .worker import EVENT_PREFIX

WORKER_VARIABLE = "DDL_ABC_WORKER"
_BOOTSTRAP = ("import os, runpy; "
              f"runpy.run_path(os.environ['{WORKER_VARIABLE}'], run_name='__main__')")


def _worker_script():
    if getattr(sys, "frozen", False):
        # Kept apart from the bundled Python 3.13 modules, which mayapy
        # (Python 3.11) must not import.
        return Path(sys._MEIPASS, "maya_worker", "ddl_abc_exporter", "worker.py")
    return Path(__file__).with_name("worker.py")


def _stamp(path):
    try:
        info = os.stat(path)
        return info.st_mtime_ns, info.st_size
    except OSError:
        return None


def _same(a, b):
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


class MayaSession(QtCore.QObject):
    """Opens a scene once; the hierarchy and all exports then use it as it is.

    ``busy`` is "", "opening" or "exporting". ``nodes`` holds the transform
    paths of the open scene, or None when no scene is open.
    """

    event = QtCore.Signal(dict)
    output = QtCore.Signal(str)   # Maya's own output, line by line
    changed = QtCore.Signal()     # scene, busy or error is different now

    def __init__(self, parent=None):
        super().__init__(parent)
        self.scene, self.nodes, self.busy, self.error = "", None, "", ""
        self.began = 0.0
        self._folder = None
        self._stamps = {}
        self._items = []
        self._process = None
        self._pid = 0
        self._buffer = b""
        self._tail = deque(maxlen=15)

    # -- state ------------------------------------------------------------

    @property
    def folder(self):
        """Temporary folder of this session, removed by close()."""
        if self._folder is None:
            self._folder = Path(tempfile.mkdtemp(prefix="ddl_abc_"))
        return self._folder

    def is_running(self):
        return self._process is not None

    def has_open(self, scene):
        return self.nodes is not None and _same(self.scene, scene)

    def is_opening(self, scene):
        return self.busy == "opening" and _same(self.scene, scene)

    def is_stale(self):
        """The scene or one of its references was saved after it was read."""
        return any(_stamp(path) != stamp for path, stamp in self._stamps.items())

    def is_current(self, scene):
        return self.has_open(scene) and not self.is_stale()

    # -- commands ---------------------------------------------------------

    def open(self, scene, workspace=None):
        if self.busy:
            self.close()  # a running command cannot be interrupted otherwise
        self.scene, self.nodes, self.error = scene, None, ""
        self.busy, self.began = "opening", time.time()
        # Taken before reading, so a save in the meantime counts as a change.
        self._stamps = {scene: _stamp(scene)}
        if self._start():
            self._send({"command": "open", "scene": scene, "workspace": workspace,
                        "output": str(self.folder / "nodes.json")})
            self.changed.emit()

    def export(self, items, options):
        (self.folder / "stop").unlink(missing_ok=True)
        self.busy, self._items = "exporting", items
        self._send({"command": "export", "items": items, "options": options.to_dict(),
                    "stop_file": str(self.folder / "stop")})
        self.changed.emit()

    def stop(self):
        """Stop after the item that is being exported."""
        (self.folder / "stop").touch()

    def close(self):
        """Kill the process, whatever it is doing, and forget the scene."""
        process, self._process = self._process, None
        if process:
            process.kill()
            process.waitForFinished(5000)
            process.deleteLater()
            self._remove_partial_files()
        if self._folder:
            shutil.rmtree(self._folder, ignore_errors=True)
            self._folder = None
        self._reset()
        self.error = ""
        self.changed.emit()

    # -- process ----------------------------------------------------------

    def _reset(self):
        self.scene, self.nodes, self.busy = "", None, ""
        self._stamps, self._items = {}, []

    def _remove_partial_files(self):
        for folder in {Path(item["path"]).parent for item in self._items}:
            for leftover in folder.glob(f".{self._pid}_*.abc"):
                try:
                    leftover.unlink()
                except OSError:
                    pass

    def _start(self):
        if self._process:
            return True
        mayapy = find_mayapy()
        if not mayapy:
            self._fail(f"Maya {MAYA_VERSION}의 mayapy.exe를 찾을 수 없습니다. "
                       "환경 변수 DDL_MAYAPY에 경로를 지정해 주세요.")
            return False
        environment = QtCore.QProcessEnvironment.systemEnvironment()
        # Settings of our own Python and Qt would break the ones in mayapy.
        for name in ("PYTHONHOME", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH",
                     "QT_QPA_PLATFORM"):
            environment.remove(name)
        # mayapy cannot read non-ASCII command line arguments.
        environment.insert(WORKER_VARIABLE, str(_worker_script()))
        if getattr(sys, "frozen", False):
            # PyInstaller's DLL folder is inherited by child processes.
            import ctypes
            ctypes.windll.kernel32.SetDllDirectoryW(None)
        self._buffer = b""
        self._tail.clear()
        process = self._process = QtCore.QProcess(self)
        process.setProcessChannelMode(QtCore.QProcess.MergedChannels)
        process.setProcessEnvironment(environment)
        process.readyReadStandardOutput.connect(lambda: self._read(process))
        process.started.connect(lambda: setattr(self, "_pid", process.processId()))
        process.finished.connect(lambda *_: self._ended(process))
        process.errorOccurred.connect(lambda error: self._start_failed(process, error))
        process.start(mayapy, ["-c", _BOOTSTRAP])
        return self._process is process

    def _send(self, request):
        self._process.write(json.dumps(request).encode("ascii") + b"\n")

    def _read(self, process):
        self._buffer += process.readAllStandardOutput().data()
        *lines, self._buffer = self._buffer.split(b"\n")
        for raw in lines:
            if self._process is not process:
                return  # a handler of an earlier line has closed the session
            line = raw.decode("utf-8", errors="replace").rstrip()
            if line.startswith(EVENT_PREFIX):
                self._handle(json.loads(line[len(EVENT_PREFIX):]))
            elif line:
                self._tail.append(line)
                self.output.emit(line)

    def _handle(self, event):
        kind = event["event"]
        if kind == "opened":
            nodes = json.loads((self.folder / "nodes.json").read_text(encoding="utf-8"))
            self.nodes, self.busy = nodes, ""
            self._stamps.update((path, _stamp(path)) for path in event["references"])
        elif kind == "exported":
            self.busy, self._items = "", []
        elif kind == "fatal":
            if self.busy == "opening":
                self._reset()
                self.error = event["message"]
            self.busy = ""
        if kind in ("opened", "exported", "fatal"):
            self.changed.emit()
        self.event.emit(event)

    def _fail(self, message):
        self._reset()
        self.error = message
        self.changed.emit()
        self.event.emit({"event": "fatal", "message": message})

    def _start_failed(self, process, error):
        if self._process is process and error == QtCore.QProcess.FailedToStart:
            self._process = None
            self._fail(f"mayapy를 시작할 수 없습니다: {process.errorString()}")

    def _ended(self, process):
        if not shiboken6.isValid(process):
            return  # the application is shutting down
        self._read(process)
        if self._process is process:  # not closed by us
            self._process = None
            self._remove_partial_files()
            tail = "\n".join(self._tail)
            self._fail(f"mayapy가 비정상 종료되었습니다 (code {process.exitCode()}).\n{tail}")
