"""Settings pages: options players can change in a screen, saved to config/<mod>-<name>.properties.

The generated code is plain Java (java.util.Properties-style text file), so it works the same on
every loader. Events can check a yes/no setting with the "A setting is on" condition, and any event
that can open a screen can open the settings screen.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from modstudio.core.elements import ELEMENT_TYPES, NAME_RE, Element, default_display_name

def class_name(name: str, suffix: str = "") -> str:
    return "".join(part.capitalize() for part in name.split("_") if part) + suffix


def java_string(text: str) -> str:
    return json.dumps(text)


OPTION_TYPES = {
    "bool": "Yes / no switch",
    "int": "Whole number",
    "decimal": "Decimal number",
    "choice": "Pick from a list",
}
MAX_OPTIONS = 7  # what fits on one screen at the usual GUI scale
CHOICE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _\-]{0,31}$")


def _num(value, fallback: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


@dataclass
class ConfigElement(Element):
    """``options``: [{"key", "label", "type", "default", "min", "max", "step", "choices"}]."""

    title: str = ""
    options: list[dict] = field(default_factory=list)
    type: str = "config"

    kind_label = "Settings page"

    def __post_init__(self):
        self.type = "config"
        if not self.display_name:
            self.display_name = default_display_name(self.name)
        if not self.title:
            self.title = self.display_name

    @property
    def class_name(self) -> str:
        """The screen class (named like designed screens, so events open it the same way)."""
        return class_name(self.name, "Screen")

    @property
    def config_class(self) -> str:
        return class_name(self.name, "Config")

    def setting_ids(self) -> list[str]:
        """``name.key`` for each yes/no option (what the event condition picks from)."""
        return [f"{self.name}.{o['key']}" for o in self.options if o.get("type") == "bool"]

    def validate(self) -> list[str]:
        problems = []
        if not NAME_RE.match(self.name):
            problems.append("Name must be lowercase letters, digits and _, starting with a letter.")
        if not self.options:
            problems.append("Add at least one setting.")
        if len(self.options) > MAX_OPTIONS:
            problems.append(f"A settings page fits {MAX_OPTIONS} settings. Make a second page for more.")
        seen = set()
        for i, o in enumerate(self.options, 1):
            key, kind = str(o.get("key", "")), o.get("type")
            label = o.get("label") or key or f"Setting {i}"
            if not NAME_RE.match(key):
                problems.append(f"{label}: the key must be lowercase letters, digits and _.")
            if key in seen:
                problems.append(f"Two settings use the key {key!r}.")
            seen.add(key)
            if kind not in OPTION_TYPES:
                problems.append(f"{label}: unknown kind {kind!r}.")
                continue
            if kind in ("int", "decimal"):
                lo, hi, default = (_num(o.get(k), 0) for k in ("min", "max", "default"))
                if lo > hi:
                    problems.append(f"{label}: the smallest value is bigger than the biggest.")
                elif not lo <= default <= hi:
                    problems.append(f"{label}: the starting value must be between {lo:g} and {hi:g}.")
                if _num(o.get("step"), 1) <= 0:
                    problems.append(f"{label}: the step must be more than 0.")
            if kind == "choice":
                choices = o.get("choices") or []
                if len(choices) < 2:
                    problems.append(f"{label}: give at least two choices.")
                bad = [c for c in choices if not CHOICE_RE.match(str(c))]
                if bad:
                    problems.append(f"{label}: choices may use letters, digits, spaces, _ and - only.")
                if o.get("default") not in choices:
                    problems.append(f"{label}: the starting choice must be one of the choices.")
        return problems

    # ---------------------------------------------------------------- template helpers
    def java_options(self) -> list[dict]:
        out = []
        for o in self.options:
            kind = o["type"]
            row = {"key": o["key"], "field": o["key"].upper(), "type": kind,
                   "label_java": java_string(str(o.get("label") or default_display_name(o["key"]))),
                   "comment": " ".join(str(o.get("label") or o["key"]).split())}
            if kind == "bool":
                row.update(java_type="boolean", default="true" if o.get("default") else "false")
            elif kind == "int":
                row.update(java_type="int", default=str(int(_num(o.get("default"), 0))),
                           min=str(int(_num(o.get("min"), 0))), max=str(int(_num(o.get("max"), 100))),
                           step=str(max(1, int(_num(o.get("step"), 1)))))
                row["comment"] += f" ({row['min']} to {row['max']})"
            elif kind == "decimal":
                row.update(java_type="double", default=repr(_num(o.get("default"), 0.0)),
                           min=repr(_num(o.get("min"), 0.0)), max=repr(_num(o.get("max"), 1.0)),
                           step=repr(_num(o.get("step"), 0.1)))
                row["comment"] += f" ({_num(o.get('min'), 0):g} to {_num(o.get('max'), 1):g})"
            else:
                choices = [str(c) for c in o.get("choices", [])]
                row.update(java_type="String", default=java_string(str(o.get("default"))),
                           choices_java=", ".join(java_string(c) for c in choices))
                row["comment"] += " (" + ", ".join(choices) + ")"
            out.append(row)
        return out


def setting_condition(setting: str, package: str) -> str:
    """Java for the "A setting is on" event condition; ``setting`` is ``page.key``."""
    page, _, key = setting.partition(".")
    return f"{package}.{class_name(page, 'Config')}.{key.upper()}"


ELEMENT_TYPES["config"] = ConfigElement
