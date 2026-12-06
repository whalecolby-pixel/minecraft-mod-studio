"""Release dialog: pick Minecraft versions and loaders, build and test each, collect the jars."""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from modstudio.core import release
from modstudio.core.settings import Settings
from modstudio.core.workspace import Workspace
from modstudio.ui.background import run_in_background


class _Progress(QObject):
    message = Signal(str)


class ReleaseDialog(QDialog):
    def __init__(self, workspace: Workspace, settings: Settings, parent: QWidget | None = None):
        super().__init__(parent)
        self.workspace = workspace
        self.settings = settings
        self.stop_flag = threading.Event()
        self.setWindowTitle(f"Release {workspace.project.name} {workspace.project.version}")
        self.resize(820, 620)
        p = workspace.project

        self.targets = QListWidget()
        for target in release.available_targets():
            item = QListWidgetItem(target.label)
            item.setData(Qt.UserRole, target)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if (target.mc, target.loader) == (p.mc_version, p.loader) else Qt.Unchecked)
            self.targets.addItem(item)
        self.test_server = QCheckBox("Start a test server for each one to check the mod loads")
        self.test_server.setChecked(True)
        self.start = QPushButton("Build and test")
        self.start.setObjectName("primary")
        self.start.clicked.connect(self._start)
        self.cancel = QPushButton("Stop after this one")
        self.cancel.setEnabled(False)
        self.cancel.clicked.connect(self.stop_flag.set)
        self.open_folder = QPushButton("Open releases folder")
        self.open_folder.clicked.connect(self._open_folder)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Version", "Build", "Server", "Notes"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.cellDoubleClicked.connect(self._open_log)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(2000)

        buttons = QHBoxLayout()
        buttons.addWidget(self.start)
        buttons.addWidget(self.cancel)
        buttons.addStretch(1)
        buttons.addWidget(self.open_folder)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Build the mod for these versions (each is built in its own copy of the project):"))
        layout.addWidget(self.targets, 2)
        layout.addWidget(self.test_server)
        layout.addLayout(buttons)
        layout.addWidget(QLabel("Results (double-click a row for its log):"))
        layout.addWidget(self.table, 2)
        layout.addWidget(self.log, 2)
        note = QLabel("<small>Code you wrote for one loader (inside protected regions or your own files) may not "
                      "compile for another: the results show which ones need work. Jars are copied to "
                      f"releases/{p.version}/.</small>")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.progress = _Progress()
        self.progress.message.connect(self.log.appendPlainText)
        self.results: list[release.Result] = []

    def selected(self) -> list[release.Target]:
        return [self.targets.item(i).data(Qt.UserRole) for i in range(self.targets.count())
                if self.targets.item(i).checkState() == Qt.Checked]

    def _start(self) -> None:
        targets = self.selected()
        if not targets:
            self.log.appendPlainText("Tick at least one version.")
            return
        self.stop_flag.clear()
        self.start.setEnabled(False)
        self.cancel.setEnabled(True)
        self.table.setRowCount(0)
        emit = self.progress.message.emit
        test = self.test_server.isChecked()
        run_in_background(lambda: release.run_release(self.workspace, targets, self.settings, test, emit,
                                                      self.stop_flag),
                          self._done, self._failed)

    def _done(self, results: list[release.Result]) -> None:
        self.results = results
        self.start.setEnabled(True)
        self.cancel.setEnabled(False)
        self.table.setRowCount(len(results))
        for row, r in enumerate(results):
            server = "skipped" if r.server is None else ("✓" if r.server else "✗")
            cells = [r.target.label, "✓" if r.built else "✗", server,
                     (r.jar.name + "  " if r.jar else "") + r.message]
            for col, text in enumerate(cells):
                self.table.setItem(row, col, QTableWidgetItem(text))
        good = sum(r.ok for r in results)
        self.log.appendPlainText(f"Done: {good} of {len(results)} passed.")

    def _failed(self, exc: Exception) -> None:
        self.start.setEnabled(True)
        self.cancel.setEnabled(False)
        self.log.appendPlainText(f"Release stopped: {exc}")

    def _open_log(self, row: int, _col: int) -> None:
        if 0 <= row < len(self.results) and self.results[row].log:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.results[row].log)))

    def _open_folder(self) -> None:
        folder = release.release_dir(self.workspace)
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
