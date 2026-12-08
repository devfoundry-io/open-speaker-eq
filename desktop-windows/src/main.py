"""
Punto de entrada principal de OpenSpeaker EQ Desktop (Windows 10/11).

Responsabilidades:
  - Activa nitidez HiDPI nativa (SetProcessDpiAwareness(1)) antes de crear tk.Tk().
  - Inicializa de inmediato %APPDATA%\\OpenSpeakerEQ\\audio_engine.log y registra
    el inventario completo de dispositivos WASAPI de salida y loopback al arrancar.
  - Garantiza instancia única en Windows mediante Mutex nominal y restaura la ventana activa.
  - Registra atexit, manejadores de señal y excepthook para limpiar recursos y registrar
    cualquier excepción no controlada sin fallos silenciosos.
"""

from __future__ import annotations

import argparse
import atexit
import ctypes
from datetime import datetime
import os
from pathlib import Path
import signal
import sys
import traceback

# Asegurar imports absolutos desde desktop-windows/src tanto en desarrollo como en PyInstaller
_SRC_DIR = Path(__file__).resolve().parent
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))


def enable_windows_dpi_awareness() -> None:
    """Activa escalado DPI nítido antes de inicializar Tkinter en pantallas 1080p/HiDPI."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (OSError, AttributeError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (OSError, AttributeError) as exc:
            sys.stderr.write(f"[OpenSpeakerEQ] Advertencia DPI awareness: {exc}\n")


def install_exception_logger() -> None:
    from audio.device_manager import configure_audio_logger, log_audio
    from audio.session_isolator import emergency_unmute_all
    from core.speaker_repository import get_app_data_dir

    app_dir = get_app_data_dir()
    os.makedirs(app_dir, exist_ok=True)
    configure_audio_logger()
    crash_log_path = app_dir / "openspeaker_eq.log"

    def _excepthook(exc_type, exc_value, exc_tb) -> None:
        try:
            emergency_unmute_all()
        except Exception as exc:
            log_audio(f"Error en emergency_unmute_all durante excepthook: {exc}", "ERROR", exc_info=True)

        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        formatted = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        log_audio(f"Excepción fatal no controlada: {exc_value}\n{formatted}", "CRITICAL")

        try:
            existing = ""
            if crash_log_path.exists() and crash_log_path.stat().st_size <= 262144:
                existing = crash_log_path.read_text(encoding="utf-8", errors="replace")
            crash_log_path.write_text(
                f"{existing}\n[{timestamp}] ERROR NO CONTROLADO:\n{formatted}\n",
                encoding="utf-8",
                newline="\n",
            )
        except OSError as exc:
            sys.stderr.write(f"[OpenSpeakerEQ] No se pudo escribir openspeaker_eq.log: {exc}\n")
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _excepthook


def _install_signal_handlers() -> None:
    from audio.device_manager import log_audio
    from audio.session_isolator import emergency_unmute_all

    def _on_signal(_signum, _frame) -> None:
        try:
            emergency_unmute_all()
        except Exception as exc:
            log_audio(f"Error en emergency_unmute_all por señal: {exc}", "WARN", exc_info=True)
        raise SystemExit(0)

    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _on_signal)
            except (ValueError, OSError) as exc:
                log_audio(f"No se pudo registrar señal {sig_name}: {exc}", "WARN")


def _acquire_single_instance_mutex():
    if sys.platform != "win32":
        return None, True
    mutex_name = "Local\\OpenSpeakerEQ_SingleInstance_Mutex"
    handle = ctypes.windll.kernel32.CreateMutexW(None, False, mutex_name)
    last_err = ctypes.windll.kernel32.GetLastError()
    if handle and last_err == 183:  # ERROR_ALREADY_EXISTS
        hwnd = ctypes.windll.user32.FindWindowW(None, "OpenSpeaker EQ")
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            ctypes.windll.user32.SetForegroundWindow(hwnd)
        ctypes.windll.kernel32.CloseHandle(handle)
        return None, False
    return handle, True


def _release_mutex(handle) -> None:
    if sys.platform == "win32" and handle:
        try:
            ctypes.windll.kernel32.CloseHandle(handle)
        except OSError as exc:
            sys.stderr.write(f"[OpenSpeakerEQ] Error liberando mutex: {exc}\n")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="OpenSpeaker EQ Desktop autónomo para Windows 10/11")
    parser.add_argument(
        "--minimized",
        action="store_true",
        help="Iniciar minimizado en la bandeja del sistema",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    enable_windows_dpi_awareness()
    install_exception_logger()

    from audio.device_manager import log_audio, log_audio_devices_inventory
    from audio.session_isolator import emergency_unmute_all

    log_audio("=== Iniciando OpenSpeaker EQ Desktop ===", "INFO")
    try:
        log_audio_devices_inventory()
    except Exception as exc:
        log_audio(f"Fallo enumerando inventario WASAPI inicial: {exc}", "ERROR", exc_info=True)

    atexit.register(emergency_unmute_all)
    _install_signal_handlers()
    args = parse_args(argv)

    mutex_handle, is_primary = _acquire_single_instance_mutex()
    if not is_primary:
        log_audio("Instancia secundaria detectada; restaurando ventana principal y saliendo.", "INFO")
        return 0

    try:
        from ui.main_window import run_desktop_app

        return run_desktop_app(start_minimized=args.minimized)
    finally:
        try:
            emergency_unmute_all()
        finally:
            _release_mutex(mutex_handle)


if __name__ == "__main__":
    raise SystemExit(main())
