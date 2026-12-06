import os
import json

import pytest

from modstudio.core.settings import Settings
from modstudio.core.workspace import Project, Workspace


@pytest.fixture
def fake_wrapper_jar(tmp_path):
    jar = tmp_path / "gradle-wrapper.jar"
    jar.write_bytes(b"PK\x03\x04fake")
    return jar


def make_project(**kw):
    defaults = dict(mod_id="ruby_tools", name="Ruby Tools", package="com.example.rubytools",
                    mc_version="26.1.1", loader="fabric", authors=["colby"])
    defaults.update(kw)
    return Project(**defaults)


def test_create_fabric_workspace(tmp_path, fake_wrapper_jar):
    root = tmp_path / "ruby_tools"
    settings = Settings()
    ws = Workspace.create(root, make_project(), settings, accept_eula=True, wrapper_jar=fake_wrapper_jar)

    build = (root / "build.gradle").read_text()
    assert "net.fabricmc.fabric-loom" in build
    code = "\n".join(l for l in build.splitlines() if not l.lstrip().startswith("//"))
    assert "modImplementation" not in code and "remapJar" not in code and "mappings" not in code
    assert "runDir = 'run/client1'" in build and "runDir = 'run/client2'" in build
    assert "AllowEnhancedClassRedefinition" in build and "agentlib:jdwp" in build

    props = (root / "gradle.properties").read_text()
    assert "minecraft_version=26.1.1" in props
    assert "loom_version=1.15-SNAPSHOT" in props

    main = root / "src/main/java/com/example/rubytools/RubyToolsMod.java"
    assert main.exists()
    assert "public class RubyToolsMod implements ModInitializer" in main.read_text()

    meta = json.loads((root / "src/main/resources/fabric.mod.json").read_text())
    assert meta["id"] == "ruby_tools"
    assert meta["entrypoints"]["main"] == ["com.example.rubytools.RubyToolsMod"]
    assert meta["depends"]["java"] == ">=25"

    assert (root / "src/main/resources/assets/ruby_tools/lang/en_us.json").exists()
    for run in ("client1", "client2", "server"):
        assert (root / "run" / run / "mods").is_dir()
    server_props = (root / "run/server/server.properties").read_text()
    assert "enable-rcon=true" in server_props and f"rcon.password={settings.rcon_password}" in server_props
    assert "eula=true" in (root / "run/server/eula.txt").read_text()

    if os.name != "nt":  # Windows has no executable bit; gradlew.bat is used there
        assert (root / "gradlew").stat().st_mode & 0o111
    assert (root / "gradlew.bat").exists()
    wrapper_props = (root / "gradle/wrapper/gradle-wrapper.properties").read_text()
    assert "gradle-9.4.0-bin.zip" in wrapper_props

    reopened = Workspace.open(root)
    assert reopened.project.mod_id == "ruby_tools"
    assert ws.element_store.load_all() == []


def test_eula_not_written_without_consent(tmp_path, fake_wrapper_jar):
    root = tmp_path / "m"
    Workspace.create(root, make_project(mod_id="m_mod"), Settings(), wrapper_jar=fake_wrapper_jar)
    assert not (root / "run/server/eula.txt").exists()


def test_regenerate_keeps_protected_code(tmp_path, fake_wrapper_jar):
    root = tmp_path / "ruby_tools"
    ws = Workspace.create(root, make_project(), Settings(), wrapper_jar=fake_wrapper_jar)
    main = root / "src/main/java/com/example/rubytools/RubyToolsMod.java"
    text = main.read_text().replace(
        '// <protected-region id="on-initialize">\n',
        '// <protected-region id="on-initialize">\n        LOGGER.info("custom code");\n',
    )
    main.write_text(text)
    ws.project.name = "Ruby Tools Renamed"
    ws.save()
    ws.regenerate(Settings())
    regenerated = main.read_text()
    assert 'LOGGER.info("custom code");' in regenerated
    assert "Ruby Tools Renamed is loading" in regenerated


def test_validation(tmp_path):
    with pytest.raises(ValueError):
        Workspace.create(tmp_path / "x", make_project(mod_id="Bad-Id"), Settings(), install_wrapper=False)


def test_refuses_non_empty_folder(tmp_path):
    root = tmp_path / "taken"
    root.mkdir()
    (root / "file.txt").write_text("x")
    with pytest.raises(FileExistsError):
        Workspace.create(root, make_project(), Settings(), install_wrapper=False)


def test_bundled_wrapper_jar_used_offline(tmp_path, monkeypatch):
    import httpx

    def no_network(*args, **kwargs):
        raise AssertionError("wrapper install must not hit the network")

    monkeypatch.setattr(httpx, "Client", no_network)
    root = tmp_path / "offline_mod"
    Workspace.create(root, make_project(mod_id="offline_mod"), Settings())
    jar = root / "gradle/wrapper/gradle-wrapper.jar"
    import zipfile

    assert "org/gradle/wrapper/GradleWrapperMain.class" in zipfile.ZipFile(jar).namelist()
