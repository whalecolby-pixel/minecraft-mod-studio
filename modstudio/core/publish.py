"""Publish finished jars (from Release) to Modrinth and CurseForge with the person's own tokens.

The project page itself is made once on the website (both sites review new projects); after that
the studio uploads each new version: the jar, its Minecraft version, its loader and a changelog.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import httpx

from modstudio import __version__

MODRINTH_API = "https://api.modrinth.com/v2"
CURSEFORGE_UPLOAD_API = "https://minecraft.curseforge.com/api"
MODRINTH_TOKEN_URL = "https://modrinth.com/settings/pats"
CURSEFORGE_TOKEN_URL = "https://legacy.curseforge.com/account/api-tokens"
FABRIC_API_MODRINTH = "P7dR8mSH"
USER_AGENT = f"MinecraftModStudio/{__version__} (desktop mod development tool)"
JAR_RE = re.compile(r"^(?P<mod>[a-z0-9_]+)-(?P<version>.+)\+(?P<mc>[0-9][0-9.]*)-(?P<loader>[a-z]+)\.jar$")
CURSEFORGE_LOADER_NAMES = {"fabric": "fabric", "forge": "forge", "neoforge": "neoforge", "quilt": "quilt"}


class PublishError(RuntimeError):
    pass


@dataclass(frozen=True)
class BuiltJar:
    path: Path
    version: str
    mc: str
    loader: str

    @property
    def label(self) -> str:
        return f"{self.path.name}"


def built_jars(release_folder: Path) -> list[BuiltJar]:
    """The jars Release made for this version (``<mod>-<version>+<mc>-<loader>.jar``)."""
    jars = []
    if release_folder.is_dir():
        for path in sorted(release_folder.glob("*.jar")):
            match = JAR_RE.match(path.name)
            if match:
                jars.append(BuiltJar(path, match["version"], match["mc"], match["loader"]))
    return jars


def version_type(version: str) -> str:
    low = version.lower()
    return "alpha" if "alpha" in low else "beta" if "beta" in low or low.startswith("0.") else "release"


def _error(site: str, response: httpx.Response) -> PublishError:
    try:
        data = response.json()
        message = data.get("description") or data.get("errorMessage") or data.get("error") or response.text
    except ValueError:
        message = response.text
    if response.status_code in (401, 403):
        return PublishError(f"{site} did not accept the token (or it cannot upload to this project). "
                            "Check the token and the project in the publish window.")
    return PublishError(f"{site} said {response.status_code}: {str(message)[:300]}")


# ------------------------------------------------------------------ Modrinth
class Modrinth:
    def __init__(self, token: str, client: httpx.Client | None = None):
        if not token.strip():
            raise PublishError("Paste a Modrinth token first.")
        self.client = client or httpx.Client(timeout=httpx.Timeout(120.0), headers={
            "Authorization": token.strip(), "User-Agent": USER_AGENT})

    def project_id(self, slug_or_id: str) -> str:
        try:
            response = self.client.get(f"{MODRINTH_API}/project/{slug_or_id.strip()}")
        except httpx.HTTPError as exc:
            raise PublishError(f"Could not reach Modrinth: {exc}") from exc
        if response.status_code == 404:
            raise PublishError(f"Modrinth has no project called {slug_or_id!r}. Make it on modrinth.com first "
                               "(Create a project), then paste its name from the page address.")
        if response.status_code != 200:
            raise _error("Modrinth", response)
        return response.json()["id"]

    def upload(self, project: str, jar: BuiltJar, changelog: str, release_type: str = "") -> str:
        """Upload one jar as a new version. Returns the version's page address."""
        project_id = self.project_id(project)
        loaders = ["fabric", "quilt"] if jar.loader == "quilt" else [jar.loader]
        deps = ([{"project_id": FABRIC_API_MODRINTH, "dependency_type": "required"}]
                if jar.loader in ("fabric", "quilt") else [])
        data = {
            "name": f"{jar.version} for {jar.loader.title()} {jar.mc}",
            "version_number": f"{jar.version}+{jar.mc}-{jar.loader}",
            "changelog": changelog or "",
            "dependencies": deps,
            "game_versions": [jar.mc],
            "version_type": release_type or version_type(jar.version),
            "loaders": loaders,
            "featured": False,
            "project_id": project_id,
            "file_parts": ["file"],
            "primary_file": "file",
        }
        try:
            with jar.path.open("rb") as f:
                response = self.client.post(f"{MODRINTH_API}/version", data={"data": json.dumps(data)},
                                            files={"file": (jar.path.name, f, "application/java-archive")})
        except httpx.HTTPError as exc:
            raise PublishError(f"Uploading to Modrinth failed: {exc}") from exc
        if response.status_code not in (200, 201):
            raise _error("Modrinth", response)
        version = response.json()
        return f"https://modrinth.com/mod/{project}/version/{version.get('id', '')}"


# ---------------------------------------------------------------- CurseForge
class CurseForge:
    def __init__(self, token: str, client: httpx.Client | None = None):
        if not token.strip():
            raise PublishError("Paste a CurseForge upload token first.")
        self.client = client or httpx.Client(timeout=httpx.Timeout(120.0), headers={
            "X-Api-Token": token.strip(), "User-Agent": USER_AGENT})
        self._versions: list[dict] | None = None
        self._types: list[dict] | None = None

    def _get(self, path: str):
        try:
            response = self.client.get(CURSEFORGE_UPLOAD_API + path)
        except httpx.HTTPError as exc:
            raise PublishError(f"Could not reach CurseForge: {exc}") from exc
        if response.status_code != 200:
            raise _error("CurseForge", response)
        return response.json()

    def game_version_ids(self, mc: str, loader: str) -> list[int]:
        if self._versions is None:
            self._types = self._get("/game/version-types")
            self._versions = self._get("/game/versions")
        minecraft_types = {t["id"] for t in self._types if str(t.get("slug", "")).startswith("minecraft-")}
        loader_types = {t["id"] for t in self._types if t.get("slug") == "modloader"}
        mc_ids = [v["id"] for v in self._versions if v.get("name") == mc and v.get("gameVersionTypeID") in minecraft_types]
        loader_name = CURSEFORGE_LOADER_NAMES.get(loader, loader)
        loader_ids = [v["id"] for v in self._versions if v.get("gameVersionTypeID") in loader_types
                      and str(v.get("name", "")).lower().replace(" ", "") == loader_name]
        if not mc_ids:
            raise PublishError(f"CurseForge does not list Minecraft {mc} yet.")
        if not loader_ids:
            raise PublishError(f"CurseForge does not list the {loader} loader.")
        return mc_ids[:1] + loader_ids[:1]

    def upload(self, project_id: str, jar: BuiltJar, changelog: str, release_type: str = "") -> str:
        if not project_id.strip().isdigit():
            raise PublishError("The CurseForge project id is the number shown on the project page (About this "
                               "project, Project ID).")
        metadata = {
            "changelog": changelog or "",
            "changelogType": "text",
            "displayName": f"{jar.version} for {jar.loader.title()} {jar.mc}",
            "gameVersions": self.game_version_ids(jar.mc, jar.loader),
            "releaseType": release_type or version_type(jar.version),
        }
        if jar.loader in ("fabric", "quilt"):
            metadata["relations"] = {"projects": [{"slug": "fabric-api", "type": "requiredDependency"}]}
        try:
            with jar.path.open("rb") as f:
                response = self.client.post(f"{CURSEFORGE_UPLOAD_API}/projects/{project_id.strip()}/upload-file",
                                            data={"metadata": json.dumps(metadata)},
                                            files={"file": (jar.path.name, f, "application/java-archive")})
        except httpx.HTTPError as exc:
            raise PublishError(f"Uploading to CurseForge failed: {exc}") from exc
        if response.status_code not in (200, 201):
            raise _error("CurseForge", response)
        return f"https://www.curseforge.com/minecraft/mc-mods/{project_id.strip()}/files/{response.json().get('id', '')}"
