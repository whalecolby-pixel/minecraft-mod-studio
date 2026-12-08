"""Names in other languages: one table of every name in the mod, a column per language.

Studio projects keep translations in elements/translations/<language>.json and the studio
writes them into the mod's lang folder when it rebuilds the files. Imported mods are edited
in place: their own assets/<mod id>/lang/<language>.json files.
"""

from __future__ import annotations

import json
from pathlib import Path

# Minecraft language codes with their names in that language.
LANGUAGES: dict[str, str] = {
    "es_es": "Español (España)", "es_mx": "Español (México)", "fr_fr": "Français", "de_de": "Deutsch",
    "pt_br": "Português (Brasil)", "pt_pt": "Português (Portugal)", "it_it": "Italiano", "nl_nl": "Nederlands",
    "pl_pl": "Polski", "ru_ru": "Русский", "uk_ua": "Українська", "tr_tr": "Türkçe", "sv_se": "Svenska",
    "da_dk": "Dansk", "nb_no": "Norsk bokmål", "fi_fi": "Suomi", "cs_cz": "Čeština", "hu_hu": "Magyar",
    "ro_ro": "Română", "el_gr": "Ελληνικά", "ja_jp": "日本語", "ko_kr": "한국어", "zh_cn": "简体中文",
    "zh_tw": "繁體中文", "vi_vn": "Tiếng Việt", "id_id": "Bahasa Indonesia", "th_th": "ไทย", "ar_sa": "العربية",
    "he_il": "עברית", "hi_in": "हिन्दी", "en_gb": "English (UK)", "en_pt": "Pirate Speak",
}


def _read(path: Path) -> dict[str, str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}


def _write(path: Path, data: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


class Table:
    """English names (key -> (label, English)) and translations (language -> key -> text)."""

    def __init__(self, english: dict[str, tuple[str, str]], translations: dict[str, dict[str, str]]):
        self.english = english
        self.translations = translations

    @property
    def languages(self) -> list[str]:
        return sorted(self.translations)

    def add_language(self, code: str) -> None:
        self.translations.setdefault(code, {})

    def remove_language(self, code: str) -> None:
        self.translations.pop(code, None)

    def set(self, code: str, key: str, text: str) -> None:
        values = self.translations.setdefault(code, {})
        if text.strip():
            values[key] = text
        else:
            values.pop(key, None)

    def missing(self, code: str) -> int:
        values = self.translations.get(code, {})
        return sum(1 for key in self.english if not values.get(key))


# ---------------------------------------------------------------- studio projects
def english_entries(project, elements) -> dict[str, tuple[str, str]]:
    """The same names the en_us template writes, with a label for each row."""
    mod = project.mod_id
    entries: dict[str, tuple[str, str]] = {f"itemGroup.{mod}": ("Creative tab", project.name)}
    for e in elements:
        if e.type == "block":
            entries[f"block.{mod}.{e.name}"] = ("Block", e.display_name)
        elif e.type == "item":
            entries[f"item.{mod}.{e.name}"] = ("Item", e.display_name)
        elif e.type == "sound":
            entries[f"subtitles.{mod}.{e.name}"] = ("Sound subtitle", e.display_name)
        elif e.type == "biome":
            entries[f"biome.{mod}.{e.name}"] = ("Biome", e.display_name)
    return entries


def studio_folder(elements_dir: Path) -> Path:
    return elements_dir / "translations"


def load_studio(project, store) -> Table:
    folder = studio_folder(store.dir)
    translations = {p.stem: _read(p) for p in sorted(folder.glob("*.json"))} if folder.is_dir() else {}
    return Table(english_entries(project, store.load_all()), translations)


def save_studio(table: Table, store) -> None:
    folder = studio_folder(store.dir)
    folder.mkdir(parents=True, exist_ok=True)
    for path in folder.glob("*.json"):
        if path.stem not in table.translations:
            path.unlink()
    for code, values in table.translations.items():
        _write(folder / f"{code}.json", {k: values[k] for k in sorted(values)})


def studio_lang_values(project, store, elements=None) -> dict[str, dict[str, str]]:
    """Translated names the studio writes into each non-English lang file (language -> key -> text)."""
    folder = studio_folder(store.dir)
    if not folder.is_dir():
        return {}
    english = english_entries(project, store.load_all() if elements is None else elements)
    result = {}
    for path in sorted(folder.glob("*.json")):
        values = {k: v for k, v in _read(path).items() if k in english and v.strip()}
        if values:
            result[path.stem] = values
    return result


def write_lang_files(project, store, lang_dir: Path, elements=None) -> list[Path]:
    """Write the translated lang files into the mod (called when the studio rebuilds files).

    Names written by hand in elements/lang/<language>.json are merged in (and win).
    """
    from modstudio.core import code_content

    values_by_code = studio_lang_values(project, store, elements)
    for code in code_content.overlay_codes(store.dir):
        if code != "en_us":
            values_by_code.setdefault(code, {})
    written = []
    for code, values in sorted(values_by_code.items()):
        values = code_content.merge_lang(values, code_content.read_overlay(store.dir, code))
        if values:
            target = lang_dir / f"{code}.json"
            text = json.dumps(values, indent=2, ensure_ascii=False) + "\n"
            if not target.exists() or target.read_text(encoding="utf-8") != text:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
            written.append(target)
    return written


# ---------------------------------------------------------------- imported mods
def load_imported(root: Path, mod_id: str) -> Table:
    from modstudio.core import imported_content

    lang_dir = imported_content.lang_file(root, mod_id).parent
    english_raw = imported_content.read_lang(root, mod_id)
    english: dict[str, tuple[str, str]] = {}
    for key, text in english_raw.items():
        kind = key.split(".", 1)[0]
        label = {"item": "Item", "block": "Block", "itemGroup": "Creative tab", "entity": "Mob",
                 "subtitles": "Sound subtitle", "advancements": "Advancement", "enchantment": "Enchantment",
                 "effect": "Effect", "biome": "Biome"}.get(kind, kind.capitalize())
        english[key] = (label, text)
    translations = {}
    if lang_dir.is_dir():
        for path in sorted(lang_dir.glob("*.json")):
            if path.stem != "en_us":
                translations[path.stem] = _read(path)
    return Table(english, translations)


def save_imported(table: Table, root: Path, mod_id: str) -> list[Path]:
    """Update each language file, keeping keys the table does not show; never deletes files."""
    from modstudio.core import imported_content

    lang_dir = imported_content.lang_file(root, mod_id).parent
    written = []
    for code, values in table.translations.items():
        path = lang_dir / f"{code}.json"
        current = _read(path) if path.exists() else {}
        for key in table.english:
            if values.get(key, "").strip():
                current[key] = values[key]
            else:
                current.pop(key, None)
        if current or path.exists():
            _write(path, current)
            written.append(path)
    return written
