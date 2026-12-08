"""The studio's main pages: Home, My Mod (content), Test (play) and Share."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLineEdit, QListView, QListWidget,
    QListWidgetItem, QScrollArea, QSizePolicy, QSplitter, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget,
)

from modstudio.core.elements import CREATIVE_TABS
from modstudio.core.versions import LOADER_LABELS
from modstudio.ui import icons, theme, widgets
from modstudio.ui.console_tabs import ConsoleTabs
from modstudio.ui.widgets import ActionCard, Card, Chip, IconBadge, StatusPill, button, label

# Content kinds: icon, friendly name, one plain sentence (shown in the Add gallery and on cards).
KINDS = {
    "item": ("item", "Item", "Something you can hold: a gem, a food, a tool part."),
    "block": ("block", "Block", "Something you can place in the world, like a new ore or brick."),
    "recipe": ("recipe", "Recipe", "How to craft, smelt or cut something."),
    "sound": ("sound", "Sound", "A sound effect your mod can play."),
    "ore": ("ore", "Ore in the world", "Makes one of your blocks appear underground, like iron ore."),
    "event": ("event", "Event", "When something happens (a block is broken, an item used), do something."),
    "screen": ("screen", "Screen", "A window with text and buttons, like a guide book page."),
    "config": ("sliders", "Settings page", "Options players can switch in the game, saved to a config file."),
    "packet": ("packet", "Packet", "Advanced: send your own data between the game and the server."),
    "mixin": ("mixin", "Mixin", "Advanced: run your code inside Minecraft's own code."),
    "block_entity": ("block", "Block entity", "Advanced: your own Java class that stores data in a placed block."),
    "mob": ("mob", "Mob", "Your own mob, built on a Minecraft one: name, strength, gear and drops."),
    "biome": ("leaf", "Biome", "A place with its own colours, weather and mobs, built on a Minecraft biome."),
    "dimension": ("portal", "Dimension", "A whole new world to travel to: floating islands, one huge cave..."),
    "structure": ("house", "Structure", "A build you made in the game, placed by events or found in the world."),
    "loot": ("chest", "Loot table", "Random rewards: what's in a chest, a gift, or what a mob drops."),
    "advancement": ("trophy", "Advancement", "A goal players unlock, like 'Find a ruby', with a toast."),
}
FILTERS = [
    ("all", "All", None),
    ("items", "Items", {"item"}),
    ("blocks", "Blocks", {"block"}),
    ("crafting", "Recipes", {"recipe"}),
    ("sounds", "Sounds", {"sound"}),
    ("world", "World & mobs", {"ore", "mob", "biome", "dimension", "structure"}),
    ("goals", "Loot & goals", {"loot", "advancement"}),
    ("logic", "Behaviour", {"event", "screen", "config", "packet", "mixin", "block_entity"}),
]
LOADER_COLORS = {"fabric": "#dbb582", "neoforge": "#f48a3c", "forge": "#7c8ff5", "quilt": "#b57cf5"}


def page_scroll(body: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setObjectName("page")
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    body.setObjectName("pageBody")
    area.setWidget(body)
    return area


def project_chips(project, java: int) -> list[Chip]:
    chips = [Chip(f"Minecraft {project.mc_version}", theme.ACCENT),
             Chip(LOADER_LABELS.get(project.loader, project.loader), LOADER_COLORS.get(project.loader, theme.PURPLE)),
             Chip(f"Java {java}", theme.AMBER)]
    if project.imported:
        chips.append(Chip("Imported", theme.ACCENT_2))
    return chips


# ==================================================================== Home
class HomePage(QWidget):
    new_project = Signal()
    open_project = Signal()
    import_project = Signal()
    restore_project = Signal()
    open_recent = Signal(str)
    start_tutorial = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(36, 30, 36, 30)
        layout.setSpacing(22)

        hero = QFrame()
        hero.setObjectName("hero")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(34, 30, 34, 30)
        words = QVBoxLayout()
        words.setSpacing(8)
        title = label("Make your own Minecraft mod", "h1")
        words.addWidget(title)
        sub = label("Add new items, blocks, recipes and more, then try them in the real game with one click. "
                    "No coding needed to start.", wrap=True)
        sub.setObjectName("heroSub")
        words.addWidget(sub)
        words.addSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.btn_new = button("Create a new mod", self.new_project.emit, "primary", "plus")
        self.btn_new.setObjectName("primary")
        self.btn_new.setProperty("class", "big")
        self.btn_new.setMinimumHeight(44)
        self.btn_import = button("Import a mod", self.import_project.emit, "", "import",
                                 tip="Bring in a mod you already made (Fabric, NeoForge, Forge or Quilt)")
        self.btn_import.setMinimumHeight(44)
        self.btn_open = button("Open", self.open_project.emit, "", "folder", tip="Open a Mod Studio project folder")
        self.btn_open.setMinimumHeight(44)
        self.btn_restore = button("From GitHub", self.restore_project.emit, "ghost", "",
                                  tip="Get a mod back from a GitHub backup")
        self.btn_restore.setMinimumHeight(44)
        for b in (self.btn_new, self.btn_import, self.btn_open, self.btn_restore):
            row.addWidget(b)
        row.addStretch(1)
        words.addLayout(row)
        hero_layout.addLayout(words, 1)
        art = widgets.QLabel()
        art.setPixmap(widgets.logo_pixmap(132))
        hero_layout.addWidget(art, 0, Qt.AlignVCenter)
        layout.addWidget(hero)

        layout.addWidget(label("How it works", "h2"))
        steps = QHBoxLayout()
        steps.setSpacing(14)
        for i, (icon_name, color, head, text) in enumerate((
            ("plus", theme.ACCENT, "1. Create", "Give your mod a name and pick a Minecraft version."),
            ("cube", theme.BLUE, "2. Add things", "Make items, blocks, recipes and sounds with simple forms."),
            ("play", theme.PINK, "3. Play", "Press Play: Minecraft starts with your mod inside."),
            ("rocket", theme.PURPLE, "4. Share", "Get a .jar file friends can drop into their mods folder."),
        )):
            card = ActionCard(icon_name, head, text, color)
            card.clickable = False
            card.setCursor(Qt.ArrowCursor)
            steps.addWidget(card)
            widgets.fade_in(card, delay=60 * i)
        layout.addLayout(steps)

        layout.addWidget(label("Learn step by step", "h2"))
        layout.addWidget(label("Short tutorials that tick themselves off as you go. A glowing ring shows "
                               "you where to click.", "muted"))
        self.tutorial_grid = QGridLayout()
        self.tutorial_grid.setSpacing(14)
        self.tutorial_cards: dict[str, ActionCard] = {}
        from modstudio.ui.tutorials import QUESTS

        quest_colors = [theme.BLUE, theme.KIND_COLORS["recipe"], theme.KIND_COLORS["event"], theme.ACCENT,
                        theme.PURPLE]
        for i, quest in enumerate(QUESTS):
            card = ActionCard(quest.icon, quest.title, quest.blurb, quest_colors[i % len(quest_colors)],
                              compact=True)
            card.clicked.connect(lambda k=quest.key: self.start_tutorial.emit(k))
            self.tutorial_grid.addWidget(card, i // 3, i % 3)
            self.tutorial_cards[quest.key] = card
        for column in range(3):
            self.tutorial_grid.setColumnStretch(column, 1)
        layout.addLayout(self.tutorial_grid)

        recent_head = QHBoxLayout()
        recent_head.addWidget(label("Your mods", "h2"))
        recent_head.addStretch(1)
        layout.addLayout(recent_head)
        self.recent_box = QWidget()
        self.recent_grid = QGridLayout(self.recent_box)
        self.recent_grid.setContentsMargins(0, 0, 0, 0)
        self.recent_grid.setSpacing(14)
        for column in range(3):
            self.recent_grid.setColumnStretch(column, 1)
        layout.addWidget(self.recent_box)
        self.empty_recent = label("Mods you create or open will show up here.", "muted")
        layout.addWidget(self.empty_recent)
        layout.addStretch(1)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page_scroll(body))

    def set_tutorials(self, done: list[str], progress: dict[str, int]) -> None:
        from modstudio.ui.tutorials import QUEST_BY_KEY

        for key, card in self.tutorial_cards.items():
            quest = QUEST_BY_KEY[key]
            if key in done:
                card.set_note("Done ✓")
            elif progress.get(key):
                card.set_note(f"Step {progress[key] + 1} of {len(quest.steps)}")
            else:
                card.set_note(f"{len(quest.steps)} steps")

    def set_recent(self, entries: list[tuple[str, dict | None]]) -> None:
        """entries: (folder, modstudio.json contents or None when it is gone)."""
        while self.recent_grid.count():
            item = self.recent_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        shown = 0
        for path, data in entries:
            if not data:
                continue
            card = Card(clickable=True)
            card.set_accent(LOADER_COLORS.get(data.get("loader", ""), theme.ACCENT))
            box = QVBoxLayout(card)
            box.setContentsMargins(16, 14, 16, 14)
            box.setSpacing(8)
            top = QHBoxLayout()
            top.addWidget(IconBadge("cube", LOADER_COLORS.get(data.get("loader", ""), theme.ACCENT), 38))
            names = QVBoxLayout()
            names.setSpacing(0)
            names.addWidget(label(data.get("name", "?"), "h3"))
            where = label(path, "faint")
            where.setToolTip(path)
            names.addWidget(where)
            top.addLayout(names, 1)
            box.addLayout(top)
            chips = QHBoxLayout()
            chips.setSpacing(6)
            chips.addWidget(Chip(f"Minecraft {data.get('mc_version', '?')}", theme.ACCENT))
            loader = data.get("loader", "")
            chips.addWidget(Chip(LOADER_LABELS.get(loader, loader), LOADER_COLORS.get(loader, theme.PURPLE)))
            if data.get("imported"):
                chips.addWidget(Chip("Imported", theme.ACCENT_2))
            chips.addStretch(1)
            box.addLayout(chips)
            card.clicked.connect(lambda p=path: self.open_recent.emit(p))
            card.setMinimumWidth(260)
            self.recent_grid.addWidget(card, shown // 3, shown % 3)
            widgets.fade_in(card, delay=50 * shown)
            shown += 1
        self.empty_recent.setVisible(shown == 0)


# =============================================================== My Mod
class ElementDelegate(QStyledItemDelegate):
    """Paints one piece of content as a small card: picture, name, kind."""

    SIZE = QSize(232, 76)

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return self.SIZE

    def paint(self, painter: QPainter, option, index) -> None:
        element = index.data(Qt.UserRole)
        thumb: QPixmap | None = index.data(Qt.UserRole + 1)
        if element is None:
            return
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(option.rect).adjusted(3, 3, -3, -3)
        hovered = bool(option.state & QStyle.State_MouseOver)
        selected = bool(option.state & QStyle.State_Selected)
        color = theme.KIND_COLORS.get(element.type, theme.ACCENT)
        bg = theme.SURFACE_2 if hovered or selected else theme.SURFACE
        border = color if selected else (theme.mix(theme.BORDER, color, 0.45) if hovered else theme.BORDER)
        path = QPainterPath()
        path.addRoundedRect(rect, 14, 14)
        painter.fillPath(path, QColor(bg))
        painter.setPen(QPen(QColor(border), 1.6 if selected else 1))
        painter.drawPath(path)
        # picture
        pic = QRectF(rect.left() + 12, rect.top() + (rect.height() - 46) / 2, 46, 46)
        tile = QPainterPath()
        tile.addRoundedRect(pic, 12, 12)
        tint = QColor(color)
        tint.setAlphaF(0.16)
        painter.fillPath(tile, tint)
        if thumb is not None and not thumb.isNull():
            painter.drawPixmap(QRect(int(pic.left()) + 7, int(pic.top()) + 7, 32, 32), thumb)
        else:
            kind_icon = KINDS.get(element.type, ("cube",))[0]
            painter.drawPixmap(QRect(int(pic.left()) + 11, int(pic.top()) + 11, 24, 24),
                               icons.pixmap(kind_icon, color, 24))
        # words
        text_left = pic.right() + 12
        name = element.display_name if element.type in ("item", "block", "sound") else (
            element.display_name or element.name)
        font = QFont(option.font)
        font.setPointSizeF(10)
        font.setWeight(QFont.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor(theme.TEXT))
        metrics = painter.fontMetrics()
        width = int(rect.right() - text_left - 10)
        painter.drawText(QRect(int(text_left), int(rect.top()) + 15, width, 20), Qt.AlignLeft | Qt.AlignVCenter,
                         metrics.elidedText(name, Qt.ElideRight, width))
        font.setPointSizeF(8.5)
        font.setWeight(QFont.Medium)
        painter.setFont(font)
        painter.setPen(QColor(theme.mix(color, theme.TEXT, 0.2)))
        kind = KINDS.get(element.type, ("", element.type))[1]
        if getattr(element, "is_code", False):
            kind += " · made in code"
        painter.drawText(QRect(int(text_left), int(rect.top()) + 37, width, 18), Qt.AlignLeft | Qt.AlignVCenter,
                         kind)
        painter.restore()


class ContentPage(QWidget):
    """Everything in the mod, as a grid of cards, with Add / Edit / Try in game."""

    add_clicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 28, 36, 24)
        layout.setSpacing(16)

        head = QHBoxLayout()
        head.setSpacing(16)
        self.badge = IconBadge("cube", theme.ACCENT, 56)
        head.addWidget(self.badge)
        names = QVBoxLayout()
        names.setSpacing(6)
        self.title = label("My mod", "h1")
        names.addWidget(self.title)
        self.chips_row = QHBoxLayout()
        self.chips_row.setSpacing(6)
        names.addLayout(self.chips_row)
        head.addLayout(names, 1)
        self.btn_add = button("Add", self.add_clicked.emit, "primary", "plus", tip="Add an item, block, recipe…")
        self.btn_add.setMinimumHeight(42)
        self.btn_add.setMinimumWidth(120)
        self.btn_more = button("", None, "ghost", "gear", tip="More project actions")
        self.btn_more.setFixedSize(42, 42)
        head.addWidget(self.btn_more, 0, Qt.AlignTop)
        head.addWidget(self.btn_add, 0, Qt.AlignTop)
        layout.addLayout(head)

        self.banner = QFrame()
        self.banner.setObjectName("banner")
        banner_layout = QHBoxLayout(self.banner)
        banner_layout.setContentsMargins(16, 12, 16, 12)
        self.banner_icon = IconBadge("sparkle", theme.ACCENT, 34)
        banner_layout.addWidget(self.banner_icon)
        self.banner_text = label("", wrap=True)
        banner_layout.addWidget(self.banner_text, 1)
        self.banner_button = button("", None, "primary")
        banner_layout.addWidget(self.banner_button)
        self._banner_action = None
        self.banner_button.clicked.connect(lambda: self._banner_action and self._banner_action())
        layout.addWidget(self.banner)

        tools = QHBoxLayout()
        tools.setSpacing(8)
        self.filters = QButtonGroup(self)
        self.filters.setExclusive(True)
        for i, (key, text, _kinds) in enumerate(FILTERS):
            chip = button(text, None, "chip")
            chip.setCheckable(True)
            chip.setChecked(i == 0)
            chip.setProperty("filter", key)
            self.filters.addButton(chip, i)
            tools.addWidget(chip)
        self.filters.idClicked.connect(lambda _i: self.apply_filter())
        tools.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search…")
        self.search.addAction(icons.icon("search", theme.FAINT, 16), QLineEdit.LeadingPosition)
        self.search.setFixedWidth(220)
        self.search.textChanged.connect(lambda _t: self.apply_filter())
        tools.addWidget(self.search)
        layout.addLayout(tools)

        self.elements_list = QListWidget()
        self.elements_list.setViewMode(QListView.IconMode)
        self.elements_list.setResizeMode(QListView.Adjust)
        self.elements_list.setMovement(QListView.Static)
        self.elements_list.setUniformItemSizes(True)
        self.elements_list.setSpacing(6)
        self.elements_list.setWrapping(True)
        self.elements_list.setMouseTracking(True)
        self.elements_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.elements_list.setItemDelegate(ElementDelegate(self.elements_list))
        self.elements_list.setStyleSheet("QListWidget { background: transparent; border: none; padding: 0; }"
                                         "QListWidget::item { background: transparent; }")
        self.elements_list.setContextMenuPolicy(Qt.CustomContextMenu)
        layout.addWidget(self.elements_list, 1)

        self.empty = Card()
        empty_layout = QVBoxLayout(self.empty)
        empty_layout.setContentsMargins(30, 34, 30, 34)
        empty_layout.setSpacing(10)
        empty_layout.addStretch(1)
        empty_layout.addWidget(IconBadge("sparkle", theme.ACCENT, 64), 0, Qt.AlignHCenter)
        self.empty_title = label("Your mod is empty", "h2")
        self.empty_title.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(self.empty_title)
        self.empty_text = label("Click Add to make your first item. A ruby is a good start!", "muted", wrap=True)
        self.empty_text.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(self.empty_text)
        self.empty_button = button("Add your first item", None, "primary", "plus")
        empty_layout.addSpacing(6)
        empty_layout.addWidget(self.empty_button, 0, Qt.AlignHCenter)
        empty_layout.addStretch(1)
        layout.addWidget(self.empty, 1)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.selection_label = label("Select something to edit it.", "muted")
        actions.addWidget(self.selection_label, 1)
        self.btn_give = button("Try in game", None, "", "play", tip="Gives it to every player on the running "
                               "test server (recipes are unlocked, sounds played, ores placed near you).")
        self.btn_view_3d = button("3D view", None, "", "cube", tip="Spin it around in 3D before you play")
        self.btn_edit_element = button("Edit", None, "", "edit")
        self.btn_delete_element = button("Delete", None, "danger", "trash", icon_color=theme.RED)
        for b in (self.btn_view_3d, self.btn_give, self.btn_edit_element, self.btn_delete_element):
            actions.addWidget(b)
        layout.addLayout(actions)

    # ------------------------------------------------------------ project
    def set_project(self, project, java: int) -> None:
        self.title.setText(project.name)
        while self.chips_row.count():
            item = self.chips_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for chip in project_chips(project, java):
            self.chips_row.addWidget(chip)
        self.chips_row.addStretch(1)
        color = LOADER_COLORS.get(project.loader, theme.ACCENT)
        self.badge.setPixmap(icons.pixmap("cube", color, 28))
        self.badge.setStyleSheet(f"background: {theme.alpha(color, 0.16)}; border-radius: 18px;")

    def set_banner(self, text: str, button_text: str = "", action=None, icon_name: str = "sparkle",
                   color: str = theme.ACCENT) -> None:
        self.banner.setVisible(bool(text))
        self.banner_text.setText(text)
        self.banner_button.setVisible(bool(button_text))
        self.banner_button.setText(button_text)
        self._banner_action = action
        self.banner_icon.setPixmap(icons.pixmap(icon_name, color, 17))
        self.banner_icon.setStyleSheet(f"background: {theme.alpha(color, 0.16)}; border-radius: 11px;")

    def set_elements(self, elements, thumbs: dict[str, QPixmap], select: str | None = None,
                     imported: bool = False) -> None:
        self.elements_list.clear()
        for element in elements:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, element)
            item.setData(Qt.UserRole + 1, thumbs.get(element.name))
            tip = f"{KINDS.get(element.type, ('', element.type))[1]}: {element.name}"
            if getattr(element, "is_code", False):
                tip = (f"{KINDS.get(element.type, ('', element.type))[1]}: {element.full_id}, made in your own code."
                       "\nDouble-click to put it in a creative tab or open its files.")
            elif getattr(element, "full_id", None):
                tip = f"{KINDS.get(element.type, ('', element.type))[1]}: {element.full_id}"
            elif element.type in ("item", "block"):
                tip += f"\nCreative tab: {CREATIVE_TABS.get(element.creative_tab, element.creative_tab)}"
            item.setToolTip(tip)
            item.setSizeHint(ElementDelegate.SIZE)
            self.elements_list.addItem(item)
            if element.name == select:
                self.elements_list.setCurrentItem(item)
        empty = not elements
        self.elements_list.setVisible(not empty)
        self.empty.setVisible(empty)
        if imported:
            self.empty_title.setText("No items, blocks or recipes found yet")
            self.empty_text.setText("The studio looks for them in your mod's language, model and recipe files. "
                                    "Your code is on the Code page, where you can open and edit every file.")
            self.empty_button.setText("Open code")
            self.empty_button.setIcon(icons.icon("code", theme.PRIMARY_TEXT, 18))
        else:
            self.empty_title.setText("Your mod is empty")
            self.empty_text.setText("Click Add to make your first item. A ruby is a good start!")
            self.empty_button.setText("Add your first item")
            self.empty_button.setIcon(icons.icon("plus", theme.PRIMARY_TEXT, 18))
        present = {e.type for e in elements}
        for chip in self.filters.buttons():
            kinds = FILTERS[self.filters.id(chip)][2]
            chip.setVisible(not empty and (kinds is None or bool(kinds & present) or not imported))
        self.search.setVisible(not empty)
        self.apply_filter()
        if not empty:
            widgets.fade_in(self.elements_list, 220)

    def apply_filter(self) -> None:
        kinds = FILTERS[max(0, self.filters.checkedId())][2]
        text = self.search.text().strip().lower()
        for row in range(self.elements_list.count()):
            item = self.elements_list.item(row)
            element = item.data(Qt.UserRole)
            visible = (kinds is None or element.type in kinds) and (
                not text or text in element.name.lower() or text in (element.display_name or "").lower())
            item.setHidden(not visible)


# ================================================================== Test
class InstanceCard(Card):
    def __init__(self, icon_name: str, title: str, text: str, color: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.set_accent(color)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)
        top = QHBoxLayout()
        top.addWidget(IconBadge(icon_name, color, 36))
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addWidget(label(title, "h3"))
        self.status = StatusPill()
        words.addWidget(self.status)
        top.addLayout(words, 1)
        layout.addLayout(top)
        hint = label(text, "faint", wrap=True)
        layout.addWidget(hint)
        self.start = button("Start", None, "", "play")
        layout.addWidget(self.start)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)


class PlayPage(QWidget):
    """Run the game: big Play button, the four instances, quick tools, commands, output and save points."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(36, 28, 36, 20)
        outer.setSpacing(16)

        head = QHBoxLayout()
        head.setSpacing(14)
        words = QVBoxLayout()
        words.setSpacing(4)
        words.addWidget(label("Test your mod", "h1"))
        self.subtitle = label("Start Minecraft with your mod inside. The first start downloads Minecraft and takes "
                              "a few minutes; after that it is much faster.", "muted", wrap=True)
        words.addWidget(self.subtitle)
        head.addLayout(words, 1)
        self.btn_stop = button("Stop all", None, "danger", "stop", icon_color=theme.RED)
        self.btn_stop.setMinimumHeight(46)
        self.btn_pair = button("Test multiplayer", None, "", "users",
                               tip="Starts the server and two players who join it on their own")
        self.btn_pair.setMinimumHeight(46)
        self.btn_play = button("  Play", None, "primary", "play")
        self.btn_play.setMinimumHeight(46)
        self.btn_play.setMinimumWidth(130)
        self.btn_play.setToolTip("Starts a test server and one player that joins it")
        for b in (self.btn_stop, self.btn_pair, self.btn_play):
            head.addWidget(b, 0, Qt.AlignTop)
        outer.addLayout(head)

        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.card_build = InstanceCard("hammer", "Build", "Turns your mod into code Minecraft can load.", theme.AMBER)
        self.card_client1 = InstanceCard("play", "Player 1", "A Minecraft window for the first player.", theme.ACCENT)
        self.card_client2 = InstanceCard("users", "Player 2", "A second player, to test multiplayer.", theme.ACCENT_2)
        self.card_server = InstanceCard("terminal", "Server", "A local world both players join.", theme.PURPLE)
        self.card_build.start.setText("Build")
        self.card_build.start.setIcon(icons.icon("hammer", theme.TEXT, 18))
        self.cards = {"build": self.card_build, "client1": self.card_client1, "client2": self.card_client2,
                      "server": self.card_server}
        for card in self.cards.values():
            cards.addWidget(card)
        outer.addLayout(cards)

        tools = QHBoxLayout()
        tools.setSpacing(8)
        self.btn_reload = button("Reload textures && recipes", None, "", "refresh",
                                 tip="Rebuilds textures, models, recipes and loot, then reloads them in the running "
                                     "game (press F3+T in each game window for textures).")
        self.btn_swap = button("Apply code changes", None, "", "bolt",
                               tip="Sends changed Java code into the running game without restarting "
                                   "(works for changes inside methods).")
        self.btn_crash = button("Explain a crash", None, "", "help",
                                tip="Reads the game output and explains what went wrong in plain words")
        for b in (self.btn_reload, self.btn_swap, self.btn_crash):
            tools.addWidget(b)
        tools.addStretch(1)
        outer.addLayout(tools)

        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 6, 0)
        left_layout.setSpacing(8)
        command_row = QHBoxLayout()
        command_row.setSpacing(6)
        self.command_input = QLineEdit()
        self.command_input.setPlaceholderText("Type a server command, e.g.  give @a minecraft:diamond 64")
        self.command_input.addAction(icons.icon("terminal", theme.FAINT, 16), QLineEdit.LeadingPosition)
        command_row.addWidget(self.command_input, 1)
        self.quick_buttons: list = []
        left_layout.addLayout(command_row)
        self.quick_row = QHBoxLayout()
        self.quick_row.setSpacing(6)
        left_layout.addLayout(self.quick_row)
        self.consoles = ConsoleTabs()
        left_layout.addWidget(self.consoles, 1)
        split.addWidget(left)

        right = Card(flat=True)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(14, 14, 14, 14)
        right_layout.setSpacing(8)
        title_row = QHBoxLayout()
        title_row.addWidget(IconBadge("save", theme.PINK, 30))
        title_row.addWidget(label("Save points", "h3"), 1)
        right_layout.addLayout(title_row)
        right_layout.addWidget(label("Like a game save for your mod. Go back any time.", "faint", wrap=True))
        self.history = QListWidget()
        right_layout.addWidget(self.history, 1)
        self.btn_checkpoint = button("Save now", None, "", "save")
        self.btn_mark = button("Mark as working", None, "", "check",
                               tip="Remember this version as one that works, so you can always get back to it")
        self.btn_revert = button("Undo changes", None, "ghost", "back",
                                 tip="Throw away every change since the last save point")
        self.btn_revert_working = button("Back to working", None, "ghost", "refresh",
                                         tip="Go back to the last version you marked as working")
        grid = QGridLayout()
        grid.setSpacing(6)
        grid.addWidget(self.btn_checkpoint, 0, 0)
        grid.addWidget(self.btn_mark, 0, 1)
        grid.addWidget(self.btn_revert, 1, 0)
        grid.addWidget(self.btn_revert_working, 1, 1)
        right_layout.addLayout(grid)
        split.addWidget(right)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        split.setSizes([900, 300])
        outer.addWidget(split, 1)

    def add_quick(self, text: str, slot) -> None:
        chip = button(text, slot, "chip")
        self.quick_row.addWidget(chip)
        self.quick_buttons.append(chip)

    def finish_quick(self) -> None:
        self.quick_row.addStretch(1)


# ================================================================= Share
class SharePage(QWidget):
    release = Signal()
    open_releases = Signal()
    mods = Signal()
    ai = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(36, 28, 36, 28)
        layout.setSpacing(16)
        layout.addWidget(label("Share and extras", "h1"))
        layout.addWidget(label("Make the file you give to friends, test with other mods, and connect an AI helper.",
                               "muted", wrap=True))
        grid = QGridLayout()
        grid.setSpacing(14)
        self.card_release = ActionCard(
            "rocket", "Make a release",
            "Builds your mod as a .jar file, for this Minecraft version or several at once, and checks each one "
            "starts. Friends put the .jar in their mods folder.", theme.ACCENT)
        self.card_folder = ActionCard("folder", "Open releases folder", "Where your finished .jar files are saved.",
                                      theme.AMBER)
        self.card_mods = ActionCard(
            "puzzle", "Play with other mods",
            "Add mods from Modrinth or CurseForge to your test game, to check they work together.", theme.BLUE)
        self.card_ai = ActionCard(
            "sparkle", "Connect an AI helper",
            "Let Claude (or another AI app) look at your mod, add things and fix crashes for you.", theme.PURPLE)
        self.card_release.clicked.connect(self.release.emit)
        self.card_folder.clicked.connect(self.open_releases.emit)
        self.card_mods.clicked.connect(self.mods.emit)
        self.card_ai.clicked.connect(self.ai.emit)
        self.grid = grid
        self._cards = 0
        for card in (self.card_release, self.card_folder, self.card_mods, self.card_ai):
            self._place(card)
        layout.addLayout(grid)
        layout.addStretch(1)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page_scroll(body))

    def _place(self, card: ActionCard) -> None:
        self.grid.addWidget(card, self._cards // 2, self._cards % 2)
        self._cards += 1

    def add_card(self, icon_name: str, title: str, text: str, color: str, slot) -> ActionCard:
        card = ActionCard(icon_name, title, text, color)
        card.clicked.connect(slot)
        self._place(card)
        return card
