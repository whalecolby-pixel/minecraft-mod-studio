"""Loader-neutral mod elements (items and blocks), one JSON file each in ``elements/``.

An element file describes *what* to add, never *how* a loader adds it: template packs
turn the same file into Fabric (or later Forge/NeoForge) code and resources. Textures
the user picks are copied to ``elements/textures/<name>.png`` so the workspace stays
self-contained; elements without a texture get a generated placeholder.
"""

from __future__ import annotations

import json
import re
import shutil
import struct
import subprocess
import zlib
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

SCHEMA = 1
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
# Names the generated code already uses for its own fields.
RESERVED_NAMES = {"tab_key", "mod_tab", "blocks", "items", "tabs"}

# Vanilla creative tabs, plus "mod" for the mod's own tab.
CREATIVE_TABS = {
    "mod": "This mod's own tab",
    "building_blocks": "Building Blocks",
    "colored_blocks": "Colored Blocks",
    "natural_blocks": "Natural Blocks",
    "functional_blocks": "Functional Blocks",
    "redstone_blocks": "Redstone Blocks",
    "tools_and_utilities": "Tools & Utilities",
    "combat": "Combat",
    "food_and_drinks": "Food & Drinks",
    "ingredients": "Ingredients",
    "spawn_eggs": "Spawn Eggs",
}
RARITIES = ("common", "uncommon", "rare", "epic")
SOUNDS = ("stone", "wood", "gravel", "grass", "metal", "glass", "wool", "sand", "amethyst", "deepslate")
TOOLS = ("none", "pickaxe", "axe", "shovel", "hoe")
TOOL_LEVELS = ("any", "stone", "iron", "diamond")
DROPS = ("self", "item", "nothing")
RECIPE_TYPES = {
    "shaped": "Crafting table (shaped)",
    "shapeless": "Crafting table (shapeless)",
    "smelting": "Furnace",
    "blasting": "Blast furnace",
    "smoking": "Smoker",
    "campfire_cooking": "Campfire",
    "stonecutting": "Stonecutter",
}
COOKING_TYPES = ("smelting", "blasting", "smoking", "campfire_cooking")
# Item ids: "ruby" (this mod), "minecraft:diamond", or a tag such as "#minecraft:planks".
ITEM_ID_RE = re.compile(r"^#?([a-z0-9_.-]+:)?[a-z0-9_./-]+$")
# A Java class for an item or block made in your own code: "CableBlock" (in the mod's package),
# ".core.CableBlock" (under the mod's package) or "com.example.mymod.core.CableBlock".
JAVA_CLASS_RE = re.compile(r"^\.?[A-Za-z_$][\w$]*(\.[A-Za-z_$][\w$]*)*$")


def resolve_class(java_class: str, package: str) -> str:
    """The fully qualified name of ``java_class`` (see JAVA_CLASS_RE), or "" for none."""
    java_class = (java_class or "").strip()
    if not java_class:
        return ""
    if java_class.startswith("."):
        return package + java_class
    if "." not in java_class:
        return f"{package}.{java_class}"
    return java_class


def java_class_problems(java_class: str) -> list[str]:
    if java_class and not JAVA_CLASS_RE.match(java_class.strip()):
        return [f"Java class {java_class!r} must look like CableBlock, .core.CableBlock or "
                "com.example.mymod.core.CableBlock."]
    return []


def full_id(item: str, mod_id: str) -> str:
    """'ruby' -> 'mymod:ruby'; ids with a namespace (and tags) are kept."""
    item = item.strip()
    tag = item.startswith("#")
    bare = item[1:] if tag else item
    if ":" not in bare:
        bare = f"{mod_id}:{bare}"
    return ("#" if tag else "") + bare


class ElementError(ValueError):
    pass


@dataclass
class Element:
    name: str
    display_name: str
    creative_tab: str = "mod"
    type: str = ""
    schema: int = SCHEMA

    kind_label = "Element"
    # Set by the workspace when elements/models/<name>.json exists (not saved in the element file).
    custom_model = False
    # True only for things found in the mod's own code (see code_entries.py), never for elements.
    is_code = False

    def validate(self) -> list[str]:
        problems = []
        if not NAME_RE.match(self.name):
            problems.append("Registry name must be lowercase letters, digits and _, starting with a letter (e.g. ruby_ore).")
        elif self.name in RESERVED_NAMES:
            problems.append(f"{self.name!r} is used by the studio itself; pick another registry name.")
        if not self.display_name.strip():
            problems.append("Display name is required.")
        if self.creative_tab not in CREATIVE_TABS:
            problems.append(f"Unknown creative tab {self.creative_tab!r}.")
        return problems

    def to_json(self) -> dict:
        return asdict(self)


@dataclass
class ItemElement(Element):
    stack_size: int = 64
    rarity: str = "common"
    fire_resistant: bool = False
    # The Blockbench file the custom model was imported from (watched for changes).
    model_source: str = ""
    # plain, sword, pickaxe, axe, shovel or food (see core/item_java.py).
    item_kind: str = "plain"
    tool_tier: str = "iron"
    attack_damage: float = 3.0
    attack_speed: float = -2.4
    nutrition: int = 4
    saturation: float = 0.3
    always_edible: bool = False
    # Your own Item subclass (made with new MyItem(properties)); see resolve_class.
    java_class: str = ""
    type: str = "item"

    kind_label = "Item"

    def __post_init__(self):
        self.type = "item"

    def validate(self) -> list[str]:
        problems = super().validate()
        if not 1 <= int(self.stack_size) <= 99:
            problems.append("Stack size must be between 1 and 99.")
        if self.rarity not in RARITIES:
            problems.append(f"Rarity must be one of {', '.join(RARITIES)}.")
        from .item_java import ITEM_KINDS, TOOL_TIERS
        if self.item_kind not in ITEM_KINDS:
            problems.append(f"Item kind must be one of {', '.join(ITEM_KINDS)}.")
        if self.item_kind in ("sword", "pickaxe", "axe", "shovel"):
            if self.tool_tier not in TOOL_TIERS:
                problems.append(f"Tool material must be one of {', '.join(TOOL_TIERS)}.")
            if not 0 <= float(self.attack_damage) <= 100:
                problems.append("Attack damage must be between 0 and 100.")
            if not -4 <= float(self.attack_speed) <= 10:
                problems.append("Attack speed must be between -4 and 10 (swords are -2.4).")
        problems += java_class_problems(self.java_class)
        if self.java_class and self.item_kind != "plain":
            problems.append("An item with its own Java class must be the plain kind (your class decides the rest).")
        if self.item_kind == "food":
            if not 0 <= int(self.nutrition) <= 20:
                problems.append("Food points must be between 0 and 20 (bread is 5).")
            if not 0 <= float(self.saturation) <= 5:
                problems.append("Saturation must be between 0 and 5 (bread is 0.6).")
        return problems


@dataclass
class BlockElement(Element):
    creative_tab: str = "mod"
    hardness: float = 1.5
    resistance: float = 6.0
    sound: str = "stone"
    tool: str = "pickaxe"
    tool_level: str = "any"
    requires_tool: bool = True
    light_level: int = 0
    # What breaking the block drops: itself, another item, or nothing.
    drops: str = "self"
    drop_item: str = ""
    drop_min: int = 1
    drop_max: int = 1
    fortune: bool = False
    silk_touch: bool = True
    model_source: str = ""
    # Your own Block subclass (made with new MyBlock(properties)); see resolve_class.
    java_class: str = ""
    type: str = "block"

    kind_label = "Block"

    def __post_init__(self):
        self.type = "block"

    def validate(self) -> list[str]:
        problems = super().validate()
        if not 0 <= float(self.hardness) <= 100:
            problems.append("Hardness must be between 0 and 100 (stone is 1.5, obsidian 50).")
        if not 0 <= float(self.resistance) <= 3600000:
            problems.append("Blast resistance must be 0 or more (stone is 6, obsidian 1200).")
        if self.sound not in SOUNDS:
            problems.append(f"Sound must be one of {', '.join(SOUNDS)}.")
        if self.tool not in TOOLS:
            problems.append(f"Tool must be one of {', '.join(TOOLS)}.")
        if self.tool_level not in TOOL_LEVELS:
            problems.append(f"Tool level must be one of {', '.join(TOOL_LEVELS)}.")
        if self.requires_tool and self.tool == "none":
            problems.append("A block that needs a tool to drop must name the tool.")
        if not 0 <= int(self.light_level) <= 15:
            problems.append("Light level must be between 0 and 15.")
        problems += java_class_problems(self.java_class)
        if self.drops not in DROPS:
            problems.append(f"Drops must be one of {', '.join(DROPS)}.")
        if self.drops == "item":
            if not self.drop_item.strip() or self.drop_item.startswith("#") or not ITEM_ID_RE.match(self.drop_item):
                problems.append("Name the dropped item, e.g. ruby or minecraft:diamond.")
            if not 0 <= int(self.drop_min) <= int(self.drop_max) <= 64:
                problems.append("Drop amount must be 0 to 64, with the minimum not above the maximum.")
        return problems

    def loot_table(self, mod_id: str, components: bool = True) -> dict:
        """The block's loot table. ``components`` is False before 1.20.5 (older silk touch check)."""
        if self.drops == "nothing":
            return {"type": "minecraft:block", "pools": []}
        own = {"type": "minecraft:item", "name": f"{mod_id}:{self.name}"}
        if self.drops == "self":
            pool = {"rolls": 1, "entries": [own], "conditions": [{"condition": "minecraft:survives_explosion"}]}
            return {"type": "minecraft:block", "pools": [pool]}
        functions: list[dict] = []
        lo, hi = int(self.drop_min), int(self.drop_max)
        if (lo, hi) != (1, 1):
            count = float(lo) if lo == hi else {"type": "minecraft:uniform", "min": float(lo), "max": float(hi)}
            functions.append({"function": "minecraft:set_count", "count": count, "add": False})
        if self.fortune:
            functions.append({"function": "minecraft:apply_bonus", "enchantment": "minecraft:fortune",
                              "formula": "minecraft:ore_drops"})
        functions.append({"function": "minecraft:explosion_decay"})
        drop = {"type": "minecraft:item", "name": full_id(self.drop_item, mod_id), "functions": functions}
        if self.silk_touch:
            if components:
                silk = {"condition": "minecraft:match_tool", "predicate": {"predicates": {"minecraft:enchantments": [
                    {"enchantments": "minecraft:silk_touch", "levels": {"min": 1}}]}}}
            else:
                silk = {"condition": "minecraft:match_tool", "predicate": {"enchantments": [
                    {"enchantment": "minecraft:silk_touch", "levels": {"min": 1}}]}}
            entry = {"type": "minecraft:alternatives", "children": [{**own, "conditions": [silk]}, drop]}
        else:
            entry = drop
        return {"type": "minecraft:block", "pools": [{"rolls": 1, "bonus_rolls": 0, "entries": [entry]}]}


@dataclass
class RecipeElement(Element):
    """A crafting, cooking or stonecutting recipe. ``display_name`` is only a label in the studio."""

    recipe_type: str = "shaped"
    # Shaped: up to 3 rows of up to 3 characters; ``key`` maps each character to an item id.
    pattern: list[str] = field(default_factory=list)
    key: dict[str, str] = field(default_factory=dict)
    # Shapeless: 1-9 ingredients. Cooking and stonecutting: exactly one.
    ingredients: list[str] = field(default_factory=list)
    result: str = ""
    count: int = 1
    experience: float = 0.1
    cooking_time: int = 200
    creative_tab: str = "mod"
    type: str = "recipe"

    kind_label = "Recipe"

    def __post_init__(self):
        self.type = "recipe"
        if not self.display_name:
            self.display_name = default_display_name(self.name)

    def validate(self) -> list[str]:
        problems = []
        if not NAME_RE.match(self.name):
            problems.append("Recipe name must be lowercase letters, digits and _, starting with a letter.")
        if self.recipe_type not in RECIPE_TYPES:
            problems.append(f"Unknown recipe type {self.recipe_type!r}.")
            return problems
        if not self.result.strip() or self.result.startswith("#") or not ITEM_ID_RE.match(self.result):
            problems.append("The result must be an item, e.g. ruby_block or minecraft:diamond.")
        if not 1 <= int(self.count) <= 99:
            problems.append("Result count must be between 1 and 99.")
        bad = [i for i in self.used_items() if not ITEM_ID_RE.match(i)]
        if bad:
            problems.append("Not an item id: " + ", ".join(bad))
        if self.recipe_type == "shaped":
            rows = self.pattern
            if not rows or len(rows) > 3 or any(not 1 <= len(r) <= 3 for r in rows) or len({len(r) for r in rows}) != 1:
                problems.append("The pattern needs 1-3 rows, all the same width (1-3 characters).")
            symbols = {c for r in rows for c in r if c != " "}
            if not symbols:
                problems.append("The pattern is empty.")
            missing = sorted(symbols - set(self.key))
            if missing:
                problems.append("No item for pattern letter(s): " + ", ".join(missing))
            if any(len(k) != 1 or k == " " for k in self.key):
                problems.append("Pattern keys must be single characters other than space.")
        elif self.recipe_type == "shapeless":
            if not 1 <= len(self.ingredients) <= 9:
                problems.append("A shapeless recipe needs 1 to 9 ingredients.")
        elif len(self.ingredients) != 1:
            problems.append("This recipe needs exactly one ingredient.")
        if self.recipe_type in COOKING_TYPES and not 1 <= int(self.cooking_time) <= 32767:
            problems.append("Cooking time must be 1 to 32767 ticks (a furnace takes 200).")
        return problems

    def used_items(self) -> list[str]:
        if self.recipe_type == "shaped":
            symbols = {c for r in self.pattern for c in r}
            return [v for k, v in self.key.items() if k in symbols]
        return list(self.ingredients)

    def recipe_json(self, mod_id: str, style: str | bool = "string") -> dict:
        """The recipe file in one of three formats.

        ``"string"`` (1.21.2+): ingredients are "id" or "#tag" strings, result {"id", "count"}.
        ``"object"`` (1.20.5-1.21.1): ingredients are {"item": ...}/{"tag": ...}, result {"id", "count"}.
        ``"old"`` (1.20.1-1.20.4): object ingredients, result {"item", "count"}, cooking and
        stonecutting results are plain ids. ``True``/``False`` mean "object"/"string".
        """
        if isinstance(style, bool):
            style = "object" if style else "string"

        def ing(item: str):
            item = full_id(item, mod_id)
            if style != "string":
                return {"tag": item[1:]} if item.startswith("#") else {"item": item}
            return item

        kind = self.recipe_type
        result_id = full_id(self.result, mod_id)
        if style == "old":
            result: dict = {"item": result_id, "count": int(self.count)}
        else:
            result = {"id": result_id, "count": int(self.count)}
        data: dict = {"type": f"minecraft:{'crafting_' + kind if kind in ('shaped', 'shapeless') else kind}"}
        if kind == "shaped":
            symbols = {c for r in self.pattern for c in r}
            data.update(category="misc", pattern=list(self.pattern),
                        key={k: ing(v) for k, v in sorted(self.key.items()) if k in symbols}, result=result)
        elif kind == "shapeless":
            data.update(category="misc", ingredients=[ing(i) for i in self.ingredients], result=result)
        elif kind == "stonecutting":
            if style == "old":
                data.update(ingredient=ing(self.ingredients[0]), result=result_id, count=int(self.count))
            else:
                data.update(ingredient=ing(self.ingredients[0]), result=result)
        else:
            data.update(category="misc", ingredient=ing(self.ingredients[0]),
                        result=result_id if style == "old" else {"id": result_id},
                        experience=float(self.experience), cookingtime=int(self.cooking_time))
        return data


@dataclass
class SoundElement(Element):
    """A sound: elements/sounds/<name>.ogg, played with /playsound <mod>:<name>.

    ``display_name`` is the subtitle shown when subtitles are on.
    """

    volume: float = 1.0
    pitch: float = 1.0
    stream: bool = False
    type: str = "sound"

    kind_label = "Sound"

    def __post_init__(self):
        self.type = "sound"

    def validate(self) -> list[str]:
        problems = []
        if not NAME_RE.match(self.name):
            problems.append("Sound name must be lowercase letters, digits and _, starting with a letter.")
        if not self.display_name.strip():
            problems.append("A subtitle is required (shown when subtitles are on).")
        if not 0 < float(self.volume) <= 1:
            problems.append("Volume must be above 0 and at most 1.")
        if not 0.5 <= float(self.pitch) <= 2:
            problems.append("Pitch must be between 0.5 and 2.")
        return problems


ELEMENT_TYPES: dict[str, type[Element]] = {
    "item": ItemElement, "block": BlockElement, "recipe": RecipeElement, "sound": SoundElement,
}


def from_json(data: dict) -> Element:
    kind = data.get("type")
    cls = ELEMENT_TYPES.get(kind)
    if cls is None:
        raise ElementError(f"Unknown element type {kind!r}")
    known = {f.name for f in fields(cls)}
    element = cls(**{k: v for k, v in data.items() if k in known})
    return element


def default_display_name(name: str) -> str:
    return " ".join(part.capitalize() for part in name.split("_") if part)


# ------------------------------------------------------------------ storage
class ElementStore:
    """Reads and writes ``elements/*.json`` and ``elements/textures/*.png`` in a workspace."""

    def __init__(self, elements_dir: Path):
        self.dir = elements_dir

    @property
    def textures_dir(self) -> Path:
        return self.dir / "textures"

    @property
    def models_dir(self) -> Path:
        return self.dir / "models"

    @property
    def sounds_dir(self) -> Path:
        return self.dir / "sounds"

    def path_for(self, name: str) -> Path:
        return self.dir / f"{name}.json"

    def texture_for(self, name: str) -> Path:
        return self.textures_dir / f"{name}.png"

    def model_for(self, name: str) -> Path:
        return self.models_dir / f"{name}.json"

    def sound_for(self, name: str) -> Path:
        return self.sounds_dir / f"{name}.ogg"

    @property
    def structures_dir(self) -> Path:
        return self.dir / "structures"

    def structure_for(self, name: str) -> Path:
        return self.structures_dir / f"{name}.nbt"

    def extra_textures(self, name: str) -> list[Path]:
        """Second and later textures of an imported model: <name>_1.png, <name>_2.png, ..."""
        if not self.textures_dir.is_dir():
            return []
        pattern = re.compile(re.escape(name) + r"_\d+\.png$")
        return sorted(p for p in self.textures_dir.iterdir() if pattern.match(p.name))

    def load_all(self) -> list[Element]:
        """Every valid element, sorted by name. Broken files raise ElementError naming the file."""
        if not self.dir.is_dir():
            return []
        result = []
        for path in sorted(self.dir.glob("*.json")):
            try:
                element = from_json(json.loads(path.read_text(encoding="utf-8")))
            except (ValueError, TypeError) as exc:
                raise ElementError(f"{path.name}: {exc}") from exc
            problems = element.validate()
            if problems:
                raise ElementError(f"{path.name}: " + " ".join(problems))
            element.custom_model = element.type in ("item", "block") and self.model_for(element.name).exists()
            result.append(element)
        return result

    def load(self, name: str) -> Element:
        element = from_json(json.loads(self.path_for(name).read_text(encoding="utf-8")))
        element.custom_model = self.model_for(name).exists()
        return element

    def save(self, element: Element, texture_source: Path | None = None, old_name: str | None = None,
             sound_source: Path | None = None, structure_data: bytes | None = None) -> None:
        problems = element.validate()
        if problems:
            raise ElementError("\n".join(problems))
        if old_name != element.name and self.path_for(element.name).exists():
            raise ElementError(f"An element named {element.name!r} already exists.")
        if element.type == "sound" and sound_source is None and not (
                self.sound_for(old_name or element.name).exists()):
            raise ElementError("Choose a sound file (.ogg, or .wav/.mp3 if ffmpeg is installed).")
        if element.type == "structure" and structure_data is None and not (
                self.structure_for(old_name or element.name).exists()):
            raise ElementError("Choose a structure file (.nbt from a structure block, or .schem from WorldEdit).")
        self.dir.mkdir(parents=True, exist_ok=True)
        if structure_data is not None:
            self.structures_dir.mkdir(parents=True, exist_ok=True)
            self.structure_for(element.name).write_bytes(structure_data)
        if texture_source is not None:
            data = Path(texture_source).read_bytes()
            if not data.startswith(PNG_MAGIC):
                raise ElementError("The texture must be a PNG image.")
            self.textures_dir.mkdir(parents=True, exist_ok=True)
            self.texture_for(element.name).write_bytes(data)
        if sound_source is not None:
            self.sounds_dir.mkdir(parents=True, exist_ok=True)
            convert_to_ogg(Path(sound_source), self.sound_for(element.name))
        if old_name and old_name != element.name:
            moves = [(self.model_for(old_name), self.model_for(element.name))]
            if texture_source is None:
                moves.append((self.texture_for(old_name), self.texture_for(element.name)))
            if sound_source is None:
                moves.append((self.sound_for(old_name), self.sound_for(element.name)))
            if structure_data is None:
                moves.append((self.structure_for(old_name), self.structure_for(element.name)))
            for extra in self.extra_textures(old_name):
                suffix = extra.name[len(old_name):]
                moves.append((extra, self.textures_dir / f"{element.name}{suffix}"))
            for source, target in moves:
                if source.exists():
                    if source == self.model_for(old_name):
                        text = source.read_text(encoding="utf-8").replace(
                            '"{TEX}' + old_name, '"{TEX}' + element.name)
                        target.write_text(text, encoding="utf-8")
                        source.unlink()
                    else:
                        source.replace(target)
            self.delete(old_name)
        self.path_for(element.name).write_text(json.dumps(element.to_json(), indent=2) + "\n", encoding="utf-8")

    def remove_model(self, name: str) -> None:
        for path in [self.model_for(name), *self.extra_textures(name)]:
            if path.exists():
                path.unlink()

    def delete(self, name: str) -> None:
        self.remove_model(name)
        for path in (self.path_for(name), self.texture_for(name), self.sound_for(name), self.structure_for(name)):
            if path.exists():
                path.unlink()


# ------------------------------------------------------------------- sounds
OGG_MAGIC = b"OggS"


def convert_to_ogg(source: Path, target: Path) -> None:
    """Copy an .ogg, or convert any other audio file with ffmpeg (mono, so it plays at a position)."""
    data = source.read_bytes()
    if data.startswith(OGG_MAGIC):
        target.write_bytes(data)
        return
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ElementError(f"{source.name} is not an .ogg file. Install ffmpeg to convert it automatically "
                           "(https://ffmpeg.org/download.html), or convert it to .ogg yourself.")
    proc = subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(source), "-vn", "-ac", "1",
                           "-c:a", "libvorbis", "-q:a", "5", str(target)], capture_output=True, text=True)
    if proc.returncode != 0 or not target.exists():
        raise ElementError(f"ffmpeg could not convert {source.name}: {proc.stderr.strip()[-400:]}")


# ------------------------------------------------------- placeholder texture
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def placeholder_png(name: str, kind: str) -> bytes:
    """A 16x16 PNG with a colour picked from the name, so each element looks different.

    Items get a rounded gem shape on a transparent background; blocks get a full
    bordered square.
    """
    seed = zlib.crc32(name.encode())
    base = ((seed >> 16) & 0xFF | 0x40, (seed >> 8) & 0xFF | 0x40, seed & 0xFF | 0x40)
    dark = tuple(max(0, c - 70) for c in base)
    light = tuple(min(255, c + 60) for c in base)
    rows = []
    for y in range(16):
        row = bytearray([0])  # filter: none
        for x in range(16):
            if kind == "block":
                edge = x in (0, 15) or y in (0, 15)
                speck = (x * 7 + y * 13 + seed) % 11 == 0
                color = dark if edge else light if speck else base
                row += bytes((*color, 255))
            else:
                dx, dy = abs(x - 7.5), abs(y - 7.5)
                if dx + dy <= 7:
                    color = dark if dx + dy > 5.5 else light if x < 7 and y < 7 else base
                    row += bytes((*color, 255))
                else:
                    row += bytes((0, 0, 0, 0))
        rows.append(bytes(row))
    header = struct.pack(">IIBBBBB", 16, 16, 8, 6, 0, 0, 0)  # 8-bit RGBA
    return (PNG_MAGIC + _png_chunk(b"IHDR", header) + _png_chunk(b"IDAT", zlib.compress(b"".join(rows)))
            + _png_chunk(b"IEND", b""))


# Designer elements (Milestone 7) live in their own module; register them here so
# from_json and ElementStore know them.
import modstudio.core.designers  # noqa: E402,F401
import modstudio.core.data_elements  # noqa: E402,F401


def default_texture(element: Element) -> bytes:
    """The picture an element gets before someone picks or paints one."""
    kind = getattr(element, "item_kind", "plain")
    if element.type == "item" and kind in ("sword", "pickaxe", "axe", "shovel", "food"):
        from modstudio.core import pixel_art
        return pixel_art.picture(kind, "#d94a6a" if kind == "food" else "#9fb7c9")
    return placeholder_png(element.name, element.type)
import modstudio.core.config_element  # noqa: E402,F401
import modstudio.core.mob_element  # noqa: E402,F401
import modstudio.core.worldgen  # noqa: E402,F401
import modstudio.core.code_content  # noqa: E402,F401
