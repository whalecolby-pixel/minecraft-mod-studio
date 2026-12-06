"""Milestone 6: imported models, block drops, recipes and sounds."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from modstudio.core import bbmodel
from modstudio.core.elements import (
    BlockElement, ElementError, ItemElement, RecipeElement, SoundElement, placeholder_png,
)
from modstudio.core.settings import Settings
from modstudio.core.workspace import Project, Workspace

PACKS = [("26.1.2", "fabric"), ("26.1.2", "neoforge"), ("26.1.2", "forge"), ("26.1.2", "quilt"),
         ("1.21.1", "fabric"), ("1.21.1", "neoforge")]


def bbmodel_file(tmp_path: Path, textures: int = 2) -> Path:
    png = "data:image/png;base64," + base64.b64encode(placeholder_png("x", "block")).decode()
    data = {
        "meta": {"format_version": "4.10"},
        "resolution": {"width": 32, "height": 32},
        "elements": [
            {"name": "base", "type": "cube", "from": [0, 0, 0], "to": [16, 8, 16], "origin": [8, 8, 8],
             "faces": {f: {"uv": [0, 0, 32, 16], "texture": 0} for f in bbmodel.FACES}},
            {"name": "top", "type": "cube", "from": [4, 8, 4], "to": [12, 14, 12], "rotation": [0, 40, 0],
             "origin": [8, 8, 8], "faces": {"up": {"uv": [0, 0, 16, 16], "texture": textures - 1}}},
            {"name": "hidden", "type": "cube", "visibility": False, "from": [0, 0, 0], "to": [1, 1, 1],
             "faces": {}},
        ],
        "textures": [{"name": f"t{i}", "source": png, "width": 32, "height": 32} for i in range(textures)],
        "display": {"gui": {"rotation": [30, 225, 0], "scale": [0.625, 0.625, 0.625]}},
    }
    path = tmp_path / "lamp.bbmodel"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_convert_bbmodel(tmp_path):
    data = json.loads(bbmodel_file(tmp_path).read_text())
    model, pngs = bbmodel.convert_bbmodel(data, "lamp")
    assert len(pngs) == 2
    assert model["textures"] == {"0": "{TEX}lamp", "1": "{TEX}lamp_1", "particle": "{TEX}lamp"}
    assert len(model["elements"]) == 2
    base, top = model["elements"]
    assert base["faces"]["north"]["uv"] == [0, 0, 16, 8]  # 32px texture scaled to 16
    assert top["rotation"] == {"angle": 45.0, "axis": "y", "origin": [8, 8, 8]}
    assert top["faces"]["up"]["texture"] == "#1"
    assert model["display"]["gui"]["rotation"] == [30, 225, 0]


def test_not_embedded_texture_is_explained():
    with pytest.raises(bbmodel.ModelImportError, match="Save inside model"):
        bbmodel.convert_bbmodel({"textures": [{"name": "a", "source": "C:/a.png"}], "elements": []}, "x")


def test_block_drops_loot_table():
    plain = BlockElement("ore", "Ore").loot_table("m")
    assert plain["pools"][0]["entries"][0]["name"] == "m:ore"
    nothing = BlockElement("glass", "Glass", drops="nothing").loot_table("m")
    assert nothing["pools"] == []
    ore = BlockElement("ore", "Ore", drops="item", drop_item="ruby", drop_min=1, drop_max=3, fortune=True)
    assert ore.validate() == []
    entry = ore.loot_table("m")["pools"][0]["entries"][0]
    assert entry["type"] == "minecraft:alternatives"
    silk, drop = entry["children"]
    assert silk["name"] == "m:ore" and silk["conditions"][0]["condition"] == "minecraft:match_tool"
    assert drop["name"] == "m:ruby"
    names = [f["function"] for f in drop["functions"]]
    assert names == ["minecraft:set_count", "minecraft:apply_bonus", "minecraft:explosion_decay"]
    assert BlockElement("ore", "Ore", drops="item", drop_item="").validate()
    assert BlockElement("ore", "Ore", drops="item", drop_item="x", drop_min=3, drop_max=1).validate()


def test_recipes_modern_and_legacy():
    shaped = RecipeElement("ruby_block_recipe", "", pattern=["RRR", "RRR", "RRR"], key={"R": "ruby"},
                           result="ruby_block")
    assert shaped.validate() == []
    assert shaped.display_name == "Ruby Block Recipe"
    modern = shaped.recipe_json("m", legacy=False)
    assert modern["type"] == "minecraft:crafting_shaped"
    assert modern["key"] == {"R": "m:ruby"} and modern["result"] == {"id": "m:ruby_block", "count": 1}
    assert shaped.recipe_json("m", legacy=True)["key"] == {"R": {"item": "m:ruby"}}
    tag = RecipeElement("sticks", "", recipe_type="shapeless", ingredients=["#minecraft:planks"],
                        result="minecraft:stick", count=8)
    assert tag.recipe_json("m", True)["ingredients"] == [{"tag": "minecraft:planks"}]
    assert tag.recipe_json("m", False)["ingredients"] == ["#minecraft:planks"]
    smelt = RecipeElement("ruby_from_dust", "", recipe_type="smelting", ingredients=["ruby_dust"], result="ruby")
    data = smelt.recipe_json("m", False)
    assert data["type"] == "minecraft:smelting" and data["cookingtime"] == 200 and data["result"] == {"id": "m:ruby"}
    assert RecipeElement("bad", "", pattern=["RR", "R"], key={"R": "x"}, result="y").validate()
    assert RecipeElement("bad", "", pattern=["AB"], key={"A": "x"}, result="y").validate()
    assert RecipeElement("bad", "", recipe_type="smelting", ingredients=[], result="y").validate()


def make_workspace(tmp_path: Path, mc: str, loader: str) -> Workspace:
    settings = Settings()
    ws = Workspace.create(tmp_path / f"{loader}-{mc}", Project("demo", "Demo", "com.example.demo", mc, loader),
                          settings, install_wrapper=False)
    store = ws.element_store
    store.save(ItemElement("ruby", "Ruby"))
    store.save(BlockElement("lamp", "Lamp", drops="item", drop_item="ruby", drop_max=2, fortune=True))
    bbmodel.import_model(bbmodel_file(tmp_path), "lamp", store.dir)
    store.save(RecipeElement("lamp_recipe", "", pattern=["R", "R"], key={"R": "ruby"}, result="lamp"))
    sound = tmp_path / "ding.ogg"
    sound.write_bytes(b"OggS" + b"\0" * 40)
    store.save(SoundElement("ding", "Ding!"), sound_source=sound)
    ws.regenerate(settings)
    return ws


@pytest.mark.parametrize("mc,loader", PACKS)
def test_generated_files(tmp_path, mc, loader):
    ws = make_workspace(tmp_path, mc, loader)
    res = ws.root / "src/main/resources"
    assets = res / "assets/demo"
    model = json.loads((assets / "models/block/lamp.json").read_text())
    assert model["textures"]["1"] == "demo:block/lamp_1"
    assert (assets / "textures/block/lamp_1.png").exists()
    recipe = json.loads((res / "data/demo/recipe/lamp_recipe.json").read_text())
    assert recipe["result"]["id"] == "demo:lamp"
    assert isinstance(recipe["key"]["R"], dict) == (mc == "1.21.1")
    loot = json.loads((res / "data/demo/loot_table/blocks/lamp.json").read_text())
    assert loot["pools"][0]["entries"][0]["type"] == "minecraft:alternatives"
    sounds = json.loads((assets / "sounds.json").read_text())
    assert sounds["ding"]["sounds"][0]["name"] == "demo:ding"
    assert (assets / "sounds/ding.ogg").exists()
    lang = json.loads((assets / "lang/en_us.json").read_text())
    assert lang["subtitles.demo.ding"] == "Ding!"
    java = next(ws.root.rglob("ModContent.java")).read_text()
    assert ".noOcclusion()" in java

    # Removing the model, the sound and the recipe removes their generated files.
    store = ws.element_store
    store.remove_model("lamp")
    store.delete("ding")
    store.delete("lamp_recipe")
    ws.regenerate(Settings())
    assert json.loads((assets / "models/block/lamp.json").read_text())["parent"] == "minecraft:block/cube_all"
    assert not (assets / "textures/block/lamp_1.png").exists()
    assert not (assets / "sounds.json").exists()
    assert not (assets / "sounds/ding.ogg").exists()
    assert not (res / "data/demo/recipe/lamp_recipe.json").exists()
    assert ".noOcclusion()" not in next(ws.root.rglob("ModContent.java")).read_text()


def test_rename_moves_model_and_textures(tmp_path):
    ws = make_workspace(tmp_path, "26.1.2", "fabric")
    store = ws.element_store
    lamp = store.load("lamp")
    lamp.name = "lantern"
    store.save(lamp, old_name="lamp")
    assert store.model_for("lantern").exists() and not store.model_for("lamp").exists()
    assert (store.textures_dir / "lantern_1.png").exists()
    assert '"{TEX}lantern_1"' in store.model_for("lantern").read_text()


def test_sound_needs_file_and_ogg(tmp_path):
    ws = make_workspace(tmp_path, "26.1.2", "fabric")
    with pytest.raises(ElementError, match="Choose a sound"):
        ws.element_store.save(SoundElement("boom", "Boom"))
    wav = tmp_path / "x.wav"
    wav.write_bytes(b"RIFF....WAVE")
    import shutil
    if not shutil.which("ffmpeg"):
        with pytest.raises(ElementError, match="ffmpeg"):
            ws.element_store.save(SoundElement("boom", "Boom"), sound_source=wav)


def test_m6_dialogs(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from modstudio.ui.data_dialogs import RecipeDialog, SoundDialog
    from modstudio.ui.element_dialog import ElementDialog
    from modstudio.ui.model_preview import DisplayDialog
    from modstudio.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    ws = make_workspace(tmp_path, "26.1.2", "fabric")
    store = ws.element_store

    # Block with drops and a pending Blockbench import, previewed and saved.
    dialog = ElementDialog(store, "block")
    dialog.display_name.setText("Lantern")
    dialog.name.setText("lantern")
    dialog.drops.setCurrentIndex(dialog.drops.findData("item"))
    dialog.drop_item.setText("ruby")
    dialog.drop_max.setValue(3)
    dialog.model_file = bbmodel_file(tmp_path)
    model, images = dialog._current_model()
    assert len(images) == 2 and all(not img.isNull() for img in images.values())
    display = DisplayDialog(model, images)
    display.context.setCurrentIndex(display.context.findData("ground"))
    display.sliders[("scale", 0)].set_value(0.5)
    display.sliders[("rotation", 1)].slider.setValue(90)
    assert display.result_display()["ground"]["rotation"][1] == 90
    assert not display.preview.grab().isNull()
    dialog.display_override = display.result_display()
    dialog._save()
    saved = store.load("lantern")
    assert saved.drops == "item" and saved.drop_max == 3 and saved.custom_model
    assert json.loads(store.model_for("lantern").read_text())["display"]["ground"]["rotation"][1] == 90

    # Recipe grid turns into a trimmed pattern with letters.
    recipe = RecipeDialog(store, ["ruby", "lantern"])
    recipe.cells[1].setText("ruby")
    recipe.cells[4].setText("minecraft:stick")
    recipe.result.setText("lantern")
    recipe._suggest_name("lantern")
    built = recipe.recipe()
    assert built.pattern == ["R", "S"] and built.key == {"R": "ruby", "S": "minecraft:stick"}
    recipe._save()
    assert store.load(built.name).result == "lantern"
    furnace = RecipeDialog(store, [])
    furnace.kind.setCurrentIndex(furnace.kind.findData("smelting"))
    furnace.single.setText("ruby")
    furnace.result.setText("minecraft:diamond")
    furnace.name.setText("ruby_to_diamond")
    assert furnace.recipe().ingredients == ["ruby"]

    sound = SoundDialog(store, store.load("ding"))
    sound.subtitle.setText("Bell rings")
    sound._save()
    assert store.load("ding").display_name == "Bell rings"

    monkeypatch.setattr("modstudio.core.jdk.discover_jdks", lambda: [])
    window = MainWindow()
    window.open_workspace(ws.root)
    assert window.elements_list.count() == len(store.load_all())
    assert str(bbmodel_file(tmp_path).resolve()) in window.model_watcher.files()
    window._changed_models.add(str(bbmodel_file(tmp_path).resolve()))
    window._reimport_models()
    window.close()
