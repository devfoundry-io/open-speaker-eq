"""Componentes visuales oscuros (OLED Dark) para OpenSpeaker EQ Desktop."""

from ui.curve_canvas import FrequencyCurveCanvas
from ui.main_window import OpenSpeakerDesktopApp, run_desktop_app
from ui.theme import COLORS, FONTS, apply_dark_theme
from ui.tray_icon import TrayController

__all__ = [
    "COLORS",
    "FONTS",
    "FrequencyCurveCanvas",
    "OpenSpeakerDesktopApp",
    "TrayController",
    "apply_dark_theme",
    "run_desktop_app",
]
