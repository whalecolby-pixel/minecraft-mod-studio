"""Back up to GitHub, and get a mod back from a backup."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem,
    QVBoxLayout, QWidget,
)

from modstudio.core import backup
from modstudio.ui.background import run_in_background
from modstudio.ui.widgets import button, label


def _token_row(settings) -> tuple[QLineEdit, QHBoxLayout]:
    token = QLineEdit(settings.github_token)
    token.setEchoMode(QLineEdit.Password)
    token.setPlaceholderText("ghp_…")
    row = QHBoxLayout()
    row.addWidget(token, 1)
    row.addWidget(button("Make a token", lambda: QDesktopServices.openUrl(QUrl(backup.TOKEN_URL)), "ghost",
                         tip="Opens GitHub with the right boxes ticked. Copy the token it shows and paste it here."))
    return token, row


class BackupDialog(QDialog):
    def __init__(self, window, parent: QWidget | None = None):
        super().__init__(parent or window)
        self.window_ = window
        self.workspace = window.workspace
        self.settings = window.settings
        p = self.workspace.project
        self.setWindowTitle("Back up to GitHub")
        self.resize(620, 440)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(label("Back up to GitHub", "h2"))
        layout.addWidget(label("Keeps every save point in a private repository on your GitHub account, so your "
                               "mod is safe even if this computer is not. Only you can see it.", "muted", wrap=True))
        form = QFormLayout()
        self.token, token_row = _token_row(self.settings)
        form.addRow("GitHub token", token_row)
        self.repo = QLineEdit(p.backup_repo.split("/", 1)[-1] if p.backup_repo else p.mod_id.replace("_", "-"))
        form.addRow("Repository name", self.repo)
        self.auto = QCheckBox("Back up after every save point")
        self.auto.setChecked(p.auto_backup)
        form.addRow("", self.auto)
        layout.addLayout(form)
        self.status = label(f"Backed up to github.com/{p.backup_repo}" if p.backup_repo else "Not backed up yet.",
                            "faint", wrap=True, selectable=True)
        layout.addWidget(self.status)
        layout.addStretch(1)
        row = QHBoxLayout()
        self.open_btn = button("Open on GitHub", self._open, "ghost")
        self.open_btn.setVisible(bool(p.backup_repo))
        row.addWidget(self.open_btn)
        row.addStretch(1)
        row.addWidget(button("Close", self._close, "ghost"))
        self.go = button("Back up now", self.back_up, "primary", "save")
        row.addWidget(self.go)
        layout.addLayout(row)

    def _remember(self) -> None:
        self.settings.github_token = self.token.text().strip()
        self.settings.save()
        self.workspace.project.auto_backup = self.auto.isChecked()
        self.workspace.save()

    def _close(self) -> None:
        self._remember()
        self.accept()

    def _open(self) -> None:
        QDesktopServices.openUrl(QUrl(f"https://github.com/{self.workspace.project.backup_repo}"))

    def back_up(self) -> None:
        self._remember()
        token, name = self.settings.github_token, self.repo.text().strip()
        snapshots = self.window_.snapshots
        description = self.workspace.project.description or self.workspace.project.name
        self.go.setEnabled(False)
        self.status.setText("Backing up…")

        def work():
            snapshots.save_checkpoint("Backup")
            full_name = backup.GitHub(token).ensure_repo(name, description)
            backup.push(snapshots, token, full_name)
            return full_name

        def done(full_name: str) -> None:
            self.workspace.project.backup_repo = full_name
            self.workspace.save()
            self.go.setEnabled(True)
            self.open_btn.setVisible(True)
            self.status.setText(f"Backed up to github.com/{full_name}.")
            self.window_._refresh_history()

        def failed(exc: Exception) -> None:
            self.go.setEnabled(True)
            self.status.setText(str(exc))

        run_in_background(work, done, failed)


class RestoreDialog(QDialog):
    """Pick one of your backups and download it into a folder."""

    def __init__(self, settings, parent: QWidget | None = None):
        super().__init__(parent)
        self.settings = settings
        self.restored: Path | None = None
        self.setWindowTitle("Get a mod back from GitHub")
        self.resize(620, 480)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)
        layout.addWidget(label("Get a mod back from GitHub", "h2"))
        form = QFormLayout()
        self.token, token_row = _token_row(settings)
        form.addRow("GitHub token", token_row)
        layout.addLayout(form)
        layout.addWidget(button("Find my backups", self.find))
        self.list = QListWidget()
        layout.addWidget(self.list, 1)
        self.status = label("", "faint", wrap=True)
        layout.addWidget(self.status)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Cancel", self.reject, "ghost"))
        self.go = button("Download it", self.download, "primary", "import")
        row.addWidget(self.go)
        layout.addLayout(row)

    def find(self) -> None:
        self.settings.github_token = self.token.text().strip()
        self.settings.save()
        token = self.settings.github_token
        self.status.setText("Looking…")

        def done(repos) -> None:
            self.list.clear()
            for repo in repos:
                item = QListWidgetItem(f"{repo.full_name}\n{repo.description}")
                item.setData(Qt.UserRole, repo.full_name)
                self.list.addItem(item)
            self.status.setText("" if repos else "No studio backups found on this account.")

        run_in_background(lambda: backup.GitHub(token).backups(), done, lambda e: self.status.setText(str(e)))

    def download(self) -> None:
        item = self.list.currentItem()
        if not item:
            self.status.setText("Pick a backup first.")
            return
        full_name = item.data(Qt.UserRole)
        parent = QFileDialog.getExistingDirectory(self, "Where should it go?", self.settings.default_workspace_root)
        if not parent:
            return
        target = Path(parent) / full_name.split("/", 1)[1]
        token = self.settings.github_token
        self.go.setEnabled(False)
        self.status.setText("Downloading…")

        def done(path: Path) -> None:
            self.restored = path
            self.accept()

        def failed(exc: Exception) -> None:
            self.go.setEnabled(True)
            self.status.setText(str(exc))

        run_in_background(lambda: backup.restore(token, full_name, target), done, failed)
