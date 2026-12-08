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

from modstudio.core import jdk, launcher, version_resolver, versions  # noqa: E402
import base64  # noqa: E402
import json  # noqa: E402

from modstudio.core import bbmodel  # noqa: E402
from modstudio.core.designers import (  # noqa: E402
    EventElement, MixinElement, OreElement, PacketElement, ScreenElement,
)
from modstudio.core.elements import BlockElement, ItemElement, RecipeElement, placeholder_png  # noqa: E402
from modstudio.core.rcon import RconClient  # noqa: E402
from modstudio.core.settings import Settings  # noqa: E402
from modstudio.core.workspace import Project, Workspace, unsupported_kinds  # noqa: E402

SERVER_TIMEOUT = 900
CLIENT_TIMEOUT = 480


def main(target: Path, mc: str, loader: str, client: bool, install_java: bool = False) -> int:
    settings = Settings(rcon_password="smoke-test")
    errors = version_resolver.ensure_versions(mc, loader)
    if errors:
        print(f"[smoke] version lookup failed: {errors}")
        return 1
    print(f"[smoke] versions: {versions.get_loader_versions(mc, loader).values}", flush=True)
    if install_java:
        # The same download the studio does for users: Temurin from Adoptium.
        def progress(done: int, total: int, label: str) -> None:
            if not total or done == total:
                print(f"[smoke] {label}", flush=True)

        os.environ.pop("JAVA_HOME", None)  # use the downloaded Java, not the runner's
        major, home = jdk.ensure_java(settings, mc, progress)
        os.environ["JAVA_HOME"] = str(home)
        print(f"[smoke] Java {major} from the studio's installer: {home}", flush=True)
    project = Project("smoke_mod", "Smoke Mod", "com.example.smoke", mc, loader)
    ws = Workspace.create(target, project, settings, accept_eula=True)
    unsupported = unsupported_kinds(project)
    store = ws.element_store
    store.save(ItemElement("ruby", "Ruby", creative_tab="ingredients", rarity="rare", fire_resistant=True))
    store.save(ItemElement("ruby_dust", "Ruby Dust", stack_size=16))
    store.save(ItemElement("ruby_sword", "Ruby Sword", item_kind="sword", tool_tier="diamond", attack_damage=4))
    store.save(ItemElement("ruby_pickaxe", "Ruby Pickaxe", item_kind="pickaxe", tool_tier="iron",
                           attack_damage=1, attack_speed=-2.8))
    store.save(ItemElement("ruby_axe", "Ruby Axe", item_kind="axe", tool_tier="stone", attack_damage=7,
                           attack_speed=-3.2))
    store.save(ItemElement("ruby_shovel", "Ruby Shovel", item_kind="shovel", tool_tier="gold",
                           attack_damage=1.5, attack_speed=-3.0))
    store.save(ItemElement("ruby_apple", "Ruby Apple", item_kind="food", nutrition=6, saturation=1.2,
                           always_edible=True, rarity="uncommon"))
    store.save(BlockElement("ruby_block", "Block of Ruby", tool_level="iron", light_level=7))
    store.save(BlockElement("soft_dirt", "Soft Dirt", tool="shovel", requires_tool=False, sound="gravel",
                            creative_tab="natural_blocks", drops="item", drop_item="ruby_dust", drop_min=1,
                            drop_max=3, fortune=True))
    store.save(BlockElement("ruby_lamp", "Ruby Lamp", light_level=15, requires_tool=False, tool="none",
                            drops="nothing"))
    bbmodel_path = target.parent / f"{target.name}-lamp.bbmodel"
    png = "data:image/png;base64," + base64.b64encode(placeholder_png("lamp", "block")).decode()
    bbmodel_path.write_text(json.dumps({
        "resolution": {"width": 16, "height": 16},
        "textures": [{"name": "lamp", "source": png}],
        "elements": [{"from": [3, 0, 3], "to": [13, 12, 13], "rotation": [0, 22.5, 0], "origin": [8, 8, 8],
                      "faces": {f: {"uv": [0, 0, 16, 16], "texture": 0} for f in bbmodel.FACES}}],
    }), encoding="utf-8")
    bbmodel.import_model(bbmodel_path, "ruby_lamp", store.dir)
    store.save(RecipeElement("ruby_block_from_rubies", "", pattern=["RRR", "RRR", "RRR"], key={"R": "ruby"},
                             result="ruby_block"))
    store.save(RecipeElement("rubies_from_block", "", recipe_type="shapeless", ingredients=["ruby_block"],
                             result="ruby", count=9))
    store.save(RecipeElement("ruby_from_dust", "", recipe_type="smelting", ingredients=["ruby_dust"],
                             result="ruby", experience=0.7))
    store.save(RecipeElement("lamp_from_planks", "", recipe_type="shaped", pattern=["P", "R"],
                             key={"P": "#minecraft:planks", "R": "ruby"}, result="ruby_lamp"))
    store.save(RecipeElement("dust_cutting", "", recipe_type="stonecutting", ingredients=["ruby_block"],
                             result="ruby_dust", count=4))
    # A settings page, checked by an event (server side) and opened from an item (client side).
    from modstudio.core.config_element import ConfigElement

    store.save(ConfigElement("smoke_settings", "Smoke Settings", options=[
        {"key": "lucky_drops", "label": "Lucky drops", "type": "bool", "default": True},
        {"key": "veins", "label": "Ore veins", "type": "int", "default": 6, "min": 0, "max": 20, "step": 1},
        {"key": "boost", "label": "Speed boost", "type": "decimal", "default": 0.5, "min": 0, "max": 2,
         "step": 0.1},
        {"key": "mode", "label": "Difficulty", "type": "choice", "default": "normal",
         "choices": ["easy", "normal", "hard"]}]))
    store.save(EventElement("settings_check", "", trigger="item_used", target="ruby_dust", nodes=[
        {"id": "s", "kind": "trigger"},
        {"id": "c", "kind": "setting_on", "params": {"setting": "smoke_settings.lucky_drops"}},
        {"id": "m", "kind": "message", "params": {"text": "Lucky drops are on"}},
        {"id": "o", "kind": "open_screen", "params": {"screen": "smoke_settings"}},
    ], links=[["s", "next", "o"], ["o", "next", "c"], ["c", "yes", "m"]]))
    # Milestone 7 designers: these must compile on every loader and load in the server.
    store.save(EventElement("lucky_dirt", "", trigger="block_broken", target="soft_dirt", nodes=[
        {"id": "s", "kind": "trigger"},
        {"id": "c", "kind": "chance", "params": {"percent": 30}},
        {"id": "g", "kind": "give", "params": {"item": "ruby", "count": 1}},
        {"id": "m", "kind": "message", "params": {"text": "Lucky!"}},
        {"id": "e", "kind": "effect", "params": {"effect": "minecraft:speed", "seconds": 5, "level": 2}},
    ], links=[["s", "next", "c"], ["c", "yes", "g"], ["g", "next", "m"], ["c", "no", "e"]]))
    store.save(EventElement("ruby_guide", "", trigger="item_used", target="ruby", nodes=[
        {"id": "s", "kind": "trigger"}, {"id": "o", "kind": "open_screen", "params": {"screen": "guide"}},
        {"id": "h", "kind": "holding", "params": {"item": "ruby"}}, {"id": "x", "kind": "xp", "params": {"amount": 1}},
    ], links=[["s", "next", "o"], ["o", "next", "h"], ["h", "yes", "x"]]))
    for trigger in ("block_used", "player_joined", "entity_killed"):
        store.save(EventElement(f"on_{trigger}", "", trigger=trigger, nodes=[
            {"id": "s", "kind": "trigger"}, {"id": "k", "kind": "sneaking"},
            {"id": "a", "kind": "command", "params": {"command": "say hello"}}],
            links=[["s", "next", "k"], ["k", "no", "a"]]))
    store.save(ScreenElement("guide", "Ruby Guide", widgets=[
        {"type": "box", "x": 0, "y": 0, "w": 200, "h": 20, "color": "#335577"},
        {"type": "label", "x": 8, "y": 6, "w": 120, "h": 10, "text": "Ruby guide", "color": "#ffffff"},
        {"type": "button", "x": 10, "y": 110, "w": 85, "h": 20, "text": "Home", "action": "command",
         "value": "spawnpoint"},
        {"type": "button", "x": 105, "y": 110, "w": 85, "h": 20, "text": "Close", "action": "close"}]))
    store.save(OreElement("ruby_vein", "", block="ruby_block", vein_size=12, veins_per_chunk=6, min_y=-64, max_y=0))
    if "packet" not in unsupported:
        store.save(PacketElement("ping", "", fields=[{"name": "amount", "type": "int"},
                                                     {"name": "where", "type": "blockpos"}]))
        store.save(PacketElement("pong", "", direction="to_client",
                                 fields=[{"name": "text", "type": "string"}, {"name": "ok", "type": "bool"}]))
    if "mixin" not in unsupported:
        store.save(MixinElement("server_start", "", target_class="net.minecraft.server.dedicated.DedicatedServer",
                                method="initServer", returns="boolean", log_message="[smoke] mixin applied"))
    from modstudio.core.data_elements import AdvancementElement, LootTableElement

    store.save(LootTableElement("treasure", "Treasure", pools=[
        {"rolls_min": 2, "rolls_max": 4, "entries": [{"item": "ruby", "weight": 5, "min": 1, "max": 3},
                                                     {"item": "minecraft:diamond", "weight": 1},
                                                     {"item": "", "weight": 2}]}]))
    store.save(LootTableElement("zombie_loot", "Zombie loot", kind="mob", pools=[
        {"rolls_min": 1, "rolls_max": 1, "entries": [{"item": "ruby", "weight": 1}]}]))
    from modstudio.core.mob_element import MobElement

    store.save(MobElement("ruby_zombie", "Ruby Zombie", health=40, speed=1.5, attack_damage=6, size=1.5,
                          glowing=True, main_hand="ruby_sword", helmet="minecraft:iron_helmet", drops="zombie_loot"))
    store.save(MobElement("tiny_cow", "Tiny Cow", base="minecraft:cow", health=4, baby=True))
    store.save(EventElement("spawn_check", "", trigger="block_broken", target="ruby_lamp", nodes=[
        {"id": "s", "kind": "trigger"},
        {"id": "m", "kind": "spawn_mob", "params": {"mob": "ruby_zombie"}},
    ], links=[["s", "next", "m"]]))
    # World generation: biomes, dimensions and structures (.nbt and a converted WorldEdit .schem).
    from modstudio.core import nbt, worldgen

    store.save(worldgen.BiomeElement("crystal_meadow", "Crystal Meadow", base="plains", sky_color="#ff88cc",
                                     fog_color="#ffd0ee", water_color="#00ffee", grass_color="#55ddff",
                                     foliage_color="#3399ff", weather="snow", mobs="no_monsters"))
    store.save(worldgen.BiomeElement("ember_grove", "Ember Grove", base="crimson_forest", fog_color="#661100",
                                     mobs="none"))
    store.save(worldgen.DimensionElement("crystal_world", "Crystal World", terrain="normal",
                                         biomes=["crystal_meadow", "minecraft:forest"]))
    store.save(worldgen.DimensionElement("ember_world", "Ember World", terrain="nether", biomes=["ember_grove"]))
    data_version = worldgen.DATA_VERSIONS.get(mc, max(worldgen.DATA_VERSIONS.values()))
    I = nbt.Int  # noqa: E741
    palette = [{"Name": "minecraft:stone"}, {"Name": "minecraft:air"},
               {"Name": "minecraft:oak_stairs", "Properties": {"facing": "north", "half": "bottom",
                                                               "shape": "straight", "waterlogged": "false"}},
               {"Name": "minecraft:chest", "Properties": {"facing": "south", "type": "single",
                                                          "waterlogged": "false"}}]
    blocks = []
    for y in range(3):
        for z in range(3):
            for x in range(3):
                state = 0 if y == 0 else 3 if (x, y, z) == (1, 1, 1) else 2 if y == 2 else 1
                block = {"pos": nbt.NbtList([I(x), I(y), I(z)], nbt.INT), "state": I(state)}
                if state == 3:
                    block["nbt"] = {"id": "minecraft:chest"}
                blocks.append(block)
    hut = nbt.dumps({"DataVersion": I(data_version), "size": nbt.NbtList([I(3), I(3), I(3)], nbt.INT),
                     "palette": nbt.NbtList(palette, nbt.COMPOUND), "blocks": nbt.NbtList(blocks, nbt.COMPOUND),
                     "entities": nbt.NbtList([], nbt.COMPOUND)})
    hut, _info = worldgen.read_structure(hut)
    store.save(worldgen.StructureElement("hut", "Hut", size=[3, 3, 3], generate=True,
                                         places=["#minecraft:is_overworld", "crystal_meadow"], rarity="common"),
               structure_data=hut)
    schem = nbt.dumps({"Schematic": {
        "Version": I(3), "DataVersion": I(data_version), "Width": nbt.Short(2), "Height": nbt.Short(2),
        "Length": nbt.Short(1), "Blocks": {
            "Palette": {"minecraft:gold_block": I(0), "minecraft:glass": I(1)},
            "Data": nbt.ByteArray([0, 0, 1, 1]), "BlockEntities": nbt.NbtList([], nbt.COMPOUND)}}})
    pillar, _info = worldgen.read_structure(schem)
    store.save(worldgen.StructureElement("gold_pillar", "Gold Pillar", size=[2, 2, 1]), structure_data=pillar)
    store.save(EventElement("travel_check", "", trigger="block_broken", target="ruby_lamp", nodes=[
        {"id": "s", "kind": "trigger"},
        {"id": "p", "kind": "place_structure", "params": {"structure": "hut", "where": "here"}},
        {"id": "g", "kind": "go_to_dimension", "params": {"dimension": "crystal_world"}},
        {"id": "h", "kind": "go_to_dimension", "params": {"dimension": "minecraft:the_nether"}},
    ], links=[["s", "next", "p"], ["p", "next", "g"], ["g", "next", "h"]]))
    store.save(AdvancementElement("smoke_root", "", title="Smoke tests", description="Root", icon="ruby",
                                  trigger="join", background="adventure"))
    store.save(AdvancementElement("get_ruby", "", title="Shiny", icon="ruby", trigger="obtain_item", target="ruby",
                                  parent="smoke_root", xp=5))
    store.save(AdvancementElement("hunter", "", title="Hunter", icon="minecraft:iron_sword", trigger="kill_mob",
                                  target="minecraft:zombie", parent="get_ruby", frame="challenge"))
    store.save(AdvancementElement("snack", "", title="Snack", icon="minecraft:apple", trigger="eat_item",
                                  target="minecraft:apple", parent="smoke_root", frame="goal"))
    store.save(AdvancementElement("hot", "", title="Hot", icon="minecraft:netherrack", trigger="enter_dimension",
                                  target="minecraft:the_nether", parent="smoke_root"))
    # Hand-written classes: a block and an item made by your own class, a block entity on a studio block
    # and on a block made in code, and an item made in code put into a creative tab by the studio.
    from modstudio.core.code_content import BlockEntityElement

    code_dir = target / "src/main/java/com/example/smoke/code"
    code_dir.mkdir(parents=True, exist_ok=True)
    deferred = loader in ("neoforge", "forge")
    (code_dir / "SmokeBlock.java").write_text(
        "package com.example.smoke.code;\n\nimport net.minecraft.world.level.block.Block;\n"
        "import net.minecraft.world.level.block.state.BlockBehaviour;\n\n"
        "public class SmokeBlock extends Block {\n"
        "    public SmokeBlock(BlockBehaviour.Properties properties) {\n        super(properties);\n    }\n}\n")
    (code_dir / "SmokeItem.java").write_text(
        "package com.example.smoke.code;\n\nimport net.minecraft.world.item.Item;\n\n"
        "public class SmokeItem extends Item {\n"
        "    public SmokeItem(Item.Properties properties) {\n        super(properties);\n    }\n}\n")
    store.save(BlockElement("smoke_block", "Smoke Block", java_class=".code.SmokeBlock", requires_tool=False,
                            tool="none", creative_tab="building_blocks"))
    store.save(ItemElement("smoke_item", "Smoke Item", java_class=".code.SmokeItem"))
    if "block_entity" not in unsupported:
        (code_dir / "SmokeBlockEntity.java").write_text(
            "package com.example.smoke.code;\n\nimport com.example.smoke.ModContent;\n"
            "import net.minecraft.core.BlockPos;\nimport net.minecraft.world.level.block.entity.BlockEntity;\n"
            "import net.minecraft.world.level.block.state.BlockState;\n\n"
            "public class SmokeBlockEntity extends BlockEntity {\n"
            "    public SmokeBlockEntity(BlockPos pos, BlockState state) {\n"
            f"        super(ModContent.SMOKE_ENTITY{'.get()' if deferred else ''}, pos, state);\n    }}\n}}\n")
        store.save(BlockEntityElement("smoke_entity", "", java_class=".code.SmokeBlockEntity",
                                      blocks=["smoke_block", "made_in_code_block"], registry_name="smoke_be"))
    project.code_tabs = {"made_in_code_gem": "ingredients", "made_in_code_block": "mod"}
    ws.save()
    if "packet" not in unsupported:
        store.save(PacketElement("snapshot", "", direction="to_client", fields=[
            {"name": "data", "type": "nbt"}, {"name": "owner", "type": "uuid"}, {"name": "tick", "type": "long"},
            {"name": "range", "type": "double"}, {"name": "ids", "type": "int_list"},
            {"name": "spots", "type": "blockpos_list"}]))
        store.save(PacketElement("console_line", "", fields=[{"name": "lines", "type": "string_list"}]))
    # One of each starter template, with words that do not clash with the elements above.
    from modstudio.core import starters

    for key, word in (("gem", "Smoky Quartz"), ("metal", "Tin"), ("lamp", "Sky"), ("lucky", "Lucky"),
                      ("welcome", "Hello from the smoke test!"), ("guide", "Survival"),
                      ("tools", "Smoky Quartz"), ("food", "Berry Pie"), ("mob", "Smoke Brute"),
                      ("dimension", "Dream Realm")):
        starters.add_to(store, starters.build(key, word, starters.STARTERS[key].default_color, "Smoke"))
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

    count = "count:1" if versions.features(mc)["components"] else "Count:1b"
    checks = {
        "forceload add 0 0": "",
        # Let the forced chunk finish loading, or mobs summoned into it are not found yet.
        "#wait-load": "",
        "setblock 0 -50 0 smoke_mod:ruby_block": "Changed the block",
        "setblock 1 -50 0 smoke_mod:soft_dirt": "Changed the block",
        'summon minecraft:item 0 -45 0 {Item:{id:"smoke_mod:ruby",' + count + '}}': "Summoned",
        'summon minecraft:item 0 -45 0 {Item:{id:"smoke_mod:ruby_dust",' + count + '}}': "Summoned",
        "setblock 2 -50 0 smoke_mod:ruby_lamp": "Changed the block",
        "loot spawn 0 -45 0 loot smoke_mod:blocks/ruby_block": "Dropped",
        "loot spawn 0 -45 0 mine 1 -50 0 minecraft:diamond_shovel": "Dropped",
        "fill -6 -62 -6 6 -52 6 minecraft:stone": "Successfully filled",
        "place feature smoke_mod:ruby_vein 0 -57 0": "Placed",
        "setblock 3 -50 0 smoke_mod:smoky_quartz_ore": "Changed the block",
        "setblock 4 -50 0 smoke_mod:sky_lamp": "Changed the block",
        # The tin feature must exist. Whether a vein fits depends on world-generation height
        # data a flat test world may lack, so "Failed to place" still counts as found.
        "place feature smoke_mod:tin_ore_generation 0 -61 0": ("Placed", "Failed to place"),
        "recipe give @a smoke_mod:tin_ingot_from_smelting": "",
        "loot spawn 0 -45 0 loot smoke_mod:chests/treasure": "Dropped",
        # Monsters vanish on Peaceful (the test server's default).
        "difficulty easy": "",
        "execute positioned 0 -45 0 run function smoke_mod:spawn/ruby_zombie": "",
        "execute positioned 0 -45 0 run function smoke_mod:spawn/tiny_cow": "",
        'execute if entity @e[type=minecraft:zombie,name="Ruby Zombie"]': "Test passed",
        'execute if entity @e[type=minecraft:cow,name="Tiny Cow"]': "Test passed",
        'summon minecraft:item 0 -45 0 {Item:{id:"smoke_mod:ruby_sword",' + count + '}}': "Summoned",
        'summon minecraft:item 0 -45 0 {Item:{id:"smoke_mod:ruby_apple",' + count + '}}': "Summoned",
        "setblock 5 -50 0 smoke_mod:ruby_block": "Changed the block",
        # Made by your own Java classes, registered by the studio.
        "setblock 6 -50 0 smoke_mod:smoke_block": "Changed the block",
        'summon minecraft:item 0 -45 0 {Item:{id:"smoke_mod:smoke_item",' + count + '}}': "Summoned",
        # The studio-made iron pickaxe is the right tool for a block that needs iron.
        "loot spawn 0 -45 0 mine 5 -50 0 smoke_mod:ruby_pickaxe": "Dropped 1",
        # Structures: one from a structure block file, one converted from WorldEdit.
        "place template smoke_mod:hut 10 -60 10": "Loaded template",
        "execute if block 11 -59 11 minecraft:chest": "Test passed",
        "place template smoke_mod:gold_pillar 14 -60 10": "Loaded template",
        "execute if block 14 -59 10 minecraft:glass": "Test passed",
        # Dimensions: their biomes are there, and the go-to functions move entities into them.
        "execute in smoke_mod:crystal_world run locate biome smoke_mod:crystal_meadow": "The nearest",
        "execute in smoke_mod:ember_world run locate biome smoke_mod:ember_grove": "The nearest",
        "execute in smoke_mod:dream_realm run locate biome smoke_mod:dream_realm_lands": "The nearest",
        # Keep the landing area loaded, so the travellers are still there to find afterwards.
        "execute in smoke_mod:crystal_world run forceload add -48 -48 48 48": "",
        "execute in smoke_mod:ember_world run forceload add -48 -48 48 48": "",
        "summon minecraft:pig 0 -45 0 {Tags:[\"traveller\"],Invulnerable:1b,NoAI:1b,PersistenceRequired:1b}":
            "Summoned",
        "summon minecraft:pig 0 -45 0 {Tags:[\"nether_traveller\"],Invulnerable:1b,NoAI:1b,PersistenceRequired:1b}":
            "Summoned",
        "execute as @e[tag=traveller] run function smoke_mod:go/crystal_world": "",
        "execute as @e[tag=nether_traveller] run function smoke_mod:go/ember_world": "",
        # Mobs moved to another dimension arrive a moment later.
        "#wait-travel": "",
        "execute in smoke_mod:crystal_world if entity @e[tag=traveller,distance=0..]": "Test passed",
        "execute in smoke_mod:ember_world if entity @e[tag=nether_traveller,distance=0..]": "Test passed",
        # Where they ended up (printed to help when the checks above fail).
        "data get entity @e[tag=traveller,limit=1] Pos": "",
        "data get entity @e[tag=nether_traveller,limit=1] Pos": "",
    }
    failed = 0
    with RconClient("127.0.0.1", settings.rcon_port, settings.rcon_password, timeout=10) as rcon:
        for command, expected in checks.items():
            if command.startswith("#wait"):
                time.sleep(3)
                continue
            reply = rcon.command(command)
            options = expected if isinstance(expected, tuple) else (expected,)
            ok = any(option in reply for option in options)
            failed += not ok
            print(f"[smoke] /{command} -> {reply!r} {'OK' if ok else 'FAILED'}", flush=True)
    # Recipes and loot tables are only checked when the server loads them: look for their errors.
    problems = [line for line in lines if "smoke_mod" in line and ("ERROR" in line or "Couldn't" in line
                                                                    or "Failed to" in line or "error" in line)]
    for line in problems:
        print(f"[smoke] data error: {line.rstrip()}", flush=True)
    failed += len(problems)
    if "mixin" not in unsupported and not any("[smoke] mixin applied" in line for line in lines):
        print("[smoke] the mixin did not run", flush=True)
        failed += 1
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
        shot = target / "client1-screen.png"
        subprocess.call(["import", "-window", "root", str(shot)])
        small = subprocess.run(["convert", str(shot), "-resize", "480x270", "png:-"], capture_output=True)
        if small.returncode == 0:
            import base64
            print("[smoke] screenshot (base64 png):", base64.b64encode(small.stdout).decode(), flush=True)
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
    parser.add_argument("--install-java", action="store_true", help="use the studio's Java downloader")
    args = parser.parse_args()
    sys.exit(main(Path(args.target), args.mc, args.loader, args.client, args.install_java))
