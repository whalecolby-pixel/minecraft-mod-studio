from modstudio.core.config_element import ConfigElement, setting_condition
from modstudio.core.designers import EventElement
from modstudio.core.elements import ElementStore

OPTIONS = [
    {"key": "lucky", "label": "Lucky", "type": "bool", "default": True},
    {"key": "veins", "label": "Veins", "type": "int", "default": 6, "min": 0, "max": 20, "step": 1},
    {"key": "mode", "label": "Mode", "type": "choice", "default": "easy", "choices": ["easy", "hard"]},
]


def test_valid_page_round_trips(tmp_path):
    store = ElementStore(tmp_path)
    store.save(ConfigElement("settings", "Settings", options=OPTIONS))
    loaded = store.load_all()[0]
    assert loaded.type == "config" and loaded.options == OPTIONS
    assert loaded.class_name == "SettingsScreen" and loaded.config_class == "SettingsConfig"
    assert loaded.setting_ids() == ["settings.lucky"]


def test_bad_options_are_explained():
    assert ConfigElement("s", "S").validate()  # no options
    bad = ConfigElement("s", "S", options=[
        {"key": "a", "type": "int", "default": 50, "min": 0, "max": 10},
        {"key": "a", "type": "bool", "default": True},
        {"key": "c", "type": "choice", "default": "x", "choices": ["only"]},
    ]).validate()
    text = " ".join(bad)
    assert "between 0 and 10" in text and "Two settings" in text and "at least two choices" in text
    assert ConfigElement("s", "S", options=[dict(OPTIONS[0], key=f"k{i}") for i in range(8)]).validate()


def test_setting_condition_in_events():
    assert setting_condition("settings.lucky", "com.x") == "com.x.SettingsConfig.LUCKY"
    event = EventElement("e", "", trigger="item_used", target="minecraft:stick", nodes=[
        {"id": "s", "kind": "trigger"},
        {"id": "c", "kind": "setting_on", "params": {"setting": "settings.lucky"}},
        {"id": "m", "kind": "message", "params": {"text": "hi"}},
    ], links=[["s", "next", "c"], ["c", "yes", "m"]])
    assert event.validate(set(), {"settings.lucky"}) == []
    assert event.validate(set(), {"other.thing"})
    assert "com.x.SettingsConfig.LUCKY" in event.java_body("server", "mm", "com.x")
