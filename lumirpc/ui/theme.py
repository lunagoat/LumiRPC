"""Discord-inspired Dark and Light QSS themes for LumiRPC."""

from __future__ import annotations

DARK_PALETTE = {
    "bg_window": "#1E1F22",
    "bg_surface": "#2B2D31",
    "bg_elevated": "#313338",
    "bg_input": "#1E1F22",
    "bg_card": "#111214",
    "border": "#3F4147",
    "border_focus": "#5865F2",
    "text_primary": "#F2F3F5",
    "text_secondary": "#B5BAC1",
    "text_muted": "#80848E",
    "accent": "#5865F2",
    "accent_hover": "#4752C4",
    "accent_pressed": "#3C45A5",
    "green": "#23A55A",
    "green_hover": "#1E8E4C",
    "red": "#DA373C",
    "red_hover": "#B82C31",
    "amber": "#F0B232",
    "btn_secondary": "#383A40",
    "btn_secondary_hover": "#43464E",
}

LIGHT_PALETTE = {
    "bg_window": "#F2F3F5",
    "bg_surface": "#FFFFFF",
    "bg_elevated": "#EBEDEF",
    "bg_input": "#F2F3F5",
    "bg_card": "#FFFFFF",
    "border": "#D4D7DC",
    "border_focus": "#5865F2",
    "text_primary": "#060607",
    "text_secondary": "#4E5058",
    "text_muted": "#6D6F78",
    "accent": "#5865F2",
    "accent_hover": "#4752C4",
    "accent_pressed": "#3C45A5",
    "green": "#1E8E4C",
    "green_hover": "#18763F",
    "red": "#D83C3E",
    "red_hover": "#B92E30",
    "amber": "#C98908",
    "btn_secondary": "#E3E5E8",
    "btn_secondary_hover": "#D4D7DC",
}


def get_palette(theme: str) -> dict[str, str]:
    return LIGHT_PALETTE if theme == "light" else DARK_PALETTE


def build_stylesheet(theme: str = "dark") -> str:
    p = get_palette(theme)
    return f"""
    QMainWindow, QDialog {{
        background-color: {p['bg_window']};
        color: {p['text_primary']};
    }}

    QWidget {{
        color: {p['text_primary']};
        font-family: "Inter", "Noto Sans", "Segoe UI", sans-serif;
        font-size: 13px;
    }}

    QScrollArea {{
        border: none;
        background-color: transparent;
    }}
    QScrollArea > QWidget > QWidget {{
        background-color: transparent;
    }}

    QFrame#SectionCard {{
        background-color: {p['bg_surface']};
        border: 1px solid {p['border']};
        border-radius: 10px;
    }}

    QFrame#TopBar {{
        background-color: {p['bg_surface']};
        border-bottom: 1px solid {p['border']};
    }}

    QFrame#PreviewOuter {{
        background-color: {p['bg_card']};
        border: 1px solid {p['border']};
        border-radius: 12px;
    }}

    QFrame#ValidationBanner {{
        background-color: rgba(218, 55, 60, 0.14);
        border: 1px solid {p['red']};
        border-radius: 8px;
    }}

    QLabel#SectionTitle {{
        color: {p['text_primary']};
        font-size: 13px;
        font-weight: 700;
        letter-spacing: 0.3px;
    }}

    QLabel#FieldLabel {{
        color: {p['text_secondary']};
        font-size: 12px;
        font-weight: 600;
    }}

    QLabel#MutedLabel {{
        color: {p['text_muted']};
        font-size: 11px;
    }}

    QLabel#AppTitle {{
        color: {p['text_primary']};
        font-size: 16px;
        font-weight: 800;
        letter-spacing: 0.2px;
    }}

    QLineEdit, QComboBox, QSpinBox, QDateTimeEdit, QPlainTextEdit {{
        background-color: {p['bg_input']};
        color: {p['text_primary']};
        border: 1px solid {p['border']};
        border-radius: 6px;
        padding: 6px 9px;
        selection-background-color: {p['accent']};
        selection-color: #FFFFFF;
    }}

    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDateTimeEdit:focus, QPlainTextEdit:focus {{
        border: 1px solid {p['border_focus']};
    }}

    QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDateTimeEdit:disabled {{
        opacity: 0.55;
        color: {p['text_muted']};
    }}

    QComboBox::drop-down {{
        border: none;
        width: 22px;
    }}

    QComboBox QAbstractItemView {{
        background-color: {p['bg_elevated']};
        color: {p['text_primary']};
        border: 1px solid {p['border']};
        selection-background-color: {p['accent']};
        selection-color: #FFFFFF;
        outline: none;
    }}

    QPushButton {{
        background-color: {p['btn_secondary']};
        color: {p['text_primary']};
        border: 1px solid {p['border']};
        border-radius: 6px;
        padding: 6px 12px;
        font-weight: 600;
    }}

    QPushButton:hover {{
        background-color: {p['btn_secondary_hover']};
    }}

    QPushButton:disabled {{
        color: {p['text_muted']};
    }}

    QPushButton#PrimaryButton {{
        background-color: {p['accent']};
        color: #FFFFFF;
        border: none;
        padding: 8px 16px;
        font-weight: 700;
    }}
    QPushButton#PrimaryButton:hover {{
        background-color: {p['accent_hover']};
    }}
    QPushButton#PrimaryButton:pressed {{
        background-color: {p['accent_pressed']};
    }}

    QPushButton#ConnectButton {{
        background-color: {p['green']};
        color: #FFFFFF;
        border: none;
        padding: 9px 16px;
        font-size: 13px;
        font-weight: 700;
    }}
    QPushButton#ConnectButton:hover {{
        background-color: {p['green_hover']};
    }}

    QPushButton#DisconnectButton {{
        background-color: {p['red']};
        color: #FFFFFF;
        border: none;
        padding: 9px 16px;
        font-size: 13px;
        font-weight: 700;
    }}
    QPushButton#DisconnectButton:hover {{
        background-color: {p['red_hover']};
    }}

    QPushButton#DangerButton {{
        background-color: transparent;
        color: {p['red']};
        border: 1px solid {p['red']};
    }}
    QPushButton#DangerButton:hover {{
        background-color: {p['red']};
        color: #FFFFFF;
    }}

    QPushButton#PreviewButton {{
        background-color: {p['btn_secondary']};
        color: {p['text_primary']};
        border: none;
        border-radius: 4px;
        padding: 7px 10px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton#PreviewButton:hover {{
        background-color: {p['btn_secondary_hover']};
    }}

    QCheckBox {{
        spacing: 8px;
        color: {p['text_primary']};
    }}

    QCheckBox::indicator {{
        width: 16px;
        height: 16px;
        border-radius: 4px;
        border: 1px solid {p['border']};
        background-color: {p['bg_input']};
    }}

    QCheckBox::indicator:checked {{
        background-color: {p['accent']};
        border-color: {p['accent']};
    }}

    QProgressBar#PreviewProgress {{
        background-color: {p['border']};
        border: none;
        border-radius: 2px;
        max-height: 4px;
        min-height: 4px;
    }}
    QProgressBar#PreviewProgress::chunk {{
        background-color: {p['text_primary']};
        border-radius: 2px;
    }}

    QPlainTextEdit#LogView {{
        background-color: {p['bg_card']};
        border: 1px solid {p['border']};
        border-radius: 8px;
        font-family: "JetBrains Mono", "Fira Code", monospace;
        font-size: 11px;
        color: {p['text_secondary']};
        padding: 6px;
    }}

    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {p['border']};
        border-radius: 4px;
        min-height: 28px;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}

    QToolTip {{
        background-color: #111214;
        color: #F2F3F5;
        border: 1px solid #3F4147;
        border-radius: 5px;
        padding: 5px 8px;
        font-size: 12px;
    }}
    """
