"""Colours, fonts and the application style sheet.

A deep blue-violet dark theme with a bright green-to-cyan accent, and one colour per kind of
mod content so items, blocks, recipes and the rest are easy to tell apart at a glance.
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

from modstudio.core.paths import DATA_DIR

# ----------------------------------------------------------------- colours
# Values below are the dark theme with the "mint" accent; configure() switches them.
BG = "#11121b"          # window
RAIL = "#0b0c13"        # navigation rail
SURFACE = "#1a1c2b"     # cards
SURFACE_2 = "#22253a"   # inputs, hovered cards
SURFACE_3 = "#2b2f49"   # pressed / selected
BORDER = "#2e3250"
TEXT = "#eef0fa"
MUTED = "#9da3c4"
FAINT = "#6b7194"

ACCENT = "#2ee59d"      # green
ACCENT_2 = "#22c3ee"    # cyan
ACCENT_DARK = "#0f5f45"
PURPLE = "#8b7bff"
PINK = "#ff6fb1"
AMBER = "#ffbf47"
RED = "#ff5c7a"
BLUE = "#4f9dff"

# One colour (and a friendly name) per kind of content.
KIND_COLORS = {
    "item": "#ffbf47",
    "block": "#4f9dff",
    "recipe": "#ff9a5c",
    "sound": "#ff6fb1",
    "ore": "#2ee59d",
    "event": "#ffe066",
    "screen": "#8b7bff",
    "packet": "#22c3ee",
    "mixin": "#ff5c7a",
    "loot": "#c98a4b",
    "advancement": "#7be0c3",
    "config": "#b0c4de",
    "mob": "#7fd36b",
    "biome": "#8fd14f",
    "dimension": "#a66bff",
    "structure": "#d9a066",
    "block_entity": "#5fb3a8",
}

PALETTES = {
    "dark": dict(BG="#11121b", RAIL="#0b0c13", SURFACE="#1a1c2b", SURFACE_2="#22253a", SURFACE_3="#2b2f49",
                 BORDER="#2e3250", TEXT="#eef0fa", MUTED="#9da3c4", FAINT="#6b7194"),
    "light": dict(BG="#f3f4fa", RAIL="#e7e9f4", SURFACE="#ffffff", SURFACE_2="#eceef7", SURFACE_3="#dde1f0",
                  BORDER="#d3d7e8", TEXT="#1b1d2e", MUTED="#545a7d", FAINT="#878da9"),
}
# Accent pairs (gradient start, end) with a friendly name.
ACCENTS = {
    "mint": ("Mint", "#2ee59d", "#22c3ee"),
    "ocean": ("Ocean", "#4f9dff", "#22c3ee"),
    "grape": ("Grape", "#8b7bff", "#ff6fb1"),
    "sunset": ("Sunset", "#ff9a5c", "#ff5c7a"),
    "gold": ("Gold", "#ffbf47", "#ff9a5c"),
}
MODE = "dark"
ACCENT_INK = ACCENT        # accent used as text (darker in the light theme)
PRIMARY_TEXT = "#062016"   # text and icons on accent-coloured buttons
HERO_TEXT = "#ffffff"
SYNTAX = {"string": "#9ee6a8", "number": "#f7b267", "keyword": "#c39bff", "type": "#7cc8ff",
          "annotation": "#f48ab4", "code_text": "#dfe3f5"}

FONT_FAMILY = "Inter"
MONO_FAMILY = "JetBrains Mono"


def mix(a: str, b: str, t: float) -> str:
    """Blend two #rrggbb colours (t=0 -> a, t=1 -> b)."""
    ca, cb = QColor(a), QColor(b)
    r = round(ca.red() + (cb.red() - ca.red()) * t)
    g = round(ca.green() + (cb.green() - ca.green()) * t)
    bl = round(ca.blue() + (cb.blue() - ca.blue()) * t)
    return f"#{r:02x}{g:02x}{bl:02x}"


def ink(color: str) -> str:
    """A colour made readable as text on the current background."""
    return mix(color, "#000000", 0.42) if MODE == "light" else mix(color, "#ffffff", 0.15)


def alpha(color: str, a: float) -> str:
    c = QColor(color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {a:.2f})"


def configure(mode: str = "dark", accent: str = "mint") -> None:
    """Switch every colour of the app. Call before widgets are made (and then re-apply())."""
    global MODE, ACCENT, ACCENT_2, ACCENT_DARK, ACCENT_INK, PRIMARY_TEXT, HERO_TEXT
    mode = mode if mode in PALETTES else "dark"
    accent = accent if accent in ACCENTS else "mint"
    MODE = mode
    globals().update(PALETTES[mode])
    _name, ACCENT, ACCENT_2 = ACCENTS[accent]
    ACCENT_DARK = mix(ACCENT, "#000000", 0.6)
    PRIMARY_TEXT = mix(ACCENT, "#000000", 0.86)
    HERO_TEXT = "#ffffff"
    if mode == "light":
        ACCENT_INK = mix(ACCENT, "#000000", 0.38)
        SYNTAX.update(string="#1c7a3a", number="#b35c00", keyword="#7a3dd1", type="#1a63b8",
                      annotation="#b8306f", code_text="#1b1d2e")
    else:
        ACCENT_INK = ACCENT
        SYNTAX.update(string="#9ee6a8", number="#f7b267", keyword="#c39bff", type="#7cc8ff",
                      annotation="#f48ab4", code_text="#dfe3f5")


def load_fonts() -> None:
    fonts = DATA_DIR / "fonts"
    if fonts.is_dir():
        for path in sorted(fonts.glob("*.otf")):
            QFontDatabase.addApplicationFont(str(path))


def style_sheet() -> str:
    return f"""
* {{
    font-family: "{FONT_FAMILY}", "Segoe UI", "Helvetica Neue", Arial, sans-serif;
    font-size: 10pt;
    color: {TEXT};
    outline: none;
}}
QMainWindow, QDialog {{ background: {BG}; }}
QWidget#page, QScrollArea#page, QWidget#pageBody {{ background: {BG}; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QLabel {{ background: transparent; }}
QLabel#h1 {{ font-size: 22pt; font-weight: 700; }}
QLabel#h2 {{ font-size: 14pt; font-weight: 650; }}
QLabel#h3 {{ font-size: 11pt; font-weight: 600; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#faint {{ color: {FAINT}; font-size: 9pt; }}

QToolTip {{
    background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER};
    border-radius: 8px; padding: 6px 8px;
}}

/* --------------------------------------------------------------- buttons */
QPushButton, QToolButton {{
    background: {SURFACE_2};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 8px 16px;
    font-weight: 600;
}}
QPushButton:hover, QToolButton:hover {{ background: {SURFACE_3}; border-color: {mix(BORDER, ACCENT, 0.45)}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {mix(SURFACE_3, BG, 0.4)}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {FAINT}; background: {mix(SURFACE, BG, 0.5)}; border-color: {SURFACE_2}; }}
QPushButton#primary {{
    color: {PRIMARY_TEXT};
    border: none;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {ACCENT}, stop:1 {ACCENT_2});
}}
QPushButton#primary:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {mix(ACCENT, '#ffffff', 0.18)}, stop:1 {mix(ACCENT_2, '#ffffff', 0.18)});
}}
QPushButton#primary:pressed {{ background: {mix(ACCENT, BG, 0.25)}; }}
QPushButton#primary:disabled {{ background: {mix(ACCENT_DARK, BG, 0.4)}; color: {mix(ACCENT, BG, 0.5)}; }}
QPushButton#big {{ padding: 12px 22px; font-size: 11pt; border-radius: 12px; }}
QPushButton#danger {{ background: {alpha(RED, 0.14)}; border-color: {alpha(RED, 0.45)}; color: {mix(RED, '#ffffff', 0.25)}; }}
QPushButton#danger:hover {{ background: {alpha(RED, 0.25)}; }}
QPushButton#ghost {{ background: transparent; border-color: transparent; color: {MUTED}; }}
QPushButton#ghost:hover {{ background: {SURFACE_2}; color: {TEXT}; }}
QPushButton#link {{ background: transparent; border: none; color: {ACCENT_INK}; padding: 2px 4px; }}
QPushButton#link:hover {{ color: {mix(ACCENT_2, '#ffffff', 0.3)}; }}
QPushButton#chip {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px;
    padding: 4px 14px; font-weight: 600; color: {MUTED}; min-height: 18px;
}}
QPushButton#chip:hover {{ color: {TEXT}; border-color: {mix(BORDER, ACCENT, 0.5)}; }}
QPushButton#chip:checked {{ background: {alpha(ACCENT, 0.16)}; border-color: {ACCENT}; color: {ACCENT_INK}; }}
QPushButton::menu-indicator {{ width: 0px; image: none; }}

/* ---------------------------------------------------------------- inputs */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{
    background: {SURFACE_2};
    border: 1px solid {BORDER};
    border-radius: 9px;
    padding: 7px 10px;
    selection-background-color: {ACCENT_DARK};
    selection-color: {TEXT};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{
    border: 1px solid {ACCENT};
}}
QLineEdit:disabled, QComboBox:disabled {{ color: {FAINT}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url("{{arrow_down}}"); width: 12px; height: 12px; margin-right: 10px; }}
QComboBox QAbstractItemView {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 8px; padding: 4px;
    selection-background-color: {SURFACE_3};
}}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    width: 18px; border: none; background: transparent;
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url("{{arrow_up}}"); width: 10px; height: 10px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url("{{arrow_down}}"); width: 10px; height: 10px; }}
QCheckBox, QRadioButton {{ spacing: 9px; background: transparent; }}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 18px; height: 18px; border-radius: 6px; border: 1px solid {BORDER}; background: {SURFACE_2};
}}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {ACCENT}, stop:1 {ACCENT_2}); border-color: {ACCENT};
}}
QCheckBox::indicator:checked {{ image: url("{{check_mark}}"); }}

/* ---------------------------------------------------------- containers */
QFrame#card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 16px; }}
QFrame#cardFlat {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 14px; }}
QFrame#hero {{
    border: none; border-radius: 20px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {mix(PURPLE, RAIL if MODE == "dark" else "#3a2f7a", 0.35)},
        stop:0.55 {mix(ACCENT_2, RAIL if MODE == "dark" else "#123a55", 0.55)},
        stop:1 {mix(ACCENT, RAIL if MODE == "dark" else "#0d4a3a", 0.45)});
}}
QFrame#hero QLabel {{ color: {HERO_TEXT}; }}
QLabel#heroSub {{ color: {mix(HERO_TEXT, ACCENT_2, 0.12)}; font-size: 11pt; }}
QFrame#banner {{
    border-radius: 14px; border: 1px solid {alpha(ACCENT, 0.35)};
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {alpha(ACCENT, 0.14)}, stop:1 {alpha(ACCENT_2, 0.06)});
}}
QFrame#warn {{ border-radius: 12px; border: 1px solid {alpha(AMBER, 0.45)}; background: {alpha(AMBER, 0.10)}; }}
QFrame#divider {{ background: {BORDER}; max-height: 1px; min-height: 1px; border: none; }}
QGroupBox {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 14px;
    margin-top: 22px; padding: 14px 12px 10px 12px; font-weight: 600;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 14px; top: 2px; padding: 0 4px; color: {MUTED}; }}

QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 12px; background: {SURFACE}; top: -1px; }}
QTabBar::tab {{
    background: transparent; color: {MUTED}; padding: 8px 16px; margin-right: 4px;
    border-top-left-radius: 10px; border-top-right-radius: 10px; font-weight: 600;
}}
QTabBar::close-button {{ image: url("{{close_x}}"); subcontrol-position: right; margin-left: 4px; }}
QTabBar::close-button:hover {{ background: {SURFACE_3}; border-radius: 4px; }}
QTabBar::tab:hover {{ color: {TEXT}; background: {SURFACE}; }}
QTabBar::tab:selected {{ color: {TEXT}; background: {SURFACE}; border: 1px solid {BORDER}; border-bottom: none; }}

QListWidget, QTreeWidget, QTableWidget {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; padding: 4px;
}}
QListWidget::item, QTreeWidget::item {{ padding: 7px 8px; border-radius: 8px; }}
QListWidget::item:hover, QTreeWidget::item:hover {{ background: {SURFACE_2}; }}
QListWidget::item:selected, QTreeWidget::item:selected {{ background: {alpha(ACCENT, 0.18)}; color: {TEXT}; }}
QHeaderView::section {{ background: {SURFACE_2}; border: none; padding: 6px; color: {MUTED}; font-weight: 600; }}

QPlainTextEdit#console {{
    font-family: "{MONO_FAMILY}", "DejaVu Sans Mono", Consolas, Menlo, monospace; font-size: 9pt;
    background: {"#0a0b12" if MODE == "dark" else "#1b1d2e"}; border: 1px solid {BORDER}; border-radius: 12px;
    padding: 8px; color: #c9cee6;
}}

QPlainTextEdit#code {{
    font-family: "{MONO_FAMILY}", "DejaVu Sans Mono", Consolas, Menlo, monospace;
    background: {BG}; border: 1px solid {BORDER}; border-radius: 0px; padding: 0px; color: {SYNTAX["code_text"]};
    selection-background-color: {alpha(ACCENT_2, 0.30)};
}}
QTreeView#fileTree {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; padding: 6px; outline: none;
}}
QTreeView#fileTree::item {{ padding: 4px 4px; border-radius: 6px; }}
QTreeView#fileTree::item:hover {{ background: {SURFACE_2}; }}
QTreeView#fileTree::item:selected {{ background: {alpha(ACCENT, 0.18)}; color: {TEXT}; }}

QMenu {{ background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 8px 18px; border-radius: 7px; }}
QMenu::item:selected {{ background: {SURFACE_3}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 5px 8px; }}

QProgressBar {{
    background: {SURFACE_2}; border: none; border-radius: 6px; height: 12px; text-align: center; color: transparent;
}}
QProgressBar::chunk {{
    border-radius: 6px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 {ACCENT_2});
}}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {SURFACE_3}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {mix(SURFACE_3, ACCENT, 0.3)}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {SURFACE_3}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSplitter::handle {{ background: transparent; }}
QDialogButtonBox QPushButton {{ min-width: 90px; }}
QGraphicsView {{ background: #0e0f17; border: 1px solid {BORDER}; border-radius: 12px; }}
"""


def apply(app: QApplication) -> None:
    load_fonts()
    app.setStyle("Fusion")
    font = QFont(FONT_FAMILY, 10)
    font.setStyleStrategy(QFont.PreferAntialias)
    app.setFont(font)
    palette = QPalette()
    for role, color in (
        (QPalette.Window, BG), (QPalette.WindowText, TEXT), (QPalette.Base, SURFACE_2),
        (QPalette.AlternateBase, SURFACE), (QPalette.ToolTipBase, SURFACE_2), (QPalette.ToolTipText, TEXT),
        (QPalette.Text, TEXT), (QPalette.Button, SURFACE_2), (QPalette.ButtonText, TEXT),
        (QPalette.BrightText, RED), (QPalette.Highlight, ACCENT_DARK), (QPalette.HighlightedText, TEXT),
        (QPalette.Link, ACCENT_2), (QPalette.PlaceholderText, FAINT),
    ):
        palette.setColor(role, QColor(color))
    palette.setColor(QPalette.Disabled, QPalette.Text, QColor(FAINT))
    palette.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(FAINT))
    palette.setColor(QPalette.Disabled, QPalette.WindowText, QColor(FAINT))
    app.setPalette(palette)
    app.setStyleSheet(_with_arrows(style_sheet()))


def _with_arrows(sheet: str) -> str:
    """Style sheets can only show arrows from image files: draw two chevrons into the cache once."""
    from modstudio.core.paths import cache_dir
    from modstudio.ui import icons

    folder = cache_dir() / "ui"
    folder.mkdir(parents=True, exist_ok=True)
    paths = {}
    for key, name, angle, color, width in (("arrow_down", "next", 90, MUTED, 2.4),
                                           ("arrow_up", "next", -90, MUTED, 2.4),
                                           ("check_mark", "check", 0, "#0b0d17", 3.0),
                                           ("close_x", "close", 0, MUTED, 2.2)):
        path = folder / f"{key}-{color.lstrip('#')}.png"
        if not path.exists():
            from PySide6.QtGui import QTransform

            image = icons.pixmap(name, color, 24, width, 1.0).toImage().transformed(QTransform().rotate(angle))
            image.save(str(path))
        paths[key] = path.as_posix()
    for key, value in paths.items():
        sheet = sheet.replace("{" + key + "}", value)
    return sheet
