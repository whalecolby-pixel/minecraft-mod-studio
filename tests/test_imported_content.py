import json
from pathlib import Path

from modstudio.core import imported_content as ic
from modstudio.core.elements import RecipeElement


def write(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data))
    return path


def make_mod(root: Path) -> Path:
    res = root / "src" / "main" / "resources"
    assets = res / "assets" / "lasttx"
    write(assets / "lang" / "en_us.json", {"item.lasttx.radio": "Old Radio", "block.lasttx.antenna": "Antenna",
                                           "itemGroup.lasttx": "Last Transmission"})
    write(assets / "models" / "item" / "radio.json", {"parent": "item/generated", "textures": {"layer0": "lasttx:item/radio"}})
    write(assets / "textures" / "item" / "radio.png", "png1")
    write(assets / "blockstates" / "antenna.json", {"variants": {"": {"model": "lasttx:block/antenna"}}})
    write(assets / "models" / "block" / "antenna.json", {"parent": "block/cube_all", "textures": {"all": "lasttx:block/antenna"}})
    write(assets / "models" / "item" / "antenna.json", {"parent": "lasttx:block/antenna"})
    write(assets / "textures" / "block" / "antenna.png", "png2")
    data = res / "data" / "lasttx" / "recipes"
    write(data / "radio.json", {"type": "minecraft:crafting_shaped", "pattern": ["I", "R"],
                                "key": {"I": {"item": "minecraft:iron_ingot"}, "R": {"tag": "c:redstone_dusts"}},
                                "result": {"item": "lasttx:radio", "count": 1},
                                "fabric:load_conditions": [{"condition": "x"}]})
    write(data / "special.json", {"type": "lasttx:custom", "thing": 1})
    write(root / "src" / "main" / "java" / "com" / "x" / "ModItems.java",
          'class ModItems {\n  static Item RADIO = register("radio", new Item());\n}\n')
    return root


def test_scan_finds_items_blocks_and_recipes(tmp_path):
    things = ic.scan(make_mod(tmp_path), "lasttx")
    by = {(t.type, t.name): t for t in things}
    assert by[("item", "radio")].display_name == "Old Radio"
    assert by[("item", "radio")].texture.name == "radio.png"
    antenna = by[("block", "antenna")]
    assert antenna.display_name == "Antenna" and antenna.texture.name == "antenna.png"
    assert ("item", "antenna") not in by  # the block's item is shown once, as the block
    recipe = by[("recipe", "radio")].recipe
    assert recipe.recipe_type == "shaped" and recipe.key == {"I": "minecraft:iron_ingot", "R": "#c:redstone_dusts"}
    assert by[("recipe", "special")].recipe is None


def test_edit_name_texture_and_recipe(tmp_path):
    root = make_mod(tmp_path)
    things = {(t.type, t.name): t for t in ic.scan(root, "lasttx")}
    radio = things[("item", "radio")]
    ic.set_display_name(root, radio, "Broken Radio")
    lang = json.loads((root / "src/main/resources/assets/lasttx/lang/en_us.json").read_text())
    assert lang["item.lasttx.radio"] == "Broken Radio" and lang["itemGroup.lasttx"] == "Last Transmission"
    src = write(tmp_path / "new.png", "png9")
    ic.replace_texture(radio, src)
    assert radio.texture.read_text() == "png9"

    entry = things[("recipe", "radio")]
    recipe = entry.recipe
    recipe.count = 2
    ic.write_recipe(entry.files[0], recipe, "lasttx", "old")
    data = json.loads(entry.files[0].read_text())
    assert data["result"] == {"item": "lasttx:radio", "count": 2}
    assert data["fabric:load_conditions"] == [{"condition": "x"}]
    assert data["key"]["R"] == {"tag": "c:redstone_dusts"}


def test_code_references(tmp_path):
    root = make_mod(tmp_path)
    radio = next(t for t in ic.scan(root, "lasttx") if t.name == "radio" and t.type == "item")
    hits = ic.code_references(root, radio)
    assert hits and hits[0][0].name == "ModItems.java" and hits[0][1] == 2


def test_new_recipe_folder(tmp_path):
    root = make_mod(tmp_path)
    assert ic.recipe_folder(root, "lasttx", plural=False).name == "recipes"  # existing folder wins
    empty = tmp_path / "empty"
    (empty / "src/main/resources").mkdir(parents=True)
    assert ic.recipe_folder(empty, "m", plural=False) == empty / "src/main/resources/data/m/recipe"
    r = RecipeElement("x", "", recipe_type="smelting", ingredients=["minecraft:sand"], result="minecraft:glass")
    ic.write_recipe(empty / "x.json", r, "m", "string")
    assert json.loads((empty / "x.json").read_text())["ingredient"] == "minecraft:sand"


def test_main_window_edits_imported_mod(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from modstudio.core import importer
    from modstudio.core.settings import Settings
    from modstudio.core.workspace import Workspace
    from modstudio.ui.code_editor import CodeEditor
    from modstudio.ui.main_window import CODE, MainWindow

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("modstudio.core.jdk.discover_jdks", lambda: [])
    root = tmp_path / "mod"
    (root / "src/main/resources").mkdir(parents=True)
    (root / "build.gradle").write_text("plugins {\n    id 'fabric-loom' version '1.10-SNAPSHOT'\n}\n")
    (root / "gradle.properties").write_text("minecraft_version=1.20.1\nmaven_group=com.x\n")
    (root / "src/main/resources/fabric.mod.json").write_text(json.dumps({
        "schemaVersion": 1, "id": "lasttx", "version": "1", "name": "Last", "entrypoints": {"main": ["com.x.M"]}}))
    make_mod(root)
    Workspace.import_existing(importer.detect(root), Settings(), accept_eula=True)
    window = MainWindow()
    window.open_workspace(root)
    assert window.elements_list.count() == 4
    assert window.btn_add.isEnabled()

    java = root / "src/main/java/com/x/ModItems.java"
    window.open_code(java, 2)
    assert window.pages.currentIndex() == CODE
    editor = window.code.tabs.currentWidget()
    assert isinstance(editor, CodeEditor) and editor.textCursor().blockNumber() == 1
    editor.insertPlainText("// hi\n")
    assert window.code.unsaved() == [editor]
    window.code.save_current()
    assert "// hi" in java.read_text() and not window.code.unsaved()
    window.close()
    app.processEvents()
