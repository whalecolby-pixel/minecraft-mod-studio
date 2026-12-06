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
