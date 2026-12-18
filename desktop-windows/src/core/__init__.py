"""Núcleo DSP y repositorio de perfiles de bocinas para OpenSpeaker EQ."""

from core.eq_calculator import (
    ALL_PRESETS,
    ENCLOSURE_HPF_FACTOR,
    EQ_FILTER_Q,
    FIT_MODES,
    FIT_ORDER,
    FIXED_BIQUAD_SLOT_COUNT,
    HEADPHONE_PRESET_ORDER,
    HEADPHONE_PRESETS,
    ISO_BANDS_HZ,
    PRESET_ORDER,
    USE_PRESETS,
    calculate_dsp_profile,
    compare_dsp_profiles,
    evaluate_combined_response_db,
    get_preset_definition,
    parse_autoeq_and_project,
    parse_autoeq_text,
    round_js,
    round_to_half_db,
    to_slug,
)
from core.speaker_repository import EMBEDDED_SPEAKERS, SpeakerRepository

APP_VERSION = "2.1.3"
VERSION = APP_VERSION

__all__ = [
    "ALL_PRESETS",
    "APP_VERSION",
    "EMBEDDED_SPEAKERS",
    "ENCLOSURE_HPF_FACTOR",
    "EQ_FILTER_Q",
    "FIT_MODES",
    "FIT_ORDER",
    "FIXED_BIQUAD_SLOT_COUNT",
    "HEADPHONE_PRESET_ORDER",
    "HEADPHONE_PRESETS",
    "ISO_BANDS_HZ",
    "PRESET_ORDER",
    "SpeakerRepository",
    "USE_PRESETS",
    "VERSION",
    "calculate_dsp_profile",
    "compare_dsp_profiles",
    "evaluate_combined_response_db",
    "get_preset_definition",
    "parse_autoeq_and_project",
    "parse_autoeq_text",
    "round_js",
    "round_to_half_db",
    "to_slug",
]
