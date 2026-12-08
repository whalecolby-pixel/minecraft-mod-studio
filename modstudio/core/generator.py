"""Render a loader template pack into a workspace with Jinja2.

A template pack is ``templates/common`` plus ``templates/<loader>-<era>``, where era is
``modern`` for unobfuscated Minecraft (26.1+) and ``legacy`` for older versions. File and folder
names are Jinja expressions too (for example ``{{ package_path }}``). Files ending in
``.j2`` are rendered and lose the suffix; anything else is copied byte for byte.
Rendered text files keep their protected regions (see protected_regions.py).

A template that renders to nothing but whitespace is optional: its file is not written,
and an older copy is removed. Top-level folders whose names start with ``_`` hold
per-element templates (``_item``, ``_block``); ``render_pack`` skips them and
``render_element`` renders one of them for one element, with ``el`` in the context.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from modstudio.core.paths import TEMPLATES_DIR
from modstudio.core.protected_regions import merge_regions


@dataclass
class RenderReport:
    written: list[Path] = field(default_factory=list)
    unchanged: list[Path] = field(default_factory=list)
    removed: list[Path] = field(default_factory=list)
    # Files the studio left alone: written by hand, or changed by hand since the studio wrote them.
    kept: list[Path] = field(default_factory=list)

    @property
    def produced(self) -> list[Path]:
        """Every file this render owns now, changed or not."""
        return self.written + self.unchanged

    def extend(self, other: "RenderReport") -> None:
        self.written += other.written
        self.unchanged += other.unchanged
        self.removed += other.removed
        self.kept += other.kept


def _environment(templates_dir: Path) -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        undefined=StrictUndefined,
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    return env


def pack_name(loader: str, unobfuscated: bool) -> str:
    return f"{loader}-{'modern' if unobfuscated else 'legacy'}"


PACK_MANIFEST = "pack.json"


def available_packs(templates_dir: Path = TEMPLATES_DIR) -> list[str]:
    """Packs a project can use: ``<loader>-<era>`` folders (``common`` and ``shared-*`` are layers)."""
    return sorted(p.name for p in templates_dir.iterdir()
                  if p.is_dir() and p.name != "common" and not p.name.startswith(("shared-", "_")))


def pack_manifest(pack: str, templates_dir: Path = TEMPLATES_DIR) -> dict:
    manifest = templates_dir / pack / PACK_MANIFEST
    return json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {}


def pack_layers(pack: str, templates_dir: Path = TEMPLATES_DIR) -> list[Path]:
    """Folders rendered for a pack, lowest first: common, the pack's ``layers``, the pack itself.

    A file in a later layer replaces the file with the same output path in an earlier one.
    """
    pack_dir = templates_dir / pack
    if not pack_dir.is_dir():
        raise FileNotFoundError(f"No template pack named {pack!r} in {templates_dir}")
    layers = []
    manifest = pack_dir / PACK_MANIFEST
    if manifest.exists():
        layers = json.loads(manifest.read_text(encoding="utf-8")).get("layers", [])
    folders = [templates_dir / "common"] + [templates_dir / name for name in layers] + [pack_dir]
    return [folder for folder in folders if folder.is_dir()]


def _collect(folders: list[Path], subfolder: str | None) -> dict[str, Path]:
    """Relative template path -> source file; later folders win."""
    sources: dict[str, Path] = {}
    for folder in folders:
        base = folder / subfolder if subfolder else folder
        if not base.is_dir():
            continue
        for source in sorted(p for p in base.rglob("*") if p.is_file()):
            relative = source.relative_to(base)
            if subfolder is None and (relative.parts[0].startswith("_") or relative.as_posix() == PACK_MANIFEST):
                continue
            sources[relative.as_posix()] = source
    return sources


def render_pack(pack: str, context: dict, target: Path, templates_dir: Path = TEMPLATES_DIR) -> RenderReport:
    sources = _collect(pack_layers(pack, templates_dir), None)
    return _render_sources(sources, templates_dir, context, target)


# guard(destination, has_regions) -> False leaves an existing file alone (it is reported as kept).
Guard = Callable[[Path, bool], bool]


def render_element(pack: str, kind: str, context: dict, target: Path, templates_dir: Path = TEMPLATES_DIR,
                   guard: Guard | None = None) -> RenderReport:
    """Render every layer's ``_<kind>/`` folder for one element. ``context`` must hold ``el``."""
    sources = _collect(pack_layers(pack, templates_dir), f"_{kind}")
    return _render_sources(sources, templates_dir, context, target, guard)


def _render_sources(sources: dict[str, Path], templates_dir: Path, context: dict, target: Path,
                    guard: Guard | None = None) -> RenderReport:
    env = _environment(templates_dir)
    report = RenderReport()
    rendered_paths: dict[str, tuple[Path, bool]] = {}
    for relative, source in sources.items():
        rendered_rel = env.from_string(relative).render(**context)
        is_template = rendered_rel.endswith(".j2")
        if is_template:
            rendered_rel = rendered_rel[: -len(".j2")]
        rendered_paths[rendered_rel] = (source, is_template)
    for rendered_rel, (source, is_template) in rendered_paths.items():
        destination = target / Path(rendered_rel)
        if is_template:
            template_name = source.relative_to(templates_dir).as_posix()
            text = env.get_template(template_name).render(**context)
            if guard is not None and destination.exists() and not guard(destination, "<protected-region" in text):
                report.kept.append(destination)
                continue
            if not text.strip():
                if destination.exists():
                    destination.unlink()
                    report.removed.append(destination)
                continue
            old = destination.read_text(encoding="utf-8") if destination.exists() else None
            text = merge_regions(text, old)
            if old == text:
                report.unchanged.append(destination)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(text, encoding="utf-8", newline="\n")
        else:
            if guard is not None and destination.exists() and not guard(destination, False):
                report.kept.append(destination)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
        report.written.append(destination)
    return report
