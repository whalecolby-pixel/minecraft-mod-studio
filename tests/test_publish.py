import json

import httpx
import pytest

from modstudio.core import publish


def _jar(tmp_path, name="ruby-1.0.0+1.21.1-fabric.jar"):
    folder = tmp_path / "releases" / "1.0.0"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(b"PK jar")
    (folder / "notes.txt").write_text("x")
    return publish.built_jars(folder)


def test_built_jars_are_read_from_names(tmp_path):
    jars = _jar(tmp_path)
    assert [(j.version, j.mc, j.loader) for j in jars] == [("1.0.0", "1.21.1", "fabric")]
    assert publish.version_type("1.0.0") == "release" and publish.version_type("0.2.0") == "beta"


def test_modrinth_upload(tmp_path):
    jar = _jar(tmp_path)[0]

    def handler(request: httpx.Request):
        if request.method == "GET":
            assert request.url.path == "/v2/project/ruby-mod"
            return httpx.Response(200, json={"id": "AbC123"})
        body = request.content.decode("latin-1")
        data = json.loads(body.split('name="data"')[1].split("\r\n\r\n", 1)[1].split("\r\n--", 1)[0])
        assert data["project_id"] == "AbC123" and data["loaders"] == ["fabric"]
        assert data["game_versions"] == ["1.21.1"] and data["dependencies"][0]["project_id"] == "P7dR8mSH"
        assert 'filename="ruby-1.0.0+1.21.1-fabric.jar"' in body
        return httpx.Response(200, json={"id": "ver1"})

    site = publish.Modrinth("tok", httpx.Client(transport=httpx.MockTransport(handler)))
    assert site.upload("ruby-mod", jar, "First!").endswith("/version/ver1")


def test_curseforge_upload_finds_version_ids(tmp_path):
    jar = _jar(tmp_path, "ruby-1.0.0+1.21.1-neoforge.jar")[0]

    def handler(request: httpx.Request):
        if request.url.path == "/api/game/version-types":
            return httpx.Response(200, json=[{"id": 1, "slug": "minecraft-1-21"}, {"id": 2, "slug": "modloader"},
                                             {"id": 3, "slug": "bukkit"}])
        if request.url.path == "/api/game/versions":
            return httpx.Response(200, json=[{"id": 10, "name": "1.21.1", "gameVersionTypeID": 3},
                                             {"id": 11, "name": "1.21.1", "gameVersionTypeID": 1},
                                             {"id": 20, "name": "NeoForge", "gameVersionTypeID": 2}])
        assert request.url.path == "/api/projects/12345/upload-file"
        body = request.content.decode("latin-1")
        meta = json.loads(body.split('name="metadata"')[1].split("\r\n\r\n", 1)[1].split("\r\n--", 1)[0])
        assert meta["gameVersions"] == [11, 20] and "relations" not in meta
        return httpx.Response(200, json={"id": 777})

    site = publish.CurseForge("tok", httpx.Client(transport=httpx.MockTransport(handler)))
    assert site.upload("12345", jar, "").endswith("/files/777")
    with pytest.raises(publish.PublishError, match="number"):
        site.upload("ruby", jar, "")


def test_errors_are_friendly():
    site = publish.Modrinth("tok", httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404))))
    with pytest.raises(publish.PublishError, match="Make it on modrinth.com"):
        site.project_id("nope")
    with pytest.raises(publish.PublishError):
        publish.CurseForge("")
