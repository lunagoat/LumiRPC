"""Real-time Discord Rich Presence profile card preview widget."""

from __future__ import annotations

import time
from typing import Callable

from PyQt6.QtCore import Qt, QTimer, QUrl
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from lumirpc.assets import DiscordAppInfo
from lumirpc.icons import render_app_pixmap
from lumirpc.models import ActivityType, DiscordUser, Preset
from lumirpc.ui.theme import get_palette


def _round_pixmap(src: QPixmap, size: int, radius: float) -> QPixmap:
    if src.isNull():
        return QPixmap()
    scaled = src.scaled(
        size,
        size,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    x = max(0, (scaled.width() - size) // 2)
    y = max(0, (scaled.height() - size) // 2)
    cropped = scaled.copy(x, y, size, size)

    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    path = QPainterPath()
    path.addRoundedRect(0.0, 0.0, float(size), float(size), radius, radius)
    painter.setClipPath(path)
    painter.drawPixmap(0, 0, cropped)
    painter.end()
    return out


def _format_duration(seconds: int) -> str:
    sec = max(0, int(seconds))
    hours, rem = divmod(sec, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


class _AssetCompositeWidget(QWidget):
    """Renders Discord's Large Image (rounded square) + Small Image (circular badge)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(78, 78)
        self._large: QPixmap | None = None
        self._small: QPixmap | None = None
        self._has_small = False
        self._border_color = "#111214"
        self._placeholder_bg = "#2B2D31"

        self._large_label = QLabel(self)
        self._large_label.setGeometry(0, 0, 72, 72)
        self._large_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._small_label = QLabel(self)
        self._small_label.setGeometry(50, 50, 28, 28)
        self._small_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._small_label.hide()

        self._render()

    def set_theme_colors(self, card_bg: str, placeholder_bg: str) -> None:
        self._border_color = card_bg
        self._placeholder_bg = placeholder_bg
        self._render()

    def set_images(
        self,
        large: QPixmap | None,
        small: QPixmap | None,
        *,
        show_small: bool,
        large_tooltip: str = "",
        small_tooltip: str = "",
    ) -> None:
        self._large = large
        self._small = small
        self._has_small = show_small
        self._large_label.setToolTip(large_tooltip)
        self._small_label.setToolTip(small_tooltip)
        self._render()

    def _render(self) -> None:
        if self._large is not None and not self._large.isNull():
            pix = _round_pixmap(self._large, 72, 10.0)
        else:
            pix = QPixmap(72, 72)
            pix.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pix)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setBrush(QColor(self._placeholder_bg))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(0, 0, 72, 72, 10, 10)
            logo = render_app_pixmap(40, dimmed=True)
            painter.drawPixmap(16, 16, logo)
            painter.end()
        self._large_label.setPixmap(pix)

        if self._has_small:
            badge = QPixmap(28, 28)
            badge.fill(Qt.GlobalColor.transparent)
            painter = QPainter(badge)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setBrush(QColor(self._border_color))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(0, 0, 28, 28)

            if self._small is not None and not self._small.isNull():
                inner = _round_pixmap(self._small, 22, 11.0)
                painter.drawPixmap(3, 3, inner)
            else:
                painter.setBrush(QColor("#5865F2"))
                painter.setPen(QPen(QColor(self._border_color), 1))
                painter.drawEllipse(3, 3, 22, 22)
            painter.end()
            self._small_label.setPixmap(badge)
            self._small_label.show()
        else:
            self._small_label.hide()


class DiscordPreviewCard(QFrame):
    """Live preview of how the current Rich Presence looks on a Discord profile."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PreviewOuter")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self._theme = "dark"
        self._preset: Preset | None = None
        self._app_info: DiscordAppInfo | None = None
        self._user: DiscordUser | None = None
        self._connected_at: float | None = None
        self._updated_at: float | None = None
        self._preview_started_at = time.time()

        self._net = QNetworkAccessManager(self)
        self._pixmap_cache: dict[str, QPixmap] = {}
        self._pending_urls: set[str] = set()

        self._build_ui()

        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(1000)
        self._tick_timer.timeout.connect(self._update_time_display)
        self._tick_timer.start()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 16)
        root.setSpacing(12)

        # User header row
        user_row = QHBoxLayout()
        user_row.setSpacing(10)

        self._avatar_label = QLabel()
        self._avatar_label.setFixedSize(36, 36)
        user_row.addWidget(self._avatar_label)

        user_text = QVBoxLayout()
        user_text.setSpacing(1)
        self._user_name_lbl = QLabel("LumiRPC Preview")
        self._user_name_lbl.setStyleSheet("font-weight: 700; font-size: 14px;")
        self._user_handle_lbl = QLabel("Not connected — live preview")
        self._user_handle_lbl.setObjectName("MutedLabel")
        user_text.addWidget(self._user_name_lbl)
        user_text.addWidget(self._user_handle_lbl)
        user_row.addLayout(user_text, 1)

        root.addLayout(user_row)

        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setStyleSheet("background-color: rgba(128, 132, 142, 0.25); max-height: 1px;")
        root.addWidget(divider)

        # Activity header ("Playing", "Listening to", etc.)
        self._activity_header_lbl = QLabel("Playing")
        self._activity_header_lbl.setStyleSheet(
            "font-size: 11px; font-weight: 800; letter-spacing: 0.4px;"
        )
        root.addWidget(self._activity_header_lbl)

        # Body: composite image + text stack
        body_row = QHBoxLayout()
        body_row.setSpacing(12)
        body_row.setAlignment(Qt.AlignmentFlag.AlignTop)

        self._asset_widget = _AssetCompositeWidget()
        body_row.addWidget(self._asset_widget)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        text_col.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self._app_name_lbl = QLabel("Custom Application")
        self._app_name_lbl.setStyleSheet("font-size: 14px; font-weight: 700;")
        self._app_name_lbl.setWordWrap(True)

        self._details_lbl = QLabel("")
        self._details_lbl.setWordWrap(True)

        self._state_lbl = QLabel("")
        self._state_lbl.setWordWrap(True)

        self._time_lbl = QLabel("")
        self._time_lbl.setStyleSheet("font-size: 12px; font-weight: 600;")

        text_col.addWidget(self._app_name_lbl)
        text_col.addWidget(self._details_lbl)
        text_col.addWidget(self._state_lbl)
        text_col.addWidget(self._time_lbl)

        body_row.addLayout(text_col, 1)
        root.addLayout(body_row)

        # Progress bar row (used when both start & end exist, e.g. Listening / Countdown)
        self._progress_box = QWidget()
        prog_layout = QVBoxLayout(self._progress_box)
        prog_layout.setContentsMargins(0, 2, 0, 0)
        prog_layout.setSpacing(4)

        self._progress_bar = QProgressBar()
        self._progress_bar.setObjectName("PreviewProgress")
        self._progress_bar.setTextVisible(False)
        self._progress_bar.setRange(0, 1000)
        prog_layout.addWidget(self._progress_bar)

        prog_times = QHBoxLayout()
        prog_times.setContentsMargins(0, 0, 0, 0)
        self._prog_left_lbl = QLabel("00:00")
        self._prog_left_lbl.setObjectName("MutedLabel")
        self._prog_right_lbl = QLabel("00:00")
        self._prog_right_lbl.setObjectName("MutedLabel")
        prog_times.addWidget(self._prog_left_lbl)
        prog_times.addStretch(1)
        prog_times.addWidget(self._prog_right_lbl)
        prog_layout.addLayout(prog_times)

        self._progress_box.hide()
        root.addWidget(self._progress_box)

        # Buttons preview (up to 2)
        self._btn1 = QPushButton("")
        self._btn1.setObjectName("PreviewButton")
        self._btn1.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn1.hide()

        self._btn2 = QPushButton("")
        self._btn2.setObjectName("PreviewButton")
        self._btn2.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn2.hide()

        root.addWidget(self._btn1)
        root.addWidget(self._btn2)

        self._render_default_avatar()

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        p = get_palette(theme)
        self._asset_widget.set_theme_colors(p["bg_card"], p["bg_surface"])
        self._refresh_visuals()

    def set_user(self, user: DiscordUser | None) -> None:
        self._user = user
        if user and (user.display_name or user.username):
            self._user_name_lbl.setText(user.display_name)
            self._user_handle_lbl.setText(user.handle or f"ID {user.id}")
            if user.avatar_url:
                self._fetch_image(user.avatar_url, self._render_user_avatar)
            else:
                self._render_default_avatar()
        else:
            self._user_name_lbl.setText("LumiRPC Preview")
            self._user_handle_lbl.setText("Not connected — live preview")
            self._render_default_avatar()

    def set_connection_times(
        self, connected_at: float | None, updated_at: float | None
    ) -> None:
        self._connected_at = connected_at
        self._updated_at = updated_at
        self._update_time_display()

    def set_app_info(self, app_info: DiscordAppInfo | None) -> None:
        self._app_info = app_info
        self._refresh_visuals()

    def update_preset(self, preset: Preset) -> None:
        self._preset = Preset.from_dict(preset.to_dict())
        self._refresh_visuals()

    def _render_default_avatar(self) -> None:
        pix = render_app_pixmap(36)
        self._avatar_label.setPixmap(_round_pixmap(pix, 36, 18.0))

    def _render_user_avatar(self, pixmap: QPixmap) -> None:
        if not pixmap.isNull():
            self._avatar_label.setPixmap(_round_pixmap(pixmap, 36, 18.0))

    def _fetch_image(self, url: str, callback: Callable[[QPixmap], None]) -> None:
        if not url:
            return
        if url in self._pixmap_cache:
            callback(self._pixmap_cache[url])
            return
        if url in self._pending_urls:
            return
        self._pending_urls.add(url)

        req = QNetworkRequest(QUrl(url))
        req.setRawHeader(b"User-Agent", b"LumiRPC/0.1.0")
        reply = self._net.get(req)

        def on_finished(r: QNetworkReply = reply, target_url: str = url) -> None:
            self._pending_urls.discard(target_url)
            if r.error() == QNetworkReply.NetworkError.NoError:
                data = bytes(r.readAll())
                pix = QPixmap()
                if pix.loadFromData(data):
                    self._pixmap_cache[target_url] = pix
                    callback(pix)
            r.deleteLater()

        reply.finished.connect(on_finished)

    def _resolve_asset_url(self, key_or_url: str) -> str:
        val = key_or_url.strip()
        if not val:
            return ""
        if val.lower().startswith(("http://", "https://")):
            return val
        if self._app_info and self._preset and self._app_info.client_id == self._preset.client_id.strip():
            return self._app_info.resolve_image_url(val)
        return ""

    def _refresh_visuals(self) -> None:
        preset = self._preset
        if preset is None:
            return
        p = get_palette(self._theme)

        try:
            act_type = ActivityType(int(preset.activity_type))
        except ValueError:
            act_type = ActivityType.PLAYING

        app_name = preset.activity_name.strip() or preset.app_name.strip()
        if not app_name and self._app_info and self._app_info.client_id == preset.client_id.strip():
            app_name = self._app_info.name
        if not app_name:
            app_name = f"App {preset.client_id.strip()}" if preset.client_id.strip() else "Your Discord App"

        if act_type == ActivityType.PLAYING:
            self._activity_header_lbl.setText("Playing")
        else:
            self._activity_header_lbl.setText(f"{act_type.preview_header} {app_name}")

        self._app_name_lbl.setText(app_name)
        self._app_name_lbl.setVisible(act_type == ActivityType.PLAYING)

        details = preset.details.strip()
        if details:
            self._details_lbl.setText(details)
            self._details_lbl.setToolTip(preset.details_url.strip() or "")
            deco = "text-decoration: underline;" if preset.details_url.strip() else ""
            weight = "font-weight: 700;" if act_type != ActivityType.PLAYING else ""
            self._details_lbl.setStyleSheet(f"color: {p['text_primary']}; {weight} {deco}")
            self._details_lbl.show()
        else:
            self._details_lbl.hide()

        state = preset.state.strip()
        if state:
            if preset.party_size > 0 and preset.party_max >= preset.party_size:
                state_text = f"{state} ({preset.party_size} of {preset.party_max})"
            else:
                state_text = state
            self._state_lbl.setText(state_text)
            self._state_lbl.setToolTip(preset.state_url.strip() or "")
            deco = "text-decoration: underline;" if preset.state_url.strip() else ""
            self._state_lbl.setStyleSheet(f"color: {p['text_secondary']}; {deco}")
            self._state_lbl.show()
        else:
            self._state_lbl.hide()

        # Images
        large_url = self._resolve_asset_url(preset.large_image)
        if not large_url and not preset.large_image.strip():
            # Fallback to app icon if fetched
            if self._app_info and self._app_info.client_id == preset.client_id.strip():
                large_url = self._app_info.icon_url
        small_url = self._resolve_asset_url(preset.small_image)

        large_pix = self._pixmap_cache.get(large_url) if large_url else None
        small_pix = self._pixmap_cache.get(small_url) if small_url else None

        self._asset_widget.set_images(
            large_pix,
            small_pix,
            show_small=bool(preset.small_image.strip()),
            large_tooltip=preset.large_text.strip(),
            small_tooltip=preset.small_text.strip(),
        )

        if large_url and large_pix is None:
            self._fetch_image(large_url, lambda _pix: self._refresh_visuals())
        if small_url and small_pix is None:
            self._fetch_image(small_url, lambda _pix: self._refresh_visuals())

        # Buttons
        for btn, lbl, url in [
            (self._btn1, preset.button1_label.strip(), preset.button1_url.strip()),
            (self._btn2, preset.button2_label.strip(), preset.button2_url.strip()),
        ]:
            if lbl and url:
                btn.setText(lbl)
                btn.setToolTip(url)
                btn.show()
            else:
                btn.hide()

        self._update_time_display()

    def _update_time_display(self) -> None:
        preset = self._preset
        if preset is None:
            self._time_lbl.hide()
            self._progress_box.hide()
            return

        now = time.time()
        ts = preset.compute_timestamps(
            connected_at=self._connected_at or self._preview_started_at,
            updated_at=self._updated_at or self._preview_started_at,
            app_started_at=self._preview_started_at,
            now=now,
        )
        if not ts:
            self._time_lbl.hide()
            self._progress_box.hide()
            return

        start = ts.get("start")
        end = ts.get("end")
        p = get_palette(self._theme)

        if start is not None and end is not None and end > start:
            total = end - start
            elapsed = max(0, min(total, int(now - start)))
            remaining = max(0, int(end - now))
            pct = int((elapsed / total) * 1000)

            try:
                act_type = ActivityType(int(preset.activity_type))
            except ValueError:
                act_type = ActivityType.PLAYING

            if act_type in (ActivityType.LISTENING, ActivityType.WATCHING):
                self._time_lbl.hide()
                self._progress_bar.setValue(pct)
                self._prog_left_lbl.setText(_format_duration(elapsed))
                self._prog_right_lbl.setText(_format_duration(total))
                self._progress_box.show()
            else:
                self._progress_box.hide()
                self._time_lbl.setStyleSheet(f"color: {p['green']}; font-size: 12px; font-weight: 600;")
                self._time_lbl.setText(f"{_format_duration(remaining)} left")
                self._time_lbl.show()
        elif end is not None:
            self._progress_box.hide()
            remaining = max(0, int(end - now))
            self._time_lbl.setStyleSheet(f"color: {p['green']}; font-size: 12px; font-weight: 600;")
            self._time_lbl.setText(f"{_format_duration(remaining)} left")
            self._time_lbl.show()
        elif start is not None:
            self._progress_box.hide()
            elapsed = max(0, int(now - start))
            self._time_lbl.setStyleSheet(f"color: {p['green']}; font-size: 12px; font-weight: 600;")
            self._time_lbl.setText(f"{_format_duration(elapsed)} elapsed")
            self._time_lbl.show()
        else:
            self._time_lbl.hide()
            self._progress_box.hide()
