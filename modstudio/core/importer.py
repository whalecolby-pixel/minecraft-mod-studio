"""Import a mod someone already made (a Gradle project) into the studio.

The studio never rewrites an imported mod's files. It reads the mod's details (id, name,
package, Minecraft version, loader), writes ``modstudio.json`` and the ``run/`` test folders,
and adds its test runs (two clients and a server) through a Gradle init script in
``.modstudio/`` that is passed on the command line, so ``build.gradle`` stays untouched.
"""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from modstudio.core.versions import LOADERS, parse_mc_version

INIT_SCRIPT = ".modstudio/studio-runs.gradle"
TASK_MAP = ".modstudio/tasks.json"

# The studio's runs, by build plugin. "plain" projects only get their own runClient/runServer.
RUN_TASKS = {"runClient1": "runStudioClient1", "runClient2": "runStudioClient2", "runServer": "runStudioServer"}
PLAIN_TASKS = {"runClient1": "runClient", "runServer": "runServer"}

PLUGINS = {
    "loom": ("fabric-loom", "net.fabricmc.fabric-loom", "org.quiltmc.loom"),
    "moddev": ("net.neoforged.moddev",),
    "legacyforge": ("net.neoforged.moddev.legacyforge",),
}


class ImportError_(ValueError):
    """The folder is not a mod project the studio can read."""


@dataclass
class ImportInfo:
    root: Path
    mod_id: str = ""
    name: str = ""
    package: str = ""
    main_class: str = ""
    mc_version: str = ""
    loader: str = ""
    version: str = "0.1.0"
    authors: list[str] = field(default_factory=list)
    description: str = ""
    run_style: str = "plain"  # loom, moddev, legacyforge or plain
    notes: list[str] = field(default_factory=list)

    @property
    def missing(self) -> list[str]:
        labels = {"mod_id": "mod ID", "name": "name", "package": "Java package",
                  "mc_version": "Minecraft version", "loader": "mod loader"}
        return [label for key, label in labels.items() if not getattr(self, key)]


# ------------------------------------------------------------------ reading
def read_gradle_properties(root: Path) -> dict[str, str]:
    path = root / "gradle.properties"
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith(("#", "!")) or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def _build_script(root: Path) -> str:
    for name in ("build.gradle", "build.gradle.kts"):
        path = root / name
        if path.exists():
            return path.read_text(encoding="utf-8", errors="replace")
    return ""


def detect_run_style(build_script: str) -> str:
    for style in ("legacyforge", "moddev", "loom"):
        for plugin in PLUGINS[style]:
            if re.search(rf"""["']{re.escape(plugin)}["']""", build_script):
                return style
    return "plain"


def _expand(value: str, props: dict[str, str]) -> str:
    """Fill ${name} placeholders from gradle.properties (as processResources would)."""
    return re.sub(r"\$\{([\w.]+)\}", lambda m: props.get(m.group(1), m.group(0)), str(value))


def _clean(value) -> str:
    text = str(value or "").strip()
    return "" if "${" in text else text


def _authors(raw) -> list[str]:
    out = []
    for entry in raw if isinstance(raw, list) else [raw] if raw else []:
        if isinstance(entry, dict):
            entry = entry.get("name", "")
        if isinstance(entry, str):
            out += [part.strip() for part in entry.split(",") if part.strip()]
    return out


def _split_class(qualified: str) -> tuple[str, str]:
    qualified = qualified.split("::")[0].strip()
    if "." not in qualified:
        return "", qualified
    package, _, cls = qualified.rpartition(".")
    return package, cls


def _find_mod_annotation(root: Path, mod_id: str) -> tuple[str, str]:
    """Package and class of the @Mod class (Forge and NeoForge)."""
    java_root = root / "src" / "main" / "java"
    if not java_root.is_dir():
        return "", ""
    for path in sorted(java_root.rglob("*.java")):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if not re.search(r"@Mod\s*\(", text):
            continue
        package = re.search(r"^\s*package\s+([\w.]+)\s*;", text, re.M)
        return (package.group(1) if package else ""), path.stem
    return "", ""


def _mc_from_range(value: str) -> str:
    match = re.search(r"(\d+\.\d+(?:\.\d+)?)", value or "")
    return match.group(1) if match else ""


def detect(root: Path) -> ImportInfo:
    """Read a mod project's details. Raises ImportError_ when it is not a Gradle mod project."""
    root = Path(root)
    if not (root / "build.gradle").exists() and not (root / "build.gradle.kts").exists():
        raise ImportError_("This folder has no build.gradle. Pick the folder that holds your mod's build.gradle.")
    if (root / "modstudio.json").exists():
        raise ImportError_("This folder is already a Mod Studio project. Use Open instead.")
    props = read_gradle_properties(root)
    build_script = _build_script(root)
    info = ImportInfo(root=root, run_style=detect_run_style(build_script))
    resources = root / "src" / "main" / "resources"

    fabric = resources / "fabric.mod.json"
    quilt = resources / "quilt.mod.json"
    neo_toml = resources / "META-INF" / "neoforge.mods.toml"
    forge_toml = resources / "META-INF" / "mods.toml"
    templates = root / "src" / "main" / "templates" / "META-INF"  # NeoForge MDK keeps the toml here
    if not neo_toml.exists() and (templates / "neoforge.mods.toml").exists():
        neo_toml = templates / "neoforge.mods.toml"
    if not forge_toml.exists() and (templates / "mods.toml").exists():
        forge_toml = templates / "mods.toml"

    if quilt.exists():
        data = json.loads(_expand(quilt.read_text(encoding="utf-8"), props))
        ql = data.get("quilt_loader", {})
        meta = ql.get("metadata", {})
        info.loader = "quilt"
        info.mod_id, info.name = _clean(ql.get("id")), _clean(meta.get("name"))
        info.version = _clean(ql.get("version")) or info.version
        info.description = _clean(meta.get("description"))
        info.authors = list((meta.get("contributors") or {}).keys())
        init = (ql.get("entrypoints") or {}).get("init") or []
        first = init[0] if isinstance(init, list) and init else init
        if isinstance(first, dict):
            first = first.get("value", "")
        info.package, info.main_class = _split_class(str(first or ""))
    elif fabric.exists():
        data = json.loads(_expand(fabric.read_text(encoding="utf-8"), props))
        info.loader = "fabric"
        info.mod_id, info.name = _clean(data.get("id")), _clean(data.get("name"))
        info.version = _clean(data.get("version")) or info.version
        info.description = _clean(data.get("description"))
        info.authors = _authors(data.get("authors"))
        main = (data.get("entrypoints") or {}).get("main") or []
        first = main[0] if main else ""
        if isinstance(first, dict):
            first = first.get("value", "")
        info.package, info.main_class = _split_class(str(first))
        info.mc_version = _mc_from_range(str((data.get("depends") or {}).get("minecraft", "")))
    elif neo_toml.exists() or forge_toml.exists():
        toml_path = neo_toml if neo_toml.exists() else forge_toml
        try:
            data = tomllib.loads(_expand(toml_path.read_text(encoding="utf-8"), props))
        except tomllib.TOMLDecodeError as exc:
            raise ImportError_(f"Could not read {toml_path.name}: {exc}") from exc
        mods = data.get("mods") or [{}]
        mod = mods[0]
        info.mod_id, info.name = _clean(mod.get("modId")), _clean(mod.get("displayName"))
        info.version = _clean(mod.get("version")) or info.version
        info.description = _clean(mod.get("description"))
        info.authors = _authors(mod.get("authors"))
        deps = [d for group in (data.get("dependencies") or {}).values() for d in group]
        dep_ids = {d.get("modId") for d in deps}
        is_neo = toml_path.name == "neoforge.mods.toml" or "neoforge" in dep_ids or "neoforged" in build_script
        info.loader = "neoforge" if is_neo else "forge"
        mc_dep = next((d for d in deps if d.get("modId") == "minecraft"), {})
        info.mc_version = _mc_from_range(str(mc_dep.get("versionRange", "")))
    else:
        raise ImportError_("Could not find fabric.mod.json, quilt.mod.json or mods.toml in src/main/resources. "
                           "Is this a Fabric, Quilt, NeoForge or Forge mod?")

    # gradle.properties is usually the most exact source (MDK and example-mod layouts).
    info.mod_id = info.mod_id or props.get("mod_id", "") or props.get("archives_base_name", "")
    info.name = info.name or props.get("mod_name", "") or info.mod_id
    info.version = props.get("mod_version", "") or info.version
    info.mc_version = props.get("minecraft_version", "") or info.mc_version
    if not info.authors and props.get("mod_authors"):
        info.authors = _authors(props["mod_authors"])
    if not info.package and info.loader in ("neoforge", "forge"):
        info.package, info.main_class = _find_mod_annotation(root, info.mod_id)
    if not info.package:
        info.package = props.get("mod_group_id", "") or props.get("maven_group", "")
    if info.mc_version:
        try:
            parse_mc_version(info.mc_version)
        except ValueError:
            info.notes.append(f"Unusual Minecraft version {info.mc_version!r}.")
    if info.loader not in LOADERS:
        info.loader = ""
    if info.run_style == "plain":
        info.notes.append("The studio could not add its own test runs to this build, so Client 2 is not "
                          "available. Client 1 and the server use your build's runClient and runServer.")
    return info


# ---------------------------------------------------------------- writing
def task_map(run_style: str) -> dict[str, str]:
    return dict(PLAIN_TASKS if run_style == "plain" else RUN_TASKS)


def write_support_files(root: Path, run_style: str) -> None:
    """The init script that adds the studio's runs, and the map from studio tasks to its tasks."""
    from modstudio.core.paths import TEMPLATES_DIR

    (root / ".modstudio").mkdir(parents=True, exist_ok=True)
    (root / TASK_MAP).write_text(json.dumps(task_map(run_style), indent=2) + "\n", encoding="utf-8")
    script = root / INIT_SCRIPT
    if run_style == "plain":
        script.unlink(missing_ok=True)
        return
    source = (TEMPLATES_DIR / "_import" / "studio-runs.gradle").read_text(encoding="utf-8")
    script.write_text(source, encoding="utf-8", newline="\n")


def map_tasks(root: Path, tasks: list[str]) -> list[str]:
    """Studio task names (runClient1, ...) to the names this project uses."""
    path = Path(root) / TASK_MAP
    if not path.exists():
        return tasks
    mapping = json.loads(path.read_text(encoding="utf-8"))
    return [mapping.get(task, task) for task in tasks]


def init_script_args(root: Path) -> list[str]:
    script = Path(root) / INIT_SCRIPT
    return ["--init-script", str(script)] if script.exists() else []


def supports(root: Path, task: str) -> bool:
    """False for runs an imported project cannot do (Client 2 without the studio's runs)."""
    path = Path(root) / TASK_MAP
    if not path.exists():
        return True
    return task in json.loads(path.read_text(encoding="utf-8"))
