"""Milestone 7: event graphs, screens, packets, mixins, ores."""

from __future__ import annotations

import json

import pytest

from modstudio.core.designers import EventElement, MixinElement, OreElement, PacketElement, ScreenElement
from modstudio.core.elements import BlockElement, ElementError, ItemElement
from modstudio.core.settings import Settings
from modstudio.core.workspace import Project, Workspace

PACKS = [("26.1.2", "fabric"), ("26.1.2", "neoforge"), ("26.1.2", "forge"), ("26.1.2", "quilt"),
         ("1.21.1", "fabric"), ("1.21.1", "neoforge")]


def lucky_event() -> EventElement:
    nodes = [
        {"id": "start", "kind": "trigger", "params": {}, "x": 0, "y": 0},
        {"id": "c1", "kind": "chance", "params": {"percent": 25}, "x": 200, "y": 0},
        {"id": "a1", "kind": "give", "params": {"item": "ruby", "count": 2}, "x": 400, "y": 0},
        {"id": "a2", "kind": "message", "params": {"text": 'Lucky "you"!'}, "x": 600, "y": 0},
        {"id": "a3", "kind": "sound", "params": {"sound": "minecraft:block.anvil.land"}, "x": 400, "y": 100},
    ]
    links = [["start", "next", "c1"], ["c1", "yes", "a1"], ["a1", "next", "a2"], ["c1", "no", "a3"]]
    return EventElement("lucky_ore", "", trigger="block_broken", target="ruby_ore", nodes=nodes, links=links)


def test_event_compiles_to_java():
    event = lucky_event()
    assert event.validate() == []
    java = event.java_body("server", "demo", "com.example.demo", 0)
    assert "if (level.getRandom().nextFloat() < 0.2500f) {" in java
    assert 'ModEvents.run(serverPlayer, pos, "give @s demo:ruby 2");' in java
    assert '"tellraw @s \\"Lucky \\\\\\"you\\\\\\"!\\""' in java
    assert "} else {" in java and "block.anvil.land" in java
    assert event.java_body("client", "demo", "com.example.demo", 0).strip().startswith("if")
    assert event.target_check("state.getBlock()", "demo") == \
        'BuiltInRegistries.BLOCK.getKey(state.getBlock()).toString().equals("demo:ruby_ore")'


def test_event_validation():
    bad = EventElement("x", "", trigger="player_joined",
                       nodes=[{"id": "s", "kind": "trigger"}, {"id": "o", "kind": "open_screen",
                                                                "params": {"screen": "menu"}}])
    assert any("Open a screen" in p for p in bad.validate(set()))
    loop = lucky_event()
    loop.links.append(["a2", "next", "c1"])  # cycles are cut, not infinite
    assert loop.java_body("server", "demo", "p", 0).count("give") == 1


def test_screen_packet_mixin_ore_validation():
    screen = ScreenElement("guide", "Guide", widgets=[
        {"type": "label", "x": 10, "y": 10, "w": 100, "h": 10, "text": "Hi", "color": "#ffcc00"},
        {"type": "button", "x": 10, "y": 100, "w": 80, "h": 20, "text": "Close", "action": "close"}])
    assert screen.validate() == []
    assert screen.java_widgets()[0]["argb"] == "0xFFFFCC00"
    screen.widgets.append({"type": "box", "x": 190, "y": 0, "w": 50, "h": 10, "color": "#000000"})
    assert any("outside" in p for p in screen.validate())
    assert PacketElement("p", "", fields=[{"name": "amount", "type": "int"}]).validate() == []
    assert PacketElement("p", "", fields=[]).validate()
    assert MixinElement("m", "").validate() == []
    assert MixinElement("m", "", target_class="Server").validate()
    ore = OreElement("ruby_vein", "", block="ruby_ore", deepslate_block="deepslate_ruby_ore")
    assert ore.validate() == []
    targets = ore.configured_feature("demo")["config"]["targets"]
    assert [t["state"]["Name"] for t in targets] == ["demo:ruby_ore", "demo:deepslate_ruby_ore"]


def make(tmp_path, mc, loader) -> Workspace:
    ws = Workspace.create(tmp_path / f"{loader}{mc}", Project("demo", "Demo", "com.example.demo", mc, loader),
                          Settings(), install_wrapper=False)
    store = ws.element_store
    store.save(ItemElement("ruby", "Ruby"))
    store.save(BlockElement("ruby_ore", "Ruby Ore"))
    store.save(lucky_event())
    open_menu = EventElement("open_guide", "", trigger="item_used", target="ruby", nodes=[
        {"id": "s", "kind": "trigger"}, {"id": "o", "kind": "open_screen", "params": {"screen": "guide"}},
        {"id": "x", "kind": "xp", "params": {"amount": 5}}], links=[["s", "next", "o"], ["o", "next", "x"]])
    store.save(open_menu)
    for trigger in ("block_used", "player_joined", "entity_killed"):
        store.save(EventElement(f"on_{trigger}", "", trigger=trigger, nodes=[
            {"id": "s", "kind": "trigger"}, {"id": "a", "kind": "lightning"}], links=[["s", "next", "a"]]))
    store.save(ScreenElement("guide", "Guide", widgets=[
        {"type": "box", "x": 0, "y": 0, "w": 200, "h": 20, "color": "#335577"},
        {"type": "label", "x": 10, "y": 6, "w": 100, "h": 10, "text": "Ruby guide", "color": "#ffffff"},
        {"type": "button", "x": 10, "y": 100, "w": 80, "h": 20, "text": "Spawn", "action": "command",
         "value": "/spawnpoint"},
        {"type": "button", "x": 100, "y": 100, "w": 80, "h": 20, "text": "Again", "action": "screen",
         "value": "guide"}]))
    store.save(OreElement("ruby_vein", "", block="ruby_ore"))
    if loader != "forge":
        store.save(PacketElement("ping", "", fields=[{"name": "amount", "type": "int"},
                                                     {"name": "where", "type": "blockpos"}]))
        store.save(PacketElement("pong", "", direction="to_client", fields=[{"name": "text", "type": "string"}]))
        store.save(MixinElement("server_start", "", target_class="net.minecraft.server.dedicated.DedicatedServer",
                                method="initServer", returns="boolean", log_message="started"))
    ws.regenerate(Settings())
    return ws


@pytest.mark.parametrize("mc,loader", PACKS)
def test_generation(tmp_path, mc, loader):
    ws = make(tmp_path, mc, loader)
    java = ws.root / "src/main/java/com/example/demo"
    res = ws.root / "src/main/resources"
    events = (java / "ModEvents.java").read_text()
    assert "give @s demo:ruby 2" in events and "summon minecraft:lightning_bolt" in events
    assert "com.example.demo.client.ModScreens.openGuideScreen();" in events
    screen = (java / "client/GuideScreen.java").read_text()
    assert ('sendCommand("spawnpoint")' in screen) and "new GuideScreen()" in screen
    assert ("extractRenderState" in screen) == (mc != "1.21.1")
    assert (java / "client/ModScreens.java").exists()
    assert json.loads((res / "data/demo/worldgen/placed_feature/ruby_vein.json").read_text())["feature"] == "demo:ruby_vein"
    assert (res / "data/demo/worldgen/configured_feature/ruby_vein.json").exists()
    if loader in ("neoforge", "forge"):
        modifier = json.loads((res / f"data/demo/{loader}/biome_modifier/ruby_vein.json").read_text())
        assert modifier["type"] == f"{loader}:add_features"
    else:
        assert "BiomeSelectors.foundInOverworld()" in events
    if loader != "forge":
        assert "record PingPayload(int amount, BlockPos where)" in (java / "PingPayload.java").read_text()
        network = (java / "ModNetwork.java").read_text()
        assert "PingPayload.TYPE" in network
        mixins = json.loads((res / "demo.mixins.json").read_text())
        assert mixins["mixins"] == ["ServerStartMixin"]
        mixin = (java / "mixin/ServerStartMixin.java").read_text()
        assert "CallbackInfoReturnable<Boolean>" in mixin and '"started"' in mixin
        if loader in ("fabric", "quilt"):
            meta = json.loads((res / "fabric.mod.json").read_text())
            assert meta["mixins"] == ["demo.mixins.json"]
            assert "PayloadTypeRegistry." + ("serverboundPlay" if mc != "1.21.1" else "playC2S") in network
        else:
            assert 'config="demo.mixins.json"' in (res / "META-INF/neoforge.mods.toml").read_text()


def test_forge_rejects_unsupported(tmp_path):
    ws = make(tmp_path, "26.1.2", "forge")
    ws.element_store.save(MixinElement("m", ""))
    with pytest.raises(ElementError, match="not supported for forge"):
        ws.regenerate(Settings())


def test_missing_screen_blocks_regenerate(tmp_path):
    ws = make(tmp_path, "26.1.2", "fabric")
    ws.element_store.delete("guide")
    with pytest.raises(ElementError, match="no screen named 'guide'"):
        ws.regenerate(Settings())


def test_m7_editors(tmp_path, monkeypatch):
    from PySide6.QtCore import QPointF
    from PySide6.QtWidgets import QApplication

    from modstudio.ui.designer_dialogs import MixinDialog, OreDialog, PacketDialog
    from modstudio.ui.event_editor import EventEditor
    from modstudio.ui.main_window import MainWindow
    from modstudio.ui.screen_designer import ScreenDesigner

    app = QApplication.instance() or QApplication([])
    ws = make(tmp_path, "26.1.2", "fabric")
    store = ws.element_store

    editor = EventEditor(store, ["guide"], ["ruby", "ruby_ore"])
    editor.name.setText("jump_pad")
    editor.trigger.setCurrentIndex(editor.trigger.findData("block_used"))
    editor.target.setText("ruby_ore")
    editor.add_node("sneaking")
    editor.add_node("effect")
    editor.add_node("open_screen")
    start = editor.node_items["start"]
    check, effect, screen = (editor.node_items[n["id"]] for n in editor.nodes[1:])
    editor.connect(start, "next", check)
    editor.connect(check, "no", effect)
    editor.connect(effect, "next", screen)
    editor.scene.clearSelection()
    effect.setSelected(True)
    assert editor.props.rowCount() == 3
    editor.connect(check, "no", screen)  # replaces the first "no" link
    assert sum(1 for l in editor.links if l.source is check) == 1
    editor.connect(check, "no", effect)
    effect.setPos(QPointF(300, 200))
    assert effect.node["x"] == 300
    editor._save()
    saved = store.load("jump_pad")
    assert saved.target == "ruby_ore" and ["n2", "next", "n3"] in saved.links
    reopened = EventEditor(store, ["guide"], [], saved)
    assert len(reopened.links) == 3
    editor.scene.clearSelection()
    screen.setSelected(True)
    editor.delete_selected()
    assert len(editor.nodes) == 3

    designer = ScreenDesigner(store, ["guide"], store.load("guide"))
    designer.add_widget("button")
    designer.text.setText("Shop")
    designer._props_edited()
    designer.action.setCurrentIndex(designer.action.findData("command"))
    designer.value.setCurrentText("say shop")
    designer.items[-1].setPos(QPointF(9999, 9999))  # clamped inside the panel
    w = designer.widgets[-1]
    assert w["x"] + w["w"] <= 200 and w["value"] == "say shop"
    designer._save()
    assert store.load("guide").widgets[-1]["text"] == "Shop"

    packet = PacketDialog(store)
    packet.name.setText("shop_buy")
    packet._add_row("count", "int")
    packet._save()
    assert [f["name"] for f in store.load("shop_buy").fields] == ["amount", "count"]
    mixin = MixinDialog(store)
    mixin.example.setCurrentText("Every server tick")
    mixin.name.setText("tick_hook")
    mixin._save()
    assert store.load("tick_hook").method == "tickServer"
    ore = OreDialog(store, ["ruby_ore"])
    ore.name.setText("more_ruby")
    ore._save()
    assert store.load("more_ruby").block == "ruby_ore"
    ws.regenerate(Settings())

    monkeypatch.setattr("modstudio.core.jdk.discover_jdks", lambda: [])
    window = MainWindow()
    window.open_workspace(ws.root)
    assert window.elements_list.count() == len(store.load_all())
    window.close()


def test_release_packager(tmp_path, monkeypatch):
    from modstudio.core import release

    ws = make(tmp_path, "26.1.2", "fabric")
    (ws.root / "run/server/eula.txt").write_text("eula=true\n")
    for element in ("ping", "pong", "server_start"):  # not supported on Forge
        ws.element_store.delete(element)
    ws.regenerate(Settings())

    built = []

    def fake_build(copy, settings, log):
        built.append((copy.project.mc_version, copy.project.loader))
        libs = copy.root / "build/libs"
        libs.mkdir(parents=True)
        (libs / "demo-0.1.0.jar").write_bytes(b"jar")
        (libs / "demo-0.1.0-sources.jar").write_bytes(b"src")
        return copy.project.loader != "forge"

    monkeypatch.setattr(release.gradle_wrapper, "install_wrapper", lambda *a, **k: None)
    monkeypatch.setattr(release, "build", fake_build)
    monkeypatch.setattr(release, "server_check", lambda copy, settings, log: (True, "ok"))
    targets = [release.Target("26.1.2", "neoforge"), release.Target("1.21.1", "fabric"),
               release.Target("26.1.2", "forge")]
    assert set(targets) <= set(release.available_targets())
    messages = []
    results = release.run_release(ws, targets, Settings(), True, messages.append)
    assert [r.ok for r in results] == [True, True, False]
    assert results[0].jar.name == "demo-0.1.0+26.1.2-neoforge.jar" and results[0].jar.exists()
    assert built == [("26.1.2", "neoforge"), ("1.21.1", "fabric"), ("26.1.2", "forge")]
    neo = ws.root / ".modstudio/release/26.1.2-neoforge"
    assert (neo / "src/main/resources/META-INF/neoforge.mods.toml").exists()
    # Files only the Fabric pack writes are gone from the NeoForge copy.
    assert not (neo / "src/main/resources/fabric.mod.json").exists()
    assert not (neo / "src/main/java/com/example/demo/client/ModClient.java").exists()
    assert json.loads((neo / "modstudio.json").read_text())["loader"] == "neoforge"
    assert json.loads((ws.root / "modstudio.json").read_text())["loader"] == "fabric"
    assert any("build failed" in m for m in messages)


def test_mixin_crash_is_explained():
    from modstudio.core import crash

    report = crash.analyze(crash.CrashReport("x", (
        "org.spongepowered.asm.mixin.injection.throwables.InvalidInjectionException: @Inject annotation on "
        "demo$x could not find any targets matching 'tickServer' in com.example.demo.mixin.TickHookMixin\n")))
    assert report.findings[0].title == "A mixin could not be applied: com.example.demo.mixin.TickHookMixin"
