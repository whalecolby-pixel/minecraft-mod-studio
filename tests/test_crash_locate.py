from modstudio.core import crash
from modstudio.core.config_element import ConfigElement

TRACE = """java.lang.NullPointerException: Cannot invoke "net.minecraft.world.entity.player.Player.getName()" because "player" is null
\tat net.minecraft.server.Something.tick(Something.java:10)
\tat com.ex.mymod.client.SettingsScreen.init(SettingsScreen.java:42)
\tat com.ex.mymod.ModEvents.onUse(ModEvents.java:7)
"""


def test_points_at_the_first_frame_in_the_mod(tmp_path):
    source = tmp_path / "src/main/java/com/ex/mymod/client/SettingsScreen.java"
    source.parent.mkdir(parents=True)
    source.write_text("class SettingsScreen {}")
    report = crash.analyze(crash.CrashReport("console", TRACE))
    crash.locate(report, tmp_path, "com.ex.mymod", [ConfigElement("settings", "S", options=[])])
    first = report.findings[0]
    assert "SettingsScreen.java line 42" in first.title
    assert ("Open SettingsScreen.java at line 42", "code:src/main/java/com/ex/mymod/client/SettingsScreen.java:42") \
        in first.actions
    assert ("Edit settings in the studio", "element:settings") in first.actions
    assert any("null" in f.title for f in report.findings)


def test_compile_errors_open_the_file(tmp_path):
    path = tmp_path / "src/main/java/com/ex/mymod/ModContent.java"
    text = f"{path}:12: error: cannot find symbol\n"
    report = crash.locate(crash.analyze(crash.CrashReport("build", text)), tmp_path, "com.ex.mymod")
    assert report.findings[0].actions[0] == ("Open ModContent.java at line 12",
                                             "code:src/main/java/com/ex/mymod/ModContent.java:12")


def test_pattern_buttons():
    report = crash.analyze(crash.CrashReport("x", "java.net.BindException: Address already in use"))
    assert ("Stop everything", "stop_all") in report.findings[0].actions
