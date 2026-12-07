"""Health check: is the mod light on the game, and does it get along with popular mods?"""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QTabWidget, QVBoxLayout, QWidget,
)

from modstudio.core import health_check, mod_sources
from modstudio.core.elements import ElementError
from modstudio.core.loadout import Loadout
from modstudio.core.rcon import RconClient
from modstudio.ui import theme
from modstudio.ui.background import run_in_background
from modstudio.ui.widgets import button, label

LEVEL_COLORS = {"good": "ACCENT", "tip": "ACCENT_2", "warn": "AMBER"}
LEVEL_MARKS = {"good": "✓", "tip": "i", "warn": "!"}


class _CheckRow(QFrame):
    def __init__(self, check: health_check.Check, on_open=None):
        super().__init__()
        self.setObjectName("card")
        color = getattr(theme, LEVEL_COLORS[check.level])
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 10, 12, 10)
        mark = QLabel(LEVEL_MARKS[check.level])
        mark.setFixedSize(26, 26)
        mark.setStyleSheet(f"background: {theme.alpha(color, 0.2)}; color: {color}; border-radius: 13px;"
                           " font-weight: 800; qproperty-alignment: AlignCenter;")
        row.addWidget(mark)
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(label(check.title, "h3", wrap=True))
        text.addWidget(label(check.detail, "muted", wrap=True))
        row.addLayout(text, 1)
        if check.element and on_open:
            row.addWidget(button("Open", lambda: on_open(check.element), "ghost"))


def _scroll(widget: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    area.setWidget(widget)
    return area


class HealthDialog(QDialog):
    def __init__(self, window, parent: QWidget | None = None):
        super().__init__(parent or window)
        self.window_ = window
        self.workspace = window.workspace
        self.settings = window.settings
        self.setWindowTitle("Health check")
        self.resize(820, 680)
        store = self.workspace.element_store
        try:
            self.elements = store.load_all()
        except ElementError:
            self.elements = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        layout.addWidget(label("Health check", "h2"))
        layout.addWidget(label("Is your mod light on the game, and does it play well with the mods most players "
                               "have?", "muted", wrap=True))
        tabs = QTabWidget()
        tabs.addTab(self._performance_tab(), "Speed")
        tabs.addTab(self._compat_tab(), "Works with other mods")
        layout.addWidget(tabs, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Close", self.accept, "ghost"))
        layout.addLayout(row)

    def _open_element(self, name: str) -> None:
        self.accept()
        self.window_.crash_action(f"element:{name}")

    # ------------------------------------------------------------------ speed
    def _performance_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(8)
        for check in health_check.performance_checks(self.workspace.element_store, self.elements):
            layout.addWidget(_CheckRow(check, self._open_element))
        layout.addSpacing(8)
        layout.addWidget(label("Measure a running game", "h3"))
        layout.addWidget(label("Press Play on the Test page, walk around for a bit, then measure. The server "
                               "has 50 ms for each tick (20 a second); less is better.", "muted", wrap=True))
        self.measure_btn = button("Measure for 10 seconds", self.measure, "primary", "play")
        self.measure_result = QVBoxLayout()
        layout.addWidget(self.measure_btn)
        layout.addLayout(self.measure_result)
        layout.addStretch(1)
        return _scroll(page)

    def _rcon(self, command: str) -> str:
        with RconClient("127.0.0.1", self.settings.rcon_port, self.settings.rcon_password, timeout=5) as rcon:
            return rcon.command(command)

    def measure(self) -> None:
        from modstudio.core.launcher import SERVER

        if not self.window_.processes.is_running(SERVER.key):
            self._show_measure(health_check.Check("tip", "Start the test world first",
                                                  "Press Play on the Test page, then measure."))
            return
        start, finish = health_check.measure_commands(self.workspace.project.mc_version)
        try:
            if start != finish:
                self._rcon(start)
        except Exception as exc:  # noqa: BLE001
            self._show_measure(health_check.Check("tip", "The test world is still starting", str(exc)))
            return
        self.measure_btn.setEnabled(False)
        self.measure_btn.setText("Measuring…")
        QTimer.singleShot(10_000, lambda: self._finish_measure(finish))

    def _finish_measure(self, command: str) -> None:
        self.measure_btn.setEnabled(True)
        self.measure_btn.setText("Measure again")
        try:
            reply = self._rcon(command)
        except Exception as exc:  # noqa: BLE001
            self._show_measure(health_check.Check("tip", "Could not reach the test world", str(exc)))
            return
        report = health_check.parse_tick_report(reply)
        self._show_measure(report.verdict if report else health_check.Check(
            "tip", "Could not read the timing", reply.strip()[:300] or "The server gave no answer."))

    def _show_measure(self, check: health_check.Check) -> None:
        while self.measure_result.count():
            widget = self.measure_result.takeAt(0).widget()
            if widget:
                widget.deleteLater()
        self.measure_result.addWidget(_CheckRow(check))

    # ------------------------------------------------------------ compatibility
    def _compat_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(8)
        p = self.workspace.project
        for check in health_check.compat_checks(p, self.workspace.element_store, self.elements, self.workspace.root):
            layout.addWidget(_CheckRow(check, self._open_element))
        if not p.description.strip():
            row = QHBoxLayout()
            self.description = QLineEdit()
            self.description.setPlaceholderText("What does your mod add? One sentence.")
            row.addWidget(self.description, 1)
            row.addWidget(button("Save description", self._save_description))
            layout.addLayout(row)

        layout.addSpacing(8)
        layout.addWidget(label("Test with popular mods", "h3"))
        layout.addWidget(label(f"Pick mods to add to your test world. The studio downloads the right build for "
                               f"Minecraft {p.mc_version} from Modrinth. Then press Play, try your things, and "
                               "come back to look for problems.", "muted", wrap=True))
        self.mod_boxes: dict[str, QCheckBox] = {}
        self.mod_notes: dict[str, QLabel] = {}
        loadout = Loadout(self.workspace.root)
        for mod in health_check.popular_for(p.loader):
            row = QHBoxLayout()
            box = QCheckBox(mod.title)
            box.setChecked(mod.slug in ("jei", "jade", "sodium") and not loadout.has_project(mod.slug))
            note = label(mod.why + ("  (players only)" if mod.side == "client" else ""), "faint", wrap=True)
            self.mod_boxes[mod.slug], self.mod_notes[mod.slug] = box, note
            row.addWidget(box)
            row.addWidget(note, 1)
            layout.addLayout(row)
        buttons = QHBoxLayout()
        self.add_btn = button("Add to my test world", self.add_mods, "primary", "plus")
        buttons.addWidget(self.add_btn)
        buttons.addWidget(button("Look for problems in the game log", self.scan_logs))
        buttons.addWidget(button("Remove these test mods", self.remove_mods, "ghost"))
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self.compat_status = label("", "muted", wrap=True)
        layout.addWidget(self.compat_status)
        self.compat_results = QVBoxLayout()
        layout.addLayout(self.compat_results)
        layout.addStretch(1)
        return _scroll(page)

    def _save_description(self) -> None:
        text = self.description.text().strip()
        if text:
            self.workspace.project.description = text
            self.workspace.save()
            self.window_.regenerate(quiet=True)
            self.description.setEnabled(False)
            self.compat_status.setText("Description saved.")

    def _selected(self) -> list[str]:
        return [slug for slug, box in self.mod_boxes.items() if box.isChecked()]

    def add_mods(self) -> None:
        slugs = self._selected()
        if not slugs:
            self.compat_status.setText("Tick at least one mod first.")
            return
        p = self.workspace.project
        loadout = Loadout(self.workspace.root)
        skip = set(mod_sources.MODRINTH_BUILTIN.get(p.loader, set()))
        skip |= {e.project_id for e in loadout.entries.values() if e.project_id}
        self.add_btn.setEnabled(False)
        self.compat_status.setText("Downloading…")

        def work():
            source = mod_sources.Modrinth()
            added, missing = [], []
            for slug in slugs:
                try:
                    project_id = source._get(f"/project/{slug}")["id"]
                    files = mod_sources.resolve_with_dependencies(source, project_id, p.mc_version, p.loader,
                                                                  skip=skip)
                except mod_sources.ModSourceError:
                    missing.append(slug)
                    continue
                for file in files:
                    added.append((file, mod_sources.download(file, self.workspace.root / "mods")))
                    skip.add(file.project_id)
            return added, missing

        run_in_background(work, self._added, self._failed)

    def _added(self, result) -> None:
        added, missing = result
        loadout = Loadout(self.workspace.root)
        for file, path in added:
            loadout.add_jar(path, title=file.title, version=file.version, source=file.source,
                            project_id=file.project_id, client_side=file.client_side, server_side=file.server_side)
        self.add_btn.setEnabled(True)
        titles = {m.slug: m.title for m in health_check.POPULAR_MODS}
        parts = []
        if added:
            parts.append("Added " + ", ".join(f.title for f, _ in added) + ". Press Play to try them.")
        if missing:
            parts.append("Not out yet for this Minecraft version: " + ", ".join(titles.get(s, s) for s in missing)
                         + ".")
        self.compat_status.setText(" ".join(parts) or "Already in your test world.")

    def _failed(self, exc: Exception) -> None:
        self.add_btn.setEnabled(True)
        self.compat_status.setText(f"Could not download: {exc}")

    def scan_logs(self) -> None:
        while self.compat_results.count():
            widget = self.compat_results.takeAt(0).widget()
            if widget:
                widget.deleteLater()
        ids = [self.workspace.project.mod_id] + [s for s in self.mod_boxes] + [s.replace("-", "")
                                                                                for s in self.mod_boxes]
        found = []
        for key in ("client1", "client2", "server"):
            found += [f"{key}: {line}" for line in health_check.log_problems(self.window_.consoles.text(key), ids)]
        if found:
            self.compat_results.addWidget(_CheckRow(health_check.Check(
                "warn", f"{len(found)} error line(s) mention your mod or the test mods",
                "\n".join(found[:12]) + "\n\nUse Explain a crash on the Test page for help with them.")))
        else:
            self.compat_results.addWidget(_CheckRow(health_check.Check(
                "good", "No errors found in the game logs",
                "Nothing in the open game windows' logs mentions your mod or the test mods. Run the game with "
                "them first if you have not.")))

    def remove_mods(self) -> None:
        slugs = self._selected()
        if not slugs:
            self.compat_status.setText("Tick the mods to remove first.")
            return

        def work():
            source = mod_sources.Modrinth()
            ids = set()
            for slug in slugs:
                try:
                    ids.add(source._get(f"/project/{slug}")["id"])
                except mod_sources.ModSourceError:
                    pass
            return ids

        def done(ids: set) -> None:
            loadout = Loadout(self.workspace.root)
            removed = []
            for entry in list(loadout.entries.values()):
                if entry.project_id in ids:
                    loadout.remove(entry.filename)
                    removed.append(entry.title)
            self.compat_status.setText(("Removed " + ", ".join(removed) + ". Their helper mods stay; remove them "
                                        "in the Mods tab if you like.") if removed else
                                       "None of the ticked mods are in your test world.")

        run_in_background(work, done, self._failed)
