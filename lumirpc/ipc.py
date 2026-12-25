"""Pure-Python Discord IPC client and background manager for Linux.

Supports native Discord, Vesktop, Equibop, ArmCord, Legcord, arrpc,
Flatpak Discord/Vesktop/Equibop, and Snap Discord sockets.
"""

from __future__ import annotations

import json
import os
import select
import socket
import stat
import struct
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from lumirpc.models import DiscordUser, Preset

OP_HANDSHAKE = 0
OP_FRAME = 1
OP_CLOSE = 2
OP_PING = 3
OP_PONG = 4


class DiscordIPCError(Exception):
    """Raised when Discord IPC communication fails."""


@dataclass
class DiscoveredSocket:
    """A discovered Linux Unix domain socket for Discord IPC."""

    path: str
    source: str
    slot: int

    @property
    def label(self) -> str:
        return f"{self.source} (#{self.slot}) — {self.path}"


def _candidate_socket_dirs() -> list[tuple[Path, str]]:
    """Return ordered list of (directory, source_label) where Discord IPC sockets live."""
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    runtime_path = Path(runtime)

    dirs: list[tuple[Path, str]] = [
        (runtime_path, "Native / Vesktop"),
        (runtime_path / "app" / "com.discordapp.Discord", "Flatpak Discord"),
        (runtime_path / "app" / "dev.vencord.Vesktop", "Flatpak Vesktop"),
        (runtime_path / "app" / "org.equicord.equibop", "Flatpak Equibop"),
        (runtime_path / "app" / "com.discordapp.DiscordCanary", "Flatpak Canary"),
        (runtime_path / "snap.discord", "Snap Discord"),
    ]

    for env_var in ("TMPDIR", "TMP", "TEMP"):
        val = os.environ.get(env_var)
        if val:
            dirs.append((Path(val), f"${env_var}"))

    dirs.append((Path("/tmp"), "/tmp"))

    # Deduplicate while preserving priority order
    seen: set[Path] = set()
    unique: list[tuple[Path, str]] = []
    for directory, label in dirs:
        try:
            resolved = directory.resolve()
        except OSError:
            resolved = directory
        if resolved not in seen:
            seen.add(resolved)
            unique.append((directory, label))
    return unique


def discover_ipc_sockets() -> list[DiscoveredSocket]:
    """Scan standard Linux paths for active Discord IPC Unix sockets."""
    found: list[DiscoveredSocket] = []
    seen_paths: set[str] = set()

    for directory, label in _candidate_socket_dirs():
        if not directory.is_dir():
            continue
        for slot in range(10):
            candidate = directory / f"discord-ipc-{slot}"
            path_str = str(candidate)
            if path_str in seen_paths:
                continue
            try:
                st = candidate.stat()
            except OSError:
                continue
            if stat.S_ISSOCK(st.st_mode):
                seen_paths.add(path_str)
                found.append(DiscoveredSocket(path=path_str, source=label, slot=slot))
    return found


def encode_frame(opcode: int, payload: dict[str, Any]) -> bytes:
    """Encode an IPC frame: little-endian <II header (opcode, length) + UTF-8 JSON."""
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return struct.pack("<II", opcode, len(raw)) + raw


def decode_header(data: bytes) -> tuple[int, int]:
    """Decode an 8-byte IPC header into (opcode, length)."""
    if len(data) != 8:
        raise DiscordIPCError(f"Expected 8-byte IPC header, got {len(data)} bytes.")
    return struct.unpack("<II", data)


class DiscordIPCClient:
    """Synchronous Unix-socket client for the Discord Rich Presence IPC protocol."""

    def __init__(self, timeout: float = 5.0) -> None:
        self._sock: socket.socket | None = None
        self._timeout = timeout
        self.socket_path: str = ""
        self.client_id: str = ""
        self.user: DiscordUser | None = None

    @property
    def is_connected(self) -> bool:
        return self._sock is not None

    def _recv_exact(self, n: int, timeout: float | None = None) -> bytes:
        if self._sock is None:
            raise DiscordIPCError("Not connected to Discord IPC.")
        if timeout is not None:
            self._sock.settimeout(timeout)
        buf = bytearray()
        while len(buf) < n:
            try:
                chunk = self._sock.recv(n - len(buf))
            except socket.timeout as exc:
                raise DiscordIPCError("Timed out waiting for Discord IPC response.") from exc
            except OSError as exc:
                raise DiscordIPCError(f"IPC read error: {exc}") from exc
            if not chunk:
                raise DiscordIPCError("Discord closed the IPC connection.")
            buf.extend(chunk)
        return bytes(buf)

    def send_frame(self, opcode: int, payload: dict[str, Any]) -> None:
        if self._sock is None:
            raise DiscordIPCError("Not connected to Discord IPC.")
        frame = encode_frame(opcode, payload)
        try:
            self._sock.sendall(frame)
        except OSError as exc:
            raise DiscordIPCError(f"IPC write error: {exc}") from exc

    def read_frame(self, timeout: float | None = None) -> tuple[int, dict[str, Any]]:
        header = self._recv_exact(8, timeout=timeout or self._timeout)
        opcode, length = decode_header(header)
        if length > 4 * 1024 * 1024:
            raise DiscordIPCError(f"Refusing oversized IPC frame ({length} bytes).")
        body = self._recv_exact(length, timeout=timeout or self._timeout)
        try:
            data = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DiscordIPCError(f"Invalid JSON in Discord IPC response: {exc}") from exc
        if not isinstance(data, dict):
            raise DiscordIPCError("Unexpected non-object JSON from Discord IPC.")
        return opcode, data

    def connect(self, client_id: str, socket_path: str = "") -> DiscordUser:
        """Connect to Discord IPC and complete the v1 handshake."""
        self.close()
        client_id = client_id.strip()
        if not client_id:
            raise DiscordIPCError("Client ID is required to connect.")

        candidates: list[str]
        if socket_path.strip():
            candidates = [socket_path.strip()]
        else:
            discovered = discover_ipc_sockets()
            candidates = [d.path for d in discovered]

        if not candidates:
            raise DiscordIPCError(
                "No Discord IPC socket found. Make sure Discord (or Vesktop/Equibop) is running."
            )

        last_err: Exception | None = None
        for path in candidates:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.settimeout(self._timeout)
            try:
                sock.connect(path)
                self._sock = sock
                self.socket_path = path
                self.client_id = client_id

                self.send_frame(OP_HANDSHAKE, {"v": 1, "client_id": client_id})
                opcode, response = self.read_frame(timeout=self._timeout)

                if opcode == OP_CLOSE:
                    msg = response.get("message") or f"code {response.get('code', '?')}"
                    raise DiscordIPCError(f"Discord rejected handshake: {msg}")

                if response.get("evt") == "ERROR":
                    err_data = response.get("data") or {}
                    msg = err_data.get("message") or "Unknown Discord RPC error"
                    raise DiscordIPCError(f"Discord error: {msg}")

                if response.get("evt") != "READY":
                    raise DiscordIPCError(
                        f"Unexpected handshake response: {response.get('evt') or response}"
                    )

                user_data = (response.get("data") or {}).get("user") or {}
                self.user = DiscordUser(
                    id=str(user_data.get("id") or ""),
                    username=str(user_data.get("username") or ""),
                    global_name=str(user_data.get("global_name") or ""),
                    discriminator=str(user_data.get("discriminator") or "0"),
                    avatar=str(user_data.get("avatar") or ""),
                )
                return self.user
            except Exception as exc:
                last_err = exc
                if self._sock is not sock:
                    try:
                        sock.close()
                    except OSError:
                        pass
                self.close()
                # If an explicit path was specified, don't loop further
                if socket_path.strip():
                    break

        raise DiscordIPCError(str(last_err) if last_err else "Could not connect to Discord IPC.")

    def set_activity(self, activity: dict[str, Any] | None, pid: int | None = None) -> dict[str, Any]:
        """Send SET_ACTIVITY (or clear activity when activity is None)."""
        nonce = str(uuid.uuid4())
        args: dict[str, Any] = {"pid": os.getpid() if pid is None else pid}
        if activity is not None:
            args["activity"] = activity

        self.send_frame(
            OP_FRAME,
            {
                "cmd": "SET_ACTIVITY",
                "args": args,
                "nonce": nonce,
            },
        )

        # Read until we receive the matching nonce (ignoring unsolicited events/pings)
        deadline = time.monotonic() + self._timeout
        while time.monotonic() < deadline:
            remaining = max(0.1, deadline - time.monotonic())
            opcode, data = self.read_frame(timeout=remaining)
            if opcode == OP_CLOSE:
                msg = data.get("message") or f"code {data.get('code', '?')}"
                raise DiscordIPCError(f"Discord closed IPC: {msg}")
            if opcode == OP_PING:
                self.send_frame(OP_PONG, data)
                continue
            if data.get("nonce") == nonce:
                if data.get("evt") == "ERROR":
                    err = (data.get("data") or {}).get("message") or "Failed to set activity"
                    raise DiscordIPCError(f"Discord rejected activity: {err}")
                return data
        raise DiscordIPCError("Timed out waiting for SET_ACTIVITY acknowledgement.")

    def clear_activity(self) -> dict[str, Any]:
        """Clear the active Rich Presence without disconnecting."""
        return self.set_activity(None)

    def poll_health(self) -> bool:
        """Non-blocking check for socket closure or incoming PING/CLOSE frames."""
        if self._sock is None:
            return False
        try:
            readable, _, errored = select.select([self._sock], [], [self._sock], 0.0)
            if errored:
                return False
            if readable:
                opcode, data = self.read_frame(timeout=1.0)
                if opcode == OP_CLOSE:
                    return False
                if opcode == OP_PING:
                    self.send_frame(OP_PONG, data)
            return True
        except Exception:
            return False

    def close(self) -> None:
        """Send OP_CLOSE (best-effort) and close the socket."""
        sock = self._sock
        self._sock = None
        self.user = None
        if sock is not None:
            try:
                sock.sendall(encode_frame(OP_CLOSE, {}))
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass


@dataclass
class RPCStatusEvent:
    """Status update emitted by DiscordRPCManager."""

    state: str  # "disconnected" | "connecting" | "connected" | "reconnecting" | "error"
    message: str
    user: DiscordUser | None = None
    socket_path: str = ""
    connected_at: float | None = None
    updated_at: float | None = None


class DiscordRPCManager:
    """Thread-safe controller handling connection, presence updates, and auto-reconnect."""

    def __init__(
        self,
        on_status: Callable[[RPCStatusEvent], None] | None = None,
        reconnect_interval: int = 5,
    ) -> None:
        self._on_status = on_status
        self._reconnect_interval = max(2, reconnect_interval)
        self._client = DiscordIPCClient()
        self._lock = threading.Lock()
        self._wakeup = threading.Event()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._want_connected = False
        self._dirty = False
        self._preset: Preset | None = None
        self._socket_path: str = ""
        self._connected_at: float | None = None
        self._updated_at: float | None = None
        self._app_started_at: float = time.time()

    @property
    def is_connected(self) -> bool:
        with self._lock:
            return self._client.is_connected

    @property
    def want_connected(self) -> bool:
        with self._lock:
            return self._want_connected

    @property
    def connected_at(self) -> float | None:
        with self._lock:
            return self._connected_at

    @property
    def updated_at(self) -> float | None:
        with self._lock:
            return self._updated_at

    def set_reconnect_interval(self, seconds: int) -> None:
        with self._lock:
            self._reconnect_interval = max(2, int(seconds))

    def _emit(self, state: str, message: str) -> None:
        if self._on_status is None:
            return
        with self._lock:
            event = RPCStatusEvent(
                state=state,
                message=message,
                user=self._client.user,
                socket_path=self._client.socket_path,
                connected_at=self._connected_at,
                updated_at=self._updated_at,
            )
        try:
            self._on_status(event)
        except Exception:
            pass

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="lumirpc-ipc", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        with self._lock:
            self._want_connected = False
            self._dirty = False
        self._stop_event.set()
        self._wakeup.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        with self._lock:
            self._disconnect_locked(clear_first=True)

    def connect_or_update(self, preset: Preset, socket_path: str = "") -> None:
        """Connect (if disconnected or client_id/socket changed) and apply preset."""
        self.start()
        with self._lock:
            self._preset = Preset.from_dict(preset.to_dict())
            self._socket_path = socket_path
            self._want_connected = True
            self._dirty = True
        self._wakeup.set()

    def disconnect(self) -> None:
        """Clear Rich Presence and close IPC connection."""
        with self._lock:
            self._want_connected = False
            self._dirty = False
            self._disconnect_locked(clear_first=True)
        self._wakeup.set()
        self._emit("disconnected", "Disconnected from Discord.")

    def _disconnect_locked(self, clear_first: bool = False) -> None:
        if clear_first and self._client.is_connected:
            try:
                self._client.clear_activity()
            except Exception:
                pass
        self._client.close()
        self._connected_at = None
        self._updated_at = None

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            self._wakeup.clear()

            with self._lock:
                want = self._want_connected
                dirty = self._dirty
                preset = self._preset
                target_socket = self._socket_path
                reconnect_delay = self._reconnect_interval
                connected = self._client.is_connected
                cur_client_id = self._client.client_id
                cur_socket = self._client.socket_path

            if not want:
                if connected:
                    with self._lock:
                        self._disconnect_locked(clear_first=True)
                    self._emit("disconnected", "Disconnected from Discord.")
                self._wakeup.wait(timeout=1.0)
                continue

            if preset is None:
                self._wakeup.wait(timeout=1.0)
                continue

            need_reconnect = (
                not connected
                or cur_client_id != preset.client_id.strip()
                or (target_socket.strip() and cur_socket != target_socket.strip())
            )

            if need_reconnect:
                if connected:
                    with self._lock:
                        self._disconnect_locked(clear_first=True)

                self._emit("connecting", f"Connecting to Discord (App {preset.client_id.strip()})…")
                try:
                    user = self._client.connect(preset.client_id, socket_path=target_socket)
                    now = time.time()
                    with self._lock:
                        self._connected_at = now
                        self._updated_at = now
                    payload = preset.to_activity_payload(
                        connected_at=now,
                        updated_at=now,
                        app_started_at=self._app_started_at,
                        now=now,
                    )
                    self._client.set_activity(payload)
                    with self._lock:
                        self._dirty = False
                    self._emit(
                        "connected",
                        f"Connected as {user.display_name} ({user.handle or user.id})",
                    )
                except DiscordIPCError as exc:
                    with self._lock:
                        self._disconnect_locked(clear_first=False)
                    self._emit(
                        "reconnecting",
                        f"{exc} Retrying in {reconnect_delay}s…",
                    )
                    self._wakeup.wait(timeout=reconnect_delay)
                continue

            # Already connected: push update if dirty, otherwise check socket health
            if dirty:
                now = time.time()
                with self._lock:
                    conn_at = self._connected_at or now
                    self._updated_at = now
                payload = preset.to_activity_payload(
                    connected_at=conn_at,
                    updated_at=now,
                    app_started_at=self._app_started_at,
                    now=now,
                )
                try:
                    self._client.set_activity(payload)
                    with self._lock:
                        self._dirty = False
                    self._emit("connected", f"Presence updated ({preset.name}).")
                except DiscordIPCError as exc:
                    with self._lock:
                        self._disconnect_locked(clear_first=False)
                    self._emit(
                        "reconnecting",
                        f"Connection lost: {exc}. Reconnecting in {reconnect_delay}s…",
                    )
                    self._wakeup.wait(timeout=reconnect_delay)
                continue

            # Periodic health poll while idle
            healthy = self._client.poll_health()
            if not healthy:
                with self._lock:
                    self._disconnect_locked(clear_first=False)
                self._emit(
                    "reconnecting",
                    f"Discord IPC closed. Reconnecting in {reconnect_delay}s…",
                )
                self._wakeup.wait(timeout=reconnect_delay)
                continue

            self._wakeup.wait(timeout=1.5)
