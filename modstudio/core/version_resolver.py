"""Pull the newest loader builds (Fabric for now) for a Minecraft version from the loaders' public metadata.

Every lookup is best-effort: a failure for one loader leaves the bundled default in place.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

import httpx

from modstudio.core.versions import save_user_overrides

TIMEOUT = httpx.Timeout(15.0)
FABRIC_META = "https://meta.fabricmc.net/v2/versions/loader"
FABRIC_API_MAVEN = "https://maven.fabricmc.net/net/fabricmc/fabric-api/fabric-api/maven-metadata.xml"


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
        if "fabric" in loaders:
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
    overrides = {"versions": {mc_version: {"loaders": {k: v for k, v in found.items() if v}}}}
    return overrides, errors


def refresh(mc_version: str, loaders: list[str]) -> dict[str, str]:
    """Resolve and persist newer versions. Returns per-loader errors (empty on full success)."""
    overrides, errors = resolve_latest(mc_version, loaders)
    save_user_overrides(overrides)
    return errors
