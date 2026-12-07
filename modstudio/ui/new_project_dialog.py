"""New mod wizard: name it, pick the Minecraft version and loader, choose where to save. Then it builds the
project (looking up versions online when needed) while showing what it is doing."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout,
    QLineEdit, QProgressBar, QVBoxLayout, QWidget,
)

from modstudio.core import gradle_wrapper, version_resolver, versions
from modstudio.core.settings import Settings
from modstudio.core.workspace import Project, Workspace
from modstudio.ui import icons, theme, widgets
from modstudio.ui.background import run_in_background
from modstudio.ui.widgets import AnimatedStack, Card, Chip, IconBadge, button, label

LOADER_INFO = {
    "fabric": ("Fabric", "Light and quick to update. The most popular choice for new versions.", "#dbb582"),
    "neoforge": ("NeoForge", "Made for big mods with lots of features. Popular for 1.21.", "#f48a3c"),
    "forge": ("Forge", "The classic loader. Most older modpacks (like 1.20.1) use it.", "#7c8ff5"),
    "quilt": ("Quilt", "A Fabric-compatible loader. Runs Fabric mods too.", "#b57cf5"),
}
POPULAR = [("Newest", None), ("1.21.1", "1.21.1"), ("1.20.1", "1.20.1")]


def suggest_mod_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    if slug and not slug[0].isalpha():
        slug = "mod_" + slug
    return slug[:64]


class LoaderCard(Card):
    """A selectable card for one mod loader."""

    picked = Signal(str)

    def __init__(self, loader: str, parent: QWidget | None = None):
        super().__init__(parent, clickable=True)
        name, text, color = LOADER_INFO[loader]
        self.loader = loader
        self.color = color
        self.set_accent(color)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(12)
        layout.addWidget(IconBadge("cube", color, 38))
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(label(name, "h3"))
        words.addWidget(label(text, "muted", wrap=True))
        layout.addLayout(words, 1)
        self.tick = widgets.QLabel()
        self.tick.setFixedSize(22, 22)
        layout.addWidget(self.tick)
        self.clicked.connect(lambda: self.picked.emit(self.loader))
        self.set_selected(False)

    def set_selected(self, on: bool) -> None:
        self.selected = on
        self.tick.setPixmap(icons.pixmap("check", self.color, 22) if on else widgets.QPixmap())
        border = self.color if on else theme.BORDER
        bg = theme.alpha(self.color, 0.10) if on else theme.SURFACE
        self.setStyleSheet(f"QFrame#card {{ border: 1.5px solid {border}; background: {bg}; }}")

    def _apply_hover(self, value) -> None:  # keep the selected look while hovering
        super()._apply_hover(value)
        if getattr(self, "selected", False):
            self.setStyleSheet(f"QFrame#card {{ border: 1.5px solid {self.color};"
                               f" background: {theme.alpha(self.color, 0.14)}; }}")


class _Progress(QObject):
    step = Signal(str)


class NewProjectDialog(QDialog):
    def __init__(self, settings: Settings, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Create a new mod")
        self.setMinimumSize(760, 600)
        self.settings = settings
        self.created_root: Path | None = None
        self._mod_id_edited = False
        self._loader = ""

        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 22, 28, 20)
        outer.setSpacing(14)
        # step dots
        self.steps_row = QHBoxLayout()
        self.step_labels = []
        for i, text in enumerate(("Name", "Version", "Save")):
            dot = label(f"{i + 1}  {text}")
            self.step_labels.append(dot)
            self.steps_row.addWidget(dot)
            if i < 2:
                line = QFrame()
                line.setObjectName("divider")
                line.setFixedWidth(40)
                self.steps_row.addWidget(line)
        self.steps_row.addStretch(1)
        outer.addLayout(self.steps_row)

        self.stack = AnimatedStack()
        self.stack.addWidget(self._page_name())
        self.stack.addWidget(self._page_version())
        self.stack.addWidget(self._page_save())
        self.stack.addWidget(self._page_working())
        outer.addWidget(self.stack, 1)

        nav = QHBoxLayout()
        self.btn_back = button("Back", self._back, "ghost", "back")
        self.btn_next = button("Next", self._next, "primary")
        self.btn_cancel = button("Cancel", self.reject, "ghost")
        nav.addWidget(self.btn_cancel)
        nav.addStretch(1)
        nav.addWidget(self.btn_back)
        nav.addWidget(self.btn_next)
        outer.addLayout(nav)
        self._load_versions()
        self._update_nav()
        # Fetch the newest Minecraft version list in the background (works offline too).
        run_in_background(version_resolver.fetch_releases, lambda _r: self._load_versions(), lambda _e: None)

    # ------------------------------------------------------------- pages
    def _page_name(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(label("What is your mod called?", "h1"))
        layout.addWidget(label("You can change this later.", "muted"))
        self.name = QLineEdit("My First Mod")
        self.name.setStyleSheet("font-size: 15pt; padding: 12px 14px;")
        self.name.textEdited.connect(self._name_changed)
        layout.addWidget(self.name)
        self.description = QLineEdit()
        self.description.setPlaceholderText("What does it add? (optional)")
        layout.addWidget(self.description)
        self.author = QLineEdit()
        self.author.setPlaceholderText("Your name (optional)")
        layout.addWidget(self.author)
        self.btn_advanced = button("Show advanced details", self._toggle_advanced, "link")
        layout.addWidget(self.btn_advanced, 0, Qt.AlignLeft)
        self.advanced = QFrame()
        form = QFormLayout(self.advanced)
        form.setContentsMargins(0, 0, 0, 0)
        self.mod_id = QLineEdit(suggest_mod_id(self.name.text()))
        self.mod_id.textEdited.connect(lambda _t: setattr(self, "_mod_id_edited", True))
        self.package = QLineEdit("com.example." + self.mod_id.text())
        self.version = QLineEdit("0.1.0")
        form.addRow("Mod ID (used inside the game)", self.mod_id)
        form.addRow("Java package", self.package)
        form.addRow("Mod version", self.version)
        self.advanced.hide()
        layout.addWidget(self.advanced)
        layout.addStretch(1)
        return page

    def _page_version(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(label("Which Minecraft version?", "h1"))
        layout.addWidget(label("Pick the version you (and your friends) play. Mods only work on the version they "
                               "were made for.", "muted", wrap=True))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.version_chips = QButtonGroup(self)
        self.version_chips.setExclusive(True)
        for i, (text, _v) in enumerate(POPULAR):
            chip = button(text, None, "chip")
            chip.setCheckable(True)
            self.version_chips.addButton(chip, i)
            row.addWidget(chip)
        self.version_chips.idClicked.connect(self._popular_clicked)
        row.addSpacing(10)
        row.addWidget(label("or", "muted"))
        self.mc_version = QComboBox()
        self.mc_version.setMinimumWidth(150)
        self.mc_version.setMaxVisibleItems(16)
        self.mc_version.currentTextChanged.connect(self._mc_changed)
        row.addWidget(self.mc_version)
        row.addStretch(1)
        layout.addLayout(row)
        self.version_note = QFrame()
        self.version_note.setObjectName("warn")
        note_layout = QHBoxLayout(self.version_note)
        note_layout.setContentsMargins(12, 8, 12, 8)
        note_layout.addWidget(IconBadge("warning", theme.AMBER, 26))
        self.version_note_text = label("", wrap=True)
        note_layout.addWidget(self.version_note_text, 1)
        self.version_note.hide()
        layout.addWidget(self.version_note)
        layout.addSpacing(6)
        layout.addWidget(label("Which mod loader?", "h2"))
        layout.addWidget(label("The loader is what runs mods inside Minecraft. Players need the same one.",
                               "muted", wrap=True))
        self.loader_grid = QGridLayout()
        self.loader_grid.setSpacing(10)
        self.loader_cards: dict[str, LoaderCard] = {}
        for i, loader in enumerate(versions.LOADERS):
            card = LoaderCard(loader)
            card.picked.connect(self._pick_loader)
            self.loader_cards[loader] = card
            self.loader_grid.addWidget(card, i // 2, i % 2)
        layout.addLayout(self.loader_grid)
        self.java_label = label("", "faint")
        layout.addWidget(self.java_label)
        layout.addStretch(1)
        return page

    def _page_save(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(label("Where should it be saved?", "h1"))
        row = QHBoxLayout()
        self.location = QLineEdit(self.settings.default_workspace_root)
        row.addWidget(self.location, 1)
        row.addWidget(button("Browse…", self._browse, "", "folder"))
        layout.addLayout(row)
        self.where = label("", "faint")
        layout.addWidget(self.where)
        self.location.textChanged.connect(lambda _t: self._update_where())
        layout.addSpacing(8)
        eula_card = Card(flat=True)
        eula_layout = QVBoxLayout(eula_card)
        eula_layout.setContentsMargins(16, 14, 16, 14)
        self.eula = QCheckBox("I accept the Minecraft EULA")
        self.eula.setChecked(True)
        eula_layout.addWidget(self.eula)
        eula_layout.addWidget(label("The test server is Mojang's own Minecraft server, and it only starts once you "
                                    "accept Mojang's rules (aka.ms/MinecraftEULA).", "faint", wrap=True))
        layout.addWidget(eula_card)
        layout.addSpacing(8)
        layout.addWidget(label("Summary", "h3"))
        self.summary = QHBoxLayout()
        self.summary.setSpacing(6)
        layout.addLayout(self.summary)
        layout.addStretch(1)
        return page

    def _page_working(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 40, 0, 0)
        layout.setSpacing(14)
        layout.addWidget(IconBadge("sparkle", theme.ACCENT, 72), 0, Qt.AlignHCenter)
        self.working_title = label("Creating your mod…", "h1")
        self.working_title.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.working_title)
        self.working_text = label("", "muted", wrap=True)
        self.working_text.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.working_text)
        self.working_bar = QProgressBar()
        self.working_bar.setRange(0, 0)
        self.working_bar.setMaximumWidth(420)
        layout.addWidget(self.working_bar, 0, Qt.AlignHCenter)
        layout.addStretch(1)
        return page

    # ----------------------------------------------------------- behaviour
    def _toggle_advanced(self) -> None:
        show = not self.advanced.isVisible()
        self.advanced.setVisible(show)
        self.btn_advanced.setText("Hide advanced details" if show else "Show advanced details")

    def _name_changed(self, text: str) -> None:
        if not self._mod_id_edited:
            mod_id = suggest_mod_id(text)
            self.mod_id.setText(mod_id)
            self.package.setText("com.example." + mod_id)

    def _load_versions(self) -> None:
        current = self.mc_version.currentText()
        names = versions.minecraft_versions()
        self.mc_version.blockSignals(True)
        self.mc_version.clear()
        for name in names:
            self.mc_version.addItem(name + ("  (new)" if versions.is_newer_than_tested(name) else ""), name)
        index = self.mc_version.findData(current) if current else -1
        if index < 0:
            index = self.mc_version.findData(versions.NEWEST_TESTED)
        self.mc_version.setCurrentIndex(max(0, index))
        self.mc_version.blockSignals(False)
        self._mc_changed()

    def selected_mc(self) -> str:
        return self.mc_version.currentData() or self.mc_version.currentText()

    def _popular_clicked(self, index: int) -> None:
        target = POPULAR[index][1] or versions.NEWEST_TESTED
        self.mc_version.setCurrentIndex(max(0, self.mc_version.findData(target)))

    def _mc_changed(self, *_args) -> None:
        mc = self.selected_mc()
        if not mc:
            return
        for i, (_t, v) in enumerate(POPULAR):
            self.version_chips.button(i).setChecked((v or versions.NEWEST_TESTED) == mc)
        available = versions.loaders_for(mc)
        for loader, card in self.loader_cards.items():
            card.setVisible(loader in available)
        if self._loader not in available:
            self._pick_loader(available[0] if available else "")
        newer = versions.is_newer_than_tested(mc)
        self.version_note.setVisible(newer)
        if newer:
            self.version_note_text.setText(
                f"Minecraft {mc} is newer than the versions the studio has been tested with "
                f"({versions.NEWEST_TESTED}). It may need fixes; {versions.NEWEST_TESTED} is the safe choice.")
        self.java_label.setText(f"Uses Java {versions.required_java(mc)}. The studio downloads it for you if needed.")

    def _pick_loader(self, loader: str) -> None:
        self._loader = loader
        for key, card in self.loader_cards.items():
            card.set_selected(key == loader)

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose where to save your mods", self.location.text())
        if folder:
            self.location.setText(folder)

    def _update_where(self) -> None:
        self.where.setText(f"Your mod's folder: {self.target_dir()}")

    def _update_summary(self) -> None:
        while self.summary.count():
            item = self.summary.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        mc = self.selected_mc()
        name, _text, color = LOADER_INFO.get(self._loader, ("?", "", theme.PURPLE))
        for chip in (Chip(self.name.text().strip() or "?", theme.PINK), Chip(f"Minecraft {mc}", theme.ACCENT),
                     Chip(name, color), Chip(f"Java {versions.required_java(mc)}", theme.AMBER)):
            self.summary.addWidget(chip)
        self.summary.addStretch(1)
        self._update_where()

    def _update_nav(self) -> None:
        index = self.stack.currentIndex()
        for i, dot in enumerate(self.step_labels):
            color = theme.ACCENT if i == index else (theme.TEXT if i < index else theme.FAINT)
            dot.setStyleSheet(f"color: {color}; font-weight: 700;")
        self.btn_back.setVisible(0 < index < 3)
        self.btn_next.setVisible(index < 3)
        self.btn_cancel.setVisible(index < 3)
        self.btn_next.setText("Create my mod" if index == 2 else "Next")
        self.btn_next.setIcon(icons.icon("sparkle" if index == 2 else "next", theme.PRIMARY_TEXT, 18))

    def _back(self) -> None:
        self.stack.slide_to(max(0, self.stack.currentIndex() - 1))
        self._update_nav()

    def _next(self) -> None:
        index = self.stack.currentIndex()
        if index == 0:
            problems = [p for p in self.project().validate() if "Display name" in p or "Mod ID" in p
                        or "Package" in p]
            if problems:
                widgets.Toast.show_message(self, problems[0], "warning")
                return
        if index == 1 and not self._loader:
            widgets.Toast.show_message(self, "Pick a mod loader first.", "warning")
            return
        if index == 2:
            self._create()
            return
        self.stack.slide_to(index + 1)
        if index + 1 == 2:
            self._update_summary()
        self._update_nav()

    # ------------------------------------------------------------ creating
    def _create(self) -> None:
        target = self.target_dir()
        if target.exists() and any(target.iterdir()):
            widgets.Toast.show_message(self, f"{target} already has files in it. Pick another name or folder.",
                                       "warning", 4500)
            return
        project = self.project()
        accept_eula = self.eula.isChecked()
        settings = self.settings
        self.stack.slide_to(3)
        self._update_nav()
        progress = _Progress()
        progress.step.connect(self.working_text.setText)

        def work() -> Path:
            progress.step.emit("Looking up the newest loader versions…")
            errors = version_resolver.ensure_versions(project.mc_version, project.loader)
            if errors:
                raise RuntimeError("Could not look up versions online: " + "; ".join(errors.values()))
            progress.step.emit("Writing your mod's files…")
            existed = target.exists()
            try:
                workspace = Workspace.create(target, project, settings, accept_eula=accept_eula,
                                             install_wrapper=False)
                progress.step.emit("Getting Gradle (the tool that builds mods)…")
                gradle = versions.get_loader_versions(project.mc_version, project.loader).gradle
                gradle_wrapper.install_wrapper(workspace.root, gradle)
            except Exception:
                if not existed:  # leave nothing half made behind, so trying again works
                    shutil.rmtree(target, ignore_errors=True)
                raise
            return workspace.root

        def done(root: Path) -> None:
            self.created_root = root
            self.accept()

        def failed(exc: Exception) -> None:
            self.working_title.setText("That didn't work")
            self.working_text.setText(str(exc))
            self.working_bar.setRange(0, 1)
            self.working_bar.setValue(0)
            self.btn_back.show()
            self.btn_cancel.show()
            self.btn_back.clicked.disconnect()
            self.btn_back.clicked.connect(self._retry_from_failure)

        run_in_background(work, done, failed)

    def _retry_from_failure(self) -> None:
        self.btn_back.clicked.disconnect()
        self.btn_back.clicked.connect(self._back)
        self.working_title.setText("Creating your mod…")
        self.working_bar.setRange(0, 0)
        self.stack.slide_to(2)
        self._update_nav()

    # ------------------------------------------------------------- results
    def project(self) -> Project:
        author = self.author.text().strip()
        return Project(
            mod_id=self.mod_id.text().strip(),
            name=self.name.text().strip(),
            package=self.package.text().strip(),
            mc_version=self.selected_mc(),
            loader=self._loader or "fabric",
            version=self.version.text().strip() or "0.1.0",
            authors=[author] if author else [],
            description=self.description.text().strip(),
        )

    def target_dir(self) -> Path:
        return Path(self.location.text()).expanduser() / self.mod_id.text().strip()

    def accept_eula(self) -> bool:
        return self.eula.isChecked()
