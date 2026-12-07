"""Texture painter: draw 16x16 (or 32x32) item and block pictures with a pencil, fill and more."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QMessageBox,
    QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from modstudio.core import pixel_art
from modstudio.ui import theme
from modstudio.ui.widgets import button, label

# A palette that suits Minecraft-style pictures: greys, earth, and bright colours.
PALETTE = [
    "#000000", "#3b3b3b", "#6b6b6b", "#9a9a9a", "#c6c6c6", "#ffffff",
    "#4a2f1a", "#7a5230", "#a87b4f", "#d6b27a", "#5b3a8a", "#8e5bd6",
    "#7a1a1a", "#c4302b", "#ff6a5c", "#b35c00", "#ff9a2e", "#ffd34f",
    "#1f5e2a", "#3fa34d", "#8fdc6a", "#155a73", "#2fa9d6", "#8fe3ff",
    "#1d2f7a", "#3f62d6", "#ff6fb1", "#2ee59d", "#e0245e", "#f2e6c9",
]
TOOLS = (("pencil", "Pencil", "P"), ("eraser", "Eraser", "E"), ("fill", "Fill", "F"), ("picker", "Pick colour", "I"))


class PixelCanvas(QWidget):
    """The zoomed-in picture. Left button paints, right button erases."""

    changed = Signal()
    picked = Signal(QColor)

    def __init__(self, image: QImage, parent: QWidget | None = None):
        super().__init__(parent)
        self.image = image.convertToFormat(QImage.Format_ARGB32)
        self.color = QColor("#e0245e")
        self.tool = "pencil"
        self.mirror = False
        self.show_grid = True
        self.undo_stack: list[QImage] = []
        self.redo_stack: list[QImage] = []
        self._stroke = False
        self.hover: QPoint | None = None
        self.setMouseTracking(True)
        self.setMinimumSize(384, 384)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.CrossCursor)

    # ---------------------------------------------------------- geometry
    def cell(self) -> int:
        return max(4, min(self.width(), self.height()) // max(self.image.width(), self.image.height()))

    def origin(self) -> QPoint:
        c = self.cell()
        return QPoint((self.width() - c * self.image.width()) // 2, (self.height() - c * self.image.height()) // 2)

    def pixel_at(self, pos: QPoint) -> QPoint | None:
        c = self.cell()
        p = pos - self.origin()
        x, y = p.x() // c, p.y() // c
        if 0 <= x < self.image.width() and 0 <= y < self.image.height() and p.x() >= 0 and p.y() >= 0:
            return QPoint(x, y)
        return None

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(512, 512)

    # ---------------------------------------------------------- editing
    def remember(self) -> None:
        self.undo_stack.append(self.image.copy())
        del self.undo_stack[:-60]
        self.redo_stack.clear()

    def undo(self) -> None:
        if self.undo_stack:
            self.redo_stack.append(self.image.copy())
            self.image = self.undo_stack.pop()
            self.update()
            self.changed.emit()

    def redo(self) -> None:
        if self.redo_stack:
            self.undo_stack.append(self.image.copy())
            self.image = self.redo_stack.pop()
            self.update()
            self.changed.emit()

    def set_image(self, image: QImage) -> None:
        self.remember()
        self.image = image.convertToFormat(QImage.Format_ARGB32)
        self.update()
        self.changed.emit()

    def _plot(self, p: QPoint, color: QColor) -> None:
        points = [p]
        if self.mirror:
            points.append(QPoint(self.image.width() - 1 - p.x(), p.y()))
        for q in points:
            self.image.setPixelColor(q, color)

    def _fill(self, p: QPoint, color: QColor) -> None:
        target = self.image.pixelColor(p)
        if target == color:
            return
        stack = [p]
        w, h = self.image.width(), self.image.height()
        while stack:
            q = stack.pop()
            if not (0 <= q.x() < w and 0 <= q.y() < h) or self.image.pixelColor(q) != target:
                continue
            self.image.setPixelColor(q, color)
            stack.extend((QPoint(q.x() + 1, q.y()), QPoint(q.x() - 1, q.y()), QPoint(q.x(), q.y() + 1),
                          QPoint(q.x(), q.y() - 1)))

    def _apply(self, pos: QPoint, button_: Qt.MouseButton) -> None:
        p = self.pixel_at(pos)
        if p is None:
            return
        erase = button_ == Qt.RightButton or self.tool == "eraser"
        color = QColor(0, 0, 0, 0) if erase else self.color
        if self.tool == "picker" and not erase:
            picked = self.image.pixelColor(p)
            if picked.alpha():
                self.picked.emit(picked)
            return
        if self.tool == "fill" and not erase:
            self._fill(p, color)
        else:
            self._plot(p, color)
        self.update()
        self.changed.emit()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self.tool != "picker" or event.button() == Qt.RightButton:
            self.remember()
        self._stroke = True
        self._apply(event.position().toPoint(), event.button())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self.hover = self.pixel_at(event.position().toPoint())
        if self._stroke and self.tool in ("pencil", "eraser"):
            self._apply(event.position().toPoint(),
                        Qt.RightButton if event.buttons() & Qt.RightButton else Qt.LeftButton)
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._stroke = False

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.hover = None
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        c = self.cell()
        o = self.origin()
        w, h = self.image.width(), self.image.height()
        area = QRect(o, QSize(c * w, c * h))
        # checkerboard so see-through pixels are visible
        light, dark = QColor("#3a3d55" if theme.MODE == "dark" else "#e4e6f0"), QColor(
            "#2c2f45" if theme.MODE == "dark" else "#d2d5e4")
        for y in range(h):
            for x in range(w):
                rect = QRect(o.x() + x * c, o.y() + y * c, c, c)
                painter.fillRect(rect.adjusted(0, 0, -c // 2, -c // 2), light if (x + y) % 2 else dark)
                painter.fillRect(rect.adjusted(c // 2, 0, 0, -c // 2), dark if (x + y) % 2 else light)
                painter.fillRect(rect.adjusted(0, c // 2, -c // 2, 0), dark if (x + y) % 2 else light)
                painter.fillRect(rect.adjusted(c // 2, c // 2, 0, 0), light if (x + y) % 2 else dark)
        painter.drawImage(area, self.image)
        if self.show_grid and c >= 8:
            pen = QPen(QColor(0, 0, 0, 60))
            painter.setPen(pen)
            for x in range(w + 1):
                painter.drawLine(o.x() + x * c, o.y(), o.x() + x * c, o.y() + h * c)
            for y in range(h + 1):
                painter.drawLine(o.x(), o.y() + y * c, o.x() + w * c, o.y() + y * c)
        if self.mirror:
            painter.setPen(QPen(QColor(theme.ACCENT_2), 1, Qt.DashLine))
            painter.drawLine(o.x() + w * c // 2, o.y(), o.x() + w * c // 2, o.y() + h * c)
        if self.hover is not None:
            painter.setPen(QPen(QColor(theme.AMBER), 2))
            painter.drawRect(QRect(o.x() + self.hover.x() * c, o.y() + self.hover.y() * c, c, c))
        painter.setPen(QPen(QColor(theme.BORDER), 1))
        painter.drawRect(area.adjusted(0, 0, -1, -1))


class TexturePainter(QDialog):
    """Draw a picture. ``image()`` returns the result; ``png_bytes()`` the file to save."""

    def __init__(self, start: QImage | None = None, title: str = "Paint a texture", parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(940, 680)
        if start is None or start.isNull():
            start = QImage(16, 16, QImage.Format_ARGB32)
            start.fill(Qt.transparent)
        if start.height() > start.width():  # animated textures: paint the first frame
            start = start.copy(0, 0, start.width(), start.width())
        self.canvas = PixelCanvas(start)
        self.recent: list[str] = []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(18)

        # ---- left: tools
        left = QVBoxLayout()
        left.setSpacing(8)
        left.addWidget(label("Tools", "h3"))
        self.tool_group = QButtonGroup(self)
        for i, (key, text, shortcut) in enumerate(TOOLS):
            b = QPushButton(f"{text}  ({shortcut})")
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setChecked(key == "pencil")
            b.setProperty("tool", key)
            self.tool_group.addButton(b, i)
            left.addWidget(b)
            QShortcut(QKeySequence(shortcut), self, activated=lambda bb=b: bb.click())
        self.tool_group.buttonClicked.connect(lambda b: setattr(self.canvas, "tool", b.property("tool")))
        self.mirror = QCheckBox("Mirror left/right")
        self.mirror.toggled.connect(lambda on: (setattr(self.canvas, "mirror", on), self.canvas.update()))
        left.addWidget(self.mirror)
        self.grid = QCheckBox("Show grid")
        self.grid.setChecked(True)
        self.grid.toggled.connect(lambda on: (setattr(self.canvas, "show_grid", on), self.canvas.update()))
        left.addWidget(self.grid)
        left.addSpacing(8)
        left.addWidget(label("Start from", "h3"))
        self.template = QComboBox()
        self.template.addItem("Choose a shape…", "")
        for key, name in (("gem", "Gem"), ("ingot", "Ingot"), ("ore", "Ore in stone"), ("block", "Storage block"),
                          ("lamp", "Lamp"), ("book", "Book"), ("lucky", "Lucky block")):
            self.template.addItem(name, key)
        self.template.activated.connect(self._use_template)
        left.addWidget(self.template)
        left.addWidget(label("Uses the colour you have picked.", "faint", wrap=True))
        row = QHBoxLayout()
        row.addWidget(button("Clear", self._clear, "ghost", "trash"))
        row.addWidget(button("Flip", self._flip, "ghost"))
        left.addLayout(row)
        self.size_box = QComboBox()
        self.size_box.addItem("16 × 16 pixels", 16)
        self.size_box.addItem("32 × 32 pixels", 32)
        self.size_box.setCurrentIndex(0 if start.width() <= 16 else 1)
        self.size_box.activated.connect(self._resize)
        left.addWidget(self.size_box)
        left.addStretch(1)
        left.addWidget(label("Left click paints, right click erases. Ctrl+Z undoes.", "faint", wrap=True))
        left_box = QWidget()
        left_box.setLayout(left)
        left_box.setFixedWidth(200)
        layout.addWidget(left_box)

        # ---- middle: canvas
        layout.addWidget(self.canvas, 1)

        # ---- right: colours and preview
        right = QVBoxLayout()
        right.setSpacing(8)
        right.addWidget(label("Colour", "h3"))
        self.current = QPushButton()
        self.current.setFixedHeight(40)
        self.current.clicked.connect(self._more_colors)
        self.current.setToolTip("Pick any colour")
        right.addWidget(self.current)
        grid = QGridLayout()
        grid.setSpacing(5)
        for i, color in enumerate(PALETTE):
            b = QPushButton()
            b.setFixedSize(30, 30)
            b.setStyleSheet(f"QPushButton {{ background: {color}; border-radius: 7px; border: 1px solid "
                            f"{theme.BORDER}; padding: 0; }}")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _c=False, c=color: self.set_color(QColor(c)))
            grid.addWidget(b, i // 6, i % 6)
        right.addLayout(grid)
        right.addWidget(label("Recent", "faint"))
        self.recent_row = QHBoxLayout()
        self.recent_row.setSpacing(5)
        right.addLayout(self.recent_row)
        right.addSpacing(8)
        right.addWidget(label("How it looks", "h3"))
        previews = QHBoxLayout()
        self.preview_small = QLabel()
        self.preview_big = QLabel()
        for p in (self.preview_small, self.preview_big):
            p.setAlignment(Qt.AlignCenter)
            p.setStyleSheet(f"background: {theme.SURFACE_2}; border-radius: 10px; padding: 6px;")
            previews.addWidget(p)
        right.addLayout(previews)
        right.addStretch(1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(button("Cancel", self.reject, "ghost"))
        save = button("Done", self.accept, "primary", "check")
        save.setDefault(True)
        buttons.addWidget(save)
        right.addLayout(buttons)
        right_box = QWidget()
        right_box.setLayout(right)
        right_box.setFixedWidth(230)
        layout.addWidget(right_box)

        QShortcut(QKeySequence.Undo, self, activated=self.canvas.undo)
        QShortcut(QKeySequence.Redo, self, activated=self.canvas.redo)
        QShortcut(QKeySequence("Ctrl+Y"), self, activated=self.canvas.redo)
        self.canvas.changed.connect(self._update_preview)
        self.canvas.picked.connect(self._picked)
        self.set_color(QColor("#e0245e"))
        self._update_preview()

    # ---------------------------------------------------------- colours
    def set_color(self, color: QColor) -> None:
        self.canvas.color = QColor(color)
        name = color.name()
        text = "#000000" if color.lightness() > 140 else "#ffffff"
        self.current.setText(name.upper())
        self.current.setStyleSheet(f"QPushButton {{ background: {name}; color: {text}; border-radius: 10px; }}")
        if name in self.recent:
            self.recent.remove(name)
        self.recent.insert(0, name)
        del self.recent[6:]
        while self.recent_row.count():
            item = self.recent_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for c in self.recent:
            b = QPushButton()
            b.setFixedSize(26, 26)
            b.setStyleSheet(f"QPushButton {{ background: {c}; border-radius: 6px; padding: 0; }}")
            b.clicked.connect(lambda _x=False, cc=c: self.set_color(QColor(cc)))
            self.recent_row.addWidget(b)
        self.recent_row.addStretch(1)

    def _picked(self, color: QColor) -> None:
        self.set_color(color)
        self.tool_group.button(0).click()

    def _more_colors(self) -> None:
        chosen = QColorDialog.getColor(self.canvas.color, self, "Pick a colour")
        if chosen.isValid():
            self.set_color(chosen)

    # ---------------------------------------------------------- actions
    def _use_template(self) -> None:
        key = self.template.currentData()
        if not key:
            return
        image = QImage.fromData(pixel_art.picture(key, self.canvas.color.name()))
        if self.canvas.image.width() != 16:
            image = image.scaled(self.canvas.image.width(), self.canvas.image.height(), Qt.IgnoreAspectRatio,
                                 Qt.FastTransformation)
        self.canvas.set_image(image)
        self.template.setCurrentIndex(0)

    def _clear(self) -> None:
        image = QImage(self.canvas.image.size(), QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        self.canvas.set_image(image)

    def _flip(self) -> None:
        self.canvas.set_image(self.canvas.image.mirrored(True, False))

    def _resize(self) -> None:
        size = self.size_box.currentData()
        if size != self.canvas.image.width():
            self.canvas.set_image(self.canvas.image.scaled(size, size, Qt.IgnoreAspectRatio, Qt.FastTransformation))

    def _update_preview(self) -> None:
        pm = QPixmap.fromImage(self.canvas.image)
        self.preview_small.setPixmap(pm.scaled(32, 32, Qt.KeepAspectRatio, Qt.FastTransformation))
        self.preview_big.setPixmap(pm.scaled(96, 96, Qt.KeepAspectRatio, Qt.FastTransformation))

    # ---------------------------------------------------------- result
    def image(self) -> QImage:
        return self.canvas.image

    def save_to(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not self.canvas.image.save(str(path), "PNG"):
            raise OSError(f"Could not write {path}")


def paint_file(path: Path, parent: QWidget | None = None) -> bool:
    """Open ``path`` in the painter and save it back. True when saved."""
    image = QImage(str(path)) if path.exists() else QImage()
    painter = TexturePainter(image, f"Paint {path.name}", parent)
    if painter.exec() != QDialog.Accepted:
        return False
    try:
        painter.save_to(path)
    except OSError as exc:
        QMessageBox.warning(parent, "Cannot save", str(exc))
        return False
    return True
