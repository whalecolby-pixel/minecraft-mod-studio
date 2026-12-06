import os

import pytest


@pytest.fixture(autouse=True)
def isolated_dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("MODSTUDIO_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("MODSTUDIO_CACHE_DIR", str(tmp_path / "cache"))
    from modstudio.core import versions

    versions.load_catalog.cache_clear()
    yield
    versions.load_catalog.cache_clear()


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def close_widgets():
    """Delete the widgets a test made while Qt is still running, so nothing is torn down at exit."""
    yield
    try:
        from PySide6.QtCore import QCoreApplication, QEvent
        from PySide6.QtWidgets import QApplication
    except ImportError:
        return
    app = QApplication.instance()
    if app is None:
        return
    for widget in QApplication.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()
