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
import faulthandler
import os
from pathlib import Path
import signal
import sys
import threading
import traceback

# Asegurar imports absolutos desde desktop-windows/src tanto en desarrollo como en PyInstaller
_SRC_DIR = Path(__file__).resolve().parent
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

_CRASH_LOG_HANDLE = None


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
            if sys.stderr is not None:
                try:
                    sys.stderr.write(f"[OpenSpeakerEQ] Advertencia DPI awareness: {exc}\n")
                except OSError:
                    pass


def enable_crash_faulthandler() -> Path | None:
    """
    Habilita faulthandler hacia %APPDATA%\\OpenSpeakerEQ\\crash.log con all_threads=True.
    Totalmente seguro bajo PyInstaller --windowed donde sys.stderr puede ser None.
    """
    global _CRASH_LOG_HANDLE
    from core.speaker_repository import get_app_data_dir

    app_dir = get_app_data_dir()
    os.makedirs(app_dir, exist_ok=True)
    crash_log_path = app_dir / "crash.log"
    try:
        if _CRASH_LOG_HANDLE is None or getattr(_CRASH_LOG_HANDLE, "closed", True):
            _CRASH_LOG_HANDLE = open(crash_log_path, "a", encoding="utf-8", errors="replace", buffering=1)
        faulthandler.enable(file=_CRASH_LOG_HANDLE, all_threads=True)
        return crash_log_path
    except Exception:
        return None


def _append_crash_record(source: str, formatted_tb: str) -> None:
    from core.speaker_repository import get_app_data_dir

    app_dir = get_app_data_dir()
    os.makedirs(app_dir, exist_ok=True)
    crash_log_path = app_dir / "crash.log"
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        with open(crash_log_path, "a", encoding="utf-8", errors="replace", newline="\n") as fh:
            fh.write(f"[{timestamp}] {source}:\n{formatted_tb}\n")
    except OSError as exc:
        if sys.stderr is not None:
            try:
                sys.stderr.write(f"[OpenSpeakerEQ] No se pudo escribir crash.log: {exc}\n")
            except OSError:
                pass


def install_exception_logger(enable_unmute_hook: bool = True) -> None:
    from audio.device_manager import configure_audio_logger, log_audio
    from core.speaker_repository import get_app_data_dir

    app_dir = get_app_data_dir()
    os.makedirs(app_dir, exist_ok=True)
    configure_audio_logger()
    enable_crash_faulthandler()

    def _excepthook(exc_type, exc_value, exc_tb) -> None:
        if enable_unmute_hook:
            try:
                from audio.session_isolator import emergency_unmute_all

                emergency_unmute_all()
            except Exception as exc:
                log_audio(f"Error en emergency_unmute_all durante excepthook: {exc}", "ERROR", exc_info=True)

        formatted = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        log_audio(f"Excepción fatal no controlada: {exc_value}\n{formatted}", "CRITICAL")
        _append_crash_record("EXCEPCION_PRINCIPAL", formatted)
        if sys.stderr is not None:
            try:
                sys.__excepthook__(exc_type, exc_value, exc_tb)
            except Exception:
                pass

    def _thread_excepthook(args: threading.ExceptHookArgs) -> None:
        thr_name = getattr(getattr(args, "thread", None), "name", "Thread")
        formatted = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
        log_audio(f"Excepción no controlada en hilo '{thr_name}': {args.exc_value}\n{formatted}", "CRITICAL")
        _append_crash_record(f"EXCEPCION_HILO ({thr_name})", formatted)

    sys.excepthook = _excepthook
    threading.excepthook = _thread_excepthook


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
            if sys.stderr is not None:
                try:
                    sys.stderr.write(f"[OpenSpeakerEQ] Error liberando mutex: {exc}\n")
                except OSError:
                    pass


def _ensure_cli_console_streams() -> None:
    """En binarios --windowed de Windows, intenta adjuntar consola si stdout/stderr son None."""
    if sys.platform != "win32":
        return
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        attached = bool(ctypes.windll.kernel32.AttachConsole(-1))
        if attached:
            if sys.stdout is None:
                sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
            if sys.stderr is None:
                sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
    except OSError:
        pass


def _emit_cli_line(text: str, error: bool = False) -> None:
    stream = sys.stderr if error else sys.stdout
    if stream is not None:
        try:
            stream.write(text + "\n")
            stream.flush()
        except OSError:
            pass


def run_audio_deps_self_check() -> int:
    """
    Autocomprobación CLI (--check-audio-deps) para validar dependencias nativas
    dentro del ejecutable empaquetado sin abrir la interfaz Tkinter.
    """
    _ensure_cli_console_streams()
    from audio.device_manager import configure_audio_logger, get_audio_engine_log_path, log_audio

    logger = configure_audio_logger()
    log_audio("=== Ejecutando autocomprobación --check-audio-deps ===", "INFO")

    try:
        import numpy  # type: ignore[import-not-found]
        import pyaudiowpatch  # type: ignore[import-not-found]
        import pycaw  # type: ignore[import-not-found]
        from pycaw.pycaw import AudioUtilities, ISimpleAudioVolume  # type: ignore[import-not-found]
        import comtypes  # type: ignore[import-not-found]
        import pystray  # type: ignore[import-not-found]
        from PIL import Image, ImageDraw  # type: ignore[import-not-found]

        if sys.platform == "win32":
            import pystray._win32  # type: ignore[import-not-found]  # noqa: F401

        pyaudio_cls = getattr(pyaudiowpatch, "PyAudio", None)
        if not callable(pyaudio_cls):
            raise RuntimeError("pyaudiowpatch.PyAudio no es accesible o no es invocable.")

        wasapi_const = getattr(pyaudiowpatch, "paWASAPI", None)
        if wasapi_const is None:
            raise RuntimeError("pyaudiowpatch.paWASAPI no está disponible en el binario nativo.")

        if AudioUtilities is None or ISimpleAudioVolume is None:
            raise RuntimeError("pycaw.pycaw no expuso AudioUtilities/ISimpleAudioVolume.")

        # Validar también que los módulos internos de OpenSpeaker EQ cargaron los backends sin error
        from audio import device_manager, dsp_engine, dual_sync, session_isolator
        from core.eq_calculator import FIXED_BIQUAD_SLOT_COUNT, build_biquad_chain, calculate_dsp_profile
        from core.speaker_repository import SpeakerRepository, resolve_resource_path

        if not device_manager.is_audio_backend_available():
            raise RuntimeError(
                f"device_manager no pudo cargar pyaudiowpatch: {device_manager.IMPORT_ERROR_DETAIL}"
            )
        if dsp_engine.np is None or dsp_engine.pyaudio is None:
            raise RuntimeError(
                f"dsp_engine no pudo cargar backends nativos: {dsp_engine.IMPORT_ERROR_DETAIL}"
            )
        if dual_sync.np is None:
            raise RuntimeError("audio.dual_sync no pudo acceder a NumPy para retardo/DriftLock.")
        if session_isolator.PYCAW_IMPORT_ERROR_DETAIL:
            raise RuntimeError(
                f"session_isolator no pudo cargar pycaw/comtypes: {session_isolator.PYCAW_IMPORT_ERROR_DETAIL}"
            )
        session_isolator.unregister_emergency_unmute_hook()

        repo = SpeakerRepository()
        if not repo.catalog_speakers:
            raise RuntimeError("El catálogo de bocinas está vacío.")
        speakers_file = resolve_resource_path("data/speakers.json")
        if not speakers_file or not speakers_file.is_file():
            raise RuntimeError("No se resolvió data/speakers.json en el paquete.")

        dsp_profile = calculate_dsp_profile(
            repo.catalog_speakers[0],
            preset_id="flat_target",
            placement_mode="wall",
            notch_filters=[{"fc": 250.0, "gain_db": -3.0, "q": 6.0}],
            mono_mode=True,
        )
        chain = build_biquad_chain(dsp_profile, fs=48000.0)
        proc = dsp_engine.BiquadBlockProcessor(sample_rate_hz=48000.0)
        proc.update_chain(chain, bypassed=False)
        loaded_stages = len(proc._snapshot.stages)
        if loaded_stages != FIXED_BIQUAD_SLOT_COUNT or loaded_stages != len(chain.get("biquads") or []):
            raise RuntimeError(
                f"Cadena Biquad inconsistente: {loaded_stages} etapas cargadas vs {FIXED_BIQUAD_SLOT_COUNT} esperadas"
            )

        # Verificar FFT (RTA) y RingBufferDelayLine / DriftLockController
        fft_test = numpy.fft.rfft(numpy.hanning(dsp_engine.RTA_FFT_SIZE).astype(numpy.float32))
        if len(fft_test) != (dsp_engine.RTA_FFT_SIZE // 2 + 1):
            raise RuntimeError("numpy.fft.rfft devolvió longitud inesperada para RTA.")
        delay_line = dual_sync.RingBufferDelayLine(sample_rate_hz=48000, max_block=1024)
        delay_line.set_delay_ms(45.5)
        pulse_blk = dual_sync.generate_sync_pulse_stereo(512, sample_rate_hz=48000)
        delayed_blk = delay_line.process(pulse_blk)
        if delayed_blk is None or delayed_blk.shape != pulse_blk.shape:
            raise RuntimeError("RingBufferDelayLine falló procesando bloque estéreo de prueba.")
        drift = dual_sync.DriftLockController(sample_rate_hz=48000)
        drift_ratio = drift.update(2200.0)
        if not (dual_sync.MIN_DRIFT_RATIO <= drift_ratio <= dual_sync.MAX_DRIFT_RATIO):
            raise RuntimeError(f"DriftLockController fuera de rango seguro: {drift_ratio}")

        from core import APP_VERSION

        summary_lines = [
            f"AUDIO DEPS OK (OpenSpeaker EQ v{APP_VERSION}):",
            f"  python        : {sys.version.split()[0]} ({sys.executable})",
            f"  numpy         : {getattr(numpy, '__version__', 'N/D')} -> {getattr(numpy, '__file__', 'N/D')}",
            f"  pyaudiowpatch : {getattr(pyaudiowpatch, '__version__', 'N/D')} -> {getattr(pyaudiowpatch, '__file__', 'N/D')}",
            f"  pyaudiowpatch.PyAudio : {pyaudio_cls!r} (paWASAPI={wasapi_const})",
            f"  pycaw         : {getattr(pycaw, '__version__', 'N/D')} -> {getattr(pycaw, '__file__', 'N/D')}",
            f"  comtypes      : {getattr(comtypes, '__version__', 'N/D')} -> {getattr(comtypes, '__file__', 'N/D')}",
            f"  pystray       : {getattr(pystray, '__file__', 'N/D')}",
            f"  Pillow        : {getattr(Image, '__file__', 'N/D')} ({ImageDraw.__name__})",
            f"  speakers.json : {speakers_file} ({len(repo.catalog_speakers)} perfiles, {loaded_stages} etapas DSP)",
            f"  dual_sync     : RingBufferDelayLine + DriftLock ±0.15 % (ratio={drift_ratio:.6f}) + rfft ({len(fft_test)} bins)",
            f"  audio_log     : {get_audio_engine_log_path()}",
        ]
        report = "\n".join(summary_lines)
        _emit_cli_line(report, error=False)
        log_audio(report, "INFO")
        return 0
    except Exception as exc:
        tb = traceback.format_exc()
        err_report = f"AUDIO DEPS ERROR: {type(exc).__name__}: {exc}\n{tb}"
        _emit_cli_line(err_report, error=True)
        logger.exception("Fallo en autocomprobación --check-audio-deps")
        return 1


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="OpenSpeaker EQ Desktop autónomo para Windows 10/11")
    parser.add_argument(
        "--minimized",
        action="store_true",
        help="Iniciar minimizado en la bandeja del sistema",
    )
    parser.add_argument(
        "--check-audio-deps",
        action="store_true",
        help="Verificar importación nativa de numpy, pyaudiowpatch, pycaw y comtypes sin abrir GUI",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.check_audio_deps:
        os.environ["OPENSPEAKER_DISABLE_AUDIO_HOOKS"] = "1"
        install_exception_logger(enable_unmute_hook=False)
        return run_audio_deps_self_check()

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
