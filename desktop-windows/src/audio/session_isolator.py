"""
Gestor de restauración segura de sesiones de audio en Windows (pycaw / IAudioSessionManager2).

Importante:
  - En Windows, WASAPI Loopback captura el audio DESPUÉS del mezclador/silenciado por sesión.
    Llamar a SetMute(1) sobre las aplicaciones en el dispositivo de captura apaga el flujo
    del loopback y deja el motor DSP sin señal ("EN ESPERA DE AUDIO").
  - Por diseño, OpenSpeaker EQ PROHÍBE aplicar SetMute(1) sobre el dispositivo de captura.
    apply_isolation() y refresh_isolation() operan como operaciones seguras no destructivas (0).
  - Se conservan restore_all() y emergency_unmute_all() (SetMute(0)) con inicialización COM
    segura (CoInitialize / CoUninitialize) para garantizar la recuperación de sesiones en
    caso de existir silencios previos en el sistema.
"""

from __future__ import annotations

import atexit
import os
from pathlib import Path
import sys
import threading
import traceback
from typing import Any

from audio.device_manager import configure_audio_logger, log_audio
from core.speaker_repository import get_app_data_dir

PYCAW_IMPORT_ERROR_DETAIL: str = ""

try:
    import comtypes  # type: ignore[import-not-found]
    import comtypes.client  # type: ignore[import-not-found]

    if getattr(sys, "frozen", False) and sys.platform == "win32":
        try:
            default_gen = Path(str(getattr(comtypes.client, "gen_dir", "") or ""))
            writable = False
            if str(default_gen):
                try:
                    default_gen.mkdir(parents=True, exist_ok=True)
                    probe = default_gen / ".write_probe"
                    probe.write_text("ok", encoding="utf-8")
                    probe.unlink(missing_ok=True)
                    writable = True
                except OSError:
                    writable = False
            if not writable:
                user_gen_dir = get_app_data_dir() / "comtypes_gen"
                user_gen_dir.mkdir(parents=True, exist_ok=True)
                comtypes.client.gen_dir = str(user_gen_dir)
                import comtypes.gen  # type: ignore[import-not-found]

                gen_paths = getattr(comtypes.gen, "__path__", None)
                if isinstance(gen_paths, list) and str(user_gen_dir) not in gen_paths:
                    gen_paths.append(str(user_gen_dir))
        except Exception as gen_exc:
            log_audio(f"Advertencia configurando comtypes.client.gen_dir: {gen_exc}", "WARN", exc_info=True)

    from pycaw.pycaw import AudioUtilities, ISimpleAudioVolume  # type: ignore[import-not-found]
except Exception as exc:  # pragma: no cover - entorno sin pycaw/comtypes
    PYCAW_IMPORT_ERROR_DETAIL = f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}"
    configure_audio_logger().exception("Fallo importando pycaw/comtypes en session_isolator (%s)", exc)
    comtypes = None  # type: ignore[assignment]
    AudioUtilities = None  # type: ignore[assignment]
    ISimpleAudioVolume = None  # type: ignore[assignment]

_SYSTEM_PROTECTED_PROCESSES: frozenset[str] = frozenset(
    {
        "audiodg.exe",
        "svchost.exe",
        "csrss.exe",
        "wininit.exe",
        "services.exe",
        "lsass.exe",
        "dwm.exe",
    }
)

_ACTIVE_ISOLATORS_LOCK = threading.Lock()
_ACTIVE_ISOLATORS: list["SessionIsolator"] = []


def _com_init() -> bool:
    if comtypes is None or sys.platform != "win32":
        return False
    try:
        comtypes.CoInitialize()
        return True
    except OSError as exc:
        if getattr(exc, "winerror", None) != -2147417850:
            log_audio(f"Advertencia CoInitialize en SessionIsolator: {exc}", "WARN", exc_info=True)
        return False
    except Exception as exc:
        log_audio(f"Error CoInitialize en SessionIsolator: {exc}", "ERROR", exc_info=True)
        return False


def _com_uninit(did_init: bool) -> None:
    if did_init and comtypes is not None and sys.platform == "win32":
        try:
            comtypes.CoUninitialize()
        except Exception as exc:
            log_audio(f"Error CoUninitialize en SessionIsolator: {exc}", "WARN", exc_info=True)


def _is_no_audio_device_com_error(exc: BaseException) -> bool:
    """Detecta COMError -2147023728 (0x80070490, Element not found) en entornos sin dispositivo de audio."""
    not_found_codes = (-2147023728, 0x80070490)
    if getattr(exc, "hresult", None) in not_found_codes:
        return True
    if getattr(exc, "winerror", None) in not_found_codes:
        return True
    args = getattr(exc, "args", ())
    if args and args[0] in not_found_codes:
        return True
    return "-2147023728" in str(exc)


def _should_skip_session(session: Any, own_pid: int) -> tuple[bool, int | None, str]:
    """Determina si una sesión debe quedar intacta (propia o crítica del sistema)."""
    ctl2 = getattr(session, "_ctl", None)
    if ctl2 is not None and hasattr(ctl2, "IsSystemSoundsSession"):
        try:
            if ctl2.IsSystemSoundsSession() == 0:  # S_OK => es sonido del sistema
                return True, None, "SystemSounds"
        except Exception as exc:
            log_audio(f"No se pudo consultar IsSystemSoundsSession: {exc}", "DEBUG")

    proc = getattr(session, "Process", None)
    if proc is None:
        return True, None, ""

    try:
        pid = int(proc.pid)
    except Exception as exc:
        log_audio(f"Sesión sin PID legible: {exc}", "DEBUG")
        return True, None, ""

    if pid <= 4 or pid == own_pid:
        return True, pid, "self"

    try:
        pname = str(proc.name() or "").strip().lower()
    except Exception as exc:
        log_audio(f"No se pudo leer nombre del proceso PID {pid}: {exc}", "DEBUG")
        pname = ""

    if pname in _SYSTEM_PROTECTED_PROCESSES:
        return True, pid, pname

    return False, pid, pname


class SessionIsolator:
    """
    Mantiene compatibilidad de limpieza/desmutado sin aplicar SetMute(1) nunca sobre
    aplicaciones durante la captura WASAPI Loopback.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._own_pid = os.getpid()
        self._isolated_pids: dict[int, str] = {}
        self._active = False
        self._driver_blocks_loopback = False
        with _ACTIVE_ISOLATORS_LOCK:
            _ACTIVE_ISOLATORS.append(self)

    @property
    def is_supported(self) -> bool:
        return AudioUtilities is not None and ISimpleAudioVolume is not None

    @property
    def isolated_count(self) -> int:
        with self._lock:
            return len(self._isolated_pids)

    @property
    def driver_blocks_loopback(self) -> bool:
        with self._lock:
            return self._driver_blocks_loopback

    def set_driver_blocks_loopback(self, blocked: bool) -> None:
        with self._lock:
            self._driver_blocks_loopback = bool(blocked)
            if self._driver_blocks_loopback and self._active:
                self.restore_all()

    def apply_isolation(self) -> int:
        """
        Operación segura sin efecto destructivo: nunca silencia sesiones (SetMute(1) prohibido)
        para no cortar la señal de entrada del WASAPI Loopback.
        """
        with self._lock:
            self._active = False
            self._isolated_pids.clear()
        return 0

    def refresh_isolation(self) -> int:
        """Operación segura sin efecto destructivo; devuelve 0 sesiones silenciadas."""
        return 0

    def restore_all(self, unmute_all_fallback: bool = False) -> int:
        """
        Asegura SetMute(0) en cualquier sesión que hubiera quedado silenciada previamente
        (por compatibilidad/limpieza), inicializando COM en el hilo actual.
        """
        if not self.is_supported:
            with self._lock:
                self._isolated_pids.clear()
                self._active = False
            return 0

        did_init = _com_init()
        restored = 0
        try:
            with self._lock:
                target_pids = set(self._isolated_pids.keys())
                self._active = False
                if not target_pids and not unmute_all_fallback:
                    return 0

                try:
                    sessions = AudioUtilities.GetAllSessions()
                except Exception as exc:
                    if _is_no_audio_device_com_error(exc):
                        log_audio(
                            "Sin dispositivo de audio predeterminado (COMError -2147023728); se omite restore_all.",
                            "INFO",
                        )
                    else:
                        log_audio(
                            f"Error al enumerar sesiones AudioUtilities.GetAllSessions(): {exc}",
                            "WARN",
                            exc_info=True,
                        )
                    sessions = []

                for session in sessions:
                    skip, pid, _pname = _should_skip_session(session, self._own_pid)
                    if skip or pid is None:
                        continue
                    if pid in target_pids or unmute_all_fallback:
                        try:
                            vol = session._ctl.QueryInterface(ISimpleAudioVolume)
                            if int(vol.GetMute()) != 0:
                                vol.SetMute(0, None)
                                restored += 1
                        except Exception as exc:
                            log_audio(f"No se pudo restaurar SetMute(0) en PID {pid}: {exc}", "WARN")
                            continue

                self._isolated_pids.clear()
        finally:
            _com_uninit(did_init)
        return restored

    def dispose(self) -> None:
        try:
            self.restore_all(unmute_all_fallback=True)
        finally:
            with _ACTIVE_ISOLATORS_LOCK:
                if self in _ACTIVE_ISOLATORS:
                    _ACTIVE_ISOLATORS.remove(self)


def emergency_unmute_all() -> None:
    """Hook global para atexit / cierre: garantiza que ninguna sesión quede con SetMute(1)."""
    with _ACTIVE_ISOLATORS_LOCK:
        instances = list(_ACTIVE_ISOLATORS)
    for iso in instances:
        try:
            iso.restore_all(unmute_all_fallback=True)
        except Exception as exc:
            log_audio(f"Error restaurando sesiones en emergency_unmute_all: {exc}", "WARN", exc_info=True)
    if instances:
        return

    if AudioUtilities is None or ISimpleAudioVolume is None:
        return

    did_init = _com_init()
    own_pid = os.getpid()
    try:
        for session in AudioUtilities.GetAllSessions():
            skip, pid, _pname = _should_skip_session(session, own_pid)
            if skip:
                continue
            try:
                vol = session._ctl.QueryInterface(ISimpleAudioVolume)
                if int(vol.GetMute()) != 0:
                    vol.SetMute(0, None)
            except Exception as exc:
                log_audio(f"No se pudo desmutar sesión PID {pid} al cerrar: {exc}", "WARN")
                continue
    except Exception as exc:
        if _is_no_audio_device_com_error(exc):
            log_audio(
                "Sin dispositivo de audio predeterminado en el entorno (COMError -2147023728); se omite emergency_unmute_all.",
                "INFO",
            )
        else:
            log_audio(f"Error global en emergency_unmute_all: {exc}", "WARN", exc_info=True)
    finally:
        _com_uninit(did_init)


def unregister_emergency_unmute_hook() -> None:
    """Desregistra el hook atexit (usado en comprobaciones CLI como --check-audio-deps)."""
    try:
        atexit.unregister(emergency_unmute_all)
    except Exception:
        pass


if os.environ.get("OPENSPEAKER_DISABLE_AUDIO_HOOKS") != "1":
    atexit.register(emergency_unmute_all)
