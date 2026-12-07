"""Port a mod to another Minecraft version or loader (makes a copy; the original stays as it is)."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QHBoxLayout, QVBoxLayout, QWidget

from modstudio.core import porting, version_resolver, versions
from modstudio.core.versions import LOADER_LABELS
from modstudio.ui.background import run_in_background
from modstudio.ui.widgets import button, label


class PortDialog(QDialog):
    def __init__(self, workspace, settings, parent: QWidget | None = None):
        super().__init__(parent)
        self.workspace = workspace
        self.settings = settings
        self.ported_root = None
        p = workspace.project
        self.setWindowTitle("Port to another version")
        self.resize(620, 460)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(label("Port to another version", "h2"))
        layout.addWidget(label(f"Make a copy of {p.name} for another Minecraft version or loader. Everything you "
                               "made in the studio is rebuilt for it. This mod stays as it is.", "muted",
                               wrap=True))
        form = QFormLayout()
        self.mc = QComboBox()
        for name in versions.minecraft_versions():
            self.mc.addItem(name + ("  (now)" if name == p.mc_version else ""), name)
        self.mc.setCurrentIndex(max(0, self.mc.findData(versions.NEWEST_TESTED if p.mc_version !=
                                                        versions.NEWEST_TESTED else p.mc_version)))
        self.loader = QComboBox()
        form.addRow("Minecraft version", self.mc)
        form.addRow("Loader", self.loader)
        layout.addLayout(form)
        self.report = label("", "", wrap=True)
        self.where = label("", "faint", wrap=True, selectable=True)
        layout.addWidget(self.report)
        layout.addWidget(self.where)
        layout.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Cancel", self.reject, "ghost"))
        self.go = button("Make the copy", self._port, "primary", "check")
        row.addWidget(self.go)
        layout.addLayout(row)
        self.mc.currentIndexChanged.connect(self._mc_changed)
        self.loader.currentIndexChanged.connect(self._update)
        self._mc_changed()

    def _mc_changed(self) -> None:
        current = self.loader.currentData() or self.workspace.project.loader
        self.loader.blockSignals(True)
        self.loader.clear()
        for loader in versions.loaders_for(self.mc.currentData()):
            self.loader.addItem(LOADER_LABELS.get(loader, loader), loader)
        self.loader.setCurrentIndex(max(0, self.loader.findData(current)))
        self.loader.blockSignals(False)
        self._update()

    def _update(self) -> None:
        mc, loader = self.mc.currentData(), self.loader.currentData()
        p = self.workspace.project
        if not loader:
            self.report.setText("No loader is available for this version yet.")
            self.go.setEnabled(False)
            return
        if (mc, loader) == (p.mc_version, p.loader):
            self.report.setText("That is the version this mod already uses.")
            self.go.setEnabled(False)
            return
        plan = porting.plan(self.workspace, mc, loader)
        lines = []
        if plan.unsupported:
            lines.append(f"✗ {', '.join(plan.unsupported)} cannot be made for {LOADER_LABELS.get(loader, loader)} "
                         f"{mc} yet. Pick another loader or version, or remove them first.")
        else:
            lines.append("✓ Everything made in the studio comes along.")
        if plan.custom_code:
            lines.append("! Code you typed yourself is copied as it is, and may need changes if Minecraft "
                         "renamed things: " + ", ".join(f.rsplit("/", 1)[-1] for f in plan.custom_code) + ". "
                         "Build the copy to check.")
        if versions.is_newer_than_tested(mc):
            lines.append(f"! Minecraft {mc} is newer than the studio has been tested with.")
        self.report.setText("\n\n".join(lines))
        self.target = porting.default_target(self.workspace, mc, loader)
        self.where.setText(f"The copy goes in {self.target}")
        self.go.setEnabled(plan.ok)

    def _port(self) -> None:
        mc, loader, target = self.mc.currentData(), self.loader.currentData(), self.target
        self.go.setEnabled(False)
        self.report.setText("Making the copy (this can take a minute the first time)…")

        def work():
            errors = version_resolver.ensure_versions(mc, loader)
            if errors:
                raise RuntimeError("Could not look up versions online: " + "; ".join(errors.values()))
            return porting.port(self.workspace, mc, loader, target, self.settings).root

        def done(root) -> None:
            self.ported_root = root
            self.accept()

        def failed(exc: Exception) -> None:
            self.report.setText(f"That didn't work: {exc}")
            self.go.setEnabled(True)

        run_in_background(work, done, failed)
