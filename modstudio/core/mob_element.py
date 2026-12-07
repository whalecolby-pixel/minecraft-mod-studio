"""Mob designer: your own mob, built on a vanilla one (its look and how it moves and fights).

Changes the name, health, speed, damage, size, gear and drops. The studio writes a function,
``data/<mod>/function(s)/spawn/<name>.mcfunction``, that summons it; "Try in game", events ("Spawn
one of my mobs") and commands (``/function <mod>:spawn/<name>``) all use it. Pure data: it works the
same on every loader. The summon data changed over the versions, so it is written per version.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from modstudio.core import versions
from modstudio.core.elements import ELEMENT_TYPES, ITEM_ID_RE, NAME_RE, Element, default_display_name, full_id

# id -> (friendly name, base health, base speed, base attack damage or None, can be a baby)
BASE_MOBS = {
    "minecraft:zombie": ("Zombie", 20, 0.23, 3.0, True),
    "minecraft:husk": ("Husk", 20, 0.23, 3.0, True),
    "minecraft:skeleton": ("Skeleton", 20, 0.25, None, False),
    "minecraft:spider": ("Spider", 16, 0.3, 2.0, False),
    "minecraft:creeper": ("Creeper", 20, 0.25, None, False),
    "minecraft:slime": ("Slime", 16, 0.2, None, False),
    "minecraft:piglin": ("Piglin", 16, 0.35, 5.0, True),
    "minecraft:vindicator": ("Vindicator", 24, 0.35, 5.0, False),
    "minecraft:iron_golem": ("Iron golem (friendly guard)", 100, 0.25, 15.0, False),
    "minecraft:wolf": ("Wolf", 8, 0.3, 4.0, True),
    "minecraft:cow": ("Cow", 10, 0.2, None, True),
    "minecraft:pig": ("Pig", 10, 0.25, None, True),
    "minecraft:sheep": ("Sheep", 8, 0.23, None, True),
    "minecraft:chicken": ("Chicken", 4, 0.25, None, True),
    "minecraft:villager": ("Villager", 20, 0.5, None, True),
    "minecraft:allay": ("Allay", 20, 0.1, None, False),
}


# Monsters vanish straight away on Peaceful difficulty.
HOSTILE = {"minecraft:zombie", "minecraft:husk", "minecraft:skeleton", "minecraft:spider", "minecraft:creeper",
           "minecraft:slime", "minecraft:piglin", "minecraft:vindicator"}


def _float(value, fallback: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def _snbt_string(text: str) -> str:
    return json.dumps(text)


@dataclass
class MobElement(Element):
    base: str = "minecraft:zombie"
    health: float = 20.0
    speed: float = 1.0  # times the base mob's speed
    attack_damage: float = 3.0
    size: float = 1.0  # 1.20.5+ only (the scale attribute)
    baby: bool = False
    glowing: bool = False
    show_name: bool = True
    main_hand: str = ""
    helmet: str = ""
    chestplate: str = ""
    drops: str = ""  # a loot table element of kind "mob"; "" keeps the base mob's drops
    type: str = "mob"

    kind_label = "Mob"

    def __post_init__(self):
        self.type = "mob"
        if not self.display_name:
            self.display_name = default_display_name(self.name)

    def validate(self) -> list[str]:
        problems = []
        if not NAME_RE.match(self.name):
            problems.append("Name must be lowercase letters, digits and _, starting with a letter.")
        if self.base not in BASE_MOBS:
            problems.append("Pick which mob it is based on.")
        if not 1 <= _float(self.health, 0) <= 1024:
            problems.append("Health must be between 1 and 1024 (a player has 20).")
        if not 0 <= _float(self.speed, -1) <= 5:
            problems.append("Speed must be between 0 and 5 times the normal speed.")
        if not 0 <= _float(self.attack_damage, -1) <= 100:
            problems.append("Attack damage must be between 0 and 100.")
        if not 0.1 <= _float(self.size, 0) <= 8:
            problems.append("Size must be between 0.1 and 8 times the normal size.")
        for label, item in (("Held item", self.main_hand), ("Helmet", self.helmet), ("Chestplate", self.chestplate)):
            if item and (item.startswith("#") or not ITEM_ID_RE.match(item)):
                problems.append(f"{label}: {item!r} is not an item id.")
        if self.drops and not NAME_RE.match(self.drops):
            problems.append("Drops must name one of your loot tables.")
        return problems

    # ---------------------------------------------------------------- summon data
    def can_resize(self, mc_version: str) -> bool:
        return versions.parse_mc_version(mc_version) >= (1, 20, 5)

    def summon_nbt(self, mod_id: str, mc_version: str) -> str:
        v = versions.parse_mc_version(mc_version)
        _label, _hp, base_speed, base_damage, can_be_baby = BASE_MOBS.get(self.base, BASE_MOBS["minecraft:zombie"])
        parts = []
        name = self.display_name or default_display_name(self.name)
        # 1.21.5 stores text as SNBT (a plain string works); before that it was a JSON string.
        parts.append(f"CustomName:{_snbt_string(name)}" if v >= (1, 21, 5)
                     else f"CustomName:{_snbt_string(json.dumps(name))}")
        if self.show_name:
            parts.append("CustomNameVisible:1b")
        parts.append("PersistenceRequired:1b")
        if self.glowing:
            parts.append("Glowing:1b")
        if self.baby and can_be_baby:
            parts.append("IsBaby:1b" if self.base in ("minecraft:zombie", "minecraft:husk", "minecraft:piglin")
                         else "Age:-24000")

        attributes = [("max_health", float(self.health)), ("movement_speed", round(base_speed * float(self.speed), 4))]
        if base_damage is not None:
            attributes.append(("attack_damage", float(self.attack_damage)))
        if self.can_resize(mc_version) and float(self.size) != 1.0:
            attributes.append(("scale", float(self.size)))
        if v < (1, 20, 5):
            attrs = [f'{{Name:"minecraft:generic.{a}",Base:{value}d}}' for a, value in attributes]
        elif v < (1, 21, 2):
            attrs = [f'{{id:"minecraft:generic.{a}",base:{value}d}}' for a, value in attributes]
        else:
            attrs = [f'{{id:"minecraft:{a}",base:{value}d}}' for a, value in attributes]
        parts.append(f"{'Attributes' if v < (1, 20, 5) else 'attributes'}:[{','.join(attrs)}]")
        parts.append(f"Health:{float(self.health)}f")

        def stack(item: str) -> str:
            count = "Count:1b" if v < (1, 20, 5) else "count:1"
            return f'{{id:"{full_id(item, mod_id)}",{count}}}' if item else "{}"

        if self.main_hand or self.helmet or self.chestplate:
            if v < (1, 21, 5):
                parts.append(f"HandItems:[{stack(self.main_hand)},{{}}]")
                parts.append(f"ArmorItems:[{{}},{{}},{stack(self.chestplate)},{stack(self.helmet)}]")
                parts.append("HandDropChances:[0.0f,0.0f]")
                parts.append("ArmorDropChances:[0.0f,0.0f,0.0f,0.0f]")
            else:
                gear = [f"{slot}:{stack(item)}" for slot, item in
                        (("mainhand", self.main_hand), ("head", self.helmet), ("chest", self.chestplate)) if item]
                parts.append(f"equipment:{{{','.join(gear)}}}")
                parts.append("drop_chances:{mainhand:0.0f,head:0.0f,chest:0.0f}")
        if self.drops:
            parts.append(f'DeathLootTable:"{mod_id}:entities/{self.drops}"')
        return "{" + ",".join(parts) + "}"

    def summon_command(self, mod_id: str, mc_version: str) -> str:
        return f"summon {self.base} ~ ~ ~ {self.summon_nbt(mod_id, mc_version)}"

    @property
    def function_path(self) -> str:
        return f"spawn/{self.name}"

    def data_files(self, mod_id: str, mc_version: str) -> dict[str, str]:
        folder = "functions" if versions.features(mc_version)["plural_data"] else "function"
        text = (f"# {self.display_name}: made in Minecraft Mod Studio's mob designer.\n"
                f"# Spawn it with /function {mod_id}:{self.function_path}\n"
                f"{self.summon_command(mod_id, mc_version)}\n")
        return {f"data/{mod_id}/{folder}/{self.function_path}.mcfunction": text}


ELEMENT_TYPES["mob"] = MobElement
