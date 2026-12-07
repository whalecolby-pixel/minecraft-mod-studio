def test_quest_ticks_itself_off(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from modstudio.core import starters
    from modstudio.core.workspace import Project, Workspace
    from modstudio.ui.main_window import CONTENT, MainWindow

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("modstudio.core.jdk.discover_jdks", lambda: [])
    window = MainWindow()
    window.start_tutorial("first_block")
    assert window.quests.quest and window.quests.step == 0
    root = tmp_path / "demo_mod"
    Workspace.create(root, Project("demo_mod", "Demo", "com.example.demo", "1.21.1", "fabric"),
                     window.settings, install_wrapper=False)
    window.open_workspace(root, go_to=CONTENT)
    window.quests.check()
    assert window.quests.step == 2  # project open and on My Mod: on to "add a block"
    starters.add_to(window.workspace.element_store, starters.build("lamp", "Sky", "#5ec8ff"))
    window.quests.check()
    assert window.quests.step == 3  # waiting for Play
    window.quests.skip()
    window.tutorial_flags.add("gave")
    window.quests.check()
    assert window.quests.quest is None and "first_block" in window.settings.tutorials_done
    window.close()
    app.processEvents()
