"""Pull the newest loader builds for a Minecraft version from the loaders' public Maven metadata.

Every lookup is best-effort: a failure for one loader leaves the bundled default in place.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

import httpx

from modstudio.core import versions
from modstudio.core.versions import save_user_overrides

TIMEOUT = httpx.Timeout(15.0)
FABRIC_META = "https://meta.fabricmc.net/v2/versions/loader"
FABRIC_API_MAVEN = "https://maven.fabricmc.net/net/fabricmc/fabric-api/fabric-api/maven-metadata.xml"
NEOFORGE_MAVEN = "https://maven.neoforged.net/releases/net/neoforged/neoforge/maven-metadata.xml"
FORGE_MAVEN = "https://maven.minecraftforge.net/net/minecraftforge/forge/maven-metadata.xml"
QUILT_LOADER_MAVEN = "https://maven.quiltmc.org/repository/release/org/quiltmc/quilt-loader/maven-metadata.xml"
MOJANG_MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"


def neoforge_prefix(mc_version: str) -> str:
    """NeoForge numbering: 1.21.1 -> '21.1.', 26.1.2 -> '26.1.2.'."""
    parts = mc_version.split(".")
    if parts[0] == "1":
        return f"{parts[1]}.{parts[2] if len(parts) > 2 else 0}."
    return f"{mc_version}."


def pick_neoforge(versions: list[str], mc_version: str) -> str | None:
    """Newest stable build for the Minecraft version, else the newest beta."""
    prefix = neoforge_prefix(mc_version)
    matching = [v for v in versions if v.startswith(prefix)]
    stable = [v for v in matching if "-" not in v]
    chosen = stable or matching
    return chosen[-1] if chosen else None


def pick_forge(versions: list[str], mc_version: str) -> str | None:
    matching = [v for v in versions if v.startswith(f"{mc_version}-")]
    return matching[-1] if matching else None


def _maven_versions(client: httpx.Client, url: str) -> list[str]:
    response = client.get(url)
    response.raise_for_status()
    root = ET.fromstring(response.text)
    return [node.text for node in root.iter("version") if node.text]


def resolve_latest(mc_version: str, loaders: list[str]) -> tuple[dict, dict[str, str]]:
    """Return (catalog overrides, errors by loader)."""
    found: dict[str, dict] = {}
    errors: dict[str, str] = {}
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
        fabric_api = None
        if "fabric" in loaders or "quilt" in loaders:
            try:
                candidates = [v for v in _maven_versions(client, FABRIC_API_MAVEN) if v.endswith(f"+{mc_version}")]
                fabric_api = candidates[-1] if candidates else None
            except Exception as exc:  # noqa: BLE001 - surface any network/parse failure
                errors["fabric_api"] = str(exc)
        if "fabric" in loaders:
            try:
                response = client.get(f"{FABRIC_META}/{mc_version}", params={"limit": 1})
                response.raise_for_status()
                entries = response.json()
                values = {}
                if entries:
                    values["loader"] = entries[0]["loader"]["version"]
                if fabric_api:
                    values["fabric_api"] = fabric_api
                found["fabric"] = values
            except Exception as exc:  # noqa: BLE001
                errors["fabric"] = str(exc)
        for loader, url, pick in (("neoforge", NEOFORGE_MAVEN, pick_neoforge), ("forge", FORGE_MAVEN, pick_forge)):
            if loader not in loaders:
                continue
            try:
                version = pick(_maven_versions(client, url), mc_version)
                if version:
                    found[loader] = {loader: version}
            except Exception as exc:  # noqa: BLE001
                errors[loader] = str(exc)
        if "quilt" in loaders:
            values = {"fabric_api": fabric_api} if fabric_api else {}
            try:
                quilt = pick_quilt_loader(_maven_versions(client, QUILT_LOADER_MAVEN))
                if quilt:
                    values["quilt_loader"] = quilt
            except Exception as exc:  # noqa: BLE001
                errors["quilt"] = str(exc)
            found["quilt"] = values
    overrides = {"versions": {mc_version: {"loaders": {k: v for k, v in found.items() if v}}}}
    return overrides, errors


def pick_quilt_loader(found: list[str]) -> str | None:
    """Newest Quilt Loader (its betas are what supports new Minecraft versions)."""
    return found[-1] if found else None


def fetch_releases() -> list[str]:
    """Minecraft release versions the studio supports, from Mojang's version list (cached)."""
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
        response = client.get(MOJANG_MANIFEST)
        response.raise_for_status()
        manifest = response.json()
    releases = [v["id"] for v in manifest.get("versions", []) if v.get("type") == "release"]
    releases = [v for v in releases if versions.is_supported(v)]
    if releases:
        versions.save_release_list(releases)
    return releases


def ensure_versions(mc_version: str, loader: str) -> dict[str, str]:
    """Look up any versions a new project still needs. Returns errors (empty when ready)."""
    if versions.is_ready(mc_version, loader):
        return {}
    errors = refresh(mc_version, [loader])
    missing = versions.get_loader_versions(mc_version, loader).missing
    if missing:
        errors.setdefault(loader, f"No {versions.LOADER_LABELS[loader]} build found for Minecraft {mc_version} "
                                  f"(missing {', '.join(missing)}).")
    return errors


def refresh(mc_version: str, loaders: list[str]) -> dict[str, str]:
    """Resolve and persist newer versions. Returns per-loader errors (empty on full success)."""
    overrides, errors = resolve_latest(mc_version, loaders)
    save_user_overrides(overrides)
    return errors
