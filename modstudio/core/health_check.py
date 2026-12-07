"""Performance and compatibility checks for a mod.

``performance_checks`` looks at the mod's content for things that make the game slow or heavy.
``measure_commands``/``parse_tick_report`` time the running test server. ``compat_checks`` looks for
things that show up wrong next to popular mods, and ``POPULAR_MODS`` lists the mods the studio can
fetch from Modrinth to test with.
"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass
from pathlib import Path

from modstudio.core import versions


@dataclass
class Check:
    level: str  # "good", "tip" or "warn"
    title: str
    detail: str
    element: str = ""  # the element to open, if any


def _png_size(path: Path) -> tuple[int, int] | None:
    try:
        with path.open("rb") as f:
            head = f.read(24)
    except OSError:
        return None
    if len(head) < 24 or not head.startswith(b"\x89PNG"):
        return None
    return struct.unpack(">II", head[16:24])


def _has_see_through_pixels(path: Path) -> bool:
    from modstudio.core import pixel_art

    try:
        pixels = pixel_art.decode_png(path.read_bytes())
    except Exception:  # noqa: BLE001 - an odd PNG is not worth failing the check
        return False
    return any(px[3] < 255 for row in pixels for px in row)


def performance_checks(store, elements: list) -> list[Check]:
    checks: list[Check] = []
    for e in elements:
        if e.type in ("item", "block"):
            size = _png_size(store.texture_for(e.name))
            if size and max(size) > 128:
                checks.append(Check("warn", f"{e.display_name or e.name} has a very big picture ({size[0]}×{size[1]})",
                                    "Minecraft pictures are usually 16×16 or 32×32. Big ones use more memory and "
                                    "can stutter with many mods. Shrink it to 16×16 or 32×32.", e.name))
        elif e.type == "sound":
            sound = store.sound_for(e.name)
            if sound.exists() and sound.stat().st_size > 1_500_000:
                mb = sound.stat().st_size / 1_000_000
                checks.append(Check("tip", f"The sound {e.name} is large ({mb:.1f} MB)",
                                    "Long sounds load slowly. Short sound effects should be a few seconds.", e.name))
        elif e.type == "ore":
            per_chunk, size = int(getattr(e, "veins_per_chunk", 0)), int(getattr(e, "vein_size", 0))
            if per_chunk * size > 300:
                checks.append(Check("warn", f"{e.display_name or e.name} places a lot of ore",
                                    f"{per_chunk} veins of up to {size} blocks in every chunk slows down making new "
                                    "land. Iron uses about 10 veins of 9.", e.name))
        elif e.type == "loot":
            rolls = sum(int(p.get("rolls_max", 1)) for p in getattr(e, "pools", []))
            if rolls > 40:
                checks.append(Check("tip", f"{e.display_name or e.name} rolls {rolls} times",
                                    "Many rolls fill chests with a lot of items at once.", e.name))
        elif e.type == "mob":
            if float(e.health) > 300 or float(getattr(e, "size", 1)) > 4:
                checks.append(Check("tip", f"{e.display_name or e.name} is huge",
                                    "Very big or very tough mobs are fine as bosses; many of them at once slow "
                                    "the game.", e.name))
        elif e.type == "event":
            steps = len(getattr(e, "nodes", []))
            heavy = sum(1 for n in e.nodes if n.get("kind") in ("explosion", "summon", "spawn_mob", "lightning"))
            if steps > 30 or heavy > 5:
                checks.append(Check("tip", f"The event {e.name} does a lot at once",
                                    f"{steps} steps, {heavy} of them explosions or new mobs. If it runs often "
                                    "(like on every block broken), the game can lag.", e.name))
    if not checks:
        checks.append(Check("good", "Nothing heavy found", "Your content looks light. Measure a running game "
                                                           "below to be sure."))
    return checks


# --------------------------------------------------------------------- measuring
def measure_commands(mc_version: str) -> tuple[str, str]:
    """(start, finish) commands; run ``finish`` about 10 seconds after ``start``."""
    if versions.parse_mc_version(mc_version) >= (1, 20, 3):
        return "tick query", "tick query"
    return "debug start", "debug stop"


@dataclass
class TickReport:
    mspt: float  # milliseconds per tick (50 is the most the game can take and keep up)
    tps: float

    @property
    def verdict(self) -> Check:
        if self.mspt < 25:
            return Check("good", f"Smooth: {self.mspt:.1f} ms per tick",
                         "The server needs well under its 50 ms budget per tick.")
        if self.mspt < 45:
            return Check("tip", f"Busy: {self.mspt:.1f} ms per tick",
                         "The server keeps up, but there is not much room left for other mods or players.")
        return Check("warn", f"Too slow: {self.mspt:.1f} ms per tick ({self.tps:.1f} ticks a second)",
                     "The game is lagging. Turn content off one piece at a time to find the cause, or "
                     "check the ore and event tips above.")


def parse_tick_report(text: str) -> TickReport | None:
    """Read ``tick query`` (1.20.3+) or ``debug stop`` output."""
    match = re.search(r"Average time per tick:\s*([\d.]+)\s*ms", text)
    if match:
        mspt = float(match.group(1))
        return TickReport(mspt, min(20.0, 1000 / mspt if mspt else 20.0))
    match = re.search(r"after ([\d.]+) seconds? and (\d+) ticks \(([\d.]+) ticks per second\)", text)
    if match:
        tps = float(match.group(3))
        return TickReport(1000 / tps if tps else 999.0, tps)
    return None


# ------------------------------------------------------------------ compatibility
@dataclass(frozen=True)
class PopularMod:
    slug: str  # Modrinth project slug
    title: str
    why: str
    loaders: tuple[str, ...]
    side: str = "both"  # "client" when it only belongs on players' games


POPULAR_MODS = (
    PopularMod("jei", "Just Enough Items", "Shows every item and recipe. Players use it to find yours.",
               ("fabric", "neoforge", "forge")),
    PopularMod("emi", "EMI", "Another recipe viewer, popular in newer packs.", ("fabric", "neoforge", "forge", "quilt")),
    PopularMod("jade", "Jade", "Shows what block or mob you are looking at, with its name.",
               ("fabric", "neoforge", "forge", "quilt")),
    PopularMod("sodium", "Sodium", "Makes the game draw much faster. Most players have it.",
               ("fabric", "neoforge", "quilt"), "client"),
    PopularMod("iris", "Iris Shaders", "Shaders. Goes with Sodium.", ("fabric", "neoforge", "quilt"), "client"),
    PopularMod("lithium", "Lithium", "Speeds up game logic on servers.", ("fabric", "neoforge", "quilt")),
    PopularMod("modmenu", "Mod Menu", "Lists mods with their icon and description on Fabric.", ("fabric", "quilt"),
               "client"),
    PopularMod("ferrite-core", "FerriteCore", "Uses less memory.", ("fabric", "neoforge", "forge", "quilt")),
)


def popular_for(loader: str) -> list[PopularMod]:
    return [m for m in POPULAR_MODS if loader in m.loaders]


def compat_checks(project, store, elements: list, root: Path) -> list[Check]:
    checks: list[Check] = []
    if not project.description.strip():
        checks.append(Check("tip", "Your mod has no description",
                            "Mod Menu, the mods list and Modrinth show it. Write one sentence in the box below."))
    for e in elements:
        if e.type == "block" and not getattr(e, "custom_model", False):
            texture = store.texture_for(e.name)
            if texture.exists() and _has_see_through_pixels(texture):
                checks.append(Check("warn", f"{e.display_name or e.name} has see-through pixels",
                                    "Full blocks are drawn solid, so the clear parts show as black or grey "
                                    "(in vanilla and with Sodium). Fill them in, or give it a custom model.", e.name))
    names = {}
    for e in elements:
        if e.type in ("item", "block") and e.display_name:
            names.setdefault(e.display_name.strip().lower(), []).append(e.name)
    for display, owners in names.items():
        if len(owners) > 1:
            checks.append(Check("tip", f"Two things are called \"{display}\"",
                                f"{', '.join(owners)} share a name, which is confusing in JEI and EMI searches.",
                                owners[0]))
    if not checks:
        checks.append(Check("good", "Ready for popular mods", "Names, pictures and recipes look right for recipe "
                                                              "viewers like JEI and EMI."))
    return checks


LOG_PROBLEM = re.compile(r"(ERROR|Exception|Caused by|Failed to|Couldn't)", re.IGNORECASE)


def log_problems(text: str, mod_ids: list[str], limit: int = 12) -> list[str]:
    """Error lines in a game log that mention one of ``mod_ids`` (your mod or the test mods)."""
    ids = [i.lower() for i in mod_ids if i]
    out = []
    for line in text.splitlines():
        low = line.lower()
        if LOG_PROBLEM.search(line) and any(i in low for i in ids):
            out.append(line.strip()[:300])
            if len(out) >= limit:
                break
    return out
