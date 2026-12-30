"""Modal viewer for the Markdown files in the help folder."""
from pathlib import Path

from PySide6 import QtWidgets

HELP_FOLDER = Path(__file__).with_name("help")


class HelpDialog(QtWidgets.QDialog):
    """Topics on the left (one per file, titled by its first line), text on the right."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("DDL Abc Exporter - Help")
        self.topics = QtWidgets.QListWidget()
        self.topics.setFixedWidth(170)
        self.view = QtWidgets.QTextBrowser()
        self.view.setOpenExternalLinks(True)
        close = QtWidgets.QPushButton("Close")
        close.clicked.connect(self.accept)
        self._texts = []
        for path in sorted(HELP_FOLDER.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            self._texts.append(text)
            self.topics.addItem(text.splitlines()[0].lstrip("# "))
        self.topics.currentRowChanged.connect(
            lambda row: self.view.setMarkdown(self._texts[row]))
        layout = QtWidgets.QGridLayout(self)
        layout.addWidget(self.topics, 0, 0)
        layout.addWidget(self.view, 0, 1)
        layout.addWidget(close, 1, 1)
        layout.setColumnStretch(1, 1)
        self.topics.setCurrentRow(0)
        self.resize(860, 640)
