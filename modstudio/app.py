"""QApplication setup and dark theme."""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from modstudio import __version__


def apply_dark_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    palette = QPalette()
    base, alt, text, accent = QColor(30, 31, 34), QColor(43, 45, 48), QColor(223, 225, 229), QColor(76, 175, 80)
    palette.setColor(QPalette.Window, alt)
    palette.setColor(QPalette.WindowText, text)
    palette.setColor(QPalette.Base, base)
    palette.setColor(QPalette.AlternateBase, alt)
    palette.setColor(QPalette.ToolTipBase, base)
    palette.setColor(QPalette.ToolTipText, text)
    palette.setColor(QPalette.Text, text)
    palette.setColor(QPalette.Button, alt)
    palette.setColor(QPalette.ButtonText, text)
    palette.setColor(QPalette.BrightText, QColor(255, 85, 85))
    palette.setColor(QPalette.Highlight, accent)
    palette.setColor(QPalette.HighlightedText, QColor(0, 0, 0))
    palette.setColor(QPalette.Link, accent)
    palette.setColor(QPalette.Disabled, QPalette.Text, QColor(120, 120, 120))
    palette.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(120, 120, 120))
    app.setPalette(palette)
    app.setStyleSheet(
        """
        QToolBar { spacing: 6px; padding: 4px; border: none; }
        QPushButton { padding: 5px 12px; border-radius: 4px; border: 1px solid #3c3f44; }
        QPushButton:hover { border-color: #4caf50; }
        QPushButton#primary { background: #2e7d32; border-color: #2e7d32; }
        QPlainTextEdit { font-family: "JetBrains Mono", "DejaVu Sans Mono", Consolas, Menlo, monospace; font-size: 10pt; }
        QGroupBox { border: 1px solid #3c3f44; border-radius: 4px; margin-top: 10px; padding-top: 6px; }
        QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 4px; }
        """
    )


def run(argv: list[str]) -> int:
    app = QApplication(argv)
    app.setApplicationName("Minecraft Mod Studio")
    app.setApplicationVersion(__version__)
    apply_dark_theme(app)
    from modstudio.ui.main_window import MainWindow

    window = MainWindow()
    window.show()
    return app.exec()
