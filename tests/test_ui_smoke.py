"""Offscreen PyQt6 UI smoke test ensuring compact LumiMainWindow and popup instantiate cleanly."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from lumirpc.models import ActivityType, TimestampMode
from lumirpc.storage import ConfigStore
from lumirpc.ui.main_window import LumiMainWindow
from lumirpc.ui.settings_dialog import SettingsDialog


class TestUISmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication(["lumirpc-test"])

    def test_main_window_and_settings_dialog(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ConfigStore(path=Path(tmp) / "config.json")
            store.load()
            win = LumiMainWindow(store)
            try:
                win._client_id_edit.setText("123456789012345678")
                win._name_edit.setText("LumiRPC")
                win._details_edit.setText("Editing in LumiRPC")
                win._state_edit.setText("Testing UI")
                win._party_size_spin.setValue(3)
                # Party max automatically stays >= party size
                self.assertEqual(win._party_max_spin.value(), 3)

                win._activity_type_combo.setCurrentIndex(
                    win._activity_type_combo.findData(int(ActivityType.LISTENING))
                )
                win._ts_radios[TimestampMode.CUSTOM].setChecked(True)
                self.assertTrue(win._custom_start_dt.isEnabled())
                self.assertFalse(win._custom_end_dt.isEnabled())
                win._end_enabled_cb.setChecked(True)
                self.assertTrue(win._custom_end_dt.isEnabled())

                win._btn1_label.setText("Repo")
                win._btn1_url.setText("https://github.com/lunagoat/LumiRPC")

                collected = win._collect_preset_from_form()
                self.assertEqual(collected.validate(), [])
                self.assertEqual(collected.activity_name, "LumiRPC")
                self.assertEqual(collected.details, "Editing in LumiRPC")
                self.assertEqual(collected.activity_type, int(ActivityType.LISTENING))
                self.assertTrue(collected.custom_end_enabled)

                # Toggle optional live preview popup
                win._toggle_preview_popup(True)
                self.assertIsNotNone(win._preview_popup)
                win._toggle_preview_popup(False)

                # Switch theme to light and back to dark
                win._apply_theme("light")
                win._apply_theme("dark")

                # Instantiate SettingsDialog
                dlg = SettingsDialog(store.settings, win)
                res = dlg.result_settings()
                self.assertEqual(res.theme, "dark")
                dlg.close()
            finally:
                win._shutdown()
                win.close()


if __name__ == "__main__":
    unittest.main()
