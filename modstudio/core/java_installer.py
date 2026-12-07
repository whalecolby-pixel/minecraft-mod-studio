"""Download and install Java (Eclipse Temurin) for the studio, so nobody has to set it up by hand.

Each Java major version goes into its own folder under the studio's cache directory:
``<cache>/java/temurin-21``. The Adoptium API gives the newest build, its download link
and its SHA-256 checksum for this computer's operating system and processor.
"""

from __future__ import annotations

import hashlib
import platform
import shutil
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path
from typing import Callable

import httpx

from modstudio.core.paths import cache_dir, is_macos, is_windows

ADOPTIUM_API = "https://api.adoptium.net/v3/assets/latest/{major}/hotspot"
TIMEOUT = httpx.Timeout(30.0, read=120.0)

# progress(done_bytes, total_bytes, message)
Progress = Callable[[int, int, str], None]


class JavaInstallError(RuntimeError):
    pass


def java_root() -> Path:
    path = cache_dir() / "java"
    path.mkdir(parents=True, exist_ok=True)
    return path


def install_dir(major: int) -> Path:
    return java_root() / f"temurin-{major}"


def _java_exe(home: Path) -> Path:
    return home / "bin" / ("java.exe" if is_windows() else "java")


def installed_java(major: int) -> Path | None:
    """The studio's own Java install for this major version, if there is one."""
    home = install_dir(major)
    if is_macos() and (home / "Contents" / "Home").is_dir():
        home = home / "Contents" / "Home"
    return home if _java_exe(home).exists() else None


def adoptium_os() -> str:
    if is_windows():
        return "windows"
    if is_macos():
        return "mac"
    return "linux"


def adoptium_arch() -> str:
    machine = platform.machine().lower()
    if machine in ("arm64", "aarch64"):
        return "aarch64"
    if machine in ("x86_64", "amd64", "x64"):
        return "x64"
    if machine in ("i386", "i686", "x86"):
        return "x32"
    return machine


def find_package(major: int, client: httpx.Client) -> dict:
    """Ask Adoptium for the newest JDK of this major version. Returns its 'package' entry."""
    params = {"architecture": adoptium_arch(), "image_type": "jdk", "os": adoptium_os(), "vendor": "eclipse"}
    response = client.get(ADOPTIUM_API.format(major=major), params=params)
    response.raise_for_status()
    releases = response.json()
    if not releases:
        raise JavaInstallError(f"No Java {major} download is available for {adoptium_os()} {adoptium_arch()}.")
    package = dict(releases[0]["binary"]["package"])
    package["release_name"] = releases[0].get("release_name", "")
    return package


def _download(client: httpx.Client, url: str, dest: Path, size: int, progress: Progress | None,
              label: str) -> str:
    digest = hashlib.sha256()
    done = 0
    with client.stream("GET", url) as response:
        response.raise_for_status()
        total = int(response.headers.get("content-length") or size or 0)
        with open(dest, "wb") as out:
            for chunk in response.iter_bytes(1 << 16):
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total, label)
    return digest.hexdigest()


def _extract(archive: Path, target: Path) -> None:
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(target)
    else:
        with tarfile.open(archive) as tf:
            if sys.version_info >= (3, 12):
                tf.extractall(target, filter="tar")
            else:  # pragma: no cover - the studio needs 3.12, kept for safety
                tf.extractall(target)


def _jdk_home_in(folder: Path) -> Path:
    """Adoptium archives hold one top folder (jdk-21.0.5+11); macOS puts the JDK in Contents/Home."""
    children = [c for c in folder.iterdir() if c.is_dir()]
    top = children[0] if len(children) == 1 else folder
    return top


def install_java(major: int, progress: Progress | None = None) -> Path:
    """Download, check and unpack Java ``major``. Returns the Java home folder."""
    existing = installed_java(major)
    if existing:
        return existing
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
        if progress:
            progress(0, 0, f"Looking up Java {major}")
        package = find_package(major, client)
        label = f"Downloading Java {major} ({package.get('release_name') or package['name']})"
        with tempfile.TemporaryDirectory(dir=java_root(), prefix=".download-") as tmp:
            tmp_path = Path(tmp)
            archive = tmp_path / package["name"]
            checksum = _download(client, package["link"], archive, int(package.get("size") or 0), progress, label)
            expected = (package.get("checksum") or "").lower()
            if expected and checksum != expected:
                raise JavaInstallError(f"The Java {major} download was damaged (checksum mismatch). Try again.")
            if progress:
                progress(1, 1, f"Unpacking Java {major}")
            unpacked = tmp_path / "unpacked"
            unpacked.mkdir()
            _extract(archive, unpacked)
            home = _jdk_home_in(unpacked)
            dest = install_dir(major)
            if dest.exists():
                shutil.rmtree(dest)
            shutil.move(str(home), str(dest))
    installed = installed_java(major)
    if not installed:
        raise JavaInstallError(f"Java {major} was downloaded but no java program was found inside it.")
    if not is_windows():
        _java_exe(installed).chmod(0o755)
    return installed


def remove_java(major: int) -> None:
    shutil.rmtree(install_dir(major), ignore_errors=True)
