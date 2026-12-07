"""
Enumeración en tiempo real de dispositivos WASAPI de salida, loopback y entrada virtual
usando PyAudioWPatch, además de registro de inicio automático en Windows (HKCU\\...\\Run).

Incluye inicialización COM segura para hilos secundarios, filtrado de perfiles Bluetooth
Hands-Free de baja calidad y negociación dinámica de Sample Rate y canales.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
import sys
from typing import Any

try:
    import pyaudiowpatch as pyaudio  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - entorno sin PyAudioWPatch (ej. Linux/CI lint)
    pyaudio = None  # type: ignore[assignment]

try:
    import comtypes  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover
    comtypes = None  # type: ignore[assignment]

if sys.platform == "win32":
    import winreg
else:
    winreg = None  # type: ignore[assignment]

AUTOSTART_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_VALUE_NAME = "OpenSpeakerEQ"


@contextlib.contextmanager
def com_thread_scope():
    """Garantiza CoInitialize() en hilos de trabajo en Windows y CoUninitialize() al salir."""
    did_init = False
    if comtypes is not None and sys.platform == "win32":
        try:
            comtypes.CoInitialize()
            did_init = True
        except Exception:
            pass
    try:
        yield
    finally:
        if did_init and comtypes is not None:
            try:
                comtypes.CoUninitialize()
            except Exception:
                pass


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
        hf = "[Manos Libres] " if self.is_hands_free else ""
        return f"{prefix}{hf}{self.name} ({self.default_sample_rate // 1000} kHz)"


def is_audio_backend_available() -> bool:
    return pyaudio is not None


def _open_pyaudio() -> Any:
    if pyaudio is None:
        return None
    try:
        return pyaudio.PyAudio()
    except Exception:
        return None


def _get_host_api_map(pa: Any) -> tuple[dict[int, str], int | None]:
    api_map: dict[int, str] = {}
    wasapi_idx: int | None = None
    try:
        count = pa.get_host_api_count()
        for idx in range(count):
            info = pa.get_host_api_info_by_index(idx)
            name = str(info.get("name") or "")
            api_map[idx] = name
            if "wasapi" in name.lower():
                wasapi_idx = idx
    except Exception:
        pass
    return api_map, wasapi_idx


def _safe_default_indices(pa: Any, wasapi_idx: int | None) -> tuple[int | None, int | None]:
    def_out: int | None = None
    def_in: int | None = None
    if wasapi_idx is not None:
        try:
            wasapi_info = pa.get_host_api_info_by_index(wasapi_idx)
            raw_out = int(wasapi_info.get("defaultOutputDevice", -1))
            raw_in = int(wasapi_info.get("defaultInputDevice", -1))
            def_out = raw_out if raw_out >= 0 else None
            def_in = raw_in if raw_in >= 0 else None
        except Exception:
            pass
    if def_out is None:
        try:
            def_out = int(pa.get_default_output_device_info()["index"])
        except Exception:
            pass
    if def_in is None:
        try:
            def_in = int(pa.get_default_input_device_info()["index"])
        except Exception:
            pass
    return def_out, def_in


def _build_device_info(
    raw: dict[str, Any],
    idx: int,
    api_map: dict[int, str],
    def_out: int | None,
    def_in: int | None,
) -> AudioDeviceInfo:
    host_idx = int(raw.get("hostApi", -1))
    host_name = api_map.get(host_idx, "Windows Audio")
    is_wasapi = "wasapi" in host_name.lower()
    is_loopback = bool(raw.get("isLoopbackDevice", False))
    raw_sr = raw.get("defaultSampleRate")
    try:
        sr = int(round(float(raw_sr))) if raw_sr else 48000
    except Exception:
        sr = 48000
    if sr <= 0:
        sr = 48000

    name = str(raw.get("name") or f"Dispositivo {idx}").strip()
    is_hf = is_low_quality_bluetooth(name)

    return AudioDeviceInfo(
        index=idx,
        name=name,
        max_input_channels=int(raw.get("maxInputChannels") or 0),
        max_output_channels=int(raw.get("maxOutputChannels") or 0),
        default_sample_rate=sr,
        host_api_name=host_name,
        is_wasapi=is_wasapi,
        is_loopback=is_loopback,
        is_default_output=(idx == def_out and not is_hf),
        is_default_input=(idx == def_in),
        is_hands_free=is_hf,
    )


def list_output_devices() -> list[AudioDeviceInfo]:
    """Lista las bocinas y salidas físicas activas (priorizando WASAPI y filtrando Hands-Free)."""
    with com_thread_scope():
        pa = _open_pyaudio()
        if pa is None:
            return []
        try:
            api_map, wasapi_idx = _get_host_api_map(pa)
            def_out, def_in = _safe_default_indices(pa, wasapi_idx)
            wasapi_devs: list[AudioDeviceInfo] = []
            other_devs: list[AudioDeviceInfo] = []

            for idx in range(pa.get_device_count()):
                try:
                    raw = pa.get_device_info_by_index(idx)
                except Exception:
                    continue
                if int(raw.get("maxOutputChannels") or 0) <= 0:
                    continue
                if bool(raw.get("isLoopbackDevice", False)):
                    continue
                info = _build_device_info(raw, idx, api_map, def_out, def_in)
                if info.is_wasapi:
                    wasapi_devs.append(info)
                else:
                    other_devs.append(info)

            devices = wasapi_devs if wasapi_devs else other_devs
            # Ordenar: 1º No Manos-Libres, 2º Predeterminado, 3º Alfabético
            devices.sort(
                key=lambda d: (
                    d.is_hands_free,
                    not d.is_default_output,
                    d.name.lower(),
                )
            )
            return devices
        finally:
            try:
                pa.terminate()
            except Exception:
                pass


def list_input_devices(include_loopbacks: bool = True) -> list[AudioDeviceInfo]:
    """Lista dispositivos de captura o cables virtuales (VB-Cable, Voicemeeter, Loopback) para Modo B."""
    with com_thread_scope():
        pa = _open_pyaudio()
        if pa is None:
            return []
        try:
            api_map, wasapi_idx = _get_host_api_map(pa)
            def_out, def_in = _safe_default_indices(pa, wasapi_idx)
            devices: list[AudioDeviceInfo] = []
            seen_keys: set[tuple[str, bool, bool]] = set()

            for idx in range(pa.get_device_count()):
                try:
                    raw = pa.get_device_info_by_index(idx)
                except Exception:
                    continue
                if int(raw.get("maxInputChannels") or 0) <= 0:
                    continue
                is_loop = bool(raw.get("isLoopbackDevice", False))
                if is_loop and not include_loopbacks:
                    continue
                info = _build_device_info(raw, idx, api_map, def_out, def_in)
                # Evitar duplicados MME/DirectSound cuando ya existe versión WASAPI
                if not info.is_wasapi and wasapi_idx is not None:
                    continue
                key = (info.name.lower(), info.is_wasapi, info.is_loopback)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                devices.append(info)

            def _priority(d: AudioDeviceInfo) -> tuple[int, str]:
                low = d.name.lower()
                if "cable" in low or "voicemeeter" in low or "virtual" in low:
                    return (0, low)
                if d.is_loopback:
                    return (1, low)
                if "stereo mix" in low or "mezcla" in low:
                    return (2, low)
                return (3, low)

            devices.sort(key=_priority)
            return devices
        finally:
            try:
                pa.terminate()
            except Exception:
                pass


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


def find_loopback_for_output(output_device: AudioDeviceInfo | None = None) -> AudioDeviceInfo | None:
    """
    Localiza el flujo WASAPI Loopback asociado al dispositivo de salida activo
    para Captura Global Inteligente (Modo A).
    """
    with com_thread_scope():
        pa = _open_pyaudio()
        if pa is None:
            return None
        try:
            api_map, wasapi_idx = _get_host_api_map(pa)
            def_out, def_in = _safe_default_indices(pa, wasapi_idx)

            target_name = output_device.name.lower() if output_device else ""
            if output_device is not None and hasattr(pa, "get_wasapi_loopback_analogs"):
                try:
                    for lb in pa.get_wasapi_loopback_analogs():
                        lb_name = str(lb.get("name") or "").lower()
                        if target_name and target_name in lb_name:
                            return _build_device_info(lb, int(lb["index"]), api_map, def_out, def_in)
                except Exception:
                    pass

            # Recorrido directo por todos los dispositivos con isLoopbackDevice=True
            loopbacks: list[AudioDeviceInfo] = []
            for idx in range(pa.get_device_count()):
                try:
                    raw = pa.get_device_info_by_index(idx)
                except Exception:
                    continue
                if bool(raw.get("isLoopbackDevice", False)) and int(raw.get("maxInputChannels") or 0) > 0:
                    info = _build_device_info(raw, idx, api_map, def_out, def_in)
                    loopbacks.append(info)

            if target_name:
                for lb in loopbacks:
                    if target_name in lb.name.lower() or lb.name.lower().replace(" [loopback]", "") == target_name:
                        return lb

            if hasattr(pa, "get_default_wasapi_loopback"):
                try:
                    raw_def = pa.get_default_wasapi_loopback()
                    if raw_def:
                        return _build_device_info(raw_def, int(raw_def["index"]), api_map, def_out, def_in)
                except Exception:
                    pass

            return loopbacks[0] if loopbacks else None
        finally:
            try:
                pa.terminate()
            except Exception:
                pass


def compute_device_signature() -> tuple[tuple[str, bool, int], ...]:
    """Snapshot ligero de salidas activas para detectar conexión/desconexión Bluetooth o USB."""
    with com_thread_scope():
        return tuple((d.name, d.is_default_output, d.default_sample_rate) for d in list_output_devices())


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
                    pass
        return True
    except OSError:
        return False
