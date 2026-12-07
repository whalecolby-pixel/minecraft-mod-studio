"""Git checkpoints and rollback for a workspace (GitPython).

* Save checkpoint: stage everything (run/ and build/ are ignored) and commit.
* Mark working build: move the ``modstudio/last-working`` tag to HEAD after a good build.
* Revert to last checkpoint: drop uncommitted changes (tracked and untracked).
* Revert to last working build: restore the files of the ``modstudio/last-working`` tag
  and record that as a new commit, so later checkpoints stay in history.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from git import Actor, InvalidGitRepositoryError, Repo

WORKING_TAG = "modstudio/last-working"
STUDIO_ACTOR = Actor("Mod Studio", "modstudio@localhost")


@dataclass
class Checkpoint:
    sha: str
    message: str
    when: datetime
    is_working: bool


def separate_git_dir(root: Path) -> Path:
    """Where an imported mod's checkpoints live: the studio's cache, outside the mod's folder."""
    import hashlib

    from modstudio.core.paths import cache_dir

    key = hashlib.sha1(str(root.resolve()).encode("utf-8")).hexdigest()[:16]
    return cache_dir() / "checkpoints" / f"{root.name}-{key}"


class Snapshots:
    """Checkpoints for a project.

    ``separate=True`` (imported mods) keeps the studio's checkpoints in a Git folder of their own
    in the studio's cache, so the mod's own Git repository and history are never touched.
    """

    def __init__(self, root: Path, separate: bool = False):
        self.root = root
        if separate:
            git_dir = separate_git_dir(root)
            if not (git_dir / "HEAD").exists():
                git_dir.mkdir(parents=True, exist_ok=True)
                self.repo = Repo.init(git_dir, initial_branch="main")
                with self.repo.config_writer() as config:
                    config.set_value("core", "worktree", str(root.resolve()))
                    config.set_value("core", "bare", "false")
                exclude = git_dir / "info" / "exclude"
                exclude.parent.mkdir(parents=True, exist_ok=True)
                exclude.write_text("/.git/\n/.modstudio/\n/run/\n/build/\n/.gradle/\n", encoding="utf-8")
            self.repo = Repo(git_dir)
            return
        try:
            self.repo = Repo(root)
        except InvalidGitRepositoryError:
            self.repo = Repo.init(root, initial_branch="main")

    def _actor(self) -> Actor:
        reader = self.repo.config_reader()
        try:
            return Actor(reader.get_value("user", "name"), reader.get_value("user", "email"))
        except Exception:  # noqa: BLE001 - no git identity configured
            return STUDIO_ACTOR

    def has_changes(self) -> bool:
        return self.repo.is_dirty(untracked_files=True) or not self.repo.head.is_valid()

    def save_checkpoint(self, message: str | None = None) -> str | None:
        """Commit everything. Returns the new sha, or None when nothing changed."""
        if not self.has_changes():
            return None
        self.repo.git.add(A=True)
        actor = self._actor()
        text = message or f"Checkpoint {datetime.now():%Y-%m-%d %H:%M:%S}"
        commit = self.repo.index.commit(text, author=actor, committer=actor)
        return commit.hexsha

    def mark_working(self) -> str:
        sha = self.save_checkpoint("Working build") or self.repo.head.commit.hexsha
        self.repo.create_tag(WORKING_TAG, ref=sha, force=True)
        return sha

    def revert_to_last_checkpoint(self) -> None:
        if not self.repo.head.is_valid():
            raise RuntimeError("There is no checkpoint yet")
        self.repo.git.reset("--hard", "HEAD")
        self.repo.git.clean("-fd")

    def revert_to_last_working(self) -> str:
        if WORKING_TAG not in [t.name for t in self.repo.tags]:
            raise RuntimeError("No build has been marked as working yet")
        sha = self.repo.tags[WORKING_TAG].commit.hexsha
        self.save_checkpoint("Auto-checkpoint before reverting to working build")
        self.repo.git.read_tree("-u", "--reset", sha)
        self.repo.git.clean("-fd")
        if self.repo.is_dirty(untracked_files=True):
            actor = self._actor()
            self.repo.index.commit(f"Revert to working build {sha[:8]}", author=actor, committer=actor)
        return sha

    def history(self, limit: int = 30) -> list[Checkpoint]:
        if not self.repo.head.is_valid():
            return []
        working = self.repo.tags[WORKING_TAG].commit.hexsha if WORKING_TAG in [t.name for t in self.repo.tags] else None
        return [
            Checkpoint(c.hexsha, c.summary, c.committed_datetime, c.hexsha == working)
            for c in self.repo.iter_commits(max_count=limit)
        ]
