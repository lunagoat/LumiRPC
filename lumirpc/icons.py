"""SVG application icon and dynamic system tray badge renderer."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QByteArray, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtSvg import QSvgRenderer


_FALLBACK_SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#1E1F2E"/>
      <stop offset="55%" stop-color="#2B2D5C"/>
      <stop offset="100%" stop-color="#4752C4"/>
    </linearGradient>
    <linearGradient id="glow" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#A5B4FC"/>
      <stop offset="50%" stop-color="#818CF8"/>
      <stop offset="100%" stop-color="#38BDF8"/>
    </linearGradient>
    <linearGradient id="spark" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#FEF08A"/>
      <stop offset="100%" stop-color="#38BDF8"/>
    </linearGradient>
  </defs>
  <rect x="6" y="6" width="116" height="116" rx="28" fill="url(#bg)"/>
  <path d="M74.5 29.5C55.4 31.2 40.5 47.2 40.5 66.8c0 20.7 16.8 37.5 37.5 37.5 7.9 0 15.2-2.4 21.3-6.6-15.4-1.3-27.5-14.2-27.5-29.9 0-16.6 13.4-30 30-30 .8 0 1.6 0 2.4.1-8.1-6.1-18.3-9.3-29.7-8.4z"
        fill="url(#glow)" transform="translate(-8, -2)"/>
  <path d="M88 30 L92.2 41.8 L104 46 L92.2 50.2 L88 62 L83.8 50.2 L72 46 L83.8 41.8 Z"
        fill="url(#spark)"/>
</svg>"""


def _load_svg_bytes() -> bytes:
    candidates = [
        Path(__file__).resolve().parent.parent / "assets" / "lumirpc.svg",
        Path(__file__).resolve().parent / "lumirpc.svg",
        Path.home() / ".local" / "share" / "icons" / "hicolor" / "scalable" / "apps" / "lumirpc.svg",
        Path("/usr/share/icons/hicolor/scalable/apps/lumirpc.svg"),
    ]
    for path in candidates:
        if path.is_file():
            try:
                return path.read_bytes()
            except OSError:
                continue
    return _FALLBACK_SVG


def render_app_pixmap(size: int = 64, status_color: str | None = None, dimmed: bool = False) -> QPixmap:
    """Render the LumiRPC SVG logo at the requested pixel size with an optional status dot."""
    svg_data = QByteArray(_load_svg_bytes())
    renderer = QSvgRenderer(svg_data)

    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    if dimmed:
        painter.setOpacity(0.55)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.setOpacity(1.0)

    if status_color:
        dot_radius = max(4.0, size * 0.17)
        cx = size - dot_radius - max(1.0, size * 0.04)
        cy = size - dot_radius - max(1.0, size * 0.04)
        painter.setPen(QPen(QColor("#111214"), max(1.5, size * 0.055)))
        painter.setBrush(QColor(status_color))
        painter.drawEllipse(
            QRectF(cx - dot_radius, cy - dot_radius, dot_radius * 2, dot_radius * 2)
        )

    painter.end()
    return pixmap


def build_app_icon() -> QIcon:
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128):
        icon.addPixmap(render_app_pixmap(sz))
    return icon


def build_tray_icon(state: str = "disconnected") -> QIcon:
    """Build a crisp tray icon reflecting RPC connection state."""
    if state == "connected":
        color, dimmed = "#23A55A", False
    elif state in ("connecting", "reconnecting"):
        color, dimmed = "#F0B232", False
    elif state == "error":
        color, dimmed = "#F23F43", False
    else:
        color, dimmed = "#80848E", True

    icon = QIcon()
    for sz in (22, 32, 48, 64):
        icon.addPixmap(render_app_pixmap(sz, status_color=color, dimmed=dimmed))
    return icon
