"""Compact CustomRP-style desktop window, tray integration, and Qt runner for LumiRPC."""

from __future__ import annotations

import signal
import threading
import time
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QDateTime, QEvent, QObject, QStringListModel, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QAction, QActionGroup, QCloseEvent, QDesktopServices, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QCompleter,
    QDateTimeEdit,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QSpinBox,
    QStatusBar,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from lumirpc import __app_name__, __version__
from lumirpc.assets import DiscordAppInfo, fetch_application_info
from lumirpc.autostart import is_autostart_enabled, set_autostart
from lumirpc.icons import build_app_icon, build_tray_icon
from lumirpc.ipc import DiscordRPCManager, RPCStatusEvent, discover_ipc_sockets
from lumirpc.models import ActivityType, Preset, StatusDisplayType, TimestampMode
from lumirpc.single_instance import SingleInstanceServer
from lumirpc.storage import ConfigStore
from lumirpc.ui.preview import DiscordPreviewCard
from lumirpc.ui.settings_dialog import SettingsDialog
from lumirpc.ui.theme import build_stylesheet, get_palette


class _NoWheelSpinBox(QSpinBox):
    """Prevents accidental mouse-wheel changes unless focused."""

    def wheelEvent(self, event: Any) -> None:
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class _NoWheelComboBox(QComboBox):
    """Prevents accidental mouse-wheel changes unless focused."""

    def wheelEvent(self, event: Any) -> None:
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class _SignalBridge(QObject):
    """Marshals background thread callbacks onto the Qt GUI thread."""

    rpc_status = pyqtSignal(object)
    app_info_loaded = pyqtSignal(object, str)
    instance_command = pyqtSignal(dict)


class _PreviewPopup(QDialog):
    """Optional floating live Discord profile card preview window."""

    closed_signal = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{__app_name__} — Live Preview")
        self.setWindowIcon(build_app_icon())
        self.setFixedWidth(340)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        self.card = DiscordPreviewCard(self)
        layout.addWidget(self.card)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.closed_signal.emit()
        super().closeEvent(event)


def _make_divider() -> QFrame:
    line = QFrame()
    line.setObjectName("Divider")
    line.setFrameShape(QFrame.Shape.HLine)
    return line


class LumiMainWindow(QMainWindow):
    """Compact CustomRP-style main window for LumiRPC."""

    def __init__(self, store: ConfigStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._store = store
        self._loading_form = False
        self._quitting = False
        self._rpc_state = "disconnected"
        self._app_cache: dict[str, DiscordAppInfo] = {}
        self._tray: QSystemTrayIcon | None = None
        self._tray_status_action: QAction | None = None
        self._tray_connect_action: QAction | None = None
        self._tray_presets_menu: QMenu | None = None
        self._preview_popup: _PreviewPopup | None = None
        self._last_user = None
        self._last_conn_times: tuple[float | None, float | None] = (None, None)

        self.setWindowTitle(f"{__app_name__} {__version__}")
        self.setWindowIcon(build_app_icon())

        self._bridge = _SignalBridge(self)
        self._bridge.rpc_status.connect(self._on_rpc_status)
        self._bridge.app_info_loaded.connect(self._on_app_info_loaded)
        self._bridge.instance_command.connect(self._on_instance_command)

        self._rpc = DiscordRPCManager(
            on_status=self._bridge.rpc_status.emit,
            reconnect_interval=self._store.settings.reconnect_interval,
        )

        self._instance_server = SingleInstanceServer(self._bridge.instance_command.emit)
        self._instance_server.start()

        self._asset_fetch_timer = QTimer(self)
        self._asset_fetch_timer.setSingleShot(True)
        self._asset_fetch_timer.setInterval(500)
        self._asset_fetch_timer.timeout.connect(self._auto_fetch_assets_silent)

        self._build_menu_bar()
        self._build_ui()
        self._build_status_bar()
        self._setup_shortcuts()
        self._setup_tray()
        self._apply_theme(self._store.settings.theme)
        self._refresh_presets_menus()
        self._load_preset_into_form(self._store.active_preset)
        self._sync_action_buttons()

        self.adjustSize()
        self.setMinimumWidth(510)
        self.resize(540, self.sizeHint().height())

    # ------------------------------------------------------------------ Menu Bar

    def _build_menu_bar(self) -> None:
        mb = self.menuBar()
        assert mb is not None

        # File menu
        file_menu = mb.addMenu("File")
        assert file_menu is not None

        self._file_presets_menu = file_menu.addMenu("Presets")
        file_menu.addAction("Save Preset", QKeySequence("Ctrl+S"), self._save_current_preset)
        file_menu.addAction("New Preset…", self._new_preset)
        file_menu.addAction("Duplicate Preset…", self._duplicate_preset)
        file_menu.addAction("Rename Preset…", self._rename_preset)
        self._act_delete_preset = file_menu.addAction("Delete Preset", self._delete_preset)
        file_menu.addSeparator()
        file_menu.addAction("Import Preset…", self._import_preset)
        file_menu.addAction("Export Preset…", self._export_preset)
        file_menu.addSeparator()
        file_menu.addAction("Clear Fields", self._clear_presence_fields)
        file_menu.addAction("Quit", QKeySequence("Ctrl+Q"), self.quit_application)

        # Settings menu
        settings_menu = mb.addMenu("Settings")
        assert settings_menu is not None

        self._act_dark_mode = QAction("Dark Mode", self)
        self._act_dark_mode.setCheckable(True)
        self._act_dark_mode.triggered.connect(self._toggle_dark_mode)
        settings_menu.addAction(self._act_dark_mode)

        self._act_auto_connect = QAction("Auto-connect on Startup", self)
        self._act_auto_connect.setCheckable(True)
        self._act_auto_connect.triggered.connect(self._toggle_auto_connect)
        settings_menu.addAction(self._act_auto_connect)

        self._act_autostart = QAction("Start on Login (Autostart)", self)
        self._act_autostart.setCheckable(True)
        self._act_autostart.triggered.connect(self._toggle_autostart)
        settings_menu.addAction(self._act_autostart)

        self._act_close_tray = QAction("Keep Running in Tray on Close", self)
        self._act_close_tray.setCheckable(True)
        self._act_close_tray.triggered.connect(self._toggle_close_to_tray)
        settings_menu.addAction(self._act_close_tray)

        self._act_start_min = QAction("Start Minimized to Tray", self)
        self._act_start_min.setCheckable(True)
        self._act_start_min.triggered.connect(self._toggle_start_minimized)
        settings_menu.addAction(self._act_start_min)

        settings_menu.addSeparator()
        self._socket_menu = settings_menu.addMenu("Discord IPC Socket")
        assert self._socket_menu is not None
        self._socket_menu.aboutToShow.connect(self._rebuild_socket_menu)

        settings_menu.addSeparator()
        settings_menu.addAction("All Settings…", self._open_settings)

        # Help menu
        help_menu = mb.addMenu("Help")
        assert help_menu is not None

        self._act_preview = QAction("Live Preview Window", self)
        self._act_preview.setCheckable(True)
        self._act_preview.setShortcut(QKeySequence("Ctrl+P"))
        self._act_preview.triggered.connect(self._toggle_preview_popup)
        help_menu.addAction(self._act_preview)

        help_menu.addAction("Fetch App Assets", self._fetch_app_assets)
        help_menu.addAction(
            "Discord Developer Portal ↗",
            lambda: QDesktopServices.openUrl(QUrl("https://discord.com/developers/applications")),
        )
        help_menu.addSeparator()
        help_menu.addAction(f"About {__app_name__}", self._show_about)

        self._sync_settings_menu_checks()

    def _sync_settings_menu_checks(self) -> None:
        s = self._store.settings
        self._act_dark_mode.setChecked(s.theme != "light")
        self._act_auto_connect.setChecked(s.auto_connect)
        self._act_autostart.setChecked(s.autostart or is_autostart_enabled())
        self._act_close_tray.setChecked(s.close_to_tray)
        self._act_start_min.setChecked(s.start_minimized)

    def _rebuild_socket_menu(self) -> None:
        self._socket_menu.clear()
        group = QActionGroup(self._socket_menu)
        group.setExclusive(True)
        current = self._store.settings.ipc_socket_path

        auto_act = QAction("Auto-detect (Recommended)", self._socket_menu)
        auto_act.setCheckable(True)
        auto_act.setChecked(current == "")
        auto_act.triggered.connect(lambda: self._set_ipc_socket(""))
        group.addAction(auto_act)
        self._socket_menu.addAction(auto_act)

        sockets = discover_ipc_sockets()
        if sockets:
            self._socket_menu.addSeparator()
            for sock in sockets:
                act = QAction(sock.label, self._socket_menu)
                act.setCheckable(True)
                act.setChecked(current == sock.path)
                path = sock.path
                act.triggered.connect(lambda _c=False, p=path: self._set_ipc_socket(p))
                group.addAction(act)
                self._socket_menu.addAction(act)
        else:
            self._socket_menu.addSeparator()
            none_act = QAction("(No active Discord IPC sockets found)", self._socket_menu)
            none_act.setEnabled(False)
            self._socket_menu.addAction(none_act)

    def _set_ipc_socket(self, path: str) -> None:
        self._store.settings.ipc_socket_path = path
        self._store.save()
        if self._rpc.want_connected:
            self._connect_rpc()

    # ------------------------------------------------------------------ Main UI

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)

        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        form_host = QWidget()
        form_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        form_host.setMaximumWidth(720)

        h_center = QHBoxLayout()
        h_center.setContentsMargins(0, 0, 0, 0)
        h_center.setSpacing(0)
        h_center.addStretch(1)
        h_center.addWidget(form_host, 100)
        h_center.addStretch(1)
        outer.addLayout(h_center)
        outer.addStretch(1)

        root = QVBoxLayout(form_host)
        root.setContentsMargins(12, 8, 12, 10)
        root.setSpacing(6)

        # ---- Row 1: ID | Type | Display ----
        row1 = QHBoxLayout()
        row1.setSpacing(8)

        row1.addWidget(QLabel("ID"))
        self._client_id_edit = QLineEdit()
        self._client_id_edit.setPlaceholderText("Discord Application ID")
        self._client_id_edit.setToolTip(
            "Numeric Application ID from https://discord.com/developers/applications"
        )
        self._cid_completer_model = QStringListModel(self._store.recent_client_ids, self)
        cid_completer = QCompleter(self._cid_completer_model, self)
        cid_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._client_id_edit.setCompleter(cid_completer)
        self._client_id_edit.textChanged.connect(self._on_client_id_changed)
        row1.addWidget(self._client_id_edit, 3)

        row1.addWidget(QLabel("Type"))
        self._activity_type_combo = _NoWheelComboBox()
        for at in ActivityType:
            self._activity_type_combo.addItem(at.label, int(at))
        self._activity_type_combo.setMinimumWidth(112)
        self._activity_type_combo.currentIndexChanged.connect(self._on_form_edited)
        row1.addWidget(self._activity_type_combo, 2)

        row1.addWidget(QLabel("Display"))
        self._status_display_combo = _NoWheelComboBox()
        for sdt in StatusDisplayType:
            self._status_display_combo.addItem(sdt.label, int(sdt))
        self._status_display_combo.setMinimumWidth(86)
        self._status_display_combo.currentIndexChanged.connect(self._on_form_edited)
        row1.addWidget(self._status_display_combo, 1)

        root.addLayout(row1)
        root.addWidget(_make_divider())

        # ---- Section 2: Name, Details + URL, State + URL, Party ----
        sec2 = QGridLayout()
        sec2.setHorizontalSpacing(8)
        sec2.setVerticalSpacing(6)

        self._name_edit = QLineEdit()
        self._name_edit.setMaxLength(128)
        self._name_edit.setPlaceholderText("Optional custom activity name override")
        self._name_edit.textChanged.connect(self._on_form_edited)

        self._details_edit = QLineEdit()
        self._details_edit.setMaxLength(128)
        self._details_edit.textChanged.connect(self._on_form_edited)

        self._details_url_edit = QLineEdit()
        self._details_url_edit.setMaxLength(256)
        self._details_url_edit.setPlaceholderText("https://...")
        self._details_url_edit.textChanged.connect(self._on_form_edited)

        self._state_edit = QLineEdit()
        self._state_edit.setMaxLength(128)
        self._state_edit.textChanged.connect(self._on_form_edited)

        self._state_url_edit = QLineEdit()
        self._state_url_edit.setMaxLength(256)
        self._state_url_edit.setPlaceholderText("https://...")
        self._state_url_edit.textChanged.connect(self._on_form_edited)

        self._party_size_spin = _NoWheelSpinBox()
        self._party_size_spin.setRange(0, 99999)
        self._party_size_spin.setFixedWidth(74)
        self._party_size_spin.valueChanged.connect(self._on_party_size_changed)

        self._party_max_spin = _NoWheelSpinBox()
        self._party_max_spin.setRange(0, 99999)
        self._party_max_spin.setFixedWidth(74)
        self._party_max_spin.valueChanged.connect(self._on_party_max_changed)

        sec2.addWidget(QLabel("Name"), 0, 0)
        sec2.addWidget(self._name_edit, 0, 1, 1, 3)

        sec2.addWidget(QLabel("Details"), 1, 0)
        sec2.addWidget(self._details_edit, 1, 1)
        sec2.addWidget(QLabel("URL"), 1, 2)
        sec2.addWidget(self._details_url_edit, 1, 3)

        sec2.addWidget(QLabel("State"), 2, 0)
        sec2.addWidget(self._state_edit, 2, 1)
        sec2.addWidget(QLabel("URL"), 2, 2)
        sec2.addWidget(self._state_url_edit, 2, 3)

        party_row = QHBoxLayout()
        party_row.setContentsMargins(0, 0, 0, 0)
        party_row.setSpacing(8)
        party_row.addWidget(self._party_size_spin)
        party_row.addWidget(QLabel("of"))
        party_row.addWidget(self._party_max_spin)
        party_row.addStretch(1)

        sec2.addWidget(QLabel("Party"), 3, 0)
        sec2.addLayout(party_row, 3, 1, 1, 3)

        sec2.setColumnMinimumWidth(0, 52)
        sec2.setColumnStretch(1, 3)
        sec2.setColumnStretch(3, 2)
        root.addLayout(sec2)
        root.addWidget(_make_divider())

        # ---- Section 3: Timestamp (CustomRP radio buttons + Start / End) ----
        ts_col = QVBoxLayout()
        ts_col.setSpacing(2)
        lbl_ts = QLabel("Timestamp")
        lbl_ts.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        ts_col.addWidget(lbl_ts)

        self._ts_group = QButtonGroup(self)
        self._ts_radios: dict[TimestampMode, QRadioButton] = {}
        ts_options = [
            (TimestampMode.NONE, "None"),
            (TimestampMode.SINCE_CONNECT, "Since last connection"),
            (TimestampMode.SINCE_UPDATE, "Since last presence update"),
            (TimestampMode.SINCE_APP_START, "Since LumiRPC started"),
            (TimestampMode.LOCAL_TIME, "Your local time"),
            (TimestampMode.CUSTOM, "Custom timestamp"),
        ]
        for mode, text in ts_options:
            rb = QRadioButton(text)
            rb.toggled.connect(self._on_ts_radio_toggled)
            self._ts_group.addButton(rb)
            self._ts_radios[mode] = rb
            ts_col.addWidget(rb)

        ts_custom_row = QHBoxLayout()
        ts_custom_row.setSpacing(8)

        self._lbl_start = QLabel("Start")
        self._custom_start_dt = QDateTimeEdit()
        self._custom_start_dt.setCalendarPopup(True)
        self._custom_start_dt.setDisplayFormat("dd.MM.yyyy HH:mm:ss")
        self._custom_start_dt.setDateTime(QDateTime.currentDateTime())
        self._custom_start_dt.dateTimeChanged.connect(self._on_form_edited)

        self._end_enabled_cb = QCheckBox("End")
        self._end_enabled_cb.toggled.connect(self._on_ts_radio_toggled)

        self._custom_end_dt = QDateTimeEdit()
        self._custom_end_dt.setCalendarPopup(True)
        self._custom_end_dt.setDisplayFormat("dd.MM.yyyy HH:mm:ss")
        self._custom_end_dt.setDateTime(QDateTime.currentDateTime().addSecs(1800))
        self._custom_end_dt.dateTimeChanged.connect(self._on_form_edited)

        ts_custom_row.addWidget(self._lbl_start)
        ts_custom_row.addWidget(self._custom_start_dt, 1)
        ts_custom_row.addWidget(self._end_enabled_cb)
        ts_custom_row.addWidget(self._custom_end_dt, 1)
        ts_col.addLayout(ts_custom_row)

        root.addLayout(ts_col)
        root.addWidget(_make_divider())

        # ---- Section 4: Large Image | Small Image ----
        img_grid = QGridLayout()
        img_grid.setHorizontalSpacing(8)
        img_grid.setVerticalSpacing(6)

        lbl_large = QLabel("Large Image")
        lbl_large.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        lbl_small = QLabel("Small Image")
        lbl_small.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        img_grid.addWidget(lbl_large, 0, 1)
        img_grid.addWidget(lbl_small, 0, 3)

        self._large_img_combo = _NoWheelComboBox()
        self._large_img_combo.setEditable(True)
        self._large_img_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        if self._large_img_combo.lineEdit():
            self._large_img_combo.lineEdit().setPlaceholderText("Asset key or https://...")
            self._large_img_combo.lineEdit().textChanged.connect(self._on_form_edited)

        self._large_text_edit = QLineEdit()
        self._large_text_edit.setMaxLength(128)
        self._large_text_edit.textChanged.connect(self._on_form_edited)

        self._large_url_edit = QLineEdit()
        self._large_url_edit.setMaxLength(256)
        self._large_url_edit.textChanged.connect(self._on_form_edited)

        self._small_img_combo = _NoWheelComboBox()
        self._small_img_combo.setEditable(True)
        self._small_img_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        if self._small_img_combo.lineEdit():
            self._small_img_combo.lineEdit().setPlaceholderText("Asset key or https://...")
            self._small_img_combo.lineEdit().textChanged.connect(self._on_form_edited)

        self._small_text_edit = QLineEdit()
        self._small_text_edit.setMaxLength(128)
        self._small_text_edit.textChanged.connect(self._on_form_edited)

        self._small_url_edit = QLineEdit()
        self._small_url_edit.setMaxLength(256)
        self._small_url_edit.textChanged.connect(self._on_form_edited)

        img_grid.addWidget(QLabel("Key"), 1, 0)
        img_grid.addWidget(self._large_img_combo, 1, 1)
        img_grid.addWidget(QLabel("Key"), 1, 2)
        img_grid.addWidget(self._small_img_combo, 1, 3)

        img_grid.addWidget(QLabel("Text"), 2, 0)
        img_grid.addWidget(self._large_text_edit, 2, 1)
        img_grid.addWidget(QLabel("Text"), 2, 2)
        img_grid.addWidget(self._small_text_edit, 2, 3)

        img_grid.addWidget(QLabel("URL"), 3, 0)
        img_grid.addWidget(self._large_url_edit, 3, 1)
        img_grid.addWidget(QLabel("URL"), 3, 2)
        img_grid.addWidget(self._small_url_edit, 3, 3)

        img_grid.setColumnMinimumWidth(0, 36)
        img_grid.setColumnMinimumWidth(2, 36)
        img_grid.setColumnStretch(1, 1)
        img_grid.setColumnStretch(3, 1)
        root.addLayout(img_grid)
        root.addWidget(_make_divider())

        # ---- Section 5: Button 1 | Button 2 ----
        btn_grid = QGridLayout()
        btn_grid.setHorizontalSpacing(8)
        btn_grid.setVerticalSpacing(6)

        lbl_b1 = QLabel("Button 1")
        lbl_b1.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        lbl_b2 = QLabel("Button 2")
        lbl_b2.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        btn_grid.addWidget(lbl_b1, 0, 1)
        btn_grid.addWidget(lbl_b2, 0, 3)

        self._btn1_label = QLineEdit()
        self._btn1_label.setMaxLength(32)
        self._btn1_label.textChanged.connect(self._on_form_edited)

        self._btn1_url = QLineEdit()
        self._btn1_url.setMaxLength(512)
        self._btn1_url.textChanged.connect(self._on_form_edited)

        self._btn2_label = QLineEdit()
        self._btn2_label.setMaxLength(32)
        self._btn2_label.textChanged.connect(self._on_form_edited)

        self._btn2_url = QLineEdit()
        self._btn2_url.setMaxLength(512)
        self._btn2_url.textChanged.connect(self._on_form_edited)

        btn_grid.addWidget(QLabel("Text"), 1, 0)
        btn_grid.addWidget(self._btn1_label, 1, 1)
        btn_grid.addWidget(QLabel("Text"), 1, 2)
        btn_grid.addWidget(self._btn2_label, 1, 3)

        btn_grid.addWidget(QLabel("URL"), 2, 0)
        btn_grid.addWidget(self._btn1_url, 2, 1)
        btn_grid.addWidget(QLabel("URL"), 2, 2)
        btn_grid.addWidget(self._btn2_url, 2, 3)

        btn_grid.setColumnMinimumWidth(0, 36)
        btn_grid.setColumnMinimumWidth(2, 36)
        btn_grid.setColumnStretch(1, 1)
        btn_grid.setColumnStretch(3, 1)
        root.addLayout(btn_grid)

        # ---- Bottom Action Buttons ----
        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 6, 0, 0)
        action_row.setSpacing(8)

        self._connect_btn = QPushButton("Connect")
        self._connect_btn.clicked.connect(self._connect_rpc)

        self._disconnect_btn = QPushButton("Disconnect")
        self._disconnect_btn.clicked.connect(self._disconnect_rpc)

        self._update_btn = QPushButton("Update Presence")
        self._update_btn.setToolTip("Push changes to Discord (Ctrl+Enter)")
        self._update_btn.clicked.connect(self._connect_rpc)

        action_row.addWidget(self._connect_btn)
        action_row.addWidget(self._disconnect_btn)
        action_row.addStretch(1)
        action_row.addWidget(self._update_btn)
        root.addLayout(action_row)

    def _build_status_bar(self) -> None:
        sb = QStatusBar(self)
        sb.setSizeGripEnabled(False)
        self.setStatusBar(sb)

        self._status_left_lbl = QLabel("")
        self._status_right_lbl = QLabel("Disconnected")
        sb.addWidget(self._status_left_lbl, 1)
        sb.addPermanentWidget(self._status_right_lbl)

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self._connect_rpc)
        QShortcut(QKeySequence("Ctrl+Enter"), self, activated=self._connect_rpc)

    # ------------------------------------------------------------------ System Tray

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return

        self._tray = QSystemTrayIcon(build_tray_icon("disconnected"), self)
        self._tray.setToolTip(f"{__app_name__} — Disconnected")
        self._tray.activated.connect(self._on_tray_activated)

        menu = QMenu(self)
        self._tray_status_action = QAction("Disconnected", menu)
        self._tray_status_action.setEnabled(False)
        menu.addAction(self._tray_status_action)
        menu.addSeparator()

        self._tray_connect_action = QAction("Connect", menu)
        self._tray_connect_action.triggered.connect(self._toggle_connect)
        menu.addAction(self._tray_connect_action)

        self._tray_presets_menu = QMenu("Presets", menu)
        menu.addMenu(self._tray_presets_menu)

        menu.addSeparator()
        menu.addAction("Show / Hide", self._toggle_window_visibility)
        menu.addAction("Quit", self.quit_application)

        self._tray.setContextMenu(menu)
        self._tray.show()

    def _refresh_presets_menus(self) -> None:
        menus = [self._file_presets_menu]
        if self._tray_presets_menu is not None:
            menus.append(self._tray_presets_menu)

        for menu in menus:
            if menu is None:
                continue
            menu.clear()
            group = QActionGroup(menu)
            group.setExclusive(True)
            for preset in self._store.presets:
                act = QAction(preset.name, menu)
                act.setCheckable(True)
                act.setChecked(preset.id == self._store.active_preset_id)
                pid = preset.id
                act.triggered.connect(lambda _c=False, p_id=pid: self._select_preset_by_id(p_id))
                group.addAction(act)
                menu.addAction(act)

        if self._act_delete_preset is not None:
            self._act_delete_preset.setEnabled(len(self._store.presets) > 1)

        cur = self._store.active_preset
        if len(self._store.presets) > 1:
            self.setWindowTitle(f"{__app_name__} {__version__} — {cur.name}")
        else:
            self.setWindowTitle(f"{__app_name__} {__version__}")

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._toggle_window_visibility()

    def _toggle_window_visibility(self) -> None:
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.bring_to_front()

    def bring_to_front(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    # ------------------------------------------------------------------ Live Preview Popup

    def _toggle_preview_popup(self, checked: bool) -> None:
        if checked:
            if self._preview_popup is None:
                self._preview_popup = _PreviewPopup(self)
                self._preview_popup.closed_signal.connect(lambda: self._act_preview.setChecked(False))
                self._preview_popup.card.set_theme(self._store.settings.theme)
                self._preview_popup.card.set_user(self._last_user)
                self._preview_popup.card.set_connection_times(*self._last_conn_times)
                cid = self._client_id_edit.text().strip()
                self._preview_popup.card.set_app_info(self._app_cache.get(cid))
                self._preview_popup.card.update_preset(self._collect_preset_from_form())
            # Position cleanly beside the main window
            geo = self.geometry()
            self._preview_popup.move(geo.right() + 12, geo.top())
            self._preview_popup.show()
            self._preview_popup.raise_()
        elif self._preview_popup is not None:
            self._preview_popup.hide()

    # ------------------------------------------------------------------ Form <-> Preset Sync

    def _set_id_error_highlight(self, is_error: bool) -> None:
        self._client_id_edit.setProperty("error", "true" if is_error else "false")
        self._client_id_edit.style().unpolish(self._client_id_edit)
        self._client_id_edit.style().polish(self._client_id_edit)

    def _on_client_id_changed(self, text: str) -> None:
        self._set_id_error_highlight(False)
        if self._loading_form:
            return
        cid = text.strip()
        if cid.isdigit() and len(cid) >= 15:
            if cid in self._app_cache:
                self._populate_asset_combos(self._app_cache[cid])
            else:
                self._asset_fetch_timer.start()
        self._on_form_edited()

    def _on_party_size_changed(self, val: int) -> None:
        if self._loading_form:
            return
        if val > 0 and self._party_max_spin.value() < val:
            self._party_max_spin.blockSignals(True)
            self._party_max_spin.setValue(val)
            self._party_max_spin.blockSignals(False)
        self._on_form_edited()

    def _on_party_max_changed(self, val: int) -> None:
        if self._loading_form:
            return
        if val > 0 and self._party_size_spin.value() > val:
            self._party_size_spin.blockSignals(True)
            self._party_size_spin.setValue(val)
            self._party_size_spin.blockSignals(False)
        elif val == 0 and self._party_size_spin.value() > 0:
            self._party_size_spin.blockSignals(True)
            self._party_size_spin.setValue(0)
            self._party_size_spin.blockSignals(False)
        self._on_form_edited()

    def _selected_timestamp_mode(self) -> TimestampMode:
        for mode, rb in self._ts_radios.items():
            if rb.isChecked():
                return mode
        return TimestampMode.NONE

    def _update_timestamp_controls_enabled(self) -> None:
        is_custom = self._ts_radios[TimestampMode.CUSTOM].isChecked()
        self._lbl_start.setEnabled(is_custom)
        self._custom_start_dt.setEnabled(is_custom)
        self._end_enabled_cb.setEnabled(is_custom)
        self._custom_end_dt.setEnabled(is_custom and self._end_enabled_cb.isChecked())

    def _on_ts_radio_toggled(self) -> None:
        self._update_timestamp_controls_enabled()
        self._on_form_edited()

    def _populate_asset_combos(self, app_info: DiscordAppInfo | None) -> None:
        large_cur = self._large_img_combo.currentText()
        small_cur = self._small_img_combo.currentText()
        names = [a.name for a in app_info.assets] if app_info else []

        for combo, cur in ((self._large_img_combo, large_cur), (self._small_img_combo, small_cur)):
            combo.blockSignals(True)
            combo.clear()
            if names:
                combo.addItems(names)
            combo.setEditText(cur)
            combo.blockSignals(False)

    def _load_preset_into_form(self, preset: Preset) -> None:
        self._loading_form = True
        try:
            self._client_id_edit.setText(preset.client_id)
            self._cid_completer_model.setStringList(self._store.recent_client_ids)

            idx_type = self._activity_type_combo.findData(int(preset.activity_type))
            self._activity_type_combo.setCurrentIndex(max(0, idx_type))

            idx_disp = self._status_display_combo.findData(int(preset.status_display_type))
            self._status_display_combo.setCurrentIndex(max(0, idx_disp))

            self._name_edit.setText(preset.activity_name)
            self._details_edit.setText(preset.details)
            self._details_url_edit.setText(preset.details_url)
            self._state_edit.setText(preset.state)
            self._state_url_edit.setText(preset.state_url)

            self._party_size_spin.setValue(max(0, preset.party_size))
            self._party_max_spin.setValue(max(0, preset.party_max))

            mode = preset.normalized_timestamp_mode()
            if mode == TimestampMode.CUSTOM_COUNTDOWN:
                mode = TimestampMode.CUSTOM
            self._ts_radios.get(mode, self._ts_radios[TimestampMode.NONE]).setChecked(True)

            now_epoch = int(time.time())
            start_epoch = preset.custom_start_ts if preset.custom_start_ts > 0 else now_epoch
            end_epoch = preset.custom_end_ts if preset.custom_end_ts > 0 else now_epoch + 1800
            self._custom_start_dt.setDateTime(QDateTime.fromSecsSinceEpoch(start_epoch))
            self._end_enabled_cb.setChecked(preset.custom_end_enabled)
            self._custom_end_dt.setDateTime(QDateTime.fromSecsSinceEpoch(end_epoch))

            cached_info = self._app_cache.get(preset.client_id.strip())
            self._populate_asset_combos(cached_info)
            self._large_img_combo.setEditText(preset.large_image)
            self._large_text_edit.setText(preset.large_text)
            self._large_url_edit.setText(preset.large_url)
            self._small_img_combo.setEditText(preset.small_image)
            self._small_text_edit.setText(preset.small_text)
            self._small_url_edit.setText(preset.small_url)

            self._btn1_label.setText(preset.button1_label)
            self._btn1_url.setText(preset.button1_url)
            self._btn2_label.setText(preset.button2_label)
            self._btn2_url.setText(preset.button2_url)
        finally:
            self._loading_form = False

        self._update_timestamp_controls_enabled()
        self._on_form_edited()
        cid = preset.client_id.strip()
        if cid.isdigit() and len(cid) >= 15 and cid not in self._app_cache:
            self._asset_fetch_timer.start()

    def _collect_preset_from_form(self) -> Preset:
        base = self._store.active_preset
        cid = self._client_id_edit.text().strip()
        cached_info = self._app_cache.get(cid)
        app_name = cached_info.name if cached_info and cached_info.name else (
            base.app_name if base.client_id.strip() == cid else ""
        )

        return Preset(
            id=base.id,
            name=base.name,
            client_id=cid,
            activity_name=self._name_edit.text(),
            app_name=app_name,
            activity_type=int(self._activity_type_combo.currentData() or 0),
            status_display_type=int(self._status_display_combo.currentData() or 0),
            details=self._details_edit.text(),
            details_url=self._details_url_edit.text(),
            state=self._state_edit.text(),
            state_url=self._state_url_edit.text(),
            party_size=int(self._party_size_spin.value()),
            party_max=int(self._party_max_spin.value()),
            timestamp_mode=self._selected_timestamp_mode().value,
            custom_start_ts=int(self._custom_start_dt.dateTime().toSecsSinceEpoch()),
            custom_end_enabled=self._end_enabled_cb.isChecked(),
            custom_end_ts=int(self._custom_end_dt.dateTime().toSecsSinceEpoch()),
            large_image=self._large_img_combo.currentText(),
            large_text=self._large_text_edit.text(),
            large_url=self._large_url_edit.text(),
            small_image=self._small_img_combo.currentText(),
            small_text=self._small_text_edit.text(),
            small_url=self._small_url_edit.text(),
            button1_label=self._btn1_label.text(),
            button1_url=self._btn1_url.text(),
            button2_label=self._btn2_label.text(),
            button2_url=self._btn2_url.text(),
        )

    def _on_form_edited(self) -> None:
        if self._loading_form:
            return
        if self._preview_popup is not None:
            preset = self._collect_preset_from_form()
            self._preview_popup.card.set_app_info(self._app_cache.get(preset.client_id.strip()))
            self._preview_popup.card.update_preset(preset)

    # ------------------------------------------------------------------ RPC Actions

    def _sync_action_buttons(self) -> None:
        active = self._rpc.want_connected
        self._connect_btn.setEnabled(not active)
        self._disconnect_btn.setEnabled(active)
        self._update_btn.setEnabled(True)
        if self._tray_connect_action is not None:
            self._tray_connect_action.setText("Disconnect" if active else "Connect")

    def _toggle_connect(self) -> None:
        if self._rpc.want_connected:
            self._disconnect_rpc()
        else:
            self._connect_rpc()

    def _connect_rpc(self) -> None:
        preset = self._persist_active_form()
        errors = preset.validate()
        if errors:
            if not preset.client_id.strip() or not preset.client_id.strip().isdigit():
                self._set_id_error_highlight(True)
                self._client_id_edit.setFocus()
            self._status_left_lbl.setText(errors[0])
            if not preset.client_id.strip():
                ans = QMessageBox.information(
                    self,
                    "Discord Application ID Required",
                    "Discord requires an Application ID to display custom Rich Presence.\n\n"
                    "1. Open the Discord Developer Portal and click 'New Application'.\n"
                    "2. Copy the Application ID and paste it into the ID box.\n\n"
                    "Open the Discord Developer Portal now?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                if ans == QMessageBox.StandardButton.Yes:
                    QDesktopServices.openUrl(QUrl("https://discord.com/developers/applications"))
            return

        self._set_id_error_highlight(False)
        self._cid_completer_model.setStringList(self._store.recent_client_ids)
        self._rpc.connect_or_update(preset, socket_path=self._store.settings.ipc_socket_path)
        self._sync_action_buttons()

        cid = preset.client_id.strip()
        if cid and cid not in self._app_cache:
            self._auto_fetch_assets_silent()

    def _disconnect_rpc(self) -> None:
        self._rpc.disconnect()
        self._sync_action_buttons()

    def _on_rpc_status(self, event: RPCStatusEvent) -> None:
        self._rpc_state = event.state
        self._last_user = event.user if event.state == "connected" else None
        self._last_conn_times = (event.connected_at, event.updated_at)

        p = get_palette(self._store.settings.theme)
        right_text = {
            "connected": "Connected",
            "connecting": "Connecting…",
            "reconnecting": "Reconnecting…",
            "error": "Error",
            "disconnected": "Disconnected",
        }.get(event.state, event.state.title())

        right_color = {
            "connected": p["text_primary"],
            "connecting": p["amber"],
            "reconnecting": p["amber"],
            "error": p["red"],
            "disconnected": p["text_muted"],
        }.get(event.state, p["text_muted"])

        self._status_right_lbl.setText(right_text)
        self._status_right_lbl.setStyleSheet(f"color: {right_color}; padding-right: 4px;")

        if event.state == "connected" and event.user:
            self._status_left_lbl.setText(event.user.username or event.user.display_name)
        elif event.state == "disconnected":
            self._status_left_lbl.setText("")
        else:
            self._status_left_lbl.setText(event.message)

        self._sync_action_buttons()

        if self._preview_popup is not None:
            self._preview_popup.card.set_user(self._last_user)
            self._preview_popup.card.set_connection_times(event.connected_at, event.updated_at)

        if self._tray is not None:
            self._tray.setIcon(build_tray_icon(event.state))
            if self._tray_status_action is not None:
                self._tray_status_action.setText(right_text)
            self._tray.setToolTip(f"{__app_name__} — {right_text}")

    # ------------------------------------------------------------------ Assets Fetching

    def _auto_fetch_assets_silent(self) -> None:
        cid = self._client_id_edit.text().strip()
        if not cid.isdigit() or len(cid) < 15:
            return

        def worker() -> None:
            try:
                info = fetch_application_info(cid)
                self._bridge.app_info_loaded.emit(info, "")
            except Exception:
                pass

        threading.Thread(target=worker, name="lumirpc-assets", daemon=True).start()

    def _fetch_app_assets(self) -> None:
        cid = self._client_id_edit.text().strip()
        if not cid or not cid.isdigit():
            self._status_left_lbl.setText("Enter a valid numeric Application ID first.")
            self._set_id_error_highlight(True)
            self._client_id_edit.setFocus()
            return

        self._status_left_lbl.setText(f"Fetching assets for {cid}…")

        def worker() -> None:
            try:
                info = fetch_application_info(cid)
                self._bridge.app_info_loaded.emit(info, "")
            except Exception as exc:
                self._bridge.app_info_loaded.emit(None, str(exc))

        threading.Thread(target=worker, name="lumirpc-assets", daemon=True).start()

    def _on_app_info_loaded(self, info: DiscordAppInfo | None, error_msg: str) -> None:
        if error_msg or info is None:
            if error_msg:
                self._status_left_lbl.setText(f"Asset fetch failed: {error_msg}")
            return

        self._app_cache[info.client_id] = info
        if self._client_id_edit.text().strip() == info.client_id:
            self._populate_asset_combos(info)
            cur = self._store.active_preset
            if info.name:
                cur.app_name = info.name
                self._store.save()
            if self._rpc_state != "connected":
                self._status_left_lbl.setText(
                    f"Loaded {info.name or info.client_id} ({len(info.assets)} assets)"
                )
        if self._preview_popup is not None:
            self._preview_popup.card.set_app_info(info)

    # ------------------------------------------------------------------ Presets CRUD

    def _persist_active_form(self) -> Preset:
        preset = self._collect_preset_from_form()
        self._store.upsert_preset(preset)
        self._store.save()
        return preset

    def _save_current_preset(self) -> None:
        preset = self._persist_active_form()
        self._cid_completer_model.setStringList(self._store.recent_client_ids)
        if self._rpc_state != "connected":
            self._status_left_lbl.setText(f"Saved preset '{preset.name}'")

    def _select_preset_by_id(self, preset_id: str, force_update: bool = False) -> None:
        if preset_id == self._store.active_preset_id and not force_update:
            return
        self._persist_active_form()
        target = self._store.get_by_id(preset_id)
        if target is None:
            return
        self._store.active_preset_id = target.id
        self._store.save()
        self._refresh_presets_menus()
        self._load_preset_into_form(target)

        if (self._rpc.want_connected and self._store.settings.auto_update_on_switch) or force_update:
            if not target.validate():
                self._rpc.connect_or_update(target, socket_path=self._store.settings.ipc_socket_path)
                self._sync_action_buttons()

    def _new_preset(self) -> None:
        name, ok = QInputDialog.getText(self, "New Preset", "Preset name:")
        if not ok or not name.strip():
            return
        self._persist_active_form()
        preset = self._store.create_preset(name.strip())
        self._store.save()
        self._refresh_presets_menus()
        self._load_preset_into_form(preset)

    def _duplicate_preset(self) -> None:
        cur = self._persist_active_form()
        name, ok = QInputDialog.getText(
            self, "Duplicate Preset", "New preset name:", text=f"{cur.name} Copy"
        )
        if not ok or not name.strip():
            return
        preset = self._store.create_preset(name.strip(), base=cur)
        self._store.save()
        self._refresh_presets_menus()
        self._load_preset_into_form(preset)

    def _rename_preset(self) -> None:
        cur = self._persist_active_form()
        name, ok = QInputDialog.getText(self, "Rename Preset", "New name:", text=cur.name)
        if not ok or not name.strip():
            return
        cur.name = name.strip()
        self._store.upsert_preset(cur)
        self._store.save()
        self._refresh_presets_menus()

    def _delete_preset(self) -> None:
        if len(self._store.presets) <= 1:
            return
        cur = self._store.active_preset
        ans = QMessageBox.question(
            self,
            "Delete Preset",
            f"Delete preset '{cur.name}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        self._store.delete_preset(cur.id)
        self._store.save()
        self._refresh_presets_menus()
        self._load_preset_into_form(self._store.active_preset)

    def _import_preset(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, "Import Preset", str(Path.home()), "JSON Files (*.json);;All Files (*)"
        )
        if not path_str:
            return
        try:
            self._persist_active_form()
            preset = self._store.import_preset(Path(path_str))
            self._store.save()
            self._refresh_presets_menus()
            self._load_preset_into_form(preset)
        except Exception as exc:
            QMessageBox.warning(self, "Import Failed", str(exc))

    def _export_preset(self) -> None:
        preset = self._persist_active_form()
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in preset.name) or "preset"
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Export Preset",
            str(Path.home() / f"{safe}.lumirpc.json"),
            "JSON Files (*.json);;All Files (*)",
        )
        if not path_str:
            return
        try:
            self._store.export_preset(preset, Path(path_str))
        except Exception as exc:
            QMessageBox.warning(self, "Export Failed", str(exc))

    def _clear_presence_fields(self) -> None:
        self._loading_form = True
        try:
            self._name_edit.clear()
            self._details_edit.clear()
            self._details_url_edit.clear()
            self._state_edit.clear()
            self._state_url_edit.clear()
            self._party_size_spin.setValue(0)
            self._party_max_spin.setValue(0)
            self._ts_radios[TimestampMode.NONE].setChecked(True)
            self._end_enabled_cb.setChecked(False)
            self._large_img_combo.setEditText("")
            self._large_text_edit.clear()
            self._large_url_edit.clear()
            self._small_img_combo.setEditText("")
            self._small_text_edit.clear()
            self._small_url_edit.clear()
            self._btn1_label.clear()
            self._btn1_url.clear()
            self._btn2_label.clear()
            self._btn2_url.clear()
        finally:
            self._loading_form = False
        self._update_timestamp_controls_enabled()
        self._on_form_edited()

    # ------------------------------------------------------------------ Settings Toggles

    def _apply_theme(self, theme: str) -> None:
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setStyleSheet(build_stylesheet(theme))
        if self._preview_popup is not None:
            self._preview_popup.card.set_theme(theme)

    def _toggle_dark_mode(self, checked: bool) -> None:
        self._store.settings.theme = "dark" if checked else "light"
        self._store.save()
        self._apply_theme(self._store.settings.theme)

    def _toggle_auto_connect(self, checked: bool) -> None:
        self._store.settings.auto_connect = checked
        self._store.save()

    def _toggle_autostart(self, checked: bool) -> None:
        self._store.settings.autostart = checked
        self._store.save()
        try:
            set_autostart(checked, minimized=self._store.settings.start_minimized)
        except OSError as exc:
            self._status_left_lbl.setText(f"Autostart error: {exc}")

    def _toggle_close_to_tray(self, checked: bool) -> None:
        self._store.settings.close_to_tray = checked
        self._store.save()

    def _toggle_start_minimized(self, checked: bool) -> None:
        self._store.settings.start_minimized = checked
        self._store.save()
        if self._store.settings.autostart:
            try:
                set_autostart(True, minimized=checked)
            except OSError:
                pass

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self._store.settings, self)
        if dlg.exec() != SettingsDialog.DialogCode.Accepted:
            return
        new_settings = dlg.result_settings()
        old_socket = self._store.settings.ipc_socket_path
        self._store.settings = new_settings
        self._store.save()

        self._apply_theme(new_settings.theme)
        self._sync_settings_menu_checks()
        self._rpc.set_reconnect_interval(new_settings.reconnect_interval)
        try:
            set_autostart(new_settings.autostart, minimized=new_settings.start_minimized)
        except OSError as exc:
            self._status_left_lbl.setText(f"Autostart error: {exc}")

        if new_settings.ipc_socket_path != old_socket and self._rpc.want_connected:
            self._connect_rpc()

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            f"About {__app_name__}",
            f"<b>{__app_name__} {__version__}</b><br>"
            "Custom Discord Rich Presence manager for Linux.<br><br>"
            "Supports native Discord, Vesktop, Equibop, Flatpak, and Snap IPC.<br>"
            f"Config: <code>{self._store.path}</code>",
        )

    # ------------------------------------------------------------------ Single Instance & Lifecycle

    def _on_instance_command(self, data: dict[str, Any]) -> None:
        cmd = str(data.get("cmd") or "")
        if cmd == "show":
            self.bring_to_front()
        elif cmd == "disconnect":
            self._disconnect_rpc()
        elif cmd == "preset":
            name = str(data.get("name") or "")
            preset = self._store.get_by_name(name)
            if preset is not None:
                self._select_preset_by_id(preset.id, force_update=True)

    def trigger_startup_actions(self, initial_preset_name: str = "") -> None:
        if initial_preset_name:
            found = self._store.get_by_name(initial_preset_name)
            if found is not None:
                self._store.active_preset_id = found.id
                self._refresh_presets_menus()
                self._load_preset_into_form(found)

        if self._store.settings.auto_connect or bool(initial_preset_name):
            preset = self._store.active_preset
            if not preset.validate():
                self._connect_rpc()

    def changeEvent(self, event: QEvent) -> None:
        if (
            event.type() == QEvent.Type.WindowStateChange
            and self.isMinimized()
            and self._store.settings.minimize_to_tray
            and self._tray is not None
        ):
            QTimer.singleShot(0, self.hide)
        super().changeEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._quitting and self._store.settings.close_to_tray and self._tray is not None:
            self._persist_active_form()
            self.hide()
            event.ignore()
            return
        self._shutdown()
        event.accept()

    def _shutdown(self) -> None:
        try:
            self._persist_active_form()
        except Exception:
            pass
        self._rpc.stop()
        self._instance_server.stop()
        if self._preview_popup is not None:
            self._preview_popup.close()
        if self._tray is not None:
            self._tray.hide()

    def quit_application(self) -> None:
        self._quitting = True
        self._shutdown()
        app = QApplication.instance()
        if app is not None:
            app.quit()


def run_gui(
    store: ConfigStore,
    *,
    start_minimized: bool = False,
    initial_preset_name: str = "",
) -> int:
    """Create the QApplication and enter the Qt event loop."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([__app_name__])

    assert isinstance(app, QApplication)
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("lumirpc")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(build_app_icon())

    window = LumiMainWindow(store)

    sig_timer = QTimer()
    sig_timer.setInterval(250)
    sig_timer.timeout.connect(lambda: None)
    sig_timer.start()

    def _handle_sigint(_signum: int, _frame: object) -> None:
        window.quit_application()

    signal.signal(signal.SIGINT, _handle_sigint)
    signal.signal(signal.SIGTERM, _handle_sigint)

    if start_minimized and QSystemTrayIcon.isSystemTrayAvailable():
        window.hide()
    else:
        window.show()

    QTimer.singleShot(150, lambda: window.trigger_startup_actions(initial_preset_name))
    return app.exec()
