"""'What do you want to add?': a gallery of the kinds of content, with a sentence about each."""

from __future__ import annotations

from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from modstudio.ui import theme, widgets
from modstudio.ui.pages import KINDS
from modstudio.ui.widgets import ActionCard, label

GROUPS = [
    ("The basics", ("item", "block", "recipe", "sound")),
    ("The world", ("ore",)),
    ("Behaviour", ("event", "screen")),
    ("Advanced (needs some Java)", ("packet", "mixin")),
]


class AddDialog(QDialog):
    def __init__(self, unsupported: dict[str, str], parent: QWidget | None = None):
        """``unsupported``: kind -> why it cannot be added to this project."""
        super().__init__(parent)
        self.setWindowTitle("Add to your mod")
        self.setMinimumWidth(760)
        self.choice: str | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(12)
        layout.addWidget(label("What do you want to add?", "h1"))
        layout.addWidget(label("Pick one. You can change everything later.", "muted"))
        delay = 0
        for title, kinds in GROUPS:
            layout.addSpacing(4)
            layout.addWidget(label(title, "h3"))
            grid = QGridLayout()
            grid.setSpacing(10)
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
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(widgets.button("Cancel", self.reject, "ghost"))
        layout.addLayout(row)

    def _pick(self, kind: str) -> None:
        self.choice = kind
        self.accept()
