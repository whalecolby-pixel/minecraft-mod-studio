"""Screen designer: lay out labels, boxes and buttons on a panel, drawn at 2x GUI scale."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGraphicsItem, QGraphicsRectItem,
    QGraphicsScene, QGraphicsSimpleTextItem, QGraphicsView, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QMessageBox, QPushButton, QSpinBox, QSplitter, QVBoxLayout, QWidget,
)

from modstudio.core.designers import BUTTON_ACTIONS, ScreenElement
from modstudio.core.elements import ElementError, ElementStore

SCALE = 2
DEFAULTS = {
    "label": {"w": 100, "h": 10, "text": "Text", "color": "#ffffff"},
    "button": {"w": 80, "h": 20, "text": "Button", "color": "#ffffff", "action": "close", "value": ""},
    "box": {"w": 60, "h": 30, "text": "", "color": "#334455"},
}
ACTION_LABELS = {"close": "Close the screen", "command": "Run a command", "screen": "Open another screen"}


class WidgetItem(QGraphicsRectItem):
    def __init__(self, widget: dict, designer: "ScreenDesigner"):
        super().__init__()
        self.widget = widget
        self.designer = designer
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable
                      | QGraphicsItem.ItemSendsGeometryChanges)
        self.label = QGraphicsSimpleTextItem(self)
        font = QFont("monospace")
        font.setPixelSize(8 * SCALE)
        self.label.setFont(font)
        self.refresh()

    def refresh(self) -> None:
        w = self.widget
        self.setRect(0, 0, int(w["w"]) * SCALE, int(w["h"]) * SCALE)
        self.setPos(int(w["x"]) * SCALE, int(w["y"]) * SCALE)
        color = QColor(w.get("color", "#ffffff"))
        if w["type"] == "box":
            fill = QColor(color)
            fill.setAlpha(0xC0)
            self.setBrush(QBrush(fill))
            self.setPen(QPen(Qt.NoPen))
            self.label.setText("")
        elif w["type"] == "button":
            self.setBrush(QBrush(QColor("#6f6f6f")))
            self.setPen(QPen(QColor("#000000"), 2))
            self.label.setBrush(color)
            self.label.setText(w.get("text", ""))
            text = self.label.boundingRect()
            self.label.setPos((self.rect().width() - text.width()) / 2, (self.rect().height() - text.height()) / 2)
        else:
            self.setBrush(QBrush(Qt.NoBrush))
            self.setPen(QPen(QColor(255, 255, 255, 40), 1, Qt.DotLine))
            self.label.setBrush(color)
            self.label.setText(w.get("text", ""))
            self.label.setPos(0, 0)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange:
            panel_w, panel_h = self.designer.panel_size()
            x = max(0, min(round(value.x() / SCALE), panel_w - int(self.widget["w"])))
            y = max(0, min(round(value.y() / SCALE), panel_h - int(self.widget["h"])))
            self.widget["x"], self.widget["y"] = x, y
            self.designer.position_changed(self)
            value.setX(x * SCALE)
            value.setY(y * SCALE)
            return value
        return super().itemChange(change, value)


class ScreenDesigner(QDialog):
    def __init__(self, store: ElementStore, screens: list[str], screen: ScreenElement | None = None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.store = store
        self.original = screen
        s = screen or ScreenElement("", "")
        self.other_screens = [n for n in screens if n != s.name]
        self.setWindowTitle(f"Edit Screen: {s.name}" if screen else "New Screen")
        self.resize(1100, 640)
        self.widgets = [dict(w) for w in s.widgets]
        self.items: list[WidgetItem] = []
        self._updating = False

        self.name = QLineEdit(s.name)
        self.name.setPlaceholderText("ruby_guide")
        self.title = QLineEdit(s.title if screen else "")
        self.title.setPlaceholderText("Ruby Guide")
        self.width_box = QSpinBox()
        self.width_box.setRange(40, 420)
        self.width_box.setValue(int(s.width))
        self.height_box = QSpinBox()
        self.height_box.setRange(30, 240)
        self.height_box.setValue(int(s.height))
        self.pause = QCheckBox("Pause the game while open (single player)")
        self.pause.setChecked(bool(s.pause_game))
        for box in (self.width_box, self.height_box):
            box.valueChanged.connect(self._panel_changed)
        panel_box = QGroupBox("Screen")
        pf = QFormLayout(panel_box)
        pf.addRow("Name", self.name)
        pf.addRow("Title", self.title)
        size = QHBoxLayout()
        size.addWidget(self.width_box)
        size.addWidget(QLabel("×"))
        size.addWidget(self.height_box)
        pf.addRow("Panel size", size)
        pf.addRow("", self.pause)

        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._list_selected)
        add_row = QHBoxLayout()
        for kind in ("label", "button", "box"):
            button = QPushButton(f"+ {kind.capitalize()}")
            button.clicked.connect(lambda _c=False, k=kind: self.add_widget(k))
            add_row.addWidget(button)
        delete = QPushButton("Delete")
        delete.clicked.connect(self.delete_widget)
        add_row.addWidget(delete)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(panel_box)
        ll.addWidget(QLabel("Parts (later ones draw on top):"))
        ll.addWidget(self.list, 1)
        ll.addLayout(add_row)

        self.scene = QGraphicsScene(self)
        self.scene.setBackgroundBrush(QColor("#1b1b1b"))
        self.scene.selectionChanged.connect(self._scene_selected)
        self.panel = QGraphicsRectItem()
        self.panel.setPen(QPen(QColor("#ffffff"), 2))
        self.panel.setBrush(QBrush(QColor(0, 0, 0, 90)))
        self.panel.setZValue(-10)
        self.scene.addItem(self.panel)
        self.view = QGraphicsView(self.scene)
        self.view.setRenderHint(QPainter.TextAntialiasing)

        # widget properties
        self.props_box = QGroupBox("Part")
        form = QFormLayout(self.props_box)
        self.text = QLineEdit()
        self.x = QSpinBox()
        self.y = QSpinBox()
        self.w = QSpinBox()
        self.h = QSpinBox()
        for box in (self.x, self.y, self.w, self.h):
            box.setRange(0, 420)
        self.color = QPushButton()
        self.color.clicked.connect(self._pick_color)
        self.action = QComboBox()
        for key in BUTTON_ACTIONS:
            self.action.addItem(ACTION_LABELS[key], key)
        self.value = QComboBox()
        self.value.setEditable(True)
        form.addRow("Text", self.text)
        pos = QHBoxLayout()
        pos.addWidget(self.x)
        pos.addWidget(self.y)
        form.addRow("Position (x, y)", pos)
        dims = QHBoxLayout()
        dims.addWidget(self.w)
        dims.addWidget(self.h)
        form.addRow("Size (w, h)", dims)
        form.addRow("Colour", self.color)
        form.addRow("When clicked", self.action)
        self.value_label = QLabel("Command")
        form.addRow(self.value_label, self.value)
        for signal in (self.text.textEdited, self.x.valueChanged, self.y.valueChanged, self.w.valueChanged,
                       self.h.valueChanged, self.action.currentIndexChanged, self.value.currentTextChanged):
            signal.connect(self._props_edited)
        note = QLabel("<small>Sizes are GUI pixels (a button is usually 20 high). The panel is centred on the "
                      "player's screen. Commands run with the player's own permissions.</small>")
        note.setWordWrap(True)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.props_box)
        rl.addWidget(note)
        rl.addStretch(1)

        splitter = QSplitter()
        splitter.addWidget(left)
        splitter.addWidget(self.view)
        splitter.addWidget(right)
        splitter.setSizes([280, 560, 260])
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(splitter, 1)
        layout.addWidget(buttons)

        for widget in self.widgets:
            self._add_item(widget)
        self._panel_changed()
        self._refresh_list()
        self._show_props(None)

    # ------------------------------------------------------------------
    def panel_size(self) -> tuple[int, int]:
        return self.width_box.value(), self.height_box.value()

    def _panel_changed(self) -> None:
        w, h = self.panel_size()
        self.panel.setRect(QRectF(0, 0, w * SCALE, h * SCALE))
        self.scene.setSceneRect(QRectF(-20, -20, w * SCALE + 40, h * SCALE + 40))

    def _add_item(self, widget: dict) -> WidgetItem:
        item = WidgetItem(widget, self)
        item.setZValue(len(self.items))
        self.scene.addItem(item)
        self.items.append(item)
        return item

    def add_widget(self, kind: str) -> None:
        widget = {"type": kind, "x": 10, "y": 10 + 12 * (len(self.widgets) % 8), **DEFAULTS[kind]}
        pw, ph = self.panel_size()
        widget["w"], widget["h"] = min(widget["w"], pw - 10), min(widget["h"], ph - 10)
        widget["y"] = min(widget["y"], ph - widget["h"])
        self.widgets.append(widget)
        self._add_item(widget)
        self._refresh_list()
        self.list.setCurrentRow(len(self.widgets) - 1)

    def delete_widget(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self.widgets):
            self.scene.removeItem(self.items.pop(row))
            self.widgets.pop(row)
            self._refresh_list()
            self._show_props(None)

    def _refresh_list(self) -> None:
        self.list.blockSignals(True)
        current = self.list.currentRow()
        self.list.clear()
        for w in self.widgets:
            self.list.addItem(f"{w['type']}: {w.get('text') or w.get('color')}")
        self.list.setCurrentRow(min(current, len(self.widgets) - 1))
        self.list.blockSignals(False)

    def _list_selected(self, row: int) -> None:
        self.scene.blockSignals(True)
        self.scene.clearSelection()
        if 0 <= row < len(self.items):
            self.items[row].setSelected(True)
        self.scene.blockSignals(False)
        self._show_props(row if 0 <= row < len(self.items) else None)

    def _scene_selected(self) -> None:
        selected = [i for i in self.scene.selectedItems() if isinstance(i, WidgetItem)]
        if len(selected) == 1:
            row = self.items.index(selected[0])
            self.list.blockSignals(True)
            self.list.setCurrentRow(row)
            self.list.blockSignals(False)
            self._show_props(row)

    def position_changed(self, item: WidgetItem) -> None:
        if self.items and item in self.items and self.list.currentRow() == self.items.index(item):
            self._updating = True
            self.x.setValue(int(item.widget["x"]))
            self.y.setValue(int(item.widget["y"]))
            self._updating = False

    def _show_props(self, row: int | None) -> None:
        self._updating = True
        self.props_box.setEnabled(row is not None)
        if row is not None:
            w = self.widgets[row]
            self.props_box.setTitle(w["type"].capitalize())
            self.text.setText(w.get("text", ""))
            self.text.setEnabled(w["type"] != "box")
            for box, key in ((self.x, "x"), (self.y, "y"), (self.w, "w"), (self.h, "h")):
                box.setValue(int(w[key]))
            self.color.setText(w.get("color", "#ffffff"))
            self.color.setStyleSheet(f"background: {w.get('color', '#ffffff')};")
            is_button = w["type"] == "button"
            self.action.setEnabled(is_button)
            self.value.setEnabled(is_button)
            self.action.setCurrentIndex(max(0, self.action.findData(w.get("action", "close"))))
            self._fill_values(w.get("action", "close"), w.get("value", ""))
        self._updating = False

    def _fill_values(self, action: str, value: str) -> None:
        self.value.blockSignals(True)
        self.value.clear()
        if action == "screen":
            self.value.addItems(self.other_screens + ([self.name.text().strip()] if self.name.text().strip() else []))
            self.value_label.setText("Screen")
        else:
            self.value_label.setText("Command" if action == "command" else "")
        self.value.setCurrentText(value)
        self.value.setVisible(action != "close")
        self.value.blockSignals(False)

    def _props_edited(self) -> None:
        if self._updating:
            return
        row = self.list.currentRow()
        if not 0 <= row < len(self.widgets):
            return
        w = self.widgets[row]
        w["text"] = self.text.text()
        w["x"], w["y"], w["w"], w["h"] = self.x.value(), self.y.value(), self.w.value(), self.h.value()
        if w["type"] == "button":
            action = self.action.currentData()
            if action != w.get("action"):
                w["action"] = action
                self._fill_values(action, "")
            w["value"] = self.value.currentText().strip()
        self.items[row].refresh()
        self.list.item(row).setText(f"{w['type']}: {w.get('text') or w.get('color')}")

    def _pick_color(self) -> None:
        row = self.list.currentRow()
        if not 0 <= row < len(self.widgets):
            return
        color = QColorDialog.getColor(QColor(self.widgets[row].get("color", "#ffffff")), self)
        if color.isValid():
            self.widgets[row]["color"] = color.name()
            self._show_props(row)
            self.items[row].refresh()

    # ------------------------------------------------------------------
    def screen(self) -> ScreenElement:
        name = self.name.text().strip()
        return ScreenElement(name, "", title=self.title.text().strip(), width=self.width_box.value(),
                             height=self.height_box.value(), widgets=[dict(w) for w in self.widgets],
                             pause_game=self.pause.isChecked())

    def _save(self) -> None:
        element = self.screen()
        problems = [f"Button {w.get('text')!r} opens a screen that does not exist."
                    for w in element.widgets if w["type"] == "button" and w.get("action") == "screen"
                    and w.get("value") not in self.other_screens + [element.name]]
        try:
            if problems:
                raise ElementError("\n".join(problems))
            self.store.save(element, old_name=self.original.name if self.original else None)
        except (ElementError, OSError) as exc:
            QMessageBox.warning(self, "Cannot save", str(exc))
            return
        self.accept()
