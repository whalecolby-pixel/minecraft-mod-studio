"""Edit an item or block of an imported mod: its name, its picture, and where it is in the code."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QVBoxLayout, QWidget,
)

from modstudio.core import imported_content as ic
from modstudio.ui import icons, theme
from modstudio.ui.widgets import button, label


class ImportedThingDialog(QDialog):
    def __init__(self, root: Path, thing: ic.FoundThing, open_code: Callable[[Path, int | None], None],
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.root = root
        self.thing = thing
        self.open_code = open_code
        self.new_texture: Path | None = None
        kind = "block" if thing.type == "block" else "item"
        self.setWindowTitle(f"Edit {kind}: {thing.display_name}")
        self.setMinimumWidth(660)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(14)

        top = QHBoxLayout()
        top.setSpacing(18)
        self.picture = QLabel()
        self.picture.setFixedSize(112, 112)
        self.picture.setAlignment(Qt.AlignCenter)
        color = theme.KIND_COLORS.get(kind, theme.ACCENT)
        self.picture.setStyleSheet(f"background: {theme.alpha(color, 0.14)}; border-radius: 18px;")
        top.addWidget(self.picture)
        words = QVBoxLayout()
        words.setSpacing(6)
        words.addWidget(label(thing.display_name, "h2"))
        words.addWidget(label(f"Id: {thing.full_id}", "faint"))
        self.btn_picture = button("Replace picture…", self._pick_picture, "", "import")
        self.btn_picture.setEnabled(thing.texture is not None)
        if thing.texture is None:
            self.btn_picture.setToolTip("No picture file was found for this one.")
        pic_row = QHBoxLayout()
        self.btn_paint = button("Paint it…", self._paint, "primary", "edit")
        self.btn_paint.setEnabled(thing.texture is not None)
        pic_row.addWidget(self.btn_paint)
        pic_row.addWidget(self.btn_picture)
        if thing.texture is not None:
            pic_row.addWidget(button("Open picture", lambda: self._open(thing.texture), "ghost"))
        pic_row.addStretch(1)
        words.addLayout(pic_row)
        words.addStretch(1)
        top.addLayout(words, 1)
        layout.addLayout(top)
        self._show_picture(thing.texture)

        form = QFormLayout()
        self.name = QLineEdit(thing.display_name)
        self.name.setPlaceholderText("The name players see")
        form.addRow("Name in game", self.name)
        layout.addLayout(form)
        layout.addWidget(label("The name is saved in your mod's English language file. Things like stack size "
                               "or hardness are set in your Java code: open it below.", "faint", wrap=True))

        layout.addWidget(label("Where it is in your code", "h3"))
        self.refs = QListWidget()
        self.refs.setMaximumHeight(150)
        hits = ic.code_references(root, thing)
        for path, line, text in hits:
            item = QListWidgetItem(icons.icon("code", theme.BLUE, 16),
                                   f"{path.name}, line {line}:   {text[:90]}")
            item.setData(Qt.UserRole, (str(path), line))
            item.setToolTip(str(path))
            self.refs.addItem(item)
        for path in thing.files:
            item = QListWidgetItem(icons.icon("edit", theme.MUTED, 16), f"{path.relative_to(root).as_posix()}")
            item.setData(Qt.UserRole, (str(path), None))
            self.refs.addItem(item)
        if not self.refs.count():
            self.refs.addItem("Nothing found.")
        self.refs.itemDoubleClicked.connect(self._open_ref)
        layout.addWidget(self.refs)
        layout.addWidget(label("Double-click a line to open it in the code editor.", "faint"))

        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Cancel", self.reject, "ghost"))
        save = button("Save", self._save, "primary", "check")
        save.setDefault(True)
        row.addWidget(save)
        layout.addLayout(row)

    def _show_picture(self, path: Path | None) -> None:
        pm = QPixmap(str(path)) if path else QPixmap()
        if pm.isNull():
            kind = "block" if self.thing.type == "block" else "item"
            self.picture.setPixmap(icons.pixmap(kind, theme.KIND_COLORS.get(kind, theme.ACCENT), 48))
            return
        if pm.height() > pm.width():  # animated textures: first frame
            pm = pm.copy(0, 0, pm.width(), pm.width())
        self.picture.setPixmap(pm.scaled(80, 80, Qt.KeepAspectRatio, Qt.FastTransformation))

    def _pick_picture(self) -> None:
        source, _ = QFileDialog.getOpenFileName(self, "Pick a picture (16×16 works best)", "", "PNG pictures (*.png)")
        if source:
            self.new_texture = Path(source)
            self._show_picture(self.new_texture)

    def _paint(self) -> None:
        import tempfile

        from PySide6.QtGui import QImage

        from modstudio.ui.texture_painter import TexturePainter

        source = self.new_texture or self.thing.texture
        painter = TexturePainter(QImage(str(source)), f"Paint {self.thing.display_name}", self)
        if painter.exec() != QDialog.Accepted:
            return
        target = Path(tempfile.mkdtemp(prefix="modstudio-paint-")) / "texture.png"
        painter.save_to(target)
        self.new_texture = target
        self._show_picture(target)

    def _open(self, path: Path, line: int | None = None) -> None:
        self.open_code(path, line)
        self.reject()

    def _open_ref(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.UserRole)
        if data:
            self._open(Path(data[0]), data[1])

    def _save(self) -> None:
        text = self.name.text().strip()
        try:
            if text and text != self.thing.display_name:
                ic.set_display_name(self.root, self.thing, text)
            if self.new_texture:
                ic.replace_texture(self.thing, self.new_texture)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Cannot save", str(exc))
            return
        self.accept()
