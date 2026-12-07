"""Get the right Java for a project, downloading it (with a friendly progress window) when missing."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget

from modstudio.core import java_installer, jdk
from modstudio.core.settings import Settings
from modstudio.ui import theme, widgets
from modstudio.ui.background import run_in_background


class _Progress(QObject):
    changed = Signal(int, int, str)


class TaskDialog(QDialog):
    """A small card with a title, a line of status text and an animated progress bar."""

    def __init__(self, title: str, text: str, icon_name: str = "java", parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(460)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 24, 26, 24)
        layout.setSpacing(14)
        head = QHBoxLayout()
        head.setSpacing(14)
        head.addWidget(widgets.IconBadge(icon_name, theme.AMBER if icon_name == "java" else theme.ACCENT, 48))
        words = QVBoxLayout()
        words.addWidget(widgets.label(title, "h2"))
        self.text = widgets.label(text, "muted", wrap=True)
        words.addWidget(self.text)
        head.addLayout(words, 1)
        layout.addLayout(head)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)  # busy until we know the size
        layout.addWidget(self.bar)
        self.detail = widgets.label("", "faint")
        layout.addWidget(self.detail)

    def set_progress(self, done: int, total: int, text: str) -> None:
        if text:
            self.text.setText(text)
        if total > 1:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(1000 * done / total))
            self.detail.setText(f"{done / 1e6:.0f} MB of {total / 1e6:.0f} MB")
        else:
            self.bar.setRange(0, 0)
            self.detail.setText("")

    def reject(self) -> None:  # the download cannot be cancelled half way: ignore Esc
        pass


def ensure_java(parent: QWidget, settings: Settings, mc_version: str, imported: bool,
                on_ready: Callable[[int, Path], None], on_fail: Callable[[str], None] | None = None) -> None:
    """Call ``on_ready(major, home)`` with a Java for this Minecraft version, downloading it first if needed."""
    try:
        major, home = jdk.jdk_for_minecraft(settings, mc_version, imported)
    except jdk.JdkNotConfigured as exc:
        major = exc.major
    else:
        on_ready(major, home)
        return
    dialog = TaskDialog(f"Getting Java {major} ready",
                        f"Minecraft {mc_version} needs Java {major}. The studio is downloading it for you "
                        "(only once, about 200 MB).", "java", parent)
    progress = _Progress()
    progress.changed.connect(dialog.set_progress)
    dialog.show()

    def work():
        return java_installer.install_java(major, lambda d, t, s: progress.changed.emit(d, t, s))

    def done(home: Path) -> None:
        dialog.accept()
        dialog.deleteLater()
        on_ready(major, home)

    def failed(exc: Exception) -> None:
        dialog.accept()
        dialog.deleteLater()
        message = (f"Java {major} could not be downloaded: {exc}\n\nCheck your internet connection and try again, "
                   f"or set a Java {major} folder in Settings.")
        if on_fail:
            on_fail(message)

    run_in_background(work, done, failed)
