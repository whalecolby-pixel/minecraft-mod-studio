"""Protected custom-code regions that survive template regeneration.

Templates mark editable spots like this (Java, Gradle, or any //-comment language)::

    // <protected-region id="init">
    // </protected-region>

When a file is regenerated, the text a user wrote between the markers in the old
file is put back between the same markers in the new file. Regions that no longer
exist in the template are kept in an ``orphaned`` list and appended at the end of
the file inside a comment block, so nothing a user wrote is ever silently lost.
"""

from __future__ import annotations

import re

REGION_RE = re.compile(
    r"(?P<open>^[ \t]*(?://|#)\s*<protected-region id=\"(?P<id>[\w.\-]+)\">[ \t]*\n)"
    r"(?P<body>.*?)"
    r"(?P<close>^[ \t]*(?://|#)\s*</protected-region>)",
    re.DOTALL | re.MULTILINE,
)


def extract_regions(text: str) -> dict[str, str]:
    return {m.group("id"): m.group("body") for m in REGION_RE.finditer(text)}


def merge_regions(new_text: str, old_text: str | None) -> str:
    """Return ``new_text`` with region bodies copied from ``old_text``."""
    if not old_text:
        return new_text
    preserved = extract_regions(old_text)
    used: set[str] = set()

    def replace(match: re.Match) -> str:
        region_id = match.group("id")
        if region_id in preserved:
            used.add(region_id)
            return match.group("open") + preserved[region_id] + match.group("close")
        return match.group(0)

    merged = REGION_RE.sub(replace, new_text)
    orphans = {k: v for k, v in preserved.items() if k not in used and v.strip()}
    if orphans:
        lines = ["", "/* Orphaned protected regions kept by Mod Studio (their markers left the template):"]
        for region_id, body in orphans.items():
            lines.append(f"--- {region_id} ---")
            lines.append(body.rstrip("\n").replace("*/", "* /"))
        lines.append("*/")
        merged = merged.rstrip("\n") + "\n" + "\n".join(lines) + "\n"
    return merged
