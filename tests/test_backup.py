import json

import httpx
import pytest

from modstudio.core import backup
from modstudio.core.git_snapshots import Snapshots


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_ensure_repo_makes_a_private_tagged_repo():
    calls = []

    def handler(request: httpx.Request):
        calls.append((request.method, request.url.path, request.content))
        if request.url.path == "/user":
            return httpx.Response(200, json={"login": "colby"})
        if request.url.path == "/repos/colby/my_mod" and request.method == "GET":
            return httpx.Response(404, json={})
        if request.url.path == "/user/repos":
            body = json.loads(request.content)
            assert body["private"] is True and body["name"] == "my_mod"
            return httpx.Response(201, json={"full_name": "colby/my_mod"})
        if request.url.path.endswith("/topics"):
            assert json.loads(request.content) == {"names": [backup.TOPIC]}
            return httpx.Response(200, json={})
        return httpx.Response(500)

    gh = backup.GitHub("tok", _client(handler))
    assert gh.ensure_repo("my_mod", "Gems") == "colby/my_mod"
    with pytest.raises(backup.BackupError):
        gh.ensure_repo("bad name!", "")


def test_bad_token_is_explained():
    gh = backup.GitHub("tok", _client(lambda r: httpx.Response(401, json={})))
    with pytest.raises(backup.BackupError, match="token"):
        gh.login()
    with pytest.raises(backup.BackupError):
        backup.GitHub("  ")


def test_push_keeps_the_token_out_of_config_and_errors(tmp_path, monkeypatch):
    (tmp_path / "a.txt").write_text("x")
    snaps = Snapshots(tmp_path)
    snaps.save_checkpoint("first")
    seen = []

    def fake_execute(_self, command, **_kw):
        seen.append(command)
        raise RuntimeError(f"failed: {' '.join(command)} secret-token")

    monkeypatch.setattr(type(snaps.repo.git), "execute", fake_execute)
    with pytest.raises(backup.BackupError) as info:
        backup.push(snaps, "secret-token", "colby/my_mod")
    assert "secret-token" not in str(info.value)
    assert "Authorization: ***" in str(info.value)
    assert seen[0][-2:] == ["https://github.com/colby/my_mod.git", "refs/heads/*:refs/heads/*"]
    assert "extraheader" not in (tmp_path / ".git" / "config").read_text().lower()
