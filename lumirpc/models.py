"""Data models, validation, and Discord Rich Presence payload building."""

from __future__ import annotations

import datetime as dt
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum, IntEnum
from typing import Any


class ActivityType(IntEnum):
    """Discord Rich Presence activity types supported over IPC."""

    PLAYING = 0
    LISTENING = 2
    WATCHING = 3
    COMPETING = 5

    @property
    def label(self) -> str:
        return {
            ActivityType.PLAYING: "Playing",
            ActivityType.LISTENING: "Listening to",
            ActivityType.WATCHING: "Watching",
            ActivityType.COMPETING: "Competing in",
        }[self]

    @property
    def preview_header(self) -> str:
        return {
            ActivityType.PLAYING: "Playing",
            ActivityType.LISTENING: "Listening to",
            ActivityType.WATCHING: "Watching",
            ActivityType.COMPETING: "Competing in",
        }[self]


class StatusDisplayType(IntEnum):
    """Controls which text Discord prioritizes in member list status lines."""

    NAME = 0
    STATE = 1
    DETAILS = 2

    @property
    def label(self) -> str:
        return {
            StatusDisplayType.NAME: "Application Name (Default)",
            StatusDisplayType.STATE: "State Text",
            StatusDisplayType.DETAILS: "Details Text",
        }[self]


class TimestampMode(str, Enum):
    """How Rich Presence timestamps are computed."""

    NONE = "none"
    SINCE_CONNECT = "since_connect"
    SINCE_UPDATE = "since_update"
    LOCAL_TIME = "local_time"
    CUSTOM_START = "custom_start"
    CUSTOM_COUNTDOWN = "custom_countdown"
    CUSTOM_RANGE = "custom_range"

    @property
    def label(self) -> str:
        return {
            TimestampMode.NONE: "None",
            TimestampMode.SINCE_CONNECT: "Since Connected (Elapsed)",
            TimestampMode.SINCE_UPDATE: "Since Presence Updated (Elapsed)",
            TimestampMode.LOCAL_TIME: "Local Time (Since Midnight)",
            TimestampMode.CUSTOM_START: "Custom Start Time (Elapsed)",
            TimestampMode.CUSTOM_COUNTDOWN: "Countdown Duration (Remaining)",
            TimestampMode.CUSTOM_RANGE: "Custom Start & End (Progress)",
        }[self]


def _is_valid_http_url(url: str) -> bool:
    u = url.strip().lower()
    return u.startswith("http://") or u.startswith("https://")


def _clean(value: str) -> str:
    return value.strip()


@dataclass
class Preset:
    """A saved Discord Rich Presence configuration preset."""

    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    name: str = "Default"
    client_id: str = ""
    app_name: str = ""
    activity_type: int = int(ActivityType.PLAYING)
    status_display_type: int = int(StatusDisplayType.NAME)

    details: str = ""
    details_url: str = ""
    state: str = ""
    state_url: str = ""

    party_size: int = 0
    party_max: int = 0

    timestamp_mode: str = TimestampMode.NONE.value
    # Unix epoch seconds for custom start/end modes
    custom_start_ts: int = 0
    custom_end_ts: int = 0
    # Seconds remaining from update time when using CUSTOM_COUNTDOWN
    countdown_seconds: int = 3600

    large_image: str = ""
    large_text: str = ""
    large_url: str = ""
    small_image: str = ""
    small_text: str = ""
    small_url: str = ""

    button1_label: str = ""
    button1_url: str = ""
    button2_label: str = ""
    button2_url: str = ""

    def validate(self) -> list[str]:
        """Return a list of human-readable validation errors (empty if valid)."""
        errors: list[str] = []

        cid = _clean(self.client_id)
        if not cid:
            errors.append("Application / Client ID is required.")
        elif not cid.isdigit() or len(cid) < 15:
            errors.append("Client ID must be a valid numeric Discord Application ID.")

        for field_name, val, max_len in [
            ("Details", self.details, 128),
            ("State", self.state, 128),
            ("Large Image Text", self.large_text, 128),
            ("Small Image Text", self.small_text, 128),
        ]:
            s = _clean(val)
            if s:
                if len(s) < 2:
                    errors.append(f"{field_name} must be at least 2 characters (or empty).")
                elif len(s) > max_len:
                    errors.append(f"{field_name} cannot exceed {max_len} characters.")

        for field_name, val in [
            ("Details URL", self.details_url),
            ("State URL", self.state_url),
            ("Large Image URL", self.large_url),
            ("Small Image URL", self.small_url),
        ]:
            s = _clean(val)
            if s:
                if not _is_valid_http_url(s):
                    errors.append(f"{field_name} must start with http:// or https://.")
                elif len(s) > 256:
                    errors.append(f"{field_name} cannot exceed 256 characters.")

        if _clean(self.details_url) and not _clean(self.details):
            errors.append("Details URL requires Details text to be set.")
        if _clean(self.state_url) and not _clean(self.state):
            errors.append("State URL requires State text to be set.")
        if _clean(self.large_url) and not _clean(self.large_image):
            errors.append("Large Image URL requires a Large Image key or URL.")
        if _clean(self.small_url) and not _clean(self.small_image):
            errors.append("Small Image URL requires a Small Image key or URL.")

        if self.party_size < 0 or self.party_max < 0:
            errors.append("Party size and max cannot be negative.")
        elif (self.party_size > 0) != (self.party_max > 0):
            errors.append("Both Party Size and Party Max must be set (or both 0).")
        elif self.party_size > self.party_max:
            errors.append("Party Size cannot be greater than Party Max.")
        elif self.party_size > 0 and not _clean(self.state):
            errors.append("Party info requires State text to be set so Discord renders it.")

        for idx, (label, url) in enumerate(
            [(self.button1_label, self.button1_url), (self.button2_label, self.button2_url)],
            start=1,
        ):
            lbl = _clean(label)
            u = _clean(url)
            if lbl or u:
                if not lbl:
                    errors.append(f"Button {idx} needs a label.")
                elif len(lbl) > 32:
                    errors.append(f"Button {idx} label cannot exceed 32 characters.")
                if not u:
                    errors.append(f"Button {idx} needs a URL.")
                elif not _is_valid_http_url(u):
                    errors.append(f"Button {idx} URL must start with http:// or https://.")
                elif len(u) > 512:
                    errors.append(f"Button {idx} URL cannot exceed 512 characters.")

        mode = self.timestamp_mode
        if mode == TimestampMode.CUSTOM_RANGE.value:
            if self.custom_start_ts > 0 and self.custom_end_ts > 0:
                if self.custom_end_ts <= self.custom_start_ts:
                    errors.append("Custom End Time must be after Custom Start Time.")
        elif mode == TimestampMode.CUSTOM_COUNTDOWN.value:
            if self.countdown_seconds <= 0:
                errors.append("Countdown duration must be greater than 0 seconds.")

        return errors

    def compute_timestamps(
        self,
        *,
        connected_at: float | None = None,
        updated_at: float | None = None,
        now: float | None = None,
    ) -> dict[str, int] | None:
        """Calculate the Discord `timestamps` object for the configured mode."""
        now_ts = time.time() if now is None else now
        try:
            mode = TimestampMode(self.timestamp_mode)
        except ValueError:
            mode = TimestampMode.NONE

        if mode == TimestampMode.NONE:
            return None
        if mode == TimestampMode.SINCE_CONNECT:
            start = int(connected_at if connected_at is not None else now_ts)
            return {"start": start}
        if mode == TimestampMode.SINCE_UPDATE:
            start = int(updated_at if updated_at is not None else now_ts)
            return {"start": start}
        if mode == TimestampMode.LOCAL_TIME:
            local_dt = dt.datetime.fromtimestamp(now_ts)
            midnight = local_dt.replace(hour=0, minute=0, second=0, microsecond=0)
            return {"start": int(midnight.timestamp())}
        if mode == TimestampMode.CUSTOM_START:
            start = self.custom_start_ts if self.custom_start_ts > 0 else int(now_ts)
            return {"start": int(start)}
        if mode == TimestampMode.CUSTOM_COUNTDOWN:
            base = updated_at if updated_at is not None else now_ts
            dur = max(1, int(self.countdown_seconds))
            return {"start": int(base), "end": int(base + dur)}
        if mode == TimestampMode.CUSTOM_RANGE:
            ts: dict[str, int] = {}
            if self.custom_start_ts > 0:
                ts["start"] = int(self.custom_start_ts)
            if self.custom_end_ts > 0:
                ts["end"] = int(self.custom_end_ts)
            return ts or None
        return None

    def to_activity_payload(
        self,
        *,
        connected_at: float | None = None,
        updated_at: float | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        """Build the `activity` dictionary for Discord IPC `SET_ACTIVITY`."""
        activity: dict[str, Any] = {
            "type": int(self.activity_type),
        }

        if int(self.status_display_type) in (1, 2):
            activity["status_display_type"] = int(self.status_display_type)

        details = _clean(self.details)
        if details:
            activity["details"] = details
            details_url = _clean(self.details_url)
            if details_url:
                activity["details_url"] = details_url

        state = _clean(self.state)
        if state:
            activity["state"] = state
            state_url = _clean(self.state_url)
            if state_url:
                activity["state_url"] = state_url

        timestamps = self.compute_timestamps(
            connected_at=connected_at,
            updated_at=updated_at,
            now=now,
        )
        if timestamps:
            activity["timestamps"] = timestamps

        assets: dict[str, str] = {}
        if _clean(self.large_image):
            assets["large_image"] = _clean(self.large_image)
        if _clean(self.large_text):
            assets["large_text"] = _clean(self.large_text)
        if _clean(self.large_url) and _clean(self.large_image):
            assets["large_url"] = _clean(self.large_url)
        if _clean(self.small_image):
            assets["small_image"] = _clean(self.small_image)
        if _clean(self.small_text):
            assets["small_text"] = _clean(self.small_text)
        if _clean(self.small_url) and _clean(self.small_image):
            assets["small_url"] = _clean(self.small_url)
        if assets:
            activity["assets"] = assets

        if self.party_size > 0 and self.party_max >= self.party_size:
            activity["party"] = {
                "id": f"lumirpc-{self.id}",
                "size": [int(self.party_size), int(self.party_max)],
            }

        buttons: list[dict[str, str]] = []
        for lbl, url in [
            (_clean(self.button1_label), _clean(self.button1_url)),
            (_clean(self.button2_label), _clean(self.button2_url)),
        ]:
            if lbl and url:
                buttons.append({"label": lbl, "url": url})
        if buttons:
            activity["buttons"] = buttons

        return activity

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "client_id": self.client_id,
            "app_name": self.app_name,
            "activity_type": int(self.activity_type),
            "status_display_type": int(self.status_display_type),
            "details": self.details,
            "details_url": self.details_url,
            "state": self.state,
            "state_url": self.state_url,
            "party_size": int(self.party_size),
            "party_max": int(self.party_max),
            "timestamp_mode": self.timestamp_mode,
            "custom_start_ts": int(self.custom_start_ts),
            "custom_end_ts": int(self.custom_end_ts),
            "countdown_seconds": int(self.countdown_seconds),
            "large_image": self.large_image,
            "large_text": self.large_text,
            "large_url": self.large_url,
            "small_image": self.small_image,
            "small_text": self.small_text,
            "small_url": self.small_url,
            "button1_label": self.button1_label,
            "button1_url": self.button1_url,
            "button2_label": self.button2_label,
            "button2_url": self.button2_url,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Preset":
        return cls(
            id=str(data.get("id") or uuid.uuid4().hex[:12]),
            name=str(data.get("name") or "Untitled"),
            client_id=str(data.get("client_id") or ""),
            app_name=str(data.get("app_name") or ""),
            activity_type=int(data.get("activity_type", ActivityType.PLAYING)),
            status_display_type=int(data.get("status_display_type", StatusDisplayType.NAME)),
            details=str(data.get("details") or ""),
            details_url=str(data.get("details_url") or ""),
            state=str(data.get("state") or ""),
            state_url=str(data.get("state_url") or ""),
            party_size=int(data.get("party_size", 0) or 0),
            party_max=int(data.get("party_max", 0) or 0),
            timestamp_mode=str(data.get("timestamp_mode") or TimestampMode.NONE.value),
            custom_start_ts=int(data.get("custom_start_ts", 0) or 0),
            custom_end_ts=int(data.get("custom_end_ts", 0) or 0),
            countdown_seconds=int(data.get("countdown_seconds", 3600) or 3600),
            large_image=str(data.get("large_image") or ""),
            large_text=str(data.get("large_text") or ""),
            large_url=str(data.get("large_url") or ""),
            small_image=str(data.get("small_image") or ""),
            small_text=str(data.get("small_text") or ""),
            small_url=str(data.get("small_url") or ""),
            button1_label=str(data.get("button1_label") or ""),
            button1_url=str(data.get("button1_url") or ""),
            button2_label=str(data.get("button2_label") or ""),
            button2_url=str(data.get("button2_url") or ""),
        )


@dataclass
class AppSettings:
    """User preferences persisted alongside presets."""

    theme: str = "dark"  # "dark" | "light"
    auto_connect: bool = False
    start_minimized: bool = False
    minimize_to_tray: bool = True
    close_to_tray: bool = True
    autostart: bool = False
    reconnect_interval: int = 5
    ipc_socket_path: str = ""  # empty = auto-detect
    auto_update_on_switch: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "theme": self.theme,
            "auto_connect": self.auto_connect,
            "start_minimized": self.start_minimized,
            "minimize_to_tray": self.minimize_to_tray,
            "close_to_tray": self.close_to_tray,
            "autostart": self.autostart,
            "reconnect_interval": int(self.reconnect_interval),
            "ipc_socket_path": self.ipc_socket_path,
            "auto_update_on_switch": self.auto_update_on_switch,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppSettings":
        return cls(
            theme=str(data.get("theme") or "dark"),
            auto_connect=bool(data.get("auto_connect", False)),
            start_minimized=bool(data.get("start_minimized", False)),
            minimize_to_tray=bool(data.get("minimize_to_tray", True)),
            close_to_tray=bool(data.get("close_to_tray", True)),
            autostart=bool(data.get("autostart", False)),
            reconnect_interval=max(2, int(data.get("reconnect_interval", 5) or 5)),
            ipc_socket_path=str(data.get("ipc_socket_path") or ""),
            auto_update_on_switch=bool(data.get("auto_update_on_switch", True)),
        )


@dataclass
class DiscordUser:
    """Metadata of the Discord user returned by IPC READY dispatch."""

    id: str = ""
    username: str = ""
    global_name: str = ""
    discriminator: str = "0"
    avatar: str = ""

    @property
    def display_name(self) -> str:
        return self.global_name or self.username or "Discord User"

    @property
    def handle(self) -> str:
        if self.discriminator and self.discriminator != "0":
            return f"{self.username}#{self.discriminator}"
        return f"@{self.username}" if self.username else ""

    @property
    def avatar_url(self) -> str:
        if self.id and self.avatar:
            ext = "gif" if self.avatar.startswith("a_") else "png"
            return f"https://cdn.discordapp.com/avatars/{self.id}/{self.avatar}.{ext}?size=128"
        return ""
