"""Visual editors for loot tables and advancements (no JSON needed)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QCompleter, QDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from modstudio.core.data_elements import (
    ADV_TRIGGERS, BACKGROUNDS, DIMENSION_IDS, FRAMES, LOOT_KINDS, AdvancementElement, LootTableElement,
)
from modstudio.core.elements import ElementError, ElementStore
from modstudio.ui import icons, theme
from modstudio.ui.widgets import button, label

COMMON_ITEMS = [
    "minecraft:diamond", "minecraft:emerald", "minecraft:gold_ingot", "minecraft:iron_ingot", "minecraft:coal",
    "minecraft:bread", "minecraft:apple", "minecraft:golden_apple", "minecraft:enchanted_golden_apple",
    "minecraft:arrow", "minecraft:bone", "minecraft:string", "minecraft:gunpowder", "minecraft:ender_pearl",
    "minecraft:experience_bottle", "minecraft:name_tag", "minecraft:saddle", "minecraft:totem_of_undying",
    "minecraft:netherite_scrap", "minecraft:diamond_sword", "minecraft:iron_pickaxe", "minecraft:book",
]
COMMON_MOBS = ["minecraft:zombie", "minecraft:skeleton", "minecraft:creeper", "minecraft:spider",
               "minecraft:enderman", "minecraft:ender_dragon", "minecraft:wither", "minecraft:cow", "minecraft:pig",
               "minecraft:warden", "minecraft:blaze", "minecraft:witch"]


def _completer(parent: QWidget, values: list[str]) -> QCompleter:
    completer = QCompleter(sorted(set(values)), parent)
    completer.setCaseSensitivity(Qt.CaseInsensitive)
    completer.setFilterMode(Qt.MatchContains)
    return completer


def _slug(text: str) -> str:
    import re

    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return s if not s or s[0].isalpha() else "x_" + s


# ===================================================================== loot tables
class _PoolCard(QFrame):
    def __init__(self, dialog: "LootDialog", pool: dict, index: int):
        super().__init__()
        self.dialog = dialog
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)
        head = QHBoxLayout()
        head.addWidget(label(f"Pool {index + 1}", "h3"))
        head.addSpacing(12)
        head.addWidget(QLabel("Pick"))
        self.rolls_min = QSpinBox()
        self.rolls_min.setRange(0, 64)
        self.rolls_min.setValue(int(pool.get("rolls_min", 1)))
        self.rolls_max = QSpinBox()
        self.rolls_max.setRange(0, 64)
        self.rolls_max.setValue(int(pool.get("rolls_max", 1)))
        head.addWidget(self.rolls_min)
        head.addWidget(QLabel("to"))
        head.addWidget(self.rolls_max)
        head.addWidget(QLabel("times from this list"))
        head.addStretch(1)
        head.addWidget(button("", lambda: dialog.remove_pool(self), "ghost", "trash", tip="Remove this pool"))
        layout.addLayout(head)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(8)
        self.grid.setVerticalSpacing(6)
        for col, text in enumerate(("Item (empty = nothing)", "Weight", "Chance", "Amount", "")):
            self.grid.addWidget(label(text, "faint"), 0, col)
        self.grid.setColumnStretch(0, 1)
        layout.addLayout(self.grid)
        self.rows: list[tuple[QLineEdit, QSpinBox, QLabel, QSpinBox, QSpinBox, QWidget]] = []
        for entry in pool.get("entries", []):
            self.add_row(entry)
        if not self.rows:
            self.add_row({"item": "minecraft:diamond", "weight": 1})
        add = button("Add an item", lambda: self.add_row({}), "ghost", "plus")
        layout.addWidget(add, 0, Qt.AlignLeft)

    def add_row(self, entry: dict) -> None:
        item = QLineEdit(str(entry.get("item", "")))
        item.setCompleter(self.dialog.items_completer)
        item.setPlaceholderText("minecraft:diamond, ruby… (empty = nothing)")
        weight = QSpinBox()
        weight.setRange(1, 1000)
        weight.setValue(int(entry.get("weight", 1)))
        chance = label("", "muted")
        lo = QSpinBox()
        lo.setRange(1, 64)
        lo.setValue(int(entry.get("min", 1)))
        hi = QSpinBox()
        hi.setRange(1, 64)
        hi.setValue(int(entry.get("max", 1)))
        amount = QWidget()
        al = QHBoxLayout(amount)
        al.setContentsMargins(0, 0, 0, 0)
        al.addWidget(lo)
        al.addWidget(QLabel("to"))
        al.addWidget(hi)
        remove = button("", None, "ghost", "close", tip="Remove")
        row = len(self.rows) + 1
        widgets = (item, weight, chance, lo, hi, remove)
        self.rows.append(widgets)
        self.grid.addWidget(item, row, 0)
        self.grid.addWidget(weight, row, 1)
        self.grid.addWidget(chance, row, 2)
        self.grid.addWidget(amount, row, 3)
        self.grid.addWidget(remove, row, 4)
        remove.clicked.connect(lambda: self._remove_row(widgets, amount))
        weight.valueChanged.connect(self.update_chances)
        item.textChanged.connect(self.update_chances)
        self.update_chances()

    def _remove_row(self, widgets, amount: QWidget) -> None:
        self.rows.remove(widgets)
        for w in (*widgets[:3], amount, widgets[5]):
            w.hide()
            w.deleteLater()
        self.update_chances()

    def update_chances(self) -> None:
        total = sum(w[1].value() for w in self.rows) or 1
        for item, weight, chance, *_rest in self.rows:
            chance.setText(f"{100 * weight.value() / total:.0f}%")

    def pool(self) -> dict:
        return {"rolls_min": self.rolls_min.value(), "rolls_max": self.rolls_max.value(),
                "entries": [{"item": i.text().strip(), "weight": w.value(), "min": lo.value(),
                             "max": max(lo.value(), hi.value())} for i, w, _c, lo, hi, _r in self.rows]}


class LootDialog(QDialog):
    def __init__(self, store: ElementStore, mod_items: list[str], element: LootTableElement | None = None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.store = store
        self.original = element
        e = element or LootTableElement("", "", pools=[{"rolls_min": 1, "rolls_max": 3, "entries": [
            {"item": "minecraft:gold_ingot", "weight": 5, "min": 1, "max": 4},
            {"item": "minecraft:diamond", "weight": 1, "min": 1, "max": 2},
            {"item": "", "weight": 4}]}])
        self.setWindowTitle(f"Loot table: {e.display_name}" if element else "New loot table")
        self.resize(780, 640)
        self.items_completer = _completer(self, mod_items + COMMON_ITEMS)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(label("Loot table", "h2"))
        layout.addWidget(label("Each pool picks a few times from its list. Items with a bigger weight come up "
                               "more often; an empty item means 'nothing this time'.", "muted", wrap=True))
        form = QFormLayout()
        self.display = QLineEdit(e.display_name)
        self.display.setPlaceholderText("Treasure chest")
        self.display.textEdited.connect(lambda t: None if self._name_touched else self.name.setText(_slug(t)))
        self.name = QLineEdit(e.name)
        self.name.setPlaceholderText("treasure_chest")
        self._name_touched = element is not None
        self.name.textEdited.connect(lambda _t: setattr(self, "_name_touched", True))
        self.kind = QComboBox()
        for key, (text, _t, _f) in LOOT_KINDS.items():
            self.kind.addItem(text, key)
        self.kind.setCurrentIndex(max(0, self.kind.findData(e.kind)))
        form.addRow("Name", self.display)
        form.addRow("File name", self.name)
        form.addRow("Used for", self.kind)
        layout.addLayout(form)
        self.pools_box = QVBoxLayout()
        self.pools_box.setSpacing(10)
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 8, 0)
        body_layout.addLayout(self.pools_box)
        body_layout.addWidget(button("Add another pool", self.add_pool, "", "plus"), 0, Qt.AlignLeft)
        body_layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)
        self.cards: list[_PoolCard] = []
        for pool in e.pools:
            self.add_pool(pool)
        layout.addWidget(label("Try it: select the loot table on My Mod and press Try in game to get one roll of "
                               "it. Chests: /setblock ~ ~ ~ chest{LootTable:\"<mod>:chests/<name>\"}", "faint",
                               wrap=True))
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Cancel", self.reject, "ghost"))
        save = button("Save", self._save, "primary", "check")
        row.addWidget(save)
        layout.addLayout(row)

    def add_pool(self, pool: dict | None = None) -> None:
        card = _PoolCard(self, pool or {"rolls_min": 1, "rolls_max": 1, "entries": []}, len(self.cards))
        self.cards.append(card)
        self.pools_box.addWidget(card)

    def remove_pool(self, card: _PoolCard) -> None:
        if len(self.cards) > 1:
            self.cards.remove(card)
            card.hide()
            card.deleteLater()

    def element(self) -> LootTableElement:
        return LootTableElement(self.name.text().strip(), self.display.text().strip(), kind=self.kind.currentData(),
                                pools=[c.pool() for c in self.cards])

    def _save(self) -> None:
        try:
            self.store.save(self.element(), old_name=self.original.name if self.original else None)
        except (ElementError, OSError) as exc:
            QMessageBox.warning(self, "Cannot save", str(exc))
            return
        self.accept()


# ==================================================================== advancements
class ToastPreview(QWidget):
    """What the advancement pop-up looks like in the game."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.title = ""
        self.frame = "task"
        self.setFixedSize(320, 64)

    def set(self, title: str, frame: str) -> None:
        self.title, self.frame = title, frame
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(self.rect().adjusted(1, 1, -1, -1), 6, 6)
        p.fillPath(path, QColor("#212121"))
        p.setPen(QColor("#555555"))
        p.drawPath(path)
        head = {"task": "Advancement Made!", "goal": "Goal Reached!", "challenge": "Challenge Complete!"}[self.frame]
        colour = "#ff55ff" if self.frame == "challenge" else "#ffff55"
        p.drawPixmap(14, 16, icons.pixmap("trophy", colour, 32))
        p.setPen(QColor(colour))
        font = p.font()
        font.setBold(True)
        p.setFont(font)
        p.drawText(60, 26, head)
        font.setBold(False)
        p.setFont(font)
        p.setPen(QColor("#ffffff"))
        p.drawText(60, 46, self.title or "Your title")


class AdvancementDialog(QDialog):
    def __init__(self, store: ElementStore, mod_items: list[str], advancements: list[str],
                 element: AdvancementElement | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.store = store
        self.original = element
        e = element or AdvancementElement("", "", title="", description="")
        self.setWindowTitle(f"Advancement: {e.title}" if element else "New advancement")
        self.setMinimumWidth(640)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(label("Advancement", "h2"))
        layout.addWidget(label("A goal players unlock. It shows in the Advancements screen (press L) and pops up "
                               "when they do it.", "muted", wrap=True))
        self.preview = ToastPreview()
        layout.addWidget(self.preview, 0, Qt.AlignHCenter)
        items = _completer(self, mod_items + COMMON_ITEMS)
        form = QFormLayout()
        self.title = QLineEdit(e.title)
        self.title.setPlaceholderText("Shiny!")
        self.title.textEdited.connect(self._title_changed)
        self.name = QLineEdit(e.name)
        self.name.setPlaceholderText("find_a_ruby")
        self._name_touched = element is not None
        self.name.textEdited.connect(lambda _t: setattr(self, "_name_touched", True))
        self.description = QLineEdit(e.description)
        self.description.setPlaceholderText("Find your first ruby")
        self.icon = QLineEdit(e.icon)
        self.icon.setCompleter(items)
        self.frame = QComboBox()
        for key, text in FRAMES.items():
            self.frame.addItem(text, key)
        self.frame.setCurrentIndex(max(0, self.frame.findData(e.frame)))
        self.frame.currentIndexChanged.connect(self._refresh)
        self.trigger = QComboBox()
        for key, (text, _what) in ADV_TRIGGERS.items():
            self.trigger.addItem(text, key)
        self.trigger.setCurrentIndex(max(0, self.trigger.findData(e.trigger)))
        self.trigger.currentIndexChanged.connect(self._refresh)
        self.target = QLineEdit(e.target)
        self.target_items = items
        self.target_mobs = _completer(self, COMMON_MOBS)
        self.dimension = QComboBox()
        for key, text in DIMENSION_IDS.items():
            self.dimension.addItem(text, key)
        self.dimension.setCurrentIndex(max(0, self.dimension.findData(e.target)))
        self.parent_box = QComboBox()
        self.parent_box.addItem("Nothing: start a new tab", "")
        for name in advancements:
            if not element or name != element.name:
                self.parent_box.addItem(f"After {name}", name)
        self.parent_box.setCurrentIndex(max(0, self.parent_box.findData(e.parent)))
        self.parent_box.currentIndexChanged.connect(self._refresh)
        self.background = QComboBox()
        for key in BACKGROUNDS:
            self.background.addItem(key.capitalize(), key)
        self.background.setCurrentIndex(max(0, self.background.findData(e.background)))
        self.xp = QSpinBox()
        self.xp.setRange(0, 100000)
        self.xp.setValue(int(e.xp))
        self.toast = QCheckBox("Pop up when unlocked")
        self.toast.setChecked(e.toast)
        self.announce = QCheckBox("Tell everyone in chat")
        self.announce.setChecked(e.announce)
        self.hidden = QCheckBox("Secret until unlocked")
        self.hidden.setChecked(e.hidden)
        form.addRow("Title", self.title)
        form.addRow("File name", self.name)
        form.addRow("Description", self.description)
        form.addRow("Icon", self.icon)
        form.addRow("Look", self.frame)
        form.addRow("Unlocked when", self.trigger)
        self.target_label = QLabel("Which")
        form.addRow(self.target_label, self.target)
        form.addRow("Dimension", self.dimension)
        self.form = form
        form.addRow("Comes after", self.parent_box)
        form.addRow("Tab background", self.background)
        form.addRow("Experience reward", self.xp)
        checks = QHBoxLayout()
        for c in (self.toast, self.announce, self.hidden):
            checks.addWidget(c)
        form.addRow("", checks)
        layout.addLayout(form)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Cancel", self.reject, "ghost"))
        row.addWidget(button("Save", self._save, "primary", "check"))
        layout.addLayout(row)
        self._refresh()

    def _title_changed(self, text: str) -> None:
        if not self._name_touched:
            self.name.setText(_slug(text))
        self._refresh()

    def _refresh(self) -> None:
        self.preview.set(self.title.text(), self.frame.currentData())
        what = ADV_TRIGGERS[self.trigger.currentData()][1]
        self.form.setRowVisible(self.target, what in ("item", "entity"))
        self.form.setRowVisible(self.dimension, what == "dimension")
        self.target_label.setText("Which mob" if what == "entity" else "Which item")
        self.target.setCompleter(self.target_mobs if what == "entity" else self.target_items)
        self.target.setPlaceholderText("minecraft:zombie" if what == "entity" else "minecraft:diamond or ruby")
        self.form.setRowVisible(self.background, not self.parent_box.currentData())

    def element(self) -> AdvancementElement:
        what = ADV_TRIGGERS[self.trigger.currentData()][1]
        target = (self.dimension.currentData() if what == "dimension" else self.target.text().strip()
                  if what else "")
        return AdvancementElement(
            self.name.text().strip(), self.title.text().strip(), title=self.title.text().strip(),
            description=self.description.text().strip(), icon=self.icon.text().strip(),
            frame=self.frame.currentData(), parent=self.parent_box.currentData(),
            background=self.background.currentData(), trigger=self.trigger.currentData(), target=target,
            xp=self.xp.value(), toast=self.toast.isChecked(), announce=self.announce.isChecked(),
            hidden=self.hidden.isChecked())

    def _save(self) -> None:
        try:
            self.store.save(self.element(), old_name=self.original.name if self.original else None)
        except (ElementError, OSError) as exc:
            QMessageBox.warning(self, "Cannot save", str(exc))
            return
        self.accept()
