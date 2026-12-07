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
    # Buttons the explainer offers: (label, action). Actions: "code:<relative path>:<line>",
    # "element:<name>", "settings", "rebuild", "stop_all", "mods", "java".
    actions: list[tuple[str, str]] = field(default_factory=list)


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


# Buttons for the plain patterns below, by title start.
PATTERN_ACTIONS = {
    "Wrong Java version": [("Open Java settings", "java")],
    "A port is already in use": [("Stop everything", "stop_all")],
    "A required mod is missing": [("Open the Mods tab", "mods")],
    "Missing or unsupported mandatory dependency": [("Open the Mods tab", "mods")],
    "Incompatible mods": [("Open the Mods tab", "mods")],
    "Missing model or texture": [("Rebuild project files", "rebuild")],
    "Mod metadata file problem": [("Rebuild project files", "rebuild")],
    "Something was registered twice": [("Rebuild project files", "rebuild")],
}

# (regex, title, advice) - advice may use {0}, {1} for the regex groups.
PATTERNS: list[tuple[str, str, str]] = [
    (r"Couldn't (?:parse|load) (?:data file|element) ([\w.\-]+:[\w/.\-]+)",
     "A data file is broken: {0}",
     "A recipe, loot table, advancement or tag the game could not read. Open it in the studio and save it "
     "again, or fix the JSON on the Code page."),
    (r"Failed to load function ([\w.\-]+:[\w/.\-]+)",
     "A function file has a mistake: {0}",
     "Usually a mob or command with data this Minecraft version does not understand. Open it in the studio "
     "and save it again."),
    (r'Cannot invoke "([^"]+)" because "?([^"\n]+?)"? is null',
     "Something was missing (null) when the code ran",
     "The code called {0} but {1} did not exist yet. Check that it is set before it is used, for example "
     "that the player or level is not null."),
    (r"java\.lang\.ArrayIndexOutOfBoundsException: (?:Index )?(-?\d+)",
     "A list was read past its end (index {0})",
     "The code asked for an entry that is not there. Check the loop or the list size."),
    (r"java\.lang\.ClassCastException: class ([\w.$]+) cannot be cast to class ([\w.$]+)",
     "Wrong kind of object: {0} is not a {1}",
     "The code treated one thing as another. Check with instanceof before casting."),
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


FRAME_RE = re.compile(r"at ([\w.$]+)\.([\w$<>]+)\(([\w$]+\.java):(\d+)\)")
COMPILE_RE = re.compile(r"((?:[A-Za-z]:)?[^\s:]+\.java):(\d+): error: (.+)")


def java_source(root: Path, class_name: str) -> Path | None:
    """The .java file under src/ (any source set) for a fully qualified class name."""
    rel = Path(*class_name.split("$")[0].split(".")).with_suffix(".java")
    src = root / "src"
    if not src.is_dir():
        return None
    for set_dir in sorted(src.iterdir()):
        candidate = set_dir / "java" / rel
        if candidate.exists():
            return candidate
    return None


def element_for_class(simple_name: str, elements: list) -> str:
    """Which studio element a generated class comes from ("" when none)."""
    for element in elements:
        names = {getattr(element, "class_name", ""), getattr(element, "config_class", "")}
        if simple_name in names - {""}:
            return element.name
    return ""


def locate(report: CrashReport, root: Path, package: str, elements: list | None = None) -> CrashReport:
    """Point at the user's own code: the first stack frame in the mod's package, or a compile error.

    Adds a finding with buttons that open the file at the line (and the studio element it came from).
    """
    elements = elements or []
    for match in COMPILE_RE.finditer(report.text):
        path = Path(match.group(1))
        if not path.is_absolute():
            path = root / path
        try:
            rel = path.resolve().relative_to(root.resolve())
        except (ValueError, OSError):
            continue
        line = int(match.group(2))
        actions = [(f"Open {path.name} at line {line}", f"code:{rel.as_posix()}:{line}")]
        owner = element_for_class(path.stem, elements)
        if owner:
            actions.append((f"Edit {owner} in the studio", f"element:{owner}"))
        report.findings.insert(0, Finding(f"The build stopped at {path.name}, line {line}", match.group(3).strip(),
                                          match.group(0).strip()[:240], actions))
        return report
    if not package:
        return report
    for match in FRAME_RE.finditer(report.text):
        cls, method, file_name, line = match.group(1), match.group(2), match.group(3), int(match.group(4))
        if not (cls == package or cls.startswith(package + ".")):
            continue
        simple = cls.rsplit(".", 1)[-1].split("$")[0]
        source = java_source(root, cls)
        actions = []
        if source:
            actions.append((f"Open {file_name} at line {line}", f"code:{source.relative_to(root).as_posix()}:{line}"))
        owner = element_for_class(simple, elements)
        where = f"in {simple}.{method}" + (f" (made from {owner})" if owner else "")
        if owner:
            actions.append((f"Edit {owner} in the studio", f"element:{owner}"))
        elif simple in ("ModContent", "ModEvents"):
            where += ", code the studio writes from your items, blocks and events"
        report.findings.insert(0, Finding(
            f"It happened in your mod's code, {file_name} line {line}",
            f"The first line of your own code in the error is {where}. Start looking there.",
            match.group(0).strip()[:240], actions))
        break
    return report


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
        actions = next((list(a) for start, a in PATTERN_ACTIONS.items() if finding_title.startswith(start)), [])
        report.findings.append(Finding(finding_title, advice.format(*groups) if groups else advice, line, actions))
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
