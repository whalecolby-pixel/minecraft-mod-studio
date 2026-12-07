"""Find and edit the content of an imported mod: items, blocks and recipes, read from its resources.

An imported mod's items and blocks are registered in its own Java code, which the studio never
rewrites. What lives in plain files can be edited safely: names (the en_us language file),
pictures (textures) and recipes (JSON). Each thing also knows where its id appears in the
Java code, so the code editor can open the right line.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from modstudio.core.elements import COOKING_TYPES, RecipeElement

SKIP_DIRS = {".git", ".gradle", "build", "run", "out", "bin", ".idea", ".vscode", ".modstudio", "node_modules"}
# Namespaces that belong to Minecraft or loaders, not to the mod.
SHARED_NAMESPACES = {"minecraft", "c", "forge", "neoforge", "fabric", "quilt", "common", "realms"}


@dataclass
class FoundThing:
    """One piece of content found in an imported mod. Shaped like an Element for the content grid."""

    type: str  # "item", "block" or "recipe"
    name: str  # id path, e.g. "ruby" or "tools/ruby_pickaxe"
    display_name: str
    namespace: str
    texture: Path | None = None
    files: list[Path] = field(default_factory=list)  # model, blockstate or recipe JSON
    recipe: RecipeElement | None = None  # parsed recipe, None when it is not a simple one
    creative_tab: str = ""

    @property
    def full_id(self) -> str:
        return f"{self.namespace}:{self.name}"

    @property
    def lang_key(self) -> str:
        return f"{self.type}.{self.namespace}.{self.name.replace('/', '.')}"


# ---------------------------------------------------------------- folders
def resource_roots(root: Path) -> list[Path]:
    """Every resources folder of the mod: src/<set>/resources and datagen output, in subprojects too."""
    found: list[Path] = []

    def walk(folder: Path, depth: int) -> None:
        src = folder / "src"
        if src.is_dir():
            for source_set in sorted(src.iterdir()):
                for name in ("resources", "generated"):
                    candidate = source_set / name
                    if candidate.is_dir():
                        found.append(candidate)
        if depth == 0:
            return
        for child in sorted(folder.iterdir()):
            if child.is_dir() and child.name not in SKIP_DIRS and child.name != "src" and not child.name.startswith("."):
                walk(child, depth - 1)

    walk(root, 2)
    # Main resources first: that is where new files go.
    found.sort(key=lambda p: (p.parent.name != "main", p.name != "resources", str(p)))
    return found


def main_resources(root: Path) -> Path:
    roots = [r for r in resource_roots(root) if r.name == "resources"]
    return roots[0] if roots else root / "src" / "main" / "resources"


def namespaces(root: Path, mod_id: str) -> list[str]:
    names = {mod_id} if mod_id else set()
    for res in resource_roots(root):
        for top in ("assets", "data"):
            folder = res / top
            if folder.is_dir():
                names.update(p.name for p in folder.iterdir() if p.is_dir() and p.name not in SHARED_NAMESPACES)
    return sorted(names, key=lambda n: (n != mod_id, n))


def java_files(root: Path) -> list[Path]:
    out: list[Path] = []
    for path in root.rglob("*"):
        if path.suffix in (".java", ".kt") and not (set(path.relative_to(root).parts) & SKIP_DIRS):
            out.append(path)
    return sorted(out)


# ---------------------------------------------------------------- reading
def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def lang_file(root: Path, namespace: str) -> Path:
    for res in resource_roots(root):
        path = res / "assets" / namespace / "lang" / "en_us.json"
        if path.exists():
            return path
    return main_resources(root) / "assets" / namespace / "lang" / "en_us.json"


def read_lang(root: Path, namespace: str) -> dict[str, str]:
    merged: dict[str, str] = {}
    for res in reversed(resource_roots(root)):
        data = _read_json(res / "assets" / namespace / "lang" / "en_us.json")
        if data:
            merged.update({k: v for k, v in data.items() if isinstance(v, str)})
    return merged


def _find_asset(root: Path, namespace: str, *parts: str) -> Path | None:
    for res in resource_roots(root):
        path = res.joinpath("assets", namespace, *parts)
        if path.exists():
            return path
    return None


def _split_id(value: str, default_ns: str) -> tuple[str, str]:
    if ":" in value:
        ns, path = value.split(":", 1)
        return ns, path
    return "minecraft", value


def _texture_from_model(root: Path, namespace: str, model_id: str, depth: int = 0) -> Path | None:
    """The main picture of a model: layer0, all, side, or any texture; follows the parent model."""
    ns, path = _split_id(model_id, namespace)
    model_path = _find_asset(root, ns, "models", f"{path}.json")
    model = _read_json(model_path) if model_path else None
    if not model:
        return None
    textures = model.get("textures") or {}
    if isinstance(textures, dict):
        for key in ("layer0", "all", "side", "end", "top", "texture", "particle", *textures.keys()):
            value = textures.get(key)
            if isinstance(value, str) and not value.startswith("#"):
                tex_ns, tex_path = _split_id(value, namespace)
                found = _find_asset(root, tex_ns, "textures", f"{tex_path}.png")
                if found:
                    return found
    parent = model.get("parent")
    if isinstance(parent, str) and depth < 4 and not parent.startswith(("minecraft:", "builtin/")) and ":" in parent:
        return _texture_from_model(root, namespace, parent, depth + 1)
    return None


def _blockstate_model(state: dict) -> str | None:
    variants = state.get("variants")
    if isinstance(variants, dict) and variants:
        first = next(iter(variants.values()))
        if isinstance(first, list) and first:
            first = first[0]
        if isinstance(first, dict) and isinstance(first.get("model"), str):
            return first["model"]
    parts = state.get("multipart")
    if isinstance(parts, list):
        for part in parts:
            apply = part.get("apply") if isinstance(part, dict) else None
            if isinstance(apply, list) and apply:
                apply = apply[0]
            if isinstance(apply, dict) and isinstance(apply.get("model"), str):
                return apply["model"]
    return None


def _pretty(name: str) -> str:
    return " ".join(w.capitalize() for w in re.split(r"[_/]", name) if w)


def scan(root: Path, mod_id: str) -> list[FoundThing]:
    """Items, blocks and recipes of the mod, from its lang, model, blockstate and recipe files."""
    root = Path(root)
    things: list[FoundThing] = []
    for ns in namespaces(root, mod_id):
        lang = read_lang(root, ns)
        blocks: dict[str, FoundThing] = {}
        items: dict[str, FoundThing] = {}
        for res in resource_roots(root):
            states = res / "assets" / ns / "blockstates"
            if states.is_dir():
                for path in sorted(states.rglob("*.json")):
                    name = path.relative_to(states).with_suffix("").as_posix()
                    thing = blocks.setdefault(name, FoundThing("block", name, "", ns))
                    thing.files.append(path)
                    if thing.texture is None:
                        state = _read_json(path) or {}
                        model = _blockstate_model(state)
                        if model:
                            thing.texture = _texture_from_model(root, ns, model if ":" in model else f"{ns}:{model}")
            models = res / "assets" / ns / "models" / "item"
            if models.is_dir():
                for path in sorted(models.rglob("*.json")):
                    name = path.relative_to(models).with_suffix("").as_posix()
                    thing = items.setdefault(name, FoundThing("item", name, "", ns))
                    thing.files.append(path)
                    if thing.texture is None:
                        thing.texture = _texture_from_model(root, ns, f"{ns}:item/{name}")
        for key in lang:
            parts = key.split(".")
            if len(parts) == 3 and parts[1] == ns and parts[0] in ("item", "block"):
                target = blocks if parts[0] == "block" else items
                target.setdefault(parts[2], FoundThing(parts[0], parts[2], "", ns))
        for name, item in items.items():
            if name in blocks:
                block = blocks[name]
                block.files.extend(p for p in item.files if p not in block.files)
                if block.texture is None:
                    block.texture = item.texture
        for thing in [*blocks.values(), *(i for n, i in items.items() if n not in blocks)]:
            thing.display_name = lang.get(thing.lang_key) or _pretty(thing.name)
            things.append(thing)
        for res in resource_roots(root):
            for folder_name in ("recipe", "recipes"):
                folder = res / "data" / ns / folder_name
                if not folder.is_dir():
                    continue
                for path in sorted(folder.rglob("*.json")):
                    name = path.relative_to(folder).with_suffix("").as_posix()
                    data = _read_json(path)
                    recipe = parse_recipe(name, data) if data else None
                    label = _pretty(name.split("/")[-1])
                    things.append(FoundThing("recipe", name, label, ns, files=[path], recipe=recipe))
    order = {"block": 0, "item": 1, "recipe": 2}
    things.sort(key=lambda t: (order[t.type], t.display_name.lower()))
    return things


# ---------------------------------------------------------------- recipes
def _ingredient(value) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if isinstance(value.get("item"), str):
            return value["item"]
        if isinstance(value.get("tag"), str):
            return "#" + value["tag"]
    if isinstance(value, list) and len(value) == 1:
        return _ingredient(value[0])
    return None


def _result(data: dict) -> tuple[str, int] | None:
    result = data.get("result")
    count = data.get("count", 1)
    if isinstance(result, str):
        return result, int(count)
    if isinstance(result, dict):
        item = result.get("id") or result.get("item")
        if isinstance(item, str):
            return item, int(result.get("count", count))
    return None


SIMPLE_KEYS = {"type", "category", "group", "pattern", "key", "ingredients", "ingredient", "result", "count",
               "experience", "cookingtime", "show_notification"}


def parse_recipe(name: str, data: dict) -> RecipeElement | None:
    """A RecipeElement for vanilla crafting, cooking and stonecutting recipes; None for anything else."""
    kind = str(data.get("type", "")).removeprefix("minecraft:").removeprefix("crafting_")
    if kind not in ("shaped", "shapeless", "stonecutting", *COOKING_TYPES):
        return None
    result = _result(data)
    if not result:
        return None
    safe = re.sub(r"[^a-z0-9_]", "_", name.lower()).strip("_") or "recipe"
    if not safe[0].isalpha():
        safe = "r_" + safe
    recipe = RecipeElement(safe, _pretty(name.split("/")[-1]), recipe_type=kind, result=result[0], count=result[1])
    if kind == "shaped":
        pattern = data.get("pattern")
        keys = data.get("key")
        if not isinstance(pattern, list) or not isinstance(keys, dict):
            return None
        recipe.pattern = [str(row) for row in pattern]
        recipe.key = {}
        for symbol, value in keys.items():
            item = _ingredient(value)
            if item is None:
                return None
            recipe.key[symbol] = item
    elif kind == "shapeless":
        values = data.get("ingredients")
        if not isinstance(values, list):
            return None
        recipe.ingredients = []
        for value in values:
            item = _ingredient(value)
            if item is None:
                return None
            recipe.ingredients.append(item)
    else:
        item = _ingredient(data.get("ingredient"))
        if item is None:
            return None
        recipe.ingredients = [item]
        if kind in COOKING_TYPES:
            recipe.experience = float(data.get("experience", 0.1))
            recipe.cooking_time = int(data.get("cookingtime", 200))
    if len(recipe.pattern) > 3 or any(len(row) > 3 for row in recipe.pattern):
        return None
    return recipe


def write_recipe(path: Path, recipe: RecipeElement, namespace: str, style: str) -> None:
    """Write a recipe in the version's format, keeping keys the studio does not edit (conditions, group…)."""
    original = _read_json(path) if path.exists() else None
    fresh = recipe.recipe_json(namespace, style)
    if original:
        merged = {k: v for k, v in original.items() if k not in SIMPLE_KEYS}
        if "group" in original:
            merged["group"] = original["group"]
        if "category" in original and "category" in fresh:
            fresh["category"] = original["category"]
        merged.update(fresh)
        fresh = merged
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(fresh, indent=2) + "\n", encoding="utf-8")


def recipe_folder(root: Path, namespace: str, plural: bool) -> Path:
    for res in resource_roots(root):
        for name in ("recipe", "recipes"):
            folder = res / "data" / namespace / name
            if folder.is_dir():
                return folder
    return main_resources(root) / "data" / namespace / ("recipes" if plural else "recipe")


# ---------------------------------------------------------------- editing
def set_display_name(root: Path, thing: FoundThing, text: str) -> Path:
    """Change the English name of an item or block in its language file (other keys stay in order)."""
    path = lang_file(root, thing.namespace)
    data = _read_json(path) if path.exists() else {}
    data = data or {}
    data[thing.lang_key] = text
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    thing.display_name = text
    return path


def replace_texture(thing: FoundThing, source: Path) -> Path:
    if thing.texture is None:
        raise ValueError("This one has no picture file to replace.")
    thing.texture.write_bytes(Path(source).read_bytes())
    return thing.texture


def code_references(root: Path, thing: FoundThing, limit: int = 20) -> list[tuple[Path, int, str]]:
    """Lines of the mod's Java (or Kotlin) code that mention this thing's id, as (file, line, text)."""
    needle = re.compile(r'"(?:%s:)?%s"' % (re.escape(thing.namespace), re.escape(thing.name)))
    hits: list[tuple[Path, int, str]] = []
    for path in java_files(root):
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for number, line in enumerate(lines, 1):
            if needle.search(line):
                hits.append((path, number, line.strip()))
                if len(hits) >= limit:
                    return hits
    return hits
