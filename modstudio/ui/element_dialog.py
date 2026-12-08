"""Item and block editor forms. Saving writes elements/<name>.json (and the texture)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from modstudio.core import bbmodel
from modstudio.core.item_java import DEFAULT_STATS, TOOL_KINDS, TOOL_TIERS
from modstudio.core.elements import (
    CREATIVE_TABS, RARITIES, SOUNDS, TOOL_LEVELS, TOOLS, BlockElement, Element, ElementError, ElementStore,
    ItemElement, default_texture, placeholder_png,
)
from modstudio.ui.model_preview import DisplayDialog, default_model

ITEM_KIND_LABELS = [
    ("plain", "Plain item (gem, ingot, dust...)"),
    ("sword", "Sword"),
    ("pickaxe", "Pickaxe"),
    ("axe", "Axe"),
    ("shovel", "Shovel"),
    ("food", "Food"),
]
TIER_LABELS = {"wood": "Wood", "stone": "Stone", "iron": "Iron", "gold": "Gold", "diamond": "Diamond",
               "netherite": "Netherite"}

# name -> (hardness, resistance, sound, tool, tool_level, requires_tool)
BLOCK_PRESETS = {
    "Custom": None,
    "Like stone": (1.5, 6.0, "stone", "pickaxe", "any", True),
    "Like an ore (needs iron)": (3.0, 3.0, "stone", "pickaxe", "iron", True),
    "Like a metal block": (5.0, 6.0, "metal", "pickaxe", "stone", True),
    "Like planks": (2.0, 3.0, "wood", "axe", "any", False),
    "Like dirt": (0.5, 0.5, "gravel", "shovel", "any", False),
    "Like glass": (0.3, 0.3, "glass", "none", "any", False),
    "Like obsidian": (50.0, 1200.0, "stone", "pickaxe", "diamond", True),
}


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    if slug and not slug[0].isalpha():
        slug = "x_" + slug
    return slug[:64]


class ElementDialog(QDialog):
    def __init__(self, store: ElementStore, kind: str, element: Element | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.store = store
        self.kind = kind
        self.original = element
        self.texture_source: Path | None = None
        # Custom model: a file picked in this dialog (imported on save), or removal of the current one.
        self.model_file: Path | None = None
        self.model_removed = False
        self.display_override: dict | None = None
        self._name_touched = element is not None
        label = "Item" if kind == "item" else "Block"
        self.setWindowTitle(f"Edit {label}: {element.display_name}" if element else f"New {label}")
        self.setMinimumWidth(700)
        e = element or (ItemElement("", "") if kind == "item" else BlockElement("", ""))

        # ---- basics
        self.display_name = QLineEdit(e.display_name)
        self.display_name.setPlaceholderText("Ruby" if kind == "item" else "Block of Ruby")
        self.name = QLineEdit(e.name)
        self.name.setPlaceholderText("ruby" if kind == "item" else "ruby_block")
        self.name.textEdited.connect(lambda _t: setattr(self, "_name_touched", True))
        self.display_name.textEdited.connect(self._suggest_name)
        self.tab = QComboBox()
        for key, title in CREATIVE_TABS.items():
            self.tab.addItem(title, key)
        self.tab.setCurrentIndex(max(0, self.tab.findData(e.creative_tab)))

        self.preview = QLabel()
        self.preview.setFixedSize(64, 64)
        self.preview.setStyleSheet("border: 1px solid #2e3250; border-radius: 10px; background: #0e0f17;")
        choose = QPushButton("Choose PNG…")
        choose.clicked.connect(self._choose_texture)
        self.texture_note = QLabel()
        self.texture_note.setWordWrap(True)
        tex_row = QHBoxLayout()
        tex_row.addWidget(self.preview)
        tex_col = QVBoxLayout()
        paint = QPushButton("Paint it…")
        paint.setObjectName("primary")
        paint.clicked.connect(self._paint_texture)
        tex_buttons = QHBoxLayout()
        tex_buttons.addWidget(paint)
        tex_buttons.addWidget(choose)
        tex_buttons.addStretch(1)
        tex_col.addLayout(tex_buttons)
        tex_col.addWidget(self.texture_note)
        tex_row.addLayout(tex_col, 1)

        basics = QGroupBox(label)
        form = QFormLayout(basics)
        form.addRow("Display name", self.display_name)
        form.addRow("Registry name", self.name)
        form.addRow("Texture", tex_row)
        form.addRow("Creative tab", self.tab)

        layout = QVBoxLayout(self)
        layout.addWidget(basics)

        # ---- kind-specific
        if kind == "item":
            self.stack = QSpinBox()
            self.stack.setRange(1, 99)
            self.stack.setValue(int(e.stack_size))
            self.rarity = QComboBox()
            self.rarity.addItems(RARITIES)
            self.rarity.setCurrentText(e.rarity)
            self.fire = QCheckBox("Survives fire and lava (like netherite)")
            self.fire.setChecked(bool(e.fire_resistant))
            props = QGroupBox("Properties")
            pform = QFormLayout(props)
            pform.addRow("Max stack size", self.stack)
            pform.addRow("Rarity (name colour)", self.rarity)
            pform.addRow("", self.fire)
            layout.addWidget(props)

            self.item_kind = QComboBox()
            for key, text in ITEM_KIND_LABELS:
                self.item_kind.addItem(text, key)
            self.item_kind.setCurrentIndex(max(0, self.item_kind.findData(getattr(e, "item_kind", "plain"))))
            self.tier = QComboBox()
            for key in TOOL_TIERS:
                self.tier.addItem(TIER_LABELS[key], key)
            self.tier.setCurrentIndex(max(0, self.tier.findData(e.tool_tier)))
            self.tier.setToolTip("The material sets how long the tool lasts, how fast it mines and which ores it "
                                 "can break, just like vanilla tools.")
            self.damage = QDoubleSpinBox()
            self.damage.setRange(0, 100)
            self.damage.setSingleStep(0.5)
            self.damage.setValue(float(e.attack_damage))
            self.damage.setToolTip("Extra damage on top of the material's own bonus. A vanilla sword uses 3.")
            self.speed = QDoubleSpinBox()
            self.speed.setRange(-4, 10)
            self.speed.setSingleStep(0.1)
            self.speed.setValue(float(e.attack_speed))
            self.speed.setToolTip("Lower is slower. A vanilla sword uses -2.4, an axe about -3.1.")
            self.nutrition = QSpinBox()
            self.nutrition.setRange(0, 20)
            self.nutrition.setValue(int(e.nutrition))
            self.nutrition.setToolTip("Half drumsticks of hunger filled. Bread fills 5, steak 8.")
            self.saturation = QDoubleSpinBox()
            self.saturation.setRange(0, 5)
            self.saturation.setSingleStep(0.1)
            self.saturation.setValue(float(e.saturation))
            self.saturation.setToolTip("How long you stay full. Bread is 0.6, golden carrot 1.2.")
            self.always_edible = QCheckBox("Can be eaten even when not hungry (like golden apples)")
            self.always_edible.setChecked(bool(e.always_edible))

            kind_box = QGroupBox("What kind of item is it?")
            kform = QFormLayout(kind_box)
            kform.addRow("Kind", self.item_kind)
            self.tool_rows = [("Material", self.tier), ("Attack damage", self.damage), ("Attack speed", self.speed)]
            self.food_rows = [("Food points", self.nutrition), ("Saturation", self.saturation),
                              ("", self.always_edible)]
            for text, widget in self.tool_rows + self.food_rows:
                kform.addRow(text, widget)
            self.kind_form = kform
            layout.insertWidget(layout.indexOf(props), kind_box)
            self._last_kind = self.item_kind.currentData()
            self.item_kind.currentIndexChanged.connect(self._kind_changed)
            self._show_kind_rows()
        else:
            self.preset = QComboBox()
            self.preset.addItems(BLOCK_PRESETS)
            self.preset.currentTextChanged.connect(self._apply_preset)
            self.hardness = QDoubleSpinBox()
            self.hardness.setRange(0, 100)
            self.hardness.setSingleStep(0.5)
            self.hardness.setValue(float(e.hardness))
            self.resistance = QDoubleSpinBox()
            self.resistance.setRange(0, 3600000)
            self.resistance.setValue(float(e.resistance))
            self.sound = QComboBox()
            self.sound.addItems(SOUNDS)
            self.sound.setCurrentText(e.sound)
            self.tool = QComboBox()
            self.tool.addItems(TOOLS)
            self.tool.setCurrentText(e.tool)
            self.tool_level = QComboBox()
            self.tool_level.addItems(TOOL_LEVELS)
            self.tool_level.setCurrentText(e.tool_level)
            self.requires_tool = QCheckBox("Only drops when mined with the right tool")
            self.requires_tool.setChecked(bool(e.requires_tool))
            self.light = QSpinBox()
            self.light.setRange(0, 15)
            self.light.setValue(int(e.light_level))
            props = QGroupBox("Properties")
            pform = QFormLayout(props)
            pform.addRow("Start from", self.preset)
            pform.addRow("Hardness (stone 1.5)", self.hardness)
            pform.addRow("Blast resistance (stone 6)", self.resistance)
            pform.addRow("Sound", self.sound)
            pform.addRow("Best tool", self.tool)
            pform.addRow("Lowest tool tier", self.tool_level)
            pform.addRow("", self.requires_tool)
            pform.addRow("Light level (0-15)", self.light)
            layout.addWidget(props)

            self.drops = QComboBox()
            for key, title in (("self", "Itself"), ("item", "Another item"), ("nothing", "Nothing")):
                self.drops.addItem(title, key)
            self.drops.setCurrentIndex(max(0, self.drops.findData(e.drops)))
            self.drop_item = QLineEdit(e.drop_item)
            self.drop_item.setPlaceholderText("ruby, or minecraft:diamond")
            self.drop_min = QSpinBox()
            self.drop_min.setRange(0, 64)
            self.drop_min.setValue(int(e.drop_min))
            self.drop_max = QSpinBox()
            self.drop_max.setRange(0, 64)
            self.drop_max.setValue(int(e.drop_max))
            amount = QHBoxLayout()
            amount.addWidget(self.drop_min)
            amount.addWidget(QLabel("to"))
            amount.addWidget(self.drop_max)
            self.fortune = QCheckBox("Fortune gives more (like ores)")
            self.fortune.setChecked(bool(e.fortune))
            self.silk_touch = QCheckBox("Silk Touch drops the block itself")
            self.silk_touch.setChecked(bool(e.silk_touch))
            drops = QGroupBox("When broken, drops")
            dform = QFormLayout(drops)
            dform.addRow("Drops", self.drops)
            dform.addRow("Item", self.drop_item)
            dform.addRow("How many", amount)
            dform.addRow("", self.fortune)
            dform.addRow("", self.silk_touch)
            layout.addWidget(drops)
            self.drops.currentIndexChanged.connect(self._update_drops)
            self._update_drops()

        # ---- your own Java class (optional)
        self.java_class = QLineEdit(getattr(e, "java_class", ""))
        self.java_class.setPlaceholderText(".core.CableBlock" if kind == "block" else ".core.NetworkWrenchItem")
        code_box = QGroupBox("Your own code (optional)")
        cform = QFormLayout(code_box)
        cform.addRow("Java class", self.java_class)
        code_note = QLabel("<small>Leave empty for a plain " + ("block" if kind == "block" else "item") + ". "
                           "Name a class you wrote (in the mod's package: CableBlock; under it: .core.CableBlock; "
                           "or the full name) whose constructor takes the Properties, and the studio makes and "
                           "registers it for you. For other constructors, write <i>custom = new ...;</i> in the "
                           "create-" + (e.name or "name") + " region of ModContent.java.</small>")
        code_note.setWordWrap(True)
        cform.addRow(code_note)
        layout.addWidget(code_box)

        # ---- custom 3D model (Blockbench)
        self.model_source = e.model_source
        self.model_note = QLabel()
        self.model_note.setWordWrap(True)
        import_button = QPushButton("Import model…")
        import_button.setToolTip("Import a Blockbench .bbmodel or an exported Java model .json")
        import_button.clicked.connect(self._choose_model)
        self.preview_button = QPushButton("Preview && positions…")
        self.preview_button.clicked.connect(self._preview)
        self.spin_button = QPushButton("Spin in 3D…")
        self.spin_button.clicked.connect(self._spin)
        self.remove_model_button = QPushButton("Use the plain shape")
        self.remove_model_button.clicked.connect(self._remove_model)
        model_buttons = QHBoxLayout()
        for button in (import_button, self.spin_button, self.preview_button, self.remove_model_button):
            model_buttons.addWidget(button)
        model_box = QGroupBox("3D model")
        mlayout = QVBoxLayout(model_box)
        mlayout.addWidget(self.model_note)
        mlayout.addLayout(model_buttons)
        layout.addWidget(model_box)

        hint = QLabel("<small>New items and blocks show up after the game restarts.</small>")
        layout.addWidget(hint)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._show_texture()
        self._show_model()

    # ---------------------------------------------------------------- helpers
    def _suggest_name(self, text: str) -> None:
        if not self._name_touched:
            self.name.setText(_slug(text))

    def _apply_preset(self, preset: str) -> None:
        values = BLOCK_PRESETS.get(preset)
        if not values:
            return
        hardness, resistance, sound, tool, level, requires = values
        self.hardness.setValue(hardness)
        self.resistance.setValue(resistance)
        self.sound.setCurrentText(sound)
        self.tool.setCurrentText(tool)
        self.tool_level.setCurrentText(level)
        self.requires_tool.setChecked(requires)

    def _update_drops(self) -> None:
        other = self.drops.currentData() == "item"
        for widget in (self.drop_item, self.drop_min, self.drop_max, self.fortune, self.silk_touch):
            widget.setEnabled(other)

    # ------------------------------------------------------------ 3D model
    def _has_model(self) -> bool:
        if self.model_file:
            return True
        return bool(self.original and not self.model_removed and self.store.model_for(self.original.name).exists())

    def _show_model(self) -> None:
        if self.model_file:
            note = f"Will import {self.model_file.name} when you save."
        elif self._has_model():
            note = "Custom model"
            if self.model_source:
                note += f" from {self.model_source}. The studio re-imports it whenever you save it in Blockbench."
        else:
            note = ("Plain cube." if self.kind == "block" else "Flat item sprite.") + \
                " Import a Blockbench .bbmodel (or an exported Java model .json) for a custom shape."
        self.model_note.setText(note)
        self.remove_model_button.setEnabled(self._has_model())

    def _choose_model(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose a Blockbench model", str(Path.home()),
                                              "Blockbench or Java model (*.bbmodel *.json)")
        if not path:
            return
        try:
            bbmodel.load_preview(Path(path), self.name.text() or "model")
        except bbmodel.ModelImportError as exc:
            QMessageBox.warning(self, "Cannot import", str(exc))
            return
        self.model_file = Path(path)
        self.model_source = str(Path(path).resolve())
        self.model_removed = False
        self.display_override = None
        self._show_model()

    def _remove_model(self) -> None:
        self.model_file = None
        self.model_removed = True
        self.model_source = ""
        self.display_override = None
        self._show_model()

    def _current_model(self) -> tuple[dict, dict[str, QImage]]:
        name = self.name.text().strip() or "model"
        pngs: dict[str, bytes] = {}
        if self.model_file:
            model, pngs = bbmodel.load_preview(self.model_file, name)
        elif self._has_model():
            name = self.original.name
            model = json.loads(self.store.model_for(name).read_text(encoding="utf-8"))
        else:
            model = default_model(self.kind, "{TEX}" + name)
        images: dict[str, QImage] = {}
        for value in model.get("textures", {}).values():
            if not value.startswith("{TEX}"):
                continue
            tex = value[len("{TEX}"):]
            image = QImage()
            if tex in pngs:
                image.loadFromData(pngs[tex])
            elif tex == name and self.texture_source:
                image.load(str(self.texture_source))
            elif self.store.texture_for(tex).exists():
                image.load(str(self.store.texture_for(tex)))
            else:
                image.loadFromData(placeholder_png(tex, self.kind))
            images[value] = image
        if self.display_override is not None:
            model["display"] = self.display_override
        return model, images

    def _spin(self) -> None:
        from modstudio.ui.model_preview import ModelViewer

        try:
            model, images = self._current_model()
        except (bbmodel.ModelImportError, OSError, ValueError) as exc:
            QMessageBox.warning(self, "Cannot preview", str(exc))
            return
        ModelViewer(self.display_name.text() or self.name.text() or "model", model, images, self).exec()

    def _preview(self) -> None:
        try:
            model, images = self._current_model()
        except (bbmodel.ModelImportError, OSError, ValueError) as exc:
            QMessageBox.warning(self, "Cannot preview", str(exc))
            return
        dialog = DisplayDialog(model, images, self)
        if dialog.exec() == QDialog.Accepted:
            if self._has_model():
                self.display_override = dialog.result_display()
            else:
                QMessageBox.information(self, "Positions", "Positions are saved for imported models only. "
                                        "Plain blocks and items use Minecraft's usual positions.")

    def _choose_texture(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose a texture", str(Path.home()), "PNG images (*.png)")
        if path:
            self.texture_source = Path(path)
            self._show_texture()

    def _current_image(self) -> QImage:
        image = QImage()
        if self.texture_source:
            image.load(str(self.texture_source))
        elif self.original and self.store.texture_for(self.original.name).exists():
            image.load(str(self.store.texture_for(self.original.name)))
        return image

    def _paint_texture(self) -> None:
        import tempfile

        from modstudio.ui.texture_painter import TexturePainter

        painter = TexturePainter(self._current_image(), "Paint the texture", self)
        if painter.exec() != QDialog.Accepted:
            return
        folder = Path(tempfile.mkdtemp(prefix="modstudio-paint-"))
        target = folder / f"{self.name.text().strip() or 'texture'}.png"
        painter.save_to(target)
        self.texture_source = target
        self._show_texture()

    def _show_texture(self) -> None:
        image = QImage()
        if self.texture_source:
            image.load(str(self.texture_source))
            note = self.texture_source.name
        elif self.original and self.store.texture_for(self.original.name).exists():
            image.load(str(self.store.texture_for(self.original.name)))
            note = "Current texture"
        else:
            if hasattr(self, "item_kind"):
                draft = ItemElement(self.name.text() or "new", "", item_kind=self.item_kind.currentData())
                image.loadFromData(default_texture(draft))
            else:
                image.loadFromData(placeholder_png(self.name.text() or "new", self.kind))
            note = "Placeholder. Pick a 16x16 PNG (any square size works)."
        if not image.isNull() and (image.width() != image.height()):
            note += "  ⚠ Not square: Minecraft expects a square texture."
        self.preview.setPixmap(QPixmap.fromImage(image).scaled(64, 64, Qt.KeepAspectRatio, Qt.FastTransformation))
        self.texture_note.setText(note)

    def _show_kind_rows(self) -> None:
        kind = self.item_kind.currentData()
        for _, widget in self.tool_rows:
            self.kind_form.setRowVisible(widget, kind in TOOL_KINDS)
        for _, widget in self.food_rows:
            self.kind_form.setRowVisible(widget, kind == "food")
        # Tools wear out, so they never stack.
        self.stack.setEnabled(kind not in TOOL_KINDS)

    def _kind_changed(self) -> None:
        kind = self.item_kind.currentData()
        if kind in TOOL_KINDS and kind != self._last_kind:
            damage, speed = DEFAULT_STATS[kind]
            self.damage.setValue(damage)
            self.speed.setValue(speed)
        self._last_kind = kind
        self._show_kind_rows()
        self._show_texture()

    def element(self) -> Element:
        common = dict(name=self.name.text().strip(), display_name=self.display_name.text().strip(),
                      creative_tab=self.tab.currentData())
        if self.kind == "item":
            return ItemElement(**common, stack_size=self.stack.value(), rarity=self.rarity.currentText(),
                               fire_resistant=self.fire.isChecked(), model_source=self.model_source,
                               item_kind=self.item_kind.currentData(), tool_tier=self.tier.currentData(),
                               attack_damage=round(self.damage.value(), 2), attack_speed=round(self.speed.value(), 2),
                               nutrition=self.nutrition.value(), saturation=round(self.saturation.value(), 2),
                               always_edible=self.always_edible.isChecked(),
                               java_class=self.java_class.text().strip())
        return BlockElement(**common, hardness=round(self.hardness.value(), 2),
                            resistance=round(self.resistance.value(), 2), sound=self.sound.currentText(),
                            tool=self.tool.currentText(), tool_level=self.tool_level.currentText(),
                            requires_tool=self.requires_tool.isChecked(), light_level=self.light.value(),
                            drops=self.drops.currentData(), drop_item=self.drop_item.text().strip(),
                            drop_min=self.drop_min.value(), drop_max=self.drop_max.value(),
                            fortune=self.fortune.isChecked(), silk_touch=self.silk_touch.isChecked(),
                            model_source=self.model_source, java_class=self.java_class.text().strip())

    def _save(self) -> None:
        if self.model_file:
            self.model_source = str(self.model_file.resolve())
        element = self.element()
        try:
            self.store.save(element, self.texture_source, old_name=self.original.name if self.original else None)
            if self.model_removed and not self.model_file:
                self.store.remove_model(element.name)
            if self.model_file:
                bbmodel.import_model(self.model_file, element.name, self.store.dir)
            if self.display_override is not None and self.store.model_for(element.name).exists():
                path = self.store.model_for(element.name)
                model = json.loads(path.read_text(encoding="utf-8"))
                model["display"] = self.display_override
                path.write_text(json.dumps(model, indent=2) + "\n", encoding="utf-8")
        except (ElementError, bbmodel.ModelImportError, OSError) as exc:
            QMessageBox.warning(self, "Cannot save", str(exc))
            return
        self.accept()
