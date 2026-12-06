"""End-to-end check of a template pack, run in CI (needs the right JDK and internet).

Creates a sample mod with items and blocks, runs ``gradlew build``, starts the test
server, and uses RCON to check that the blocks and items are registered in the real
game. With ``--client`` it also starts Client 1 (under a virtual display in CI) with
auto-join and waits for Player1 to join the server.

    python tools/smoke_mod.py /tmp/smoke --mc 26.1.2 --loader neoforge [--client]
"""

from __future__ import annotations

import argparse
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

SERVER_TIMEOUT = 900
CLIENT_TIMEOUT = 480


def main(target: Path, mc: str, loader: str, client: bool) -> int:
    settings = Settings(rcon_password="smoke-test")
    project = Project("smoke_mod", "Smoke Mod", "com.example.smoke", mc, loader)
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
    joined = threading.Event()
    lines: list[str] = []

    def pump() -> None:
        assert proc.stdout
        for line in proc.stdout:
            sys.stdout.write(line)
            lines.append(line)
            if "Done (" in line:
                ready.set()
            if "Player1 joined the game" in line:
                joined.set()
        ready.set()

    threading.Thread(target=pump, daemon=True).start()
    ready.wait(SERVER_TIMEOUT)
    if proc.poll() is not None or not any("Done (" in line for line in lines):
        print("SERVER DID NOT START")
        proc.kill()
        return 1

    checks = {
        "forceload add 0 0": "",
        "setblock 0 -50 0 smoke_mod:ruby_block": "Changed the block",
        "setblock 1 -50 0 smoke_mod:soft_dirt": "Changed the block",
        'summon minecraft:item 0 -45 0 {Item:{id:"smoke_mod:ruby",count:1}}': "Summoned",
        'summon minecraft:item 0 -45 0 {Item:{id:"smoke_mod:ruby_dust",count:1}}': "Summoned",
    }
    failed = 0
    with RconClient("127.0.0.1", settings.rcon_port, settings.rcon_password, timeout=10) as rcon:
        for command, expected in checks.items():
            reply = rcon.command(command)
            ok = expected in reply if expected else True
            failed += not ok
            print(f"[smoke] /{command} -> {reply!r} {'OK' if ok else 'FAILED'}", flush=True)
    client_ok = True
    if client:
        client_ok = run_client(target, settings, joined)
    with RconClient("127.0.0.1", settings.rcon_port, settings.rcon_password, timeout=10) as rcon:
        rcon.command("stop")
    try:
        proc.wait(120)
    except subprocess.TimeoutExpired:
        proc.kill()
    print("SMOKE TEST", "FAILED" if failed else "PASSED")
    if failed:
        return 1
    # 3 = content checks passed but the client did not join (CI runs the client without a GPU).
    return 0 if client_ok else 3


def run_client(target: Path, settings: Settings, joined: threading.Event) -> bool:
    argv = launcher.gradle_command(target, ["runClient1"], settings, debug=False, join=launcher.join_address(settings))
    print("$", " ".join(argv), flush=True)
    log = open(target / "client1.log", "w", encoding="utf-8")
    client = subprocess.Popen(argv, cwd=target, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    ok = joined.wait(CLIENT_TIMEOUT)
    print(f"[smoke] Client 1 joined the server: {'OK' if ok else 'FAILED'}", flush=True)
    if not ok and os.environ.get("DISPLAY"):
        subprocess.call(["import", "-window", "root", str(target / "client1-screen.png")])
    client.terminate()
    try:
        client.wait(60)
    except subprocess.TimeoutExpired:
        client.kill()
    log.close()
    if not ok:
        print((target / "client1.log").read_text(encoding="utf-8", errors="replace")[-8000:])
    return ok


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target", nargs="?", default=os.path.join(os.getcwd(), "smoke"))
    parser.add_argument("--mc", default="26.1.1")
    parser.add_argument("--loader", default="fabric")
    parser.add_argument("--client", action="store_true", help="also start Client 1 and check it joins")
    args = parser.parse_args()
    sys.exit(main(Path(args.target), args.mc, args.loader, args.client))
