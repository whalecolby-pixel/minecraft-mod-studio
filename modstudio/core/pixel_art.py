"""Small pixel-art helpers: shade a base colour, draw 16x16 pictures from text templates, write PNGs.

Used by starter templates (a gem, an ore, a lamp… in any colour) and by the texture painter.
"""

from __future__ import annotations

import struct
import zlib

RGBA = tuple[int, int, int, int]
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def hex_to_rgb(color: str) -> tuple[int, int, int]:
    color = color.lstrip("#")
    return int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)


def rgb_to_hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, int(c))):02x}" for c in rgb[:3])


def mix(a, b, t: float) -> tuple[int, int, int]:
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def shades(base: str) -> dict[str, RGBA]:
    """Outline, dark, mid, light and highlight shades of one colour."""
    rgb = hex_to_rgb(base)
    black, white = (16, 14, 24), (255, 255, 255)
    return {
        "o": (*mix(rgb, black, 0.62), 255),
        "d": (*mix(rgb, black, 0.32), 255),
        "m": (*rgb, 255),
        "l": (*mix(rgb, white, 0.32), 255),
        "h": (*mix(rgb, white, 0.65), 255),
    }


STONE = {"s": (125, 125, 125, 255), "S": (104, 104, 104, 255), "t": (143, 143, 143, 255)}
WOOD = {"w": (159, 120, 72, 255), "W": (115, 84, 48, 255)}
IRON = {"i": (216, 216, 216, 255), "I": (150, 150, 150, 255)}

# Templates: one character per pixel. "." is transparent, o/d/m/l/h are shades of the chosen
# colour, s/S/t stone, w/W wood, i/I iron. Short rows and missing rows are transparent.
TEMPLATES: dict[str, list[str]] = {
    "gem": [
        "................",
        "................",
        "....oooooooo....",
        "...ohhllllllo...",
        "..ohllmmmmmmdo..",
        ".ohlmmmmmmmmmdo.",
        ".olmmmmmmmmmmdo.",
        "..olmmmmmmmmdo..",
        "...olmmmmmmdo...",
        "....olmmmmdo....",
        ".....olmmdo.....",
        "......oldo......",
        ".......oo.......",
    ],
    "ingot": [
        "", "", "", "",
        "......oooooooo..",
        ".....ohhhhhhllo.",
        "....ohllllllmdo.",
        "...ohlmmmmmmmdo.",
        "..ohlmmmmmmmddo.",
        ".ohlmmmmmmmmddo.",
        ".olmmmmmmmmddo..",
        ".oddddddddddo...",
        ".oooooooooooo...",
    ],
    "ore": [
        "sStsssSsstsssSss",
        "stssSsssssStssss",
        "sssollssssssssSs",
        "Ssolmmdssstsssss",
        "ssodmdsssssssSts",
        "stsddsSsssollsss",
        "ssssssssstolmdss",
        "sSssStssssodmdsS",
        "ssssssssssSddsss",
        "ssollsssStssssss",
        "solmmdssssssollS",
        "sodmmdsssSsolmds",
        "tsdddssssssodmds",
        "ssssSsstsssSddss",
        "sSssssssssssssts",
        "ssstsssSssstssss",
    ],
    "block": [
        "oooooooooooooooo",
        "ohhhhhhhhhhhhhlo",
        "ohllllllllllllmo",
        "ohlmmmmmmmmmmdmo",
        "ohlmllmmmmmmmdmo",
        "ohlmlmmmmmmmmdmo",
        "ohlmmmmmmmmmmdmo",
        "ohlmmmmmmmmmmdmo",
        "ohlmmmmmmmmmmdmo",
        "ohlmmmmmmmmmmdmo",
        "ohlmmmmmmmmmmdmo",
        "ohlmmmmmmmmmldmo",
        "ohlmmmmmmmmlmdmo",
        "ohlddddddddddddo",
        "ommmmmmmmmmmmmdo",
        "oooooooooooooooo",
    ],
    "lamp": [
        "WWWWWWWWWWWWWWWW",
        "WwwwwwwwwwwwwwwW",
        "WwdddddddddddwwW",
        "WwdhhhhlhhhhhdwW",
        "WwdhllllmllllhdW",
        "WwdhlmmmmmmmlhdW",
        "WwdhlmhhhhmmlhdW",
        "WwdlmmhllhmmmldW",
        "WwdlmmhllhmmmldW",
        "WwdhlmhhhhmmlhdW",
        "WwdhlmmmmmmmlhdW",
        "WwdhllllmllllhdW",
        "WwdhhhhlhhhhhdwW",
        "WwdddddddddddwwW",
        "WwwwwwwwwwwwwwwW",
        "WWWWWWWWWWWWWWWW",
    ],
    "book": [
        "",
        "...oooooooooo...",
        "..odmmmmmmmmlo..",
        "..odmhhhhhhmlo..",
        "..odmhmmmmhmlo..",
        "..odmhhhhhhmlo..",
        "..odmmmmmmmmlo..",
        "..odmmmhhmmmlo..",
        "..odmmmhhmmmlo..",
        "..odmmmmmmmmlo..",
        "..odmmmmmmmmlo..",
        "..odiiiiiiiiio..",
        "..odIIIIIIIIIo..",
        "...oooooooooo...",
    ],
    "sword": [
        ".............ooo",
        "............ohlo",
        "...........ohlmo",
        "..........ohlmo.",
        ".........ohlmo..",
        "........ohlmo...",
        ".......ohlmo....",
        "..oo..ohlmo.....",
        "..odoohlmo......",
        "...odolmo.......",
        "....odmo........",
        "....oWwdo.......",
        "...oWwooddo.....",
        "..oWwo...oo.....",
        "oooWo...........",
        "oddo............",
    ],
    "pickaxe": [
        "....ooooooo.....",
        "...ohhlllllo....",
        "....ooooolmdo...",
        "........oWwmdo..",
        ".......oWwoomdo.",
        "......oWwo..omdo",
        ".....oWwo....odo",
        "....oWwo.....odo",
        "...oWwo.......o.",
        "..oWwo..........",
        ".oWwo...........",
        "oWwo............",
        "oWo.............",
        ".o..............",
    ],
    "axe": [
        "......ooo.......",
        ".....ohhlo......",
        "....ohllmdo.....",
        "....ohlmmWwo....",
        "....olmmWwdo....",
        ".....oddWwdo....",
        "......oWwoo.....",
        ".....oWwo.......",
        "....oWwo........",
        "...oWwo.........",
        "..oWwo..........",
        ".oWwo...........",
        "oWwo............",
        "oWo.............",
        ".o..............",
    ],
    "shovel": [
        "..........ooo...",
        ".........ohhlo..",
        "........ohllmdo.",
        "........olmmmdo.",
        ".........ommdo..",
        "........oWwoo...",
        ".......oWwo.....",
        "......oWwo......",
        ".....oWwo.......",
        "....oWwo........",
        "...oWwo.........",
        "..oWwo..........",
        ".oWwo...........",
        "oWwo............",
        "oWo.............",
        ".o..............",
    ],
    "food": [
        "",
        ".......WW.......",
        "........Wo......",
        "....ooooWoooo...",
        "...ohhllmlllmo..",
        "..ohhllmmmllmdo.",
        "..ohlllmmmmmmdo.",
        "..olllmmmmmmmdo.",
        "..olmmmmmmmmmdo.",
        "..olmmmmmmmmddo.",
        "..odmmmmmmmmddo.",
        "...odmmmmmmddo..",
        "....oddmmdddo...",
        ".....oooooooo...",
    ],
    "key": [
        "................",
        "..........oooo..",
        ".........ohhllo.",
        "........ohlddmlo",
        "........olo..olo",
        "........old..olo",
        ".........olddlo.",
        "........iodmmo..",
        ".......iIoooo...",
        "......iI........",
        ".....iI.........",
        "....iIi.........",
        "...iIiI.........",
        "..iI.iI.........",
        ".iI.............",
        "................",
    ],
    "lucky": [
        "oooooooooooooooo",
        "ohhhhhhhhhhhhhlo",
        "ohllllllllllllmo",
        "ohllllooooolllmo",
        "ohlllodddddolldo",
        "ohlllodollodlldo",
        "ohllllllllodlldo",
        "ohllllllloddlldo",
        "ohlllllloddllldo",
        "ohllllllodlllldo",
        "ohllllllllllllmo",
        "ohllllllodlllldo",
        "ohllllllodlllldo",
        "ohmmmmmmmmmmmmdo",
        "omdddddddddddddo",
        "oooooooooooooooo",
    ],
}


def render(template: str, color: str) -> list[list[RGBA]]:
    """A 16x16 picture from a template, in shades of ``color``."""
    palette: dict[str, RGBA] = {**STONE, **WOOD, **IRON, **shades(color)}
    rows = TEMPLATES[template]
    pixels: list[list[RGBA]] = []
    for y in range(16):
        line = rows[y] if y < len(rows) else ""
        pixels.append([palette.get(line[x], (0, 0, 0, 0)) if x < len(line) else (0, 0, 0, 0) for x in range(16)])
    return pixels


def _chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def encode_png(pixels: list[list[RGBA]]) -> bytes:
    height, width = len(pixels), len(pixels[0]) if pixels else 0
    raw = b"".join(b"\0" + b"".join(bytes(p) for p in row) for row in pixels)
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return PNG_MAGIC + _chunk(b"IHDR", header) + _chunk(b"IDAT", zlib.compress(raw, 9)) + _chunk(b"IEND", b"")


def decode_png(data: bytes) -> list[list[RGBA]]:
    """Read an 8-bit RGBA or RGB PNG (what the studio and most editors write)."""
    if not data.startswith(PNG_MAGIC):
        raise ValueError("Not a PNG file.")
    pos, idat, width, height, ctype = 8, b"", 0, 0, 6
    while pos < len(data):
        length, tag = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        if tag == b"IHDR":
            width, height, depth, ctype, _c, _f, interlace = struct.unpack(">IIBBBBB", body)
            if depth != 8 or ctype not in (2, 6) or interlace:
                raise ValueError("Only 8-bit RGB/RGBA PNGs without interlacing are supported.")
        elif tag == b"IDAT":
            idat += body
        pos += 12 + length
    channels = 4 if ctype == 6 else 3
    raw = zlib.decompress(idat)
    stride = width * channels
    rows: list[bytearray] = []
    prev = bytearray(stride)
    i = 0
    for _y in range(height):
        kind = raw[i]
        line = bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        for x in range(stride):
            a = line[x - channels] if x >= channels else 0
            b = prev[x]
            c = prev[x - channels] if x >= channels else 0
            if kind == 1:
                line[x] = (line[x] + a) & 0xFF
            elif kind == 2:
                line[x] = (line[x] + b) & 0xFF
            elif kind == 3:
                line[x] = (line[x] + (a + b) // 2) & 0xFF
            elif kind == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 0xFF
        rows.append(line)
        prev = line
    out = []
    for line in rows:
        row = []
        for x in range(width):
            px = line[x * channels:(x + 1) * channels]
            row.append((px[0], px[1], px[2], px[3] if channels == 4 else 255))
        out.append(row)
    return out


def picture(template: str, color: str) -> bytes:
    return encode_png(render(template, color))
