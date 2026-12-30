"""Export runs: in the current Maya, or through a MayaSession.

Both emit the events of maya_ops.export_events, then ``finished``.
"""
from PySide6 import QtCore


class LocalRun(QtCore.QObject):
    """Steps the export in the current Maya session.

    The window only reacts to input between two items.
    """

    event = QtCore.Signal(dict)
    finished = QtCore.Signal()

    def __init__(self, make_events, parent=None):
        super().__init__(parent)
        self._stop = False
        self._events = make_events(lambda: self._stop, self.event.emit)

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
    """Exports through a session, opening the scene only if that is needed."""

    event = QtCore.Signal(dict)
    output = QtCore.Signal(str)  # disappears with the run, unlike the session's
    finished = QtCore.Signal()

    def __init__(self, session, scene, items, options, workspace=None, keep_open=True,
                 parent=None):
        super().__init__(parent)
        self._session, self._scene = session, scene
        self._items, self._options = items, options
        self._workspace, self._keep_open = workspace, keep_open
        self._done = False

    def start(self):
        self._session.event.connect(self._on_event)
        if self._session.is_current(self._scene):
            self._session.export(self._items, self._options)
        elif not self._session.is_opening(self._scene):
            self._session.open(self._scene, self._workspace)

    def stop(self):
        self._session.stop()

    def kill(self):
        self._session.close()
        self._finish()

    def _on_event(self, event):
        self.event.emit(event)
        if self._done:
            return
        if event["event"] == "opened":
            self._session.export(self._items, self._options)
        elif event["event"] in ("exported", "fatal"):
            self._finish()

    def _finish(self):
        if self._done:
            return
        self._done = True
        self._session.event.disconnect(self._on_event)
        if not self._keep_open:
            self._session.close()
        self.finished.emit()
