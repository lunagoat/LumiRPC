"""Clean, compact CustomRP-inspired Dark and Light QSS themes for LumiRPC."""

from __future__ import annotations

DARK_PALETTE = {
    "bg_window": "#36393F",
    "bg_bar": "#202225",
    "bg_surface": "#2F3136",
    "bg_elevated": "#2B2D31",
    "bg_input": "#2F3136",
    "bg_card": "#111214",
    "border": "#686D73",
    "border_subtle": "#4F545C",
    "border_focus": "#5865F2",
    "text_primary": "#F2F3F5",
    "text_secondary": "#DCDDDE",
    "text_muted": "#96989D",
    "accent": "#5865F2",
    "accent_hover": "#4752C4",
    "green": "#23A55A",
    "red": "#F23F43",
    "amber": "#F0B232",
    "btn_bg": "#202225",
    "btn_hover": "#2B2D31",
    "btn_pressed": "#18191C",
    "btn_disabled_bg": "#2B2D31",
    "btn_disabled_fg": "#72767D",
    "btn_secondary": "#383A40",
    "btn_secondary_hover": "#43464E",
}

LIGHT_PALETTE = {
    "bg_window": "#F2F3F5",
    "bg_bar": "#E3E5E8",
    "bg_surface": "#FFFFFF",
    "bg_elevated": "#EBEDEF",
    "bg_input": "#FFFFFF",
    "bg_card": "#FFFFFF",
    "border": "#B5BAC1",
    "border_subtle": "#D4D7DC",
    "border_focus": "#5865F2",
    "text_primary": "#060607",
    "text_secondary": "#2E3338",
    "text_muted": "#5C6066",
    "accent": "#5865F2",
    "accent_hover": "#4752C4",
    "green": "#1E8E4C",
    "red": "#D83C3E",
    "amber": "#C98908",
    "btn_bg": "#E3E5E8",
    "btn_hover": "#D4D7DC",
    "btn_pressed": "#C4C9CE",
    "btn_disabled_bg": "#EBEDEF",
    "btn_disabled_fg": "#949BA4",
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

    QMenuBar {{
        background-color: {p['bg_bar']};
        color: {p['text_primary']};
        border-bottom: 1px solid {p['border_subtle']};
        padding: 2px 4px;
    }}
    QMenuBar::item {{
        background: transparent;
        padding: 4px 10px;
        border-radius: 3px;
    }}
    QMenuBar::item:selected {{
        background-color: {p['btn_hover']};
    }}

    QMenu {{
        background-color: {p['bg_bar']};
        color: {p['text_primary']};
        border: 1px solid {p['border_subtle']};
        padding: 4px 0px;
    }}
    QMenu::item {{
        padding: 5px 22px 5px 24px;
    }}
    QMenu::item:selected {{
        background-color: {p['accent']};
        color: #FFFFFF;
    }}
    QMenu::separator {{
        height: 1px;
        background-color: {p['border_subtle']};
        margin: 4px 8px;
    }}

    QStatusBar {{
        background-color: {p['bg_bar']};
        color: {p['text_secondary']};
        border-top: 1px solid {p['border_subtle']};
        font-size: 12px;
    }}
    QStatusBar::item {{
        border: none;
    }}

    QFrame#Divider {{
        background-color: {p['border_subtle']};
        max-height: 1px;
        min-height: 1px;
    }}

    QFrame#SectionCard {{
        background-color: {p['bg_surface']};
        border: 1px solid {p['border_subtle']};
        border-radius: 6px;
    }}

    QFrame#PreviewOuter {{
        background-color: {p['bg_card']};
        border: 1px solid {p['border_subtle']};
        border-radius: 10px;
    }}

    QLabel#SectionTitle {{
        color: {p['text_primary']};
        font-size: 13px;
        font-weight: 600;
    }}

    QLabel#MutedLabel {{
        color: {p['text_muted']};
        font-size: 11px;
    }}

    QLineEdit, QComboBox, QSpinBox, QDateTimeEdit {{
        background-color: {p['bg_input']};
        color: {p['text_primary']};
        border: 1px solid {p['border']};
        border-radius: 2px;
        padding: 2px 6px;
        min-height: 20px;
        selection-background-color: {p['accent']};
        selection-color: #FFFFFF;
    }}

    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDateTimeEdit:focus {{
        border: 1px solid {p['border_focus']};
    }}

    QLineEdit[error="true"] {{
        border: 1px solid {p['red']};
    }}

    QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDateTimeEdit:disabled {{
        background-color: {p['btn_disabled_bg']};
        color: {p['btn_disabled_fg']};
        border-color: {p['border_subtle']};
    }}

    QComboBox QAbstractItemView {{
        background-color: {p['bg_bar']};
        color: {p['text_primary']};
        border: 1px solid {p['border']};
        selection-background-color: {p['accent']};
        selection-color: #FFFFFF;
        outline: none;
    }}

    QRadioButton, QCheckBox {{
        spacing: 7px;
        color: {p['text_primary']};
    }}

    QRadioButton::indicator {{
        width: 14px;
        height: 14px;
        border-radius: 7px;
        border: 1px solid {p['border']};
        background-color: {p['bg_input']};
    }}
    QRadioButton::indicator:checked {{
        width: 14px;
        height: 14px;
        border-radius: 7px;
        border: 1px solid {p['text_primary']};
        background-color: qradialgradient(
            cx: 0.5, cy: 0.5, radius: 0.45,
            fx: 0.5, fy: 0.5,
            stop: 0 {p['text_primary']},
            stop: 0.65 {p['text_primary']},
            stop: 0.72 {p['bg_window']},
            stop: 1 {p['bg_window']}
        );
    }}

    QCheckBox::indicator {{
        width: 14px;
        height: 14px;
        border-radius: 2px;
        border: 1px solid {p['border']};
        background-color: {p['bg_input']};
    }}
    QCheckBox::indicator:checked {{
        background-color: {p['accent']};
        border-color: {p['accent']};
    }}
    QCheckBox:disabled {{
        color: {p['btn_disabled_fg']};
    }}

    QPushButton {{
        background-color: {p['btn_bg']};
        color: {p['text_primary']};
        border: 1px solid {p['border_subtle']};
        border-radius: 2px;
        padding: 5px 14px;
        min-height: 22px;
    }}
    QPushButton:hover {{
        background-color: {p['btn_hover']};
        border-color: {p['border']};
    }}
    QPushButton:pressed {{
        background-color: {p['btn_pressed']};
    }}
    QPushButton:disabled {{
        background-color: {p['btn_disabled_bg']};
        color: {p['btn_disabled_fg']};
        border-color: {p['border_subtle']};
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

    QProgressBar#PreviewProgress {{
        background-color: {p['border_subtle']};
        border: none;
        border-radius: 2px;
        max-height: 4px;
        min-height: 4px;
    }}
    QProgressBar#PreviewProgress::chunk {{
        background-color: {p['text_primary']};
        border-radius: 2px;
    }}

    QToolTip {{
        background-color: #111214;
        color: #F2F3F5;
        border: 1px solid #4F545C;
        border-radius: 3px;
        padding: 4px 7px;
        font-size: 12px;
    }}
    """
