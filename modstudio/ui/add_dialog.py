"""'What do you want to add?': a gallery of the kinds of content, with a sentence about each."""

from __future__ import annotations

from PySide6.QtWidgets import QDialog, QFrame, QGridLayout, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from modstudio.ui import theme, widgets
from modstudio.ui.pages import KINDS
from modstudio.ui.widgets import ActionCard, label

GROUPS = [
    ("The basics", ("item", "block", "recipe", "sound")),
    ("The world", ("ore", "mob", "biome", "dimension", "structure")),
    ("Rewards and goals", ("loot", "advancement")),
    ("Behaviour", ("event", "screen", "config")),
    ("Advanced (needs some Java)", ("packet", "mixin", "block_entity")),
]


class AddDialog(QDialog):
    def __init__(self, unsupported: dict[str, str], parent: QWidget | None = None, show_starters: bool = True):
        """``unsupported``: kind -> why it cannot be added to this project.

        ``choice`` is a kind ("item"…) or "starter:<key>" for a starter template.
        """
        super().__init__(parent)
        self.setWindowTitle("Add to your mod")
        self.setMinimumWidth(800)
        self.choice: str | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(12)
        layout.addWidget(label("What do you want to add?", "h1"))
        layout.addWidget(label("Pick one. You can change everything later.", "muted"))
        outer = layout
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 10, 0)
        layout.setSpacing(12)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(body)
        scroll.setMinimumHeight(520)
        outer.addWidget(scroll, 1)
        delay = 0
        if show_starters:
            from modstudio.core.starters import STARTERS

            layout.addSpacing(4)
            layout.addWidget(label("Quick start: a whole set in one click", "h3"))
            grid = QGridLayout()
            grid.setSpacing(10)
            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(1, 1)
            colors = [theme.PINK, theme.BLUE, theme.AMBER, theme.ACCENT, theme.PURPLE, theme.ACCENT_2]
            for i, starter in enumerate(STARTERS.values()):
                card = ActionCard(starter.icon, starter.title, starter.text, colors[i % len(colors)], compact=True)
                card.clicked.connect(lambda k=starter.key: self._pick(f"starter:{k}"))
                card.setMinimumWidth(330)
                grid.addWidget(card, i // 2, i % 2)
                widgets.fade_in(card, delay=delay)
                delay += 35
            layout.addLayout(grid)
        for title, kinds in GROUPS:
            layout.addSpacing(4)
            layout.addWidget(label(title, "h3"))
            grid = QGridLayout()
            grid.setSpacing(10)
            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(1, 1)
            for i, kind in enumerate(kinds):
                icon_name, name, text = KINDS[kind]
                reason = unsupported.get(kind)
                card = ActionCard(icon_name, name, reason or text, theme.KIND_COLORS[kind], compact=True)
                if reason:
                    card.set_unavailable(reason)
                else:
                    card.clicked.connect(lambda k=kind: self._pick(k))
                card.setMinimumWidth(330)
                grid.addWidget(card, i // 2, i % 2)
                widgets.fade_in(card, delay=delay)
                delay += 35
            layout.addLayout(grid)
        layout.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(widgets.button("Cancel", self.reject, "ghost"))
        outer.addLayout(row)
        self.resize(820, 720)

    def _pick(self, kind: str) -> None:
        self.choice = kind
        self.accept()
