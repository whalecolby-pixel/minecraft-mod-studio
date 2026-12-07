"""User settings persisted as JSON in the per-user config directory."""

from __future__ import annotations

import json
import secrets
from dataclasses import asdict, dataclass, field
from pathlib import Path

from modstudio.core.paths import config_dir

SETTINGS_FILE = "settings.json"


@dataclass
class Settings:
    # JDK home directories keyed by Java major version ("8", "17", "21", "25").
    jdk_paths: dict[str, str] = field(default_factory=lambda: {"8": "", "17": "", "21": "", "25": ""})
    # Prefer JetBrains Runtime flags (-XX:+AllowEnhancedClassRedefinition) when launching.
    use_jbr_enhanced_redefinition: bool = True
    # Usernames for the dual-client multiplayer test.
    client1_username: str = "Player1"
    client2_username: str = "Player2"
    # JDWP debug ports.
    client1_debug_port: int = 5005
    client2_debug_port: int = 5006
    server_debug_port: int = 5007
    # Clients join the test server on their own when it is running (or starting).
    auto_join_server: bool = True
    server_port: int = 25565
    # RCON for the dev command bar.
    rcon_port: int = 25575
    rcon_password: str = field(default_factory=lambda: secrets.token_urlsafe(12))
    # Workspaces
    default_workspace_root: str = str(Path.home() / "ModStudioProjects")
    recent_projects: list[str] = field(default_factory=list)
    curseforge_api_key: str = ""
    # The person's own GitHub token, for backups (see core/backup.py).
    github_token: str = ""
    # Upload tokens for publishing (see core/publish.py).
    modrinth_token: str = ""
    curseforge_upload_token: str = ""
    # Optional: lets "Ask Claude" explain crashes (else ANTHROPIC_API_KEY is used).
    anthropic_api_key: str = ""
    # The app's own look: "dark" or "light", and an accent from ui.theme.ACCENTS.
    ui_theme: str = "dark"
    ui_accent: str = "mint"
    # Guided tutorials: id -> number of steps done; finished ids.
    tutorial_progress: dict[str, int] = field(default_factory=dict)
    tutorials_done: list[str] = field(default_factory=list)
    tutorials_offered: bool = False

    @classmethod
    def load(cls, path: Path | None = None) -> "Settings":
        path = path or config_dir() / SETTINGS_FILE
        if not path.exists():
            settings = cls()
            settings.save(path)
            return settings
        raw = json.loads(path.read_text(encoding="utf-8"))
        known = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
        settings = cls(**known)
        for major in ("8", "17", "21", "25"):
            settings.jdk_paths.setdefault(major, "")
        return settings

    def save(self, path: Path | None = None) -> None:
        path = path or config_dir() / SETTINGS_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")

    def add_recent(self, project_dir: Path) -> None:
        entry = str(project_dir)
        if entry in self.recent_projects:
            self.recent_projects.remove(entry)
        self.recent_projects.insert(0, entry)
        del self.recent_projects[10:]
