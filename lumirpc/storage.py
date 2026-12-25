"""XDG-compliant JSON configuration and preset persistence."""

from __future__ import annotations

import json
import os
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lumirpc.models import AppSettings, Preset, TimestampMode


CONFIG_VERSION = 1


def default_config_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "lumirpc"


def default_config_path() -> Path:
    return default_config_dir() / "config.json"


def _make_default_preset() -> Preset:
    return Preset(
        id="default",
        name="Default",
        client_id="",
        app_name="",
        details="Chilling on Linux",
        state="Using LumiRPC",
        timestamp_mode=TimestampMode.SINCE_CONNECT.value,
    )


@dataclass
class ConfigStore:
    """In-memory and on-disk store for LumiRPC presets and settings."""

    path: Path = field(default_factory=default_config_path)
    settings: AppSettings = field(default_factory=AppSettings)
    presets: list[Preset] = field(default_factory=list)
    active_preset_id: str = ""
    recent_client_ids: list[str] = field(default_factory=list)

    def load(self) -> None:
        if not self.path.exists():
            self.presets = [_make_default_preset()]
            self.active_preset_id = self.presets[0].id
            return

        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            self.presets = [_make_default_preset()]
            self.active_preset_id = self.presets[0].id
            return

        if not isinstance(raw, dict):
            self.presets = [_make_default_preset()]
            self.active_preset_id = self.presets[0].id
            return

        self.settings = AppSettings.from_dict(raw.get("settings") or {})

        loaded_presets: list[Preset] = []
        for item in raw.get("presets") or []:
            if isinstance(item, dict):
                loaded_presets.append(Preset.from_dict(item))
        if not loaded_presets:
            loaded_presets = [_make_default_preset()]
        self.presets = loaded_presets

        active_id = str(raw.get("active_preset_id") or "")
        if any(p.id == active_id for p in self.presets):
            self.active_preset_id = active_id
        else:
            self.active_preset_id = self.presets[0].id

        recents = raw.get("recent_client_ids") or []
        if isinstance(recents, list):
            self.recent_client_ids = [str(x).strip() for x in recents if str(x).strip()][:15]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data: dict[str, Any] = {
            "version": CONFIG_VERSION,
            "active_preset_id": self.active_preset_id,
            "settings": self.settings.to_dict(),
            "recent_client_ids": self.recent_client_ids[:15],
            "presets": [p.to_dict() for p in self.presets],
        }
        serialized = json.dumps(data, indent=2, ensure_ascii=False) + "\n"

        fd, tmp_path = tempfile.mkstemp(
            prefix=".lumirpc-cfg-",
            suffix=".tmp",
            dir=str(self.path.parent),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(serialized)
            os.replace(tmp_path, self.path)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    def record_client_id(self, client_id: str) -> None:
        cid = client_id.strip()
        if not cid or not cid.isdigit():
            return
        self.recent_client_ids = [cid] + [x for x in self.recent_client_ids if x != cid]
        self.recent_client_ids = self.recent_client_ids[:15]

    @property
    def active_preset(self) -> Preset:
        for preset in self.presets:
            if preset.id == self.active_preset_id:
                return preset
        if not self.presets:
            self.presets.append(_make_default_preset())
        self.active_preset_id = self.presets[0].id
        return self.presets[0]

    def get_by_id(self, preset_id: str) -> Preset | None:
        for preset in self.presets:
            if preset.id == preset_id:
                return preset
        return None

    def get_by_name(self, name: str) -> Preset | None:
        needle = name.strip().lower()
        for preset in self.presets:
            if preset.name.strip().lower() == needle:
                return preset
        return None

    def upsert_preset(self, preset: Preset) -> Preset:
        for idx, existing in enumerate(self.presets):
            if existing.id == preset.id:
                self.presets[idx] = preset
                break
        else:
            self.presets.append(preset)
        self.active_preset_id = preset.id
        self.record_client_id(preset.client_id)
        return preset

    def create_preset(self, name: str, base: Preset | None = None) -> Preset:
        if base is not None:
            data = base.to_dict()
            data["id"] = uuid.uuid4().hex[:12]
            data["name"] = name.strip() or "New Preset"
            preset = Preset.from_dict(data)
        else:
            preset = Preset(
                id=uuid.uuid4().hex[:12],
                name=name.strip() or "New Preset",
                client_id=self.active_preset.client_id if self.presets else "",
                app_name=self.active_preset.app_name if self.presets else "",
            )
        self.presets.append(preset)
        self.active_preset_id = preset.id
        return preset

    def delete_preset(self, preset_id: str) -> bool:
        if len(self.presets) <= 1:
            return False
        before = len(self.presets)
        self.presets = [p for p in self.presets if p.id != preset_id]
        if len(self.presets) == before:
            return False
        if self.active_preset_id == preset_id:
            self.active_preset_id = self.presets[0].id
        return True

    def export_preset(self, preset: Preset, dest: Path) -> None:
        payload = {
            "lumirpc_preset_version": 1,
            "preset": preset.to_dict(),
        }
        dest.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def import_preset(self, src: Path) -> Preset:
        raw = json.loads(src.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("preset"), dict):
            preset_data = dict(raw["preset"])
        elif isinstance(raw, dict) and ("client_id" in raw or "name" in raw or "details" in raw):
            preset_data = dict(raw)
        else:
            raise ValueError("File is not a valid LumiRPC preset JSON.")

        preset_data["id"] = uuid.uuid4().hex[:12]
        base_name = str(preset_data.get("name") or src.stem).strip() or "Imported"
        existing_names = {p.name.lower() for p in self.presets}
        name = base_name
        counter = 2
        while name.lower() in existing_names:
            name = f"{base_name} ({counter})"
            counter += 1
        preset_data["name"] = name

        preset = Preset.from_dict(preset_data)
        self.presets.append(preset)
        self.active_preset_id = preset.id
        self.record_client_id(preset.client_id)
        return preset
