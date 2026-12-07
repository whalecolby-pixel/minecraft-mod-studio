"""Tabbed live consoles: Build, Client 1, Client 2, Server."""

from __future__ import annotations

from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QPlainTextEdit, QTabWidget

from modstudio.core.launcher import INSTANCES

MAX_LINES = 20000


class ConsoleTabs(QTabWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._consoles: dict[str, QPlainTextEdit] = {}
        for key, instance in INSTANCES.items():
            console = QPlainTextEdit()
            console.setObjectName("console")
            console.setReadOnly(True)
            console.setMaximumBlockCount(MAX_LINES)
            console.setLineWrapMode(QPlainTextEdit.NoWrap)
            self._consoles[key] = console
            self.addTab(console, instance.label)

    def append(self, key: str, text: str) -> None:
        console = self._consoles.get(key) or self._consoles["build"]
        at_bottom = console.verticalScrollBar().value() >= console.verticalScrollBar().maximum() - 4
        cursor = console.textCursor()
        cursor.movePosition(QTextCursor.End)
        cursor.insertText(text)
        if at_bottom:
            console.verticalScrollBar().setValue(console.verticalScrollBar().maximum())

    def show_instance(self, key: str) -> None:
        if key in self._consoles:
            self.setCurrentWidget(self._consoles[key])

    def set_running(self, key: str, running: bool) -> None:
        index = self.indexOf(self._consoles[key])
        label = INSTANCES[key].label
        self.setTabText(index, f"● {label}" if running else label)

    def clear(self, key: str) -> None:
        self._consoles[key].clear()

    def text(self, key: str) -> str:
        return self._consoles[key].toPlainText()
