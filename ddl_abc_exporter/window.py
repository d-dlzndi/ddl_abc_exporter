"""Main window, shared by Maya and the standalone app."""
import json
import os
import re
import sys
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from .host import detect_host
from .options import AbcOptions, OptionsError
from .options_widget import OptionsWidget

SETTINGS_FILE = Path.home() / ".ddl_abc_exporter" / "settings.json"
_window = None


class ExporterWindow(QtWidgets.QMainWindow):
    def __init__(self, host, parent=None, settings_file=SETTINGS_FILE):
        super().__init__(parent)
        self.setWindowTitle("DDL Alembic Exporter")
        self._host = host
        self._settings_file = Path(settings_file)
        self._jobs = []

        self.options = OptionsWidget(host)
        self.options.message.connect(lambda text: self.statusBar().showMessage(text, 8000))
        self.folder = QtWidgets.QLineEdit()
        self.file_name = QtWidgets.QLineEdit()
        browse = QtWidgets.QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        self.export_button = QtWidgets.QPushButton("Export Selection")
        self.export_button.clicked.connect(self._export)
        close = QtWidgets.QPushButton("Close")
        close.clicked.connect(self.close)
        if not host.in_maya:
            self.export_button.setEnabled(False)
            self.export_button.setToolTip("Maya 안에서만 export할 수 있습니다.")

        grid = QtWidgets.QGridLayout()
        grid.addWidget(QtWidgets.QLabel("Folder:"), 0, 0)
        grid.addWidget(self.folder, 0, 1)
        grid.addWidget(browse, 0, 2)
        grid.addWidget(QtWidgets.QLabel("File name:"), 1, 0)
        grid.addWidget(self.file_name, 1, 1)
        grid.addWidget(self.export_button, 1, 2)
        grid.addWidget(close, 2, 2)
        central = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(central)
        layout.addWidget(self.options, 1)
        layout.addLayout(grid)
        self.setCentralWidget(central)

        menu = self.menuBar().addMenu("Edit")
        menu.addAction("Save Settings", self._save_settings)
        menu.addAction("Reset Settings", lambda: self.options.set_options(AbcOptions()))
        if host.in_maya:
            menu.addAction("Load from Maya Alembic Options",
                           lambda: self.options.set_options(host.native_options()))
        self.statusBar()
        self.resize(560, 900)

        self._load_settings()
        if host.in_maya:
            self._jobs = host.add_scene_listener(self.options.sync_scene_ranges)

    # -- settings ---------------------------------------------------------

    def _load_settings(self):
        data = {}
        try:
            data = json.loads(self._settings_file.read_text(encoding="utf-8"))
            options = AbcOptions.from_dict(data["options"])
            self.options.set_options(options)
        except FileNotFoundError:
            # First run: start from what the user already uses in Maya.
            if self._host.in_maya:
                self.options.set_options(self._host.native_options())
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            data = {}
            self.statusBar().showMessage(f"설정을 읽지 못해 기본값을 사용합니다: {error}")
        self.folder.setText(data.get("folder") or self._host.default_directory())

    def _save_settings(self):
        data = {"options": self.options.options().to_dict(), "folder": self.folder.text()}
        try:
            self._settings_file.parent.mkdir(parents=True, exist_ok=True)
            self._settings_file.write_text(
                json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError as error:
            self.statusBar().showMessage(f"설정 저장 실패: {error}")
        else:
            self.statusBar().showMessage("설정을 저장했습니다.", 4000)

    # -- actions ----------------------------------------------------------

    def _browse(self):
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, "Folder", self.folder.text())
        if folder:
            self.folder.setText(folder)

    def _file_path(self):
        folder, name = self.folder.text().strip(), self.file_name.text().strip()
        if not os.path.isabs(folder):
            raise OptionsError("Folder에 전체 경로를 입력해 주세요.")
        if not name or re.search(r'[\\/:*?"<>|]', name):
            raise OptionsError('File name이 비었거나 사용할 수 없는 문자가 있습니다: \\ / : * ? " < > |')
        if not name.lower().endswith(".abc"):
            name += ".abc"
        return os.path.join(folder, name).replace("\\", "/")

    def _export(self):
        try:
            path = self._file_path()
            if os.path.exists(path):
                answer = QtWidgets.QMessageBox.question(
                    self, "Export Selection", f"파일이 이미 있습니다. 덮어쓸까요?\n{path}")
                if answer != QtWidgets.QMessageBox.Yes:
                    return
            self.options.sync_scene_ranges()
            self._save_settings()
            self.statusBar().showMessage(f"Exporting {path} ...")
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            try:
                self._host.export_selection(self.options.options(), path)
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()
        except (OptionsError, RuntimeError, OSError) as error:
            self.statusBar().showMessage("Export 실패")
            QtWidgets.QMessageBox.critical(self, "Export Selection", str(error))
        else:
            self.statusBar().showMessage(f"완료: {path}")

    # -- events -----------------------------------------------------------

    def changeEvent(self, event):
        super().changeEvent(event)
        # Render settings have no change event; re-read them on activation.
        if (event.type() == QtCore.QEvent.ActivationChange
                and self.isActiveWindow() and self._jobs):
            self.options.sync_scene_ranges()

    def closeEvent(self, event):
        self._save_settings()
        if self._jobs:
            self._host.remove_scene_listener(self._jobs)
            self._jobs = []
        super().closeEvent(event)


def _dark_palette():
    palette = QtGui.QPalette()
    role = QtGui.QPalette
    for name, color in ((role.Window, "#444444"), (role.WindowText, "#dddddd"),
                        (role.Base, "#2b2b2b"), (role.AlternateBase, "#333333"),
                        (role.Text, "#dddddd"), (role.Button, "#5d5d5d"),
                        (role.ButtonText, "#eeeeee"), (role.Highlight, "#5285a6"),
                        (role.HighlightedText, "#ffffff"), (role.ToolTipBase, "#2b2b2b"),
                        (role.ToolTipText, "#dddddd"), (role.PlaceholderText, "#888888")):
        palette.setColor(name, QtGui.QColor(color))
    for name in (role.WindowText, role.Text, role.ButtonText):
        palette.setColor(role.Disabled, name, QtGui.QColor("#808080"))
    return palette


def show():
    """Open the window inside Maya, replacing one that is already open."""
    global _window
    import shiboken6
    from maya import OpenMayaUI

    if _window is not None and shiboken6.isValid(_window):
        _window.close()
        _window.deleteLater()
    main = shiboken6.wrapInstance(int(OpenMayaUI.MQtUtil.mainWindow()), QtWidgets.QWidget)
    _window = ExporterWindow(detect_host(), main)
    _window.setWindowFlag(QtCore.Qt.Window)
    _window.show()
    return _window


def main():
    """Run as a standalone application."""
    app = QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setPalette(_dark_palette())
    window = ExporterWindow(detect_host())
    window.show()
    return app.exec()
