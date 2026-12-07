"""Settings page builder: options players change in a screen (saved to a config file)."""

from __future__ import annotations

import re

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout, QLineEdit, QListWidget,
    QMessageBox, QStackedWidget, QVBoxLayout, QWidget,
)

from modstudio.core.config_element import MAX_OPTIONS, OPTION_TYPES, ConfigElement
from modstudio.core.elements import ElementError, ElementStore, default_display_name
from modstudio.ui.widgets import button, label


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    if slug and not slug[0].isalpha():
        slug = "x_" + slug
    return slug[:40]


def _fmt(value) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    return str(int(number)) if number == int(number) else f"{number:.2f}"


class ScreenPreview(QWidget):
    """Roughly how the settings page looks in the game."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.title = ""
        self.options: list[dict] = []
        self.setMinimumSize(320, 260)

    def show_page(self, title: str, options: list[dict]) -> None:
        self.title, self.options = title, options
        self.update()

    def _button(self, p: QPainter, rect: QRect, text: str, active: bool = True) -> None:
        p.fillRect(rect, QColor("#2b2b2b"))
        p.fillRect(rect.adjusted(1, 1, -1, -1), QColor("#6f6f6f" if active else "#3d3d3d"))
        p.fillRect(rect.adjusted(1, 1, -1, -rect.height() + 2), QColor("#a0a0a0" if active else "#4a4a4a"))
        p.setPen(QColor("#ffffff" if active else "#c8c8c8"))
        p.drawText(rect, Qt.AlignCenter, text)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#1a1410"))
        for y in range(0, self.height(), 16):
            for x in range(0, self.width(), 16):
                if (x // 16 + y // 16) % 2:
                    p.fillRect(x, y, 16, 16, QColor("#211a14"))
        font = QFont(self.font())
        font.setPointSizeF(max(8.0, font.pointSizeF() * 0.9))
        p.setFont(font)
        width = min(self.width() - 40, 300)
        left = (self.width() - width) // 2
        rows = len(self.options) + 2
        top = max(8, (self.height() - rows * 26) // 2)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRect(0, top, self.width(), 18), Qt.AlignCenter, self.title or "Settings")
        y = top + 22
        for o in self.options:
            text = o.get("label") or default_display_name(o.get("key", ""))
            kind = o.get("type")
            if kind == "bool":
                self._button(p, QRect(left, y, width, 22), f"{text}: {'ON' if o.get('default') else 'OFF'}")
            elif kind == "choice":
                self._button(p, QRect(left, y, width, 22), f"{text}: {o.get('default', '')}")
            else:
                self._button(p, QRect(left, y, 22, 22), "-")
                self._button(p, QRect(left + 28, y, width - 56, 22), f"{text}: {_fmt(o.get('default'))}", False)
                self._button(p, QRect(left + width - 22, y, 22, 22), "+")
            y += 26
        self._button(p, QRect(left + width // 4, y + 6, width // 2, 22), "Done")
        p.end()


class ConfigDialog(QDialog):
    def __init__(self, store: ElementStore, element: ConfigElement | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.store = store
        self.original = element
        e = element or ConfigElement("", "Settings", options=[
            {"key": "enabled", "label": "Enabled", "type": "bool", "default": True}])
        self.options: list[dict] = [dict(o) for o in e.options]
        self.setWindowTitle(f"Edit settings page: {e.name}" if element else "New settings page")
        self.resize(920, 600)
        self._loading = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(label("Settings page", "h2"))
        layout.addWidget(label(
            "Options players can change in the game. Each one is saved in config/<mod>-<page>.properties. "
            "Open the page from an event (Open a screen), and use 'A setting is on' in events to check a "
            "yes/no setting.", "muted", wrap=True))

        form = QFormLayout()
        self.display = QLineEdit(e.title)
        self.display.setPlaceholderText("My Mod Settings")
        self.name = QLineEdit(e.name)
        self.name.setPlaceholderText("settings")
        self._name_touched = element is not None
        self.display.textEdited.connect(self._title_edited)
        self.name.textEdited.connect(lambda _t: setattr(self, "_name_touched", True))
        form.addRow("Title", self.display)
        form.addRow("File name", self.name)
        layout.addLayout(form)

        body = QHBoxLayout()
        body.setSpacing(16)
        left = QVBoxLayout()
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._show_option)
        left.addWidget(self.list, 1)
        buttons = QHBoxLayout()
        self.add_button = button("Add setting", self.add_option, "", "plus")
        buttons.addWidget(self.add_button)
        buttons.addWidget(button("Remove", self.remove_option, "ghost"))
        left.addLayout(buttons)
        body.addLayout(left, 2)

        self.editor = QFrame()
        self.editor.setObjectName("card")
        ef = QFormLayout(self.editor)
        self.o_label = QLineEdit()
        self.o_label.setPlaceholderText("Lucky drops")
        self.o_key = QLineEdit()
        self.o_key.setPlaceholderText("lucky_drops")
        self.o_type = QComboBox()
        for key, text in OPTION_TYPES.items():
            self.o_type.addItem(text, key)
        self.o_bool = QCheckBox("Starts switched on")
        self.o_default = QDoubleSpinBox()
        self.o_min = QDoubleSpinBox()
        self.o_max = QDoubleSpinBox()
        self.o_step = QDoubleSpinBox()
        for spin in (self.o_default, self.o_min, self.o_max, self.o_step):
            spin.setRange(-1_000_000, 1_000_000)
        self.o_choices = QLineEdit()
        self.o_choices.setPlaceholderText("easy, normal, hard")
        self.o_choice_default = QComboBox()
        ef.addRow("Shown as", self.o_label)
        ef.addRow("Key", self.o_key)
        ef.addRow("Kind", self.o_type)
        ef.addRow("", self.o_bool)
        ef.addRow("Starts at", self.o_default)
        ef.addRow("Smallest", self.o_min)
        ef.addRow("Biggest", self.o_max)
        ef.addRow("Step (+/- buttons)", self.o_step)
        ef.addRow("Choices (commas)", self.o_choices)
        ef.addRow("Starts as", self.o_choice_default)
        self.editor_form = ef
        body.addWidget(self.editor, 3)

        self.preview = ScreenPreview()
        body.addWidget(self.preview, 4)
        layout.addLayout(body, 1)

        self.o_label.textEdited.connect(self._label_edited)
        self.o_key.textEdited.connect(lambda _t: self._store())
        self.o_type.currentIndexChanged.connect(self._type_changed)
        self.o_bool.toggled.connect(lambda _v: self._store())
        for spin in (self.o_default, self.o_min, self.o_max, self.o_step):
            spin.valueChanged.connect(lambda _v: self._store())
        self.o_choices.textEdited.connect(self._choices_edited)
        self.o_choice_default.currentTextChanged.connect(lambda _t: self._store())

        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Cancel", self.reject, "ghost"))
        row.addWidget(button("Save", self._save, "primary", "check"))
        layout.addLayout(row)

        self._refresh_list()
        if self.options:
            self.list.setCurrentRow(0)
        else:
            self._show_option(-1)

    # ------------------------------------------------------------------ editing
    def _title_edited(self, text: str) -> None:
        if not self._name_touched:
            self.name.setText(_slug(text) or "settings")
        self._update_preview()

    def _label_edited(self, text: str) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self.options) and self.options[row].get("_auto_key", False):
            self.o_key.setText(_slug(text))
        self._store()

    def _choices_edited(self, _text: str) -> None:
        current = self.o_choice_default.currentText()
        self._loading = True
        self.o_choice_default.clear()
        self.o_choice_default.addItems(self._choices())
        if current in self._choices():
            self.o_choice_default.setCurrentText(current)
        self._loading = False
        self._store()

    def _choices(self) -> list[str]:
        return [c.strip() for c in self.o_choices.text().split(",") if c.strip()]

    def _type_changed(self) -> None:
        if self._loading:
            return
        kind = self.o_type.currentData()
        if kind == "int":
            self.o_min.setValue(0), self.o_max.setValue(10), self.o_step.setValue(1), self.o_default.setValue(1)
        elif kind == "decimal":
            self.o_min.setValue(0), self.o_max.setValue(1), self.o_step.setValue(0.1), self.o_default.setValue(0.5)
        elif kind == "choice" and not self._choices():
            self.o_choices.setText("easy, normal, hard")
            self._choices_edited("")
        self._show_rows(kind)
        self._store()

    def _show_rows(self, kind: str) -> None:
        number = kind in ("int", "decimal")
        decimals = 2 if kind == "decimal" else 0
        for spin in (self.o_default, self.o_min, self.o_max, self.o_step):
            spin.setDecimals(decimals)
            self.editor_form.setRowVisible(spin, number)
        self.editor_form.setRowVisible(self.o_bool, kind == "bool")
        self.editor_form.setRowVisible(self.o_choices, kind == "choice")
        self.editor_form.setRowVisible(self.o_choice_default, kind == "choice")

    def _store(self) -> None:
        if self._loading:
            return
        row = self.list.currentRow()
        if not 0 <= row < len(self.options):
            return
        kind = self.o_type.currentData()
        option = {"key": self.o_key.text().strip(), "label": self.o_label.text().strip(), "type": kind,
                  "_auto_key": self.options[row].get("_auto_key", False)
                  and self.o_key.text().strip() == _slug(self.o_label.text())}
        if kind == "bool":
            option["default"] = self.o_bool.isChecked()
        elif kind in ("int", "decimal"):
            cast = int if kind == "int" else float
            option.update(default=cast(self.o_default.value()), min=cast(self.o_min.value()),
                          max=cast(self.o_max.value()), step=cast(self.o_step.value()))
        else:
            option.update(choices=self._choices(), default=self.o_choice_default.currentText())
        self.options[row] = option
        item = self.list.item(row)
        item.setText(option["label"] or option["key"] or "(new setting)")
        self._update_preview()

    def _show_option(self, row: int) -> None:
        has = 0 <= row < len(self.options)
        self.editor.setEnabled(has)
        if not has:
            self._update_preview()
            return
        o = self.options[row]
        self._loading = True
        self.o_label.setText(o.get("label", ""))
        self.o_key.setText(o.get("key", ""))
        kind = o.get("type", "bool")
        self.o_type.setCurrentIndex(max(0, self.o_type.findData(kind)))
        self.o_bool.setChecked(bool(o.get("default")) if kind == "bool" else True)
        if kind in ("int", "decimal"):
            for spin, key in ((self.o_min, "min"), (self.o_max, "max"), (self.o_step, "step"),
                              (self.o_default, "default")):
                spin.setValue(float(o.get(key, 0) or 0))
        choices = o.get("choices", []) if kind == "choice" else []
        self.o_choices.setText(", ".join(choices))
        self.o_choice_default.clear()
        self.o_choice_default.addItems(choices)
        if kind == "choice":
            self.o_choice_default.setCurrentText(str(o.get("default", "")))
        self._show_rows(kind)
        self._loading = False
        self._update_preview()

    def _refresh_list(self) -> None:
        self.list.clear()
        for o in self.options:
            self.list.addItem(o.get("label") or o.get("key") or "(new setting)")
        self.add_button.setEnabled(len(self.options) < MAX_OPTIONS)

    def add_option(self) -> None:
        if len(self.options) >= MAX_OPTIONS:
            return
        used = {o.get("key") for o in self.options}
        n = 1
        while f"setting_{n}" in used:
            n += 1
        self.options.append({"key": f"setting_{n}", "label": f"Setting {n}", "type": "bool", "default": True,
                             "_auto_key": True})
        self._refresh_list()
        self.list.setCurrentRow(len(self.options) - 1)
        self.o_label.setFocus()
        self.o_label.selectAll()

    def remove_option(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self.options):
            del self.options[row]
            self._refresh_list()
            self.list.setCurrentRow(min(row, len(self.options) - 1))
            self._update_preview()

    def _update_preview(self) -> None:
        self.preview.show_page(self.display.text().strip(), self.options)

    # ------------------------------------------------------------------ saving
    def element(self) -> ConfigElement:
        options = [{k: v for k, v in o.items() if not k.startswith("_")} for o in self.options]
        title = self.display.text().strip()
        return ConfigElement(self.name.text().strip(), title, title=title, options=options)

    def _save(self) -> None:
        try:
            self.store.save(self.element(), old_name=self.original.name if self.original else None)
        except (ElementError, OSError) as exc:
            QMessageBox.warning(self, "Cannot save", str(exc))
            return
        self.accept()
