"""Loader-neutral mod elements (items and blocks), one JSON file each in ``elements/``.

An element file describes *what* to add, never *how* a loader adds it: template packs
turn the same file into Fabric (or later Forge/NeoForge) code and resources. Textures
the user picks are copied to ``elements/textures/<name>.png`` so the workspace stays
self-contained; elements without a texture get a generated placeholder.
"""

from __future__ import annotations

import json
import re
import struct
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
        return problems


ELEMENT_TYPES: dict[str, type[Element]] = {"item": ItemElement, "block": BlockElement}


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

    def path_for(self, name: str) -> Path:
        return self.dir / f"{name}.json"

    def texture_for(self, name: str) -> Path:
        return self.textures_dir / f"{name}.png"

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
            result.append(element)
        return result

    def load(self, name: str) -> Element:
        return from_json(json.loads(self.path_for(name).read_text(encoding="utf-8")))

    def save(self, element: Element, texture_source: Path | None = None, old_name: str | None = None) -> None:
        problems = element.validate()
        if problems:
            raise ElementError("\n".join(problems))
        if old_name != element.name and self.path_for(element.name).exists():
            raise ElementError(f"An element named {element.name!r} already exists.")
        self.dir.mkdir(parents=True, exist_ok=True)
        if texture_source is not None:
            data = Path(texture_source).read_bytes()
            if not data.startswith(PNG_MAGIC):
                raise ElementError("The texture must be a PNG image.")
            self.textures_dir.mkdir(parents=True, exist_ok=True)
            self.texture_for(element.name).write_bytes(data)
        if old_name and old_name != element.name:
            old_texture = self.texture_for(old_name)
            if old_texture.exists() and texture_source is None:
                self.textures_dir.mkdir(parents=True, exist_ok=True)
                old_texture.replace(self.texture_for(element.name))
            self.delete(old_name)
        self.path_for(element.name).write_text(json.dumps(element.to_json(), indent=2) + "\n", encoding="utf-8")

    def delete(self, name: str) -> None:
        for path in (self.path_for(name), self.texture_for(name)):
            if path.exists():
                path.unlink()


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
