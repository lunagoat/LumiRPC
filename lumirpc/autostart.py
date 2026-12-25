"""XDG autostart desktop entry management (~/.config/autostart/lumirpc.desktop)."""

from __future__ import annotations

import os
import shlex
import shutil
import sys
from pathlib import Path


def autostart_file_path() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "autostart" / "lumirpc.desktop"


def resolve_exec_command(minimized: bool = True) -> str:
    """Resolve the best command to launch LumiRPC on login."""
    binary = shutil.which("lumirpc")
    local_bin = Path.home() / ".local" / "bin" / "lumirpc"
    if binary:
        cmd = [binary]
    elif local_bin.exists():
        cmd = [str(local_bin)]
    else:
        cmd = [sys.executable, "-m", "lumirpc"]

    if minimized:
        cmd.append("--minimized")
    return " ".join(shlex.quote(part) for part in cmd)


def is_autostart_enabled() -> bool:
    return autostart_file_path().exists()


def set_autostart(enabled: bool, minimized: bool = True) -> Path:
    """Enable or disable XDG autostart for LumiRPC."""
    path = autostart_file_path()
    if not enabled:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        return path

    path.parent.mkdir(parents=True, exist_ok=True)
    exec_cmd = resolve_exec_command(minimized=minimized)
    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=LumiRPC\n"
        "Comment=Custom Discord Rich Presence manager for Linux\n"
        f"Exec={exec_cmd}\n"
        "Icon=lumirpc\n"
        "Terminal=false\n"
        "Categories=Network;Utility;\n"
        "StartupNotify=false\n"
        "X-GNOME-Autostart-enabled=true\n"
    )
    path.write_text(content, encoding="utf-8")
    return path
