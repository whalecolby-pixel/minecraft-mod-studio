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
    assert versions.loaders_for("26.1.1") == ["fabric", "forge", "neoforge", "quilt"]
    lv = versions.get_loader_versions("26.1.1", "fabric")
    assert lv.java == 25 and lv.unobfuscated and lv.gradle.startswith("9.")


def test_user_overrides_merge():
    versions.save_user_overrides({"versions": {"26.1.1": {"loaders": {"fabric": {"loader": "9.9.9"}}}}})
    lv = versions.get_loader_versions("26.1.1", "fabric")
    assert lv.values["loader"] == "9.9.9"
    assert lv.values["loom"]  # untouched keys survive


def test_unknown_loader():
    with pytest.raises(KeyError):
        versions.get_loader_versions("1.21.1", "forge")
    with pytest.raises(KeyError):
        versions.get_loader_versions("1.19.2", "fabric")


def test_version_list_and_readiness():
    names = versions.minecraft_versions()
    assert names[0] == "26.1.2" and "1.20.1" in names and "1.19.4" not in names
    assert versions.loaders_for("1.20.1") == ["fabric", "forge"]
    assert versions.loaders_for("1.20.4") == ["fabric", "neoforge"]
    assert versions.is_ready("26.1.2", "forge")
    assert not versions.is_ready("1.20.1", "fabric")
    assert versions.get_loader_versions("1.20.1", "fabric").missing == ["fabric_api"]


def test_features():
    f = versions.features("1.20.1")
    assert f["plural_data"] and f["recipe_style"] == "old" and not f["payloads"] and f["rl_constructor"]
    assert versions.features("1.21.1")["recipe_style"] == "object"
    assert versions.features("1.21.4")["item_defs"] and versions.features("1.21.4")["set_id"]
    assert versions.features("1.21.11")["rl_class"] == "Identifier"
    assert versions.identifier_java("1.20.4", "a", "b") == "new ResourceLocation(a, b)"
    assert versions.gradle_java("1.20.1") == 21 and versions.gradle_java("26.1") == 25


def test_neoforge_and_forge_pickers():
    from modstudio.core import version_resolver as vr

    neo = ["21.1.267", "21.1.268", "26.1.2.69-beta", "26.1.2.130", "26.1.1.15-beta"]
    assert vr.pick_neoforge(neo, "1.21.1") == "21.1.268"
    assert vr.pick_neoforge(neo, "26.1.2") == "26.1.2.130"
    assert vr.pick_neoforge(neo, "26.1.1") == "26.1.1.15-beta"
    assert vr.pick_forge(["1.21.1-52.1.21", "26.1.2-64.1.5", "26.1.2-64.1.6"], "26.1.2") == "26.1.2-64.1.6"


def test_every_catalog_loader_has_a_pack():
    from modstudio.core import versions

    assert versions.loaders_for("26.1.2") == ["fabric", "forge", "neoforge", "quilt"]
    assert versions.loaders_for("1.21.1") == ["fabric", "neoforge"]
    assert versions.is_ready("1.21.1", "neoforge")
