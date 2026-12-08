"""Mod workspaces: project metadata, creation from template packs, and run-folder layout."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from modstudio.core import gradle_wrapper
from modstudio.core import bbmodel
from modstudio.core import item_java
from modstudio.core.elements import (
    BlockElement, Element, ElementError, ElementStore, ItemElement, RecipeElement, SoundElement, default_texture,
    placeholder_png, resolve_class,
)
from modstudio.core.generator import RenderReport, pack_manifest, pack_name, render_element, render_pack
from modstudio.core.settings import Settings
from modstudio.core import versions as mcversions
from modstudio.core.versions import get_loader_versions

PROJECT_FILE = "modstudio.json"
ELEMENTS_DIR = "elements"
RUN_DIRS = ("run/client1", "run/client2", "run/server")
# Files generated for elements last time, so files of deleted elements can be removed.
GENERATED_MANIFEST = ".modstudio/generated.json"
MODID_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")


@dataclass
class Project:
    mod_id: str
    name: str
    package: str
    mc_version: str
    loader: str
    version: str = "0.1.0"
    authors: list[str] = field(default_factory=list)
    description: str = ""
    loader_versions: dict = field(default_factory=dict)
    schema: int = 1
    # Imported mods: the studio never rewrites their files (see importer.py).
    imported: bool = False
    run_style: str = ""
    imported_main_class: str = ""
    # GitHub backup: "owner/name" of the private repository, and whether save points push to it.
    backup_repo: str = ""
    auto_backup: bool = False
    # Publishing: the Modrinth project id/slug and CurseForge project id this mod uploads to.
    modrinth_project: str = ""
    curseforge_project: str = ""
    # Items and blocks made in your own code, put into creative tabs by the studio: name -> tab.
    code_tabs: dict = field(default_factory=dict)

    @property
    def main_class(self) -> str:
        if self.imported and self.imported_main_class:
            return self.imported_main_class
        return "".join(part.capitalize() for part in self.mod_id.split("_")) + "Mod"

    @property
    def package_path(self) -> str:
        return self.package.replace(".", "/")

    def validate(self) -> list[str]:
        problems = []
        if not MODID_RE.match(self.mod_id):
            problems.append("Mod ID must be 2-64 characters: lowercase letters, digits and _, starting with a letter.")
        if not self.imported and not re.match(r"^[a-z_][a-z0-9_]*(\.[a-z_][a-z0-9_]*)+$", self.package):
            problems.append("Package must look like com.example.mymod (lowercase, at least two parts).")
        if not self.name.strip():
            problems.append("Display name is required.")
        return problems


def element_context(elements: list[Element], project: "Project | None" = None) -> dict:
    """Template variables for the element lists (sorted by name, blocks before items in tabs)."""
    from modstudio.core.code_content import block_refs, code_tab_refs

    items = [e for e in elements if isinstance(e, ItemElement)]
    blocks = [e for e in elements if isinstance(e, BlockElement)]
    for block in blocks:
        block.hardness, block.resistance = float(block.hardness), float(block.resistance)
    ordered = blocks + items
    studio_names = {e.name for e in ordered}
    code_refs = [r for r in code_tab_refs(project.code_tabs if project else {}) if r.name not in studio_names]
    tab_members = ordered + code_refs
    vanilla_tabs: dict[str, list] = {}
    for element in tab_members:
        if element.creative_tab != "mod":
            vanilla_tabs.setdefault(element.creative_tab, []).append(element)
    package = project.package if project else ""
    block_entities = [e for e in elements if e.type == "block_entity"]
    mod_id = project.mod_id if project else ""
    return {
        "elements": ordered,
        "items": items,
        "blocks": blocks,
        "mod_tab_elements": [e for e in tab_members if e.creative_tab == "mod"],
        "code_tab_refs": code_refs,
        "block_entities": block_entities,
        "be_blocks": {e.name: block_refs(e, {b.name for b in blocks}, mod_id) for e in block_entities},
        "java_cls": lambda element: resolve_class(getattr(element, "java_class", ""), package),
        "vanilla_tabs": vanilla_tabs,
        "recipes": [e for e in elements if isinstance(e, RecipeElement)],
        "sounds": [e for e in elements if isinstance(e, SoundElement)],
        "custom_models": {},
        "events": [e for e in elements if e.type == "event"],
        "screens": [e for e in elements if e.type == "screen"],
        "configs": [e for e in elements if e.type == "config"],
        "biomes": [e for e in elements if e.type == "biome"],
        "packets": [e for e in elements if e.type == "packet"],
        "mixins": [e for e in elements if e.type == "mixin"],
        "ores": [e for e in elements if e.type == "ore"],
    }


def template_context(project: Project, settings: Settings, elements: list[Element] | None = None) -> dict:
    versions = get_loader_versions(project.mc_version, project.loader)
    lv = {**versions.values, **project.loader_versions}
    return {
        **element_context(elements or [], project),
        "project": project,
        "mod_id": project.mod_id,
        "mod_name": project.name,
        "mod_version": project.version,
        "package": project.package,
        "package_path": project.package_path,
        "main_class": project.main_class,
        "mc_version": project.mc_version,
        "loader": project.loader,
        "lv": lv,
        "java_version": versions.java,
        "unobfuscated": versions.unobfuscated,
        "f": mcversions.features(project.mc_version),
        "dirs": mcversions.data_dirs(project.mc_version),
        "rl": lambda namespace, path: mcversions.identifier_java(project.mc_version, namespace, path),
        "item_props": lambda item: item_java.props_suffix(item, project.mc_version),
        "item_new": lambda item, props: item_java.new_item(item, props, project.mc_version),
        "item_imports": lambda items: "\n".join(item_java.imports(items, project.mc_version)),
        "item_model_parent": item_java.model_parent,
        "authors": project.authors,
        "description": project.description,
        "settings": settings,
    }


def unsupported_kinds(project: "Project") -> set[str]:
    """Element types this project's loader and Minecraft version cannot generate."""
    pack = pack_name(project.loader, mcversions.is_unobfuscated(project.mc_version))
    kinds = set(pack_manifest(pack).get("unsupported", []))
    # Before 1.20.5 packets are plain byte buffers; the studio writes those for Fabric only.
    if not mcversions.features(project.mc_version)["payloads"] and project.loader not in ("fabric", "quilt"):
        kinds.add("packet")
    return kinds


def check_pack_support(pack: str, elements: list[Element], project: Project) -> None:
    """Cross-element checks, and element types the pack cannot generate yet (pack.json "unsupported")."""
    screens = {e.name for e in elements if e.type in ("screen", "config")}
    settings = {s for e in elements if e.type == "config" for s in e.setting_ids()}
    problems = []
    for element in elements:
        if element.type == "event":
            problems += [f"{element.name}.json: {p}" for p in element.validate(screens, settings)]
    from modstudio.core.data_elements import check_parents

    problems += check_parents(elements)
    mob_loot = {e.name for e in elements if e.type == "loot" and e.kind == "mob"}
    mobs = {e.name for e in elements if e.type == "mob"}
    for element in elements:
        if element.type == "event":
            for node in element.nodes:
                mob = node.get("params", {}).get("mob", "")
                if node.get("kind") == "spawn_mob" and mob not in mobs:
                    problems.append(f"{element.name}.json: there is no mob named {mob!r}.")
    biomes = {e.name for e in elements if e.type == "biome"}
    dimensions = {e.name for e in elements if e.type == "dimension"}
    structures = {e.name for e in elements if e.type == "structure"}
    from modstudio.core.worldgen import mixed_realms

    biome_bases = {e.name: e.base for e in elements if e.type == "biome"}
    for element in elements:
        if element.type == "dimension" and mixed_realms(element.biomes, biome_bases):
            problems.append(f"{element.name}.json: Overworld, Nether and End biomes cannot share one dimension "
                            "(Minecraft cannot fit their trees and plants together). Use biomes from one of them.")
        refs = (element.biomes if element.type == "dimension" else
                element.places if element.type == "structure" and element.generate else [])
        for ref in refs:
            if ":" not in ref and not ref.startswith("#") and ref not in biomes:
                problems.append(f"{element.name}.json: there is no biome named {ref!r}.")
        if element.type == "event":
            for node in element.nodes:
                params = node.get("params", {})
                if node.get("kind") == "go_to_dimension":
                    target = params.get("dimension", "")
                    if ":" not in target and target not in dimensions:
                        problems.append(f"{element.name}.json: there is no dimension named {target!r}.")
                if node.get("kind") == "place_structure" and params.get("structure", "") not in structures:
                    problems.append(f"{element.name}.json: there is no structure named "
                                    f"{params.get('structure', '')!r}.")
    for element in elements:
        if element.type == "mob" and element.drops and element.drops not in mob_loot:
            problems.append(f"{element.name}.json: drops {element.drops!r} is not one of your 'What a mob drops' "
                            "loot tables.")
    unsupported = set(pack_manifest(pack).get("unsupported", [])) | unsupported_kinds(project)
    kinds = sorted({e.kind_label for e in elements if e.type in unsupported})
    if kinds:
        problems.append(f"{', '.join(kinds)} elements are not supported for {project.loader} {project.mc_version} "
                        "yet. Remove them or pick another loader.")
    if problems:
        raise ElementError("\n".join(problems))


def check_code_refs(elements: list[Element]) -> None:
    """Block entities must not share a registry id."""
    seen: dict[str, str] = {}
    problems = []
    for element in elements:
        if element.type == "block_entity":
            other = seen.setdefault(element.registry_id, element.name)
            if other != element.name:
                problems.append(f"{element.name}.json: {other}.json already uses the id {element.registry_id!r}.")
    if problems:
        raise ElementError("\n".join(problems))


def _copy_if_changed(data: bytes, destination: Path) -> Path:
    if not destination.exists() or destination.read_bytes() != data:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
    return destination


def _sha(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()


class Manifest:
    """The files the studio wrote last time, with a hash of each as it wrote it.

    Format 2 (``{"version": 2, "files": {path: sha1}}``) lets the studio tell its own files from files
    someone wrote or changed by hand: those are never overwritten for an element, and never removed.
    Format 1 (a plain list) has no hashes: its files count as the studio's.
    """

    def __init__(self, root: Path):
        self.root = root
        self.path = root / GENERATED_MANIFEST
        self.exists = self.path.exists()
        self.files: dict[str, str | None] = {}
        if self.exists:
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except ValueError:
                data = []
            if isinstance(data, list):
                self.files = {str(rel): None for rel in data}
            elif isinstance(data, dict):
                self.files = {str(k): v for k, v in (data.get("files") or {}).items()}

    def rel(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def is_studio_file(self, path: Path) -> bool:
        """True when the studio wrote ``path`` and nobody changed it since (or there is no record to tell)."""
        if not self.exists:
            return True
        rel = self.rel(path)
        if rel not in self.files:
            return False
        recorded = self.files[rel]
        return recorded is None or (path.is_file() and _sha(path) == recorded)

    def element_guard(self, path: Path, has_regions: bool) -> bool:
        """May the studio rewrite this element file? Not if it was written or edited by hand.

        Files with protected regions are always rewritten (the regions keep what was written in them).
        """
        if not self.exists:
            return True
        rel = self.rel(path)
        if rel not in self.files:
            return False
        return has_regions or self.is_studio_file(path)

    def save(self, owned: list[Path]) -> None:
        files = {}
        for path in owned:
            if path.is_file():
                files[self.rel(path)] = _sha(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"version": 2, "files": dict(sorted(files.items()))}, indent=1) + "\n",
                             encoding="utf-8")


class Workspace:
    def __init__(self, root: Path, project: Project):
        self.root = root
        self.project = project

    # ---------------------------------------------------------------- loading
    @classmethod
    def open(cls, root: Path) -> "Workspace":
        data = json.loads((root / PROJECT_FILE).read_text(encoding="utf-8"))
        known = {k: v for k, v in data.items() if k in Project.__dataclass_fields__}
        return cls(root, Project(**known))

    def save(self) -> None:
        (self.root / PROJECT_FILE).write_text(json.dumps(asdict(self.project), indent=2) + "\n", encoding="utf-8")

    # --------------------------------------------------------------- creation
    @classmethod
    def create(
        cls,
        root: Path,
        project: Project,
        settings: Settings,
        accept_eula: bool = False,
        install_wrapper: bool = True,
        wrapper_jar: Path | None = None,
    ) -> "Workspace":
        problems = project.validate()
        if problems:
            raise ValueError("\n".join(problems))
        if root.exists() and any(root.iterdir()):
            raise FileExistsError(f"{root} already exists and is not empty")
        root.mkdir(parents=True, exist_ok=True)
        workspace = cls(root, project)
        workspace.save()
        (root / ELEMENTS_DIR).mkdir(exist_ok=True)
        workspace.regenerate(settings)
        workspace.provision_run_dirs(settings, accept_eula)
        if install_wrapper:
            gradle_version = get_loader_versions(project.mc_version, project.loader).gradle
            gradle_wrapper.install_wrapper(root, gradle_version, wrapper_jar)
        return workspace

    @classmethod
    def import_existing(cls, info, settings: Settings, accept_eula: bool = False) -> "Workspace":
        """Turn a mod someone already made into a studio project, without changing its files."""
        from modstudio.core import importer

        project = Project(mod_id=info.mod_id, name=info.name or info.mod_id, package=info.package,
                          mc_version=info.mc_version, loader=info.loader, version=info.version or "0.1.0",
                          authors=list(info.authors), description=info.description, imported=True,
                          run_style=info.run_style, imported_main_class=info.main_class)
        problems = [p for p in project.validate()]
        if info.missing:
            problems.append("Could not work out the " + ", ".join(info.missing) + ".")
        if problems:
            raise ValueError("\n".join(problems))
        root = Path(info.root)
        workspace = cls(root, project)
        workspace.save()
        importer.write_support_files(root, project.run_style)
        workspace.provision_run_dirs(settings, accept_eula)
        if not (root / "gradle" / "wrapper" / "gradle-wrapper.properties").exists():
            gradle_wrapper.install_wrapper(root, "9.4.0")
        return workspace

    def regenerate(self, settings: Settings) -> RenderReport:
        """Re-render every template and every element. Protected regions in existing files are kept.

        Raises ElementError (before writing anything) if an element file is broken.
        Imported mods only get the studio's own support files.
        """
        if self.project.imported:
            from modstudio.core import importer

            importer.write_support_files(self.root, self.project.run_style)
            return RenderReport()
        store = self.element_store
        elements = store.load_all()
        context = template_context(self.project, settings, elements)
        pack = pack_name(self.project.loader, context["unobfuscated"])
        check_pack_support(pack, elements, self.project)
        check_code_refs(elements)
        models = context["custom_models"]
        for element in elements:
            if element.custom_model:
                model = json.loads(store.model_for(element.name).read_text(encoding="utf-8"))
                folder = "block" if element.type == "block" else "item"
                models[element.name] = json.dumps(
                    bbmodel.resolve_textures(model, self.project.mod_id, folder), indent=2)
        manifest = Manifest(self.root)
        lang_dir = self.root / "src/main/resources/assets" / self.project.mod_id / "lang"
        en_us = self._lang_en_us(context, elements, lang_dir)
        context["en_us_json"] = json.dumps(en_us, indent=2, ensure_ascii=False) + "\n"
        report = render_pack(pack, context, self.root)
        # Pack files are owned too, so switching loader or version removes files the old pack wrote.
        owned: list[Path] = list(report.produced)
        guard = manifest.element_guard
        for element in elements:
            element_report = render_element(pack, element.type, {**context, "el": element}, self.root, guard=guard)
            report.extend(element_report)
            owned += element_report.produced
            owned += self._write_assets(element, guard, report)
            if hasattr(element, "data_files"):
                for rel, data in element.data_files(self.project.mod_id, self.project.mc_version).items():
                    text = data if isinstance(data, str) else json.dumps(data, indent=2) + "\n"
                    target = self.root / "src/main/resources" / rel
                    if target.exists() and not guard(target, False):
                        report.kept.append(target)
                        continue
                    owned.append(_copy_if_changed(text.encode("utf-8"), target))
        from modstudio.core import translations

        owned += translations.write_lang_files(self.project, store, lang_dir, elements)
        report.removed += self._remove_stale(owned, manifest, report)
        return report

    def _lang_en_us(self, context: dict, elements: list[Element], lang_dir: Path) -> dict[str, str]:
        """en_us names: the studio's, plus hand-written ones (elements/lang/en_us.json, which win).

        Names someone typed into the generated lang files by hand are first moved to elements/lang/.
        """
        from modstudio.core import code_content, translations

        mod_id = self.project.mod_id
        studio = {f"modmenu.nameTranslation.{mod_id}": self.project.name}
        if context["mod_tab_elements"]:
            studio[f"itemGroup.{mod_id}"] = self.project.name
        for kind, key in (("block", "block"), ("item", "item"), ("sound", "subtitles"), ("biome", "biome")):
            for element in sorted((e for e in elements if e.type == kind), key=lambda e: e.name):
                studio[f"{key}.{mod_id}.{element.name}"] = element.display_name
        # Same order as before: blocks, items, sounds, biomes (the template's order).
        keys_now = {"en_us": set(studio)}
        for code, values in translations.studio_lang_values(self.project, self.element_store, elements).items():
            keys_now[code] = set(values)
        code_content.rescue_hand_lang(self.root, lang_dir, self.elements_dir, keys_now)
        code_content.record_lang_keys(self.root, keys_now)
        return code_content.merge_lang(studio, code_content.read_overlay(self.elements_dir, "en_us"))

    def _write_assets(self, element: Element, guard=None, report: RenderReport | None = None) -> list[Path]:
        """Copy the element's texture(s) or sound into src/main/resources. Returns the files."""
        def copy(data: bytes, destination: Path) -> list[Path]:
            if guard is not None and destination.exists() and not guard(destination, False):
                if report is not None:
                    report.kept.append(destination)
                return []
            return [_copy_if_changed(data, destination)]

        store = self.element_store
        assets = self.root / "src/main/resources/assets" / self.project.mod_id
        if element.type == "sound":
            source = store.sound_for(element.name)
            return copy(source.read_bytes(), assets / "sounds" / f"{element.name}.ogg") if source.exists() else []
        if element.type == "structure":
            source = store.structure_for(element.name)
            target = self.root / "src/main/resources" / element.nbt_path(self.project.mod_id, self.project.mc_version)
            return copy(source.read_bytes(), target) if source.exists() else []
        if element.type not in ("item", "block"):
            return []
        folder = assets / "textures" / ("block" if element.type == "block" else "item")
        source = store.texture_for(element.name)
        data = source.read_bytes() if source.exists() else default_texture(element)
        written = copy(data, folder / f"{element.name}.png")
        if element.custom_model:
            for extra in store.extra_textures(element.name):
                written += copy(extra.read_bytes(), folder / extra.name)
        return written

    def _remove_stale(self, owned: list[Path], manifest: "Manifest | None" = None,
                      report: RenderReport | None = None) -> list[Path]:
        """Remove files the studio wrote last time and not now, unless they were changed by hand since."""
        manifest = manifest or Manifest(self.root)
        now = {manifest.rel(p) for p in owned}
        removed = []
        for rel in sorted(set(manifest.files) - now):
            path = self.root / rel
            if not path.is_file():
                continue
            if manifest.is_studio_file(path):
                path.unlink()
                removed.append(path)
            elif report is not None:
                report.kept.append(path)
        manifest.save(owned)
        return removed

    def provision_run_dirs(self, settings: Settings, accept_eula: bool) -> None:
        for rel in RUN_DIRS:
            (self.root / rel / "mods").mkdir(parents=True, exist_ok=True)
        for rel in ("run/client1", "run/client2"):
            options = self.root / rel / "options.txt"
            if not options.exists():
                # Skip first-launch screens, and keep both test clients running when the other has focus.
                options.write_text(
                    "onboardAccessibility:false\n"
                    "skipMultiplayerWarning:true\n"
                    "joinedFirstServer:true\n"
                    "tutorialStep:none\n"
                    "pauseOnLostFocus:false\n"
                    "narrator:0\n"
                    "soundCategory_music:0.0\n",
                    encoding="utf-8",
                )
        server = self.root / "run" / "server"
        props = server / "server.properties"
        if not props.exists():
            props.write_text(
                "# Written by Minecraft Mod Studio for local testing\n"
                "online-mode=false\n"
                "level-name=world\n"
                "level-type=minecraft\\:flat\n"
                "generate-structures=false\n"
                "spawn-monsters=false\n"
                "difficulty=peaceful\n"
                "gamemode=creative\n"
                "motd=Mod Studio test server\n"
                f"server-port={settings.server_port}\n"
                "enable-rcon=true\n"
                f"rcon.port={settings.rcon_port}\n"
                f"rcon.password={settings.rcon_password}\n"
                "enable-command-block=true\n",
                encoding="utf-8",
            )
        eula = server / "eula.txt"
        if accept_eula:
            eula.write_text(
                "# Accepted in Minecraft Mod Studio (https://aka.ms/MinecraftEULA)\neula=true\n",
                encoding="utf-8",
            )

    # ---------------------------------------------------------------- helpers
    @property
    def elements_dir(self) -> Path:
        return self.root / ELEMENTS_DIR

    @property
    def element_store(self) -> ElementStore:
        return ElementStore(self.elements_dir)

    def main_source_dir(self) -> Path:
        return self.root / "src" / "main" / "java"

    def classes_output_dir(self) -> Path:
        return self.root / "build" / "classes" / "java" / "main"
