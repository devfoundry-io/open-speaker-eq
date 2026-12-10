#!/usr/bin/env python3
"""
validate_speakers.py
Validador automático acústico, estructural y legal para OpenSpeaker EQ v2.0.

Comprueba:
  1. Validación de esquema JSON y tipos (data/schema.json + campos v2 opcionales).
  2. Reglas de seguridad acústica (límites [-12, +6] dB, preamp <= -max_peak, HPF seguro).
  3. Auditoría legal de marcas registradas y menciones prohibidas según CONTRIBUTING.md.
  4. Sincronización exacta de copias en browser-extension/, android-app/ y web-pwa/ (si existe).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

try:
    import jsonschema  # type: ignore
except ImportError:
    jsonschema = None

ISO_BANDS_HZ = [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
VALID_CONFIDENCE = {"estimado", "medido_comunidad", "medido_verificado", "oficial"}
SPEAKER_CATEGORIES = {
    "compact_portable",
    "tower_subwoofer",
    "party_trolley",
    "soundbar",
    "bookshelf",
}
HEADPHONE_CATEGORIES = {
    "over_ear_closed",
    "on_ear_portable",
    "iem_wired",
    "tws_in_ear",
    "gaming_headset",
    "open_ear_bone",
}
VALID_CATEGORIES = SPEAKER_CATEGORIES | HEADPHONE_CATEGORIES
VALID_DEVICE_CLASSES = {"speaker", "headphone"}
VALID_PLACEMENTS = {"free", "wall", "corner", "outdoor"}
VALID_FITS = {"sealed", "loose", "fabric-open", "commute"}
ENCLOSURE_HPF_FACTOR = {
    "passive_radiator_compact": 1.00,
    "bass_reflex_plastic": 0.95,
    "bass_reflex_plastic_large": 0.90,
    "closed_back_plastic": 0.95,
    "in_ear_sealed": 0.95,
    "semi_in_ear": 0.95,
    "open_back_foam": 0.95,
    "open_ear_acoustic": 0.95,
}

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
RESTRICTED_TRADEMARK_RE = re.compile(
    r"\b(jbl|sony|bose|harman\s*kardon|marshall|beats|sonos|anker|soundcore|amazon|apple|samsung|"
    r"airpods|sennheiser|beyerdynamic|audio-technica|hyperx|razer|logitech|shure|kz|moondrop|truthear)\b",
    re.IGNORECASE,
)
JBL_RE = re.compile(r"\bjbl\b", re.IGNORECASE)
FORBIDDEN_PHONE_RE = re.compile(r"\b(redmi|xiaomi|hyperos)\b", re.IGNORECASE)
PMPO_WORD_RE = re.compile(r"\bpmpo\b", re.IGNORECASE)
QUALIFIER_RE = re.compile(r"\b(tipo|gen[eé]rica|gen[eé]rico|estilo)\b", re.IGNORECASE)
DRIVER_MM_RE = re.compile(r"(\d+(?:\.\d+)?)\s*mm\b", re.IGNORECASE)


def infer_device_class(speaker: dict[str, Any]) -> str:
    raw = str(speaker.get("deviceClass") or speaker.get("device_class") or "").strip().lower()
    if raw in ("headphone", "headphones"):
        return "headphone"
    if raw == "speaker":
        return "speaker"
    if speaker.get("category") in HEADPHONE_CATEGORIES:
        return "headphone"
    return "speaker"


def clamp(val: float, low: float, high: float) -> float:
    return min(high, max(low, val))


def round_half_db(val: float) -> float:
    return round(val * 2.0) / 2.0


def compute_dsp_metrics(speaker: dict[str, Any]) -> dict[str, Any]:
    """Replica el algoritmo DSP base para validar seguridad física en bocinas y audífonos."""
    specs = speaker.get("specs") or {}
    is_headphone = infer_device_class(speaker) == "headphone"
    if is_headphone:
        f_min = clamp(float(specs.get("freq_min_hz", speaker.get("hpf_hz", 22))), 18.0, 300.0)
        f_max = clamp(float(specs.get("freq_max_hz", 20000)), 8000.0, 40000.0)
        p_rms = clamp(float(specs.get("power_rms_watts", 0.05)), 0.01, 500.0)
        driver_type = specs.get("driver_type", "dynamic_headphone")
        enclosure_type = specs.get("enclosure_type", "closed_back_plastic")
        hpf_hz = max(18, round(f_min * 0.95))
    else:
        f_min = clamp(float(specs.get("freq_min_hz", speaker.get("hpf_hz", 100))), 30.0, 300.0)
        f_max = clamp(float(specs.get("freq_max_hz", 14000)), 8000.0, 24000.0)
        p_rms = clamp(float(specs.get("power_rms_watts", 6)), 1.0, 500.0)
        driver_type = specs.get("driver_type", "full_range")
        enclosure_type = specs.get("enclosure_type", "passive_radiator_compact")
        k_enc = ENCLOSURE_HPF_FACTOR.get(enclosure_type, 1.00)
        hpf_hz = round(f_min * k_enc)

    if isinstance(speaker.get("bands"), list) and len(speaker["bands"]) == len(ISO_BANDS_HZ):
        base_gains = [float(x) for x in speaker["bands"]]
    elif isinstance(speaker.get("base_eq_gains"), list) and len(speaker["base_eq_gains"]) == len(ISO_BANDS_HZ):
        base_gains = [float(x) for x in speaker["base_eq_gains"]]
    else:
        raw_base = [0.0] * len(ISO_BANDS_HZ)
        for i, freq in enumerate(ISO_BANDS_HZ):
            if freq < f_min:
                oct_below = math.log2(f_min / freq)
                raw_base[i] += clamp(-6.0 * oct_below, -12.0, 0.0)

        target_punch = 1.25 * f_min
        punch_idx = -1
        best_dist = float("inf")
        for i, freq in enumerate(ISO_BANDS_HZ):
            if freq >= f_min:
                dist = abs(freq - target_punch)
                if dist < best_dist:
                    best_dist = dist
                    punch_idx = i
        if punch_idx != -1:
            punch_db = clamp(1.5 + 0.08 * p_rms, 0.0, 3.0)
            if p_rms < 10.0:
                punch_db = min(punch_db, 2.0)
            raw_base[punch_idx] += punch_db

        idx250 = ISO_BANDS_HZ.index(250)
        idx500 = ISO_BANDS_HZ.index(500)
        if enclosure_type in ("passive_radiator_compact", "bass_reflex_plastic"):
            raw_base[idx250] -= 2.0
            raw_base[idx500] -= 1.0
        elif enclosure_type == "bass_reflex_plastic_large":
            raw_base[idx250] -= 1.5

        idx2k = ISO_BANDS_HZ.index(2000)
        idx4k = ISO_BANDS_HZ.index(4000)
        if driver_type == "full_range":
            raw_base[idx2k] -= 1.5
            raw_base[idx4k] -= 2.0
        elif driver_type == "2_way_woofer_tweeter":
            raw_base[idx2k] -= 1.0
            raw_base[idx4k] -= 2.5

        idx8k = ISO_BANDS_HZ.index(8000)
        idx16k = ISO_BANDS_HZ.index(16000)
        raw_base[idx8k] += 2.0 if f_max <= 15000 else 1.0
        raw_base[idx16k] += 1.0 if f_max >= 16000 else 0.0

        base_gains = [clamp(round_half_db(g), -12.0, 12.0) for g in raw_base]

    max_peak = max([0.0, *base_gains])
    computed_preamp = -round_half_db(max_peak + 1.0)
    preamp_db = (
        float(speaker["preamp_db"])
        if "preamp_db" in speaker and speaker["preamp_db"] is not None
        else computed_preamp
    )

    return {
        "hpf_hz": hpf_hz,
        "bands": base_gains,
        "max_peak_db": max_peak,
        "preamp_db": preamp_db,
    }


def extract_driver_diameters_mm(speaker: dict[str, Any]) -> list[float]:
    specs = speaker.get("specs") or {}
    diams: list[float] = []
    if isinstance(specs.get("driver_diameter_mm"), (int, float)):
        diams.append(float(specs["driver_diameter_mm"]))
    text_blob = " ".join(
        str(x or "")
        for x in (
            speaker.get("model_name"),
            speaker.get("data_source"),
            speaker.get("notes"),
        )
    )
    for match in DRIVER_MM_RE.finditer(text_blob):
        try:
            diams.append(float(match.group(1)))
        except ValueError:
            pass
    return diams


def validate_schema_fallback(data: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["La raíz de speakers.json debe ser un objeto JSON."]
    for key in ("schema_version", "license", "updated_at", "speakers"):
        if key not in data:
            errors.append(f"Falta campo obligatorio raíz: '{key}'")
    if data.get("license") != "CC-BY-4.0":
        errors.append("El campo 'license' debe ser exactamente 'CC-BY-4.0'.")
    speakers = data.get("speakers")
    if not isinstance(speakers, list) or len(speakers) == 0:
        errors.append("El campo 'speakers' debe ser un arreglo no vacío.")
    return errors


def _validate_v2_optional_fields(sid: Any, spk: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if "deviceClass" in spk and spk["deviceClass"] is not None:
        dcls = spk["deviceClass"]
        if not isinstance(dcls, str) or dcls not in VALID_DEVICE_CLASSES:
            errors.append(
                f"[{sid}] 'deviceClass' inválido: '{dcls}'. Permitidos: {sorted(VALID_DEVICE_CLASSES)}"
            )

    if "recommendedPlacement" in spk and spk["recommendedPlacement"] is not None:
        placement = spk["recommendedPlacement"]
        if not isinstance(placement, str) or placement not in VALID_PLACEMENTS:
            errors.append(
                f"[{sid}] 'recommendedPlacement' inválido: '{placement}'. Permitidos: {sorted(VALID_PLACEMENTS)}"
            )

    if "recommendedFit" in spk and spk["recommendedFit"] is not None:
        fit = spk["recommendedFit"]
        if not isinstance(fit, str) or fit not in VALID_FITS:
            errors.append(
                f"[{sid}] 'recommendedFit' inválido: '{fit}'. Permitidos: {sorted(VALID_FITS)}"
            )

    if "monoRecommended" in spk and spk["monoRecommended"] is not None:
        if not isinstance(spk["monoRecommended"], bool):
            errors.append(f"[{sid}] 'monoRecommended' debe ser booleano (true/false).")

    if "crossfeedDefault" in spk and spk["crossfeedDefault"] is not None:
        if not isinstance(spk["crossfeedDefault"], bool):
            errors.append(f"[{sid}] 'crossfeedDefault' debe ser booleano (true/false).")

    if "sibilanceGuardDefault" in spk and spk["sibilanceGuardDefault"] is not None:
        if not isinstance(spk["sibilanceGuardDefault"], bool):
            errors.append(f"[{sid}] 'sibilanceGuardDefault' debe ser booleano (true/false).")

    if "sibilanceGuardHz" in spk and spk["sibilanceGuardHz"] is not None:
        shz = spk["sibilanceGuardHz"]
        if isinstance(shz, bool) or not isinstance(shz, (int, float)) or not (4500.0 <= float(shz) <= 10000.0):
            errors.append(f"[{sid}] 'sibilanceGuardHz' fuera de rango [4500, 10000] Hz: {shz!r}")

    if "notchHintsHz" in spk and spk["notchHintsHz"] is not None:
        hints = spk["notchHintsHz"]
        if not isinstance(hints, list) or len(hints) > 6:
            errors.append(f"[{sid}] 'notchHintsHz' debe ser una lista de máximo 6 frecuencias.")
        else:
            seen_hints: set[float] = set()
            for val in hints:
                if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
                    errors.append(f"[{sid}] Valor inválido en 'notchHintsHz': {val!r}")
                    continue
                fval = float(val)
                if fval < 30.0 or fval > 16000.0:
                    errors.append(f"[{sid}] Frecuencia en 'notchHintsHz' fuera de [30, 16000] Hz: {fval}")
                if fval in seen_hints:
                    errors.append(f"[{sid}] Frecuencia duplicada en 'notchHintsHz': {fval}")
                seen_hints.add(fval)
    return errors


def validate_speaker_database(data: dict[str, Any], schema: dict[str, Any] | None = None) -> list[str]:
    errors: list[str] = []

    if schema is not None and jsonschema is not None:
        try:
            jsonschema.validate(instance=data, schema=schema)
        except jsonschema.ValidationError as exc:
            errors.append(f"ERROR DE ESQUEMA: {exc.message}")
    else:
        errors.extend(validate_schema_fallback(data))

    speakers = data.get("speakers")
    if not isinstance(speakers, list):
        return errors

    seen_ids: set[str] = set()

    for idx, spk in enumerate(speakers):
        if not isinstance(spk, dict):
            errors.append(f"Perfil #{idx} no es un objeto JSON válido.")
            continue

        sid = spk.get("id")
        model_name = spk.get("model_name") or spk.get("name")
        category = spk.get("category")
        confidence = spk.get("confidence_level") or spk.get("confidence")

        # 1. Campos obligatorios, slug único sin espacios y nivel de confianza
        if not isinstance(sid, str) or not sid or " " in sid or not SLUG_RE.match(sid):
            errors.append(f"ID inválido en perfil #{idx}: '{sid}' (debe ser slug minúsculas/guiones sin espacios).")
        elif sid in seen_ids:
            errors.append(f"ID duplicado encontrado: '{sid}'.")
        else:
            seen_ids.add(sid)

        if not isinstance(model_name, str) or len(model_name.strip()) < 3:
            errors.append(f"[{sid}] Falta 'model_name'/'name' válido.")

        if not isinstance(category, str) or category not in VALID_CATEGORIES:
            errors.append(f"[{sid}] Categoría inválida: '{category}'. Permitidas: {sorted(VALID_CATEGORIES)}")

        if confidence not in VALID_CONFIDENCE:
            errors.append(
                f"[{sid}] 'confidence_level' inválido: '{confidence}'. Permitidos: {sorted(VALID_CONFIDENCE)}"
            )

        errors.extend(_validate_v2_optional_fields(sid, spk))

        specs = spk.get("specs")
        if not isinstance(specs, dict) and "hpf_hz" not in spk:
            errors.append(f"[{sid}] Falta objeto 'specs' con 'freq_min_hz'.")
            continue

        if isinstance(specs, dict):
            f_min = specs.get("freq_min_hz")
            f_max = specs.get("freq_max_hz")
            if not isinstance(f_min, (int, float)) or not isinstance(f_max, (int, float)):
                errors.append(f"[{sid}] 'specs.freq_min_hz' y 'specs.freq_max_hz' deben ser numéricos.")
                continue
            if f_min >= f_max:
                errors.append(f"[{sid}] 'freq_min_hz' ({f_min}) debe ser menor que 'freq_max_hz' ({f_max}).")

        # 2. Reglas de seguridad acústica
        metrics = compute_dsp_metrics(spk)
        bands = metrics["bands"]
        hpf_hz = metrics["hpf_hz"]
        preamp_db = metrics["preamp_db"]
        max_peak = metrics["max_peak_db"]

        for b_idx, gain_db in enumerate(bands):
            if gain_db > 6.0 or gain_db < -12.0:
                errors.append(
                    f"[{sid}] Banda {ISO_BANDS_HZ[b_idx]} Hz fuera de rango seguro ({gain_db:+.1f} dB; permitido [-12.0, +6.0] dB)."
                )

        if preamp_db > -max_peak + 1e-6:
            errors.append(
                f"[{sid}] Pre-ganancia insegura ({preamp_db:.1f} dB): debe ser <= -{max_peak:.1f} dB para evitar clipping digital."
            )

        is_headphone = infer_device_class(spk) == "headphone"
        diams_mm = extract_driver_diameters_mm(spk)
        has_small_driver = any(d < 60.0 for d in diams_mm)

        if is_headphone:
            if category == "open_ear_bone" and hpf_hz < 55:
                errors.append(
                    f"[{sid}] HPF ({hpf_hz} Hz) demasiado bajo para conducción ósea/open-ear (mínimo seguro: 55 Hz)."
                )
            elif hpf_hz < 18:
                errors.append(f"[{sid}] HPF ({hpf_hz} Hz) fuera de rango audible seguro para audífonos (mínimo: 18 Hz).")
        else:
            if category in ("tower_subwoofer", "party_trolley"):
                if hpf_hz < 40:
                    errors.append(f"[{sid}] HPF ({hpf_hz} Hz) demasiado bajo para torre/trolley (mínimo seguro: 40 Hz).")
            elif category in ("soundbar", "bookshelf"):
                if hpf_hz < 45:
                    errors.append(f"[{sid}] HPF ({hpf_hz} Hz) demasiado bajo para barra/monitor (mínimo seguro: 45 Hz).")
            elif category == "compact_portable" or has_small_driver:
                if hpf_hz < 75:
                    errors.append(
                        f"[{sid}] HPF ({hpf_hz} Hz) inseguro para bocina compacta o driver < 60 mm (mínimo seguro: 75 Hz)."
                    )

        # 3. Auditoría de marcas registradas y menciones prohibidas
        is_generic = bool(spk.get("is_generic_category_profile", False))
        brand_str = str(spk.get("brand", ""))
        is_clone_or_generic = is_generic or ("genérica" in brand_str.lower()) or ("oem" in brand_str.lower())
        fields_to_check = [
            str(model_name or ""),
            brand_str,
            *[str(a) for a in (spk.get("model_aliases") or [])],
            *[str(k) for k in (spk.get("bluetooth_keywords") or [])],
        ]
        all_text_fields = [*fields_to_check, str(spk.get("data_source") or ""), str(spk.get("notes") or "")]

        for text_entry in all_text_fields:
            if FORBIDDEN_PHONE_RE.search(text_entry):
                errors.append(f"[{sid}] Referencia prohibida a marca/sistema de teléfono en perfil: '{text_entry}'.")
            if is_headphone and PMPO_WORD_RE.search(text_entry):
                errors.append(f"[{sid}] Prohibido mencionar PMPO en perfiles de audífonos: '{text_entry}'.")

        if is_headphone and spk.get("claimed_pmpo_label") is not None:
            errors.append(f"[{sid}] En audífonos 'claimed_pmpo_label' debe ser null.")

        if is_clone_or_generic:
            for field_text in fields_to_check:
                if JBL_RE.search(field_text):
                    errors.append(
                        f"[{sid}] ERROR LEGAL (CONTRIBUTING.md): Prohibido usar la marca registrada 'JBL' en clones o perfiles genéricos ('{field_text}'). Usa descripción física sin marcas."
                    )
                elif RESTRICTED_TRADEMARK_RE.search(field_text) and (is_headphone or not QUALIFIER_RE.search(field_text)):
                    errors.append(
                        f"[{sid}] ERROR LEGAL (CONTRIBUTING.md): Referencia a marca registrada en perfil genérico: '{field_text}'. Usa descripción física 100 % libre de marcas."
                    )

    return errors


def check_sync_copies(repo_root: Path, primary_path: Path, primary_data: Any) -> list[str]:
    """Verifica que las copias en extension, android y web-pwa (si existe) estén sincronizadas."""
    errors: list[str] = []
    copy_candidates = [
        (repo_root / "browser-extension/data/speakers.json", True),
        (repo_root / "android-app/app/src/main/assets/speakers.json", True),
        (repo_root / "web-pwa/data/speakers.json", False),
    ]

    for copy_path, required in copy_candidates:
        if not copy_path.exists():
            if required:
                errors.append(f"SINCRONIZACIÓN: Falta copia obligatoria en {copy_path.relative_to(repo_root)}")
            continue
        try:
            copy_data = json.loads(copy_path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"SINCRONIZACIÓN: JSON inválido en {copy_path.relative_to(repo_root)}: {exc}")
            continue

        if copy_data != primary_data:
            errors.append(
                f"SINCRONIZACIÓN: {copy_path.relative_to(repo_root)} está desactualizado respecto a {primary_path.relative_to(repo_root)}."
            )

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validador acústico y estructural de OpenSpeaker EQ")
    parser.add_argument("--root", default=".", help="Ruta raíz del repositorio")
    parser.add_argument("--speakers", default="data/speakers.json", help="Ruta relativa a speakers.json")
    parser.add_argument("--schema", default="data/schema.json", help="Ruta relativa a schema.json")
    parser.add_argument("--skip-sync", action="store_true", help="Omitir verificación de copias sincronizadas")
    args = parser.parse_args(argv)

    repo_root = Path(args.root).resolve()
    speakers_path = (repo_root / args.speakers).resolve()
    schema_path = (repo_root / args.schema).resolve()

    if not speakers_path.exists():
        print(f"ERROR: No existe {speakers_path}", file=sys.stderr)
        return 1

    try:
        speakers_data = json.loads(speakers_path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"ERROR JSON en {speakers_path}: {exc}", file=sys.stderr)
        return 1

    schema_data = None
    if schema_path.exists():
        try:
            schema_data = json.loads(schema_path.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"ERROR JSON en {schema_path}: {exc}", file=sys.stderr)
            return 1

    all_errors = validate_speaker_database(speakers_data, schema_data)

    presets_path = repo_root / "data/presets.json"
    if presets_path.exists():
        try:
            presets_data = json.loads(presets_path.read_text(encoding="utf-8"))
            preset_ids = {p.get("id") for p in presets_data.get("presets", [])}
            if "night-dialogue" not in preset_ids:
                all_errors.append("data/presets.json debe incluir el preset transversal 'night-dialogue'.")
        except Exception as exc:
            all_errors.append(f"ERROR JSON en data/presets.json: {exc}")

    if not args.skip_sync:
        all_errors.extend(check_sync_copies(repo_root, speakers_path, speakers_data))

    if all_errors:
        print("FALLO DE VALIDACIÓN OPEN SPEAKER EQ:", file=sys.stderr)
        for err in all_errors:
            print(f" - {err}", file=sys.stderr)
        return 1

    count = len(speakers_data.get("speakers", []))
    engine = "jsonschema + reglas acústicas v2" if jsonschema is not None else "stdlib + reglas acústicas v2"
    print(f"OK ({engine}): {count} perfiles validados, seguros y sincronizados.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
