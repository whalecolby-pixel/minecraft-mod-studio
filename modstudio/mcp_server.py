"""MCP server: lets Claude (or another AI client) work on one Mod Studio project.

Run it with ``python -m modstudio.mcp_server --project <folder>``; the studio's
AI > Connect dialog shows the exact config to paste into Claude Desktop or Claude Code.

Tools read and change only that project folder: its elements, source files, build,
logs and (when the test server runs) server commands.
"""

from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from modstudio.core import bbmodel, crash, jdk, launcher
from modstudio.core.elements import (
    CREATIVE_TABS, RARITIES, RECIPE_TYPES, SOUNDS, TOOL_LEVELS, TOOLS, BlockElement, ElementError, ItemElement,
    RecipeElement, from_json,
)
from modstudio.core.designers import NODE_SPECS, TRIGGERS
from modstudio.core.rcon import RconClient
from modstudio.core.settings import Settings
from modstudio.core.versions import LOADER_LABELS, required_java
from modstudio.core.workspace import Workspace

LOG_DIR = ".modstudio/logs"
EDITABLE_ROOTS = ("src", "elements", "build.gradle", "gradle.properties", "settings.gradle")
MAX_READ = 200_000


def _safe_path(root: Path, relative: str) -> Path:
    path = (root / relative).resolve()
    if root.resolve() not in path.parents and path != root.resolve():
        raise ToolError("Path must stay inside the project folder.")
    return path


def create_server(project_root: Path) -> MCPServer:
    root = project_root.resolve()
    workspace = Workspace.open(root)
    settings = Settings.load()
    server = MCPServer(
        name="minecraft-mod-studio",
        instructions=(
            f"Tools for the Minecraft mod project '{workspace.project.name}' "
            f"({LOADER_LABELS.get(workspace.project.loader, workspace.project.loader)}, Minecraft "
            f"{workspace.project.mc_version}). Items and blocks are JSON elements: use save_item / save_block "
            "rather than editing generated Java. Write custom Java only between protected-region markers. "
            "After changes call build, then read_log('build') if it fails."
        ),
    )

    def regenerate() -> str:
        try:
            report = workspace.regenerate(settings)
        except ElementError as exc:
            raise ToolError(f"Saved, but the files could not be generated: {exc}") from exc
        return f"Regenerated: {len(report.written)} written, {len(report.unchanged)} unchanged, {len(report.removed)} removed."

    def _existing(name: str):
        store = workspace.element_store
        if not store.path_for(name).exists():
            return None
        try:
            return store.load(name)
        except (ElementError, ValueError, TypeError):
            return None

    def _save(element) -> None:
        if workspace.project.imported:
            raise ToolError("This is an imported mod: the studio's content editors only work in projects made in "
                            "the studio. Edit the mod's source files with write_file instead.")
        store = workspace.element_store
        try:
            store.save(element, old_name=element.name if store.path_for(element.name).exists() else None)
        except ElementError as exc:
            raise ToolError(str(exc)) from exc

    @server.tool()
    def project_info() -> dict:
        """Mod id, name, package, Minecraft version, loader, Java version and folder of the open project."""
        p = workspace.project
        return {"mod_id": p.mod_id, "name": p.name, "package": p.package, "mc_version": p.mc_version,
                "loader": p.loader, "java": required_java(p.mc_version), "imported": p.imported,
                "version": p.version, "folder": str(root), "main_class": f"{p.package}.{p.main_class}"}

    @server.tool()
    def list_elements() -> list[dict]:
        """Every item and block in the mod, as the studio stores them (elements/*.json)."""
        return [e.to_json() for e in workspace.element_store.load_all()]

    @server.tool(description=(
        "Create or update an item and regenerate the mod's code. name is the registry path "
        f"(lowercase_with_underscores). creative_tab: one of {', '.join(CREATIVE_TABS)}. "
        f"rarity: one of {', '.join(RARITIES)}. stack_size 1-99."))
    def save_item(name: str, display_name: str, creative_tab: str = "mod", stack_size: int = 64,
                  rarity: str = "common", fire_resistant: bool = False) -> str:
        element = ItemElement(name, display_name, creative_tab, stack_size=stack_size, rarity=rarity,
                              fire_resistant=fire_resistant, model_source=getattr(_existing(name), "model_source", ""))
        _save(element)
        return f"Saved item {workspace.project.mod_id}:{name}. {regenerate()} New items need a game restart."

    @server.tool(description=(
        "Create or update a block (with its block item) and regenerate the mod's code. drops: self, item (drop_item with drop_min-drop_max, optional fortune and silk_touch) or nothing. "
        f"sound: {', '.join(SOUNDS)}. tool: {', '.join(TOOLS)}. tool_level: {', '.join(TOOL_LEVELS)}. "
        f"creative_tab: {', '.join(CREATIVE_TABS)}. Stone is hardness 1.5, resistance 6. light_level 0-15."))
    def save_block(name: str, display_name: str, creative_tab: str = "mod", hardness: float = 1.5,
                   resistance: float = 6.0, sound: str = "stone", tool: str = "pickaxe", tool_level: str = "any",
                   requires_tool: bool = True, light_level: int = 0, drops: str = "self", drop_item: str = "",
                   drop_min: int = 1, drop_max: int = 1, fortune: bool = False, silk_touch: bool = True) -> str:
        old = _existing(name)
        element = BlockElement(name, display_name, creative_tab, hardness=hardness, resistance=resistance,
                               sound=sound, tool=tool, tool_level=tool_level, requires_tool=requires_tool,
                               light_level=light_level, drops=drops, drop_item=drop_item, drop_min=drop_min,
                               drop_max=drop_max, fortune=fortune, silk_touch=silk_touch,
                               model_source=getattr(old, "model_source", ""))
        _save(element)
        return f"Saved block {workspace.project.mod_id}:{name}. {regenerate()} New blocks need a game restart."

    @server.tool(description=(
        "Create or update a recipe and regenerate. recipe_type: " + ", ".join(RECIPE_TYPES) + ". "
        "Item ids: 'ruby' (this mod), 'minecraft:diamond', or tags like '#minecraft:planks'. "
        "shaped: pattern (1-3 equal-width rows) plus key (letter -> item). shapeless: 1-9 ingredients. "
        "Cooking types and stonecutting: exactly one ingredient; cooking_time in ticks (furnace 200)."))
    def save_recipe(name: str, recipe_type: str, result: str, count: int = 1, pattern: list[str] | None = None,
                    key: dict[str, str] | None = None, ingredients: list[str] | None = None,
                    experience: float = 0.1, cooking_time: int = 200) -> str:
        element = RecipeElement(name, "", recipe_type=recipe_type, pattern=pattern or [], key=key or {},
                                ingredients=ingredients or [], result=result, count=count, experience=experience,
                                cooking_time=cooking_time)
        _save(element)
        return f"Saved recipe {workspace.project.mod_id}:{name}. {regenerate()} Run /reload on a running server."

    @server.tool(description=(
        "Give an item or block a custom 3D shape from a Blockbench .bbmodel (embedded textures) or an exported "
        "Java model .json, given as an absolute path, and regenerate."))
    def import_model(name: str, model_path: str) -> str:
        element = _existing(name)
        if element is None or element.type not in ("item", "block"):
            raise ToolError(f"No item or block named {name!r}.")
        try:
            bbmodel.import_model(Path(model_path), name, workspace.element_store.dir)
        except bbmodel.ModelImportError as exc:
            raise ToolError(str(exc)) from exc
        element.model_source = str(Path(model_path).resolve())
        _save(element)
        return f"Imported the model for {name}. {regenerate()}"

    @server.tool(description=(
        "Create or update any element from its JSON (the same format as elements/<name>.json), then regenerate. "
        "Use it for the designers: type 'event' (trigger: " + ", ".join(TRIGGERS) + "; nodes "
        "[{id, kind, params}] with one kind 'trigger' node; links [[from_id, 'next'|'yes'|'no', to_id]]; node "
        "kinds and params: " + "; ".join(f"{k}({', '.join(p[0] for p in spec[2])})" for k, spec in NODE_SPECS.items())
        + "), 'screen' (title, width, height, widgets [{type: label|button|box, x, y, w, h, text, color, action: "
        "close|command|screen, value}]), 'packet' (direction to_server|to_client, fields [{name, type: "
        "int|float|bool|string|blockpos}]), 'mixin' (target_class, method, returns, at HEAD|RETURN|TAIL, "
        "cancellable, side, log_message), 'ore' (block, deepslate_block, vein_size, veins_per_chunk, min_y, max_y, "
        "dimension), as well as item, block and recipe. Read elements/ files for examples."))
    def save_element(element: dict) -> str:
        if element.get("type") == "sound":
            raise ToolError("Sounds need an audio file: add them in the studio.")
        try:
            parsed = from_json({"display_name": "", **element})
        except (ElementError, TypeError, ValueError) as exc:
            raise ToolError(f"Not a valid element: {exc}") from exc
        old = _existing(parsed.name)
        if old is not None and old.type != parsed.type:
            raise ToolError(f"{parsed.name!r} is already a {old.type}; pick another name.")
        _save(parsed)
        return f"Saved {parsed.type} {parsed.name}. {regenerate()}"

    @server.tool()
    def delete_element(name: str) -> str:
        """Delete an item or block by registry name and regenerate."""
        workspace.element_store.delete(name)
        return f"Deleted {name}. {regenerate()}"

    @server.tool()
    def regenerate_files() -> str:
        """Re-render the project's generated files from its templates and elements (protected regions are kept)."""
        return regenerate()

    @server.tool()
    def list_files(folder: str = "src") -> list[str]:
        """Files under a project folder (relative paths), e.g. 'src' or 'elements'."""
        base = _safe_path(root, folder)
        return sorted(str(p.relative_to(root)) for p in base.rglob("*") if p.is_file())[:2000]

    @server.tool()
    def read_file(path: str) -> str:
        """Read a text file in the project (relative path)."""
        return _safe_path(root, path).read_text(encoding="utf-8", errors="replace")[:MAX_READ]

    @server.tool()
    def write_file(path: str, content: str) -> str:
        """Write a text file under src/, elements/ or the Gradle files. Generated files keep only text inside
        protected regions when the studio regenerates them."""
        target = _safe_path(root, path)
        relative = target.relative_to(root).as_posix()
        if not any(relative == r or relative.startswith(r + "/") for r in EDITABLE_ROOTS):
            raise ToolError(f"Only these may be written: {', '.join(EDITABLE_ROOTS)}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"Wrote {relative} ({len(content)} characters)."

    @server.tool()
    def build(tasks: str = "build") -> str:
        """Run Gradle (default task: build) and return whether it worked plus the last 120 lines of output.
        The first build downloads Minecraft and can take several minutes."""
        try:
            _major, java_home = jdk.ensure_java(settings, workspace.project.mc_version,
                                                imported=workspace.project.imported)
        except Exception as exc:  # noqa: BLE001 - e.g. Java could not be downloaded
            raise ToolError(str(exc)) from exc
        argv = launcher.gradle_command(root, tasks.split(), settings, debug=False)
        env = {**os.environ, "JAVA_HOME": str(java_home), "TERM": "dumb"}
        result = subprocess.run(argv, cwd=root, env=env, capture_output=True, text=True, timeout=3600)
        output = result.stdout + result.stderr
        log = root / LOG_DIR / "build.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(output, encoding="utf-8")
        tail = "\n".join(output.splitlines()[-120:])
        return f"{'BUILD OK' if result.returncode == 0 else f'BUILD FAILED (exit {result.returncode})'}\n{tail}"

    @server.tool()
    def read_log(instance: str = "build", lines: int = 200) -> str:
        """Last lines of a console log: build, client1, client2 or server (written by the studio while it runs)."""
        if instance not in ("build", "client1", "client2", "server"):
            raise ToolError("instance must be build, client1, client2 or server")
        path = root / LOG_DIR / f"{instance}.log"
        if not path.exists():
            return f"No {instance} log yet. Run it from the studio first."
        return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-max(1, lines):])

    @server.tool()
    def explain_crash(instance: str = "client1") -> str:
        """The newest crash for an instance (client1, client2, server or build), with the studio's own diagnosis
        and an excerpt to read."""
        log = root / LOG_DIR / f"{instance}.log"
        console = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
        report = crash.load_crash(root, instance, console)
        if not report:
            return "No crash or error found for that instance."
        return f"Source: {report.source}\n\nDiagnosis:\n{report.summary}\n\nExcerpt:\n{crash.excerpt(report.text)}"

    @server.tool()
    def server_command(command: str) -> str:
        """Run a command on the running test server (no leading slash), e.g. 'give @a mymod:ruby 64'."""
        try:
            with RconClient("127.0.0.1", settings.rcon_port, settings.rcon_password, timeout=5) as rcon:
                return rcon.command(command.lstrip("/")) or "(no reply)"
        except OSError as exc:
            raise ToolError("The test server is not running (start it in the studio).") from exc

    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Minecraft Mod Studio MCP server")
    parser.add_argument("--project", required=True, help="the mod project folder (holds modstudio.json)")
    args = parser.parse_args()
    create_server(Path(args.project)).run("stdio")


if __name__ == "__main__":
    main()
