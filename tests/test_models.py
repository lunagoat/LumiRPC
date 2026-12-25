"""Unit tests for Preset validation, timestamps, and Discord activity payload generation."""

from __future__ import annotations

import datetime as dt
import unittest

from lumirpc.models import (
    ActivityType,
    AppSettings,
    Preset,
    StatusDisplayType,
    TimestampMode,
)


class TestPresetValidation(unittest.TestCase):
    def test_valid_full_preset(self) -> None:
        preset = Preset(
            name="Coding",
            client_id="123456789012345678",
            activity_name="LumiRPC",
            activity_type=int(ActivityType.PLAYING),
            status_display_type=int(StatusDisplayType.DETAILS),
            details="Building LumiRPC",
            details_url="https://github.com/lunagoat/LumiRPC",
            state="On Linux",
            state_url="https://archlinux.org",
            party_size=2,
            party_max=4,
            timestamp_mode=TimestampMode.SINCE_CONNECT.value,
            large_image="https://example.com/large.png",
            large_text="LumiRPC Logo",
            large_url="https://example.com",
            small_image="linux_icon",
            small_text="Hyprland",
            small_url="https://hyprland.org",
            button1_label="GitHub",
            button1_url="https://github.com/lunagoat/LumiRPC",
            button2_label="Website",
            button2_url="https://example.com",
        )
        self.assertEqual(preset.validate(), [])

    def test_invalid_client_id_and_buttons(self) -> None:
        preset = Preset(
            client_id="abc",
            button1_label="OnlyLabel",
            button1_url="",
            button2_label="BadUrl",
            button2_url="ftp://not-http.example",
            party_size=5,
            party_max=2,
        )
        errors = preset.validate()
        self.assertTrue(any("ID must be a valid" in e for e in errors))
        self.assertTrue(any("Button 1 needs a URL" in e for e in errors))
        self.assertTrue(any("Button 2 URL must start" in e for e in errors))
        self.assertTrue(any("Party size cannot be greater" in e for e in errors))

    def test_party_zero_is_ignored_without_error(self) -> None:
        preset = Preset(
            client_id="123456789012345678",
            party_size=0,
            party_max=1,
        )
        self.assertEqual(preset.validate(), [])
        payload = preset.to_activity_payload(now=1700000000)
        self.assertNotIn("party", payload)

    def test_single_char_strings_are_padded(self) -> None:
        preset = Preset(
            client_id="123456789012345678",
            details="X",
            state="Y",
        )
        self.assertEqual(preset.validate(), [])
        payload = preset.to_activity_payload(now=1700000000)
        self.assertEqual(payload["details"], "X ")
        self.assertEqual(payload["state"], "Y ")


class TestPayloadAndTimestamps(unittest.TestCase):
    def test_payload_omits_empty_fields(self) -> None:
        preset = Preset(
            id="p1",
            client_id="123456789012345678",
            activity_type=int(ActivityType.LISTENING),
            details="Lo-fi Beats",
        )
        payload = preset.to_activity_payload(now=1700000000)
        self.assertEqual(payload, {"type": 2, "details": "Lo-fi Beats"})

    def test_payload_includes_all_modern_fields(self) -> None:
        preset = Preset(
            id="abc",
            client_id="123456789012345678",
            activity_name="Custom Title",
            activity_type=int(ActivityType.WATCHING),
            status_display_type=int(StatusDisplayType.STATE),
            details="Anime Night",
            details_url="https://example.com/details",
            state="Episode 4",
            state_url="https://example.com/state",
            party_size=1,
            party_max=5,
            timestamp_mode=TimestampMode.CUSTOM.value,
            custom_start_ts=1700000000,
            custom_end_enabled=True,
            custom_end_ts=1700000600,
            large_image="poster",
            large_text="Poster Tooltip",
            large_url="https://example.com/poster",
            small_image="badge",
            small_text="HD",
            small_url="https://example.com/badge",
            button1_label="Watch",
            button1_url="https://example.com/watch",
        )
        payload = preset.to_activity_payload(now=1700000000)
        self.assertEqual(payload["type"], 3)
        self.assertEqual(payload["name"], "Custom Title")
        self.assertEqual(payload["status_display_type"], 1)
        self.assertEqual(payload["details_url"], "https://example.com/details")
        self.assertEqual(payload["state_url"], "https://example.com/state")
        self.assertEqual(payload["timestamps"], {"start": 1700000000, "end": 1700000600})
        self.assertEqual(payload["party"], {"id": "lumirpc-abc", "size": [1, 5]})
        self.assertEqual(
            payload["assets"],
            {
                "large_image": "poster",
                "large_text": "Poster Tooltip",
                "large_url": "https://example.com/poster",
                "small_image": "badge",
                "small_text": "HD",
                "small_url": "https://example.com/badge",
            },
        )
        self.assertEqual(
            payload["buttons"],
            [{"label": "Watch", "url": "https://example.com/watch"}],
        )

    def test_since_app_start_and_local_time(self) -> None:
        p_app = Preset(timestamp_mode=TimestampMode.SINCE_APP_START.value)
        self.assertEqual(p_app.compute_timestamps(app_started_at=1700000123), {"start": 1700000123})

        p_local = Preset(timestamp_mode=TimestampMode.LOCAL_TIME.value)
        sample = dt.datetime(2026, 6, 15, 14, 30, 0).timestamp()
        ts = p_local.compute_timestamps(now=sample)
        expected_midnight = int(dt.datetime(2026, 6, 15, 0, 0, 0).timestamp())
        self.assertEqual(ts, {"start": expected_midnight})

    def test_settings_roundtrip(self) -> None:
        s = AppSettings(theme="light", auto_connect=True, reconnect_interval=10)
        restored = AppSettings.from_dict(s.to_dict())
        self.assertEqual(restored, s)


if __name__ == "__main__":
    unittest.main()
