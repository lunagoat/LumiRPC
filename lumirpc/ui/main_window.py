"""Main desktop window, system tray integration, and Qt application runner for LumiRPC."""

from __future__ import annotations

import datetime as dt
import signal
import threading
import time
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QDateTime, QEvent, QObject, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QAction, QActionGroup, QCloseEvent, QDesktopServices, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDateTimeEdit,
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
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from lumirpc import __app_name__, __version__
from lumirpc.assets import DiscordAppInfo, fetch_application_info
from lumirpc.autostart import set_autostart
from lumirpc.icons import build_app_icon, build_tray_icon, render_app_pixmap
from lumirpc.ipc import DiscordRPCManager, RPCStatusEvent
from lumirpc.models import ActivityType, Preset, StatusDisplayType, TimestampMode
from lumirpc.single_instance import SingleInstanceServer
from lumirpc.storage import ConfigStore
from lumirpc.ui.preview import DiscordPreviewCard
from lumirpc.ui.settings_dialog import SettingsDialog
from lumirpc.ui.theme import build_stylesheet, get_palette


class _SignalBridge(QObject):
    """Marshals background thread callbacks onto the Qt GUI thread."""

    rpc_status = pyqtSignal(object)
    app_info_loaded = pyqtSignal(object, str)  # (DiscordAppInfo | None, error_msg)
    instance_command = pyqtSignal(dict)


class LumiMainWindow(QMainWindow):
    """Primary LumiRPC window providing CustomRP-style editing, live preview, and tray."""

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

        self.setWindowTitle(f"{__app_name__} — Discord Rich Presence")
        self.setWindowIcon(build_app_icon())
        self.resize(1040, 740)
        self.setMinimumSize(860, 600)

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

        self._build_ui()
        self._setup_shortcuts()
        self._setup_tray()
        self._apply_theme(self._store.settings.theme)
        self._refresh_preset_combo()
        self._load_preset_into_form(self._store.active_preset)
        self._append_log(f"LumiRPC {__version__} ready. Config: {self._store.path}")

    # ------------------------------------------------------------------ UI Construction

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)

        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_top_bar())

        # Two-column content body
        body = QWidget()
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(16, 14, 16, 16)
        body_layout.setSpacing(16)

        # Left column: scrollable editor form
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        editor_container = QWidget()
        editor_layout = QVBoxLayout(editor_container)
        editor_layout.setContentsMargins(0, 0, 8, 12)
        editor_layout.setSpacing(12)

        editor_layout.addWidget(self._build_application_section())
        editor_layout.addWidget(self._build_presence_section())
        editor_layout.addWidget(self._build_timestamps_section())
        editor_layout.addWidget(self._build_images_section())
        editor_layout.addWidget(self._build_buttons_section())
        editor_layout.addStretch(1)

        scroll.setWidget(editor_container)
        body_layout.addWidget(scroll, 3)

        # Right column: Live preview, controls, status, log
        right_col = QVBoxLayout()
        right_col.setSpacing(12)

        preview_title = QLabel("LIVE DISCORD PREVIEW")
        preview_title.setObjectName("MutedLabel")
        preview_title.setStyleSheet("font-weight: 800; letter-spacing: 0.6px;")
        right_col.addWidget(preview_title)

        self._preview = DiscordPreviewCard()
        right_col.addWidget(self._preview)

        # Validation banner
        self._validation_banner = QFrame()
        self._validation_banner.setObjectName("ValidationBanner")
        vb_layout = QVBoxLayout(self._validation_banner)
        vb_layout.setContentsMargins(12, 10, 12, 10)
        vb_layout.setSpacing(4)
        self._validation_lbl = QLabel("")
        self._validation_lbl.setWordWrap(True)
        self._validation_lbl.setStyleSheet("font-size: 12px;")
        vb_layout.addWidget(self._validation_lbl)
        self._validation_banner.hide()
        right_col.addWidget(self._validation_banner)

        # Connection controls card
        ctrl_card = QFrame()
        ctrl_card.setObjectName("SectionCard")
        ctrl_layout = QVBoxLayout(ctrl_card)
        ctrl_layout.setContentsMargins(14, 12, 14, 14)
        ctrl_layout.setSpacing(10)

        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        self._status_dot = QLabel("●")
        self._status_dot.setStyleSheet("color: #80848E; font-size: 14px;")
        self._status_lbl = QLabel("Disconnected")
        self._status_lbl.setStyleSheet("font-weight: 700;")
        self._status_lbl.setWordWrap(True)
        status_row.addWidget(self._status_dot)
        status_row.addWidget(self._status_lbl, 1)
        ctrl_layout.addLayout(status_row)

        self._socket_info_lbl = QLabel("Socket: Auto-detect")
        self._socket_info_lbl.setObjectName("MutedLabel")
        ctrl_layout.addWidget(self._socket_info_lbl)

        btn_row1 = QHBoxLayout()
        btn_row1.setSpacing(8)
        self._connect_btn = QPushButton("Connect")
        self._connect_btn.setObjectName("ConnectButton")
        self._connect_btn.clicked.connect(self._toggle_connect)

        self._update_btn = QPushButton("Update Presence")
        self._update_btn.setObjectName("PrimaryButton")
        self._update_btn.setToolTip("Apply changes to Discord (Ctrl+Enter)")
        self._update_btn.clicked.connect(self._apply_and_connect)

        btn_row1.addWidget(self._connect_btn, 1)
        btn_row1.addWidget(self._update_btn, 1)
        ctrl_layout.addLayout(btn_row1)

        btn_row2 = QHBoxLayout()
        btn_row2.setSpacing(8)
        self._save_btn = QPushButton("Save Preset")
        self._save_btn.setToolTip("Save current preset to disk (Ctrl+S)")
        self._save_btn.clicked.connect(self._save_current_preset)

        self._clear_btn = QPushButton("Clear Fields")
        self._clear_btn.clicked.connect(self._clear_presence_fields)

        btn_row2.addWidget(self._save_btn, 1)
        btn_row2.addWidget(self._clear_btn, 1)
        ctrl_layout.addLayout(btn_row2)

        right_col.addWidget(ctrl_card)

        # Compact activity log
        log_hdr = QHBoxLayout()
        log_lbl = QLabel("ACTIVITY LOG")
        log_lbl.setObjectName("MutedLabel")
        log_lbl.setStyleSheet("font-weight: 800; letter-spacing: 0.6px;")
        clear_log_btn = QPushButton("Clear")
        clear_log_btn.setFixedHeight(22)
        clear_log_btn.setStyleSheet("padding: 2px 8px; font-size: 11px;")
        clear_log_btn.clicked.connect(lambda: self._log_view.clear())
        log_hdr.addWidget(log_lbl)
        log_hdr.addStretch(1)
        log_hdr.addWidget(clear_log_btn)
        right_col.addLayout(log_hdr)

        self._log_view = QPlainTextEdit()
        self._log_view.setObjectName("LogView")
        self._log_view.setReadOnly(True)
        self._log_view.setMaximumBlockCount(200)
        right_col.addWidget(self._log_view, 1)

        right_widget = QWidget()
        right_widget.setLayout(right_col)
        right_widget.setMinimumWidth(330)
        right_widget.setMaximumWidth(400)
        body_layout.addWidget(right_widget, 2)

        root.addWidget(body, 1)

    def _build_top_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("TopBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(10)

        logo = QLabel()
        logo.setPixmap(render_app_pixmap(28))
        layout.addWidget(logo)

        title = QLabel(__app_name__)
        title.setObjectName("AppTitle")
        layout.addWidget(title)

        ver = QLabel(f"v{__version__}")
        ver.setObjectName("MutedLabel")
        layout.addWidget(ver)

        layout.addSpacing(12)

        preset_lbl = QLabel("Preset:")
        preset_lbl.setObjectName("FieldLabel")
        layout.addWidget(preset_lbl)

        self._preset_combo = QComboBox()
        self._preset_combo.setMinimumWidth(170)
        self._preset_combo.currentIndexChanged.connect(self._on_preset_combo_changed)
        layout.addWidget(self._preset_combo)

        btn_new = QPushButton("New")
        btn_new.setToolTip("Create a new preset")
        btn_new.clicked.connect(self._new_preset)
        layout.addWidget(btn_new)

        btn_dup = QPushButton("Duplicate")
        btn_dup.clicked.connect(self._duplicate_preset)
        layout.addWidget(btn_dup)

        btn_rename = QPushButton("Rename")
        btn_rename.clicked.connect(self._rename_preset)
        layout.addWidget(btn_rename)

        self._btn_delete_preset = QPushButton("Delete")
        self._btn_delete_preset.setObjectName("DangerButton")
        self._btn_delete_preset.clicked.connect(self._delete_preset)
        layout.addWidget(self._btn_delete_preset)

        # More menu (Import / Export)
        btn_io = QPushButton("JSON ▾")
        io_menu = QMenu(btn_io)
        io_menu.addAction("Import Preset…", self._import_preset)
        io_menu.addAction("Export Current Preset…", self._export_preset)
        btn_io.setMenu(io_menu)
        layout.addWidget(btn_io)

        layout.addStretch(1)

        btn_settings = QPushButton("Settings")
        btn_settings.clicked.connect(self._open_settings)
        layout.addWidget(btn_settings)

        return bar

    def _make_section(self, title: str, subtitle: str = "") -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("SectionCard")
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 12, 14, 14)
        v.setSpacing(10)

        hdr = QHBoxLayout()
        t = QLabel(title)
        t.setObjectName("SectionTitle")
        hdr.addWidget(t)
        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName("MutedLabel")
            hdr.addStretch(1)
            hdr.addWidget(sub)
        else:
            hdr.addStretch(1)
        v.addLayout(hdr)
        return card, v

    def _build_application_section(self) -> QFrame:
        card, v = self._make_section("Application & Activity Type", "Discord Developer Portal")
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)

        lbl_cid = QLabel("Client / App ID")
        lbl_cid.setObjectName("FieldLabel")
        self._client_id_combo = QComboBox()
        self._client_id_combo.setEditable(True)
        self._client_id_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        if self._client_id_combo.lineEdit():
            self._client_id_combo.lineEdit().setPlaceholderText("e.g. 1234567890123456789")
            self._client_id_combo.lineEdit().textChanged.connect(self._on_form_edited)

        self._fetch_app_btn = QPushButton("Fetch Assets")
        self._fetch_app_btn.setToolTip("Fetch application name and uploaded image assets from Discord")
        self._fetch_app_btn.clicked.connect(self._fetch_app_assets)

        portal_btn = QPushButton("Dev Portal ↗")
        portal_btn.setToolTip("Open Discord Developer Portal in your browser")
        portal_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl("https://discord.com/developers/applications"))
        )

        cid_row = QHBoxLayout()
        cid_row.setSpacing(6)
        cid_row.addWidget(self._client_id_combo, 1)
        cid_row.addWidget(self._fetch_app_btn)
        cid_row.addWidget(portal_btn)

        grid.addWidget(lbl_cid, 0, 0)
        grid.addLayout(cid_row, 0, 1, 1, 3)

        lbl_type = QLabel("Activity Type")
        lbl_type.setObjectName("FieldLabel")
        self._activity_type_combo = QComboBox()
        for at in ActivityType:
            self._activity_type_combo.addItem(at.label, int(at))
        self._activity_type_combo.currentIndexChanged.connect(self._on_form_edited)

        lbl_disp = QLabel("Status Display")
        lbl_disp.setObjectName("FieldLabel")
        self._status_display_combo = QComboBox()
        for sdt in StatusDisplayType:
            self._status_display_combo.addItem(sdt.label, int(sdt))
        self._status_display_combo.currentIndexChanged.connect(self._on_form_edited)

        grid.addWidget(lbl_type, 1, 0)
        grid.addWidget(self._activity_type_combo, 1, 1)
        grid.addWidget(lbl_disp, 1, 2)
        grid.addWidget(self._status_display_combo, 1, 3)

        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        v.addLayout(grid)

        self._app_meta_lbl = QLabel(
            "Create an app in the Discord Developer Portal, copy its Application ID, and paste it above."
        )
        self._app_meta_lbl.setObjectName("MutedLabel")
        self._app_meta_lbl.setWordWrap(True)
        v.addWidget(self._app_meta_lbl)

        return card

    def _build_presence_section(self) -> QFrame:
        card, v = self._make_section("Presence Text & Party", "2–128 characters per line")
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)

        self._details_edit = QLineEdit()
        self._details_edit.setMaxLength(128)
        self._details_edit.setPlaceholderText("Line 1 — e.g. Working on LumiRPC")
        self._details_edit.textChanged.connect(self._on_form_edited)

        self._details_url_edit = QLineEdit()
        self._details_url_edit.setMaxLength(256)
        self._details_url_edit.setPlaceholderText("Optional click URL (https://...)")
        self._details_url_edit.textChanged.connect(self._on_form_edited)

        self._state_edit = QLineEdit()
        self._state_edit.setMaxLength(128)
        self._state_edit.setPlaceholderText("Line 2 — e.g. In Hyprland")
        self._state_edit.textChanged.connect(self._on_form_edited)

        self._state_url_edit = QLineEdit()
        self._state_url_edit.setMaxLength(256)
        self._state_url_edit.setPlaceholderText("Optional click URL (https://...)")
        self._state_url_edit.textChanged.connect(self._on_form_edited)

        self._party_size_spin = QSpinBox()
        self._party_size_spin.setRange(0, 99999)
        self._party_size_spin.setSpecialValueText("Off")
        self._party_size_spin.valueChanged.connect(self._on_form_edited)

        self._party_max_spin = QSpinBox()
        self._party_max_spin.setRange(0, 99999)
        self._party_max_spin.setSpecialValueText("Off")
        self._party_max_spin.valueChanged.connect(self._on_form_edited)

        for row_idx, (lbl_text, edit, url_edit) in enumerate(
            [
                ("Details", self._details_edit, self._details_url_edit),
                ("State", self._state_edit, self._state_url_edit),
            ]
        ):
            lbl = QLabel(lbl_text)
            lbl.setObjectName("FieldLabel")
            grid.addWidget(lbl, row_idx, 0)
            grid.addWidget(edit, row_idx, 1)
            grid.addWidget(url_edit, row_idx, 2)

        lbl_party = QLabel("Party")
        lbl_party.setObjectName("FieldLabel")
        party_row = QHBoxLayout()
        party_row.setSpacing(8)
        party_row.addWidget(QLabel("Size:"))
        party_row.addWidget(self._party_size_spin)
        party_row.addWidget(QLabel("of Max:"))
        party_row.addWidget(self._party_max_spin)
        party_row.addStretch(1)
        grid.addWidget(lbl_party, 2, 0)
        grid.addLayout(party_row, 2, 1, 1, 2)

        grid.setColumnStretch(1, 3)
        grid.setColumnStretch(2, 2)
        v.addLayout(grid)
        return card

    def _build_timestamps_section(self) -> QFrame:
        card, v = self._make_section("Timestamps", "Elapsed, countdown, or progress bar")
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)

        lbl_mode = QLabel("Mode")
        lbl_mode.setObjectName("FieldLabel")
        self._ts_mode_combo = QComboBox()
        for mode in TimestampMode:
            self._ts_mode_combo.addItem(mode.label, mode.value)
        self._ts_mode_combo.currentIndexChanged.connect(self._on_ts_mode_changed)

        grid.addWidget(lbl_mode, 0, 0)
        grid.addWidget(self._ts_mode_combo, 0, 1, 1, 3)

        # Custom Start / End DateTime controls
        self._lbl_start = QLabel("Start Time")
        self._lbl_start.setObjectName("FieldLabel")
        self._custom_start_dt = QDateTimeEdit()
        self._custom_start_dt.setCalendarPopup(True)
        self._custom_start_dt.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self._custom_start_dt.setDateTime(QDateTime.currentDateTime())
        self._custom_start_dt.dateTimeChanged.connect(self._on_form_edited)

        self._lbl_end = QLabel("End Time")
        self._lbl_end.setObjectName("FieldLabel")
        self._custom_end_dt = QDateTimeEdit()
        self._custom_end_dt.setCalendarPopup(True)
        self._custom_end_dt.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self._custom_end_dt.setDateTime(QDateTime.currentDateTime().addSecs(3600))
        self._custom_end_dt.dateTimeChanged.connect(self._on_form_edited)

        grid.addWidget(self._lbl_start, 1, 0)
        grid.addWidget(self._custom_start_dt, 1, 1)
        grid.addWidget(self._lbl_end, 1, 2)
        grid.addWidget(self._custom_end_dt, 1, 3)

        # Countdown HH:MM:SS controls
        self._lbl_cd = QLabel("Duration")
        self._lbl_cd.setObjectName("FieldLabel")
        self._cd_box = QWidget()
        cd_row = QHBoxLayout(self._cd_box)
        cd_row.setContentsMargins(0, 0, 0, 0)
        cd_row.setSpacing(6)

        self._cd_hours = QSpinBox()
        self._cd_hours.setRange(0, 999)
        self._cd_hours.setSuffix(" h")
        self._cd_hours.valueChanged.connect(self._on_form_edited)

        self._cd_mins = QSpinBox()
        self._cd_mins.setRange(0, 59)
        self._cd_mins.setSuffix(" m")
        self._cd_mins.valueChanged.connect(self._on_form_edited)

        self._cd_secs = QSpinBox()
        self._cd_secs.setRange(0, 59)
        self._cd_secs.setSuffix(" s")
        self._cd_secs.valueChanged.connect(self._on_form_edited)

        cd_row.addWidget(self._cd_hours)
        cd_row.addWidget(self._cd_mins)
        cd_row.addWidget(self._cd_secs)
        cd_row.addStretch(1)

        grid.addWidget(self._lbl_cd, 2, 0)
        grid.addWidget(self._cd_box, 2, 1, 1, 3)

        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        v.addLayout(grid)
        return card

    def _build_images_section(self) -> QFrame:
        card, v = self._make_section(
            "Images (Assets)",
            "Uploaded asset key OR direct https:// image / GIF URL",
        )
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)

        # Large Image
        self._large_img_combo = QComboBox()
        self._large_img_combo.setEditable(True)
        self._large_img_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        if self._large_img_combo.lineEdit():
            self._large_img_combo.lineEdit().setPlaceholderText("Asset key or https://.../image.png")
            self._large_img_combo.lineEdit().textChanged.connect(self._on_form_edited)

        self._large_text_edit = QLineEdit()
        self._large_text_edit.setMaxLength(128)
        self._large_text_edit.setPlaceholderText("Hover tooltip text")
        self._large_text_edit.textChanged.connect(self._on_form_edited)

        self._large_url_edit = QLineEdit()
        self._large_url_edit.setMaxLength(256)
        self._large_url_edit.setPlaceholderText("Click URL (https://...)")
        self._large_url_edit.textChanged.connect(self._on_form_edited)

        # Small Image
        self._small_img_combo = QComboBox()
        self._small_img_combo.setEditable(True)
        self._small_img_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        if self._small_img_combo.lineEdit():
            self._small_img_combo.lineEdit().setPlaceholderText("Asset key or https://.../badge.png")
            self._small_img_combo.lineEdit().textChanged.connect(self._on_form_edited)

        self._small_text_edit = QLineEdit()
        self._small_text_edit.setMaxLength(128)
        self._small_text_edit.setPlaceholderText("Hover tooltip text")
        self._small_text_edit.textChanged.connect(self._on_form_edited)

        self._small_url_edit = QLineEdit()
        self._small_url_edit.setMaxLength(256)
        self._small_url_edit.setPlaceholderText("Click URL (https://...)")
        self._small_url_edit.textChanged.connect(self._on_form_edited)

        for row, (label, combo, tooltip, url) in enumerate(
            [
                ("Large Image", self._large_img_combo, self._large_text_edit, self._large_url_edit),
                ("Small Image", self._small_img_combo, self._small_text_edit, self._small_url_edit),
            ]
        ):
            lbl = QLabel(label)
            lbl.setObjectName("FieldLabel")
            grid.addWidget(lbl, row * 2, 0)
            grid.addWidget(combo, row * 2, 1, 1, 2)

            lbl_meta = QLabel("Tooltip / URL")
            lbl_meta.setObjectName("MutedLabel")
            grid.addWidget(lbl_meta, row * 2 + 1, 0)
            grid.addWidget(tooltip, row * 2 + 1, 1)
            grid.addWidget(url, row * 2 + 1, 2)

        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        v.addLayout(grid)
        return card

    def _build_buttons_section(self) -> QFrame:
        card, v = self._make_section(
            "Buttons",
            "Up to 2 clickable links (visible to others viewing your profile)",
        )
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)

        self._btn1_label = QLineEdit()
        self._btn1_label.setMaxLength(32)
        self._btn1_label.setPlaceholderText("Button 1 label (max 32 chars)")
        self._btn1_label.textChanged.connect(self._on_form_edited)

        self._btn1_url = QLineEdit()
        self._btn1_url.setMaxLength(512)
        self._btn1_url.setPlaceholderText("https://example.com")
        self._btn1_url.textChanged.connect(self._on_form_edited)

        self._btn2_label = QLineEdit()
        self._btn2_label.setMaxLength(32)
        self._btn2_label.setPlaceholderText("Button 2 label (max 32 chars)")
        self._btn2_label.textChanged.connect(self._on_form_edited)

        self._btn2_url = QLineEdit()
        self._btn2_url.setMaxLength(512)
        self._btn2_url.setPlaceholderText("https://github.com/...")
        self._btn2_url.textChanged.connect(self._on_form_edited)

        for idx, (lbl_edit, url_edit) in enumerate(
            [(self._btn1_label, self._btn1_url), (self._btn2_label, self._btn2_url)],
            start=1,
        ):
            lbl = QLabel(f"Button {idx}")
            lbl.setObjectName("FieldLabel")
            grid.addWidget(lbl, idx - 1, 0)
            grid.addWidget(lbl_edit, idx - 1, 1)
            grid.addWidget(url_edit, idx - 1, 2)

        grid.setColumnStretch(1, 2)
        grid.setColumnStretch(2, 3)
        v.addLayout(grid)
        return card

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self._save_current_preset)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self._apply_and_connect)
        QShortcut(QKeySequence("Ctrl+Enter"), self, activated=self._apply_and_connect)
        QShortcut(QKeySequence("Ctrl+Q"), self, activated=self.quit_application)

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

        self._tray_presets_menu = QMenu("Switch Preset", menu)
        menu.addMenu(self._tray_presets_menu)

        menu.addSeparator()
        show_action = QAction("Show / Hide Window", menu)
        show_action.triggered.connect(self._toggle_window_visibility)
        menu.addAction(show_action)

        quit_action = QAction("Quit LumiRPC", menu)
        quit_action.triggered.connect(self.quit_application)
        menu.addAction(quit_action)

        self._tray.setContextMenu(menu)
        self._tray.show()
        self._rebuild_tray_presets_menu()

    def _rebuild_tray_presets_menu(self) -> None:
        if self._tray_presets_menu is None:
            return
        self._tray_presets_menu.clear()
        group = QActionGroup(self._tray_presets_menu)
        group.setExclusive(True)
        for preset in self._store.presets:
            act = QAction(preset.name, self._tray_presets_menu)
            act.setCheckable(True)
            act.setChecked(preset.id == self._store.active_preset_id)
            pid = preset.id
            act.triggered.connect(lambda _checked=False, p_id=pid: self._select_preset_by_id(p_id))
            group.addAction(act)
            self._tray_presets_menu.addAction(act)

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

    # ------------------------------------------------------------------ Theme & Helpers

    def _apply_theme(self, theme: str) -> None:
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setStyleSheet(build_stylesheet(theme))
        self._preview.set_theme(theme)

    def _append_log(self, msg: str) -> None:
        ts = time.strftime("%H:%M:%S")
        self._log_view.appendPlainText(f"[{ts}] {msg}")

    # ------------------------------------------------------------------ Preset Form Sync

    def _refresh_preset_combo(self) -> None:
        self._loading_form = True
        try:
            self._preset_combo.clear()
            active_idx = 0
            for idx, preset in enumerate(self._store.presets):
                self._preset_combo.addItem(preset.name, preset.id)
                if preset.id == self._store.active_preset_id:
                    active_idx = idx
            self._preset_combo.setCurrentIndex(active_idx)
            self._btn_delete_preset.setEnabled(len(self._store.presets) > 1)
        finally:
            self._loading_form = False
        self._rebuild_tray_presets_menu()

    def _refresh_recent_client_ids(self, current_cid: str) -> None:
        self._client_id_combo.blockSignals(True)
        self._client_id_combo.clear()
        for cid in self._store.recent_client_ids:
            self._client_id_combo.addItem(cid)
        self._client_id_combo.setEditText(current_cid)
        self._client_id_combo.blockSignals(False)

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
            self._refresh_recent_client_ids(preset.client_id)

            idx_type = self._activity_type_combo.findData(int(preset.activity_type))
            self._activity_type_combo.setCurrentIndex(max(0, idx_type))

            idx_disp = self._status_display_combo.findData(int(preset.status_display_type))
            self._status_display_combo.setCurrentIndex(max(0, idx_disp))

            self._details_edit.setText(preset.details)
            self._details_url_edit.setText(preset.details_url)
            self._state_edit.setText(preset.state)
            self._state_url_edit.setText(preset.state_url)

            self._party_size_spin.setValue(max(0, preset.party_size))
            self._party_max_spin.setValue(max(0, preset.party_max))

            idx_ts = self._ts_mode_combo.findData(preset.timestamp_mode)
            self._ts_mode_combo.setCurrentIndex(max(0, idx_ts))

            now_epoch = int(time.time())
            start_epoch = preset.custom_start_ts if preset.custom_start_ts > 0 else now_epoch
            end_epoch = preset.custom_end_ts if preset.custom_end_ts > 0 else now_epoch + 3600
            self._custom_start_dt.setDateTime(QDateTime.fromSecsSinceEpoch(start_epoch))
            self._custom_end_dt.setDateTime(QDateTime.fromSecsSinceEpoch(end_epoch))

            cd = max(1, int(preset.countdown_seconds))
            h, rem = divmod(cd, 3600)
            m, s = divmod(rem, 60)
            self._cd_hours.setValue(h)
            self._cd_mins.setValue(m)
            self._cd_secs.setValue(s)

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

            if cached_info:
                self._app_meta_lbl.setText(
                    f"Application: {cached_info.name or preset.client_id} — "
                    f"{len(cached_info.assets)} uploaded asset(s) available."
                )
            elif preset.app_name:
                self._app_meta_lbl.setText(f"Application: {preset.app_name}")
            else:
                self._app_meta_lbl.setText(
                    "Create an app in the Discord Developer Portal, copy its Application ID, and paste it above."
                )
        finally:
            self._loading_form = False

        self._update_timestamp_controls_visibility()
        self._preview.set_app_info(self._app_cache.get(preset.client_id.strip()))
        self._on_form_edited()

    def _collect_preset_from_form(self) -> Preset:
        base = self._store.active_preset
        cid = self._client_id_combo.currentText().strip()
        cached_info = self._app_cache.get(cid)
        app_name = cached_info.name if cached_info and cached_info.name else (
            base.app_name if base.client_id.strip() == cid else ""
        )

        countdown = (
            self._cd_hours.value() * 3600
            + self._cd_mins.value() * 60
            + self._cd_secs.value()
        )

        return Preset(
            id=base.id,
            name=base.name,
            client_id=cid,
            app_name=app_name,
            activity_type=int(self._activity_type_combo.currentData() or 0),
            status_display_type=int(self._status_display_combo.currentData() or 0),
            details=self._details_edit.text(),
            details_url=self._details_url_edit.text(),
            state=self._state_edit.text(),
            state_url=self._state_url_edit.text(),
            party_size=int(self._party_size_spin.value()),
            party_max=int(self._party_max_spin.value()),
            timestamp_mode=str(self._ts_mode_combo.currentData() or TimestampMode.NONE.value),
            custom_start_ts=int(self._custom_start_dt.dateTime().toSecsSinceEpoch()),
            custom_end_ts=int(self._custom_end_dt.dateTime().toSecsSinceEpoch()),
            countdown_seconds=countdown,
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

    def _update_timestamp_controls_visibility(self) -> None:
        mode = str(self._ts_mode_combo.currentData() or TimestampMode.NONE.value)
        show_start = mode in (TimestampMode.CUSTOM_START.value, TimestampMode.CUSTOM_RANGE.value)
        show_end = mode == TimestampMode.CUSTOM_RANGE.value
        show_cd = mode == TimestampMode.CUSTOM_COUNTDOWN.value

        self._lbl_start.setVisible(show_start)
        self._custom_start_dt.setVisible(show_start)
        self._lbl_end.setVisible(show_end)
        self._custom_end_dt.setVisible(show_end)
        self._lbl_cd.setVisible(show_cd)
        self._cd_box.setVisible(show_cd)

    def _on_ts_mode_changed(self) -> None:
        self._update_timestamp_controls_visibility()
        self._on_form_edited()

    def _on_form_edited(self) -> None:
        if self._loading_form:
            return
        preset = self._collect_preset_from_form()
        self._preview.update_preset(preset)

        errors = preset.validate()
        if errors:
            self._validation_lbl.setText("• " + "\n• ".join(errors))
            self._validation_banner.show()
        else:
            self._validation_banner.hide()

    # ------------------------------------------------------------------ Preset Actions

    def _persist_active_form(self) -> Preset:
        preset = self._collect_preset_from_form()
        self._store.upsert_preset(preset)
        self._store.save()
        return preset

    def _save_current_preset(self) -> None:
        preset = self._persist_active_form()
        self._refresh_recent_client_ids(preset.client_id)
        self._append_log(f"Saved preset '{preset.name}'.")

    def _select_preset_by_id(self, preset_id: str, force_update: bool = False) -> None:
        if preset_id == self._store.active_preset_id and not force_update:
            return
        # Save edits to current preset first
        self._persist_active_form()
        target = self._store.get_by_id(preset_id)
        if target is None:
            return
        self._store.active_preset_id = target.id
        self._store.save()
        self._refresh_preset_combo()
        self._load_preset_into_form(target)
        self._append_log(f"Switched to preset '{target.name}'.")

        if (self._rpc.want_connected and self._store.settings.auto_update_on_switch) or force_update:
            if not target.validate():
                self._rpc.connect_or_update(target, socket_path=self._store.settings.ipc_socket_path)

    def _on_preset_combo_changed(self, index: int) -> None:
        if self._loading_form or index < 0:
            return
        pid = str(self._preset_combo.itemData(index) or "")
        if pid:
            self._select_preset_by_id(pid)

    def _new_preset(self) -> None:
        name, ok = QInputDialog.getText(self, "New Preset", "Preset name:")
        if not ok or not name.strip():
            return
        self._persist_active_form()
        preset = self._store.create_preset(name.strip())
        self._store.save()
        self._refresh_preset_combo()
        self._load_preset_into_form(preset)
        self._append_log(f"Created preset '{preset.name}'.")

    def _duplicate_preset(self) -> None:
        cur = self._persist_active_form()
        name, ok = QInputDialog.getText(
            self, "Duplicate Preset", "New preset name:", text=f"{cur.name} Copy"
        )
        if not ok or not name.strip():
            return
        preset = self._store.create_preset(name.strip(), base=cur)
        self._store.save()
        self._refresh_preset_combo()
        self._load_preset_into_form(preset)
        self._append_log(f"Duplicated '{cur.name}' as '{preset.name}'.")

    def _rename_preset(self) -> None:
        cur = self._persist_active_form()
        name, ok = QInputDialog.getText(self, "Rename Preset", "New name:", text=cur.name)
        if not ok or not name.strip():
            return
        cur.name = name.strip()
        self._store.upsert_preset(cur)
        self._store.save()
        self._refresh_preset_combo()
        self._append_log(f"Renamed preset to '{cur.name}'.")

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
        self._refresh_preset_combo()
        self._load_preset_into_form(self._store.active_preset)
        self._append_log(f"Deleted preset '{cur.name}'.")

    def _import_preset(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, "Import LumiRPC Preset", str(Path.home()), "JSON Files (*.json);;All Files (*)"
        )
        if not path_str:
            return
        try:
            self._persist_active_form()
            preset = self._store.import_preset(Path(path_str))
            self._store.save()
            self._refresh_preset_combo()
            self._load_preset_into_form(preset)
            self._append_log(f"Imported preset '{preset.name}' from {path_str}.")
        except Exception as exc:
            QMessageBox.warning(self, "Import Failed", str(exc))

    def _export_preset(self) -> None:
        preset = self._persist_active_form()
        safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in preset.name) or "preset"
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Export LumiRPC Preset",
            str(Path.home() / f"{safe_name}.lumirpc.json"),
            "JSON Files (*.json);;All Files (*)",
        )
        if not path_str:
            return
        try:
            self._store.export_preset(preset, Path(path_str))
            self._append_log(f"Exported preset '{preset.name}' to {path_str}.")
        except Exception as exc:
            QMessageBox.warning(self, "Export Failed", str(exc))

    def _clear_presence_fields(self) -> None:
        self._loading_form = True
        try:
            self._details_edit.clear()
            self._details_url_edit.clear()
            self._state_edit.clear()
            self._state_url_edit.clear()
            self._party_size_spin.setValue(0)
            self._party_max_spin.setValue(0)
            self._ts_mode_combo.setCurrentIndex(0)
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
        self._update_timestamp_controls_visibility()
        self._on_form_edited()

    # ------------------------------------------------------------------ Discord API Assets

    def _fetch_app_assets(self) -> None:
        cid = self._client_id_combo.currentText().strip()
        if not cid or not cid.isdigit():
            QMessageBox.information(
                self,
                "Client ID Required",
                "Enter a valid numeric Discord Application ID first.",
            )
            return

        self._fetch_app_btn.setEnabled(False)
        self._fetch_app_btn.setText("Fetching…")
        self._append_log(f"Fetching Discord application metadata & assets for {cid}…")

        def worker() -> None:
            try:
                info = fetch_application_info(cid)
                self._bridge.app_info_loaded.emit(info, "")
            except Exception as exc:
                self._bridge.app_info_loaded.emit(None, str(exc))

        threading.Thread(target=worker, name="lumirpc-assets", daemon=True).start()

    def _on_app_info_loaded(self, info: DiscordAppInfo | None, error_msg: str) -> None:
        self._fetch_app_btn.setEnabled(True)
        self._fetch_app_btn.setText("Fetch Assets")

        if error_msg or info is None:
            self._append_log(f"Asset fetch failed: {error_msg}")
            self._app_meta_lbl.setText(f"Could not fetch app info: {error_msg}")
            return

        self._app_cache[info.client_id] = info
        self._populate_asset_combos(info)
        self._preview.set_app_info(info)

        cur = self._store.active_preset
        if cur.client_id.strip() == info.client_id and info.name:
            cur.app_name = info.name
            self._store.save()

        self._app_meta_lbl.setText(
            f"Application: {info.name or info.client_id} — "
            f"{len(info.assets)} uploaded asset(s) loaded."
        )
        self._append_log(
            f"Loaded app '{info.name}' ({len(info.assets)} asset(s))."
        )
        self._on_form_edited()

    # ------------------------------------------------------------------ RPC Connection

    def _toggle_connect(self) -> None:
        if self._rpc.want_connected:
            self._rpc.disconnect()
        else:
            self._apply_and_connect()

    def _apply_and_connect(self) -> None:
        preset = self._persist_active_form()
        errors = preset.validate()
        if errors:
            self._validation_lbl.setText("• " + "\n• ".join(errors))
            self._validation_banner.show()
            self._append_log("Cannot connect: fix validation errors first.")
            return

        self._refresh_recent_client_ids(preset.client_id)
        self._rpc.connect_or_update(preset, socket_path=self._store.settings.ipc_socket_path)
        self._update_connect_button_style()

        # Opportunistically fetch app info in background if not yet cached
        cid = preset.client_id.strip()
        if cid and cid not in self._app_cache:
            def _bg_fetch() -> None:
                try:
                    info = fetch_application_info(cid)
                    self._bridge.app_info_loaded.emit(info, "")
                except Exception:
                    pass
            threading.Thread(target=_bg_fetch, daemon=True).start()

    def _update_connect_button_style(self) -> None:
        if self._rpc.want_connected:
            self._connect_btn.setText("Disconnect")
            self._connect_btn.setObjectName("DisconnectButton")
            if self._tray_connect_action:
                self._tray_connect_action.setText("Disconnect")
        else:
            self._connect_btn.setText("Connect")
            self._connect_btn.setObjectName("ConnectButton")
            if self._tray_connect_action:
                self._tray_connect_action.setText("Connect")
        # Refresh QSS selector match after changing objectName
        self._connect_btn.style().unpolish(self._connect_btn)
        self._connect_btn.style().polish(self._connect_btn)

    def _on_rpc_status(self, event: RPCStatusEvent) -> None:
        self._rpc_state = event.state
        p = get_palette(self._store.settings.theme)

        color_map = {
            "connected": p["green"],
            "connecting": p["amber"],
            "reconnecting": p["amber"],
            "error": p["red"],
            "disconnected": p["text_muted"],
        }
        dot_color = color_map.get(event.state, p["text_muted"])
        self._status_dot.setStyleSheet(f"color: {dot_color}; font-size: 14px;")
        self._status_lbl.setText(event.message)

        if event.socket_path and event.state == "connected":
            self._socket_info_lbl.setText(f"Socket: {event.socket_path}")
        elif self._store.settings.ipc_socket_path:
            self._socket_info_lbl.setText(f"Socket: {self._store.settings.ipc_socket_path}")
        else:
            self._socket_info_lbl.setText("Socket: Auto-detect")

        self._preview.set_user(event.user if event.state == "connected" else None)
        self._preview.set_connection_times(event.connected_at, event.updated_at)
        self._update_connect_button_style()
        self._append_log(f"[{event.state.upper()}] {event.message}")

        if self._tray is not None:
            self._tray.setIcon(build_tray_icon(event.state))
            preset_name = self._store.active_preset.name
            if event.state == "connected":
                tip = f"{__app_name__} — Connected ({preset_name})"
                if self._tray_status_action:
                    self._tray_status_action.setText(f"Connected · {preset_name}")
            elif event.state in ("connecting", "reconnecting"):
                tip = f"{__app_name__} — {event.state.title()}…"
                if self._tray_status_action:
                    self._tray_status_action.setText(f"{event.state.title()}…")
            else:
                tip = f"{__app_name__} — Disconnected"
                if self._tray_status_action:
                    self._tray_status_action.setText("Disconnected")
            self._tray.setToolTip(tip)

    # ------------------------------------------------------------------ Settings & Single Instance

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self._store.settings, self)
        if dlg.exec() != SettingsDialog.DialogCode.Accepted:
            return
        new_settings = dlg.result_settings()
        old_socket = self._store.settings.ipc_socket_path
        self._store.settings = new_settings
        self._store.save()

        self._apply_theme(new_settings.theme)
        self._rpc.set_reconnect_interval(new_settings.reconnect_interval)
        try:
            set_autostart(new_settings.autostart, minimized=new_settings.start_minimized)
        except OSError as exc:
            self._append_log(f"Autostart update failed: {exc}")

        if new_settings.ipc_socket_path != old_socket and self._rpc.want_connected:
            self._apply_and_connect()
        self._append_log("Settings saved.")

    def _on_instance_command(self, data: dict[str, Any]) -> None:
        cmd = str(data.get("cmd") or "")
        if cmd == "show":
            self.bring_to_front()
        elif cmd == "disconnect":
            self._rpc.disconnect()
        elif cmd == "preset":
            name = str(data.get("name") or "")
            preset = self._store.get_by_name(name)
            if preset is not None:
                self._select_preset_by_id(preset.id, force_update=True)
            else:
                self._append_log(f"Remote command: preset '{name}' not found.")

    def trigger_startup_actions(self, initial_preset_name: str = "") -> None:
        if initial_preset_name:
            found = self._store.get_by_name(initial_preset_name)
            if found is not None:
                self._store.active_preset_id = found.id
                self._refresh_preset_combo()
                self._load_preset_into_form(found)

        if self._store.settings.auto_connect or bool(initial_preset_name):
            preset = self._store.active_preset
            if not preset.validate():
                self._apply_and_connect()

    # ------------------------------------------------------------------ Window Lifecycle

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

    # Allow Ctrl+C in terminal to quit cleanly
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
