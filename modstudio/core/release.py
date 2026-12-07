"""Release packager: build the mod for several Minecraft versions and loaders, and test each.

For every target the project is copied to ``.modstudio/release/<mc>-<loader>/`` (without
run folders, build output or Git data), switched to that version and loader, regenerated
and built with the matching JDK. Optionally the test server is started to check that the
mod loads. Jars land in ``releases/<version>/<mod_id>-<version>+<mc>-<loader>.jar``.
"""

from __future__ import annotations

import dataclasses
import os
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from modstudio.core import gradle_wrapper, jdk, launcher
from modstudio.core.elements import ElementError
from modstudio.core.rcon import RconClient
from modstudio.core.settings import Settings
from modstudio.core.versions import LOADER_LABELS, get_loader_versions, loaders_for, minecraft_versions
from modstudio.core.workspace import Workspace

TOP_LEVEL_SKIP = {"run", "build", ".gradle", ".git", "releases", "out", ".idea", "bin"}


def copy_ignore(root: Path) -> Callable[[str, list[str]], set[str]]:
    """Skip run folders, build output and Git data; from .modstudio keep only the generated-files list."""
    def ignore(folder: str, names: list[str]) -> set[str]:
        here = Path(folder)
        if here == root:
            return {n for n in names if n in TOP_LEVEL_SKIP}
        if here == root / ".modstudio":
            return {n for n in names if n != "generated.json"}
        return set()
    return ignore


SERVER_TIMEOUT = 600
# Release test servers use their own ports so a running test server is not disturbed.
PORT_OFFSET = 100


@dataclass(frozen=True)
class Target:
    mc: str
    loader: str

    @property
    def key(self) -> str:
        return f"{self.mc}-{self.loader}"

    @property
    def label(self) -> str:
        return f"Minecraft {self.mc} · {LOADER_LABELS.get(self.loader, self.loader)}"


@dataclass
class Result:
    target: Target
    built: bool = False
    server: bool | None = None  # None = not tested
    jar: Path | None = None
    message: str = ""
    log: Path | None = None

    @property
    def ok(self) -> bool:
        return self.built and self.server is not False


def available_targets() -> list[Target]:
    return [Target(mc, loader) for mc in minecraft_versions() for loader in loaders_for(mc)]


def release_dir(workspace: Workspace) -> Path:
    return workspace.root / "releases" / workspace.project.version


def jar_name(workspace: Workspace, target: Target) -> str:
    p = workspace.project
    return f"{p.mod_id}-{p.version}+{target.mc}-{target.loader}.jar"


def find_built_jar(build_libs: Path) -> Path | None:
    jars = [j for j in build_libs.glob("*.jar")
            if not j.stem.endswith(("-sources", "-dev", "-javadoc", "-all"))]
    return max(jars, key=lambda j: j.stat().st_mtime) if jars else None


def prepare(workspace: Workspace, target: Target, settings: Settings, install_wrapper: bool = True) -> Workspace:
    """Copy the project for one target and regenerate it there."""
    copy_root = workspace.root / ".modstudio" / "release" / target.key
    if copy_root.exists():
        shutil.rmtree(copy_root)
    shutil.copytree(workspace.root, copy_root, ignore=copy_ignore(workspace.root))
    copy = Workspace.open(copy_root)
    same = (target.mc, target.loader) == (workspace.project.mc_version, workspace.project.loader)
    copy.project = dataclasses.replace(copy.project, mc_version=target.mc, loader=target.loader,
                                       loader_versions=copy.project.loader_versions if same else {})
    copy.save()
    if not same:
        from modstudio.core import version_resolver

        errors = version_resolver.ensure_versions(target.mc, target.loader)
        if errors:
            raise ElementError("; ".join(errors.values()))
    copy.regenerate(settings)
    eula = (workspace.root / "run" / "server" / "eula.txt")
    accepted = eula.exists() and "eula=true" in eula.read_text(encoding="utf-8", errors="ignore")
    copy.provision_run_dirs(_release_settings(settings), accept_eula=accepted)
    if install_wrapper:
        gradle = get_loader_versions(target.mc, target.loader).gradle
        gradle_wrapper.install_wrapper(copy_root, gradle)
    return copy


def _release_settings(settings: Settings) -> Settings:
    return dataclasses.replace(settings, server_port=settings.server_port + PORT_OFFSET,
                               rcon_port=settings.rcon_port + PORT_OFFSET)


def _env(settings: Settings, mc: str) -> dict:
    _major, home = jdk.ensure_java(settings, mc)
    return {**os.environ, "JAVA_HOME": str(home), "TERM": "dumb"}


def build(copy: Workspace, settings: Settings, log: Path) -> bool:
    argv = launcher.gradle_command(copy.root, ["build"], settings, debug=False)
    with open(log, "a", encoding="utf-8") as out:
        out.write("$ " + " ".join(argv) + "\n")
        out.flush()
        code = subprocess.call(argv, cwd=copy.root, env=_env(settings, copy.project.mc_version), stdout=out,
                               stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    return code == 0


def server_check(copy: Workspace, settings: Settings, log: Path, timeout: int = SERVER_TIMEOUT) -> tuple[bool, str]:
    """Start the test server, wait until it is ready, then stop it. (ok, message)."""
    eula = copy.root / "run" / "server" / "eula.txt"
    if not (eula.exists() and "eula=true" in eula.read_text(encoding="utf-8", errors="ignore")):
        return False, "Accept the Minecraft EULA in the project first (launch its server once)."
    test = _release_settings(settings)
    argv = launcher.gradle_command(copy.root, ["runServer"], test, debug=False)
    ready = threading.Event()
    crashed: list[str] = []
    with open(log, "a", encoding="utf-8") as out:
        out.write("$ " + " ".join(argv) + "\n")
        proc = subprocess.Popen(argv, cwd=copy.root, env=_env(settings, copy.project.mc_version),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True,
                                encoding="utf-8", errors="replace")

        def pump() -> None:
            assert proc.stdout
            for line in proc.stdout:
                out.write(line)
                if "Done (" in line:
                    ready.set()
                if "Exception" in line and not crashed:
                    crashed.append(line.strip())
            ready.set()

        thread = threading.Thread(target=pump, daemon=True)
        thread.start()
        ready.wait(timeout)
        started = proc.poll() is None and ready.is_set()
        if started:
            try:
                with RconClient("127.0.0.1", test.rcon_port, test.rcon_password, timeout=10) as rcon:
                    rcon.command("stop")
                proc.wait(120)
            except (OSError, subprocess.TimeoutExpired):
                proc.kill()
        else:
            proc.kill()
        thread.join(10)
    if started:
        return True, "Server started and stopped cleanly."
    return False, "The server did not start. " + (crashed[0][:200] if crashed else "See the log.")


def run_release(workspace: Workspace, targets: list[Target], settings: Settings, test_server: bool = True,
                progress: Callable[[str], None] = lambda _m: None,
                stop: threading.Event | None = None) -> list[Result]:
    out_dir = release_dir(workspace)
    out_dir.mkdir(parents=True, exist_ok=True)
    logs = workspace.root / ".modstudio" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    results = []
    for target in targets:
        if stop and stop.is_set():
            break
        result = Result(target, log=logs / f"release-{target.key}.log")
        result.log.write_text(f"Release build for {target.label} at {time.ctime()}\n", encoding="utf-8")
        results.append(result)
        progress(f"{target.label}: preparing")
        try:
            copy = prepare(workspace, target, settings)
        except (ElementError, ValueError) as exc:
            result.message = str(exc)
            progress(f"{target.label}: cannot generate ({exc})")
            continue
        except Exception as exc:  # noqa: BLE001 - network or disk problems become a result, not a crash
            result.message = f"Could not prepare: {exc}"
            progress(f"{target.label}: {result.message}")
            continue
        try:
            progress(f"{target.label}: building (the first build of a version downloads Minecraft)")
            result.built = build(copy, settings, result.log)
            if not result.built:
                result.message = "Build failed. Open the log to see the compiler errors."
                progress(f"{target.label}: build failed")
                continue
            jar = find_built_jar(copy.root / "build" / "libs")
            if jar:
                result.jar = out_dir / jar_name(workspace, target)
                shutil.copy2(jar, result.jar)
            if test_server:
                progress(f"{target.label}: starting a test server")
                result.server, result.message = server_check(copy, settings, result.log)
            else:
                result.message = "Built."
            progress(f"{target.label}: {'OK' if result.ok else result.message}")
        except Exception as exc:  # noqa: BLE001 - e.g. Java could not be downloaded
            result.message = str(exc)
            progress(f"{target.label}: {exc}")
    return results
