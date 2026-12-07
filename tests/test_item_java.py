from modstudio.core import item_java
from modstudio.core.elements import ItemElement

SWORD = ItemElement("s", "S", item_kind="sword", tool_tier="diamond", attack_damage=4, attack_speed=-2.4)
AXE = ItemElement("a", "A", item_kind="axe", tool_tier="iron", attack_damage=6, attack_speed=-3.1)
FOOD = ItemElement("f", "F", item_kind="food", nutrition=6, saturation=0.8, always_edible=True)


def test_tool_api_eras():
    assert item_java.tool_api("1.20.1") == "tier_ctor"
    assert item_java.tool_api("1.20.6") == "tier_attrs"
    assert item_java.tool_api("1.21.4") == "material_ctor"
    assert item_java.tool_api("1.21.5") == "props"
    assert item_java.tool_api("26.1.2") == "props"


def test_sword_code_per_version():
    assert item_java.new_item(SWORD, "p", "1.20.1") == "new SwordItem(Tiers.DIAMOND, 4, -2.4f, p)"
    assert item_java.new_item(SWORD, "p", "1.21.1") == (
        "new SwordItem(Tiers.DIAMOND, p.attributes(SwordItem.createAttributes(Tiers.DIAMOND, 4, -2.4f)))")
    assert item_java.new_item(SWORD, "p", "1.21.3") == "new SwordItem(ToolMaterial.DIAMOND, 4.0f, -2.4f, p)"
    assert item_java.new_item(SWORD, "p", "1.21.5") == "new Item(p.sword(ToolMaterial.DIAMOND, 4.0f, -2.4f))"
    assert item_java.new_item(AXE, "p", "26.1.2") == "new AxeItem(ToolMaterial.IRON, 6.0f, -3.1f, p)"


def test_tools_do_not_stack_and_food_builder_matches_version():
    assert "stacksTo" not in item_java.props_suffix(SWORD, "1.21.1")
    old = item_java.props_suffix(FOOD, "1.20.1")
    assert ".saturationMod(0.8f).alwaysEat()" in old and ".stacksTo(64)" in old
    assert ".saturationModifier(0.8f).alwaysEdible()" in item_java.props_suffix(FOOD, "1.21.1")


def test_imports_only_what_exists():
    assert "import net.minecraft.world.item.SwordItem;" not in item_java.imports([SWORD], "1.21.5")
    assert "import net.minecraft.world.item.Tiers;" in item_java.imports([SWORD], "1.20.1")
    assert "import net.minecraft.world.item.DiggerItem;" in item_java.imports([AXE], "1.20.6")
    assert "import net.minecraft.world.food.FoodProperties;" in item_java.imports([FOOD], "26.1.2")
    assert item_java.imports([ItemElement("x", "X")], "1.21.1") == []


def test_tools_validate():
    assert SWORD.validate() == []
    assert ItemElement("x", "X", item_kind="laser").validate()
    assert ItemElement("x", "X", item_kind="sword", tool_tier="cheese").validate()
    assert ItemElement("x", "X", item_kind="food", nutrition=99).validate()
