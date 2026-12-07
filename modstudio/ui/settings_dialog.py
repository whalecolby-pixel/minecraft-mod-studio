"""Settings: JDK paths per Java version (with detection), test usernames, ports, RCON."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from modstudio.core import java_installer, jdk
from modstudio.core.settings import Settings

JAVA_HINTS = {
    "8": "Only for imported mods on Minecraft 1.16.5 and older",
    "17": "Only for imported mods on Minecraft 1.17 to 1.20.4",
    "21": "Minecraft 1.20.1 to 1.21.x",
    "25": "Minecraft 26.1 and newer",
}


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(640)
        self.settings = settings
        self._jdk_edits: dict[str, QLineEdit] = {}
        self._jdk_status: dict[str, QLabel] = {}

        jdk_box = QGroupBox("Java")
        jdk_form = QFormLayout(jdk_box)
        intro = QLabel("Mod Studio downloads the Java each Minecraft version needs by itself. "
                       "Fill these in only if you want it to use a Java you installed.")
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        jdk_form.addRow(intro)
        for major in ("25", "21", "17", "8"):
            edit = QLineEdit(settings.jdk_paths.get(major, ""))
            edit.setPlaceholderText(JAVA_HINTS[major])
            browse = QPushButton("Browse…")
            browse.clicked.connect(lambda _=False, m=major: self._browse(m))
            status = QLabel()
            status.setObjectName("muted")
            status.setTextInteractionFlags(Qt.TextSelectableByMouse)
            row = QHBoxLayout()
            row.addWidget(edit, 1)
            row.addWidget(browse)
            container = QVBoxLayout()
            container.addLayout(row)
            container.addWidget(status)
            jdk_form.addRow(f"Java {major}", container)
            edit.editingFinished.connect(lambda m=major: self._check(m))
            self._jdk_edits[major] = edit
            self._jdk_status[major] = status
        detect = QPushButton("Find installed JDKs")
        detect.clicked.connect(self._detect)
        self.jbr = QCheckBox("Allow bigger code changes while the game runs (needs a JetBrains Runtime)")
        self.jbr.setToolTip("Adds -XX:+AllowEnhancedClassRedefinition when the Java is a JetBrains Runtime")
        self.jbr.setChecked(settings.use_jbr_enhanced_redefinition)
        jdk_form.addRow("", detect)
        jdk_form.addRow("", self.jbr)

        test_box = QGroupBox("Test instances")
        test_form = QFormLayout(test_box)
        self.user1 = QLineEdit(settings.client1_username)
        self.user2 = QLineEdit(settings.client2_username)
        self.port1 = self._port(settings.client1_debug_port)
        self.port2 = self._port(settings.client2_debug_port)
        self.port_server = self._port(settings.server_debug_port)
        self.rcon_port = self._port(settings.rcon_port)
        self.rcon_password = QLineEdit(settings.rcon_password)
        test_form.addRow("Client 1 username", self.user1)
        test_form.addRow("Client 2 username", self.user2)
        test_form.addRow("Client 1 debug port", self.port1)
        test_form.addRow("Client 2 debug port", self.port2)
        test_form.addRow("Server debug port", self.port_server)
        test_form.addRow("RCON port", self.rcon_port)
        test_form.addRow("RCON password", self.rcon_password)
        self.auto_join = QCheckBox("Clients join the test server on their own when it is running")
        self.auto_join.setChecked(settings.auto_join_server)
        test_form.addRow("", self.auto_join)

        online_box = QGroupBox("Online services (optional)")
        online_form = QFormLayout(online_box)
        self.curseforge_key = QLineEdit(settings.curseforge_api_key)
        self.curseforge_key.setEchoMode(QLineEdit.PasswordEchoOnEdit)
        self.curseforge_key.setPlaceholderText("From console.curseforge.com; Modrinth needs no key")
        self.anthropic_key = QLineEdit(settings.anthropic_api_key)
        self.anthropic_key.setEchoMode(QLineEdit.PasswordEchoOnEdit)
        self.anthropic_key.setPlaceholderText("For Ask Claude in Explain Crash; from console.anthropic.com")
        online_form.addRow("CurseForge API key", self.curseforge_key)
        online_form.addRow("Anthropic API key", self.anthropic_key)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 8, 0)
        body_layout.addWidget(jdk_box)
        body_layout.addWidget(test_box)
        body_layout.addWidget(online_box)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidget(body)
        layout = QVBoxLayout(self)
        layout.addWidget(scroll, 1)
        layout.addWidget(buttons)
        self.resize(720, 760)
        for major in self._jdk_edits:
            self._check(major)

    @staticmethod
    def _port(value: int) -> QSpinBox:
        box = QSpinBox()
        box.setRange(1024, 65535)
        box.setValue(value)
        return box

    def _browse(self, major: str) -> None:
        folder = QFileDialog.getExistingDirectory(self, f"Choose the Java {major} JDK folder", self._jdk_edits[major].text())
        if folder:
            self._jdk_edits[major].setText(folder)
            self._check(major)

    def _check(self, major: str) -> None:
        text = self._jdk_edits[major].text().strip()
        label = self._jdk_status[major]
        if not text:
            downloaded = java_installer.installed_java(int(major))
            label.setText(f"Using the Java Mod Studio downloaded ({downloaded})" if downloaded
                          else "Not set: downloaded automatically when a project needs it")
            return
        info = jdk.probe_jdk(Path(text))
        if not info:
            label.setText("⚠ No java executable found in bin/")
        elif info["major"] != int(major):
            label.setText(f"⚠ This is Java {info['major']}, not Java {major}")
        else:
            label.setText(f"✓ {info['vendor']} {info['vm']}" + ("  (JetBrains Runtime: enhanced hot-swap)" if info["jbr"] else ""))

    def _detect(self) -> None:
        self.setCursor(Qt.WaitCursor)
        try:
            found = jdk.discover_jdks()
        finally:
            self.unsetCursor()
        filled = []
        for major, edit in self._jdk_edits.items():
            if edit.text().strip():
                continue
            matches = sorted((h for h, i in found if i["major"] == int(major)), key=lambda h: "jbr" not in str(h).lower())
            if matches:
                edit.setText(str(matches[0]))
                filled.append(major)
            self._check(major)
        summary = "\n".join(f"Java {i['major']}: {h}" + (" (JBR)" if i["jbr"] else "") for h, i in found) or "No JDKs found."
        QMessageBox.information(self, "Installed JDKs", summary + (f"\n\nFilled: Java {', '.join(filled)}" if filled else ""))

    def _save(self) -> None:
        s = self.settings
        s.jdk_paths = {m: e.text().strip() for m, e in self._jdk_edits.items()}
        s.use_jbr_enhanced_redefinition = self.jbr.isChecked()
        s.client1_username = self.user1.text().strip() or "Player1"
        s.client2_username = self.user2.text().strip() or "Player2"
        s.client1_debug_port = self.port1.value()
        s.client2_debug_port = self.port2.value()
        s.server_debug_port = self.port_server.value()
        s.rcon_port = self.rcon_port.value()
        s.rcon_password = self.rcon_password.text()
        s.auto_join_server = self.auto_join.isChecked()
        s.curseforge_api_key = self.curseforge_key.text().strip()
        s.anthropic_api_key = self.anthropic_key.text().strip()
        s.save()
        self.accept()
