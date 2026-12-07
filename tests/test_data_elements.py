import json

import pytest

from modstudio.core.data_elements import AdvancementElement, LootTableElement, check_parents
from modstudio.core.elements import ElementError


def test_loot_json_and_files():
    loot = LootTableElement("treasure", "", kind="chest", pools=[{"rolls_min": 1, "rolls_max": 3, "entries": [
        {"item": "ruby", "weight": 5, "min": 1, "max": 4}, {"item": "minecraft:diamond", "weight": 1},
        {"item": "", "weight": 4}]}])
    assert loot.validate() == []
    data = loot.loot_json("mm")
    entries = data["pools"][0]["entries"]
    assert data["type"] == "minecraft:chest" and data["pools"][0]["rolls"]["max"] == 3
    assert entries[0]["name"] == "mm:ruby" and entries[0]["functions"][0]["count"]["max"] == 4
    assert "functions" not in entries[1] and entries[2] == {"type": "minecraft:empty", "weight": 4}
    assert list(loot.data_files("mm", "1.20.1")) == ["data/mm/loot_tables/chests/treasure.json"]
    assert list(loot.data_files("mm", "1.21.1")) == ["data/mm/loot_table/chests/treasure.json"]
    bad = LootTableElement("x", "", pools=[{"rolls_min": 1, "rolls_max": 1, "entries": [{"item": "", "weight": 1}]}])
    assert bad.validate()


def test_advancement_versions():
    adv = AdvancementElement("find_ruby", "", title="Shiny!", description="Find a ruby", icon="ruby",
                             trigger="obtain_item", target="ruby", xp=10)
    assert adv.validate() == []
    old = adv.advancement_json("mm", "1.20.1")
    new = adv.advancement_json("mm", "1.21.4")
    assert old["display"]["icon"] == {"item": "mm:ruby"} and new["display"]["icon"] == {"id": "mm:ruby"}
    assert old["display"]["background"].endswith("stone.png")
    assert new["criteria"]["done"]["conditions"]["items"] == [{"items": ["mm:ruby"]}]
    assert new["rewards"] == {"experience": 10}
    assert list(adv.data_files("mm", "1.20.1")) == ["data/mm/advancements/find_ruby.json"]
    child = AdvancementElement("kill", "", title="Hunter", trigger="kill_mob", target="minecraft:zombie",
                               parent="find_ruby")
    data = child.advancement_json("mm", "26.1")
    assert data["parent"] == "mm:find_ruby" and "background" not in data["display"]
    assert check_parents([adv, child]) == []
    assert check_parents([child]) and check_parents([
        AdvancementElement("a", "", title="A", parent="b"), AdvancementElement("b", "", title="B", parent="a")])


def test_workspace_writes_data_files(tmp_path):
    from modstudio.core.settings import Settings
    from modstudio.core.workspace import Project, Workspace

    ws = Workspace.create(tmp_path / "mm", Project("mm", "M", "com.example.mm", "1.21.1", "fabric"), Settings(),
                          install_wrapper=False)
    ws.element_store.save(LootTableElement("treasure", "", pools=[{"rolls_min": 1, "rolls_max": 1,
                                                                    "entries": [{"item": "minecraft:apple"}]}]))
    ws.element_store.save(AdvancementElement("start", "", title="Start", trigger="join"))
    ws.regenerate(Settings())
    res = tmp_path / "mm/src/main/resources/data/mm"
    assert json.loads((res / "loot_table/chests/treasure.json").read_text())["pools"]
    assert json.loads((res / "advancement/start.json").read_text())["criteria"]["done"]["trigger"] == "minecraft:tick"
    ws.element_store.save(AdvancementElement("orphan", "", title="O", parent="missing"))
    with pytest.raises(ElementError):
        ws.regenerate(Settings())
