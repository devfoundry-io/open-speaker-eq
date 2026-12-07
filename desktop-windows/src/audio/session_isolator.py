"""
Aislador seguro de sesiones de audio de Windows (pycaw / IAudioSessionManager2).

Propósito en Modo A (Captura Global Inteligente):
  - Silencia temporalmente (SetMute(1)) las sesiones de otras aplicaciones activas
    en el endpoint físico para evitar doble audio o eco mientras OpenSpeakerEQ.exe
    procesa y reproduce el audio ya ecualizado.
  - Nunca silencia el propio PID de OpenSpeakerEQ.exe ni los sonidos del sistema.
  - Detecta si el controlador silencia el loopback en hardware o software, evitando
    dejar la PC en silencio absoluto mediante detección de energía y auto-restauración.
  - Garantiza restauración inmediata (SetMute(0)) al pulsar BYPASS A/B, detener
    el motor, cambiar de dispositivo o cerrar/fallar mediante atexit y try/finally.
"""

from __future__ import annotations

import atexit
import os
import sys
import threading
from typing import Any

try:
    import comtypes  # type: ignore[import-not-found]
    from pycaw.pycaw import AudioUtilities, ISimpleAudioVolume  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - entorno sin pycaw/comtypes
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
    except Exception:
        # Si ya estaba inicializado en otro modo (MTA/STA), continúa de forma segura
        return False


def _com_uninit(did_init: bool) -> None:
    if did_init and comtypes is not None and sys.platform == "win32":
        try:
            comtypes.CoUninitialize()
        except Exception:
            pass


def _should_skip_session(session: Any, own_pid: int) -> tuple[bool, int | None, str]:
    """Determina si una sesión debe quedar intacta (propia o crítica del sistema)."""
    try:
        ctl2 = getattr(session, "_ctl", None)
        if ctl2 is not None and hasattr(ctl2, "IsSystemSoundsSession"):
            try:
                if ctl2.IsSystemSoundsSession() == 0:  # S_OK => es sonido del sistema
                    return True, None, "SystemSounds"
            except Exception:
                pass
    except Exception:
        pass

    proc = getattr(session, "Process", None)
    if proc is None:
        return True, None, ""

    try:
        pid = int(proc.pid)
    except Exception:
        return True, None, ""

    if pid <= 4 or pid == own_pid:
        return True, pid, "self"

    try:
        pname = str(proc.name() or "").strip().lower()
    except Exception:
        pname = ""

    if pname in _SYSTEM_PROTECTED_PROCESSES:
        return True, pid, pname

    return False, pid, pname


class SessionIsolator:
    """Administra el aislamiento temporal de sesiones de Windows con recuperación garantizada."""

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
        """Marca si el controlador de audio silencia el endpoint loopback al aplicar SetMute."""
        with self._lock:
            self._driver_blocks_loopback = bool(blocked)
            if self._driver_blocks_loopback and self._active:
                self.restore_all()

    def apply_isolation(self) -> int:
        """
        Silencia temporalmente sesiones de otras apps que actualmente tienen sonido activo.
        Ignora el propio proceso y sonidos críticos del sistema.
        Si se detectó que el controlador bloquea loopback, omite el silenciado para no cortar el audio.
        """
        if not self.is_supported:
            return 0

        with self._lock:
            if self._driver_blocks_loopback:
                return 0

        did_init = _com_init()
        count = 0
        try:
            with self._lock:
                self._active = True
                sessions = AudioUtilities.GetAllSessions()
                for session in sessions:
                    skip, pid, pname = _should_skip_session(session, self._own_pid)
                    if skip or pid is None:
                        continue
                    try:
                        vol = session._ctl.QueryInterface(ISimpleAudioVolume)
                        current_mute = int(vol.GetMute())
                        if current_mute == 0:
                            vol.SetMute(1, None)
                            self._isolated_pids[pid] = pname
                            count += 1
                        elif pid in self._isolated_pids:
                            count += 1
                    except Exception:
                        continue
        except Exception:
            pass
        finally:
            _com_uninit(did_init)
        return count

    def refresh_isolation(self) -> int:
        """Silencia nuevas apps que empiecen a reproducir mientras el Modo A está activo."""
        with self._lock:
            if not self._active or self._driver_blocks_loopback:
                return 0
        return self.apply_isolation()

    def restore_all(self, unmute_all_fallback: bool = False) -> int:
        """
        Restaura SetMute(0) en todas las sesiones previamente silenciadas por OpenSpeaker EQ.
        Si unmute_all_fallback=True (apagado de emergencia), asegura SetMute(0) incluso si
        el registro interno fue limpiado, ignorando errores individuales.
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
                try:
                    sessions = AudioUtilities.GetAllSessions()
                except Exception:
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
                        except Exception:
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
    """Hook global para atexit / excepciones fatales: nunca dejar Windows sin sonido."""
    with _ACTIVE_ISOLATORS_LOCK:
        instances = list(_ACTIVE_ISOLATORS)
    for iso in instances:
        try:
            iso.restore_all(unmute_all_fallback=True)
        except Exception:
            pass
    if instances:
        return
    # Respaldo directo si no quedaron instancias registradas
    if AudioUtilities is None or ISimpleAudioVolume is None:
        return
    did_init = _com_init()
    own_pid = os.getpid()
    try:
        for session in AudioUtilities.GetAllSessions():
            skip, _pid, _pname = _should_skip_session(session, own_pid)
            if skip:
                continue
            try:
                vol = session._ctl.QueryInterface(ISimpleAudioVolume)
                if int(vol.GetMute()) != 0:
                    vol.SetMute(0, None)
            except Exception:
                continue
    except Exception:
        pass
    finally:
        _com_uninit(did_init)


atexit.register(emergency_unmute_all)
