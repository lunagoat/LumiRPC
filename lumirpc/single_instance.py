"""Single-instance Unix socket server/client for focusing or controlling a running GUI."""

from __future__ import annotations

import json
import os
import socket
import threading
from pathlib import Path
from typing import Any, Callable


def instance_socket_path() -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    runtime_path = Path(runtime)
    if runtime_path.is_dir():
        return runtime_path / "lumirpc-instance.sock"
    return Path("/tmp") / f"lumirpc-instance-{os.getuid()}.sock"


def send_to_existing_instance(command: dict[str, Any], timeout: float = 1.5) -> bool:
    """Send a JSON command to an already-running LumiRPC instance.

    Returns True if an existing instance accepted the command, False otherwise.
    """
    sock_path = instance_socket_path()
    if not sock_path.exists():
        return False

    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect(str(sock_path))
        payload = (json.dumps(command) + "\n").encode("utf-8")
        sock.sendall(payload)
        return True
    except OSError:
        return False
    finally:
        try:
            sock.close()
        except OSError:
            pass


class SingleInstanceServer:
    """Listens on a local Unix socket to accept commands from subsequent invocations."""

    def __init__(self, on_command: Callable[[dict[str, Any]], None]) -> None:
        self._on_command = on_command
        self._path = instance_socket_path()
        self._sock: socket.socket | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        try:
            if self._path.exists():
                self._path.unlink()
        except OSError:
            pass

        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.bind(str(self._path))
            os.chmod(self._path, 0o600)
            sock.listen(5)
            sock.settimeout(0.5)
        except OSError:
            sock.close()
            return False

        self._sock = sock
        self._stop.clear()
        self._thread = threading.Thread(target=self._serve, name="lumirpc-instance", daemon=True)
        self._thread.start()
        return True

    def _serve(self) -> None:
        while not self._stop.is_set() and self._sock is not None:
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            with conn:
                conn.settimeout(1.0)
                try:
                    raw = conn.recv(8192).decode("utf-8").strip()
                    if raw:
                        data = json.loads(raw)
                        if isinstance(data, dict):
                            self._on_command(data)
                except Exception:
                    pass

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        try:
            if self._path.exists():
                self._path.unlink()
        except OSError:
            pass
