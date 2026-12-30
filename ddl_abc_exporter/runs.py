"""Running work locally or in a background mayapy, with one signal interface."""
import json
import os
import shutil
import sys
import tempfile
from collections import deque
from pathlib import Path

from PySide6 import QtCore

from .settings import write_json
from .worker import EVENT_PREFIX, REQUEST_VARIABLE

MAYA_VERSION = "2025"
WORKER_VARIABLE = "DDL_ABC_WORKER"
_BOOTSTRAP = ("import os, runpy; "
              f"runpy.run_path(os.environ['{WORKER_VARIABLE}'], run_name='__main__')")


def find_mayapy():
    """Path of mayapy.exe, or None. DDL_MAYAPY overrides the search."""
    candidates = [os.environ.get("DDL_MAYAPY")]
    roots = [os.environ.get("MAYA_LOCATION")]
    try:
        import winreg
        key = rf"SOFTWARE\Autodesk\Maya\{MAYA_VERSION}\Setup\InstallPath"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:
            roots.append(winreg.QueryValueEx(handle, "MAYA_INSTALL_LOCATION")[0])
    except (ImportError, OSError):
        pass
    roots.append(rf"C:\Program Files\Autodesk\Maya{MAYA_VERSION}")
    candidates += [os.path.join(root, "bin", "mayapy.exe") for root in roots if root]
    return next((c for c in candidates if c and os.path.isfile(c)), None)


def _worker_script():
    if getattr(sys, "frozen", False):
        # Kept apart from the bundled Python 3.13 modules, which mayapy
        # (Python 3.11) must not import.
        return Path(sys._MEIPASS, "maya_worker", "ddl_abc_exporter", "worker.py")
    return Path(__file__).with_name("worker.py")


class LocalRun(QtCore.QObject):
    """Steps an event generator in the current Maya session.

    The window only repaints and reacts between two items.
    """

    event = QtCore.Signal(dict)
    finished = QtCore.Signal()

    def __init__(self, make_events, parent=None):
        super().__init__(parent)
        self._stop = False
        self._events = make_events(lambda: self._stop)

    def start(self):
        self._schedule()

    def stop(self):
        self._stop = True

    kill = stop  # work in this process cannot be interrupted

    def _schedule(self):
        QtCore.QTimer.singleShot(50, self._step)

    def _step(self):
        try:
            event = next(self._events)
        except StopIteration:
            self.finished.emit()
        except Exception as error:
            self.event.emit({"event": "fatal", "message": str(error).strip()})
            self.finished.emit()
        else:
            self.event.emit(event)
            self._schedule()


class BackgroundRun(QtCore.QObject):
    """Sends one request to a new mayapy process and relays its events."""

    event = QtCore.Signal(dict)
    output = QtCore.Signal(str)  # Maya's own output, line by line
    finished = QtCore.Signal()

    def __init__(self, request, parent=None):
        super().__init__(parent)
        self.folder = Path(tempfile.mkdtemp(prefix="ddl_abc_"))
        self.request = {**request, "stop_file": str(self.folder / "stop"),
                         "output": str(self.folder / "output.json")}
        self._pid = 0
        self._buffer = b""
        self._tail = deque(maxlen=15)
        self._ended = False   # a finished or fatal event has arrived
        self._killed = False
        self._closed = False
        self._process = QtCore.QProcess(self)
        self._process.setProcessChannelMode(QtCore.QProcess.MergedChannels)
        self._process.readyReadStandardOutput.connect(self._read)
        self._process.finished.connect(self._on_finished)
        self._process.errorOccurred.connect(self._on_error)

    def start(self):
        mayapy = find_mayapy()
        if not mayapy:
            self._fail(f"Maya {MAYA_VERSION}의 mayapy.exe를 찾을 수 없습니다. "
                       "환경 변수 DDL_MAYAPY에 경로를 지정해 주세요.")
            return
        request_file = self.folder / "request.json"
        write_json(request_file, self.request)
        environment = QtCore.QProcessEnvironment.systemEnvironment()
        # Settings of our own Python and Qt would break the ones in mayapy.
        for name in ("PYTHONHOME", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH",
                     "QT_QPA_PLATFORM"):
            environment.remove(name)
        # mayapy cannot read non-ASCII command line arguments, so the paths
        # travel in the environment.
        environment.insert(WORKER_VARIABLE, str(_worker_script()))
        environment.insert(REQUEST_VARIABLE, str(request_file))
        self._process.setProcessEnvironment(environment)
        if getattr(sys, "frozen", False):
            # PyInstaller's DLL folder is inherited by child processes.
            import ctypes
            ctypes.windll.kernel32.SetDllDirectoryW(None)
        self._process.started.connect(self._remember_pid)
        self._process.start(mayapy, ["-c", _BOOTSTRAP])

    def is_running(self):
        return self._process.state() != QtCore.QProcess.NotRunning

    def result(self):
        """The data a hierarchy request has produced."""
        return json.loads(Path(self.request["output"]).read_text(encoding="utf-8"))

    def stop(self):
        """Stop after the item that is being exported."""
        (self.folder / "stop").touch()

    def kill(self):
        self._killed = True
        if self.is_running():
            self._process.kill()
            self._process.waitForFinished(5000)

    def cleanup(self):
        """Remove temporary files, including those of a killed export."""
        shutil.rmtree(self.folder, ignore_errors=True)
        folders = {Path(item["path"]).parent for item in self.request.get("items", [])}
        for folder in folders if self._pid else ():
            for leftover in folder.glob(f".{self._pid}_*.abc"):
                try:
                    leftover.unlink()
                except OSError:
                    pass

    def _remember_pid(self):
        self._pid = self._process.processId()

    def _read(self):
        self._buffer += self._process.readAllStandardOutput().data()
        *lines, self._buffer = self._buffer.split(b"\n")
        for raw in lines:
            line = raw.decode("utf-8", errors="replace").rstrip()
            if line.startswith(EVENT_PREFIX):
                event = json.loads(line[len(EVENT_PREFIX):])
                self._ended |= event["event"] in ("finished", "fatal")
                self.event.emit(event)
            elif line:
                self._tail.append(line)
                self.output.emit(line)

    def _fail(self, message):
        self._ended = True
        self.event.emit({"event": "fatal", "message": message})
        self._close()

    def _close(self):
        if not self._closed:
            self._closed = True
            self.finished.emit()

    def _on_error(self, error):
        if error == QtCore.QProcess.FailedToStart:
            self._fail(f"mayapy를 시작할 수 없습니다: {self._process.errorString()}")

    def _on_finished(self, code, _status):
        self._read()
        if not self._ended and not self._killed:
            tail = "\n".join(self._tail)
            self.event.emit({"event": "fatal",
                             "message": f"mayapy가 비정상 종료되었습니다 (code {code}).\n{tail}"})
        self._close()


def release(run):
    """Dispose of a background run, killing its process if it is still alive."""
    run.blockSignals(True)
    run.kill()
    run.cleanup()
    run.deleteLater()
