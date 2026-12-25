"""Command-line argument parsing and headless Discord RPC runner."""

from __future__ import annotations

import argparse
import signal
import sys
import time
from pathlib import Path

from lumirpc import __app_name__, __version__
from lumirpc.ipc import DiscordRPCManager, RPCStatusEvent, discover_ipc_sockets
from lumirpc.single_instance import send_to_existing_instance
from lumirpc.storage import ConfigStore, default_config_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lumirpc",
        description="LumiRPC — Custom Discord Rich Presence manager for Linux.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{__app_name__} {__version__}",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=default_config_path(),
        help="Path to config.json (default: ~/.config/lumirpc/config.json)",
    )
    parser.add_argument(
        "--minimized",
        action="store_true",
        help="Start minimized to the system tray.",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run without GUI (keeps Rich Presence active in the terminal).",
    )
    parser.add_argument(
        "--preset",
        type=str,
        default="",
        help="Select and activate a saved preset by name.",
    )
    parser.add_argument(
        "--disconnect",
        action="store_true",
        help="Tell an already-running LumiRPC instance to disconnect.",
    )
    parser.add_argument(
        "--list-presets",
        action="store_true",
        help="Print saved preset names and exit.",
    )
    parser.add_argument(
        "--list-sockets",
        action="store_true",
        help="Detect available Discord IPC sockets on this system and exit.",
    )
    return parser


def run_headless(store: ConfigStore, preset_name: str = "") -> int:
    """Run LumiRPC in headless terminal mode without Qt."""
    if preset_name:
        preset = store.get_by_name(preset_name)
        if preset is None:
            print(f"Error: preset '{preset_name}' not found.", file=sys.stderr)
            return 1
    else:
        preset = store.active_preset

    errors = preset.validate()
    if errors:
        print(f"Preset '{preset.name}' has validation errors:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(f"LumiRPC {__version__} (headless) — Preset: {preset.name} (App {preset.client_id})")

    def on_status(ev: RPCStatusEvent) -> None:
        ts = time.strftime("%H:%M:%S")
        print(f"[{ts}] [{ev.state.upper()}] {ev.message}", flush=True)

    manager = DiscordRPCManager(
        on_status=on_status,
        reconnect_interval=store.settings.reconnect_interval,
    )

    stop_requested = False

    def handle_signal(signum: int, _frame: object) -> None:
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    manager.connect_or_update(preset, socket_path=store.settings.ipc_socket_path)
    try:
        while not stop_requested:
            time.sleep(0.25)
    finally:
        print("\nDisconnecting and clearing Rich Presence…", flush=True)
        manager.stop()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_sockets:
        sockets = discover_ipc_sockets()
        if not sockets:
            print("No active Discord IPC sockets found.")
            return 0
        for sock in sockets:
            print(sock.label)
        return 0

    store = ConfigStore(path=args.config)
    store.load()

    if args.list_presets:
        for preset in store.presets:
            marker = "*" if preset.id == store.active_preset_id else " "
            cid = preset.client_id or "(no Client ID)"
            print(f"{marker} {preset.name}  [Client ID: {cid}]")
        return 0

    if args.headless:
        return run_headless(store, preset_name=args.preset)

    # Check if an existing GUI instance is already running
    if args.disconnect:
        if send_to_existing_instance({"cmd": "disconnect"}):
            return 0
        print("No running LumiRPC instance found.", file=sys.stderr)
        return 1

    if args.preset:
        if send_to_existing_instance({"cmd": "preset", "name": args.preset}):
            return 0
    else:
        if not args.minimized and send_to_existing_instance({"cmd": "show"}):
            return 0

    # Launch PyQt6 desktop application
    from lumirpc.ui.main_window import run_gui

    return run_gui(
        store=store,
        start_minimized=args.minimized or store.settings.start_minimized,
        initial_preset_name=args.preset,
    )
