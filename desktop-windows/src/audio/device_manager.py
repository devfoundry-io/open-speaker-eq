"""
Enumeración estricta de dispositivos WASAPI (Loopback, Entrada y Salida Física) con
PyAudioWPatch, registro rotativo en %APPDATA%\\OpenSpeakerEQ\\audio_engine.log,
manejo seguro de COM para hilos de trabajo, almacén de perfiles por dispositivo y
registro de inicio automático en Windows.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import subprocess
import sys
import threading
import traceback
from typing import Any
import webbrowser

from core.speaker_repository import get_app_data_dir

if sys.platform == "win32":
    import winreg
else:
    winreg = None  # type: ignore[assignment]

AUTOSTART_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_VALUE_NAME = "OpenSpeakerEQ"
MAX_LOG_SIZE_BYTES = 262144  # 256 KB por archivo, 3 respaldos

_LOGGER_LOCK = threading.Lock()
_AUDIO_LOGGER: logging.Logger | None = None

# Candado reentrante global único para serializar TODA llamada a PortAudio / PyAudioWPatch
PORTAUDIO_LOCK = threading.RLock()

_ACTIVE_STREAM_LOCK = threading.Lock()
_ACTIVE_PORTAUDIO_STREAMS: int = 0

_DEVICE_CACHE_LOCK = threading.Lock()
_CACHED_OUTPUTS: list["AudioDeviceInfo"] = []
_CACHED_LOOPBACKS: list["AudioDeviceInfo"] = []
_CACHED_INPUTS: list["AudioDeviceInfo"] = []
_DEVICE_CACHE_POPULATED: bool = False


def mark_portaudio_stream_active() -> None:
    """Marca que existe al menos un stream o prueba activa usando PortAudio."""
    global _ACTIVE_PORTAUDIO_STREAMS
    with _ACTIVE_STREAM_LOCK:
        _ACTIVE_PORTAUDIO_STREAMS += 1


def mark_portaudio_stream_inactive() -> None:
    """Decrementa de forma segura el contador de streams activos de PortAudio."""
    global _ACTIVE_PORTAUDIO_STREAMS
    with _ACTIVE_STREAM_LOCK:
        _ACTIVE_PORTAUDIO_STREAMS = max(0, _ACTIVE_PORTAUDIO_STREAMS - 1)


def is_portaudio_stream_active() -> bool:
    """Indica si el motor o alguna prueba directa mantiene PortAudio activo."""
    with _ACTIVE_STREAM_LOCK:
        return _ACTIVE_PORTAUDIO_STREAMS > 0


@contextlib.contextmanager
def portaudio_stream_scope():
    """Delimita el ciclo de vida de una sesión PyAudio/stream activa."""
    mark_portaudio_stream_active()
    try:
        yield
    finally:
        mark_portaudio_stream_inactive()


def get_audio_engine_log_path() -> Path:
    """Devuelve la ruta de %APPDATA%\\OpenSpeakerEQ\\audio_engine.log garantizando el directorio."""
    app_dir = get_app_data_dir()
    os.makedirs(app_dir, exist_ok=True)
    return app_dir / "audio_engine.log"


def configure_audio_logger() -> logging.Logger:
    """Inicializa y devuelve el logger rotativo dedicado para el subsistema de audio."""
    global _AUDIO_LOGGER
    with _LOGGER_LOCK:
        if _AUDIO_LOGGER is not None:
            return _AUDIO_LOGGER

        logger = logging.getLogger("OpenSpeakerEQ.AudioEngine")
        logger.setLevel(logging.DEBUG)
        logger.propagate = False

        if not logger.handlers:
            try:
                log_path = get_audio_engine_log_path()
                os.makedirs(log_path.parent, exist_ok=True)
                handler = RotatingFileHandler(
                    str(log_path),
                    maxBytes=MAX_LOG_SIZE_BYTES,
                    backupCount=3,
                    encoding="utf-8",
                )
                formatter = logging.Formatter(
                    "[%(asctime)s] [%(levelname)s] %(message)s",
                    datefmt="%Y-%m-%d %H:%M:%S",
                )
                handler.setFormatter(formatter)
                logger.addHandler(handler)
            except OSError as exc:
                stream_handler = logging.StreamHandler(sys.stderr)
                stream_handler.setFormatter(
                    logging.Formatter("[%(asctime)s] [%(levelname)s] %(message)s")
                )
                logger.addHandler(stream_handler)
                logger.error("No se pudo abrir audio_engine.log (%s); usando stderr.", exc)

        _AUDIO_LOGGER = logger
        return logger


def log_audio(message: str, level: str = "INFO", exc_info: bool = False) -> None:
    """Registra eventos de audio en audio_engine.log sin ocultar excepciones."""
    logger = configure_audio_logger()
    lvl_name = str(level or "INFO").upper()
    lvl_map = {
        "DEBUG": logging.DEBUG,
        "INFO": logging.INFO,
        "WARN": logging.WARNING,
        "WARNING": logging.WARNING,
        "ERROR": logging.ERROR,
        "CRITICAL": logging.CRITICAL,
    }
    numeric_level = lvl_map.get(lvl_name, logging.INFO)
    try:
        logger.log(numeric_level, "%s", message, exc_info=exc_info)
    except (OSError, ValueError) as exc:
        if sys.stderr is not None:
            try:
                sys.stderr.write(f"[OpenSpeakerEQ][{lvl_name}] {message} (error de log: {exc})\n")
            except OSError:
                pass


PYAUDIO_IMPORT_ERROR_DETAIL: str = ""
PYAUDIO_IMPORT_TRACEBACK: str = ""
COMTYPES_IMPORT_ERROR_DETAIL: str = ""
COMTYPES_IMPORT_TRACEBACK: str = ""

try:
    import pyaudiowpatch as pyaudio  # type: ignore[import-not-found]
except Exception as exc:  # pragma: no cover - entorno sin PyAudioWPatch o DLL faltante
    pyaudio = None  # type: ignore[assignment]
    PYAUDIO_IMPORT_ERROR_DETAIL = f"{type(exc).__name__}: {exc}"
    PYAUDIO_IMPORT_TRACEBACK = traceback.format_exc()
    configure_audio_logger().exception(
        "Fallo importando pyaudiowpatch (%s)", PYAUDIO_IMPORT_ERROR_DETAIL
    )

try:
    import comtypes  # type: ignore[import-not-found]
except Exception as exc:  # pragma: no cover
    comtypes = None  # type: ignore[assignment]
    COMTYPES_IMPORT_ERROR_DETAIL = f"{type(exc).__name__}: {exc}"
    COMTYPES_IMPORT_TRACEBACK = traceback.format_exc()
    configure_audio_logger().exception(
        "Fallo importando comtypes (%s)", COMTYPES_IMPORT_ERROR_DETAIL
    )

_import_parts = [
    p
    for p in (
        f"pyaudiowpatch -> {PYAUDIO_IMPORT_ERROR_DETAIL}" if PYAUDIO_IMPORT_ERROR_DETAIL else "",
        f"comtypes -> {COMTYPES_IMPORT_ERROR_DETAIL}" if COMTYPES_IMPORT_ERROR_DETAIL else "",
    )
    if p
]
IMPORT_ERROR_DETAIL: str = " | ".join(_import_parts)


def get_backend_import_error_detail() -> str:
    """Devuelve el detalle exacto de fallo de importación de PyAudioWPatch/comtypes."""
    return IMPORT_ERROR_DETAIL


@contextlib.contextmanager
def com_thread_scope():
    """Garantiza CoInitialize() en hilos de trabajo en Windows y CoUninitialize() solo si tuvo éxito."""
    did_init = False
    if comtypes is not None and sys.platform == "win32":
        try:
            comtypes.CoInitialize()
            did_init = True
        except OSError as exc:
            win_err = getattr(exc, "winerror", None)
            hr_err = getattr(exc, "hresult", None)
            # RPC_E_CHANGED_MODE (-2147417850 / 0x80010106): hilo ya inicializado en MTA
            if win_err not in (-2147417850, 0x80010106) and hr_err not in (-2147417850, 0x80010106):
                log_audio(f"Advertencia al inicializar COM en hilo: {exc}", "DEBUG")
        except Exception as exc:
            log_audio(f"Fallo inesperado en CoInitialize: {exc}", "DEBUG")
    try:
        yield
    finally:
        if did_init and comtypes is not None:
            try:
                comtypes.CoUninitialize()
            except Exception as exc:
                log_audio(f"Error al liberar COM en CoUninitialize: {exc}", "DEBUG")


def is_low_quality_bluetooth(name: str) -> bool:
    """
    Detecta perfiles Bluetooth de telefonía o manos libres de baja tasa (16 kHz / mono),
    para priorizar siempre el perfil A2DP Stereo de alta fidelidad.
    """
    low = name.lower()
    keywords = (
        "hands-free",
        "handsfree",
        "manos libres",
        "ag audio",
        "bthfsenum",
        "telephony",
        "headset",
    )
    return any(k in low for k in keywords)


def is_likely_bluetooth_device(name: str) -> bool:
    """Heurística ligera para estimar si un endpoint físico probablemente usa enlace Bluetooth."""
    low = str(name or "").lower()
    keywords = (
        "bluetooth",
        "a2dp",
        "bt ",
        "echo show",
        "echo dot",
        "hm 805",
        "hm-805",
        "hm805",
        "wireless",
        "buds",
        "airpods",
        "soundbar bt",
    )
    return any(k in low for k in keywords)


def is_virtual_audio_cable(name: str) -> bool:
    """Detecta endpoints virtuales (VB-Cable, Voicemeeter, Virtual Audio) para puente sin eco."""
    low = str(name or "").lower()
    keywords = (
        "vb-audio",
        "vbcable",
        "cable input",
        "cable output",
        "voicemeeter",
        "virtual audio",
        "hi-fi cable",
        "virtual cable",
    )
    return any(k in low for k in keywords)


def is_likely_headphone_device(name: str) -> bool:
    """Heurística ligera para detectar si una salida física WASAPI corresponde a audífonos."""
    low = str(name or "").lower()
    keywords = (
        "headphone",
        "headphones",
        "auricular",
        "audifono",
        "audífono",
        "earphone",
        "earbuds",
        "buds",
        "iem",
        "in-ear",
        "over-ear",
        "tws",
        "airpods",
        "headset",
        "2nd output",
        "usb audio",
    )
    return any(k in low for k in keywords)


def normalize_endpoint_name(name: str) -> str:
    """Normaliza el nombre de un dispositivo eliminando sufijos '[Loopback]' para compararlo."""
    clean = str(name or "").strip().lower()
    for suffix in (" [loopback]", "[loopback]"):
        if clean.endswith(suffix):
            clean = clean[: -len(suffix)].strip()
    return clean


def strip_loopback_suffix(name: str) -> str:
    """Elimina el sufijo '[Loopback]' conservando las mayúsculas/minúsculas originales para mostrar en UI."""
    raw = str(name or "").strip()
    low = raw.lower()
    for suffix in (" [loopback]", "[loopback]"):
        if low.endswith(suffix):
            return raw[: len(raw) - len(suffix)].strip()
    return raw


def get_mixer_target_name(capture_name: str) -> str:
    """
    Devuelve el nombre exacto del endpoint de reproducción que el usuario debe elegir en
    el Mezclador de Apps de Windows para que su audio llegue al Origen de OpenSpeaker EQ.
    """
    clean = strip_loopback_suffix(capture_name)
    if not clean:
        return "CABLE Input (VB-Audio Virtual Cable)"
    low = clean.lower()
    if "cable output" in low:
        idx = low.find("cable output")
        return clean[:idx] + "CABLE Input" + clean[idx + len("cable output") :]
    if "voicemeeter output" in low:
        idx = low.find("voicemeeter output")
        return clean[:idx] + "VoiceMeeter Input" + clean[idx + len("voicemeeter output") :]
    return clean


@dataclass(frozen=True)
class AudioDeviceInfo:
    index: int
    name: str
    max_input_channels: int
    max_output_channels: int
    default_sample_rate: int
    host_api_name: str
    is_wasapi: bool
    is_loopback: bool
    is_default_output: bool
    is_default_input: bool
    is_hands_free: bool = False

    @property
    def label(self) -> str:
        prefix = "[Predeterminado] " if self.is_default_output else ""
        hf = "[Manos Libres - Baja fidelidad] " if self.is_hands_free else ""
        sr_khz = self.default_sample_rate / 1000.0
        sr_txt = f"{int(sr_khz)}" if sr_khz.is_integer() else f"{sr_khz:.1f}"
        return f"{prefix}{hf}{self.name} ({sr_txt} kHz)"

    @property
    def capture_label(self) -> str:
        sr_khz = self.default_sample_rate / 1000.0
        sr_txt = f"{int(sr_khz)}" if sr_khz.is_integer() else f"{sr_khz:.1f}"
        if self.is_loopback:
            tag = "[Loopback Predeterminado] " if self.is_default_input else "[Loopback] "
        else:
            tag = "[Entrada WASAPI] "
        return f"{tag}{self.name} ({sr_txt} kHz, {self.max_input_channels} ch)"


def is_audio_backend_available() -> bool:
    return pyaudio is not None


def _is_invalid_device_error(exc: BaseException) -> bool:
    """Detecta PortAudio paInvalidDevice (-9996) u errores transitorios al inspeccionar índices."""
    if getattr(exc, "errno", None) == -9996:
        return True
    args = getattr(exc, "args", ())
    if args and args[0] == -9996:
        return True
    text = str(exc).lower()
    return "-9996" in text or "invalid device info" in text


def _open_pyaudio() -> Any:
    if pyaudio is None:
        detail = PYAUDIO_IMPORT_ERROR_DETAIL or "módulo pyaudiowpatch no disponible"
        log_audio(f"No se pudo usar PyAudioWPatch ({detail})", "ERROR")
        return None
    with PORTAUDIO_LOCK:
        try:
            return pyaudio.PyAudio()
        except Exception as exc:
            log_audio(f"No se pudo inicializar PyAudioWPatch: {exc}", "ERROR", exc_info=True)
            return None


def _close_pyaudio(pa: Any) -> None:
    if pa is not None:
        with PORTAUDIO_LOCK:
            try:
                pa.terminate()
            except Exception as exc:
                log_audio(f"Error al cerrar instancia PyAudioWPatch: {exc}", "WARN", exc_info=True)


def _get_wasapi_host_details(pa: Any) -> tuple[int | None, str, int | None, int | None, int]:
    """
    Obtiene estrictamente el host API WASAPI y su deviceCount usando get_host_api_info_by_type(paWASAPI).
    Nunca devuelve MME ni DirectSound.
    """
    if pyaudio is None:
        return None, "Unavailable", None, None, 0

    pa_wasapi_const = getattr(pyaudio, "paWASAPI", None)
    if pa_wasapi_const is not None and hasattr(pa, "get_host_api_info_by_type"):
        try:
            info = pa.get_host_api_info_by_type(pa_wasapi_const)
            wasapi_idx = int(info["index"])
            host_name = str(info.get("name") or "Windows WASAPI")
            raw_out = int(info.get("defaultOutputDevice", -1))
            raw_in = int(info.get("defaultInputDevice", -1))
            dev_count = max(0, int(info.get("deviceCount", 0) or 0))
            return (
                wasapi_idx,
                host_name,
                raw_out if raw_out >= 0 else None,
                raw_in if raw_in >= 0 else None,
                dev_count,
            )
        except Exception as exc:
            log_audio(f"No se pudo consultar paWASAPI con get_host_api_info_by_type: {exc}", "WARN")

    try:
        for idx in range(pa.get_host_api_count()):
            info = pa.get_host_api_info_by_index(idx)
            name = str(info.get("name") or "")
            if "wasapi" in name.lower():
                raw_out = int(info.get("defaultOutputDevice", -1))
                raw_in = int(info.get("defaultInputDevice", -1))
                dev_count = max(0, int(info.get("deviceCount", 0) or 0))
                return (
                    int(idx),
                    name,
                    raw_out if raw_out >= 0 else None,
                    raw_in if raw_in >= 0 else None,
                    dev_count,
                )
    except Exception as exc:
        log_audio(f"Error al enumerar host APIs de audio: {exc}", "ERROR", exc_info=True)

    return None, "Windows WASAPI", None, None, 0


def _get_wasapi_host_info(pa: Any) -> tuple[int | None, str, int | None, int | None]:
    wasapi_idx, host_name, def_out, def_in, _dev_count = _get_wasapi_host_details(pa)
    return wasapi_idx, host_name, def_out, def_in


def _build_device_info(
    raw: dict[str, Any],
    idx: int,
    wasapi_name: str,
    def_out_idx: int | None,
    def_loopback_idx: int | None,
    def_in_idx: int | None,
) -> AudioDeviceInfo:
    is_loopback = bool(raw.get("isLoopbackDevice", False))
    raw_sr = raw.get("defaultSampleRate")
    try:
        sr = int(round(float(raw_sr))) if raw_sr else 48000
    except (TypeError, ValueError) as exc:
        log_audio(f"Frecuencia inválida '{raw_sr}' en dispositivo {idx}: {exc}", "DEBUG")
        sr = 48000
    if sr <= 0:
        sr = 48000

    name = str(raw.get("name") or f"Dispositivo {idx}").strip()
    is_hf = is_low_quality_bluetooth(name)
    is_default_in = (idx == def_loopback_idx) if is_loopback else (idx == def_in_idx)

    return AudioDeviceInfo(
        index=idx,
        name=name,
        max_input_channels=int(raw.get("maxInputChannels") or 0),
        max_output_channels=int(raw.get("maxOutputChannels") or 0),
        default_sample_rate=sr,
        host_api_name=wasapi_name,
        is_wasapi=True,
        is_loopback=is_loopback,
        is_default_output=(not is_loopback and idx == def_out_idx and not is_hf),
        is_default_input=is_default_in,
        is_hands_free=is_hf,
    )


def _get_default_loopback_raw(pa: Any) -> dict[str, Any] | None:
    if hasattr(pa, "get_default_wasapi_loopback"):
        try:
            raw_def = pa.get_default_wasapi_loopback()
            if isinstance(raw_def, dict):
                return raw_def
        except Exception as exc:
            log_audio(f"get_default_wasapi_loopback() no devolvió loopback predeterminado: {exc}", "DEBUG")
    return None


def _iter_wasapi_host_devices(pa: Any, wasapi_idx: int, host_dev_count: int, total_dev_count: int) -> list[tuple[int, dict[str, Any]]]:
    """
    Lee únicamente dispositivos WASAPI pertenecientes a la instancia actual de PyAudioWPatch,
    validando límites de índice y registrando errores -9996 en nivel DEBUG.
    """
    rows: list[tuple[int, dict[str, Any]]] = []
    seen_indices: set[int] = set()

    if host_dev_count > 0 and hasattr(pa, "get_device_info_by_host_api_device_index"):
        for host_pos in range(host_dev_count):
            try:
                raw = pa.get_device_info_by_host_api_device_index(wasapi_idx, host_pos)
            except Exception as exc:
                lvl = "DEBUG" if _is_invalid_device_error(exc) else "WARN"
                log_audio(f"Omitiendo dispositivo WASAPI host_pos={host_pos}: {exc}", lvl)
                continue
            if not isinstance(raw, dict):
                continue
            idx = int(raw.get("index", -1))
            if idx < 0 or (total_dev_count > 0 and idx >= total_dev_count) or idx in seen_indices:
                continue
            if int(raw.get("hostApi", wasapi_idx)) != wasapi_idx:
                continue
            seen_indices.add(idx)
            rows.append((idx, raw))
        if rows:
            return rows

    for idx in range(total_dev_count):
        if idx in seen_indices:
            continue
        try:
            raw = pa.get_device_info_by_index(idx)
        except Exception as exc:
            lvl = "DEBUG" if _is_invalid_device_error(exc) else "WARN"
            log_audio(f"Omitiendo lectura de dispositivo idx={idx}: {exc}", lvl)
            continue
        if not isinstance(raw, dict):
            continue
        if int(raw.get("hostApi", -1)) != wasapi_idx:
            continue
        seen_indices.add(idx)
        rows.append((idx, raw))

    return rows


def clear_wasapi_device_cache() -> None:
    """Limpia el caché en memoria de dispositivos WASAPI."""
    global _CACHED_OUTPUTS, _CACHED_LOOPBACKS, _CACHED_INPUTS, _DEVICE_CACHE_POPULATED
    with _DEVICE_CACHE_LOCK:
        _CACHED_OUTPUTS = []
        _CACHED_LOOPBACKS = []
        _CACHED_INPUTS = []
        _DEVICE_CACHE_POPULATED = False


def get_cached_wasapi_devices() -> tuple[list[AudioDeviceInfo], list[AudioDeviceInfo], list[AudioDeviceInfo], bool]:
    """Devuelve copias de los listados WASAPI almacenados en caché sin invocar PortAudio."""
    with _DEVICE_CACHE_LOCK:
        return (
            list(_CACHED_OUTPUTS),
            list(_CACHED_LOOPBACKS),
            list(_CACHED_INPUTS),
            _DEVICE_CACHE_POPULATED,
        )


def refresh_wasapi_device_cache(
    force_refresh: bool = True,
) -> tuple[list[AudioDeviceInfo], list[AudioDeviceInfo], list[AudioDeviceInfo]]:
    """
    Enumera salidas, loopbacks y entradas WASAPI en UNA única instancia PyAudio() bajo PORTAUDIO_LOCK.
    Si hay un stream o prueba activa en PortAudio, JAMÁS crea ni destruye otra instancia PyAudio()
    y devuelve inmediatamente el caché en memoria.
    """
    global _CACHED_OUTPUTS, _CACHED_LOOPBACKS, _CACHED_INPUTS, _DEVICE_CACHE_POPULATED

    cached_out, cached_lb, cached_in, populated = get_cached_wasapi_devices()
    if not force_refresh and populated:
        return cached_out, cached_lb, cached_in

    if is_portaudio_stream_active():
        log_audio(
            "Enumeración PortAudio omitida porque hay un stream/prueba activa; devolviendo caché WASAPI.",
            "DEBUG",
        )
        return cached_out, cached_lb, cached_in

    if pyaudio is None:
        return [], [], []

    with com_thread_scope(), PORTAUDIO_LOCK:
        if is_portaudio_stream_active():
            return get_cached_wasapi_devices()[:3]

        pa = _open_pyaudio()
        if pa is None:
            return cached_out, cached_lb, cached_in
        try:
            wasapi_idx, wasapi_name, def_out_idx, def_in_idx, host_dev_count = _get_wasapi_host_details(pa)
            if wasapi_idx is None:
                log_audio("Host API WASAPI no disponible en este sistema.", "ERROR")
                return [], [], []

            try:
                total_dev_count = max(0, int(pa.get_device_count()))
            except Exception as exc:
                log_audio(f"No se pudo consultar get_device_count(): {exc}", "WARN")
                total_dev_count = 0

            def_lb_raw = _get_default_loopback_raw(pa)
            def_lb_idx = int(def_lb_raw["index"]) if def_lb_raw and "index" in def_lb_raw else None

            outputs: list[AudioDeviceInfo] = []
            loopbacks: list[AudioDeviceInfo] = []
            seen_lb_indices: set[int] = set()
            regular_inputs: list[AudioDeviceInfo] = []

            for idx, raw in _iter_wasapi_host_devices(pa, wasapi_idx, host_dev_count, total_dev_count):
                is_lb = bool(raw.get("isLoopbackDevice", False))
                out_ch = int(raw.get("maxOutputChannels") or 0)
                in_ch = int(raw.get("maxInputChannels") or 0)
                if not is_lb and out_ch > 0:
                    outputs.append(
                        _build_device_info(raw, idx, wasapi_name, def_out_idx, def_lb_idx, def_in_idx)
                    )
                if not is_lb and in_ch > 0:
                    regular_inputs.append(
                        _build_device_info(raw, idx, wasapi_name, def_out_idx, def_lb_idx, def_in_idx)
                    )
                elif is_lb and in_ch > 0:
                    seen_lb_indices.add(idx)
                    loopbacks.append(
                        _build_device_info(raw, idx, wasapi_name, def_out_idx, def_lb_idx, def_in_idx)
                    )

            if hasattr(pa, "get_loopback_device_info_generator"):
                try:
                    for raw in pa.get_loopback_device_info_generator():
                        if not isinstance(raw, dict):
                            continue
                        idx = int(raw.get("index", -1))
                        if idx < 0 or (total_dev_count > 0 and idx >= total_dev_count) or idx in seen_lb_indices:
                            continue
                        if int(raw.get("hostApi", wasapi_idx)) != wasapi_idx:
                            continue
                        if not bool(raw.get("isLoopbackDevice", False)):
                            continue
                        if int(raw.get("maxInputChannels") or 0) <= 0:
                            continue
                        seen_lb_indices.add(idx)
                        loopbacks.append(
                            _build_device_info(raw, idx, wasapi_name, def_out_idx, def_lb_idx, def_in_idx)
                        )
                except Exception as exc:
                    lvl = "DEBUG" if _is_invalid_device_error(exc) else "WARN"
                    log_audio(f"Error en get_loopback_device_info_generator(): {exc}", lvl)

            if def_lb_raw is not None and def_lb_idx is not None and def_lb_idx not in seen_lb_indices:
                if (total_dev_count == 0 or 0 <= def_lb_idx < total_dev_count) and int(
                    def_lb_raw.get("maxInputChannels") or 0
                ) > 0:
                    seen_lb_indices.add(def_lb_idx)
                    loopbacks.append(
                        _build_device_info(
                            def_lb_raw, def_lb_idx, wasapi_name, def_out_idx, def_lb_idx, def_in_idx
                        )
                    )

            outputs.sort(key=lambda d: (d.is_hands_free, not d.is_default_output, d.name.lower()))
            loopbacks.sort(key=lambda d: (not d.is_default_input, d.is_hands_free, d.name.lower()))

            def _input_priority(d: AudioDeviceInfo) -> tuple[int, int, str]:
                low = d.name.lower()
                if d.is_loopback and d.is_default_input:
                    return (0, 0, low)
                if d.is_loopback:
                    return (1, 1 if d.is_hands_free else 0, low)
                if "cable" in low or "voicemeeter" in low or "virtual" in low:
                    return (2, 0, low)
                return (3, 1 if d.is_hands_free else 0, low)

            all_inputs = sorted(loopbacks + regular_inputs, key=_input_priority)

            with _DEVICE_CACHE_LOCK:
                _CACHED_OUTPUTS = list(outputs)
                _CACHED_LOOPBACKS = list(loopbacks)
                _CACHED_INPUTS = list(all_inputs)
                _DEVICE_CACHE_POPULATED = True

            return outputs, loopbacks, all_inputs
        finally:
            _close_pyaudio(pa)


def resolve_live_device_index(
    pa: Any,
    target: AudioDeviceInfo,
    *,
    is_input: bool,
) -> int:
    """
    Valida y re-resuelve el índice exacto de `target` dentro de la instancia viva `pa`,
    evitando reutilizar índices desplazados de una instancia anterior de PyAudio.
    """
    if pa is None:
        return int(target.index)

    with PORTAUDIO_LOCK:
        # Mocks simples en pruebas unitarias pueden no implementar get_device_count/get_host_api_info_by_type
        if not hasattr(pa, "get_device_count"):
            return int(target.index)

        try:
            total_dev_count = int(pa.get_device_count())
        except Exception:
            return int(target.index)

        if total_dev_count <= 0:
            raise RuntimeError(
                f"PortAudio no reportó dispositivos activos para '{target.name}'."
            )

        wasapi_idx, _name, _dout, _din, host_dev_count = _get_wasapi_host_details(pa)
        target_name = str(target.name or "").strip().lower()
        target_norm = normalize_endpoint_name(target.name)

        def _matches_role(raw: dict[str, Any]) -> bool:
            if wasapi_idx is not None and int(raw.get("hostApi", -1)) != wasapi_idx:
                return False
            is_lb = bool(raw.get("isLoopbackDevice", False))
            if is_input:
                if target.is_loopback and not is_lb:
                    return False
                if int(raw.get("maxInputChannels") or 0) <= 0:
                    return False
            else:
                if is_lb:
                    return False
                if int(raw.get("maxOutputChannels") or 0) <= 0:
                    return False
            return True

        # 1. Comprobar primero si target.index sigue siendo válido en esta instancia `pa`
        if 0 <= int(target.index) < total_dev_count:
            try:
                raw_same = pa.get_device_info_by_index(int(target.index))
                if isinstance(raw_same, dict) and _matches_role(raw_same):
                    raw_name = str(raw_same.get("name") or "").strip().lower()
                    if raw_name == target_name or normalize_endpoint_name(raw_name) == target_norm:
                        return int(target.index)
            except Exception as exc:
                log_audio(f"Índice previo {target.index} no válido en instancia activa pa: {exc}", "DEBUG")

        # 2. Re-escanear la instancia `pa` actual en busca del dispositivo por nombre exacto/normalizado
        candidates: list[tuple[int, dict[str, Any]]] = []
        if wasapi_idx is not None:
            candidates.extend(_iter_wasapi_host_devices(pa, wasapi_idx, host_dev_count, total_dev_count))
        if is_input and target.is_loopback and hasattr(pa, "get_loopback_device_info_generator"):
            try:
                for raw in pa.get_loopback_device_info_generator():
                    if isinstance(raw, dict):
                        idx = int(raw.get("index", -1))
                        if 0 <= idx < total_dev_count:
                            candidates.append((idx, raw))
            except Exception as exc:
                log_audio(f"Error consultando loopbacks en resolve_live_device_index: {exc}", "DEBUG")

        for idx, raw in candidates:
            if _matches_role(raw) and str(raw.get("name") or "").strip().lower() == target_name:
                return idx
        for idx, raw in candidates:
            if _matches_role(raw) and normalize_endpoint_name(str(raw.get("name") or "")) == target_norm:
                return idx

        raise RuntimeError(
            f"El dispositivo '{target.name}' ya no está disponible en WASAPI (índice previo={target.index})."
        )


def list_output_devices(force_refresh: bool = False) -> list[AudioDeviceInfo]:
    """
    Lista únicamente las bocinas y salidas físicas activas bajo host API WASAPI
    (usando caché en memoria mientras PortAudio está activo o si force_refresh=False).
    """
    outputs, _lbs, _ins = refresh_wasapi_device_cache(force_refresh=force_refresh)
    return outputs


def list_loopback_devices(force_refresh: bool = False) -> list[AudioDeviceInfo]:
    """
    Lista exclusivamente dispositivos WASAPI Loopback reales usando el caché/instancia única
    serializada bajo PORTAUDIO_LOCK.
    """
    _outs, loopbacks, _ins = refresh_wasapi_device_cache(force_refresh=force_refresh)
    return loopbacks


def list_input_devices(
    include_loopbacks: bool = True,
    force_refresh: bool = False,
) -> list[AudioDeviceInfo]:
    """
    Lista las fuentes de captura WASAPI válidas para el motor:
      - Dispositivos WASAPI Loopback
      - Entradas físicas / Cables Virtuales WASAPI (VB-Cable, Voicemeeter, Line-In)
    """
    _outs, _lbs, all_inputs = refresh_wasapi_device_cache(force_refresh=force_refresh)
    if include_loopbacks:
        return all_inputs
    return [d for d in all_inputs if not d.is_loopback]


def is_single_output_environment(
    outputs: list[AudioDeviceInfo] | None = None,
    inputs: list[AudioDeviceInfo] | None = None,
) -> bool:
    """Detecta si el sistema solo tiene <= 1 salida física y sin entrada/cable independiente."""
    outs = outputs if outputs is not None else list_output_devices(force_refresh=False)
    ins = inputs if inputs is not None else list_input_devices(include_loopbacks=True, force_refresh=False)
    if len(outs) > 1:
        return False
    if not outs:
        return True
    single_out = outs[0]
    for cap in ins:
        if not cap.is_loopback and is_virtual_audio_cable(cap.name):
            return False
        if not are_same_physical_endpoint(cap, single_out):
            return False
    return True


def resolve_output_device(preferred_name: str = "") -> AudioDeviceInfo | None:
    devices = list_output_devices(force_refresh=False)
    if not devices:
        return None
    if preferred_name:
        clean = preferred_name.strip().lower()
        for dev in devices:
            if dev.name.lower() == clean:
                return dev
        for dev in devices:
            if clean in dev.name.lower():
                return dev
    for dev in devices:
        if dev.is_default_output:
            return dev
    return devices[0]


def resolve_secondary_output_device(
    preferred_name: str = "",
    primary_device: AudioDeviceInfo | None = None,
) -> AudioDeviceInfo | None:
    """Resuelve la bocina física secundaria (Bocina B) evitando coincidir con la Principal."""
    clean = str(preferred_name or "").strip().lower()
    if not clean:
        return None
    devices = list_output_devices(force_refresh=False)
    for dev in devices:
        if primary_device is not None and are_same_physical_endpoint(dev, primary_device):
            continue
        if dev.name.lower() == clean:
            return dev
    for dev in devices:
        if primary_device is not None and are_same_physical_endpoint(dev, primary_device):
            continue
        if clean in dev.name.lower():
            return dev
    return None


def find_loopback_for_output(output_device: AudioDeviceInfo | None = None) -> AudioDeviceInfo | None:
    """
    Localiza el flujo WASAPI Loopback real mediante PyAudioWPatch:
      1) Si output_device coincide con un loopback WASAPI disponible, lo devuelve.
      2) En caso contrario, usa el loopback predeterminado (get_default_wasapi_loopback()).
    """
    loopbacks = list_loopback_devices(force_refresh=False)
    if not loopbacks:
        return None

    if output_device is not None:
        target = normalize_endpoint_name(output_device.name)
        for lb in loopbacks:
            if normalize_endpoint_name(lb.name) == target:
                return lb
        for lb in loopbacks:
            if target and target in normalize_endpoint_name(lb.name):
                return lb

    for lb in loopbacks:
        if lb.is_default_input:
            return lb
    return loopbacks[0]


def list_virtual_cables(
    outputs: list[AudioDeviceInfo] | None = None,
    inputs: list[AudioDeviceInfo] | None = None,
) -> dict[str, list[AudioDeviceInfo]]:
    """Lista entradas y salidas WASAPI pertenecientes a cables virtuales (VB-Cable / Voicemeeter)."""
    outs_pool = list(outputs) if outputs is not None else list_output_devices(force_refresh=False)
    ins_pool = list(inputs) if inputs is not None else list_input_devices(include_loopbacks=True, force_refresh=False)
    v_outs = [dev for dev in outs_pool if is_virtual_audio_cable(dev.name)]
    v_ins = [dev for dev in ins_pool if is_virtual_audio_cable(dev.name)]
    return {"inputs": v_ins, "outputs": v_outs}


def detect_vb_cable(
    outputs: list[AudioDeviceInfo] | None = None,
    inputs: list[AudioDeviceInfo] | None = None,
) -> dict[str, Any]:
    """Detecta si VB-Cable (CABLE Input / CABLE Output) u otro cable virtual está instalado en Windows."""
    cables = list_virtual_cables(outputs=outputs, inputs=inputs)
    v_ins = cables["inputs"]
    v_outs = cables["outputs"]

    cap_dev = next((d for d in v_ins if not d.is_loopback and "cable output" in d.name.lower()), None)
    if cap_dev is None:
        cap_dev = next((d for d in v_ins if not d.is_loopback), v_ins[0] if v_ins else None)

    play_dev = next((d for d in v_outs if "cable input" in d.name.lower()), v_outs[0] if v_outs else None)
    installed = cap_dev is not None or play_dev is not None
    label = ""
    if cap_dev is not None:
        label = cap_dev.name
    elif play_dev is not None:
        label = play_dev.name

    return {
        "installed": installed,
        "capture_device": cap_dev,
        "playback_device": play_dev,
        "label": label,
    }


def open_vb_cable_download() -> tuple[bool, str]:
    """Abre la página oficial gratuita de VB-Audio Virtual Cable en el navegador del usuario."""
    url = "https://vb-audio.com/Cable/"
    try:
        webbrowser.open(url, new=2)
        log_audio(f"Abriendo descarga oficial de VB-Cable: {url}", "INFO")
        return (
            True,
            "Abriendo vb-audio.com/Cable — descarga e instala VB-Cable, reinicia audio y pulsa 'Actualizar dispositivos'.",
        )
    except Exception as exc:
        log_audio(f"No se pudo abrir {url}: {exc}", "ERROR", exc_info=True)
        return False, f"Abre manualmente {url} para instalar VB-Cable ({exc})."


def find_loopback_for_endpoint_name(
    endpoint_name: str,
    inputs: list[AudioDeviceInfo] | None = None,
) -> AudioDeviceInfo | None:
    """
    Dado el nombre de un endpoint de reproducción (por ejemplo donde suena Chrome/Edge/Opera GX),
    busca su dispositivo Loopback o Cable Virtual correspondiente.
    """
    target = normalize_endpoint_name(endpoint_name)
    if not target:
        return None
    pool = list(inputs) if inputs is not None else list_input_devices(include_loopbacks=True)
    if not pool:
        return None

    # 1. Coincidencia exacta de loopback del mismo endpoint
    for dev in pool:
        if dev.is_loopback and normalize_endpoint_name(dev.name) == target:
            return dev
    # 2. Si el endpoint es CABLE Input, su contraparte de captura es CABLE Output
    if "cable input" in target:
        for dev in pool:
            if not dev.is_loopback and "cable output" in dev.name.lower():
                return dev
    # 3. Coincidencia parcial en loopbacks o entradas virtuales
    for dev in pool:
        norm = normalize_endpoint_name(dev.name)
        if norm and (target in norm or norm in target):
            return dev
    return None


def find_non_colliding_capture_device(
    primary_output: AudioDeviceInfo | None,
    secondary_output: AudioDeviceInfo | None = None,
    inputs: list[AudioDeviceInfo] | None = None,
) -> AudioDeviceInfo | None:
    """
    Busca una fuente de captura segura (Cable Virtual o Loopback de OTRA salida física)
    que JAMÁS comparta hardware con Salida Física A ni Salida Física B.
    Prioridad estricta:
      1) CABLE Output (VB-Audio Virtual Cable) / Cable virtual instalado
      2) [Loopback] de otra salida física distinta a A y B (ej. Altavoces Realtek [Loopback])
    """
    pool = list(inputs) if inputs is not None else list_input_devices(include_loopbacks=True, force_refresh=False)
    if not pool:
        return None

    safe_candidates: list[AudioDeviceInfo] = []
    for cap in pool:
        if not (cap.is_loopback or is_virtual_audio_cable(cap.name)):
            continue
        if primary_output is not None and are_same_physical_endpoint(cap, primary_output):
            continue
        if secondary_output is not None and are_same_physical_endpoint(cap, secondary_output):
            continue
        safe_candidates.append(cap)

    if not safe_candidates:
        return None

    def _safe_rank(dev: AudioDeviceInfo) -> tuple[int, int, int, str]:
        low = dev.name.lower()
        is_vc = is_virtual_audio_cable(dev.name)
        if is_vc:
            if "cable output" in low and not dev.is_loopback:
                return (0, 0, 0, low)
            if not dev.is_loopback:
                return (0, 1, 0, low)
            return (0, 2, 0, low)
        # Otro loopback físico disponible (priorizar cableado/Realtek estable sobre BT o hands-free)
        return (
            1,
            1 if dev.is_hands_free else 0,
            1 if is_likely_bluetooth_device(dev.name) else 0,
            low,
        )

    safe_candidates.sort(key=_safe_rank)
    return safe_candidates[0]


def open_windows_app_volume_settings() -> tuple[bool, str]:
    """
    Abre la configuración nativa de Windows 'Preferencias de volumen y dispositivo de aplicaciones'
    (ms-settings:apps-volume) para que el usuario envíe su navegador a una salida/cable virtual.
    """
    if sys.platform != "win32":
        return False, "La redirección por aplicación solo está disponible en Windows 10/11."
    try:
        if hasattr(os, "startfile"):
            os.startfile("ms-settings:apps-volume")  # type: ignore[attr-defined]
            log_audio("Abriendo ms-settings:apps-volume en Windows.", "INFO")
            return True, "Abriendo Configuración de Sonido de Windows (Volumen de aplicaciones)."
    except OSError as exc:
        log_audio(f"os.startfile('ms-settings:apps-volume') falló: {exc}; usando explorer.exe", "WARN")
    try:
        subprocess.Popen(
            ["explorer.exe", "ms-settings:apps-volume"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True, "Abriendo Configuración de Sonido de Windows (Volumen de aplicaciones)."
    except Exception as exc:
        log_audio(f"No se pudo abrir ms-settings:apps-volume: {exc}", "ERROR", exc_info=True)
        return False, f"No se pudo abrir la configuración de Windows: {exc}"


def find_preferred_virtual_capture_device(
    primary_output: AudioDeviceInfo | None = None,
    secondary_output: AudioDeviceInfo | None = None,
    inputs: list[AudioDeviceInfo] | None = None,
) -> AudioDeviceInfo | None:
    """
    Busca el mejor dispositivo de captura virtual disponible (VB-Cable, CABLE Input/Output,
    VoiceMeeter Input/Output, etc.) que no colisione con las salidas físicas A/B.
    """
    pool = list(inputs) if inputs is not None else list_input_devices(include_loopbacks=True, force_refresh=False)
    if not pool:
        return None

    vc_candidates: list[AudioDeviceInfo] = []
    for cap in pool:
        if not is_virtual_audio_cable(cap.name):
            continue
        if primary_output is not None and are_same_physical_endpoint(cap, primary_output):
            continue
        if secondary_output is not None and are_same_physical_endpoint(cap, secondary_output):
            continue
        vc_candidates.append(cap)

    if not vc_candidates:
        return None

    def _vc_rank(dev: AudioDeviceInfo) -> tuple[int, int, str]:
        low = dev.name.lower()
        if "cable output" in low and not dev.is_loopback:
            return (0, 0, low)
        if "cable input" in low and dev.is_loopback:
            return (1, 0, low)
        if "vb-audio" in low or "vbcable" in low:
            return (2, 1 if dev.is_loopback else 0, low)
        if "voicemeeter" in low:
            return (3, 1 if dev.is_loopback else 0, low)
        return (4, 1 if dev.is_loopback else 0, low)

    vc_candidates.sort(key=_vc_rank)
    return vc_candidates[0]


def assess_headphone_bridge_routing(
    capture_device: AudioDeviceInfo | str | None,
    output_device: AudioDeviceInfo | str | None,
    *,
    device_class: str = "headphone",
    inputs: list[AudioDeviceInfo] | None = None,
    outputs: list[AudioDeviceInfo] | None = None,
) -> dict[str, Any]:
    """
    Evalúa si el usuario está en modo Audífonos usando un altavoz físico (ej. Realtek)
    como puente hacia audífonos Bluetooth/USB sin Cable Virtual instalado.
    """
    cap_name = capture_device.name if isinstance(capture_device, AudioDeviceInfo) else str(capture_device or "")
    out_name = output_device.name if isinstance(output_device, AudioDeviceInfo) else str(output_device or "")
    vb_info = detect_vb_cable(outputs=outputs, inputs=inputs)
    has_vc = bool(vb_info.get("installed"))

    same_ep = False
    if isinstance(capture_device, AudioDeviceInfo) and isinstance(output_device, AudioDeviceInfo):
        same_ep = are_same_physical_endpoint(capture_device, output_device)
    elif cap_name and out_name:
        same_ep = normalize_endpoint_name(cap_name) == normalize_endpoint_name(out_name)

    cap_is_vc = is_virtual_audio_cable(cap_name)
    bridge_speaker = strip_loopback_suffix(cap_name)
    is_hp_mode = str(device_class or "speaker") == "headphone"
    uses_physical_bridge = bool(
        is_hp_mode
        and not has_vc
        and cap_name
        and out_name
        and not cap_is_vc
        and not same_ep
    )
    warning_text = ""
    if uses_physical_bridge:
        warning_text = (
            f"Puente físico con '{bridge_speaker}': NO silencies (mute) ese altavoz en Windows "
            "o el Loopback quedará sin audio. Instala VB-Cable gratuito para evitar sonido doble en las bocinas de la PC."
        )

    return {
        "uses_physical_bridge": uses_physical_bridge,
        "has_virtual_cable": has_vc,
        "virtual_cable_label": str(vb_info.get("label") or ""),
        "bridge_speaker_name": bridge_speaker,
        "warning_text": warning_text,
    }


def resolve_capture_device(
    preferred_name: str = "",
    preferred_output: AudioDeviceInfo | None = None,
    secondary_output: AudioDeviceInfo | None = None,
    avoid_collision: bool = True,
    prefer_virtual_cable: bool = False,
) -> AudioDeviceInfo | None:
    """
    Resuelve la fuente de captura WASAPI (Loopback o Entrada/Cable Virtual) prohibiendo
    auto-colisiones Origen == Salida cuando existen >=2 salidas o cable virtual.
    Cuando prefer_virtual_cable=True (modo Audífonos), prioriza CABLE Input/Output o VoiceMeeter
    automáticamente por encima de altavoces físicos.
    """
    clean = str(preferred_name or "").strip()
    is_auto = (
        not clean
        or clean.lower().startswith("automático")
        or clean.lower() == "auto"
    )
    inputs = list_input_devices(include_loopbacks=True, force_refresh=False)

    matched: AudioDeviceInfo | None = None
    if not is_auto:
        low = clean.lower()
        for dev in inputs:
            if dev.name.lower() == low or dev.capture_label.lower() == low:
                matched = dev
                break
        if matched is None:
            for dev in inputs:
                if low in dev.name.lower():
                    matched = dev
                    break

    if prefer_virtual_cable:
        vc_dev = find_preferred_virtual_capture_device(
            preferred_output,
            secondary_output=secondary_output,
            inputs=inputs,
        )
        if vc_dev is not None:
            if matched is not None and is_virtual_audio_cable(matched.name):
                collides_vc = (
                    (preferred_output is not None and are_same_physical_endpoint(matched, preferred_output))
                    or (secondary_output is not None and are_same_physical_endpoint(matched, secondary_output))
                )
                if not collides_vc:
                    return matched
            return vc_dev

    if matched is not None:
        collides = (
            (preferred_output is not None and are_same_physical_endpoint(matched, preferred_output))
            or (secondary_output is not None and are_same_physical_endpoint(matched, secondary_output))
        )
        if avoid_collision and collides:
            alt = find_non_colliding_capture_device(
                preferred_output, secondary_output=secondary_output, inputs=inputs
            )
            if alt is not None:
                log_audio(
                    f"Auto-colisión evitada: Origen '{matched.name}' coincidía con salida -> reasignado a '{alt.name}'.",
                    "INFO",
                )
                return alt
        return matched

    if avoid_collision and preferred_output is not None:
        safe_alt = find_non_colliding_capture_device(
            preferred_output, secondary_output=secondary_output, inputs=inputs
        )
        if safe_alt is not None:
            return safe_alt

    loopbacks = list_loopback_devices(force_refresh=False)
    for lb in loopbacks:
        if lb.is_default_input:
            return lb
    if loopbacks:
        return loopbacks[0]

    if inputs:
        return inputs[0]
    return find_loopback_for_output(preferred_output)


def are_same_physical_endpoint(
    dev_a: AudioDeviceInfo | None,
    dev_b: AudioDeviceInfo | None,
) -> bool:
    """
    Detecta si dos dispositivos apuntan exactamente al mismo endpoint de Windows
    (por índice o por nombre base sin '[Loopback]').
    """
    if dev_a is None or dev_b is None:
        return False
    if dev_a.index == dev_b.index:
        return True
    name_a = normalize_endpoint_name(dev_a.name)
    name_b = normalize_endpoint_name(dev_b.name)
    if not (name_a and name_b and name_a == name_b):
        return False
    # Si ambos son salidas o uno es loopback del otro, comparten endpoint físico
    if dev_a.is_loopback or dev_b.is_loopback:
        return True
    return dev_a.max_output_channels > 0 and dev_b.max_output_channels > 0


def validate_dual_device_routing(
    in_dev: AudioDeviceInfo | None,
    out_a_dev: AudioDeviceInfo | None,
    out_b_dev: AudioDeviceInfo | None,
) -> tuple[bool, str]:
    """
    Seguridad anti-bucle para Salida Dual:
      - Impide elegir la misma bocina en A y B.
      - Impide elegir como A o B el mismo endpoint físico del Loopback de origen.
    """
    if out_a_dev is None or out_b_dev is None:
        return False, "Selecciona ambas salidas físicas (Bocina A y Bocina B)."
    if are_same_physical_endpoint(out_a_dev, out_b_dev):
        return False, f"No puedes asignar el mismo dispositivo ('{out_a_dev.name}') a Bocina A y Bocina B."
    if in_dev is not None:
        if are_same_physical_endpoint(in_dev, out_a_dev):
            return False, f"Bucle evitado: Bocina A ('{out_a_dev.name}') coincide con el origen Loopback."
        if are_same_physical_endpoint(in_dev, out_b_dev):
            return False, f"Bucle evitado: Bocina B ('{out_b_dev.name}') coincide con el origen Loopback."
    return True, ""


def compute_device_signature(force_refresh: bool = False) -> tuple[tuple[str, bool, int, bool], ...]:
    """Snapshot ligero de salidas y loopbacks WASAPI desde caché (o refresco explícito serializado)."""
    with com_thread_scope():
        outs_list, lbs_list, _ = refresh_wasapi_device_cache(force_refresh=force_refresh)
        outs = tuple(
            (d.name, d.is_default_output, d.default_sample_rate, False)
            for d in outs_list
        )
        lbs = tuple(
            (d.name, d.is_default_input, d.default_sample_rate, True)
            for d in lbs_list
        )
        return outs + lbs


def log_audio_devices_inventory() -> tuple[list[AudioDeviceInfo], list[AudioDeviceInfo]]:
    """Registra al iniciar la lista completa de salidas y loopbacks WASAPI en audio_engine.log (1 sola sesión PortAudio)."""
    if pyaudio is None:
        log_audio(
            f"Inventario WASAPI omitido porque PyAudioWPatch falló al importar: {PYAUDIO_IMPORT_ERROR_DETAIL or 'desconocido'}",
            "ERROR",
        )
        return [], []
    outputs, loopbacks, _ = refresh_wasapi_device_cache(force_refresh=True)

    lines = ["=== Inventario inicial de dispositivos WASAPI ==="]
    lines.append(f"Salidas físicas WASAPI detectadas ({len(outputs)}):")
    for dev in outputs:
        flags = []
        if dev.is_default_output:
            flags.append("DEFAULT")
        if dev.is_hands_free:
            flags.append("HANDS-FREE")
        if is_likely_bluetooth_device(dev.name):
            flags.append("BT")
        tag = f" [{' | '.join(flags)}]" if flags else ""
        lines.append(
            f"  OUT [{dev.index}] {dev.name} | sampleRate={dev.default_sample_rate} Hz | "
            f"out_ch={dev.max_output_channels}{tag}"
        )

    lines.append(f"Dispositivos WASAPI Loopback detectados ({len(loopbacks)}):")
    for lb in loopbacks:
        tag = " [DEFAULT LOOPBACK]" if lb.is_default_input else ""
        lines.append(
            f"  LB  [{lb.index}] {lb.name} | sampleRate={lb.default_sample_rate} Hz | "
            f"in_ch={lb.max_input_channels}{tag}"
        )

    log_audio("\n".join(lines), "INFO")
    return outputs, loopbacks


# ----------------------------------------------------------------------
# Almacén persistente de Perfiles por Dispositivo (Función 8)
# %APPDATA%\OpenSpeakerEQ\device_profiles.json
# ----------------------------------------------------------------------

class DeviceProfileStore:
    """Guarda y recupera el perfil de bocina/preset/ubicación asociado a cada salida WASAPI."""

    def __init__(self, app_dir: Path | None = None) -> None:
        self.app_dir = app_dir or get_app_data_dir()
        self.app_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.app_dir / "device_profiles.json"
        self._lock = threading.Lock()

    def load_all(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            if not self.path.is_file():
                return {}
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
                if isinstance(raw, dict):
                    devices = raw.get("devices") if isinstance(raw.get("devices"), dict) else raw
                    if isinstance(devices, dict):
                        return {str(k): dict(v) for k, v in devices.items() if isinstance(v, dict)}
            except Exception as exc:
                log_audio(f"Error leyendo device_profiles.json: {exc}", "WARN")
            return {}

    def _write_all(self, devices: dict[str, dict[str, Any]]) -> None:
        payload = json.dumps({"schema_version": "2.0.0", "devices": devices}, ensure_ascii=False, indent=2)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(payload, encoding="utf-8", newline="\n")
        os.replace(tmp, self.path)

    def get_profile(self, device_name: str) -> dict[str, Any] | None:
        key = normalize_endpoint_name(device_name)
        if not key:
            return None
        all_map = self.load_all()
        return all_map.get(key)

    def save_profile(self, device_name: str, profile: dict[str, Any]) -> None:
        key = normalize_endpoint_name(device_name)
        if not key or not isinstance(profile, dict):
            return
        with self._lock:
            current = {}
            if self.path.is_file():
                try:
                    raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
                    if isinstance(raw, dict):
                        d = raw.get("devices") if isinstance(raw.get("devices"), dict) else raw
                        if isinstance(d, dict):
                            current = {str(k): dict(v) for k, v in d.items() if isinstance(v, dict)}
                except Exception as exc:
                    log_audio(f"No se pudo leer device_profiles.json previo al guardar: {exc}", "WARN")
                    current = {}
            entry: dict[str, Any] = {
                "device_name": str(device_name).strip(),
                "speaker_id": str(profile.get("speaker_id") or ""),
                "preset_id": str(profile.get("preset_id") or "flat_target"),
                "placement_mode": str(profile.get("placement_mode") or "free"),
                "mono_mode": bool(profile.get("mono_mode", False)),
                "user_offsets_db": list(profile.get("user_offsets_db") or [0.0] * 10)[:10],
                "notch_filters": list(profile.get("notch_filters") or [])[:4],
            }
            if profile.get("device_class") in ("speaker", "headphone"):
                entry["device_class"] = str(profile["device_class"])
            if "fit_mode" in profile and profile["fit_mode"]:
                entry["fit_mode"] = str(profile["fit_mode"])
            if "crossfeed_enabled" in profile:
                entry["crossfeed_enabled"] = bool(profile["crossfeed_enabled"])
            if "sibilance_guard_enabled" in profile:
                entry["sibilance_guard_enabled"] = bool(profile["sibilance_guard_enabled"])
            if "sibilance_guard_hz" in profile and profile["sibilance_guard_hz"] is not None:
                entry["sibilance_guard_hz"] = float(profile["sibilance_guard_hz"])
            current[key] = entry
            self._write_all(current)


# ----------------------------------------------------------------------
# Inicio automático opcional con Windows (HKCU\...\Run)
# ----------------------------------------------------------------------

def is_autostart_enabled() -> bool:
    if sys.platform != "win32" or winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, AUTOSTART_VALUE_NAME)
            return True
    except OSError:
        return False


def set_autostart_with_windows(enabled: bool, minimized: bool = True) -> bool:
    if sys.platform != "win32" or winreg is None:
        return False
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, AUTOSTART_REG_PATH) as key:
            if enabled:
                flag = " --minimized" if minimized else ""
                if getattr(sys, "frozen", False):
                    cmd = f'"{sys.executable}"{flag}'
                else:
                    main_script = __file__.replace("audio\\device_manager.py", "main.py").replace(
                        "audio/device_manager.py", "main.py"
                    )
                    cmd = f'"{sys.executable}" "{main_script}"{flag}'
                winreg.SetValueEx(key, AUTOSTART_VALUE_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, AUTOSTART_VALUE_NAME)
                except FileNotFoundError:
                    return True
        return True
    except OSError as exc:
        log_audio(f"No se pudo modificar el Registro de Windows para inicio automático: {exc}", "ERROR", exc_info=True)
        return False
