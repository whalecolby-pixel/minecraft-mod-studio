"""Import a mod you already made: pick its folder, check what the studio found, import."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QHBoxLayout, \
    QLineEdit, QVBoxLayout, QWidget

from modstudio.core import importer, versions
from modstudio.core.settings import Settings
from modstudio.core.workspace import Workspace
from modstudio.ui import theme, widgets
from modstudio.ui.widgets import Card, IconBadge, button, label


class ImportDialog(QDialog):
    def __init__(self, settings: Settings, parent: QWidget | None = None, folder: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Import a mod")
        self.setMinimumWidth(680)
        self.settings = settings
        self.info: importer.ImportInfo | None = None
        self.imported_root: Path | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 22)
        layout.setSpacing(12)
        head = QHBoxLayout()
        head.addWidget(IconBadge("import", theme.ACCENT_2, 52))
        words = QVBoxLayout()
        words.addWidget(label("Import a mod you already made", "h1"))
        words.addWidget(label("Works with Fabric, Quilt, NeoForge and Forge mods built with Gradle. The studio "
                              "never changes your files: it only adds a modstudio.json and a run folder.",
                              "muted", wrap=True))
        head.addLayout(words, 1)
        layout.addLayout(head)

        row = QHBoxLayout()
        self.folder = QLineEdit(folder)
        self.folder.setPlaceholderText("The folder with your mod's build.gradle")
        self.folder.editingFinished.connect(self._detect)
        row.addWidget(self.folder, 1)
        row.addWidget(button("Choose folder…", self._browse, "", "folder"))
        layout.addLayout(row)

        self.problem = QFrame()
        self.problem.setObjectName("warn")
        problem_layout = QHBoxLayout(self.problem)
        problem_layout.setContentsMargins(12, 10, 12, 10)
        problem_layout.addWidget(IconBadge("warning", theme.AMBER, 28))
        self.problem_text = label("", wrap=True)
        problem_layout.addWidget(self.problem_text, 1)
        self.problem.hide()
        layout.addWidget(self.problem)

        self.found = Card(flat=True)
        found_layout = QVBoxLayout(self.found)
        found_layout.setContentsMargins(18, 14, 18, 14)
        found_layout.addWidget(label("What the studio found (fix anything that is wrong)", "h3"))
        form = QFormLayout()
        form.setSpacing(8)
        self.name = QLineEdit()
        self.mod_id = QLineEdit()
        self.package = QLineEdit()
        self.mc_version = QComboBox()
        self.mc_version.setEditable(True)
        self.loader = QComboBox()
        for loader in versions.LOADERS:
            self.loader.addItem(versions.LOADER_LABELS[loader], loader)
        form.addRow("Name", self.name)
        form.addRow("Mod ID", self.mod_id)
        form.addRow("Java package", self.package)
        form.addRow("Minecraft version", self.mc_version)
        form.addRow("Mod loader", self.loader)
        found_layout.addLayout(form)
        self.notes = label("", "faint", wrap=True)
        found_layout.addWidget(self.notes)
        self.found.hide()
        layout.addWidget(self.found)

        self.eula = QCheckBox("I accept the Minecraft EULA for the local test server (aka.ms/MinecraftEULA)")
        self.eula.setChecked(True)
        layout.addWidget(self.eula)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(button("Cancel", self.reject, "ghost"))
        self.btn_import = button("Import", self._import, "primary", "import")
        self.btn_import.setEnabled(False)
        buttons.addWidget(self.btn_import)
        layout.addLayout(buttons)
        if folder:
            self._detect()

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose your mod's folder (the one with build.gradle)",
                                                  self.folder.text() or str(Path.home()))
        if folder:
            self.folder.setText(folder)
            self._detect()

    def _detect(self) -> None:
        text = self.folder.text().strip()
        if not text:
            return
        try:
            info = importer.detect(Path(text).expanduser())
        except importer.ImportError_ as exc:
            self.info = None
            self.problem_text.setText(str(exc))
            self.problem.show()
            self.found.hide()
            self.btn_import.setEnabled(False)
            return
        except Exception as exc:  # noqa: BLE001 - unreadable files: say so, don't crash
            self.info = None
            self.problem_text.setText(f"Could not read this mod: {exc}")
            self.problem.show()
            self.found.hide()
            self.btn_import.setEnabled(False)
            return
        self.info = info
        self.problem.hide()
        self.name.setText(info.name)
        self.mod_id.setText(info.mod_id)
        self.package.setText(info.package)
        self.mc_version.clear()
        names = versions.minecraft_versions()
        if info.mc_version and info.mc_version not in names:
            names = [info.mc_version] + names
        self.mc_version.addItems(names)
        self.mc_version.setCurrentText(info.mc_version)
        self.loader.setCurrentIndex(max(0, self.loader.findData(info.loader)))
        notes = list(info.notes)
        if info.missing:
            notes.insert(0, "Please fill in: " + ", ".join(info.missing) + ".")
        runs = {"loom": "Two test players and a server will be added for you.",
                "moddev": "Two test players and a server will be added for you.",
                "legacyforge": "Two test players and a server will be added for you."}.get(info.run_style)
        if runs:
            notes.append(runs)
        self.notes.setText("\n".join(notes))
        self.found.show()
        widgets.fade_in(self.found)
        self.btn_import.setEnabled(True)

    def _import(self) -> None:
        if not self.info:
            return
        info = self.info
        info.name = self.name.text().strip()
        info.mod_id = self.mod_id.text().strip()
        info.package = self.package.text().strip()
        info.mc_version = self.mc_version.currentText().strip()
        info.loader = self.loader.currentData()
        try:
            workspace = Workspace.import_existing(info, self.settings, accept_eula=self.eula.isChecked())
        except Exception as exc:  # noqa: BLE001
            self.problem_text.setText(str(exc))
            self.problem.show()
            return
        self.imported_root = workspace.root
        self.accept()
