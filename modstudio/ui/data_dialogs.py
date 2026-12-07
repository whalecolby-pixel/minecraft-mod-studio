"""Recipe and sound editors."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QCompleter, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QStackedWidget,
    QVBoxLayout, QWidget,
)

from modstudio.core.elements import (
    COOKING_TYPES, RECIPE_TYPES, ElementError, ElementStore, RecipeElement, SoundElement,
)

# A few common vanilla ingredients for the completer; any id can be typed.
VANILLA_ITEMS = [
    "minecraft:stick", "minecraft:iron_ingot", "minecraft:gold_ingot", "minecraft:copper_ingot",
    "minecraft:diamond", "minecraft:emerald", "minecraft:netherite_ingot", "minecraft:redstone",
    "minecraft:lapis_lazuli", "minecraft:coal", "minecraft:string", "minecraft:leather", "minecraft:paper",
    "minecraft:stone", "minecraft:cobblestone", "minecraft:glass", "minecraft:sand", "minecraft:gravel",
    "minecraft:clay_ball", "minecraft:brick", "minecraft:flint", "minecraft:feather", "minecraft:bone",
    "minecraft:gunpowder", "minecraft:blaze_rod", "minecraft:ender_pearl", "minecraft:slime_ball",
    "minecraft:wheat", "minecraft:sugar", "minecraft:egg", "minecraft:apple", "minecraft:glowstone_dust",
    "minecraft:amethyst_shard", "minecraft:quartz", "minecraft:obsidian", "minecraft:chest",
    "#minecraft:planks", "#minecraft:logs", "#minecraft:wool", "#minecraft:stone_crafting_materials",
]


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return slug if slug and slug[0].isalpha() else ("r_" + slug if slug else "")


class RecipeDialog(QDialog):
    """Pick a station, fill the grid with item ids, name the result."""

    def __init__(self, store: ElementStore | None, mod_items: list[str], recipe: RecipeElement | None = None,
                 parent: QWidget | None = None, saver=None, show_name: bool = True):
        """``saver``: called with the recipe instead of saving it to ``store`` (imported mods)."""
        super().__init__(parent)
        self.store = store
        self.saver = saver
        self.original = recipe
        self.setWindowTitle(f"Edit Recipe: {recipe.name}" if recipe else "New Recipe")
        self.setMinimumWidth(680)
        r = recipe or RecipeElement("", "")
        completer = QCompleter(sorted(set(mod_items)) + VANILLA_ITEMS, self)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)

        def item_field(text: str = "", placeholder: str = "") -> QLineEdit:
            field = QLineEdit(text)
            field.setCompleter(completer)
            field.setPlaceholderText(placeholder)
            return field

        self.kind = QComboBox()
        for key, title in RECIPE_TYPES.items():
            self.kind.addItem(title, key)
        self.kind.setCurrentIndex(max(0, self.kind.findData(r.recipe_type)))
        self.name = QLineEdit(r.name)
        self.name.setPlaceholderText("ruby_block_from_rubies")

        # Grid page (shaped and shapeless): 9 cells.
        self.cells = [item_field() for _ in range(9)]
        grid_widget = QWidget()
        grid = QGridLayout(grid_widget)
        for i, cell in enumerate(self.cells):
            cell.setMinimumWidth(150)
            grid.addWidget(cell, i // 3, i % 3)
        if r.recipe_type == "shaped":
            for y, row in enumerate(r.pattern):
                for x, symbol in enumerate(row):
                    if symbol != " ":
                        self.cells[y * 3 + x].setText(r.key.get(symbol, ""))
        elif r.recipe_type == "shapeless":
            for cell, item in zip(self.cells, r.ingredients):
                cell.setText(item)
        self.grid_hint = QLabel()
        grid_page = QWidget()
        gl = QVBoxLayout(grid_page)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.addWidget(grid_widget)
        gl.addWidget(self.grid_hint)

        # Single-input page (cooking and stonecutting).
        self.single = item_field(r.ingredients[0] if r.recipe_type not in ("shaped", "shapeless") and r.ingredients
                                 else "", "raw_ruby or minecraft:iron_ore")
        self.experience = QDoubleSpinBox()
        self.experience.setRange(0, 100)
        self.experience.setSingleStep(0.1)
        self.experience.setValue(float(r.experience))
        self.cooking_time = QSpinBox()
        self.cooking_time.setRange(1, 32767)
        self.cooking_time.setValue(int(r.cooking_time))
        single_page = QWidget()
        sf = QFormLayout(single_page)
        sf.setContentsMargins(0, 0, 0, 0)
        sf.addRow("Input", self.single)
        self.exp_label, self.time_label = QLabel("Experience"), QLabel("Time (ticks, 20 = 1 second)")
        sf.addRow(self.exp_label, self.experience)
        sf.addRow(self.time_label, self.cooking_time)

        self.pages = QStackedWidget()
        self.pages.addWidget(grid_page)
        self.pages.addWidget(single_page)

        self.result = item_field(r.result, "ruby_block")
        self.count = QSpinBox()
        self.count.setRange(1, 99)
        self.count.setValue(int(r.count))
        out = QHBoxLayout()
        out.addWidget(self.result, 1)
        out.addWidget(QLabel("×"))
        out.addWidget(self.count)

        form_box = QGroupBox("Recipe")
        form = QFormLayout(form_box)
        form.addRow("Made in", self.kind)
        form.addRow("Ingredients", self.pages)
        form.addRow("Makes", out)
        form.addRow("Recipe name", self.name)
        if not show_name:
            form.setRowVisible(self.name, False)
        note = QLabel("<small>Type ids like <b>ruby</b> (this mod), <b>minecraft:diamond</b>, or a tag such as "
                      "<b>#minecraft:planks</b>. Recipes load when the world loads (or after /reload).</small>")
        note.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(form_box)
        layout.addWidget(note)
        layout.addWidget(buttons)
        self.kind.currentIndexChanged.connect(self._kind_changed)
        self.result.textEdited.connect(self._suggest_name)
        self._name_touched = recipe is not None
        self.name.textEdited.connect(lambda _t: setattr(self, "_name_touched", True))
        self._kind_changed()

    def _kind_changed(self) -> None:
        kind = self.kind.currentData()
        self.pages.setCurrentIndex(0 if kind in ("shaped", "shapeless") else 1)
        self.grid_hint.setText("<small>Place items as in the crafting table; empty rows and columns at the edges "
                               "are trimmed.</small>" if kind == "shaped" else
                               "<small>Any arrangement works; only the items count.</small>")
        cooking = kind in COOKING_TYPES
        for widget in (self.experience, self.cooking_time, self.exp_label, self.time_label):
            widget.setVisible(cooking)
        self.count.setEnabled(kind not in COOKING_TYPES)
        if cooking:
            self.count.setValue(1)

    def _suggest_name(self, text: str) -> None:
        if not self._name_touched:
            base = _slug(text.split(":")[-1])
            self.name.setText(f"{base}_from_{self.kind.currentData()}" if base else "")

    def recipe(self) -> RecipeElement:
        kind = self.kind.currentData()
        common = dict(name=self.name.text().strip(), display_name="", recipe_type=kind,
                      result=self.result.text().strip(), count=self.count.value())
        if kind == "shaped":
            rows = [[self.cells[y * 3 + x].text().strip() for x in range(3)] for y in range(3)]
            used_rows = [y for y in range(3) if any(rows[y])]
            used_cols = [x for x in range(3) if any(rows[y][x] for y in range(3))]
            letters: dict[str, str] = {}
            pattern = []
            if used_rows and used_cols:
                for y in range(used_rows[0], used_rows[-1] + 1):
                    line = ""
                    for x in range(used_cols[0], used_cols[-1] + 1):
                        item = rows[y][x]
                        if not item:
                            line += " "
                            continue
                        if item not in letters:
                            letters[item] = _letter_for(item, set(letters.values()))
                        line += letters[item]
                    pattern.append(line)
            return RecipeElement(**common, pattern=pattern, key={v: k for k, v in letters.items()})
        if kind == "shapeless":
            return RecipeElement(**common, ingredients=[c.text().strip() for c in self.cells if c.text().strip()])
        return RecipeElement(**common, ingredients=[self.single.text().strip()] if self.single.text().strip() else [],
                             experience=round(self.experience.value(), 2), cooking_time=self.cooking_time.value())

    def _save(self) -> None:
        try:
            if self.saver:
                recipe = self.recipe()
                problems = recipe.validate()
                if problems:
                    raise ElementError("\n".join(problems))
                self.saver(recipe)
            else:
                self.store.save(self.recipe(), old_name=self.original.name if self.original else None)
        except (ElementError, OSError, ValueError) as exc:
            QMessageBox.warning(self, "Cannot save", str(exc))
            return
        self.accept()


def _letter_for(item: str, taken: set[str]) -> str:
    """A memorable pattern letter: the first letter of the item's name, else any free letter."""
    bare = item.lstrip("#").split(":")[-1]
    for candidate in [c.upper() for c in bare if c.isalpha()] + list("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
        if candidate not in taken:
            return candidate
    raise ElementError("Too many different ingredients.")


class SoundDialog(QDialog):
    def __init__(self, store: ElementStore, sound: SoundElement | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.store = store
        self.original = sound
        self.source: Path | None = None
        self.setWindowTitle(f"Edit Sound: {sound.name}" if sound else "New Sound")
        self.setMinimumWidth(600)
        s = sound or SoundElement("", "")
        self.name = QLineEdit(s.name)
        self.name.setPlaceholderText("magic_chime")
        self.subtitle = QLineEdit(s.display_name)
        self.subtitle.setPlaceholderText("Magic chimes")
        self.file_label = QLabel("Current sound" if sound else "No file chosen")
        choose = QPushButton("Choose audio file…")
        choose.clicked.connect(self._choose)
        row = QHBoxLayout()
        row.addWidget(self.file_label, 1)
        row.addWidget(choose)
        self.volume = QDoubleSpinBox()
        self.volume.setRange(0.05, 1.0)
        self.volume.setSingleStep(0.05)
        self.volume.setValue(float(s.volume))
        self.pitch = QDoubleSpinBox()
        self.pitch.setRange(0.5, 2.0)
        self.pitch.setSingleStep(0.1)
        self.pitch.setValue(float(s.pitch))
        self.stream = QCheckBox("Long sound or music (streamed from disk)")
        self.stream.setChecked(bool(s.stream))
        box = QGroupBox("Sound")
        form = QFormLayout(box)
        form.addRow("Sound name", self.name)
        form.addRow("Subtitle", self.subtitle)
        form.addRow("Audio", row)
        form.addRow("Volume", self.volume)
        form.addRow("Pitch", self.pitch)
        form.addRow("", self.stream)
        note = QLabel("<small>.ogg files are used as they are; .wav, .mp3 and others are converted with ffmpeg "
                      "(to mono, so the sound comes from where it plays). Test it in game with "
                      "<b>Play to Players</b>.</small>")
        note.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(box)
        layout.addWidget(note)
        layout.addWidget(buttons)

    def _choose(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose a sound", str(Path.home()),
                                              "Audio (*.ogg *.wav *.mp3 *.flac *.m4a *.aac);;All files (*)")
        if path:
            self.source = Path(path)
            self.file_label.setText(self.source.name)
            if not self.name.text():
                self.name.setText(_slug(self.source.stem))
            if not self.subtitle.text():
                self.subtitle.setText(self.source.stem.replace("_", " ").capitalize())

    def sound(self) -> SoundElement:
        return SoundElement(self.name.text().strip(), self.subtitle.text().strip(),
                            volume=round(self.volume.value(), 2), pitch=round(self.pitch.value(), 2),
                            stream=self.stream.isChecked())

    def _save(self) -> None:
        try:
            self.store.save(self.sound(), old_name=self.original.name if self.original else None,
                            sound_source=self.source)
        except (ElementError, OSError) as exc:
            QMessageBox.warning(self, "Cannot save", str(exc))
            return
        self.accept()
