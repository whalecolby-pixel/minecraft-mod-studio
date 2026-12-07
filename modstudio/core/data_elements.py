"""Data-only elements: loot tables and advancements. They are plain JSON files in the mod's data
folder, written by the workspace for the project's Minecraft version (no Java code needed).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from modstudio.core import versions
from modstudio.core.elements import ELEMENT_TYPES, ITEM_ID_RE, NAME_RE, Element, default_display_name, full_id

# ======================================================================= loot tables
LOOT_KINDS = {
    # kind -> (label, loot table type, folder under loot_table(s)/)
    "chest": ("A chest's contents", "minecraft:chest", "chests"),
    "gift": ("A gift or reward", "minecraft:gift", "gameplay"),
    "mob": ("What a mob drops", "minecraft:entity", "entities"),
}


def _number(lo: int, hi: int):
    return lo if lo == hi else {"type": "minecraft:uniform", "min": lo, "max": hi}


@dataclass
class LootTableElement(Element):
    """Pools of weighted items. ``pools``: [{"rolls_min", "rolls_max", "entries": [{"item", "weight",
    "min", "max"}]}]; an entry with item "" is "nothing" (lowers the chance of the others)."""

    kind: str = "chest"
    pools: list[dict] = field(default_factory=list)
    type: str = "loot"

    kind_label = "Loot table"

    def __post_init__(self):
        self.type = "loot"
        if not self.display_name:
            self.display_name = default_display_name(self.name)
        if not self.pools:
            self.pools = [{"rolls_min": 1, "rolls_max": 3, "entries": []}]

    def validate(self) -> list[str]:
        problems = []
        if not NAME_RE.match(self.name):
            problems.append("Name must be lowercase letters, digits and _, starting with a letter.")
        if self.kind not in LOOT_KINDS:
            problems.append(f"Unknown loot table kind {self.kind!r}.")
        if not self.pools:
            problems.append("Add at least one pool.")
        for i, pool in enumerate(self.pools, 1):
            try:
                lo, hi = int(pool.get("rolls_min", 1)), int(pool.get("rolls_max", 1))
            except (TypeError, ValueError):
                problems.append(f"Pool {i}: rolls must be whole numbers.")
                continue
            if not 0 <= lo <= hi <= 64:
                problems.append(f"Pool {i}: rolls must be 0 to 64, the lowest not above the highest.")
            entries = pool.get("entries", [])
            if not any(e.get("item") for e in entries):
                problems.append(f"Pool {i}: add at least one item.")
            for e in entries:
                item = str(e.get("item", "")).strip()
                if item and (item.startswith("#") or not ITEM_ID_RE.match(item)):
                    problems.append(f"Pool {i}: {item!r} is not an item id.")
                try:
                    weight, lo, hi = int(e.get("weight", 1)), int(e.get("min", 1)), int(e.get("max", 1))
                except (TypeError, ValueError):
                    problems.append(f"Pool {i}: weights and amounts must be whole numbers.")
                    continue
                if not 1 <= weight <= 1000:
                    problems.append(f"Pool {i}: weights must be 1 to 1000.")
                if not 1 <= lo <= hi <= 64:
                    problems.append(f"Pool {i}: amounts must be 1 to 64, the lowest not above the highest.")
        return problems

    @property
    def table_id_path(self) -> str:
        return f"{LOOT_KINDS[self.kind][2]}/{self.name}"

    def loot_json(self, mod_id: str) -> dict:
        pools = []
        for pool in self.pools:
            entries = []
            for e in pool.get("entries", []):
                item = str(e.get("item", "")).strip()
                weight = int(e.get("weight", 1))
                if not item:
                    entries.append({"type": "minecraft:empty", "weight": weight})
                    continue
                entry: dict = {"type": "minecraft:item", "name": full_id(item, mod_id), "weight": weight}
                lo, hi = int(e.get("min", 1)), int(e.get("max", 1))
                if (lo, hi) != (1, 1):
                    entry["functions"] = [{"function": "minecraft:set_count", "count": _number(lo, hi)}]
                entries.append(entry)
            pools.append({"rolls": _number(int(pool.get("rolls_min", 1)), int(pool.get("rolls_max", 1))),
                          "entries": entries})
        return {"type": LOOT_KINDS[self.kind][1], "pools": pools}

    def data_files(self, mod_id: str, mc_version: str) -> dict[str, dict]:
        folder = versions.data_dirs(mc_version)["loot_table"]
        return {f"data/{mod_id}/{folder}/{self.table_id_path}.json": self.loot_json(mod_id)}


# ====================================================================== advancements
FRAMES = {"task": "Task (normal)", "goal": "Goal (rounded)", "challenge": "Challenge (fancy, purple)"}
ADV_TRIGGERS = {
    # trigger -> (label, what the target is: item / entity / dimension / "")
    "obtain_item": ("Get an item", "item"),
    "kill_mob": ("Kill a mob", "entity"),
    "eat_item": ("Eat or drink something", "item"),
    "enter_dimension": ("Go to a dimension", "dimension"),
    "join": ("Join the world", ""),
}
DIMENSION_IDS = {"minecraft:overworld": "The Overworld", "minecraft:the_nether": "The Nether",
                 "minecraft:the_end": "The End"}
BACKGROUNDS = ("stone", "adventure", "end", "husbandry", "nether")


@dataclass
class AdvancementElement(Element):
    title: str = ""
    description: str = ""
    icon: str = "minecraft:diamond"
    frame: str = "task"
    parent: str = ""  # another advancement of this mod; empty = the first one of a new tab
    background: str = "stone"
    trigger: str = "obtain_item"
    target: str = "minecraft:diamond"
    xp: int = 0
    toast: bool = True
    announce: bool = True
    hidden: bool = False
    type: str = "advancement"

    kind_label = "Advancement"

    def __post_init__(self):
        self.type = "advancement"
        if not self.display_name:
            self.display_name = self.title or default_display_name(self.name)
        if not self.title:
            self.title = self.display_name

    def validate(self) -> list[str]:
        problems = []
        if not NAME_RE.match(self.name):
            problems.append("Name must be lowercase letters, digits and _, starting with a letter.")
        if not self.title.strip():
            problems.append("Give it a title.")
        if self.frame not in FRAMES:
            problems.append(f"Frame must be one of {', '.join(FRAMES)}.")
        if self.trigger not in ADV_TRIGGERS:
            problems.append(f"Unknown trigger {self.trigger!r}.")
        elif ADV_TRIGGERS[self.trigger][1] in ("item", "entity") and (
                not ITEM_ID_RE.match(self.target) or self.target.startswith("#")):
            problems.append(f"{self.target!r} is not a {ADV_TRIGGERS[self.trigger][1]} id.")
        elif self.trigger == "enter_dimension" and not ITEM_ID_RE.match(self.target):
            problems.append("Pick a dimension.")
        if not ITEM_ID_RE.match(self.icon) or self.icon.startswith("#"):
            problems.append("The icon must be an item id, e.g. minecraft:diamond or ruby.")
        if self.parent and (self.parent == self.name or not NAME_RE.match(self.parent)):
            problems.append("The parent must be another advancement of this mod.")
        if self.background not in BACKGROUNDS:
            problems.append("Unknown background.")
        if not 0 <= int(self.xp) <= 100000:
            problems.append("Experience must be 0 or more.")
        return problems

    def advancement_json(self, mod_id: str, mc_version: str) -> dict:
        v = versions.parse_mc_version(mc_version)
        icon_key = "id" if v >= (1, 20, 5) else "item"
        display: dict = {
            "icon": {icon_key: full_id(self.icon, mod_id)},
            "title": self.title,
            "description": self.description,
            "frame": self.frame,
            "show_toast": bool(self.toast),
            "announce_to_chat": bool(self.announce),
            "hidden": bool(self.hidden),
        }
        if not self.parent:
            display["background"] = (f"minecraft:gui/advancements/backgrounds/{self.background}" if v >= (1, 21, 5)
                                     else f"minecraft:textures/gui/advancements/backgrounds/{self.background}.png")
        target = full_id(self.target, mod_id) if self.target else ""
        if self.trigger == "obtain_item":
            criterion = {"trigger": "minecraft:inventory_changed", "conditions": {"items": [{"items": [target]}]}}
        elif self.trigger == "kill_mob":
            criterion = {"trigger": "minecraft:player_killed_entity", "conditions": {"entity": {"type": target}}}
        elif self.trigger == "eat_item":
            criterion = {"trigger": "minecraft:consume_item", "conditions": {"item": {"items": [target]}}}
        elif self.trigger == "enter_dimension":
            criterion = {"trigger": "minecraft:changed_dimension", "conditions": {"to": self.target}}
        else:
            criterion = {"trigger": "minecraft:tick"}
        data: dict = {"display": display, "criteria": {"done": criterion}}
        if self.parent:
            data["parent"] = f"{mod_id}:{self.parent}"
        if int(self.xp):
            data["rewards"] = {"experience": int(self.xp)}
        return data

    def data_files(self, mod_id: str, mc_version: str) -> dict[str, dict]:
        folder = "advancements" if versions.features(mc_version)["plural_data"] else "advancement"
        return {f"data/{mod_id}/{folder}/{self.name}.json": self.advancement_json(mod_id, mc_version)}


DATA_TYPES = {"loot": LootTableElement, "advancement": AdvancementElement}
ELEMENT_TYPES.update(DATA_TYPES)


def check_parents(elements: list[Element]) -> list[str]:
    """Advancements whose parent is missing, or that form a loop."""
    advancements = {e.name: e for e in elements if e.type == "advancement"}
    problems = []
    for adv in advancements.values():
        seen = {adv.name}
        parent = adv.parent
        while parent:
            if parent not in advancements:
                problems.append(f"{adv.name}: its parent {parent!r} does not exist.")
                break
            if parent in seen:
                problems.append(f"{adv.name}: its parents go round in a circle.")
                break
            seen.add(parent)
            parent = advancements[parent].parent
    return problems
