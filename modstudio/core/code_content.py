"""Working with hand-written code in a studio project.

- ``BlockEntityElement``: a block entity type, made by your own Java class and bound to blocks
  (studio blocks or ones registered in your code). The studio registers it.
- ``scan_code_entries``: items and blocks the mod's own code adds (not made in the studio's
  editors), found in its resources and language file. The studio lists them as read-only
  entries and can put them in creative tabs (``Project.code_tabs``).
- Language names written by hand: ``elements/lang/<language>.json`` is merged into the lang
  files the studio writes, and names someone added to a generated lang file by hand are moved
  there before the studio rewrites it, so they are never lost.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from modstudio.core.elements import (
    ELEMENT_TYPES, NAME_RE, Element, ElementError, default_display_name, java_class_problems,
)

PATH_RE = re.compile(r"^[a-z0-9_][a-z0-9_./-]*$")


# ================================================================ block entities
@dataclass
class BlockEntityElement(Element):
    """A block entity type: your Java class (constructor ``(BlockPos, BlockState)``) on some blocks."""

    java_class: str = ""
    # Block names: this mod's blocks, made in the studio or in your code ("cable", "aegis_cable_white").
    blocks: list[str] = field(default_factory=list)
    # The registry id path, when it should differ from the element name (e.g. to match old worlds).
    registry_name: str = ""
    type: str = "block_entity"

    kind_label = "Block entity"

    def __post_init__(self):
        self.type = "block_entity"
        if not self.display_name:
            self.display_name = default_display_name(self.name)

    @property
    def registry_id(self) -> str:
        return self.registry_name.strip() or self.name

    def validate(self) -> list[str]:
        problems = []
        if not NAME_RE.match(self.name):
            problems.append("Name must be lowercase letters, digits and _, starting with a letter.")
        if not self.java_class.strip():
            problems.append("Name the Java class of the block entity, e.g. .core.CableBlockEntity.")
        problems += java_class_problems(self.java_class)
        if self.registry_name and not PATH_RE.match(self.registry_name):
            problems.append("Registry name must be lowercase letters, digits and _.")
        if not self.blocks:
            problems.append("Pick at least one block that has this block entity.")
        bad = [b for b in self.blocks if not NAME_RE.match(b)]
        if bad:
            problems.append("Not one of this mod's block names: " + ", ".join(bad))
        return problems


ELEMENT_TYPES["block_entity"] = BlockEntityElement


@dataclass
class BlockRef:
    """A block a block entity names: ``field`` is its ModContent field, or "" for a block made in code."""

    name: str
    namespace: str
    field: str = ""


def block_refs(element: BlockEntityElement, studio_blocks: set[str], mod_id: str) -> list[BlockRef]:
    refs = []
    for name in element.blocks:
        refs.append(BlockRef(name, mod_id, name.upper() if name in studio_blocks else ""))
    return refs


# ================================================================ code-only entries
@dataclass
class CodeRef:
    """A creative-tab entry for an item made in code (looked up in the item registry by name)."""

    name: str
    creative_tab: str
    is_code: bool = True


def scan_code_entries(root: Path, mod_id: str, studio_names: set[str]) -> list:
    """Items and blocks in the mod that no studio element makes (FoundThing objects, ``is_code`` set)."""
    from modstudio.core import imported_content

    found = []
    for thing in imported_content.scan(root, mod_id):
        if thing.type not in ("item", "block") or thing.namespace != mod_id or thing.name in studio_names:
            continue
        if "/" in thing.name:
            continue
        thing.is_code = True
        found.append(thing)
    return found


def code_tab_refs(code_tabs: dict[str, str]) -> list[CodeRef]:
    return [CodeRef(name, tab) for name, tab in sorted(code_tabs.items()) if tab]


# ================================================================ hand-written language names
def lang_overlay_dir(elements_dir: Path) -> Path:
    return elements_dir / "lang"


def read_overlay(elements_dir: Path, code: str) -> dict[str, str]:
    path = lang_overlay_dir(elements_dir) / f"{code}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}


def overlay_codes(elements_dir: Path) -> list[str]:
    folder = lang_overlay_dir(elements_dir)
    return sorted(p.stem for p in folder.glob("*.json")) if folder.is_dir() else []


def write_overlay(elements_dir: Path, code: str, values: dict[str, str]) -> None:
    path = lang_overlay_dir(elements_dir) / f"{code}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(sorted(values.items())), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


LANG_KEYS_FILE = ".modstudio/lang_keys.json"


def rescue_hand_lang(root: Path, lang_dir: Path, elements_dir: Path, studio_keys_now: dict[str, set[str]]) -> list[str]:
    """Move names added by hand to the mod's lang files into elements/lang/, before the studio rewrites them.

    A key counts as hand-written when the studio did not write it last time (``.modstudio/lang_keys.json``)
    and does not write it now. Returns the keys moved.
    """
    record_path = root / LANG_KEYS_FILE
    try:
        before = {k: set(v) for k, v in json.loads(record_path.read_text(encoding="utf-8")).items()}
    except (OSError, ValueError, AttributeError):
        before = {}
    moved = []
    if lang_dir.is_dir():
        for path in sorted(lang_dir.glob("*.json")):
            code = path.stem
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            studio = before.get(code, set()) | studio_keys_now.get(code, set())
            overlay = read_overlay(elements_dir, code)
            extra = {k: v for k, v in data.items() if isinstance(v, str) and k not in studio and k not in overlay}
            if extra:
                overlay.update(extra)
                write_overlay(elements_dir, code, overlay)
                moved += sorted(extra)
    return moved


def record_lang_keys(root: Path, keys: dict[str, set[str]]) -> None:
    path = root / LANG_KEYS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({k: sorted(v) for k, v in sorted(keys.items())}, indent=1) + "\n", encoding="utf-8")


def merge_lang(studio: dict[str, str], overlay: dict[str, str]) -> dict[str, str]:
    """The studio's names, then the hand-written ones (which win)."""
    merged = dict(studio)
    merged.update(overlay)
    return merged


def element_names(elements: list[Element]) -> set[str]:
    return {e.name for e in elements if e.type in ("item", "block")}


__all__ = [
    "BlockEntityElement", "BlockRef", "CodeRef", "ElementError", "block_refs", "code_tab_refs",
    "merge_lang", "overlay_codes", "read_overlay", "rescue_hand_lang", "scan_code_entries",
]
