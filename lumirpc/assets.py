"""Discord public API helpers for fetching application metadata and Rich Presence assets."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field


DISCORD_API_BASE = "https://discord.com/api/v10"
DISCORD_CDN_BASE = "https://cdn.discordapp.com"
USER_AGENT = "LumiRPC/0.1.0 (+https://github.com/lunagoat/LumiRPC)"


@dataclass
class DiscordAsset:
    """An uploaded Rich Presence image asset on a Discord application."""

    id: str
    name: str
    type: int = 1

    def image_url(self, client_id: str, size: int = 256) -> str:
        return f"{DISCORD_CDN_BASE}/app-assets/{client_id}/{self.id}.png?size={size}"


@dataclass
class DiscordAppInfo:
    """Public RPC metadata for a Discord application."""

    client_id: str
    name: str = ""
    icon: str = ""
    description: str = ""
    assets: list[DiscordAsset] = field(default_factory=list)

    @property
    def icon_url(self) -> str:
        if self.client_id and self.icon:
            return f"{DISCORD_CDN_BASE}/app-icons/{self.client_id}/{self.icon}.png?size=256"
        return ""

    def resolve_image_url(self, key_or_url: str) -> str:
        """Resolve an asset key or direct http(s) URL into a displayable image URL."""
        val = key_or_url.strip()
        if not val:
            return ""
        lower = val.lower()
        if lower.startswith("http://") or lower.startswith("https://"):
            return val
        for asset in self.assets:
            if asset.name == val:
                return asset.image_url(self.client_id)
        return ""


def _http_get_json(url: str, timeout: float = 8.0) -> object:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_application_info(client_id: str, timeout: float = 8.0) -> DiscordAppInfo:
    """Fetch public RPC app info and uploaded Rich Presence assets from Discord.

    No bot token or authentication is required — these are the same public
    endpoints used by Discord clients and CustomRP.
    """
    cid = client_id.strip()
    if not cid or not cid.isdigit():
        raise ValueError("Client ID must be a numeric Discord Application ID.")

    info = DiscordAppInfo(client_id=cid)

    try:
        rpc_data = _http_get_json(f"{DISCORD_API_BASE}/oauth2/applications/{cid}/rpc", timeout=timeout)
        if isinstance(rpc_data, dict):
            info.name = str(rpc_data.get("name") or "")
            info.icon = str(rpc_data.get("icon") or "")
            info.description = str(rpc_data.get("description") or "")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise ValueError(f"Discord application '{cid}' was not found.") from exc
        raise RuntimeError(f"Discord API returned HTTP {exc.code}.") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error contacting Discord API: {exc.reason}") from exc

    try:
        assets_data = _http_get_json(f"{DISCORD_API_BASE}/oauth2/applications/{cid}/assets", timeout=timeout)
        if isinstance(assets_data, list):
            for item in assets_data:
                if isinstance(item, dict) and item.get("name") and item.get("id"):
                    info.assets.append(
                        DiscordAsset(
                            id=str(item["id"]),
                            name=str(item["name"]),
                            type=int(item.get("type", 1) or 1),
                        )
                    )
            info.assets.sort(key=lambda a: a.name.lower())
    except Exception:
        # Assets fetch is best-effort; app info itself already succeeded
        pass

    return info
