"""A small reader and writer for Minecraft's NBT format, enough for structure files.

Values map to Python like this: compound -> dict, list -> NbtList (a list that remembers its element
type), byte/short/int/long/float/double -> Tag wrappers when the exact type matters on write, plain
int/float/str otherwise. Byte/int/long arrays -> ByteArray/IntArray/LongArray (lists).
"""

from __future__ import annotations

import gzip
import io
import struct

END, BYTE, SHORT, INT, LONG, FLOAT, DOUBLE, BYTE_ARRAY, STRING, LIST, COMPOUND, INT_ARRAY, LONG_ARRAY = range(13)


class NbtError(ValueError):
    pass


class Tag:
    """A number with a fixed NBT type (Byte, Short, Int, Long, Float, Double)."""

    tag_id = INT

    def __init__(self, value):
        self.value = value

    def __eq__(self, other):
        return (other.value if isinstance(other, Tag) else other) == self.value

    def __hash__(self):
        return hash(self.value)

    def __int__(self):
        return int(self.value)

    def __float__(self):
        return float(self.value)

    def __repr__(self):
        return f"{type(self).__name__}({self.value!r})"


class Byte(Tag):
    tag_id = BYTE


class Short(Tag):
    tag_id = SHORT


class Int(Tag):
    tag_id = INT


class Long(Tag):
    tag_id = LONG


class Float(Tag):
    tag_id = FLOAT


class Double(Tag):
    tag_id = DOUBLE


class ByteArray(list):
    pass


class IntArray(list):
    pass


class LongArray(list):
    pass


class NbtList(list):
    def __init__(self, items=(), tag_id: int | None = None):
        super().__init__(items)
        self.tag_id = tag_id


def num(value) -> int | float:
    return value.value if isinstance(value, Tag) else value


# ------------------------------------------------------------------ reading
class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def take(self, n: int) -> bytes:
        if self.pos + n > len(self.data):
            raise NbtError("The file ends too early (it is cut off or not an NBT file).")
        chunk = self.data[self.pos:self.pos + n]
        self.pos += n
        return chunk

    def unpack(self, fmt: str):
        return struct.unpack(">" + fmt, self.take(struct.calcsize(">" + fmt)))[0]

    def string(self) -> str:
        return self.take(self.unpack("H")).decode("utf-8", errors="replace")

    def payload(self, tag: int, depth: int = 0):
        if depth > 512:
            raise NbtError("The file is nested too deeply.")
        if tag == BYTE:
            return Byte(self.unpack("b"))
        if tag == SHORT:
            return Short(self.unpack("h"))
        if tag == INT:
            return Int(self.unpack("i"))
        if tag == LONG:
            return Long(self.unpack("q"))
        if tag == FLOAT:
            return Float(self.unpack("f"))
        if tag == DOUBLE:
            return Double(self.unpack("d"))
        if tag == BYTE_ARRAY:
            n = self.unpack("i")
            return ByteArray(struct.unpack(f">{n}b", self.take(n)))
        if tag == STRING:
            return self.string()
        if tag == LIST:
            item, n = self.unpack("b"), self.unpack("i")
            return NbtList([self.payload(item, depth + 1) for _ in range(max(n, 0))], item)
        if tag == COMPOUND:
            out = {}
            while True:
                child = self.unpack("b")
                if child == END:
                    return out
                name = self.string()
                out[name] = self.payload(child, depth + 1)
        if tag == INT_ARRAY:
            n = self.unpack("i")
            return IntArray(struct.unpack(f">{n}i", self.take(4 * n)))
        if tag == LONG_ARRAY:
            n = self.unpack("i")
            return LongArray(struct.unpack(f">{n}q", self.take(8 * n)))
        raise NbtError(f"Unknown NBT tag type {tag}.")


def loads(data: bytes) -> tuple[str, dict]:
    """(root name, root compound). Accepts gzip-compressed or plain NBT."""
    if data[:2] == b"\x1f\x8b":
        try:
            data = gzip.decompress(data)
        except (OSError, EOFError) as exc:
            raise NbtError(f"The file could not be unpacked: {exc}") from exc
    reader = _Reader(data)
    if reader.unpack("b") != COMPOUND:
        raise NbtError("This is not an NBT file.")
    name = reader.string()
    return name, reader.payload(COMPOUND)


# ------------------------------------------------------------------ writing
def _tag_of(value) -> int:
    if isinstance(value, Tag):
        return value.tag_id
    if isinstance(value, bool):
        return BYTE
    if isinstance(value, int):
        return INT
    if isinstance(value, float):
        return DOUBLE
    if isinstance(value, str):
        return STRING
    if isinstance(value, ByteArray):
        return BYTE_ARRAY
    if isinstance(value, IntArray):
        return INT_ARRAY
    if isinstance(value, LongArray):
        return LONG_ARRAY
    if isinstance(value, list):
        return LIST
    if isinstance(value, dict):
        return COMPOUND
    raise NbtError(f"Cannot store {type(value).__name__} in NBT.")


def _write(out: io.BytesIO, tag: int, value) -> None:
    v = num(value)
    if tag == BYTE:
        out.write(struct.pack(">b", int(v)))
    elif tag == SHORT:
        out.write(struct.pack(">h", int(v)))
    elif tag == INT:
        out.write(struct.pack(">i", int(v)))
    elif tag == LONG:
        out.write(struct.pack(">q", int(v)))
    elif tag == FLOAT:
        out.write(struct.pack(">f", float(v)))
    elif tag == DOUBLE:
        out.write(struct.pack(">d", float(v)))
    elif tag == STRING:
        raw = str(v).encode("utf-8")
        out.write(struct.pack(">H", len(raw)) + raw)
    elif tag == BYTE_ARRAY:
        out.write(struct.pack(f">i{len(value)}b", len(value), *value))
    elif tag == INT_ARRAY:
        out.write(struct.pack(f">i{len(value)}i", len(value), *value))
    elif tag == LONG_ARRAY:
        out.write(struct.pack(f">i{len(value)}q", len(value), *value))
    elif tag == LIST:
        item = getattr(value, "tag_id", None)
        if item is None:
            item = _tag_of(value[0]) if value else END
        out.write(struct.pack(">bi", item, len(value)))
        for entry in value:
            _write(out, item, entry)
    elif tag == COMPOUND:
        for key, entry in value.items():
            child = _tag_of(entry)
            out.write(struct.pack(">b", child))
            _write(out, STRING, key)
            _write(out, child, entry)
        out.write(b"\x00")


def dumps(root: dict, name: str = "", compress: bool = True) -> bytes:
    out = io.BytesIO()
    out.write(struct.pack(">b", COMPOUND))
    _write(out, STRING, name)
    _write(out, COMPOUND, root)
    data = out.getvalue()
    return gzip.compress(data, mtime=0) if compress else data
