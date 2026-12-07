"""Mob designer: a mob based on a vanilla one, with its own name, stats, gear and drops."""

from __future__ import annotations

import re

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QVBoxLayout, QWidget,
)

from modstudio.core.elements import ElementError, ElementStore
from modstudio.core.mob_element import BASE_MOBS, MobElement
from modstudio.ui.widgets import button, label

WEAPONS = ["", "minecraft:iron_sword", "minecraft:diamond_sword", "minecraft:netherite_sword", "minecraft:bow",
           "minecraft:crossbow", "minecraft:trident", "minecraft:iron_axe", "minecraft:golden_sword",
           "minecraft:torch"]
HELMETS = ["", "minecraft:iron_helmet", "minecraft:diamond_helmet", "minecraft:golden_helmet",
           "minecraft:leather_helmet", "minecraft:carved_pumpkin", "minecraft:netherite_helmet"]
CHESTPLATES = ["", "minecraft:iron_chestplate", "minecraft:diamond_chestplate", "minecraft:golden_chestplate",
               "minecraft:leather_chestplate", "minecraft:elytra", "minecraft:netherite_chestplate"]


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    if slug and not slug[0].isalpha():
        slug = "x_" + slug
    return slug[:64]


def _item_box(values: list[str], current: str, extra: list[str]) -> QComboBox:
    box = QComboBox()
    box.setEditable(True)
    box.addItems(values + [x for x in extra if x not in values])
    box.setItemText(0, "")
    box.lineEdit().setPlaceholderText("nothing")
    box.setCurrentText(current)
    return box


class MobDialog(QDialog):
    def __init__(self, store: ElementStore, mob_loot: list[str], mod_items: list[str], mc_version: str,
                 element: MobElement | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.store = store
        self.original = element
        self.mc_version = mc_version
        e = element or MobElement("", "")
        self.setWindowTitle(f"Edit mob: {e.name}" if element else "New mob")
        self.resize(620, 720)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(label("Mob", "h2"))
        layout.addWidget(label("Your own mob, built on a Minecraft one: it looks and behaves like that mob, "
                               "with your name, strength, gear and drops.", "muted", wrap=True))

        basics = QGroupBox("The basics")
        form = QFormLayout(basics)
        self.display = QLineEdit(e.display_name)
        self.display.setPlaceholderText("Ruby Zombie")
        self.name = QLineEdit(e.name)
        self.name.setPlaceholderText("ruby_zombie")
        self._name_touched = element is not None
        self.display.textEdited.connect(lambda t: None if self._name_touched else self.name.setText(_slug(t)))
        self.name.textEdited.connect(lambda _t: setattr(self, "_name_touched", True))
        self.base = QComboBox()
        for key, (text, *_rest) in BASE_MOBS.items():
            self.base.addItem(text, key)
        self.base.setCurrentIndex(max(0, self.base.findData(e.base)))
        form.addRow("Name", self.display)
        form.addRow("File name", self.name)
        form.addRow("Based on", self.base)
        layout.addWidget(basics)

        stats = QGroupBox("How strong is it?")
        sform = QFormLayout(stats)
        self.health = QDoubleSpinBox()
        self.health.setRange(1, 1024)
        self.health.setDecimals(0)
        self.health.setValue(float(e.health))
        self.health.setSuffix(" health")
        self.hearts = QLabel()
        self.hearts.setObjectName("faint")
        health_row = QHBoxLayout()
        health_row.addWidget(self.health, 1)
        health_row.addWidget(self.hearts)
        self.speed = QDoubleSpinBox()
        self.speed.setRange(0, 5)
        self.speed.setSingleStep(0.1)
        self.speed.setValue(float(e.speed))
        self.speed.setSuffix("× normal speed")
        self.damage = QDoubleSpinBox()
        self.damage.setRange(0, 100)
        self.damage.setSingleStep(0.5)
        self.damage.setValue(float(e.attack_damage))
        self.damage.setToolTip("Half hearts per hit. A zombie does 3.")
        self.size = QDoubleSpinBox()
        self.size.setRange(0.1, 8)
        self.size.setSingleStep(0.1)
        self.size.setValue(float(e.size))
        self.size.setSuffix("× normal size")
        self.baby = QCheckBox("Baby version")
        self.baby.setChecked(e.baby)
        self.glowing = QCheckBox("Glows through walls")
        self.glowing.setChecked(e.glowing)
        self.show_name = QCheckBox("Show its name above its head")
        self.show_name.setChecked(e.show_name)
        sform.addRow("Health", health_row)
        sform.addRow("Speed", self.speed)
        sform.addRow("Attack damage", self.damage)
        sform.addRow("Size", self.size)
        sform.addRow("", self.baby)
        sform.addRow("", self.glowing)
        sform.addRow("", self.show_name)
        self.stats_form = sform
        layout.addWidget(stats)

        gear = QGroupBox("Gear and drops")
        gform = QFormLayout(gear)
        self.main_hand = _item_box(WEAPONS, e.main_hand, mod_items)
        self.helmet = _item_box(HELMETS, e.helmet, mod_items)
        self.chestplate = _item_box(CHESTPLATES, e.chestplate, mod_items)
        self.drops = QComboBox()
        self.drops.addItem("Its normal drops", "")
        for name in mob_loot:
            self.drops.addItem(f"Loot table: {name}", name)
        self.drops.setCurrentIndex(max(0, self.drops.findData(e.drops)))
        gform.addRow("Holds", self.main_hand)
        gform.addRow("Helmet", self.helmet)
        gform.addRow("Chestplate", self.chestplate)
        gform.addRow("Drops", self.drops)
        layout.addWidget(gear)
        if not mob_loot:
            layout.addWidget(label("Tip: make a loot table 'What a mob drops' to give it its own drops.", "faint",
                                   wrap=True))

        self.command = label("", "faint", selectable=True, wrap=True)
        layout.addWidget(self.command)
        layout.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Cancel", self.reject, "ghost"))
        row.addWidget(button("Save", self._save, "primary", "check"))
        layout.addLayout(row)

        self.base.currentIndexChanged.connect(self._base_changed)
        self.health.valueChanged.connect(self._update)
        self.name.textChanged.connect(self._update)
        self._base_changed(keep_values=element is not None)

    def _base_changed(self, *_args, keep_values: bool = False) -> None:
        _text, hp, _speed, damage, can_be_baby = BASE_MOBS[self.base.currentData()]
        if not keep_values:
            self.health.setValue(hp)
            if damage is not None:
                self.damage.setValue(damage)
        self.stats_form.setRowVisible(self.damage, damage is not None)
        self.stats_form.setRowVisible(self.baby, can_be_baby)
        resizable = MobElement("x", "").can_resize(self.mc_version)
        self.stats_form.setRowVisible(self.size, resizable)
        self._update()

    def _update(self, *_args) -> None:
        hearts = self.health.value() / 2
        self.hearts.setText(f"= {hearts:g} hearts")
        name = self.name.text().strip() or "<name>"
        self.command.setText(f"Spawn it in the game with:  /function <your mod>:spawn/{name}  "
                             "(or select it on My Mod and press Try in game). Monsters vanish at once on Peaceful.")

    def element(self) -> MobElement:
        return MobElement(self.name.text().strip(), self.display.text().strip(), base=self.base.currentData(),
                          health=round(self.health.value(), 1), speed=round(self.speed.value(), 2),
                          attack_damage=round(self.damage.value(), 1), size=round(self.size.value(), 2),
                          baby=self.baby.isChecked(), glowing=self.glowing.isChecked(),
                          show_name=self.show_name.isChecked(), main_hand=self.main_hand.currentText().strip(),
                          helmet=self.helmet.currentText().strip(), chestplate=self.chestplate.currentText().strip(),
                          drops=self.drops.currentData())

    def _save(self) -> None:
        try:
            self.store.save(self.element(), old_name=self.original.name if self.original else None)
        except (ElementError, OSError) as exc:
            QMessageBox.warning(self, "Cannot save", str(exc))
            return
        self.accept()
