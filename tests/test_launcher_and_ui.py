from pathlib import Path

from modstudio.core import launcher
from modstudio.core.settings import Settings


def test_gradle_command_flags(tmp_path):
    settings = Settings(client1_username="Alex", client2_username="Steve")
    argv = launcher.gradle_command(tmp_path, ["runClient1"], settings, debug=True, jbr=True)
    assert Path(argv[0]).name in ("gradlew", "cmd.exe")
    assert "runClient1" in argv
    assert "-Pmodstudio.client1.username=Alex" in argv
    assert "-Pmodstudio.client2.username=Steve" in argv
    assert "-Pmodstudio.debug=true" in argv and "-Pmodstudio.jbr=true" in argv


def test_main_window_smoke(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from modstudio.app import apply_dark_theme
    from modstudio.core.workspace import Project, Workspace
    from modstudio.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    apply_dark_theme(app)
    monkeypatch.setattr("modstudio.core.jdk.discover_jdks", lambda: [])
    window = MainWindow()
    assert not window.btn_build.isEnabled()

    root = tmp_path / "demo_mod"
    Workspace.create(root, Project("demo_mod", "Demo", "com.example.demo", "26.1.1", "fabric"),
                     window.settings, install_wrapper=False)
    window.open_workspace(root)
    assert window.btn_build.isEnabled()
    assert "Demo" in window.project_label.text()
    window.close()


def test_join_flag(tmp_path):
    settings = Settings(server_port=25570)
    argv = launcher.gradle_command(tmp_path, ["runClient1"], settings, join=launcher.join_address(settings))
    assert "-Pmodstudio.join=localhost:25570" in argv
    assert "-Pmodstudio.join=" in launcher.gradle_command(tmp_path, ["runClient1"], settings)


def test_element_dialog_and_list(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from modstudio.core.elements import BlockElement
    from modstudio.core.workspace import Project, Workspace
    from modstudio.ui.element_dialog import ElementDialog
    from modstudio.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("modstudio.core.jdk.discover_jdks", lambda: [])
    window = MainWindow()
    root = tmp_path / "demo_mod"
    ws = Workspace.create(root, Project("demo_mod", "Demo", "com.example.demo", "26.1.1", "fabric"),
                          window.settings, install_wrapper=False)

    dialog = ElementDialog(ws.element_store, "item")
    dialog.display_name.setText("Magic Ruby")
    dialog._suggest_name("Magic Ruby")
    assert dialog.name.text() == "magic_ruby"
    dialog.stack.setValue(16)
    dialog._save()
    assert dialog.result() == ElementDialog.Accepted
    assert ws.element_store.load("magic_ruby").stack_size == 16

    block = ElementDialog(ws.element_store, "block")
    block.display_name.setText("Ruby Ore")
    block.name.setText("ruby_ore")
    block.preset.setCurrentText("Like an ore (needs iron)")
    assert block.tool_level.currentText() == "iron"
    block._save()
    assert isinstance(ws.element_store.load("ruby_ore"), BlockElement)

    window.open_workspace(root)
    assert window.elements_list.count() == 2
    assert not window.btn_give.isEnabled()
    window.elements_list.setCurrentRow(0)
    assert window.btn_give.isEnabled() and window.btn_edit_element.isEnabled()
    window.close()
