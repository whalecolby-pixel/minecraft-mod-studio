"""Build the Gradle commands for each test instance (pure logic, no Qt).

The Qt side (ui/process_manager.py) runs these with QProcess.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from modstudio.core.gradle_wrapper import gradlew_command
from modstudio.core.settings import Settings


@dataclass(frozen=True)
class Instance:
    key: str
    label: str
    task: str
    debug_port_attr: str | None


BUILD = Instance("build", "Build", "build", None)
CLIENT1 = Instance("client1", "Client 1", "runClient1", "client1_debug_port")
CLIENT2 = Instance("client2", "Client 2", "runClient2", "client2_debug_port")
SERVER = Instance("server", "Server", "runServer", "server_debug_port")
INSTANCES = {i.key: i for i in (BUILD, CLIENT1, CLIENT2, SERVER)}
GAME_INSTANCES = (CLIENT1, CLIENT2, SERVER)


def studio_properties(settings: Settings, debug: bool, jbr: bool, join: str = "") -> list[str]:
    return [
        f"-Pmodstudio.join={join}",
        f"-Pmodstudio.client1.username={settings.client1_username}",
        f"-Pmodstudio.client2.username={settings.client2_username}",
        f"-Pmodstudio.client1.debugPort={settings.client1_debug_port}",
        f"-Pmodstudio.client2.debugPort={settings.client2_debug_port}",
        f"-Pmodstudio.server.debugPort={settings.server_debug_port}",
        f"-Pmodstudio.debug={'true' if debug else 'false'}",
        f"-Pmodstudio.jbr={'true' if jbr else 'false'}",
    ]


def gradle_command(
    workspace: Path,
    tasks: list[str],
    settings: Settings,
    debug: bool = True,
    jbr: bool = False,
    join: str = "",
) -> list[str]:
    """Full argv, e.g. ['./gradlew', 'runClient1', '-Pmodstudio.debug=true', ...].

    ``join`` is a ``host:port`` the clients connect to on start (Minecraft's quick play).
    """
    from modstudio.core import importer  # imported mods: the studio's runs come from an init script

    tasks = importer.map_tasks(workspace, tasks)
    return [*gradlew_command(workspace), *importer.init_script_args(workspace), *tasks, "--console=plain",
            *studio_properties(settings, debug, jbr, join)]


def join_address(settings: Settings) -> str:
    return f"localhost:{settings.server_port}"


def debug_port(settings: Settings, instance: Instance) -> int | None:
    return getattr(settings, instance.debug_port_attr) if instance.debug_port_attr else None
