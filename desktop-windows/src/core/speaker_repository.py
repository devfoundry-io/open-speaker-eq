"""
Repositorio de perfiles de bocinas, configuración persistente y respaldos JSON.

Carga data/speakers.json (tanto en modo PyInstaller congelado como en ejecución directa),
sanitiza campos nulos o faltantes para evitar fallos en tiempo de ejecución y guarda la
configuración local en %APPDATA%\\OpenSpeakerEQ\\settings.json mediante escritura atómica.
"""

from __future__ import annotations

import copy
import json
import os
import sys
import unicodedata
from pathlib import Path
from typing import Any

from core.eq_calculator import ISO_BANDS_HZ, clamp, safe_float, to_slug

EMBEDDED_SPEAKERS: list[dict[str, Any]] = [
    {
        "id": "cat-compact-passive-radiator",
        "model_name": "Bocina portátil compacta con radiadores pasivos (ej. tipo Charge 3 genérica)",
        "brand": "Genérica (Categoría Base)",
        "category": "compact_portable",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación acústica comunitaria para gabinetes portátiles compactos de plástico con radiadores pasivos laterales (sin ficha oficial verificada).",
        "claimed_pmpo_label": "Etiquetas comerciales comunes: 20W–50W (a menudo copian fichas ajenas)",
        "model_aliases": [
            "Bocina tipo Charge 3 (genérica)",
            "Clon tipo Charge 3+",
            "Clon tipo Charge 3 Mini",
            "Bocina cilíndrica Bluetooth con radiadores laterales",
        ],
        "specs": {
            "freq_min_hz": 100,
            "freq_max_hz": 14000,
            "impedance_ohms": 4,
            "power_rms_watts": 6,
            "power_peak_watts": 10,
            "sensitivity_db": None,
            "driver_type": "full_range",
            "enclosure_type": "passive_radiator_compact",
        },
        "connections": ["bluetooth", "aux", "usb", "microsd"],
        "notes": "Las cajas falsas o réplicas suelen copiar especificaciones originales (65 Hz–20 kHz, 2x50 mm, 20 W RMS) sin cumplirlas físicamente. Este perfil protege los conos pequeños cortando subgraves bajo 100 Hz y suavizando resonancias plásticas en 250 Hz y estridencia en 2–4 kHz.",
    },
    {
        "id": "cat-tower-subwoofer",
        "model_name": "Torre de sonido económica con subwoofer (genérica)",
        "brand": "Genérica (Categoría Base)",
        "category": "tower_subwoofer",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación acústica comunitaria para torres multimedia económicas de gabinete plástico Bass-Reflex vendidas en El Salvador y Latinoamérica.",
        "claimed_pmpo_label": "Etiquetas comerciales comunes: 1500W–5000W PMPO (marketing, ignorado en DSP)",
        "model_aliases": [
            "Torre Bluetooth con luces LED y radio FM",
            "Torre estilo Kimiso KMS (sin ficha verificada)",
            "Torre estilo GTS con subwoofer (sin ficha verificada)",
            "Torre Single Electronics / Multimedia Speaker System",
        ],
        "specs": {
            "freq_min_hz": 65,
            "freq_max_hz": 16000,
            "impedance_ohms": 4,
            "power_rms_watts": 20,
            "power_peak_watts": 35,
            "sensitivity_db": None,
            "driver_type": "2_way_woofer_tweeter",
            "enclosure_type": "bass_reflex_plastic",
        },
        "connections": ["bluetooth", "aux", "usb", "microsd", "fm", "mic_in"],
        "notes": "Las cifras PMPO impresas en cajas locales son publicidad y no representan potencia real. Se estima un amplificador Clase D de ~20 W RMS totales con tendencia a resonar en 250 Hz y presentar agudos duros alrededor de 4 kHz.",
    },
    {
        "id": "cat-party-trolley",
        "model_name": "Bocina portátil grande tipo trolley de fiesta (genérica)",
        "brand": "Genérica (Categoría Base)",
        "category": "party_trolley",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación acústica comunitaria para cabinas portátiles grandes con ruedas y batería interna de 8 a 12 pulgadas (sin ficha técnica verificada).",
        "claimed_pmpo_label": "Etiquetas comerciales comunes: 3000W–10000W PMPO (marketing, ignorado en DSP)",
        "model_aliases": [
            "Bocina tipo trolley con ruedas y asa",
            "Bocina grande estilo Hopestar fiesta (sin ficha verificada)",
            "Karaoke Speaker / Wireless Party Speaker",
        ],
        "specs": {
            "freq_min_hz": 55,
            "freq_max_hz": 16500,
            "impedance_ohms": 4,
            "power_rms_watts": 35,
            "power_peak_watts": 60,
            "sensitivity_db": None,
            "driver_type": "2_way_woofer_tweeter",
            "enclosure_type": "bass_reflex_plastic_large",
        },
        "connections": ["bluetooth", "aux", "usb", "mic_in"],
        "notes": "Diseñada para alto volumen en exteriores, pero con gabinete plástico grande que suele presentar pico medio-grave en 250 Hz y tweeter piezoeléctrico o de compresión agresivo en 4 kHz.",
    },
    {
        "id": "amazon-echo-show-5-2021",
        "model_name": "Amazon Echo Show 5 (2.ª gen, 2021)",
        "brand": "Amazon",
        "category": "compact_portable",
        "is_generic_category_profile": False,
        "confidence_level": "estimado",
        "data_source": "Estimación física acústica para transductor único de 1.65 pulgadas (42 mm) orientado hacia atrás/abajo en gabinete compacto de escritorio (sin cámara anecoica).",
        "claimed_pmpo_label": None,
        "model_aliases": [
            "Alexa",
            "Echo Show 5",
            "Echo Show 5 2021",
            "Echo Show 2da gen",
            "Amazon Alexa 5",
        ],
        "specs": {
            "freq_min_hz": 100,
            "freq_max_hz": 15000,
            "impedance_ohms": 4,
            "power_rms_watts": 4,
            "power_peak_watts": 8,
            "sensitivity_db": None,
            "driver_type": "full_range",
            "enclosure_type": "passive_radiator_compact",
        },
        "connections": ["bluetooth"],
        "channel_mode": "mono",
        "bluetooth_keywords": ["Echo Show", "Echo Show 5"],
        "base_eq_gains": [-5.0, -3.5, 1.5, -2.5, -1.0, -0.5, 0.0, 1.0, 2.0, 2.5],
        "notes": "Curva base calculada por física acústica del driver de 42 mm y orientación trasera/inferior (sin cámara anecoica), lista para ajuste fino. Dispositivo MONO: mantén el Expansor Estéreo en neutro (100%) para evitar cancelación de fase. El HPF estricto en 100 Hz protege el cono y evita vibración del chasis.",
    },
    {
        "id": "generic-hm-805",
        "model_name": "Bocina portátil HM 805 (genérica)",
        "brand": "Genérica / OEM",
        "category": "compact_portable",
        "is_generic_category_profile": True,
        "confidence_level": "estimado",
        "data_source": "Estimación física acústica para bocina compacta OEM sin curva anecoica publicada y con posibles variaciones de driver entre lotes.",
        "claimed_pmpo_label": "Cifras PMPO de caja ignoradas en DSP (solo estimación física conservadora)",
        "model_aliases": [
            "HM 805",
            "HM-805",
            "HM805",
            "Bocina HM 805",
            "Parlante HM805",
        ],
        "specs": {
            "freq_min_hz": 90,
            "freq_max_hz": 15000,
            "impedance_ohms": 4,
            "power_rms_watts": 5,
            "power_peak_watts": 8,
            "sensitivity_db": None,
            "driver_type": "full_range",
            "enclosure_type": "passive_radiator_compact",
        },
        "connections": ["bluetooth", "aux", "usb", "microsd"],
        "channel_mode": "stereo",
        "bluetooth_keywords": ["HM 805", "HM-805", "HM805"],
        "base_eq_gains": [-3.0, -1.5, 1.5, -2.0, 0.0, 0.0, -1.5, -1.0, 1.5, 2.0],
        "notes": "Curva base estimada por tamaño de gabinete plástico portátil (sin potencia RMS certificada ni medición anecoica). Al existir variaciones de fabricación en el modelo HM 805, se recomienda afinar las bandas de 125 Hz y 2 kHz usando el botón A/B o el calibrador de micrófono.",
    },
]


def _normalize_search_text(text: str) -> str:
    raw = str(text or "").strip().lower()
    norm = unicodedata.normalize("NFD", raw)
    return "".join(ch for ch in norm if unicodedata.category(ch) != "Mn")


def get_app_data_dir() -> Path:
    """Devuelve %APPDATA%\\OpenSpeakerEQ en Windows o ~/.config/OpenSpeakerEQ en otros SO."""
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else (Path.home() / "AppData" / "Roaming")
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        base = Path(xdg) if xdg else (Path.home() / ".config")
    target = base / "OpenSpeakerEQ"
    target.mkdir(parents=True, exist_ok=True)
    return target


def resolve_resource_path(relative_path: str) -> Path | None:
    """Resuelve rutas tanto en modo PyInstaller (_MEIPASS) como en código fuente."""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / relative_path)
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / relative_path)
        candidates.append(exe_dir / "_internal" / relative_path)

    src_dir = Path(__file__).resolve().parents[1]  # desktop-windows/src
    desktop_dir = src_dir.parent                     # desktop-windows
    repo_root = desktop_dir.parent                   # open-speaker-eq
    candidates.extend([
        desktop_dir / relative_path,
        repo_root / relative_path,
    ])

    for path in candidates:
        if path.exists():
            return path
    return None


def sanitize_speaker(raw: Any) -> dict[str, Any] | None:
    """Valida y normaliza un perfil de bocina tolerando claves faltantes o nulas."""
    if not isinstance(raw, dict):
        return None

    model_name = str(raw.get("model_name") or raw.get("name") or "").strip()
    if len(model_name) < 2:
        return None

    sid = str(raw.get("id") or "").strip() or to_slug(model_name)
    raw_specs = raw.get("specs") if isinstance(raw.get("specs"), dict) else {}

    f_min = clamp(safe_float(raw_specs.get("freq_min_hz"), 100.0), 30.0, 300.0)
    f_max = clamp(safe_float(raw_specs.get("freq_max_hz"), 14000.0), 8000.0, 24000.0)
    if f_min >= f_max:
        f_max = max(8000.0, f_min + 1000.0)

    p_rms = clamp(safe_float(raw_specs.get("power_rms_watts"), 6.0), 1.0, 500.0)
    impedance = clamp(safe_float(raw_specs.get("impedance_ohms"), 4.0), 2.0, 16.0)

    driver_type = str(raw_specs.get("driver_type") or "full_range")
    if driver_type not in ("full_range", "2_way_woofer_tweeter"):
        driver_type = "full_range"

    enclosure_type = str(raw_specs.get("enclosure_type") or "passive_radiator_compact")
    if enclosure_type not in (
        "passive_radiator_compact",
        "bass_reflex_plastic",
        "bass_reflex_plastic_large",
    ):
        enclosure_type = "passive_radiator_compact"

    sanitized: dict[str, Any] = {
        "id": sid,
        "model_name": model_name,
        "brand": str(raw.get("brand") or "Genérica"),
        "category": str(raw.get("category") or "compact_portable"),
        "is_generic_category_profile": bool(raw.get("is_generic_category_profile", True)),
        "confidence_level": str(raw.get("confidence_level") or "estimado"),
        "data_source": str(
            raw.get("data_source")
            or "Estimación física acústica en OpenSpeaker EQ (sin ficha oficial verificada)."
        ),
        "claimed_pmpo_label": raw.get("claimed_pmpo_label"),
        "model_aliases": [
            str(a) for a in (raw.get("model_aliases") or []) if isinstance(a, str) and a.strip()
        ],
        "bluetooth_keywords": [
            str(k) for k in (raw.get("bluetooth_keywords") or []) if isinstance(k, str) and k.strip()
        ],
        "specs": {
            "freq_min_hz": f_min,
            "freq_max_hz": f_max,
            "impedance_ohms": impedance,
            "power_rms_watts": p_rms,
            "power_peak_watts": raw_specs.get("power_peak_watts"),
            "sensitivity_db": raw_specs.get("sensitivity_db"),
            "driver_type": driver_type,
            "enclosure_type": enclosure_type,
        },
        "connections": [
            str(c) for c in (raw.get("connections") or ["bluetooth"]) if isinstance(c, str)
        ]
        or ["bluetooth"],
        "channel_mode": raw.get("channel_mode"),
        "notes": str(raw.get("notes") or ""),
    }

    raw_base_eq = raw.get("base_eq_gains")
    if isinstance(raw_base_eq, list) and len(raw_base_eq) == len(ISO_BANDS_HZ):
        sanitized["base_eq_gains"] = [
            clamp(safe_float(x, 0.0), -5.0, 4.5) for x in raw_base_eq
        ]

    return sanitized


def default_settings() -> dict[str, Any]:
    return {
        "speaker_id": "cat-compact-passive-radiator",
        "compare_speaker_id": "",
        "preset_id": "flat_target",
        "user_offsets_db": [0.0] * 10,
        "bass_boost_pct": 0,
        "vocal_clarity_pct": 0,
        "safe_loudness_pct": 0,
        "bass_db": 0.0,
        "treble_db": 0.0,
        "hpf_enabled": True,
        "limiter_enabled": True,
        "bypassed": False,
        "minimize_to_tray": True,
        "audio_mode": "smart_global",
        "output_device_name": "",
        "input_device_name": "",
        "saved_profiles": [],
        "custom_speakers": [],
    }


class SpeakerRepository:
    """Administra catálogo de bocinas, búsqueda, perfiles personalizados y configuración."""

    def __init__(self, app_dir: Path | None = None, speakers_path: Path | None = None) -> None:
        self.app_dir = app_dir or get_app_data_dir()
        self.app_dir.mkdir(parents=True, exist_ok=True)
        self.settings_path = self.app_dir / "settings.json"
        self.custom_speakers_path = speakers_path
        self.catalog_speakers: list[dict[str, Any]] = self._load_catalog()

    def _load_catalog(self) -> list[dict[str, Any]]:
        path = self.custom_speakers_path or resolve_resource_path("data/speakers.json")
        if path and path.is_file():
            try:
                raw = json.loads(path.read_text(encoding="utf-8-sig"))
                items = raw.get("speakers") if isinstance(raw, dict) else None
                if isinstance(items, list):
                    valid = [s for s in (sanitize_speaker(item) for item in items) if s is not None]
                    if valid:
                        return valid
            except Exception:
                pass
        return copy.deepcopy(EMBEDDED_SPEAKERS)

    def get_all_speakers(self, custom_speakers: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        merged: list[dict[str, Any]] = []
        seen: set[str] = set()
        for source in (custom_speakers or [], self.catalog_speakers):
            for spk in source:
                sanitized = sanitize_speaker(spk)
                if sanitized and sanitized["id"] not in seen:
                    seen.add(sanitized["id"])
                    merged.append(sanitized)
        return merged or copy.deepcopy(EMBEDDED_SPEAKERS)

    def find_speaker_by_id(
        self,
        speaker_id: str,
        custom_speakers: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        all_speakers = self.get_all_speakers(custom_speakers)
        for spk in all_speakers:
            if spk["id"] == speaker_id:
                return spk
        return all_speakers[0]

    def search_speakers(
        self,
        query: str,
        custom_speakers: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        all_speakers = self.get_all_speakers(custom_speakers)
        clean_q = _normalize_search_text(query)
        if not clean_q:
            return all_speakers

        matched: list[dict[str, Any]] = []
        for spk in all_speakers:
            haystack_parts = [
                spk.get("model_name", ""),
                spk.get("brand", ""),
                spk.get("category", ""),
                spk.get("claimed_pmpo_label") or "",
                *(spk.get("model_aliases") or []),
                *(spk.get("bluetooth_keywords") or []),
            ]
            haystack = _normalize_search_text(" ".join(str(x) for x in haystack_parts))
            if clean_q in haystack:
                matched.append(spk)
        return matched

    @staticmethod
    def _sanitize_settings(raw: dict[str, Any]) -> dict[str, Any]:
        base = default_settings()
        merged = {**base, **raw}

        raw_offsets = merged.get("user_offsets_db")
        if isinstance(raw_offsets, list) and len(raw_offsets) == 10:
            merged["user_offsets_db"] = [
                clamp(safe_float(v, 0.0), -12.0, 12.0) for v in raw_offsets
            ]
        else:
            merged["user_offsets_db"] = [0.0] * 10

        merged["bass_boost_pct"] = int(clamp(safe_float(merged.get("bass_boost_pct"), 0.0), 0.0, 100.0))
        merged["vocal_clarity_pct"] = int(clamp(safe_float(merged.get("vocal_clarity_pct"), 0.0), 0.0, 100.0))
        merged["safe_loudness_pct"] = int(clamp(safe_float(merged.get("safe_loudness_pct"), 0.0), 0.0, 100.0))
        merged["bass_db"] = clamp(safe_float(merged.get("bass_db"), 0.0), -6.0, 6.0)
        merged["treble_db"] = clamp(safe_float(merged.get("treble_db"), 0.0), -6.0, 6.0)
        merged["hpf_enabled"] = bool(merged.get("hpf_enabled", True))
        merged["limiter_enabled"] = bool(merged.get("limiter_enabled", True))
        merged["bypassed"] = bool(merged.get("bypassed", False))
        merged["minimize_to_tray"] = bool(merged.get("minimize_to_tray", True))

        raw_mode = str(merged.get("audio_mode") or "smart_global").strip()
        merged["audio_mode"] = "device_bridge" if raw_mode == "device_bridge" else "smart_global"
        merged["output_device_name"] = str(merged.get("output_device_name") or "").strip()
        merged["input_device_name"] = str(merged.get("input_device_name") or "").strip()

        if not isinstance(merged.get("saved_profiles"), list):
            merged["saved_profiles"] = []
        if not isinstance(merged.get("custom_speakers"), list):
            merged["custom_speakers"] = []
        return merged

    def load_settings(self) -> dict[str, Any]:
        if not self.settings_path.is_file():
            return default_settings()
        try:
            raw = json.loads(self.settings_path.read_text(encoding="utf-8-sig"))
        except Exception:
            return default_settings()
        if not isinstance(raw, dict):
            return default_settings()
        return self._sanitize_settings(raw)

    def save_settings(self, settings: dict[str, Any]) -> None:
        payload = json.dumps(settings, ensure_ascii=False, indent=2)
        tmp_path = self.settings_path.with_suffix(".tmp")
        tmp_path.write_text(payload, encoding="utf-8", newline="\n")
        os.replace(tmp_path, self.settings_path)

    def export_backup_json(self, target_path: Path, settings: dict[str, Any]) -> None:
        backup = {
            "app": "OpenSpeaker EQ Desktop",
            "schema_version": "1.0.0",
            "settings": settings,
        }
        payload = json.dumps(backup, ensure_ascii=False, indent=2)
        tmp_path = target_path.with_suffix(".tmp")
        tmp_path.write_text(payload, encoding="utf-8", newline="\n")
        os.replace(tmp_path, target_path)

    def import_backup_json(self, source_path: Path) -> dict[str, Any]:
        raw = json.loads(source_path.read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict):
            raise ValueError("El archivo de respaldo no contiene un objeto JSON válido.")
        candidate = raw.get("settings") if isinstance(raw.get("settings"), dict) else raw
        if not isinstance(candidate, dict):
            raise ValueError("El archivo de respaldo no contiene configuraciones válidas.")
        merged = self._sanitize_settings(candidate)
        self.save_settings(merged)
        return merged
