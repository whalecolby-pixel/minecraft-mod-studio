"""Port a studio mod to another Minecraft version or loader.

Everything made in the studio's editors is regenerated for the new version, so most mods port with
no work. Code people wrote by hand inside protected regions is copied over as it is; it may need
changes if Minecraft renamed things. The original project is never changed: the port is a copy.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from modstudio.core import versions
from modstudio.core.generator import pack_manifest, pack_name

SKIP_DIRS = {"run", "build", ".gradle", "out", "bin", ".idea", ".vscode", "releases"}
REGION_RE = re.compile(r'<protected-region id="([\w-]+)">(.*?)</protected-region>', re.DOTALL)


@dataclass
class PortPlan:
    mc_version: str
    loader: str
    unsupported: list[str] = field(default_factory=list)  # element kinds the target cannot make
    custom_code: list[str] = field(default_factory=list)  # files with hand-written code in protected regions

    @property
    def ok(self) -> bool:
        return not self.unsupported


def custom_code_files(root: Path) -> list[str]:
    """Java files under src/ whose protected regions hold code (relative paths)."""
    found = []
    src = root / "src"
    if not src.is_dir():
        return found
    for path in sorted(src.rglob("*.java")):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for match in REGION_RE.finditer(text):
            body = "\n".join(line for line in match.group(2).splitlines()
                             if line.strip() and not line.strip().startswith("//"))
            if body.strip():
                found.append(path.relative_to(root).as_posix())
                break
    return found


def plan(workspace, mc_version: str, loader: str) -> PortPlan:
    result = PortPlan(mc_version, loader)
    try:
        elements = workspace.element_store.load_all()
    except Exception:  # noqa: BLE001 - a broken element shows up when regenerating
        elements = []
    pack = pack_name(loader, versions.is_unobfuscated(mc_version))
    unsupported = set(pack_manifest(pack).get("unsupported", []))
    if not versions.features(mc_version)["payloads"]:
        unsupported.add("packet")
    result.unsupported = sorted({e.kind_label for e in elements if e.type in unsupported})
    result.custom_code = custom_code_files(workspace.root)
    return result


def default_target(workspace, mc_version: str, loader: str) -> Path:
    base = workspace.root.parent / f"{workspace.root.name}-{mc_version}-{loader}"
    candidate, n = base, 2
    while candidate.exists():
        candidate = base.with_name(f"{base.name}-{n}")
        n += 1
    return candidate


def port(workspace, mc_version: str, loader: str, target: Path, settings, install_wrapper: bool = True,
         loader_versions: dict | None = None):
    """Copy the project to ``target`` for the new version and regenerate it. Returns the new Workspace."""
    from modstudio.core import gradle_wrapper
    from modstudio.core.workspace import PROJECT_FILE, Workspace

    if workspace.project.imported:
        raise ValueError("Imported mods keep their own build files, so the studio cannot port them yet.")
    if target.exists() and any(target.iterdir()):
        raise FileExistsError(f"{target} already has files in it.")

    def ignore(folder: str, names: list[str]) -> set[str]:
        return {n for n in names if n in SKIP_DIRS} if Path(folder) == workspace.root else set()

    shutil.copytree(workspace.root, target, ignore=ignore, dirs_exist_ok=True)
    try:
        data = json.loads((target / PROJECT_FILE).read_text(encoding="utf-8"))
        data.update(mc_version=mc_version, loader=loader, loader_versions=dict(loader_versions or {}))
        (target / PROJECT_FILE).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        new = Workspace.open(target)
        new.regenerate(settings)
        new.provision_run_dirs(settings, False)
        if install_wrapper:
            gradle = versions.get_loader_versions(mc_version, loader).gradle
            gradle_wrapper.install_wrapper(target, gradle)
    except Exception:
        shutil.rmtree(target, ignore_errors=True)
        raise
    return new
