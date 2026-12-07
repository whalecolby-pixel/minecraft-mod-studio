import json

import pytest

from modstudio.core import pixel_art, starters
from modstudio.core.elements import ElementError, ElementStore


def test_pixel_art_round_trip():
    for name in pixel_art.TEMPLATES:
        pixels = pixel_art.render(name, "#e0245e")
        assert len(pixels) == 16 and all(len(row) == 16 for row in pixels)
        assert pixel_art.decode_png(pixel_art.encode_png(pixels)) == pixels


@pytest.mark.parametrize("key", list(starters.STARTERS))
def test_every_starter_saves_valid_elements(tmp_path, key):
    store = ElementStore(tmp_path / "elements")
    made = starters.build(key, starters.STARTERS[key].default_word, starters.STARTERS[key].default_color, "Demo")
    saved = starters.add_to(store, made)
    assert {e.name for e in store.load_all()} == {e.name for e in saved}
    for element, picture in made:
        if picture:
            assert store.texture_for(element.name).read_bytes() == picture
    with pytest.raises(ElementError):
        starters.add_to(store, made)  # names taken: nothing half-added


def test_starter_names_follow_the_word(tmp_path):
    made = starters.build("gem", "Moon Stone", "#aabbcc")
    names = [e.name for e, _ in made]
    assert "moon_stone" in names and "moon_stone_ore" in names and "moon_stone_block" in names


def test_tool_set_reuses_an_existing_material(tmp_path):
    store = ElementStore(tmp_path)
    starters.add_to(store, starters.build("gem", "Ruby", "#e0245e"))
    saved = starters.add_to(store, starters.build("tools", "Ruby", "#e0245e"))
    names = {e.name for e in saved}
    assert "ruby" not in names
    assert {"ruby_sword", "ruby_pickaxe", "ruby_axe", "ruby_shovel"} <= names
