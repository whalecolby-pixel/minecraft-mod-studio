"""Importing mods the studio did not make."""

import json

import pytest

from modstudio.core import importer, launcher
from modstudio.core.git_snapshots import Snapshots
from modstudio.core.settings import Settings
from modstudio.core.workspace import Workspace


def _fabric(root):
    (root / "src/main/resources").mkdir(parents=True)
    (root / "src/main/java/com/example").mkdir(parents=True)
    (root / "build.gradle").write_text("plugins {\n    id 'fabric-loom' version '1.10-SNAPSHOT'\n}\n")
    (root / "gradle.properties").write_text("minecraft_version=1.21.4\nmod_version=1.2.0\nmaven_group=com.example\n")
    (root / "src/main/resources/fabric.mod.json").write_text(json.dumps({
        "schemaVersion": 1, "id": "cool_mod", "version": "${version}", "name": "Cool Mod",
        "authors": ["Ann", {"name": "Bo"}], "entrypoints": {"main": ["com.example.cool.CoolMod"]},
        "depends": {"minecraft": "~1.21.4"}}))
    return root


def _neoforge_mdk(root):
    (root / "src/main/templates/META-INF").mkdir(parents=True)
    (root / "src/main/java/net/me/thing").mkdir(parents=True)
    (root / "build.gradle").write_text("plugins {\n    id 'net.neoforged.moddev' version '2.0.80'\n}\n")
    (root / "gradle.properties").write_text(
        "minecraft_version=1.21.1\nneo_version=21.1.200\nmod_id=thing\nmod_name=The Thing\n"
        "mod_version=3.0\nmod_group_id=net.me.thing\nmod_authors=Me, You\n")
    (root / "src/main/templates/META-INF/neoforge.mods.toml").write_text(
        'modLoader="javafml"\nloaderVersion="[1,)"\n[[mods]]\nmodId="${mod_id}"\nversion="${mod_version}"\n'
        'displayName="${mod_name}"\n[[dependencies.${mod_id}]]\nmodId="neoforge"\ntype="required"\n'
        'versionRange="[21,)"\n[[dependencies.${mod_id}]]\nmodId="minecraft"\ntype="required"\n'
        'versionRange="[1.21.1]"\n')
    (root / "src/main/java/net/me/thing/Thing.java").write_text(
        "package net.me.thing;\n\n@Mod(Thing.MODID)\npublic class Thing {}\n")
    return root


def _forge_fg(root):
    (root / "src/main/resources/META-INF").mkdir(parents=True)
    (root / "src/main/java/a/b").mkdir(parents=True)
    (root / "build.gradle").write_text("plugins {\n    id 'net.minecraftforge.gradle' version '[6.0,6.2)'\n}\n")
    (root / "src/main/resources/META-INF/mods.toml").write_text(
        'modLoader="javafml"\nloaderVersion="[47,)"\n[[mods]]\nmodId="oldie"\nversion="1"\ndisplayName="Oldie"\n'
        '[[dependencies.oldie]]\nmodId="forge"\nmandatory=true\nversionRange="[47,)"\n'
        '[[dependencies.oldie]]\nmodId="minecraft"\nmandatory=true\nversionRange="[1.20.1,1.21)"\n')
    (root / "src/main/java/a/b/Oldie.java").write_text("package a.b;\n@Mod(\"oldie\")\npublic class Oldie {}\n")
    return root


def test_detect_fabric(tmp_path):
    info = importer.detect(_fabric(tmp_path))
    assert (info.loader, info.mod_id, info.name, info.mc_version) == ("fabric", "cool_mod", "Cool Mod", "1.21.4")
    assert (info.package, info.main_class, info.version) == ("com.example.cool", "CoolMod", "1.2.0")
    assert info.authors == ["Ann", "Bo"] and info.run_style == "loom" and not info.missing


def test_detect_neoforge_mdk(tmp_path):
    info = importer.detect(_neoforge_mdk(tmp_path))
    assert (info.loader, info.mod_id, info.name, info.mc_version) == ("neoforge", "thing", "The Thing", "1.21.1")
    assert (info.package, info.main_class, info.version) == ("net.me.thing", "Thing", "3.0")
    assert info.authors == ["Me", "You"] and info.run_style == "moddev"


def test_detect_forge_forgegradle(tmp_path):
    info = importer.detect(_forge_fg(tmp_path))
    assert (info.loader, info.mod_id, info.mc_version, info.package) == ("forge", "oldie", "1.20.1", "a.b")
    assert info.run_style == "plain" and info.notes


def test_not_a_mod(tmp_path):
    with pytest.raises(importer.ImportError_):
        importer.detect(tmp_path)
    (tmp_path / "build.gradle").write_text("")
    with pytest.raises(importer.ImportError_):
        importer.detect(tmp_path)


def test_import_keeps_files_and_maps_runs(tmp_path, monkeypatch):
    root = _fabric(tmp_path / "mod")
    (root / "gradle/wrapper").mkdir(parents=True)
    (root / "gradle/wrapper/gradle-wrapper.properties").write_text("x")
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    settings = Settings()
    ws = Workspace.import_existing(importer.detect(root), settings, accept_eula=True)
    for path, data in before.items():
        assert path.read_bytes() == data
    assert ws.project.imported and ws.project.main_class == "CoolMod"
    assert (root / importer.INIT_SCRIPT).exists() and (root / "run/server/eula.txt").exists()
    argv = launcher.gradle_command(root, ["runClient2"], settings)
    assert "runStudioClient2" in argv and "--init-script" in argv
    assert Workspace.open(root).regenerate(settings).written == []
    assert importer.supports(root, "runClient2")


def test_plain_runs(tmp_path):
    root = _forge_fg(tmp_path / "mod")
    ws = Workspace.import_existing(importer.detect(root), Settings())
    argv = launcher.gradle_command(root, ["runClient1"], Settings())
    assert "runClient" in argv and "--init-script" not in argv
    assert not importer.supports(root, "runClient2")
    assert ws.project.mc_version == "1.20.1"


def test_separate_checkpoints(tmp_path):
    import subprocess

    root = _fabric(tmp_path / "mod")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    snaps = Snapshots(root, separate=True)
    assert snaps.save_checkpoint("first")
    (root / "gradle.properties").write_text("changed")
    snaps.revert_to_last_checkpoint()
    assert "minecraft_version" in (root / "gradle.properties").read_text()
    own = subprocess.run(["git", "-C", str(root), "log", "--oneline"], capture_output=True, text=True)
    assert own.stdout == ""  # the mod's own repository has no studio commits
