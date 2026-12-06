"""Item and block editor forms. Saving writes elements/<name>.json (and the texture)."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from modstudio.core.elements import (
    CREATIVE_TABS, RARITIES, SOUNDS, TOOL_LEVELS, TOOLS, BlockElement, Element, ElementError, ElementStore,
    ItemElement, placeholder_png,
)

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
        self._name_touched = element is not None
        label = "Item" if kind == "item" else "Block"
        self.setWindowTitle(f"Edit {label}: {element.display_name}" if element else f"New {label}")
        self.setMinimumWidth(520)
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
        self.preview.setStyleSheet("border: 1px solid #555; background: #2b2b2b;")
        choose = QPushButton("Choose PNG…")
        choose.clicked.connect(self._choose_texture)
        self.texture_note = QLabel()
        self.texture_note.setWordWrap(True)
        tex_row = QHBoxLayout()
        tex_row.addWidget(self.preview)
        tex_col = QVBoxLayout()
        tex_col.addWidget(choose)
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

        hint = QLabel("<small>New items and blocks show up after the game restarts.</small>")
        layout.addWidget(hint)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._show_texture()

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

    def _choose_texture(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose a texture", str(Path.home()), "PNG images (*.png)")
        if path:
            self.texture_source = Path(path)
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
            image.loadFromData(placeholder_png(self.name.text() or "new", self.kind))
            note = "Placeholder. Pick a 16x16 PNG (any square size works)."
        if not image.isNull() and (image.width() != image.height()):
            note += "  ⚠ Not square: Minecraft expects a square texture."
        self.preview.setPixmap(QPixmap.fromImage(image).scaled(64, 64, Qt.KeepAspectRatio, Qt.FastTransformation))
        self.texture_note.setText(note)

    def element(self) -> Element:
        common = dict(name=self.name.text().strip(), display_name=self.display_name.text().strip(),
                      creative_tab=self.tab.currentData())
        if self.kind == "item":
            return ItemElement(**common, stack_size=self.stack.value(), rarity=self.rarity.currentText(),
                               fire_resistant=self.fire.isChecked())
        return BlockElement(**common, hardness=round(self.hardness.value(), 2),
                            resistance=round(self.resistance.value(), 2), sound=self.sound.currentText(),
                            tool=self.tool.currentText(), tool_level=self.tool_level.currentText(),
                            requires_tool=self.requires_tool.isChecked(), light_level=self.light.value())

    def _save(self) -> None:
        try:
            self.store.save(self.element(), self.texture_source, old_name=self.original.name if self.original else None)
        except (ElementError, OSError) as exc:
            QMessageBox.warning(self, "Cannot save", str(exc))
            return
        self.accept()
