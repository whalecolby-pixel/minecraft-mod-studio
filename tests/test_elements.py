import json

import pytest

from modstudio.core.elements import (
    BlockElement, ElementError, ElementStore, ItemElement, PNG_MAGIC, from_json, placeholder_png,
)
from modstudio.core.settings import Settings
from modstudio.core.workspace import Project, Workspace


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "ruby_tools"
    project = Project("ruby_tools", "Ruby Tools", "com.example.rubytools", "26.1.1", "fabric")
    return Workspace.create(root, project, Settings(), install_wrapper=False)


def test_validation_messages():
    assert ItemElement("ruby", "Ruby").validate() == []
    assert ItemElement("Ruby!", "Ruby").validate()
    assert ItemElement("tab_key", "Tab").validate()
    assert ItemElement("ruby", "Ruby", stack_size=100).validate()
    assert BlockElement("ore", "Ore", tool="none", requires_tool=True).validate()
    assert BlockElement("ore", "Ore", light_level=16).validate()
    assert BlockElement("ore", "Ore", creative_tab="nope").validate()


def test_json_round_trip_and_unknown_keys():
    block = BlockElement("ruby_block", "Block of Ruby", hardness=5, tool_level="iron")
    data = block.to_json()
    assert data["type"] == "block" and data["schema"] == 1
    assert from_json({**data, "future_key": 1}) == block
    with pytest.raises(ElementError):
        from_json({"type": "spaceship", "name": "x", "display_name": "X"})


def test_store_save_rename_delete(tmp_path):
    store = ElementStore(tmp_path / "elements")
    texture = tmp_path / "ruby.png"
    texture.write_bytes(placeholder_png("ruby", "item"))
    store.save(ItemElement("ruby", "Ruby"), texture)
    assert store.texture_for("ruby").exists()
    with pytest.raises(ElementError):
        store.save(ItemElement("ruby", "Other"))  # new element, same name
    store.save(ItemElement("red_gem", "Red Gem"), old_name="ruby")
    assert not store.path_for("ruby").exists() and store.texture_for("red_gem").exists()
    assert [e.name for e in store.load_all()] == ["red_gem"]
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"GIF89a")
    with pytest.raises(ElementError):
        store.save(ItemElement("gif", "Gif"), bad)
    store.delete("red_gem")
    assert store.load_all() == []


def test_broken_file_names_the_file(tmp_path):
    store = ElementStore(tmp_path)
    (tmp_path / "oops.json").write_text('{"type": "item", "name": "oops", "display_name": ""}')
    with pytest.raises(ElementError, match="oops.json"):
        store.load_all()


def test_placeholder_is_png():
    data = placeholder_png("ruby", "block")
    assert data.startswith(PNG_MAGIC) and b"IEND" in data
    assert placeholder_png("a", "item") != placeholder_png("b", "item")


def test_regenerate_writes_fabric_content(workspace):
    store = workspace.element_store
    store.save(ItemElement("ruby", "Ruby", creative_tab="ingredients", rarity="rare", stack_size=16))
    store.save(BlockElement("ruby_block", "Block of Ruby", tool_level="iron", light_level=7))
    store.save(BlockElement("soft_dirt", "Soft Dirt", tool="shovel", requires_tool=False, sound="gravel"))
    workspace.regenerate(Settings())
    res = workspace.root / "src/main/resources"
    assets = res / "assets/ruby_tools"

    content = (workspace.root / "src/main/java/com/example/rubytools/ModContent.java").read_text()
    assert 'public static final Item RUBY = registerItem("ruby"' in content
    assert ".stacksTo(16).rarity(Rarity.RARE)" in content
    assert 'public static final Block RUBY_BLOCK = registerBlock("ruby_block"' in content
    assert ".requiresCorrectToolForDrops()" in content and ".lightLevel(state -> 7)" in content
    assert "SoundType.GRAVEL" in content
    assert "CreativeModeTabs.INGREDIENTS" in content
    assert "output.accept(RUBY_BLOCK);" in content and "output.accept(SOFT_DIRT);" in content
    main = (workspace.root / "src/main/java/com/example/rubytools/RubyToolsMod.java").read_text()
    assert "ModContent.initialize();" in main

    lang = json.loads((assets / "lang/en_us.json").read_text())
    assert lang["item.ruby_tools.ruby"] == "Ruby"
    assert lang["block.ruby_tools.ruby_block"] == "Block of Ruby"
    assert lang["itemGroup.ruby_tools"] == "Ruby Tools"

    assert json.loads((assets / "items/ruby.json").read_text())["model"]["model"] == "ruby_tools:item/ruby"
    assert json.loads((assets / "items/ruby_block.json").read_text())["model"]["model"] == "ruby_tools:block/ruby_block"
    assert (assets / "blockstates/ruby_block.json").exists()
    assert (assets / "textures/item/ruby.png").read_bytes().startswith(PNG_MAGIC)
    assert (assets / "textures/block/ruby_block.png").exists()
    loot = json.loads((res / "data/ruby_tools/loot_table/blocks/ruby_block.json").read_text())
    assert loot["pools"][0]["entries"][0]["name"] == "ruby_tools:ruby_block"
    tags = res / "data/minecraft/tags/block"
    assert json.loads((tags / "mineable/pickaxe.json").read_text())["values"] == ["ruby_tools:ruby_block"]
    assert json.loads((tags / "mineable/shovel.json").read_text())["values"] == ["ruby_tools:soft_dirt"]
    assert json.loads((tags / "needs_iron_tool.json").read_text())["values"] == ["ruby_tools:ruby_block"]
    assert not (tags / "mineable/axe.json").exists()

    # Deleting an element removes its generated files and tag entries on the next regenerate.
    store.delete("ruby_block")
    report = workspace.regenerate(Settings())
    assert not (assets / "blockstates/ruby_block.json").exists()
    assert not (assets / "textures/block/ruby_block.png").exists()
    assert not (tags / "mineable/pickaxe.json").exists()
    assert "RUBY_BLOCK" not in (workspace.root / "src/main/java/com/example/rubytools/ModContent.java").read_text()
    assert report.removed


def test_regenerate_without_elements_has_no_tab(workspace):
    content = (workspace.root / "src/main/java/com/example/rubytools/ModContent.java").read_text()
    assert "TAB_KEY" not in content
    lang = json.loads((workspace.root / "src/main/resources/assets/ruby_tools/lang/en_us.json").read_text())
    assert "itemGroup.ruby_tools" not in lang


def test_protected_region_in_content_survives(workspace):
    path = workspace.root / "src/main/java/com/example/rubytools/ModContent.java"
    text = path.read_text().replace(
        "// <protected-region id=\"content-members\">\n",
        "// <protected-region id=\"content-members\">\n    static int mine = 1;\n")
    path.write_text(text)
    workspace.element_store.save(ItemElement("ruby", "Ruby"))
    workspace.regenerate(Settings())
    assert "static int mine = 1;" in path.read_text()
