"""
Punto de entrada principal de OpenSpeaker EQ Desktop (Windows 10/11).

Responsabilidades:
  - Activa nitidez HiDPI nativa (SetProcessDpiAwareness(1)) antes de crear tk.Tk().
  - Procesa argumentos CLI (--link-apo, --unlink-apo, --uninstall-cleanup, --minimized).
  - Garantiza instancia única en Windows mediante Mutex nominal y restaura la ventana activa.
  - Registra excepciones no controladas en %APPDATA%\\OpenSpeakerEQ\\openspeaker_eq.log.
"""

from __future__ import annotations

import argparse
import ctypes
from datetime import datetime
from pathlib import Path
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
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def install_exception_logger() -> None:
    from core.speaker_repository import get_app_data_dir

    log_path = get_app_data_dir() / "openspeaker_eq.log"

    def _excepthook(exc_type, exc_value, exc_tb) -> None:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        formatted = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            existing = ""
            if log_path.exists() and log_path.stat().st_size > 262144:
                existing = ""
            elif log_path.exists():
                existing = log_path.read_text(encoding="utf-8", errors="replace")
            log_path.write_text(
                f"{existing}\n[{timestamp}] ERROR NO CONTROLADO:\n{formatted}\n",
                encoding="utf-8",
                newline="\n",
            )
        except Exception:
            pass
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _excepthook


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
        except Exception:
            pass


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="OpenSpeaker EQ Desktop para Windows")
    parser.add_argument("--minimized", action="store_true", help="Iniciar minimizado en la bandeja del sistema")
    parser.add_argument("--link-apo", action="store_true", help="Vincular archivo Include en Equalizer APO y salir")
    parser.add_argument("--unlink-apo", action="store_true", help="Desvincular Include de Equalizer APO y salir")
    parser.add_argument(
        "--uninstall-cleanup",
        action="store_true",
        help="Limpiar configuración de Equalizer APO durante la desinstalación",
    )
    parser.add_argument("--live-file", default="", help="Ruta alternativa al archivo openspeaker_eq.txt")
    parser.add_argument("--config-dir", default="", help="Ruta alternativa a la carpeta config de Equalizer APO")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    enable_windows_dpi_awareness()
    install_exception_logger()
    args = parse_args(argv)

    live_override = Path(args.live_file) if args.live_file else None
    cfg_override = Path(args.config_dir) if args.config_dir else None

    if args.link_apo:
        from bridge.apo_manager import link_equalizer_apo

        try:
            link_equalizer_apo(config_dir=cfg_override, live_file=live_override)
            return 0
        except Exception as exc:
            if sys.platform == "win32":
                ctypes.windll.user32.MessageBoxW(
                    None,
                    f"No se pudo vincular con Equalizer APO:\n{exc}",
                    "OpenSpeaker EQ",
                    0x10,
                )
            else:
                print(f"Error vinculando Equalizer APO: {exc}", file=sys.stderr)
            return 1

    if args.unlink_apo or args.uninstall_cleanup:
        from bridge.apo_manager import unlink_equalizer_apo

        try:
            unlink_equalizer_apo(config_dir=cfg_override, live_file=live_override)
        except Exception:
            pass
        return 0

    mutex_handle, is_primary = _acquire_single_instance_mutex()
    if not is_primary:
        return 0

    try:
        from ui.main_window import run_desktop_app

        return run_desktop_app(start_minimized=args.minimized)
    finally:
        _release_mutex(mutex_handle)


if __name__ == "__main__":
    raise SystemExit(main())
