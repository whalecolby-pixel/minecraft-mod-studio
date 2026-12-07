"""Add a starter template: pick a word and a colour, see the pictures, add it all in one click."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QColorDialog, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout,
    QWidget,
)

from modstudio.core import starters
from modstudio.core.elements import ElementError, ElementStore
from modstudio.ui import theme
from modstudio.ui.pages import KINDS
from modstudio.ui.widgets import IconBadge, button, label

SWATCHES = ["#e0245e", "#ff9a5c", "#ffcc33", "#2ee59d", "#22c3ee", "#4f9dff", "#8b7bff", "#ff6fb1", "#9fb7c9",
            "#6b4f2a"]


class StarterDialog(QDialog):
    def __init__(self, key: str, store: ElementStore, mod_name: str, unsupported: set[str],
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.starter = starters.STARTERS[key]
        self.store = store
        self.mod_name = mod_name
        self.saved: list = []
        self.color = self.starter.default_color
        self.setWindowTitle(self.starter.title)
        self.setMinimumWidth(620)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 20)
        layout.setSpacing(14)

        head = QHBoxLayout()
        head.setSpacing(14)
        head.addWidget(IconBadge(self.starter.icon, theme.ACCENT, 52))
        words = QVBoxLayout()
        words.setSpacing(4)
        words.addWidget(label(self.starter.title, "h2"))
        words.addWidget(label(self.starter.text, "muted", wrap=True))
        head.addLayout(words, 1)
        layout.addLayout(head)

        form = QFormLayout()
        self.word = QLineEdit(self.starter.default_word)
        self.word.textChanged.connect(lambda _t: self._preview())
        form.addRow(self.starter.word_label, self.word)
        swatch_row = QHBoxLayout()
        swatch_row.setSpacing(8)
        self.swatches: list[QPushButton] = []
        for color in SWATCHES:
            b = QPushButton()
            b.setFixedSize(28, 28)
            b.setCursor(Qt.PointingHandCursor)
            b.setProperty("color", color)
            b.clicked.connect(lambda _c=False, c=color: self._set_color(c))
            self.swatches.append(b)
            swatch_row.addWidget(b)
        swatch_row.addWidget(button("Other…", self._pick_color, "ghost"))
        swatch_row.addStretch(1)
        form.addRow("Colour", swatch_row)
        layout.addLayout(form)

        layout.addWidget(label("You will get", "h3"))
        self.preview_row = QHBoxLayout()
        self.preview_row.setSpacing(10)
        layout.addLayout(self.preview_row)
        self.list_label = label("", "muted", wrap=True)
        layout.addWidget(self.list_label)
        self.problem = label("", wrap=True)
        self.problem.setStyleSheet(f"color: {theme.RED};")
        layout.addWidget(self.problem)

        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Cancel", self.reject, "ghost"))
        self.btn_add = button("Add to my mod", self._add, "primary", "plus")
        self.btn_add.setDefault(True)
        row.addWidget(self.btn_add)
        layout.addLayout(row)

        missing = [k for k in self.starter.kinds if k in unsupported]
        if missing:
            self.btn_add.setEnabled(False)
            self.problem.setText("This project cannot have " + ", ".join(KINDS[k][1].lower() + "s" for k in missing)
                                 + ", which this starter needs.")
        self._set_color(self.color)

    def _set_color(self, color: str) -> None:
        self.color = color
        for b in self.swatches:
            c = b.property("color")
            ring = theme.TEXT if c == color else "transparent"
            b.setStyleSheet(f"QPushButton {{ background: {c}; border-radius: 14px; border: 3px solid {ring}; }}")
        self._preview()

    def _pick_color(self) -> None:
        chosen = QColorDialog.getColor(QColor(self.color), self, "Pick a colour")
        if chosen.isValid():
            self._set_color(chosen.name())

    def _preview(self) -> None:
        while self.preview_row.count():
            item = self.preview_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        try:
            made = starters.build(self.starter.key, self.word.text(), self.color, self.mod_name)
        except ElementError as exc:
            self.list_label.setText(str(exc))
            return
        for element, picture in made:
            if not picture:
                continue
            pm = QPixmap()
            pm.loadFromData(picture)
            tile = QLabel()
            tile.setFixedSize(72, 72)
            tile.setAlignment(Qt.AlignCenter)
            tile.setPixmap(pm.scaled(56, 56, Qt.KeepAspectRatio, Qt.FastTransformation))
            tile.setToolTip(element.display_name)
            tile.setStyleSheet(f"background: {theme.SURFACE_2}; border-radius: 14px;")
            self.preview_row.addWidget(tile)
        self.preview_row.addStretch(1)
        parts = [f"{KINDS.get(e.type, ('', e.type))[1]}: {e.display_name or e.name}" for e, _p in made]
        self.list_label.setText("  ·  ".join(parts))

    def _add(self) -> None:
        try:
            made = starters.build(self.starter.key, self.word.text(), self.color, self.mod_name)
            self.saved = starters.add_to(self.store, made)
        except (ElementError, OSError) as exc:
            QMessageBox.warning(self, "Cannot add", str(exc))
            return
        self.accept()
