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
