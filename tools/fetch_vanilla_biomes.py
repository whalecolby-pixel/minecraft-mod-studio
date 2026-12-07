"""Rebuild modstudio/data/vanilla_biomes.json from misode/mcmeta.

The biome designer starts every biome from a vanilla one, so its features (trees, ores, grass) and
mob spawns are exactly what that Minecraft version expects. Run this after adding a version to
versions.KNOWN_RELEASES:  python tools/fetch_vanilla_biomes.py
"""

from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modstudio.core.versions import KNOWN_RELEASES, parse_mc_version  # noqa: E402
from modstudio.core.worldgen import BASE_BIOMES  # noqa: E402

URL = "https://raw.githubusercontent.com/misode/mcmeta/{v}-data/data/minecraft/worldgen/biome/{b}.json"


def main() -> None:
    biomes = {}
    for biome in BASE_BIOMES:
        entries, previous = [], None
        for version in sorted(KNOWN_RELEASES, key=parse_mc_version):
            with urllib.request.urlopen(URL.format(v=version, b=biome), timeout=30) as response:
                data = json.load(response)
            if data != previous:
                entries.append([version, data])
            previous = data
        biomes[biome] = entries
        print(biome, [v for v, _ in entries])
    doc = {"_about": "Vanilla biome JSON from misode/mcmeta (<version>-data), one entry per version where it "
                     "changed. Built by tools/fetch_vanilla_biomes.py.", "biomes": biomes}
    out = ROOT / "modstudio/data/vanilla_biomes.json"
    out.write_text(json.dumps(doc, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
