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

import shutil
from dataclasses import dataclass, field
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from modstudio.core.paths import TEMPLATES_DIR
from modstudio.core.protected_regions import merge_regions


@dataclass
class RenderReport:
    written: list[Path] = field(default_factory=list)
    unchanged: list[Path] = field(default_factory=list)
    removed: list[Path] = field(default_factory=list)

    @property
    def produced(self) -> list[Path]:
        """Every file this render owns now, changed or not."""
        return self.written + self.unchanged

    def extend(self, other: "RenderReport") -> None:
        self.written += other.written
        self.unchanged += other.unchanged
        self.removed += other.removed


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


def available_packs(templates_dir: Path = TEMPLATES_DIR) -> list[str]:
    return sorted(p.name for p in templates_dir.iterdir() if p.is_dir() and p.name != "common")


def render_pack(pack: str, context: dict, target: Path, templates_dir: Path = TEMPLATES_DIR) -> RenderReport:
    env = _environment(templates_dir)
    report = RenderReport()
    for pack_dir_name in ("common", pack):
        pack_dir = templates_dir / pack_dir_name
        if not pack_dir.is_dir():
            if pack_dir_name == "common":
                continue
            raise FileNotFoundError(f"No template pack named {pack!r} in {templates_dir}")
        _render_dir(env, templates_dir, pack_dir, context, target, report, skip_underscore=True)
    return report


def element_template_dir(pack: str, kind: str, templates_dir: Path = TEMPLATES_DIR) -> Path:
    return templates_dir / pack / f"_{kind}"


def render_element(pack: str, kind: str, context: dict, target: Path, templates_dir: Path = TEMPLATES_DIR) -> RenderReport:
    """Render ``<pack>/_<kind>/`` for one element. ``context`` must hold ``el``."""
    env = _environment(templates_dir)
    report = RenderReport()
    folder = element_template_dir(pack, kind, templates_dir)
    if folder.is_dir():
        _render_dir(env, templates_dir, folder, context, target, report, skip_underscore=False)
    return report


def _render_dir(env: Environment, templates_dir: Path, pack_dir: Path, context: dict, target: Path,
                report: RenderReport, skip_underscore: bool) -> None:
    for source in sorted(p for p in pack_dir.rglob("*") if p.is_file()):
        relative = source.relative_to(pack_dir)
        if skip_underscore and relative.parts[0].startswith("_"):
            continue
        rendered_rel = env.from_string(relative.as_posix()).render(**context)
        is_template = rendered_rel.endswith(".j2")
        if is_template:
            rendered_rel = rendered_rel[: -len(".j2")]
        destination = target / Path(rendered_rel)
        if is_template:
            template_name = source.relative_to(templates_dir).as_posix()
            text = env.get_template(template_name).render(**context)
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
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
        report.written.append(destination)
