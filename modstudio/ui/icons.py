"""Line icons drawn with QPainter (no image files), on a 24x24 grid like most icon sets."""

from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


def _path(points: list[tuple[float, float]], close: bool = False) -> QPainterPath:
    path = QPainterPath(QPointF(*points[0]))
    for point in points[1:]:
        path.lineTo(QPointF(*point))
    if close:
        path.closeSubpath()
    return path


def _draw(p: QPainter, name: str) -> None:  # noqa: C901 - one branch per icon
    if name == "home":
        p.drawPath(_path([(3, 11), (12, 3.5), (21, 11)]))
        p.drawPath(_path([(5.5, 9.5), (5.5, 20), (18.5, 20), (18.5, 9.5)]))
        p.drawRoundedRect(QRectF(10, 13.5, 4, 6.5), 1, 1)
    elif name in ("cube", "block"):
        p.drawPath(_path([(12, 2.8), (20.5, 7.4), (20.5, 16.6), (12, 21.2), (3.5, 16.6), (3.5, 7.4)], True))
        p.drawPath(_path([(3.5, 7.4), (12, 12), (20.5, 7.4)]))
        p.drawLine(QPointF(12, 12), QPointF(12, 21.2))
    elif name == "play":
        p.drawPath(_path([(7, 4.5), (19.5, 12), (7, 19.5)], True))
    elif name == "rocket":
        p.drawPath(_path([(12, 2.5), (16, 7), (16, 15), (8, 15), (8, 7)], True))
        p.drawPath(_path([(8, 11), (4.5, 15), (8, 15)]))
        p.drawPath(_path([(16, 11), (19.5, 15), (16, 15)]))
        p.drawPath(_path([(10, 18), (12, 21.5), (14, 18)]))
        p.drawEllipse(QPointF(12, 9.5), 1.6, 1.6)
    elif name == "puzzle":
        path = QPainterPath(QPointF(5, 7))
        path.lineTo(9.5, 7)
        path.arcTo(QRectF(9.5, 4, 5, 5), 180, -180)
        path.lineTo(19, 7)
        path.lineTo(19, 11.5)
        path.arcTo(QRectF(16.5, 11.5, 5, 5), 90, -180)
        path.lineTo(19, 20)
        path.lineTo(5, 20)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "sparkle":
        for cx, cy, r in ((10, 12, 7.5), (18.5, 5.5, 3)):
            path = QPainterPath(QPointF(cx, cy - r))
            path.quadTo(QPointF(cx, cy), QPointF(cx + r, cy))
            path.quadTo(QPointF(cx, cy), QPointF(cx, cy + r))
            path.quadTo(QPointF(cx, cy), QPointF(cx - r, cy))
            path.quadTo(QPointF(cx, cy), QPointF(cx, cy - r))
            p.drawPath(path)
    elif name == "gear":
        p.drawEllipse(QPointF(12, 12), 3, 3)
        outer = QPainterPath()
        teeth = 8
        for i in range(teeth * 2):
            angle = math.pi * 2 * i / (teeth * 2)
            r = 8.6 if i % 2 == 0 else 6.6
            for da in (-0.17, 0.17):
                x, y = 12 + r * math.cos(angle + da), 12 + r * math.sin(angle + da)
                outer.moveTo(x, y) if outer.elementCount() == 0 else outer.lineTo(x, y)
        outer.closeSubpath()
        p.drawPath(outer)
    elif name == "plus":
        p.drawLine(QPointF(12, 5), QPointF(12, 19))
        p.drawLine(QPointF(5, 12), QPointF(19, 12))
    elif name == "folder":
        p.drawPath(_path([(3, 7), (3, 19), (21, 19), (21, 8.5), (11.5, 8.5), (9.5, 5.5), (3, 5.5), (3, 7)]))
    elif name == "import":
        p.drawPath(_path([(4, 14), (4, 20), (20, 20), (20, 14)]))
        p.drawLine(QPointF(12, 3.5), QPointF(12, 15))
        p.drawPath(_path([(7.5, 10.5), (12, 15), (16.5, 10.5)]))
    elif name == "item":  # a gem
        p.drawPath(_path([(7, 4.5), (17, 4.5), (21, 9.5), (12, 20.5), (3, 9.5)], True))
        p.drawPath(_path([(3, 9.5), (21, 9.5)]))
        p.drawPath(_path([(9.5, 4.5), (8, 9.5), (12, 20.5), (16, 9.5), (14.5, 4.5)]))
    elif name == "recipe":  # crafting grid
        p.drawRoundedRect(QRectF(3.5, 3.5, 17, 17), 3, 3)
        for v in (9.2, 14.8):
            p.drawLine(QPointF(v, 3.5), QPointF(v, 20.5))
            p.drawLine(QPointF(3.5, v), QPointF(20.5, v))
    elif name == "sound":
        p.drawPath(_path([(9, 18), (9, 5), (19, 3), (19, 16)]))
        p.drawEllipse(QPointF(6.5, 18), 2.6, 2.2)
        p.drawEllipse(QPointF(16.5, 16), 2.6, 2.2)
    elif name in ("event", "bolt"):
        p.drawPath(_path([(13.5, 2.5), (5, 13.5), (11.5, 13.5), (10.5, 21.5), (19, 10.5), (12.5, 10.5)], True))
    elif name == "screen":
        p.drawRoundedRect(QRectF(3, 4.5, 18, 13), 2.5, 2.5)
        p.drawLine(QPointF(9, 20.5), QPointF(15, 20.5))
        p.drawLine(QPointF(12, 17.5), QPointF(12, 20.5))
    elif name == "mob":  # a creeper-ish face
        p.drawRoundedRect(QRectF(4, 3.5, 16, 17), 2.5, 2.5)
        p.drawRect(QRectF(7.5, 7.5, 3, 3))
        p.drawRect(QRectF(13.5, 7.5, 3, 3))
        p.drawPath(_path([(10.5, 12.5), (13.5, 12.5), (13.5, 17), (12, 15.5), (10.5, 17)], True))
    elif name == "leaf":
        p.drawPath(_path([(5, 19), (5.5, 11), (11, 5), (19.5, 4.5), (19, 13), (13, 18.5), (5, 19)], True))
        p.drawLine(QPointF(5, 19), QPointF(14, 10))
    elif name == "portal":
        p.drawRoundedRect(QRectF(6, 2.5, 12, 19), 2, 2)
        p.drawEllipse(QPointF(12, 12), 3, 5)
    elif name == "house":
        p.drawPath(_path([(3.5, 11), (12, 3.5), (20.5, 11)]))
        p.drawPath(_path([(6, 9.5), (6, 20.5), (18, 20.5), (18, 9.5)]))
        p.drawRect(QRectF(10, 14, 4, 6.5))
    elif name == "sliders":
        for y, knob in ((6, 15), (12, 8), (18, 13)):
            p.drawLine(QPointF(3.5, y), QPointF(20.5, y))
            p.drawEllipse(QPointF(knob, y), 2.3, 2.3)
    elif name == "packet":
        p.drawPath(_path([(4, 8.5), (19, 8.5)]))
        p.drawPath(_path([(15, 4.5), (19, 8.5), (15, 12.5)]))
        p.drawPath(_path([(20, 15.5), (5, 15.5)]))
        p.drawPath(_path([(9, 11.5), (5, 15.5), (9, 19.5)]))
    elif name == "mixin":  # wrench
        path = QPainterPath()
        path.moveTo(14.5, 3.5)
        path.arcTo(QRectF(12.5, 3, 9, 9), 120, -280)
        path.lineTo(6.5, 19.5)
        path.arcTo(QRectF(3, 16, 4.5, 4.5), -45, -180)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "ore":  # pickaxe
        path = QPainterPath(QPointF(3.5, 9))
        path.quadTo(QPointF(11, 1.5), QPointF(19.5, 5))
        path.quadTo(QPointF(15.5, 6), QPointF(13.5, 8.5))
        p.drawPath(path)
        p.drawLine(QPointF(13, 7.5), QPointF(4.5, 20.5))
        p.drawPath(_path([(16, 10.5), (19, 12.5)]))
    elif name == "stop":
        p.drawRoundedRect(QRectF(6, 6, 12, 12), 2.5, 2.5)
    elif name == "refresh":
        path = QPainterPath()
        path.arcMoveTo(QRectF(4.5, 4.5, 15, 15), 60)
        path.arcTo(QRectF(4.5, 4.5, 15, 15), 60, 280)
        p.drawPath(path)
        p.drawPath(_path([(15.5, 3), (16.5, 6.8), (12.8, 7.8)]))
    elif name == "save":  # bookmark flag
        p.drawPath(_path([(6.5, 3.5), (17.5, 3.5), (17.5, 20.5), (12, 16.5), (6.5, 20.5)], True))
    elif name == "help":
        p.drawEllipse(QPointF(12, 12), 9, 9)
        path = QPainterPath(QPointF(9.3, 9.6))
        path.cubicTo(QPointF(9.3, 6.2), QPointF(14.9, 6.2), QPointF(14.9, 9.6))
        path.cubicTo(QPointF(14.9, 11.8), QPointF(12, 11.6), QPointF(12, 14))
        p.drawPath(path)
        p.drawPoint(QPointF(12, 17))
    elif name == "java":  # a cup
        p.drawPath(_path([(5, 9.5), (5, 16), (8, 20), (14, 20), (17, 16), (17, 9.5)], True))
        path = QPainterPath(QPointF(17, 11))
        path.cubicTo(QPointF(21.5, 11), QPointF(21.5, 16), QPointF(16.5, 16))
        p.drawPath(path)
        for x in (8.5, 12.5):
            wave = QPainterPath(QPointF(x, 6.5))
            wave.cubicTo(QPointF(x - 1.5, 5), QPointF(x + 1.5, 4), QPointF(x, 2.5))
            p.drawPath(wave)
    elif name == "users":
        p.drawEllipse(QPointF(9, 8), 3.3, 3.3)
        path = QPainterPath(QPointF(3, 19.5))
        path.cubicTo(QPointF(3, 13), QPointF(15, 13), QPointF(15, 19.5))
        p.drawPath(path)
        p.drawEllipse(QPointF(16.5, 8.5), 2.6, 2.6)
        path = QPainterPath(QPointF(16.5, 13.3))
        path.cubicTo(QPointF(20, 13.3), QPointF(21.5, 16), QPointF(21.5, 19.5))
        p.drawPath(path)
    elif name == "terminal":
        p.drawRoundedRect(QRectF(3, 4.5, 18, 15), 2.5, 2.5)
        p.drawPath(_path([(7, 9.5), (10, 12), (7, 14.5)]))
        p.drawLine(QPointF(12, 15), QPointF(16.5, 15))
    elif name == "chest":
        p.drawRoundedRect(QRectF(3.5, 6, 17, 13.5), 2, 2)
        p.drawLine(QPointF(3.5, 11), QPointF(20.5, 11))
        p.drawRoundedRect(QRectF(10.5, 9.5, 3, 4), 0.8, 0.8)
    elif name == "trophy":
        path = QPainterPath(QPointF(7, 4))
        path.lineTo(17, 4)
        path.lineTo(17, 9)
        path.quadTo(QPointF(17, 14.5), QPointF(12, 14.5))
        path.quadTo(QPointF(7, 14.5), QPointF(7, 9))
        path.closeSubpath()
        p.drawPath(path)
        p.drawPath(_path([(7, 6), (4, 6), (4, 8), (7, 10.5)]))
        p.drawPath(_path([(17, 6), (20, 6), (20, 8), (17, 10.5)]))
        p.drawLine(QPointF(12, 14.5), QPointF(12, 18))
        p.drawLine(QPointF(8, 20), QPointF(16, 20))
    elif name == "close":
        p.drawLine(QPointF(7, 7), QPointF(17, 17))
        p.drawLine(QPointF(17, 7), QPointF(7, 17))
    elif name == "code":
        p.drawPath(_path([(8, 6.5), (3, 12), (8, 17.5)]))
        p.drawPath(_path([(16, 6.5), (21, 12), (16, 17.5)]))
        p.drawLine(QPointF(13.5, 4.5), QPointF(10.5, 19.5))
    elif name == "trash":
        p.drawLine(QPointF(4, 6.5), QPointF(20, 6.5))
        p.drawPath(_path([(9.5, 6.5), (9.5, 3.8), (14.5, 3.8), (14.5, 6.5)]))
        p.drawPath(_path([(6, 6.5), (7, 20.5), (17, 20.5), (18, 6.5)]))
    elif name == "edit":
        p.drawPath(_path([(4, 20), (4.8, 15.5), (15.5, 4.8), (19.2, 8.5), (8.5, 19.2)], True))
        p.drawLine(QPointF(13, 7.3), QPointF(16.7, 11))
    elif name == "check":
        p.drawPath(_path([(4.5, 12.5), (9.5, 17.5), (19.5, 6.5)]))
    elif name == "warning":
        p.drawPath(_path([(12, 3.5), (21.5, 20), (2.5, 20)], True))
        p.drawLine(QPointF(12, 9.5), QPointF(12, 14))
        p.drawPoint(QPointF(12, 17))
    elif name == "search":
        p.drawEllipse(QPointF(10.5, 10.5), 6, 6)
        p.drawLine(QPointF(15, 15), QPointF(20, 20))
    elif name == "back":
        p.drawPath(_path([(14.5, 5), (7.5, 12), (14.5, 19)]))
    elif name == "next":
        p.drawPath(_path([(9.5, 5), (16.5, 12), (9.5, 19)]))
    elif name == "external":
        p.drawPath(_path([(13, 4), (20, 4), (20, 11)]))
        p.drawLine(QPointF(20, 4), QPointF(11, 13))
        p.drawPath(_path([(17, 14), (17, 20), (4, 20), (4, 7), (10, 7)]))
    elif name == "hammer":
        p.drawPath(_path([(5, 5.5), (13.5, 5.5), (16, 8), (16, 10.5), (5, 10.5)], True))
        p.drawLine(QPointF(10.5, 10.5), QPointF(10.5, 21))
    elif name == "flame":
        path = QPainterPath(QPointF(12, 21))
        path.cubicTo(QPointF(5, 21), QPointF(4.5, 13), QPointF(9.5, 8.5))
        path.cubicTo(QPointF(9.5, 11.5), QPointF(11, 12.5), QPointF(12, 12.5))
        path.cubicTo(QPointF(11, 8.5), QPointF(13, 5), QPointF(15, 3))
        path.cubicTo(QPointF(15, 7), QPointF(19.5, 10), QPointF(19.5, 14.5))
        path.cubicTo(QPointF(19.5, 18.5), QPointF(16, 21), QPointF(12, 21))
        p.drawPath(path)
    else:  # unknown: a dot so a typo is visible but harmless
        p.drawEllipse(QPointF(12, 12), 3, 3)


@lru_cache(maxsize=512)
def pixmap(name: str, color: str = "#eef0fa", size: int = 20, width: float = 1.9, ratio: float = 2.0) -> QPixmap:
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size * ratio / 24, size * ratio / 24)
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    _draw(p, name)
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


def icon(name: str, color: str = "#eef0fa", size: int = 20) -> QIcon:
    return QIcon(pixmap(name, color, size))


ICON_NAMES = ("home", "cube", "play", "rocket", "puzzle", "sparkle", "gear", "plus", "folder", "import", "item",
              "block", "recipe", "sound", "event", "screen", "packet", "mixin", "ore", "stop", "refresh", "bolt",
              "save", "help", "java", "users", "terminal", "trash", "edit", "check", "warning", "search", "back",
              "next", "external", "hammer", "flame", "code", "close", "chest", "trophy")
