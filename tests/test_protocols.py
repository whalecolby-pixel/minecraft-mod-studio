"""JDWP and RCON clients against tiny in-process fake servers."""

import socket
import struct
import threading

from modstudio.core import jdwp
from modstudio.core.rcon import RconClient


def _serve_once(handler):
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]

    def run():
        conn, _ = server.accept()
        try:
            handler(conn)
        finally:
            conn.close()
            server.close()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return port, thread


def _recv(conn, n):
    data = b""
    while len(data) < n:
        chunk = conn.recv(n - len(data))
        if not chunk:
            raise ConnectionError
        data += chunk
    return data


def test_jdwp_hotswap(tmp_path):
    classes = tmp_path / "classes"
    (classes / "com/example").mkdir(parents=True)
    loaded = classes / "com/example/Foo.class"
    loaded.write_bytes(b"\xca\xfe\xba\xbeFOO")
    unloaded = classes / "com/example/Bar.class"
    unloaded.write_bytes(b"\xca\xfe\xba\xbeBAR")
    redefined = {}

    def handler(conn):
        assert _recv(conn, 14) == jdwp.HANDSHAKE
        conn.sendall(jdwp.HANDSHAKE)
        while True:
            try:
                header = _recv(conn, 11)
            except ConnectionError:
                return
            length, pid, _flags, cmd_set, cmd = struct.unpack(">IIBBB", header)
            body = _recv(conn, length - 11)
            if (cmd_set, cmd) == (1, 7):
                reply = struct.pack(">5i", 8, 8, 8, 8, 8)
            elif (cmd_set, cmd) == (1, 2):
                sig = body[4:].decode()
                if sig == "Lcom/example/Foo;":
                    reply = struct.pack(">I", 1) + b"\x01" + struct.pack(">Q", 42) + struct.pack(">I", 7)
                else:
                    reply = struct.pack(">I", 0)
            elif (cmd_set, cmd) == (1, 18):
                count = struct.unpack(">I", body[:4])[0]
                ref = struct.unpack(">Q", body[4:12])[0]
                size = struct.unpack(">I", body[12:16])[0]
                redefined[ref] = body[16:16 + size]
                assert count == 1
                reply = b""
            else:
                reply = b""
            conn.sendall(struct.pack(">IIBH", 11 + len(reply), pid, 0x80, 0) + reply)

    port, thread = _serve_once(handler)
    result = jdwp.hotswap(port, classes, [loaded, unloaded])
    thread.join(2)
    assert result.redefined == ["com.example.Foo"]
    assert result.not_loaded == ["com.example.Bar"]
    assert redefined == {42: b"\xca\xfe\xba\xbeFOO"}


def test_rcon_auth_and_command():
    def read_packet(conn):
        (length,) = struct.unpack("<i", _recv(conn, 4))
        data = _recv(conn, length)
        rid, ptype = struct.unpack("<ii", data[:8])
        return rid, ptype, data[8:-2].decode()

    def send_packet(conn, rid, ptype, body):
        payload = struct.pack("<ii", rid, ptype) + body.encode() + b"\x00\x00"
        conn.sendall(struct.pack("<i", len(payload)) + payload)

    def handler(conn):
        rid, ptype, body = read_packet(conn)
        assert ptype == 3 and body == "secret"
        send_packet(conn, rid, 2, "")
        rid, ptype, body = read_packet(conn)
        assert body == "time set day"
        send_packet(conn, rid, 0, "Set the time to 1000")

    port, thread = _serve_once(handler)
    with RconClient("127.0.0.1", port, "secret") as rcon:
        assert rcon.command("/time set day") == "Set the time to 1000"
    thread.join(2)
