"""New Project wizard: mod id, name, package, Minecraft version, loader, location."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from modstudio.core import version_resolver, versions
from modstudio.core.settings import Settings
from modstudio.core.workspace import Project


def suggest_mod_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    if slug and not slug[0].isalpha():
        slug = "mod_" + slug
    return slug[:64]


class NewProjectDialog(QDialog):
    def __init__(self, settings: Settings, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("New Mod Project")
        self.setMinimumWidth(520)
        self.settings = settings
        self._mod_id_edited = False

        self.name = QLineEdit("My First Mod")
        self.mod_id = QLineEdit(suggest_mod_id(self.name.text()))
        self.package = QLineEdit("com.example." + self.mod_id.text())
        self.version = QLineEdit("0.1.0")
        self.author = QLineEdit()
        self.mc_version = QComboBox()
        self.loader = QComboBox()
        self.java_label = QLabel()
        self.location = QLineEdit(settings.default_workspace_root)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        refresh = QPushButton("Refresh versions")
        refresh.setToolTip("Fetch the newest loader and API builds for this Minecraft version")
        refresh.clicked.connect(self._refresh_versions)
        self.eula = QCheckBox("I accept the Minecraft EULA for the local test server")
        self.eula.setToolTip("https://aka.ms/MinecraftEULA: needed before run/server will start")

        self.name.textEdited.connect(self._name_changed)
        self.mod_id.textEdited.connect(self._mod_id_changed)
        self.mc_version.currentTextChanged.connect(self._mc_changed)

        loc_row = QHBoxLayout()
        loc_row.addWidget(self.location)
        loc_row.addWidget(browse)
        mc_row = QHBoxLayout()
        mc_row.addWidget(self.mc_version, 1)
        mc_row.addWidget(refresh)

        form = QFormLayout()
        form.addRow("Display name", self.name)
        form.addRow("Mod ID", self.mod_id)
        form.addRow("Java package", self.package)
        form.addRow("Mod version", self.version)
        form.addRow("Author", self.author)
        form.addRow("Minecraft", mc_row)
        form.addRow("Loader", self.loader)
        form.addRow("Java", self.java_label)
        form.addRow("Create in", loc_row)
        form.addRow("", self.eula)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Create")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        self._load_versions()

    # ------------------------------------------------------------------ slots
    def _load_versions(self) -> None:
        current = self.mc_version.currentText()
        self.mc_version.blockSignals(True)
        self.mc_version.clear()
        self.mc_version.addItems(versions.minecraft_versions())
        if current:
            self.mc_version.setCurrentText(current)
        self.mc_version.blockSignals(False)
        self._mc_changed(self.mc_version.currentText())

    def _mc_changed(self, mc: str) -> None:
        self.loader.clear()
        if not mc:
            return
        for loader in versions.loaders_for(mc):
            self.loader.addItem(versions.LOADER_LABELS[loader], loader)
        self.java_label.setText(f"Java {versions.required_java(mc)}")

    def _name_changed(self, text: str) -> None:
        if not self._mod_id_edited:
            mod_id = suggest_mod_id(text)
            self.mod_id.setText(mod_id)
            self.package.setText("com.example." + mod_id)

    def _mod_id_changed(self, _text: str) -> None:
        self._mod_id_edited = True

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose where to create projects", self.location.text())
        if folder:
            self.location.setText(folder)

    def _refresh_versions(self) -> None:
        mc = self.mc_version.currentText()
        loaders = [self.loader.itemData(i) for i in range(self.loader.count())]
        self.setCursor(Qt.WaitCursor)
        try:
            errors = version_resolver.refresh(mc, loaders)
        finally:
            self.unsetCursor()
        self._load_versions()
        if errors:
            QMessageBox.warning(self, "Refresh versions", "Some lookups failed:\n" + "\n".join(f"{k}: {v}" for k, v in errors.items()))
        else:
            lv = versions.get_loader_versions(mc, self.loader.currentData() or "fabric").values
            QMessageBox.information(self, "Refresh versions", "Up to date:\n" + "\n".join(f"{k} = {v}" for k, v in lv.items()))

    def _accept(self) -> None:
        project = self.project()
        problems = project.validate()
        if problems:
            QMessageBox.warning(self, "Check the project details", "\n".join(problems))
            return
        target = self.target_dir()
        if target.exists() and any(target.iterdir()):
            QMessageBox.warning(self, "Folder not empty", f"{target} already exists and is not empty.")
            return
        self.accept()

    # ---------------------------------------------------------------- results
    def project(self) -> Project:
        author = self.author.text().strip()
        return Project(
            mod_id=self.mod_id.text().strip(),
            name=self.name.text().strip(),
            package=self.package.text().strip(),
            mc_version=self.mc_version.currentText(),
            loader=self.loader.currentData() or "fabric",
            version=self.version.text().strip() or "0.1.0",
            authors=[author] if author else [],
        )

    def target_dir(self) -> Path:
        return Path(self.location.text()).expanduser() / self.mod_id.text().strip()

    def accept_eula(self) -> bool:
        return self.eula.isChecked()
