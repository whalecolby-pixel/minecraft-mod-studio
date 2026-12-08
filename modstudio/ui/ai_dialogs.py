"""Explain Crash dialog and the Connect AI (MCP server) dialog."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)

from modstudio.core import ai_explain, crash
from modstudio.core.settings import Settings
from modstudio.core.versions import LOADER_LABELS
from modstudio.core.workspace import Workspace
from modstudio.ui.background import run_in_background
from modstudio.ui.widgets import button, label


class _FindingCard(QFrame):
    def __init__(self, finding: crash.Finding, on_action, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)
        layout.addWidget(label(finding.title, "h3", wrap=True))
        layout.addWidget(label(finding.advice, "", wrap=True))
        if finding.evidence:
            layout.addWidget(label(finding.evidence, "faint", wrap=True, selectable=True))
        if finding.actions and on_action:
            row = QHBoxLayout()
            for text, action in finding.actions:
                row.addWidget(button(text, lambda _c=False, a=action: on_action(a), "primary" if not row.count()
                                     else ""))
            row.addStretch(1)
            layout.addLayout(row)


class CrashDialog(QDialog):
    def __init__(self, workspace: Workspace, settings: Settings, console_text: dict[str, str],
                 instance: str = "client1", parent: QWidget | None = None, on_action=None):
        super().__init__(parent)
        self.workspace = workspace
        self.settings = settings
        self.console_text = console_text
        self.on_action = on_action
        self.report: crash.CrashReport | None = None
        self.setWindowTitle("Explain a crash")
        self.resize(900, 700)

        self.instance = QComboBox()
        for key, text in (("client1", "Player 1"), ("client2", "Player 2"), ("server", "Server"), ("build", "Build")):
            self.instance.addItem(text, key)
        self.instance.setCurrentIndex(max(0, self.instance.findData(instance)))
        self.instance.currentIndexChanged.connect(lambda _i: self.load())
        self.source = label("", "faint", wrap=True)
        self.cards = QVBoxLayout()
        self.cards.setSpacing(10)
        cards_host = QWidget()
        host_layout = QVBoxLayout(cards_host)
        host_layout.setContentsMargins(0, 0, 6, 0)
        host_layout.addLayout(self.cards)
        host_layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(cards_host)
        self.claude = QPlainTextEdit(readOnly=True)
        self.claude.setPlaceholderText("Ask Claude for a plain-words explanation (needs an Anthropic API key in "
                                       "Settings).")
        self.claude.setMaximumHeight(150)
        self.excerpt = QPlainTextEdit(readOnly=True)
        self.ask = QPushButton("Ask Claude")
        self.ask.clicked.connect(self.ask_claude)
        copy = QPushButton("Copy report")
        copy.clicked.connect(self.copy)
        self.show_log = QPushButton("Show the log")
        self.show_log.setCheckable(True)
        self.show_log.toggled.connect(self.excerpt.setVisible)
        self.excerpt.setVisible(False)

        top = QHBoxLayout()
        top.addWidget(label("What crashed:", ""))
        top.addWidget(self.instance)
        top.addWidget(self.source, 1)
        buttons = QHBoxLayout()
        buttons.addWidget(self.ask)
        buttons.addWidget(copy)
        buttons.addWidget(self.show_log)
        buttons.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        buttons.addWidget(close)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        layout.addWidget(label("What went wrong", "h2"))
        layout.addLayout(top)
        layout.addWidget(scroll, 3)
        layout.addWidget(label("Claude's explanation", "h3"))
        layout.addWidget(self.claude)
        layout.addWidget(self.excerpt, 3)
        layout.addLayout(buttons)
        self.load()

    def _act(self, action: str) -> None:
        if self.on_action:
            self.accept()
            self.on_action(action)

    def load(self) -> None:
        key = self.instance.currentData()
        self.report = crash.load_crash(self.workspace.root, key, self.console_text.get(key, ""))
        while self.cards.count():
            widget = self.cards.takeAt(0).widget()
            if widget:
                widget.deleteLater()
        self.claude.clear()
        if not self.report:
            self.source.setText("")
            self.cards.addWidget(label("No crash or error found here. If something went wrong, pick what crashed "
                                       "above (Player 1, Server or Build).", "muted", wrap=True))
            self.excerpt.setPlainText("")
            self.ask.setEnabled(False)
            return
        try:
            elements = self.workspace.element_store.load_all()
        except Exception:  # noqa: BLE001 - a broken element file must not stop the explainer
            elements = []
        crash.locate(self.report, self.workspace.root, self.workspace.project.package, elements)
        self.ask.setEnabled(True)
        self.source.setText(f"From: {self.report.source}")
        for finding in self.report.findings:
            self.cards.addWidget(_FindingCard(finding, self._act if self.on_action else None))
        if not self.report.findings:
            self.cards.addWidget(label(self.report.summary, "muted", wrap=True))
        self.excerpt.setPlainText(crash.excerpt(self.report.text, 12000))

    def ask_claude(self) -> None:
        if not self.report:
            return
        p = self.workspace.project
        facts = (f"{LOADER_LABELS.get(p.loader, p.loader)} mod '{p.mod_id}' for Minecraft {p.mc_version}, "
                 f"made with Minecraft Mod Studio (items/blocks generated from JSON; custom code in protected regions).")
        text = crash.excerpt(self.report.text, 30000)
        findings = self.report.summary
        self.ask.setEnabled(False)
        self.claude.setPlainText("Asking Claude…")

        def done(answer: str) -> None:
            self.claude.setPlainText(answer)
            self.ask.setEnabled(True)

        def failed(exc: Exception) -> None:
            self.claude.setPlainText(str(exc))
            self.ask.setEnabled(True)

        key = self.settings.anthropic_api_key
        run_in_background(lambda: ai_explain.explain(text, facts, key, findings), done, failed)

    def copy(self) -> None:
        if self.report:
            QGuiApplication.clipboard().setText(
                f"{self.report.summary}\n\n{self.claude.toPlainText()}\n\n{crash.excerpt(self.report.text, 12000)}")


def mcp_config(project_root: Path) -> dict:
    """Claude Desktop / Claude Code MCP config for this project."""
    package_root = Path(__file__).resolve().parent.parent.parent
    python = sys.executable
    if python.lower().endswith("pythonw.exe"):  # run.bat starts the studio windowless; the server needs stdio
        python = python[:-len("pythonw.exe")] + "python.exe"
    return {"mcpServers": {"minecraft-mod-studio": {
        "command": python,
        "args": ["-m", "modstudio.mcp_server", "--project", str(project_root)],
        "cwd": str(package_root),
        "env": {"PYTHONPATH": str(package_root)},
    }}}


class ConnectAiDialog(QDialog):
    def __init__(self, workspace: Workspace, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Connect an AI assistant (MCP)")
        self.resize(760, 520)
        config = mcp_config(workspace.root)
        server = config["mcpServers"]["minecraft-mod-studio"]
        self.json_text = json.dumps(config, indent=2)
        args = " ".join(f'"{a}"' if " " in a else a for a in server["args"])
        self.cli_text = (f'claude mcp add minecraft-mod-studio --env PYTHONPATH="{server["env"]["PYTHONPATH"]}" '
                         f'-- "{server["command"]}" {args}')

        intro = QLabel(
            "The studio includes an MCP server, so Claude can read this project, add items and blocks, "
            "run builds, read the console logs, explain crashes and send server commands. It starts with this "
            "project open, and Claude can also list, open and create your other projects.<br><br>"
            "<b>Claude Desktop:</b> Settings → Developer → Edit Config, then merge this into "
            "<code>claude_desktop_config.json</code> and restart Claude Desktop.")
        intro.setWordWrap(True)
        json_box = QPlainTextEdit(self.json_text, readOnly=True)
        copy_json = QPushButton("Copy Desktop Config")
        copy_json.clicked.connect(lambda: self._copy(self.json_text))
        cli_label = QLabel("<b>Claude Code:</b> run this once in a terminal.")
        cli_box = QPlainTextEdit(self.cli_text, readOnly=True)
        cli_box.setMaximumHeight(80)
        copy_cli = QPushButton("Copy Command")
        copy_cli.clicked.connect(lambda: self._copy(self.cli_text))
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addWidget(copy_json)
        row.addWidget(copy_cli)
        row.addStretch(1)
        row.addWidget(close)
        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(json_box, 1)
        layout.addWidget(cli_label)
        layout.addWidget(cli_box)
        layout.addLayout(row)

    def _copy(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)
        QMessageBox.information(self, "Copied", "Copied to the clipboard.")
