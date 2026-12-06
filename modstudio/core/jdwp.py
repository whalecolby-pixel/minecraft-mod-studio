"""Minimal JDWP client for hot-swapping compiled classes into a running JVM.

How it works: Minecraft is launched with
``-agentlib:jdwp=transport=dt_socket,server=y,suspend=n,address=*:<port>``.
After ``gradlew compileJava`` the studio connects to that port, performs the JDWP
handshake, looks up each changed class by its JVM signature
(VirtualMachine.ClassesBySignature) and sends the new bytecode with
VirtualMachine.RedefineClasses. A stock JVM only accepts changes to method bodies;
a JetBrains Runtime started with ``-XX:+AllowEnhancedClassRedefinition`` also
accepts new methods and fields. New registry entries (items, blocks) still need a
restart because the game registers them once at startup.
"""

from __future__ import annotations

import socket
import struct
from dataclasses import dataclass
from pathlib import Path

HANDSHAKE = b"JDWP-Handshake"
CMDSET_VM = 1
CMD_CLASSES_BY_SIGNATURE = 2
CMD_ID_SIZES = 7
CMD_DISPOSE = 6
CMD_REDEFINE_CLASSES = 18

ERROR_NAMES = {
    60: "INVALID_CLASS_FORMAT",
    61: "CIRCULAR_CLASS_DEFINITION",
    62: "FAILS_VERIFICATION",
    63: "ADD_METHOD_NOT_IMPLEMENTED (needs JetBrains Runtime with -XX:+AllowEnhancedClassRedefinition)",
    64: "SCHEMA_CHANGE_NOT_IMPLEMENTED (fields changed: needs JetBrains Runtime with -XX:+AllowEnhancedClassRedefinition)",
    66: "HIERARCHY_CHANGE_NOT_IMPLEMENTED",
    67: "DELETE_METHOD_NOT_IMPLEMENTED",
    68: "UNSUPPORTED_VERSION",
    69: "NAMES_DONT_MATCH",
    70: "CLASS_MODIFIERS_CHANGE_NOT_IMPLEMENTED",
    71: "METHOD_MODIFIERS_CHANGE_NOT_IMPLEMENTED",
    99: "NOT_IMPLEMENTED (the JVM cannot redefine classes)",
}


class JdwpError(RuntimeError):
    def __init__(self, code: int, context: str):
        self.code = code
        super().__init__(f"{context}: JDWP error {code} {ERROR_NAMES.get(code, '')}".strip())


@dataclass
class SwapResult:
    redefined: list[str]
    not_loaded: list[str]


def class_name_from_path(classes_root: Path, class_file: Path) -> str:
    """build/classes/java/main/com/example/Foo$Bar.class -> com.example.Foo$Bar"""
    return class_file.relative_to(classes_root).with_suffix("").as_posix().replace("/", ".")


def jvm_signature(class_name: str) -> str:
    return "L" + class_name.replace(".", "/") + ";"


class JdwpClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 5005, timeout: float = 10.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self._next_id = 1
        self.sock.sendall(HANDSHAKE)
        reply = self._recv_exact(len(HANDSHAKE))
        if reply != HANDSHAKE:
            raise ConnectionError("JDWP handshake failed")
        sizes = self._command(CMDSET_VM, CMD_ID_SIZES, b"")
        (self.field_id_size, self.method_id_size, self.object_id_size,
         self.reference_type_id_size, self.frame_id_size) = struct.unpack(">5i", sizes)

    # ---------------------------------------------------------------- framing
    def _recv_exact(self, size: int) -> bytes:
        data = bytearray()
        while len(data) < size:
            chunk = self.sock.recv(size - len(data))
            if not chunk:
                raise ConnectionError("JDWP connection closed")
            data.extend(chunk)
        return bytes(data)

    def _command(self, cmd_set: int, cmd: int, payload: bytes) -> bytes:
        packet_id = self._next_id
        self._next_id += 1
        header = struct.pack(">IIBBB", 11 + len(payload), packet_id, 0, cmd_set, cmd)
        self.sock.sendall(header + payload)
        while True:
            length, reply_id, flags = struct.unpack(">IIB", self._recv_exact(9))
            rest = self._recv_exact(length - 9)
            if flags & 0x80 and reply_id == packet_id:
                error_code = struct.unpack(">H", rest[:2])[0]
                if error_code:
                    raise JdwpError(error_code, f"command {cmd_set}/{cmd}")
                return rest[2:]
            # Anything else is an event packet from the VM; ignore it.

    def _read_ref_id(self, data: bytes, offset: int) -> tuple[bytes, int]:
        end = offset + self.reference_type_id_size
        return data[offset:end], end

    # --------------------------------------------------------------- commands
    def classes_by_signature(self, signature: str) -> list[bytes]:
        encoded = signature.encode("utf-8")
        reply = self._command(CMDSET_VM, CMD_CLASSES_BY_SIGNATURE, struct.pack(">I", len(encoded)) + encoded)
        count = struct.unpack(">I", reply[:4])[0]
        offset, ids = 4, []
        for _ in range(count):
            offset += 1  # refTypeTag
            ref_id, offset = self._read_ref_id(reply, offset)
            offset += 4  # status
            ids.append(ref_id)
        return ids

    def redefine_classes(self, classes: list[tuple[bytes, bytes]]) -> None:
        payload = bytearray(struct.pack(">I", len(classes)))
        for ref_id, bytecode in classes:
            payload += ref_id + struct.pack(">I", len(bytecode)) + bytecode
        self._command(CMDSET_VM, CMD_REDEFINE_CLASSES, bytes(payload))

    def close(self) -> None:
        try:
            self._command(CMDSET_VM, CMD_DISPOSE, b"")
        except Exception:  # noqa: BLE001 - best effort on shutdown
            pass
        self.sock.close()

    def __enter__(self) -> "JdwpClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def changed_class_files(classes_root: Path, since: float) -> list[Path]:
    if not classes_root.is_dir():
        return []
    return [p for p in classes_root.rglob("*.class") if p.stat().st_mtime > since]


def hotswap(port: int, classes_root: Path, class_files: list[Path], host: str = "127.0.0.1") -> SwapResult:
    """Redefine every loaded class among ``class_files`` in the JVM listening on ``port``."""
    redefined, not_loaded, batch = [], [], []
    with JdwpClient(host, port) as client:
        for class_file in class_files:
            name = class_name_from_path(classes_root, class_file)
            ids = client.classes_by_signature(jvm_signature(name))
            if not ids:
                not_loaded.append(name)  # not loaded yet: the JVM will load the new version itself
                continue
            data = class_file.read_bytes()
            batch.extend((ref_id, data) for ref_id in ids)
            redefined.append(name)
        if batch:
            client.redefine_classes(batch)
    return SwapResult(redefined, not_loaded)
