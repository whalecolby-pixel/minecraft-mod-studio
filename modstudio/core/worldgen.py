"""World generation: your own biomes, dimensions and structures. All pure data, the same on every loader.

* A **biome** starts from a vanilla biome (its trees, plants, ores and mobs, exactly as that Minecraft
  version has them, from data/vanilla_biomes.json) and changes its colours, weather and mobs.
* A **dimension** is a world of its own: a terrain style (normal, floating islands, caves, nether-like,
  flat...) filled with one or more biomes. Players get there with the "Go to a dimension" event action
  or ``/execute in <mod>:<name> run spreadplayers ...``.
* A **structure** is a build saved with a structure block (.nbt) or WorldEdit (.schem). It can be
  placed with an event action or ``/place template``, and can generate naturally in chosen biomes.

The JSON formats changed over the versions (1.21.11 moved biome sky and fog colours into
"attributes" and wrote colours as "#rrggbb"; 1.21 renamed the structure folder), so every file is
written per version.
"""

from __future__ import annotations

import functools
import json
import re
import zlib
from dataclasses import dataclass, field

from modstudio.core import nbt, versions
from modstudio.core.elements import ELEMENT_TYPES, NAME_RE, Element, ElementError, default_display_name
from modstudio.core.paths import DATA_DIR

# Vanilla biome -> what it is like (shown in the biome designer).
BASE_BIOMES = {
    "plains": "Plains: grass, flowers, the odd tree",
    "forest": "Forest: oak and birch trees",
    "desert": "Desert: sand, cactus, no rain",
    "snowy_plains": "Snowy plains: snow and ice",
    "cherry_grove": "Cherry grove: pink cherry trees",
    "mushroom_fields": "Mushroom fields: giant mushrooms, no monsters",
    "badlands": "Badlands: red sand and terracotta",
    "crimson_forest": "Crimson forest (Nether): red fungus trees",
    "end_highlands": "End highlands: chorus plants",
}
WEATHER = {"base": "Same as the base biome", "rain": "Rain", "snow": "Snow", "none": "Never rains"}
MOBS = {"base": "Same as the base biome", "no_monsters": "No monsters", "none": "No mobs at all"}
COLOR_FIELDS = ("sky_color", "fog_color", "water_color", "grass_color", "foliage_color")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

# terrain -> (label, noise settings, dimension type, spread range, "under" height or None,
#             fallback height or None). Travel uses /spreadplayers, which finds dry, safe ground within
#             the range around 0, 0 (bigger ranges look at more chunks). If there is none (all ocean),
#             the player drops in from the fallback height with slow falling instead.
TERRAINS = {
    "normal": ("Normal hills and valleys", "minecraft:overworld", "minecraft:overworld", 48, None, 200),
    "amplified": ("Huge mountains (amplified)", "minecraft:amplified", "minecraft:overworld", 48, None, 300),
    "floating_islands": ("Floating islands", "minecraft:floating_islands", "minecraft:overworld", 96, None, 200),
    "caves": ("One giant cave", "minecraft:caves", "minecraft:overworld_caves", 48, 180, None),
    "nether": ("Like the Nether (lava sea, ceiling)", "minecraft:nether", "minecraft:the_nether", 48, 120, None),
    "end": ("End islands", "minecraft:end", "minecraft:overworld", 96, None, 100),
    "flat": ("Flat (like a superflat world)", "", "minecraft:overworld", 8, None, None),
}
VANILLA_TRAVEL = {"minecraft:overworld": (48, None, 200), "minecraft:the_nether": (48, 120, None),
                  "minecraft:the_end": (16, None, 100)}
VANILLA_DIMENSIONS = {"minecraft:overworld": "The Overworld", "minecraft:the_nether": "The Nether",
                      "minecraft:the_end": "The End"}
MAX_BIOMES = 6

# Where a structure can generate: a biome tag, one of your biomes or a vanilla biome id.
STRUCTURE_PLACES = {
    "#minecraft:is_overworld": "Anywhere in the Overworld",
    "#minecraft:is_forest": "Forests",
    "#minecraft:is_mountain": "Mountains",
    "#minecraft:is_ocean": "Oceans (on the sea floor)",
    "#minecraft:is_nether": "The Nether",
    "minecraft:plains": "Plains",
    "minecraft:desert": "Desert",
    "minecraft:snowy_plains": "Snowy plains",
}
# rarity -> (label, spacing, separation) in chunks
RARITY = {"rare": ("Rare", 48, 16), "normal": ("Sometimes", 32, 8), "common": ("Often", 16, 4)}
MAX_STRUCTURE = 64  # blocks along any side (bigger builds lag world generation)

# Minecraft version -> its data version (structure files from newer versions cannot be loaded).
DATA_VERSIONS = {
    "1.20.1": 3465, "1.20.2": 3578, "1.20.3": 3698, "1.20.4": 3700, "1.20.5": 3837, "1.20.6": 3839,
    "1.21": 3953, "1.21.1": 3955, "1.21.2": 4080, "1.21.3": 4082, "1.21.4": 4189, "1.21.5": 4325,
    "1.21.6": 4435, "1.21.7": 4438, "1.21.8": 4440, "1.21.9": 4554, "1.21.10": 4556, "1.21.11": 4671,
    "26.1": 4786, "26.1.1": 4788, "26.1.2": 4790,
}


def attributes_era(mc_version: str) -> bool:
    """1.21.11+: biome and dimension visuals live in "attributes" and colours are "#rrggbb"."""
    return versions.parse_mc_version(mc_version) >= (1, 21, 11)


@functools.lru_cache(maxsize=1)
def _vanilla_biomes() -> dict:
    return json.loads((DATA_DIR / "vanilla_biomes.json").read_text(encoding="utf-8"))["biomes"]


def vanilla_biome(name: str, mc_version: str) -> dict:
    """The vanilla biome JSON for that version (the newest known one for versions newer than the data)."""
    entries = _vanilla_biomes()[name]
    v = versions.parse_mc_version(mc_version)
    chosen = entries[0][1]
    for first, data in entries:
        if versions.parse_mc_version(first) <= v:
            chosen = data
    return json.loads(json.dumps(chosen))


def base_color(name: str, color: str, mc_version: str = versions.NEWEST_TESTED) -> str:
    """The base biome's colour as "#rrggbb", or "" when it has none (grass and leaves use the climate)."""
    data = vanilla_biome(name, mc_version)
    if attributes_era(mc_version):
        value = (data.get("attributes", {}).get(f"minecraft:visual/{color}") if color in ("sky_color", "fog_color")
                 else data.get("effects", {}).get(color))
        if value is None and color == "fog_color":
            return "#c0d8ff"
        return value or ""
    value = data.get("effects", {}).get(color)
    return f"#{value:06x}" if isinstance(value, int) else ""


def _color_value(hex_color: str, mc_version: str):
    return hex_color.lower() if attributes_era(mc_version) else int(hex_color[1:], 16)


NETHER_BIOMES = {"crimson_forest", "warped_forest", "soul_sand_valley", "nether_wastes", "basalt_deltas"}
END_BIOMES = {"end_highlands", "end_midlands", "small_end_islands", "end_barrens", "the_end"}


def realm(biome: str) -> str:
    """"overworld", "nether" or "end": biomes from different realms cannot share a dimension, because
    Minecraft must put all of a dimension's trees and plants in one order."""
    name = biome.split(":")[-1]
    return "nether" if name in NETHER_BIOMES else "end" if name in END_BIOMES else "overworld"


def mixed_realms(biomes: list[str], my_biomes: dict[str, str]) -> bool:
    """``my_biomes``: your biome names -> the vanilla biome each starts from."""
    return len({realm(my_biomes.get(b, b)) for b in biomes}) > 1


def full_ref(name: str, mod_id: str) -> str:
    return name if ":" in name or name.startswith("#") else f"{mod_id}:{name}"


# ======================================================================= biome
@dataclass
class BiomeElement(Element):
    base: str = "plains"
    sky_color: str = ""
    fog_color: str = ""
    water_color: str = ""
    grass_color: str = ""
    foliage_color: str = ""
    weather: str = "base"
    mobs: str = "base"
    type: str = "biome"

    kind_label = "Biome"

    def __post_init__(self):
        self.type = "biome"
        if not self.display_name:
            self.display_name = default_display_name(self.name)

    def validate(self) -> list[str]:
        problems = super().validate()
        if self.base not in BASE_BIOMES:
            problems.append("Pick which Minecraft biome it starts from.")
        for name in COLOR_FIELDS:
            value = getattr(self, name)
            if value and not COLOR_RE.match(value):
                problems.append(f"{name.replace('_', ' ').capitalize()} must look like #66cc33.")
        if self.weather not in WEATHER:
            problems.append("Unknown weather.")
        if self.mobs not in MOBS:
            problems.append("Unknown mob setting.")
        return problems

    def biome_json(self, mc_version: str) -> dict:
        data = vanilla_biome(self.base, mc_version)
        effects = data.setdefault("effects", {})
        new = attributes_era(mc_version)
        for name in COLOR_FIELDS:
            value = getattr(self, name)
            if not value:
                continue
            if new and name in ("sky_color", "fog_color"):
                data.setdefault("attributes", {})[f"minecraft:visual/{name}"] = _color_value(value, mc_version)
            else:
                effects[name] = _color_value(value, mc_version)
        if self.weather == "none":
            data["has_precipitation"] = False
        elif self.weather == "rain":
            data["has_precipitation"] = True
            if data.get("temperature", 0.8) < 0.15 or data.get("temperature", 0.8) > 1.0:
                data["temperature"] = 0.8
            if data.get("downfall", 0.4) <= 0:
                data["downfall"] = 0.4
        elif self.weather == "snow":
            data["has_precipitation"] = True
            data["temperature"] = 0.0
            data["downfall"] = max(data.get("downfall", 0.5), 0.5)
            data.pop("temperature_modifier", None)
        if self.mobs != "base":
            spawners = data.setdefault("spawners", {})
            keep = () if self.mobs == "none" else ("creature", "ambient", "water_creature", "water_ambient",
                                                   "underground_water_creature", "axolotls")
            for category in list(spawners):
                if category not in keep:
                    spawners[category] = []
            if self.mobs == "none":
                data["spawn_costs"] = {}
        return data

    def data_files(self, mod_id: str, mc_version: str) -> dict:
        return {f"data/{mod_id}/worldgen/biome/{self.name}.json": self.biome_json(mc_version)}


# =================================================================== dimension
@dataclass
class DimensionElement(Element):
    terrain: str = "normal"
    biomes: list = field(default_factory=lambda: ["minecraft:plains"])
    type: str = "dimension"

    kind_label = "Dimension"

    def __post_init__(self):
        self.type = "dimension"
        if not self.display_name:
            self.display_name = default_display_name(self.name)

    def validate(self) -> list[str]:
        problems = super().validate()
        if self.terrain not in TERRAINS:
            problems.append("Pick a terrain style.")
        if not self.biomes:
            problems.append("Add at least one biome.")
        if len(self.biomes) > MAX_BIOMES:
            problems.append(f"A dimension can have up to {MAX_BIOMES} biomes.")
        for biome in self.biomes:
            if not isinstance(biome, str) or not (NAME_RE.match(biome) or re.match(r"^minecraft:[a-z_]+$", biome)):
                problems.append(f"{biome!r} is not one of your biomes or a Minecraft biome.")
        return problems

    @property
    def dimension_id_path(self) -> str:
        return self.name

    def dimension_json(self, mod_id: str) -> dict:
        _label, noise, dim_type, *_travel = TERRAINS[self.terrain]
        biomes = [full_ref(b, mod_id) for b in self.biomes]
        if self.terrain == "flat":
            generator = {"type": "minecraft:flat", "settings": {
                "biome": biomes[0],
                "layers": [{"block": "minecraft:bedrock", "height": 1}, {"block": "minecraft:stone", "height": 3},
                           {"block": "minecraft:dirt", "height": 2}, {"block": "minecraft:grass_block", "height": 1}],
                "lakes": False, "features": True, "structure_overrides": []}}
        else:
            source = ({"type": "minecraft:fixed", "biome": biomes[0]} if len(biomes) == 1 else
                      {"type": "minecraft:checkerboard", "biomes": biomes, "scale": 3})
            generator = {"type": "minecraft:noise", "settings": noise, "biome_source": source}
        return {"type": dim_type, "generator": generator}

    @property
    def function_path(self) -> str:
        return f"go/{self.name}"

    def data_files(self, mod_id: str, mc_version: str) -> dict:
        folder = "functions" if versions.features(mc_version)["plural_data"] else "function"
        go = (f"# Takes the player to {self.display_name} (near 0, 0, on safe ground).\n"
              f"# Made in Minecraft Mod Studio. Use it with /execute as <player> run function {mod_id}:{self.function_path}\n"
              + "".join(c + "\n" for c in go_to_commands(self.name, mod_id, self.terrain, mc_version)))
        return {f"data/{mod_id}/dimension/{self.name}.json": self.dimension_json(mod_id),
                f"data/{mod_id}/{folder}/{self.function_path}.mcfunction": go}


def go_to_commands(dimension: str, mod_id: str, terrain: str = "normal", mc_version: str = "") -> list[str]:
    """Commands that move @s to a safe spot near 0, 0 in a dimension.

    ``terrain`` is the terrain of your own dimension (so a nether-like world lands below its ceiling).
    Before 1.20.2 (seen on Forge 1.20.1) /spreadplayers can leave a mob in its own dimension, so
    there @s is first moved with /tp, and players are then spread out inside the new dimension.
    """
    full = full_ref(dimension, mod_id)
    if full in VANILLA_TRAVEL:
        spread, under, fallback = VANILLA_TRAVEL[full]
    else:
        _l, _n, _t, spread, under, fallback = TERRAINS.get(terrain, TERRAINS["normal"])
    height = f"under {under} " if under else ""
    if mc_version and versions.parse_mc_version(mc_version) < (1, 20, 2):
        landing = fallback or (under - 20 if under else 100)
        return [f"execute in {full} run tp @s 0 {landing} 0",
                f"execute at @s[type=minecraft:player] run spreadplayers 0 0 0 {spread} {height}false @s",
                "effect give @s[type=minecraft:player] minecraft:slow_falling 10 0 true"]
    commands = [f"execute in {full} run spreadplayers 0 0 0 {spread} {height}false @s"]
    if fallback:
        # Only players: a mob moved to another dimension is a new copy, so @s would name the old one.
        commands += [f"execute at @s[type=minecraft:player] unless dimension {full} run "
                     "effect give @s minecraft:slow_falling 30 0 true",
                     f"execute at @s[type=minecraft:player] unless dimension {full} in {full} run "
                     f"tp @s 0 {fallback} 0"]
    return commands


# =================================================================== structure
def _parse_state(text: str) -> dict:
    name, _, props = text.partition("[")
    entry = {"Name": name if ":" in name else f"minecraft:{name}"}
    props = props.rstrip("]")
    if props:
        entry["Properties"] = dict(part.split("=", 1) for part in props.split(",") if "=" in part)
    return entry


def _varints(data) -> list[int]:
    out, value, shift = [], 0, 0
    for byte in data:
        byte &= 0xFF
        value |= (byte & 0x7F) << shift
        if byte & 0x80:
            shift += 7
            if shift > 35:
                raise ElementError("The schematic's block data is broken.")
        else:
            out.append(value)
            value, shift = 0, 0
    return out


def schem_to_structure(root: dict) -> dict:
    """Convert a WorldEdit/Sponge schematic (version 2 or 3) to a structure file's data."""
    schem = root.get("Schematic", root)
    if "Blocks" in schem:  # version 3
        palette = schem["Blocks"].get("Palette", {})
        data = schem["Blocks"].get("Data", [])
        block_entities = schem["Blocks"].get("BlockEntities", [])
    else:
        palette = schem.get("Palette", {})
        data = schem.get("BlockData", [])
        block_entities = schem.get("BlockEntities", [])
    if not palette or "Width" not in schem:
        raise ElementError("This .schem file has no blocks (only WorldEdit / Sponge schematics are supported).")
    width, height, length = (int(nbt.num(schem[k])) for k in ("Width", "Height", "Length"))
    by_index = {int(nbt.num(i)): state for state, i in palette.items()}
    states, remap = [], {}
    for index in sorted(by_index):
        remap[index] = len(states)
        states.append(_parse_state(by_index[index]))
    extras = {}
    for entity in block_entities:
        pos = tuple(int(p) for p in entity.get("Pos", ()))
        if len(pos) != 3:
            continue
        payload = dict(entity.get("Data", {})) if "Data" in entity else {
            k: v for k, v in entity.items() if k not in ("Pos", "Id")}
        payload["id"] = entity.get("Id", payload.get("id", ""))
        extras[pos] = payload
    blocks = nbt.NbtList([], nbt.COMPOUND)
    for i, state in enumerate(_varints(data)):
        x = i % width
        z = (i // width) % length
        y = i // (width * length)
        if state not in remap:
            raise ElementError("The schematic's block data does not match its palette.")
        block = {"pos": nbt.NbtList([nbt.Int(x), nbt.Int(y), nbt.Int(z)], nbt.INT), "state": nbt.Int(remap[state])}
        if (x, y, z) in extras:
            block["nbt"] = extras[(x, y, z)]
        blocks.append(block)
    data_version = int(nbt.num(schem.get("DataVersion", DATA_VERSIONS["1.20.1"])))
    return {
        "DataVersion": nbt.Int(data_version),
        "size": nbt.NbtList([nbt.Int(width), nbt.Int(height), nbt.Int(length)], nbt.INT),
        "palette": nbt.NbtList(states, nbt.COMPOUND),
        "blocks": blocks,
        "entities": nbt.NbtList([], nbt.COMPOUND),
    }


@dataclass
class StructureInfo:
    size: tuple[int, int, int]
    blocks: int
    data_version: int
    namespaces: set[str]


def read_structure(data: bytes) -> tuple[bytes, StructureInfo]:
    """Check a .nbt or .schem file. Returns the structure file to save (.schem is converted) and facts."""
    try:
        _name, root = nbt.loads(data)
    except nbt.NbtError as exc:
        raise ElementError(f"This is not a structure file: {exc}") from exc
    if "Schematic" in root or "Palette" in root or ("Width" in root and "BlockData" in root):
        root = schem_to_structure(root)
        data = nbt.dumps(root)
    if "size" not in root or ("palette" not in root and "palettes" not in root):
        raise ElementError("This file is not a structure. Save one with a structure block (.nbt) or "
                           "WorldEdit's //schem save (.schem).")
    size = tuple(int(nbt.num(v)) for v in root["size"])
    palette = root.get("palette") or (root.get("palettes") or [[]])[0]
    used = {int(nbt.num(b.get("state", 0))) for b in root.get("blocks", [])}
    namespaces = {str(palette[i].get("Name", "")).split(":")[0] for i in used if i < len(palette)}
    solid = sum(1 for b in root.get("blocks", []) if int(nbt.num(b.get("state", 0))) < len(palette)
                and palette[int(nbt.num(b["state"]))].get("Name") not in ("minecraft:air", "minecraft:structure_void"))
    return data, StructureInfo(size, solid, int(nbt.num(root.get("DataVersion", 0))), namespaces - {""})


def structure_warnings(info: StructureInfo, mc_version: str, mod_id: str) -> list[str]:
    notes = []
    target = DATA_VERSIONS.get(mc_version)
    if target and info.data_version > target:
        newer = next((v for v, d in DATA_VERSIONS.items() if d >= info.data_version), "a newer version")
        notes.append(f"It was saved in Minecraft {newer}, which is newer than this mod's {mc_version}. "
                     "Minecraft cannot load builds from newer versions: save it again in "
                     f"{mc_version} or older.")
    others = sorted(info.namespaces - {"minecraft", mod_id})
    if others:
        notes.append(f"It uses blocks from other mods ({', '.join(others)}). Those mods must be installed too, "
                     "or the blocks turn into air.")
    if max(info.size) > MAX_STRUCTURE:
        notes.append(f"It is {info.size[0]}x{info.size[1]}x{info.size[2]}. Builds over {MAX_STRUCTURE} blocks "
                     "on a side can only be placed with commands, not generated in the world.")
    return notes


@dataclass
class StructureElement(Element):
    size: list = field(default_factory=lambda: [1, 1, 1])
    generate: bool = False
    places: list = field(default_factory=lambda: ["#minecraft:is_overworld"])
    rarity: str = "normal"
    sink: int = 0  # how many blocks it sits into the ground
    type: str = "structure"

    kind_label = "Structure"

    def __post_init__(self):
        self.type = "structure"
        if not self.display_name:
            self.display_name = default_display_name(self.name)

    def validate(self) -> list[str]:
        problems = super().validate()
        if self.rarity not in RARITY:
            problems.append("Pick how often it appears.")
        try:
            sink = int(self.sink)
        except (TypeError, ValueError):
            sink = -1
        if not 0 <= sink <= 32:
            problems.append("'Sits in the ground' must be between 0 and 32 blocks.")
        if self.generate:
            if not self.places:
                problems.append("Pick where it generates.")
            for place in self.places:
                if not isinstance(place, str) or not re.match(r"^#?([a-z0-9_.-]+:)?[a-z0-9_/.-]+$", place):
                    problems.append(f"{place!r} is not a biome or biome tag.")
            if max(int(s) for s in self.size) > MAX_STRUCTURE:
                problems.append(f"It is too big to generate in the world (over {MAX_STRUCTURE} blocks on a side). "
                                "It can still be placed with commands and events.")
        return problems

    def nbt_path(self, mod_id: str, mc_version: str) -> str:
        folder = "structures" if versions.features(mc_version)["plural_data"] else "structure"
        return f"data/{mod_id}/{folder}/{self.name}.nbt"

    def place_command(self, mod_id: str, where: str = "~ ~ ~") -> str:
        return f"place template {mod_id}:{self.name} {where}"

    def salt(self, mod_id: str) -> int:
        return zlib.crc32(f"{mod_id}:{self.name}".encode()) & 0x7FFFFFFF

    def data_files(self, mod_id: str, mc_version: str) -> dict:
        if not self.generate:
            return {}
        _label, spacing, separation = RARITY[self.rarity]
        ocean = any("ocean" in p for p in self.places)
        structure = {
            "type": "minecraft:jigsaw",
            "biomes": f"#{mod_id}:has_structure/{self.name}",
            "max_distance_from_center": 80,
            "project_start_to_heightmap": "OCEAN_FLOOR_WG" if ocean else "WORLD_SURFACE_WG",
            "size": 1,
            "spawn_overrides": {},
            "start_height": {"absolute": -int(self.sink)},
            "start_pool": f"{mod_id}:{self.name}/start",
            "step": "surface_structures",
            "terrain_adaptation": "beard_thin",
            "use_expansion_hack": False,
        }
        pool = {"fallback": "minecraft:empty", "elements": [{"weight": 1, "element": {
            "element_type": "minecraft:single_pool_element", "location": f"{mod_id}:{self.name}",
            "processors": {"processors": []}, "projection": "rigid"}}]}
        structure_set = {"structures": [{"structure": f"{mod_id}:{self.name}", "weight": 1}],
                         "placement": {"type": "minecraft:random_spread", "spacing": spacing,
                                       "separation": separation, "salt": self.salt(mod_id)}}
        tag = {"replace": False, "values": [full_ref(p, mod_id) for p in self.places]}
        return {
            f"data/{mod_id}/worldgen/structure/{self.name}.json": structure,
            f"data/{mod_id}/worldgen/template_pool/{self.name}/start.json": pool,
            f"data/{mod_id}/worldgen/structure_set/{self.name}.json": structure_set,
            f"data/{mod_id}/tags/worldgen/biome/has_structure/{self.name}.json": tag,
        }


ELEMENT_TYPES["biome"] = BiomeElement
ELEMENT_TYPES["dimension"] = DimensionElement
ELEMENT_TYPES["structure"] = StructureElement
