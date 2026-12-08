"""MCP server: lets Claude (or another AI client) work on Mod Studio projects.

Run it with ``python -m modstudio.mcp_server`` (Claude can then list, open and create
projects) or ``python -m modstudio.mcp_server --project <folder>`` (starts with that
project open). The studio's AI > Connect dialog shows the exact config to paste into
Claude Desktop or Claude Code.

Tools read and change only the open project folder: its elements, source files, build,
logs and (when the test server runs) server commands.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from modstudio.core import bbmodel, crash, jdk, launcher, version_resolver
from modstudio.core.elements import (
    CREATIVE_TABS, RARITIES, RECIPE_TYPES, SOUNDS, TOOL_LEVELS, TOOLS, BlockElement, ElementError, ItemElement,
    RecipeElement, from_json,
)
from modstudio.core import code_content
from modstudio.core.code_content import BlockEntityElement
from modstudio.core.designers import FIELD_TYPES, NODE_SPECS, TRIGGERS
from modstudio.core.rcon import RconClient
from modstudio.core.settings import Settings
from modstudio.core.versions import (
    KNOWN_RELEASES, LOADER_LABELS, LOADERS, OLDEST_SUPPORTED, loader_supports, required_java,
)
from modstudio.core.workspace import PROJECT_FILE, Project, Workspace

LOG_DIR = ".modstudio/logs"
EDITABLE_ROOTS = ("src", "elements", "build.gradle", "gradle.properties", "settings.gradle")
MAX_READ = 200_000


def _safe_path(root: Path, relative: str) -> Path:
    path = (root / relative).resolve()
    if root.resolve() not in path.parents and path != root.resolve():
        raise ToolError("Path must stay inside the project folder.")
    return path


def create_server(project_root: Path | None = None) -> MCPServer:
    settings = Settings.load()
    state: dict = {"workspace": None}

    def _ws() -> Workspace:
        if state["workspace"] is None:
            raise ToolError("No project is open. Call list_projects, then open_project, or create_project.")
        workspace = state["workspace"]
        # The studio window may have changed the project file (e.g. creative tabs): read it again.
        try:
            stamp = (workspace.root / PROJECT_FILE).stat().st_mtime_ns
        except OSError:
            stamp = None
        if stamp != state.get("stamp"):
            if state.get("stamp") is not None and stamp is not None:
                workspace = state["workspace"] = Workspace.open(workspace.root)
            state["stamp"] = stamp
        return workspace

    def _open(folder: Path) -> Workspace:
        folder = folder.expanduser().resolve()
        if not (folder / PROJECT_FILE).exists():
            raise ToolError(f"{folder} is not a Mod Studio project (it has no {PROJECT_FILE}).")
        state["workspace"] = Workspace.open(folder)
        state["stamp"] = None
        settings.add_recent(folder)
        settings.save()
        return state["workspace"]

    if project_root is not None:
        state["workspace"] = Workspace.open(project_root.resolve())

    server = MCPServer(
        name="minecraft-mod-studio",
        instructions=(
            "Tools for Minecraft Mod Studio. Call project_info first: if no project is open, use list_projects and "
            "open_project, or create_project for a new mod. Items and blocks are JSON elements: use save_item / "
            "save_block rather than editing generated Java. Write custom Java only between protected-region "
            "markers. Hand-written classes: give save_block / save_item a java_class (constructor taking the "
            "Properties), or set 'custom = new MyBlock(...)' in ModContent's create-<name> protected region; the "
            "studio then registers your object under the element's name. Block entities: save_block_entity. "
            "Items and blocks your own code registers show up in list_elements as made_in_code; put them in "
            "creative tabs with set_code_tab. Names for things made in code go in set_lang_names "
            "(elements/lang/<language>.json), never in the generated lang files. The studio never removes or "
            "overwrites a file someone wrote or changed by hand. After changes call build, then "
            "read_log('build') if it fails."
        ),
    )

    @server.tool()
    def list_projects() -> list[dict]:
        """Mod Studio projects on this computer: the recently opened ones and those in the projects folder."""
        found: dict[str, dict] = {}
        folders = [Path(p) for p in settings.recent_projects]
        default_root = Path(settings.default_workspace_root).expanduser()
        if default_root.is_dir():
            folders += sorted(p for p in default_root.iterdir() if p.is_dir())
        for folder in folders:
            key = str(folder.resolve())
            if key in found or not (folder / PROJECT_FILE).exists():
                continue
            try:
                p = Workspace.open(folder).project
            except (OSError, ValueError, TypeError):
                continue
            found[key] = {"folder": key, "name": p.name, "mod_id": p.mod_id, "mc_version": p.mc_version,
                          "loader": p.loader}
        return list(found.values())

    @server.tool()
    def open_project(folder: str) -> str:
        """Open a project by its folder (from list_projects); every other tool then works on it."""
        p = _open(Path(folder)).project
        return f"Opened {p.name} ({p.mod_id}, {LOADER_LABELS.get(p.loader, p.loader)} {p.mc_version})."

    @server.tool(description=(
        "Create a new mod project and open it. mod_id: lowercase_with_underscores (2-64 characters). "
        f"loader: {', '.join(LOADERS)}. mc_version: a release such as {', '.join(KNOWN_RELEASES[-4:])} or 1.20.1 "
        f"(oldest {OLDEST_SUPPORTED}). The folder defaults to <projects folder>/<mod_id>. Looks up loader "
        "versions online and downloads Gradle, so it can take a minute. accept_eula: only true if the user "
        "agreed to the Minecraft EULA (https://aka.ms/MinecraftEULA), which the test server needs."))
    def create_project(name: str, mod_id: str, mc_version: str = "1.21.1", loader: str = "fabric",
                       package: str = "", author: str = "", description: str = "", folder: str = "",
                       accept_eula: bool = False) -> str:
        if loader not in LOADERS:
            raise ToolError(f"loader must be one of {', '.join(LOADERS)}.")
        if not loader_supports(loader, mc_version):
            raise ToolError(f"The studio cannot make {LOADER_LABELS.get(loader, loader)} mods for Minecraft "
                            f"{mc_version}.")
        project = Project(mod_id=mod_id, name=name, package=package or f"com.example.{mod_id}",
                          mc_version=mc_version, loader=loader, authors=[author] if author else [],
                          description=description)
        problems = project.validate()
        if problems:
            raise ToolError(" ".join(problems))
        target = (Path(folder) if folder else Path(settings.default_workspace_root) / mod_id).expanduser()
        if target.exists() and any(target.iterdir()):
            raise ToolError(f"{target} already has files in it. Pick another mod_id or folder.")
        errors = version_resolver.ensure_versions(mc_version, loader)
        if errors:
            raise ToolError("Could not look up loader versions online: " + "; ".join(errors.values()))
        existed = target.exists()
        try:
            workspace = Workspace.create(target, project, settings, accept_eula=accept_eula)
        except Exception as exc:  # noqa: BLE001 - leave nothing half made, then report it
            if not existed:
                shutil.rmtree(target, ignore_errors=True)
            raise ToolError(f"Could not create the project: {exc}") from exc
        _open(workspace.root)
        return f"Created and opened {name} in {workspace.root}. Call build to check it compiles."

    def regenerate() -> str:
        try:
            report = _ws().regenerate(settings)
        except ElementError as exc:
            raise ToolError(f"Saved, but the files could not be generated: {exc}") from exc
        text = (f"Regenerated: {len(report.written)} written, {len(report.unchanged)} unchanged, "
                f"{len(report.removed)} removed.")
        if report.kept:
            kept = sorted({p.relative_to(_ws().root).as_posix() for p in report.kept})
            text += (" Left alone because they were written or changed by hand (delete one to let the studio "
                     "write it again): " + ", ".join(kept[:20]) + (" ..." if len(kept) > 20 else "") + ".")
        return text

    def _existing(name: str):
        store = _ws().element_store
        if not store.path_for(name).exists():
            return None
        try:
            return store.load(name)
        except (ElementError, ValueError, TypeError):
            return None

    def _save(element) -> None:
        if _ws().project.imported:
            raise ToolError("This is an imported mod: the studio's content editors only work in projects made in "
                            "the studio. Edit the mod's source files with write_file instead.")
        store = _ws().element_store
        try:
            store.save(element, old_name=element.name if store.path_for(element.name).exists() else None)
        except ElementError as exc:
            raise ToolError(str(exc)) from exc

    @server.tool()
    def project_info() -> dict:
        """Mod id, name, package, Minecraft version, loader, Java version and folder of the open project."""
        if state["workspace"] is None:
            return {"open": False, "hint": "No project is open: call list_projects and open_project, "
                                           "or create_project."}
        p = _ws().project
        return {"mod_id": p.mod_id, "name": p.name, "package": p.package, "mc_version": p.mc_version,
                "loader": p.loader, "java": required_java(p.mc_version), "imported": p.imported,
                "version": p.version, "folder": str(_ws().root), "main_class": f"{p.package}.{p.main_class}"}

    def _code_entries() -> list:
        ws = _ws()
        names = {e.name for e in ws.element_store.load_all()}
        return code_content.scan_code_entries(ws.root, ws.project.mod_id, names)

    @server.tool()
    def list_elements() -> list[dict]:
        """Every element in the mod as the studio stores it (elements/*.json), then the items and blocks the mod's
        own code adds (made_in_code: true, read-only; creative_tab is the one set with set_code_tab)."""
        ws = _ws()
        result = [e.to_json() for e in ws.element_store.load_all()]
        for thing in _code_entries():
            result.append({"type": thing.type, "name": thing.name, "display_name": thing.display_name,
                           "made_in_code": True, "creative_tab": ws.project.code_tabs.get(thing.name, ""),
                           "files": [p.relative_to(ws.root).as_posix() for p in thing.files
                                     if ws.root in p.parents]})
        return result

    @server.tool(description=(
        "Put an item or block made in your own code (not in the studio) into a creative tab, or take it out with "
        f"creative_tab ''. Tabs: {', '.join(CREATIVE_TABS)}. The studio looks the item up by name when the tab "
        "is built, so it must be registered by then."))
    def set_code_tab(name: str, creative_tab: str) -> str:
        ws = _ws()
        if creative_tab and creative_tab not in CREATIVE_TABS:
            raise ToolError(f"creative_tab must be one of {', '.join(CREATIVE_TABS)} (or '' to remove).")
        if not code_content.NAME_RE.match(name):
            raise ToolError("name is the item's registry name, e.g. network_wrench.")
        if ws.element_store.path_for(name).exists():
            raise ToolError(f"{name} is made in the studio: use save_item / save_block to change its tab.")
        if creative_tab:
            ws.project.code_tabs[name] = creative_tab
        else:
            ws.project.code_tabs.pop(name, None)
        ws.save()
        return f"{name}: {'tab ' + creative_tab if creative_tab else 'no tab'}. {regenerate()}"

    @server.tool(description=(
        "Add or change names in the mod's language files that the studio keeps (elements/lang/<language>.json), "
        "e.g. {'block.<mod_id>.cd_console': 'C&D Console'}. They are merged into the generated lang file and win "
        "over the studio's own names. An empty text removes a name."))
    def set_lang_names(names: dict[str, str], language: str = "en_us") -> str:
        ws = _ws()
        if not code_content.PATH_RE.match(language):
            raise ToolError("language is a Minecraft language code such as en_us or de_de.")
        values = code_content.read_overlay(ws.elements_dir, language)
        for key, text in names.items():
            if text.strip():
                values[key] = text
            else:
                values.pop(key, None)
        code_content.write_overlay(ws.elements_dir, language, values)
        return f"{len(values)} hand-written names in elements/lang/{language}.json. {regenerate()}"

    @server.tool(description=(
        "Create or update a block entity type and regenerate. java_class: your BlockEntity class with a "
        "(BlockPos, BlockState) constructor, as 'CableBlockEntity' (mod package), '.core.CableBlockEntity' or a full "
        "name. blocks: this mod's block names that carry it (studio blocks or ones registered in your code). "
        "registry_name: the id, if it should differ from name. The type is ModContent.<NAME> (on Fabric set "
        "after your on-initialize code runs; on NeoForge/Forge a DeferredHolder/RegistryObject: call .get())."))
    def save_block_entity(name: str, java_class: str, blocks: list[str], registry_name: str = "",
                          display_name: str = "") -> str:
        element = BlockEntityElement(name, display_name, java_class=java_class, blocks=list(blocks),
                                     registry_name=registry_name)
        old = _existing(name)
        if old is not None and old.type != "block_entity":
            raise ToolError(f"{name!r} is already a {old.type}; pick another name.")
        _save(element)
        return f"Saved block entity {_ws().project.mod_id}:{element.registry_id}. {regenerate()}"

    @server.tool(description=(
        "Create or update an item and regenerate the mod's code. name is the registry path "
        f"(lowercase_with_underscores). creative_tab: one of {', '.join(CREATIVE_TABS)}. "
        f"rarity: one of {', '.join(RARITIES)}. stack_size 1-99. java_class: optional Item subclass of yours "
        "('NetworkWrenchItem' in the mod package, '.core.NetworkWrenchItem', or a full name) with a constructor "
        "taking Item.Properties; for other constructors leave it empty and set custom in ModContent's "
        "create-<name> protected region."))
    def save_item(name: str, display_name: str, creative_tab: str = "mod", stack_size: int = 64,
                  rarity: str = "common", fire_resistant: bool = False, java_class: str = "") -> str:
        old = _existing(name)
        base = old.to_json() if old is not None and old.type == "item" else {}
        element = ItemElement(**{**{k: v for k, v in base.items() if k != "type"}, "name": name,
                                 "display_name": display_name, "creative_tab": creative_tab,
                                 "stack_size": stack_size, "rarity": rarity, "fire_resistant": fire_resistant,
                                 "java_class": java_class})
        _save(element)
        return f"Saved item {_ws().project.mod_id}:{name}. {regenerate()} New items need a game restart."

    @server.tool(description=(
        "Create or update a block (with its block item) and regenerate the mod's code. drops: self, item (drop_item with drop_min-drop_max, optional fortune and silk_touch) or nothing. "
        f"sound: {', '.join(SOUNDS)}. tool: {', '.join(TOOLS)}. tool_level: {', '.join(TOOL_LEVELS)}. "
        f"creative_tab: {', '.join(CREATIVE_TABS)}. Stone is hardness 1.5, resistance 6. light_level 0-15. "
        "java_class: optional Block subclass of yours ('CableBlock' in the mod package, '.core.CableBlock', or a "
        "full name) with a constructor taking BlockBehaviour.Properties; for other constructors leave it empty "
        "and set custom in ModContent's create-<name> protected region. The studio registers it (and its "
        "BlockItem) under name, so do not register it again in your code."))
    def save_block(name: str, display_name: str, creative_tab: str = "mod", hardness: float = 1.5,
                   resistance: float = 6.0, sound: str = "stone", tool: str = "pickaxe", tool_level: str = "any",
                   requires_tool: bool = True, light_level: int = 0, drops: str = "self", drop_item: str = "",
                   drop_min: int = 1, drop_max: int = 1, fortune: bool = False, silk_touch: bool = True,
                   java_class: str = "") -> str:
        old = _existing(name)
        element = BlockElement(name, display_name, creative_tab, hardness=hardness, resistance=resistance,
                               sound=sound, tool=tool, tool_level=tool_level, requires_tool=requires_tool,
                               light_level=light_level, drops=drops, drop_item=drop_item, drop_min=drop_min,
                               drop_max=drop_max, fortune=fortune, silk_touch=silk_touch,
                               model_source=getattr(old, "model_source", ""), java_class=java_class)
        _save(element)
        return f"Saved block {_ws().project.mod_id}:{name}. {regenerate()} New blocks need a game restart."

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
        return f"Saved recipe {_ws().project.mod_id}:{name}. {regenerate()} Run /reload on a running server."

    @server.tool(description=(
        "Give an item or block a custom 3D shape from a Blockbench .bbmodel (embedded textures) or an exported "
        "Java model .json, given as an absolute path, and regenerate."))
    def import_model(name: str, model_path: str) -> str:
        element = _existing(name)
        if element is None or element.type not in ("item", "block"):
            raise ToolError(f"No item or block named {name!r}.")
        try:
            bbmodel.import_model(Path(model_path), name, _ws().element_store.dir)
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
        "close|command|screen, value}]), 'packet' (direction to_server|to_client, 1-6 fields [{name, type: "
        + "|".join(FIELD_TYPES) + "}]; nbt carries any data as a CompoundTag; the receiver is the protected region "
        "receive-<name> in ModNetwork, or in client/ModClient for to_client packets on Fabric; send with "
        "ModNetwork.send(player, payload) / ModClient.send(payload)), 'block_entity' (java_class, blocks, "
        "registry_name), 'mixin' (target_class, method, returns, at HEAD|RETURN|TAIL, "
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
        """Delete an element by name and regenerate. Only files the studio made for it are removed: files someone
        wrote or edited by hand stay."""
        if not _ws().element_store.path_for(name).exists():
            raise ToolError(f"There is no element named {name!r} (things made in code are not elements).")
        _ws().element_store.delete(name)
        return f"Deleted {name}. {regenerate()}"

    @server.tool()
    def regenerate_files() -> str:
        """Re-render the project's generated files from its templates and elements (protected regions are kept)."""
        return regenerate()

    @server.tool()
    def list_files(folder: str = "src") -> list[str]:
        """Files under a project folder (relative paths), e.g. 'src' or 'elements'."""
        base = _safe_path(_ws().root, folder)
        return sorted(str(p.relative_to(_ws().root)) for p in base.rglob("*") if p.is_file())[:2000]

    @server.tool()
    def read_file(path: str) -> str:
        """Read a text file in the project (relative path)."""
        return _safe_path(_ws().root, path).read_text(encoding="utf-8", errors="replace")[:MAX_READ]

    @server.tool()
    def write_file(path: str, content: str) -> str:
        """Write a text file under src/, elements/ or the Gradle files. Generated files keep only text inside
        protected regions when the studio regenerates them."""
        target = _safe_path(_ws().root, path)
        relative = target.relative_to(_ws().root).as_posix()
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
            _major, java_home = jdk.ensure_java(settings, _ws().project.mc_version,
                                                imported=_ws().project.imported)
        except Exception as exc:  # noqa: BLE001 - e.g. Java could not be downloaded
            raise ToolError(str(exc)) from exc
        argv = launcher.gradle_command(_ws().root, tasks.split(), settings, debug=False)
        env = {**os.environ, "JAVA_HOME": str(java_home), "TERM": "dumb"}
        result = subprocess.run(argv, cwd=_ws().root, env=env, capture_output=True, text=True, timeout=3600)
        output = result.stdout + result.stderr
        log = _ws().root / LOG_DIR / "build.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(output, encoding="utf-8")
        tail = "\n".join(output.splitlines()[-120:])
        return f"{'BUILD OK' if result.returncode == 0 else f'BUILD FAILED (exit {result.returncode})'}\n{tail}"

    @server.tool()
    def read_log(instance: str = "build", lines: int = 200) -> str:
        """Last lines of a console log: build, client1, client2 or server (written by the studio while it runs)."""
        if instance not in ("build", "client1", "client2", "server"):
            raise ToolError("instance must be build, client1, client2 or server")
        path = _ws().root / LOG_DIR / f"{instance}.log"
        if not path.exists():
            return f"No {instance} log yet. Run it from the studio first."
        return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-max(1, lines):])

    @server.tool()
    def explain_crash(instance: str = "client1") -> str:
        """The newest crash for an instance (client1, client2, server or build), with the studio's own diagnosis
        and an excerpt to read."""
        log = _ws().root / LOG_DIR / f"{instance}.log"
        console = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
        report = crash.load_crash(_ws().root, instance, console)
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
    parser.add_argument("--project", help="a mod project folder to open at start (holds modstudio.json)")
    args = parser.parse_args()
    create_server(Path(args.project) if args.project else None).run("stdio")


if __name__ == "__main__":
    main()
