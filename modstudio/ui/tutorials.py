"""Guided tutorials: short quests with steps that tick themselves off as you do them.

A floating card shows the current step; "Show me" puts a glowing ring around the button to
press. Steps are checked a few times a second against what is happening in the window, so
the player just follows along.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRect, QRectF, Qt, QTimer, Property
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QProgressBar, QVBoxLayout, QWidget

from modstudio.ui import theme
from modstudio.ui.widgets import IconBadge, button, label

if TYPE_CHECKING:
    from modstudio.ui.main_window import MainWindow

Check = Callable[["MainWindow"], bool]
Target = Callable[["MainWindow"], QWidget | None]


@dataclass
class Step:
    text: str
    done: Check
    target: Target | None = None


@dataclass
class Quest:
    key: str
    title: str
    blurb: str
    icon: str
    steps: list[Step]


def _studio_project(w: "MainWindow") -> bool:
    return w.workspace is not None and not w.workspace.project.imported


def _elements(w: "MainWindow", kind: str) -> list:
    if not _studio_project(w):
        return []
    try:
        return [e for e in w.workspace.element_store.load_all() if e.type == kind]
    except Exception:  # noqa: BLE001
        return []


def _game_running(w: "MainWindow") -> bool:
    from modstudio.core.launcher import GAME_INSTANCES

    return any(w.processes.is_running(i.key) for i in GAME_INSTANCES)


def _page(index: int) -> Check:
    return lambda w: w.pages.currentIndex() == index


def _flag(name: str) -> Check:
    return lambda w: name in w.tutorial_flags


def _nav(attr: str) -> Target:
    return lambda w: getattr(w, attr, None)


QUESTS: list[Quest] = [
    Quest("first_block", "Make your first block", "Create a mod, add a block and place it in the game.", "block", [
        Step("Create a new mod on the Home page (or open one you made).", _studio_project,
             lambda w: w.home.btn_new),
        Step("Go to the My Mod page.", _page(1), _nav("nav_content")),
        Step("Press Add and pick Block. Give it a name and a picture, then Save.",
             lambda w: bool(_elements(w, "block")), _nav("btn_add")),
        Step("Go to the Test page and press Play. The first start takes a few minutes.", _game_running,
             lambda w: w.btn_play),
        Step("Back on My Mod, select your block and press Try in game: it appears in your hands!",
             _flag("gave"), _nav("btn_give")),
    ]),
    Quest("first_recipe", "Craft your own thing", "Add an item and a recipe that crafts it.", "recipe", [
        Step("Open a mod you made (Home page).", _studio_project, lambda w: w.home.btn_open),
        Step("On My Mod, press Add and pick Item. Save it.", lambda w: bool(_elements(w, "item")), _nav("btn_add")),
        Step("Press Add again and pick Recipe. Put things in the grid and choose your item under Makes.",
             lambda w: bool(_elements(w, "recipe")), _nav("btn_add")),
        Step("Press Play on the Test page.", _game_running, lambda w: w.btn_play),
        Step("Select the recipe on My Mod and press Try in game to unlock it. Open the crafting book!",
             _flag("gave"), _nav("btn_give")),
    ]),
    Quest("first_event", "Make something happen", "Use an event: when a player does something, react.", "event", [
        Step("Open a mod you made (Home page).", _studio_project, lambda w: w.home.btn_open),
        Step("On My Mod, press Add and pick Event. Choose a trigger, add an action like Send a chat message, "
             "and save.", lambda w: bool(_elements(w, "event")), _nav("btn_add")),
        Step("Press Play on the Test page and do the thing that triggers it.", _game_running, lambda w: w.btn_play),
    ]),
    Quest("quick_start", "Use a quick-start set", "Add a whole gem set (ore, block, recipes) in one click.", "ore", [
        Step("Open a mod you made (Home page).", _studio_project, lambda w: w.home.btn_open),
        Step("On My Mod, press Add and pick 'A new gem and its ore' under Quick start.",
             lambda w: bool(_elements(w, "ore")), _nav("btn_add")),
        Step("Press Play, then Try in game on the ore generation to place a vein next to you.", _flag("gave"),
             lambda w: w.btn_play),
    ]),
    Quest("share", "Share your mod", "Turn your mod into a file friends can use.", "rocket", [
        Step("Open a mod you made (Home page).", _studio_project, lambda w: w.home.btn_open),
        Step("Go to the Share page.", _page(4), _nav("nav_share")),
        Step("Press Make a release, tick the versions you want and start it.", _flag("released"),
             lambda w: w.share.btn_release if hasattr(w.share, "btn_release") else None),
    ]),
]
QUEST_BY_KEY = {q.key: q for q in QUESTS}


class Spotlight(QWidget):
    """A glowing ring that pulses around a widget, drawn over the window."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self._phase = 0.0
        self.target: QWidget | None = None
        self.anim = QPropertyAnimation(self, b"phase", self)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.setDuration(1100)
        self.anim.setLoopCount(-1)
        self.anim.setEasingCurve(QEasingCurve.InOutSine)
        self.hide()

    def get_phase(self) -> float:
        return self._phase

    def set_phase(self, value: float) -> None:
        self._phase = value
        self.update()

    phase = Property(float, get_phase, set_phase)

    def point_at(self, widget: QWidget | None, ms: int = 4200) -> None:
        self.target = widget
        if widget is None or not widget.isVisible():
            self.hide()
            return
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        self.anim.start()
        QTimer.singleShot(ms, self.stop)

    def stop(self) -> None:
        self.anim.stop()
        self.hide()

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self.target or not self.target.isVisible():
            return
        top_left = self.target.mapTo(self.parentWidget(), QPoint(0, 0))
        rect = QRectF(QRect(top_left, self.target.size()))
        grow = 4 + 8 * self._phase
        rect = rect.adjusted(-grow, -grow, grow, grow)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        color = QColor(theme.AMBER)
        color.setAlphaF(1.0 - 0.7 * self._phase)
        painter.setPen(QPen(color, 3))
        painter.drawRoundedRect(rect, 14, 14)


class QuestPanel(QFrame):
    """The floating card with the current step."""

    def __init__(self, window: "MainWindow"):
        super().__init__(window.centralWidget())
        self.window_ = window
        self.quest: Quest | None = None
        self.step = 0
        self.setObjectName("questPanel")
        self.setStyleSheet(
            f"QFrame#questPanel {{ background: {theme.SURFACE_2}; border: 1px solid {theme.alpha(theme.AMBER, 0.6)};"
            " border-radius: 16px; }")
        self.setFixedWidth(360)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)
        head = QHBoxLayout()
        self.badge = IconBadge("sparkle", theme.AMBER, 34)
        head.addWidget(self.badge)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        self.title = label("", "h3")
        self.counter = label("", "faint")
        titles.addWidget(self.title)
        titles.addWidget(self.counter)
        head.addLayout(titles, 1)
        head.addWidget(button("", self.close_quest, "ghost", "close", tip="Stop this tutorial"))
        layout.addLayout(head)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(8)
        layout.addWidget(self.progress)
        self.text = label("", wrap=True)
        layout.addWidget(self.text)
        row = QHBoxLayout()
        self.btn_show = button("Show me", self.show_me, "", "search")
        row.addWidget(self.btn_show)
        row.addStretch(1)
        row.addWidget(button("Skip step", self.skip, "ghost"))
        layout.addLayout(row)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setColor(QColor(0, 0, 0, 150))
        shadow.setBlurRadius(30)
        shadow.setOffset(0, 8)
        self.setGraphicsEffect(shadow)
        self.spotlight = Spotlight(window.centralWidget())
        self.timer = QTimer(self)
        self.timer.setInterval(700)
        self.timer.timeout.connect(self.check)
        self.hide()

    # -------------------------------------------------------------- flow
    def start(self, key: str) -> None:
        self.quest = QUEST_BY_KEY[key]
        settings = self.window_.settings
        self.step = 0
        settings.tutorial_progress[key] = 0
        settings.save()
        self.window_.tutorial_flags.clear()
        self._show_step()
        self.place()
        self.show()
        self.raise_()
        self.timer.start()
        self.check()

    def _show_step(self) -> None:
        assert self.quest
        step = self.quest.steps[self.step]
        self.title.setText(self.quest.title)
        self.counter.setText(f"Step {self.step + 1} of {len(self.quest.steps)}")
        self.progress.setMaximum(len(self.quest.steps))
        self.progress.setValue(self.step)
        self.text.setText(step.text)
        self.btn_show.setVisible(step.target is not None)
        self.adjustSize()
        self.place()

    def check(self) -> None:
        if not self.quest:
            return
        advanced = False
        while self.step < len(self.quest.steps) and self._safe(self.quest.steps[self.step].done):
            self.step += 1
            advanced = True
        if self.step >= len(self.quest.steps):
            self.finish()
            return
        if advanced:
            self.window_.settings.tutorial_progress[self.quest.key] = self.step
            self.window_.settings.save()
            self.spotlight.stop()
            self._show_step()
            self.window_.toast("Nice! Step done.", "success", 1800)

    def _safe(self, check: Check) -> bool:
        try:
            return bool(check(self.window_))
        except Exception:  # noqa: BLE001 - a check must never break the app
            return False

    def skip(self) -> None:
        if not self.quest:
            return
        self.step += 1
        if self.step >= len(self.quest.steps):
            self.finish()
        else:
            self._show_step()

    def show_me(self) -> None:
        if not self.quest:
            return
        target = self.quest.steps[self.step].target
        widget = None
        try:
            widget = target(self.window_) if target else None
        except Exception:  # noqa: BLE001
            widget = None
        self.spotlight.point_at(widget)

    def finish(self) -> None:
        quest = self.quest
        self.close_quest()
        if quest:
            settings = self.window_.settings
            if quest.key not in settings.tutorials_done:
                settings.tutorials_done.append(quest.key)
            settings.tutorial_progress.pop(quest.key, None)
            settings.save()
            self.window_.toast(f"Tutorial finished: {quest.title}. Well done!", "success", 4200)
            self.window_.refresh_tutorials()

    def close_quest(self) -> None:
        self.timer.stop()
        self.spotlight.stop()
        self.quest = None
        self.hide()

    def place(self) -> None:
        parent = self.parentWidget()
        self.adjustSize()
        self.move(96, parent.height() - self.height() - 22)
