"""Back up a mod's save points to a private GitHub repository, and get a mod back from one.

The person's own GitHub token (Settings) is used for the GitHub API and for ``git push``. The
token is passed to git as a header for that one command, never written into the repository's
config, so it does not end up on disk next to the mod.
"""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from pathlib import Path

import httpx

from modstudio import __version__

API = "https://api.github.com"
TOPIC = "minecraft-mod-studio-backup"
TOKEN_URL = ("https://github.com/settings/tokens/new?scopes=repo"
             "&description=Minecraft%20Mod%20Studio%20backups")
REPO_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")


class BackupError(RuntimeError):
    pass


@dataclass
class BackupRepo:
    full_name: str
    description: str
    pushed_at: str
    html_url: str


def _auth_header(token: str) -> str:
    raw = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return f"Authorization: Basic {raw}"


class GitHub:
    def __init__(self, token: str, client: httpx.Client | None = None):
        if not token.strip():
            raise BackupError("Add a GitHub token in the backup window first.")
        self.token = token.strip()
        self.client = client or httpx.Client(timeout=httpx.Timeout(20.0), headers={
            "Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
            "User-Agent": f"MinecraftModStudio/{__version__}", "X-GitHub-Api-Version": "2022-11-28"})

    def _call(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            response = self.client.request(method, API + path, **kwargs)
        except httpx.HTTPError as exc:
            raise BackupError(f"Could not reach GitHub: {exc}") from exc
        if response.status_code == 401:
            raise BackupError("GitHub did not accept the token. Make a new one and paste it again.")
        return response

    def login(self) -> str:
        response = self._call("GET", "/user")
        if response.status_code != 200:
            raise BackupError(f"GitHub said {response.status_code}: {response.text[:200]}")
        return response.json()["login"]

    def ensure_repo(self, name: str, description: str) -> str:
        """The backup repository's full name, made (private) if it does not exist yet."""
        if not REPO_NAME_RE.match(name):
            raise BackupError("A repository name may use letters, digits, '.', '-' and '_'.")
        owner = self.login()
        response = self._call("GET", f"/repos/{owner}/{name}")
        if response.status_code == 200:
            return response.json()["full_name"]
        response = self._call("POST", "/user/repos", json={
            "name": name, "private": True, "auto_init": False,
            "description": (description or "Minecraft mod")[:300] + " (Minecraft Mod Studio backup)"})
        if response.status_code not in (200, 201):
            raise BackupError(f"Could not make the repository: {response.json().get('message', response.text)[:200]}")
        full_name = response.json()["full_name"]
        self._call("PUT", f"/repos/{full_name}/topics", json={"names": [TOPIC]})
        return full_name

    def backups(self) -> list[BackupRepo]:
        """The person's repositories made by studio backups, newest first."""
        repos: list[BackupRepo] = []
        for page in range(1, 6):
            response = self._call("GET", "/user/repos", params={"per_page": 100, "page": page,
                                                                "sort": "pushed", "affiliation": "owner"})
            if response.status_code != 200:
                raise BackupError(f"GitHub said {response.status_code}: {response.text[:200]}")
            data = response.json()
            repos += [BackupRepo(r["full_name"], r.get("description") or "", r.get("pushed_at") or "",
                                 r["html_url"]) for r in data if TOPIC in (r.get("topics") or [])]
            if len(data) < 100:
                break
        return repos


def push(snapshots, token: str, full_name: str) -> None:
    """Push every save point (branches and tags) to github.com/<full_name>."""
    url = f"https://github.com/{full_name}.git"
    git = snapshots.repo.git
    try:
        git.execute(["git", "-c", f"http.extraHeader={_auth_header(token)}", "push", url,
                     "refs/heads/*:refs/heads/*"])
        git.execute(["git", "-c", f"http.extraHeader={_auth_header(token)}", "push", "--force", url,
                     "refs/tags/*:refs/tags/*"])
    except Exception as exc:  # noqa: BLE001 - GitCommandError text can hold the header; keep it out
        message = str(exc).replace(token, "***")
        if "rejected" in message or "fetch first" in message or "non-fast-forward" in message:
            raise BackupError("The backup on GitHub has save points this computer does not have (made on "
                              "another computer?). Get the mod back from GitHub there first, or pick another "
                              "repository name.") from None
        message = re.sub(r"Authorization: Basic [A-Za-z0-9+/=]+", "Authorization: ***", message)
        raise BackupError(f"Pushing to GitHub failed: {message[-400:]}") from None


def restore(token: str, full_name: str, target: Path) -> Path:
    """Clone a backup into ``target`` (which must not exist or be empty)."""
    from git import Repo

    if target.exists() and any(target.iterdir()):
        raise BackupError(f"{target} already has files in it.")
    try:
        Repo.clone_from(f"https://github.com/{full_name}.git", target,
                        multi_options=[f"--config=http.extraHeader={_auth_header(token)}"])
        repo = Repo(target)
        with repo.config_writer() as config:  # do not keep the token in the restored mod
            config.remove_option("http", "extraHeader")
    except BackupError:
        raise
    except Exception as exc:  # noqa: BLE001
        message = re.sub(r"Authorization: Basic [A-Za-z0-9+/=]+", "Authorization: ***", str(exc))
        raise BackupError(f"Getting the backup failed: {message[-400:]}") from None
    return target
