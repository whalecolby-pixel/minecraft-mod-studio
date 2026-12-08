import hashlib
import json

import httpx
import pytest

from modstudio.core import crash, mod_sources
from modstudio.core.loadout import Loadout


# ------------------------------------------------------------------ crash
def test_crash_patterns(tmp_path):
    report = crash.analyze(crash.CrashReport("x", (
        "Description: Initializing game\n"
        "java.lang.NoSuchMethodError: 'void net.minecraft.Foo.bar()'\n"
        "Mod sodium requires any version of fabric-renderer-api-v1, which is missing!\n")))
    titles = [f.title for f in report.findings]
    assert any("missing method" in t for t in titles)
    assert any("fabric-renderer-api-v1" in t for t in titles)


def test_latest_crash_file_and_console(tmp_path):
    reports = tmp_path / "run/client1/crash-reports"
    reports.mkdir(parents=True)
    (reports / "crash-1.txt").write_text("Description: boom\njava.lang.OutOfMemoryError\n")
    loaded = crash.load_crash(tmp_path, "client1")
    assert loaded and "Out of memory" in loaded.summary
    assert crash.load_crash(tmp_path, "server", "all fine") is None
    console = crash.load_crash(tmp_path, "build", "Main.java:12: error: ';' expected\nFAILED")
    assert console and "Main.java line 12" in console.summary


# ---------------------------------------------------------------- loadout
def test_loadout_sync(tmp_path):
    jar = tmp_path / "sodium.jar"
    jar.write_bytes(b"PK client")
    other = tmp_path / "lib.jar"
    other.write_bytes(b"PK lib")
    loadout = Loadout(tmp_path / "ws")
    loadout.add_jar(jar, title="Sodium", server_side="unsupported")
    loadout.add_jar(other, title="Lib")
    hand = tmp_path / "ws/run/server/mods/handmade.jar"
    hand.parent.mkdir(parents=True)
    hand.write_bytes(b"PK")
    assert loadout.sync("server") == ["lib.jar"]
    assert loadout.sync("client1") == ["lib.jar", "sodium.jar"]
    loadout.set_enabled("lib.jar", "server", False)
    assert Loadout(tmp_path / "ws").sync("server") == []
    assert not (tmp_path / "ws/run/server/mods/lib.jar").exists()
    assert hand.exists()  # not ours, left alone


# ------------------------------------------------------------ mod sources
def _modrinth_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/v2/search":
        facets = json.loads(request.url.params["facets"])
        assert ["versions:26.1.2"] in facets
        return httpx.Response(200, json={"hits": [{"project_id": "AAA", "slug": "a", "title": "Mod A",
                                                   "description": "d", "downloads": 5}]})
    if path == "/v2/project/AAA/version":
        return httpx.Response(200, json=[{"version_number": "1.0", "files": [
            {"filename": "a.jar", "url": "https://cdn/a.jar", "primary": True,
             "hashes": {"sha1": hashlib.sha1(b"jar-a").hexdigest()}}],
            "dependencies": [{"project_id": "BBB", "dependency_type": "required"},
                             {"project_id": "P7dR8mSH", "dependency_type": "required"}]}])
    if path == "/v2/project/BBB/version":
        return httpx.Response(200, json=[{"version_number": "2.0", "files": [
            {"filename": "b.jar", "url": "https://cdn/b.jar", "primary": True, "hashes": {}}], "dependencies": []}])
    if path.startswith("/v2/project/"):
        return httpx.Response(200, json={"title": path.rsplit("/", 1)[-1], "client_side": "required",
                                         "server_side": "optional"})
    return httpx.Response(404)


def test_modrinth_search_and_dependencies(tmp_path):
    client = httpx.Client(transport=httpx.MockTransport(_modrinth_handler))
    source = mod_sources.Modrinth(client)
    hits = source.search("", "26.1.2", "fabric")
    assert hits[0].title == "Mod A"
    files = mod_sources.resolve_with_dependencies(source, "AAA", "26.1.2", "fabric",
                                                  skip=mod_sources.MODRINTH_BUILTIN["fabric"])
    assert [f.filename for f in files] == ["b.jar", "a.jar"]  # dependency first, Fabric API skipped

    cdn = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"jar-a")))
    assert mod_sources.download(files[1], tmp_path, cdn).read_bytes() == b"jar-a"
    bad = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"tampered")))
    with pytest.raises(mod_sources.ModSourceError):
        mod_sources.download(files[1], tmp_path / "x", bad)


def test_curseforge_needs_key():
    with pytest.raises(mod_sources.ModSourceError):
        mod_sources.CurseForge("")


def test_mcp_server_tools(tmp_path):
    import asyncio

    from modstudio.core.settings import Settings
    from modstudio.core.workspace import Project, Workspace
    from modstudio.mcp_server import create_server

    root = tmp_path / "demo"
    Workspace.create(root, Project("demo", "Demo", "com.example.demo", "26.1.2", "neoforge"), Settings(),
                     install_wrapper=False)
    server = create_server(root)

    async def run():
        names = [t.name for t in await server.list_tools()]
        assert {"save_item", "save_block", "build", "read_log", "explain_crash"} <= set(names)
        await server.call_tool("save_block", {"name": "ruby_ore", "display_name": "Ruby Ore", "tool_level": "iron"})
        result = await server.call_tool("list_elements", {})
        assert "ruby_ore" in str(result)
        await server.call_tool("save_recipe", {"name": "ore_smelt", "recipe_type": "smelting",
                                               "ingredients": ["ruby_ore"], "result": "minecraft:diamond"})
        await server.call_tool("save_element", {"element": {
            "type": "event", "name": "greet", "trigger": "player_joined",
            "nodes": [{"id": "s", "kind": "trigger"}, {"id": "m", "kind": "message", "params": {"text": "Hi"}}],
            "links": [["s", "next", "m"]]}})
        with pytest.raises(Exception, match="already a block"):
            await server.call_tool("save_element", {"element": {"type": "ore", "name": "ruby_ore", "block": "x"}})
        with pytest.raises(Exception, match="exactly one ingredient"):
            await server.call_tool("save_recipe", {"name": "bad", "recipe_type": "smelting", "result": "x"})
        with pytest.raises(Exception, match="inside the project"):
            await server.call_tool("write_file", {"path": "../outside.txt", "content": "x"})

    asyncio.run(run())
    assert (root / "elements/ruby_ore.json").exists()
    assert (root / "src/main/resources/data/demo/recipe/ore_smelt.json").exists()
    assert 'tellraw @s \\"Hi\\"' in (root / "src/main/java/com/example/demo/ModEvents.java").read_text()


def test_mcp_server_projects(tmp_path, monkeypatch):
    """Without --project, Claude can list, open and create projects."""
    import asyncio

    from modstudio.core import version_resolver
    from modstudio.core.settings import Settings
    from modstudio.core.workspace import Project, Workspace
    from modstudio.mcp_server import create_server

    settings = Settings()
    settings.default_workspace_root = str(tmp_path / "projects")
    settings.save()
    existing = tmp_path / "projects" / "gems"
    Workspace.create(existing, Project("gems", "Gems", "com.example.gems", "1.21.1", "fabric"), Settings(),
                     install_wrapper=False)
    monkeypatch.setattr(version_resolver, "ensure_versions", lambda mc, loader: {})
    monkeypatch.setattr("modstudio.core.gradle_wrapper.install_wrapper", lambda *a, **k: None)
    server = create_server()

    async def run():
        info = await server.call_tool("project_info", {})
        assert "open_project" in str(info)
        with pytest.raises(Exception, match="No project is open"):
            await server.call_tool("list_elements", {})
        listed = str(await server.call_tool("list_projects", {}))
        assert "gems" in listed and "1.21.1" in listed
        await server.call_tool("open_project", {"folder": str(existing)})
        await server.call_tool("save_item", {"name": "ruby", "display_name": "Ruby"})
        assert (existing / "elements/ruby.json").exists()
        with pytest.raises(Exception, match="not a Mod Studio project"):
            await server.call_tool("open_project", {"folder": str(tmp_path)})
        with pytest.raises(Exception, match="cannot make"):
            await server.call_tool("create_project", {"name": "Old", "mod_id": "old", "mc_version": "1.19.2"})
        created = str(await server.call_tool("create_project", {"name": "Space Mod", "mod_id": "space_mod",
                                                                 "mc_version": "1.21.1", "loader": "neoforge"}))
        assert "Created and opened" in created
        info = str(await server.call_tool("project_info", {}))
        assert "space_mod" in info and "com.example.space_mod" in info
        with pytest.raises(Exception, match="already has files"):
            await server.call_tool("create_project", {"name": "Gems", "mod_id": "gems"})

    asyncio.run(run())
    assert (tmp_path / "projects/space_mod/modstudio.json").exists()
    assert str((tmp_path / "projects/space_mod").resolve()) in Settings.load().recent_projects[0]


def test_m5_dialogs_open(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from modstudio.core.settings import Settings
    from modstudio.core.workspace import Project, Workspace
    from modstudio.ui.ai_dialogs import ConnectAiDialog, CrashDialog, mcp_config
    from modstudio.ui.mods_dialog import ModsDialog

    QApplication.instance() or QApplication([])
    root = tmp_path / "demo"
    ws = Workspace.create(root, Project("demo", "Demo", "com.example.demo", "26.1.2", "fabric"), Settings(),
                          install_wrapper=False)
    ModsDialog(ws, Settings()).close()
    dialog = CrashDialog(ws, Settings(), {"build": "Foo.java:3: error: oops\nFAILED"}, "build")
    assert any("Foo.java" in f.title for f in dialog.report.findings)
    ConnectAiDialog(ws).close()
    assert mcp_config(root)["mcpServers"]["minecraft-mod-studio"]["args"][-1] == str(root)
    monkeypatch.setattr("sys.executable", r"C:\Studio\.venv\Scripts\pythonw.exe")
    assert mcp_config(root)["mcpServers"]["minecraft-mod-studio"]["command"].endswith("python.exe")
    assert not mcp_config(root)["mcpServers"]["minecraft-mod-studio"]["command"].endswith("pythonw.exe")
