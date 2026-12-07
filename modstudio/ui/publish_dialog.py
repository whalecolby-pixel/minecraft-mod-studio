"""Publish the jars Release made to Modrinth and/or CurseForge."""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QGroupBox, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem,
    QPlainTextEdit, QVBoxLayout, QWidget,
)

from modstudio.core import publish, release
from modstudio.ui.background import run_in_background
from modstudio.ui.widgets import button, label


def _secret(value: str, placeholder: str) -> QLineEdit:
    edit = QLineEdit(value)
    edit.setEchoMode(QLineEdit.Password)
    edit.setPlaceholderText(placeholder)
    return edit


class PublishDialog(QDialog):
    def __init__(self, workspace, settings, parent: QWidget | None = None):
        super().__init__(parent)
        self.workspace = workspace
        self.settings = settings
        p = workspace.project
        self.setWindowTitle("Publish")
        self.resize(760, 720)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)
        layout.addWidget(label("Publish to Modrinth and CurseForge", "h2"))
        layout.addWidget(label("Uploads the jars from Release as a new version of your mod. Make the mod's page on "
                               "the website once first (both sites check new mods); after that, every update "
                               "is one click here.", "muted", wrap=True))

        self.jars = QListWidget()
        self.jars.setMaximumHeight(130)
        folder = release.release_dir(workspace)
        found = publish.built_jars(folder)
        for jar in found:
            item = QListWidgetItem(jar.label)
            item.setData(Qt.UserRole, jar)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            self.jars.addItem(item)
        layout.addWidget(label(f"Jars for version {p.version}", "h3"))
        if found:
            layout.addWidget(self.jars)
        else:
            layout.addWidget(label("No jars yet for this version. Use Release on this page to build them first.",
                                   "muted", wrap=True))

        modrinth = QGroupBox("Modrinth")
        mf = QFormLayout(modrinth)
        self.use_modrinth = QCheckBox("Upload to Modrinth")
        self.use_modrinth.setChecked(bool(p.modrinth_project))
        self.modrinth_token = _secret(settings.modrinth_token, "mrp_…")
        self.modrinth_project = QLineEdit(p.modrinth_project)
        self.modrinth_project.setPlaceholderText("the name in the page address, like my-ruby-mod")
        mf.addRow("", self.use_modrinth)
        mf.addRow("Token", self._with_link(self.modrinth_token, publish.MODRINTH_TOKEN_URL,
                                           "Make one with the Create versions permission"))
        mf.addRow("Project", self.modrinth_project)
        layout.addWidget(modrinth)

        curse = QGroupBox("CurseForge")
        cf = QFormLayout(curse)
        self.use_curse = QCheckBox("Upload to CurseForge")
        self.use_curse.setChecked(bool(p.curseforge_project))
        self.curse_token = _secret(settings.curseforge_upload_token, "upload token")
        self.curse_project = QLineEdit(p.curseforge_project)
        self.curse_project.setPlaceholderText("Project ID, the number on the project page")
        cf.addRow("", self.use_curse)
        cf.addRow("Token", self._with_link(self.curse_token, publish.CURSEFORGE_TOKEN_URL, "Make an upload token"))
        cf.addRow("Project ID", self.curse_project)
        layout.addWidget(curse)

        details = QFormLayout()
        self.release_type = QComboBox()
        for key, text in (("release", "Release (for everyone)"), ("beta", "Beta (mostly ready)"),
                          ("alpha", "Alpha (early test)")):
            self.release_type.addItem(text, key)
        self.release_type.setCurrentIndex(max(0, self.release_type.findData(publish.version_type(p.version))))
        self.changelog = QPlainTextEdit()
        self.changelog.setPlaceholderText("What's new in this version?")
        self.changelog.setMaximumHeight(90)
        details.addRow("Kind", self.release_type)
        details.addRow("What's new", self.changelog)
        layout.addLayout(details)
        self.status = label("", "muted", wrap=True, selectable=True)
        self.status.setTextFormat(Qt.RichText)
        self.status.setOpenExternalLinks(True)
        layout.addWidget(self.status, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Close", self._close, "ghost"))
        self.go = button("Publish", self.publish, "primary", "rocket")
        self.go.setEnabled(bool(found))
        row.addWidget(self.go)
        layout.addLayout(row)

    def _with_link(self, edit: QLineEdit, url: str, tip: str) -> QWidget:
        host = QWidget()
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(edit, 1)
        row.addWidget(button("Get one", lambda: QDesktopServices.openUrl(QUrl(url)), "ghost", tip=tip))
        return host

    def _remember(self) -> None:
        self.settings.modrinth_token = self.modrinth_token.text().strip()
        self.settings.curseforge_upload_token = self.curse_token.text().strip()
        self.settings.save()
        self.workspace.project.modrinth_project = self.modrinth_project.text().strip()
        self.workspace.project.curseforge_project = self.curse_project.text().strip()
        self.workspace.save()

    def _close(self) -> None:
        self._remember()
        self.accept()

    def publish(self) -> None:
        self._remember()
        jars = [self.jars.item(i).data(Qt.UserRole) for i in range(self.jars.count())
                if self.jars.item(i).checkState() == Qt.Checked]
        sites = []
        if self.use_modrinth.isChecked():
            sites.append("modrinth")
        if self.use_curse.isChecked():
            sites.append("curseforge")
        if not jars or not sites:
            self.status.setText("Tick at least one jar and one website.")
            return
        s, p = self.settings, self.workspace.project
        changelog, kind = self.changelog.toPlainText().strip(), self.release_type.currentData()
        self.go.setEnabled(False)
        self.status.setText("Uploading…")

        def work():
            lines = []
            uploaders = []
            if "modrinth" in sites:
                uploaders.append(("Modrinth", publish.Modrinth(s.modrinth_token), p.modrinth_project))
            if "curseforge" in sites:
                uploaders.append(("CurseForge", publish.CurseForge(s.curseforge_upload_token), p.curseforge_project))
            for site, uploader, project in uploaders:
                for jar in jars:
                    try:
                        url = uploader.upload(project, jar, changelog, kind)
                        lines.append(f"✓ {site}: {jar.mc} {jar.loader} · <a href='{url}'>open</a>")
                    except publish.PublishError as exc:
                        lines.append(f"✗ {site}: {jar.mc} {jar.loader} · {exc}")
            return lines

        def done(lines: list[str]) -> None:
            self.go.setEnabled(True)
            self.status.setText("<br>".join(lines))

        def failed(exc: Exception) -> None:
            self.go.setEnabled(True)
            self.status.setText(str(exc))

        run_in_background(work, done, failed)
