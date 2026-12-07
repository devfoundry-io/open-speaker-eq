"""Núcleo DSP y repositorio de perfiles de bocinas para OpenSpeaker EQ."""

from core.eq_calculator import (
    ENCLOSURE_HPF_FACTOR,
    EQ_FILTER_Q,
    ISO_BANDS_HZ,
    PRESET_ORDER,
    USE_PRESETS,
    calculate_dsp_profile,
    compare_dsp_profiles,
    evaluate_combined_response_db,
    parse_autoeq_and_project,
    parse_autoeq_text,
    round_js,
    round_to_half_db,
    to_slug,
)
from core.speaker_repository import EMBEDDED_SPEAKERS, SpeakerRepository

__all__ = [
    "EMBEDDED_SPEAKERS",
    "ENCLOSURE_HPF_FACTOR",
    "EQ_FILTER_Q",
    "ISO_BANDS_HZ",
    "PRESET_ORDER",
    "SpeakerRepository",
    "USE_PRESETS",
    "calculate_dsp_profile",
    "compare_dsp_profiles",
    "evaluate_combined_response_db",
    "parse_autoeq_and_project",
    "parse_autoeq_text",
    "round_js",
    "round_to_half_db",
    "to_slug",
]
