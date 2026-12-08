"""The Code page: every file of the mod in a tree, opened in tabs with highlighting, find and save."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QDir, QRect, QSize, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontDatabase, QKeySequence, QPainter, QPixmap, QShortcut, QSyntaxHighlighter,
    QTextCharFormat, QTextCursor, QTextDocument, QTextFormat,
)
from PySide6.QtWidgets import (
    QFileDialog, QFileSystemModel, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QSplitter,
    QTabWidget, QTextEdit, QTreeView, QVBoxLayout, QWidget,
)

from modstudio.ui import icons, theme
from modstudio.ui.widgets import IconBadge, button, label

HIDDEN = {".git", ".gradle", "build", "run", "out", ".idea", ".vscode", ".modstudio", "releases", "bin"}
TEXT_SUFFIXES = {".java", ".kt", ".json", ".json5", ".mcmeta", ".gradle", ".kts", ".properties", ".toml", ".txt",
                 ".md", ".cfg", ".yml", ".yaml", ".xml", ".mixins", ".accesswidener", ".bbmodel", ".fsh", ".vsh",
                 ".glsl", ".lang", ".csv", ".nbt.txt", ".snbt", ".gitignore", ".bat", ".sh"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif"}
MAX_TEXT = 2_000_000

JAVA_KEYWORDS = (
    "abstract assert boolean break byte case catch char class const continue default do double else enum "
    "extends final finally float for goto if implements import instanceof int interface long native new "
    "package private protected public return short static strictfp super switch synchronized this throw "
    "throws transient try void volatile while var record sealed permits yield true false null fun val object "
    "when override companion data"
).split()


def is_text(path: Path) -> bool:
    return path.suffix.lower() in TEXT_SUFFIXES or path.name in ("gradlew", "LICENSE", ".gitignore")


class Highlighter(QSyntaxHighlighter):
    """Colours for Java/Kotlin, JSON, Gradle, TOML and properties files."""

    def __init__(self, document: QTextDocument, suffix: str):
        super().__init__(document)
        self.rules: list[tuple[re.Pattern, QTextCharFormat]] = []

        def fmt(color: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
            f = QTextCharFormat()
            f.setForeground(QColor(color))
            if bold:
                f.setFontWeight(QFont.Bold)
            f.setFontItalic(italic)
            return f

        self.comment = fmt(theme.FAINT, italic=True)
        string = fmt(theme.SYNTAX["string"])
        number = fmt(theme.SYNTAX["number"])
        keyword = fmt(theme.SYNTAX["keyword"], bold=True)
        if suffix in (".java", ".kt", ".gradle", ".kts"):
            self.rules.append((re.compile(r"\b(" + "|".join(JAVA_KEYWORDS) + r")\b"), keyword))
            self.rules.append((re.compile(r"@\w+"), fmt(theme.SYNTAX["annotation"])))
            self.rules.append((re.compile(r"\b[A-Z][A-Za-z0-9_]*\b"), fmt(theme.SYNTAX["type"])))
            self.rules.append((re.compile(r"\b\d+(\.\d+)?[fFdDlL]?\b"), number))
            self.rules.append((re.compile(r'"(\\.|[^"\\])*"|\'(\\.|[^\'\\])*\''), string))
            self.rules.append((re.compile(r"//.*$"), self.comment))
            self.block_comments = True
        elif suffix in (".json", ".json5", ".mcmeta", ".bbmodel"):
            self.rules.append((re.compile(r"\b(true|false|null)\b"), keyword))
            self.rules.append((re.compile(r"-?\b\d+(\.\d+)?\b"), number))
            self.rules.append((re.compile(r'"(\\.|[^"\\])*"'), string))
            self.rules.append((re.compile(r'"(\\.|[^"\\])*"(?=\s*:)'), fmt(theme.SYNTAX["type"])))
            self.block_comments = False
        else:
            self.rules.append((re.compile(r"^\s*\[.*\]"), keyword))
            self.rules.append((re.compile(r"^[\w.\-]+(?=\s*[=:])"), fmt(theme.SYNTAX["type"])))
            self.rules.append((re.compile(r'"(\\.|[^"\\])*"'), string))
            self.rules.append((re.compile(r"\b\d+(\.\d+)?\b"), number))
            self.rules.append((re.compile(r"^\s*[#!].*$"), self.comment))
            self.block_comments = False

    def highlightBlock(self, text: str) -> None:  # noqa: N802 - Qt naming
        for pattern, f in self.rules:
            for match in pattern.finditer(text):
                self.setFormat(match.start(), match.end() - match.start(), f)
        if not self.block_comments:
            return
        self.setCurrentBlockState(0)
        start = 0 if self.previousBlockState() == 1 else text.find("/*")
        while start >= 0:
            end = text.find("*/", start + (0 if self.previousBlockState() == 1 and start == 0 else 2))
            if end < 0:
                self.setCurrentBlockState(1)
                self.setFormat(start, len(text) - start, self.comment)
                break
            self.setFormat(start, end - start + 2, self.comment)
            start = text.find("/*", end + 2)


class _Gutter(QWidget):
    def __init__(self, editor: "CodeEditor"):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.editor.gutter_width(), 0)

    def paintEvent(self, event) -> None:  # noqa: N802
        self.editor.paint_gutter(event)


class CodeEditor(QPlainTextEdit):
    """A plain-text editor with line numbers, a current-line highlight and 4-space indentation."""

    def __init__(self, path: Path, parent: QWidget | None = None):
        super().__init__(parent)
        self.path = path
        font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        font.setPointSizeF(10.5)
        self.setFont(font)
        self.setObjectName("code")
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.gutter = _Gutter(self)
        self.blockCountChanged.connect(lambda _n: self.setViewportMargins(self.gutter_width(), 0, 0, 0))
        self.updateRequest.connect(self._update_gutter)
        self.cursorPositionChanged.connect(self._highlight_line)
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)
        text = path.read_text(encoding="utf-8", errors="replace")
        self.setPlainText(text)
        self.highlighter = Highlighter(self.document(), path.suffix.lower())
        self.document().setModified(False)
        self._highlight_line()

    def gutter_width(self) -> int:
        digits = max(3, len(str(self.blockCount())))
        return 18 + self.fontMetrics().horizontalAdvance("9") * digits

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        rect = self.contentsRect()
        self.gutter.setGeometry(QRect(rect.left(), rect.top(), self.gutter_width(), rect.height()))

    def _update_gutter(self, rect, dy: int) -> None:
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())

    def paint_gutter(self, event) -> None:
        painter = QPainter(self.gutter)
        painter.fillRect(event.rect(), QColor(theme.BG))
        block = self.firstVisibleBlock()
        number = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        current = self.textCursor().blockNumber()
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.setPen(QColor(theme.TEXT if number == current else theme.FAINT))
                painter.drawText(0, top, self.gutter.width() - 8, self.fontMetrics().height(), Qt.AlignRight,
                                 str(number + 1))
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            number += 1

    def _highlight_line(self) -> None:
        selection = QTextEdit.ExtraSelection()
        line_color = QColor(theme.ACCENT)
        line_color.setAlphaF(0.07)
        selection.format.setBackground(line_color)
        selection.format.setProperty(QTextFormat.FullWidthSelection, True)
        selection.cursor = self.textCursor()
        selection.cursor.clearSelection()
        self.setExtraSelections([selection])
        self.gutter.update()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Tab and not self.textCursor().hasSelection():
            self.insertPlainText("    ")
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            # Keep the indentation of the line above (one level more after "{").
            line = self.textCursor().block().text()
            indent = line[: len(line) - len(line.lstrip())]
            before = line[: self.textCursor().positionInBlock()].rstrip()
            if before.endswith(("{", "[", "(")):
                indent += "    "
            super().keyPressEvent(event)
            self.insertPlainText(indent)
            return
        super().keyPressEvent(event)

    def go_to_line(self, line: int) -> None:
        block = self.document().findBlockByNumber(max(0, line - 1))
        cursor = QTextCursor(block)
        cursor.select(QTextCursor.LineUnderCursor)
        self.setTextCursor(cursor)
        self.centerCursor()
        self.setFocus()

    def save(self) -> None:
        self.path.write_text(self.toPlainText(), encoding="utf-8")
        self.document().setModified(False)


class ImageView(QWidget):
    """A picture file, drawn big with sharp pixels, with Replace."""

    replaced = Signal(Path)

    def __init__(self, path: Path, parent: QWidget | None = None):
        super().__init__(parent)
        self.path = path
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        self.picture = QLabel()
        self.picture.setAlignment(Qt.AlignCenter)
        self.picture.setStyleSheet(f"background: {theme.SURFACE}; border-radius: 14px;")
        layout.addWidget(self.picture, 1)
        row = QHBoxLayout()
        self.info = label("", "muted")
        row.addWidget(self.info, 1)
        row.addWidget(button("Paint it…", self.paint, "primary", "edit"))
        row.addWidget(button("Replace picture…", self.replace, "", "import"))
        layout.addLayout(row)
        self.reload()

    def reload(self) -> None:
        pm = QPixmap(str(self.path))
        if pm.isNull():
            self.picture.setText("Cannot show this picture.")
            return
        scale = max(1, min(16, 384 // max(pm.width(), pm.height(), 1)))
        self.picture.setPixmap(pm.scaled(pm.width() * scale, pm.height() * scale, Qt.KeepAspectRatio,
                                         Qt.FastTransformation))
        self.info.setText(f"{pm.width()} × {pm.height()} pixels")

    def paint(self) -> None:
        from modstudio.ui.texture_painter import paint_file

        if paint_file(self.path, self):
            self.reload()
            self.replaced.emit(self.path)

    def replace(self) -> None:
        source, _ = QFileDialog.getOpenFileName(self, "Pick a picture", "", "PNG pictures (*.png)")
        if source:
            self.path.write_bytes(Path(source).read_bytes())
            self.reload()
            self.replaced.emit(self.path)


class _HideBuildFolders(QSortFilterProxyModel):
    """Hides build output and gives files icons by kind."""

    def filterAcceptsRow(self, row: int, parent) -> bool:  # noqa: N802
        index = self.sourceModel().index(row, 0, parent)
        return self.sourceModel().fileName(index) not in HIDDEN

    def data(self, index, role=Qt.DisplayRole):
        if role == Qt.DecorationRole and index.column() == 0:
            source = self.mapToSource(index)
            model = self.sourceModel()
            if model.isDir(source):
                return icons.icon("folder", theme.AMBER, 16)
            suffix = Path(model.fileName(source)).suffix.lower()
            if suffix in (".java", ".kt"):
                return icons.icon("code", theme.BLUE, 16)
            if suffix in IMAGE_SUFFIXES:
                return icons.icon("item", theme.PINK, 16)
            if suffix in (".json", ".mcmeta"):
                return icons.icon("recipe", theme.ACCENT, 16)
            if suffix in (".gradle", ".kts", ".properties", ".toml"):
                return icons.icon("gear", theme.MUTED, 16)
            return icons.icon("edit", theme.FAINT, 16)
        return super().data(index, role)


class CodePage(QWidget):
    """All the mod's files: a tree on the left, open files in tabs on the right."""

    saved = Signal(Path)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.root: Path | None = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(36, 28, 36, 24)
        outer.setSpacing(14)

        head = QHBoxLayout()
        head.setSpacing(16)
        head.addWidget(IconBadge("code", theme.BLUE, 56))
        names = QVBoxLayout()
        names.setSpacing(4)
        names.addWidget(label("Code and files", "h1"))
        self.subtitle = label("Every file of your mod. Double-click one to open it.", "muted", wrap=True)
        names.addWidget(self.subtitle)
        head.addLayout(names, 1)
        self.btn_save = button("Save", self.save_current, "primary", "save", tip="Save this file (Ctrl+S)")
        self.btn_save.setMinimumHeight(42)
        self.btn_save.setMinimumWidth(110)
        head.addWidget(self.btn_save, 0, Qt.AlignTop)
        outer.addLayout(head)

        self.banner = label("", "muted", wrap=True)
        self.banner.setObjectName("banner")
        self.banner.setContentsMargins(14, 10, 14, 10)
        outer.addWidget(self.banner)

        self.model = QFileSystemModel(self)
        self.model.setFilter(QDir.AllDirs | QDir.Files | QDir.NoDotAndDotDot | QDir.Hidden)
        self.proxy = _HideBuildFolders(self)
        self.proxy.setSourceModel(self.model)
        self.tree = QTreeView()
        self.tree.setModel(self.proxy)
        self.tree.setHeaderHidden(True)
        for column in (1, 2, 3):
            self.tree.hideColumn(column)
        self.tree.setAnimated(True)
        self.tree.setObjectName("fileTree")
        self.tree.doubleClicked.connect(self._open_index)
        self.tree.activated.connect(self._open_index)

        self.find = QLineEdit()
        self.find.setPlaceholderText("Find in this file (Ctrl+F), Enter for next")
        self.find.addAction(icons.icon("search", theme.FAINT, 16), QLineEdit.LeadingPosition)
        self.find.returnPressed.connect(self.find_next)
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.empty = label("Open a file from the list on the left.\nYour Java code is in src/main/java; "
                           "names, pictures and recipes are in src/main/resources.", "muted", wrap=True)
        self.empty.setAlignment(Qt.AlignCenter)
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)
        right_layout.addWidget(self.find)
        right_layout.addWidget(self.tabs, 1)
        right_layout.addWidget(self.empty, 1)

        split = QSplitter()
        split.addWidget(self.tree)
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        split.setSizes([300, 900])
        outer.addWidget(split, 1)

        QShortcut(QKeySequence.Save, self, activated=self.save_current)
        QShortcut(QKeySequence.Find, self, activated=lambda: (self.find.setFocus(), self.find.selectAll()))
        self._update_state()

    # ------------------------------------------------------------ project
    def set_project(self, root: Path | None, imported: bool) -> None:
        if root == self.root:
            return
        while self.tabs.count():
            self.tabs.removeTab(0)
        self.root = root
        if root is None:
            return
        self.model.setRootPath(str(root))
        self.tree.setRootIndex(self.proxy.mapFromSource(self.model.index(str(root))))
        if imported:
            self.banner.setText("This is your own code: changes are saved straight into your mod's files. "
                                "After saving, press Apply code changes on the Test page while the game runs, "
                                "or restart it.")
        else:
            self.banner.setText("Files here are made by the studio from what you add on My Mod. Your own code "
                                "is kept only between protected-region markers; anything else is rewritten "
                                "the next time the studio rebuilds the files.")
        self._update_state()

    def open_file(self, path: Path, line: int | None = None) -> None:
        path = Path(path)
        for i in range(self.tabs.count()):
            if Path(self.tabs.widget(i).path) == path:
                self.tabs.setCurrentIndex(i)
                if line and isinstance(self.tabs.widget(i), CodeEditor):
                    self.tabs.widget(i).go_to_line(line)
                return
        suffix = path.suffix.lower()
        if suffix in IMAGE_SUFFIXES:
            widget: QWidget = ImageView(path)
            widget.replaced.connect(self.saved.emit)
            icon_name = "item"
        elif is_text(path) or (path.stat().st_size < 200_000 and b"\0" not in path.read_bytes()[:4096]):
            if path.stat().st_size > MAX_TEXT:
                QMessageBox.information(self, "Too big", "This file is too big to open here.")
                return
            widget = CodeEditor(path)
            widget.document().modificationChanged.connect(lambda _m, w=widget: self._retitle(w))
            icon_name = "code"
        else:
            QMessageBox.information(self, "Cannot open", f"{path.name} is not a text or picture file.")
            return
        index = self.tabs.addTab(widget, icons.icon(icon_name, theme.MUTED, 16), path.name)
        self.tabs.setTabToolTip(index, str(path))
        self.tabs.setCurrentIndex(index)
        if line and isinstance(widget, CodeEditor):
            widget.go_to_line(line)
        self.tree.setCurrentIndex(self.proxy.mapFromSource(self.model.index(str(path))))
        self._update_state()

    def _open_index(self, index) -> None:
        path = Path(self.model.filePath(self.proxy.mapToSource(index)))
        if path.is_file():
            self.open_file(path)

    def _retitle(self, editor: CodeEditor) -> None:
        index = self.tabs.indexOf(editor)
        if index >= 0:
            modified = editor.document().isModified()
            self.tabs.setTabText(index, ("● " if modified else "") + editor.path.name)
        self._update_state()

    def _update_state(self) -> None:
        has = self.tabs.count() > 0
        self.tabs.setVisible(has)
        self.find.setVisible(has)
        self.empty.setVisible(not has)
        current = self.tabs.currentWidget()
        self.btn_save.setEnabled(isinstance(current, CodeEditor) and current.document().isModified())
        self.banner.setVisible(bool(self.banner.text()))

    # ------------------------------------------------------------ actions
    def save_current(self) -> None:
        editor = self.tabs.currentWidget()
        if isinstance(editor, CodeEditor) and editor.document().isModified():
            try:
                editor.save()
            except OSError as exc:
                QMessageBox.warning(self, "Cannot save", str(exc))
                return
            self.saved.emit(editor.path)
        self._update_state()

    def unsaved(self) -> list[CodeEditor]:
        return [w for i in range(self.tabs.count()) if isinstance(w := self.tabs.widget(i), CodeEditor)
                and w.document().isModified()]

    def save_all(self) -> None:
        for editor in self.unsaved():
            editor.save()
            self.saved.emit(editor.path)
        self._update_state()

    def close_tab(self, index: int) -> None:
        widget = self.tabs.widget(index)
        if isinstance(widget, CodeEditor) and widget.document().isModified():
            answer = QMessageBox.question(self, "Unsaved changes", f"Save the changes to {widget.path.name}?",
                                          QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if answer == QMessageBox.Cancel:
                return
            if answer == QMessageBox.Save:
                widget.save()
                self.saved.emit(widget.path)
        self.tabs.removeTab(index)
        widget.deleteLater()
        self._update_state()

    def refresh_open_files(self) -> None:
        """Reload open files that another program changed on disk (unless they have unsaved edits here)."""
        for i in range(self.tabs.count()):
            widget = self.tabs.widget(i)
            path = Path(getattr(widget, "path", "") or "")
            try:
                stamp = path.stat().st_mtime_ns
            except OSError:
                continue
            seen = getattr(widget, "_disk_mtime", None)
            widget._disk_mtime = stamp
            if seen is not None and seen != stamp:
                if isinstance(widget, CodeEditor):
                    if widget.document().isModified() or path.read_text(
                            encoding="utf-8", errors="replace") == widget.toPlainText():
                        continue
                self.reload_file(path)

    def reload_file(self, path: Path) -> None:
        """Show a file the studio just changed (if it is open and has no unsaved edits)."""
        for i in range(self.tabs.count()):
            widget = self.tabs.widget(i)
            if Path(widget.path) == Path(path):
                if isinstance(widget, CodeEditor) and not widget.document().isModified():
                    position = widget.textCursor().position()
                    widget.setPlainText(path.read_text(encoding="utf-8", errors="replace"))
                    widget.document().setModified(False)
                    cursor = widget.textCursor()
                    cursor.setPosition(min(position, len(widget.toPlainText())))
                    widget.setTextCursor(cursor)
                elif isinstance(widget, ImageView):
                    widget.reload()

    def find_next(self) -> None:
        editor = self.tabs.currentWidget()
        text = self.find.text()
        if not isinstance(editor, CodeEditor) or not text:
            return
        if not editor.find(text):
            cursor = editor.textCursor()
            cursor.movePosition(QTextCursor.Start)
            editor.setTextCursor(cursor)
            editor.find(text)
