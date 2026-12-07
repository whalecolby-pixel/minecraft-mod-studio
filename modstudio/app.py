"""QApplication setup: theme, fonts and the main window."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication

from modstudio import __version__
from modstudio.ui import theme


def apply_dark_theme(app: QApplication) -> None:
    """Kept for older callers: the studio's colourful dark theme."""
    theme.apply(app)


def run(argv: list[str]) -> int:
    app = QApplication(argv)
    app.setApplicationName("Minecraft Mod Studio")
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("minecraft-mod-studio")
    from modstudio.core.settings import Settings

    try:
        settings = Settings.load()
        theme.configure(settings.ui_theme, settings.ui_accent)
    except Exception:  # noqa: BLE001 - a broken settings file must not stop the app
        pass
    theme.apply(app)
    from modstudio.ui.main_window import MainWindow
    from modstudio.ui.widgets import logo_pixmap
    from PySide6.QtGui import QIcon

    app.setWindowIcon(QIcon(logo_pixmap(64)))
    window = MainWindow()
    window.show()
    return app.exec()
