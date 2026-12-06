"""Every catalog entry renders a complete project (the real Gradle builds run in CI)."""

import json

import pytest

from modstudio.core import versions
from modstudio.core.elements import BlockElement, ItemElement
from modstudio.core.settings import Settings
from modstudio.core.workspace import Project, Workspace

COMBOS = [(mc, loader) for mc in versions.minecraft_versions() for loader in versions.loaders_for(mc)]


@pytest.mark.parametrize("mc,loader", COMBOS)
def test_pack_renders(tmp_path, mc, loader):
    root = tmp_path / "smoke_mod"
    ws = Workspace.create(root, Project("smoke_mod", "Smoke Mod", "com.example.smoke", mc, loader),
                          Settings(), install_wrapper=False)
    ws.element_store.save(ItemElement("ruby", "Ruby", creative_tab="ingredients"))
    ws.element_store.save(BlockElement("ruby_block", "Block of Ruby"))
    ws.regenerate(Settings())

    build = (root / "build.gradle").read_text()
    for task_name in ("client1", "client2", "server"):
        assert task_name in build
    assert "run/client1" in build and "run/server" in build and "quickPlayMultiplayer" in build
    content = (root / "src/main/java/com/example/smoke/ModContent.java").read_text()
    assert "RUBY_BLOCK" in content and "RUBY" in content
    assets = root / "src/main/resources/assets/smoke_mod"
    assert (assets / "textures/block/ruby_block.png").exists()
    assert (assets / "models/item/ruby.json").exists()
    modern = versions.is_unobfuscated(mc)
    assert (assets / "items/ruby.json").exists() == modern
    assert json.loads((assets / "lang/en_us.json").read_text())["block.smoke_mod.ruby_block"] == "Block of Ruby"
    metadata = {"fabric": "fabric.mod.json", "quilt": "fabric.mod.json",
                "neoforge": "META-INF/neoforge.mods.toml", "forge": "META-INF/mods.toml"}[loader]
    assert (root / "src/main/resources" / metadata).exists()
