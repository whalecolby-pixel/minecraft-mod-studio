"""Other mods to test with, and which test instance loads each one.

Jars live in ``<workspace>/mods/`` (committed with checkpoints, so a revert brings the
matching set back). ``mods/loadout.json`` records, per jar, its source and whether
Client 1, Client 2 and the Server load it. Before a launch, ``sync`` copies the enabled
jars into ``run/<instance>/mods/`` and removes jars it put there earlier that are now
switched off; jars the user dropped into a run folder by hand are left alone.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path

INSTANCE_KEYS = ("client1", "client2", "server")
LOADOUT_FILE = "loadout.json"
MANAGED_MARKER = ".modstudio-managed.json"


@dataclass
class LoadoutEntry:
    filename: str
    title: str = ""
    version: str = ""
    source: str = "local"          # modrinth / curseforge / local
    project_id: str = ""
    enabled: dict = field(default_factory=lambda: {key: True for key in INSTANCE_KEYS})


class Loadout:
    def __init__(self, workspace_root: Path):
        self.root = workspace_root
        self.dir = workspace_root / "mods"
        self.entries: dict[str, LoadoutEntry] = {}
        self.load()

    # ------------------------------------------------------------- storage
    def load(self) -> None:
        self.entries = {}
        path = self.dir / LOADOUT_FILE
        if path.exists():
            for raw in json.loads(path.read_text(encoding="utf-8")).get("mods", []):
                entry = LoadoutEntry(**{k: v for k, v in raw.items() if k in LoadoutEntry.__dataclass_fields__})
                for key in INSTANCE_KEYS:
                    entry.enabled.setdefault(key, True)
                self.entries[entry.filename] = entry
        # Jars copied into mods/ by hand join the loadout, on everywhere.
        if self.dir.is_dir():
            for jar in sorted(self.dir.glob("*.jar")):
                self.entries.setdefault(jar.name, LoadoutEntry(filename=jar.name, title=jar.stem))
        for name in [n for n in self.entries if not (self.dir / n).exists()]:
            del self.entries[name]

    def save(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        data = {"mods": [asdict(e) for e in sorted(self.entries.values(), key=lambda e: e.title.lower())]}
        (self.dir / LOADOUT_FILE).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    # ------------------------------------------------------------- changes
    def add_jar(self, jar: Path, title: str = "", version: str = "", source: str = "local", project_id: str = "",
                client_side: str = "required", server_side: str = "required") -> LoadoutEntry:
        """Add a jar (copied into mods/ unless it is already there). Side flags set the defaults."""
        self.dir.mkdir(parents=True, exist_ok=True)
        target = self.dir / jar.name
        if jar.resolve() != target.resolve():
            shutil.copyfile(jar, target)
        client_on = client_side != "unsupported"
        entry = LoadoutEntry(filename=jar.name, title=title or jar.stem, version=version, source=source,
                             project_id=project_id,
                             enabled={"client1": client_on, "client2": client_on,
                                      "server": server_side != "unsupported"})
        # Replace an older build of the same project.
        for old in [e for e in self.entries.values() if project_id and e.project_id == project_id and e.filename != jar.name]:
            self.remove(old.filename)
        self.entries[jar.name] = entry
        self.save()
        return entry

    def remove(self, filename: str) -> None:
        self.entries.pop(filename, None)
        jar = self.dir / filename
        if jar.exists():
            jar.unlink()
        self.save()

    def set_enabled(self, filename: str, instance: str, on: bool) -> None:
        self.entries[filename].enabled[instance] = on
        self.save()

    def has_project(self, project_id: str) -> bool:
        return any(e.project_id == project_id for e in self.entries.values())

    # ---------------------------------------------------------------- sync
    def sync(self, instance: str) -> list[str]:
        """Make run/<instance>/mods match the loadout. Returns the jar names it loads."""
        mods_dir = self.root / "run" / instance / "mods"
        mods_dir.mkdir(parents=True, exist_ok=True)
        marker = mods_dir / MANAGED_MARKER
        managed = set(json.loads(marker.read_text(encoding="utf-8"))) if marker.exists() else set()
        wanted = {name for name, e in self.entries.items() if e.enabled.get(instance, True)}
        for name in managed - wanted:
            stale = mods_dir / name
            if stale.exists():
                stale.unlink()
        for name in wanted:
            source, target = self.dir / name, mods_dir / name
            if not target.exists() or target.stat().st_size != source.stat().st_size:
                shutil.copyfile(source, target)
        marker.write_text(json.dumps(sorted(wanted)), encoding="utf-8")
        return sorted(wanted)
