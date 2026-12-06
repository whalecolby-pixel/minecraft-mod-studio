"""Mods: search Modrinth/CurseForge, download with dependencies, and choose which test instance loads what."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSplitter, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from modstudio.core import mod_sources
from modstudio.core.loadout import INSTANCE_KEYS, Loadout
from modstudio.core.settings import Settings
from modstudio.core.workspace import Workspace
from modstudio.ui.background import run_in_background

INSTANCE_LABELS = {"client1": "Client 1", "client2": "Client 2", "server": "Server"}


class ModsDialog(QDialog):
    def __init__(self, workspace: Workspace, settings: Settings, parent: QWidget | None = None):
        super().__init__(parent)
        self.workspace = workspace
        self.settings = settings
        self.loadout = Loadout(workspace.root)
        p = workspace.project
        self.setWindowTitle(f"Mods for testing · Minecraft {p.mc_version} · {p.loader}")
        self.resize(980, 680)

        # ---- search
        self.source = QComboBox()
        self.source.addItem("Modrinth", "modrinth")
        self.source.addItem("CurseForge", "curseforge")
        self.query = QLineEdit()
        self.query.setPlaceholderText("Search mods (empty shows the most downloaded)")
        self.query.returnPressed.connect(self.search)
        search_btn = QPushButton("Search")
        search_btn.clicked.connect(self.search)
        row = QHBoxLayout()
        row.addWidget(self.source)
        row.addWidget(self.query, 1)
        row.addWidget(search_btn)

        self.results = QListWidget()
        self.results.setWordWrap(True)
        self.results.itemDoubleClicked.connect(lambda _i: self.add_selected())
        self.add_btn = QPushButton("Add Selected (with dependencies)")
        self.add_btn.clicked.connect(self.add_selected)
        page_btn = QPushButton("Open Mod Page")
        page_btn.clicked.connect(self.open_page)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        add_row = QHBoxLayout()
        add_row.addWidget(self.add_btn)
        add_row.addWidget(page_btn)
        add_row.addStretch(1)

        top = QWidget()
        top_layout = QVBoxLayout(top)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.addLayout(row)
        top_layout.addWidget(self.results, 1)
        top_layout.addLayout(add_row)
        top_layout.addWidget(self.status)

        # ---- loadout
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Mod", "Version", *INSTANCE_LABELS.values()])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().setVisible(False)
        add_jar = QPushButton("Add Jar File…")
        add_jar.clicked.connect(self.add_jar)
        remove = QPushButton("Remove")
        remove.clicked.connect(self.remove_selected)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        bottom_row = QHBoxLayout()
        bottom_row.addWidget(add_jar)
        bottom_row.addWidget(remove)
        bottom_row.addStretch(1)
        bottom_row.addWidget(close)
        bottom = QWidget()
        bottom_layout = QVBoxLayout(bottom)
        bottom_layout.setContentsMargins(0, 0, 0, 0)
        bottom_layout.addWidget(QLabel("<b>Loaded in tests</b> — untick to keep a mod out of an instance "
                                       "(client-only mods are kept off the server automatically). "
                                       "Changes apply at the next launch."))
        bottom_layout.addWidget(self.table, 1)
        bottom_layout.addLayout(bottom_row)

        splitter = QSplitter(Qt.Vertical)
        splitter.addWidget(top)
        splitter.addWidget(bottom)
        layout = QVBoxLayout(self)
        layout.addWidget(splitter)
        self._refresh_table()

    # ---------------------------------------------------------------- search
    def _source(self):
        if self.source.currentData() == "curseforge":
            return mod_sources.CurseForge(self.settings.curseforge_api_key)
        return mod_sources.Modrinth()

    def search(self) -> None:
        p = self.workspace.project
        query = self.query.text().strip()
        try:
            source = self._source()
        except mod_sources.ModSourceError as exc:
            QMessageBox.information(self, "CurseForge", str(exc))
            return
        self.status.setText("Searching…")
        self.results.clear()
        run_in_background(lambda: source.search(query, p.mc_version, p.loader), self._show_results, self._failed)

    def _show_results(self, hits: list) -> None:
        self.status.setText(f"{len(hits)} result(s) for Minecraft {self.workspace.project.mc_version}.")
        for hit in hits:
            side = ""
            if hit.client_side == "unsupported":
                side = "  [server only]"
            elif hit.server_side == "unsupported":
                side = "  [client only]"
            item = QListWidgetItem(f"{hit.title}{side}  ·  {hit.downloads:,} downloads\n{hit.description}")
            item.setData(Qt.UserRole, hit)
            if self.loadout.has_project(hit.project_id):
                item.setText("✓ " + item.text())
            self.results.addItem(item)

    def _failed(self, exc: Exception) -> None:
        self.status.setText("")
        self.add_btn.setEnabled(True)
        QMessageBox.warning(self, "Mods", str(exc))

    def open_page(self) -> None:
        item = self.results.currentItem()
        if item and item.data(Qt.UserRole).page_url:
            QDesktopServices.openUrl(QUrl(item.data(Qt.UserRole).page_url))

    # ------------------------------------------------------------------- add
    def add_selected(self) -> None:
        item = self.results.currentItem()
        if not item:
            return
        hit = item.data(Qt.UserRole)
        p = self.workspace.project
        source = self._source()
        skip = set(mod_sources.MODRINTH_BUILTIN.get(p.loader, set())) if hit.source == "modrinth" else set()
        skip |= {e.project_id for e in self.loadout.entries.values() if e.project_id}
        self.add_btn.setEnabled(False)
        self.status.setText(f"Downloading {hit.title} and its dependencies…")

        def work():
            files = mod_sources.resolve_with_dependencies(source, hit.project_id, p.mc_version, p.loader, skip=skip)
            folder = self.workspace.root / "mods"
            return [(f, mod_sources.download(f, folder)) for f in files]

        run_in_background(work, self._added, self._failed)

    def _added(self, pairs: list) -> None:
        for file, path in pairs:
            self.loadout.add_jar(path, title=file.title, version=file.version, source=file.source,
                                 project_id=file.project_id, client_side=file.client_side,
                                 server_side=file.server_side)
        self.add_btn.setEnabled(True)
        self.status.setText("Added: " + ", ".join(f.title for f, _ in pairs) if pairs else "Already added.")
        self._refresh_table()

    def add_jar(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Add mod jars", str(Path.home()), "Mod jars (*.jar)")
        for path in paths:
            self.loadout.add_jar(Path(path))
        self._refresh_table()

    def remove_selected(self) -> None:
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        names = [self.table.item(r, 0).data(Qt.UserRole) for r in rows]
        if names and QMessageBox.question(self, "Remove", f"Remove {len(names)} mod(s)?") == QMessageBox.Yes:
            for name in names:
                self.loadout.remove(name)
            self._refresh_table()

    # ----------------------------------------------------------------- table
    def _refresh_table(self) -> None:
        self.loadout.load()
        entries = sorted(self.loadout.entries.values(), key=lambda e: e.title.lower())
        self.table.setRowCount(len(entries))
        for row, entry in enumerate(entries):
            name = QTableWidgetItem(entry.title)
            name.setData(Qt.UserRole, entry.filename)
            name.setToolTip(f"{entry.filename} ({entry.source})")
            self.table.setItem(row, 0, name)
            self.table.setItem(row, 1, QTableWidgetItem(entry.version))
            for col, key in enumerate(INSTANCE_KEYS, start=2):
                box = QCheckBox()
                box.setChecked(entry.enabled.get(key, True))
                box.toggled.connect(lambda on, f=entry.filename, k=key: self.loadout.set_enabled(f, k, on))
                cell = QWidget()
                cell_layout = QHBoxLayout(cell)
                cell_layout.setContentsMargins(0, 0, 0, 0)
                cell_layout.setAlignment(Qt.AlignCenter)
                cell_layout.addWidget(box)
                self.table.setCellWidget(row, col, cell)
