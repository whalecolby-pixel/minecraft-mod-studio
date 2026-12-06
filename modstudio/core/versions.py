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


def minecraft_versions() -> list[str]:
    return sorted(load_catalog()["versions"], key=parse_mc_version, reverse=True)


def loaders_for(mc_version: str) -> list[str]:
    """Loaders with catalog values and a template pack for this Minecraft version."""
    from modstudio.core.generator import available_packs  # local import: generator imports nothing from here

    available = load_catalog()["versions"].get(mc_version, {}).get("loaders", {})
    era = "modern" if is_unobfuscated(mc_version) else "legacy"
    packs = set(available_packs())
    return [loader for loader in LOADERS if loader in available and f"{loader}-{era}" in packs]


def get_loader_versions(mc_version: str, loader: str) -> LoaderVersions:
    try:
        values = load_catalog()["versions"][mc_version]["loaders"][loader]
    except KeyError as exc:
        raise KeyError(f"{LOADER_LABELS.get(loader, loader)} is not configured for Minecraft {mc_version}") from exc
    return LoaderVersions(mc_version, loader, dict(values))
