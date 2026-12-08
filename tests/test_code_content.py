"""Hand-written code in studio projects: own classes, block entities, code-only entries, lang, safe deletes."""

import json

import pytest

from modstudio.core import versions
from modstudio.core.code_content import BlockEntityElement, scan_code_entries
from modstudio.core.elements import BlockElement, ElementError, ItemElement, resolve_class
from modstudio.core.settings import Settings
from modstudio.core.workspace import Project, Workspace, unsupported_kinds

COMBOS = [(mc, loader) for mc in versions.minecraft_versions() for loader in versions.loaders_for(mc)]
FAKE = {"fabric_api": "0.0.0+test", "neoforge": "0.0.0", "forge": "0.0-0.0.0", "loader": "0.18.4"}
PKG = "com.example.aegis"


def make(tmp_path, mc="1.20.1", loader="fabric") -> Workspace:
    project = Project("aegis", "Aegis", PKG, mc, loader)
    if not versions.is_ready(mc, loader):
        project.loader_versions = {k: FAKE[k] for k in versions.get_loader_versions(mc, loader).missing}
    return Workspace.create(tmp_path / "aegis", project, Settings(), install_wrapper=False)


def content(ws: Workspace) -> str:
    return (ws.root / "src/main/java/com/example/aegis/ModContent.java").read_text()


def test_resolve_class():
    assert resolve_class("CableBlock", PKG) == f"{PKG}.CableBlock"
    assert resolve_class(".core.CableBlock", PKG) == f"{PKG}.core.CableBlock"
    assert resolve_class("net.other.Thing", PKG) == "net.other.Thing"
    assert resolve_class("", PKG) == ""
    assert BlockElement("x", "X", java_class="not valid!").validate()
    assert ItemElement("x", "X", java_class=".core.A", item_kind="sword").validate()


@pytest.mark.parametrize("mc,loader", COMBOS)
def test_own_classes_and_block_entities_render(tmp_path, mc, loader):
    ws = make(tmp_path, mc, loader)
    store = ws.element_store
    store.save(BlockElement("cable", "Cable", java_class=".core.CableBlock", creative_tab="functional_blocks"))
    store.save(BlockElement("plain_block", "Plain"))
    store.save(ItemElement("wrench", "Wrench", java_class=".core.WrenchItem"))
    store.save(ItemElement("blade", "Blade", item_kind="sword"))
    supports_be = "block_entity" not in unsupported_kinds(ws.project) and loader != "forge" or (
        loader == "forge" and mc == "1.20.1")
    if supports_be:
        store.save(BlockEntityElement("cable_entity", "", java_class=".core.CableBlockEntity",
                                      blocks=["cable", "radar"], registry_name="aegis_cable"))
    ws.project.code_tabs = {"network_wrench": "tools_and_utilities", "radar": "mod"}
    ws.save()
    ws.regenerate(Settings())
    text = content(ws)
    assert f"{PKG}.core.CableBlock" in text and "create_cable(" in text
    assert 'id="create-cable"' in text and 'id="create-wrench"' in text
    assert f"new {PKG}.core.WrenchItem(properties)" in text
    assert "new Block(properties)" in text
    assert 'codeItem("network_wrench")' in text and 'codeItem("radar")' in text
    if supports_be:
        assert "CABLE_ENTITY" in text and '"aegis_cable"' in text and 'codeBlock("radar")' in text
        assert f"{PKG}.core.CableBlockEntity::new" in text
    # The region keeps your own constructor call.
    path = ws.root / "src/main/java/com/example/aegis/ModContent.java"
    path.write_text(text.replace('// <protected-region id="create-cable">\n',
                                 '// <protected-region id="create-cable">\n'
                                 '        custom = new com.example.aegis.core.CableBlock(1, properties);\n'))
    ws.regenerate(Settings())
    assert "new com.example.aegis.core.CableBlock(1, properties);" in content(ws)


def test_fabric_main_class_registers_block_entities_after_own_code(tmp_path):
    ws = make(tmp_path)
    main = (ws.root / "src/main/java/com/example/aegis/AegisMod.java").read_text()
    assert main.index('id="on-initialize"') < main.index("ModContent.registerBlockEntities();")


def test_block_entity_needs_class_and_blocks():
    problems = " ".join(BlockEntityElement("be", "").validate())
    assert "Java class" in problems and "block" in problems
    assert BlockEntityElement("be", "", java_class="X", blocks=["minecraft:stone"]).validate()


def test_block_entity_ids_must_differ(tmp_path):
    ws = make(tmp_path)
    ws.element_store.save(BlockEntityElement("a", "", java_class="A", blocks=["x"], registry_name="same"))
    ws.element_store.save(BlockEntityElement("b", "", java_class="B", blocks=["x"], registry_name="same"))
    with pytest.raises(ElementError):
        ws.regenerate(Settings())


# ------------------------------------------------------------------ lang
def test_hand_written_lang_names_survive(tmp_path):
    ws = make(tmp_path)
    ws.element_store.save(ItemElement("ruby", "Ruby"))
    ws.regenerate(Settings())
    lang = ws.root / "src/main/resources/assets/aegis/lang/en_us.json"
    data = json.loads(lang.read_text())
    data["block.aegis.cd_console"] = "C&D Console"
    lang.write_text(json.dumps(data))
    ws.element_store.save(ItemElement("sapphire", "Sapphire"))
    ws.regenerate(Settings())
    data = json.loads(lang.read_text())
    assert data["block.aegis.cd_console"] == "C&D Console" and data["item.aegis.sapphire"] == "Sapphire"
    overlay = json.loads((ws.elements_dir / "lang/en_us.json").read_text())
    assert overlay == {"block.aegis.cd_console": "C&D Console"}
    # Deleting an element removes its studio name, never the hand-written one.
    ws.element_store.delete("ruby")
    ws.regenerate(Settings())
    data = json.loads(lang.read_text())
    assert "item.aegis.ruby" not in data and "block.aegis.cd_console" in data


def test_overlay_wins_and_other_languages(tmp_path):
    ws = make(tmp_path)
    ws.element_store.save(ItemElement("ruby", "Ruby"))
    (ws.elements_dir / "lang").mkdir()
    (ws.elements_dir / "lang/en_us.json").write_text(json.dumps({"item.aegis.ruby": "Shiny Ruby"}))
    (ws.elements_dir / "lang/de_de.json").write_text(json.dumps({"item.aegis.ruby": "Rubin"}))
    ws.regenerate(Settings())
    lang = ws.root / "src/main/resources/assets/aegis/lang"
    assert json.loads((lang / "en_us.json").read_text())["item.aegis.ruby"] == "Shiny Ruby"
    assert json.loads((lang / "de_de.json").read_text()) == {"item.aegis.ruby": "Rubin"}


# ------------------------------------------------------------------ deletes
def test_delete_keeps_hand_written_and_hand_edited_files(tmp_path):
    ws = make(tmp_path)
    store = ws.element_store
    store.save(BlockElement("cable_white", "White Cable"))
    store.save(BlockElement("cable_gray", "Gray Cable"))
    ws.regenerate(Settings())
    assets = ws.root / "src/main/resources/assets/aegis"
    edited = assets / "blockstates/cable_white.json"
    edited.write_text('{"multipart": []}\n')
    # Regeneration leaves a hand-edited element file alone...
    report = ws.regenerate(Settings())
    assert edited.read_text() == '{"multipart": []}\n' and edited in report.kept
    # ...and deleting the element does not remove it; untouched files go.
    store.delete("cable_white")
    store.delete("cable_gray")
    report = ws.regenerate(Settings())
    assert edited.exists()
    assert not (assets / "blockstates/cable_gray.json").exists()
    assert not (assets / "models/block/cable_white.json").exists()


def test_new_element_never_overwrites_hand_written_file(tmp_path):
    ws = make(tmp_path)
    assets = ws.root / "src/main/resources/assets/aegis"
    hand = assets / "models/block/radar.json"
    hand.parent.mkdir(parents=True, exist_ok=True)
    hand.write_text('{"parent": "block/cube_all"}\n')
    ws.element_store.save(BlockElement("radar", "Radar"))
    report = ws.regenerate(Settings())
    assert hand.read_text() == '{"parent": "block/cube_all"}\n' and hand in report.kept
    ws.element_store.delete("radar")
    ws.regenerate(Settings())
    assert hand.exists()


def test_old_list_manifest_still_works(tmp_path):
    ws = make(tmp_path)
    ws.element_store.save(BlockElement("gone", "Gone"))
    ws.regenerate(Settings())
    manifest = ws.root / ".modstudio/generated.json"
    files = list(json.loads(manifest.read_text())["files"])
    manifest.write_text(json.dumps(files))
    ws.element_store.delete("gone")
    ws.regenerate(Settings())
    assert not (ws.root / "src/main/resources/assets/aegis/blockstates/gone.json").exists()
    assert json.loads(manifest.read_text())["version"] == 2


# ------------------------------------------------------------------ code-only entries
def test_code_entries_found(tmp_path):
    ws = make(tmp_path)
    ws.element_store.save(BlockElement("ruby_block", "Ruby Block"))
    ws.regenerate(Settings())
    assets = ws.root / "src/main/resources/assets/aegis"
    (assets / "blockstates/spy1_radar.json").write_text('{"variants": {"": {"model": "aegis:block/spy1_radar"}}}')
    (assets / "models/item/network_wrench.json").write_text('{"parent": "item/generated"}')
    overlay = ws.elements_dir / "lang/en_us.json"
    overlay.parent.mkdir()
    overlay.write_text(json.dumps({"block.aegis.spy1_radar": "SPY-1 Radar"}))
    ws.regenerate(Settings())
    found = {t.name: t for t in scan_code_entries(ws.root, "aegis", {"ruby_block"})}
    assert set(found) == {"spy1_radar", "network_wrench"}
    assert found["spy1_radar"].type == "block" and found["spy1_radar"].display_name == "SPY-1 Radar"
    assert found["network_wrench"].type == "item" and found["network_wrench"].is_code


# ------------------------------------------------------------------ packets
def test_fabric_1_20_1_packets_with_payloads(tmp_path):
    from modstudio.core.designers import PacketElement

    ws = make(tmp_path)
    assert "packet" not in unsupported_kinds(ws.project)
    ws.element_store.save(PacketElement("cd_snapshot", "", direction="to_client", fields=[
        {"name": "console", "type": "blockpos"}, {"name": "contacts", "type": "nbt"},
        {"name": "ids", "type": "int_list"}, {"name": "owner", "type": "uuid"}]))
    ws.element_store.save(PacketElement("cd_command", "", fields=[{"name": "text", "type": "string"},
                                                                  {"name": "range", "type": "double"}]))
    ws.regenerate(Settings())
    java = ws.root / "src/main/java/com/example/aegis"
    payload = (java / "CdSnapshotPayload.java").read_text()
    assert "FriendlyByteBuf" in payload and "buf.writeNbt(contacts)" in payload
    assert "buf.writeCollection(ids, FriendlyByteBuf::writeVarInt)" in payload
    assert "new CdSnapshotPayload(buf.readBlockPos(), buf.readNbt(), buf.readList(FriendlyByteBuf::readVarInt), " \
           "buf.readUUID())" in payload
    network = (java / "ModNetwork.java").read_text()
    assert "registerGlobalReceiver(CdCommandPayload.ID" in network and 'id="receive-cd_command"' in network
    assert "ServerPlayNetworking.send(player, CdSnapshotPayload.ID, buf)" in network
    client = (java / "client/ModClient.java").read_text()
    assert "registerGlobalReceiver(CdSnapshotPayload.ID" in client and "client.execute" in client
    assert 'id="receive-cd_snapshot"' in client


@pytest.mark.parametrize("mc,loader", [("1.21.1", "neoforge"), ("1.21.1", "fabric"), ("26.1.2", "fabric")])
def test_new_field_types_on_payload_versions(tmp_path, mc, loader):
    from modstudio.core.designers import PacketElement

    ws = make(tmp_path, mc, loader)
    ws.element_store.save(PacketElement("snap", "", direction="to_client", fields=[
        {"name": "contacts", "type": "nbt"}, {"name": "names", "type": "string_list"},
        {"name": "big", "type": "long"}]))
    ws.regenerate(Settings())
    payload = (ws.root / "src/main/java/com/example/aegis/SnapPayload.java").read_text()
    assert "ByteBufCodecs.COMPOUND_TAG" in payload and "ByteBufCodecs.STRING_UTF8.apply(ByteBufCodecs.list())" in payload


def test_old_neoforge_still_has_no_packets(tmp_path):
    ws = make(tmp_path, "1.20.4", "neoforge")
    assert "packet" in unsupported_kinds(ws.project)


# ------------------------------------------------------------------ connector
def test_mcp_tools_for_hand_written_code(tmp_path):
    import asyncio

    from modstudio.mcp_server import create_server

    ws = make(tmp_path)
    assets = ws.root / "src/main/resources/assets/aegis"
    (assets / "models/item").mkdir(parents=True, exist_ok=True)
    (assets / "models/item/network_wrench.json").write_text('{"parent": "item/generated"}')
    server = create_server(ws.root)

    async def run():
        await server.call_tool("save_block", {"name": "cable", "display_name": "Cable",
                                              "java_class": ".core.CableBlock"})
        await server.call_tool("save_item", {"name": "ruby", "display_name": "Ruby", "stack_size": 16})
        await server.call_tool("save_item", {"name": "ruby", "display_name": "Ruby!", "stack_size": 16})
        await server.call_tool("save_block_entity", {"name": "cable_be", "java_class": ".core.CableBlockEntity",
                                                     "blocks": ["cable"], "registry_name": "aegis_cable"})
        listed = str(await server.call_tool("list_elements", {}))
        assert "network_wrench" in listed and "made_in_code" in listed
        await server.call_tool("set_code_tab", {"name": "network_wrench", "creative_tab": "tools_and_utilities"})
        await server.call_tool("set_lang_names", {"names": {"item.aegis.network_wrench": "Network Wrench"}})
        with pytest.raises(Exception, match="no element named"):
            await server.call_tool("delete_element", {"name": "network_wrench"})

    asyncio.run(run())
    text = content(ws)
    assert "com.example.aegis.core.CableBlock CABLE" in text and 'codeItem("network_wrench")' in text
    assert "CABLE_BE" in text
    lang = json.loads((assets / "lang/en_us.json").read_text())
    assert lang["item.aegis.network_wrench"] == "Network Wrench" and lang["item.aegis.ruby"] == "Ruby!"
    assert Workspace.open(ws.root).project.code_tabs == {"network_wrench": "tools_and_utilities"}


# ------------------------------------------------------------------ studio window
def test_window_shows_code_entries_and_reloads_on_disk_changes(tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from modstudio.ui.designer_dialogs import BlockEntityDialog, CodeEntryDialog
    from modstudio.ui.element_dialog import ElementDialog
    from modstudio.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("modstudio.core.jdk.discover_jdks", lambda: [])
    ws = make(tmp_path)
    ws.element_store.save(BlockElement("cable", "Cable", java_class=".core.CableBlock"))
    ws.regenerate(Settings())
    assets = ws.root / "src/main/resources/assets/aegis"
    (assets / "blockstates/spy1_radar.json").write_text('{"variants": {}}')
    window = MainWindow()
    window.open_workspace(ws.root)
    shown = {window.elements_list.item(i).data(Qt.UserRole).name: window.elements_list.item(i).data(Qt.UserRole)
             for i in range(window.elements_list.count())}
    assert set(shown) == {"cable", "spy1_radar"} and shown["spy1_radar"].is_code

    # Something else (Claude through the connector) adds an element: the list follows.
    ws.element_store.save(ItemElement("wrench", "Wrench"))
    window._check_disk()
    assert window.elements_list.count() == 3

    dialog = ElementDialog(ws.element_store, "block", ws.element_store.load("cable"), window)
    assert dialog.java_class.text() == ".core.CableBlock" and dialog.element().java_class == ".core.CableBlock"
    be = BlockEntityDialog(ws.element_store, [("cable", "Cable"), ("spy1_radar", "SPY-1")], None, window)
    be.name.setText("radar_entity")
    be.java_class.setText(".core.RadarEntity")
    be.blocks.item(1).setCheckState(Qt.Checked)
    assert be.element().blocks == ["spy1_radar"] and not be.element().validate()
    code = CodeEntryDialog(shown["spy1_radar"], "functional_blocks", ws.root, window)
    assert code.chosen_tab == "functional_blocks"
    window.close()
    app.processEvents()
