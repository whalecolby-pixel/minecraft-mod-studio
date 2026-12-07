def test_new_windows_open_from_the_main_window(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from modstudio.core.config_element import ConfigElement
    from modstudio.core.mob_element import MobElement
    from modstudio.core.workspace import Project, Workspace
    from modstudio.ui.backup_dialog import BackupDialog, RestoreDialog
    from modstudio.ui.blocks_editor import BlocksEditor
    from modstudio.ui.config_dialog import ConfigDialog
    from modstudio.ui.health_dialog import HealthDialog
    from modstudio.ui.main_window import CONTENT, MainWindow
    from modstudio.ui.mob_dialog import MobDialog
    from modstudio.ui.port_dialog import PortDialog
    from modstudio.ui.publish_dialog import PublishDialog

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("modstudio.core.jdk.discover_jdks", lambda: [])
    window = MainWindow()
    root = tmp_path / "demo_mod"
    Workspace.create(root, Project("demo_mod", "Demo", "com.example.demo", "1.21.1", "fabric",
                                   loader_versions={"fabric_api": "1"}), window.settings, install_wrapper=False)
    window.open_workspace(root, go_to=CONTENT)
    store = window.workspace.element_store
    store.save(ConfigElement("settings", "Settings", options=[
        {"key": "on", "label": "On", "type": "bool", "default": True}]))
    store.save(MobElement("brute", "Brute"))

    editor = window._event_dialog(store, ["settings"], [], None, ["settings.on"], ["brute"])
    assert isinstance(editor, BlocksEditor)
    editor.drop("new:setting_on", editor.script, 0)
    editor.drop("new:spawn_mob", editor.script[0]["yes"], 0)
    editor.name.setText("check")
    editor._save()
    saved = store.load("check")
    assert [n["kind"] for n in saved.nodes] == ["trigger", "setting_on", "spawn_mob"]
    assert saved.nodes[1]["params"]["setting"] == "settings.on"
    assert window.regenerate(quiet=True)

    for dialog in (HealthDialog(window), BackupDialog(window), RestoreDialog(window.settings, window),
                   PortDialog(window.workspace, window.settings, window), ConfigDialog(store, None, window),
                   MobDialog(store, [], [], "1.21.1", None, window),
                   PublishDialog(window.workspace, window.settings, window)):
        dialog.show()
        app.processEvents()
        dialog.close()
    window.close()
    app.processEvents()
