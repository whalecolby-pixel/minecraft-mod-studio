"""Milestone 7 elements: event graphs, screens, packets, mixins and ore generation.

Like items and blocks, each is one JSON file in ``elements/`` that says *what* to add;
template packs say *how* for each loader. Event graphs compile to Java here (the code is
the same for every loader) and the packs wrap it in their own event hooks.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from modstudio.core.elements import ELEMENT_TYPES, ITEM_ID_RE, NAME_RE, Element, default_display_name, full_id

JAVA_IDENT_RE = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]*$")
CLASS_RE = re.compile(r"^([a-z_][a-z0-9_]*\.)+[A-Z][A-Za-z0-9_$]*$")


def class_name(name: str, suffix: str = "") -> str:
    return "".join(part.capitalize() for part in name.split("_") if part) + suffix


def java_string(text: str) -> str:
    """A Java string literal (JSON escapes are valid Java escapes)."""
    return json.dumps(text)


# =============================================================== event graphs
TRIGGERS = {
    "block_broken": ("A player breaks a block", "block"),
    "block_used": ("A player right-clicks a block", "block"),
    "item_used": ("A player uses (right-clicks) an item", "item"),
    "player_joined": ("A player joins the server", ""),
    "entity_killed": ("A player kills a mob", "entity"),
}
# Triggers that also fire on the client, so they can open screens.
CLIENT_TRIGGERS = {"block_used", "item_used"}

# kind -> (label, category, [(param, label, type, default)]). Types: text, item, block, entity,
# sound, effect, int, number, screen, choice:<a|b>.
NODE_SPECS: dict[str, tuple[str, str, list[tuple[str, str, str, object]]]] = {
    "chance": ("Random chance", "condition", [("percent", "Chance (%)", "number", 50.0)]),
    "sneaking": ("Player is sneaking", "condition", []),
    "holding": ("Player holds item", "condition", [("item", "Item", "item", "minecraft:diamond")]),
    "creative": ("Player is in creative", "condition", []),
    "setting_on": ("A setting is on", "condition", [("setting", "Setting", "setting", "")]),
    "message": ("Send a chat message", "action", [("text", "Message", "text", "Hello!")]),
    "give": ("Give items", "action", [("item", "Item", "item", "minecraft:diamond"), ("count", "Count", "int", 1)]),
    "sound": ("Play a sound", "action", [("sound", "Sound", "sound", "minecraft:entity.experience_orb.pickup")]),
    "effect": ("Give an effect", "action", [("effect", "Effect", "effect", "minecraft:speed"),
                                           ("seconds", "Seconds", "int", 10), ("level", "Level", "int", 1)]),
    "lightning": ("Strike lightning", "action", []),
    "explosion": ("Explode (TNT)", "action", []),
    "set_block": ("Place a block", "action", [("block", "Block", "block", "minecraft:gold_block"),
                                             ("where", "Where", "choice:here|above", "above")]),
    "summon": ("Spawn a mob", "action", [("entity", "Mob", "entity", "minecraft:pig")]),
    "spawn_mob": ("Spawn one of my mobs", "action", [("mob", "My mob", "mob", "")]),
    "go_to_dimension": ("Go to a dimension", "action", [("dimension", "Dimension", "dimension", "")]),
    "place_structure": ("Place a structure", "action", [("structure", "Structure", "structure", ""),
                                                      ("where", "Where", "choice:here|in front", "in front")]),
    "xp": ("Give experience", "action", [("amount", "Points", "int", 10)]),
    "command": ("Run a command", "action", [("command", "Command", "text", "say hi")]),
    "open_screen": ("Open a screen", "action", [("screen", "Screen", "screen", "")]),
}
OUTPUTS = {"trigger": ("next",), "condition": ("yes", "no"), "action": ("next",)}
MAX_DEPTH = 40


def node_category(kind: str) -> str:
    return "trigger" if kind == "trigger" else NODE_SPECS[kind][1]


@dataclass
class EventElement(Element):
    """A trigger and a graph of conditions and actions.

    ``nodes``: [{"id", "kind", "params", "x", "y"}]; the node with kind "trigger" is the start.
    ``links``: [[from_id, port, to_id]] with port "next", "yes" or "no" (one link per port).
    """

    trigger: str = "block_broken"
    target: str = ""  # which block/item/mob triggers it; empty = any
    nodes: list[dict] = field(default_factory=list)
    links: list[list] = field(default_factory=list)
    type: str = "event"

    kind_label = "Event"

    def __post_init__(self):
        self.type = "event"
        if not self.display_name:
            self.display_name = default_display_name(self.name)
        if not any(n.get("kind") == "trigger" for n in self.nodes):
            self.nodes.insert(0, {"id": "start", "kind": "trigger", "params": {}, "x": 0, "y": 0})

    @property
    def class_name(self) -> str:
        return class_name(self.name)

    def node(self, node_id: str) -> dict | None:
        return next((n for n in self.nodes if n.get("id") == node_id), None)

    def start(self) -> dict:
        return next(n for n in self.nodes if n.get("kind") == "trigger")

    def next_of(self, node_id: str, port: str) -> dict | None:
        for source, out, target in self.links:
            if source == node_id and out == port:
                return self.node(target)
        return None

    def validate(self, screens: set[str] | None = None, settings: set[str] | None = None) -> list[str]:
        problems = []
        if not NAME_RE.match(self.name):
            problems.append("Event name must be lowercase letters, digits and _, starting with a letter.")
        if self.trigger not in TRIGGERS:
            problems.append(f"Unknown trigger {self.trigger!r}.")
            return problems
        if self.target and (not ITEM_ID_RE.match(self.target) or self.target.startswith("#")):
            problems.append(f"{self.target!r} is not a {TRIGGERS[self.trigger][1] or 'target'} id.")
        ids = set()
        for node in self.nodes:
            kind = node.get("kind")
            if kind != "trigger" and kind not in NODE_SPECS:
                problems.append(f"Unknown node type {kind!r}.")
                continue
            if node.get("id") in ids:
                problems.append(f"Two nodes share the id {node.get('id')!r}.")
            ids.add(node.get("id"))
            params = node.get("params", {})
            for key, label, ptype, _default in NODE_SPECS.get(kind, ("", "", [], ""))[2]:
                value = params.get(key, "")
                if ptype in ("item", "block", "entity", "sound", "effect") and (
                        not str(value).strip() or not ITEM_ID_RE.match(str(value)) or str(value).startswith("#")):
                    problems.append(f"{NODE_SPECS[kind][0]}: {label} must be an id like minecraft:stone.")
                if ptype in ("int", "number"):
                    try:
                        float(value)
                    except (TypeError, ValueError):
                        problems.append(f"{NODE_SPECS[kind][0]}: {label} must be a number.")
            if kind == "open_screen":
                if self.trigger not in CLIENT_TRIGGERS:
                    problems.append("Open a screen works only with the 'uses an item' and 'right-clicks a block' "
                                    "triggers.")
                if screens is not None and params.get("screen") not in screens:
                    problems.append(f"Open a screen: there is no screen named {params.get('screen')!r}.")
            if kind == "spawn_mob" and not NAME_RE.match(str(params.get("mob", ""))):
                problems.append("Spawn one of my mobs: pick one of your mobs (make one with Add > Mob).")
            if kind == "go_to_dimension" and not re.match(r"^(minecraft:[a-z_]+|[a-z][a-z0-9_]*)$",
                                                          str(params.get("dimension", ""))):
                problems.append("Go to a dimension: pick a dimension (make your own with Add > Dimension).")
            if kind == "place_structure" and not NAME_RE.match(str(params.get("structure", ""))):
                problems.append("Place a structure: pick one of your structures (import one with Add > Structure).")
            if kind == "setting_on":
                setting = str(params.get("setting", ""))
                if not re.match(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$", setting):
                    problems.append("A setting is on: pick a yes/no setting from a settings page.")
                elif settings is not None and setting not in settings:
                    problems.append(f"A setting is on: there is no yes/no setting {setting!r}.")
            if kind == "command" and not str(params.get("command", "")).strip().lstrip("/"):
                problems.append("Run a command: the command is empty.")
        for link in self.links:
            if len(link) != 3 or link[0] not in ids or link[2] not in ids or link[1] not in ("next", "yes", "no"):
                problems.append(f"Broken link {link!r}.")
        return problems

    # ------------------------------------------------------------ compiling
    def command_for(self, node: dict, mod_id: str) -> str:
        kind, p = node["kind"], node.get("params", {})

        def nid(key: str) -> str:
            return full_id(str(p.get(key, "")), mod_id)

        if kind == "message":
            return f"tellraw @s {json.dumps(str(p.get('text', '')))}"
        if kind == "give":
            return f"give @s {nid('item')} {max(1, int(float(p.get('count', 1))))}"
        if kind == "sound":
            return f"playsound {nid('sound')} master @s ~ ~ ~"
        if kind == "effect":
            level = max(1, int(float(p.get("level", 1))))
            return f"effect give @s {nid('effect')} {max(1, int(float(p.get('seconds', 10))))} {level - 1}"
        if kind == "lightning":
            return "summon minecraft:lightning_bolt ~ ~ ~"
        if kind == "explosion":
            return "summon minecraft:tnt ~ ~ ~ {fuse:0}"
        if kind == "set_block":
            return f"setblock ~ ~{1 if p.get('where') == 'above' else 0} ~ {nid('block')}"
        if kind == "summon":
            return f"summon {nid('entity')} ~ ~1 ~"
        if kind == "spawn_mob":
            return f"execute positioned ~ ~1 ~ run function {mod_id}:spawn/{p.get('mob', '')}"
        if kind == "go_to_dimension":
            target = str(p.get("dimension", ""))
            if ":" in target:
                from modstudio.core.worldgen import go_to_commands
                return "\n".join(go_to_commands(target, mod_id))
            return f"function {mod_id}:go/{target}"
        if kind == "place_structure":
            where = "^ ^ ^2" if p.get("where") == "in front" else "~ ~ ~"
            return f"execute positioned {where} run place template {mod_id}:{p.get('structure', '')}"
        if kind == "xp":
            return f"experience add @s {int(float(p.get('amount', 1)))} points"
        if kind == "command":
            return str(p.get("command", "")).strip().lstrip("/")
        raise ValueError(kind)

    def condition_for(self, node: dict, mod_id: str, package: str = "") -> str:
        kind, p = node["kind"], node.get("params", {})
        if kind == "chance":
            return f"level.getRandom().nextFloat() < {float(p.get('percent', 50)) / 100:.4f}f"
        if kind == "sneaking":
            return "player.isShiftKeyDown()"
        if kind == "creative":
            return "player.isCreative()"
        if kind == "setting_on":
            from modstudio.core.config_element import setting_condition
            return setting_condition(str(p.get("setting", "")), package)
        if kind == "holding":
            item = full_id(str(p.get("item", "")), mod_id)
            return f"BuiltInRegistries.ITEM.getKey(player.getMainHandItem().getItem()).toString().equals({java_string(item)})"
        raise ValueError(kind)

    def java_body(self, side: str, mod_id: str, package: str, indent: int = 3) -> str:
        """Java statements for one side ("server" or "client"). Variables in scope: player, level, pos
        (and serverPlayer on the server)."""
        lines: list[str] = []

        def emit(node: dict | None, depth: int, pad: int, seen: tuple) -> None:
            while node is not None:
                if depth > MAX_DEPTH or node["id"] in seen:
                    return
                seen = seen + (node["id"],)
                category = node_category(node["kind"])
                if category == "condition":
                    yes, no = self.next_of(node["id"], "yes"), self.next_of(node["id"], "no")
                    if not yes and not no:
                        return
                    lines.append("    " * pad + f"if ({self.condition_for(node, mod_id, package)}) {{")
                    emit(yes, depth + 1, pad + 1, seen)
                    if no:
                        lines.append("    " * pad + "} else {")
                        emit(no, depth + 1, pad + 1, seen)
                    lines.append("    " * pad + "}")
                    return
                if category == "action":
                    if node["kind"] == "open_screen":
                        if side == "client":
                            screen = class_name(str(node.get("params", {}).get("screen", "")), "Screen")
                            lines.append("    " * pad + f"{package}.client.ModScreens.open{screen}();")
                    elif side == "server":
                        for command in self.command_for(node, mod_id).split("\n"):
                            lines.append("    " * pad + f"ModEvents.run(serverPlayer, pos, {java_string(command)});")
                node = self.next_of(node["id"], "next")
                depth += 1

        emit(self.next_of(self.start()["id"], "next"), 0, indent, ())
        # Drop empty if/else shells.
        return "\n".join(lines)

    def has_client_actions(self) -> bool:
        return any(n.get("kind") == "open_screen" for n in self.nodes)

    def target_id(self, mod_id: str) -> str:
        return full_id(self.target, mod_id) if self.target.strip() else ""

    def target_check(self, expr: str, mod_id: str) -> str:
        """Java boolean: does ``expr`` (a Block, Item or EntityType) match the target? Always true without one."""
        if not self.target_id(mod_id):
            return "true"
        registry = {"block": "BLOCK", "item": "ITEM", "entity": "ENTITY_TYPE"}[TRIGGERS[self.trigger][1]]
        return f"BuiltInRegistries.{registry}.getKey({expr}).toString().equals({java_string(self.target_id(mod_id))})"


# ==================================================================== screens
WIDGET_TYPES = ("label", "button", "box")
BUTTON_ACTIONS = ("close", "command", "screen")


@dataclass
class ScreenElement(Element):
    """A client screen: a centred panel with labels, coloured boxes and buttons."""

    title: str = ""
    width: int = 200
    height: int = 140
    widgets: list[dict] = field(default_factory=list)
    pause_game: bool = False
    type: str = "screen"

    kind_label = "Screen"

    def __post_init__(self):
        self.type = "screen"
        if not self.display_name:
            self.display_name = default_display_name(self.name)
        if not self.title:
            self.title = self.display_name

    @property
    def class_name(self) -> str:
        return class_name(self.name, "Screen")

    def validate(self) -> list[str]:
        problems = []
        if not NAME_RE.match(self.name):
            problems.append("Screen name must be lowercase letters, digits and _, starting with a letter.")
        if not (40 <= int(self.width) <= 420 and 30 <= int(self.height) <= 240):
            problems.append("Panel size must be 40-420 wide and 30-240 high (GUI pixels).")
        for i, w in enumerate(self.widgets, 1):
            if w.get("type") not in WIDGET_TYPES:
                problems.append(f"Widget {i}: unknown type {w.get('type')!r}.")
                continue
            try:
                x, y, wd, ht = (int(w.get(k, 0)) for k in ("x", "y", "w", "h"))
            except (TypeError, ValueError):
                problems.append(f"Widget {i}: position and size must be whole numbers.")
                continue
            if x < 0 or y < 0 or x + wd > int(self.width) or y + ht > int(self.height):
                problems.append(f"Widget {i} ({w.get('text') or w['type']}) is outside the panel.")
            if w["type"] == "button":
                if w.get("action") not in BUTTON_ACTIONS:
                    problems.append(f"Button {w.get('text')!r}: unknown action.")
                if w.get("action") == "command" and not str(w.get("value", "")).strip().lstrip("/"):
                    problems.append(f"Button {w.get('text')!r}: the command is empty.")
            if not re.match(r"^#?[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$", str(w.get("color", "#ffffff"))):
                problems.append(f"Widget {i}: colour must look like #ff8800.")
        return problems

    @staticmethod
    def argb(color: str, alpha: int = 0xFF) -> str:
        color = color.lstrip("#")
        if len(color) == 8:  # rrggbbaa
            return "0x" + color[6:].upper() + color[:6].upper()
        return f"0x{alpha:02X}" + color.upper()

    def java_widgets(self) -> list[dict]:
        """Widgets with Java-ready values (strings quoted, colours ARGB)."""
        out = []
        for w in self.widgets:
            item = dict(w)
            for key in ("x", "y", "w", "h"):
                item[key] = int(w.get(key, 0))
            item["text_java"] = java_string(str(w.get("text", "")))
            item["argb"] = self.argb(str(w.get("color", "#ffffff")), 0xFF if w["type"] != "box" else 0xC0)
            if w["type"] == "button":
                item["value_java"] = java_string(str(w.get("value", "")).strip().lstrip("/"))
                item["target_class"] = class_name(str(w.get("value", "")), "Screen")
            out.append(item)
        return out


# ==================================================================== packets
FIELD_TYPES = {
    # type -> (Java type, StreamCodec (1.20.5+), FriendlyByteBuf write, FriendlyByteBuf read (before 1.20.5))
    "int": ("int", "ByteBufCodecs.VAR_INT", "buf.writeVarInt({v})", "buf.readVarInt()"),
    "long": ("long", "ByteBufCodecs.VAR_LONG", "buf.writeVarLong({v})", "buf.readVarLong()"),
    "float": ("float", "ByteBufCodecs.FLOAT", "buf.writeFloat({v})", "buf.readFloat()"),
    "double": ("double", "ByteBufCodecs.DOUBLE", "buf.writeDouble({v})", "buf.readDouble()"),
    "bool": ("boolean", "ByteBufCodecs.BOOL", "buf.writeBoolean({v})", "buf.readBoolean()"),
    "string": ("String", "ByteBufCodecs.STRING_UTF8", "buf.writeUtf({v})", "buf.readUtf()"),
    "blockpos": ("BlockPos", "BlockPos.STREAM_CODEC", "buf.writeBlockPos({v})", "buf.readBlockPos()"),
    "uuid": ("java.util.UUID", "net.minecraft.core.UUIDUtil.STREAM_CODEC", "buf.writeUUID({v})", "buf.readUUID()"),
    # Any data: build a CompoundTag (lists of records, maps...) and read it back on the other side.
    "nbt": ("net.minecraft.nbt.CompoundTag", "ByteBufCodecs.COMPOUND_TAG", "buf.writeNbt({v})", "buf.readNbt()"),
    "int_list": ("java.util.List<Integer>", "ByteBufCodecs.VAR_INT.apply(ByteBufCodecs.list())",
                 "buf.writeCollection({v}, FriendlyByteBuf::writeVarInt)", "buf.readList(FriendlyByteBuf::readVarInt)"),
    "string_list": ("java.util.List<String>", "ByteBufCodecs.STRING_UTF8.apply(ByteBufCodecs.list())",
                    "buf.writeCollection({v}, FriendlyByteBuf::writeUtf)",
                    "buf.readList(FriendlyByteBuf::readUtf)"),
    "blockpos_list": ("java.util.List<BlockPos>", "BlockPos.STREAM_CODEC.apply(ByteBufCodecs.list())",
                      "buf.writeCollection({v}, FriendlyByteBuf::writeBlockPos)",
                      "buf.readList(FriendlyByteBuf::readBlockPos)"),
}
DIRECTIONS = {"to_server": "Client to server", "to_client": "Server to client"}


@dataclass
class PacketElement(Element):
    """A network message with typed fields. The handler body is a protected region."""

    direction: str = "to_server"
    fields: list[dict] = field(default_factory=list)  # [{"name": "amount", "type": "int"}]
    type: str = "packet"

    kind_label = "Packet"

    def __post_init__(self):
        self.type = "packet"
        if not self.display_name:
            self.display_name = default_display_name(self.name)

    @property
    def class_name(self) -> str:
        return class_name(self.name, "Payload")

    def validate(self) -> list[str]:
        problems = []
        if not NAME_RE.match(self.name):
            problems.append("Packet name must be lowercase letters, digits and _, starting with a letter.")
        if self.direction not in DIRECTIONS:
            problems.append("Direction must be to_server or to_client.")
        if not 1 <= len(self.fields) <= 6:
            problems.append("A packet needs 1 to 6 fields.")
        names = [f.get("name", "") for f in self.fields]
        for f in self.fields:
            if not re.match(r"^[a-z][A-Za-z0-9]*$", f.get("name", "")) or f.get("name") in ("type", "class"):
                problems.append(f"Field name {f.get('name')!r} must be like amount or targetPos.")
            if f.get("type") not in FIELD_TYPES:
                problems.append(f"Field {f.get('name')!r}: type must be one of {', '.join(FIELD_TYPES)}.")
        if len(set(names)) != len(names):
            problems.append("Field names must be different.")
        return problems

    def java_fields(self) -> list[dict]:
        out = []
        for f in self.fields:
            java, codec, write, read = FIELD_TYPES[f["type"]]
            out.append({"name": f["name"], "java": java, "codec": codec, "write": write.format(v=f["name"]),
                        "read": read})
        return out


# ===================================================================== mixins
INJECT_POINTS = {"HEAD": "At the start", "RETURN": "Before each return", "TAIL": "At the end"}
MIXIN_SIDES = ("common", "client", "server")


@dataclass
class MixinElement(Element):
    """Run code inside a Minecraft method. The injected body is a protected region."""

    target_class: str = "net.minecraft.server.MinecraftServer"
    method: str = "tickServer"
    returns: str = "void"  # Java return type of the target method, e.g. boolean
    at: str = "HEAD"
    cancellable: bool = False
    side: str = "common"
    # Optional: write this line to the log each time the code runs (handy to check it works).
    log_message: str = ""
    type: str = "mixin"

    kind_label = "Mixin"

    def __post_init__(self):
        self.type = "mixin"
        if not self.display_name:
            self.display_name = default_display_name(self.name)

    @property
    def class_name(self) -> str:
        return class_name(self.name, "Mixin")

    @property
    def target_simple(self) -> str:
        return self.target_class.rsplit(".", 1)[-1]

    @property
    def boxed_return(self) -> str:
        boxes = {"boolean": "Boolean", "int": "Integer", "float": "Float", "double": "Double", "long": "Long",
                 "byte": "Byte", "short": "Short", "char": "Character"}
        return boxes.get(self.returns, self.returns)

    def validate(self) -> list[str]:
        problems = []
        if not NAME_RE.match(self.name):
            problems.append("Mixin name must be lowercase letters, digits and _, starting with a letter.")
        if not CLASS_RE.match(self.target_class):
            problems.append("Target class must be a full class name, e.g. net.minecraft.server.MinecraftServer.")
        if not JAVA_IDENT_RE.match(self.method):
            problems.append("Method must be a method name, e.g. tickServer.")
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_.<>, ?\[\]]*$", self.returns):
            problems.append("Return type must be a Java type, e.g. void, boolean or net.minecraft.world.InteractionResult.")
        if self.at not in INJECT_POINTS:
            problems.append(f"Injection point must be one of {', '.join(INJECT_POINTS)}.")
        if self.side not in MIXIN_SIDES:
            problems.append(f"Side must be one of {', '.join(MIXIN_SIDES)}.")
        return problems


# ======================================================================= ores
DIMENSIONS = {
    "overworld": ("Overworld", [("tag_match", "minecraft:stone_ore_replaceables"),
                                ("tag_match", "minecraft:deepslate_ore_replaceables")]),
    "nether": ("The Nether", [("tag_match", "minecraft:base_stone_nether")]),
    "end": ("The End", [("block_match", "minecraft:end_stone")]),
}
BIOME_TAGS = {"overworld": "#minecraft:is_overworld", "nether": "#minecraft:is_nether", "end": "#minecraft:is_end"}


@dataclass
class OreElement(Element):
    """Generate a block as ore veins in a dimension."""

    block: str = ""
    deepslate_block: str = ""  # optional variant placed in deepslate (overworld)
    vein_size: int = 8
    veins_per_chunk: int = 8
    min_y: int = -64
    max_y: int = 64
    dimension: str = "overworld"
    type: str = "ore"

    kind_label = "Ore generation"

    def __post_init__(self):
        self.type = "ore"
        if not self.display_name:
            self.display_name = default_display_name(self.name)

    def validate(self) -> list[str]:
        problems = []
        if not NAME_RE.match(self.name):
            problems.append("Name must be lowercase letters, digits and _, starting with a letter.")
        for label, value in (("Block", self.block), ("Deepslate block", self.deepslate_block)):
            if (value or label == "Block") and (not ITEM_ID_RE.match(value) or value.startswith("#")):
                problems.append(f"{label} must be a block id, e.g. ruby_ore.")
        if not 1 <= int(self.vein_size) <= 64:
            problems.append("Vein size must be 1 to 64 blocks.")
        if not 1 <= int(self.veins_per_chunk) <= 256:
            problems.append("Veins per chunk must be 1 to 256.")
        if not -64 <= int(self.min_y) <= int(self.max_y) <= 320:
            problems.append("Heights must be between -64 and 320, with the lowest not above the highest.")
        if self.dimension not in DIMENSIONS:
            problems.append(f"Dimension must be one of {', '.join(DIMENSIONS)}.")
        return problems

    def configured_feature(self, mod_id: str) -> dict:
        targets = []
        rules = DIMENSIONS[self.dimension][1]
        for i, (kind, value) in enumerate(rules):
            block = full_id(self.block, mod_id)
            if i == 1 and self.deepslate_block:
                block = full_id(self.deepslate_block, mod_id)
            test = ({"predicate_type": "minecraft:tag_match", "tag": value.lstrip("#")} if kind == "tag_match"
                    else {"predicate_type": "minecraft:block_match", "block": value})
            targets.append({"state": {"Name": block}, "target": test})
        return {"type": "minecraft:ore", "config": {"discard_chance_on_air_exposure": 0.0,
                                                    "size": int(self.vein_size), "targets": targets}}

    def placed_feature(self, mod_id: str) -> dict:
        return {
            "feature": f"{mod_id}:{self.name}",
            "placement": [
                {"type": "minecraft:count", "count": int(self.veins_per_chunk)},
                {"type": "minecraft:in_square"},
                {"type": "minecraft:height_range", "height": {
                    "type": "minecraft:uniform",
                    "min_inclusive": {"absolute": int(self.min_y)},
                    "max_inclusive": {"absolute": int(self.max_y)},
                }},
                {"type": "minecraft:biome"},
            ],
        }

    def biome_modifier(self, mod_id: str, loader: str) -> dict:
        return {"type": f"{loader}:add_features", "biomes": BIOME_TAGS[self.dimension],
                "features": f"{mod_id}:{self.name}", "step": "underground_ores"}

    @property
    def fabric_selector(self) -> str:
        return {"overworld": "foundInOverworld", "nether": "foundInTheNether", "end": "foundInTheEnd"}[self.dimension]


DESIGNER_TYPES = {"event": EventElement, "screen": ScreenElement, "packet": PacketElement,
                  "mixin": MixinElement, "ore": OreElement}
ELEMENT_TYPES.update(DESIGNER_TYPES)
