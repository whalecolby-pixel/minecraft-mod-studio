"""Translations: every name in the mod in one table, with a column for each language."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QHeaderView, QMessageBox, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from modstudio.core.translations import LANGUAGES, Table
from modstudio.ui import theme
from modstudio.ui.widgets import button, label


class TranslationsDialog(QDialog):
    def __init__(self, table: Table, save: Callable[[Table], None], parent: QWidget | None = None):
        super().__init__(parent)
        self.table_data = table
        self.save_fn = save
        self.setWindowTitle("Translations")
        self.resize(1000, 640)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(label("Names in other languages", "h2"))
        layout.addWidget(label("Players see these when their game is set to that language. Empty cells use the "
                               "English name. Double-click a cell to type.", "muted", wrap=True))

        row = QHBoxLayout()
        self.add_box = QComboBox()
        self.add_box.addItem("Add a language…", "")
        for code, name in LANGUAGES.items():
            self.add_box.addItem(f"{name}  ({code})", code)
        self.add_box.activated.connect(self._add_language)
        row.addWidget(self.add_box)
        self.remove_box = QComboBox()
        self.remove_box.activated.connect(self._remove_language)
        row.addWidget(self.remove_box)
        row.addStretch(1)
        self.summary = label("", "muted")
        row.addWidget(self.summary)
        layout.addLayout(row)

        self.grid = QTableWidget()
        self.grid.setAlternatingRowColors(False)
        self.grid.verticalHeader().setVisible(False)
        self.grid.setSelectionMode(QAbstractItemView.SingleSelection)
        self.grid.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed |
                                  QAbstractItemView.AnyKeyPressed)
        self.grid.itemChanged.connect(self._edited)
        layout.addWidget(self.grid, 1)

        buttons = QHBoxLayout()
        buttons.addWidget(label("Tip: Minecraft lets you test a language in Options → Language.", "faint"))
        buttons.addStretch(1)
        buttons.addWidget(button("Cancel", self.reject, "ghost"))
        ok = button("Save", self._save, "primary", "check")
        ok.setDefault(True)
        buttons.addWidget(ok)
        layout.addLayout(buttons)
        self._fill()

    def _fill(self) -> None:
        self._filling = True
        langs = self.table_data.languages
        keys = list(self.table_data.english)
        self.grid.clear()
        self.grid.setColumnCount(2 + len(langs))
        self.grid.setRowCount(len(keys))
        self.grid.setHorizontalHeaderLabels(["What", "English"] + [LANGUAGES.get(c, c) for c in langs])
        for r, key in enumerate(keys):
            kind, english = self.table_data.english[key]
            what = QTableWidgetItem(kind)
            what.setFlags(Qt.ItemIsEnabled)
            what.setToolTip(key)
            what.setForeground(QBrush(QColor(theme.MUTED)))
            self.grid.setItem(r, 0, what)
            en = QTableWidgetItem(english)
            en.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.grid.setItem(r, 1, en)
            for c, code in enumerate(langs, start=2):
                text = self.table_data.translations.get(code, {}).get(key, "")
                item = QTableWidgetItem(text)
                item.setData(Qt.UserRole, (code, key))
                if not text:
                    amber = QColor(theme.AMBER)
                    amber.setAlpha(28)
                    item.setBackground(QBrush(amber))
                self.grid.setItem(r, c, item)
        header = self.grid.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        for c in range(1, self.grid.columnCount()):
            header.setSectionResizeMode(c, QHeaderView.Stretch)
        self.remove_box.clear()
        self.remove_box.addItem("Remove a language…", "")
        for code in langs:
            self.remove_box.addItem(LANGUAGES.get(code, code), code)
        self.remove_box.setVisible(bool(langs))
        self._summarise()
        self._filling = False

    def _summarise(self) -> None:
        langs = self.table_data.languages
        if not langs:
            self.summary.setText("No other languages yet: add one on the left.")
            return
        parts = []
        for code in langs:
            missing = self.table_data.missing(code)
            parts.append(f"{LANGUAGES.get(code, code)}: {'done ✓' if not missing else f'{missing} to go'}")
        self.summary.setText("   ·   ".join(parts))

    def _edited(self, item: QTableWidgetItem) -> None:
        if self._filling:
            return
        data = item.data(Qt.UserRole)
        if not data:
            return
        code, key = data
        self.table_data.set(code, key, item.text())
        item.setBackground(QBrush(Qt.transparent) if item.text().strip() else QBrush(QColor(255, 191, 71, 28)))
        self._summarise()

    def _add_language(self) -> None:
        code = self.add_box.currentData()
        self.add_box.setCurrentIndex(0)
        if code:
            self.table_data.add_language(code)
            self._fill()

    def _remove_language(self) -> None:
        code = self.remove_box.currentData()
        if not code:
            return
        if QMessageBox.question(self, "Remove language", f"Remove {LANGUAGES.get(code, code)} and its names?") \
                == QMessageBox.Yes:
            self.table_data.remove_language(code)
            self._fill()
        else:
            self.remove_box.setCurrentIndex(0)

    def _save(self) -> None:
        try:
            self.save_fn(self.table_data)
        except OSError as exc:
            QMessageBox.warning(self, "Cannot save", str(exc))
            return
        self.accept()
