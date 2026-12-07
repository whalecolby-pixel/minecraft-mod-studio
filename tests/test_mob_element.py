import pytest

from modstudio.core.config_element import ConfigElement  # noqa: F401  (registers types)
from modstudio.core.data_elements import LootTableElement
from modstudio.core.designers import EventElement
from modstudio.core.elements import ElementError
from modstudio.core.mob_element import MobElement
from modstudio.core.workspace import check_pack_support

MOB = MobElement("ruby_zombie", "Ruby Zombie", health=40, main_hand="ruby_sword", size=2, drops="loot")


def test_summon_data_follows_the_version():
    old = MOB.summon_command("mm", "1.20.1")
    assert 'Name:"minecraft:generic.max_health"' in old and "HandItems" in old and "scale" not in old
    assert 'CustomName:"\\"Ruby Zombie\\""' in old
    mid = MOB.summon_command("mm", "1.21.1")
    assert 'id:"minecraft:generic.scale"' in mid and '{id:"mm:ruby_sword",count:1}' in mid
    new = MOB.summon_command("mm", "26.1.2")
    assert 'id:"minecraft:max_health"' in new and "equipment:{mainhand:" in new
    assert 'CustomName:"Ruby Zombie"' in new and 'DeathLootTable:"mm:entities/loot"' in new


def test_function_folder():
    assert list(MOB.data_files("mm", "1.20.4")) == ["data/mm/functions/spawn/ruby_zombie.mcfunction"]
    assert list(MOB.data_files("mm", "1.21.1")) == ["data/mm/function/spawn/ruby_zombie.mcfunction"]


def test_validation_and_cross_checks():
    assert MOB.validate() == []
    assert MobElement("x", "X", base="minecraft:dragon").validate()
    assert MobElement("x", "X", health=0).validate()

    class P:
        loader, mc_version = "fabric", "1.21.1"
    with pytest.raises(ElementError, match="loot"):
        check_pack_support("fabric-legacy", [MOB], P())
    event = EventElement("e", "", trigger="player_joined", nodes=[
        {"id": "s", "kind": "trigger"}, {"id": "m", "kind": "spawn_mob", "params": {"mob": "ghost"}}],
        links=[["s", "next", "m"]])
    with pytest.raises(ElementError, match="ghost"):
        check_pack_support("fabric-legacy", [event], P())
    loot = LootTableElement("loot", "", kind="mob", pools=[{"rolls_min": 1, "rolls_max": 1,
                                                             "entries": [{"item": "ruby", "weight": 1}]}])
    check_pack_support("fabric-legacy", [MOB, loot], P())
    assert "function mm:spawn/ghost" in event.java_body("server", "mm", "com.x")
