"""The Java downloader, against a fake Adoptium server."""

import hashlib
import io
import tarfile
import zipfile

import httpx
import pytest

from modstudio.core import java_installer, jdk
from modstudio.core.settings import Settings


def _archive(windows: bool) -> bytes:
    buf = io.BytesIO()
    exe = "jdk-21.0.9+10/bin/" + ("java.exe" if windows else "java")
    if windows:
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(exe, "fake")
    else:
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            data = b"#!/bin/sh\n"
            info = tarfile.TarInfo(exe)
            info.size = len(data)
            info.mode = 0o755
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


@pytest.fixture
def fake_adoptium(monkeypatch):
    windows = java_installer.is_windows()
    payload = _archive(windows)
    name = "OpenJDK21U-jdk.zip" if windows else "OpenJDK21U-jdk.tar.gz"
    calls = {"api": 0, "download": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.adoptium.net":
            calls["api"] += 1
            assert request.url.params["image_type"] == "jdk"
            return httpx.Response(200, json=[{"release_name": "jdk-21.0.9+10", "binary": {"package": {
                "name": name, "link": "https://github.com/fake/" + name, "size": len(payload),
                "checksum": hashlib.sha256(payload).hexdigest()}}}])
        calls["download"] += 1
        return httpx.Response(200, content=payload, headers={"content-length": str(len(payload))})

    real = httpx.Client
    monkeypatch.setattr(java_installer.httpx, "Client",
                        lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    return calls


def test_install_and_reuse(fake_adoptium):
    seen = []
    home = java_installer.install_java(21, lambda done, total, label: seen.append(label))
    assert home == java_installer.installed_java(21)
    assert jdk.java_executable(home).exists()
    assert any("Downloading Java 21" in label for label in seen)
    assert java_installer.install_java(21) == home
    assert fake_adoptium == {"api": 1, "download": 1}


def test_ensure_java_downloads_when_missing(fake_adoptium, monkeypatch):
    monkeypatch.delenv("JAVA_HOME", raising=False)
    settings = Settings()
    with pytest.raises(jdk.JdkNotConfigured) as err:
        jdk.jdk_for_minecraft(settings, "1.20.1")
    assert err.value.major == 21  # Gradle runs on Java 21 even for 1.20.1 (compiles for 17)
    major, home = jdk.ensure_java(settings, "1.20.1")
    assert major == 21 and home == java_installer.installed_java(21)
    assert jdk.jdk_for_minecraft(settings, "1.21.1") == (21, home)


def test_bad_checksum(fake_adoptium, monkeypatch):
    real = java_installer._download
    monkeypatch.setattr(java_installer, "_download", lambda *a, **k: real(*a, **k)[::-1])
    with pytest.raises(java_installer.JavaInstallError):
        java_installer.install_java(21)
    assert java_installer.installed_java(21) is None
