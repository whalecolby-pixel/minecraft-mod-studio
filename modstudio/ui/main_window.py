"""Main window: a navigation rail on the left and four pages (Home, My Mod, Test, Share).

The window owns the open project and everything that runs: builds, the two test clients, the
test server, hot reload and hot swap, server commands and save points (Git checkpoints).
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QFileSystemWatcher, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QHBoxLayout, QInputDialog, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QWidget,
)

from modstudio import __version__
from modstudio.core import bbmodel, gradle_wrapper, imported_content, importer, jdk, jdwp, launcher
from modstudio.core.elements import Element, ElementError
from modstudio.core.git_snapshots import Snapshots
from modstudio.core.launcher import CLIENT1, CLIENT2, GAME_INSTANCES, INSTANCES, SERVER
from modstudio.core.loadout import Loadout
from modstudio.core.rcon import RconClient
from modstudio.core.settings import Settings
from modstudio.core.versions import features, gradle_java, required_java
from modstudio.core.workspace import PROJECT_FILE, Workspace, unsupported_kinds
from modstudio.ui import theme, widgets
from modstudio.ui.add_dialog import AddDialog
from modstudio.ui.ai_dialogs import ConnectAiDialog, CrashDialog
from modstudio.ui.background import run_in_background
from modstudio.ui.data_dialogs import RecipeDialog, SoundDialog
from modstudio.ui.code_editor import CodePage
from modstudio.ui.designer_dialogs import (
    BlockEntityDialog, CodeEntryDialog, MixinDialog, OreDialog, PacketDialog,
)
from modstudio.ui.element_dialog import ElementDialog
from modstudio.ui.config_dialog import ConfigDialog
from modstudio.ui.event_editor import EventEditor
from modstudio.ui.import_dialog import ImportDialog
from modstudio.ui.imported_dialog import ImportedThingDialog
from modstudio.ui.java_setup import ensure_java
from modstudio.ui.mods_dialog import ModsDialog
from modstudio.ui.new_project_dialog import NewProjectDialog
from modstudio.ui.pages import KINDS, ContentPage, HomePage, PlayPage, SharePage
from modstudio.ui.process_manager import ProcessManager
from modstudio.ui.release_dialog import ReleaseDialog
from modstudio.ui.screen_designer import ScreenDesigner
from modstudio.ui.settings_dialog import SettingsDialog
from modstudio.ui.widgets import AnimatedStack, NavRail, Toast

QUICK_COMMANDS = [
    ("Daytime", ["time set day", "gamerule doDaylightCycle false", "weather clear", "gamerule doWeatherCycle false"]),
    ("Creative", ["gamemode creative @a"]),
    ("Survival", ["gamemode survival @a"]),
    ("Reload data", ["reload"]),
]
HOME, CONTENT, CODE, PLAY, SHARE = range(5)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"Minecraft Mod Studio {__version__}")
        self.resize(1320, 860)
        self.setMinimumSize(1080, 700)
        self.settings = Settings.load()
        self.workspace: Workspace | None = None
        self.snapshots: Snapshots | None = None
        self.processes = ProcessManager(self)
        self._after_build: Callable[[int], None] | None = None
        self._pair_pending = False
        self._play_pending = False
        self._last_swap = 0.0
        self._jbr_cache: dict[str, bool] = {}
        self._built_once = False
        self.tutorial_flags: set[str] = set()  # things done, for tutorial steps ("gave", "released")

        self._build_ui()
        self.processes.output.connect(self._on_output)
        self.processes.started.connect(lambda key: self._set_running(key, "starting" if key != "build" else "running"))
        self.processes.finished.connect(self._on_finished)

        # Re-imports Blockbench models when they are saved.
        self.model_watcher = QFileSystemWatcher(self)
        self.model_watcher.fileChanged.connect(self._model_file_changed)
        self._changed_models: set[str] = set()
        self._model_timer = QTimer(self)
        self._model_timer.setSingleShot(True)
        self._model_timer.setInterval(600)
        self._model_timer.timeout.connect(self._reimport_models)

        # Live refresh: another program (Claude through the connector, an editor, git) may change the
        # project's files; look every couple of seconds and reload what changed.
        self._disk_stamp: tuple | None = None
        self._disk_timer = QTimer(self)
        self._disk_timer.setInterval(2000)
        self._disk_timer.timeout.connect(self._check_disk)
        self._disk_timer.start()

        self._refresh_home()
        self._update_enabled()
        if self.settings.recent_projects:
            recent = Path(self.settings.recent_projects[0])
            if (recent / PROJECT_FILE).exists():
                self.open_workspace(recent, go_to=None)

    # ===================================================================== UI
    def _build_ui(self) -> None:
        self.rail = NavRail()
        self.nav_home = self.rail.add("home", "Home")
        self.nav_content = self.rail.add("cube", "My Mod")
        self.nav_code = self.rail.add("code", "Code")
        self.nav_play = self.rail.add("play", "Test")
        self.nav_share = self.rail.add("rocket", "Share")
        self.nav_settings = self.rail.add("gear", "Settings", bottom=True)
        self.nav_help = self.rail.add("help", "Help", bottom=True)
        self.rail.changed.connect(self._nav_changed)

        self.home = HomePage()
        self.home.new_project.connect(self.new_project)
        self.home.open_project.connect(self.open_project_dialog)
        self.home.import_project.connect(self.import_project)
        self.home.restore_project.connect(self.restore_project)
        self.home.open_recent.connect(lambda path: self.open_workspace(Path(path)))

        self.content = ContentPage()
        self.content.add_clicked.connect(self.add_dialog)
        self.content.empty_button.clicked.connect(self._empty_clicked)
        self.elements_list = self.content.elements_list
        self.elements_list.itemDoubleClicked.connect(lambda _item: self.edit_element())
        self.elements_list.currentItemChanged.connect(lambda *_: self._update_enabled())
        self.elements_list.customContextMenuRequested.connect(self._element_menu)
        self.btn_give = self.content.btn_give
        self.btn_edit_element = self.content.btn_edit_element
        self.btn_delete_element = self.content.btn_delete_element
        self.btn_add = self.content.btn_add
        self.btn_give.clicked.connect(self.give_element)
        self.btn_view_3d = self.content.btn_view_3d
        self.btn_view_3d.clicked.connect(self.view_3d)
        self.btn_edit_element.clicked.connect(self.edit_element)
        self.btn_delete_element.clicked.connect(self.delete_element)
        self.project_label = self.content.title
        more = QMenu(self)
        more.addAction("Open the mod's folder", self.open_folder)
        more.addAction("Rebuild project files", lambda: self.regenerate(quiet=False))
        more.addAction("Translations…", self.open_translations)
        more.addAction("Health check…", self.open_health_check)
        more.addAction("Back up to GitHub…", self.open_backup)
        more.addAction("Port to another version…", self.open_port)
        more.addSeparator()
        more.addAction("Connect an AI helper…", self.open_connect_ai)
        self.content.btn_more.setMenu(more)

        self.code = CodePage()
        self.code.saved.connect(self._code_saved)

        self.play = PlayPage()
        self.consoles = self.play.consoles
        self.btn_build = self.play.card_build.start
        self.btn_client1 = self.play.card_client1.start
        self.btn_client2 = self.play.card_client2.start
        self.btn_server = self.play.card_server.start
        self.btn_play = self.play.btn_play
        self.btn_pair = self.play.btn_pair
        self.btn_stop = self.play.btn_stop
        self.btn_reload = self.play.btn_reload
        self.btn_swap = self.play.btn_swap
        self.btn_crash = self.play.btn_crash
        self.btn_checkpoint = self.play.btn_checkpoint
        self.btn_mark = self.play.btn_mark
        self.btn_revert = self.play.btn_revert
        self.btn_revert_working = self.play.btn_revert_working
        self.command_input = self.play.command_input
        self.history = self.play.history
        self.btn_build.clicked.connect(lambda: self.run_build(["build"]))
        self.btn_client1.clicked.connect(lambda: self._toggle(CLIENT1))
        self.btn_client2.clicked.connect(lambda: self._toggle(CLIENT2))
        self.btn_server.clicked.connect(lambda: self._toggle(SERVER))
        self.btn_play.clicked.connect(self.play_now)
        self.btn_pair.clicked.connect(self.launch_pair)
        self.btn_stop.clicked.connect(self.processes.stop_all)
        self.btn_reload.clicked.connect(self.hot_reload_assets)
        self.btn_swap.clicked.connect(self.hot_swap)
        self.btn_crash.clicked.connect(self.explain_crash)
        self.btn_checkpoint.clicked.connect(self.save_checkpoint)
        self.btn_mark.clicked.connect(self.mark_working)
        self.btn_revert.clicked.connect(self.revert_checkpoint)
        self.btn_revert_working.clicked.connect(self.revert_working)
        self.command_input.returnPressed.connect(self._send_typed_command)
        for text, commands in QUICK_COMMANDS:
            self.play.add_quick(text, lambda c=commands: self.send_commands(c))
        self.play.finish_quick()

        self.share = SharePage()
        self.share.release.connect(self.open_release)
        self.share.open_releases.connect(self.open_releases_folder)
        self.share.mods.connect(self.open_mods)
        self.share.ai.connect(self.open_connect_ai)
        self.share.add_card("recipe", "Translations", "Give your items and blocks names in other languages, all "
                            "in one table.", theme.PINK, self.open_translations)
        self.share.add_card("rocket", "Publish", "Upload your finished jars to Modrinth and CurseForge as a new "
                            "version.", theme.ACCENT, self.open_publish)
        self.share.add_card("save", "Back up to GitHub", "Keep every save point in a private GitHub repository, "
                            "safe even if this computer is not.", theme.ACCENT_2, self.open_backup)
        self.share.add_card("check", "Health check", "Is your mod fast, and does it work with JEI, Sodium and "
                            "other popular mods?", theme.ACCENT, self.open_health_check)

        self.pages = AnimatedStack()
        for page in (self.home, self.content, self.code, self.play, self.share):
            self.pages.addWidget(page)

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.rail)
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(central)
        self.rail.select(HOME, animate=False)
        from modstudio.ui.tutorials import QuestPanel

        self.quests = QuestPanel(self)
        self.home.start_tutorial.connect(self.start_tutorial)

        for keys, slot in (("Ctrl+N", self.new_project), ("Ctrl+O", self.open_project_dialog),
                           ("Ctrl+,", self.open_settings), ("F5", self.play_now),
                           ("Ctrl+1", lambda: self.go(HOME)), ("Ctrl+2", lambda: self.go(CONTENT)),
                           ("Ctrl+3", lambda: self.go(CODE)), ("Ctrl+4", lambda: self.go(PLAY)),
                           ("Ctrl+5", lambda: self.go(SHARE))):
            QShortcut(QKeySequence(keys), self, activated=slot)

    def go(self, page: int) -> None:
        if page != HOME and not self.workspace:
            return
        self.rail.select(page)
        self.pages.slide_to(page)

    def _nav_changed(self, index: int) -> None:
        if index <= SHARE:
            self.pages.slide_to(index)
            return
        # Settings and Help open windows: keep the current page highlighted.
        self.rail.select(self.pages.currentIndex(), animate=False)
        if self.rail.buttons[index] is self.nav_settings:
            self.open_settings()
        else:
            self.show_help()

    def toast(self, text: str, kind: str = "info", ms: int = 3200, action=None) -> None:
        if self.isVisible():
            Toast.show_message(self.centralWidget(), text, kind, ms, action)

    def _update_enabled(self) -> None:
        has = self.workspace is not None
        for nav in (self.nav_content, self.nav_code, self.nav_play, self.nav_share):
            nav.setEnabled(has)
        imported = bool(has and self.workspace.project.imported)
        for widget in (self.btn_build, self.btn_client1, self.btn_client2, self.btn_server, self.btn_pair,
                       self.btn_play, self.btn_reload, self.btn_swap, self.btn_checkpoint, self.btn_mark,
                       self.btn_revert, self.btn_revert_working, self.command_input, self.btn_crash):
            widget.setEnabled(has)
        self.btn_add.setEnabled(has)
        if has and not importer.supports(self.workspace.root, "runClient2"):
            self.btn_client2.setEnabled(False)
            self.btn_pair.setEnabled(False)
            self.btn_client2.setToolTip("This imported mod's build has no second player run.")
        selected = has and self.elements_list.currentItem() is not None
        element = self._selected_element() if selected else None
        self.btn_edit_element.setEnabled(selected)
        # In an imported mod only recipes are plain files the studio can delete safely.
        self.btn_delete_element.setEnabled(selected and (not imported or element.type == "recipe"))
        self.btn_delete_element.setToolTip("Items and blocks of an imported mod are removed in its code."
                                           if imported and element and element.type != "recipe" else "")
        self.btn_give.setEnabled(bool(element) and element.type in ("item", "block", "recipe", "sound", "ore", "loot",
                                                                    "advancement", "mob", "dimension",
                                                                    "structure"))
        self.btn_view_3d.setVisible(bool(element) and element.type in ("item", "block"))
        if element:
            name = element.display_name or element.name
            self.content.selection_label.setText(f"{name}  ·  {KINDS.get(element.type, ('', element.type))[1]}")
        else:
            self.content.selection_label.setText("Double-click something to edit it." if has else "")

    # =============================================================== projects
    def _refresh_home(self) -> None:
        entries = []
        for path in self.settings.recent_projects[:9]:
            data = None
            try:
                data = json.loads((Path(path) / PROJECT_FILE).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = None
            entries.append((path, data))
        self.home.set_recent(entries)
        self.refresh_tutorials()

    def new_project(self) -> None:
        dialog = NewProjectDialog(self.settings, self)
        if dialog.exec() != QDialog.Accepted or not dialog.created_root:
            return
        Snapshots(dialog.created_root).save_checkpoint("Project created by Mod Studio")
        self.open_workspace(dialog.created_root)
        self.toast(f"{self.workspace.project.name} is ready. Add your first item!", "success")

    def import_project(self) -> None:
        dialog = ImportDialog(self.settings, self)
        if dialog.exec() != QDialog.Accepted or not dialog.imported_root:
            return
        self.open_workspace(dialog.imported_root, go_to=PLAY)
        self.toast("Imported. Your files were not changed. Press Play to test it!", "success", 4500)

    def open_project_dialog(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Open a Mod Studio project", self.settings.default_workspace_root)
        if not folder:
            return
        if not (Path(folder) / PROJECT_FILE).exists():
            answer = QMessageBox.question(
                self, "Not a Mod Studio project yet",
                f"{folder} is not a Mod Studio project. Do you want to import it as an existing mod?")
            if answer == QMessageBox.Yes:
                dialog = ImportDialog(self.settings, self, folder)
                if dialog.exec() == QDialog.Accepted and dialog.imported_root:
                    self.open_workspace(dialog.imported_root, go_to=PLAY)
            return
        self.open_workspace(Path(folder))

    def open_workspace(self, root: Path, go_to: int | None = CONTENT) -> None:
        if self.code.unsaved() and self.workspace and Path(root) != self.workspace.root:
            answer = QMessageBox.question(self, "Unsaved changes", "Save the files you changed in the code editor "
                                          "first?", QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if answer == QMessageBox.Cancel:
                return
            if answer == QMessageBox.Save:
                self.code.save_all()
        if self.processes.running_keys():
            if not self._confirm("Switch project", "Stop the running game and open another project?"):
                return
            self.processes.stop_all()
        try:
            self.workspace = Workspace.open(root)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Could not open project", str(exc))
            return
        p = self.workspace.project
        self.snapshots = Snapshots(root, separate=p.imported)
        self.processes.log_dir = root / ".modstudio" / "logs"
        self.settings.add_recent(root)
        self.settings.save()
        self._built_once = (root / "build").is_dir()
        self.content.set_project(p, required_java(p.mc_version))
        self.code.set_project(root, p.imported)
        self.setWindowTitle(f"{p.name} · Minecraft Mod Studio {__version__}")
        if p.imported:
            importer.write_support_files(root, p.run_style)  # older imports, moved folders
        self._refresh_history()
        self._refresh_elements()
        self._refresh_home()
        self._update_enabled()
        if go_to is not None:
            self.go(go_to)

    def regenerate(self, quiet: bool = False) -> bool:
        if not self.workspace:
            return False
        try:
            report = self.workspace.regenerate(self.settings)
        except ElementError as exc:
            QMessageBox.warning(self, "Cannot update the mod's files", f"Nothing was changed.\n\n{exc}")
            return False
        if not (self.workspace.root / "gradle" / "wrapper" / "gradle-wrapper.jar").exists():
            self._install_wrapper(self.workspace)
        if report.kept:
            names = sorted({p.name for p in report.kept})
            self.consoles.append("build", "[studio] Left alone because you wrote or changed them by hand (delete one "
                                          "to let the studio write it again): " + ", ".join(
                                              str(p.relative_to(self.workspace.root)) for p in report.kept) + "\n")
            if not quiet:
                self.toast(f"Kept {len(names)} file(s) you changed by hand.", "info")
        self._disk_stamp = self._disk_signature()
        if not quiet:
            self.toast(f"Project files rebuilt ({len(report.written)} updated). Your own code was kept.", "success")
        return True

    def _install_wrapper(self, workspace: Workspace) -> None:
        from modstudio.core.versions import get_loader_versions

        try:
            gradle = get_loader_versions(workspace.project.mc_version, workspace.project.loader).gradle
        except KeyError:
            gradle = "9.4.0"
        self.setCursor(Qt.WaitCursor)
        try:
            gradle_wrapper.install_wrapper(workspace.root, gradle)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Gradle", f"Could not set up Gradle {gradle}:\n{exc}\n\n"
                                "Use Rebuild project files when you are back online.")
        finally:
            self.unsetCursor()

    def open_publish(self) -> None:
        if not self.workspace:
            return
        from modstudio.ui.publish_dialog import PublishDialog

        PublishDialog(self.workspace, self.settings, self).exec()

    def open_backup(self) -> None:
        if self.workspace and self.snapshots:
            from modstudio.ui.backup_dialog import BackupDialog

            BackupDialog(self).exec()

    def restore_project(self) -> None:
        from modstudio.ui.backup_dialog import RestoreDialog

        dialog = RestoreDialog(self.settings, self)
        if dialog.exec() and dialog.restored:
            self.open_workspace(dialog.restored)

    def _auto_backup(self) -> None:
        """Push save points to GitHub in the background when the mod has auto backup on."""
        p = self.workspace.project if self.workspace else None
        if not (p and p.auto_backup and p.backup_repo and self.settings.github_token and self.snapshots):
            return
        from modstudio.core import backup

        snapshots, token, repo = self.snapshots, self.settings.github_token, p.backup_repo
        run_in_background(lambda: backup.push(snapshots, token, repo),
                          lambda _r: self.toast("Backed up to GitHub.", "success", 2200),
                          lambda exc: self.toast(f"GitHub backup failed: {exc}", "warning", 6000))

    def open_port(self) -> None:
        if not self.workspace:
            return
        if self.workspace.project.imported:
            self.toast("Imported mods keep their own build files, so the studio cannot port them yet.", "info", 4500)
            return
        from modstudio.ui.port_dialog import PortDialog

        dialog = PortDialog(self.workspace, self.settings, self)
        if dialog.exec() and dialog.ported_root:
            if self._confirm("Ported", f"The copy is ready in {dialog.ported_root}. Open it now?"):
                self.open_workspace(dialog.ported_root)

    def open_health_check(self) -> None:
        if self.workspace and not self.workspace.project.imported:
            from modstudio.ui.health_dialog import HealthDialog

            HealthDialog(self).exec()
        elif self.workspace:
            self.toast("The health check looks at things made in the studio, so it is not available for "
                       "imported mods yet.", "info", 4500)

    def open_mods(self) -> None:
        if self.workspace:
            ModsDialog(self.workspace, self.settings, self).exec()

    def open_release(self) -> None:
        if self.workspace and self.regenerate(quiet=True):
            if ReleaseDialog(self.workspace, self.settings, self).exec():
                self.tutorial_flags.add("released")

    def open_translations(self) -> None:
        from modstudio.core import translations
        from modstudio.ui.translations_dialog import TranslationsDialog

        if not self.workspace:
            return
        p = self.workspace.project
        try:
            if p.imported:
                table = translations.load_imported(self.workspace.root, p.mod_id)

                def save(t) -> None:
                    translations.save_imported(t, self.workspace.root, p.mod_id)
            else:
                table = translations.load_studio(p, self.workspace.element_store)

                def save(t) -> None:
                    translations.save_studio(t, self.workspace.element_store)
        except ElementError as exc:
            QMessageBox.warning(self, "Translations", str(exc))
            return
        if TranslationsDialog(table, save, self).exec() and (p.imported or self.regenerate(quiet=True)):
            self.toast("Translations saved. Press Reload textures & recipes to see them in a running game.",
                       "success", 4200)

    # ------------------------------------------------------------ tutorials
    def start_tutorial(self, key: str) -> None:
        self.quests.start(key)

    def refresh_tutorials(self) -> None:
        self.home.set_tutorials(self.settings.tutorials_done, self.settings.tutorial_progress)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "quests") and self.quests.isVisible():
            self.quests.place()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self.settings.tutorials_offered:
            self.settings.tutorials_offered = True
            self.settings.save()
            QTimer.singleShot(900, lambda: self.toast("New here? The tutorials on the Home page walk you through "
                                                      "your first mod, step by step.", "info", 7000))

    def open_releases_folder(self) -> None:
        if self.workspace:
            folder = self.workspace.root / "releases"
            folder.mkdir(exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def open_connect_ai(self) -> None:
        if self.workspace:
            ConnectAiDialog(self.workspace, self).exec()

    def explain_crash(self) -> None:
        if not self.workspace:
            return
        texts = {key: self.consoles.text(key) for key in INSTANCES}
        current = self.consoles.currentIndex()
        keys = list(INSTANCES)
        instance = keys[current] if 0 <= current < len(keys) else "client1"
        CrashDialog(self.workspace, self.settings, texts, instance, self, on_action=self.crash_action).exec()

    def _explain_instance(self, instance: str) -> None:
        if self.workspace:
            texts = {key: self.consoles.text(key) for key in INSTANCES}
            CrashDialog(self.workspace, self.settings, texts, instance, self, on_action=self.crash_action).exec()

    def _event_dialog(self, store, screens, content, element, settings, mobs, lists=None):
        """Events open as Scratch-style blocks, unless they have steps the blocks cannot show."""
        from modstudio.core.logic_blocks import unreachable
        from modstudio.ui.blocks_editor import BlocksEditor

        if element is not None and unreachable(element):
            return EventEditor(store, screens, content, element, self, settings=settings, mobs=mobs, lists=lists)
        return BlocksEditor(store, screens, content, element, self, settings=settings, mobs=mobs, lists=lists)

    def crash_action(self, action: str) -> None:
        """A fix button in the crash explainer."""
        if not self.workspace:
            return
        kind, _, rest = action.partition(":")
        if kind == "code":
            path, _, line = rest.rpartition(":")
            self.open_code(self.workspace.root / path, int(line) if line.isdigit() else None)
        elif kind == "element":
            try:
                element = next(e for e in self.workspace.element_store.load_all() if e.name == rest)
            except (StopIteration, ElementError):
                self.toast(f"Could not find {rest} in this mod.", "warning")
                return
            self.go(CONTENT)
            self._refresh_elements(select=element.name)
            self._open_element_dialog(element.type, element)
        elif kind in ("settings", "java"):
            self.open_settings()
        elif kind == "rebuild":
            self.regenerate(quiet=False)
        elif kind == "stop_all":
            self.processes.stop_all()
        elif kind == "mods":
            self.open_mods()

    def open_folder(self) -> None:
        if self.workspace:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.workspace.root)))

    def open_settings(self) -> None:
        dialog = SettingsDialog(self.settings, self)
        dialog.exec()
        self._jbr_cache.clear()
        if dialog.look_changed:
            from PySide6.QtWidgets import QApplication

            theme.configure(self.settings.ui_theme, self.settings.ui_accent)
            theme.apply(QApplication.instance())
            if self._confirm("New colours", "Restart Mod Studio now so every part of it uses the new colours?"):
                self.restart_app()

    def restart_app(self) -> None:
        """Start a fresh copy of the app, then close this one (asks about running games and unsaved files)."""
        import sys

        from PySide6.QtCore import QProcess

        package_parent = str(Path(__file__).resolve().parents[2])
        if self.close():
            QProcess.startDetached(sys.executable, ["-m", "modstudio"], package_parent)

    def show_help(self) -> None:
        QMessageBox.information(
            self, "How Mod Studio works",
            "<h3>Making a mod, step by step</h3>"
            "<p><b>1. Create</b> a mod on the Home page (or import one you already have).</p>"
            "<p><b>2. Add things</b> on the My Mod page: items, blocks, recipes, sounds, ores, events and screens. "
            "Each one is a simple form.</p>"
            "<p><b>3. Test</b>: press <b>Play</b>. Minecraft starts with your mod inside and a test world. "
            "The first start downloads Minecraft and takes a few minutes.</p>"
            "<p><b>Changed a texture or recipe?</b> Press <i>Reload textures &amp; recipes</i>, then F3+T in the "
            "game. New items and blocks need the game restarted.</p>"
            "<p><b>Something broke?</b> <i>Explain a crash</i> reads the game output for you, and <i>Save points</i> "
            "take you back to a version that worked.</p>"
            "<p><b>4. Share</b>: Make a release to get the .jar file for your friends' mods folder.</p>"
            "<p>Shortcuts: F5 Play · Ctrl+N new mod · Ctrl+1-4 switch pages.</p>")

    # ============================================================ live refresh
    def _disk_signature(self) -> tuple | None:
        """Sizes and times of the files that decide what the My Mod page shows."""
        if not self.workspace:
            return None
        root = self.workspace.root
        stamps = []
        folders = [root / "elements", root / "src" / "main" / "resources" / "assets" / self.workspace.project.mod_id]
        for path in [root / PROJECT_FILE] + [p for folder in folders if folder.is_dir()
                                              for p in folder.rglob("*.json")]:
            try:
                info = path.stat()
            except OSError:
                continue
            stamps.append((str(path), info.st_mtime_ns, info.st_size))
        return tuple(sorted(stamps))

    def _check_disk(self) -> None:
        """Reload the project when its files changed on disk (not while a dialog is open)."""
        if not self.workspace or QApplication.activeModalWidget() is not None:
            return
        if hasattr(self, "code") and hasattr(self.code, "refresh_open_files"):
            self.code.refresh_open_files()
        stamp = self._disk_signature()
        if self._disk_stamp is None:
            self._disk_stamp = stamp
            return
        if stamp == self._disk_stamp:
            return
        self._disk_stamp = stamp
        try:
            fresh = Workspace.open(self.workspace.root)
        except (OSError, ValueError, TypeError):
            return
        self.workspace.project = fresh.project
        selected = self._selected_element()
        self._refresh_elements(select=selected.name if selected else None)
        self._refresh_home()

    # ============================================================ elements
    def _thumbnails(self, elements: list[Element]) -> dict:
        store = self.workspace.element_store
        thumbs = {}
        for element in elements:
            if element.type in ("item", "block"):
                texture = element.texture if isinstance(element, imported_content.FoundThing) else (
                    store.texture_for(element.name))
                pm = widgets.pixel_art(texture, 32) if texture else None
                if pm is None:  # no texture chosen yet: the same placeholder the game shows
                    from PySide6.QtGui import QPixmap

                    from modstudio.core.elements import default_texture

                    raw = QPixmap()
                    raw.loadFromData(default_texture(element))
                    pm = raw.scaled(32, 32, Qt.KeepAspectRatio, Qt.FastTransformation)
                thumbs[element.name] = pm
        return thumbs

    def _refresh_elements(self, select: str | None = None) -> None:
        if not self.workspace:
            self.elements_list.clear()
            return
        try:
            if self.workspace.project.imported:
                elements = imported_content.scan(self.workspace.root, self.workspace.project.mod_id)
            else:
                elements = self.workspace.element_store.load_all()
                from modstudio.core.code_content import scan_code_entries

                elements += scan_code_entries(self.workspace.root, self.workspace.project.mod_id,
                                              {e.name for e in elements})
        except (ElementError, OSError) as exc:
            self.consoles.append("build", f"[studio] {exc}\n")
            elements = []
        order = {kind: i for i, kind in enumerate(KINDS)}
        elements.sort(key=lambda e: (order.get(e.type, 99), getattr(e, "is_code", False),
                                     (e.display_name or e.name).lower()))
        self._disk_stamp = self._disk_signature()
        self.content.set_elements(elements, self._thumbnails(elements), select, self.workspace.project.imported)
        self._watch_models(elements)
        self._update_banner(elements)
        self._update_enabled()

    def _update_banner(self, elements: list[Element]) -> None:
        if not self.workspace:
            return
        if self.workspace.project.imported:
            self.content.set_banner("These are the items, blocks and recipes found in your mod. Double-click one to "
                                    "change its name, picture or recipe. Everything else is on the Code page.",
                                    "Open code", lambda: self.go(CODE), "code", theme.ACCENT_2)
        elif not elements:
            self.content.set_banner("Step 1: add something to your mod. An item is the easiest place to start.",
                                    "Add an item", lambda: self.add_element("item"), "item", theme.AMBER)
        elif not self._built_once:
            self.content.set_banner("Step 2: try it! Press Play to start Minecraft with your mod inside.",
                                    "Play", self.play_now, "play", theme.ACCENT)
        elif not any(e.type == "recipe" for e in elements) and any(e.type in ("item", "block") for e in elements):
            self.content.set_banner("Tip: add a recipe so players can craft your new things.",
                                    "Add a recipe", lambda: self.add_element("recipe"), "recipe",
                                    theme.KIND_COLORS["recipe"])
        else:
            self.content.set_banner("")

    def _empty_clicked(self) -> None:
        if self.workspace and self.workspace.project.imported:
            self.go(CODE)
        else:
            self.add_element("item")

    def _element_menu(self, pos) -> None:
        item = self.elements_list.itemAt(pos)
        if not item:
            return
        self.elements_list.setCurrentItem(item)
        menu = QMenu(self)
        menu.addAction("Edit", self.edit_element)
        if self.btn_give.isEnabled():
            menu.addAction("Try in game", self.give_element)
        if not getattr(item.data(Qt.UserRole), "is_code", False):
            menu.addSeparator()
            menu.addAction("Delete", self.delete_element)
        menu.exec(self.elements_list.viewport().mapToGlobal(pos))

    def _watch_models(self, elements: list[Element]) -> None:
        if self.model_watcher.files():
            self.model_watcher.removePaths(self.model_watcher.files())
        sources = {getattr(e, "model_source", "") for e in elements}
        paths = [p for p in sources if p and Path(p).exists()]
        if paths:
            self.model_watcher.addPaths(paths)

    def _model_file_changed(self, path: str) -> None:
        self._changed_models.add(path)
        self._model_timer.start()  # editors often write a file in several steps

    def _reimport_models(self) -> None:
        if not self.workspace:
            return
        changed, self._changed_models = self._changed_models, set()
        store = self.workspace.element_store
        try:
            elements = store.load_all()
        except ElementError:
            return
        updated = []
        for element in elements:
            source = getattr(element, "model_source", "")
            if source in changed and Path(source).exists():
                try:
                    bbmodel.import_model(Path(source), element.name, store.dir)
                    updated.append(element.name)
                except bbmodel.ModelImportError as exc:
                    self.consoles.append("build", f"[studio] Could not re-import {source}: {exc}\n")
        if updated and self.regenerate(quiet=True):
            self.toast(f"3D model updated from Blockbench: {', '.join(updated)}", "success")
            if any(self.processes.is_running(i.key) for i in GAME_INSTANCES) and not self.processes.is_running("build"):
                self.hot_reload_assets()
        # Files saved by replacing them drop out of the watch list; add them back.
        self._watch_models(elements)

    def _selected_element(self) -> Element | None:
        item = self.elements_list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def _unsupported_reasons(self) -> dict[str, str]:
        if not self.workspace:
            return {}
        p = self.workspace.project
        reasons = {}
        for kind in unsupported_kinds(p):
            reasons[kind] = (f"Not available for {p.loader.capitalize()} on Minecraft {p.mc_version} yet."
                             if kind != "packet" or p.loader == "forge"
                             else "Needs Fabric, or Minecraft 1.20.5 or newer.")
        return reasons

    def add_dialog(self) -> None:
        if not self.workspace:
            return
        reasons = self._unsupported_reasons()
        if self.workspace.project.imported:
            reasons = {kind: "In an imported mod, add this in your code (Code page)." for kind in KINDS
                       if kind != "recipe"}
        dialog = AddDialog(reasons, self, show_starters=not self.workspace.project.imported)
        if dialog.exec() == QDialog.Accepted and dialog.choice:
            if dialog.choice.startswith("starter:"):
                self.add_starter(dialog.choice.split(":", 1)[1])
            else:
                self.add_element(dialog.choice)

    def add_starter(self, key: str) -> None:
        from modstudio.ui.starter_dialog import StarterDialog

        if not self.workspace or self.workspace.project.imported:
            return
        p = self.workspace.project
        dialog = StarterDialog(key, self.workspace.element_store, p.name, set(unsupported_kinds(p)), self)
        if dialog.exec() != QDialog.Accepted or not dialog.saved:
            return
        if self.regenerate(quiet=True):
            self.toast(f"Added {len(dialog.saved)} things to your mod. Press Play to try them!", "success", 4200)
        self._refresh_elements(select=dialog.saved[0].name)

    def add_element(self, kind: str) -> None:
        if not self.workspace:
            return
        if self.workspace.project.imported:
            if kind == "recipe":
                self._edit_imported_recipe(None)
            return
        self._open_element_dialog(kind, None)

    def edit_element(self) -> None:
        element = self._selected_element()
        if not (self.workspace and element):
            return
        if getattr(element, "is_code", False):
            self._edit_code_entry(element)
        elif isinstance(element, imported_content.FoundThing):
            self._edit_imported(element)
        else:
            self._open_element_dialog(element.type, element)

    def _edit_code_entry(self, thing: imported_content.FoundThing) -> None:
        """Things made in the mod's own code: read-only, but they can go into a creative tab."""
        project = self.workspace.project
        dialog = CodeEntryDialog(thing, project.code_tabs.get(thing.name, ""), self.workspace.root, self)
        result = dialog.exec()
        if dialog.open_path is not None:
            self.open_code(dialog.open_path)
            return
        if result != QDialog.Accepted:
            return
        tab = dialog.chosen_tab
        if tab == project.code_tabs.get(thing.name, ""):
            return
        if tab:
            project.code_tabs[thing.name] = tab
        else:
            project.code_tabs.pop(thing.name, None)
        self.workspace.save()
        if self.regenerate(quiet=True):
            self.toast(f"{thing.display_name}: creative tab saved. Restart the game to see it.", "success")
        self._refresh_elements(select=thing.name)

    # ------------------------------------------------------- imported mods
    def open_code(self, path: Path, line: int | None = None) -> None:
        self.go(CODE)
        self.code.open_file(path, line)

    def _edit_imported(self, thing: imported_content.FoundThing) -> None:
        if thing.type == "recipe":
            if thing.recipe is None:
                self.toast("This recipe uses a special format, so it opens in the code editor.", "info")
                self.open_code(thing.files[0])
                return
            self._edit_imported_recipe(thing)
            return
        dialog = ImportedThingDialog(self.workspace.root, thing, self.open_code, self)
        if dialog.exec() == QDialog.Accepted:
            self.toast(f"Saved {thing.display_name}. Press Reload textures & recipes on the Test page to see it "
                       "in a running game.", "success", 4200)
            self._refresh_elements(select=thing.name)

    def _edit_imported_recipe(self, thing: imported_content.FoundThing | None) -> None:
        root = self.workspace.root
        p = self.workspace.project
        f = features(p.mc_version)
        names = [t.full_id for t in imported_content.scan(root, p.mod_id) if t.type in ("item", "block")]

        def save(recipe) -> None:
            if thing is not None:
                path = thing.files[0]
            else:
                folder = imported_content.recipe_folder(root, p.mod_id, f["plural_data"])
                path = folder / f"{recipe.name}.json"
                if path.exists():
                    raise ValueError(f"There is already a recipe called {recipe.name}.")
            imported_content.write_recipe(path, recipe, p.mod_id, f["recipe_style"])
            self.code.reload_file(path)

        dialog = RecipeDialog(None, names, thing.recipe if thing else None, self, saver=save,
                              show_name=thing is None)
        if dialog.exec() == QDialog.Accepted:
            saved = dialog.recipe()
            self.toast(("Recipe updated." if thing else "Recipe added.") + " Press Reload textures & recipes on "
                       "the Test page to use it in a running game.", "success", 4200)
            self._refresh_elements(select=thing.name if thing else saved.name)

    def _code_saved(self, path: Path) -> None:
        running = any(self.processes.is_running(i.key) for i in GAME_INSTANCES)
        if path.suffix in (".java", ".kt"):
            hint = " Press Apply code changes on the Test page to use it in the running game." if running else ""
        elif "resources" in path.parts or "generated" in path.parts:
            hint = " Press Reload textures & recipes on the Test page to see it." if running else ""
            if self.workspace and self.workspace.project.imported:
                self._refresh_elements()
        else:
            hint = ""
        self.toast(f"Saved {path.name}.{hint}", "success")

    def _open_element_dialog(self, kind: str, element: Element | None) -> None:
        assert self.workspace
        store = self.workspace.element_store
        if kind == "recipe":
            names = []
            try:
                names = [e.name for e in store.load_all() if e.type in ("item", "block")]
            except ElementError:
                pass
            dialog = RecipeDialog(store, names, element, self)
            if dialog.exec() != QDialog.Accepted:
                return
            saved = dialog.recipe()
            hint = "Press Reload textures & recipes (on the Test page) to load it into a running game."
        elif kind == "sound":
            dialog = SoundDialog(store, element, self)
            if dialog.exec() != QDialog.Accepted:
                return
            saved = dialog.sound()
            hint = "Press Reload textures & recipes, then F3+T in the game, to hear it."
        elif kind in ("loot", "advancement", "mob"):
            from modstudio.ui.data_designers import AdvancementDialog, LootDialog
            from modstudio.ui.mob_dialog import MobDialog

            try:
                existing = store.load_all()
            except ElementError:
                existing = []
            content = [e.name for e in existing if e.type in ("item", "block")]
            if kind == "loot":
                dialog = LootDialog(store, content, element, self)
            elif kind == "mob":
                mob_loot = [e.name for e in existing if e.type == "loot" and e.kind == "mob"]
                dialog = MobDialog(store, mob_loot, [f"{self.workspace.project.mod_id}:{n}" for n in content],
                                   self.workspace.project.mc_version, element, self)
            else:
                dialog = AdvancementDialog(store, content, [e.name for e in existing if e.type == "advancement"],
                                           element, self)
            if dialog.exec() != QDialog.Accepted:
                return
            saved = dialog.element()
            hint = ("Press Reload textures & recipes on the Test page, then Try in game."
                    if kind in ("loot", "mob") else
                    "Press Reload textures & recipes on the Test page; press L in the game.")
        elif kind in ("biome", "dimension", "structure"):
            from modstudio.ui.worldgen_dialogs import BiomeDialog, DimensionDialog, StructureDialog

            try:
                existing = store.load_all()
            except ElementError:
                existing = []
            my_biomes = [e.name for e in existing if e.type == "biome"]
            project = self.workspace.project
            if kind == "biome":
                dialog = BiomeDialog(store, project.mc_version, element, self)
            elif kind == "dimension":
                dialog = DimensionDialog(store, my_biomes, element, self,
                                         biome_bases={e.name: e.base for e in existing if e.type == "biome"})
            else:
                dialog = StructureDialog(store, my_biomes, project.mod_id, project.mc_version, element, self)
            if dialog.exec() != QDialog.Accepted:
                return
            saved = dialog.element()
            hint = {"biome": "Put it in a dimension to visit it (Add > Dimension).",
                    "dimension": "Restart the game, then press Try in game to go there.",
                    "structure": "Press Reload textures & recipes, then Try in game to place one."}[kind]
        elif kind == "block_entity":
            from modstudio.core.code_content import scan_code_entries

            try:
                existing = store.load_all()
            except ElementError:
                existing = []
            blocks = [(e.name, f"{e.display_name} ({e.name})") for e in existing if e.type == "block"]
            blocks += [(t.name, f"{t.display_name} ({t.name}, made in code)") for t in scan_code_entries(
                self.workspace.root, self.workspace.project.mod_id, {e.name for e in existing}) if t.type == "block"]
            dialog = BlockEntityDialog(store, blocks, element, self)
            if dialog.exec() != QDialog.Accepted:
                return
            saved = dialog.element()
            hint = f"Its type is ModContent.{saved.name.upper()}. Restart the game to use it."
        elif kind in ("event", "screen", "packet", "mixin", "ore", "config"):
            try:
                existing = store.load_all()
            except ElementError:
                existing = []
            screens = [e.name for e in existing if e.type in ("screen", "config")]
            settings = [s for e in existing if e.type == "config" for s in e.setting_ids()]
            content = [e.name for e in existing if e.type in ("item", "block")]
            blocks = [e.name for e in existing if e.type == "block"]
            mobs = [e.name for e in existing if e.type == "mob"]
            from modstudio.core.worldgen import VANILLA_DIMENSIONS
            lists = {"dimension": [e.name for e in existing if e.type == "dimension"] + list(VANILLA_DIMENSIONS),
                     "structure": [e.name for e in existing if e.type == "structure"]}
            dialog = {
                "event": lambda: self._event_dialog(store, screens, content, element, settings, mobs, lists),
                "config": lambda: ConfigDialog(store, element, self),
                "screen": lambda: ScreenDesigner(store, screens, element, self),
                "packet": lambda: PacketDialog(store, element, self),
                "mixin": lambda: MixinDialog(store, element, self),
                "ore": lambda: OreDialog(store, blocks, element, self),
            }[kind]()
            result = dialog.exec()
            # Switching between the blocks view and the node graph keeps the unsaved changes.
            while kind == "event" and result != QDialog.Accepted and (
                    getattr(dialog, "switch_to_graph", None) or getattr(dialog, "switch_to_blocks", None)):
                draft = getattr(dialog, "switch_to_graph", None)
                if draft is not None:
                    dialog = EventEditor(store, screens, content, element, self, settings=settings, mobs=mobs,
                                         draft=draft, lists=lists)
                else:
                    from modstudio.ui.blocks_editor import BlocksEditor
                    dialog = BlocksEditor(store, screens, content, element, self, settings=settings, mobs=mobs,
                                          draft=dialog.switch_to_blocks, lists=lists)
                result = dialog.exec()
            if result != QDialog.Accepted:
                return
            saved = {"event": lambda: dialog.graph(), "screen": lambda: dialog.screen()}.get(kind, dialog.element)()
            hint = "Restart the game to see it (Apply code changes works for small changes inside methods)."
            if kind == "ore":
                hint = "Ores appear in new parts of the world after a restart; Try in game places one near you."
        else:
            dialog = ElementDialog(store, kind, element, self)
            if dialog.exec() != QDialog.Accepted:
                return
            saved = dialog.element()
            hint = "Restart the game to see it (new items and blocks need a restart)."
        if self.regenerate(quiet=True):
            verb = "Updated" if element else "Added"
            name = saved.display_name or saved.name
            self.toast(f"{verb} {name}. {hint}", "success", 4200)
            self.consoles.append("build", f"[studio] {verb} {saved.type} {self.workspace.project.mod_id}:{saved.name}.\n")
        self._refresh_elements(select=saved.name)

    def delete_element(self) -> None:
        element = self._selected_element()
        if not (self.workspace and element):
            return
        if getattr(element, "is_code", False):
            self.toast(f"{element.display_name} is made in your own code: remove it there (Code page).", "info")
            return
        if not self._confirm("Delete", f"Delete {element.display_name or element.name}? "
                                       "(Save points on the Test page can bring it back.)"):
            return
        if isinstance(element, imported_content.FoundThing):
            if element.type == "recipe":
                element.files[0].unlink(missing_ok=True)
                self.toast(f"Deleted {element.display_name}.", "info")
            self._refresh_elements()
            return
        self.workspace.element_store.delete(element.name)
        if self.regenerate(quiet=True):
            self.toast(f"Deleted {element.display_name or element.name}.", "info")
        self._refresh_elements()

    def view_3d(self) -> None:
        from PySide6.QtGui import QImage

        from modstudio.ui.model_preview import ModelViewer, default_model, element_model

        element = self._selected_element()
        if not (self.workspace and element and element.type in ("item", "block")):
            return
        if isinstance(element, imported_content.FoundThing):
            model = default_model(element.type, "tex")
            image = QImage(str(element.texture)) if element.texture else QImage()
            images = {"tex": image}
        else:
            model, images = element_model(self.workspace.element_store, element)
        ModelViewer(element.display_name or element.name, model, images, self).exec()

    def give_element(self) -> None:
        element = self._selected_element()
        if not (self.workspace and element):
            return
        self.tutorial_flags.add("gave")
        full = element.full_id if isinstance(element, imported_content.FoundThing) else (
            f"{self.workspace.project.mod_id}:{element.name}")
        if element.type == "sound":
            self.send_commands([f"execute as @a at @s run playsound {full} master @s"])
        elif element.type == "recipe":
            self.send_commands([f"recipe give @a {full}"])
        elif element.type == "ore":
            self.send_commands([f"execute at @a run place feature {full} ~2 ~-3 ~2"])
        elif element.type == "loot":
            self.send_commands([f"loot give @a loot {self.workspace.project.mod_id}:{element.table_id_path}"])
        elif element.type == "advancement":
            self.send_commands([f"advancement grant @a only {full}"])
        elif element.type == "mob":
            from modstudio.core.mob_element import HOSTILE

            commands = [f"execute at @p positioned ^ ^ ^3 run function "
                        f"{self.workspace.project.mod_id}:{element.function_path}"]
            if element.base in HOSTILE:
                # The test server starts on Peaceful, where monsters vanish at once.
                commands.insert(0, "difficulty easy")
                self.toast("Switched the test server to Easy so your monster stays.", "info")
            self.send_commands(commands)
        elif element.type == "dimension":
            self.send_commands([f"execute as @p run function {self.workspace.project.mod_id}:{element.function_path}"])
        elif element.type == "structure":
            self.send_commands([f"execute at @p rotated as @p positioned ^ ^ ^3 run "
                                f"{element.place_command(self.workspace.project.mod_id)}"])
        else:
            count = 64 if element.type == "block" else getattr(element, "stack_size", 64)
            if getattr(element, "item_kind", "plain") in ("sword", "pickaxe", "axe", "shovel"):
                count = 1
            self.send_commands([f"give @a {full} {count}"])

    # ================================================================ running
    def _with_java(self, then: Callable[[Path, bool], None]) -> None:
        """Find (or download) the Java this project needs, then run ``then(java_home, jbr)``."""
        assert self.workspace
        p = self.workspace.project

        def ready(_major: int, home: Path) -> None:
            key = str(home)
            if key not in self._jbr_cache:
                info = jdk.probe_jdk(home)
                self._jbr_cache[key] = bool(info and info["jbr"])
            then(home, self.settings.use_jbr_enhanced_redefinition and self._jbr_cache[key])

        def failed(message: str) -> None:
            QMessageBox.warning(self, "Java", message)

        ensure_java(self, self.settings, p.mc_version, p.imported, ready, failed)

    def run_build(self, tasks: list[str], after: Callable[[int], None] | None = None) -> None:
        if not self.workspace or self.processes.is_running("build"):
            return

        def start(home: Path, jbr: bool) -> None:
            if self.processes.is_running("build"):
                return
            self._after_build = after
            argv = launcher.gradle_command(self.workspace.root, tasks, self.settings, debug=False, jbr=jbr)
            self.consoles.show_instance("build")
            self.processes.start("build", argv, self.workspace.root, home)

        self._with_java(start)

    def _toggle(self, instance: launcher.Instance) -> None:
        if self.processes.is_running(instance.key):
            self.processes.stop(instance.key)
        else:
            self.launch(instance)

    def launch(self, instance: launcher.Instance) -> None:
        if not self.workspace:
            return
        if instance is SERVER and not self._server_eula_ok():
            return

        def start(home: Path, jbr: bool) -> None:
            if self.processes.is_running(instance.key):
                return
            if not self.processes.running_keys():
                self._last_swap = time.time()
            if instance in GAME_INSTANCES:
                loaded = Loadout(self.workspace.root).sync(instance.key)
                if loaded:
                    self.consoles.append(instance.key, f"[studio] Extra mods: {', '.join(loaded)}\n")
            join = ""
            if instance in (CLIENT1, CLIENT2) and self.settings.auto_join_server and \
                    self.processes.is_running(SERVER.key):
                join = launcher.join_address(self.settings)
            argv = launcher.gradle_command(self.workspace.root, [instance.task], self.settings, debug=True, jbr=jbr,
                                           join=join)
            self.consoles.show_instance(instance.key)
            self.processes.start(instance.key, argv, self.workspace.root, home)

        self._with_java(start)

    def play_now(self) -> None:
        """One button: the server, then Player 1 joins it as soon as it is ready."""
        if not self.workspace or not self._server_eula_ok():
            return
        self.go(PLAY)
        if self.processes.is_running(SERVER.key):
            if not self.processes.is_running(CLIENT1.key):
                self.launch(CLIENT1)
            return
        self._play_pending = True
        self.launch(SERVER)
        self.toast("Starting the test world. Player 1 joins when it is ready.", "info", 4500)

    def launch_pair(self) -> None:
        """Start the server, then both clients once the server reports it is ready."""
        if not self._server_eula_ok():
            return
        self._pair_pending = True
        if self.processes.is_running(SERVER.key):
            self._start_pair_clients()
        else:
            self.launch(SERVER)
            self.toast("Starting the test world. Both players join when it is ready.", "info", 4500)

    def _start_pair_clients(self) -> None:
        self._pair_pending = False
        for client in (CLIENT1, CLIENT2):
            if not self.processes.is_running(client.key):
                self.launch(client)
        if not self.settings.auto_join_server:
            self.consoles.append("server", "[studio] In each game: Multiplayer > Direct Connection > localhost\n")

    def _server_eula_ok(self) -> bool:
        assert self.workspace
        eula = self.workspace.root / "run" / "server" / "eula.txt"
        if eula.exists() and "eula=true" in eula.read_text(encoding="utf-8", errors="ignore"):
            return True
        answer = QMessageBox.question(
            self, "Minecraft EULA",
            "The test server needs you to accept the Minecraft EULA (https://aka.ms/MinecraftEULA).\n\n"
            "Do you accept it?")
        if answer != QMessageBox.Yes:
            return False
        self.workspace.provision_run_dirs(self.settings, accept_eula=True)
        return True

    def _on_output(self, key: str, text: str) -> None:
        self.consoles.append(key, text)
        if key == SERVER.key and "Done (" in text:
            self._set_running(SERVER.key, "running")
            if self._pair_pending:
                self._start_pair_clients()
            if self._play_pending:
                self._play_pending = False
                if not self.processes.is_running(CLIENT1.key):
                    self.launch(CLIENT1)
        elif key in (CLIENT1.key, CLIENT2.key) and ("Setting user:" in text or "Sound engine started" in text
                                                    or "Connecting to" in text):
            self._set_running(key, "running")

    def _set_running(self, key: str, state: str) -> None:
        running = state in ("starting", "running")
        self.consoles.set_running(key, running)
        card = self.play.cards.get(key)
        if card:
            card.status.set_state(state)
            if key != "build":
                card.start.setText("Stop" if running else "Start")
                card.start.setObjectName("danger" if running else "")
                card.start.setIcon(widgets.icons.icon("stop" if running else "play",
                                                      theme.RED if running else theme.TEXT, 18))
                card.start.style().unpolish(card.start)
                card.start.style().polish(card.start)

    def _on_finished(self, key: str, code: int) -> None:
        crashed = code not in (0, 15, 143, -1) and key in INSTANCES
        self._set_running(key, "error" if crashed and key != "build" else "stopped")
        if key == SERVER.key:
            self._pair_pending = False
            self._play_pending = False
        if key == "build":
            callback, self._after_build = self._after_build, None
            if callback:
                callback(code)
            elif code == 0:
                self._built_once = True
                self.toast("Build finished. Your mod works! Save it with Mark as working.", "success", 4200)
                self._update_banner(self._current_elements())
            else:
                self.play.card_build.status.set_state("error")
                self.toast("The build failed.", "error", 9000,
                           ("Explain", lambda: self._explain_instance("build")))
        if crashed and key != "build":
            self.toast(f"{INSTANCES[key].label} stopped with an error.", "error", 9000,
                       ("Explain", lambda k=key: self._explain_instance(k)))

    def _current_elements(self) -> list[Element]:
        return [self.elements_list.item(i).data(Qt.UserRole) for i in range(self.elements_list.count())]

    # ============================================================ hot reload
    def hot_reload_assets(self) -> None:
        def done(code: int) -> None:
            if code != 0:
                self.toast("Could not rebuild the resources. See the Build output.", "error")
                return
            if self.processes.is_running(SERVER.key):
                self.send_commands(["reload"])
            if any(self.processes.is_running(c.key) for c in (CLIENT1, CLIENT2)):
                self.toast("Reloaded. Press F3+T in each game window to see new textures and models.", "success",
                           4500)
            else:
                self.toast("Resources rebuilt.", "success")

        self.run_build(["processResources"], after=done)

    def hot_swap(self) -> None:
        assert self.workspace
        running = [i for i in GAME_INSTANCES if self.processes.is_running(i.key)]
        if not running:
            self.toast("Start the game first, then apply code changes while it runs.", "warning")
            return
        started = time.time()

        def done(code: int) -> None:
            if code != 0:
                self.toast("The code has an error, so nothing was changed. See the Build output.", "error")
                return
            classes_root = self.workspace.classes_output_dir()
            changed = jdwp.changed_class_files(classes_root, self._last_swap)
            if not changed:
                self.toast("No code changed since last time.", "info")
                return
            swapped = 0
            for instance in running:
                port = launcher.debug_port(self.settings, instance)
                try:
                    result = jdwp.hotswap(port, classes_root, changed)
                    swapped += len(result.redefined)
                    self.consoles.append(instance.key, f"[studio] Hot-swapped {len(result.redefined)} class(es): "
                                                       f"{', '.join(result.redefined) or 'none loaded yet'}\n")
                except Exception as exc:  # noqa: BLE001
                    self.consoles.append(instance.key, f"[studio] Hot-swap failed on port {port}: {exc}\n"
                                                       "[studio] New items, blocks or registry entries need a restart.\n")
            self._last_swap = started
            if swapped:
                self.toast("Code changes applied to the running game.", "success")
            else:
                self.toast("This change needs a restart of the game.", "warning")

        self.run_build(["compileJava"], after=done)

    # ============================================================= commands
    def _send_typed_command(self) -> None:
        text = self.command_input.text().strip()
        if text:
            self.send_commands([text.lstrip("/")])
            self.command_input.clear()

    def send_commands(self, commands: list[str]) -> None:
        if not self.processes.is_running(SERVER.key):
            self.toast("Start the test world first (press Play).", "warning")
            return
        try:
            with RconClient("127.0.0.1", self.settings.rcon_port, self.settings.rcon_password, timeout=3) as rcon:
                for command in commands:
                    reply = rcon.command(command)
                    self.consoles.append("server", f"[rcon] /{command}\n" + (f"{reply}\n" if reply else ""))
        except Exception as exc:  # noqa: BLE001
            self.consoles.append("server", f"[rcon] {exc}\n")
            self.toast("The test world is still starting. Try again in a moment.", "warning")
            return
        self.consoles.show_instance("server")

    # ============================================================ save points
    def _refresh_history(self) -> None:
        self.history.clear()
        if not self.snapshots:
            return
        try:
            checkpoints = self.snapshots.history()
        except Exception:  # noqa: BLE001 - a damaged repository should not stop the studio
            checkpoints = []
        if not checkpoints:
            empty = QListWidgetItem("No save points yet.\nPress Save now after a change you like.")
            empty.setFlags(Qt.NoItemFlags)
            self.history.addItem(empty)
        for cp in checkpoints:
            item = QListWidgetItem(f"{'★ ' if cp.is_working else ''}{cp.message}\n{cp.when:%b %d, %H:%M}")
            item.setToolTip(cp.sha + ("  (marked as working)" if cp.is_working else ""))
            if cp.is_working:
                item.setForeground(theme.QColor(theme.ACCENT))
            self.history.addItem(item)

    def save_checkpoint(self) -> None:
        if not self.snapshots:
            return
        message, ok = QInputDialog.getText(self, "Save point", "What did you change? (optional)")
        if not ok:
            return
        sha = self.snapshots.save_checkpoint(message.strip() or None)
        self.toast("Saved." if sha else "Nothing changed since the last save point.", "success" if sha else "info")
        self._refresh_history()
        if sha:
            self._auto_backup()

    def mark_working(self) -> None:
        if self.snapshots:
            self.snapshots.mark_working()
            self.toast("Marked as working. You can always come back to this version.", "success")
            self._refresh_history()
            self._auto_backup()

    def _confirm(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text) == QMessageBox.Yes

    def revert_checkpoint(self) -> None:
        if self.snapshots and self._confirm("Undo changes", "Throw away every change since the last save point?"):
            try:
                self.snapshots.revert_to_last_checkpoint()
                self.toast("Back to the last save point.", "success")
            except Exception as exc:  # noqa: BLE001
                QMessageBox.warning(self, "Undo changes", str(exc))
            self._refresh_history()
            self._refresh_elements()

    def revert_working(self) -> None:
        if self.snapshots and self._confirm("Back to working",
                                            "Go back to the last version marked as working? Later save points stay "
                                            "in the list."):
            try:
                self.snapshots.revert_to_last_working()
                self.toast("Back to the last working version.", "success")
            except Exception as exc:  # noqa: BLE001
                QMessageBox.warning(self, "Back to working", str(exc))
            self._refresh_history()
            self._refresh_elements()

    # ============================================================== closing
    def closeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if self.code.unsaved():
            answer = QMessageBox.question(self, "Unsaved changes", "Some files in the code editor have unsaved "
                                          "changes. Save them before quitting?",
                                          QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if answer == QMessageBox.Cancel:
                event.ignore()
                return
            if answer == QMessageBox.Save:
                self.code.save_all()
        if self.processes.running_keys() and not self._confirm("Quit", "Stop the running game and quit?"):
            event.ignore()
            return
        self.processes.stop_all()
        event.accept()


# Kept for code that imported it from here.
__all__ = ["MainWindow", "gradle_java"]
