"""Unit tests for ConfigStore preset persistence, import/export, and autostart."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from lumirpc.autostart import is_autostart_enabled, set_autostart
from lumirpc.models import Preset
from lumirpc.storage import ConfigStore


class TestConfigStore(unittest.TestCase):
    def test_load_save_crud_and_import_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            store = ConfigStore(path=cfg_path)
            store.load()
            self.assertEqual(len(store.presets), 1)
            self.assertEqual(store.active_preset.name, "Default")

            # Cannot delete the sole preset
            self.assertFalse(store.delete_preset(store.active_preset.id))

            p2 = store.create_preset("Gaming")
            p2.client_id = "111222333444555666"
            p2.details = "Playing Hollow Knight"
            store.upsert_preset(p2)
            store.save()

            # Reload from disk
            reloaded = ConfigStore(path=cfg_path)
            reloaded.load()
            self.assertEqual(len(reloaded.presets), 2)
            self.assertEqual(reloaded.active_preset.name, "Gaming")
            self.assertEqual(reloaded.active_preset.details, "Playing Hollow Knight")
            self.assertIn("111222333444555666", reloaded.recent_client_ids)

            # Export and re-import (auto-deduplicates name)
            export_file = Path(tmp) / "gaming.json"
            reloaded.export_preset(reloaded.active_preset, export_file)
            imported = reloaded.import_preset(export_file)
            self.assertEqual(imported.name, "Gaming (2)")
            self.assertEqual(imported.details, "Playing Hollow Knight")

            # Delete preset
            self.assertTrue(reloaded.delete_preset(imported.id))
            self.assertEqual(len(reloaded.presets), 2)

    def test_xdg_autostart_toggle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            prev = os.environ.get("XDG_CONFIG_HOME")
            os.environ["XDG_CONFIG_HOME"] = tmp
            try:
                self.assertFalse(is_autostart_enabled())
                path = set_autostart(True, minimized=True)
                self.assertTrue(path.exists())
                self.assertTrue(is_autostart_enabled())
                content = path.read_text(encoding="utf-8")
                self.assertIn("Name=LumiRPC", content)
                self.assertIn("--minimized", content)

                set_autostart(False)
                self.assertFalse(is_autostart_enabled())
            finally:
                if prev is None:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                else:
                    os.environ["XDG_CONFIG_HOME"] = prev


if __name__ == "__main__":
    unittest.main()
