"""
Motor matemático DSP puro (sin dependencias externas) para OpenSpeaker EQ Desktop v2.0.
Incluye:
  - Paridad acústica exacta con web-pwa/js/eqCalculator.js y AutoEQ/REW (.txt).
  - Compensación de Posición Acústica (Libre, Pared -2.5 dB, Esquina -4.5 dB, Exterior +2.0 dB).
  - Downmix Estéreo a Mono Inteligente (-3 dB / 0.7071 sin saturación).
  - Matriz de enrutamiento por canal: Balance L/R, Swap L/R e Inversión de Polaridad (180°).
  - Comparador A/B/C igualado en volumen perceptual (Loudness-Matched RMS sin clipping).
  - Filtros Notch para neutralizar resonancias de gabinete plástico.
  - Compensación de Ajuste/Sello y Seguridad Auditiva para Audífonos (Fit, Crossfeed <700 Hz, Anti-Sibilancia).
  - Cálculo cacheado de coeficientes Biquad IIR (RBJ Audio EQ Cookbook) en 26 slots fijos.

Reglas estrictas:
  - Nunca usar cifras comerciales PMPO en ningún cálculo DSP.
  - Pre-ganancia negativa recalculada automáticamente para evitar clipping digital.
  - Cadena de seguridad:
      Pre-Gain -> HPF 24 dB/oct -> EQ 10 bandas + Notch + Boundary + Fit/Sibilancia -> Crossfeed -> Balance/Mono/Fase -> Efectos -> Limitador.
"""

from __future__ import annotations

from functools import lru_cache
import math
import re
import unicodedata
from typing import Any, Iterable, Sequence

ISO_BANDS_HZ: tuple[int, ...] = (31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
EQ_FILTER_Q: float = 1.414
DEFAULT_SAMPLE_RATE_HZ: float = 48000.0
IDENTITY_BIQUAD: tuple[float, float, float, float, float] = (1.0, 0.0, 0.0, 0.0, 0.0)
MONO_SUM_GAIN: float = 0.7071067811865476  # 1 / sqrt(2) = -3.01 dB sin saturación
MAX_NOTCH_FILTERS: int = 4
FIXED_BIQUAD_SLOT_COUNT: int = 26  # 2 HPF + 10 ISO + 1 SafeBass + 3 Vocal + 2 Shelves + 1 Boundary + 4 Notch + 2 Fit + 1 Sibilancia
CROSSFEED_CUTOFF_HZ: float = 700.0

FIT_ORDER: tuple[str, ...] = ("sealed", "loose", "fabric-open", "commute")

FIT_MODES: dict[str, dict[str, Any]] = {
    "sealed": {
        "id": "sealed",
        "label": "Sellado / Gomita Firme (0 dB)",
        "short_label": "Sellado",
        "gain_db": 0.0,
        "freq_hz": 110.0,
        "secondary_gain_db": 0.0,
        "secondary_freq_hz": 6000.0,
        "limiter_ceiling_db": None,
    },
    "loose": {
        "id": "loose",
        "label": "Ajuste Suelto (+2.5 dB <115 Hz)",
        "short_label": "Suelto",
        "gain_db": 2.5,
        "freq_hz": 115.0,
        "secondary_gain_db": 0.0,
        "secondary_freq_hz": 6000.0,
        "limiter_ceiling_db": None,
    },
    "fabric-open": {
        "id": "fabric-open",
        "label": "Tela / Abierto (+1.5 dB graves, -1.0 dB 6 kHz)",
        "short_label": "Tela/Abierto",
        "gain_db": 1.5,
        "freq_hz": 105.0,
        "secondary_gain_db": -1.0,
        "secondary_freq_hz": 6000.0,
        "limiter_ceiling_db": None,
    },
    "commute": {
        "id": "commute",
        "label": "Calle / Transporte (Seguridad -2.5 dBFS)",
        "short_label": "Transporte",
        "gain_db": 2.0,
        "freq_hz": 110.0,
        "secondary_gain_db": 2.0,
        "secondary_freq_hz": 2700.0,
        "limiter_ceiling_db": -2.5,
    },
}

ENCLOSURE_HPF_FACTOR: dict[str, float] = {
    "passive_radiator_compact": 1.00,
    "bass_reflex_plastic": 0.95,
    "bass_reflex_plastic_large": 0.90,
}

PLACEMENT_ORDER: tuple[str, ...] = ("free", "wall", "corner", "outdoor")

PLACEMENT_MODES: dict[str, dict[str, Any]] = {
    "free": {
        "id": "free",
        "label": "Libre / Escritorio",
        "short_label": "Libre",
        "gain_db": 0.0,
        "freq_hz": 180.0,
        "kind": "none",
    },
    "wall": {
        "id": "wall",
        "label": "Contra Pared (-2.5 dB <180 Hz)",
        "short_label": "Pared",
        "gain_db": -2.5,
        "freq_hz": 180.0,
        "kind": "low_shelf",
    },
    "corner": {
        "id": "corner",
        "label": "En Esquina (-4.5 dB <180 Hz)",
        "short_label": "Esquina",
        "gain_db": -4.5,
        "freq_hz": 180.0,
        "kind": "low_shelf",
    },
    "outdoor": {
        "id": "outdoor",
        "label": "Exterior (+2.0 dB sobre fMin)",
        "short_label": "Exterior",
        "gain_db": 2.0,
        "freq_hz": 180.0,
        "kind": "safe_boost",
    },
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

HEADPHONE_PRESET_ORDER: tuple[str, ...] = (
    "harman_smooth",
    "anti_fatigue",
    "clean_deep_bass",
    "hp_voice",
    "gaming_stage",
    "spatial_cinema",
)

HEADPHONE_PRESETS: dict[str, dict[str, Any]] = {
    "harman_smooth": {
        "id": "harman_smooth",
        "label": "Harman Suave",
        "full_label": "Curva Harman Suave (Referencia)",
        "offsets": [1.5, 2.0, 1.0, -1.0, 0.0, 0.0, 1.0, 1.5, -1.0, -0.5],
    },
    "anti_fatigue": {
        "id": "anti_fatigue",
        "label": "Anti-Fatiga",
        "full_label": "Anti-Fatiga / Menos Agudos",
        "offsets": [0.5, 1.0, 0.5, -0.5, 0.0, 0.5, -0.5, -2.5, -3.5, -2.0],
    },
    "clean_deep_bass": {
        "id": "clean_deep_bass",
        "label": "Graves Limpios",
        "full_label": "Graves Limpios y Profundos",
        "offsets": [3.5, 3.0, 1.0, -2.0, -0.5, 0.0, 0.5, 0.5, -0.5, 0.0],
    },
    "hp_voice": {
        "id": "hp_voice",
        "label": "Voces / Clases",
        "full_label": "Voces / Clases / Podcasts",
        "offsets": [-2.5, -2.0, -1.5, -1.0, 1.0, 2.5, 2.5, 1.0, -1.5, -2.0],
    },
    "gaming_stage": {
        "id": "gaming_stage",
        "label": "Juegos / Pasos",
        "full_label": "Juegos / Escenario y Pasos",
        "offsets": [-1.5, -1.0, -1.0, -1.5, 0.5, 1.5, 2.5, 2.0, -0.5, 1.0],
    },
    "spatial_cinema": {
        "id": "spatial_cinema",
        "label": "Cine Espacial",
        "full_label": "Cine Espacial en Audífonos",
        "offsets": [2.0, 2.5, 1.0, -1.5, 0.0, 1.5, 2.0, 1.0, 0.0, 1.0],
    },
}

ALL_PRESETS: dict[str, dict[str, Any]] = {**USE_PRESETS, **HEADPHONE_PRESETS}


def get_preset_definition(preset_id: str) -> dict[str, Any]:
    """Devuelve la definición de preset de bocina o audífono con respaldo seguro a flat_target."""
    if preset_id in USE_PRESETS:
        return USE_PRESETS[preset_id]
    if preset_id in HEADPHONE_PRESETS:
        return HEADPHONE_PRESETS[preset_id]
    return USE_PRESETS["flat_target"]

_PREAMP_RE = re.compile(
    r"^Preamp\s*:\s*([-+]?\d+(?:[.,]\d+)?)\s*(?:dB)?",
    re.IGNORECASE,
)
_FILTER_RE = re.compile(
    r"^Filter(?:\s+\d+)?\s*:\s*(ON|OFF)\s+([A-Z0-9_]+)\s+Fc\s+(\d+(?:[.,]\d+)?)\s*(?:Hz)?\s+"
    r"Gain\s+([-+]?\d+(?:[.,]\d+)?)\s*(?:dB)?(?:\s+Q\s+(\d+(?:[.,]\d+)?))?",
    re.IGNORECASE,
)

# Rejilla perceptual precalculada (60 Hz - 14 kHz, 32 puntos log) para Loudness-Match sin asignaciones
_PERCEPTUAL_FREQS_HZ: tuple[float, ...] = tuple(
    60.0 * ((14000.0 / 60.0) ** (i / 31.0)) for i in range(32)
)
_PERCEPTUAL_WEIGHTS: tuple[float, ...] = tuple(
    # Mayor peso en banda vocal/presencia (250 Hz - 5 kHz) y espectro de ruido rosa
    (0.65 + 0.55 * math.exp(-0.5 * ((math.log2(f / 1400.0) / 1.45) ** 2)))
    for f in _PERCEPTUAL_FREQS_HZ
)
_PERCEPTUAL_WEIGHT_SUM: float = sum(_PERCEPTUAL_WEIGHTS)

# Rejilla logarítmica de 256 puntos (20 Hz - 20 kHz) para evaluación exacta de |H(e^{j\omega})| en pre-gain
_PREGAIN_FREQS_HZ: tuple[float, ...] = tuple(
    20.0 * ((20000.0 / 20.0) ** (i / 255.0)) for i in range(256)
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


def normalize_notch_filters(
    notch_filters: Sequence[dict[str, Any]] | None,
    f_max: float = 20000.0,
) -> list[dict[str, float]]:
    """Valida hasta MAX_NOTCH_FILTERS filtros notch (-12 a 0 dB, Q 1..16)."""
    if not isinstance(notch_filters, (list, tuple)):
        return []
    upper_fc = clamp(safe_float(f_max, 16000.0), 400.0, 16000.0)
    cleaned: list[dict[str, float]] = []
    for item in notch_filters:
        if not isinstance(item, dict):
            continue
        if item.get("enabled", True) is False:
            continue
        fc = clamp(safe_float(item.get("fc", item.get("freq_hz", 0.0)), 0.0), 30.0, upper_fc)
        gain_db = clamp(safe_float(item.get("gain_db"), -4.0), -12.0, 0.0)
        q_val = clamp(safe_float(item.get("q"), 6.0), 1.0, 16.0)
        if abs(gain_db) < 0.05:
            continue
        cleaned.append(
            {
                "fc": round(fc, 1),
                "gain_db": round_to_half_db(gain_db),
                "q": round(q_val, 2),
            }
        )
        if len(cleaned) >= MAX_NOTCH_FILTERS:
            break
    return cleaned


def downmix_stereo_to_mono_sample(left: float, right: float) -> float:
    """Suma estéreo a mono segura (-3 dB / 0.7071) evitando saturación en señales correladas."""
    return (safe_float(left, 0.0) + safe_float(right, 0.0)) * MONO_SUM_GAIN


def compute_channel_routing(
    mono_mode: bool = False,
    balance_lr: float = 0.0,
    swap_lr: bool = False,
    invert_left: bool = False,
    invert_right: bool = False,
    invert_polarity: bool = False,
) -> dict[str, Any]:
    """
    Calcula la matriz de enrutamiento L/R segura (ganancia <= 1.0 por canal):
      - Mono (-3 dB): (L + R) * 0.7071
      - Balance (-1.0 izquierda .. +1.0 derecha): atenúa solo el canal opuesto
      - Swap L/R: intercambia canales antes de balance/polaridad
      - Polaridad 180°: invierte signo (-1.0) de uno o ambos canales
    """
    bal = clamp(safe_float(balance_lr, 0.0), -1.0, 1.0)
    if abs(bal) < 0.01:
        bal = 0.0
    left_trim = 1.0 if bal <= 0.0 else max(0.0, 1.0 - bal)
    right_trim = 1.0 if bal >= 0.0 else max(0.0, 1.0 + bal)

    inv_l = bool(invert_left) ^ bool(invert_polarity)
    inv_r = bool(invert_right) ^ bool(invert_polarity)

    return {
        "mono_mode": bool(mono_mode),
        "mono_sum_gain": MONO_SUM_GAIN,
        "balance_lr": round(bal, 3),
        "swap_lr": bool(swap_lr),
        "invert_left": inv_l,
        "invert_right": inv_r,
        "invert_polarity": bool(invert_polarity),
        "left_gain": round(left_trim, 6),
        "right_gain": round(right_trim, 6),
        "polarity_left": -1.0 if inv_l else 1.0,
        "polarity_right": -1.0 if inv_r else 1.0,
    }


def _infer_device_class(speaker: dict[str, Any], explicit_class: str | None = None) -> str:
    if explicit_class in ("headphone", "speaker"):
        return str(explicit_class)
    raw_cls = str(speaker.get("deviceClass") or speaker.get("device_class") or "").strip().lower()
    if raw_cls in ("headphone", "headphones"):
        return "headphone"
    specs = speaker.get("specs") if isinstance(speaker.get("specs"), dict) else {}
    form = str(specs.get("form_factor") or "").strip().lower()
    if any(
        k in form
        for k in ("headphone", "over_ear", "on_ear", "iem", "tws", "open_ear", "headset", "retro_headband", "earbud")
    ):
        return "headphone"
    return "speaker"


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
    placement_mode: str = "free",
    notch_filters: Sequence[dict[str, Any]] | None = None,
    mono_mode: bool | None = None,
    balance_lr: float = 0.0,
    swap_lr: bool = False,
    invert_left: bool = False,
    invert_right: bool = False,
    invert_polarity: bool = False,
    device_class: str | None = None,
    fit_mode: str = "sealed",
    crossfeed_enabled: bool | None = None,
    crossfeed_strength: float | None = None,
    sibilance_guard_enabled: bool | None = None,
    sibilance_guard_hz: float | None = None,
    sibilance_cut_db: float | None = None,
) -> dict[str, Any]:
    """Calcula la cadena DSP segura completa para una bocina o audífono y parámetros de usuario."""
    spk = speaker if isinstance(speaker, dict) else {}
    specs = spk.get("specs") if isinstance(spk.get("specs"), dict) else {}
    resolved_device_class = _infer_device_class(spk, device_class)
    is_headphone = resolved_device_class == "headphone"

    raw_fmin = safe_float(specs.get("freq_min_hz"), 22.0 if is_headphone else 100.0)
    raw_fmax = safe_float(specs.get("freq_max_hz"), 20000.0 if is_headphone else 14000.0)
    raw_prms = safe_float(specs.get("power_rms_watts"), 0.05 if is_headphone else 6.0)

    if is_headphone:
        f_min = clamp(raw_fmin if raw_fmin > 0 else 22.0, 18.0, 300.0)
        f_max = clamp(raw_fmax if raw_fmax > 0 else 20000.0, 8000.0, 40000.0)
        p_rms = clamp(raw_prms if raw_prms > 0 else 0.05, 0.01, 500.0)
    else:
        f_min = clamp(raw_fmin if raw_fmin > 0 else 100.0, 30.0, 300.0)
        f_max = clamp(raw_fmax if raw_fmax > 0 else 14000.0, 8000.0, 24000.0)
        p_rms = clamp(raw_prms if raw_prms > 0 else 6.0, 1.0, 500.0)

    driver_type = str(specs.get("driver_type") or ("dynamic_headphone" if is_headphone else "full_range"))
    enclosure_type = str(specs.get("enclosure_type") or ("closed_back_plastic" if is_headphone else "passive_radiator_compact"))

    preset = get_preset_definition(preset_id)
    is_night_dialogue = preset["id"] == "night-dialogue"
    is_anti_fatigue = preset["id"] == "anti_fatigue"

    # 1. Filtro Paso Alto protector (24 dB/oct = 2x Butterworth Q=0.7071)
    k_enclosure = ENCLOSURE_HPF_FACTOR.get(enclosure_type, 1.00)
    base_hpf_hz = round_js(f_min * (0.95 if is_headphone else k_enclosure))
    if is_headphone:
        base_hpf_hz = max(18, base_hpf_hz)
        hpf_hz = max(45, round_js(f_min * 1.15)) if is_night_dialogue else base_hpf_hz
    else:
        hpf_hz = max(110, round_js(f_min * 1.25)) if is_night_dialogue else base_hpf_hz

    raw_base = [0.0] * len(ISO_BANDS_HZ)

    # 2. Atenuación progresiva por debajo de fMin
    for idx, freq in enumerate(ISO_BANDS_HZ):
        if freq < f_min:
            octaves_below = math.log2(f_min / float(freq))
            raw_base[idx] += clamp(-6.0 * octaves_below, -12.0, 0.0)

    idx_250 = ISO_BANDS_HZ.index(250)
    idx_500 = ISO_BANDS_HZ.index(500)
    idx_2k = ISO_BANDS_HZ.index(2000)
    idx_4k = ISO_BANDS_HZ.index(4000)
    idx_8k = ISO_BANDS_HZ.index(8000)
    idx_16k = ISO_BANDS_HZ.index(16000)

    if is_headphone:
        # Compensación base heurística para audífonos cuando no traen base_eq_gains explícito
        if enclosure_type in ("closed_back_plastic", "semi_in_ear"):
            raw_base[idx_250] -= 1.5
        if driver_type in ("hybrid_dd_ba", "iem_dynamic"):
            raw_base[idx_4k] -= 1.5
            raw_base[idx_8k] -= 2.0
        else:
            raw_base[idx_4k] -= 0.5
        if f_max <= 17000.0:
            raw_base[idx_8k] += 1.0
            raw_base[idx_16k] += 1.5
    else:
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
        if enclosure_type in ("passive_radiator_compact", "bass_reflex_plastic"):
            raw_base[idx_250] -= 2.0
            raw_base[idx_500] -= 1.0
        elif enclosure_type == "bass_reflex_plastic_large":
            raw_base[idx_250] -= 1.5

        # 5. Control de estridencia en medios-altos
        if driver_type == "full_range":
            raw_base[idx_2k] -= 1.5
            raw_base[idx_4k] -= 2.0
        elif driver_type == "2_way_woofer_tweeter":
            raw_base[idx_2k] -= 1.0
            raw_base[idx_4k] -= 2.5

        # 6. Compensación superior según fMax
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

    # 8. Efectos DSP seguros + Compensación de Posición Acústica (Boundary) + Ajuste/Sibilancia Audífonos
    bass_pct = clamp(bass_boost_pct, 0.0, 100.0)
    if is_headphone:
        safe_bass_hz = round_js(clamp(1.45 * f_min, 45.0, 115.0))
    else:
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

    placement_key = placement_mode if (not is_headphone and placement_mode in PLACEMENT_MODES) else "free"
    placement_cfg = PLACEMENT_MODES[placement_key]
    placement_gain_db = float(placement_cfg["gain_db"])
    placement_freq_hz = (
        float(round_js(clamp(1.45 * f_min, max(85.0, float(hpf_hz)), 240.0)))
        if placement_key == "outdoor"
        else float(placement_cfg["freq_hz"])
    )

    fit_key = fit_mode if (is_headphone and fit_mode in FIT_MODES) else "sealed"
    fit_cfg = FIT_MODES[fit_key]
    fit_gain_db = float(fit_cfg["gain_db"])
    fit_freq_hz = float(fit_cfg["freq_hz"])
    fit_sec_gain_db = float(fit_cfg["secondary_gain_db"])
    fit_sec_freq_hz = float(fit_cfg["secondary_freq_hz"])

    sib_default = bool(spk.get("sibilanceGuardDefault", False)) or is_anti_fatigue
    sib_enabled = sib_default if sibilance_guard_enabled is None else bool(sibilance_guard_enabled)
    sib_hz = clamp(
        safe_float(
            sibilance_guard_hz if sibilance_guard_hz is not None else spk.get("sibilanceGuardHz"),
            6800.0,
        ),
        4500.0,
        10000.0,
    )
    default_sib_cut = -3.5 if sib_enabled else 0.0
    sib_cut_db = clamp(
        safe_float(sibilance_cut_db, default_sib_cut) if sibilance_cut_db is not None else default_sib_cut,
        -8.0,
        0.0,
    )
    if not sib_enabled:
        sib_cut_db = 0.0

    clean_notches = normalize_notch_filters(notch_filters, f_max=f_max)

    effect_band_offsets: list[float] = []
    min_safe_freq = max(40.0 if is_headphone else 60.0, hpf_hz * 0.8)
    for freq in ISO_BANDS_HZ:
        delta = 0.0
        if safe_bass_gain_db > 0 and freq >= min_safe_freq:
            delta += safe_bass_gain_db * _bell_weight(float(freq), float(safe_bass_hz), 0.55)
        if vocal_pct > 0:
            delta += vocal_clarity_cut_db * _bell_weight(float(freq), 250.0, 0.45)
            delta += vocal_clarity_boost_db * _bell_weight(float(freq), 1750.0, 0.72)
        if placement_key in ("wall", "corner"):
            delta += eval_shelf_db(float(freq), placement_freq_hz, 0.7071, placement_gain_db, "low")
        elif placement_key == "outdoor" and freq >= max(70.0, float(hpf_hz) * 0.85):
            delta += placement_gain_db * _bell_weight(float(freq), placement_freq_hz, 0.60)
        if is_headphone and abs(fit_gain_db) >= 0.01:
            delta += eval_shelf_db(float(freq), fit_freq_hz, 0.7071, fit_gain_db, "low")
        if is_headphone and abs(fit_sec_gain_db) >= 0.01:
            delta += eval_peaking_db(float(freq), fit_sec_freq_hz, 1.2, fit_sec_gain_db)
        if sib_enabled and abs(sib_cut_db) >= 0.01:
            delta += eval_peaking_db(float(freq), sib_hz, 2.6, sib_cut_db)
        for notch in clean_notches:
            delta += eval_peaking_db(float(freq), notch["fc"], notch["q"], notch["gain_db"])
        effect_band_offsets.append(round_to_half_db(delta))

    combined_gains = [
        clamp(round_to_half_db(final_gains[i] + effect_band_offsets[i]), -12.0, 12.0)
        for i in range(len(ISO_BANDS_HZ))
    ]

    # 9. Pre-Ganancia segura calculada por respuesta compleja exacta |H(e^{j\omega})| (256 pts, 20 Hz - 20 kHz)
    candidate_biquads: list[tuple[float, float, float, float, float]] = []
    if hpf_hz > 10.0:
        hpf_c = design_biquad_highpass(float(hpf_hz), q=0.7071, fs=DEFAULT_SAMPLE_RATE_HZ)
        candidate_biquads.append(hpf_c)
        candidate_biquads.append(hpf_c)
    for idx, band_f in enumerate(ISO_BANDS_HZ):
        candidate_biquads.append(
            design_biquad_peaking(float(band_f), EQ_FILTER_Q, final_gains[idx], DEFAULT_SAMPLE_RATE_HZ)
        )
    min_safe_bass = 45.0 if is_headphone else 85.0
    eff_bass_hz = max(float(safe_bass_hz), min_safe_bass, float(hpf_hz))
    candidate_biquads.append(design_biquad_peaking(eff_bass_hz, 1.05, safe_bass_gain_db, DEFAULT_SAMPLE_RATE_HZ))
    candidate_biquads.append(design_biquad_peaking(250.0, 1.40, vocal_clarity_cut_db, DEFAULT_SAMPLE_RATE_HZ))
    candidate_biquads.append(design_biquad_peaking(2500.0, 1.00, vocal_clarity_boost_db * 0.78, DEFAULT_SAMPLE_RATE_HZ))
    candidate_biquads.append(design_biquad_peaking(4500.0, 1.10, vocal_clarity_boost_db * 0.35, DEFAULT_SAMPLE_RATE_HZ))
    candidate_biquads.append(design_biquad_low_shelf(140.0, 0.7071, bass_shelf_db, DEFAULT_SAMPLE_RATE_HZ))
    candidate_biquads.append(design_biquad_high_shelf(6000.0, 0.7071, treble_shelf_db, DEFAULT_SAMPLE_RATE_HZ))
    if placement_cfg["kind"] == "low_shelf" and abs(placement_gain_db) >= 0.01:
        candidate_biquads.append(
            design_biquad_low_shelf(placement_freq_hz, 0.7071, placement_gain_db, DEFAULT_SAMPLE_RATE_HZ)
        )
    elif placement_cfg["kind"] == "safe_boost" and abs(placement_gain_db) >= 0.01:
        safe_out_fc = max(placement_freq_hz, 85.0, float(hpf_hz))
        candidate_biquads.append(
            design_biquad_peaking(safe_out_fc, 1.05, placement_gain_db, DEFAULT_SAMPLE_RATE_HZ)
        )
    for notch in clean_notches:
        candidate_biquads.append(
            design_biquad_peaking(notch["fc"], notch["q"], notch["gain_db"], DEFAULT_SAMPLE_RATE_HZ)
        )
    if is_headphone and abs(fit_gain_db) >= 0.01:
        candidate_biquads.append(
            design_biquad_low_shelf(fit_freq_hz, 0.7071, fit_gain_db, DEFAULT_SAMPLE_RATE_HZ)
        )
    if is_headphone and abs(fit_sec_gain_db) >= 0.01:
        candidate_biquads.append(
            design_biquad_peaking(fit_sec_freq_hz, 1.2, fit_sec_gain_db, DEFAULT_SAMPLE_RATE_HZ)
        )
    if sib_enabled and abs(sib_cut_db) >= 0.01:
        candidate_biquads.append(design_biquad_peaking(sib_hz, 2.6, sib_cut_db, DEFAULT_SAMPLE_RATE_HZ))

    peak_mag_db = _estimate_exact_peak_boost_db(candidate_biquads, fs=DEFAULT_SAMPLE_RATE_HZ)
    outdoor_margin_db = placement_gain_db if (placement_key == "outdoor" and placement_gain_db > 0.0) else 0.0
    psycho_margin_db = psycho_headroom_db * 0.5 if psycho_headroom_db > 0.0 else 0.0
    effective_peak_boost_db = max(0.0, peak_mag_db) + outdoor_margin_db + psycho_margin_db

    if effective_peak_boost_db > 0.01:
        pre_gain_db = round(-clamp(effective_peak_boost_db + 0.5, 0.0, 9.0), 2)
    else:
        pre_gain_db = 0.0
    if abs(pre_gain_db) < 1e-6:
        pre_gain_db = 0.0
    pre_gain_linear = 10.0 ** (pre_gain_db / 20.0)

    # 10. Limitador protector y compresor suave
    if is_headphone:
        limiter_threshold_db = -1.5
        if fit_cfg.get("limiter_ceiling_db") is not None:
            limiter_threshold_db = min(limiter_threshold_db, float(fit_cfg["limiter_ceiling_db"]))
        if is_night_dialogue or is_anti_fatigue:
            limiter_threshold_db = min(limiter_threshold_db, -2.5)
    else:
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

    mono_recommended = bool(spk.get("monoRecommended") or spk.get("channel_mode") == "mono")
    effective_mono = bool(mono_mode) if mono_mode is not None else False
    routing = compute_channel_routing(
        mono_mode=effective_mono,
        balance_lr=balance_lr,
        swap_lr=swap_lr,
        invert_left=invert_left,
        invert_right=invert_right,
        invert_polarity=invert_polarity,
    )

    cf_default = bool(spk.get("crossfeedDefault", False))
    cf_enabled = cf_default if crossfeed_enabled is None else bool(crossfeed_enabled)
    cf_strength = clamp(
        safe_float(crossfeed_strength, 0.28) if crossfeed_strength is not None else 0.28,
        0.0,
        0.45,
    )
    if effective_mono or not is_headphone and crossfeed_enabled is not True:
        cf_effective = False
    else:
        cf_effective = cf_enabled and cf_strength > 0.01

    return {
        "device_class": resolved_device_class,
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
        "placement": {
            "id": placement_key,
            "label": placement_cfg["label"],
            "short_label": placement_cfg["short_label"],
            "kind": placement_cfg["kind"],
            "freq_hz": placement_freq_hz,
            "gain_db": placement_gain_db,
        },
        "fit": {
            "id": fit_key,
            "label": fit_cfg["label"],
            "short_label": fit_cfg["short_label"],
            "freq_hz": fit_freq_hz,
            "gain_db": fit_gain_db if is_headphone else 0.0,
            "secondary_freq_hz": fit_sec_freq_hz,
            "secondary_gain_db": fit_sec_gain_db if is_headphone else 0.0,
        },
        "sibilance_guard": {
            "enabled": sib_enabled,
            "freq_hz": round(sib_hz, 1),
            "gain_db": round_to_half_db(sib_cut_db),
            "q": 2.6,
        },
        "crossfeed": {
            "enabled": cf_effective,
            "requested": cf_enabled,
            "strength": round(cf_strength, 3),
            "cutoff_hz": CROSSFEED_CUTOFF_HZ,
        },
        "notch_filters": clean_notches,
        "mono_recommended": mono_recommended,
        "recommended_placement": str(spk.get("recommendedPlacement") or "free"),
        "routing": routing,
        "effects": {
            "bass_boost_pct": int(round_js(bass_pct)),
            "safe_bass_hz": safe_bass_hz,
            "safe_bass_gain_db": safe_bass_gain_db,
            "vocal_clarity_pct": int(round_js(vocal_pct)),
            "vocal_clarity_boost_db": vocal_clarity_boost_db,
            "vocal_clarity_cut_db": vocal_clarity_cut_db,
            "safe_loudness_pct": int(round_js(loud_pct)),
            "safe_loudness_gain_db": safe_loudness_gain_db,
            "psycho_bass_pct": int(round_js(psycho_pct)),
            "psycho_headroom_db": psycho_headroom_db,
        },
        "compressor": compressor,
        "pre_gain_db": pre_gain_db,
        "pre_gain_linear": pre_gain_linear,
        "limiter": limiter,
    }


# ----------------------------------------------------------------------
# Diseño Cacheado de Coeficientes Biquad IIR (RBJ Audio EQ Cookbook)
# Devuelve tupla normalizada (b0, b1, b2, a1, a2) con a0 = 1.0
# ----------------------------------------------------------------------

@lru_cache(maxsize=1024)
def _design_biquad_highpass_cached(
    fc_q: float,
    q_q: float,
    fs_q: float,
) -> tuple[float, float, float, float, float]:
    w0 = (2.0 * math.pi * fc_q) / fs_q
    cos_w0 = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * q_q)

    b0 = (1.0 + cos_w0) * 0.5
    b1 = -(1.0 + cos_w0)
    b2 = (1.0 + cos_w0) * 0.5
    a0 = max(1e-9, 1.0 + alpha)
    a1 = -2.0 * cos_w0
    a2 = 1.0 - alpha
    return (b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)


def design_biquad_highpass(
    fc: float,
    q: float = 0.7071,
    fs: float = DEFAULT_SAMPLE_RATE_HZ,
) -> tuple[float, float, float, float, float]:
    """Coeficientes RBJ High-Pass Filter normalizados a la frecuencia de muestreo fs."""
    safe_fs = max(8000.0, safe_float(fs, DEFAULT_SAMPLE_RATE_HZ))
    safe_fc = clamp(safe_float(fc, 100.0), 15.0, safe_fs * 0.45)
    safe_q = clamp(safe_float(q, 0.7071), 0.2, 10.0)
    return _design_biquad_highpass_cached(round(safe_fc, 3), round(safe_q, 4), round(safe_fs, 2))


@lru_cache(maxsize=2048)
def _design_biquad_peaking_cached(
    fc_q: float,
    q_q: float,
    gain_q: float,
    fs_q: float,
) -> tuple[float, float, float, float, float]:
    amp = 10.0 ** (gain_q / 40.0)
    w0 = (2.0 * math.pi * fc_q) / fs_q
    cos_w0 = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * q_q)

    b0 = 1.0 + alpha * amp
    b1 = -2.0 * cos_w0
    b2 = 1.0 - alpha * amp
    a0 = max(1e-9, 1.0 + alpha / amp)
    a1 = -2.0 * cos_w0
    a2 = 1.0 - alpha / amp
    return (b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)


def design_biquad_peaking(
    fc: float,
    q: float,
    gain_db: float,
    fs: float = DEFAULT_SAMPLE_RATE_HZ,
) -> tuple[float, float, float, float, float]:
    """Coeficientes RBJ Peaking EQ normalizados a fs."""
    clean_gain = safe_float(gain_db, 0.0)
    if abs(clean_gain) < 0.005:
        return IDENTITY_BIQUAD
    safe_fs = max(8000.0, safe_float(fs, DEFAULT_SAMPLE_RATE_HZ))
    safe_fc = clamp(safe_float(fc, 1000.0), 10.0, safe_fs * 0.48)
    safe_q = clamp(safe_float(q, EQ_FILTER_Q), 0.1, 25.0)
    safe_gain = clamp(clean_gain, -30.0, 30.0)
    return _design_biquad_peaking_cached(round(safe_fc, 2), round(safe_q, 4), round(safe_gain, 3), round(safe_fs, 2))


@lru_cache(maxsize=512)
def _design_biquad_low_shelf_cached(
    fc_q: float,
    s_q: float,
    gain_q: float,
    fs_q: float,
) -> tuple[float, float, float, float, float]:
    amp = 10.0 ** (gain_q / 40.0)
    w0 = (2.0 * math.pi * fc_q) / fs_q
    cos_w0 = math.cos(w0)
    sin_w0 = math.sin(w0)
    sqrt_term = max(0.01, (amp + 1.0 / amp) * (1.0 / s_q - 1.0) + 2.0)
    alpha = (sin_w0 / 2.0) * math.sqrt(sqrt_term)
    two_sqrt_a_alpha = 2.0 * math.sqrt(amp) * alpha

    b0 = amp * ((amp + 1.0) - (amp - 1.0) * cos_w0 + two_sqrt_a_alpha)
    b1 = 2.0 * amp * ((amp - 1.0) - (amp + 1.0) * cos_w0)
    b2 = amp * ((amp + 1.0) - (amp - 1.0) * cos_w0 - two_sqrt_a_alpha)
    a0 = max(1e-9, (amp + 1.0) + (amp - 1.0) * cos_w0 + two_sqrt_a_alpha)
    a1 = -2.0 * ((amp - 1.0) + (amp + 1.0) * cos_w0)
    a2 = (amp + 1.0) + (amp - 1.0) * cos_w0 - two_sqrt_a_alpha
    return (b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)


def design_biquad_low_shelf(
    fc: float,
    slope_q: float,
    gain_db: float,
    fs: float = DEFAULT_SAMPLE_RATE_HZ,
) -> tuple[float, float, float, float, float]:
    """Coeficientes RBJ Low-Shelf normalizados a fs."""
    clean_gain = safe_float(gain_db, 0.0)
    if abs(clean_gain) < 0.005:
        return IDENTITY_BIQUAD
    safe_fs = max(8000.0, safe_float(fs, DEFAULT_SAMPLE_RATE_HZ))
    safe_fc = clamp(safe_float(fc, 140.0), 15.0, safe_fs * 0.45)
    s = clamp(safe_float(slope_q, 0.7071), 0.2, 2.0)
    safe_gain = clamp(clean_gain, -30.0, 30.0)
    return _design_biquad_low_shelf_cached(round(safe_fc, 2), round(s, 4), round(safe_gain, 3), round(safe_fs, 2))


@lru_cache(maxsize=512)
def _design_biquad_high_shelf_cached(
    fc_q: float,
    s_q: float,
    gain_q: float,
    fs_q: float,
) -> tuple[float, float, float, float, float]:
    amp = 10.0 ** (gain_q / 40.0)
    w0 = (2.0 * math.pi * fc_q) / fs_q
    cos_w0 = math.cos(w0)
    sin_w0 = math.sin(w0)
    sqrt_term = max(0.01, (amp + 1.0 / amp) * (1.0 / s_q - 1.0) + 2.0)
    alpha = (sin_w0 / 2.0) * math.sqrt(sqrt_term)
    two_sqrt_a_alpha = 2.0 * math.sqrt(amp) * alpha

    b0 = amp * ((amp + 1.0) + (amp - 1.0) * cos_w0 + two_sqrt_a_alpha)
    b1 = -2.0 * amp * ((amp - 1.0) + (amp + 1.0) * cos_w0)
    b2 = amp * ((amp + 1.0) + (amp - 1.0) * cos_w0 - two_sqrt_a_alpha)
    a0 = max(1e-9, (amp + 1.0) - (amp - 1.0) * cos_w0 + two_sqrt_a_alpha)
    a1 = 2.0 * ((amp - 1.0) - (amp + 1.0) * cos_w0)
    a2 = (amp + 1.0) - (amp - 1.0) * cos_w0 - two_sqrt_a_alpha
    return (b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)


def design_biquad_high_shelf(
    fc: float,
    slope_q: float,
    gain_db: float,
    fs: float = DEFAULT_SAMPLE_RATE_HZ,
) -> tuple[float, float, float, float, float]:
    """Coeficientes RBJ High-Shelf normalizados a fs."""
    clean_gain = safe_float(gain_db, 0.0)
    if abs(clean_gain) < 0.005:
        return IDENTITY_BIQUAD
    safe_fs = max(8000.0, safe_float(fs, DEFAULT_SAMPLE_RATE_HZ))
    safe_fc = clamp(safe_float(fc, 6000.0), 100.0, safe_fs * 0.48)
    s = clamp(safe_float(slope_q, 0.7071), 0.2, 2.0)
    safe_gain = clamp(clean_gain, -30.0, 30.0)
    return _design_biquad_high_shelf_cached(round(safe_fc, 2), round(s, 4), round(safe_gain, 3), round(safe_fs, 2))


@lru_cache(maxsize=512)
def _design_biquad_lowpass_cached(
    fc_q: float,
    q_q: float,
    fs_q: float,
) -> tuple[float, float, float, float, float]:
    w0 = (2.0 * math.pi * fc_q) / fs_q
    cos_w0 = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * q_q)

    b0 = (1.0 - cos_w0) * 0.5
    b1 = 1.0 - cos_w0
    b2 = (1.0 - cos_w0) * 0.5
    a0 = max(1e-9, 1.0 + alpha)
    a1 = -2.0 * cos_w0
    a2 = 1.0 - alpha
    return (b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)


def design_biquad_lowpass(
    fc: float,
    q: float = 0.7071,
    fs: float = DEFAULT_SAMPLE_RATE_HZ,
) -> tuple[float, float, float, float, float]:
    """Coeficientes RBJ Low-Pass Filter normalizados a fs (usado en Crossfeed <700 Hz)."""
    safe_fs = max(8000.0, safe_float(fs, DEFAULT_SAMPLE_RATE_HZ))
    safe_fc = clamp(safe_float(fc, CROSSFEED_CUTOFF_HZ), 40.0, safe_fs * 0.45)
    safe_q = clamp(safe_float(q, 0.7071), 0.2, 10.0)
    return _design_biquad_lowpass_cached(round(safe_fc, 3), round(safe_q, 4), round(safe_fs, 2))


def build_biquad_chain(
    dsp: dict[str, Any],
    fs: float = DEFAULT_SAMPLE_RATE_HZ,
    hpf_enabled: bool = True,
    limiter_enabled: bool = True,
    bass_db: float = 0.0,
    treble_db: float = 0.0,
    mono_mode: bool | None = None,
    balance_lr: float | None = None,
    swap_lr: bool | None = None,
    invert_left: bool | None = None,
    invert_right: bool | None = None,
    fit_mode: str | None = None,
    crossfeed_enabled: bool | None = None,
    crossfeed_strength: float | None = None,
    sibilance_guard_enabled: bool | None = None,
    sibilance_guard_hz: float | None = None,
    sibilance_cut_db: float | None = None,
) -> dict[str, Any]:
    """
    Construye la cadena fija de 26 etapas Biquad en tiempo real para el motor WASAPI:
      - [0..1]   2 etapas HPF 12 dB/oct en cascada (= 24 dB/oct Butterworth)
      - [2..11]  10 etapas Peaking EQ ISO (31 Hz - 16 kHz, Q=1.414)
      - [12]     1 etapa Refuerzo de Bajos Seguro (max(1.35 * fMin, HPF, 45/85 Hz))
      - [13..15] 3 etapas Claridad Vocal (250 Hz + 2500 Hz + 4500 Hz)
      - [16..17] 2 etapas Shelf opcionales (graves 140 Hz / agudos 6000 Hz)
      - [18]     1 etapa Compensación de Posición Acústica (Pared/Esquina/Exterior)
      - [19..22] 4 slots fijos de Filtros Notch de resonancias de gabinete
      - [23..24] 2 slots de Compensación de Ajuste/Sello de Audífono (Fit Low-Shelf + Mid/High)
      - [25]     1 slot Anti-Sibilancia Protector (6.5 - 8.5 kHz)

    Mantener un número fijo de 26 slots (con IDENTITY_BIQUAD cuando están en 0 dB)
    preserva exactamente los registros de estado z1/z2 entre cambios de slider sin clics.
    """
    safe_fs = max(8000.0, safe_float(fs, DEFAULT_SAMPLE_RATE_HZ))
    is_headphone = str(dsp.get("device_class") or "speaker") == "headphone"
    hpf_hz = safe_float(dsp.get("hpf_hz"), 22.0 if is_headphone else 100.0)
    q_factor = safe_float(dsp.get("q_factor"), EQ_FILTER_Q)
    bands = dsp.get("bands_hz") or list(ISO_BANDS_HZ)
    gains = dsp.get("final_gains") or [0.0] * 10
    fx = dsp.get("effects") or {}
    placement = dsp.get("placement") or {}
    notches = normalize_notch_filters(dsp.get("notch_filters"), f_max=safe_fs * 0.45)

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
    for idx in range(len(ISO_BANDS_HZ)):
        band_f = float(bands[idx]) if idx < len(bands) else float(ISO_BANDS_HZ[idx])
        gain_db = safe_float(gains[idx], 0.0) if idx < len(gains) else 0.0
        biquads.append(design_biquad_peaking(band_f, q_factor, gain_db, safe_fs))

    # 3. Refuerzo de Bajos Seguro
    safe_bass_gain = safe_float(fx.get("safe_bass_gain_db"), 0.0)
    raw_safe_bass_hz = safe_float(fx.get("safe_bass_hz"), 135.0)
    min_safe_bass = 45.0 if is_headphone else 85.0
    effective_bass_hz = max(raw_safe_bass_hz, min_safe_bass, hpf_hz if hpf_enabled else 0.0)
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

    # 6. Compensación de posición acústica (Boundary Gain)
    p_kind = str(placement.get("kind") or "none")
    p_freq = safe_float(placement.get("freq_hz"), 180.0)
    p_gain = safe_float(placement.get("gain_db"), 0.0)
    if p_kind == "low_shelf" and abs(p_gain) >= 0.01:
        biquads.append(design_biquad_low_shelf(p_freq, 0.7071, p_gain, safe_fs))
    elif p_kind == "safe_boost" and abs(p_gain) >= 0.01:
        safe_out_fc = max(p_freq, 85.0, hpf_hz if hpf_enabled else 0.0)
        biquads.append(design_biquad_peaking(safe_out_fc, 1.05, p_gain, safe_fs))
    else:
        biquads.append(IDENTITY_BIQUAD)

    # 7. 4 slots fijos para Filtros Notch
    for slot_idx in range(MAX_NOTCH_FILTERS):
        if slot_idx < len(notches):
            nf = notches[slot_idx]
            biquads.append(design_biquad_peaking(nf["fc"], nf["q"], nf["gain_db"], safe_fs))
        else:
            biquads.append(IDENTITY_BIQUAD)

    # 8. 2 slots fijos para Compensación de Ajuste/Sello en Audífonos (Fit)
    fit_info = dsp.get("fit") or {}
    if fit_mode is not None and fit_mode in FIT_MODES and is_headphone:
        fit_cfg = FIT_MODES[fit_mode]
        fit_g1 = float(fit_cfg["gain_db"])
        fit_f1 = float(fit_cfg["freq_hz"])
        fit_g2 = float(fit_cfg["secondary_gain_db"])
        fit_f2 = float(fit_cfg["secondary_freq_hz"])
        fit_ceil = fit_cfg.get("limiter_ceiling_db")
    else:
        fit_g1 = safe_float(fit_info.get("gain_db"), 0.0)
        fit_f1 = safe_float(fit_info.get("freq_hz"), 110.0)
        fit_g2 = safe_float(fit_info.get("secondary_gain_db"), 0.0)
        fit_f2 = safe_float(fit_info.get("secondary_freq_hz"), 6000.0)
        fit_id = str(fit_info.get("id") or "sealed")
        fit_ceil = FIT_MODES.get(fit_id, {}).get("limiter_ceiling_db")

    if abs(fit_g1) >= 0.01:
        biquads.append(design_biquad_low_shelf(fit_f1, 0.7071, fit_g1, safe_fs))
    else:
        biquads.append(IDENTITY_BIQUAD)

    if abs(fit_g2) >= 0.01:
        biquads.append(design_biquad_peaking(fit_f2, 1.2, fit_g2, safe_fs))
    else:
        biquads.append(IDENTITY_BIQUAD)

    # 9. 1 slot fijo Anti-Sibilancia
    sib_info = dsp.get("sibilance_guard") or {}
    sib_en = bool(sib_info.get("enabled", False)) if sibilance_guard_enabled is None else bool(sibilance_guard_enabled)
    sib_hz = clamp(
        safe_float(sibilance_guard_hz if sibilance_guard_hz is not None else sib_info.get("freq_hz"), 6800.0),
        4500.0,
        min(10000.0, safe_fs * 0.45),
    )
    sib_cut = clamp(
        safe_float(sibilance_cut_db if sibilance_cut_db is not None else sib_info.get("gain_db"), -3.5 if sib_en else 0.0),
        -8.0,
        0.0,
    )
    if sib_en and abs(sib_cut) >= 0.01:
        biquads.append(design_biquad_peaking(sib_hz, 2.6, sib_cut, safe_fs))
    else:
        biquads.append(IDENTITY_BIQUAD)

    limiter_info = dsp.get("limiter") or {}
    comp_info = dsp.get("compressor") or {}
    ceiling_db = -0.8
    if limiter_enabled:
        ceiling_db = min(ceiling_db, safe_float(limiter_info.get("threshold_db"), -1.0))
        if is_headphone and fit_ceil is not None:
            ceiling_db = min(ceiling_db, float(fit_ceil))

    base_routing = dsp.get("routing") or {}
    routing = compute_channel_routing(
        mono_mode=bool(base_routing.get("mono_mode", False)) if mono_mode is None else bool(mono_mode),
        balance_lr=safe_float(base_routing.get("balance_lr"), 0.0) if balance_lr is None else balance_lr,
        swap_lr=bool(base_routing.get("swap_lr", False)) if swap_lr is None else bool(swap_lr),
        invert_left=bool(base_routing.get("invert_left", False)) if invert_left is None else bool(invert_left),
        invert_right=bool(base_routing.get("invert_right", False)) if invert_right is None else bool(invert_right),
    )

    cf_info = dsp.get("crossfeed") or {}
    cf_en = bool(cf_info.get("enabled", False)) if crossfeed_enabled is None else bool(crossfeed_enabled)
    cf_strength = clamp(
        safe_float(crossfeed_strength if crossfeed_strength is not None else cf_info.get("strength"), 0.28),
        0.0,
        0.45,
    )
    cf_cutoff = clamp(safe_float(cf_info.get("cutoff_hz"), CROSSFEED_CUTOFF_HZ), 250.0, min(1400.0, safe_fs * 0.35))
    cf_active = bool(cf_en and not routing["mono_mode"] and cf_strength > 0.01)
    if cf_active:
        cf_lpf_coeffs = design_biquad_lowpass(cf_cutoff, q=0.7071, fs=safe_fs)
        direct_gain = 1.0 / (1.0 + cf_strength)
        cross_gain = cf_strength / (1.0 + cf_strength)
    else:
        cf_lpf_coeffs = IDENTITY_BIQUAD
        direct_gain = 1.0
        cross_gain = 0.0

    biquads_tuple = tuple(biquads)
    return {
        "device_class": "headphone" if is_headphone else "speaker",
        "sample_rate_hz": safe_fs,
        "pre_gain_db": safe_float(dsp.get("pre_gain_db"), 0.0),
        "pre_gain_linear": safe_float(dsp.get("pre_gain_linear"), 1.0),
        "biquads": biquads,
        "biquads_tuple": biquads_tuple,
        "routing": routing,
        "crossfeed": {
            "enabled": cf_active,
            "strength": round(cf_strength, 3),
            "cutoff_hz": cf_cutoff,
            "direct_gain": round(direct_gain, 6),
            "cross_gain": round(cross_gain, 6),
            "lpf_coeffs": cf_lpf_coeffs,
        },
        "notch_filters": notches,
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


def _estimate_exact_peak_boost_db(
    biquad_coeffs: Sequence[tuple[float, float, float, float, float]],
    fs: float = DEFAULT_SAMPLE_RATE_HZ,
) -> float:
    """Evalúa |H(e^{j\omega})| complejo en 256 puntos (20 Hz - 20 kHz) y devuelve el pico máximo >= 0 dB."""
    active = [c for c in biquad_coeffs if c != IDENTITY_BIQUAD]
    if not active:
        return 0.0
    max_db = 0.0
    for f in _PREGAIN_FREQS_HZ:
        total_db = 0.0
        for coeffs in active:
            total_db += _eval_biquad_magnitude_db(f, fs, *coeffs)
        if total_db > max_db:
            max_db = total_db
    return max_db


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
    """Evalúa la respuesta de frecuencia exacta de toda la cadena Biquad (incl. Boundary y Notch)."""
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
    sample_rate = chain["sample_rate_hz"]
    for raw_f in freqs_hz:
        f = max(1.0, safe_float(raw_f, 20.0))
        db = 0.0
        for coeffs in active_biquads:
            db += _eval_biquad_magnitude_db(f, sample_rate, *coeffs)
        out.append(max(-80.0, db))
    return out


def estimate_perceived_loudness_db(
    dsp: dict[str, Any] | None,
    hpf_enabled: bool = True,
    bass_db: float = 0.0,
    treble_db: float = 0.0,
    fs: float = DEFAULT_SAMPLE_RATE_HZ,
) -> float:
    """
    Estima la sonoridad RMS perceptual (dB) de una configuración DSP respecto a señal plana 0 dB,
    ponderando la banda vocal/musical principal (60 Hz - 14 kHz) e incluyendo pre-ganancia y makeup.
    """
    if not isinstance(dsp, dict) or not dsp:
        return 0.0
    pre_db = safe_float(dsp.get("pre_gain_db"), 0.0)
    comp = dsp.get("compressor") or {}
    makeup_db = safe_float(comp.get("makeup_db"), 0.0) * 0.45 if comp.get("enabled") else 0.0

    resp_db = evaluate_combined_response_db(
        _PERCEPTUAL_FREQS_HZ,
        dsp=dsp,
        hpf_enabled=hpf_enabled,
        bass_db=bass_db,
        treble_db=treble_db,
        fs=fs,
    )
    energy_sum = 0.0
    for r_db, weight in zip(resp_db, _PERCEPTUAL_WEIGHTS):
        lin_sq = 10.0 ** (clamp(r_db, -48.0, 24.0) / 10.0)
        energy_sum += weight * lin_sq

    avg_energy = max(1e-6, energy_sum / _PERCEPTUAL_WEIGHT_SUM)
    eq_rms_db = 10.0 * math.log10(avg_energy)
    return round(clamp(pre_db + makeup_db + eq_rms_db, -24.0, 12.0), 2)


def compute_loudness_matched_trims(
    slots: dict[str, dict[str, Any] | None],
    fs: float = DEFAULT_SAMPLE_RATE_HZ,
) -> dict[str, float]:
    """
    Calcula atenuaciones seguras (<= 0.0 dB) por memoria (Slot A, Slot B, Original/Bypass)
    para igualar exactamente la sonoridad perceptual sin introducir clipping digital.
    """
    if not slots:
        return {}

    loudness_map: dict[str, float] = {}
    for slot_key, cfg in slots.items():
        if cfg is None or cfg.get("bypassed"):
            loudness_map[slot_key] = 0.0
            continue
        dsp = cfg.get("dsp") if "dsp" in cfg else cfg
        loudness_map[slot_key] = estimate_perceived_loudness_db(
            dsp if isinstance(dsp, dict) else None,
            hpf_enabled=bool(cfg.get("hpf_enabled", True)),
            bass_db=safe_float(cfg.get("bass_db"), 0.0),
            treble_db=safe_float(cfg.get("treble_db"), 0.0),
            fs=fs,
        )

    target_loudness = min(loudness_map.values())
    trims: dict[str, float] = {}
    for slot_key, l_db in loudness_map.items():
        trim_db = clamp(round(target_loudness - l_db, 2), -18.0, 0.0)
        if abs(trim_db) < 0.05:
            trim_db = 0.0
        trims[slot_key] = trim_db
    return trims


def compute_loudness_matched_linear(
    slots: dict[str, dict[str, Any] | None],
    fs: float = DEFAULT_SAMPLE_RATE_HZ,
) -> dict[str, float]:
    """Devuelve factores lineales (<= 1.0) para igualar volumen en el motor de audio."""
    trims = compute_loudness_matched_trims(slots, fs=fs)
    return {key: round(10.0 ** (db / 20.0), 6) for key, db in trims.items()}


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

    loudness_trims = compute_loudness_matched_trims(
        {"A": {"dsp": active_dsp}, "B": {"dsp": compare_dsp}, "bypass": None}
    )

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
        "loudness_matched_trims_db": loudness_trims,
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
