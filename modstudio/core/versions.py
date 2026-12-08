"""Minecraft version catalog, loader support matrix and Java version mapping."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from modstudio.core.paths import DATA_DIR, config_dir

LOADERS = ("fabric", "forge", "neoforge", "quilt")
LOADER_LABELS = {"fabric": "Fabric", "forge": "Forge", "neoforge": "NeoForge", "quilt": "Quilt"}


def parse_mc_version(version: str) -> tuple[int, ...]:
    """'1.20.4' -> (1, 20, 4); '26.1' -> (26, 1, 0). Snapshot suffixes are ignored."""
    match = re.match(r"^(\d+)\.(\d+)(?:\.(\d+))?", version.strip())
    if not match:
        raise ValueError(f"Unrecognised Minecraft version: {version!r}")
    return tuple(int(part or 0) for part in match.groups())


def required_java(mc_version: str) -> int:
    """Java major version that a given Minecraft version needs.

    1.16.x and older -> 8, 1.17 to 1.20.4 -> 17, 1.20.5 to 1.21.x -> 21,
    year-based versions (26.1 and later) -> 25.
    """
    parsed = parse_mc_version(mc_version)
    if parsed[0] >= 26:
        return 25
    if parsed < (1, 17, 0):
        return 8
    if parsed < (1, 20, 5):
        return 17
    return 21


def is_unobfuscated(mc_version: str) -> bool:
    """Minecraft 26.1 and later ship unobfuscated: no remapping, Mojang names everywhere."""
    return parse_mc_version(mc_version)[0] >= 26


def gradle_java(mc_version: str, imported: bool = False) -> int:
    """Java the studio runs Gradle (and the Fabric test game) with.

    Today's build plugins need Java 21 or newer to run, so 1.20.1-1.20.4 projects run Gradle on
    Java 21 and still compile for Java 17 (``options.release``). Imported mods for versions
    older than the studio's own templates get the Java their Minecraft version shipped with."""
    if imported and not is_supported(mc_version):
        return required_java(mc_version)
    return max(required_java(mc_version), 21)


# Oldest Minecraft version the studio makes projects for, and the newest one its templates
# were tested on in CI. Newer versions are offered with a warning.
OLDEST_SUPPORTED = "1.20.1"
NEWEST_TESTED = "26.1.2"

# Release versions the studio knows without going online (newest first is not required).
KNOWN_RELEASES = [
    "1.20.1", "1.20.2", "1.20.3", "1.20.4", "1.20.5", "1.20.6",
    "1.21", "1.21.1", "1.21.2", "1.21.3", "1.21.4", "1.21.5", "1.21.6", "1.21.7", "1.21.8",
    "1.21.9", "1.21.10", "1.21.11", "26.1", "26.1.1", "26.1.2",
]


def at_least(mc_version: str, other: str) -> bool:
    return parse_mc_version(mc_version) >= parse_mc_version(other)


def is_supported(mc_version: str) -> bool:
    try:
        return at_least(mc_version, OLDEST_SUPPORTED)
    except ValueError:
        return False


def is_newer_than_tested(mc_version: str) -> bool:
    return parse_mc_version(mc_version) > parse_mc_version(NEWEST_TESTED)


def loader_supports(loader: str, mc_version: str) -> bool:
    """Which loaders the studio's templates cover for a Minecraft version."""
    if not is_supported(mc_version):
        return False
    if loader == "fabric":
        return True
    if loader == "neoforge":
        return at_least(mc_version, "1.20.4")
    if loader == "forge":
        return mc_version == "1.20.1" or is_unobfuscated(mc_version)
    if loader == "quilt":
        return is_unobfuscated(mc_version)
    return False


def features(mc_version: str) -> dict:
    """Facts about a Minecraft version that change the generated code and data files."""
    v = parse_mc_version(mc_version)
    return {
        # 1.21 renamed data folders to singular names (recipe, loot_table, tags/block).
        "plural_data": v < (1, 21, 0),
        # Recipe JSON: "old" (1.20.1-1.20.4), "object" ingredients (1.20.5-1.21.1), "string" (1.21.2+).
        "recipe_style": "old" if v < (1, 20, 5) else "object" if v < (1, 21, 2) else "string",
        # 1.21.4 added item model definitions in assets/<mod>/items/.
        "item_defs": v >= (1, 21, 4),
        # 1.21.2: items and blocks must know their registry id (Properties.setId).
        "set_id": v >= (1, 21, 2),
        # 1.21.2: Registry.get(id) became getValue(id) (get returns an Optional holder now).
        "registry_get_value": v >= (1, 21, 2),
        # Before 1.21.2 block entity types are made with BlockEntityType.Builder.of(..).build(null).
        "block_entity_builder": v < (1, 21, 2),
        # 1.21.2: Item use callbacks return InteractionResult instead of InteractionResultHolder.
        "use_holder": v < (1, 21, 2),
        # 1.20.5: CustomPacketPayload + StreamCodec networking (the packet designer needs it).
        "payloads": v >= (1, 20, 5),
        # 1.20.5: item stacks became data components (item NBT in commands changed).
        "components": v >= (1, 20, 5),
        # Identifier: 1.20.x new ResourceLocation(..), 1.21-1.21.10 ResourceLocation.fromNamespaceAndPath,
        # 1.21.11+ Identifier.fromNamespaceAndPath.
        "rl_class": "Identifier" if v >= (1, 21, 11) else "ResourceLocation",
        "rl_constructor": v < (1, 21, 0),
        # NeoForge 21.6+: sending from the client goes through ClientPacketDistributor.
        "client_packet_distributor": v >= (1, 21, 6),
        # NeoForge moved its metadata file to neoforge.mods.toml in 1.20.5.
        "neoforge_toml": "neoforge.mods.toml" if v >= (1, 20, 5) else "mods.toml",
        # Resource/data pack format for pack.mcmeta (Forge needs one).
        "pack_format": 15 if v < (1, 20, 2) else 84,
    }


def data_dirs(mc_version: str) -> dict:
    plural = features(mc_version)["plural_data"]
    return {
        "recipe": "recipes" if plural else "recipe",
        "loot_table": "loot_tables" if plural else "loot_table",
        "block_tags": "blocks" if plural else "block",
        "item_tags": "items" if plural else "item",
    }


def identifier_java(mc_version: str, namespace: str, path: str) -> str:
    """Java expression for an id; ``namespace`` and ``path`` are Java expressions."""
    f = features(mc_version)
    if f["rl_constructor"]:
        return f"new ResourceLocation({namespace}, {path})"
    return f"{f['rl_class']}.fromNamespaceAndPath({namespace}, {path})"


# Build tool versions that do not depend on the exact Minecraft version, per loader and era.
TOOLCHAIN = {
    ("fabric", "legacy"): {"gradle": "9.4.0", "loom": "1.15-SNAPSHOT", "loader": "0.18.4"},
    ("fabric", "modern"): {"gradle": "9.4.0", "loom": "1.15-SNAPSHOT", "loader": "0.18.4"},
    ("quilt", "modern"): {"gradle": "9.4.0", "loom": "1.15-SNAPSHOT", "quilt_loader": "0.31.0-beta.6"},
    ("neoforge", "legacy"): {"gradle": "9.4.0", "moddev": "2.0.149"},
    ("neoforge", "modern"): {"gradle": "9.4.0", "moddev": "2.0.149"},
    ("forge", "legacy"): {"gradle": "9.4.0", "moddev": "2.0.149"},
    ("forge", "modern"): {"gradle": "9.5.0", "forgegradle": "7.0.41"},
}

# Versions that must come from the web (or the bundled catalog) for each loader.
REQUIRED_KEYS = {
    "fabric": ("fabric_api",),
    "quilt": ("fabric_api",),
    "neoforge": ("neoforge",),
    "forge": ("forge",),
}


@dataclass(frozen=True)
class LoaderVersions:
    mc_version: str
    loader: str
    values: dict

    @property
    def gradle(self) -> str:
        return self.values["gradle"]

    @property
    def java(self) -> int:
        return required_java(self.mc_version)

    @property
    def unobfuscated(self) -> bool:
        return is_unobfuscated(self.mc_version)

    @property
    def missing(self) -> list[str]:
        """Version keys still unknown: look them up with version_resolver before generating."""
        return [key for key in REQUIRED_KEYS.get(self.loader, ()) if not self.values.get(key)]


def _user_catalog_path() -> Path:
    return config_dir() / "versions.json"


@lru_cache(maxsize=1)
def load_catalog() -> dict:
    """Bundled catalog, overlaid with the user's refreshed copy if one exists."""
    catalog = json.loads((DATA_DIR / "versions.json").read_text(encoding="utf-8"))
    user_path = _user_catalog_path()
    if user_path.exists():
        user = json.loads(user_path.read_text(encoding="utf-8"))
        for mc, entry in user.get("versions", {}).items():
            target = catalog["versions"].setdefault(mc, {"loaders": {}})
            for loader, values in entry.get("loaders", {}).items():
                target["loaders"].setdefault(loader, {}).update(values)
    return catalog


def save_user_overrides(overrides: dict) -> None:
    path = _user_catalog_path()
    existing = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"versions": {}}
    for mc, entry in overrides.get("versions", {}).items():
        target = existing["versions"].setdefault(mc, {"loaders": {}})
        for loader, values in entry.get("loaders", {}).items():
            target["loaders"].setdefault(loader, {}).update(values)
    path.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    load_catalog.cache_clear()


def _cached_release_list() -> list[str]:
    path = config_dir() / "minecraft_releases.json"
    if path.exists():
        try:
            return list(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return []
    return []


def save_release_list(releases: list[str]) -> None:
    (config_dir() / "minecraft_releases.json").write_text(json.dumps(releases, indent=1), encoding="utf-8")
    load_catalog.cache_clear()


def minecraft_versions() -> list[str]:
    """Every Minecraft release the studio can make a project for, newest first."""
    names = set(KNOWN_RELEASES) | set(_cached_release_list()) | set(load_catalog()["versions"])
    return sorted((v for v in names if is_supported(v)), key=parse_mc_version, reverse=True)


def loaders_for(mc_version: str) -> list[str]:
    """Loaders with templates for this Minecraft version (versions may still need a web lookup)."""
    from modstudio.core.generator import available_packs  # local import: generator imports nothing from here

    era = "modern" if is_unobfuscated(mc_version) else "legacy"
    packs = set(available_packs())
    return [loader for loader in LOADERS if loader_supports(loader, mc_version) and f"{loader}-{era}" in packs]


def get_loader_versions(mc_version: str, loader: str) -> LoaderVersions:
    """Build tool defaults merged with the catalog (bundled, then the user's refreshed copy)."""
    if not loader_supports(loader, mc_version):
        raise KeyError(f"{LOADER_LABELS.get(loader, loader)} is not available for Minecraft {mc_version}")
    era = "modern" if is_unobfuscated(mc_version) else "legacy"
    values = dict(TOOLCHAIN.get((loader, era), {}))
    values.update(load_catalog()["versions"].get(mc_version, {}).get("loaders", {}).get(loader, {}))
    return LoaderVersions(mc_version, loader, values)


def is_ready(mc_version: str, loader: str) -> bool:
    """True when every version a project needs is known without going online."""
    try:
        return not get_loader_versions(mc_version, loader).missing
    except KeyError:
        return False
