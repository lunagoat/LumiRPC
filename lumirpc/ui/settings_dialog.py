"""Settings modal dialog for LumiRPC."""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from lumirpc.autostart import is_autostart_enabled
from lumirpc.ipc import discover_ipc_sockets
from lumirpc.models import AppSettings


class SettingsDialog(QDialog):
    """Configures appearance, system tray, XDG autostart, and Discord IPC socket."""

    def __init__(self, settings: AppSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("LumiRPC Settings")
        self.setMinimumWidth(460)
        self._settings = AppSettings.from_dict(settings.to_dict())
        self._build_ui()
        self._load_values()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(14)

        # Appearance & Desktop section
        desk_card = QFrame()
        desk_card.setObjectName("SectionCard")
        desk_layout = QVBoxLayout(desk_card)
        desk_layout.setContentsMargins(14, 12, 14, 12)
        desk_layout.setSpacing(10)

        lbl_app = QLabel("Appearance & Desktop")
        lbl_app.setObjectName("SectionTitle")
        desk_layout.addWidget(lbl_app)

        form1 = QFormLayout()
        form1.setSpacing(8)
        self._theme_combo = QComboBox()
        self._theme_combo.addItem("Dark (Discord)", "dark")
        self._theme_combo.addItem("Light", "light")
        form1.addRow("Theme:", self._theme_combo)
        desk_layout.addLayout(form1)

        self._autostart_cb = QCheckBox("Start LumiRPC on login (XDG Autostart)")
        self._start_min_cb = QCheckBox("Start minimized to system tray")
        self._min_tray_cb = QCheckBox("Minimize to tray when minimizing window")
        self._close_tray_cb = QCheckBox("Keep running in tray when closing window")

        for cb in (self._autostart_cb, self._start_min_cb, self._min_tray_cb, self._close_tray_cb):
            desk_layout.addWidget(cb)

        layout.addWidget(desk_card)

        # Discord Connection section
        conn_card = QFrame()
        conn_card.setObjectName("SectionCard")
        conn_layout = QVBoxLayout(conn_card)
        conn_layout.setContentsMargins(14, 12, 14, 12)
        conn_layout.setSpacing(10)

        lbl_conn = QLabel("Discord IPC Connection")
        lbl_conn.setObjectName("SectionTitle")
        conn_layout.addWidget(lbl_conn)

        self._auto_connect_cb = QCheckBox("Auto-connect active preset on startup")
        self._auto_switch_cb = QCheckBox("Automatically update presence when switching presets")
        conn_layout.addWidget(self._auto_connect_cb)
        conn_layout.addWidget(self._auto_switch_cb)

        form2 = QFormLayout()
        form2.setSpacing(8)

        self._reconnect_spin = QSpinBox()
        self._reconnect_spin.setRange(2, 120)
        self._reconnect_spin.setSuffix(" s")
        form2.addRow("Reconnect retry interval:", self._reconnect_spin)

        sock_row = QHBoxLayout()
        sock_row.setSpacing(6)
        self._socket_combo = QComboBox()
        self._socket_combo.setEditable(True)
        refresh_btn = QPushButton("Scan")
        refresh_btn.setFixedWidth(64)
        refresh_btn.clicked.connect(self._populate_sockets)
        sock_row.addWidget(self._socket_combo, 1)
        sock_row.addWidget(refresh_btn)
        form2.addRow("IPC Socket:", sock_row)

        conn_layout.addLayout(form2)

        hint = QLabel(
            "Leave IPC Socket on Auto-detect unless running multiple Discord clients "
            "(e.g. Vesktop + Discord Canary)."
        )
        hint.setObjectName("MutedLabel")
        hint.setWordWrap(True)
        conn_layout.addWidget(hint)

        layout.addWidget(conn_card)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _populate_sockets(self) -> None:
        current_data = self._selected_socket_path()
        self._socket_combo.clear()
        self._socket_combo.addItem("Auto-detect (Recommended)", "")

        sockets = discover_ipc_sockets()
        for sock in sockets:
            self._socket_combo.addItem(sock.label, sock.path)

        if current_data:
            idx = self._socket_combo.findData(current_data)
            if idx >= 0:
                self._socket_combo.setCurrentIndex(idx)
            else:
                self._socket_combo.setEditText(current_data)
        else:
            self._socket_combo.setCurrentIndex(0)

    def _selected_socket_path(self) -> str:
        idx = self._socket_combo.currentIndex()
        if idx >= 0 and self._socket_combo.itemText(idx) == self._socket_combo.currentText():
            return str(self._socket_combo.itemData(idx) or "")
        text = self._socket_combo.currentText().strip()
        if text.startswith("Auto-detect"):
            return ""
        return text

    def _load_values(self) -> None:
        idx = self._theme_combo.findData(self._settings.theme)
        self._theme_combo.setCurrentIndex(max(0, idx))

        self._autostart_cb.setChecked(self._settings.autostart or is_autostart_enabled())
        self._start_min_cb.setChecked(self._settings.start_minimized)
        self._min_tray_cb.setChecked(self._settings.minimize_to_tray)
        self._close_tray_cb.setChecked(self._settings.close_to_tray)
        self._auto_connect_cb.setChecked(self._settings.auto_connect)
        self._auto_switch_cb.setChecked(self._settings.auto_update_on_switch)
        self._reconnect_spin.setValue(self._settings.reconnect_interval)

        self._populate_sockets()
        if self._settings.ipc_socket_path:
            idx = self._socket_combo.findData(self._settings.ipc_socket_path)
            if idx >= 0:
                self._socket_combo.setCurrentIndex(idx)
            else:
                self._socket_combo.setEditText(self._settings.ipc_socket_path)

    def result_settings(self) -> AppSettings:
        return AppSettings(
            theme=str(self._theme_combo.currentData() or "dark"),
            auto_connect=self._auto_connect_cb.isChecked(),
            start_minimized=self._start_min_cb.isChecked(),
            minimize_to_tray=self._min_tray_cb.isChecked(),
            close_to_tray=self._close_tray_cb.isChecked(),
            autostart=self._autostart_cb.isChecked(),
            reconnect_interval=int(self._reconnect_spin.value()),
            ipc_socket_path=self._selected_socket_path(),
            auto_update_on_switch=self._auto_switch_cb.isChecked(),
        )
