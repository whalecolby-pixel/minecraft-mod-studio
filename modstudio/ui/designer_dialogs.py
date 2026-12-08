"""Form editors for packets, mixins and ore generation."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget,
)

from modstudio.core.designers import (
    DIMENSIONS, DIRECTIONS, FIELD_TYPES, INJECT_POINTS, MIXIN_SIDES, MixinElement, OreElement, PacketElement,
)
from modstudio.core.code_content import BlockEntityElement
from modstudio.core.elements import ElementError, ElementStore

# Ready-made mixin targets that exist on 1.21.1 and 26.1.
MIXIN_EXAMPLES = {
    "Custom": None,
    "Server finished starting (dedicated server)": ("net.minecraft.server.dedicated.DedicatedServer", "initServer",
                                                    "boolean", "RETURN", "server"),
    "Every server tick": ("net.minecraft.server.MinecraftServer", "tickServer", "void", "HEAD", "common"),
    "A player jumps": ("net.minecraft.world.entity.LivingEntity", "jumpFromGround", "void", "HEAD", "common"),
    "Title screen opens (client)": ("net.minecraft.client.gui.screens.TitleScreen", "init", "void", "TAIL", "client"),
}


class _Base(QDialog):
    def __init__(self, store: ElementStore, original, title: str, parent: QWidget | None):
        super().__init__(parent)
        self.store = store
        self.original = original
        self.setWindowTitle(title)
        self.setMinimumWidth(640)
        self.layout_ = QVBoxLayout(self)

    def finish(self, note: str) -> None:
        label = QLabel(f"<small>{note}</small>")
        label.setWordWrap(True)
        self.layout_.addWidget(label)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        self.layout_.addWidget(buttons)

    def element(self):  # overridden
        raise NotImplementedError

    def _save(self) -> None:
        try:
            self.store.save(self.element(), old_name=self.original.name if self.original else None)
        except (ElementError, OSError) as exc:
            QMessageBox.warning(self, "Cannot save", str(exc))
            return
        self.accept()


class PacketDialog(_Base):
    def __init__(self, store: ElementStore, packet: PacketElement | None = None, parent: QWidget | None = None):
        super().__init__(store, packet, f"Edit Packet: {packet.name}" if packet else "New Packet", parent)
        p = packet or PacketElement("", "", fields=[{"name": "amount", "type": "int"}])
        self.name = QLineEdit(p.name)
        self.name.setPlaceholderText("open_shop")
        self.direction = QComboBox()
        for key, label in DIRECTIONS.items():
            self.direction.addItem(label, key)
        self.direction.setCurrentIndex(max(0, self.direction.findData(p.direction)))
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Field name", "Type"])
        self.table.horizontalHeader().setStretchLastSection(True)
        for f in p.fields:
            self._add_row(f.get("name", ""), f.get("type", "int"))
        add = QPushButton("+ Field")
        add.clicked.connect(lambda: self._add_row("", "int"))
        remove = QPushButton("Remove field")
        remove.clicked.connect(lambda: self.table.removeRow(self.table.currentRow()))
        row = QHBoxLayout()
        row.addWidget(add)
        row.addWidget(remove)
        box = QGroupBox("Packet")
        form = QFormLayout(box)
        form.addRow("Name", self.name)
        form.addRow("Sent", self.direction)
        form.addRow("Fields (1-6)", self.table)
        form.addRow("", row)
        self.layout_.addWidget(box)
        self.finish("The studio writes the packet class and registers it. Write what happens when it arrives "
                    "inside the protected region in ModNetwork (or ModClient on Fabric for server-to-client "
                    "packets: that is the client receiver), and send it with ModNetwork.send(player, packet) or "
                    "ModClient.send(packet). Use the nbt type for lists of records and other free-form data.")

    def _add_row(self, name: str, kind: str) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(name))
        combo = QComboBox()
        combo.addItems(FIELD_TYPES)
        combo.setCurrentText(kind)
        self.table.setCellWidget(row, 1, combo)

    def element(self) -> PacketElement:
        fields = []
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            fields.append({"name": item.text().strip() if item else "",
                           "type": self.table.cellWidget(row, 1).currentText()})
        return PacketElement(self.name.text().strip(), "", direction=self.direction.currentData(), fields=fields)


class MixinDialog(_Base):
    def __init__(self, store: ElementStore, mixin: MixinElement | None = None, parent: QWidget | None = None):
        super().__init__(store, mixin, f"Edit Mixin: {mixin.name}" if mixin else "New Mixin", parent)
        m = mixin or MixinElement("", "")
        self.example = QComboBox()
        self.example.addItems(MIXIN_EXAMPLES)
        self.example.currentTextChanged.connect(self._apply_example)
        self.name = QLineEdit(m.name)
        self.name.setPlaceholderText("on_server_tick")
        self.target = QLineEdit(m.target_class)
        self.method = QLineEdit(m.method)
        self.returns = QComboBox()
        self.returns.setEditable(True)
        self.returns.addItems(["void", "boolean", "int", "float", "double"])
        self.returns.setCurrentText(m.returns)
        self.at = QComboBox()
        for key, label in INJECT_POINTS.items():
            self.at.addItem(label, key)
        self.at.setCurrentIndex(max(0, self.at.findData(m.at)))
        self.side = QComboBox()
        self.side.addItems(MIXIN_SIDES)
        self.side.setCurrentText(m.side)
        self.cancellable = QCheckBox("Can cancel the rest of the method")
        self.cancellable.setChecked(bool(m.cancellable))
        self.log = QLineEdit(m.log_message)
        self.log.setPlaceholderText("Optional: a line written to the log each time it runs")
        box = QGroupBox("Mixin")
        form = QFormLayout(box)
        form.addRow("Start from", self.example)
        form.addRow("Name", self.name)
        form.addRow("Class", self.target)
        form.addRow("Method", self.method)
        form.addRow("Method returns", self.returns)
        form.addRow("Run code", self.at)
        form.addRow("Side", self.side)
        form.addRow("", self.cancellable)
        form.addRow("Log message", self.log)
        self.layout_.addWidget(box)
        self.finish("Mixins change Minecraft's own code. Write your code inside the protected region of the "
                    "generated class in the mixin folder. If the class or method name is wrong, the game stops at "
                    "start-up with a Mixin error: Explain Crash will point at it. Not available for Forge yet.")

    def _apply_example(self, key: str) -> None:
        values = MIXIN_EXAMPLES.get(key)
        if not values:
            return
        target, method, returns, at, side = values
        self.target.setText(target)
        self.method.setText(method)
        self.returns.setCurrentText(returns)
        self.at.setCurrentIndex(self.at.findData(at))
        self.side.setCurrentText(side)

    def element(self) -> MixinElement:
        return MixinElement(self.name.text().strip(), "", target_class=self.target.text().strip(),
                            method=self.method.text().strip(), returns=self.returns.currentText().strip(),
                            at=self.at.currentData(), cancellable=self.cancellable.isChecked(),
                            side=self.side.currentText(), log_message=self.log.text().strip())


class OreDialog(_Base):
    def __init__(self, store: ElementStore, blocks: list[str], ore: OreElement | None = None,
                 parent: QWidget | None = None):
        super().__init__(store, ore, f"Edit Ore Generation: {ore.name}" if ore else "New Ore Generation", parent)
        o = ore or OreElement("", "", block=blocks[0] if blocks else "")
        self.name = QLineEdit(o.name)
        self.name.setPlaceholderText("ruby_ore_veins")
        self.block = QComboBox()
        self.block.setEditable(True)
        self.block.addItems(blocks)
        self.block.setCurrentText(o.block)
        self.deepslate = QComboBox()
        self.deepslate.setEditable(True)
        self.deepslate.addItems([""] + blocks)
        self.deepslate.setCurrentText(o.deepslate_block)
        self.dimension = QComboBox()
        for key, (label, _rules) in DIMENSIONS.items():
            self.dimension.addItem(label, key)
        self.dimension.setCurrentIndex(max(0, self.dimension.findData(o.dimension)))
        self.size = self._spin(1, 64, o.vein_size)
        self.count = self._spin(1, 256, o.veins_per_chunk)
        self.min_y = self._spin(-64, 320, o.min_y)
        self.max_y = self._spin(-64, 320, o.max_y)
        heights = QHBoxLayout()
        heights.addWidget(self.min_y)
        heights.addWidget(QLabel("to"))
        heights.addWidget(self.max_y)
        box = QGroupBox("Ore generation")
        form = QFormLayout(box)
        form.addRow("Name", self.name)
        form.addRow("Ore block", self.block)
        form.addRow("In deepslate (optional)", self.deepslate)
        form.addRow("Dimension", self.dimension)
        form.addRow("Blocks per vein", self.size)
        form.addRow("Veins per chunk", self.count)
        form.addRow("Height (Y)", heights)
        self.layout_.addWidget(box)
        self.finish("Iron is about 9 blocks per vein, 10 veins per chunk, from Y -64 to 72; diamonds 8 per vein, 7 "
                    "per chunk, Y -64 to 16. Ores appear in newly generated chunks: explore away from spawn or "
                    "make a new world. Test one now with Try in Game.")

    @staticmethod
    def _spin(low: int, high: int, value: int) -> QSpinBox:
        box = QSpinBox()
        box.setRange(low, high)
        box.setValue(int(value))
        return box

    def element(self) -> OreElement:
        return OreElement(self.name.text().strip(), "", block=self.block.currentText().strip(),
                          deepslate_block=self.deepslate.currentText().strip(), vein_size=self.size.value(),
                          veins_per_chunk=self.count.value(), min_y=self.min_y.value(), max_y=self.max_y.value(),
                          dimension=self.dimension.currentData())


class BlockEntityDialog(_Base):
    """A block entity type: the Java class you wrote, and the blocks that carry it."""

    def __init__(self, store: ElementStore, blocks: list[tuple[str, str]], element: BlockEntityElement | None = None,
                 parent: QWidget | None = None):
        super().__init__(store, element, f"Edit Block Entity: {element.name}" if element else "New Block Entity",
                         parent)
        e = element or BlockEntityElement("", "")
        self.name = QLineEdit(e.name)
        self.name.setPlaceholderText("cable_entity")
        self.registry_name = QLineEdit(e.registry_name)
        self.registry_name.setPlaceholderText("Same as the name")
        self.java_class = QLineEdit(e.java_class)
        self.java_class.setPlaceholderText(".core.CableBlockEntity")
        self.blocks = QListWidget()
        self.blocks.setMinimumHeight(160)
        known = {name for name, _label in blocks}
        for name, label in blocks + [(b, f"{b} (not found)") for b in e.blocks if b not in known]:
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, name)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if name in e.blocks else Qt.Unchecked)
            self.blocks.addItem(item)
        box = QGroupBox("Block entity")
        form = QFormLayout(box)
        form.addRow("Name", self.name)
        form.addRow("Registry name", self.registry_name)
        form.addRow("Java class", self.java_class)
        form.addRow("Blocks that have it", self.blocks)
        self.layout_.addWidget(box)
        self.finish("Write the block entity class yourself (a BlockEntity with a (BlockPos, BlockState) constructor) "
                    "and pass ModContent." + (e.name.upper() or "NAME") + " to super(...). The studio registers the "
                    "type for the blocks ticked here, whether they were made in the studio or in your code.")

    def element(self) -> BlockEntityElement:
        chosen = [self.blocks.item(i).data(Qt.UserRole) for i in range(self.blocks.count())
                  if self.blocks.item(i).checkState() == Qt.Checked]
        return BlockEntityElement(self.name.text().strip(), "", java_class=self.java_class.text().strip(),
                                  blocks=chosen, registry_name=self.registry_name.text().strip())


class CodeEntryDialog(QDialog):
    """An item or block made in the mod's own code: read-only, except the creative tab the studio adds it to."""

    def __init__(self, thing, tab: str, root, parent: QWidget | None = None):
        from modstudio.core.elements import CREATIVE_TABS

        super().__init__(parent)
        self.setWindowTitle(f"{thing.display_name} (made in your code)")
        self.setMinimumWidth(560)
        self.open_path = None
        layout = QVBoxLayout(self)
        intro = QLabel(f"<b>{thing.full_id}</b> is registered by your own Java code, so the studio shows it but "
                       "does not change it. You can still put it in a creative tab here.")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.tab = QComboBox()
        self.tab.addItem("No tab (or your code adds it)", "")
        for key, title in CREATIVE_TABS.items():
            self.tab.addItem(title, key)
        self.tab.setCurrentIndex(max(0, self.tab.findData(tab)))
        form = QFormLayout()
        form.addRow("Creative tab", self.tab)
        layout.addLayout(form)
        if thing.files:
            files = QListWidget()
            for path in thing.files:
                try:
                    text = str(path.relative_to(root))
                except ValueError:
                    text = str(path)
                item = QListWidgetItem(text)
                item.setData(Qt.UserRole, path)
                files.addItem(item)
            files.itemDoubleClicked.connect(lambda item: self._open(item.data(Qt.UserRole)))
            layout.addWidget(QLabel("Its files (double-click to open):"))
            layout.addWidget(files)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _open(self, path) -> None:
        self.open_path = path
        self.reject()

    @property
    def chosen_tab(self) -> str:
        return self.tab.currentData()
