import json

from modstudio.core import porting
from modstudio.core.designers import PacketElement
from modstudio.core.elements import ItemElement
from modstudio.core.settings import Settings
from modstudio.core.workspace import Project, Workspace


def _workspace(tmp_path, mc="1.21.1", loader="neoforge"):
    lv = {"neoforge": "21.1.1", "fabric_api": "0.1", "forge": "1.20.1-47.1.0"}
    ws = Workspace.create(tmp_path / "mymod", Project(mod_id="mymod", name="My Mod", package="com.ex.mymod",
                                                      mc_version=mc, loader=loader, loader_versions=lv),
                          Settings(), install_wrapper=False)
    ws.element_store.save(ItemElement("ruby", "Ruby", item_kind="sword"))
    ws.regenerate(Settings())
    return ws


def test_port_copies_and_regenerates(tmp_path):
    ws = _workspace(tmp_path)
    content = next(ws.root.rglob("ModContent.java"))
    text = content.read_text().replace("// <protected-region id=\"content-members\">\n",
                                       "// <protected-region id=\"content-members\">\n    static int custom = 1;\n")
    content.write_text(text)
    plan = porting.plan(ws, "1.20.1", "fabric")
    assert plan.ok and plan.custom_code == [content.relative_to(ws.root).as_posix()]
    target = tmp_path / "ported"
    new = porting.port(ws, "1.20.1", "fabric", target, Settings(), install_wrapper=False,
                       loader_versions={"fabric_api": "0.92.0+1.20.1"})
    assert new.project.mc_version == "1.20.1" and new.project.loader == "fabric"
    assert (target / "src/main/resources/fabric.mod.json").exists()
    assert not list(target.rglob("neoforge.mods.toml"))
    ported = next(target.rglob("ModContent.java")).read_text()
    assert "static int custom = 1;" in ported and "new SwordItem(Tiers.IRON" in ported
    assert json.loads((ws.root / "modstudio.json").read_text())["mc_version"] == "1.21.1"  # original untouched


def test_plan_flags_what_cannot_move(tmp_path):
    ws = _workspace(tmp_path)
    ws.element_store.save(PacketElement("ping", "", fields=[{"name": "n", "type": "int"}]))
    plan = porting.plan(ws, "1.20.1", "forge")
    assert not plan.ok and plan.unsupported == ["Packet"]
