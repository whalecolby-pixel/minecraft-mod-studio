"""Multi-JDK discovery and selection."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from modstudio.core.paths import is_windows
from modstudio.core.settings import Settings
from modstudio.core.versions import gradle_java


class JdkNotConfigured(RuntimeError):
    def __init__(self, message: str, major: int = 0):
        super().__init__(message)
        self.major = major


def java_executable(jdk_home: Path) -> Path:
    return jdk_home / "bin" / ("java.exe" if is_windows() else "java")


def probe_jdk(jdk_home: Path) -> dict | None:
    """Run ``java -XshowSettings:properties -version`` and report major version and vendor."""
    exe = java_executable(jdk_home)
    if not exe.exists():
        return None
    try:
        result = subprocess.run(
            [str(exe), "-XshowSettings:properties", "-version"],
            capture_output=True, text=True, timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = result.stderr + result.stdout
    spec = re.search(r"java\.specification\.version = (\S+)", text)
    vendor = re.search(r"java\.vm\.vendor = (.+)", text)
    vm_name = re.search(r"java\.vm\.name = (.+)", text)
    if not spec:
        return None
    raw = spec.group(1)
    major = int(raw.split(".")[1]) if raw.startswith("1.") else int(raw)
    vendor_text = (vendor.group(1) if vendor else "").strip()
    vm_text = (vm_name.group(1) if vm_name else "").strip()
    is_jbr = "jetbrains" in vendor_text.lower() or "jetbrains" in vm_text.lower()
    return {"major": major, "vendor": vendor_text, "vm": vm_text, "jbr": is_jbr}


def jdk_for_minecraft(settings: Settings, mc_version: str, imported: bool = False) -> tuple[int, Path]:
    """Pick the Java home for a Minecraft version.

    Order: a path set in Settings, then the studio's own downloaded Java, then JAVA_HOME
    when it is the right version. Raises JdkNotConfigured (with ``.major``) when none fits:
    callers can then offer ``ensure_java`` to download it.
    """
    from modstudio.core import java_installer

    major = gradle_java(mc_version, imported)
    configured = settings.jdk_paths.get(str(major), "").strip()
    if configured and java_executable(Path(configured)).exists():
        return major, Path(configured)
    managed = java_installer.installed_java(major)
    if managed:
        return major, managed
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        info = probe_jdk(Path(java_home))
        if info and info["major"] == major:
            return major, Path(java_home)
    raise JdkNotConfigured(
        f"Minecraft {mc_version} needs Java {major}, which isn't installed yet. "
        f"The studio can download it for you.",
        major,
    )


def ensure_java(settings: Settings, mc_version: str, progress=None, imported: bool = False) -> tuple[int, Path]:
    """Like jdk_for_minecraft, but downloads the right Java when it is missing."""
    from modstudio.core import java_installer

    try:
        return jdk_for_minecraft(settings, mc_version, imported)
    except JdkNotConfigured as exc:
        home = java_installer.install_java(exc.major, progress)
        return exc.major, home


def _candidate_homes() -> list[Path]:
    home = Path.home()
    roots: list[Path] = [
        home / ".jdks",
        home / ".sdkman" / "candidates" / "java",
        home / ".gradle" / "jdks",
        Path("/usr/lib/jvm"),
        Path("/usr/java"),
        Path("/opt"),
        Path("/Library/Java/JavaVirtualMachines"),
        home / "Library" / "Java" / "JavaVirtualMachines",
    ]
    if is_windows():
        for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(env)
            if base:
                for vendor in ("Java", "Eclipse Adoptium", "Microsoft", "Zulu", "JetBrains", "Amazon Corretto", "Programs"):
                    roots.append(Path(base) / vendor)
    homes: list[Path] = []
    for root in roots:
        if not root.is_dir():
            continue
        for child in root.iterdir():
            for candidate in (child, child / "Contents" / "Home"):
                if java_executable(candidate).exists() and candidate not in homes:
                    homes.append(candidate)
    java_home = os.environ.get("JAVA_HOME")
    if java_home and Path(java_home) not in homes and java_executable(Path(java_home)).exists():
        homes.insert(0, Path(java_home))
    return homes


def discover_jdks() -> list[tuple[Path, dict]]:
    """Find installed JDKs in the usual places. Returns (home, probe info) pairs."""
    found = []
    for home in _candidate_homes():
        info = probe_jdk(home)
        if info:
            found.append((home, info))
    return found


def auto_fill_settings(settings: Settings) -> dict[str, str]:
    """Fill empty JDK slots from discovered JDKs, preferring JetBrains Runtime builds."""
    filled: dict[str, str] = {}
    discovered = discover_jdks()
    for major in list(settings.jdk_paths):
        if settings.jdk_paths[major]:
            continue
        matches = [(home, info) for home, info in discovered if info["major"] == int(major)]
        matches.sort(key=lambda item: not item[1]["jbr"])
        if matches:
            settings.jdk_paths[major] = str(matches[0][0])
            filled[major] = settings.jdk_paths[major]
    return filled
