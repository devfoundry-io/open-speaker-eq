"""
Motor matemático DSP puro (sin dependencias externas) para OpenSpeaker EQ Desktop.
Incluye:
  - Paridad acústica exacta con web-pwa/js/eqCalculator.js y AutoEQ/REW (.txt).
  - Cálculo de coeficientes Biquad IIR (Robert Bristow-Johnson Audio EQ Cookbook)
    normalizados a la frecuencia de muestreo real (44100 / 48000 Hz) para el motor
    WASAPI de streaming en tiempo real.

Reglas estrictas:
  - Nunca usar cifras comerciales PMPO en ningún cálculo DSP.
  - Pre-ganancia negativa recalculada automáticamente para evitar clipping digital.
  - Cadena de seguridad: Pre-Gain -> HPF 24 dB/oct -> EQ 10 bandas -> Efectos -> Limitador.
"""

from __future__ import annotations

import math
import re
import unicodedata
from typing import Any, Iterable, Sequence

ISO_BANDS_HZ: tuple[int, ...] = (31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
EQ_FILTER_Q: float = 1.414
DEFAULT_SAMPLE_RATE_HZ: float = 48000.0
IDENTITY_BIQUAD: tuple[float, float, float, float, float] = (1.0, 0.0, 0.0, 0.0, 0.0)

ENCLOSURE_HPF_FACTOR: dict[str, float] = {
    "passive_radiator_compact": 1.00,
    "bass_reflex_plastic": 0.95,
    "bass_reflex_plastic_large": 0.90,
}

PRESET_ORDER: tuple[str, ...] = (
    "flat_target",
    "music",
    "voice",
    "cinema",
    "bass_safe",
    "night-dialogue",
)

USE_PRESETS: dict[str, dict[str, Any]] = {
    "flat_target": {
        "id": "flat_target",
        "label": "Base",
        "full_label": "Corrección Base",
        "offsets": [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
    },
    "music": {
        "id": "music",
        "label": "Música",
        "full_label": "Música Balanceada",
        "offsets": [0.0, 1.0, 1.5, -0.5, 0.0, 0.0, 0.5, 1.0, 1.5, 1.0],
    },
    "voice": {
        "id": "voice",
        "label": "Voz",
        "full_label": "Voz / Podcast",
        "offsets": [-3.0, -3.0, -2.0, -1.0, 1.5, 2.5, 3.0, 1.5, -1.0, -2.0],
    },
    "cinema": {
        "id": "cinema",
        "label": "Cine",
        "full_label": "Cine / Diálogos",
        "offsets": [-1.0, 1.0, 1.5, -1.5, 1.0, 2.0, 2.5, 1.5, 0.5, 0.0],
    },
    "bass_safe": {
        "id": "bass_safe",
        "label": "Graves Seguros",
        "full_label": "Graves Seguros",
        "offsets": [0.0, 1.5, 3.0, 1.0, -0.5, 0.0, 0.0, 0.5, 1.0, 0.5],
    },
    "night-dialogue": {
        "id": "night-dialogue",
        "label": "Modo Noche",
        "full_label": "Modo Noche / Diálogos",
        "offsets": [0.0, -4.0, -2.5, -2.0, 0.0, 0.0, 3.0, 2.0, 0.0, 0.0],
    },
}

_PREAMP_RE = re.compile(
    r"^Preamp\s*:\s*([-+]?\d+(?:[.,]\d+)?)\s*(?:dB)?",
    re.IGNORECASE,
)
_FILTER_RE = re.compile(
    r"^Filter(?:\s+\d+)?\s*:\s*(ON|OFF)\s+([A-Z0-9_]+)\s+Fc\s+(\d+(?:[.,]\d+)?)\s*(?:Hz)?\s+"
    r"Gain\s+([-+]?\d+(?:[.,]\d+)?)\s*(?:dB)?(?:\s+Q\s+(\d+(?:[.,]\d+)?))?",
    re.IGNORECASE,
)


def safe_float(value: Any, fallback: float = 0.0) -> float:
    """Convierte a float finito de forma segura evitando NaN, Inf o None."""
    if value is None or isinstance(value, bool):
        return fallback
    try:
        num = float(str(value).strip().replace(",", "."))
    except (ValueError, TypeError):
        return fallback
    return num if math.isfinite(num) else fallback


def clamp(value: float, low: float, high: float) -> float:
    num = safe_float(value, low)
    if num < low:
        return low
    if num > high:
        return high
    return num


def round_js(value: float) -> int:
    """Redondeo equivalente a Math.round() de JavaScript."""
    num = safe_float(value, 0.0)
    return int(math.floor(num + 0.5))


def round_to_half_db(value: float) -> float:
    """Redondea al medio decibelio más cercano evitando -0.0."""
    num = safe_float(value, 0.0)
    rounded = math.floor(num * 2.0 + 0.5) / 2.0
    if abs(rounded) < 1e-6:
        return 0.0
    return rounded


def format_db(value: float, signed: bool = False) -> str:
    num = safe_float(value, 0.0)
    if abs(num) < 0.05:
        num = 0.0
    if signed and num > 0:
        return f"+{num:.1f}"
    return f"{num:.1f}"


def to_slug(text: str) -> str:
    raw = str(text or "bocina-personalizada").strip().lower()
    normalized = unicodedata.normalize("NFD", raw)
    stripped = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
    slug = re.sub(r"[^a-z0-9]+", "-", stripped).strip("-")[:60]
    return slug or "bocina-personalizada"


def _bell_weight(freq_hz: float, center_hz: float, sigma_octaves: float) -> float:
    safe_freq = max(1.0, safe_float(freq_hz, 1.0))
    safe_center = max(1.0, safe_float(center_hz, 1.0))
    safe_sigma = max(1e-4, safe_float(sigma_octaves, 0.5))
    oct_dist = math.log2(safe_freq / safe_center)
    return math.exp(-0.5 * ((oct_dist / safe_sigma) ** 2))


def _normalize_band_list(values: Sequence[Any] | None, length: int = 10) -> list[float]:
    if not isinstance(values, (list, tuple)) or len(values) != length:
        return [0.0] * length
    return [safe_float(v, 0.0) for v in values]


def calculate_dsp_profile(
    speaker: dict[str, Any] | None,
    preset_id: str = "flat_target",
    user_offsets_db: Sequence[float] | None = None,
    mic_offsets_db: Sequence[float] | None = None,
    bass_boost_pct: float = 0.0,
    vocal_clarity_pct: float = 0.0,
    safe_loudness_pct: float = 0.0,
    psycho_bass_pct: float = 0.0,
    bass_db: float = 0.0,
    treble_db: float = 0.0,
) -> dict[str, Any]:
    """Calcula la cadena DSP segura completa para una bocina y parámetros de usuario."""
    spk = speaker if isinstance(speaker, dict) else {}
    specs = spk.get("specs") if isinstance(spk.get("specs"), dict) else {}

    raw_fmin = safe_float(specs.get("freq_min_hz"), 100.0)
    raw_fmax = safe_float(specs.get("freq_max_hz"), 14000.0)
    raw_prms = safe_float(specs.get("power_rms_watts"), 6.0)

    f_min = clamp(raw_fmin if raw_fmin > 0 else 100.0, 30.0, 300.0)
    f_max = clamp(raw_fmax if raw_fmax > 0 else 14000.0, 8000.0, 24000.0)
    p_rms = clamp(raw_prms if raw_prms > 0 else 6.0, 1.0, 500.0)

    driver_type = str(specs.get("driver_type") or "full_range")
    enclosure_type = str(specs.get("enclosure_type") or "passive_radiator_compact")

    preset = USE_PRESETS.get(preset_id, USE_PRESETS["flat_target"])
    is_night_dialogue = preset["id"] == "night-dialogue"

    # 1. Filtro Paso Alto protector (24 dB/oct = 2x Butterworth Q=0.7071)
    k_enclosure = ENCLOSURE_HPF_FACTOR.get(enclosure_type, 1.00)
    base_hpf_hz = round_js(f_min * k_enclosure)
    hpf_hz = max(110, round_js(f_min * 1.25)) if is_night_dialogue else base_hpf_hz

    raw_base = [0.0] * len(ISO_BANDS_HZ)

    # 2. Atenuación progresiva por debajo de fMin
    for idx, freq in enumerate(ISO_BANDS_HZ):
        if freq < f_min:
            octaves_below = math.log2(f_min / float(freq))
            raw_base[idx] += clamp(-6.0 * octaves_below, -12.0, 0.0)

    # 3. Compensación de punch en la banda >= fMin más cercana a 1.25 * fMin
    target_punch_hz = 1.25 * f_min
    punch_band_idx = -1
    smallest_dist = float("inf")
    for idx, freq in enumerate(ISO_BANDS_HZ):
        if freq >= f_min:
            dist = abs(float(freq) - target_punch_hz)
            if dist < smallest_dist:
                smallest_dist = dist
                punch_band_idx = idx

    if punch_band_idx != -1:
        punch_db = clamp(1.5 + 0.08 * p_rms, 0.0, 3.0)
        if p_rms < 10.0:
            punch_db = min(punch_db, 2.0)
        raw_base[punch_band_idx] += punch_db

    # 4. Atenuación de resonancia de gabinete plástico
    idx_250 = ISO_BANDS_HZ.index(250)
    idx_500 = ISO_BANDS_HZ.index(500)
    if enclosure_type in ("passive_radiator_compact", "bass_reflex_plastic"):
        raw_base[idx_250] -= 2.0
        raw_base[idx_500] -= 1.0
    elif enclosure_type == "bass_reflex_plastic_large":
        raw_base[idx_250] -= 1.5

    # 5. Control de estridencia en medios-altos
    idx_2k = ISO_BANDS_HZ.index(2000)
    idx_4k = ISO_BANDS_HZ.index(4000)
    if driver_type == "full_range":
        raw_base[idx_2k] -= 1.5
        raw_base[idx_4k] -= 2.0
    elif driver_type == "2_way_woofer_tweeter":
        raw_base[idx_2k] -= 1.0
        raw_base[idx_4k] -= 2.5

    # 6. Compensación superior según fMax
    idx_8k = ISO_BANDS_HZ.index(8000)
    idx_16k = ISO_BANDS_HZ.index(16000)
    raw_base[idx_8k] += 2.0 if f_max <= 15000.0 else 1.0
    raw_base[idx_16k] += 1.0 if f_max >= 16000.0 else 0.0

    # 7a. Curva base validada o calculada
    custom_base = spk.get("base_eq_gains")
    if isinstance(custom_base, (list, tuple)) and len(custom_base) == len(ISO_BANDS_HZ):
        base_gains = [clamp(round_to_half_db(safe_float(g, 0.0)), -5.0, 4.5) for g in custom_base]
    else:
        base_gains = [clamp(round_to_half_db(g), -12.0, 12.0) for g in raw_base]

    user_offsets = _normalize_band_list(user_offsets_db, len(ISO_BANDS_HZ))
    mic_offsets = _normalize_band_list(mic_offsets_db, len(ISO_BANDS_HZ))
    preset_offsets = list(preset["offsets"])

    # 7b. Curva de 10 bandas ISO (Base + Preset + Manual + Mic)
    final_gains = [
        clamp(
            round_to_half_db(base_gains[i] + preset_offsets[i] + user_offsets[i] + mic_offsets[i]),
            -12.0,
            12.0,
        )
        for i in range(len(ISO_BANDS_HZ))
    ]

    # 8. Efectos DSP seguros
    bass_pct = clamp(bass_boost_pct, 0.0, 100.0)
    safe_bass_hz = round_js(clamp(1.35 * f_min, 80.0, 160.0))
    safe_bass_gain_db = round_to_half_db((bass_pct / 100.0) * 6.0)

    vocal_pct = clamp(vocal_clarity_pct, 0.0, 100.0)
    vocal_clarity_boost_db = round_to_half_db((vocal_pct / 100.0) * 4.5)
    vocal_clarity_cut_db = round_to_half_db(-(vocal_pct / 100.0) * 1.5)

    loud_pct = clamp(safe_loudness_pct, 0.0, 100.0)
    safe_loudness_gain_db = round_to_half_db((loud_pct / 100.0) * 5.0)

    psycho_pct = clamp(psycho_bass_pct, 0.0, 100.0)
    psycho_headroom_db = round_to_half_db((psycho_pct / 100.0) * 3.0) if psycho_pct > 0 else 0.0

    bass_shelf_db = clamp(bass_db, -6.0, 6.0)
    treble_shelf_db = clamp(treble_db, -6.0, 6.0)

    effect_band_offsets: list[float] = []
    for freq in ISO_BANDS_HZ:
        delta = 0.0
        if safe_bass_gain_db > 0 and freq >= max(60.0, hpf_hz * 0.8):
            delta += safe_bass_gain_db * _bell_weight(float(freq), float(safe_bass_hz), 0.55)
        if vocal_pct > 0:
            delta += vocal_clarity_cut_db * _bell_weight(float(freq), 250.0, 0.45)
            delta += vocal_clarity_boost_db * _bell_weight(float(freq), 1750.0, 0.72)
        effect_band_offsets.append(round_to_half_db(delta))

    combined_gains = [
        clamp(round_to_half_db(final_gains[i] + effect_band_offsets[i]), -12.0, 12.0)
        for i in range(len(ISO_BANDS_HZ))
    ]

    # 9. Pre-Ganancia segura anti-clipping
    max_band_boost = max([0.0, *final_gains])
    if (
        safe_bass_gain_db > 0
        or vocal_clarity_boost_db > 0
        or psycho_headroom_db > 0
        or bass_shelf_db > 0
        or treble_shelf_db > 0
    ):
        nearest_idx = 0
        min_bass_dist = float("inf")
        for idx, freq in enumerate(ISO_BANDS_HZ):
            dist = abs(float(freq) - float(safe_bass_hz))
            if dist < min_bass_dist:
                min_bass_dist = dist
                nearest_idx = idx

        peak_at_safe_bass = (
            safe_bass_gain_db + max(0.0, final_gains[nearest_idx]) + max(0.0, bass_shelf_db)
        )
        peak_at_psycho = (
            psycho_headroom_db + max(0.0, combined_gains[2], combined_gains[3])
            if psycho_headroom_db > 0
            else 0.0
        )
        peak_at_vocal = vocal_clarity_boost_db + max(0.0, final_gains[5], final_gains[6])
        peak_at_shelf_low = max(0.0, bass_shelf_db) + max(0.0, final_gains[1], final_gains[2])
        peak_at_shelf_high = max(0.0, treble_shelf_db) + max(0.0, final_gains[8], final_gains[9])

        max_band_boost = max(
            max_band_boost,
            *combined_gains,
            peak_at_safe_bass,
            peak_at_psycho,
            peak_at_vocal,
            peak_at_shelf_low,
            peak_at_shelf_high,
        )

    pre_gain_db = -round_to_half_db(max_band_boost + 1.0)
    if abs(pre_gain_db) < 1e-6:
        pre_gain_db = 0.0
    pre_gain_linear = 10.0 ** (pre_gain_db / 20.0)

    # 10. Limitador protector y compresor suave
    limiter_threshold_db = -1.0
    if p_rms <= 10.0:
        limiter_threshold_db = -3.0
    elif p_rms <= 40.0:
        limiter_threshold_db = -2.0
    if is_night_dialogue:
        limiter_threshold_db = min(limiter_threshold_db, -3.0)

    base_comp_ratio = round(1.0 + (loud_pct / 100.0) * 1.8, 2)
    compressor = {
        "enabled": is_night_dialogue or loud_pct > 0,
        "threshold_db": -24.0 if is_night_dialogue else -22.0,
        "ratio": max(1.8, base_comp_ratio) if is_night_dialogue else base_comp_ratio,
        "makeup_db": safe_loudness_gain_db,
    }

    limiter = {
        "threshold_db": limiter_threshold_db,
        "ratio": 20,
        "attack_sec": 0.003,
        "release_sec": 0.15,
        "knee_db": 0.0,
    }

    return {
        "bands_hz": list(ISO_BANDS_HZ),
        "q_factor": EQ_FILTER_Q,
        "hpf_hz": hpf_hz,
        "hpf_q": 0.7071,
        "base_gains": base_gains,
        "preset_id": preset["id"],
        "preset_label": preset["label"],
        "preset_offsets": preset_offsets,
        "night_mode": is_night_dialogue,
        "final_gains": final_gains,
        "combined_gains": combined_gains,
        "effect_band_offsets": effect_band_offsets,
        "effects": {
            "bass_boost_pct": int(round_js(bass_pct)),
            "safe_bass_hz": safe_bass_hz,
            "safe_bass_gain_db": safe_bass_gain_db,
            "vocal_clarity_pct": int(round_js(vocal_pct)),
            "vocal_clarity_boost_db": vocal_clarity_boost_db,
            "vocal_clarity_cut_db": vocal_clarity_cut_db,
            "safe_loudness_pct": int(round_js(loud_pct)),
            "safe_loudness_gain_db": safe_loudness_gain_db,
        },
        "compressor": compressor,
        "pre_gain_db": pre_gain_db,
        "pre_gain_linear": pre_gain_linear,
        "limiter": limiter,
    }


# ----------------------------------------------------------------------
# Diseño de Coeficientes Biquad IIR (RBJ Audio EQ Cookbook)
# Devuelve tupla normalizada (b0, b1, b2, a1, a2) con a0 = 1.0
# ----------------------------------------------------------------------

def design_biquad_highpass(
    fc: float,
    q: float = 0.7071,
    fs: float = DEFAULT_SAMPLE_RATE_HZ,
) -> tuple[float, float, float, float, float]:
    """Coeficientes RBJ High-Pass Filter normalizados a la frecuencia de muestreo fs."""
    safe_fs = max(8000.0, safe_float(fs, DEFAULT_SAMPLE_RATE_HZ))
    safe_fc = clamp(safe_float(fc, 100.0), 15.0, safe_fs * 0.45)
    safe_q = clamp(safe_float(q, 0.7071), 0.2, 10.0)

    w0 = (2.0 * math.pi * safe_fc) / safe_fs
    cos_w0 = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * safe_q)

    b0 = (1.0 + cos_w0) * 0.5
    b1 = -(1.0 + cos_w0)
    b2 = (1.0 + cos_w0) * 0.5
    a0 = max(1e-9, 1.0 + alpha)
    a1 = -2.0 * cos_w0
    a2 = 1.0 - alpha
    return (b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)


def design_biquad_peaking(
    fc: float,
    q: float,
    gain_db: float,
    fs: float = DEFAULT_SAMPLE_RATE_HZ,
) -> tuple[float, float, float, float, float]:
    """Coeficientes RBJ Peaking EQ normalizados a fs."""
    if abs(gain_db) < 0.005:
        return IDENTITY_BIQUAD
    safe_fs = max(8000.0, safe_float(fs, DEFAULT_SAMPLE_RATE_HZ))
    safe_fc = clamp(safe_float(fc, 1000.0), 10.0, safe_fs * 0.48)
    safe_q = clamp(safe_float(q, EQ_FILTER_Q), 0.1, 25.0)
    amp = 10.0 ** (clamp(gain_db, -30.0, 30.0) / 40.0)

    w0 = (2.0 * math.pi * safe_fc) / safe_fs
    cos_w0 = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * safe_q)

    b0 = 1.0 + alpha * amp
    b1 = -2.0 * cos_w0
    b2 = 1.0 - alpha * amp
    a0 = max(1e-9, 1.0 + alpha / amp)
    a1 = -2.0 * cos_w0
    a2 = 1.0 - alpha / amp
    return (b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)


def design_biquad_low_shelf(
    fc: float,
    slope_q: float,
    gain_db: float,
    fs: float = DEFAULT_SAMPLE_RATE_HZ,
) -> tuple[float, float, float, float, float]:
    """Coeficientes RBJ Low-Shelf normalizados a fs."""
    if abs(gain_db) < 0.005:
        return IDENTITY_BIQUAD
    safe_fs = max(8000.0, safe_float(fs, DEFAULT_SAMPLE_RATE_HZ))
    safe_fc = clamp(safe_float(fc, 140.0), 15.0, safe_fs * 0.45)
    s = clamp(safe_float(slope_q, 0.7071), 0.2, 2.0)
    amp = 10.0 ** (clamp(gain_db, -30.0, 30.0) / 40.0)

    w0 = (2.0 * math.pi * safe_fc) / safe_fs
    cos_w0 = math.cos(w0)
    sin_w0 = math.sin(w0)
    sqrt_term = max(0.01, (amp + 1.0 / amp) * (1.0 / s - 1.0) + 2.0)
    alpha = (sin_w0 / 2.0) * math.sqrt(sqrt_term)
    two_sqrt_a_alpha = 2.0 * math.sqrt(amp) * alpha

    b0 = amp * ((amp + 1.0) - (amp - 1.0) * cos_w0 + two_sqrt_a_alpha)
    b1 = 2.0 * amp * ((amp - 1.0) - (amp + 1.0) * cos_w0)
    b2 = amp * ((amp + 1.0) - (amp - 1.0) * cos_w0 - two_sqrt_a_alpha)
    a0 = max(1e-9, (amp + 1.0) + (amp - 1.0) * cos_w0 + two_sqrt_a_alpha)
    a1 = -2.0 * ((amp - 1.0) + (amp + 1.0) * cos_w0)
    a2 = (amp + 1.0) + (amp - 1.0) * cos_w0 - two_sqrt_a_alpha
    return (b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)


def design_biquad_high_shelf(
    fc: float,
    slope_q: float,
    gain_db: float,
    fs: float = DEFAULT_SAMPLE_RATE_HZ,
) -> tuple[float, float, float, float, float]:
    """Coeficientes RBJ High-Shelf normalizados a fs."""
    if abs(gain_db) < 0.005:
        return IDENTITY_BIQUAD
    safe_fs = max(8000.0, safe_float(fs, DEFAULT_SAMPLE_RATE_HZ))
    safe_fc = clamp(safe_float(fc, 6000.0), 100.0, safe_fs * 0.48)
    s = clamp(safe_float(slope_q, 0.7071), 0.2, 2.0)
    amp = 10.0 ** (clamp(gain_db, -30.0, 30.0) / 40.0)

    w0 = (2.0 * math.pi * safe_fc) / safe_fs
    cos_w0 = math.cos(w0)
    sin_w0 = math.sin(w0)
    sqrt_term = max(0.01, (amp + 1.0 / amp) * (1.0 / s - 1.0) + 2.0)
    alpha = (sin_w0 / 2.0) * math.sqrt(sqrt_term)
    two_sqrt_a_alpha = 2.0 * math.sqrt(amp) * alpha

    b0 = amp * ((amp + 1.0) + (amp - 1.0) * cos_w0 + two_sqrt_a_alpha)
    b1 = -2.0 * amp * ((amp - 1.0) + (amp + 1.0) * cos_w0)
    b2 = amp * ((amp + 1.0) + (amp - 1.0) * cos_w0 - two_sqrt_a_alpha)
    a0 = max(1e-9, (amp + 1.0) - (amp - 1.0) * cos_w0 + two_sqrt_a_alpha)
    a1 = 2.0 * ((amp - 1.0) - (amp + 1.0) * cos_w0)
    a2 = (amp + 1.0) - (amp - 1.0) * cos_w0 - two_sqrt_a_alpha
    return (b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)


def build_biquad_chain(
    dsp: dict[str, Any],
    fs: float = DEFAULT_SAMPLE_RATE_HZ,
    hpf_enabled: bool = True,
    limiter_enabled: bool = True,
    bass_db: float = 0.0,
    treble_db: float = 0.0,
) -> dict[str, Any]:
    """
    Construye la cadena fija de etapas Biquad en tiempo real para el motor WASAPI:
      - 2 etapas HPF 12 dB/oct en cascada (= 24 dB/oct Linkwitz/Butterworth)
      - 10 etapas Peaking EQ ISO (31 Hz - 16 kHz, Q=1.414)
      - 1 etapa Refuerzo de Bajos Seguro (max(1.35 * fMin, HPF, 85 Hz))
      - 3 etapas Claridad Vocal (limpieza 250 Hz + presencia 2500 Hz + brillo 4500 Hz)
      - 2 etapas Shelf opcionales (graves 140 Hz / agudos 6000 Hz)

    Mantener un número fijo de 18 slots (con IDENTITY_BIQUAD cuando están en 0 dB)
    preserva exactamente los registros de estado z1/z2 entre cambios de slider.
    """
    safe_fs = max(8000.0, safe_float(fs, DEFAULT_SAMPLE_RATE_HZ))
    hpf_hz = safe_float(dsp.get("hpf_hz"), 100.0)
    q_factor = safe_float(dsp.get("q_factor"), EQ_FILTER_Q)
    bands = dsp.get("bands_hz") or list(ISO_BANDS_HZ)
    gains = dsp.get("final_gains") or [0.0] * 10
    fx = dsp.get("effects") or {}

    biquads: list[tuple[float, float, float, float, float]] = []

    # 1. HPF 24 dB/oct (2 filtros highpass Q=0.7071 en cascada)
    if hpf_enabled and hpf_hz > 10.0:
        hpf_coeffs = design_biquad_highpass(hpf_hz, q=0.7071, fs=safe_fs)
        biquads.append(hpf_coeffs)
        biquads.append(hpf_coeffs)
    else:
        biquads.append(IDENTITY_BIQUAD)
        biquads.append(IDENTITY_BIQUAD)

    # 2. 10 bandas ISO paramétricas
    for band_f, gain_db in zip(bands, gains):
        biquads.append(design_biquad_peaking(float(band_f), q_factor, safe_float(gain_db, 0.0), safe_fs))

    # 3. Refuerzo de Bajos Seguro (nunca por debajo del corte HPF ni de 85 Hz)
    safe_bass_gain = safe_float(fx.get("safe_bass_gain_db"), 0.0)
    raw_safe_bass_hz = safe_float(fx.get("safe_bass_hz"), 135.0)
    effective_bass_hz = max(raw_safe_bass_hz, 85.0, hpf_hz if hpf_enabled else 0.0)
    biquads.append(design_biquad_peaking(effective_bass_hz, 1.05, safe_bass_gain, safe_fs))

    # 4. Claridad Vocal suave (250 Hz limpieza + 2500 Hz presencia + 4500 Hz aire)
    vocal_cut = safe_float(fx.get("vocal_clarity_cut_db"), 0.0)
    vocal_boost = safe_float(fx.get("vocal_clarity_boost_db"), 0.0)
    biquads.append(design_biquad_peaking(250.0, 1.40, vocal_cut, safe_fs))
    biquads.append(design_biquad_peaking(2500.0, 1.00, vocal_boost * 0.78, safe_fs))
    biquads.append(design_biquad_peaking(4500.0, 1.10, vocal_boost * 0.35, safe_fs))

    # 5. Shelves de tono
    bass_shelf = clamp(bass_db, -6.0, 6.0)
    treble_shelf = clamp(treble_db, -6.0, 6.0)
    biquads.append(design_biquad_low_shelf(140.0, 0.7071, bass_shelf, safe_fs))
    biquads.append(design_biquad_high_shelf(6000.0, 0.7071, treble_shelf, safe_fs))

    limiter_info = dsp.get("limiter") or {}
    comp_info = dsp.get("compressor") or {}
    ceiling_db = -0.5
    if limiter_enabled:
        ceiling_db = min(ceiling_db, safe_float(limiter_info.get("threshold_db"), -1.0))

    return {
        "sample_rate_hz": safe_fs,
        "pre_gain_db": safe_float(dsp.get("pre_gain_db"), 0.0),
        "pre_gain_linear": safe_float(dsp.get("pre_gain_linear"), 1.0),
        "biquads": biquads,
        "compressor": {
            "enabled": bool(comp_info.get("enabled", False)),
            "threshold_db": safe_float(comp_info.get("threshold_db"), -22.0),
            "ratio": safe_float(comp_info.get("ratio"), 1.0),
            "makeup_db": safe_float(comp_info.get("makeup_db"), 0.0),
        },
        "limiter_enabled": bool(limiter_enabled),
        "limiter_ceiling_db": ceiling_db,
        "limiter_ceiling_linear": 10.0 ** (ceiling_db / 20.0),
    }


def _eval_biquad_magnitude_db(
    freq_hz: float,
    fs: float,
    b0: float,
    b1: float,
    b2: float,
    a1: float,
    a2: float,
) -> float:
    safe_fs = max(8000.0, safe_float(fs, DEFAULT_SAMPLE_RATE_HZ))
    safe_f = clamp(safe_float(freq_hz, 20.0), 1.0, safe_fs * 0.499)
    w = (2.0 * math.pi * safe_f) / safe_fs
    cos1 = math.cos(w)
    cos2 = math.cos(2.0 * w)
    sin1 = math.sin(w)
    sin2 = math.sin(2.0 * w)

    num_re = b0 + b1 * cos1 + b2 * cos2
    num_im = -b1 * sin1 - b2 * sin2
    den_re = 1.0 + a1 * cos1 + a2 * cos2
    den_im = -a1 * sin1 - a2 * sin2

    den_mag_sq = max(1e-12, den_re * den_re + den_im * den_im)
    num_mag_sq = num_re * num_re + num_im * num_im
    mag_sq = max(1e-8, num_mag_sq / den_mag_sq)
    return 10.0 * math.log10(mag_sq)


def eval_peaking_db(
    freq_hz: float,
    fc: float,
    q: float,
    gain_db: float,
    fs: float = DEFAULT_SAMPLE_RATE_HZ,
) -> float:
    b0, b1, b2, a1, a2 = design_biquad_peaking(fc, q, gain_db, fs)
    if (b0, b1, b2, a1, a2) == IDENTITY_BIQUAD:
        return 0.0
    return _eval_biquad_magnitude_db(freq_hz, fs, b0, b1, b2, a1, a2)


def eval_shelf_db(
    freq_hz: float,
    fc: float,
    slope_q: float,
    gain_db: float,
    shelf_type: str,
    fs: float = DEFAULT_SAMPLE_RATE_HZ,
) -> float:
    if shelf_type == "low":
        coeffs = design_biquad_low_shelf(fc, slope_q, gain_db, fs)
    else:
        coeffs = design_biquad_high_shelf(fc, slope_q, gain_db, fs)
    if coeffs == IDENTITY_BIQUAD:
        return 0.0
    return _eval_biquad_magnitude_db(freq_hz, fs, *coeffs)


def evaluate_combined_response_db(
    freqs_hz: Iterable[float],
    dsp: dict[str, Any],
    hpf_enabled: bool = True,
    bass_db: float = 0.0,
    treble_db: float = 0.0,
    fs: float = DEFAULT_SAMPLE_RATE_HZ,
) -> list[float]:
    """Evalúa la respuesta de frecuencia exacta de la cadena Biquad en tiempo real."""
    chain = build_biquad_chain(
        dsp=dsp,
        fs=fs,
        hpf_enabled=hpf_enabled,
        limiter_enabled=True,
        bass_db=bass_db,
        treble_db=treble_db,
    )
    active_biquads = [b for b in chain["biquads"] if b != IDENTITY_BIQUAD]
    out: list[float] = []
    for raw_f in freqs_hz:
        f = max(1.0, safe_float(raw_f, 20.0))
        db = 0.0
        for coeffs in active_biquads:
            db += _eval_biquad_magnitude_db(f, chain["sample_rate_hz"], *coeffs)
        out.append(max(-80.0, db))
    return out


def compare_dsp_profiles(
    active_speaker: dict[str, Any] | None,
    active_dsp: dict[str, Any] | None,
    compare_speaker: dict[str, Any] | None,
    preset_id: str | None = None,
) -> dict[str, Any] | None:
    if not active_speaker or not active_dsp or not compare_speaker:
        return None

    target_preset = preset_id or str(active_dsp.get("preset_id") or "flat_target")
    compare_dsp = calculate_dsp_profile(compare_speaker, preset_id=target_preset)

    active_hpf = int(round_js(safe_float(active_dsp.get("hpf_hz"), 100.0)))
    compare_hpf = int(round_js(safe_float(compare_dsp.get("hpf_hz"), 100.0)))
    hpf_diff_hz = active_hpf - compare_hpf

    active_pre = safe_float(active_dsp.get("pre_gain_db"), 0.0)
    compare_pre = safe_float(compare_dsp.get("pre_gain_db"), 0.0)
    pre_gain_diff_db = round(active_pre - compare_pre, 1)

    a_gains = active_dsp.get("final_gains") or [0.0] * 10
    b_gains = compare_dsp.get("final_gains") or [0.0] * 10

    dominant_idx = 0
    max_abs_delta = -1.0
    dominant_delta_db = 0.0
    for idx in range(len(ISO_BANDS_HZ)):
        delta = round(safe_float(a_gains[idx], 0.0) - safe_float(b_gains[idx], 0.0), 1)
        if abs(delta) > max_abs_delta:
            max_abs_delta = abs(delta)
            dominant_idx = idx
            dominant_delta_db = delta

    dominant_freq_hz = ISO_BANDS_HZ[dominant_idx]
    freq_label = (
        f"{dominant_freq_hz // 1000} kHz"
        if dominant_freq_hz >= 1000
        else f"{dominant_freq_hz} Hz"
    )

    if hpf_diff_hz > 0:
        hpf_text = f"+{hpf_diff_hz} Hz (A corta {hpf_diff_hz} Hz más arriba)"
    elif hpf_diff_hz < 0:
        hpf_text = f"{hpf_diff_hz} Hz (B corta {abs(hpf_diff_hz)} Hz más arriba)"
    else:
        hpf_text = f"0 Hz (idéntico: {active_hpf} Hz)"

    if pre_gain_diff_db < 0:
        pre_gain_text = f"{pre_gain_diff_db:.1f} dB (A exige {abs(pre_gain_diff_db):.1f} dB más margen)"
    elif pre_gain_diff_db > 0:
        pre_gain_text = f"+{pre_gain_diff_db:.1f} dB (B exige {pre_gain_diff_db:.1f} dB más margen)"
    else:
        pre_gain_text = f"0.0 dB (idéntica: {active_pre:.1f} dB)"

    if abs(dominant_delta_db) < 0.1 and hpf_diff_hz == 0:
        tonal_summary = f"Curvas equivalentes con corte común en {active_hpf} Hz."
    else:
        if dominant_delta_db < 0:
            band_phrase = f"El perfil A atenúa {dominant_delta_db:.1f} dB más en {freq_label}"
        elif dominant_delta_db > 0:
            band_phrase = f"El perfil A refuerza +{dominant_delta_db:.1f} dB más en {freq_label}"
        else:
            band_phrase = "Misma respuesta por banda entre A y B"

        if hpf_diff_hz > 0:
            hpf_phrase = f"y protege {hpf_diff_hz} Hz más arriba en graves."
        elif hpf_diff_hz < 0:
            hpf_phrase = f"y corta {abs(hpf_diff_hz)} Hz más abajo en graves."
        else:
            hpf_phrase = f"con el mismo corte HPF ({active_hpf} Hz)."
        tonal_summary = f"{band_phrase} {hpf_phrase}"

    return {
        "compare_speaker": compare_speaker,
        "compare_dsp": compare_dsp,
        "hpf_diff_hz": hpf_diff_hz,
        "pre_gain_diff_db": pre_gain_diff_db,
        "dominant_freq_hz": dominant_freq_hz,
        "dominant_delta_db": dominant_delta_db,
        "hpf_text": hpf_text,
        "pre_gain_text": pre_gain_text,
        "tonal_summary": tonal_summary,
    }


def parse_autoeq_text(raw_text: str) -> dict[str, Any]:
    """Parsea archivos AutoEQ / REW (.txt) con soporte de separador decimal '.' o ','."""
    text = str(raw_text or "")
    preamp_db: float | None = None
    active_filters: list[dict[str, Any]] = []
    skipped_disabled = 0

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue

        pre_match = _PREAMP_RE.match(line)
        if pre_match:
            val = safe_float(pre_match.group(1), float("nan"))
            if math.isfinite(val):
                preamp_db = val
            continue

        flt_match = _FILTER_RE.match(line)
        if flt_match:
            state = flt_match.group(1).upper()
            ftype = flt_match.group(2).upper()
            fc = safe_float(flt_match.group(3), 0.0)
            gain_db = safe_float(flt_match.group(4), float("nan"))
            default_q = 0.707 if ftype.startswith(("L", "H")) else EQ_FILTER_Q
            q_val = safe_float(flt_match.group(5), default_q) if flt_match.group(5) else default_q

            if state != "ON" or ftype in ("NO", "NONE"):
                skipped_disabled += 1
                continue

            if fc > 0 and math.isfinite(gain_db):
                active_filters.append(
                    {
                        "type": ftype,
                        "fc": fc,
                        "gain_db": gain_db,
                        "q": q_val if q_val > 0 else EQ_FILTER_Q,
                    }
                )

    return {
        "preamp_db": preamp_db,
        "filters": active_filters,
        "skipped_disabled": skipped_disabled,
    }


def parse_autoeq_and_project(
    raw_text: str,
    bands_hz: Sequence[int] | None = None,
) -> dict[str, Any]:
    """Proyecta filtros paramétricos AutoEQ/REW sobre las 10 bandas ISO en [-12, +12] dB."""
    bands = list(bands_hz) if isinstance(bands_hz, (list, tuple)) and len(bands_hz) == 10 else list(ISO_BANDS_HZ)
    parsed = parse_autoeq_text(raw_text)
    filters = parsed["filters"]

    if not filters:
        return {
            "valid": False,
            "error": "No se encontraron filtros válidos ('Filter N: ON PK Fc ... Gain ... Q ...') en el archivo .txt.",
            "bands10": [0.0] * 10,
            "filter_count": 0,
            "skipped_disabled": parsed["skipped_disabled"],
            "preamp_db": parsed["preamp_db"],
        }

    bands10: list[float] = []
    for freq in bands:
        total_db = 0.0
        for flt in filters:
            gain_db = flt["gain_db"]
            if abs(gain_db) < 0.01:
                continue
            ftype = flt["type"]
            if ftype in ("LS", "LSC", "LSQ", "LOW_SHELF"):
                total_db += eval_shelf_db(float(freq), flt["fc"], flt["q"], gain_db, "low", DEFAULT_SAMPLE_RATE_HZ)
            elif ftype in ("HS", "HSC", "HSQ", "HIGH_SHELF"):
                total_db += eval_shelf_db(float(freq), flt["fc"], flt["q"], gain_db, "high", DEFAULT_SAMPLE_RATE_HZ)
            else:
                total_db += eval_peaking_db(float(freq), flt["fc"], flt["q"], gain_db, DEFAULT_SAMPLE_RATE_HZ)
        bands10.append(clamp(round_to_half_db(total_db), -12.0, 12.0))

    return {
        "valid": True,
        "error": None,
        "bands10": bands10,
        "filter_count": len(filters),
        "skipped_disabled": parsed["skipped_disabled"],
        "preamp_db": parsed["preamp_db"],
    }
