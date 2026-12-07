import json

import pytest

from modstudio.core import nbt, starters, worldgen
from modstudio.core.designers import EventElement
from modstudio.core.elements import ElementError, ElementStore, from_json
from modstudio.core.worldgen import BiomeElement, DimensionElement, StructureElement


def test_vanilla_biomes_cover_every_known_version():
    from modstudio.core.versions import KNOWN_RELEASES

    for biome in worldgen.BASE_BIOMES:
        for version in KNOWN_RELEASES:
            data = worldgen.vanilla_biome(biome, version)
            assert "features" in data and "spawners" in data


def test_biome_colours_before_and_after_attributes():
    b = BiomeElement("glow", "Glow", base="plains", sky_color="#FF00AA", fog_color="#112233",
                     water_color="#00ffee", grass_color="#00ff00")
    old = b.biome_json("1.20.1")
    assert old["effects"]["sky_color"] == 0xFF00AA and old["effects"]["water_color"] == 0x00FFEE
    assert "attributes" not in old
    new = b.biome_json("1.21.11")
    assert new["attributes"]["minecraft:visual/sky_color"] == "#ff00aa"
    assert new["attributes"]["minecraft:visual/fog_color"] == "#112233"
    assert new["effects"]["water_color"] == "#00ffee" and new["effects"]["grass_color"] == "#00ff00"
    assert "sky_color" not in new["effects"]
    # Untouched colours keep the vanilla value.
    assert worldgen.base_color("plains", "sky_color", "1.20.1") == "#78a7ff"
    assert worldgen.base_color("plains", "sky_color", "26.1.2") == "#78a7ff"


def test_biome_weather_and_mobs():
    snow = BiomeElement("s", "S", base="desert", weather="snow", mobs="no_monsters").biome_json("1.21.1")
    assert snow["has_precipitation"] and snow["temperature"] == 0.0
    assert snow["spawners"]["monster"] == [] and snow["spawners"]["creature"] is not None
    rain = BiomeElement("r", "R", base="desert", weather="rain").biome_json("1.21.1")
    assert rain["has_precipitation"] and rain["temperature"] == 0.8
    none = BiomeElement("n", "N", base="plains", mobs="none").biome_json("1.21.1")
    assert all(v == [] for v in none["spawners"].values())


def test_biome_validation():
    assert BiomeElement("ok", "Ok").validate() == []
    assert BiomeElement("bad", "Bad", sky_color="red").validate()
    assert BiomeElement("bad", "Bad", base="moon").validate()


def test_dimension_files_and_travel():
    d = DimensionElement("sky", "Sky", terrain="floating_islands", biomes=["glow"])
    files = d.data_files("mymod", "1.21.4")
    dim = files["data/mymod/dimension/sky.json"]
    assert dim["type"] == "minecraft:overworld"
    assert dim["generator"]["settings"] == "minecraft:floating_islands"
    assert dim["generator"]["biome_source"] == {"type": "minecraft:fixed", "biome": "mymod:glow"}
    go = files["data/mymod/function/go/sky.mcfunction"]
    assert "execute in mymod:sky run spreadplayers 0 0 0 96 false @s\n" in go
    # No dry land nearby: drop in from above with slow falling.
    assert "execute at @s[type=minecraft:player] unless dimension mymod:sky in mymod:sky run tp @s 0 200 0" in go
    old = DimensionElement("hot", "Hot", terrain="nether", biomes=["a", "minecraft:crimson_forest"])
    files = old.data_files("mymod", "1.20.1")
    assert files["data/mymod/dimension/hot.json"]["generator"]["biome_source"]["type"] == "minecraft:checkerboard"
    assert "under 120" in files["data/mymod/functions/go/hot.mcfunction"]
    # Before 1.20.2 a mob is moved with /tp first (spreadplayers alone left it behind on Forge 1.20.1).
    assert "execute in mymod:hot run tp @s 0 100 0\n" in files["data/mymod/functions/go/hot.mcfunction"]
    assert "execute at @s[type=minecraft:player] run spreadplayers" in files["data/mymod/functions/go/hot.mcfunction"]
    flat = DimensionElement("flat", "Flat", terrain="flat").dimension_json("mymod")
    assert flat["generator"]["type"] == "minecraft:flat"
    assert DimensionElement("x", "X", biomes=[]).validate()
    assert DimensionElement("x", "X", biomes=["NotOk"]).validate()


def test_realms_cannot_mix():
    assert worldgen.mixed_realms(["minecraft:plains", "hot"], {"hot": "crimson_forest"})
    assert not worldgen.mixed_realms(["minecraft:plains", "cool"], {"cool": "snowy_plains"})


def test_event_actions():
    e = EventElement("t", "", trigger="block_broken", target="x")
    assert e.command_for({"kind": "go_to_dimension", "params": {"dimension": "sky"}}, "mymod") == \
        "function mymod:go/sky"
    assert "execute in minecraft:the_nether run spreadplayers 0 0 0 48 under 120" in e.command_for(
        {"kind": "go_to_dimension", "params": {"dimension": "minecraft:the_nether"}}, "mymod")
    home = EventElement("h", "", trigger="player_joined", nodes=[
        {"id": "s", "kind": "trigger"},
        {"id": "g", "kind": "go_to_dimension", "params": {"dimension": "minecraft:overworld"}}],
        links=[["s", "next", "g"]])
    body = home.java_body("server", "mymod", "com.x")
    assert body.count("ModEvents.run(") == 3 and "unless dimension minecraft:overworld" in body
    assert e.command_for({"kind": "place_structure", "params": {"structure": "hut", "where": "in front"}},
                         "mymod") == "execute positioned ^ ^ ^2 run place template mymod:hut"


def _structure(data_version=3465, block="minecraft:stone"):
    I = nbt.Int  # noqa: E741
    return nbt.dumps({"DataVersion": I(data_version), "size": nbt.NbtList([I(2), I(1), I(1)], nbt.INT),
                      "palette": nbt.NbtList([{"Name": block}, {"Name": "minecraft:air"}], nbt.COMPOUND),
                      "blocks": nbt.NbtList([{"pos": nbt.NbtList([I(0), I(0), I(0)], nbt.INT), "state": I(0)},
                                             {"pos": nbt.NbtList([I(1), I(0), I(0)], nbt.INT), "state": I(1)}],
                                            nbt.COMPOUND),
                      "entities": nbt.NbtList([], nbt.COMPOUND)})


def test_nbt_round_trip():
    data = _structure()
    name, root = nbt.loads(data)
    assert name == "" and [int(v) for v in root["size"]] == [2, 1, 1]
    assert nbt.loads(nbt.dumps(root))[1] == root
    with pytest.raises(nbt.NbtError):
        nbt.loads(b"\x0a\x00")


def test_read_structure_and_warnings():
    data, info = worldgen.read_structure(_structure())
    assert info.size == (2, 1, 1) and info.blocks == 1 and info.data_version == 3465
    assert worldgen.structure_warnings(info, "1.21.1", "mymod") == []
    _data, newer = worldgen.read_structure(_structure(4790, "othermod:thing"))
    notes = worldgen.structure_warnings(newer, "1.21.1", "mymod")
    assert any("26.1.2" in n for n in notes) and any("othermod" in n for n in notes)
    with pytest.raises(ElementError):
        worldgen.read_structure(b"not nbt at all")
    with pytest.raises(ElementError):
        worldgen.read_structure(nbt.dumps({"hello": "world"}))


def test_schem_conversion():
    I = nbt.Int  # noqa: E741
    for version in (2, 3):
        inner = {"Palette": {"minecraft:oak_stairs[facing=east,half=top]": I(0), "minecraft:glass": I(1)},
                 "BlockEntities": nbt.NbtList([{"Pos": nbt.IntArray([1, 1, 0]), "Id": "minecraft:chest",
                                                "Items": nbt.NbtList([], nbt.COMPOUND)}], nbt.COMPOUND)}
        data = nbt.ByteArray([0, 0, 1, 1])
        schem = {"Version": I(version), "DataVersion": I(3700), "Width": nbt.Short(2), "Height": nbt.Short(2),
                 "Length": nbt.Short(1)}
        if version == 3:
            schem["Blocks"] = {**inner, "Data": data}
            root = {"Schematic": schem}
        else:
            schem.update(inner, BlockData=data)
            root = schem
        out, info = worldgen.read_structure(nbt.dumps(root, name="Schematic" if version == 2 else ""))
        _n, structure = nbt.loads(out)
        assert info.size == (2, 2, 1) and info.data_version == 3700
        assert structure["palette"][0] == {"Name": "minecraft:oak_stairs",
                                           "Properties": {"facing": "east", "half": "top"}}
        top = [b for b in structure["blocks"] if [int(p) for p in b["pos"]] == [1, 1, 0]][0]
        assert int(top["state"]) == 1 and top["nbt"]["id"] == "minecraft:chest"


def test_structure_files():
    s = StructureElement("hut", "Hut", size=[5, 4, 5], generate=True, places=["#minecraft:is_forest", "glow"],
                         rarity="rare", sink=2)
    assert s.validate() == []
    assert s.nbt_path("mymod", "1.20.1") == "data/mymod/structures/hut.nbt"
    assert s.nbt_path("mymod", "1.21") == "data/mymod/structure/hut.nbt"
    files = s.data_files("mymod", "1.21.4")
    structure = files["data/mymod/worldgen/structure/hut.json"]
    assert structure["start_pool"] == "mymod:hut/start" and structure["start_height"] == {"absolute": -2}
    assert files["data/mymod/worldgen/structure_set/hut.json"]["placement"]["spacing"] == 48
    assert files["data/mymod/tags/worldgen/biome/has_structure/hut.json"]["values"] == [
        "#minecraft:is_forest", "mymod:glow"]
    assert StructureElement("hut", "Hut").data_files("mymod", "1.21.4") == {}
    assert StructureElement("big", "Big", size=[100, 5, 5], generate=True).validate()


def test_store_keeps_the_structure_file(tmp_path):
    store = ElementStore(tmp_path / "elements")
    with pytest.raises(ElementError):
        store.save(StructureElement("hut", "Hut"))
    data, _info = worldgen.read_structure(_structure())
    store.save(StructureElement("hut", "Hut"), structure_data=data)
    assert store.structure_for("hut").read_bytes() == data
    store.save(StructureElement("cabin", "Cabin"), old_name="hut")
    assert store.structure_for("cabin").exists() and not store.structure_for("hut").exists()
    assert from_json(json.loads(store.path_for("cabin").read_text())).type == "structure"
    store.delete("cabin")
    assert not store.structure_for("cabin").exists()


def test_dimension_starter():
    made = starters.build("dimension", "Sky Realm", "#ff8fc8")
    kinds = {e.type for e, _p in made}
    assert kinds == {"biome", "dimension", "item", "event", "recipe"}
    for element, _picture in made:
        assert element.validate() == [], element.name


@pytest.mark.parametrize("mc,loader", [("1.20.1", "forge"), ("1.21.11", "fabric"), ("26.1.2", "neoforge")])
def test_workspace_writes_world_files(tmp_path, mc, loader):
    from modstudio.core import versions
    from modstudio.core.settings import Settings
    from modstudio.core.workspace import Project, Workspace

    project = Project("mm", "M", "com.example.mm", mc, loader)
    fake = {"fabric_api": "0.0.0+test", "neoforge": "0.0.0", "forge": "0.0-0.0.0", "loader": "0.18.4"}
    if not versions.is_ready(mc, loader):
        project.loader_versions = {k: fake[k] for k in versions.get_loader_versions(mc, loader).missing}
    ws = Workspace.create(tmp_path / "mm", project, Settings(), install_wrapper=False)
    store = ws.element_store
    store.save(BiomeElement("glow", "Glow Fields", sky_color="#ff00aa"))
    store.save(DimensionElement("sky", "Sky", biomes=["glow"]))
    data, _info = worldgen.read_structure(_structure())
    store.save(StructureElement("hut", "Hut", generate=True, places=["glow"]), structure_data=data)
    ws.regenerate(Settings())
    res = tmp_path / "mm/src/main/resources"
    old = mc == "1.20.1"
    assert (res / f"data/mm/{'structures' if old else 'structure'}/hut.nbt").read_bytes() == data
    assert (res / f"data/mm/{'functions' if old else 'function'}/go/sky.mcfunction").exists()
    assert json.loads((res / "data/mm/worldgen/biome/glow.json").read_text())["features"]
    assert json.loads((res / "data/mm/dimension/sky.json").read_text())["type"] == "minecraft:overworld"
    assert json.loads((res / "data/mm/worldgen/structure/hut.json").read_text())["type"] == "minecraft:jigsaw"
    assert json.loads((res / "assets/mm/lang/en_us.json").read_text())["biome.mm.glow"] == "Glow Fields"
    store.save(DimensionElement("bad", "Bad", biomes=["missing"]))
    with pytest.raises(ElementError, match="missing"):
        ws.regenerate(Settings())
    store.delete("bad")
    store.save(BiomeElement("hot", "Hot", base="crimson_forest"))
    store.save(DimensionElement("mixed", "Mixed", biomes=["glow", "hot"]))
    with pytest.raises(ElementError, match="share"):
        ws.regenerate(Settings())
