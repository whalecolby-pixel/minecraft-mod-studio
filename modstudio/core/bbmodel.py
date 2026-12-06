"""Turn Blockbench files into Minecraft Java models the studio can use.

Two inputs are supported:

* ``.bbmodel`` (Blockbench's own project file): cubes, per-face UVs, one-axis rotations
  and embedded textures are converted; textures are extracted as PNGs.
* ``.json`` exported with File > Export > Java Block/Item Model: used as is, with its
  texture references pointed at the element's texture.

``import_model`` writes ``elements/models/<name>.json`` and the textures
``elements/textures/<name>.png`` (first) and ``<name>_<n>.png`` (others). Texture
references in the saved model use ``{TEX}`` placeholders that the workspace fills in
with the mod id and folder (block or item) when it generates files.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path

ALLOWED_ANGLES = (-45.0, -22.5, 0.0, 22.5, 45.0)
FACES = ("north", "east", "south", "west", "up", "down")


class ModelImportError(ValueError):
    pass


def texture_names(name: str, count: int) -> list[str]:
    return [name if i == 0 else f"{name}_{i}" for i in range(count)]


def _snap(angle: float) -> float:
    return min(ALLOWED_ANGLES, key=lambda a: abs(a - angle))


def convert_bbmodel(data: dict, name: str) -> tuple[dict, list[bytes]]:
    """(Java model dict with {TEX} placeholders, list of PNG bytes)."""
    textures = data.get("textures", [])
    pngs = []
    for tex in textures:
        source = tex.get("source", "")
        if not source.startswith("data:image/png;base64,"):
            raise ModelImportError(f"Texture {tex.get('name', '?')} is not embedded. In Blockbench, save the "
                                   "texture inside the project (right-click the texture > Save inside model).")
        pngs.append(base64.b64decode(source.split(",", 1)[1]))
    names = texture_names(name, len(textures))
    resolution = data.get("resolution", {"width": 16, "height": 16})

    def uv_scale(tex_index: int | None) -> tuple[float, float]:
        if tex_index is not None and 0 <= tex_index < len(textures):
            tex = textures[tex_index]
            width = tex.get("uv_width") or tex.get("width") or resolution.get("width", 16)
            height = tex.get("uv_height") or tex.get("height") or resolution.get("height", 16)
        else:
            width, height = resolution.get("width", 16), resolution.get("height", 16)
        return 16.0 / float(width), 16.0 / float(height)

    elements = []
    for cube in data.get("elements", []):
        if cube.get("type", "cube") != "cube" or cube.get("visibility") is False:
            continue
        element: dict = {"from": [round(v, 4) for v in cube["from"]], "to": [round(v, 4) for v in cube["to"]]}
        if cube.get("name"):
            element["name"] = cube["name"]
        rotation = cube.get("rotation") or [0, 0, 0]
        axes = [(abs(angle), axis, angle) for axis, angle in zip("xyz", rotation) if angle]
        if axes:
            _, axis, angle = max(axes)
            element["rotation"] = {"angle": _snap(angle), "axis": axis,
                                   "origin": [round(v, 4) for v in cube.get("origin", [8, 8, 8])]}
        faces = {}
        for face in FACES:
            spec = (cube.get("faces") or {}).get(face)
            if not spec or spec.get("texture") is None:
                continue
            index = int(spec["texture"])
            sx, sy = uv_scale(index)
            u1, v1, u2, v2 = spec.get("uv", [0, 0, 16, 16])
            out = {"uv": [round(u1 * sx, 4), round(v1 * sy, 4), round(u2 * sx, 4), round(v2 * sy, 4)],
                   "texture": f"#{index}"}
            if spec.get("rotation"):
                out["rotation"] = int(spec["rotation"])
            if spec.get("cullface"):
                out["cullface"] = spec["cullface"]
            faces[face] = out
        element["faces"] = faces
        elements.append(element)
    if not elements:
        raise ModelImportError("The Blockbench file has no visible cubes.")
    model = {
        # block/block supplies the usual held, dropped and inventory positions.
        "parent": "minecraft:block/block",
        "textures": {**{str(i): "{TEX}" + n for i, n in enumerate(names)},
                     "particle": "{TEX}" + (names[0] if names else name)},
        "elements": elements,
    }
    if data.get("display"):
        model["display"] = data["display"]
    return model, pngs


def adapt_java_model(data: dict, name: str) -> dict:
    """A Java model exported from Blockbench: point every texture at the element's texture."""
    if "elements" not in data and "parent" not in data:
        raise ModelImportError("This JSON is not a Minecraft Java model (no 'elements' or 'parent').")
    model = dict(data)
    model.pop("credit", None)
    if "textures" in model:
        model["textures"] = {key: "{TEX}" + name for key in model["textures"]}
    return model


def import_model(source: Path, name: str, elements_dir: Path) -> list[Path]:
    """Convert/copy ``source`` into the element store. Returns the written files."""
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ModelImportError(f"Could not read {source.name}: {exc}") from exc
    written = []
    models = elements_dir / "models"
    models.mkdir(parents=True, exist_ok=True)
    textures = elements_dir / "textures"
    if source.suffix.lower() == ".bbmodel":
        model, pngs = convert_bbmodel(data, name)
        textures.mkdir(parents=True, exist_ok=True)
        for tex_name, png in zip(texture_names(name, len(pngs)), pngs):
            path = textures / f"{tex_name}.png"
            path.write_bytes(png)
            written.append(path)
    else:
        model = adapt_java_model(data, name)
    target = models / f"{name}.json"
    if "display" not in model and target.exists():
        # Keep display positions set in the studio when Blockbench has none.
        try:
            old = json.loads(target.read_text(encoding="utf-8"))
        except ValueError:
            old = {}
        if old.get("display"):
            model["display"] = old["display"]
    target.write_text(json.dumps(model, indent=2) + "\n", encoding="utf-8")
    written.append(target)
    return written


def load_preview(source: Path, name: str) -> tuple[dict, dict[str, bytes]]:
    """Convert without saving: (model with {TEX} placeholders, texture name -> PNG bytes).

    For a Java model the element's existing textures are used, so this returns no PNGs.
    """
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ModelImportError(f"Could not read {source.name}: {exc}") from exc
    if source.suffix.lower() == ".bbmodel":
        model, pngs = convert_bbmodel(data, name)
        return model, dict(zip(texture_names(name, len(pngs)), pngs))
    return adapt_java_model(data, name), {}


def resolve_textures(model: dict, mod_id: str, folder: str) -> dict:
    """Replace {TEX} placeholders with '<mod_id>:<folder>/'."""
    text = json.dumps(model).replace("{TEX}", f"{mod_id}:{folder}/")
    return json.loads(text)
