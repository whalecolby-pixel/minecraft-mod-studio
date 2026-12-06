"""Render a loader template pack into a workspace with Jinja2.

A template pack is ``templates/common`` plus ``templates/<loader>-<era>``, where era is
``modern`` for unobfuscated Minecraft (26.1+) and ``legacy`` for older versions. File and folder
names are Jinja expressions too (for example ``{{ package_path }}``). Files ending in
``.j2`` are rendered and lose the suffix; anything else is copied byte for byte.
Rendered text files keep their protected regions (see protected_regions.py).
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
        for source in sorted(p for p in pack_dir.rglob("*") if p.is_file()):
            relative = source.relative_to(pack_dir)
            rendered_rel = env.from_string(relative.as_posix()).render(**context)
            is_template = rendered_rel.endswith(".j2")
            if is_template:
                rendered_rel = rendered_rel[: -len(".j2")]
            destination = target / Path(rendered_rel)
            destination.parent.mkdir(parents=True, exist_ok=True)
            if is_template:
                template_name = source.relative_to(templates_dir).as_posix()
                text = env.get_template(template_name).render(**context)
                old = destination.read_text(encoding="utf-8") if destination.exists() else None
                text = merge_regions(text, old)
                if old == text:
                    report.unchanged.append(destination)
                    continue
                destination.write_text(text, encoding="utf-8", newline="\n")
            else:
                shutil.copyfile(source, destination)
            report.written.append(destination)
    return report
