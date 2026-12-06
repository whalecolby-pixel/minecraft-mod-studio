"""End-to-end check of the Fabric template pack, run in CI (needs Java 25 and internet).

Creates a sample mod with an item and a block, runs ``gradlew build``, starts the test
server, and uses RCON to check that the block and item are registered in the real game.

    python tools/smoke_mod.py /tmp/smoke
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from modstudio.core import launcher  # noqa: E402
from modstudio.core.elements import BlockElement, ItemElement  # noqa: E402
from modstudio.core.rcon import RconClient  # noqa: E402
from modstudio.core.settings import Settings  # noqa: E402
from modstudio.core.workspace import Project, Workspace  # noqa: E402

SERVER_TIMEOUT = 600


def main(target: Path) -> int:
    settings = Settings(rcon_password="smoke-test")
    project = Project("smoke_mod", "Smoke Mod", "com.example.smoke", "26.1.1", "fabric")
    ws = Workspace.create(target, project, settings, accept_eula=True)
    store = ws.element_store
    store.save(ItemElement("ruby", "Ruby", creative_tab="ingredients", rarity="rare", fire_resistant=True))
    store.save(ItemElement("ruby_dust", "Ruby Dust", stack_size=16))
    store.save(BlockElement("ruby_block", "Block of Ruby", tool_level="iron", light_level=7))
    store.save(BlockElement("soft_dirt", "Soft Dirt", tool="shovel", requires_tool=False, sound="gravel",
                            creative_tab="natural_blocks"))
    ws.regenerate(settings)

    build = launcher.gradle_command(target, ["build"], settings, debug=False)
    print("$", " ".join(build), flush=True)
    if subprocess.call(build, cwd=target) != 0:
        print("BUILD FAILED")
        return 1

    server = launcher.gradle_command(target, ["runServer"], settings, debug=False)
    print("$", " ".join(server), flush=True)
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
    ready.wait(SERVER_TIMEOUT)
    if proc.poll() is not None or not any("Done (" in line for line in lines):
        print("SERVER DID NOT START")
        proc.kill()
        return 1

    checks = {
        "setblock 0 -50 0 smoke_mod:ruby_block": "Changed the block",
        "setblock 1 -50 0 smoke_mod:soft_dirt": "Changed the block",
        'summon minecraft:item 0 -45 0 {Item:{id:"smoke_mod:ruby",count:1}}': "Summoned",
        'summon minecraft:item 0 -45 0 {Item:{id:"smoke_mod:ruby_dust",count:1}}': "Summoned",
    }
    failed = 0
    with RconClient("127.0.0.1", settings.rcon_port, settings.rcon_password, timeout=10) as rcon:
        for command, expected in checks.items():
            reply = rcon.command(command)
            ok = expected in reply
            failed += not ok
            print(f"[smoke] /{command} -> {reply!r} {'OK' if ok else 'FAILED'}", flush=True)
        rcon.command("stop")
    try:
        proc.wait(120)
    except subprocess.TimeoutExpired:
        proc.kill()
    print("SMOKE TEST", "FAILED" if failed else "PASSED")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.getcwd(), "smoke"))))
