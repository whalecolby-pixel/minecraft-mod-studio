"""Reusable pieces of the studio's look: navigation rail, animated pages, cards, chips, toasts."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import (
    QEasingCurve, QEvent, QParallelAnimationGroup, QPoint, QPropertyAnimation, QRect, QSize, Qt, QTimer,
    QVariantAnimation, Signal,
)
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame, QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QLayout, QPushButton,
    QSizePolicy, QStackedWidget, QVBoxLayout, QWidget, QWidgetItem,
)

from modstudio.ui import icons, theme

FAST = 160
MEDIUM = 280


# ================================================================= labels
def label(text: str = "", kind: str = "", wrap: bool = False, selectable: bool = False) -> QLabel:
    widget = QLabel(text)
    if kind:
        widget.setObjectName(kind)
    widget.setWordWrap(wrap)
    if selectable:
        widget.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return widget


def button(text: str, slot: Callable | None = None, kind: str = "", icon_name: str = "",
           icon_color: str | None = None, tip: str = "") -> QPushButton:
    widget = QPushButton(text)
    if kind:
        widget.setObjectName(kind)
    if icon_name:
        color = icon_color or (theme.PRIMARY_TEXT if kind == "primary" else theme.TEXT)
        widget.setIcon(icons.icon(icon_name, color, 18))
        widget.setIconSize(QSize(18, 18))
    if slot:
        widget.clicked.connect(lambda _checked=False: slot())
    if tip:
        widget.setToolTip(tip)
    widget.setCursor(Qt.PointingHandCursor)
    return widget


def divider() -> QFrame:
    line = QFrame()
    line.setObjectName("divider")
    return line


class Chip(QLabel):
    """A small coloured pill, e.g. "Fabric" or "Minecraft 1.21.1"."""

    def __init__(self, text: str, color: str = theme.ACCENT, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.set_color(color)

    def set_color(self, color: str) -> None:
        self.setStyleSheet(
            f"QLabel {{ color: {theme.ink(color)}; background: {theme.alpha(color, 0.15)};"
            f" border: 1px solid {theme.alpha(color, 0.40)}; border-radius: 10px; padding: 2px 9px;"
            f" font-size: 8.5pt; font-weight: 600; }}")


class IconBadge(QLabel):
    """An icon on a soft coloured square, used on cards."""

    def __init__(self, icon_name: str, color: str, size: int = 44, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignCenter)
        self.setPixmap(icons.pixmap(icon_name, color, int(size * 0.5)))
        self.setStyleSheet(f"background: {theme.alpha(color, 0.16)}; border-radius: {size // 3}px;")


def pixel_art(path, size: int = 44, fallback: QPixmap | None = None) -> QPixmap | None:
    """A texture scaled up without blurring (Minecraft textures are tiny)."""
    pm = QPixmap(str(path)) if path else QPixmap()
    if pm.isNull():
        return fallback
    return pm.scaled(size, size, Qt.KeepAspectRatio, Qt.FastTransformation)


# ================================================================== cards
class Card(QFrame):
    """A rounded panel that lifts a little (shadow) when the mouse is over it."""

    clicked = Signal()
    double_clicked = Signal()

    def __init__(self, parent: QWidget | None = None, clickable: bool = False, flat: bool = False):
        super().__init__(parent)
        self.setObjectName("cardFlat" if flat else "card")
        self.clickable = clickable
        self._shadow = QGraphicsDropShadowEffect(self)
        self._shadow.setColor(QColor(0, 0, 0, 0))
        self._shadow.setBlurRadius(18)
        self._shadow.setOffset(0, 6)
        self.setGraphicsEffect(self._shadow)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(FAST)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._apply_hover)
        self._hover = 0.0
        self._accent = theme.ACCENT
        if clickable:
            self.setCursor(Qt.PointingHandCursor)

    def set_accent(self, color: str) -> None:
        self._accent = color

    def _apply_hover(self, value) -> None:
        self._hover = float(value)
        self._shadow.setColor(QColor(0, 0, 0, int(150 * self._hover)))
        self._shadow.setBlurRadius(18 + 14 * self._hover)
        if self.clickable:
            border = theme.mix(theme.BORDER, self._accent, 0.65 * self._hover)
            bg = theme.mix(theme.SURFACE, theme.SURFACE_2, self._hover)
            self.setStyleSheet(f"QFrame#{self.objectName()} {{ border-color: {border}; background: {bg}; }}")

    def _animate_to(self, target: float) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(target)
        self._anim.start()

    def enterEvent(self, event) -> None:  # noqa: N802 - Qt naming
        self._animate_to(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._animate_to(0.0)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self.clickable and event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.double_clicked.emit()
        super().mouseDoubleClickEvent(event)


class ActionCard(Card):
    """A big clickable card: coloured icon, title and one plain sentence."""

    def __init__(self, icon_name: str, title: str, text: str, color: str, parent: QWidget | None = None,
                 compact: bool = False):
        super().__init__(parent, clickable=True)
        self.set_accent(color)
        layout = QHBoxLayout(self) if compact else QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)
        layout.addWidget(IconBadge(icon_name, color, 40 if compact else 46))
        words = QVBoxLayout()
        words.setSpacing(3)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title_row.addWidget(label(title, "h3"))
        title_row.addStretch(1)
        self.note = label("", "faint")
        self.note.hide()
        title_row.addWidget(self.note)
        words.addLayout(title_row)
        body = label(text, "muted", wrap=True)
        words.addWidget(body)
        if not compact:
            words.addStretch(1)
        layout.addLayout(words, 1)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        if compact:
            self.setMinimumHeight(88)
        self.body = body

    def set_note(self, text: str) -> None:
        """A small word in the top corner, e.g. "Done ✓" or "3 steps"."""
        self.note.setText(text)
        self.note.setVisible(bool(text))

    def set_unavailable(self, reason: str) -> None:
        """Greyed out, with the reason as its sentence."""
        self.clickable = False
        self.setCursor(Qt.ForbiddenCursor)
        self.setToolTip(reason)
        self.body.setText(reason)
        self.setStyleSheet(f"QFrame#card {{ background: {theme.mix(theme.SURFACE, theme.BG, 0.6)};"
                           f" border: 1px dashed {theme.BORDER}; }} QLabel {{ color: {theme.FAINT}; }}")


# ============================================================ status pill
class StatusPill(QWidget):
    """A dot and a word: Stopped, Starting (pulsing), Running."""

    COLORS = {"stopped": theme.FAINT, "starting": theme.AMBER, "running": theme.ACCENT, "error": theme.RED}
    WORDS = {"stopped": "Stopped", "starting": "Starting…", "running": "Running", "error": "Crashed"}

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.state = "stopped"
        self._pulse = 1.0
        self.text = QLabel(self.WORDS[self.state])
        self.text.setStyleSheet(f"color: {theme.MUTED}; font-weight: 600; font-size: 9pt;")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 0, 0)
        layout.addWidget(self.text)
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.25)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(700)
        self._anim.setEasingCurve(QEasingCurve.InOutSine)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._on_pulse)
        self._anim.finished.connect(lambda: None)

    def _on_pulse(self, value) -> None:
        # Ping-pong: 0.25 -> 1 -> 0.25 using the animation's progress.
        t = self._anim.currentTime() / max(1, self._anim.duration())
        self._pulse = 0.35 + 0.65 * abs(1 - 2 * t)
        self.update()

    def set_state(self, state: str) -> None:
        self.state = state
        self.text.setText(self.WORDS.get(state, state))
        color = self.COLORS.get(state, theme.FAINT)
        self.text.setStyleSheet(f"color: {theme.mix(color, theme.TEXT, 0.25)}; font-weight: 600; font-size: 9pt;")
        if state == "starting":
            self._anim.start()
        else:
            self._anim.stop()
            self._pulse = 1.0
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = QColor(self.COLORS.get(self.state, theme.FAINT))
        center = QPoint(6, self.height() // 2)
        if self.state in ("running", "starting"):
            glow = QColor(color)
            glow.setAlphaF(0.25 * self._pulse)
            p.setPen(Qt.NoPen)
            p.setBrush(glow)
            p.drawEllipse(center, 6, 6)
        color.setAlphaF(self._pulse)
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(center, 4, 4)
        p.end()


# ======================================================== navigation rail
class NavButton(QPushButton):
    def __init__(self, icon_name: str, text: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.icon_name = icon_name
        self.caption = text
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(76, 62)
        self.setToolTip(text)
        self._hover = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(FAST)
        self._anim.valueChanged.connect(self._set_hover)
        self.setStyleSheet("QPushButton { background: transparent; border: none; }")

    def _set_hover(self, value) -> None:
        self._hover = float(value)
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(1.0)
        self._anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(0.0)
        self._anim.start()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        enabled = self.isEnabled()
        if self._hover > 0 and not on and enabled:
            bg = QColor(theme.SURFACE_2)
            bg.setAlphaF(0.8 * self._hover)
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(self.rect().adjusted(8, 2, -8, -2), 12, 12)
        color = theme.ACCENT if on else (theme.mix(theme.MUTED, theme.TEXT, self._hover) if enabled else "#3d4163")
        pm = icons.pixmap(self.icon_name, color, 22)
        p.drawPixmap((self.width() - 22) // 2, 9, 22, 22, pm)
        font = p.font()
        font.setPointSizeF(8)
        font.setWeight(font.Weight.DemiBold)
        p.setFont(font)
        p.setPen(QColor(color))
        p.drawText(QRect(0, 36, self.width(), 18), Qt.AlignCenter, self.caption)
        p.end()


class NavRail(QFrame):
    """The column of big icon buttons on the left, with a sliding highlight."""

    changed = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedWidth(88)
        self.setStyleSheet(f"NavRail {{ background: {theme.RAIL}; border: none; border-right: 1px solid {theme.BORDER}; }}")
        self.buttons: list[NavButton] = []
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(6, 14, 6, 14)
        self.layout_.setSpacing(6)
        self.logo = QLabel()
        self.logo.setFixedHeight(46)
        self.logo.setAlignment(Qt.AlignCenter)
        self.logo.setPixmap(logo_pixmap(36))
        self.layout_.addWidget(self.logo)
        self.layout_.addSpacing(8)
        self._top = QVBoxLayout()
        self._top.setSpacing(4)
        self.layout_.addLayout(self._top)
        self.layout_.addStretch(1)
        self._bottom = QVBoxLayout()
        self._bottom.setSpacing(4)
        self.layout_.addLayout(self._bottom)
        self.indicator = QFrame(self)
        self.indicator.setStyleSheet(
            f"background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {theme.ACCENT}, stop:1 {theme.ACCENT_2});"
            " border-radius: 2px;")
        self.indicator.resize(4, 30)
        self.indicator.hide()
        self._slide = QPropertyAnimation(self.indicator, b"pos", self)
        self._slide.setDuration(MEDIUM)
        self._slide.setEasingCurve(QEasingCurve.OutBack)
        self.current = -1

    def add(self, icon_name: str, text: str, bottom: bool = False) -> NavButton:
        btn = NavButton(icon_name, text, self)
        index = len(self.buttons)
        btn.clicked.connect(lambda _=False, i=index: self.select(i, emit=True))
        self.buttons.append(btn)
        (self._bottom if bottom else self._top).addWidget(btn, 0, Qt.AlignHCenter)
        return btn

    def select(self, index: int, emit: bool = False, animate: bool = True) -> None:
        for i, btn in enumerate(self.buttons):
            btn.setChecked(i == index)
        previous = self.current
        self.current = index
        QTimer.singleShot(0, lambda: self._move_indicator(animate and previous >= 0))
        if emit:
            self.changed.emit(index)

    def _move_indicator(self, animate: bool) -> None:
        if not (0 <= self.current < len(self.buttons)):
            self.indicator.hide()
            return
        btn = self.buttons[self.current]
        target = QPoint(2, btn.mapTo(self, QPoint(0, 0)).y() + (btn.height() - self.indicator.height()) // 2)
        self.indicator.show()
        self.indicator.raise_()
        if animate:
            self._slide.stop()
            self._slide.setStartValue(self.indicator.pos())
            self._slide.setEndValue(target)
            self._slide.start()
        else:
            self.indicator.move(target)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._move_indicator(False)


def logo_pixmap(size: int) -> QPixmap:
    """The studio's mark: a gradient block with a spark."""
    ratio = 2.0
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size * ratio / 24, size * ratio / 24)
    from PySide6.QtGui import QLinearGradient

    grad = QLinearGradient(0, 0, 24, 24)
    grad.setColorAt(0, QColor(theme.ACCENT))
    grad.setColorAt(1, QColor(theme.PURPLE))
    top = QPainterPath()
    top.moveTo(12, 2)
    for x, y in ((21.5, 7), (12, 12), (2.5, 7)):
        top.lineTo(x, y)
    top.closeSubpath()
    left = QPainterPath()
    left.moveTo(2.5, 7)
    for x, y in ((12, 12), (12, 22.5), (2.5, 17)):
        left.lineTo(x, y)
    left.closeSubpath()
    right = QPainterPath()
    right.moveTo(21.5, 7)
    for x, y in ((21.5, 17), (12, 22.5), (12, 12)):
        right.lineTo(x, y)
    right.closeSubpath()
    p.setPen(Qt.NoPen)
    p.setBrush(grad)
    p.drawPath(top)
    p.setBrush(QColor(theme.mix(theme.ACCENT_2, theme.BG, 0.25)))
    p.drawPath(left)
    p.setBrush(QColor(theme.mix(theme.PURPLE, theme.BG, 0.2)))
    p.drawPath(right)
    pen = QPen(QColor("#ffffff"), 1.3)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    p.drawLine(12, 4.6, 12, 9.4)
    p.drawLine(9.6, 7, 14.4, 7)
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


# ======================================================== animated pages
class AnimatedStack(QStackedWidget):
    """A QStackedWidget whose pages slide in and fade when switched."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._group: QParallelAnimationGroup | None = None
        self.animations_enabled = True

    def slide_to(self, index: int) -> None:
        if index == self.currentIndex() or not (0 <= index < self.count()):
            return
        if not self.animations_enabled or not self.isVisible():
            self.setCurrentIndex(index)
            return
        direction = 1 if index > self.currentIndex() else -1
        new = self.widget(index)
        self.setCurrentIndex(index)
        new.move(0, 0)
        effect = QGraphicsOpacityEffect(new)
        new.setGraphicsEffect(effect)
        fade = QPropertyAnimation(effect, b"opacity", self)
        fade.setDuration(MEDIUM)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        fade.setEasingCurve(QEasingCurve.OutCubic)
        slide = QPropertyAnimation(new, b"pos", self)
        slide.setDuration(MEDIUM)
        slide.setStartValue(QPoint(0, 26 * direction))
        slide.setEndValue(QPoint(0, 0))
        slide.setEasingCurve(QEasingCurve.OutCubic)
        group = QParallelAnimationGroup(self)
        group.addAnimation(fade)
        group.addAnimation(slide)
        group.finished.connect(lambda: new.setGraphicsEffect(None))
        if self._group:
            self._group.stop()
        self._group = group
        group.start()


def fade_in(widget: QWidget, duration: int = MEDIUM, delay: int = 0) -> None:
    """Fade a widget in (used for cards appearing one after another)."""
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(duration)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.OutCubic)

    def done() -> None:
        # Cards keep their own shadow effect: put it back after the fade.
        restore = getattr(widget, "_shadow", None)
        if restore is not None:
            shadow = QGraphicsDropShadowEffect(widget)
            shadow.setColor(QColor(0, 0, 0, 0))
            shadow.setBlurRadius(18)
            shadow.setOffset(0, 6)
            widget._shadow = shadow  # type: ignore[attr-defined]
            widget.setGraphicsEffect(shadow)
        else:
            widget.setGraphicsEffect(None)

    anim.finished.connect(done)
    QTimer.singleShot(delay, anim.start)


# ================================================================= toasts
class Toast(QFrame):
    """A short message that slides in at the bottom right and goes away on its own."""

    _active: list["Toast"] = []

    def __init__(self, parent: QWidget, text: str, kind: str = "info", ms: int = 3200,
                 action: tuple[str, Callable] | None = None):
        super().__init__(parent)
        color = {"info": theme.ACCENT_2, "success": theme.ACCENT, "warning": theme.AMBER, "error": theme.RED}[kind]
        icon_name = {"info": "sparkle", "success": "check", "warning": "warning", "error": "warning"}[kind]
        self.setStyleSheet(
            f"Toast {{ background: {theme.SURFACE_2}; border: 1px solid {theme.alpha(color, 0.55)};"
            f" border-radius: 12px; }}")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 16, 10)
        layout.setSpacing(10)
        layout.addWidget(IconBadge(icon_name, color, 30))
        text_label = QLabel(text)
        text_label.setWordWrap(True)
        text_label.setMaximumWidth(360)
        layout.addWidget(text_label)
        if action:
            act = QPushButton(action[0])
            act.setObjectName("primary")
            act.setCursor(Qt.PointingHandCursor)

            def clicked() -> None:
                self._leave()
                action[1]()
            act.clicked.connect(clicked)
            layout.addWidget(act)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setColor(QColor(0, 0, 0, 160))
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 8)
        self.setGraphicsEffect(shadow)
        self.adjustSize()
        self.ms = ms

    @classmethod
    def show_message(cls, parent: QWidget, text: str, kind: str = "info", ms: int = 3200,
                     action: tuple[str, Callable] | None = None) -> "Toast":
        toast = cls(parent, text, kind, ms, action)
        cls._active = [t for t in cls._active if t.isVisible()]
        offset = sum(t.height() + 10 for t in cls._active)
        cls._active.append(toast)
        end = QPoint(parent.width() - toast.width() - 22, parent.height() - toast.height() - 22 - offset)
        start = QPoint(parent.width() + 10, end.y())
        toast.move(start)
        toast.show()
        toast.raise_()
        anim = QPropertyAnimation(toast, b"pos", toast)
        anim.setDuration(MEDIUM + 80)
        anim.setStartValue(start)
        anim.setEndValue(end)
        anim.setEasingCurve(QEasingCurve.OutBack)
        anim.start()
        QTimer.singleShot(ms, toast._leave)
        return toast

    def _leave(self) -> None:
        anim = QPropertyAnimation(self, b"pos", self)
        anim.setDuration(MEDIUM)
        anim.setStartValue(self.pos())
        anim.setEndValue(QPoint(self.parentWidget().width() + 10, self.y()))
        anim.setEasingCurve(QEasingCurve.InCubic)
        anim.finished.connect(self.deleteLater)
        anim.finished.connect(lambda: Toast._active.remove(self) if self in Toast._active else None)
        anim.start()


# ============================================================= flow layout
class FlowLayout(QLayout):
    """Lays widgets out left to right and wraps them (for card grids)."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 14):
        super().__init__(parent)
        self._items: list[QWidgetItem] = []
        self._spacing = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item) -> None:  # noqa: N802
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):  # noqa: N802
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int):  # noqa: N802
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._do_layout(QRect(0, 0, width, 0), test=True)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._do_layout(rect, test=False)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _do_layout(self, rect: QRect, test: bool) -> int:
        x, y, line = rect.x(), rect.y(), 0
        for item in self._items:
            hint = item.sizeHint()
            if x + hint.width() > rect.right() + 1 and line > 0:
                x = rect.x()
                y += line + self._spacing
                line = 0
            if not test:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._spacing
            line = max(line, hint.height())
        return y + line - rect.y()

    def clear(self) -> None:
        while self._items:
            item = self._items.pop()
            widget = item.widget()
            if widget:
                widget.setParent(None)
                widget.deleteLater()


class EventFilter(QWidget):
    """Calls ``fn`` on resize of the watched widget (used to keep overlays in place)."""

    def __init__(self, watched: QWidget, fn: Callable[[], None]):
        super().__init__(watched)
        self.hide()
        self.fn = fn
        watched.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Resize:
            self.fn()
        return False
