"""Scratch-style event editor: drag coloured blocks into a stack under a "when" hat.

Checks ("if" blocks) hold two stacks, for yes and no. Blocks after an "if" run either way.
The script is saved as the same event graph the node editor uses (see core/logic_blocks.py).
"""

from __future__ import annotations

import itertools

from PySide6.QtCore import QMimeData, QPoint, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QLayout, QLineEdit, QMessageBox, QScrollArea, QSizePolicy, QSpinBox, QToolButton, QVBoxLayout, QWidget,
)

from modstudio.core.designers import NODE_SPECS, TRIGGERS, EventElement, node_category
from modstudio.core.elements import ElementError, ElementStore
from modstudio.core.logic_blocks import script_from_graph, to_event
from modstudio.ui.widgets import button, label

MIME = "application/x-modstudio-block"
COLORS = {"hat": "#3fae5a", "condition": "#e0a526", "action": "#4c7fe0"}
_uids = itertools.count(1)


def _darker(color: str, factor: int = 130) -> str:
    return QColor(color).darker(factor).name()


def _block_style(color: str) -> str:
    return (f"background: {color}; border: 1px solid {_darker(color)}; border-radius: 8px;"
            f" color: white; font-weight: 600;")


def _with_uids(blocks: list[dict]) -> list[dict]:
    out = []
    for b in blocks:
        b = dict(b, params=dict(b.get("params", {})), _uid=next(_uids))
        if node_category(b["kind"]) == "condition":
            b["yes"] = _with_uids(b.get("yes", []))
            b["no"] = _with_uids(b.get("no", []))
        out.append(b)
    return out


def _clean(blocks: list[dict]) -> list[dict]:
    out = []
    for b in blocks:
        c = {"kind": b["kind"], "params": dict(b.get("params", {}))}
        if node_category(b["kind"]) == "condition":
            c["yes"] = _clean(b.get("yes", []))
            c["no"] = _clean(b.get("no", []))
        out.append(c)
    return out


class PaletteBlock(QLabel):
    """A block in the palette: drag it into the script, or click to add it at the end."""

    clicked = Signal(str)

    def __init__(self, kind: str, parent: QWidget | None = None):
        title, category, _params = NODE_SPECS[kind]
        super().__init__(("if  " + title + "  then") if category == "condition" else title, parent)
        self.kind = kind
        self.setStyleSheet(_block_style(COLORS[category]) + " padding: 7px 10px;")
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip("Drag into the script, or click to add it at the end")
        self._press: QPoint | None = None

    def mousePressEvent(self, event):
        self._press = event.position().toPoint()

    def mouseMoveEvent(self, event):
        if self._press is not None and (event.position().toPoint() - self._press).manhattanLength() > 6:
            _start_drag(self, f"new:{self.kind}")
            self._press = None

    def mouseReleaseEvent(self, event):
        if self._press is not None:
            self.clicked.emit(self.kind)
        self._press = None


def _start_drag(widget: QWidget, payload: str) -> None:
    drag = QDrag(widget)
    mime = QMimeData()
    mime.setData(MIME, payload.encode())
    drag.setMimeData(mime)
    pixmap = QPixmap(widget.size())
    pixmap.fill(Qt.transparent)
    widget.render(pixmap)
    faded = QPixmap(pixmap.size())
    faded.fill(Qt.transparent)
    painter = QPainter(faded)
    painter.setOpacity(0.75)
    painter.drawPixmap(0, 0, pixmap)
    painter.end()
    drag.setPixmap(faded)
    drag.setHotSpot(QPoint(16, 12))
    drag.exec(Qt.MoveAction | Qt.CopyAction)


class Stack(QWidget):
    """A vertical list of blocks that accepts drops (the script itself, or an if's yes/no part)."""

    def __init__(self, editor: "BlocksEditor", blocks: list[dict], empty_text: str = ""):
        super().__init__()
        self.editor = editor
        self.blocks = blocks
        self.setAcceptDrops(True)
        self.layout_ = QVBoxLayout(self)
        self.layout_.setSizeConstraint(QLayout.SetMinimumSize)
        self.layout_.setContentsMargins(0, 2, 0, 2)
        self.layout_.setSpacing(3)
        self.widgets: list[QWidget] = []
        for block in blocks:
            widget = BlockWidget(editor, block)
            self.widgets.append(widget)
            self.layout_.addWidget(widget)
        self.indicator = QFrame()
        self.indicator.setFixedHeight(4)
        self.indicator.setStyleSheet("background: white; border-radius: 2px;")
        self.indicator.hide()
        if not blocks:
            hint = QLabel(empty_text or "Drop blocks here")
            hint.setStyleSheet("color: rgba(255,255,255,0.45); font-style: italic; padding: 6px 8px;"
                               " border: 1px dashed rgba(255,255,255,0.25); border-radius: 6px;")
            self.layout_.addWidget(hint)
        self.setMinimumHeight(30)

    def _index_at(self, y: float) -> int:
        for i, widget in enumerate(self.widgets):
            if y < widget.geometry().center().y():
                return i
        return len(self.widgets)

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(MIME):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if not event.mimeData().hasFormat(MIME):
            return
        event.acceptProposedAction()
        index = self._index_at(event.position().y())
        self.layout_.removeWidget(self.indicator)
        self.layout_.insertWidget(index, self.indicator)
        self.indicator.show()

    def dragLeaveEvent(self, _event):
        self.indicator.hide()

    def dropEvent(self, event):
        self.indicator.hide()
        payload = bytes(event.mimeData().data(MIME)).decode()
        index = self._index_at(event.position().y())
        event.acceptProposedAction()
        self.editor.drop(payload, self.blocks, index)


class BlockWidget(QFrame):
    def __init__(self, editor: "BlocksEditor", block: dict):
        super().__init__()
        self.editor = editor
        self.block = block
        kind = block["kind"]
        title, category, params = NODE_SPECS[kind]
        color = COLORS[category]
        self.setObjectName("block")
        self.setStyleSheet(f"QFrame#block {{ background: {color}; border: 1px solid {_darker(color)};"
                           f" border-radius: 8px; }} QLabel {{ color: white; font-weight: 600; background: transparent; }}")
        outer = QVBoxLayout(self)
        outer.setSizeConstraint(QLayout.SetMinimumSize)
        outer.setContentsMargins(8, 6, 6, 6)
        outer.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(6)
        grip = QLabel("⋮⋮")
        grip.setCursor(Qt.OpenHandCursor)
        grip.setToolTip("Drag to move")
        row.addWidget(grip)
        if category == "condition":
            row.addWidget(QLabel("if"))
        row.addWidget(QLabel(title))
        for key, text, ptype, _default in params:
            if text and len(params) > 1:
                row.addWidget(QLabel(text.lower() + ":"))
            row.addWidget(editor.param_widget(ptype, block["params"].get(key, ""),
                                              lambda v, k=key: editor.set_param(block, k, v)))
        if category == "condition":
            row.addWidget(QLabel("then"))
        row.addStretch(1)
        remove = QToolButton()
        remove.setText("✕")
        remove.setToolTip("Remove this block")
        remove.setStyleSheet("QToolButton { color: white; background: transparent; border: none; font-weight: 700; }")
        remove.clicked.connect(lambda: editor.remove(block))
        row.addWidget(remove)
        outer.addLayout(row)
        if category == "condition":
            yes = Stack(editor, block["yes"], "Drop blocks to run when it is true")
            outer.addWidget(self._inner(yes))
            outer.addWidget(QLabel("else"))
            no = Stack(editor, block["no"], "Drop blocks to run when it is not")
            outer.addWidget(self._inner(no))
        self._press: QPoint | None = None
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)

    def _inner(self, stack: Stack) -> QWidget:
        frame = QFrame()
        frame.setObjectName("slot")
        frame.setStyleSheet("QFrame#slot { background: rgba(0,0,0,0.22); border-radius: 6px; }")
        layout = QVBoxLayout(frame)
        layout.setSizeConstraint(QLayout.SetMinimumSize)
        layout.setContentsMargins(10, 4, 4, 4)
        layout.addWidget(stack)
        return frame

    def mousePressEvent(self, event):
        self._press = event.position().toPoint()

    def mouseMoveEvent(self, event):
        if self._press is not None and (event.position().toPoint() - self._press).manhattanLength() > 6:
            self._press = None
            _start_drag(self, f"move:{self.block['_uid']}")

    def mouseReleaseEvent(self, _event):
        self._press = None


class TrashZone(QLabel):
    def __init__(self, editor: "BlocksEditor"):
        super().__init__("🗑  Drop here to delete")
        self.editor = editor
        self.setAlignment(Qt.AlignCenter)
        self.setAcceptDrops(True)
        self.setStyleSheet("border: 1px dashed rgba(255,255,255,0.3); border-radius: 8px; padding: 10px;"
                           " color: rgba(255,255,255,0.6);")

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(MIME) and bytes(event.mimeData().data(MIME)).decode().startswith("move:"):
            event.acceptProposedAction()

    def dropEvent(self, event):
        payload = bytes(event.mimeData().data(MIME)).decode()
        found = self.editor.find(int(payload.split(":", 1)[1]))
        if found:
            self.editor.remove(found[0][found[1]])
        event.acceptProposedAction()


class BlocksEditor(QDialog):
    def __init__(self, store: ElementStore, screens: list[str], mod_items: list[str], event: EventElement | None = None,
                 parent: QWidget | None = None, settings: list[str] | None = None, mobs: list[str] | None = None,
                 draft: EventElement | None = None, lists: dict[str, list[str]] | None = None):
        super().__init__(parent)
        self.store = store
        self.screens = screens
        self.settings = settings or []
        self.mobs = mobs or []
        self.lists = {"setting": self.settings, "mob": self.mobs, "screen": self.screens, **(lists or {})}
        self.mod_items = mod_items
        self.original = event
        self.switch_to_graph: EventElement | None = None
        e = draft or event or EventElement("", "", trigger="block_broken")
        self.script = _with_uids(script_from_graph(e))
        self.setWindowTitle(f"Edit event: {e.name}" if event else "New event")
        self.resize(1120, 700)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(label("Event", "h2"))
        head.addStretch(1)
        head.addWidget(QLabel("Name"))
        self.name = QLineEdit(e.name)
        self.name.setPlaceholderText("lucky_dirt")
        self.name.setMaximumWidth(220)
        head.addWidget(self.name)
        head.addWidget(button("Node graph view", self._to_graph, "ghost", "",
                              tip="Show the same event as boxes joined by arrows"))
        layout.addLayout(head)
        layout.addWidget(label("Drag blocks from the left into the stack under the green 'When' block. "
                               "Yellow 'if' blocks check something; blue blocks do something. Item ids like "
                               "ruby mean your mod; others need minecraft: in front.", "muted", wrap=True))

        body = QHBoxLayout()
        body.setSpacing(14)
        palette_host = QWidget()
        palette = QVBoxLayout(palette_host)
        palette.setContentsMargins(0, 0, 6, 0)
        palette.setSpacing(5)
        for category, title in (("condition", "Checks"), ("action", "Actions")):
            palette.addWidget(label(title, "h3"))
            for kind, (_t, cat, _p) in NODE_SPECS.items():
                if cat == category:
                    block = PaletteBlock(kind)
                    block.clicked.connect(lambda k: self.drop(f"new:{k}", self.script, len(self.script)))
                    palette.addWidget(block)
        palette.addSpacing(10)
        palette.addWidget(TrashZone(self))
        palette.addStretch(1)
        palette_scroll = QScrollArea()
        palette_scroll.setWidgetResizable(True)
        palette_scroll.setFrameShape(QFrame.NoFrame)
        palette_scroll.setWidget(palette_host)
        palette_scroll.setFixedWidth(250)
        body.addWidget(palette_scroll)

        self.canvas = QScrollArea()
        self.canvas.setWidgetResizable(True)
        self.canvas.setObjectName("blocksCanvas")
        self.canvas.setStyleSheet("QScrollArea#blocksCanvas { background: #1b1d27; border-radius: 12px; }")
        body.addWidget(self.canvas, 1)
        layout.addLayout(body, 1)

        # The "when" hat block (trigger and its target).
        self.trigger = QComboBox()
        for key, (text, _kind) in TRIGGERS.items():
            self.trigger.addItem(text, key)
        self.trigger.setCurrentIndex(max(0, self.trigger.findData(e.trigger)))
        self.target = QComboBox()
        self.target.setEditable(True)
        self.target.addItems(mod_items)
        self.target.setCurrentText(e.target)
        self.target.lineEdit().setPlaceholderText("any")
        self.target.setMinimumWidth(200)
        self.trigger.currentIndexChanged.connect(self._trigger_changed)

        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Cancel", self.reject, "ghost"))
        row.addWidget(button("Save", self._save, "primary", "check"))
        layout.addLayout(row)
        self.rebuild()
        self._trigger_changed()

    # ------------------------------------------------------------------ model
    def param_widget(self, ptype: str, value, on_change) -> QWidget:
        if ptype == "int":
            widget = QSpinBox()
            widget.setRange(0, 100000)
            widget.setValue(int(float(value or 0)))
            widget.valueChanged.connect(on_change)
        elif ptype == "number":
            widget = QDoubleSpinBox()
            widget.setRange(0, 100)
            widget.setValue(float(value or 0))
            widget.valueChanged.connect(on_change)
        elif ptype.startswith("choice:") or ptype in self.lists:
            widget = QComboBox()
            options = (ptype.split(":", 1)[1].split("|") if ptype.startswith("choice:")
                       else self.lists[ptype])
            widget.addItems(options)
            if value in options:
                widget.setCurrentText(str(value))
            elif options:
                on_change(options[0])
            widget.currentTextChanged.connect(on_change)
        else:
            widget = QComboBox()
            widget.setEditable(True)
            if ptype in ("item", "block"):
                widget.addItems(self.mod_items)
            widget.setCurrentText(str(value))
            widget.setMinimumWidth(230 if ptype in ("sound", "effect", "text") else 160)
            widget.currentTextChanged.connect(lambda text: on_change(text.strip()))
        widget.setStyleSheet("color: #111; background: rgba(255,255,255,0.92); border-radius: 5px; padding: 1px 4px;")
        return widget

    def set_param(self, block: dict, key: str, value) -> None:
        block["params"][key] = value

    def find(self, uid: int, blocks: list[dict] | None = None) -> tuple[list[dict], int] | None:
        blocks = self.script if blocks is None else blocks
        for i, b in enumerate(blocks):
            if b["_uid"] == uid:
                return blocks, i
            if node_category(b["kind"]) == "condition":
                found = self.find(uid, b["yes"]) or self.find(uid, b["no"])
                if found:
                    return found
        return None

    def _contains(self, block: dict, target: list[dict]) -> bool:
        if node_category(block["kind"]) != "condition":
            return False
        for inner in (block["yes"], block["no"]):
            if inner is target or any(self._contains(b, target) for b in inner):
                return True
        return False

    def drop(self, payload: str, target: list[dict], index: int) -> None:
        how, _, value = payload.partition(":")
        if how == "new":
            params = {key: default for key, _l, _t, default in NODE_SPECS[value][2]}
            block = {"kind": value, "params": params, "_uid": next(_uids)}
            if node_category(value) == "condition":
                block["yes"], block["no"] = [], []
            target.insert(index, block)
        else:
            found = self.find(int(value))
            if not found:
                return
            source, i = found
            block = source[i]
            if self._contains(block, target):
                return  # an "if" cannot go inside itself
            if source is target and i < index:
                index -= 1
            del source[i]
            target.insert(index, block)
        self.rebuild()

    def remove(self, block: dict) -> None:
        found = self.find(block["_uid"])
        if found:
            del found[0][found[1]]
            self.rebuild()

    # ------------------------------------------------------------------ view
    def rebuild(self) -> None:
        scroll = self.canvas.verticalScrollBar().value()
        old = self.canvas.takeWidget()
        host = QWidget()
        host.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(host)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(0)
        hat = QFrame()
        hat.setObjectName("hat")
        hat.setStyleSheet(f"QFrame#hat {{ background: {COLORS['hat']}; border: 1px solid {_darker(COLORS['hat'])};"
                          " border-top-left-radius: 16px; border-top-right-radius: 16px;"
                          " border-bottom-left-radius: 6px; border-bottom-right-radius: 6px; }"
                          " QLabel { color: white; font-weight: 700; background: transparent; }")
        hat_row = QHBoxLayout(hat)
        hat_row.setContentsMargins(12, 10, 12, 10)
        hat_row.addWidget(QLabel("When"))
        for widget in (self.trigger, self.target):
            widget.setParent(None)
            widget.setStyleSheet("color: #111; background: rgba(255,255,255,0.92); border-radius: 5px;"
                                 " padding: 1px 4px;")
        hat_row.addWidget(self.trigger)
        self.target_label = QLabel()
        hat_row.addWidget(self.target_label)
        hat_row.addWidget(self.target)
        hat_row.addStretch(1)
        layout.addWidget(hat, 0)
        stack = Stack(self, self.script, "Drag blocks here")
        stack_frame = QWidget()
        sf = QHBoxLayout(stack_frame)
        sf.setContentsMargins(14, 2, 0, 0)
        sf.addWidget(stack)
        layout.addWidget(stack_frame)
        layout.addStretch(1)
        self.canvas.setWidget(host)
        if old:
            old.deleteLater()
        self.canvas.verticalScrollBar().setValue(scroll)
        self._trigger_changed()

    def _trigger_changed(self) -> None:
        key = self.trigger.currentData()
        what = TRIGGERS[key][1]
        self.target.setVisible(bool(what))
        if hasattr(self, "target_label"):
            self.target_label.setVisible(bool(what))
            self.target_label.setText({"block": "block", "item": "item", "entity": "mob"}.get(what, ""))

    # ------------------------------------------------------------------ save
    def graph(self) -> EventElement:
        trigger = self.trigger.currentData()
        target = self.target.currentText().strip() if TRIGGERS[trigger][1] else ""
        return to_event(self.name.text().strip(), trigger, target, _clean(self.script))

    def _to_graph(self) -> None:
        self.switch_to_graph = self.graph()
        self.reject()

    def _save(self) -> None:
        element = self.graph()
        problems = element.validate(set(self.screens), set(self.settings))
        if not self.script:
            problems.append("Add at least one block under the 'When' block.")
        if problems:
            QMessageBox.warning(self, "Cannot save", "\n".join(dict.fromkeys(problems)))
            return
        try:
            self.store.save(element, old_name=self.original.name if self.original else None)
        except (ElementError, OSError) as exc:
            QMessageBox.warning(self, "Cannot save", str(exc))
            return
        self.accept()
