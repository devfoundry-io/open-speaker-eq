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
        sys.stderr.write(f"[OpenSpeakerEQ][{lvl_name}] {message} (error de log: {exc})\n")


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
    """Garantiza CoInitialize() en hilos de trabajo en Windows y CoUninitialize() al salir."""
    did_init = False
    if comtypes is not None and sys.platform == "win32":
        try:
            comtypes.CoInitialize()
            did_init = True
        except OSError as exc:
            if getattr(exc, "winerror", None) != -2147417850:
                log_audio(f"Advertencia al inicializar COM en hilo: {exc}", "WARN", exc_info=True)
        except Exception as exc:
            log_audio(f"Fallo inesperado en CoInitialize: {exc}", "ERROR", exc_info=True)
    try:
        yield
    finally:
        if did_init and comtypes is not None:
            try:
                comtypes.CoUninitialize()
            except Exception as exc:
                log_audio(f"Error al liberar COM en CoUninitialize: {exc}", "WARN", exc_info=True)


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


def _open_pyaudio() -> Any:
    if pyaudio is None:
        detail = PYAUDIO_IMPORT_ERROR_DETAIL or "módulo pyaudiowpatch no disponible"
        log_audio(f"No se pudo usar PyAudioWPatch ({detail})", "ERROR")
        return None
    try:
        return pyaudio.PyAudio()
    except Exception as exc:
        log_audio(f"No se pudo inicializar PyAudioWPatch: {exc}", "ERROR", exc_info=True)
        return None


def _close_pyaudio(pa: Any) -> None:
    if pa is not None:
        try:
            pa.terminate()
        except Exception as exc:
            log_audio(f"Error al cerrar instancia PyAudioWPatch: {exc}", "WARN", exc_info=True)


def _get_wasapi_host_info(pa: Any) -> tuple[int | None, str, int | None, int | None]:
    """
    Obtiene estrictamente el host API WASAPI usando pa.get_host_api_info_by_type(pyaudio.paWASAPI).
    Nunca devuelve MME ni DirectSound.
    """
    if pyaudio is None:
        return None, "Unavailable", None, None

    pa_wasapi_const = getattr(pyaudio, "paWASAPI", None)
    if pa_wasapi_const is not None and hasattr(pa, "get_host_api_info_by_type"):
        try:
            info = pa.get_host_api_info_by_type(pa_wasapi_const)
            wasapi_idx = int(info["index"])
            host_name = str(info.get("name") or "Windows WASAPI")
            raw_out = int(info.get("defaultOutputDevice", -1))
            raw_in = int(info.get("defaultInputDevice", -1))
            return (
                wasapi_idx,
                host_name,
                raw_out if raw_out >= 0 else None,
                raw_in if raw_in >= 0 else None,
            )
        except Exception as exc:
            log_audio(f"No se pudo consultar paWASAPI con get_host_api_info_by_type: {exc}", "ERROR", exc_info=True)

    try:
        for idx in range(pa.get_host_api_count()):
            info = pa.get_host_api_info_by_index(idx)
            name = str(info.get("name") or "")
            if "wasapi" in name.lower():
                raw_out = int(info.get("defaultOutputDevice", -1))
                raw_in = int(info.get("defaultInputDevice", -1))
                return (
                    int(idx),
                    name,
                    raw_out if raw_out >= 0 else None,
                    raw_in if raw_in >= 0 else None,
                )
    except Exception as exc:
        log_audio(f"Error al enumerar host APIs de audio: {exc}", "ERROR", exc_info=True)

    return None, "Windows WASAPI", None, None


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
        log_audio(f"Frecuencia inválida '{raw_sr}' en dispositivo {idx}: {exc}", "WARN")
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
            log_audio(f"get_default_wasapi_loopback() no devolvió loopback predeterminado: {exc}", "WARN")
    return None


def list_output_devices() -> list[AudioDeviceInfo]:
    """
    Lista únicamente las bocinas y salidas físicas activas bajo host API WASAPI
    (excluyendo dispositivos loopback, MME y DirectSound, y relegando Hands-Free al final).
    """
    with com_thread_scope():
        pa = _open_pyaudio()
        if pa is None:
            return []
        try:
            wasapi_idx, wasapi_name, def_out_idx, def_in_idx = _get_wasapi_host_info(pa)
            if wasapi_idx is None:
                log_audio("Host API WASAPI no disponible en este sistema.", "ERROR")
                return []

            devices: list[AudioDeviceInfo] = []
            for idx in range(pa.get_device_count()):
                try:
                    raw = pa.get_device_info_by_index(idx)
                except Exception as exc:
                    log_audio(f"Error leyendo info de dispositivo salida idx={idx}: {exc}", "WARN")
                    continue
                if int(raw.get("hostApi", -1)) != wasapi_idx:
                    continue
                if int(raw.get("maxOutputChannels") or 0) <= 0:
                    continue
                if bool(raw.get("isLoopbackDevice", False)):
                    continue
                devices.append(
                    _build_device_info(raw, idx, wasapi_name, def_out_idx, None, def_in_idx)
                )

            devices.sort(
                key=lambda d: (
                    d.is_hands_free,
                    not d.is_default_output,
                    d.name.lower(),
                )
            )
            return devices
        finally:
            _close_pyaudio(pa)


def list_loopback_devices() -> list[AudioDeviceInfo]:
    """
    Lista exclusivamente dispositivos WASAPI Loopback reales usando la API nativa
    de PyAudioWPatch (get_loopback_device_info_generator y get_default_wasapi_loopback).
    """
    with com_thread_scope():
        pa = _open_pyaudio()
        if pa is None:
            return []
        try:
            wasapi_idx, wasapi_name, def_out_idx, def_in_idx = _get_wasapi_host_info(pa)
            if wasapi_idx is None:
                log_audio("Host API WASAPI no disponible para enumerar loopbacks.", "ERROR")
                return []

            def_lb_raw = _get_default_loopback_raw(pa)
            def_lb_idx = int(def_lb_raw["index"]) if def_lb_raw and "index" in def_lb_raw else None

            loopbacks: list[AudioDeviceInfo] = []
            seen_indices: set[int] = set()

            if hasattr(pa, "get_loopback_device_info_generator"):
                try:
                    for raw in pa.get_loopback_device_info_generator():
                        if not isinstance(raw, dict):
                            continue
                        idx = int(raw.get("index", -1))
                        if idx < 0 or idx in seen_indices:
                            continue
                        if int(raw.get("hostApi", wasapi_idx)) != wasapi_idx:
                            continue
                        if not bool(raw.get("isLoopbackDevice", False)):
                            continue
                        if int(raw.get("maxInputChannels") or 0) <= 0:
                            continue
                        seen_indices.add(idx)
                        loopbacks.append(
                            _build_device_info(
                                raw, idx, wasapi_name, def_out_idx, def_lb_idx, def_in_idx
                            )
                        )
                except Exception as exc:
                    log_audio(
                        f"Error en get_loopback_device_info_generator(): {exc}",
                        "ERROR",
                        exc_info=True,
                    )

            if def_lb_raw is not None and def_lb_idx is not None and def_lb_idx not in seen_indices:
                if int(def_lb_raw.get("maxInputChannels") or 0) > 0:
                    seen_indices.add(def_lb_idx)
                    loopbacks.append(
                        _build_device_info(
                            def_lb_raw, def_lb_idx, wasapi_name, def_out_idx, def_lb_idx, def_in_idx
                        )
                    )

            loopbacks.sort(
                key=lambda d: (
                    not d.is_default_input,
                    d.is_hands_free,
                    d.name.lower(),
                )
            )
            return loopbacks
        finally:
            _close_pyaudio(pa)


def list_input_devices(include_loopbacks: bool = True) -> list[AudioDeviceInfo]:
    """
    Lista las fuentes de captura WASAPI válidas para el motor:
      - Dispositivos WASAPI Loopback (via get_loopback_device_info_generator)
      - Entradas físicas / Cables Virtuales WASAPI (VB-Cable, Voicemeeter, Line-In)
    """
    with com_thread_scope():
        pa = _open_pyaudio()
        if pa is None:
            return []
        try:
            wasapi_idx, wasapi_name, def_out_idx, def_in_idx = _get_wasapi_host_info(pa)
            if wasapi_idx is None:
                return []

            results: list[AudioDeviceInfo] = []
            seen_indices: set[int] = set()

            if include_loopbacks:
                def_lb_raw = _get_default_loopback_raw(pa)
                def_lb_idx = int(def_lb_raw["index"]) if def_lb_raw and "index" in def_lb_raw else None
                if hasattr(pa, "get_loopback_device_info_generator"):
                    try:
                        for raw in pa.get_loopback_device_info_generator():
                            if not isinstance(raw, dict):
                                continue
                            idx = int(raw.get("index", -1))
                            if idx < 0 or idx in seen_indices:
                                continue
                            if int(raw.get("hostApi", wasapi_idx)) != wasapi_idx:
                                continue
                            if not bool(raw.get("isLoopbackDevice", False)):
                                continue
                            if int(raw.get("maxInputChannels") or 0) <= 0:
                                continue
                            seen_indices.add(idx)
                            results.append(
                                _build_device_info(
                                    raw, idx, wasapi_name, def_out_idx, def_lb_idx, def_in_idx
                                )
                            )
                    except Exception as exc:
                        log_audio(f"Error listando loopbacks WASAPI: {exc}", "ERROR", exc_info=True)

            for idx in range(pa.get_device_count()):
                if idx in seen_indices:
                    continue
                try:
                    raw = pa.get_device_info_by_index(idx)
                except Exception as exc:
                    log_audio(f"Error leyendo entrada idx={idx}: {exc}", "WARN")
                    continue
                if int(raw.get("hostApi", -1)) != wasapi_idx:
                    continue
                if bool(raw.get("isLoopbackDevice", False)):
                    continue
                if int(raw.get("maxInputChannels") or 0) <= 0:
                    continue
                seen_indices.add(idx)
                results.append(
                    _build_device_info(raw, idx, wasapi_name, def_out_idx, None, def_in_idx)
                )

            def _priority(d: AudioDeviceInfo) -> tuple[int, int, str]:
                low = d.name.lower()
                if d.is_loopback and d.is_default_input:
                    return (0, 0, low)
                if d.is_loopback:
                    return (1, 1 if d.is_hands_free else 0, low)
                if "cable" in low or "voicemeeter" in low or "virtual" in low:
                    return (2, 0, low)
                return (3, 1 if d.is_hands_free else 0, low)

            results.sort(key=_priority)
            return results
        finally:
            _close_pyaudio(pa)


def resolve_output_device(preferred_name: str = "") -> AudioDeviceInfo | None:
    devices = list_output_devices()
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
    devices = list_output_devices()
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
    loopbacks = list_loopback_devices()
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


def list_virtual_cables() -> dict[str, list[AudioDeviceInfo]]:
    """Lista entradas y salidas WASAPI pertenecientes a cables virtuales (VB-Cable / Voicemeeter)."""
    outputs = [dev for dev in list_output_devices() if is_virtual_audio_cable(dev.name)]
    inputs = [dev for dev in list_input_devices(include_loopbacks=True) if is_virtual_audio_cable(dev.name)]
    return {"inputs": inputs, "outputs": outputs}


def find_loopback_for_endpoint_name(
    endpoint_name: str,
    inputs: list[AudioDeviceInfo] | None = None,
) -> AudioDeviceInfo | None:
    """
    Dado el nombre de un endpoint de reproducción (por ejemplo donde suena Chrome/Edge),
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


def resolve_capture_device(
    preferred_name: str = "",
    preferred_output: AudioDeviceInfo | None = None,
) -> AudioDeviceInfo | None:
    """
    Resuelve la fuente de captura WASAPI (Loopback o Entrada/Cable Virtual).
    Si preferred_name está vacío o en modo automático, prioriza el Loopback WASAPI predeterminado.
    """
    clean = str(preferred_name or "").strip()
    is_auto = (
        not clean
        or clean.lower().startswith("automático")
        or clean.lower() == "auto"
    )

    if not is_auto:
        inputs = list_input_devices(include_loopbacks=True)
        low = clean.lower()
        for dev in inputs:
            if dev.name.lower() == low or dev.capture_label.lower() == low:
                return dev
        for dev in inputs:
            if low in dev.name.lower():
                return dev

    loopbacks = list_loopback_devices()
    for lb in loopbacks:
        if lb.is_default_input:
            return lb
    if loopbacks:
        return loopbacks[0]

    inputs = list_input_devices(include_loopbacks=True)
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


def compute_device_signature() -> tuple[tuple[str, bool, int, bool], ...]:
    """Snapshot ligero de salidas y loopbacks WASAPI para detectar hot-plug."""
    with com_thread_scope():
        outs = tuple(
            (d.name, d.is_default_output, d.default_sample_rate, False)
            for d in list_output_devices()
        )
        lbs = tuple(
            (d.name, d.is_default_input, d.default_sample_rate, True)
            for d in list_loopback_devices()
        )
        return outs + lbs


def log_audio_devices_inventory() -> tuple[list[AudioDeviceInfo], list[AudioDeviceInfo]]:
    """Registra al iniciar la lista completa de salidas y loopbacks WASAPI en audio_engine.log."""
    if pyaudio is None:
        log_audio(
            f"Inventario WASAPI omitido porque PyAudioWPatch falló al importar: {PYAUDIO_IMPORT_ERROR_DETAIL or 'desconocido'}",
            "ERROR",
        )
        return [], []
    outputs = list_output_devices()
    loopbacks = list_loopback_devices()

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
