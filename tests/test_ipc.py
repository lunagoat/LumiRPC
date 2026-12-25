"""Unit and integration tests for the pure-Python Discord IPC client."""

from __future__ import annotations

import json
import os
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any

from lumirpc.ipc import (
    OP_CLOSE,
    OP_FRAME,
    OP_HANDSHAKE,
    OP_PING,
    OP_PONG,
    DiscordIPCClient,
    DiscordIPCError,
    DiscordRPCManager,
    RPCStatusEvent,
    decode_header,
    encode_frame,
)
from lumirpc.models import Preset


class _MockDiscordIPCServer:
    """Minimal Unix-socket mock of Discord's IPC server for protocol testing."""

    def __init__(self, sock_path: str) -> None:
        self.sock_path = sock_path
        self.received_frames: list[tuple[int, dict[str, Any]]] = []
        self._stop = threading.Event()
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.bind(sock_path)
        self._sock.listen(4)
        self._sock.settimeout(0.2)
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2.0)
        self._sock.close()
        if os.path.exists(self.sock_path):
            os.unlink(self.sock_path)

    def _recv_exact(self, conn: socket.socket, n: int) -> bytes | None:
        buf = bytearray()
        while len(buf) < n:
            chunk = conn.recv(n - len(buf))
            if not chunk:
                return None
            buf.extend(chunk)
        return bytes(buf)

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            with conn:
                conn.settimeout(1.0)
                while not self._stop.is_set():
                    try:
                        hdr = self._recv_exact(conn, 8)
                    except socket.timeout:
                        continue
                    except OSError:
                        break
                    if not hdr:
                        break
                    op, length = decode_header(hdr)
                    body = self._recv_exact(conn, length)
                    if body is None:
                        break
                    payload = json.loads(body.decode("utf-8"))
                    self.received_frames.append((op, payload))

                    if op == OP_HANDSHAKE:
                        conn.sendall(
                            encode_frame(
                                OP_FRAME,
                                {
                                    "cmd": "DISPATCH",
                                    "evt": "READY",
                                    "data": {
                                        "v": 1,
                                        "user": {
                                            "id": "999888777",
                                            "username": "luna",
                                            "global_name": "Luna",
                                            "discriminator": "0",
                                            "avatar": "abc123",
                                        },
                                    },
                                },
                            )
                        )
                    elif op == OP_FRAME and payload.get("cmd") == "SET_ACTIVITY":
                        # First send a PING to verify client answers PONG before reading ack
                        conn.sendall(encode_frame(OP_PING, {"ping": 1}))
                        conn.sendall(
                            encode_frame(
                                OP_FRAME,
                                {
                                    "cmd": "SET_ACTIVITY",
                                    "nonce": payload.get("nonce"),
                                    "data": payload.get("args", {}).get("activity"),
                                },
                            )
                        )
                    elif op == OP_CLOSE:
                        break


class TestDiscordIPCProtocol(unittest.TestCase):
    def test_frame_encode_decode(self) -> None:
        raw = encode_frame(OP_HANDSHAKE, {"v": 1, "client_id": "123"})
        op, length = decode_header(raw[:8])
        self.assertEqual(op, OP_HANDSHAKE)
        self.assertEqual(length, len(raw) - 8)
        self.assertEqual(json.loads(raw[8:].decode("utf-8")), {"v": 1, "client_id": "123"})

    def test_client_handshake_set_and_clear_activity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sock_path = str(Path(tmp) / "discord-ipc-0")
            server = _MockDiscordIPCServer(sock_path)
            server.start()
            try:
                client = DiscordIPCClient(timeout=3.0)
                user = client.connect("123456789012345678", socket_path=sock_path)
                self.assertEqual(user.display_name, "Luna")
                self.assertEqual(user.handle, "@luna")

                resp = client.set_activity({"type": 0, "details": "Testing LumiRPC"})
                self.assertEqual(resp["cmd"], "SET_ACTIVITY")

                client.clear_activity()
                client.close()

                ops = [op for op, _ in server.received_frames]
                self.assertIn(OP_HANDSHAKE, ops)
                self.assertIn(OP_FRAME, ops)
                self.assertIn(OP_PONG, ops)
            finally:
                server.stop()

    def test_manager_background_connect_and_disconnect(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sock_path = str(Path(tmp) / "discord-ipc-0")
            server = _MockDiscordIPCServer(sock_path)
            server.start()
            events: list[RPCStatusEvent] = []
            connected_evt = threading.Event()

            def on_status(ev: RPCStatusEvent) -> None:
                events.append(ev)
                if ev.state == "connected":
                    connected_evt.set()

            manager = DiscordRPCManager(on_status=on_status, reconnect_interval=2)
            try:
                preset = Preset(
                    name="Test",
                    client_id="123456789012345678",
                    details="Running test suite",
                )
                manager.connect_or_update(preset, socket_path=sock_path)
                self.assertTrue(connected_evt.wait(timeout=3.0), f"Events: {events}")
                self.assertTrue(manager.is_connected)

                manager.disconnect()
                time.sleep(0.1)
                self.assertFalse(manager.is_connected)
            finally:
                manager.stop()
                server.stop()

    def test_missing_socket_raises(self) -> None:
        client = DiscordIPCClient(timeout=1.0)
        with self.assertRaises(DiscordIPCError):
            client.connect("123456789012345678", socket_path="/nonexistent/discord-ipc-99")


if __name__ == "__main__":
    unittest.main()
