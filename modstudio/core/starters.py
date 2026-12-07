"""Starter templates: one click adds a small, complete set of content (with pictures) to a mod.

Each starter asks for one word (like "Ruby") and a colour, and makes items, blocks, recipes,
events and so on that already work together.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from modstudio.core import pixel_art
from modstudio.core.designers import EventElement, OreElement, ScreenElement
from modstudio.core.elements import BlockElement, Element, ElementError, ElementStore, ItemElement, RecipeElement

Made = list[tuple[Element, bytes | None]]


@dataclass(frozen=True)
class Starter:
    key: str
    title: str
    text: str
    icon: str
    word_label: str
    default_word: str
    default_color: str
    kinds: tuple[str, ...]  # element kinds it adds (to check the project supports them)
    build: Callable[[str, str, str, str], Made]  # (slug, word, colour, mod name) -> elements


def slug(word: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", word.strip().lower()).strip("_")
    if s and not s[0].isalpha():
        s = "x_" + s
    return s


def _ore_set(name: str, word: str, color: str, _mod: str) -> Made:
    gem = ItemElement(name, word.strip().title())
    ore = BlockElement(f"{name}_ore", f"{word.strip().title()} Ore", hardness=3.0, resistance=3.0,
                       tool="pickaxe", tool_level="iron", drops="item", drop_item=name, fortune=True)
    block = BlockElement(f"{name}_block", f"Block of {word.strip().title()}", hardness=5.0, resistance=6.0,
                         sound="metal", tool="pickaxe", tool_level="iron")
    to_block = RecipeElement(f"{name}_block_from_{name}", "", recipe_type="shaped", pattern=["###"] * 3,
                             key={"#": name}, result=f"{name}_block")
    from_block = RecipeElement(f"{name}_from_{name}_block", "", recipe_type="shapeless",
                               ingredients=[f"{name}_block"], result=name, count=9)
    smelt = RecipeElement(f"{name}_from_smelting", "", recipe_type="smelting", ingredients=[f"{name}_ore"],
                          result=name, experience=1.0)
    gen = OreElement(f"{name}_ore_generation", f"{word.strip().title()} ore in the world", block=f"{name}_ore",
                     vein_size=6, veins_per_chunk=6, min_y=-48, max_y=32)
    return [(gem, pixel_art.picture("gem", color)), (ore, pixel_art.picture("ore", color)),
            (block, pixel_art.picture("block", color)), (to_block, None), (from_block, None), (smelt, None),
            (gen, None)]


def _metal_set(name: str, word: str, color: str, _mod: str) -> Made:
    title = word.strip().title()
    ingot = f"{name}_ingot"
    return [
        (ItemElement(ingot, f"{title} Ingot"), pixel_art.picture("ingot", color)),
        (BlockElement(f"{name}_ore", f"{title} Ore", hardness=3.0, resistance=3.0, tool="pickaxe",
                      tool_level="stone"), pixel_art.picture("ore", color)),
        (BlockElement(f"{name}_block", f"Block of {title}", hardness=5.0, resistance=6.0, sound="metal",
                      tool="pickaxe", tool_level="stone"), pixel_art.picture("block", color)),
        (RecipeElement(f"{name}_block_from_{ingot}", "", recipe_type="shaped", pattern=["###"] * 3,
                       key={"#": ingot}, result=f"{name}_block"), None),
        (RecipeElement(f"{ingot}_from_{name}_block", "", recipe_type="shapeless", ingredients=[f"{name}_block"],
                       result=ingot, count=9), None),
        (RecipeElement(f"{ingot}_from_smelting", "", recipe_type="smelting", ingredients=[f"{name}_ore"],
                       result=ingot, experience=0.7), None),
        (RecipeElement(f"{ingot}_from_blasting", "", recipe_type="blasting", ingredients=[f"{name}_ore"],
                       result=ingot, experience=0.7, cooking_time=100), None),
        (OreElement(f"{name}_ore_generation", f"{title} ore in the world", block=f"{name}_ore", vein_size=9,
                    veins_per_chunk=10, min_y=-16, max_y=96), None),
    ]


def _lamp(name: str, word: str, color: str, _mod: str) -> Made:
    lamp = BlockElement(f"{name}_lamp", f"{word.strip().title()} Lamp", hardness=0.3, resistance=0.3,
                        sound="glass", tool="none", requires_tool=False, light_level=15)
    recipe = RecipeElement(f"{name}_lamp_recipe", "", recipe_type="shaped", pattern=[" G ", "GTG", " G "],
                           key={"G": "minecraft:glass_pane", "T": "minecraft:torch"}, result=f"{name}_lamp", count=2)
    return [(lamp, pixel_art.picture("lamp", color)), (recipe, None)]


def _lucky_block(name: str, word: str, color: str, _mod: str) -> Made:
    block = BlockElement(f"{name}_block", f"{word.strip().title()} Block", hardness=0.5, resistance=1.0,
                         sound="wool", tool="none", requires_tool=False, drops="nothing")
    nodes = [
        {"id": "c1", "kind": "chance", "params": {"percent": 30.0}, "x": 220, "y": 0},
        {"id": "a1", "kind": "give", "params": {"item": "minecraft:diamond", "count": 3}, "x": 460, "y": -80},
        {"id": "a1b", "kind": "message", "params": {"text": "Lucky! Three diamonds!"}, "x": 700, "y": -80},
        {"id": "c2", "kind": "chance", "params": {"percent": 40.0}, "x": 460, "y": 80},
        {"id": "a2", "kind": "summon", "params": {"entity": "minecraft:zombie"}, "x": 700, "y": 40},
        {"id": "a2b", "kind": "message", "params": {"text": "Oh no, a zombie!"}, "x": 940, "y": 40},
        {"id": "a3", "kind": "give", "params": {"item": "minecraft:gold_ingot", "count": 5}, "x": 700, "y": 160},
        {"id": "a3b", "kind": "sound", "params": {"sound": "minecraft:entity.player.levelup"}, "x": 940, "y": 160},
    ]
    links = [["start", "next", "c1"], ["c1", "yes", "a1"], ["a1", "next", "a1b"], ["c1", "no", "c2"],
             ["c2", "yes", "a2"], ["a2", "next", "a2b"], ["c2", "no", "a3"], ["a3", "next", "a3b"]]
    event = EventElement(f"{name}_block_surprise", f"{word.strip().title()} block surprise", trigger="block_broken",
                         target=f"{name}_block", nodes=nodes, links=links)
    recipe = RecipeElement(f"{name}_block_recipe", "", recipe_type="shaped", pattern=["GGG", "GCG", "GGG"],
                           key={"G": "minecraft:gold_nugget", "C": "minecraft:chest"}, result=f"{name}_block")
    return [(block, pixel_art.picture("lucky", color)), (event, None), (recipe, None)]


def _welcome(name: str, word: str, color: str, mod: str) -> Made:
    nodes = [
        {"id": "m", "kind": "message", "params": {"text": word.strip() or f"Welcome! This world runs {mod}."},
         "x": 220, "y": 0},
        {"id": "g", "kind": "give", "params": {"item": "minecraft:bread", "count": 8}, "x": 460, "y": 0},
        {"id": "s", "kind": "sound", "params": {"sound": "minecraft:entity.player.levelup"}, "x": 700, "y": 0},
    ]
    links = [["start", "next", "m"], ["m", "next", "g"], ["g", "next", "s"]]
    return [(EventElement("welcome_message", "Welcome message", trigger="player_joined", nodes=nodes,
                          links=links), None)]


def _guide_book(name: str, word: str, color: str, mod: str) -> Made:
    title = word.strip().title() or "Guide"
    book = ItemElement(f"{name}_guide", f"{title} Guide", stack_size=1, rarity="uncommon")
    screen = ScreenElement(f"{name}_guide_page", f"{title} Guide page", title=f"{title} Guide", width=220, height=150,
                           widgets=[
                               {"type": "box", "x": 0, "y": 0, "w": 220, "h": 150, "color": "#1d1b2b"},
                               {"type": "label", "x": 12, "y": 12, "w": 196, "h": 12, "text": f"Welcome to {mod}!",
                                "color": color},
                               {"type": "label", "x": 12, "y": 34, "w": 196, "h": 12,
                                "text": "Write your tips here in the Screen designer.", "color": "#ffffff"},
                               {"type": "button", "x": 70, "y": 118, "w": 80, "h": 20, "text": "Close",
                                "action": "close", "value": "", "color": "#ffffff"},
                           ])
    nodes = [{"id": "o", "kind": "open_screen", "params": {"screen": screen.name}, "x": 220, "y": 0}]
    event = EventElement(f"{name}_guide_opens", f"{title} guide opens", trigger="item_used", target=book.name,
                         nodes=nodes, links=[["start", "next", "o"]])
    recipe = RecipeElement(f"{name}_guide_recipe", "", recipe_type="shapeless",
                           ingredients=["minecraft:book", "minecraft:paper"], result=book.name)
    return [(book, pixel_art.picture("book", color)), (screen, None), (event, None), (recipe, None)]


def _tool_set(name: str, word: str, color: str, _mod: str) -> Made:
    """A sword, pickaxe, axe and shovel made from ``name`` (and that material, if the mod lacks it)."""
    title = word.strip().title()
    material = ItemElement(name, title)
    material.reuse_if_exists = True
    made: Made = [(material, pixel_art.picture("gem", color))]
    shapes = {
        "sword": ([" # ", " # ", " | "], 4.0, -2.4),
        "pickaxe": (["###", " | ", " | "], 1.0, -2.8),
        "axe": (["##", "#|", " |"], 6.0, -3.1),
        "shovel": (["#", "|", "|"], 1.5, -3.0),
    }
    for kind, (pattern, damage, speed) in shapes.items():
        tool = ItemElement(f"{name}_{kind}", f"{title} {kind.title()}", item_kind=kind, tool_tier="diamond",
                           attack_damage=damage, attack_speed=speed)
        made.append((tool, pixel_art.picture(kind, color)))
        made.append((RecipeElement(f"{name}_{kind}_recipe", "", recipe_type="shaped", pattern=pattern,
                                   key={"#": name, "|": "minecraft:stick"}, result=tool.name), None))
    return made


def _food(name: str, word: str, color: str, _mod: str) -> Made:
    food = ItemElement(name, word.strip().title(), item_kind="food", nutrition=6, saturation=0.8)
    recipe = RecipeElement(f"{name}_recipe", "", recipe_type="shapeless",
                           ingredients=["minecraft:apple", "minecraft:sugar", "minecraft:wheat"], result=name)
    cooked = ItemElement(f"cooked_{name}", f"Cooked {word.strip().title()}", item_kind="food", nutrition=10,
                         saturation=1.2, always_edible=True, rarity="uncommon")
    smelt = RecipeElement(f"cooked_{name}_from_smelting", "", recipe_type="smelting", ingredients=[name],
                          result=cooked.name, experience=0.35)
    return [(food, pixel_art.picture("food", color)), (recipe, None),
            (cooked, pixel_art.picture("food", pixel_art.rgb_to_hex(pixel_art.mix(pixel_art.hex_to_rgb(color),
                                                                                (120, 60, 20), 0.45)))),
            (smelt, None)]


def _mob(name: str, word: str, _color: str, _mod: str) -> Made:
    """A tougher zombie with a sword and its own drops."""
    from modstudio.core.data_elements import LootTableElement
    from modstudio.core.mob_element import MobElement

    title = word.strip().title()
    loot = LootTableElement(f"{name}_drops", f"{title} drops", kind="mob", pools=[
        {"rolls_min": 1, "rolls_max": 1, "entries": [
            {"item": "minecraft:emerald", "weight": 3, "min": 1, "max": 3},
            {"item": "minecraft:diamond", "weight": 1},
        ]},
        {"rolls_min": 0, "rolls_max": 2, "entries": [{"item": "minecraft:rotten_flesh", "weight": 1}]},
    ])
    mob = MobElement(name, title, base="minecraft:zombie", health=60, speed=1.2, attack_damage=7, size=1.3,
                     main_hand="minecraft:iron_sword", helmet="minecraft:iron_helmet", drops=loot.name)
    return [(loot, None), (mob, None)]


def _lighter(color: str, amount: float) -> str:
    rgb = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(c + (255 - c) * amount):02x}" for c in rgb)


def _dimension(name: str, word: str, color: str, _mod: str) -> Made:
    """A floating-island world in its own biome, and a key that takes you there (sneak to come back)."""
    from modstudio.core.worldgen import BiomeElement, DimensionElement

    title = word.strip().title()
    biome = BiomeElement(f"{name}_lands", f"{title} Lands", base="cherry_grove", sky_color=_lighter(color, 0.55),
                         fog_color=_lighter(color, 0.75), grass_color=color, foliage_color=_lighter(color, 0.2),
                         water_color=_lighter(color, 0.35), mobs="no_monsters")
    dimension = DimensionElement(name, title, terrain="floating_islands", biomes=[biome.name])
    key = ItemElement(f"{name}_key", f"{title} Key", stack_size=1, rarity="rare")
    nodes = [{"id": "s", "kind": "sneaking", "params": {}, "x": 220, "y": 0},
             {"id": "home", "kind": "go_to_dimension", "params": {"dimension": "minecraft:overworld"},
              "x": 440, "y": -60},
             {"id": "go", "kind": "go_to_dimension", "params": {"dimension": dimension.name}, "x": 440, "y": 60},
             {"id": "m", "kind": "message", "params": {"text": f"Welcome to {title}! Sneak and use the key to go home."},
              "x": 660, "y": 60}]
    event = EventElement(f"{name}_key_used", f"{title} key is used", trigger="item_used", target=key.name,
                         nodes=nodes, links=[["start", "next", "s"], ["s", "yes", "home"], ["s", "no", "go"],
                                             ["go", "next", "m"]])
    recipe = RecipeElement(f"{name}_key_recipe", "", recipe_type="shaped", pattern=[" E ", " G ", " G "],
                           key={"E": "minecraft:ender_pearl", "G": "minecraft:gold_ingot"}, result=key.name)
    return [(biome, None), (dimension, None), (key, pixel_art.picture("key", color)), (event, None), (recipe, None)]


STARTERS: dict[str, Starter] = {s.key: s for s in (
    Starter("gem", "A new gem and its ore", "A gem, its ore, a storage block, recipes and ore veins underground.", "ore", "Gem name", "Ruby", "#e0245e",
            ("item", "block", "recipe", "ore"), _ore_set),
    Starter("metal", "A new metal", "An ingot, an ore to smelt, a storage block, recipes and ore veins.",
            "hammer", "Metal name", "Tin", "#9fb7c9", ("item", "block", "recipe", "ore"), _metal_set),
    Starter("tools", "A new sword and tools", "A sword, pickaxe, axe and shovel with their crafting recipes.",
            "hammer", "Material name", "Ruby", "#e0245e", ("item", "recipe"), _tool_set),
    Starter("food", "A new food", "Something tasty to eat, a recipe, and a cooked version from the furnace.",
            "sparkle", "Food name", "Berry Pie", "#d94a6a", ("item", "recipe"), _food),
    Starter("mob", "A new mob", "A big, tough zombie boss with a sword, a helmet and its own treasure drops.",
            "mob", "Mob name", "Ruby Brute", "#7fd36b", ("mob", "loot"), _mob),
    Starter("dimension", "A new dimension", "A world of floating islands in your colours, and a key that "
            "takes you there and back.", "portal", "World name", "Sky Realm", "#ff8fc8",
            ("biome", "dimension", "item", "event", "recipe"), _dimension),
    Starter("lamp", "A glowing lamp", "A bright block that lights up the area, with a recipe.",
            "bolt", "Lamp colour word", "Sky", "#5ec8ff", ("block", "recipe"), _lamp),
    Starter("lucky", "A lucky block", "Break it for a surprise: diamonds, gold, or a zombie!",
            "sparkle", "Name", "Lucky", "#ffcc33", ("block", "event", "recipe"), _lucky_block),
    Starter("welcome", "A welcome message", "Greets players when they join and gives them bread.",
            "users", "Message", "Welcome to my world!", "#2ee59d", ("event",), _welcome),
    Starter("guide", "A guide book", "A book that opens your own page of tips when used.",
            "screen", "Book name", "Survival", "#8b7bff", ("item", "screen", "event", "recipe"), _guide_book),
)}


def build(key: str, word: str, color: str, mod_name: str = "my mod") -> Made:
    starter = STARTERS[key]
    name = slug(word) if key != "welcome" else "welcome"
    if not name:
        raise ElementError("Type a word first, like Ruby.")
    made = starter.build(name, word, color, mod_name)
    for element, _picture in made:
        if element.type == "recipe" and not element.display_name:
            element.display_name = element.name.replace("_", " ").capitalize()
    return made


def add_to(store: ElementStore, made: Made) -> list[Element]:
    """Save everything, or nothing if any name is taken or invalid."""
    existing = {e.name: e for e in store.load_all()}
    # Some starters build on something the mod may already have (tools from an existing gem).
    made = [(e, p) for e, p in made
            if not (getattr(e, "reuse_if_exists", False) and e.name in existing
                    and existing[e.name].type == e.type)]
    names = [e.name for e, _p in made]
    assert len(set(names)) == len(names), names
    taken = [n for n in names if n in existing]
    if taken:
        raise ElementError("Your mod already has " + ", ".join(taken) + ". Pick another word.")
    for element, _picture in made:
        problems = element.validate()
        if problems:
            raise ElementError(f"{element.name}: " + "; ".join(problems))
    import tempfile
    from pathlib import Path

    saved = []
    with tempfile.TemporaryDirectory() as tmp:
        for element, picture in made:
            texture = None
            if picture:
                texture = Path(tmp) / f"{element.name}.png"
                texture.write_bytes(picture)
            store.save(element, texture_source=texture)
            saved.append(element)
    return saved
