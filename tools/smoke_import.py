"""CI check: import a mod the studio did not make, then build it and run the studio's test server.

    python tools/smoke_import.py <git url> <folder>

Clones the project, imports it (which must not change any of its files), builds it,
starts the test server through the studio's added run, and checks it over RCON.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from modstudio.core import importer, jdk, launcher  # noqa: E402
from modstudio.core.rcon import RconClient  # noqa: E402
from modstudio.core.settings import Settings  # noqa: E402
from modstudio.core.workspace import Workspace  # noqa: E402


def tree_hashes(root: Path) -> dict[str, str]:
    out = {}
    for path in root.rglob("*"):
        rel = path.relative_to(root).as_posix()
        if path.is_file() and not rel.startswith((".git/", "run/", ".modstudio/", "build/", ".gradle/")):
            out[rel] = hashlib.sha1(path.read_bytes()).hexdigest()
    return out


def main(url: str, target: Path) -> int:
    subprocess.check_call(["git", "clone", "--depth", "1", url, str(target)])
    before = tree_hashes(target)
    info = importer.detect(target)
    print(f"[import] detected: {info}", flush=True)
    settings = Settings(rcon_password="smoke-test")
    ws = Workspace.import_existing(info, settings, accept_eula=True)
    changed = [k for k, v in tree_hashes(target).items() if before.get(k) != v]
    # Only the studio's own new files may appear.
    unexpected = [k for k in changed if k not in ("modstudio.json",)]
    if unexpected:
        print(f"[import] FAILED: import changed the mod's files: {unexpected}")
        return 1
    os.environ.pop("JAVA_HOME", None)
    major, home = jdk.ensure_java(settings, info.mc_version, imported=True)
    os.environ["JAVA_HOME"] = str(home)
    print(f"[import] Java {major}: {home}", flush=True)
    # Diagnostics: does the mod configure on its own, and with the studio's init script?
    from modstudio.core.gradle_wrapper import gradlew_command

    plain = subprocess.call([*gradlew_command(target), "help", "--console=plain"], cwd=target)
    print(f"[import] gradle help without the studio's runs: exit {plain}", flush=True)
    build = launcher.gradle_command(target, ["build"], settings, debug=False)
    print("$", " ".join(build), flush=True)
    if subprocess.call(build, cwd=target) != 0:
        subprocess.call([*build, "--stacktrace"], cwd=target)
        print("[import] FAILED: build")
        return 1
    server = launcher.gradle_command(target, ["runServer"], settings, debug=False)
    print("$", " ".join(server), flush=True)
    if ws.project.run_style != "plain" and "runStudioServer" not in server:
        print("[import] FAILED: the studio's server run was not used")
        return 1
    proc = subprocess.Popen(server, cwd=target, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            stdin=subprocess.DEVNULL)
    ready = threading.Event()
    lines: list[str] = []

    def pump() -> None:
        assert proc.stdout
        for line in proc.stdout:
            sys.stdout.write(line)
            lines.append(line)
            if "Done (" in line:
                ready.set()
        ready.set()

    threading.Thread(target=pump, daemon=True).start()
    ready.wait(900)
    if proc.poll() is not None or not any("Done (" in line for line in lines):
        print("[import] FAILED: server did not start")
        proc.kill()
        return 1
    ok = (target / "run" / "server" / "server.properties").exists()
    with RconClient("127.0.0.1", settings.rcon_port, settings.rcon_password, timeout=10) as rcon:
        reply = rcon.command("list")
        print(f"[import] /list -> {reply!r}", flush=True)
        ok = ok and "players online" in reply
        rcon.command("stop")
    try:
        proc.wait(120)
    except subprocess.TimeoutExpired:
        proc.kill()
    print("IMPORT TEST", "PASSED" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], Path(sys.argv[2])))
