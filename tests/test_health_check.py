from modstudio.core import health_check, pixel_art
from modstudio.core.designers import OreElement
from modstudio.core.elements import BlockElement, ElementStore, ItemElement


def test_performance_checks_find_heavy_things(tmp_path):
    store = ElementStore(tmp_path)
    big = tmp_path / "big.png"
    big.write_bytes(pixel_art.encode_png([[(255, 0, 0, 255)] * 256 for _ in range(256)]))
    store.save(ItemElement("huge", "Huge"), texture_source=big)
    store.save(OreElement("lots", "", block="minecraft:stone", vein_size=30, veins_per_chunk=40, min_y=0, max_y=10))
    titles = [c.title for c in health_check.performance_checks(store, store.load_all())]
    assert any("very big picture" in t for t in titles) and any("a lot of ore" in t for t in titles)
    assert health_check.performance_checks(ElementStore(tmp_path / "x"), [])[0].level == "good"


def test_tick_reports():
    new = health_check.parse_tick_report("Average time per tick: 3.2ms (Target: 50.0ms)")
    assert new.verdict.level == "good"
    old = health_check.parse_tick_report("Stopped tick profiling after 10.00 seconds and 120 ticks (12.00 ticks per second)")
    assert old.verdict.level == "warn"
    assert health_check.measure_commands("1.20.1") == ("debug start", "debug stop")
    assert health_check.measure_commands("1.21.1") == ("tick query", "tick query")


def test_compat_checks(tmp_path):
    class P:
        description = ""
    store = ElementStore(tmp_path)
    glass = tmp_path / "glass.png"
    glass.write_bytes(pixel_art.encode_png([[(200, 200, 255, 90)] * 16 for _ in range(16)]))
    store.save(BlockElement("glassy", "Glassy"), texture_source=glass)
    store.save(ItemElement("glassy_item", "Glassy"))
    titles = [c.title for c in health_check.compat_checks(P(), store, store.load_all(), tmp_path)]
    assert any("description" in t for t in titles)
    assert any("see-through" in t for t in titles)
    assert any("Two things" in t for t in titles)
    assert [m.slug for m in health_check.popular_for("forge")] == ["jei", "emi", "jade", "ferrite-core"]


def test_log_problems():
    log = "[main/INFO]: fine\n[main/ERROR]: jei failed to load mymod:ruby recipe\n[x/ERROR]: other thing"
    assert health_check.log_problems(log, ["mymod"]) == ["[main/ERROR]: jei failed to load mymod:ruby recipe"]
