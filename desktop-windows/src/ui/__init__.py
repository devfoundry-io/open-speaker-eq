"""Componentes visuales Fluent Dark con bordes redondeados para OpenSpeaker EQ Desktop."""

from ui.curve_canvas import FrequencyCurveCanvas
from ui.main_window import OpenSpeakerDesktopApp, run_desktop_app
from ui.theme import (
    COLORS,
    FONTS,
    PALETTE,
    THEME,
    apply_dark_theme,
    apply_windows11_dwm_attributes,
    get_color,
    get_font,
    resolve_fluent_fonts,
)
from ui.tray_icon import TrayController
from ui.widgets import (
    ModernSlider,
    RoundedButton,
    RoundedCard,
    RoundedEntryBox,
    RoundedLevelMeter,
    RoundedPillBadge,
    RoundedToggle,
    draw_rounded_rect,
)

__all__ = [
    "COLORS",
    "FONTS",
    "FrequencyCurveCanvas",
    "ModernSlider",
    "OpenSpeakerDesktopApp",
    "PALETTE",
    "RoundedButton",
    "RoundedCard",
    "RoundedEntryBox",
    "RoundedLevelMeter",
    "RoundedPillBadge",
    "RoundedToggle",
    "THEME",
    "TrayController",
    "apply_dark_theme",
    "apply_windows11_dwm_attributes",
    "draw_rounded_rect",
    "get_color",
    "get_font",
    "resolve_fluent_fonts",
    "run_desktop_app",
]
