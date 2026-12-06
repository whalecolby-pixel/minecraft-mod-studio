"""Find the latest crash and explain it in plain words.

``analyze`` works offline: it matches common Minecraft/loader failure patterns and says
what to do. ``ai_explain.py`` can add Claude's reading on top when an API key is set.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

MAX_EXCERPT = 60_000


@dataclass
class Finding:
    title: str
    advice: str
    evidence: str = ""


@dataclass
class CrashReport:
    source: str                     # file path or "console"
    text: str
    findings: list[Finding] = field(default_factory=list)

    @property
    def summary(self) -> str:
        if not self.findings:
            return "No known pattern matched. The excerpt below shows the first error lines."
        return "\n\n".join(f"• {f.title}\n  {f.advice}" + (f"\n  ↳ {f.evidence}" if f.evidence else "")
                           for f in self.findings)


def latest_crash_file(workspace_root: Path, instance: str) -> Path | None:
    """Newest crash report (or hs_err JVM crash) for a test instance, if any."""
    run = workspace_root / "run" / instance
    candidates = list((run / "crash-reports").glob("*.txt")) + list(run.glob("hs_err_pid*.log"))
    return max(candidates, key=lambda p: p.stat().st_mtime) if candidates else None


def load_crash(workspace_root: Path, instance: str, console_text: str = "") -> CrashReport | None:
    """The newest crash report for ``instance``; else the console text if it shows an error."""
    path = latest_crash_file(workspace_root, instance)
    if path:
        text = path.read_text(encoding="utf-8", errors="replace")
        return analyze(CrashReport(str(path), text[:MAX_EXCERPT]))
    if console_text and re.search(r"(Exception|Error|FAILED|crash)", console_text):
        return analyze(CrashReport("console", console_text[-MAX_EXCERPT:]))
    return None


# (regex, title, advice) - advice may use {0}, {1} for the regex groups.
PATTERNS: list[tuple[str, str, str]] = [
    (r"(?:InvalidInjectionException|InvalidMixinException)[^\n]*?([\w.$]+Mixin)",
     "A mixin could not be applied: {0}",
     "The class or method name in the Mixin designer is wrong for this Minecraft version (or the method's "
     "return type does not match). Open the mixin in the studio and check the names, e.g. with mcsrc.dev."),
    (r"Critical injection failure:[^\n]*",
     "A mixin could not find its injection point",
     "The method named in the Mixin designer does not exist or has a different shape in this version."),
    (r"requires (?:any version of |version )?([\w\-]+)(?:[^\n]*?), which is missing",
     "A required mod is missing: {0}",
     "Add it in the Mods tab (search for it), or remove the mod that needs it."),
    (r"Mod ([\w\-]+) requires .*?\b(\w[\w\-]*) .*?(?:but|which is) (?:only )?(?:the wrong version|missing)",
     "Dependency problem for {0}",
     "Install the dependency named in the error at the version it asks for."),
    (r"Missing or unsupported mandatory dependencies:\s*\n\s*(.+)",
     "Missing or unsupported mandatory dependency",
     "NeoForge/Forge could not find a required mod: {0}. Add it in the Mods tab."),
    (r"Incompatible mods? found!",
     "Incompatible mods",
     "Two mods (or a mod and this Minecraft version) do not work together. Turn mods off one at a time in the Mods tab."),
    (r"Mixin apply (?:for mod )?([\w\-]+)? ?failed|MixinApplyError|InvalidMixinException",
     "A Mixin failed to apply",
     "A mod's Mixin does not match this Minecraft version. Update that mod, or if it is your own Mixin, check the target method name."),
    (r"java\.lang\.NoSuchMethodError: '?([^'\n]+)",
     "Code built against a different version: missing method",
     "{0} does not exist at runtime. A mod (or your code) was compiled for another Minecraft/loader version. Rebuild, or update the mod."),
    (r"java\.lang\.NoSuchFieldError: '?([^'\n]+)",
     "Code built against a different version: missing field",
     "{0} does not exist at runtime. Rebuild, or update the mod that uses it."),
    (r"java\.lang\.(?:ClassNotFoundException|NoClassDefFoundError): ([\w./$]+)",
     "A class could not be found: {0}",
     "Usually a missing dependency or a client-only class used on the server. If it names a 'client' package, keep that code client-side."),
    (r"Duplicate registration|already registered|Attempted to register .* twice|Duplicate key",
     "Something was registered twice",
     "Two items/blocks share a registry name, or registration code runs twice. Check names in the Items and blocks list."),
    (r"Registry is already frozen|Registry .* is frozen|Trying to access unbound value",
     "Registered at the wrong time",
     "Content was registered after the game froze its registries. Register in the mod initializer (the studio's generated code already does)."),
    (r"Unsupported class file major version (\d+)|has been compiled by a more recent version of the Java Runtime",
     "Wrong Java version",
     "The build or a mod needs a newer Java. Minecraft 26.1+ needs Java 25; 1.20.5 to 1.21.x needs Java 21. Set it in Settings."),
    (r"Could not resolve all (?:files|dependencies) for configuration|Could not resolve ([\w.:\-+]+)",
     "Gradle could not download a dependency",
     "Check your internet connection, then Build again. If a version is wrong, use Refresh versions in New Project or edit gradle.properties."),
    (r"error: cannot find symbol\s*\n.*\n\s*symbol:\s*(.+)",
     "Java compile error: unknown name {0}",
     "A name in your code does not exist (typo, missing import, or an API renamed in this Minecraft version)."),
    (r"(\S+\.java):(\d+): error: (.+)",
     "Java compile error in {0} line {1}",
     "{2}"),
    (r"OutOfMemoryError",
     "Out of memory",
     "Raise -Xmx in gradle.properties (org.gradle.jvmargs) or close other games/clients."),
    (r"Address already in use|BindException",
     "A port is already in use",
     "Another server or client is still running (maybe from an earlier launch). Use Stop All, or change the port in Settings."),
    (r"You need to agree to the EULA",
     "The server needs the EULA accepted",
     "Launch the server from the studio and accept the EULA when it asks."),
    (r"Failed to (?:load|find) (?:model|texture)[^\n]*?([\w:/.\-]+)|Unable to load model: '?([\w:/.\-]+)",
     "Missing model or texture",
     "Check the texture/model file name matches the registry name. Use Regenerate Files to rebuild the studio's model files."),
    (r"GLFW error|Failed to create the GLFW window|OpenGL",
     "Graphics driver problem",
     "Minecraft could not open a window with OpenGL. Update your graphics driver."),
    (r"Missing (?:license|mods\.toml|fabric\.mod\.json|neoforge\.mods\.toml)",
     "Mod metadata file problem",
     "Use Regenerate Files to rewrite the mod's metadata file."),
]


def analyze(report: CrashReport) -> CrashReport:
    seen = set()
    for pattern, title, advice in PATTERNS:
        match = re.search(pattern, report.text, re.IGNORECASE)
        if not match:
            continue
        groups = [g or "" for g in match.groups()]
        finding_title = title.format(*groups) if groups else title
        if finding_title in seen:
            continue
        seen.add(finding_title)
        line = match.group(0).strip().splitlines()[0][:240]
        report.findings.append(Finding(finding_title, advice.format(*groups) if groups else advice, line))
    if not report.findings:
        first = re.search(r"^.*(?:Exception|Error)[^\n]*$", report.text, re.MULTILINE)
        if first:
            report.findings.append(Finding("Unrecognised error", "Read the first error line below, or use Ask Claude.",
                                           first.group(0).strip()[:240]))
    return report


def excerpt(text: str, limit: int = 4000) -> str:
    """The most useful part of a crash: description + first stack trace, or the tail."""
    match = re.search(r"(Description:.*?)(?:\n\n-- |\Z)", text, re.DOTALL)
    if match:
        return match.group(1)[:limit]
    error = re.search(r"^.*(?:Exception|Error).*$", text, re.MULTILINE)
    if error:
        return text[error.start(): error.start() + limit]
    return text[-limit:]
