import pytest

from modstudio.core import versions


@pytest.mark.parametrize(
    "mc, java",
    [("1.12.2", 8), ("1.16.5", 8), ("1.17", 17), ("1.20.4", 17), ("1.20.5", 21), ("1.21.1", 21),
     ("1.21.11", 21), ("26.1", 25), ("26.1.1", 25), ("26.3", 25)],
)
def test_required_java(mc, java):
    assert versions.required_java(mc) == java


def test_unobfuscated():
    assert versions.is_unobfuscated("26.1.1")
    assert not versions.is_unobfuscated("1.21.11")


def test_catalog_has_fabric_26():
    assert "26.1.1" in versions.minecraft_versions()
    assert versions.loaders_for("26.1.1") == ["fabric"]
    lv = versions.get_loader_versions("26.1.1", "fabric")
    assert lv.java == 25 and lv.unobfuscated and lv.gradle.startswith("9.")


def test_user_overrides_merge():
    versions.save_user_overrides({"versions": {"26.1.1": {"loaders": {"fabric": {"loader": "9.9.9"}}}}})
    lv = versions.get_loader_versions("26.1.1", "fabric")
    assert lv.values["loader"] == "9.9.9"
    assert lv.values["loom"]  # untouched keys survive


def test_unknown_loader():
    with pytest.raises(KeyError):
        versions.get_loader_versions("26.1.1", "forge")
