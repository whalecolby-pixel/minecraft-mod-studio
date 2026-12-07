"""Java code for the different kinds of items (plain, tools, food) on each Minecraft version.

Tools changed a lot between versions:
- before 1.20.5 a tool took a ``Tiers`` value plus damage and speed in its constructor;
- 1.20.5 - 1.21.1 moved damage and speed into ``Item.Properties.attributes(...)``;
- 1.21.2 - 1.21.4 replaced ``Tiers`` with ``ToolMaterial`` (constructor takes damage and speed again);
- 1.21.5 removed ``SwordItem`` and ``PickaxeItem``: swords and pickaxes are a plain ``Item`` with
  ``Item.Properties.sword(...)``/``pickaxe(...)``. Axes and shovels keep their classes for stripping
  logs and making paths.
"""

from __future__ import annotations

from .versions import parse_mc_version

ITEM_KINDS = ("plain", "sword", "pickaxe", "axe", "shovel", "food")
TOOL_KINDS = ("sword", "pickaxe", "axe", "shovel")
TOOL_TIERS = ("wood", "stone", "iron", "gold", "diamond", "netherite")

# Vanilla's extra damage and attack speed for each tool kind (the material adds its own bonus).
DEFAULT_STATS = {
    "sword": (3.0, -2.4),
    "pickaxe": (1.0, -2.8),
    "axe": (6.0, -3.1),
    "shovel": (1.5, -3.0),
}

_CLASSES = {"sword": "SwordItem", "pickaxe": "PickaxeItem", "axe": "AxeItem", "shovel": "ShovelItem"}
# Before 1.20.5 these constructors took an int for damage; the others a float.
_INT_DAMAGE = ("sword", "pickaxe")


def tool_api(mc_version: str) -> str:
    v = parse_mc_version(mc_version)
    if v < (1, 20, 5):
        return "tier_ctor"
    if v < (1, 21, 2):
        return "tier_attrs"
    if v < (1, 21, 5):
        return "material_ctor"
    return "props"


def food_api(mc_version: str) -> str:
    return "old" if parse_mc_version(mc_version) < (1, 20, 5) else "new"


def kind_of(item) -> str:
    kind = getattr(item, "item_kind", "plain") or "plain"
    return kind if kind in ITEM_KINDS else "plain"


def _float(value) -> str:
    text = repr(float(value))
    return f"{text}f"


def _int(value) -> str:
    return str(int(round(float(value))))


def _material(item, api: str) -> str:
    tier = (getattr(item, "tool_tier", "iron") or "iron").upper()
    return f"Tiers.{tier}" if api in ("tier_ctor", "tier_attrs") else f"ToolMaterial.{tier}"


def props_suffix(item, mc_version: str) -> str:
    """The ``.stacksTo(..)...`` chain added to ``new Item.Properties()`` for this item."""
    kind = kind_of(item)
    parts = []
    if kind not in TOOL_KINDS:
        # Tools have durability, which means they cannot stack.
        parts.append(f".stacksTo({int(item.stack_size)})")
    parts.append(f".rarity(Rarity.{item.rarity.upper()})")
    if item.fire_resistant:
        parts.append(".fireResistant()")
    if kind == "food":
        nutrition = int(getattr(item, "nutrition", 4))
        saturation = _float(getattr(item, "saturation", 0.3))
        builder = f"new FoodProperties.Builder().nutrition({nutrition})"
        if food_api(mc_version) == "old":
            builder += f".saturationMod({saturation})"
            if getattr(item, "always_edible", False):
                builder += ".alwaysEat()"
        else:
            builder += f".saturationModifier({saturation})"
            if getattr(item, "always_edible", False):
                builder += ".alwaysEdible()"
        parts.append(f".food({builder}.build())")
    return "".join(parts)


def new_item(item, props: str, mc_version: str) -> str:
    """A Java expression that makes the item from the ``Item.Properties`` expression ``props``."""
    kind = kind_of(item)
    if kind not in TOOL_KINDS:
        return f"new Item({props})"
    api = tool_api(mc_version)
    material = _material(item, api)
    damage = getattr(item, "attack_damage", DEFAULT_STATS[kind][0])
    speed = _float(getattr(item, "attack_speed", DEFAULT_STATS[kind][1]))
    cls = _CLASSES[kind]
    if api == "tier_ctor":
        dmg = _int(damage) if kind in _INT_DAMAGE else _float(damage)
        return f"new {cls}({material}, {dmg}, {speed}, {props})"
    if api == "tier_attrs":
        if kind == "sword":
            attributes = f"SwordItem.createAttributes({material}, {_int(damage)}, {speed})"
        else:
            attributes = f"DiggerItem.createAttributes({material}, {_float(damage)}, {speed})"
        return f"new {cls}({material}, {props}.attributes({attributes}))"
    if api == "material_ctor":
        return f"new {cls}({material}, {_float(damage)}, {speed}, {props})"
    # 1.21.5+
    if kind in ("sword", "pickaxe"):
        return f"new Item({props}.{kind}({material}, {_float(damage)}, {speed}))"
    return f"new {cls}({material}, {_float(damage)}, {speed}, {props})"


def imports(items, mc_version: str) -> list[str]:
    """Import lines the items need beyond ``Item`` and ``Rarity``."""
    kinds = {kind_of(i) for i in items}
    lines: set[str] = set()
    if "food" in kinds:
        lines.add("net.minecraft.world.food.FoodProperties")
    tools = kinds & set(TOOL_KINDS)
    if tools:
        api = tool_api(mc_version)
        if api in ("tier_ctor", "tier_attrs"):
            lines.add("net.minecraft.world.item.Tiers")
        else:
            lines.add("net.minecraft.world.item.ToolMaterial")
        for kind in tools:
            if api == "props" and kind in ("sword", "pickaxe"):
                continue
            lines.add(f"net.minecraft.world.item.{_CLASSES[kind]}")
        if api == "tier_attrs" and tools - {"sword"}:
            lines.add("net.minecraft.world.item.DiggerItem")
    return [f"import {name};" for name in sorted(lines)]


def model_parent(item) -> str:
    return "minecraft:item/handheld" if kind_of(item) in TOOL_KINDS else "minecraft:item/generated"
