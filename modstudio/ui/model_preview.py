"""A small 3D preview of Minecraft models, and an editor for their display positions.

The preview draws each cube face as a textured parallelogram (orthographic view, so
an affine map from the face's UV rectangle is exact), sorted back to front. It is a
guide for positions and shapes, not a pixel-exact copy of the game's renderer.
"""

from __future__ import annotations

import copy
import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPolygonF, QTransform
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton, QSlider,
    QVBoxLayout, QWidget,
)

# Positions Minecraft uses when a model's parent is block/block, for contexts the model leaves out.
BLOCK_DISPLAY_DEFAULTS = {
    "gui": {"rotation": [30, 225, 0], "translation": [0, 0, 0], "scale": [0.625, 0.625, 0.625]},
    "ground": {"rotation": [0, 0, 0], "translation": [0, 3, 0], "scale": [0.25, 0.25, 0.25]},
    "fixed": {"rotation": [0, 0, 0], "translation": [0, 0, 0], "scale": [0.5, 0.5, 0.5]},
    "head": {"rotation": [0, 0, 0], "translation": [0, 0, 0], "scale": [1, 1, 1]},
    "thirdperson_righthand": {"rotation": [75, 45, 0], "translation": [0, 2.5, 0], "scale": [0.375, 0.375, 0.375]},
    "firstperson_righthand": {"rotation": [0, 45, 0], "translation": [0, 0, 0], "scale": [0.4, 0.4, 0.4]},
}
CONTEXT_LABELS = {
    "gui": "Inventory (gui)",
    "ground": "Dropped on the ground",
    "fixed": "Item frame",
    "head": "On the head",
    "thirdperson_righthand": "Held, third person",
    "firstperson_righthand": "Held, first person",
}
FACE_SHADE = {"up": 1.0, "down": 0.5, "north": 0.8, "south": 0.8, "east": 0.6, "west": 0.6}


def _corners(face: str, f: list[float], t: list[float]) -> list[tuple[float, float, float]]:
    """Top-left, top-right, bottom-right corners of a face as seen from outside the cube."""
    x1, y1, z1 = f
    x2, y2, z2 = t
    return {
        "north": [(x2, y2, z1), (x1, y2, z1), (x1, y1, z1)],
        "south": [(x1, y2, z2), (x2, y2, z2), (x2, y1, z2)],
        "east": [(x2, y2, z2), (x2, y2, z1), (x2, y1, z1)],
        "west": [(x1, y2, z1), (x1, y2, z2), (x1, y1, z2)],
        "up": [(x1, y2, z1), (x2, y2, z1), (x2, y2, z2)],
        "down": [(x1, y1, z2), (x2, y1, z2), (x2, y1, z1)],
    }[face]


def _rotate(p, axis: str, degrees: float, origin=(8.0, 8.0, 8.0)):
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    x, y, z = (p[0] - origin[0], p[1] - origin[1], p[2] - origin[2])
    if axis == "x":
        y, z = y * c - z * s, y * s + z * c
    elif axis == "y":
        x, z = x * c + z * s, -x * s + z * c
    else:
        x, y = x * c - y * s, x * s + y * c
    return (x + origin[0], y + origin[1], z + origin[2])


def default_model(kind: str, texture: str) -> dict:
    """What the preview shows for an element without an imported model."""
    if kind == "block":
        faces = {face: {"uv": [0, 0, 16, 16], "texture": "#all"} for face in FACE_SHADE}
        return {"textures": {"all": texture}, "elements": [{"from": [0, 0, 0], "to": [16, 16, 16], "faces": faces}]}
    faces = {face: {"uv": [0, 0, 16, 16], "texture": "#layer0"} for face in ("north", "south")}
    return {"textures": {"layer0": texture}, "display": {"gui": {"rotation": [0, 0, 0], "scale": [1, 1, 1]}},
            "elements": [{"from": [0, 0, 7.5], "to": [16, 16, 8.5], "faces": faces}]}


def project_faces(model: dict, display: dict | None, size: float, view: tuple[float, float] = (0.0, 0.0)):
    """Yield (depth, face name, 3 screen corners, uv, texture ref) for visible faces, back to front.

    ``view`` is an extra camera turn (yaw, pitch in degrees) applied after the display transform.
    """
    yaw, pitch = view
    display = display or {}
    rot = display.get("rotation", [0, 0, 0])
    trans = display.get("translation", [0, 0, 0])
    scale = display.get("scale", [1, 1, 1])
    unit = size / 16.0
    out = []
    for element in model.get("elements", []):
        f, t = element["from"], element["to"]
        rotation = element.get("rotation")
        for face, spec in (element.get("faces") or {}).items():
            if face not in FACE_SHADE:
                continue
            points = _corners(face, f, t)
            if rotation:
                points = [_rotate(p, rotation["axis"], rotation["angle"], rotation.get("origin", (8, 8, 8)))
                          for p in points]
            transformed = []
            for p in points:
                # Display transform: scale and rotate around the block centre, then translate.
                q = ((p[0] - 8) * scale[0], (p[1] - 8) * scale[1], (p[2] - 8) * scale[2])
                q = _rotate(q, "z", rot[2], (0, 0, 0))
                q = _rotate(q, "y", rot[1], (0, 0, 0))
                q = _rotate(q, "x", rot[0], (0, 0, 0))
                q = (q[0] + trans[0], q[1] + trans[1], q[2] + trans[2])
                if yaw or pitch:
                    q = _rotate(q, "y", yaw, (0, 0, 0))
                    q = _rotate(q, "x", pitch, (0, 0, 0))
                transformed.append(q)
            screen = [QPointF(q[0] * unit, -q[1] * unit) for q in transformed]
            a, b, c = screen
            cross = (b.x() - a.x()) * (c.y() - a.y()) - (b.y() - a.y()) * (c.x() - a.x())
            if cross <= 0:  # facing away from the viewer
                continue
            depth = (transformed[0][2] + transformed[2][2]) / 2  # face centre (diagonal midpoint)
            out.append((depth, face, screen, spec.get("uv", [0, 0, 16, 16]), spec.get("texture", "")))
    out.sort(key=lambda item: item[0])
    return out


class ModelPreview(QWidget):
    """Draws ``model`` with ``images`` (texture ref without '#' -> QImage) under a display transform."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.model: dict = {}
        self.images: dict[str, QImage] = {}
        self.display: dict | None = None
        self.view = (0.0, 0.0)
        self.zoom = 0.9
        self.background = "#2b2b2b"
        self.setMinimumSize(260, 260)

    def paint_background(self, painter: QPainter) -> None:
        painter.fillRect(self.rect(), QColor(self.background))

    def set_model(self, model: dict, images: dict[str, QImage]) -> None:
        self.model, self.images = model, images
        self.update()

    def set_display(self, display: dict | None) -> None:
        self.display = display
        self.update()

    def _image_for(self, ref: str) -> QImage | None:
        key = ref.lstrip("#")
        seen = set()
        textures = self.model.get("textures", {})
        while key in textures and key not in seen:  # "#0" -> "{TEX}lamp" or "#other"
            seen.add(key)
            value = textures[key]
            if not value.startswith("#"):
                key = value
                break
            key = value[1:]
        return self.images.get(key)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        self.paint_background(painter)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, False)
        size = min(self.width(), self.height()) * self.zoom
        centre = QTransform.fromTranslate(self.width() / 2, self.height() / 2)
        for _depth, face, (a, b, c), uv, ref in project_faces(self.model, self.display, size, self.view):
            a, b, c = centre.map(a), centre.map(b), centre.map(c)
            d = a + (c - b)
            polygon = QPolygonF([a, b, c, d])
            image = self._image_for(ref)
            path = QPainterPath()
            path.addPolygon(polygon)
            painter.save()
            painter.setClipPath(path)
            u1, v1, u2, v2 = uv
            if image is not None and not image.isNull() and u1 != u2 and v1 != v2:
                sx, sy = image.width() / 16.0, image.height() / 16.0
                # Animated textures are tall strips: show the first frame.
                if image.height() > image.width():
                    sy = image.width() / 16.0
                src = QPolygonF([QPointF(u1 * sx, v1 * sy), QPointF(u2 * sx, v1 * sy),
                                 QPointF(u2 * sx, v2 * sy), QPointF(u1 * sx, v2 * sy)])
                transform = QTransform()
                if QTransform.quadToQuad(src, polygon, transform):
                    painter.setTransform(transform)
                    rect = QRectF(min(u1, u2) * sx, min(v1, v2) * sy, abs(u2 - u1) * sx, abs(v2 - v1) * sy)
                    painter.drawImage(rect, image, rect)
                    painter.resetTransform()
            else:
                painter.fillPath(path, QColor("#b04fd1"))
            shade = FACE_SHADE[face]
            if shade < 1:
                painter.fillPath(path, QColor(0, 0, 0, int((1 - shade) * 255)))
            painter.restore()
        painter.end()


class _Slider(QWidget):
    changed = Signal()

    def __init__(self, low: float, high: float, step: float, parent: QWidget | None = None):
        super().__init__(parent)
        self.step = step
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(round(low / step), round(high / step))
        self.label = QLabel()
        self.label.setMinimumWidth(48)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.slider, 1)
        row.addWidget(self.label)
        self.slider.valueChanged.connect(self._moved)

    def value(self) -> float:
        return round(self.slider.value() * self.step, 4)

    def set_value(self, value: float) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(round(float(value) / self.step))
        self.slider.blockSignals(False)
        self.label.setText(f"{self.value():g}")

    def _moved(self) -> None:
        self.label.setText(f"{self.value():g}")
        self.changed.emit()


class DisplayDialog(QDialog):
    """Edit where the model sits in the inventory, in hand, on the ground and in item frames."""

    def __init__(self, model: dict, images: dict[str, QImage], parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Model preview and display positions")
        self.model = copy.deepcopy(model)
        self.display: dict = copy.deepcopy(self.model.get("display", {}))
        self.preview = ModelPreview()
        self.preview.set_model(self.model, images)
        self.context = QComboBox()
        for key, label in CONTEXT_LABELS.items():
            self.context.addItem(label, key)
        self.context.currentIndexChanged.connect(self._load_context)
        self.sliders: dict[tuple[str, int], _Slider] = {}
        controls = QGroupBox("Position")
        form = QFormLayout(controls)
        form.addRow("Show", self.context)
        for part, (low, high, step) in {"rotation": (-180, 180, 1), "translation": (-80, 80, 0.25),
                                        "scale": (0, 4, 0.01)}.items():
            for i, axis in enumerate("XYZ"):
                slider = _Slider(low, high, step)
                slider.changed.connect(self._changed)
                self.sliders[(part, i)] = slider
                form.addRow(f"{part.capitalize()} {axis}", slider)
        reset = QPushButton("Reset this view")
        reset.clicked.connect(self._reset)
        form.addRow("", reset)
        note = QLabel("<small>Positions set in Blockbench replace these when the model is imported again.</small>")
        note.setWordWrap(True)
        form.addRow(note)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(self.preview, 1)
        row.addWidget(controls)
        layout = QVBoxLayout(self)
        layout.addLayout(row, 1)
        layout.addWidget(buttons)
        self.resize(760, 460)
        self._load_context()

    def _key(self) -> str:
        return self.context.currentData()

    def _current(self) -> dict:
        fallback = BLOCK_DISPLAY_DEFAULTS[self._key()]
        own = self.display.get(self._key(), {})
        return {part: list(own.get(part, fallback[part])) for part in ("rotation", "translation", "scale")}

    def _load_context(self) -> None:
        values = self._current()
        for (part, i), slider in self.sliders.items():
            slider.set_value(values[part][i])
        self.preview.set_display(values)

    def _changed(self) -> None:
        values = {part: [self.sliders[(part, i)].value() for i in range(3)]
                  for part in ("rotation", "translation", "scale")}
        self.display[self._key()] = values
        self.preview.set_display(values)

    def _reset(self) -> None:
        self.display.pop(self._key(), None)
        self._load_context()

    def result_display(self) -> dict:
        return self.display


class SpinPreview(ModelPreview):
    """A model you can turn with the mouse (drag), zoom (wheel) and leave spinning."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        from PySide6.QtCore import QTimer

        self.view = (35.0, 25.0)
        self.zoom = 0.45
        self.sky = True
        self._drag = None
        self.spin = QTimer(self)
        self.spin.setInterval(30)
        self.spin.timeout.connect(self._step)
        self.setCursor(Qt.OpenHandCursor)

    def _step(self) -> None:
        yaw, pitch = self.view
        self.view = ((yaw + 1.2) % 360, pitch)
        self.update()

    def set_spinning(self, on: bool) -> None:
        if on:
            self.spin.start()
        else:
            self.spin.stop()

    def set_view(self, yaw: float, pitch: float) -> None:
        self.view = (yaw, pitch)
        self.update()

    def paint_background(self, painter: QPainter) -> None:
        from PySide6.QtGui import QLinearGradient, QRadialGradient

        if self.sky:
            g = QLinearGradient(0, 0, 0, self.height())
            g.setColorAt(0, QColor("#7fb2ff"))
            g.setColorAt(1, QColor("#d7e8ff"))
        else:
            g = QLinearGradient(0, 0, 0, self.height())
            g.setColorAt(0, QColor("#1b1d2c"))
            g.setColorAt(1, QColor("#0d0e16"))
        painter.fillRect(self.rect(), g)
        shadow = QRadialGradient(QPointF(self.width() / 2, self.height() * 0.8), self.width() * 0.25)
        shadow.setColorAt(0, QColor(0, 0, 0, 70))
        shadow.setColorAt(1, QColor(0, 0, 0, 0))
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(shadow)
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(QPointF(self.width() / 2, self.height() * 0.8), self.width() * 0.25, self.height() * 0.05)
        painter.setRenderHint(QPainter.Antialiasing, False)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._drag = (event.position(), self.view)
        self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            start, (yaw, pitch) = self._drag
            delta = event.position() - start
            self.view = ((yaw + delta.x() * 0.6) % 360, max(-89.0, min(89.0, pitch + delta.y() * 0.6)))
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = None
        self.setCursor(Qt.OpenHandCursor)

    def wheelEvent(self, event) -> None:  # noqa: N802
        step = 1.1 if event.angleDelta().y() > 0 else 1 / 1.1
        self.zoom = max(0.2, min(2.0, self.zoom * step))
        self.update()


class ModelViewer(QDialog):
    """'Look at it in 3D': spin, zoom and check a block or item before starting the game."""

    def __init__(self, title: str, model: dict, images: dict[str, QImage], parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(f"3D view: {title}")
        self.resize(720, 640)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        self.preview = SpinPreview()
        self.preview.set_model(model, images)
        layout.addWidget(self.preview, 1)
        row = QHBoxLayout()
        self.btn_spin = QPushButton("Spin")
        self.btn_spin.setCheckable(True)
        self.btn_spin.setChecked(True)
        self.btn_spin.setObjectName("chip")
        self.btn_spin.toggled.connect(self.preview.set_spinning)
        row.addWidget(self.btn_spin)
        for text, view in (("Front", (0.0, 0.0)), ("Side", (90.0, 0.0)), ("Top", (0.0, 89.0)),
                           ("Corner", (35.0, 25.0))):
            b = QPushButton(text)
            b.setObjectName("chip")
            b.clicked.connect(lambda _c=False, v=view: (self.btn_spin.setChecked(False), self.preview.set_view(*v)))
            row.addWidget(b)
        sky = QPushButton("Sky")
        sky.setObjectName("chip")
        sky.setCheckable(True)
        sky.setChecked(True)
        sky.toggled.connect(lambda on: (setattr(self.preview, "sky", on), self.preview.update()))
        row.addWidget(sky)
        row.addStretch(1)
        row.addWidget(QLabel("Drag to turn, scroll to zoom"))
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        layout.addLayout(row)
        self.preview.set_spinning(True)


def element_model(store, element) -> tuple[dict, dict[str, QImage]]:
    """The model and pictures of a saved item or block (its imported model, or the plain shape)."""
    import json

    from modstudio.core.elements import placeholder_png

    path = store.model_for(element.name)
    if path.exists():
        model = json.loads(path.read_text(encoding="utf-8"))
    else:
        model = default_model(element.type, "{TEX}" + element.name)
    images: dict[str, QImage] = {}
    for value in model.get("textures", {}).values():
        if not isinstance(value, str) or not value.startswith("{TEX}"):
            continue
        tex = value[len("{TEX}"):]
        image = QImage()
        if store.texture_for(tex).exists():
            image.load(str(store.texture_for(tex)))
        else:
            image.loadFromData(placeholder_png(tex, element.type))
        images[value] = image
    return model, images
