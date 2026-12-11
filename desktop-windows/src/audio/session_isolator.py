"""
Gestor de diagnóstico de sesiones de audio y restauración segura en Windows (pycaw / IAudioSessionManager2).

Importante:
  - En Windows, WASAPI Loopback captura el audio DESPUÉS del mezclador/silenciado por sesión.
    Llamar a SetMute(1) sobre las aplicaciones en el dispositivo de captura apaga el flujo
    del loopback y deja el motor DSP sin señal ("EN ESPERA DE AUDIO").
  - Por diseño, OpenSpeaker EQ PROHÍBE aplicar SetMute(1) sobre el dispositivo de captura.
    apply_isolation() y refresh_isolation() operan como operaciones seguras no destructivas (0).
  - Además, inspecciona todos los dispositivos de reproducción activos en Windows con pycaw para
    detectar navegadores web (Chrome, Edge, Firefox, Brave, Opera, Vivaldi, Arc, etc.),
    diagnosticar si el navegador reproduce directo a la salida física o en otro endpoint distinto
    al origen Loopback, y proponer soluciones guiadas (VB-Cable, segundo dispositivo o Sincronizar Origen).
"""

from __future__ import annotations

import atexit
import os
from pathlib import Path
import sys
import threading
import traceback
from typing import Any

from audio.device_manager import (
    configure_audio_logger,
    find_loopback_for_endpoint_name,
    is_virtual_audio_cable,
    log_audio,
    normalize_endpoint_name,
)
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

    try:
        from pycaw.pycaw import AudioSession, IAudioSessionManager2  # type: ignore[import-not-found]
    except Exception:  # pragma: no cover - versiones de pycaw sin símbolos auxiliares
        AudioSession = None  # type: ignore[assignment]
        IAudioSessionManager2 = None  # type: ignore[assignment]
except Exception as exc:  # pragma: no cover - entorno sin pycaw/comtypes
    PYCAW_IMPORT_ERROR_DETAIL = f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}"
    configure_audio_logger().exception("Fallo importando pycaw/comtypes en session_isolator (%s)", exc)
    comtypes = None  # type: ignore[assignment]
    AudioUtilities = None  # type: ignore[assignment]
    ISimpleAudioVolume = None  # type: ignore[assignment]
    AudioSession = None  # type: ignore[assignment]
    IAudioSessionManager2 = None  # type: ignore[assignment]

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

BROWSER_PROCESS_MAP: dict[str, str] = {
    "chrome.exe": "Google Chrome",
    "msedge.exe": "Microsoft Edge",
    "firefox.exe": "Mozilla Firefox",
    "brave.exe": "Brave",
    "opera.exe": "Opera",
    "opera_gx.exe": "Opera GX",
    "operagx.exe": "Opera GX",
    "vivaldi.exe": "Vivaldi",
    "arc.exe": "Arc",
    "waterfox.exe": "Waterfox",
    "floorp.exe": "Floorp",
    "librewolf.exe": "LibreWolf",
    "chromium.exe": "Chromium",
    "thorium.exe": "Thorium",
    "spotify.exe": "Spotify",
    "vlc.exe": "VLC Media Player",
}


def _resolve_friendly_app_name(proc: Any, session: Any, low_name: str) -> str:
    """
    Resuelve el nombre amigable de navegador o reproductor multimedia.
    Distingue Opera GX de Opera normal inspeccionando proc.exe(), proc.cmdline() y DisplayName
    de manera totalmente segura frente a AccessDenied o mocks simples.
    """
    friendly = BROWSER_PROCESS_MAP.get(low_name, low_name)
    if low_name != "opera.exe":
        return friendly

    probes: list[str] = []
    try:
        exe_attr = getattr(proc, "exe", None)
        if callable(exe_attr):
            exe_val = str(exe_attr() or "")
            if exe_val:
                probes.append(exe_val)
        elif isinstance(exe_attr, str) and exe_attr:
            probes.append(exe_attr)
    except Exception:
        pass

    try:
        cmd_attr = getattr(proc, "cmdline", None)
        if callable(cmd_attr):
            cmd_val = cmd_attr()
            if isinstance(cmd_val, (list, tuple)):
                probes.append(" ".join(str(x) for x in cmd_val))
            elif cmd_val:
                probes.append(str(cmd_val))
    except Exception:
        pass

    try:
        disp = getattr(session, "DisplayName", None)
        if disp:
            probes.append(str(disp))
    except Exception:
        pass

    ctl = getattr(session, "_ctl", None)
    if ctl is not None and hasattr(ctl, "GetDisplayName"):
        try:
            ctl_disp = ctl.GetDisplayName()
            if ctl_disp:
                probes.append(str(ctl_disp))
        except Exception:
            pass

    joined = " ".join(probes).lower()
    if "opera gx" in joined or "operagx" in joined or "opera_gx" in joined:
        return "Opera GX"
    return "Opera"

_ACTIVE_ISOLATORS_LOCK = threading.Lock()
_ACTIVE_ISOLATORS: list["SessionIsolator"] = []


def _com_init() -> bool:
    if comtypes is None or sys.platform != "win32":
        return False
    try:
        comtypes.CoInitialize()
        return True
    except OSError as exc:
        win_err = getattr(exc, "winerror", None)
        hr_err = getattr(exc, "hresult", None)
        if win_err not in (-2147417850, 0x80010106) and hr_err not in (-2147417850, 0x80010106):
            log_audio(f"Advertencia CoInitialize en SessionIsolator: {exc}", "DEBUG")
        return False
    except Exception as exc:
        log_audio(f"Error CoInitialize en SessionIsolator: {exc}", "DEBUG")
        return False


def _com_uninit(did_init: bool) -> None:
    if did_init and comtypes is not None and sys.platform == "win32":
        try:
            comtypes.CoUninitialize()
        except Exception as exc:
            log_audio(f"Error CoUninitialize en SessionIsolator: {exc}", "DEBUG")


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


def _extract_session_record(session: Any, endpoint_name: str, own_pid: int) -> dict[str, Any] | None:
    """Convierte un AudioSession de pycaw (o objeto equivalente en pruebas) a diccionario uniforme."""
    proc = getattr(session, "Process", None)
    if proc is None:
        return None
    try:
        pid = int(proc.pid)
    except Exception:
        return None
    if pid <= 4 or pid == own_pid:
        return None
    try:
        raw_name = str(proc.name() or "").strip()
    except Exception:
        raw_name = ""
    low_name = raw_name.lower()
    if low_name not in BROWSER_PROCESS_MAP:
        return None

    state_val = getattr(session, "State", None)
    if state_val is None:
        ctl = getattr(session, "_ctl", None)
        if ctl is not None and hasattr(ctl, "GetState"):
            try:
                state_val = int(ctl.GetState())
            except Exception:
                state_val = 1
    try:
        state_int = int(state_val) if state_val is not None else 1
    except (TypeError, ValueError):
        state_int = 1

    # En WASAPI IAudioSessionControl::GetState -> 0=Inactive, 1=Active, 2=Expired
    if state_int == 2:
        return None
    is_active = state_int == 1

    is_muted = False
    volume = 1.0
    ctl = getattr(session, "_ctl", None)
    vol_iface = getattr(session, "SimpleAudioVolume", None)
    if vol_iface is None and ctl is not None and ISimpleAudioVolume is not None:
        try:
            vol_iface = ctl.QueryInterface(ISimpleAudioVolume)
        except Exception:
            vol_iface = None
    if vol_iface is not None:
        try:
            is_muted = bool(int(vol_iface.GetMute()) != 0)
            volume = float(vol_iface.GetMasterVolume())
        except Exception:
            pass

    friendly_name = _resolve_friendly_app_name(proc, session, low_name)

    return {
        "process_name": low_name,
        "browser_name": friendly_name,
        "pid": pid,
        "endpoint_name": str(endpoint_name or "Dispositivo predeterminado"),
        "state": state_int,
        "is_active": is_active,
        "is_muted": is_muted,
        "volume": round(volume, 3),
    }


def _enumerate_sessions_all_endpoints(default_endpoint_name: str = "") -> list[tuple[str, Any]]:
    """
    Enumera pares (endpoint_friendly_name, session) en todos los dispositivos de reproducción
    activos de Windows mediante AudioUtilities.GetDeviceEnumerator().
    Si la plataforma o mock no expone enumerador completo, cae al listado global GetAllSessions().
    """
    if AudioUtilities is None:
        return []

    collected: list[tuple[str, Any]] = []
    if (
        sys.platform == "win32"
        and IAudioSessionManager2 is not None
        and AudioSession is not None
        and comtypes is not None
        and hasattr(AudioUtilities, "GetDeviceEnumerator")
    ):
        try:
            enumerator = AudioUtilities.GetDeviceEnumerator()
            collection = enumerator.EnumAudioEndpoints(0, 1)  # eRender=0, DEVICE_STATE_ACTIVE=1
            count = int(collection.GetCount())
            for idx in range(count):
                imm_dev = collection.Item(idx)
                friendly = ""
                try:
                    dev_wrap = AudioUtilities.CreateDevice(imm_dev)
                    friendly = str(getattr(dev_wrap, "FriendlyName", "") or "").strip()
                except Exception:
                    friendly = ""
                if not friendly:
                    try:
                        friendly = str(imm_dev.GetId())
                    except Exception:
                        friendly = f"Salida WASAPI #{idx + 1}"

                try:
                    iface = imm_dev.Activate(IAudioSessionManager2._iid_, comtypes.CLSCTX_ALL, None)
                    mgr = iface.QueryInterface(IAudioSessionManager2)
                    sess_enum = mgr.GetSessionEnumerator()
                    sess_count = int(sess_enum.GetCount())
                    for s_idx in range(sess_count):
                        ctl = sess_enum.GetSession(s_idx)
                        sess_obj = AudioSession(ctl)
                        collected.append((friendly, sess_obj))
                except Exception as ep_exc:
                    if not _is_no_audio_device_com_error(ep_exc):
                        log_audio(f"Error inspeccionando sesiones en '{friendly}': {ep_exc}", "DEBUG")
            if collected:
                return collected
        except Exception as exc:
            if _is_no_audio_device_com_error(exc):
                return []
            log_audio(f"Fallback a GetAllSessions() tras error enumerando endpoints: {exc}", "DEBUG")

    try:
        fallback_ep = default_endpoint_name or "Dispositivo predeterminado de Windows"
        if hasattr(AudioUtilities, "GetSpeakers"):
            try:
                spk = AudioUtilities.GetSpeakers()
                if spk is not None:
                    wrapped = AudioUtilities.CreateDevice(spk)
                    fn = str(getattr(wrapped, "FriendlyName", "") or "").strip()
                    if fn:
                        fallback_ep = fn
            except Exception:
                pass
        return [(fallback_ep, sess) for sess in AudioUtilities.GetAllSessions()]
    except Exception as exc:
        if _is_no_audio_device_com_error(exc):
            return []
        log_audio(f"Error enumerando sesiones globales AudioUtilities.GetAllSessions(): {exc}", "WARN")
        return []


def scan_browser_sessions(
    include_inactive: bool = False,
    default_endpoint_name: str = "",
) -> list[dict[str, Any]]:
    """
    Escanea sesiones activas de navegadores web (Chrome, Edge, Firefox, Brave, Opera, etc.)
    en todos los dispositivos de salida de Windows bajo scope COM seguro.
    Nunca modifica mute ni volumen de ninguna aplicación.
    """
    if AudioUtilities is None:
        return []

    did_init = _com_init()
    own_pid = os.getpid()
    records: list[dict[str, Any]] = []
    seen_keys: set[tuple[int, str]] = set()
    try:
        for ep_name, sess in _enumerate_sessions_all_endpoints(default_endpoint_name=default_endpoint_name):
            rec = _extract_session_record(sess, ep_name, own_pid)
            if rec is None:
                continue
            if not include_inactive and not rec["is_active"]:
                continue
            dedup_key = (int(rec["pid"]), normalize_endpoint_name(rec["endpoint_name"]))
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)
            records.append(rec)
    except Exception as exc:
        if not _is_no_audio_device_com_error(exc):
            log_audio(f"Error transitorio COM escaneando sesiones de navegadores: {exc}", "DEBUG")
    finally:
        _com_uninit(did_init)
    return records


def diagnose_browser_routing(
    capture_name: str,
    output_name: str,
    *,
    same_endpoint_conflict: bool = False,
    origin_has_signal: bool | None = None,
    sessions: list[dict[str, Any]] | None = None,
    available_inputs: list[Any] | None = None,
    available_outputs: list[Any] | None = None,
) -> dict[str, Any]:
    """
    Compara los dispositivos donde suenan navegadores/reproductores (Chrome, Edge, Firefox,
    Brave, Opera GX, Vivaldi, Arc, Spotify, VLC) frente al Origen y Salida DSP.
    Detecta de forma precisa por qué una app sale sin ecualización y propone acciones concretas.
    """
    norm_cap = normalize_endpoint_name(capture_name)
    norm_out = normalize_endpoint_name(output_name)
    browser_sessions = (
        list(sessions)
        if sessions is not None
        else scan_browser_sessions(include_inactive=False, default_endpoint_name=output_name)
    )
    active_browsers = [s for s in browser_sessions if s.get("is_active", True)]

    has_virtual_cable = False
    if available_outputs:
        has_virtual_cable = any(is_virtual_audio_cable(getattr(d, "name", str(d))) for d in available_outputs)
    if not has_virtual_cable and available_inputs:
        has_virtual_cable = any(is_virtual_audio_cable(getattr(d, "name", str(d))) for d in available_inputs)

    browsers_on_capture: list[dict[str, Any]] = []
    browsers_direct_to_output: list[dict[str, Any]] = []
    browsers_other_endpoint: list[dict[str, Any]] = []

    for sess in active_browsers:
        ep_norm = normalize_endpoint_name(str(sess.get("endpoint_name") or ""))
        if not ep_norm:
            browsers_other_endpoint.append(sess)
            continue
        vb_bridge = "cable input" in ep_norm and "cable output" in norm_cap
        on_cap = bool(
            norm_cap
            and (ep_norm == norm_cap or norm_cap in ep_norm or ep_norm in norm_cap or vb_bridge)
        )
        on_out = bool(norm_out and (ep_norm == norm_out or norm_out in ep_norm or ep_norm in norm_out))

        if on_out:
            browsers_direct_to_output.append(sess)
        elif on_cap:
            browsers_on_capture.append(sess)
        else:
            browsers_other_endpoint.append(sess)

    recommended_capture_name: str | None = None
    can_sync_capture = False
    candidate_mismatch_pool = browsers_other_endpoint or (
        [] if same_endpoint_conflict else [s for s in browsers_direct_to_output if not norm_cap]
    )
    for sess in candidate_mismatch_pool:
        ep = str(sess.get("endpoint_name") or "")
        ep_norm = normalize_endpoint_name(ep)
        if ep_norm and norm_out and ep_norm == norm_out:
            continue
        if available_inputs is not None:
            matched = find_loopback_for_endpoint_name(ep, inputs=available_inputs)
            if matched is not None and normalize_endpoint_name(matched.name) != norm_out:
                recommended_capture_name = matched.name
                can_sync_capture = True
                break
        elif ep and ep_norm != norm_out:
            recommended_capture_name = ep
            can_sync_capture = True
            break

    unique_labels: list[str] = []
    for sess in active_browsers:
        lbl = f"{sess['browser_name']} -> {sess['endpoint_name']}"
        if lbl not in unique_labels:
            unique_labels.append(lbl)

    detected_apps = sorted({str(s.get("browser_name") or "") for s in active_browsers if s.get("browser_name")})

    if same_endpoint_conflict:
        status = "bypassing_eq_same_endpoint"
        headline = "Conflicto de ruta: Origen y Salida son el mismo dispositivo"
        if browsers_direct_to_output:
            names = ", ".join(sorted({s["browser_name"] for s in browsers_direct_to_output}))
            detail = (
                f"{names} suena directo en '{output_name}'. El motor no procesa para evitar eco infinito. "
                "Usa Cable Virtual (VB-Cable) o pon el navegador en otra salida y elige tu salida aquí."
            )
        else:
            detail = (
                f"El origen '{capture_name or output_name}' y la salida apuntan al mismo endpoint. "
                "Enruta Windows/Navegador a CABLE Input (VB-Cable) o a una salida distinta a tu bocina/audífono."
            )
    elif browsers_direct_to_output:
        status = "bypassing_eq_direct_output"
        names = ", ".join(sorted({s["browser_name"] for s in browsers_direct_to_output}))
        ep_list = ", ".join(sorted({str(s["endpoint_name"]) for s in browsers_direct_to_output}))
        signal_prefix = "Sin señal en el Origen — " if origin_has_signal is False else ""
        headline = f"{signal_prefix}{names} está saliendo por {ep_list} (sin EQ)"
        if has_virtual_cable:
            detail = (
                f"{signal_prefix}{names} está saliendo directo por '{ep_list}' en lugar del Origen '{capture_name}'. "
                "Abre el Mezclador de Apps de Windows y envía la app a CABLE Input (VB-Cable)."
            )
        else:
            detail = (
                f"{signal_prefix}{names} está saliendo por '{ep_list}' (directo al hardware, sin pasar por el filtro). "
                "Envía la app a Realtek/otro dispositivo en 'Mezclador de Apps de Windows' o instala VB-Cable."
            )
    elif browsers_other_endpoint and not browsers_on_capture:
        status = "device_mismatch"
        ep_list = ", ".join(sorted({str(s["endpoint_name"]) for s in browsers_other_endpoint}))
        names = ", ".join(sorted({s["browser_name"] for s in browsers_other_endpoint}))
        signal_prefix = "Sin señal en el Origen — " if origin_has_signal is False else ""
        headline = f"{signal_prefix}{names} está saliendo por {ep_list}"
        if can_sync_capture and recommended_capture_name:
            detail = (
                f"{signal_prefix}{names} envía audio a '{ep_list}', pero el Origen del motor es '{capture_name}'. "
                f"Pulsa 'Sincronizar Navegador' para capturar '{recommended_capture_name}'."
            )
        else:
            detail = (
                f"{signal_prefix}{names} envía audio a '{ep_list}', distinto al Origen '{capture_name}'. "
                "Cambia el Origen WASAPI al dispositivo donde suena la app o usa Mezclador de Apps de Windows."
            )
    elif browsers_on_capture:
        status = "ok"
        names = ", ".join(sorted({s["browser_name"] for s in browsers_on_capture}))
        headline = f"Audio web ecualizado: {names}"
        detail = f"Capturando {names} desde '{capture_name}' y enviando EQ en vivo hacia '{output_name}'."
    else:
        status = "no_browser_audio"
        headline = "Sin señal activa en navegadores/apps detectadas"
        detail = (
            "Reproduce audio en Chrome, Edge, Firefox, Brave, Opera GX, Spotify o VLC. "
            "Si ya suena sin EQ, redirige la app en 'Mezclador de Apps de Windows' hacia CABLE Input o la salida de Origen."
        )

    return {
        "status": status,
        "ok": status in ("ok", "no_browser_audio"),
        "headline": headline,
        "summary": headline,
        "detail": detail,
        "capture_name": capture_name,
        "output_name": output_name,
        "has_virtual_cable": has_virtual_cable,
        "can_sync_capture": can_sync_capture,
        "recommended_capture_name": recommended_capture_name,
        "origin_has_signal": origin_has_signal,
        "detected_apps": detected_apps,
        "active_browser_count": len(active_browsers),
        "browsers_on_capture_count": len(browsers_on_capture),
        "browsers_direct_output_count": len(browsers_direct_to_output),
        "browsers_mismatch_count": len(browsers_other_endpoint),
        "direct_output_browsers": browsers_direct_to_output,
        "offending_browsers": browsers_direct_to_output + browsers_other_endpoint,
        "session_labels": unique_labels,
        "sessions": active_browsers,
    }


class SessionIsolator:
    """
    Mantiene restauración no destructiva (SetMute(0) únicamente) y diagnóstico en vivo de
    sesiones de navegadores web para garantizar que su audio pase por OpenSpeaker EQ.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._own_pid = os.getpid()
        self._isolated_pids: dict[int, str] = {}
        self._active = False
        self._driver_blocks_loopback = False
        self._last_browser_diagnostics: dict[str, Any] = diagnose_browser_routing(
            "", "", sessions=[]
        )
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

    @property
    def last_browser_diagnostics(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._last_browser_diagnostics)

    def set_driver_blocks_loopback(self, blocked: bool) -> None:
        with self._lock:
            self._driver_blocks_loopback = bool(blocked)
            if self._driver_blocks_loopback and self._active:
                self.restore_all()

    def scan_browser_sessions(
        self,
        include_inactive: bool = False,
        default_endpoint_name: str = "",
    ) -> list[dict[str, Any]]:
        return scan_browser_sessions(
            include_inactive=include_inactive,
            default_endpoint_name=default_endpoint_name,
        )

    def get_browser_diagnostics(
        self,
        capture_name: str,
        output_name: str,
        *,
        same_endpoint_conflict: bool = False,
        origin_has_signal: bool | None = None,
        available_inputs: list[Any] | None = None,
        available_outputs: list[Any] | None = None,
    ) -> dict[str, Any]:
        sessions = self.scan_browser_sessions(
            include_inactive=False,
            default_endpoint_name=output_name,
        )
        diag = diagnose_browser_routing(
            capture_name,
            output_name,
            same_endpoint_conflict=same_endpoint_conflict,
            origin_has_signal=origin_has_signal,
            sessions=sessions,
            available_inputs=available_inputs,
            available_outputs=available_outputs,
        )
        with self._lock:
            self._last_browser_diagnostics = diag
        return diag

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
