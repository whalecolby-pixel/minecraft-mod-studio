"""Source RCON client used by the dev command bar to talk to the local test server."""

from __future__ import annotations

import socket
import struct

SERVERDATA_AUTH = 3
SERVERDATA_EXECCOMMAND = 2


class RconError(RuntimeError):
    pass


class RconClient:
    def __init__(self, host: str, port: int, password: str, timeout: float = 5.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self._request_id = 0
        request_id = self._send(SERVERDATA_AUTH, password)
        reply_id, _ = self._read()
        if reply_id == -1 or reply_id != request_id:
            self.sock.close()
            raise RconError("RCON authentication failed: check the password in Settings and server.properties")

    def _send(self, packet_type: int, body: str) -> int:
        self._request_id += 1
        payload = struct.pack("<ii", self._request_id, packet_type) + body.encode("utf-8") + b"\x00\x00"
        self.sock.sendall(struct.pack("<i", len(payload)) + payload)
        return self._request_id

    def _recv_exact(self, size: int) -> bytes:
        data = bytearray()
        while len(data) < size:
            chunk = self.sock.recv(size - len(data))
            if not chunk:
                raise RconError("RCON connection closed")
            data.extend(chunk)
        return bytes(data)

    def _read(self) -> tuple[int, str]:
        (length,) = struct.unpack("<i", self._recv_exact(4))
        packet = self._recv_exact(length)
        request_id, _packet_type = struct.unpack("<ii", packet[:8])
        return request_id, packet[8:-2].decode("utf-8", errors="replace")

    def command(self, command: str) -> str:
        request_id = self._send(SERVERDATA_EXECCOMMAND, command.lstrip("/"))
        reply_id, body = self._read()
        if reply_id != request_id:
            raise RconError("Unexpected RCON reply")
        return body

    def close(self) -> None:
        self.sock.close()

    def __enter__(self) -> "RconClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
