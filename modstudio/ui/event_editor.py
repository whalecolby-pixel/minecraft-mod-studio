"""Event graph editor: a trigger node, then conditions and actions joined by arrows.

Drag from a node's output dot (right side) onto another node to connect them. Conditions
have two outputs: yes (top) and no (bottom). Select a node or arrow and press Delete to
remove it. The graph is saved as an ``event`` element and compiled to Java on Generate.
"""

from __future__ import annotations

import itertools

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGraphicsEllipseItem, QGraphicsItem,
    QGraphicsPathItem, QGraphicsRectItem, QGraphicsScene, QGraphicsSimpleTextItem, QGraphicsView, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSpinBox, QSplitter,
    QVBoxLayout, QWidget,
)

from modstudio.core.designers import CLIENT_TRIGGERS, NODE_SPECS, OUTPUTS, TRIGGERS, EventElement, node_category
from modstudio.core.elements import ElementError, ElementStore

NODE_W, NODE_H = 190, 58
COLORS = {"trigger": "#3d6b35", "condition": "#7a5a17", "action": "#2f4f7f"}
PORT_LABELS = {"next": "", "yes": "yes", "no": "no"}


def summary(node: dict) -> str:
    kind = node["kind"]
    if kind == "trigger":
        return ""
    params = node.get("params", {})
    parts = [str(params.get(key, "")) for key, *_ in NODE_SPECS[kind][2]]
    text = " · ".join(p for p in parts if p)
    return text if len(text) < 34 else text[:31] + "…"


class PortItem(QGraphicsEllipseItem):
    def __init__(self, node_item: "NodeItem", port: str, y: float):
        super().__init__(-6, -6, 12, 12, node_item)
        self.node_item = node_item
        self.port = port
        self.setPos(NODE_W, y)
        self.setBrush(QBrush(QColor("#e0e0e0")))
        self.setPen(QPen(QColor("#202020")))
        self.setCursor(Qt.CrossCursor)
        self.setToolTip("Drag to the next step")
        if PORT_LABELS[port]:
            label = QGraphicsSimpleTextItem(PORT_LABELS[port], node_item)
            label.setBrush(QColor("#ffffff"))
            label.setPos(NODE_W - 28, y - 8)


class NodeItem(QGraphicsRectItem):
    def __init__(self, node: dict, editor: "EventEditor"):
        super().__init__(0, 0, NODE_W, NODE_H)
        self.node = node
        self.editor = editor
        category = node_category(node["kind"])
        self.setBrush(QBrush(QColor(COLORS[category])))
        self.setPen(QPen(QColor("#111111"), 1.5))
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable
                      | QGraphicsItem.ItemSendsGeometryChanges)
        self.setPos(float(node.get("x", 0)), float(node.get("y", 0)))
        self.title = QGraphicsSimpleTextItem(self)
        font = QFont()
        font.setBold(True)
        self.title.setFont(font)
        self.title.setBrush(QColor("#ffffff"))
        self.title.setPos(10, 8)
        self.detail = QGraphicsSimpleTextItem(self)
        self.detail.setBrush(QColor("#dddddd"))
        self.detail.setPos(10, 32)
        outputs = OUTPUTS[category]
        self.ports = {port: PortItem(self, port, NODE_H * (i + 1) / (len(outputs) + 1))
                      for i, port in enumerate(outputs)}
        if category != "trigger":
            dot = QGraphicsEllipseItem(-5, NODE_H / 2 - 5, 10, 10, self)
            dot.setBrush(QBrush(QColor("#a0a0a0")))
        self.refresh()

    def refresh(self) -> None:
        kind = self.node["kind"]
        if kind == "trigger":
            self.title.setText("When…")
            self.detail.setText(TRIGGERS[self.editor.trigger_key()][0][:34])
        else:
            self.title.setText(NODE_SPECS[kind][0])
            self.detail.setText(summary(self.node))

    def input_point(self) -> QPointF:
        return self.scenePos() + QPointF(0, NODE_H / 2)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionHasChanged:
            self.node["x"], self.node["y"] = round(self.pos().x()), round(self.pos().y())
            self.editor.update_links()
        return super().itemChange(change, value)


class LinkItem(QGraphicsPathItem):
    def __init__(self, source: NodeItem, port: str, target: NodeItem):
        super().__init__()
        self.source, self.port, self.target = source, port, target
        color = {"yes": "#7fd47f", "no": "#e08080"}.get(port, "#d0d0d0")
        self.setPen(QPen(QColor(color), 2.5))
        self.setFlags(QGraphicsItem.ItemIsSelectable)
        self.setZValue(-1)
        self.update_path()

    def update_path(self) -> None:
        start = self.source.ports[self.port].scenePos()
        self.setPath(curve(start, self.target.input_point()))


def curve(start: QPointF, end: QPointF) -> QPainterPath:
    path = QPainterPath(start)
    dx = max(40.0, abs(end.x() - start.x()) / 2)
    path.cubicTo(start + QPointF(dx, 0), end - QPointF(dx, 0), end)
    return path


class GraphScene(QGraphicsScene):
    def __init__(self, editor: "EventEditor"):
        super().__init__(editor)
        self.editor = editor
        self.drag_port: PortItem | None = None
        self.drag_line: QGraphicsPathItem | None = None
        self.setBackgroundBrush(QColor("#252525"))

    def mousePressEvent(self, event):
        item = self.itemAt(event.scenePos(), self.views()[0].transform()) if self.views() else None
        if isinstance(item, PortItem):
            self.drag_port = item
            self.drag_line = self.addPath(QPainterPath(), QPen(QColor("#ffffff"), 2, Qt.DashLine))
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.drag_port and self.drag_line:
            self.drag_line.setPath(curve(self.drag_port.scenePos(), event.scenePos()))
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.drag_port:
            port, self.drag_port = self.drag_port, None
            self.removeItem(self.drag_line)
            self.drag_line = None
            for item in self.items(event.scenePos()):
                node = item if isinstance(item, NodeItem) else item.parentItem()
                if isinstance(node, NodeItem) and node is not port.node_item and node.node["kind"] != "trigger":
                    self.editor.connect(port.node_item, port.port, node)
                    break
            return
        super().mouseReleaseEvent(event)


class EventEditor(QDialog):
    def __init__(self, store: ElementStore, screens: list[str], mod_items: list[str], event: EventElement | None = None,
                 parent: QWidget | None = None, settings: list[str] | None = None,
                 mobs: list[str] | None = None, draft: EventElement | None = None,
                 lists: dict[str, list[str]] | None = None):
        super().__init__(parent)
        self.store = store
        self.screens = screens
        self.settings = settings or []
        self.mobs = mobs or []
        self.lists = {"setting": self.settings, "mob": self.mobs, "screen": self.screens, **(lists or {})}
        self.original = event
        self.switch_to_blocks: EventElement | None = None
        e = draft or event or EventElement("", "")
        self.setWindowTitle(f"Edit Event: {e.name}" if event else "New Event")
        self.resize(1100, 640)
        self.nodes: list[dict] = [dict(n, params=dict(n.get("params", {}))) for n in e.nodes]
        self.node_items: dict[str, NodeItem] = {}
        self.links: list[LinkItem] = []
        self._ids = itertools.count(1)

        # ---- top: name, trigger, target
        self.name = QLineEdit(e.name)
        self.name.setPlaceholderText("lucky_ore")
        self.trigger = QComboBox()
        for key, (label, _kind) in TRIGGERS.items():
            self.trigger.addItem(label, key)
        self.trigger.setCurrentIndex(max(0, self.trigger.findData(e.trigger)))
        self.target = QLineEdit(e.target)
        self.target_label = QLabel()
        self.trigger.currentIndexChanged.connect(self._trigger_changed)
        top = QFormLayout()
        top.addRow("Event name", self.name)
        top.addRow("When", self.trigger)
        top.addRow(self.target_label, self.target)

        # ---- palette
        self.palette_list = QListWidget()
        for category, title in (("condition", "Checks"), ("action", "Actions")):
            header = QListWidgetItem(title)
            header.setFlags(Qt.NoItemFlags)
            font = header.font()
            font.setBold(True)
            header.setFont(font)
            self.palette_list.addItem(header)
            for kind, (label, cat, _params) in NODE_SPECS.items():
                if cat == category:
                    item = QListWidgetItem("   " + label)
                    item.setData(Qt.UserRole, kind)
                    self.palette_list.addItem(item)
        self.palette_list.itemDoubleClicked.connect(lambda item: self.add_node(item.data(Qt.UserRole)))
        add = QPushButton("Add step")
        add.clicked.connect(lambda: self.palette_list.currentItem()
                            and self.add_node(self.palette_list.currentItem().data(Qt.UserRole)))
        palette = QWidget()
        pl = QVBoxLayout(palette)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.addWidget(QLabel("Double-click to add:"))
        pl.addWidget(self.palette_list, 1)
        pl.addWidget(add)

        # ---- canvas
        self.scene = GraphScene(self)
        self.scene.selectionChanged.connect(self._selection_changed)
        self.view = QGraphicsView(self.scene)
        self.view.setRenderHint(QPainter.Antialiasing)
        self.view.setDragMode(QGraphicsView.RubberBandDrag)

        # ---- properties
        self.props_box = QGroupBox("Step")
        self.props = QFormLayout(self.props_box)
        delete = QPushButton("Delete selected")
        delete.clicked.connect(self.delete_selected)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.props_box)
        rl.addWidget(delete)
        help_text = QLabel("<small>Drag from a dot on the right of a step to the next step. Checks have a "
                           "<b>yes</b> and a <b>no</b> way out. Actions run as the player, where the event "
                           "happened. Item ids like <b>ruby</b> mean this mod; others need a namespace such as "
                           "<b>minecraft:diamond</b>.</small>")
        help_text.setWordWrap(True)
        rl.addWidget(help_text)
        rl.addStretch(1)

        splitter = QSplitter()
        splitter.addWidget(palette)
        splitter.addWidget(self.view)
        splitter.addWidget(right)
        splitter.setSizes([200, 640, 260])

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        blocks_view = buttons.addButton("Blocks view", QDialogButtonBox.ResetRole)
        blocks_view.setToolTip("Show this event as Scratch-style blocks (steps not joined to the start are left out)")
        blocks_view.clicked.connect(self._to_blocks)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(splitter, 1)
        layout.addWidget(buttons)

        self.mod_items = mod_items
        for node in self.nodes:
            self._add_item(node)
        for source, port, target in e.links:
            if source in self.node_items and target in self.node_items:
                self.connect(self.node_items[source], port, self.node_items[target])
        self._trigger_changed()
        self._selection_changed()

    # ------------------------------------------------------------- graph
    def trigger_key(self) -> str:
        return self.trigger.currentData()

    def _trigger_changed(self) -> None:
        kind = TRIGGERS[self.trigger_key()][1]
        self.target_label.setText({"block": "Which block", "item": "Which item", "entity": "Which mob"}.get(kind, ""))
        self.target.setVisible(bool(kind))
        self.target.setPlaceholderText({"block": "ruby_ore (empty = any block)", "item": "ruby (empty = any item)",
                                        "entity": "minecraft:zombie (empty = any mob)"}.get(kind, ""))
        for item in self.node_items.values():
            item.refresh()

    def _new_id(self) -> str:
        while True:
            candidate = f"n{next(self._ids)}"
            if candidate not in self.node_items:
                return candidate

    def add_node(self, kind: str | None) -> None:
        if not kind:
            return
        centre = self.view.mapToScene(self.view.viewport().rect().center())
        params = {key: default for key, _label, _type, default in NODE_SPECS[kind][2]}
        if kind == "open_screen" and self.screens:
            params["screen"] = self.screens[0]
        node = {"id": self._new_id(), "kind": kind, "params": params,
                "x": round(centre.x() - NODE_W / 2 + 20 * (len(self.nodes) % 5)),
                "y": round(centre.y() - NODE_H / 2 + 20 * (len(self.nodes) % 5))}
        self.nodes.append(node)
        item = self._add_item(node)
        self.scene.clearSelection()
        item.setSelected(True)

    def _add_item(self, node: dict) -> NodeItem:
        item = NodeItem(node, self)
        self.scene.addItem(item)
        self.node_items[node["id"]] = item
        return item

    def connect(self, source: NodeItem, port: str, target: NodeItem) -> None:
        for link in [l for l in self.links if l.source is source and l.port == port]:
            self._remove_link(link)
        link = LinkItem(source, port, target)
        self.scene.addItem(link)
        self.links.append(link)

    def _remove_link(self, link: LinkItem) -> None:
        self.links.remove(link)
        self.scene.removeItem(link)

    def update_links(self) -> None:
        for link in self.links:
            link.update_path()

    def delete_selected(self) -> None:
        for item in self.scene.selectedItems():
            if isinstance(item, LinkItem) and item in self.links:
                self._remove_link(item)
            elif isinstance(item, NodeItem) and item.node["kind"] != "trigger":
                for link in [l for l in self.links if item in (l.source, l.target)]:
                    self._remove_link(link)
                self.nodes.remove(item.node)
                del self.node_items[item.node["id"]]
                self.scene.removeItem(item)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self.view.hasFocus():
            self.delete_selected()
            return
        super().keyPressEvent(event)

    # -------------------------------------------------------- properties
    def _selection_changed(self) -> None:
        while self.props.rowCount():
            self.props.removeRow(0)
        selected = [i for i in self.scene.selectedItems() if isinstance(i, NodeItem)]
        if len(selected) != 1:
            self.props_box.setTitle("Step")
            self.props.addRow(QLabel("Select a step to change it."))
            return
        item = selected[0]
        node = item.node
        if node["kind"] == "trigger":
            self.props_box.setTitle("Start")
            self.props.addRow(QLabel("Connect this to the first step."))
            return
        label, _category, params = NODE_SPECS[node["kind"]]
        self.props_box.setTitle(label)
        for key, title, ptype, default in params:
            value = node["params"].get(key, default)
            self.props.addRow(title, self._editor_for(item, key, ptype, value))
        if not params:
            self.props.addRow(QLabel("Nothing to set."))
        if node["kind"] == "open_screen" and self.trigger_key() not in CLIENT_TRIGGERS:
            warn = QLabel("⚠ Screens open only with the 'uses an item' or 'right-clicks a block' triggers.")
            warn.setWordWrap(True)
            self.props.addRow(warn)

    def _editor_for(self, item: NodeItem, key: str, ptype: str, value) -> QWidget:
        def store(v) -> None:
            item.node["params"][key] = v
            item.refresh()

        if ptype == "int":
            widget = QSpinBox()
            widget.setRange(0, 100000)
            widget.setValue(int(float(value or 0)))
            widget.valueChanged.connect(store)
        elif ptype == "number":
            widget = QDoubleSpinBox()
            widget.setRange(0, 100)
            widget.setValue(float(value or 0))
            widget.valueChanged.connect(store)
        elif ptype.startswith("choice:") or ptype in self.lists:
            widget = QComboBox()
            options = (ptype.split(":", 1)[1].split("|") if ptype.startswith("choice:")
                       else self.lists[ptype])
            widget.addItems(options)
            if value in options:
                widget.setCurrentText(str(value))
            elif options:
                store(options[0])
            widget.currentTextChanged.connect(store)
        else:
            widget = QComboBox()
            widget.setEditable(True)
            if ptype in ("item", "block"):
                widget.addItems(self.mod_items)
            widget.setCurrentText(str(value))
            widget.currentTextChanged.connect(lambda text: store(text.strip()))
        return widget

    # -------------------------------------------------------------- save
    def _to_blocks(self) -> None:
        from modstudio.core.logic_blocks import unreachable

        draft = self.graph()
        lost = unreachable(draft)
        if lost and QMessageBox.question(
                self, "Blocks view", f"{lost} step(s) are not joined to the start, so the blocks view leaves them "
                "out. Switch anyway?") != QMessageBox.Yes:
            return
        self.switch_to_blocks = draft
        self.reject()

    def graph(self) -> EventElement:
        return EventElement(self.name.text().strip(), "", trigger=self.trigger_key(),
                            target=self.target.text().strip() if TRIGGERS[self.trigger_key()][1] else "",
                            nodes=[dict(n) for n in self.nodes],
                            links=[[l.source.node["id"], l.port, l.target.node["id"]] for l in self.links])

    def _save(self) -> None:
        element = self.graph()
        problems = element.validate(set(self.screens), set(self.settings))
        try:
            if problems:
                raise ElementError("\n".join(problems))
            self.store.save(element, old_name=self.original.name if self.original else None)
        except (ElementError, OSError) as exc:
            QMessageBox.warning(self, "Cannot save", str(exc))
            return
        self.accept()
