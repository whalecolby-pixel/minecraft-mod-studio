"""Main window: project panel, launch bar, dev command bar, consoles, and Git checkpoint bar."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QFileSystemWatcher, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton, QSplitter, QToolBar, QVBoxLayout, QWidget,
)

from modstudio import __version__
from modstudio.core import bbmodel, gradle_wrapper, jdk, jdwp, launcher
from modstudio.core.git_snapshots import Snapshots
from modstudio.core.elements import CREATIVE_TABS, Element, ElementError
from modstudio.core.launcher import CLIENT1, CLIENT2, GAME_INSTANCES, INSTANCES, SERVER
from modstudio.core.rcon import RconClient
from modstudio.core.settings import Settings
from modstudio.core.versions import LOADER_LABELS, get_loader_versions
from modstudio.core.workspace import PROJECT_FILE, Workspace
from modstudio.core.loadout import Loadout
from modstudio.ui.ai_dialogs import ConnectAiDialog, CrashDialog
from modstudio.ui.console_tabs import ConsoleTabs
from modstudio.ui.mods_dialog import ModsDialog
from modstudio.ui.data_dialogs import RecipeDialog, SoundDialog
from modstudio.ui.designer_dialogs import MixinDialog, OreDialog, PacketDialog
from modstudio.ui.event_editor import EventEditor
from modstudio.ui.screen_designer import ScreenDesigner
from modstudio.ui.element_dialog import ElementDialog
from modstudio.ui.new_project_dialog import NewProjectDialog
from modstudio.ui.process_manager import ProcessManager
from modstudio.ui.release_dialog import ReleaseDialog
from modstudio.ui.settings_dialog import SettingsDialog

QUICK_COMMANDS = [
    ("Day + lock", ["time set day", "gamerule doDaylightCycle false", "weather clear", "gamerule doWeatherCycle false"]),
    ("Creative", ["gamemode creative @a"]),
    ("Survival", ["gamemode survival @a"]),
    ("/reload", ["reload"]),
]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"Minecraft Mod Studio {__version__}")
        self.resize(1280, 820)
        self.settings = Settings.load()
        self.workspace: Workspace | None = None
        self.snapshots: Snapshots | None = None
        self.processes = ProcessManager(self)
        self._after_build: Callable[[int], None] | None = None
        self._pair_pending = False
        self._last_swap = 0.0
        self._jbr_cache: dict[str, bool] = {}

        self.consoles = ConsoleTabs()
        self.processes.output.connect(self._on_output)
        self.processes.started.connect(lambda key: self._set_running(key, True))
        self.processes.finished.connect(self._on_finished)

        self._build_toolbar()
        self._build_layout()
        self._update_enabled()
        self._first_run_jdk_check()
        if self.settings.recent_projects:
            recent = Path(self.settings.recent_projects[0])
            if (recent / PROJECT_FILE).exists():
                self.open_workspace(recent)

    # ================================================================= layout
    def _build_toolbar(self) -> None:
        bar = QToolBar("Main")
        bar.setMovable(False)
        self.addToolBar(bar)

        def action(text: str, slot, shortcut: str | None = None) -> QAction:
            act = QAction(text, self)
            act.triggered.connect(slot)
            if shortcut:
                act.setShortcut(QKeySequence(shortcut))
            bar.addAction(act)
            return act

        action("New Project", self.new_project, "Ctrl+N")
        action("Open Project", self.open_project_dialog, "Ctrl+O")
        self.act_regenerate = action("Regenerate Files", self.regenerate)
        self.act_folder = action("Open Folder", self.open_folder)
        bar.addSeparator()
        self.act_mods = action("Mods", self.open_mods)
        self.act_ai = action("Connect AI", self.open_connect_ai)
        self.act_release = action("Release", self.open_release)
        bar.addSeparator()
        action("Settings", self.open_settings, "Ctrl+,")

    def _build_layout(self) -> None:
        # Left: project info and checkpoint history
        self.project_label = QLabel("No project open.\nUse New Project or Open Project.")
        self.project_label.setWordWrap(True)
        self.project_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.history = QListWidget()

        # Elements: the mod's items and blocks
        self.elements_list = QListWidget()
        self.elements_list.itemDoubleClicked.connect(lambda _item: self.edit_element())
        self.elements_list.currentItemChanged.connect(lambda *_: self._update_enabled())
        self.btn_add_item = self._button("+ Item", lambda: self.add_element("item"))
        self.btn_add_block = self._button("+ Block", lambda: self.add_element("block"))
        self.btn_add_more = QPushButton("+ More")
        more = QMenu(self.btn_add_more)
        for kind, label in (("recipe", "Recipe"), ("sound", "Sound"), ("ore", "Ore generation"), (None, None),
                            ("event", "Event (when… then…)"), ("screen", "Screen"), (None, None),
                            ("packet", "Packet (networking)"), ("mixin", "Mixin (change Minecraft code)")):
            if kind is None:
                more.addSeparator()
                continue
            more.addAction(label, lambda k=kind: self.add_element(k))
        self.btn_add_more.setMenu(more)
        self.btn_edit_element = self._button("Edit", self.edit_element)
        self.btn_delete_element = self._button("Delete", self.delete_element)
        self.btn_give = self._button("Try in Game", self.give_element)
        self.btn_give.setToolTip("Gives a stack (or unlocks the recipe, or plays the sound) for everyone on the "
                                 "test server. Needs the server running.")
        element_buttons = QHBoxLayout()
        for widget in (self.btn_add_item, self.btn_add_block, self.btn_add_more):
            element_buttons.addWidget(widget)
        element_buttons2 = QHBoxLayout()
        for widget in (self.btn_edit_element, self.btn_delete_element, self.btn_give):
            element_buttons2.addWidget(widget)
        # Re-imports Blockbench models when they are saved.
        self.model_watcher = QFileSystemWatcher(self)
        self.model_watcher.fileChanged.connect(self._model_file_changed)
        self._changed_models: set[str] = set()
        self._model_timer = QTimer(self)
        self._model_timer.setSingleShot(True)
        self._model_timer.setInterval(600)
        self._model_timer.timeout.connect(self._reimport_models)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.addWidget(QLabel("<b>Project</b>"))
        left_layout.addWidget(self.project_label)
        left_layout.addWidget(QLabel("<b>Mod content</b>"))
        left_layout.addWidget(self.elements_list, 2)
        left_layout.addLayout(element_buttons)
        left_layout.addLayout(element_buttons2)
        left_layout.addWidget(QLabel("<b>Checkpoints</b>"))
        left_layout.addWidget(self.history, 1)

        # Launch bar
        self.btn_build = self._button("Build", lambda: self.run_build(["build"]), primary=True)
        self.btn_client1 = self._button("Launch Client 1", lambda: self.launch(CLIENT1))
        self.btn_client2 = self._button("Launch Client 2", lambda: self.launch(CLIENT2))
        self.btn_server = self._button("Launch Server", lambda: self.launch(SERVER))
        self.btn_pair = self._button("Multiplayer Test Pair", self.launch_pair)
        self.btn_stop = self._button("Stop All", self.processes.stop_all)
        self.btn_reload = self._button("Hot-Reload Assets && Data", self.hot_reload_assets)
        self.btn_swap = self._button("Hot-Swap Java", self.hot_swap)
        self.btn_crash = self._button("Explain Crash", self.explain_crash)
        launch_row = QHBoxLayout()
        for widget in (self.btn_build, self.btn_client1, self.btn_client2, self.btn_server, self.btn_pair,
                       self.btn_stop, self.btn_reload, self.btn_swap, self.btn_crash):
            launch_row.addWidget(widget)
        launch_row.addStretch(1)

        # Dev command bar (RCON to the local server)
        self.command_input = QLineEdit()
        self.command_input.setPlaceholderText("Server command, e.g. give Player1 minecraft:diamond 64  (needs the server running)")
        self.command_input.returnPressed.connect(self._send_typed_command)
        dev_row = QHBoxLayout()
        dev_row.addWidget(QLabel("Dev command:"))
        dev_row.addWidget(self.command_input, 1)
        for label, commands in QUICK_COMMANDS:
            dev_row.addWidget(self._button(label, lambda _=False, c=commands: self.send_commands(c)))

        # Git bar
        self.btn_checkpoint = self._button("Save Checkpoint", self.save_checkpoint)
        self.btn_mark = self._button("Mark Working Build", self.mark_working)
        self.btn_revert = self._button("Revert to Last Checkpoint", self.revert_checkpoint)
        self.btn_revert_working = self._button("Revert to Last Working Build", self.revert_working)
        git_row = QHBoxLayout()
        git_row.addWidget(QLabel("Git:"))
        for widget in (self.btn_checkpoint, self.btn_mark, self.btn_revert, self.btn_revert_working):
            git_row.addWidget(widget)
        git_row.addStretch(1)

        center = QWidget()
        center_layout = QVBoxLayout(center)
        center_layout.addLayout(launch_row)
        center_layout.addLayout(dev_row)
        center_layout.addWidget(self.consoles, 1)
        center_layout.addLayout(git_row)

        splitter = QSplitter()
        splitter.addWidget(left)
        splitter.addWidget(center)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([300, 980])
        self.setCentralWidget(splitter)

    def _button(self, text: str, slot, primary: bool = False) -> QPushButton:
        button = QPushButton(text)
        if primary:
            button.setObjectName("primary")
        button.clicked.connect(slot)
        return button

    def _update_enabled(self) -> None:
        has = self.workspace is not None
        for widget in (self.btn_build, self.btn_client1, self.btn_client2, self.btn_server, self.btn_pair,
                       self.btn_reload, self.btn_swap, self.btn_checkpoint, self.btn_mark, self.btn_revert,
                       self.btn_revert_working, self.command_input, self.act_regenerate, self.act_folder,
                       self.btn_add_item, self.btn_add_block, self.btn_add_more, self.act_mods, self.act_ai, self.act_release, self.btn_crash):
            widget.setEnabled(has)
        selected = has and self.elements_list.currentItem() is not None
        for widget in (self.btn_edit_element, self.btn_delete_element):
            widget.setEnabled(selected)
        element = self._selected_element() if selected else None
        self.btn_give.setEnabled(bool(element) and element.type in ("item", "block", "recipe", "sound", "ore"))

    # =============================================================== projects
    def new_project(self) -> None:
        dialog = NewProjectDialog(self.settings, self)
        if dialog.exec() != NewProjectDialog.Accepted:
            return
        target = dialog.target_dir()
        try:
            workspace = Workspace.create(target, dialog.project(), self.settings,
                                         accept_eula=dialog.accept_eula(), install_wrapper=False)
        except Exception as exc:  # noqa: BLE001 - show any creation failure
            QMessageBox.critical(self, "Could not create project", str(exc))
            return
        self._install_wrapper(workspace)
        Snapshots(target).save_checkpoint("Project created by Mod Studio")
        self.open_workspace(target)
        self.consoles.append("build", f"[studio] Created {workspace.project.name} in {target}\n"
                                      "[studio] Press Build to download Minecraft and compile (the first build takes a few minutes).\n")

    def _install_wrapper(self, workspace: Workspace) -> None:
        gradle = get_loader_versions(workspace.project.mc_version, workspace.project.loader).gradle
        self.setCursor(Qt.WaitCursor)
        try:
            gradle_wrapper.install_wrapper(workspace.root, gradle)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Gradle wrapper", f"Could not download the Gradle {gradle} wrapper:\n{exc}\n\n"
                                "Use Regenerate Files when you are back online.")
        finally:
            self.unsetCursor()

    def open_project_dialog(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Open a Mod Studio project", self.settings.default_workspace_root)
        if folder:
            if not (Path(folder) / PROJECT_FILE).exists():
                QMessageBox.warning(self, "Not a Mod Studio project", f"No {PROJECT_FILE} in {folder}")
                return
            self.open_workspace(Path(folder))

    def open_workspace(self, root: Path) -> None:
        try:
            self.workspace = Workspace.open(root)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Could not open project", str(exc))
            return
        self.snapshots = Snapshots(root)
        self.processes.log_dir = root / ".modstudio" / "logs"
        self.settings.add_recent(root)
        self.settings.save()
        p = self.workspace.project
        java = get_loader_versions(p.mc_version, p.loader).java
        self.project_label.setText(
            f"<b>{p.name}</b><br>id: {p.mod_id}<br>package: {p.package}<br>"
            f"Minecraft {p.mc_version} · {LOADER_LABELS.get(p.loader, p.loader)} · Java {java}<br>"
            f"version {p.version}<br><small>{root}</small>"
        )
        self.setWindowTitle(f"{p.name} · Minecraft Mod Studio {__version__}")
        self._refresh_history()
        self._refresh_elements()
        self._update_enabled()

    def regenerate(self, quiet: bool = False) -> bool:
        if not self.workspace:
            return False
        try:
            report = self.workspace.regenerate(self.settings)
        except ElementError as exc:
            QMessageBox.warning(self, "Cannot generate files", f"Nothing was regenerated.\n\n{exc}")
            return False
        if not (self.workspace.root / "gradle" / "wrapper" / "gradle-wrapper.jar").exists():
            self._install_wrapper(self.workspace)
        if not quiet:
            self.consoles.append("build", f"[studio] Regenerated {len(report.written)} file(s); "
                                          f"{len(report.unchanged)} unchanged. Protected regions were kept.\n")
        return True

    def open_mods(self) -> None:
        if self.workspace:
            ModsDialog(self.workspace, self.settings, self).exec()

    def open_release(self) -> None:
        if self.workspace and self.regenerate(quiet=True):
            ReleaseDialog(self.workspace, self.settings, self).exec()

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
        CrashDialog(self.workspace, self.settings, texts, instance, self).exec()

    # ============================================================ elements
    def _refresh_elements(self, select: str | None = None) -> None:
        self.elements_list.clear()
        if not self.workspace:
            return
        try:
            elements = self.workspace.element_store.load_all()
        except ElementError as exc:
            self.consoles.append("build", f"[studio] {exc}\n")
            elements = []
        icons = {"block": "■", "item": "◆", "recipe": "⚒", "sound": "♪", "event": "⚡", "screen": "▭",
                 "packet": "⇄", "mixin": "✎", "ore": "⛏"}
        for element in elements:
            tab = CREATIVE_TABS.get(element.creative_tab, element.creative_tab)
            label = element.display_name if element.type in ("item", "block", "sound") else element.name
            item = QListWidgetItem(f"{icons.get(element.type, '•')}  {label}")
            tip = f"{element.type}: {self.workspace.project.mod_id}:{element.name}"
            if element.type in ("item", "block"):
                tip += f"\nCreative tab: {tab}"
                if element.custom_model:
                    tip += "\nCustom 3D model"
            item.setToolTip(tip)
            item.setData(Qt.UserRole, element)
            self.elements_list.addItem(item)
            if element.name == select:
                self.elements_list.setCurrentItem(item)
        self._watch_models(elements)
        self._update_enabled()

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
            self.consoles.append("build", f"[studio] Model updated from Blockbench: {', '.join(updated)}.\n")
            if any(self.processes.is_running(i.key) for i in GAME_INSTANCES) and not self.processes.is_running("build"):
                self.hot_reload_assets()
        # Files saved by replacing them drop out of the watch list; add them back.
        self._watch_models(elements)

    def _selected_element(self) -> Element | None:
        item = self.elements_list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def add_element(self, kind: str) -> None:
        if self.workspace:
            self._open_element_dialog(kind, None)

    def edit_element(self) -> None:
        element = self._selected_element()
        if self.workspace and element:
            self._open_element_dialog(element.type, element)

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
            hint = "Press Hot-Reload Assets && Data (or /reload) to load it into a running server."
        elif kind == "sound":
            dialog = SoundDialog(store, element, self)
            if dialog.exec() != QDialog.Accepted:
                return
            saved = dialog.sound()
            hint = "Press Hot-Reload Assets && Data, then F3+T in the game, to hear it."
        elif kind in ("event", "screen", "packet", "mixin", "ore"):
            try:
                existing = store.load_all()
            except ElementError:
                existing = []
            screens = [e.name for e in existing if e.type == "screen"]
            content = [e.name for e in existing if e.type in ("item", "block")]
            blocks = [e.name for e in existing if e.type == "block"]
            dialog = {
                "event": lambda: EventEditor(store, screens, content, element, self),
                "screen": lambda: ScreenDesigner(store, screens, element, self),
                "packet": lambda: PacketDialog(store, element, self),
                "mixin": lambda: MixinDialog(store, element, self),
                "ore": lambda: OreDialog(store, blocks, element, self),
            }[kind]()
            if dialog.exec() != QDialog.Accepted:
                return
            saved = {"event": lambda: dialog.graph(), "screen": lambda: dialog.screen()}.get(kind, dialog.element)()
            hint = "Code changes need a game restart (or Hot-Swap for small changes inside methods)."
            if kind == "ore":
                hint = "Ores appear in new chunks after a restart; Try in Game places one vein near you."
        else:
            dialog = ElementDialog(store, kind, element, self)
            if dialog.exec() != QDialog.Accepted:
                return
            saved = dialog.element()
            hint = "Stop the game and launch it again to see it (new items and blocks need a restart)."
        if self.regenerate(quiet=True):
            verb = "Updated" if element else "Added"
            self.consoles.append("build", f"[studio] {verb} {saved.type} {self.workspace.project.mod_id}:{saved.name}. "
                                          f"{hint}\n")
            self.consoles.show_instance("build")
        self._refresh_elements(select=saved.name)

    def delete_element(self) -> None:
        element = self._selected_element()
        if not (self.workspace and element):
            return
        if not self._confirm("Delete", f"Delete {element.display_name} ({element.name})? "
                                       "Save Checkpoint first if you may want it back."):
            return
        self.workspace.element_store.delete(element.name)
        if self.regenerate(quiet=True):
            self.consoles.append("build", f"[studio] Deleted {element.type} {element.name}.\n")
        self._refresh_elements()

    def give_element(self) -> None:
        element = self._selected_element()
        if not (self.workspace and element):
            return
        full = f"{self.workspace.project.mod_id}:{element.name}"
        if element.type == "sound":
            self.send_commands([f"execute as @a at @s run playsound {full} master @s"])
            return
        if element.type == "recipe":
            self.send_commands([f"recipe give @a {full}"])
            return
        if element.type == "ore":
            self.send_commands([f"execute at @a run place feature {full} ~2 ~-3 ~2"])
            return
        count = 64 if element.type == "block" else getattr(element, "stack_size", 64)
        self.send_commands([f"give @a {full} {count}"])

    def open_folder(self) -> None:
        if self.workspace:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.workspace.root)))

    def open_settings(self) -> None:
        SettingsDialog(self.settings, self).exec()
        self._jbr_cache.clear()

    def _first_run_jdk_check(self) -> None:
        if any(self.settings.jdk_paths.values()):
            return
        filled = jdk.auto_fill_settings(self.settings)
        if filled:
            self.settings.save()
            self.consoles.append("build", "[studio] Found JDKs: " + ", ".join(f"Java {m} at {p}" for m, p in filled.items()) + "\n")
        else:
            self.consoles.append("build", "[studio] No JDKs found. Open Settings to set the Java 25 path "
                                          "(a JetBrains Runtime 25 enables full hot-swap).\n")

    # ================================================================ running
    def _java(self) -> tuple[Path, bool] | None:
        assert self.workspace
        try:
            _major, home = jdk.jdk_for_minecraft(self.settings, self.workspace.project.mc_version)
        except jdk.JdkNotConfigured as exc:
            QMessageBox.warning(self, "Java not set", str(exc))
            self.open_settings()
            return None
        key = str(home)
        if key not in self._jbr_cache:
            info = jdk.probe_jdk(home)
            self._jbr_cache[key] = bool(info and info["jbr"])
        jbr = self.settings.use_jbr_enhanced_redefinition and self._jbr_cache[key]
        return home, jbr

    def run_build(self, tasks: list[str], after: Callable[[int], None] | None = None) -> None:
        if not self.workspace or self.processes.is_running("build"):
            return
        java = self._java()
        if not java:
            return
        home, jbr = java
        self._after_build = after
        argv = launcher.gradle_command(self.workspace.root, tasks, self.settings, debug=False, jbr=jbr)
        self.consoles.show_instance("build")
        self.processes.start("build", argv, self.workspace.root, home)

    def launch(self, instance: launcher.Instance) -> None:
        if not self.workspace:
            return
        if instance is SERVER and not self._server_eula_ok():
            return
        java = self._java()
        if not java:
            return
        home, jbr = java
        if not self.processes.running_keys():
            self._last_swap = time.time()
        if instance in GAME_INSTANCES:
            loaded = Loadout(self.workspace.root).sync(instance.key)
            if loaded:
                self.consoles.append(instance.key, f"[studio] Extra mods: {', '.join(loaded)}\n")
        join = ""
        if instance in (CLIENT1, CLIENT2) and self.settings.auto_join_server and self.processes.is_running(SERVER.key):
            join = launcher.join_address(self.settings)
        argv = launcher.gradle_command(self.workspace.root, [instance.task], self.settings, debug=True, jbr=jbr, join=join)
        self.consoles.show_instance(instance.key)
        self.processes.start(instance.key, argv, self.workspace.root, home)

    def launch_pair(self) -> None:
        """Start the server, then both clients once the server reports it is ready."""
        if not self._server_eula_ok():
            return
        self._pair_pending = True
        if self.processes.is_running(SERVER.key):
            self._start_pair_clients()
        else:
            self.launch(SERVER)
            self.consoles.append("server", "[studio] Clients will start when the server is ready.\n")

    def _start_pair_clients(self) -> None:
        self._pair_pending = False
        for client in (CLIENT1, CLIENT2):
            if not self.processes.is_running(client.key):
                self.launch(client)
        if self.settings.auto_join_server:
            self.consoles.append("server", "[studio] Both clients will join the server on their own.\n")
        else:
            self.consoles.append("server", "[studio] In each client: Multiplayer > Direct Connection > localhost\n")

    def _server_eula_ok(self) -> bool:
        assert self.workspace
        eula = self.workspace.root / "run" / "server" / "eula.txt"
        if eula.exists() and "eula=true" in eula.read_text(encoding="utf-8", errors="ignore"):
            return True
        answer = QMessageBox.question(
            self, "Minecraft EULA",
            "The test server needs you to accept the Minecraft EULA (https://aka.ms/MinecraftEULA).\n\nDo you accept it?",
        )
        if answer != QMessageBox.Yes:
            return False
        self.workspace.provision_run_dirs(self.settings, accept_eula=True)
        return True

    def _on_output(self, key: str, text: str) -> None:
        self.consoles.append(key, text)
        if key == SERVER.key and self._pair_pending and "Done (" in text:
            self._start_pair_clients()

    def _set_running(self, key: str, running: bool) -> None:
        self.consoles.set_running(key, running)

    def _on_finished(self, key: str, code: int) -> None:
        self._set_running(key, False)
        if key == SERVER.key:
            self._pair_pending = False
        if key == "build":
            callback, self._after_build = self._after_build, None
            if callback:
                callback(code)
            elif code == 0:
                self.consoles.append("build", "[studio] Build succeeded. Use Mark Working Build to tag it.\n")
        if code not in (0, 15, 143) and key in INSTANCES:
            self.consoles.append(key, "[studio] It stopped with an error. Press Explain Crash for a plain-words reading.\n")

    # ============================================================ hot reload
    def hot_reload_assets(self) -> None:
        def done(code: int) -> None:
            if code != 0:
                return
            if self.processes.is_running(SERVER.key):
                self.send_commands(["reload"])
            if any(self.processes.is_running(c.key) for c in (CLIENT1, CLIENT2)):
                self.consoles.append("build", "[studio] Resources rebuilt. Press F3+T in each client to reload textures and models.\n")

        self.run_build(["processResources"], after=done)

    def hot_swap(self) -> None:
        assert self.workspace
        running = [i for i in GAME_INSTANCES if self.processes.is_running(i.key)]
        if not running:
            QMessageBox.information(self, "Hot-swap", "Launch a client or the server first.")
            return
        started = time.time()

        def done(code: int) -> None:
            if code != 0:
                self.consoles.append("build", "[studio] compileJava failed; nothing was swapped.\n")
                return
            classes_root = self.workspace.classes_output_dir()
            changed = jdwp.changed_class_files(classes_root, self._last_swap)
            if not changed:
                self.consoles.append("build", "[studio] No changed classes since the last swap.\n")
                return
            for instance in running:
                port = launcher.debug_port(self.settings, instance)
                try:
                    result = jdwp.hotswap(port, classes_root, changed)
                    self.consoles.append(instance.key, f"[studio] Hot-swapped {len(result.redefined)} class(es): "
                                                       f"{', '.join(result.redefined) or 'none loaded yet'}\n")
                except Exception as exc:  # noqa: BLE001
                    self.consoles.append(instance.key, f"[studio] Hot-swap failed on port {port}: {exc}\n"
                                                       "[studio] New items, blocks or registry entries need a restart.\n")
            self._last_swap = started

        self.run_build(["compileJava"], after=done)

    # ============================================================= dev bar
    def _send_typed_command(self) -> None:
        text = self.command_input.text().strip()
        if text:
            self.send_commands([text])
            self.command_input.clear()

    def send_commands(self, commands: list[str]) -> None:
        if not self.processes.is_running(SERVER.key):
            self.consoles.append("server", "[studio] Start the server to use the dev command bar.\n")
            self.consoles.show_instance("server")
            return
        try:
            with RconClient("127.0.0.1", self.settings.rcon_port, self.settings.rcon_password, timeout=3) as rcon:
                for command in commands:
                    reply = rcon.command(command)
                    self.consoles.append("server", f"[rcon] /{command}\n" + (f"{reply}\n" if reply else ""))
        except Exception as exc:  # noqa: BLE001
            self.consoles.append("server", f"[rcon] {exc}\n")
        self.consoles.show_instance("server")

    # ================================================================== git
    def _refresh_history(self) -> None:
        self.history.clear()
        if not self.snapshots:
            return
        for cp in self.snapshots.history():
            label = f"{'✓ ' if cp.is_working else ''}{cp.when:%m-%d %H:%M}  {cp.message}"
            item = QListWidgetItem(label)
            item.setToolTip(cp.sha)
            self.history.addItem(item)

    def save_checkpoint(self) -> None:
        if not self.snapshots:
            return
        message, ok = QInputDialog.getText(self, "Save Checkpoint", "Describe this checkpoint (optional):")
        if not ok:
            return
        sha = self.snapshots.save_checkpoint(message.strip() or None)
        self.consoles.append("build", f"[git] {'Saved checkpoint ' + sha[:8] if sha else 'Nothing changed since the last checkpoint'}\n")
        self._refresh_history()

    def mark_working(self) -> None:
        if self.snapshots:
            sha = self.snapshots.mark_working()
            self.consoles.append("build", f"[git] Marked {sha[:8]} as the last working build\n")
            self._refresh_history()

    def _confirm(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text) == QMessageBox.Yes

    def revert_checkpoint(self) -> None:
        if self.snapshots and self._confirm("Revert", "Discard every change since the last checkpoint?"):
            try:
                self.snapshots.revert_to_last_checkpoint()
                self.consoles.append("build", "[git] Reverted to the last checkpoint\n")
            except Exception as exc:  # noqa: BLE001
                QMessageBox.warning(self, "Revert", str(exc))
            self._refresh_history()

    def revert_working(self) -> None:
        if self.snapshots and self._confirm("Revert", "Go back to the last build marked as working? Later checkpoints stay in Git history."):
            try:
                sha = self.snapshots.revert_to_last_working()
                self.consoles.append("build", f"[git] Reverted to working build {sha[:8]}\n")
            except Exception as exc:  # noqa: BLE001
                QMessageBox.warning(self, "Revert", str(exc))
            self._refresh_history()

    # ============================================================== closing
    def closeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if self.processes.running_keys() and not self._confirm("Quit", "Stop the running game and build processes and quit?"):
            event.ignore()
            return
        self.processes.stop_all()
        event.accept()
