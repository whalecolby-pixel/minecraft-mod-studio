"""Search and download other mods from Modrinth and CurseForge (for testing alongside yours).

Both sources return the same small dataclasses so the UI does not care where a mod
came from. Modrinth needs no key; CurseForge needs an API key from
https://console.curseforge.com (Settings > CurseForge API key).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from modstudio import __version__

USER_AGENT = f"MinecraftModStudio/{__version__} (desktop mod development tool)"
TIMEOUT = httpx.Timeout(20.0)
MODRINTH_API = "https://api.modrinth.com/v2"
CURSEFORGE_API = "https://api.curseforge.com/v1"
CURSEFORGE_GAME_ID = 432
CURSEFORGE_MODS_CLASS = 6
CURSEFORGE_LOADER_TYPES = {"forge": 1, "fabric": 4, "quilt": 5, "neoforge": 6}

# Quilt runs Fabric mods, so Fabric builds count as compatible there.
COMPATIBLE_LOADERS = {"quilt": ["quilt", "fabric"]}


class ModSourceError(RuntimeError):
    pass


@dataclass
class ModHit:
    source: str            # "modrinth" or "curseforge"
    project_id: str
    slug: str
    title: str
    description: str
    downloads: int = 0
    icon_url: str = ""
    client_side: str = "required"   # required / optional / unsupported / unknown
    server_side: str = "required"
    page_url: str = ""


@dataclass
class ModFile:
    source: str
    project_id: str
    title: str
    version: str
    filename: str
    url: str
    sha1: str = ""
    client_side: str = "required"
    server_side: str = "required"
    dependencies: list[str] = field(default_factory=list)  # required project ids


def loaders_for_search(loader: str) -> list[str]:
    return COMPATIBLE_LOADERS.get(loader, [loader])


# ------------------------------------------------------------------ Modrinth
class Modrinth:
    name = "modrinth"

    def __init__(self, client: httpx.Client | None = None):
        self.client = client or httpx.Client(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT},
                                             follow_redirects=True)

    def _get(self, path: str, **params) -> object:
        try:
            response = self.client.get(MODRINTH_API + path, params=params)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ModSourceError(f"Modrinth: {exc}") from exc
        return response.json()

    def search(self, query: str, mc_version: str, loader: str, limit: int = 30) -> list[ModHit]:
        facets = [[f"categories:{name}" for name in loaders_for_search(loader)],
                  [f"versions:{mc_version}"], ["project_type:mod"]]
        data = self._get("/search", query=query, facets=json.dumps(facets), limit=limit,
                         index="relevance" if query else "downloads")
        return [ModHit(source=self.name, project_id=h["project_id"], slug=h["slug"], title=h["title"],
                       description=h.get("description", ""), downloads=h.get("downloads", 0),
                       icon_url=h.get("icon_url") or "", client_side=h.get("client_side", "unknown"),
                       server_side=h.get("server_side", "unknown"),
                       page_url=f"https://modrinth.com/mod/{h['slug']}")
                for h in data.get("hits", [])]

    def latest_file(self, project_id: str, mc_version: str, loader: str) -> ModFile:
        versions = self._get(f"/project/{project_id}/version",
                             loaders=json.dumps(loaders_for_search(loader)),
                             game_versions=json.dumps([mc_version]))
        if not versions:
            raise ModSourceError(f"Modrinth: no build of {project_id} for Minecraft {mc_version} / {loader}")
        version = versions[0]  # newest first
        files = version.get("files", [])
        primary = next((f for f in files if f.get("primary")), files[0] if files else None)
        if not primary:
            raise ModSourceError(f"Modrinth: version {version.get('version_number')} has no files")
        project = self._get(f"/project/{project_id}")
        deps = [d["project_id"] for d in version.get("dependencies", [])
                if d.get("dependency_type") == "required" and d.get("project_id")]
        return ModFile(source=self.name, project_id=project_id, title=project.get("title", project_id),
                       version=version.get("version_number", ""), filename=primary["filename"],
                       url=primary["url"], sha1=primary.get("hashes", {}).get("sha1", ""),
                       client_side=project.get("client_side", "unknown"),
                       server_side=project.get("server_side", "unknown"), dependencies=deps)


# ---------------------------------------------------------------- CurseForge
class CurseForge:
    name = "curseforge"

    def __init__(self, api_key: str, client: httpx.Client | None = None):
        if not api_key:
            raise ModSourceError("CurseForge needs an API key: get one at console.curseforge.com and add it in Settings.")
        self.client = client or httpx.Client(timeout=TIMEOUT, follow_redirects=True,
                                             headers={"User-Agent": USER_AGENT, "x-api-key": api_key,
                                                      "Accept": "application/json"})

    def _get(self, path: str, **params) -> dict:
        try:
            response = self.client.get(CURSEFORGE_API + path, params=params)
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 403:
                raise ModSourceError("CurseForge refused the API key. Check it in Settings.") from exc
            raise ModSourceError(f"CurseForge: {exc}") from exc
        except httpx.HTTPError as exc:
            raise ModSourceError(f"CurseForge: {exc}") from exc
        return response.json()

    def search(self, query: str, mc_version: str, loader: str, limit: int = 30) -> list[ModHit]:
        data = self._get("/mods/search", gameId=CURSEFORGE_GAME_ID, classId=CURSEFORGE_MODS_CLASS,
                         gameVersion=mc_version, modLoaderType=CURSEFORGE_LOADER_TYPES.get(loader, 0),
                         searchFilter=query, sortField=2, sortOrder="desc", pageSize=limit)
        hits = []
        for mod in data.get("data", []):
            hits.append(ModHit(source=self.name, project_id=str(mod["id"]), slug=mod.get("slug", ""),
                               title=mod.get("name", ""), description=mod.get("summary", ""),
                               downloads=int(mod.get("downloadCount", 0)),
                               icon_url=(mod.get("logo") or {}).get("thumbnailUrl", ""),
                               client_side="unknown", server_side="unknown",
                               page_url=(mod.get("links") or {}).get("websiteUrl", "")))
        return hits

    def latest_file(self, project_id: str, mc_version: str, loader: str) -> ModFile:
        mod = self._get(f"/mods/{project_id}")["data"]
        files = self._get(f"/mods/{project_id}/files", gameVersion=mc_version,
                          modLoaderType=CURSEFORGE_LOADER_TYPES.get(loader, 0), pageSize=10).get("data", [])
        if not files:
            raise ModSourceError(f"CurseForge: no file of {mod.get('name')} for Minecraft {mc_version} / {loader}")
        file = files[0]
        url = file.get("downloadUrl")
        if not url:
            raise ModSourceError(f"{mod.get('name')}'s author does not allow downloads outside CurseForge. "
                                 "Download it in a browser and use Add Jar instead.")
        sha1 = next((h["value"] for h in file.get("hashes", []) if h.get("algo") == 1), "")
        deps = [str(d["modId"]) for d in file.get("dependencies", []) if d.get("relationType") == 3]
        return ModFile(source=self.name, project_id=project_id, title=mod.get("name", project_id),
                       version=file.get("displayName", ""), filename=file["fileName"], url=url, sha1=sha1,
                       client_side="unknown", server_side="unknown", dependencies=deps)


# ------------------------------------------------------------------ helpers
def resolve_with_dependencies(source, project_id: str, mc_version: str, loader: str,
                              skip: set[str] | None = None, limit: int = 30) -> list[ModFile]:
    """The mod's newest compatible file plus every required dependency, dependencies first.

    Fabric API and similar libraries the template already includes are listed in ``skip``.
    """
    skip = set(skip or ())
    seen: set[str] = set()
    ordered: list[ModFile] = []

    def visit(pid: str) -> None:
        if pid in seen or pid in skip or len(seen) >= limit:
            return
        seen.add(pid)
        file = source.latest_file(pid, mc_version, loader)
        for dep in file.dependencies:
            visit(dep)
        ordered.append(file)

    visit(project_id)
    return ordered


def download(file: ModFile, folder: Path, client: httpx.Client | None = None) -> Path:
    """Download a mod jar into ``folder`` and check its SHA-1 when the source gives one."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / Path(file.filename).name
    own = client is None
    client = client or httpx.Client(timeout=httpx.Timeout(120.0), headers={"User-Agent": USER_AGENT},
                                    follow_redirects=True)
    try:
        response = client.get(file.url)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise ModSourceError(f"Download of {file.filename} failed: {exc}") from exc
    finally:
        if own:
            client.close()
    data = response.content
    if file.sha1 and hashlib.sha1(data).hexdigest() != file.sha1:
        raise ModSourceError(f"{file.filename} did not match its checksum; nothing was saved.")
    target.write_bytes(data)
    return target


# Libraries every Fabric/Quilt project already depends on (Modrinth project ids).
MODRINTH_BUILTIN = {"fabric": {"P7dR8mSH"}, "quilt": {"P7dR8mSH"}}  # Fabric API
