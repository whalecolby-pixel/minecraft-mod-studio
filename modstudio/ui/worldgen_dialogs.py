"""Biome, dimension and structure designers."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDialog, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from modstudio.core import worldgen
from modstudio.core.elements import ElementError, ElementStore
from modstudio.core.worldgen import (
    BASE_BIOMES, COLOR_FIELDS, MAX_BIOMES, MOBS, RARITY, STRUCTURE_PLACES, TERRAINS, WEATHER, BiomeElement,
    DimensionElement, StructureElement,
)
from modstudio.ui.widgets import button, label

COLOR_LABELS = {"sky_color": "Sky", "fog_color": "Fog (far away)", "water_color": "Water",
                "grass_color": "Grass", "foliage_color": "Leaves"}
VANILLA_BIOMES = ["minecraft:plains", "minecraft:forest", "minecraft:birch_forest", "minecraft:dark_forest",
                  "minecraft:desert", "minecraft:savanna", "minecraft:jungle", "minecraft:taiga",
                  "minecraft:snowy_plains", "minecraft:ice_spikes", "minecraft:cherry_grove",
                  "minecraft:mushroom_fields", "minecraft:badlands", "minecraft:swamp",
                  "minecraft:crimson_forest", "minecraft:warped_forest", "minecraft:soul_sand_valley",
                  "minecraft:end_highlands"]


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    if slug and not slug[0].isalpha():
        slug = "x_" + slug
    return slug[:64]


class _NameMixin:
    def _name_rows(self, form: QFormLayout, display: str, name: str, editing: bool, placeholder: str) -> None:
        self.display = QLineEdit(display)
        self.display.setPlaceholderText(placeholder)
        self.name = QLineEdit(name)
        self.name.setPlaceholderText(_slug(placeholder))
        self._name_touched = editing
        self.display.textEdited.connect(lambda t: None if self._name_touched else self.name.setText(_slug(t)))
        self.name.textEdited.connect(lambda _t: setattr(self, "_name_touched", True))
        form.addRow("Name", self.display)
        form.addRow("File name", self.name)

    def _buttons(self, layout: QVBoxLayout) -> None:
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Cancel", self.reject, "ghost"))
        row.addWidget(button("Save", self._save, "primary", "check"))
        layout.addLayout(row)


# ======================================================================= biome
class BiomePreview(QWidget):
    """A tiny landscape in the biome's colours: sky, fog, hills of grass, a tree and a pond."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.colors = {}
        self.setMinimumHeight(120)

    def set_colors(self, colors: dict[str, str]) -> None:
        self.colors = colors
        self.update()

    def paintEvent(self, _event) -> None:
        c = {k: QColor(v) for k, v in self.colors.items() if v}
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, w, h), 10, 10)
        p.setClipPath(clip)
        p.fillRect(0, 0, w, h, c.get("sky_color", QColor("#78a7ff")))
        fog = QColor(c.get("fog_color", QColor("#c0d8ff")))
        fog.setAlpha(150)
        p.fillRect(QRectF(0, h * 0.45, w, h * 0.15), fog)
        grass = c.get("grass_color", QColor("#79c05a"))
        hills = QPainterPath()
        hills.moveTo(0, h * 0.62)
        hills.cubicTo(w * 0.25, h * 0.5, w * 0.45, h * 0.72, w * 0.7, h * 0.58)
        hills.cubicTo(w * 0.85, h * 0.5, w * 0.95, h * 0.6, w, h * 0.56)
        hills.lineTo(w, h)
        hills.lineTo(0, h)
        p.fillPath(hills, grass)
        p.fillRect(QRectF(w * 0.18, h * 0.42, w * 0.03, h * 0.2), QColor("#6b4f2a"))
        p.setPen(Qt.NoPen)
        p.setBrush(c.get("foliage_color", QColor("#59ae30")))
        p.drawEllipse(QRectF(w * 0.12, h * 0.22, w * 0.15, h * 0.26))
        p.setBrush(c.get("water_color", QColor("#3f76e4")))
        p.drawEllipse(QRectF(w * 0.5, h * 0.76, w * 0.32, h * 0.14))
        p.end()


class ColorButton(QPushButton):
    def __init__(self, title: str, value: str, base: str, on_change):
        super().__init__()
        self.title, self.value, self.base, self.on_change = title, value, base, on_change
        self.clicked.connect(self._pick)
        self._refresh()

    def set_base(self, base: str) -> None:
        self.base = base
        self._refresh()

    def current(self) -> str:
        return self.value or self.base

    def _pick(self) -> None:
        color = QColorDialog.getColor(QColor(self.current() or "#808080"), self, self.title)
        if color.isValid():
            self.value = color.name()
            self._refresh()
            self.on_change()

    def reset(self) -> None:
        self.value = ""
        self._refresh()
        self.on_change()

    def _refresh(self) -> None:
        shown = self.current()
        text = self.value or (f"{shown} (like the base biome)" if shown else "from the climate")
        self.setText("  " + text)
        swatch = shown or "#808080"
        fg = "#000000" if QColor(swatch).lightness() > 140 else "#ffffff"
        self.setStyleSheet(f"QPushButton {{ background: {swatch}; color: {fg}; text-align: left; "
                           "border-radius: 6px; padding: 6px 10px; }")


class BiomeDialog(QDialog, _NameMixin):
    def __init__(self, store: ElementStore, mc_version: str, element: BiomeElement | None = None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.store, self.original, self.mc_version = store, element, mc_version
        e = element or BiomeElement("", "")
        self.setWindowTitle(f"Edit biome: {e.name}" if element else "New biome")
        self.resize(600, 760)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(label("Biome", "h2"))
        layout.addWidget(label("A biome starts from a Minecraft one: it keeps its trees, plants and ores, and you "
                               "change the colours, weather and mobs. Put it in one of your dimensions to visit it.",
                               "muted", wrap=True))
        basics = QGroupBox("The basics")
        form = QFormLayout(basics)
        self._name_rows(form, e.display_name, e.name, element is not None, "Crystal Meadow")
        self.base = QComboBox()
        for key, text in BASE_BIOMES.items():
            self.base.addItem(text, key)
        self.base.setCurrentIndex(max(0, self.base.findData(e.base)))
        form.addRow("Starts from", self.base)
        layout.addWidget(basics)

        look = QGroupBox("Colours")
        lform = QFormLayout(look)
        self.preview = BiomePreview()
        lform.addRow(self.preview)
        self.colors: dict[str, ColorButton] = {}
        for key in COLOR_FIELDS:
            btn = ColorButton(COLOR_LABELS[key], getattr(e, key), "", self._update)
            reset = button("Reset", btn.reset, "ghost")
            row = QHBoxLayout()
            row.addWidget(btn, 1)
            row.addWidget(reset)
            lform.addRow(COLOR_LABELS[key], row)
            self.colors[key] = btn
        layout.addWidget(look)

        life = QGroupBox("Weather and mobs")
        wform = QFormLayout(life)
        self.weather = QComboBox()
        for key, text in WEATHER.items():
            self.weather.addItem(text, key)
        self.weather.setCurrentIndex(max(0, self.weather.findData(e.weather)))
        self.mobs = QComboBox()
        for key, text in MOBS.items():
            self.mobs.addItem(text, key)
        self.mobs.setCurrentIndex(max(0, self.mobs.findData(e.mobs)))
        wform.addRow("Weather", self.weather)
        wform.addRow("Mobs", self.mobs)
        layout.addWidget(life)
        layout.addStretch(1)
        self._buttons(layout)
        self.base.currentIndexChanged.connect(self._base_changed)
        self._base_changed()

    def _base_changed(self, *_args) -> None:
        base = self.base.currentData()
        for key, btn in self.colors.items():
            btn.set_base(worldgen.base_color(base, key, self.mc_version))
        self._update()

    def _update(self) -> None:
        self.preview.set_colors({key: btn.current() for key, btn in self.colors.items()})

    def element(self) -> BiomeElement:
        return BiomeElement(self.name.text().strip(), self.display.text().strip(), base=self.base.currentData(),
                            weather=self.weather.currentData(), mobs=self.mobs.currentData(),
                            **{key: btn.value for key, btn in self.colors.items()})

    def _save(self) -> None:
        try:
            self.store.save(self.element(), old_name=self.original.name if self.original else None)
        except (ElementError, OSError) as exc:
            QMessageBox.warning(self, "Cannot save", str(exc))
            return
        self.accept()


# =================================================================== dimension
class DimensionDialog(QDialog, _NameMixin):
    def __init__(self, store: ElementStore, my_biomes: list[str], element: DimensionElement | None = None,
                 parent: QWidget | None = None, biome_bases: dict[str, str] | None = None):
        super().__init__(parent)
        self.store, self.original = store, element
        self.biome_bases = biome_bases or {}
        e = element or DimensionElement("", "", biomes=[my_biomes[0]] if my_biomes else ["minecraft:plains"])
        self.setWindowTitle(f"Edit dimension: {e.name}" if element else "New dimension")
        self.resize(580, 640)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(label("Dimension", "h2"))
        layout.addWidget(label("A whole new world, like the Nether. Players get there with an event "
                               "(\"Go to a dimension\") or with Try in game.", "muted", wrap=True))
        basics = QGroupBox("The basics")
        form = QFormLayout(basics)
        self._name_rows(form, e.display_name, e.name, element is not None, "Sky Realm")
        self.terrain = QComboBox()
        for key, (text, *_rest) in TERRAINS.items():
            self.terrain.addItem(text, key)
        self.terrain.setCurrentIndex(max(0, self.terrain.findData(e.terrain)))
        form.addRow("Terrain", self.terrain)
        layout.addWidget(basics)

        biomes = QGroupBox("Biomes")
        bl = QVBoxLayout(biomes)
        bl.addWidget(label(f"Up to {MAX_BIOMES}. With more than one, they take turns in big squares.", "faint",
                           wrap=True))
        self.biome_list = QListWidget()
        self.biome_list.setMaximumHeight(150)
        for biome in e.biomes:
            self._add_biome(biome)
        bl.addWidget(self.biome_list)
        row = QHBoxLayout()
        self.biome_pick = QComboBox()
        for name in my_biomes:
            self.biome_pick.addItem(f"My biome: {name}", name)
        for biome in VANILLA_BIOMES:
            self.biome_pick.addItem(biome.split(":")[1].replace("_", " ").capitalize(), biome)
        row.addWidget(self.biome_pick, 1)
        row.addWidget(button("Add", lambda: self._add_biome(self.biome_pick.currentData()), "ghost", "plus"))
        row.addWidget(button("Remove", self._remove_biome, "ghost"))
        bl.addLayout(row)
        if not my_biomes:
            bl.addWidget(label("Tip: make your own biome (Add > Biome) to give this world its own colours.",
                               "faint", wrap=True))
        layout.addWidget(biomes)
        self.hint = label("", "faint", selectable=True, wrap=True)
        layout.addWidget(self.hint)
        layout.addStretch(1)
        self._buttons(layout)
        self.name.textChanged.connect(self._update)
        self._update()

    def _add_biome(self, biome: str) -> None:
        if not biome or self.biome_list.count() >= MAX_BIOMES:
            return
        if biome in self.biomes():
            return
        item = QListWidgetItem(biome if ":" in biome else f"My biome: {biome}")
        item.setData(Qt.UserRole, biome)
        self.biome_list.addItem(item)

    def _remove_biome(self) -> None:
        row = self.biome_list.currentRow()
        if row >= 0:
            self.biome_list.takeItem(row)

    def biomes(self) -> list[str]:
        return [self.biome_list.item(i).data(Qt.UserRole) for i in range(self.biome_list.count())]

    def _update(self, *_args) -> None:
        name = self.name.text().strip() or "<name>"
        self.hint.setText(f"Go there in the game with:  /execute as @p run function <your mod>:go/{name}  "
                          "(or select it on My Mod and press Try in game). The first visit takes a few seconds "
                          "while the world is made.")

    def element(self) -> DimensionElement:
        return DimensionElement(self.name.text().strip(), self.display.text().strip(),
                                terrain=self.terrain.currentData(), biomes=self.biomes())

    def _save(self) -> None:
        element = self.element()
        if worldgen.mixed_realms(element.biomes, self.biome_bases):
            QMessageBox.warning(self, "Cannot save", "Overworld, Nether and End biomes cannot share one dimension "
                                "(Minecraft cannot fit their trees and plants together). Use biomes from one of them.")
            return
        try:
            self.store.save(element, old_name=self.original.name if self.original else None)
        except (ElementError, OSError) as exc:
            QMessageBox.warning(self, "Cannot save", str(exc))
            return
        self.accept()


# =================================================================== structure
class StructureDialog(QDialog, _NameMixin):
    def __init__(self, store: ElementStore, my_biomes: list[str], mod_id: str, mc_version: str,
                 element: StructureElement | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.store, self.original, self.mod_id, self.mc_version = store, element, mod_id, mc_version
        self.data: bytes | None = None
        e = element or StructureElement("", "")
        self.size = list(e.size)
        self.setWindowTitle(f"Edit structure: {e.name}" if element else "New structure")
        self.resize(600, 700)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(label("Structure", "h2"))
        layout.addWidget(label("A build you made in the game. Save it with a structure block (a .nbt file, in "
                               "your world's generated/minecraft/structures folder) or with WorldEdit's "
                               "//schem save (a .schem file).", "muted", wrap=True))
        basics = QGroupBox("The build")
        form = QFormLayout(basics)
        self._name_rows(form, e.display_name, e.name, element is not None, "Ruby Tower")
        file_row = QHBoxLayout()
        self.file_label = label("No file yet" if element is None else
                                f"Saved build: {e.size[0]} × {e.size[1]} × {e.size[2]} blocks", "muted")
        file_row.addWidget(self.file_label, 1)
        file_row.addWidget(button("Choose file…", self._choose, "ghost", "folder"))
        form.addRow("File", file_row)
        layout.addWidget(basics)
        self.notes = label("", "faint", wrap=True)
        layout.addWidget(self.notes)

        world = QGroupBox("Find it in the world")
        wform = QFormLayout(world)
        self.generate = QCheckBox("It appears by itself in new parts of the world")
        self.generate.setChecked(e.generate)
        self.place = QComboBox()
        for key, text in STRUCTURE_PLACES.items():
            self.place.addItem(text, key)
        for name in my_biomes:
            self.place.addItem(f"My biome: {name}", name)
        current = e.places[0] if e.places else "#minecraft:is_overworld"
        if self.place.findData(current) < 0:
            self.place.addItem(current, current)
        self.place.setCurrentIndex(max(0, self.place.findData(current)))
        self.rarity = QComboBox()
        for key, (text, *_rest) in RARITY.items():
            self.rarity.addItem(text, key)
        self.rarity.setCurrentIndex(max(0, self.rarity.findData(e.rarity)))
        self.sink = QSpinBox()
        self.sink.setRange(0, 32)
        self.sink.setValue(int(e.sink))
        self.sink.setSuffix(" blocks")
        self.sink.setToolTip("Sink it into the ground, for example to hide a foundation or make a dungeon.")
        wform.addRow("", self.generate)
        wform.addRow("Where", self.place)
        wform.addRow("How often", self.rarity)
        wform.addRow("Sits in the ground", self.sink)
        layout.addWidget(world)
        self.hint = label("", "faint", selectable=True, wrap=True)
        layout.addWidget(self.hint)
        layout.addStretch(1)
        self._buttons(layout)
        self.generate.toggled.connect(self._update)
        self.name.textChanged.connect(self._update)
        self._update()

    def load_file(self, path: Path) -> None:
        data, info = worldgen.read_structure(Path(path).read_bytes())
        self.data = data
        self.size = list(info.size)
        self.file_label.setText(f"{Path(path).name}: {info.size[0]} × {info.size[1]} × {info.size[2]}, "
                                f"{info.blocks} block{'' if info.blocks == 1 else 's'}")
        self.notes.setText("\n".join(worldgen.structure_warnings(info, self.mc_version, self.mod_id)))
        if not self.display.text().strip():
            stem = Path(path).stem.replace("_", " ").replace("-", " ").title()
            self.display.setText(stem)
            if not self._name_touched:
                self.name.setText(_slug(stem))
        self._update()

    def _choose(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose a structure", str(Path.home()),
                                              "Structures (*.nbt *.schem);;All files (*)")
        if not path:
            return
        try:
            self.load_file(Path(path))
        except (ElementError, OSError) as exc:
            QMessageBox.warning(self, "Cannot use this file", str(exc))

    def _update(self, *_args) -> None:
        on = self.generate.isChecked()
        for widget in (self.place, self.rarity, self.sink):
            widget.setEnabled(on)
        name = self.name.text().strip() or "<name>"
        self.hint.setText(f"Place it in the game with:  /place template {self.mod_id}:{name}  "
                          "(or select it on My Mod and press Try in game). It only appears by itself in "
                          "parts of the world made after you add it.")

    def element(self) -> StructureElement:
        return StructureElement(self.name.text().strip(), self.display.text().strip(), size=self.size,
                                generate=self.generate.isChecked(), places=[self.place.currentData()],
                                rarity=self.rarity.currentData(), sink=self.sink.value())

    def _save(self) -> None:
        try:
            self.store.save(self.element(), old_name=self.original.name if self.original else None,
                            structure_data=self.data)
        except (ElementError, OSError) as exc:
            QMessageBox.warning(self, "Cannot save", str(exc))
            return
        self.accept()
