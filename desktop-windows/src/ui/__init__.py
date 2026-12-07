"""Componentes visuales Fluent Dark con bordes redondeados para OpenSpeaker EQ Desktop."""

from ui.curve_canvas import FrequencyCurveCanvas
from ui.main_window import OpenSpeakerDesktopApp, run_desktop_app
from ui.theme import (
    COLORS,
    FONTS,
    apply_dark_theme,
    apply_windows11_dwm_attributes,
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
    "RoundedButton",
    "RoundedCard",
    "RoundedEntryBox",
    "RoundedLevelMeter",
    "RoundedPillBadge",
    "RoundedToggle",
    "TrayController",
    "apply_dark_theme",
    "apply_windows11_dwm_attributes",
    "draw_rounded_rect",
    "resolve_fluent_fonts",
    "run_desktop_app",
]
