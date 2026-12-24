"""
Motor DSP autónomo en tiempo real para Windows 10/11 (WASAPI + Biquad IIR nativo v2.0).

Arquitectura Zero-Allocation y de baja latencia sin Equalizer APO ni SetMute(1):
  - Captura WASAPI Loopback / Entrada mediante PyAudioWPatch con stream_callback
    no bloqueante conectado a queue.Queue(maxsize=6) y búferes preasignados.
  - Negociación automática de frecuencia y formato (192000 -> 48000/44100 Hz,
    paFloat32 -> paInt16) y remuestreo limpio si in_sr != out_sr.
  - Cadena DSP fija de 26 etapas Biquad (C-BLAS float64 + buffers reutilizados):
      Pre-Gain -> HPF 24 dB/oct -> 10 Bandas ISO + Notch + Boundary + Fit + Sibilancia ->
      Crossfeed <700 Hz -> Enrutamiento L/R (Mono -3 dB / Balance / Swap / Polaridad) ->
      Compresor -> Sleep/Loudness Trim -> Limitador Anti-Clipping.
  - Salida Dual Sincronizada (Bocina A + Bocina B) con RingBufferDelayLine,
    DriftLockController (±0.15 %), recuperación tolerante ante desconexión de B y
    Pulso de Sincronía Rápida de 10 s.
  - Verificación real de delta DSP en tiempo real (eq_delta_db), diagnóstico en vivo de
    sesiones de navegadores web (pycaw) y analizador RTA FFT bajo demanda (0 % CPU oculto).
"""

from __future__ import annotations

from dataclasses import dataclass
import inspect
import math
import queue
import re
import threading
import time
import traceback
from typing import Any, Callable, Sequence

from audio.device_manager import (
    IMPORT_ERROR_DETAIL as DEVICE_IMPORT_ERROR_DETAIL,
    PORTAUDIO_LOCK,
    AudioDeviceInfo,
    are_same_physical_endpoint,
    clear_wasapi_device_cache,
    com_thread_scope,
    configure_audio_logger,
    find_loopback_for_endpoint_name,
    find_non_colliding_capture_device,
    get_audio_engine_log_path,
    is_physical_output_device,
    is_single_output_environment,
    is_virtual_device,
    list_input_devices,
    list_output_devices,
    log_audio,
    mark_portaudio_stream_active,
    mark_portaudio_stream_inactive,
    resolve_capture_device,
    resolve_live_device_index,
    resolve_output_device,
    resolve_secondary_output_device,
)
from audio.dual_sync import (
    DUAL_SPATIAL_MODES,
    MAX_DUAL_DELAY_MS,
    DriftLockController,
    DualSyncProfileStore,
    RingBufferDelayLine,
    apply_dual_spatial_and_trim,
    estimate_initial_dual_delay_ms,
    generate_sync_pulse_stereo,
    resolve_dual_output_routing,
)
from audio.session_isolator import SessionIsolator, diagnose_browser_routing
from core.eq_calculator import (
    DEFAULT_SAMPLE_RATE_HZ,
    IDENTITY_BIQUAD,
    MONO_SUM_GAIN,
    build_biquad_chain,
    clamp,
)

NUMPY_IMPORT_ERROR_DETAIL: str = ""
NUMPY_IMPORT_TRACEBACK: str = ""
SCIPY_IMPORT_ERROR_DETAIL: str = ""
PYAUDIO_IMPORT_ERROR_DETAIL: str = ""
PYAUDIO_IMPORT_TRACEBACK: str = ""

try:
    import numpy as np  # type: ignore[import-not-found]
except Exception as exc:  # pragma: no cover - respaldo para validación sin numpy o DLL faltante
    np = None  # type: ignore[assignment]
    NUMPY_IMPORT_ERROR_DETAIL = f"{type(exc).__name__}: {exc}"
    NUMPY_IMPORT_TRACEBACK = traceback.format_exc()
    configure_audio_logger().exception(
        "Fallo importando numpy en dsp_engine (%s)", NUMPY_IMPORT_ERROR_DETAIL
    )

try:
    from scipy import signal as scipy_signal  # type: ignore[import-not-found]
except Exception as exc:  # pragma: no cover - respaldo FIR sinc puro en NumPy si falta scipy
    scipy_signal = None  # type: ignore[assignment]
    SCIPY_IMPORT_ERROR_DETAIL = f"{type(exc).__name__}: {exc}"

try:
    import pyaudiowpatch as pyaudio  # type: ignore[import-not-found]
except Exception as exc:  # pragma: no cover - respaldo para validación sin PyAudioWPatch o DLL faltante
    pyaudio = None  # type: ignore[assignment]
    PYAUDIO_IMPORT_ERROR_DETAIL = f"{type(exc).__name__}: {exc}"
    PYAUDIO_IMPORT_TRACEBACK = traceback.format_exc()
    configure_audio_logger().exception(
        "Fallo importando pyaudiowpatch en dsp_engine (%s)", PYAUDIO_IMPORT_ERROR_DETAIL
    )

_engine_import_parts = [
    p
    for p in (
        f"numpy -> {NUMPY_IMPORT_ERROR_DETAIL}" if NUMPY_IMPORT_ERROR_DETAIL else "",
        f"pyaudiowpatch -> {PYAUDIO_IMPORT_ERROR_DETAIL}"
        if PYAUDIO_IMPORT_ERROR_DETAIL
        else (f"device_manager: {DEVICE_IMPORT_ERROR_DETAIL}" if DEVICE_IMPORT_ERROR_DETAIL else ""),
    )
    if p
]
IMPORT_ERROR_DETAIL: str = " | ".join(_engine_import_parts)

SUBBLOCK_SIZE = 128
RTA_FFT_SIZE = 1024
RTA_BIN_COUNT = 32
MAX_OUTPUT_BUFFER_MS = 75.0

__all__ = [
    "BiquadBlockProcessor",
    "IMPORT_ERROR_DETAIL",
    "MAX_OUTPUT_BUFFER_MS",
    "NUMPY_IMPORT_ERROR_DETAIL",
    "NativeDspEngine",
    "PYAUDIO_IMPORT_ERROR_DETAIL",
    "RTA_BIN_COUNT",
    "RTA_FFT_SIZE",
    "SCIPY_IMPORT_ERROR_DETAIL",
    "SUBBLOCK_SIZE",
    "get_audio_engine_log_path",
    "log_audio",
    "resample_audio_block",
]


def _stereo_rms_zero_alloc(arr: Any) -> float:
    """Calcula el valor RMS estéreo sin asignar arreglos temporales en el hilo de audio."""
    if np is None or arr is None or arr.size == 0:
        return 0.0
    if arr.ndim == 2:
        sq_sum = float(np.einsum("ij,ij->", arr, arr, dtype=np.float64))
    else:
        flat = arr.ravel()
        sq_sum = float(np.einsum("i,i->", flat, flat, dtype=np.float64))
    return math.sqrt(max(0.0, sq_sum / float(arr.size)))


def _rms_to_dbfs(rms_linear: float, floor_db: float = -96.0) -> float:
    """Convierte RMS lineal a dBFS con piso configurable (por defecto -96.0 dBFS)."""
    min_lin = 10.0 ** (floor_db / 20.0)
    return max(floor_db, 20.0 * math.log10(max(min_lin, float(rms_linear))))


def _bytes_to_stereo_float32(raw_bytes: bytes, channels: int, is_float32: bool) -> Any:
    """Convierte audio PCM (float32 o int16) de N canales a matriz estéreo contigua (N, 2) float32."""
    if np is None or not raw_bytes:
        return None
    ch = max(1, int(channels))
    sample_width = 4 if is_float32 else 2
    frame_bytes = ch * sample_width
    usable_len = (len(raw_bytes) // frame_bytes) * frame_bytes
    if usable_len <= 0:
        return np.zeros((0, 2), dtype=np.float32)

    if is_float32:
        raw = np.frombuffer(raw_bytes, dtype=np.float32, count=usable_len // 4)
    else:
        raw = (np.frombuffer(raw_bytes, dtype=np.int16, count=usable_len // 2).astype(np.float32) / 32768.0)

    n_frames = len(raw) // ch
    if n_frames <= 0:
        return np.zeros((0, 2), dtype=np.float32)

    frames = raw[: n_frames * ch].reshape(n_frames, ch)
    if ch == 1:
        mono = frames[:, 0]
        stereo = np.column_stack((mono, mono)).astype(np.float32, copy=False)
    elif ch == 2:
        stereo = np.ascontiguousarray(frames, dtype=np.float32)
    elif ch >= 6:
        # Downmix multicanal limpio a estéreo (5.1, 7.1 u otros)
        left = frames[:, 0] + 0.7071 * frames[:, 2] + 0.7071 * frames[:, 4]
        right = frames[:, 1] + 0.7071 * frames[:, 2] + 0.7071 * frames[:, 5]
        if ch >= 8:
            left = left + 0.5 * frames[:, 6]
            right = right + 0.5 * frames[:, 7]
        stereo = np.column_stack((left * 0.7071, right * 0.7071)).astype(np.float32, copy=False)
    elif ch == 4:
        left = 0.7071 * (frames[:, 0] + frames[:, 2])
        right = 0.7071 * (frames[:, 1] + frames[:, 3])
        stereo = np.column_stack((left, right)).astype(np.float32, copy=False)
    else:
        left = frames[:, 0] + (0.7071 * frames[:, 2] if ch > 2 else 0.0)
        right = frames[:, 1] + (0.7071 * frames[:, 2] if ch > 2 else 0.0)
        stereo = np.column_stack((left * 0.85, right * 0.85)).astype(np.float32, copy=False)

    if not np.all(np.isfinite(stereo)):
        stereo = np.nan_to_num(stereo, nan=0.0, posinf=1.0, neginf=-1.0)
    return np.ascontiguousarray(np.clip(stereo, -1.0, 1.0), dtype=np.float32)


def _stereo_float32_to_output_bytes(stereo: Any, out_channels: int, is_float32: bool) -> bytes:
    """Adapta matriz estéreo (M, 2) float32 al conteo exacto de canales y formato de salida."""
    if np is None or stereo is None or stereo.shape[0] == 0:
        return b""
    clean_stereo = stereo
    if not np.all(np.isfinite(clean_stereo)):
        clean_stereo = np.nan_to_num(clean_stereo, nan=0.0, posinf=1.0, neginf=-1.0)
    ch = max(1, int(out_channels))
    n_frames = clean_stereo.shape[0]
    if ch == 1:
        out_arr = np.mean(clean_stereo, axis=1, keepdims=True)
    elif ch == 2:
        out_arr = clean_stereo
    else:
        out_arr = np.zeros((n_frames, ch), dtype=np.float32)
        out_arr[:, 0] = clean_stereo[:, 0]
        out_arr[:, 1] = clean_stereo[:, 1]

    if is_float32:
        return np.ascontiguousarray(np.clip(out_arr, -1.0, 1.0), dtype=np.float32).tobytes()
    scaled = np.clip(out_arr * 32767.0, -32768.0, 32767.0).astype(np.int16)
    return np.ascontiguousarray(scaled).tobytes()


def _build_lowpass_sinc_kernel(ratio: float, num_taps: int = 49) -> Any:
    """Construye un kernel FIR paso-bajo Hamming-sinc normalizado para anti-aliasing al submuestrear."""
    half = num_taps // 2
    n = np.arange(num_taps, dtype=np.float64) - float(half)
    fc = max(0.02, min(0.45, 0.45 * float(ratio)))
    kernel = np.where(n == 0.0, 2.0 * fc, np.sin(2.0 * math.pi * fc * n) / (math.pi * n))
    win = np.hamming(num_taps)
    kernel = kernel * win
    total = float(np.sum(kernel))
    if abs(total) > 1e-9:
        kernel = kernel / total
    return kernel.astype(np.float64)


def resample_audio_block(stereo: Any, in_sr: int, out_sr: int, scratch: Any = None) -> Any:
    """
    Remuestreo polifásico de alta fidelidad (scipy.signal.resample_poly reducido con gcd)
    con respaldo FIR Sinc anti-aliasing puro en NumPy cuando scipy no está presente.
    """
    if np is None or stereo is None or stereo.shape[0] == 0:
        return stereo
    src_sr = max(8000, int(in_sr or 48000))
    dst_sr = max(8000, int(out_sr or 48000))
    if src_sr == dst_sr:
        return np.ascontiguousarray(stereo, dtype=np.float32)

    g = math.gcd(src_sr, dst_sr)
    up = dst_sr // g
    down = src_sr // g
    n_in = int(stereo.shape[0])
    n_out = max(1, int(math.ceil((n_in * up) / down))) if (n_in * up) % down == 0 else max(
        1, int(round((n_in * up) / down))
    )

    if scipy_signal is not None:
        arr_f32 = np.ascontiguousarray(stereo, dtype=np.float32)
        resampled = scipy_signal.resample_poly(
            arr_f32, up, down, axis=0, window=("kaiser", 5.0), padtype="line"
        )
        if not np.all(np.isfinite(resampled)):
            resampled = np.nan_to_num(resampled, nan=0.0, posinf=1.0, neginf=-1.0)
        resampled = np.clip(resampled, -1.0, 1.0).astype(np.float32, copy=False)
        m = int(resampled.shape[0])
        if scratch is not None and scratch.shape[0] >= m:
            np.copyto(scratch[:m], resampled)
            return scratch[:m]
        return np.ascontiguousarray(resampled, dtype=np.float32)

    # Respaldo puro NumPy: filtro anti-aliasing paso-bajo cuando down > up + interpolación/diezmado exacto
    work = np.ascontiguousarray(stereo, dtype=np.float64)
    if down > up and n_in >= 8:
        taps = min(49, n_in if n_in % 2 == 1 else n_in - 1)
        if taps >= 5:
            kernel = _build_lowpass_sinc_kernel(float(dst_sr) / float(src_sr), num_taps=taps)
            pad = taps // 2
            filt = np.empty_like(work)
            for ch in range(2):
                padded = np.pad(work[:, ch], (pad, pad), mode="edge")
                filt[:, ch] = np.convolve(padded, kernel, mode="valid")
            work = filt

    if up == 1 and n_in % down == 0:
        decimated = work[::down, :]
        out_f32 = np.clip(decimated, -1.0, 1.0).astype(np.float32, copy=False)
        m = int(out_f32.shape[0])
        if scratch is not None and scratch.shape[0] >= m:
            np.copyto(scratch[:m], out_f32)
            return scratch[:m]
        return np.ascontiguousarray(out_f32, dtype=np.float32)

    x_in = np.arange(n_in, dtype=np.float64)
    x_out = np.arange(n_out, dtype=np.float64) * (float(n_in) / float(n_out))
    r_l = np.interp(x_out, x_in, work[:, 0])
    r_r = np.interp(x_out, x_in, work[:, 1])
    if scratch is not None and scratch.shape[0] >= n_out:
        scratch[:n_out, 0] = np.clip(r_l, -1.0, 1.0).astype(np.float32)
        scratch[:n_out, 1] = np.clip(r_r, -1.0, 1.0).astype(np.float32)
        return scratch[:n_out]
    return np.ascontiguousarray(np.clip(np.column_stack((r_l, r_r)), -1.0, 1.0), dtype=np.float32)


def _resample_stereo(stereo: Any, in_sr: int, out_sr: int, scratch: Any = None) -> Any:
    """Alias compatible hacia resample_audio_block."""
    return resample_audio_block(stereo, in_sr, out_sr, scratch=scratch)


class _StereoByteFifoBuffer:
    """
    Búfer FIFO acotado (< 80 ms) para desacoplar la captura del playback WASAPI sin
    deriva acumulada, cámara lenta ni chasquidos.
    """

    def __init__(self, max_latency_ms: float = MAX_OUTPUT_BUFFER_MS) -> None:
        self._lock = threading.Lock()
        self._buf = bytearray()
        self._max_latency_ms = clamp(float(max_latency_ms), 25.0, 79.0)
        self._sample_rate = 48000
        self._channels = 2
        self._sample_width = 4
        self._frame_bytes = 8
        self._max_bytes = self._compute_max_bytes()

    def _compute_max_bytes(self) -> int:
        max_frames = max(1024, int((self._max_latency_ms / 1000.0) * self._sample_rate))
        return max_frames * self._frame_bytes

    def configure(self, sample_rate_hz: int, channels: int, is_float32: bool, max_latency_ms: float = MAX_OUTPUT_BUFFER_MS) -> None:
        with self._lock:
            self._sample_rate = max(8000, int(sample_rate_hz or 48000))
            self._channels = max(1, int(channels or 2))
            self._sample_width = 4 if is_float32 else 2
            self._frame_bytes = self._channels * self._sample_width
            self._max_latency_ms = clamp(float(max_latency_ms), 25.0, 79.0)
            self._max_bytes = self._compute_max_bytes()
            self._buf.clear()

    def clear(self) -> None:
        with self._lock:
            self._buf.clear()

    def write(self, data: bytes) -> None:
        if not data:
            return
        with self._lock:
            self._buf.extend(data)
            excess = len(self._buf) - self._max_bytes
            if excess > 0:
                # Alinear descarte a límites exactos de trama para no desfasar canales L/R
                aligned = ((excess + self._frame_bytes - 1) // self._frame_bytes) * self._frame_bytes
                del self._buf[: min(len(self._buf), aligned)]

    def read(self, expected_bytes: int) -> bytes:
        with self._lock:
            avail = len(self._buf)
            if avail >= expected_bytes:
                chunk = bytes(self._buf[:expected_bytes])
                del self._buf[:expected_bytes]
                return chunk
            if avail > 0:
                have = bytes(self._buf)
                self._buf.clear()
                return have + (b"\x00" * (expected_bytes - avail))
            return b"\x00" * expected_bytes

    def get_latency_ms(self) -> float:
        with self._lock:
            if self._frame_bytes <= 0 or self._sample_rate <= 0:
                return 0.0
            frames = len(self._buf) / float(self._frame_bytes)
            return round((frames * 1000.0) / float(self._sample_rate), 2)


def _generate_pink_noise_stereo(
    num_frames: int,
    sample_rate_hz: int = 48000,
    seed: int = 42,
) -> Any:
    """Genera ruido rosa suave estéreo en NumPy mediante filtro Paul Kellet (-16 dBFS, fades 50 ms)."""
    if np is None or num_frames <= 0:
        return None
    safe_sr = max(8000, int(sample_rate_hz or 48000))
    rng = np.random.default_rng(seed)
    white = rng.standard_normal((num_frames, 2), dtype=np.float64)

    pink = np.zeros_like(white)
    for ch in range(2):
        w = white[:, ch]
        b0 = b1 = b2 = b3 = b4 = b5 = b6 = 0.0
        out_ch = pink[:, ch]
        for i in range(num_frames):
            wi = float(w[i])
            b0 = 0.99886 * b0 + wi * 0.0555179
            b1 = 0.99332 * b1 + wi * 0.0750759
            b2 = 0.96900 * b2 + wi * 0.1538520
            b3 = 0.86650 * b3 + wi * 0.3104856
            b4 = 0.55000 * b4 + wi * 0.5329522
            b5 = -0.7616 * b5 - wi * 0.0168980
            out_ch[i] = b0 + b1 + b2 + b3 + b4 + b5 + b6 + wi * 0.5362
            b6 = wi * 0.115926

    target_rms = 10.0 ** (-16.0 / 20.0)
    rms = float(np.sqrt(np.mean(pink * pink)))
    if rms > 1e-8:
        pink = pink * (target_rms / rms)
    fade_len = min(num_frames // 4, max(1, int(round(0.050 * safe_sr))))
    if fade_len > 1:
        ramp = np.linspace(0.0, 1.0, fade_len, dtype=np.float64)[:, None]
        pink[:fade_len, :] *= ramp
        pink[-fade_len:, :] *= ramp[::-1]
    return np.clip(pink, -0.95, 0.95).astype(np.float32)


def _build_candidate_rates(
    default_rate: int,
    *,
    is_input: bool,
    in_rate: int | None = None,
) -> list[int]:
    """
    Construye la lista ordenada y sin duplicados de frecuencias candidatas:
      - Salida física con defaultSampleRate > 96000 Hz:
          [in_rate, 48000, 44100, defaultSampleRate, 96000]
      - Salida física normal:
          [defaultSampleRate, in_rate, 48000, 44100, 96000]
      - Entrada / Loopback:
          [defaultSampleRate, 48000, 44100]
    """
    safe_default = int(round(float(default_rate))) if default_rate and default_rate > 0 else 48000
    safe_in = int(round(float(in_rate))) if in_rate and in_rate > 0 else None

    if is_input:
        raw_rates: list[int | None] = [safe_default, 48000, 44100]
    elif safe_default > 96000:
        raw_rates = [safe_in, 48000, 44100, safe_default, 96000]
    else:
        raw_rates = [safe_default, safe_in, 48000, 44100, 96000]

    ordered: list[int] = []
    for r in raw_rates:
        if r is not None and r > 0 and r not in ordered:
            ordered.append(r)
    return ordered or [48000, 44100]


def _build_candidate_channels(channels: int) -> list[int]:
    """Construye la lista ordenada y sin duplicados de canales candidatos ([orig, 2, 1])."""
    orig = max(1, int(channels or 2))
    ordered: list[int] = []
    for ch in (orig, 2, 1):
        if ch > 0 and ch not in ordered:
            ordered.append(ch)
    return ordered or [2, 1]


_PORTAUDIO_ERR_CODE_RE = re.compile(r"(-99\d\d)")
_HANDS_FREE_TOKENS = ("hands-free", "handsfree", "ag audio", "manos libres")
_LOOPBACK_SUFFIX_RE = re.compile(r"\s*\[loopback\]\s*$", re.IGNORECASE)


def _portaudio_error_code(exc: BaseException | None) -> int | None:
    """Extrae el código numérico de PortAudio (p. ej. -9996, -9997, -9999) de un OSError."""
    if exc is None:
        return None
    errno_val = getattr(exc, "errno", None)
    if isinstance(errno_val, int) and errno_val <= -9000:
        return errno_val
    args = getattr(exc, "args", ())
    if args and isinstance(args[0], int) and args[0] <= -9000:
        return args[0]
    msg = str(exc)
    match = _PORTAUDIO_ERR_CODE_RE.search(msg)
    if match:
        try:
            return int(match.group(1))
        except ValueError:
            pass
    low = msg.lower()
    if "invalid device" in low:
        return -9996
    if "invalid sample rate" in low:
        return -9997
    if "invalid number of channels" in low:
        return -9998
    if "unanticipated host error" in low:
        return -9999
    return None


def _is_device_unavailable_error(exc: BaseException | None) -> bool:
    """True si la excepción corresponde a PortAudio -9996 (Invalid device)."""
    return _portaudio_error_code(exc) == -9996


def _is_hands_free_name(name: str) -> bool:
    low = str(name or "").lower()
    return any(tok in low for tok in _HANDS_FREE_TOKENS)


def _normalize_fallback_name(name: str) -> str:
    cleaned = _LOOPBACK_SUFFIX_RE.sub("", str(name or "")).strip().lower()
    return " ".join(cleaned.split())


def _names_match_with_mme_truncation(target_name: str, candidate_name: str) -> bool:
    """
    Compara nombres de dispositivos entre Host APIs (WASAPI -> DirectSound -> MME):
      - Excluye estrictamente perfiles 'Hands-Free' / 'AG Audio' salvo que el
        dispositivo original seleccionado por el usuario también sea Hands-Free.
      - Acepta coincidencia normalizada exacta o coincidencia por prefijo de
        >= 20–31 caracteres cuando MME trunca el nombre a 31 caracteres.
    """
    t_norm = _normalize_fallback_name(target_name)
    c_norm = _normalize_fallback_name(candidate_name)
    if not t_norm or not c_norm:
        return False
    if _is_hands_free_name(candidate_name) and not _is_hands_free_name(target_name):
        return False
    if t_norm == c_norm:
        return True
    if len(c_norm) < len(t_norm):
        if len(t_norm) > 31 and 20 <= len(c_norm) <= 31 and t_norm.startswith(c_norm):
            return True
        if len(c_norm) >= 20 and c_norm == t_norm[:31].rstrip():
            return True
    elif len(t_norm) == 31 and c_norm.startswith(t_norm):
        return True
    return False


def _format_device_unavailable_error(device_name: str, exc: BaseException | None = None) -> str:
    """Genera el mensaje accionable en español cuando una salida falla con Error -9996."""
    safe_name = str(device_name or "salida seleccionada").strip()
    if exc is None or _is_device_unavailable_error(exc):
        return (
            f"No se pudo abrir la salida '{safe_name}' (Error -9996: dispositivo ocupado o no disponible). "
            "Verifica que no esté asignada en Voicemeeter (A1/A2/A3), desactiva el 'Control exclusivo' "
            "en Propiedades de Sonido de Windows, deshabilita el perfil 'Hands-Free' Bluetooth o prueba "
            "desactivar la Salida Dual."
        )
    return f"No se pudo abrir la salida '{safe_name}': {exc}"


def _find_output_fallback_candidates(
    pa: Any,
    target_dev: AudioDeviceInfo,
) -> list[tuple[str, int, dict[str, Any]]]:
    """
    Busca la misma salida física en Host APIs de respaldo en orden estricto:
      1) Windows DirectSound
      2) MME
    Ignora dispositivos loopback, sin canales de salida y perfiles Hands-Free
    (a menos que el objetivo original también sea Hands-Free).
    """
    if pa is None or not (
        hasattr(pa, "get_host_api_count")
        and hasattr(pa, "get_host_api_info_by_index")
        and hasattr(pa, "get_device_count")
        and hasattr(pa, "get_device_info_by_index")
    ):
        return []

    host_priority_map: dict[int, tuple[int, str]] = {}
    try:
        host_count = int(pa.get_host_api_count())
    except Exception:
        return []

    for h_idx in range(host_count):
        try:
            h_info = pa.get_host_api_info_by_index(h_idx)
        except Exception:
            continue
        h_name = str(h_info.get("name") or "").strip()
        h_low = h_name.lower()
        if "directsound" in h_low:
            host_priority_map[h_idx] = (0, "Windows DirectSound")
        elif h_low == "mme" or " mme" in h_low or h_low.startswith("mme"):
            host_priority_map[h_idx] = (1, "MME")

    if not host_priority_map:
        return []

    try:
        dev_count = int(pa.get_device_count())
    except Exception:
        return []

    target_norm = _normalize_fallback_name(target_dev.name)
    target_ch = max(1, int(target_dev.max_output_channels or 2))
    scored: list[tuple[tuple[int, int, int, int], str, int, dict[str, Any]]] = []

    for idx in range(dev_count):
        try:
            raw = pa.get_device_info_by_index(idx)
        except Exception:
            continue
        if not isinstance(raw, dict):
            continue
        host_idx = int(raw.get("hostApi", -1))
        host_entry = host_priority_map.get(host_idx)
        if host_entry is None:
            continue
        if bool(raw.get("isLoopbackDevice", False)):
            continue
        max_out_ch = int(raw.get("maxOutputChannels") or 0)
        if max_out_ch < 1:
            continue
        cand_name = str(raw.get("name") or "").strip()
        if not _names_match_with_mme_truncation(target_dev.name, cand_name):
            continue
        prio, api_label = host_entry
        exact_rank = 0 if _normalize_fallback_name(cand_name) == target_norm else 1
        ch_rank = 0 if max_out_ch >= target_ch else 1
        scored.append(((prio, exact_rank, ch_rank, idx), api_label, int(idx), raw))

    scored.sort(key=lambda item: item[0])
    return [(api_label, dev_idx, raw) for _, api_label, dev_idx, raw in scored]


def _safe_close_streams_and_pa(
    pa: Any,
    streams: Sequence[tuple[str, Any]],
    *,
    mark_inactive: bool = False,
) -> None:
    """
    Detiene y cierra TODOS los streams abiertos ANTES de invocar pa.terminate().
    Evita cierres abruptos o errores de PortAudio al re-enumerar dispositivos Bluetooth.
    """
    with PORTAUDIO_LOCK:
        for label, stream in streams:
            if stream is None:
                continue
            try:
                if hasattr(stream, "stop_stream"):
                    stream.stop_stream()
            except Exception as exc:
                log_audio(f"Error deteniendo stream de {label}: {exc}", "WARN")
            try:
                if hasattr(stream, "close"):
                    stream.close()
            except Exception as exc:
                log_audio(f"Error cerrando stream de {label}: {exc}", "WARN")
        if pa is not None:
            try:
                pa.terminate()
            except Exception as exc:
                log_audio(f"Error cerrando PyAudioWPatch: {exc}", "WARN")
        if mark_inactive:
            mark_portaudio_stream_inactive()


def _open_stream_with_fallback(
    pa: Any,
    *,
    device_index: int,
    channels: int,
    rate: int,
    is_input: bool,
    frames_per_buffer: int,
    stream_callback: Callable[..., Any] | None = None,
    in_rate: int | None = None,
) -> tuple[Any, int, int, str]:
    """
    Negocia automáticamente (rate, channels, sample_format) al abrir el stream.
    Captura OSError (-9997 Invalid sample rate, -9998 Invalid number of channels, etc.)
    y prueba la siguiente combinación candidata. Si todas las combinaciones de la tasa
    nativa devuelven -9996 (Invalid device), aborta inmediatamente las tasas alternativas
    para nunca enmascarar el error raíz -9996 con un -9997 posterior.
    """
    candidate_rates = _build_candidate_rates(rate, is_input=is_input, in_rate=in_rate)
    candidate_channels = _build_candidate_channels(channels)
    format_candidates = (
        (pyaudio.paFloat32, "float32"),
        (pyaudio.paInt16, "int16"),
    )

    last_exc: Exception | None = None
    root_device_exc: Exception | None = None
    direction = "entrada" if is_input else "salida"

    for rate_idx, cand_rate in enumerate(candidate_rates):
        all_failed_invalid_device = True
        rate_attempted = False
        for cand_ch in candidate_channels:
            for pa_fmt, fmt_name in format_candidates:
                rate_attempted = True
                kwargs: dict[str, Any] = {
                    "format": pa_fmt,
                    "channels": int(cand_ch),
                    "rate": int(cand_rate),
                    "frames_per_buffer": int(frames_per_buffer),
                }
                if is_input:
                    kwargs["input"] = True
                    kwargs["input_device_index"] = int(device_index)
                else:
                    kwargs["output"] = True
                    kwargs["output_device_index"] = int(device_index)
                if stream_callback is not None:
                    kwargs["stream_callback"] = stream_callback
                    kwargs["start"] = False

                try:
                    with PORTAUDIO_LOCK:
                        stream = pa.open(**kwargs)
                    log_audio(
                        f"Stream {direction} idx={device_index} abierto con éxito: "
                        f"{fmt_name} | {cand_rate} Hz | {cand_ch} ch",
                        "INFO",
                    )
                    return stream, int(cand_rate), int(cand_ch), fmt_name
                except OSError as exc:
                    err_code = _portaudio_error_code(exc)
                    last_exc = exc
                    if err_code == -9996:
                        if root_device_exc is None:
                            root_device_exc = exc
                    else:
                        all_failed_invalid_device = False
                    log_audio(
                        f"Stream {direction} idx={device_index} rechazó {fmt_name} "
                        f"({cand_rate} Hz, {cand_ch} ch): {exc}"
                        + ("." if (rate_idx == 0 and err_code == -9996) else ". Probando siguiente combinación..."),
                        "DEBUG" if err_code == -9996 else "WARN",
                    )

        if rate_attempted and all_failed_invalid_device and root_device_exc is not None:
            remaining = candidate_rates[rate_idx + 1 :]
            if remaining:
                log_audio(
                    f"Stream {direction} idx={device_index} devolvió Error -9996 (Invalid device) "
                    f"en todas las combinaciones a {cand_rate} Hz; abortando tasas alternativas "
                    f"{remaining} para preservar el error raíz.",
                    "WARN",
                )
            raise root_device_exc

    if root_device_exc is not None:
        raise root_device_exc
    if last_exc is not None:
        raise last_exc
    raise RuntimeError(
        f"No se pudo abrir stream de {direction} idx={device_index} con ninguna combinación."
    )


def _open_physical_output_with_host_fallback(
    pa: Any,
    target_dev: AudioDeviceInfo,
    *,
    label: str,
    device_index: int,
    channels: int,
    rate: int,
    frames_per_buffer: int,
    stream_callback: Callable[..., Any] | None = None,
    in_rate: int | None = None,
) -> tuple[Any, int, int, str, str, int, str]:
    """
    Abre una salida física (A o B) intentando primero Windows WASAPI.
    Solo ante errores -9996 (Invalid device) o -9999 (Unanticipated host error),
    intenta abrir el mismo dispositivo físico vía Windows DirectSound y luego MME.
    Nunca se usa para entradas Loopback (que permanecen estrictamente en WASAPI).
    """
    primary_api = str(target_dev.host_api_name or "Windows WASAPI")
    try:
        stream, actual_sr, actual_ch, fmt_name = _open_stream_with_fallback(
            pa,
            device_index=device_index,
            channels=channels,
            rate=rate,
            is_input=False,
            frames_per_buffer=frames_per_buffer,
            stream_callback=stream_callback,
            in_rate=in_rate,
        )
        return stream, actual_sr, actual_ch, fmt_name, primary_api, int(device_index), target_dev.name
    except OSError as wasapi_exc:
        err_code = _portaudio_error_code(wasapi_exc)
        if err_code not in (-9996, -9999):
            raise
        candidates = _find_output_fallback_candidates(pa, target_dev)
        if not candidates:
            raise
        log_audio(
            f"Salida {label} '{target_dev.name}' falló en WASAPI ({err_code}); "
            f"probando {len(candidates)} candidato(s) en DirectSound/MME...",
            "WARN",
        )
        for api_label, cand_idx, cand_info in candidates:
            cand_name = str(cand_info.get("name") or target_dev.name).strip()
            raw_sr = cand_info.get("defaultSampleRate")
            cand_rate = int(round(float(raw_sr))) if raw_sr and float(raw_sr) > 0 else int(rate or 48000)
            cand_ch = max(1, int(cand_info.get("maxOutputChannels") or channels or 2))
            try:
                stream, actual_sr, actual_ch, fmt_name = _open_stream_with_fallback(
                    pa,
                    device_index=cand_idx,
                    channels=cand_ch,
                    rate=cand_rate,
                    is_input=False,
                    frames_per_buffer=frames_per_buffer,
                    stream_callback=stream_callback,
                    in_rate=in_rate,
                )
                log_audio(
                    f"Salida {label} falló en WASAPI ({err_code}); usando fallback "
                    f"{api_label} idx={cand_idx} ('{cand_name}') @ {actual_sr} Hz ({actual_ch} ch, {fmt_name})",
                    "WARN",
                )
                return stream, actual_sr, actual_ch, fmt_name, api_label, int(cand_idx), cand_name
            except OSError as fb_exc:
                log_audio(
                    f"Fallback {api_label} idx={cand_idx} ('{cand_name}') también rechazó salida {label}: {fb_exc}",
                    "WARN",
                )
        raise wasapi_exc


def _safe_stream_output_latency(stream: Any, default_sec: float = 0.020) -> float:
    """Consulta de forma segura la latencia hardware reportada por WASAPI."""
    if stream is None:
        return default_sec
    try:
        if hasattr(stream, "get_output_latency"):
            val = float(stream.get_output_latency())
            if math.isfinite(val) and 0.0 <= val <= 2.0:
                return val
    except Exception as exc:
        log_audio(f"No se pudo leer get_output_latency(): {exc}", "DEBUG")
    return default_sec


@dataclass(frozen=True)
class _PreparedStage:
    """Etapa Biquad precompilada (matricial en NumPy float64 + respaldo DF2T)."""

    coeffs: tuple[float, float, float, float, float]
    is_identity: bool
    h_mat: Any = None       # (B, B) float64
    z_out_mat: Any = None   # (B, 2) float64
    s_x_mat: Any = None     # (2, B) float64
    s_z_mat: Any = None     # (2, 2) float64


@dataclass(frozen=True)
class _ProcessorSnapshot:
    """Snapshot atómico e inmutable para intercambio Lock-Free en la ruta de audio."""

    stages: tuple[_PreparedStage, ...]
    z_states: tuple[Any, ...]
    pre_gain_linear: float
    limiter_enabled: bool
    limiter_ceiling: float
    comp_enabled: bool
    comp_threshold_lin: float
    comp_ratio: float
    comp_makeup_lin: float
    mono_mode: bool
    mono_sum_gain: float
    swap_lr: bool
    left_scale: float
    right_scale: float
    crossfeed_enabled: bool
    crossfeed_stage: _PreparedStage
    crossfeed_direct_gain: float
    crossfeed_cross_gain: float
    loudness_trim_linear: float
    sleep_gain_linear: float
    bypassed: bool


def _compile_stage(coeffs: tuple[float, float, float, float, float]) -> _PreparedStage:
    is_ident = (
        abs(coeffs[0] - 1.0) < 1e-12
        and abs(coeffs[1]) < 1e-12
        and abs(coeffs[2]) < 1e-12
        and abs(coeffs[3]) < 1e-12
        and abs(coeffs[4]) < 1e-12
    )
    if is_ident or np is None:
        return _PreparedStage(coeffs=coeffs, is_identity=is_ident)

    b0, b1, b2, a1, a2 = coeffs
    bsz = SUBBLOCK_SIZE

    h = np.zeros(bsz, dtype=np.float64)
    z1_hist = np.zeros(bsz, dtype=np.float64)
    z2_hist = np.zeros(bsz, dtype=np.float64)
    z1 = 0.0
    z2 = 0.0
    for n in range(bsz):
        xn = 1.0 if n == 0 else 0.0
        yn = b0 * xn + z1
        z1_n = b1 * xn - a1 * yn + z2
        z2_n = b2 * xn - a2 * yn
        h[n] = yn
        z1_hist[n] = z1_n
        z2_hist[n] = z2_n
        z1, z2 = z1_n, z2_n

    idx = np.arange(bsz)
    diff = idx[:, None] - idx[None, :]
    h_mat = np.where(diff >= 0, h[np.maximum(0, diff)], 0.0)

    rev = (bsz - 1) - idx
    s_x_mat = np.vstack((z1_hist[rev], z2_hist[rev]))

    z_out_mat = np.zeros((bsz, 2), dtype=np.float64)
    s_z_mat = np.zeros((2, 2), dtype=np.float64)
    for col, (zi1, zi2) in enumerate(((1.0, 0.0), (0.0, 1.0))):
        sz1, sz2 = zi1, zi2
        for n in range(bsz):
            yn = sz1
            sz1_n = -a1 * yn + sz2
            sz2_n = -a2 * yn
            z_out_mat[n, col] = yn
            sz1, sz2 = sz1_n, sz2_n
        s_z_mat[0, col] = sz1
        s_z_mat[1, col] = sz2

    return _PreparedStage(
        coeffs=coeffs,
        is_identity=False,
        h_mat=h_mat,
        z_out_mat=z_out_mat,
        s_x_mat=s_x_mat,
        s_z_mat=s_z_mat,
    )


class BiquadBlockProcessor:
    """
    Procesador de cadena Biquad en tiempo real Zero-Allocation con intercambio
    Lock-Free de snapshot, preservación de estados z1/z2, Crossfeed <700 Hz,
    verificación real de delta DSP y enrutamiento L/R.
    """

    def __init__(self, sample_rate_hz: float = DEFAULT_SAMPLE_RATE_HZ, max_block_frames: int = 4096) -> None:
        self._lock = threading.Lock()
        self.sample_rate_hz = float(sample_rate_hz)
        self._stages: list[_PreparedStage] = []
        self._z_states: list[Any] = []
        self._cf_z_state: Any = np.zeros((2, 2), dtype=np.float64) if np is not None else [[0.0, 0.0], [0.0, 0.0]]
        self._comp_env: float = 0.0
        self._last_headroom_db: float = 24.0
        self._last_limiter_reduction_db: float = 0.0
        self._last_eq_delta_db: float = 0.0
        self._last_eq_rms_delta_db: float = 0.0
        self._eq_processing_verified: bool = False

        ident_stage = _compile_stage(IDENTITY_BIQUAD)
        self._snapshot = _ProcessorSnapshot(
            stages=(),
            z_states=(),
            pre_gain_linear=1.0,
            limiter_enabled=True,
            limiter_ceiling=10.0 ** (-0.8 / 20.0),
            comp_enabled=False,
            comp_threshold_lin=10.0 ** (-22.0 / 20.0),
            comp_ratio=1.0,
            comp_makeup_lin=1.0,
            mono_mode=False,
            mono_sum_gain=MONO_SUM_GAIN,
            swap_lr=False,
            left_scale=1.0,
            right_scale=1.0,
            crossfeed_enabled=False,
            crossfeed_stage=ident_stage,
            crossfeed_direct_gain=1.0,
            crossfeed_cross_gain=0.0,
            loudness_trim_linear=1.0,
            sleep_gain_linear=1.0,
            bypassed=False,
        )

        # Búferes preasignados para cero asignaciones en la ruta crítica de audio
        self._buf_cap = max(2048, int(max_block_frames))
        if np is not None:
            self._work_buf = np.zeros((self._buf_cap, 2), dtype=np.float64)
            self._cf_work_buf = np.zeros((self._buf_cap, 2), dtype=np.float64)
            self._diff_buf = np.zeros((self._buf_cap, 2), dtype=np.float32)
            self._in_san_buf = np.zeros((self._buf_cap, 2), dtype=np.float32)
            self._sub_y_buf = np.zeros((SUBBLOCK_SIZE, 2), dtype=np.float64)
            self._sub_z_buf = np.zeros((SUBBLOCK_SIZE, 2), dtype=np.float64)
            self._z_next_buf = np.zeros((2, 2), dtype=np.float64)
            self._z_rhs_buf = np.zeros((2, 2), dtype=np.float64)
            self._out_f32_buf = np.zeros((self._buf_cap, 2), dtype=np.float32)
            self._mono_tmp = np.zeros(self._buf_cap, dtype=np.float64)
        else:
            self._work_buf = None
            self._cf_work_buf = None
            self._diff_buf = None
            self._in_san_buf = None
            self._sub_y_buf = None
            self._sub_z_buf = None
            self._z_next_buf = None
            self._z_rhs_buf = None
            self._out_f32_buf = None
            self._mono_tmp = None

    def _ensure_capacity(self, frames: int) -> None:
        if np is None or frames <= self._buf_cap:
            return
        self._buf_cap = max(frames, self._buf_cap * 2)
        self._work_buf = np.zeros((self._buf_cap, 2), dtype=np.float64)
        self._cf_work_buf = np.zeros((self._buf_cap, 2), dtype=np.float64)
        self._diff_buf = np.zeros((self._buf_cap, 2), dtype=np.float32)
        self._in_san_buf = np.zeros((self._buf_cap, 2), dtype=np.float32)
        self._out_f32_buf = np.zeros((self._buf_cap, 2), dtype=np.float32)
        self._mono_tmp = np.zeros(self._buf_cap, dtype=np.float64)

    def _replace_snapshot(self, **changes: Any) -> None:
        cur = self._snapshot
        data = {
            "stages": cur.stages,
            "z_states": cur.z_states,
            "pre_gain_linear": cur.pre_gain_linear,
            "limiter_enabled": cur.limiter_enabled,
            "limiter_ceiling": cur.limiter_ceiling,
            "comp_enabled": cur.comp_enabled,
            "comp_threshold_lin": cur.comp_threshold_lin,
            "comp_ratio": cur.comp_ratio,
            "comp_makeup_lin": cur.comp_makeup_lin,
            "mono_mode": cur.mono_mode,
            "mono_sum_gain": cur.mono_sum_gain,
            "swap_lr": cur.swap_lr,
            "left_scale": cur.left_scale,
            "right_scale": cur.right_scale,
            "crossfeed_enabled": cur.crossfeed_enabled,
            "crossfeed_stage": cur.crossfeed_stage,
            "crossfeed_direct_gain": cur.crossfeed_direct_gain,
            "crossfeed_cross_gain": cur.crossfeed_cross_gain,
            "loudness_trim_linear": cur.loudness_trim_linear,
            "sleep_gain_linear": cur.sleep_gain_linear,
            "bypassed": cur.bypassed,
        }
        data.update(changes)
        self._snapshot = _ProcessorSnapshot(**data)

    def set_bypassed(self, bypassed: bool) -> None:
        with self._lock:
            self._replace_snapshot(bypassed=bool(bypassed))
            if bypassed:
                self._last_eq_delta_db = 0.0
                self._last_eq_rms_delta_db = 0.0
                self._eq_processing_verified = False

    def set_loudness_trim_linear(self, trim_linear: float) -> None:
        safe_trim = clamp(float(trim_linear), 0.05, 1.0)
        with self._lock:
            self._replace_snapshot(loudness_trim_linear=safe_trim)

    def set_sleep_gain_linear(self, gain_linear: float) -> None:
        safe_gain = clamp(float(gain_linear), 0.0, 1.0)
        with self._lock:
            self._replace_snapshot(sleep_gain_linear=safe_gain)

    def reset_states(self) -> None:
        with self._lock:
            for z in self._z_states:
                if np is not None:
                    z.fill(0.0)
                else:
                    z[0][0] = 0.0
                    z[0][1] = 0.0
                    z[1][0] = 0.0
                    z[1][1] = 0.0
            if np is not None:
                self._cf_z_state.fill(0.0)
            else:
                self._cf_z_state[0][0] = 0.0
                self._cf_z_state[0][1] = 0.0
                self._cf_z_state[1][0] = 0.0
                self._cf_z_state[1][1] = 0.0
            self._comp_env = 0.0
            self._last_limiter_reduction_db = 0.0
            self._last_eq_delta_db = 0.0
            self._last_eq_rms_delta_db = 0.0
            self._eq_processing_verified = False

    def get_headroom_metrics(self) -> tuple[float, float]:
        return self._last_headroom_db, self._last_limiter_reduction_db

    def get_eq_verification_metrics(self) -> tuple[float, float, bool]:
        return self._last_eq_delta_db, self._last_eq_rms_delta_db, self._eq_processing_verified

    def process(self, block: Any) -> Any:
        """Procesa un bloque estéreo por la cadena Biquad activa (NumPy o respaldo Python)."""
        if np is not None and not isinstance(block, (list, tuple)):
            out, _, _, _ = self.process_block_numpy(block)
            return out
        return self.process_block_python(block)

    def update_chain(self, chain_data: dict[str, Any], bypassed: bool = False) -> None:
        raw_biquads = chain_data.get("biquads")
        stages_raw = raw_biquads if raw_biquads is not None else (chain_data.get("stages") or [])
        pre_gain = float(chain_data.get("pre_gain_linear", 1.0))

        lim_cfg = chain_data.get("limiter")
        if isinstance(lim_cfg, dict):
            lim_enabled = bool(lim_cfg.get("enabled", chain_data.get("limiter_enabled", True)))
            lim_ceiling = float(
                lim_cfg.get(
                    "ceiling_linear",
                    chain_data.get("limiter_ceiling_linear", 10.0 ** (-0.5 / 20.0)),
                )
            )
        else:
            lim_enabled = bool(chain_data.get("limiter_enabled", True))
            if "limiter_ceiling_linear" in chain_data:
                lim_ceiling = float(chain_data["limiter_ceiling_linear"])
            elif "limiter_ceiling_db" in chain_data:
                lim_ceiling = float(10.0 ** (float(chain_data["limiter_ceiling_db"]) / 20.0))
            else:
                lim_ceiling = float(10.0 ** (-0.5 / 20.0))

        comp_cfg = chain_data.get("compressor") or {}
        comp_enabled = bool(comp_cfg.get("enabled", False))
        if "threshold_linear" in comp_cfg:
            comp_threshold_lin = float(comp_cfg["threshold_linear"])
        else:
            comp_threshold_lin = float(10.0 ** (float(comp_cfg.get("threshold_db", -22.0)) / 20.0))

        comp_ratio = max(1.0, float(comp_cfg.get("ratio", 1.0)))
        if "makeup_linear" in comp_cfg:
            comp_makeup_lin = float(comp_cfg["makeup_linear"])
        else:
            comp_makeup_lin = float(10.0 ** (float(comp_cfg.get("makeup_db", 0.0)) / 20.0))

        routing = chain_data.get("routing") or {}
        mono_mode = bool(routing.get("mono_mode", False))
        mono_sum_gain = float(routing.get("mono_sum_gain", MONO_SUM_GAIN))
        swap_lr = bool(routing.get("swap_lr", False))
        left_gain = float(routing.get("left_gain", 1.0))
        right_gain = float(routing.get("right_gain", 1.0))
        pol_left = float(routing.get("polarity_left", 1.0))
        pol_right = float(routing.get("polarity_right", 1.0))

        cf_cfg = chain_data.get("crossfeed") or {}
        cf_enabled = bool(cf_cfg.get("enabled", False)) and not mono_mode
        cf_coeffs_raw = cf_cfg.get("lpf_coeffs") or IDENTITY_BIQUAD
        cf_stage = _compile_stage(tuple(float(v) for v in cf_coeffs_raw))
        cf_direct_gain = float(cf_cfg.get("direct_gain", 1.0))
        cf_cross_gain = float(cf_cfg.get("cross_gain", 0.0)) if cf_enabled else 0.0
        if cf_cross_gain <= 1e-5:
            cf_enabled = False
            cf_direct_gain = 1.0
            cf_cross_gain = 0.0

        compiled_list: list[_PreparedStage] = []
        for item in stages_raw:
            cf = item.get("coeffs") if isinstance(item, dict) else item
            compiled_list.append(_compile_stage(tuple(float(v) for v in cf)))
        compiled_tuple = tuple(compiled_list)

        with self._lock:
            old_count = len(self._stages)
            self._stages = compiled_list
            if len(compiled_list) != old_count:
                if np is not None:
                    self._z_states = [np.zeros((2, 2), dtype=np.float64) for _ in compiled_list]
                else:
                    self._z_states = [[[0.0, 0.0], [0.0, 0.0]] for _ in compiled_list]

            self._replace_snapshot(
                stages=compiled_tuple,
                z_states=tuple(self._z_states),
                pre_gain_linear=pre_gain,
                limiter_enabled=lim_enabled,
                limiter_ceiling=lim_ceiling,
                comp_enabled=comp_enabled,
                comp_threshold_lin=comp_threshold_lin,
                comp_ratio=comp_ratio,
                comp_makeup_lin=comp_makeup_lin,
                mono_mode=mono_mode,
                mono_sum_gain=mono_sum_gain,
                swap_lr=swap_lr,
                left_scale=left_gain * pol_left,
                right_scale=right_gain * pol_right,
                crossfeed_enabled=cf_enabled,
                crossfeed_stage=cf_stage,
                crossfeed_direct_gain=cf_direct_gain,
                crossfeed_cross_gain=cf_cross_gain,
                bypassed=bool(bypassed),
            )

    def _run_prepared_stage_numpy(
        self,
        st: _PreparedStage,
        z: Any,
        target_buf: Any,
        total_frames: int,
    ) -> None:
        if st.is_identity:
            return
        bsz = SUBBLOCK_SIZE
        num_sub = total_frames // bsz
        rem = total_frames % bsz
        sub_y = self._sub_y_buf
        sub_z = self._sub_z_buf
        z_next = self._z_next_buf
        z_rhs = self._z_rhs_buf

        h_mat = st.h_mat
        z_out_mat = st.z_out_mat
        s_x_mat = st.s_x_mat
        s_z_mat = st.s_z_mat

        if h_mat is not None and num_sub > 0:
            for s in range(num_sub):
                start = s * bsz
                end = start + bsz
                x_sub = target_buf[start:end]
                np.matmul(h_mat, x_sub, out=sub_y)
                np.matmul(z_out_mat, z, out=sub_z)
                sub_y += sub_z
                np.matmul(s_x_mat, x_sub, out=z_next)
                np.matmul(s_z_mat, z, out=z_rhs)
                z_next += z_rhs
                np.copyto(z, z_next)
                np.copyto(x_sub, sub_y)

        if rem > 0:
            start = num_sub * bsz
            rem_slice = target_buf[start:total_frames]
            b0, b1, b2, a1, a2 = st.coeffs
            z0_0 = float(z[0, 0])
            z0_1 = float(z[0, 1])
            z1_0 = float(z[1, 0])
            z1_1 = float(z[1, 1])
            for n in range(rem_slice.shape[0]):
                x0 = float(rem_slice[n, 0])
                y0 = b0 * x0 + z0_0
                nz0_0 = b1 * x0 - a1 * y0 + z1_0
                z1_0 = b2 * x0 - a2 * y0
                z0_0 = nz0_0
                rem_slice[n, 0] = y0

                x1 = float(rem_slice[n, 1])
                y1 = b0 * x1 + z0_1
                nz0_1 = b1 * x1 - a1 * y1 + z1_1
                z1_1 = b2 * x1 - a2 * y1
                z0_1 = nz0_1
                rem_slice[n, 1] = y1
            z[0, 0] = z0_0
            z[0, 1] = z0_1
            z[1, 0] = z1_0
            z[1, 1] = z1_1

    def process_block_numpy(self, frames_stereo: Any) -> tuple[Any, float, float, bool]:
        """Procesamiento Lock-Free & Zero-Allocation por sub-bloques vectorizados C-BLAS."""
        if np is None or frames_stereo is None:
            return frames_stereo, 0.0, 0.0, False

        snap = self._snapshot
        z_states = snap.z_states
        total_frames = int(frames_stereo.shape[0])
        if total_frames == 0:
            return frames_stereo.astype(np.float32, copy=False), 0.0, 0.0, False

        self._ensure_capacity(total_frames)
        out_view = self._out_f32_buf[:total_frames]
        extra_gain = snap.loudness_trim_linear * snap.sleep_gain_linear

        in_safe = frames_stereo
        if not np.all(np.isfinite(in_safe)):
            in_safe = self._in_san_buf[:total_frames]
            np.copyto(in_safe, frames_stereo)
            np.nan_to_num(in_safe, nan=0.0, posinf=1.0, neginf=-1.0, copy=False)

        if snap.bypassed or not snap.stages:
            np.copyto(out_view, in_safe)
            if abs(extra_gain - 1.0) > 1e-4:
                out_view *= extra_gain
            peak = float(np.max(np.abs(out_view)))
            rms = _stereo_rms_zero_alloc(out_view)
            self._last_headroom_db = round(max(0.0, -20.0 * math.log10(max(1e-5, peak))), 1)
            self._last_limiter_reduction_db = 0.0
            self._last_eq_delta_db = 0.0
            self._last_eq_rms_delta_db = 0.0
            self._eq_processing_verified = False
            return out_view, peak, rms, False

        work = self._work_buf[:total_frames]
        np.multiply(in_safe, snap.pre_gain_linear, out=work)
        return self._process_numpy_core(in_safe, snap, z_states, work, out_view, total_frames)

    def _process_numpy_core(
        self,
        frames_stereo: Any,
        snap: _ProcessorSnapshot,
        z_states: tuple[Any, ...],
        work: Any,
        out_view: Any,
        total_frames: int,
    ) -> tuple[Any, float, float, bool]:
        for st_idx, st in enumerate(snap.stages):
            if st.is_identity or st_idx >= len(z_states):
                continue
            self._run_prepared_stage_numpy(st, z_states[st_idx], work, total_frames)

        # Enrutamiento por canal: Swap L/R -> Crossfeed Natural (<700 Hz) -> Mono (-3 dB) -> Balance y Polaridad 180°
        if snap.swap_lr:
            mono_tmp = self._mono_tmp[:total_frames]
            np.copyto(mono_tmp, work[:, 0])
            work[:, 0] = work[:, 1]
            work[:, 1] = mono_tmp

        if snap.crossfeed_enabled and not snap.mono_mode and snap.crossfeed_cross_gain > 1e-4:
            cf_work = self._cf_work_buf[:total_frames]
            np.copyto(cf_work, work)
            if not snap.crossfeed_stage.is_identity:
                self._run_prepared_stage_numpy(snap.crossfeed_stage, self._cf_z_state, cf_work, total_frames)
            mono_tmp = self._mono_tmp[:total_frames]
            d_gain = snap.crossfeed_direct_gain
            c_gain = snap.crossfeed_cross_gain
            np.multiply(work[:, 0], d_gain, out=mono_tmp)
            mono_tmp += cf_work[:, 1] * c_gain
            work[:, 1] = work[:, 1] * d_gain + cf_work[:, 0] * c_gain
            work[:, 0] = mono_tmp

        if snap.mono_mode:
            mono_tmp = self._mono_tmp[:total_frames]
            np.add(work[:, 0], work[:, 1], out=mono_tmp)
            mono_tmp *= snap.mono_sum_gain
            work[:, 0] = mono_tmp
            work[:, 1] = mono_tmp

        if abs(snap.left_scale - 1.0) > 1e-6:
            work[:, 0] *= snap.left_scale
        if abs(snap.right_scale - 1.0) > 1e-6:
            work[:, 1] *= snap.right_scale

        # Compresor suave opcional + ganancia de igualación perceptual / Sleep fade-out
        dyn_gain = snap.loudness_trim_linear * snap.sleep_gain_linear
        if snap.comp_enabled and snap.comp_ratio > 1.0:
            env = float(np.max(np.abs(work)))
            if env > snap.comp_threshold_lin:
                over_db = 20.0 * math.log10(max(1e-6, env / snap.comp_threshold_lin))
                gain_red_db = over_db * (1.0 - 1.0 / snap.comp_ratio)
                comp_gain = (10.0 ** (-gain_red_db / 20.0)) * snap.comp_makeup_lin
            else:
                comp_gain = snap.comp_makeup_lin
            dyn_gain *= min(1.8, comp_gain)

        if abs(dyn_gain - 1.0) > 1e-5:
            work *= dyn_gain

        ceiling = snap.limiter_ceiling if snap.limiter_enabled else 0.944
        abs_max = float(np.max(np.abs(work)))
        limiter_hit = abs_max > ceiling
        reduction_db = 0.0
        if limiter_hit:
            knee = ceiling * 0.85
            head = max(1e-6, ceiling - knee)
            mag = np.abs(work)
            mask = mag > knee
            if np.any(mask):
                excess = mag[mask] - knee
                shaped = knee + head * np.tanh(excess / head)
                work[mask] = np.sign(work[mask]) * shaped
            post_max = float(np.max(np.abs(work)))
            if abs_max > 1e-6 and post_max < abs_max:
                reduction_db = max(0.0, 20.0 * math.log10(abs_max / max(1e-6, post_max)))

        if not np.all(np.isfinite(work)):
            np.nan_to_num(work, nan=0.0, posinf=0.999, neginf=-0.999, copy=False)
            self.reset_states()

        np.clip(work, -0.999, 0.999, out=work)
        np.copyto(out_view, work)
        peak = float(np.max(np.abs(out_view)))
        rms = _stereo_rms_zero_alloc(out_view)
        self._last_headroom_db = round(max(0.0, -20.0 * math.log10(max(1e-5, peak))), 1)
        self._last_limiter_reduction_db = round(reduction_db, 2)

        in_rms = _stereo_rms_zero_alloc(frames_stereo)
        if in_rms > 1e-5:
            diff_view = self._diff_buf[:total_frames]
            np.subtract(out_view, frames_stereo, out=diff_view, casting="unsafe")
            diff_rms = _stereo_rms_zero_alloc(diff_view)
            waveform_delta_db = round(20.0 * math.log10(1.0 + diff_rms / in_rms), 2)
            rms_delta_db = round(abs(20.0 * math.log10(max(1e-6, rms) / in_rms)), 2)
            self._last_eq_delta_db = max(waveform_delta_db, rms_delta_db)
            self._last_eq_rms_delta_db = rms_delta_db
            self._eq_processing_verified = self._last_eq_delta_db >= 0.05
        return out_view, peak, rms, limiter_hit

    def process_block_python(self, frames_stereo: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
        """Respaldo puro en Python con paridad completa (26 Biquads + Crossfeed + Mono/Balance/Polaridad + Limitador)."""
        snap = self._snapshot
        z_states = snap.z_states
        extra_gain = snap.loudness_trim_linear * snap.sleep_gain_linear

        clean_in: list[tuple[float, float]] = []
        for l_raw, r_raw in frames_stereo:
            lf = float(l_raw)
            rf = float(r_raw)
            clean_in.append((lf if math.isfinite(lf) else 0.0, rf if math.isfinite(rf) else 0.0))

        if snap.bypassed or not snap.stages:
            self._last_eq_delta_db = 0.0
            self._last_eq_rms_delta_db = 0.0
            self._eq_processing_verified = False
            return [
                (
                    max(-1.0, min(1.0, l * extra_gain)),
                    max(-1.0, min(1.0, r * extra_gain)),
                )
                for l, r in clean_in
            ]

        work = [[l * snap.pre_gain_linear, r * snap.pre_gain_linear] for l, r in clean_in]
        for st, z in zip(snap.stages, z_states):
            if st.is_identity:
                continue
            b0, b1, b2, a1, a2 = st.coeffs
            for ch in (0, 1):
                z1 = float(z[0][ch])
                z2 = float(z[1][ch])
                for row in work:
                    xn = row[ch]
                    yn = b0 * xn + z1
                    z1 = b1 * xn - a1 * yn + z2
                    z2 = b2 * xn - a2 * yn
                    row[ch] = yn
                z[0][ch] = z1
                z[1][ch] = z2

        if snap.swap_lr:
            for row in work:
                row[0], row[1] = row[1], row[0]

        if snap.crossfeed_enabled and not snap.mono_mode and snap.crossfeed_cross_gain > 1e-4:
            cf_work = [[row[0], row[1]] for row in work]
            cf_st = snap.crossfeed_stage
            if not cf_st.is_identity:
                b0, b1, b2, a1, a2 = cf_st.coeffs
                for ch in (0, 1):
                    z1 = float(self._cf_z_state[0][ch])
                    z2 = float(self._cf_z_state[1][ch])
                    for row in cf_work:
                        xn = row[ch]
                        yn = b0 * xn + z1
                        z1 = b1 * xn - a1 * yn + z2
                        z2 = b2 * xn - a2 * yn
                        row[ch] = yn
                    self._cf_z_state[0][ch] = z1
                    self._cf_z_state[1][ch] = z2
            d_gain = snap.crossfeed_direct_gain
            c_gain = snap.crossfeed_cross_gain
            for idx, row in enumerate(work):
                l_ori, r_ori = row[0], row[1]
                row[0] = l_ori * d_gain + cf_work[idx][1] * c_gain
                row[1] = r_ori * d_gain + cf_work[idx][0] * c_gain

        lim_ceil = snap.limiter_ceiling if snap.limiter_enabled else 0.944
        knee = lim_ceil * 0.85
        head = max(1e-6, lim_ceil - knee)
        out: list[tuple[float, float]] = []
        max_out = 0.0
        max_pre_lim = 0.0

        for row in work:
            lv, rv = row[0], row[1]
            if snap.mono_mode:
                m = (lv + rv) * snap.mono_sum_gain
                lv, rv = m, m
            lv *= snap.left_scale * extra_gain
            rv *= snap.right_scale * extra_gain

            vals = []
            for v in (lv, rv):
                av = abs(v)
                if av > max_pre_lim:
                    max_pre_lim = av
                if av > knee:
                    v = math.copysign(knee + head * math.tanh((av - knee) / head), v)
                clamped = max(-0.999, min(0.999, v))
                if abs(clamped) > max_out:
                    max_out = abs(clamped)
                vals.append(clamped)
            out.append((vals[0], vals[1]))

        self._last_headroom_db = round(max(0.0, -20.0 * math.log10(max(1e-5, max_out))), 1)
        if max_pre_lim > lim_ceil and max_out > 1e-6:
            self._last_limiter_reduction_db = round(max(0.0, 20.0 * math.log10(max_pre_lim / max_out)), 2)
        else:
            self._last_limiter_reduction_db = 0.0

        if clean_in:
            in_sq = sum(l * l + r * r for l, r in clean_in) / (2.0 * len(clean_in))
            out_sq = sum(l * l + r * r for l, r in out) / (2.0 * len(out))
            diff_sq = sum((ol - il) ** 2 + (or_ - ir) ** 2 for (il, ir), (ol, or_) in zip(clean_in, out)) / (
                2.0 * len(out)
            )
            in_rms = math.sqrt(in_sq)
            out_rms = math.sqrt(out_sq)
            diff_rms = math.sqrt(diff_sq)
            if in_rms > 1e-5:
                wf_delta = round(20.0 * math.log10(1.0 + diff_rms / in_rms), 2)
                rms_delta = round(abs(20.0 * math.log10(max(1e-6, out_rms) / in_rms)), 2)
                self._last_eq_delta_db = max(wf_delta, rms_delta)
                self._last_eq_rms_delta_db = rms_delta
                self._eq_processing_verified = self._last_eq_delta_db >= 0.05
        return out


class NativeDspEngine:
    """
    Orquestador WASAPI no bloqueante para Windows 10/11 con soporte de Salida Dual
    Sincronizada, RTA FFT bajo demanda (0 % CPU oculto), Ruido Rosa, Tono de Resonancia
    y Temporizador de Sueño con fade-out de 5 s.
    """

    def __init__(
        self,
        block_frames: int = 1024,
        on_status_change: Callable[[dict[str, Any]], None] | None = None,
        on_routing_resolved: Callable[
            [AudioDeviceInfo | None, AudioDeviceInfo | None, AudioDeviceInfo | None, str],
            None,
        ]
        | None = None,
    ) -> None:
        self.block_frames = int(block_frames)
        self.on_status_change = on_status_change
        self.on_routing_resolved = on_routing_resolved
        self.processor = BiquadBlockProcessor(DEFAULT_SAMPLE_RATE_HZ, max_block_frames=max(4096, self.block_frames * 4))
        self.dsp_processor = self.processor
        self.processor_b = BiquadBlockProcessor(DEFAULT_SAMPLE_RATE_HZ, max_block_frames=max(4096, self.block_frames * 4))
        self.isolator = SessionIsolator()
        self.dual_sync_store = DualSyncProfileStore()

        self._ctrl_lock = threading.RLock()
        self._telemetry_lock = threading.Lock()
        self._dsp_cfg_lock = threading.Lock()
        self._carry_lock = threading.Lock()
        self._carry_b_lock = threading.Lock()
        self._test_lock = threading.Lock()
        self._rta_lock = threading.Lock()

        self._stop_event = threading.Event()
        self._test_stop_event = threading.Event()
        self._tone_stop_event = threading.Event()
        self._browser_stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._browser_thread: threading.Thread | None = None

        self._audio_mode: str = "smart_global"
        self._output_device_name: str = ""
        self._input_device_name: str = ""
        self._device_class: str = "speaker"
        self._bypassed: bool = False

        self._dsp_revision: int = 0
        self._last_dsp: dict[str, Any] | None = None
        self._last_hpf_enabled: bool = True
        self._last_limiter_enabled: bool = True
        self._last_bass_db: float = 0.0
        self._last_treble_db: float = 0.0
        self._last_fit_mode: str | None = None
        self._last_crossfeed_enabled: bool | None = None
        self._last_crossfeed_strength: float | None = None
        self._last_sibilance_guard_enabled: bool | None = None
        self._last_sibilance_guard_hz: float | None = None

        self._last_dsp_b: dict[str, Any] | None = None
        self._last_hpf_b_enabled: bool = True
        self._last_limiter_b_enabled: bool = True
        self._last_bass_b_db: float = 0.0
        self._last_treble_b_db: float = 0.0

        # Salida Dual Sincronizada (Bocina A + Bocina B)
        self._dual_enabled: bool = False
        self._secondary_device_name: str = ""
        self._dual_delay_ms: float = 0.0
        self._dual_delay_target: str = "A"
        self._dual_spatial_mode: str = "dual_stereo"
        self._dual_trim_a_db: float = 0.0
        self._dual_trim_b_db: float = 0.0
        self._dual_drift_lock_enabled: bool = True
        self._dual_independent_eq: bool = False
        self._dual_active: bool = False
        self._dual_degraded: bool = False
        self._dual_output_label: str = ""
        self._dual_error: str = ""
        self._dual_latency_a_ms: float = 0.0
        self._dual_latency_b_ms: float = 0.0
        self._dual_b_disconnected_flag: bool = False

        self._delay_line = RingBufferDelayLine(sample_rate_hz=48000, max_block=max(4096, self.block_frames * 4))
        self._drift_lock = DriftLockController(target_fill_frames=2048.0, sample_rate_hz=48000)

        # Colas y búferes FIFO acotados (<80 ms) para callback no bloqueante
        self._audio_queue: queue.Queue[bytes] = queue.Queue(maxsize=6)
        self._audio_b_queue: queue.Queue[bytes] = queue.Queue(maxsize=10)
        self._out_a_fifo = _StereoByteFifoBuffer(max_latency_ms=MAX_OUTPUT_BUFFER_MS)
        self._out_carry = bytearray()
        self._out_b_carry = bytearray()
        self._resample_a_scratch: Any = np.zeros((8192, 2), dtype=np.float32) if np is not None else None

        # Parámetros de los streams abiertos
        self._in_sr: int = 48000
        self._out_sr: int = 48000
        self._out_b_sr: int = 48000
        self._in_ch: int = 2
        self._out_ch: int = 2
        self._out_b_ch: int = 2
        self._in_is_float32: bool = True
        self._out_is_float32: bool = True
        self._out_b_is_float32: bool = True
        self._in_fmt_name: str = "float32"
        self._out_fmt_name: str = "float32"
        self._out_b_fmt_name: str = "float32"

        # Analizador de Espectro RTA FFT (0 % CPU cuando la ventana está oculta/minimizada)
        self._rta_enabled: bool = True
        self._ui_visible: bool = True
        self._rta_write_pos: int = 0
        self._rta_freqs_hz: list[float] = [
            round(31.0 * ((16000.0 / 31.0) ** (i / (RTA_BIN_COUNT - 1))), 1)
            for i in range(RTA_BIN_COUNT)
        ]
        if np is not None:
            self._rta_ring = np.zeros(RTA_FFT_SIZE, dtype=np.float32)
            self._rta_window = np.hanning(RTA_FFT_SIZE).astype(np.float32)
            self._rta_fft_scratch = np.zeros(RTA_FFT_SIZE, dtype=np.float32)
            self._rta_levels_db = np.full(RTA_BIN_COUNT, -72.0, dtype=np.float32)
            self._rta_peaks_db = np.full(RTA_BIN_COUNT, -72.0, dtype=np.float32)
        else:
            self._rta_ring = None
            self._rta_window = None
            self._rta_fft_scratch = None
            self._rta_levels_db = [-72.0] * RTA_BIN_COUNT
            self._rta_peaks_db = [-72.0] * RTA_BIN_COUNT

        # Generador de Tono de Resonancia y Temporizador de Sueño
        self._tone_active: bool = False
        self._tone_freq_hz: float = 250.0
        self._tone_level_dbfs: float = -18.0
        self._tone_thread: threading.Thread | None = None

        self._sleep_end_ts: float = 0.0
        self._sleep_fade_sec: float = 5.0
        self._sleep_fading: bool = False
        self._sleep_on_complete: Callable[[], None] | None = None
        self._sleep_completed_pending: Callable[[], None] | None = None
        self._sleep_stopped_by_timer: bool = False

        # Telemetría en tiempo real y diagnóstico de navegadores
        self._state: str = "stopped"
        self._status_message: str = "Listo para iniciar motor WASAPI"
        self._active_output_label: str = ""
        self._active_capture_label: str = ""
        self._peak_level: float = 0.0
        self._rms_db: float = -60.0
        self._out_rms_db: float = -96.0
        self._last_rms_linear: float = 0.0
        self._in_rms_db: float = -96.0
        self._last_in_rms_linear: float = 0.0
        self._last_in_audio_ts: float = 0.0
        self._last_input_cb_ts: float = 0.0
        self._first_silent_in_ts: float = 0.0
        self._stream_started_ts: float = 0.0
        self._limiter_engaged: bool = False
        self._last_audio_ts: float = 0.0
        self._frames_captured: int = 0
        self._frames_played: int = 0
        self._last_error: str = ""
        self._last_error_details: str = ""
        self._consecutive_fatal_failures: int = 0
        self._next_allowed_start_ts: float = 0.0
        self._active_output_host_api: str = "Windows WASAPI"
        self._active_dual_host_api: str = "Windows WASAPI"
        self._same_endpoint_conflict: bool = False
        self._route_conflict: bool = False
        self._is_testing_speaker: bool = False
        self._active_test_proc: BiquadBlockProcessor | None = None
        self._startup_probe_delta_db: float = 0.0
        self._browser_diagnostics: dict[str, Any] = diagnose_browser_routing("", "", sessions=[])

    # ------------------------------------------------------------------
    # Configuración de DSP, Rutas, Dual Sync, RTA y Sleep Timer
    # ------------------------------------------------------------------
    def set_ui_visible(self, visible: bool) -> None:
        self._ui_visible = bool(visible)

    def set_rta_enabled(self, enabled: bool) -> None:
        self._rta_enabled = bool(enabled)

    def set_loudness_trim_linear(self, trim_linear: float) -> None:
        self.processor.set_loudness_trim_linear(trim_linear)
        self.processor_b.set_loudness_trim_linear(trim_linear)

    def update_dsp_settings(
        self,
        dsp: dict[str, Any],
        bypassed: bool = False,
        hpf_enabled: bool = True,
        limiter_enabled: bool = True,
        bass_db: float = 0.0,
        treble_db: float = 0.0,
        fit_mode: str | None = None,
        crossfeed_enabled: bool | None = None,
        crossfeed_strength: float | None = None,
        sibilance_guard_enabled: bool | None = None,
        sibilance_guard_hz: float | None = None,
    ) -> None:
        with self._dsp_cfg_lock:
            was_bypassed = self._bypassed
            self._last_dsp = dsp
            self._bypassed = bool(bypassed)
            self._last_hpf_enabled = bool(hpf_enabled)
            self._last_limiter_enabled = bool(limiter_enabled)
            self._last_bass_db = float(bass_db)
            self._last_treble_db = float(treble_db)
            self._last_fit_mode = fit_mode
            self._last_crossfeed_enabled = crossfeed_enabled
            self._last_crossfeed_strength = crossfeed_strength
            self._last_sibilance_guard_enabled = sibilance_guard_enabled
            self._last_sibilance_guard_hz = sibilance_guard_hz
            self._dsp_revision += 1

            active_fs = float(self._out_sr or DEFAULT_SAMPLE_RATE_HZ)
            self.processor.sample_rate_hz = active_fs
            chain = build_biquad_chain(
                dsp=dsp,
                fs=active_fs,
                hpf_enabled=self._last_hpf_enabled,
                limiter_enabled=self._last_limiter_enabled,
                bass_db=self._last_bass_db,
                treble_db=self._last_treble_db,
                fit_mode=fit_mode,
                crossfeed_enabled=crossfeed_enabled,
                crossfeed_strength=crossfeed_strength,
                sibilance_guard_enabled=sibilance_guard_enabled,
                sibilance_guard_hz=sibilance_guard_hz,
            )
            self.processor.update_chain(chain, bypassed=self._bypassed)

            if not self._dual_independent_eq:
                self.processor_b.sample_rate_hz = active_fs
                self.processor_b.update_chain(chain, bypassed=self._bypassed)

        if self.is_running and not self._same_endpoint_conflict and not self._route_conflict:
            if self._bypassed and not was_bypassed:
                self._set_status("bypass", "BYPASS A/B (Sonido original sin EQ)")
            elif not self._bypassed and was_bypassed:
                self._set_status("ready", "Motor listo — reproduce audio en Windows")

    def update_dual_b_dsp_settings(
        self,
        dsp_b: dict[str, Any] | None,
        hpf_enabled: bool = True,
        limiter_enabled: bool = True,
        bass_db: float = 0.0,
        treble_db: float = 0.0,
    ) -> None:
        self._last_dsp_b = dsp_b
        self._last_hpf_b_enabled = bool(hpf_enabled)
        self._last_limiter_b_enabled = bool(limiter_enabled)
        self._last_bass_b_db = float(bass_db)
        self._last_treble_b_db = float(treble_db)

        target_dsp = dsp_b if (self._dual_independent_eq and dsp_b is not None) else self._last_dsp
        if target_dsp is None:
            return
        active_fs = float(self._out_sr or DEFAULT_SAMPLE_RATE_HZ)
        self.processor_b.sample_rate_hz = active_fs
        chain = build_biquad_chain(
            dsp=target_dsp,
            fs=active_fs,
            hpf_enabled=self._last_hpf_b_enabled if self._dual_independent_eq else self._last_hpf_enabled,
            limiter_enabled=self._last_limiter_b_enabled if self._dual_independent_eq else self._last_limiter_enabled,
            bass_db=self._last_bass_b_db if self._dual_independent_eq else self._last_bass_db,
            treble_db=self._last_treble_b_db if self._dual_independent_eq else self._last_treble_db,
        )
        self.processor_b.update_chain(chain, bypassed=self._bypassed)

    def configure_routing(
        self,
        audio_mode: str = "smart_global",
        output_device_name: str = "",
        input_device_name: str = "",
        device_class: str | None = None,
        restart_if_running: bool = True,
    ) -> None:
        normalized_mode = "device_bridge" if audio_mode == "device_bridge" else "smart_global"
        norm_cls = (
            "headphone"
            if device_class == "headphone"
            else ("speaker" if device_class is not None else self._device_class)
        )
        changed = (
            normalized_mode != self._audio_mode
            or output_device_name != self._output_device_name
            or input_device_name != self._input_device_name
            or norm_cls != self._device_class
        )
        self._audio_mode = normalized_mode
        self._output_device_name = output_device_name
        self._input_device_name = input_device_name
        self._device_class = norm_cls

        if changed and restart_if_running and (
            self.is_running or self._state in ("error", "same_endpoint", "route_conflict")
        ):
            self.restart()

    def configure_dual_output(
        self,
        enabled: bool = False,
        secondary_device_name: str = "",
        delay_ms: float = 0.0,
        delay_target: str = "A",
        spatial_mode: str = "dual_stereo",
        trim_a_db: float = 0.0,
        trim_b_db: float = 0.0,
        drift_lock_enabled: bool = True,
        independent_eq: bool = False,
        restart_if_running: bool = True,
    ) -> None:
        clean_sec = str(secondary_device_name or "").strip()
        clean_spatial = spatial_mode if spatial_mode in DUAL_SPATIAL_MODES else "dual_stereo"
        clean_target = "B" if str(delay_target or "A").upper() == "B" else "A"
        clean_delay = clamp(float(delay_ms), 0.0, MAX_DUAL_DELAY_MS)

        needs_restart = (
            bool(enabled) != self._dual_enabled
            or (bool(enabled) and clean_sec != self._secondary_device_name)
        )

        self._dual_enabled = bool(enabled)
        self._secondary_device_name = clean_sec
        self._dual_delay_ms = clean_delay
        self._dual_delay_target = clean_target
        self._dual_spatial_mode = clean_spatial
        self._dual_trim_a_db = clamp(float(trim_a_db), -12.0, 0.0)
        self._dual_trim_b_db = clamp(float(trim_b_db), -12.0, 0.0)
        self._dual_drift_lock_enabled = bool(drift_lock_enabled)
        self._dual_independent_eq = bool(independent_eq)
        self._delay_line.set_delay_ms(clean_delay)
        self._drift_lock.enabled = self._dual_drift_lock_enabled

        if not self._dual_enabled:
            self._dual_active = False
            self._dual_degraded = False
            self._dual_error = ""

        if needs_restart and restart_if_running and (
            self.is_running or self._state in ("error", "same_endpoint", "route_conflict")
        ):
            self.restart()

    def set_dual_delay_ms(self, delay_ms: float, delay_target: str | None = None) -> None:
        clean_delay = round(clamp(float(delay_ms), 0.0, MAX_DUAL_DELAY_MS) * 2.0) / 2.0
        self._dual_delay_ms = clean_delay
        if delay_target is not None:
            self._dual_delay_target = "B" if str(delay_target).upper() == "B" else "A"
        self._delay_line.set_delay_ms(clean_delay)

    def set_dual_spatial_and_trims(self, spatial_mode: str, trim_a_db: float, trim_b_db: float) -> None:
        self._dual_spatial_mode = spatial_mode if spatial_mode in DUAL_SPATIAL_MODES else "dual_stereo"
        self._dual_trim_a_db = clamp(float(trim_a_db), -12.0, 0.0)
        self._dual_trim_b_db = clamp(float(trim_b_db), -12.0, 0.0)

    def set_dual_drift_lock(self, enabled: bool) -> None:
        self._dual_drift_lock_enabled = bool(enabled)
        self._drift_lock.enabled = self._dual_drift_lock_enabled

    def auto_calibrate_dual_delay(self) -> tuple[float, str]:
        """Recalcula el retardo inicial óptimo a partir de latencias WASAPI y perfil Bluetooth."""
        delay_ms, target = estimate_initial_dual_delay_ms(
            self._dual_latency_a_ms / 1000.0,
            self._dual_latency_b_ms / 1000.0,
            self._active_output_label or self._output_device_name,
            self._dual_output_label or self._secondary_device_name,
        )
        self.set_dual_delay_ms(delay_ms, delay_target=target)
        return delay_ms, target

    def start_sleep_timer(
        self,
        minutes: float,
        fade_sec: float = 5.0,
        on_complete: Callable[[], None] | None = None,
    ) -> None:
        total_sec = max(1.0, float(minutes) * 60.0)
        with self._telemetry_lock:
            self._sleep_fade_sec = clamp(float(fade_sec), 1.0, min(15.0, total_sec))
            self._sleep_end_ts = time.monotonic() + total_sec
            self._sleep_fading = False
            self._sleep_on_complete = on_complete
        self.processor.set_sleep_gain_linear(1.0)
        self.processor_b.set_sleep_gain_linear(1.0)
        log_audio(f"Temporizador de sueño programado: {minutes:.1f} min (fade {self._sleep_fade_sec:.1f}s)", "INFO")

    def cancel_sleep_timer(self) -> None:
        with self._telemetry_lock:
            self._sleep_end_ts = 0.0
            self._sleep_fading = False
            self._sleep_on_complete = None
        self.processor.set_sleep_gain_linear(1.0)
        self.processor_b.set_sleep_gain_linear(1.0)

    def get_sleep_timer_remaining_sec(self) -> float:
        with self._telemetry_lock:
            if self._sleep_end_ts <= 0.0:
                return 0.0
            return max(0.0, self._sleep_end_ts - time.monotonic())

    def _tick_sleep_timer(self) -> None:
        complete_cb: Callable[[], None] | None = None
        should_stop = False
        gain = 1.0
        fading = False

        with self._telemetry_lock:
            end_ts = self._sleep_end_ts
            if end_ts <= 0.0:
                return
            rem = end_ts - time.monotonic()
            fade_sec = self._sleep_fade_sec
            if rem <= 0.0:
                gain = 0.0
                fading = False
                should_stop = True
                complete_cb = self._sleep_on_complete
                self._sleep_end_ts = 0.0
                self._sleep_fading = False
                self._sleep_on_complete = None
            elif rem <= fade_sec:
                ratio = clamp(rem / fade_sec, 0.0, 1.0)
                gain = 0.5 * (1.0 - math.cos(math.pi * ratio))
                fading = True
                self._sleep_fading = True

        if fading or should_stop:
            self.processor.set_sleep_gain_linear(gain)
            self.processor_b.set_sleep_gain_linear(gain)

        if should_stop:
            log_audio("Temporizador de sueño finalizado tras fade-out suave; deteniendo motor.", "INFO")
            if threading.current_thread() is self._thread:
                self._sleep_stopped_by_timer = True
                self._sleep_completed_pending = complete_cb
                self._stop_event.set()
                self._test_stop_event.set()
            else:
                self.stop()
                if complete_cb is not None:
                    try:
                        complete_cb()
                    except Exception as exc:
                        log_audio(f"Error en callback on_complete de Sleep Timer: {exc}", "ERROR", exc_info=True)

    # ------------------------------------------------------------------
    # Analizador de Espectro RTA FFT (Zero-CPU cuando UI oculta / apagado)
    # ------------------------------------------------------------------
    def _push_rta_mono(self, stereo: Any) -> None:
        if np is None or self._rta_ring is None or stereo is None or stereo.shape[0] == 0:
            return
        if not (self._rta_enabled and self._ui_visible):
            return
        n_frames = min(RTA_FFT_SIZE, int(stereo.shape[0]))
        mono = (stereo[-n_frames:, 0] + stereo[-n_frames:, 1]) * 0.5
        cap = RTA_FFT_SIZE
        with self._rta_lock:
            wp = self._rta_write_pos
            end = wp + n_frames
            if end <= cap:
                np.copyto(self._rta_ring[wp:end], mono)
            else:
                first = cap - wp
                np.copyto(self._rta_ring[wp:cap], mono[:first])
                np.copyto(self._rta_ring[0 : n_frames - first], mono[first:n_frames])
            self._rta_write_pos = end % cap

    def get_rta_snapshot(self) -> dict[str, Any]:
        """
        Calcula el espectro FFT en 32 bandas logarítmicas (31 Hz - 16 kHz) con Peak Hold.
        Si RTA está desactivado o la ventana está oculta/minimizada, devuelve 0 % trabajo FFT.
        """
        if np is None or self._rta_ring is None or not (self._rta_enabled and self._ui_visible):
            return {
                "active": False,
                "freqs_hz": list(self._rta_freqs_hz),
                "levels_db": [-72.0] * RTA_BIN_COUNT,
                "peaks_db": [-72.0] * RTA_BIN_COUNT,
            }

        with self._rta_lock:
            wp = self._rta_write_pos
            cap = RTA_FFT_SIZE
            if wp == 0:
                np.copyto(self._rta_fft_scratch, self._rta_ring)
            else:
                tail = cap - wp
                np.copyto(self._rta_fft_scratch[:tail], self._rta_ring[wp:cap])
                np.copyto(self._rta_fft_scratch[tail:cap], self._rta_ring[:wp])

        self._rta_fft_scratch *= self._rta_window
        spec = np.fft.rfft(self._rta_fft_scratch)
        mags = np.abs(spec) / (RTA_FFT_SIZE * 0.5)
        sr = max(8000.0, float(self._out_sr or 48000))
        hz_per_bin = sr / float(RTA_FFT_SIZE)
        n_fft_bins = len(mags)

        for i, fc in enumerate(self._rta_freqs_hz):
            lo_f = fc / 1.12
            hi_f = fc * 1.12
            b0 = max(1, int(math.floor(lo_f / hz_per_bin)))
            b1 = min(n_fft_bins - 1, max(b0, int(math.ceil(hi_f / hz_per_bin))))
            band_mag = float(np.sqrt(np.mean(mags[b0 : b1 + 1] ** 2)))
            db = clamp(20.0 * math.log10(max(1e-4, band_mag)), -72.0, 0.0)
            prev = float(self._rta_levels_db[i])
            smoothed = prev * 0.55 + db * 0.45
            self._rta_levels_db[i] = smoothed
            self._rta_peaks_db[i] = max(smoothed, float(self._rta_peaks_db[i]) - 0.8)

        return {
            "active": True,
            "freqs_hz": list(self._rta_freqs_hz),
            "levels_db": [round(float(x), 1) for x in self._rta_levels_db],
            "peaks_db": [round(float(x), 1) for x in self._rta_peaks_db],
        }

    # ------------------------------------------------------------------
    # Ciclo de vida del Motor DSP
    # ------------------------------------------------------------------
    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _format_backend_unavailable(self) -> tuple[str, str]:
        missing: list[str] = []
        details: list[str] = []
        if np is None:
            missing.append("numpy")
            if NUMPY_IMPORT_ERROR_DETAIL:
                details.append(f"numpy -> {NUMPY_IMPORT_ERROR_DETAIL}")
        if pyaudio is None:
            missing.append("pyaudiowpatch")
            if PYAUDIO_IMPORT_ERROR_DETAIL:
                details.append(f"pyaudiowpatch -> {PYAUDIO_IMPORT_ERROR_DETAIL}")
            elif DEVICE_IMPORT_ERROR_DETAIL:
                details.append(DEVICE_IMPORT_ERROR_DETAIL)

        detail_str = " | ".join(details) if details else IMPORT_ERROR_DETAIL
        summary = f"Backend WASAPI no disponible ({', '.join(missing) or 'dependencias'}): {detail_str or 'error de importación desconocido'}"
        full_trace = "\n".join(
            tb
            for tb in (NUMPY_IMPORT_TRACEBACK.strip(), PYAUDIO_IMPORT_TRACEBACK.strip())
            if tb
        )
        return summary, (f"{summary}\n{full_trace}".strip() if full_trace else summary)

    def start(self) -> bool:
        with self._ctrl_lock:
            if self.is_running:
                return True
            if pyaudio is None or np is None:
                msg, full_details = self._format_backend_unavailable()
                with self._telemetry_lock:
                    self._last_error = msg
                    self._last_error_details = full_details
                self._set_status("error", msg)
                log_audio(full_details, "ERROR")
                return False

            self._clear_queues_and_counters()
            self._stop_event.clear()
            self._browser_stop_event.clear()
            self._thread = threading.Thread(
                target=self._stream_worker,
                name="OpenSpeakerDSPStream",
                daemon=True,
            )
            self._thread.start()
            self._browser_thread = threading.Thread(
                target=self._browser_monitor_loop,
                name="OpenSpeakerBrowserMonitor",
                daemon=True,
            )
            self._browser_thread.start()
            return True

    def stop(self) -> None:
        self.stop_resonance_tone()
        with self._ctrl_lock:
            self._stop_event.set()
            self._browser_stop_event.set()
            self._test_stop_event.set()
            thr = self._thread
            b_thr = self._browser_thread
            self._thread = None
            self._browser_thread = None
        if thr is not None and thr.is_alive() and thr is not threading.current_thread():
            thr.join(timeout=2.5)
        if b_thr is not None and b_thr.is_alive() and b_thr is not threading.current_thread():
            b_thr.join(timeout=1.5)
        try:
            self.isolator.restore_all(unmute_all_fallback=True)
        finally:
            self._clear_queues_and_counters()
            self._set_status("stopped", "Motor DSP detenido")
            log_audio("Motor DSP detenido limpiamente", "INFO")

    def restart(self) -> bool:
        self.stop()
        return self.start()

    def _compute_origin_has_signal(self, now: float) -> bool:
        return (now - self._last_in_audio_ts) < 0.75 and self._in_rms_db > -60.0

    def _compute_silent_input_seconds(self, now: float) -> float:
        if (
            self._same_endpoint_conflict
            or self._route_conflict
            or self._is_testing_speaker
            or self._tone_active
            or self._state in ("stopped", "error", "same_endpoint", "route_conflict")
        ):
            return 0.0
        if self._compute_origin_has_signal(now):
            return 0.0
        ref_ts = max(self._stream_started_ts, self._last_in_audio_ts)
        if ref_ts <= 0.0:
            ref_ts = self._first_silent_in_ts
        if ref_ts <= 0.0:
            return 0.0
        return max(0.0, now - ref_ts)

    def refresh_browser_diagnostics(self) -> dict[str, Any]:
        """Inspecciona sesiones de navegadores/apps en Windows (COM seguro + caché sin abrir PyAudio)."""
        now = time.monotonic()
        with self._telemetry_lock:
            cap_name = self._active_capture_label or self._input_device_name
            out_name = self._active_output_label or self._output_device_name
            conflict = self._same_endpoint_conflict or self._route_conflict
            origin_sig = self._compute_origin_has_signal(now)
        inputs = list_input_devices(include_loopbacks=True, force_refresh=False)
        outputs = list_output_devices(force_refresh=False)
        diag = self.isolator.get_browser_diagnostics(
            cap_name,
            out_name,
            same_endpoint_conflict=conflict,
            origin_has_signal=origin_sig,
            available_inputs=inputs,
            available_outputs=outputs,
        )
        with self._telemetry_lock:
            self._browser_diagnostics = diag
        return diag

    def auto_fix_routing(self) -> tuple[bool, str]:
        """
        Corrige automáticamente una colisión Origen == Salida buscando primero una salida física real
        y un origen [Loopback] seguro (Prioridad #1 virtual_loopbacks, Prioridad #2 otro physical_loopback).
        """
        out_dev = resolve_output_device(
            self._output_device_name,
            device_class=self._device_class,
            physical_only=(not self._output_device_name or is_virtual_device(self._output_device_name)),
        )
        if out_dev is not None and not is_physical_output_device(out_dev):
            phys_fallback = resolve_output_device("", device_class=self._device_class, physical_only=True)
            if phys_fallback is not None:
                out_dev = phys_fallback
        out_b_dev = (
            resolve_secondary_output_device(self._secondary_device_name, primary_device=out_dev)
            if (self._dual_enabled and self._secondary_device_name)
            else None
        )
        inputs = list_input_devices(include_loopbacks=True, force_refresh=False)
        safe_cap = find_non_colliding_capture_device(out_dev, out_b_dev, inputs=inputs)
        if safe_cap is None:
            return (
                False,
                "Solo hay 1 salida física activa. Conecta una 2.ª bocina/audífono o instala VB-Cable.",
            )
        self.configure_routing(
            audio_mode="device_bridge",
            output_device_name=out_dev.name if out_dev is not None else self._output_device_name,
            input_device_name=safe_cap.name,
            restart_if_running=True,
        )
        log_audio(f"Ruta corregida automáticamente: Origen -> {safe_cap.name}", "INFO")
        return True, f"Ruta corregida: Origen -> {safe_cap.name}"

    def sync_capture_to_browser_endpoint(self) -> tuple[bool, str]:
        """
        Sincroniza el dispositivo Origen WASAPI con el endpoint donde reproduce el navegador activo,
        PROHIBIENDO estrictamente elegir el loopback del mismo dispositivo que Salida Física A.
        """
        diag = self.refresh_browser_diagnostics()
        rec_cap = str(diag.get("recommended_capture_name") or "").strip()
        if not diag.get("can_sync_capture") or not rec_cap:
            return False, str(
                diag.get("detail")
                or "No hay otro origen loopback disponible para sincronizar el navegador."
            )
        out_dev = resolve_output_device(self._output_device_name)
        inputs = list_input_devices(include_loopbacks=True, force_refresh=False)
        matched = find_loopback_for_endpoint_name(rec_cap, inputs=inputs)
        if matched is not None and out_dev is not None and are_same_physical_endpoint(matched, out_dev):
            return (
                False,
                f"Evitada auto-colisión: el navegador suena directo en '{out_dev.name}'. "
                "Redirígelo en Mezclador de Apps de Windows o usa VB-Cable.",
            )
        target_name = matched.name if matched is not None else rec_cap
        self.configure_routing(
            audio_mode="device_bridge",
            output_device_name=self._output_device_name,
            input_device_name=target_name,
            restart_if_running=True,
        )
        return True, f"Origen sincronizado con navegador: {target_name}"

    def _browser_monitor_loop(self) -> None:
        with com_thread_scope():
            first_wait = 0.8
            while not self._browser_stop_event.wait(first_wait):
                first_wait = 1.5
                if self._stop_event.is_set():
                    break
                if not self._ui_visible or self._is_testing_speaker or self._tone_active:
                    continue
                try:
                    self.refresh_browser_diagnostics()
                except Exception as exc:
                    log_audio(f"Advertencia en monitor de sesiones de navegador: {exc}", "DEBUG")

    def _clear_queues_and_counters(self) -> None:
        for q_obj in (self._audio_queue, self._audio_b_queue):
            while True:
                try:
                    q_obj.get_nowait()
                except queue.Empty:
                    break
        self._out_a_fifo.clear()
        with self._carry_lock:
            self._out_carry.clear()
        with self._carry_b_lock:
            self._out_b_carry.clear()
        self._delay_line.reset()
        self._drift_lock.reset()
        with self._telemetry_lock:
            self._peak_level = 0.0
            self._rms_db = -60.0
            self._out_rms_db = -96.0
            self._last_rms_linear = 0.0
            self._in_rms_db = -96.0
            self._last_in_rms_linear = 0.0
            self._last_in_audio_ts = 0.0
            self._last_input_cb_ts = 0.0
            self._first_silent_in_ts = 0.0
            self._stream_started_ts = 0.0
            self._limiter_engaged = False
            self._last_audio_ts = 0.0
            self._frames_captured = 0
            self._frames_played = 0
            self._same_endpoint_conflict = False
            self._route_conflict = False
            self._dual_active = False
            self._dual_degraded = False
            self._dual_b_disconnected_flag = False
            self._dual_error = ""

    def get_telemetry(self) -> dict[str, Any]:
        now = time.monotonic()
        active_proc = self._active_test_proc or self.dsp_processor
        headroom_db, lim_red_db = active_proc.get_headroom_metrics()
        eq_delta_db, eq_rms_delta_db, eq_verified = active_proc.get_eq_verification_metrics()
        buf_latency_ms = self._out_a_fifo.get_latency_ms()
        with self._telemetry_lock:
            has_signal = (now - self._last_audio_ts) < 0.75 and self._last_rms_linear > 1e-5
            origin_has_signal = self._compute_origin_has_signal(now)
            silent_input_seconds = self._compute_silent_input_seconds(now)
            cb_fresh = self._last_input_cb_ts > 0.0 and (now - self._last_input_cb_ts) < 1.0
            live_in_rms_db = round(self._in_rms_db, 2) if cb_fresh else -96.0
            live_out_rms_db = (
                round(self._out_rms_db, 2)
                if (cb_fresh or (now - self._last_audio_ts) < 1.0)
                else -96.0
            )
            sleep_rem = max(0.0, self._sleep_end_ts - now) if self._sleep_end_ts > 0.0 else 0.0
            return {
                "state": self._state,
                "message": self._status_message,
                "sample_rate": self._out_sr,
                "in_sample_rate": self._in_sr,
                "in_channels": self._in_ch,
                "out_channels": self._out_ch,
                "in_format": self._in_fmt_name,
                "out_format": self._out_fmt_name,
                "output_name": self._active_output_label,
                "capture_name": self._active_capture_label,
                "audio_mode": self._audio_mode,
                "device_class": self._device_class,
                "peak_level": self._peak_level if has_signal else 0.0,
                "rms_db": max(-60.0, self._rms_db) if has_signal else -60.0,
                "input_rms_db": live_in_rms_db,
                "output_rms_db": live_out_rms_db,
                "in_rms_db": live_in_rms_db if origin_has_signal else -60.0,
                "origin_has_signal": origin_has_signal,
                "input_signal_active": origin_has_signal,
                "silent_input_seconds": round(silent_input_seconds, 2),
                "buffer_latency_ms": buf_latency_ms,
                "headroom_db": headroom_db if has_signal else 24.0,
                "limiter_reduction_db": lim_red_db if has_signal else 0.0,
                "limiter_engaged": self._limiter_engaged and has_signal,
                "eq_delta_db": eq_delta_db if has_signal else 0.0,
                "eq_rms_delta_db": eq_rms_delta_db if has_signal else 0.0,
                "eq_processing_verified": bool(eq_verified and has_signal and not self._bypassed),
                "startup_probe_delta_db": self._startup_probe_delta_db,
                "dsp_revision": self._dsp_revision,
                "browser_diagnostics": dict(self._browser_diagnostics),
                "frames_captured": self._frames_captured,
                "frames_played": self._frames_played,
                "isolated_sessions": 0,
                "same_endpoint": self._same_endpoint_conflict,
                "route_conflict": self._route_conflict,
                "driver_blocks_loopback": False,
                "has_signal": has_signal,
                "last_error": self._last_error,
                "last_error_details": self._last_error_details,
                "is_testing_speaker": self._is_testing_speaker,
                "tone_active": self._tone_active,
                "tone_freq_hz": self._tone_freq_hz,
                "rta_enabled": self._rta_enabled,
                "sleep_remaining_sec": round(sleep_rem, 1),
                "sleep_fading": self._sleep_fading,
                "dual_enabled": self._dual_enabled,
                "dual_active": self._dual_active,
                "dual_degraded": self._dual_degraded,
                "dual_output_name": self._dual_output_label,
                "dual_delay_ms": round(self._delay_line.delay_ms, 1),
                "dual_delay_target": self._dual_delay_target,
                "dual_spatial_mode": self._dual_spatial_mode,
                "dual_drift_ppm": self._drift_lock.drift_ppm,
                "dual_latency_a_ms": round(self._dual_latency_a_ms, 1),
                "dual_latency_b_ms": round(self._dual_latency_b_ms, 1),
                "dual_error": self._dual_error,
            }

    def _set_status(self, state: str, message: str) -> None:
        with self._telemetry_lock:
            self._state = state
            self._status_message = message
        if self.on_status_change is not None:
            try:
                self.on_status_change(self.get_telemetry())
            except Exception as exc:
                log_audio(f"Error en callback on_status_change: {exc}", "ERROR", exc_info=True)

    def set_on_routing_resolved(
        self,
        callback: Callable[
            [AudioDeviceInfo | None, AudioDeviceInfo | None, AudioDeviceInfo | None, str],
            None,
        ]
        | None,
    ) -> None:
        self.on_routing_resolved = callback

    def _notify_routing_resolved(
        self,
        origin_device: AudioDeviceInfo | None,
        out_a_device: AudioDeviceInfo | None,
        out_b_device: AudioDeviceInfo | None,
        warning_msg: str = "",
    ) -> None:
        cb = self.on_routing_resolved
        if cb is None:
            return
        try:
            cb(origin_device, out_a_device, out_b_device, str(warning_msg or ""))
        except Exception as exc:
            log_audio(f"Error en callback on_routing_resolved: {exc}", "ERROR", exc_info=True)

    def _resolve_stream_devices(self) -> tuple[AudioDeviceInfo | None, AudioDeviceInfo | None]:
        out_dev = resolve_output_device(
            self._output_device_name,
            device_class=self._device_class,
            physical_only=(not str(self._output_device_name or "").strip()),
        )
        out_b_dev = (
            resolve_secondary_output_device(self._secondary_device_name, primary_device=out_dev)
            if (self._dual_enabled and self._secondary_device_name)
            else None
        )
        in_dev = resolve_capture_device(
            self._input_device_name,
            preferred_output=out_dev,
            secondary_output=out_b_dev,
            avoid_collision=True,
            prefer_virtual_cable=(self._device_class == "headphone"),
        )
        return in_dev, out_dev

    @staticmethod
    def _push_queue_drop_oldest(q_obj: queue.Queue[bytes], payload: bytes) -> None:
        try:
            q_obj.put_nowait(payload)
        except queue.Full:
            try:
                q_obj.get_nowait()
            except queue.Empty:
                return
            try:
                q_obj.put_nowait(payload)
            except queue.Full:
                return

    # ------------------------------------------------------------------
    # Callbacks no bloqueantes de PyAudioWPatch (A + B)
    # ------------------------------------------------------------------
    def _on_input_data(
        self,
        in_data: bytes,
        frame_count: int,
        _time_info: dict[str, Any],
        status_flags: int,
    ) -> tuple[None, int]:
        if self._stop_event.is_set():
            return (None, pyaudio.paComplete)
        if self._is_testing_speaker or self._tone_active or not in_data:
            return (None, pyaudio.paContinue)

        try:
            stereo_raw = _bytes_to_stereo_float32(in_data, self._in_ch, self._in_is_float32)
            if stereo_raw is None or stereo_raw.shape[0] == 0:
                return (None, pyaudio.paContinue)

            n_frames = int(stereo_raw.shape[0])
            # Remuestrear ANTES de BiquadBlockProcessor para operar siempre el DSP a out_sr exacto
            if self._in_sr != self._out_sr:
                stereo = resample_audio_block(
                    stereo_raw, self._in_sr, self._out_sr, self._resample_a_scratch
                )
            else:
                stereo = stereo_raw

            in_rms = _stereo_rms_zero_alloc(stereo)
            in_rms_db = _rms_to_dbfs(in_rms, floor_db=-96.0)

            proc_a, peak, rms, lim_hit = self.dsp_processor.process_block_numpy(stereo)

            # Alimentar el buffer circular del RTA sin calcular FFT aquí (a out_sr)
            self._push_rta_mono(proc_a)

            out_rms_db = _rms_to_dbfs(rms, floor_db=-96.0)
            now = time.monotonic()
            with self._telemetry_lock:
                self._frames_captured += n_frames
                self._last_input_cb_ts = now
                self._in_rms_db = in_rms_db
                self._last_in_rms_linear = in_rms
                if in_rms_db > -60.0:
                    self._last_in_audio_ts = now
                    self._first_silent_in_ts = 0.0
                elif self._first_silent_in_ts <= 0.0:
                    self._first_silent_in_ts = now
                self._peak_level = 0.45 * self._peak_level + 0.55 * peak
                self._rms_db = max(-60.0, out_rms_db)
                self._out_rms_db = out_rms_db
                self._last_rms_linear = rms
                self._limiter_engaged = lim_hit
                if rms > 1e-5:
                    self._last_audio_ts = now

            if self._dual_active and not self._dual_degraded:
                if self._dual_independent_eq:
                    proc_b, _, _, _ = self.processor_b.process_block_numpy(stereo)
                else:
                    proc_b = proc_a

                delayed = self._delay_line.process(
                    proc_a if self._dual_delay_target == "A" else proc_b
                )
                sig_a = delayed if self._dual_delay_target == "A" else proc_a
                sig_b = delayed if self._dual_delay_target == "B" else proc_b

                sig_a = apply_dual_spatial_and_trim(
                    sig_a,
                    role="A",
                    spatial_mode=self._dual_spatial_mode,
                    trim_db=self._dual_trim_a_db,
                )
                sig_b = apply_dual_spatial_and_trim(
                    sig_b,
                    role="B",
                    spatial_mode=self._dual_spatial_mode,
                    trim_db=self._dual_trim_b_db,
                )

                out_b_stereo = self._drift_lock.resample_block(sig_b, self._out_sr, self._out_b_sr)
                bytes_a = _stereo_float32_to_output_bytes(sig_a, self._out_ch, self._out_is_float32)
                bytes_b = _stereo_float32_to_output_bytes(out_b_stereo, self._out_b_ch, self._out_b_is_float32)
                if bytes_a:
                    self._out_a_fifo.write(bytes_a)
                if bytes_b:
                    self._push_queue_drop_oldest(self._audio_b_queue, bytes_b)
            else:
                out_bytes = _stereo_float32_to_output_bytes(
                    proc_a, self._out_ch, self._out_is_float32
                )
                if out_bytes:
                    self._out_a_fifo.write(out_bytes)

            return (None, pyaudio.paContinue)
        except Exception as exc:
            tb = traceback.format_exc()
            log_audio(f"Excepción en callback de captura (_on_input_data): {exc}\n{tb}", "ERROR")
            with self._telemetry_lock:
                self._last_error = str(exc)
                self._last_error_details = f"{exc}\n{tb}"
            self._stop_event.set()
            return (None, pyaudio.paAbort)

    def _on_output_data(
        self,
        _in_data: Any,
        frame_count: int,
        _time_info: dict[str, Any],
        status_flags: int,
    ) -> tuple[bytes, int]:
        sample_width = 4 if self._out_is_float32 else 2
        expected_bytes = max(1, int(frame_count)) * max(1, self._out_ch) * sample_width

        if self._stop_event.is_set():
            return (b"\x00" * expected_bytes, pyaudio.paComplete)
        if self._is_testing_speaker or self._tone_active:
            return (b"\x00" * expected_bytes, pyaudio.paContinue)

        try:
            chunk = self._out_a_fifo.read(expected_bytes)
            with self._telemetry_lock:
                self._frames_played += int(frame_count)
            return (chunk, pyaudio.paContinue)
        except Exception as exc:
            tb = traceback.format_exc()
            log_audio(f"Excepción en callback de salida A (_on_output_data): {exc}\n{tb}", "ERROR")
            with self._telemetry_lock:
                self._last_error = str(exc)
                self._last_error_details = f"{exc}\n{tb}"
            self._stop_event.set()
            return (b"\x00" * expected_bytes, pyaudio.paAbort)

    def _on_output_b_data(
        self,
        _in_data: Any,
        frame_count: int,
        _time_info: dict[str, Any],
        status_flags: int,
    ) -> tuple[bytes, int]:
        sample_width = 4 if self._out_b_is_float32 else 2
        frame_bytes = max(1, self._out_b_ch) * sample_width
        expected_bytes = max(1, int(frame_count)) * frame_bytes

        if self._stop_event.is_set() or self._dual_degraded:
            return (b"\x00" * expected_bytes, pyaudio.paComplete)
        if self._is_testing_speaker or self._tone_active:
            return (b"\x00" * expected_bytes, pyaudio.paContinue)

        try:
            with self._carry_b_lock:
                while len(self._out_b_carry) < expected_bytes:
                    try:
                        blk = self._audio_b_queue.get_nowait()
                        self._out_b_carry.extend(blk)
                    except queue.Empty:
                        break

                if len(self._out_b_carry) >= expected_bytes:
                    chunk = bytes(self._out_b_carry[:expected_bytes])
                    del self._out_b_carry[:expected_bytes]
                else:
                    have = bytes(self._out_b_carry)
                    self._out_b_carry.clear()
                    chunk = have + (b"\x00" * (expected_bytes - len(have)))

                queued_frames = (len(self._out_b_carry) // frame_bytes) + (
                    self._audio_b_queue.qsize() * self.block_frames
                )
            self._drift_lock.update(float(queued_frames))
            return (chunk, pyaudio.paContinue)
        except Exception as exc:
            # Si Bocina B (ej. Bluetooth) se apaga en vivo, degradar B sin interrumpir Bocina A
            log_audio(f"Bocina B desconectada o error en salida secundaria: {exc}", "WARN", exc_info=True)
            with self._telemetry_lock:
                self._dual_degraded = True
                self._dual_b_disconnected_flag = True
                self._dual_error = f"Bocina B desconectada: {exc}"
            return (b"\x00" * expected_bytes, pyaudio.paComplete)

    # ------------------------------------------------------------------
    # Hilo supervisor / Heartbeat (con soporte Dual A + B y Sleep Timer)
    # ------------------------------------------------------------------
    def _stream_worker(self) -> None:
        pa = None
        in_stream = None
        out_stream = None
        out_b_stream = None
        pa_marked_active = False

        in_dev: AudioDeviceInfo | None = None
        out_dev: AudioDeviceInfo | None = None
        out_b_dev: AudioDeviceInfo | None = None
        out_a_host_api = "Windows WASAPI"
        out_b_host_api = "Windows WASAPI"

        with com_thread_scope():
            try:
                now_ts = time.monotonic()
                wait_backoff = self._next_allowed_start_ts - now_ts
                if wait_backoff > 0.0:
                    log_audio(
                        f"Aplicando espera progresiva de {wait_backoff:.1f} s tras fallos consecutivos de audio...",
                        "WARN",
                    )
                    if self._stop_event.wait(wait_backoff):
                        return

                log_audio("Iniciando motor WASAPI en modo callback...", "INFO")
                in_dev, out_dev = self._resolve_stream_devices()
                if in_dev is None or out_dev is None:
                    msg = "No se encontraron dispositivos WASAPI válidos para origen y salida"
                    with self._telemetry_lock:
                        self._last_error = msg
                        self._last_error_details = msg
                    self._set_status("error", msg)
                    self._notify_routing_resolved(in_dev, out_dev, None, msg)
                    log_audio(msg, "ERROR")
                    return

                routing_warning = ""
                if are_same_physical_endpoint(in_dev, out_dev):
                    req_in_sr = int(in_dev.default_sample_rate)
                    req_out_sr = int(out_dev.default_sample_rate)
                    req_in_ch = max(1, int(in_dev.max_input_channels))
                    req_out_ch = max(1, int(out_dev.max_output_channels))
                    with self._telemetry_lock:
                        self._in_sr = req_in_sr
                        self._out_sr = req_out_sr
                        self._in_ch = req_in_ch
                        self._out_ch = req_out_ch
                        self._active_capture_label = in_dev.name
                        self._active_output_label = out_dev.name
                        self._last_error = ""
                        self._last_error_details = ""

                    log_audio(
                        f"Enrutamiento WASAPI resuelto:\n"
                        f"  - Origen (Loopback/Entrada): [{in_dev.index}] {in_dev.name} | {req_in_sr} Hz | {req_in_ch} ch | loopback={in_dev.is_loopback}\n"
                        f"  - Salida física A (Principal): [{out_dev.index}] {out_dev.name} | {req_out_sr} Hz | {req_out_ch} ch",
                        "INFO",
                    )

                    single_env = is_single_output_environment()
                    if single_env:
                        with self._telemetry_lock:
                            self._same_endpoint_conflict = True
                            self._route_conflict = False
                        msg = (
                            f"EN ESPERA (1 SALIDA): Origen '{in_dev.name}' y Salida '{out_dev.name}' comparten hardware. "
                            "Conecta una 2.ª bocina/audífono o usa VB-Cable y pulsa 'Actualizar dispositivos'. "
                            "Puedes probar la EQ ahora con Ruido Rosa o Detector de Resonancias."
                        )
                        log_audio(msg, "WARN")
                        self._set_status("same_endpoint", msg)
                    else:
                        with self._telemetry_lock:
                            self._same_endpoint_conflict = False
                            self._route_conflict = True
                        msg = (
                            f"CONFLICTO DE RUTA (MISMO DISPOSITIVO): Origen '{in_dev.name}' y Salida '{out_dev.name}' "
                            "comparten hardware pese a existir otras salidas. Pulsa 'Corregir ruta automáticamente'."
                        )
                        log_audio(msg, "WARN")
                        self._set_status("route_conflict", msg)
                    self._notify_routing_resolved(in_dev, out_dev, None, msg)
                    while not self._stop_event.wait(0.25):
                        pass
                    return

                def _resolve_dual_target(
                    cur_in: AudioDeviceInfo,
                    cur_out: AudioDeviceInfo,
                    *,
                    force_refresh_inputs: bool = False,
                ) -> tuple[AudioDeviceInfo, AudioDeviceInfo | None, str]:
                    if not self._dual_enabled:
                        return cur_in, None, ""
                    sec_pref = str(self._secondary_device_name or "").strip()
                    out_b_candidate: AudioDeviceInfo | None = None
                    if sec_pref:
                        raw_b = resolve_output_device(sec_pref, physical_only=False)
                        if raw_b is not None and are_same_physical_endpoint(raw_b, cur_out):
                            out_b_candidate = raw_b
                        else:
                            out_b_candidate = resolve_secondary_output_device(
                                sec_pref,
                                primary_device=cur_out,
                                physical_only=True,
                            )
                    avail_inputs = list_input_devices(
                        include_loopbacks=True,
                        force_refresh=force_refresh_inputs,
                    )
                    dual_res = resolve_dual_output_routing(
                        cur_in,
                        cur_out,
                        out_b_candidate,
                        dual_enabled=True,
                        available_inputs=avail_inputs,
                    )
                    new_in = (
                        dual_res.input_device
                        if (dual_res.origin_reassigned and dual_res.input_device is not None)
                        else cur_in
                    )
                    if not dual_res.ok:
                        log_audio(f"Salida Dual omitida por seguridad: {dual_res.message}", "WARN")
                        with self._telemetry_lock:
                            self._dual_error = dual_res.message or "Bocina B no disponible."
                            self._dual_active = False
                        return new_in, None, dual_res.message
                    with self._telemetry_lock:
                        self._dual_error = ""
                    return new_in, dual_res.output_b, dual_res.warning_msg

                in_dev, out_b_dev, routing_warning = _resolve_dual_target(in_dev, out_dev)

                req_in_sr = int(in_dev.default_sample_rate)
                req_out_sr = int(out_dev.default_sample_rate)
                req_in_ch = max(1, int(in_dev.max_input_channels))
                req_out_ch = max(1, int(out_dev.max_output_channels))

                with self._telemetry_lock:
                    self._in_sr = req_in_sr
                    self._out_sr = req_out_sr
                    self._in_ch = req_in_ch
                    self._out_ch = req_out_ch
                    self._active_capture_label = in_dev.name
                    self._active_output_label = out_dev.name
                    self._last_error = ""
                    self._last_error_details = ""

                dual_line = (
                    f"\n  - Salida física B (Dual): [{out_b_dev.index}] {out_b_dev.name} | "
                    f"{int(out_b_dev.default_sample_rate)} Hz | {max(1, int(out_b_dev.max_output_channels))} ch"
                    if out_b_dev is not None
                    else ""
                )
                log_audio(
                    f"Enrutamiento WASAPI resuelto:\n"
                    f"  - Origen (Loopback/Entrada): [{in_dev.index}] {in_dev.name} | {req_in_sr} Hz | {req_in_ch} ch | loopback={in_dev.is_loopback}\n"
                    f"  - Salida física A (Principal): [{out_dev.index}] {out_dev.name} | {req_out_sr} Hz | {req_out_ch} ch"
                    f"{dual_line}",
                    "INFO",
                )
                self._notify_routing_resolved(in_dev, out_dev, out_b_dev, routing_warning)

                actual_in_sr = req_in_sr
                actual_in_ch = req_in_ch
                in_fmt_name = "float32"
                actual_out_sr = req_out_sr
                actual_out_ch = req_out_ch
                out_fmt_name = "float32"
                actual_out_b_sr = req_out_sr
                actual_out_b_ch = req_out_ch
                out_b_fmt_name = "float32"
                in_is_f32 = True
                out_is_f32 = True
                lat_a_sec = 0.020
                lat_b_sec = 0.0
                dual_ready = False

                # Hasta 1 re-enumeración completa segura de PortAudio si una salida falla con -9996
                for attempt in range(2):
                    if attempt == 1:
                        log_audio(
                            "Re-enumerando dispositivos PortAudio (intento 2/2) tras Error -9996 "
                            "para actualizar índices Bluetooth obsoletos...",
                            "WARN",
                        )
                        _safe_close_streams_and_pa(
                            pa,
                            [("entrada", in_stream), ("salida A", out_stream), ("salida B", out_b_stream)],
                            mark_inactive=pa_marked_active,
                        )
                        pa = None
                        in_stream = None
                        out_stream = None
                        out_b_stream = None
                        pa_marked_active = False

                        clear_wasapi_device_cache()
                        list_input_devices(include_loopbacks=True, force_refresh=True)
                        list_output_devices(force_refresh=True)
                        ref_in, ref_out = self._resolve_stream_devices()
                        if ref_in is None or ref_out is None:
                            raise OSError(-9996, f"Dispositivo '{out_dev.name}' no disponible tras re-enumerar")
                        in_dev, out_dev = ref_in, ref_out
                        in_dev, out_b_dev, _ = _resolve_dual_target(
                            in_dev,
                            out_dev,
                            force_refresh_inputs=False,
                        )
                        req_in_sr = int(in_dev.default_sample_rate)
                        req_out_sr = int(out_dev.default_sample_rate)
                        req_in_ch = max(1, int(in_dev.max_input_channels))
                        req_out_ch = max(1, int(out_dev.max_output_channels))
                        with self._telemetry_lock:
                            self._active_capture_label = in_dev.name
                            self._active_output_label = out_dev.name

                    with PORTAUDIO_LOCK:
                        mark_portaudio_stream_active()
                        pa_marked_active = True
                        pa = pyaudio.PyAudio()

                        # El origen Loopback permanece estrictamente en WASAPI (sin fallback DirectSound/MME)
                        live_in_idx = resolve_live_device_index(pa, in_dev, is_input=True)
                        in_stream, actual_in_sr, actual_in_ch, in_fmt_name = _open_stream_with_fallback(
                            pa,
                            device_index=live_in_idx,
                            channels=req_in_ch,
                            rate=req_in_sr,
                            is_input=True,
                            frames_per_buffer=self.block_frames,
                            stream_callback=self._on_input_data,
                        )

                        # Salida física A con preservación de -9996 y fallback WASAPI -> DirectSound -> MME
                        live_out_idx = resolve_live_device_index(pa, out_dev, is_input=False)
                        try:
                            (
                                out_stream,
                                actual_out_sr,
                                actual_out_ch,
                                out_fmt_name,
                                out_a_host_api,
                                _used_out_idx,
                                _used_out_name,
                            ) = _open_physical_output_with_host_fallback(
                                pa,
                                out_dev,
                                label="A",
                                device_index=live_out_idx,
                                channels=req_out_ch,
                                rate=req_out_sr,
                                frames_per_buffer=self.block_frames,
                                stream_callback=self._on_output_data,
                                in_rate=actual_in_sr,
                            )
                        except OSError as out_exc:
                            if _is_device_unavailable_error(out_exc) and attempt == 0:
                                log_audio(
                                    f"Salida A '{out_dev.name}' falló con -9996 incluso tras probar DirectSound/MME; "
                                    "cerrando streams abiertos antes de re-enumerar PortAudio...",
                                    "WARN",
                                )
                                continue
                            raise

                        in_is_f32 = in_fmt_name == "float32"
                        out_is_f32 = out_fmt_name == "float32"
                        lat_a_sec = _safe_stream_output_latency(out_stream, 0.020)

                        actual_out_b_sr = actual_out_sr
                        actual_out_b_ch = actual_out_ch
                        out_b_fmt_name = out_fmt_name
                        out_b_host_api = "Windows WASAPI"
                        lat_b_sec = 0.0
                        dual_ready = False

                        if out_b_dev is not None:
                            try:
                                live_b_idx = resolve_live_device_index(pa, out_b_dev, is_input=False)
                                (
                                    out_b_stream,
                                    actual_out_b_sr,
                                    actual_out_b_ch,
                                    out_b_fmt_name,
                                    out_b_host_api,
                                    used_b_idx,
                                    used_b_name,
                                ) = _open_physical_output_with_host_fallback(
                                    pa,
                                    out_b_dev,
                                    label="B",
                                    device_index=live_b_idx,
                                    channels=max(1, int(out_b_dev.max_output_channels)),
                                    rate=int(out_b_dev.default_sample_rate),
                                    frames_per_buffer=self.block_frames,
                                    stream_callback=self._on_output_b_data,
                                    in_rate=actual_out_sr,
                                )
                                lat_b_sec = _safe_stream_output_latency(out_b_stream, 0.025)
                                dual_ready = True
                                log_audio(
                                    f"Salida Dual activa -> Bocina B [{used_b_idx}] {used_b_name} "
                                    f"({out_b_host_api}) | {actual_out_b_sr} Hz/{actual_out_b_ch} ch ({out_b_fmt_name})",
                                    "INFO",
                                )
                            except Exception as b_exc:
                                b_msg = (
                                    _format_device_unavailable_error(out_b_dev.name, b_exc)
                                    if _is_device_unavailable_error(b_exc)
                                    else str(b_exc)
                                )
                                log_audio(
                                    f"No se pudo abrir Salida Dual B '{out_b_dev.name}' tras fallback "
                                    f"DirectSound/MME ({b_exc}). Degradando limpiamente y continuando solo con Salida A.",
                                    "WARN",
                                )
                                out_b_stream = None
                                with self._telemetry_lock:
                                    self._dual_error = f"Salida Dual omitida: {b_msg}"
                                    self._dual_degraded = True
                        break

                self._out_a_fifo.configure(
                    sample_rate_hz=actual_out_sr,
                    channels=actual_out_ch,
                    is_float32=out_is_f32,
                    max_latency_ms=MAX_OUTPUT_BUFFER_MS,
                )
                self._delay_line = RingBufferDelayLine(
                    sample_rate_hz=actual_out_sr,
                    max_block=max(4096, self.block_frames * 4),
                )
                self._drift_lock = DriftLockController(
                    target_fill_frames=max(2048.0, float(actual_out_b_sr) * 0.042),
                    sample_rate_hz=actual_out_b_sr,
                )
                self._drift_lock.enabled = self._dual_drift_lock_enabled

                if dual_ready and out_b_dev is not None:
                    saved_pair = self.dual_sync_store.get_pair(out_dev.name, out_b_dev.name)
                    if saved_pair is not None and self._dual_delay_ms <= 0.0:
                        self._dual_delay_ms = float(saved_pair.get("delay_ms", 0.0))
                        self._dual_delay_target = str(saved_pair.get("delay_target") or "A")
                    elif self._dual_delay_ms <= 0.0:
                        est_ms, est_target = estimate_initial_dual_delay_ms(
                            lat_a_sec, lat_b_sec, out_dev.name, out_b_dev.name
                        )
                        if est_ms > 0.0:
                            self._dual_delay_ms = est_ms
                            self._dual_delay_target = est_target
                    self._delay_line.set_delay_ms(self._dual_delay_ms)

                with self._telemetry_lock:
                    self._in_sr = actual_in_sr
                    self._out_sr = actual_out_sr
                    self._out_b_sr = actual_out_b_sr
                    self._in_ch = actual_in_ch
                    self._out_ch = actual_out_ch
                    self._out_b_ch = actual_out_b_ch
                    self._in_fmt_name = in_fmt_name
                    self._out_fmt_name = out_fmt_name
                    self._out_b_fmt_name = out_b_fmt_name
                    self._in_is_float32 = in_is_f32
                    self._out_is_float32 = out_is_f32
                    self._out_b_is_float32 = out_b_fmt_name == "float32"
                    self._active_output_host_api = out_a_host_api
                    self._active_dual_host_api = out_b_host_api if dual_ready else ""
                    self._dual_active = dual_ready
                    self._dual_degraded = bool(out_b_dev is not None and not dual_ready)
                    self._dual_output_label = out_b_dev.name if (dual_ready and out_b_dev) else ""
                    self._dual_latency_a_ms = lat_a_sec * 1000.0
                    self._dual_latency_b_ms = lat_b_sec * 1000.0
                    if dual_ready:
                        self._dual_error = ""

                # Reconstruir cadenas DSP siempre a out_sr (remuestreo ocurre ANTES de Biquad)
                self.processor.sample_rate_hz = float(actual_out_sr)
                self.processor_b.sample_rate_hz = float(actual_out_sr)
                if actual_in_sr != actual_out_sr:
                    rs_kind = "scipy.resample_poly" if scipy_signal is not None else "FIR Sinc NumPy"
                    log_audio(
                        f"Remuestreo previo al DSP activo ({rs_kind}): {actual_in_sr} Hz -> {actual_out_sr} Hz (DSP a {actual_out_sr} Hz)",
                        "INFO",
                    )
                with self._dsp_cfg_lock:
                    last_dsp_ref = self._last_dsp
                    bypass_ref = self._bypassed
                    hpf_ref = self._last_hpf_enabled
                    lim_ref = self._last_limiter_enabled
                    bass_ref = self._last_bass_db
                    treble_ref = self._last_treble_db
                    fit_ref = self._last_fit_mode
                    cf_en_ref = self._last_crossfeed_enabled
                    cf_str_ref = self._last_crossfeed_strength
                    sib_en_ref = self._last_sibilance_guard_enabled
                    sib_hz_ref = self._last_sibilance_guard_hz

                if last_dsp_ref is not None:
                    chain = build_biquad_chain(
                        dsp=last_dsp_ref,
                        fs=float(actual_out_sr),
                        hpf_enabled=hpf_ref,
                        limiter_enabled=lim_ref,
                        bass_db=bass_ref,
                        treble_db=treble_ref,
                        fit_mode=fit_ref,
                        crossfeed_enabled=cf_en_ref,
                        crossfeed_strength=cf_str_ref,
                        sibilance_guard_enabled=sib_en_ref,
                        sibilance_guard_hz=sib_hz_ref,
                    )
                    self.processor.update_chain(chain, bypassed=bypass_ref)
                    if not self._dual_independent_eq:
                        self.processor_b.update_chain(chain, bypassed=bypass_ref)

                    if np is not None:
                        probe_proc = BiquadBlockProcessor(sample_rate_hz=float(actual_out_sr), max_block_frames=1024)
                        probe_proc.update_chain(chain, bypassed=False)
                        t_arr = np.arange(1024, dtype=np.float32) / float(actual_out_sr)
                        probe_sig = (
                            0.22 * np.sin(2.0 * math.pi * 80.0 * t_arr)
                            + 0.22 * np.sin(2.0 * math.pi * 2400.0 * t_arr)
                        ).astype(np.float32)
                        probe_stereo = np.column_stack((probe_sig, probe_sig * 0.85)).astype(np.float32)
                        probe_proc.process_block_numpy(probe_stereo)
                        p_delta, p_rms_delta, p_ok = probe_proc.get_eq_verification_metrics()
                        active_slots = sum(
                            1 for st in probe_proc._snapshot.stages if not st.is_identity
                        )
                        with self._telemetry_lock:
                            self._startup_probe_delta_db = p_delta
                        log_audio(
                            f"Verificación DSP Biquad al iniciar ({actual_out_sr} Hz): "
                            f"{active_slots}/{len(probe_proc._snapshot.stages)} etapas activas | "
                            f"pre_gain={chain.get('pre_gain_db', 0.0):.2f} dB | "
                            f"crossfeed={bool((chain.get('crossfeed') or {}).get('enabled', False))} | "
                            f"delta={p_delta:.2f} dB (rms_delta={p_rms_delta:.2f} dB, verified={p_ok})",
                            "INFO",
                        )

                if self._dual_independent_eq and self._last_dsp_b is not None:
                    self.update_dual_b_dsp_settings(
                        self._last_dsp_b,
                        hpf_enabled=self._last_hpf_b_enabled,
                        limiter_enabled=self._last_limiter_b_enabled,
                        bass_db=self._last_bass_b_db,
                        treble_db=self._last_treble_b_db,
                    )
                self.processor.reset_states()
                self.processor_b.reset_states()

                with PORTAUDIO_LOCK:
                    if hasattr(out_stream, "start_stream"):
                        out_stream.start_stream()
                    if out_b_stream is not None and hasattr(out_b_stream, "start_stream"):
                        out_b_stream.start_stream()
                    if hasattr(in_stream, "start_stream"):
                        in_stream.start_stream()

                with self._telemetry_lock:
                    self._stream_started_ts = time.monotonic()
                    self._consecutive_fatal_failures = 0
                    self._next_allowed_start_ts = 0.0

                if self._bypassed:
                    self._set_status("bypass", "BYPASS A/B (Sonido original sin EQ)")
                else:
                    self._set_status("ready", "Motor listo — reproduce audio en Windows")

                # Heartbeat cada 100 ms sin retener PORTAUDIO_LOCK
                while not self._stop_event.wait(0.10):
                    self._tick_sleep_timer()

                    if out_b_stream is not None and not self._dual_b_disconnected_flag:
                        try:
                            if hasattr(out_b_stream, "is_active") and out_b_stream.is_active() is False:
                                with self._telemetry_lock:
                                    self._dual_degraded = True
                                    self._dual_b_disconnected_flag = True
                                    self._dual_error = "Bocina B desconectada (stream inactivo)."
                        except Exception as b_stat_exc:
                            log_audio(f"Error consultando estado de Bocina B: {b_stat_exc}", "WARN", exc_info=True)
                            with self._telemetry_lock:
                                self._dual_degraded = True
                                self._dual_b_disconnected_flag = True
                                self._dual_error = f"Bocina B desconectada: {b_stat_exc}"

                    if out_b_stream is not None and self._dual_b_disconnected_flag:
                        log_audio("Cerrando stream secundario tras desconexión sin afectar Bocina A.", "WARN")
                        with PORTAUDIO_LOCK:
                            try:
                                out_b_stream.stop_stream()
                            except Exception as exc:
                                log_audio(f"Error deteniendo stream B desconectado: {exc}", "WARN")
                            try:
                                out_b_stream.close()
                            except Exception as exc:
                                log_audio(f"Error cerrando stream B desconectado: {exc}", "WARN")
                        out_b_stream = None
                        with self._telemetry_lock:
                            self._dual_active = False
                            self._dual_b_disconnected_flag = False

                    with self._telemetry_lock:
                        err = self._last_error
                        has_sig = (
                            (time.monotonic() - self._last_audio_ts) < 0.75
                            and self._last_rms_linear > 1e-5
                        )
                        cur_state = self._state

                    if err:
                        self._set_status("error", f"Error en streaming: {err}")
                        break

                    if self._bypassed:
                        if cur_state != "bypass":
                            self._set_status("bypass", "BYPASS A/B (Sonido original sin EQ)")
                    elif has_sig:
                        sr_khz = actual_out_sr / 1000.0
                        sr_txt = f"{int(sr_khz)}" if sr_khz.is_integer() else f"{sr_khz:.1f}"
                        if cur_state != "active":
                            dual_suffix = " · Dual A+B" if self._dual_active else ""
                            self._set_status(
                                "active",
                                f"Procesando audio en tiempo real ({sr_txt} kHz{dual_suffix})",
                            )
                    else:
                        if cur_state != "ready":
                            self._set_status("ready", "Motor listo — reproduce audio en Windows")

            except Exception as exc:
                if _is_device_unavailable_error(exc):
                    failed_out_name = (
                        out_dev.name
                        if out_dev is not None
                        else (self._output_device_name or "salida seleccionada")
                    )
                    user_msg = _format_device_unavailable_error(failed_out_name, exc)
                    with self._telemetry_lock:
                        self._consecutive_fatal_failures += 1
                        backoff_sec = min(8.0, float(2 ** min(3, self._consecutive_fatal_failures - 1)))
                        self._next_allowed_start_ts = time.monotonic() + backoff_sec
                        self._last_error = user_msg
                        self._last_error_details = f"{user_msg}\n[{exc}]"
                    self._set_status("error", user_msg)
                    log_audio(user_msg, "ERROR")
                else:
                    tb = traceback.format_exc()
                    short_reason = str(exc).strip() or exc.__class__.__name__
                    with self._telemetry_lock:
                        self._consecutive_fatal_failures += 1
                        backoff_sec = min(8.0, float(2 ** min(3, self._consecutive_fatal_failures - 1)))
                        self._next_allowed_start_ts = time.monotonic() + backoff_sec
                        self._last_error = short_reason
                        self._last_error_details = f"{exc}\n{tb}"
                    self._set_status("error", f"Error de motor: {short_reason}")
                    log_audio(f"Excepción fatal en _stream_worker: {exc}\n{tb}", "ERROR")
            finally:
                _safe_close_streams_and_pa(
                    pa,
                    [("entrada", in_stream), ("salida A", out_stream), ("salida B", out_b_stream)],
                    mark_inactive=pa_marked_active,
                )
                with self._telemetry_lock:
                    self._stream_started_ts = 0.0

                if self._sleep_stopped_by_timer:
                    pending_sleep_cb = self._sleep_completed_pending
                    self._sleep_stopped_by_timer = False
                    self._sleep_completed_pending = None
                    self._thread = None
                    try:
                        self.isolator.restore_all(unmute_all_fallback=True)
                    finally:
                        self._clear_queues_and_counters()
                        self._set_status("stopped", "Motor detenido por temporizador de sueño")
                        if callable(pending_sleep_cb):
                            try:
                                pending_sleep_cb()
                            except Exception as exc:
                                log_audio(f"Error en callback on_complete de Sleep Timer: {exc}", "ERROR", exc_info=True)

    # ------------------------------------------------------------------
    # Sincronización viva para Tono de Resonancia y Prueba de Ruido Rosa
    # ------------------------------------------------------------------
    def _current_dsp_signature(self) -> tuple[Any, ...]:
        main_snap = self.processor._snapshot
        with self._dsp_cfg_lock:
            return (
                self._dsp_revision,
                self._bypassed,
                self._last_hpf_enabled,
                self._last_limiter_enabled,
                self._last_bass_db,
                self._last_treble_db,
                self._last_fit_mode,
                self._last_crossfeed_enabled,
                self._last_crossfeed_strength,
                self._last_sibilance_guard_enabled,
                self._last_sibilance_guard_hz,
                round(main_snap.loudness_trim_linear, 5),
                round(main_snap.sleep_gain_linear, 5),
            )

    def _sync_aux_processor(self, proc: BiquadBlockProcessor, sample_rate_hz: float) -> tuple[Any, ...]:
        main_snap = self.processor._snapshot
        with self._dsp_cfg_lock:
            rev_val = self._dsp_revision
            dsp_ref = self._last_dsp
            bypassed_val = self._bypassed
            hpf_val = self._last_hpf_enabled
            lim_val = self._last_limiter_enabled
            bass_val = self._last_bass_db
            treble_val = self._last_treble_db
            fit_val = self._last_fit_mode
            cf_en_val = self._last_crossfeed_enabled
            cf_str_val = self._last_crossfeed_strength
            sib_en_val = self._last_sibilance_guard_enabled
            sib_hz_val = self._last_sibilance_guard_hz

        target_dsp = dsp_ref if dsp_ref is not None else {
            "final_gains": [0.0] * 10,
            "pre_gain_db": 0.0,
            "hpf_hz": 80,
            "limiter": {"enabled": True, "threshold_db": -1.0},
        }
        proc.sample_rate_hz = float(sample_rate_hz)
        chain = build_biquad_chain(
            dsp=target_dsp,
            fs=float(sample_rate_hz),
            hpf_enabled=hpf_val,
            limiter_enabled=lim_val,
            bass_db=bass_val,
            treble_db=treble_val,
            fit_mode=fit_val,
            crossfeed_enabled=cf_en_val,
            crossfeed_strength=cf_str_val,
            sibilance_guard_enabled=sib_en_val,
            sibilance_guard_hz=sib_hz_val,
        )
        proc.update_chain(chain, bypassed=bypassed_val)
        proc.set_loudness_trim_linear(main_snap.loudness_trim_linear)
        proc.set_sleep_gain_linear(main_snap.sleep_gain_linear)
        return (
            rev_val,
            bypassed_val,
            hpf_val,
            lim_val,
            bass_val,
            treble_val,
            fit_val,
            cf_en_val,
            cf_str_val,
            sib_en_val,
            sib_hz_val,
            round(main_snap.loudness_trim_linear, 5),
            round(main_snap.sleep_gain_linear, 5),
        )

    # ------------------------------------------------------------------
    # Generador de Tono Senoidal Continuo (Buscador de Resonancias)
    # ------------------------------------------------------------------
    def start_resonance_tone(self, freq_hz: float = 250.0, level_dbfs: float = -18.0) -> bool:
        """Inicia tono senoidal limpio y continuo procesado por la EQ activa para localizar resonancias físicas."""
        if pyaudio is None or np is None:
            return False
        self.set_resonance_frequency(freq_hz)
        self._tone_level_dbfs = clamp(float(level_dbfs), -36.0, -6.0)
        if self._tone_active and self._tone_thread is not None and self._tone_thread.is_alive():
            return True

        self._tone_stop_event.clear()
        with self._telemetry_lock:
            self._tone_active = True

        def _tone_worker() -> None:
            pa = None
            stream = None
            pa_marked_active = False
            with com_thread_scope():
                try:
                    out_dev = resolve_output_device(self._output_device_name)
                    if out_dev is None:
                        raise RuntimeError("No hay bocina física WASAPI para el tono de resonancia.")
                    preferred_in_rate = (
                        self._in_sr if (self._in_sr > 0 and self._in_sr <= 96000) else 48000
                    )
                    with PORTAUDIO_LOCK:
                        mark_portaudio_stream_active()
                        pa_marked_active = True
                        pa = pyaudio.PyAudio()
                        live_out_idx = resolve_live_device_index(pa, out_dev, is_input=False)
                        stream, actual_sr, actual_ch, out_fmt = _open_stream_with_fallback(
                            pa,
                            device_index=live_out_idx,
                            channels=max(1, int(out_dev.max_output_channels)),
                            rate=int(out_dev.default_sample_rate),
                            is_input=False,
                            frames_per_buffer=self.block_frames,
                            stream_callback=None,
                            in_rate=preferred_in_rate,
                        )

                    is_f32 = out_fmt == "float32"
                    if not self.is_running or self._same_endpoint_conflict:
                        with self._telemetry_lock:
                            self._out_sr = actual_sr
                            self._out_ch = actual_ch
                            self._out_fmt_name = out_fmt
                            self._out_is_float32 = is_f32
                            self._active_output_label = out_dev.name

                    tone_proc = BiquadBlockProcessor(
                        sample_rate_hz=float(actual_sr),
                        max_block_frames=max(4096, self.block_frames * 2),
                    )
                    last_cfg_sig = self._sync_aux_processor(tone_proc, float(actual_sr))
                    tone_proc.reset_states()
                    with self._telemetry_lock:
                        self._active_test_proc = tone_proc

                    phase = 0.0
                    amp = 10.0 ** (self._tone_level_dbfs / 20.0)
                    idx_arr = np.arange(self.block_frames, dtype=np.float64)
                    stereo_buf = np.zeros((self.block_frames, 2), dtype=np.float32)

                    while not self._tone_stop_event.is_set():
                        current_sig = self._current_dsp_signature()
                        if current_sig != last_cfg_sig:
                            last_cfg_sig = self._sync_aux_processor(tone_proc, float(actual_sr))

                        freq = clamp(self._tone_freq_hz, 40.0, min(6000.0, actual_sr * 0.42))
                        step = (2.0 * math.pi * freq) / float(actual_sr)
                        phases = phase + step * idx_arr
                        wave = (np.sin(phases) * amp).astype(np.float32)
                        phase = float((phase + step * self.block_frames) % (2.0 * math.pi))
                        stereo_buf[:, 0] = wave
                        stereo_buf[:, 1] = wave
                        processed, peak, rms, lim_hit = tone_proc.process_block_numpy(stereo_buf)
                        self._push_rta_mono(processed)
                        out_bytes = _stereo_float32_to_output_bytes(processed, actual_ch, is_f32)
                        if out_bytes:
                            stream.write(out_bytes)
                        out_db = _rms_to_dbfs(rms, floor_db=-96.0)
                        with self._telemetry_lock:
                            self._peak_level = 0.45 * self._peak_level + 0.55 * peak
                            self._rms_db = max(-60.0, out_db)
                            self._out_rms_db = out_db
                            self._last_rms_linear = rms
                            self._limiter_engaged = lim_hit
                            self._last_audio_ts = time.monotonic()
                except Exception as exc:
                    log_audio(f"Error en generador de tono de resonancia: {exc}", "ERROR", exc_info=True)
                finally:
                    with self._telemetry_lock:
                        if self._active_test_proc is not None:
                            self._active_test_proc = None
                    with PORTAUDIO_LOCK:
                        if stream is not None:
                            try:
                                stream.stop_stream()
                            except Exception as exc:
                                log_audio(f"Error deteniendo stream de tono: {exc}", "WARN")
                            try:
                                stream.close()
                            except Exception as exc:
                                log_audio(f"Error cerrando stream de tono: {exc}", "WARN")
                        if pa is not None:
                            try:
                                pa.terminate()
                            except Exception as exc:
                                log_audio(f"Error cerrando PyAudio de tono: {exc}", "WARN")
                        if pa_marked_active:
                            mark_portaudio_stream_inactive()
                    self._out_a_fifo.clear()
                    self.dsp_processor.reset_states()
                    with self._telemetry_lock:
                        self._tone_active = False

        self._tone_thread = threading.Thread(target=_tone_worker, name="OpenSpeakerResonanceTone", daemon=True)
        self._tone_thread.start()
        return True

    def set_resonance_frequency(self, freq_hz: float) -> None:
        self._tone_freq_hz = clamp(float(freq_hz), 40.0, 6000.0)

    def stop_resonance_tone(self) -> None:
        self._tone_stop_event.set()
        thr = self._tone_thread
        self._tone_thread = None
        if thr is not None and thr.is_alive():
            thr.join(timeout=1.5)
        with self._telemetry_lock:
            self._tone_active = False

    # ------------------------------------------------------------------
    # Prueba directa de bocina física (Ruido Rosa 3 s / Pulso Sincronía Dual 10 s)
    # ------------------------------------------------------------------
    @staticmethod
    def _invoke_test_callback(callback: Callable[..., None] | None, ok: bool, msg: str) -> None:
        if callback is None:
            return
        try:
            sig = inspect.signature(callback)
            params = list(sig.parameters.values())
            accepts_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
            positional = [
                p
                for p in params
                if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
            ]
            if accepts_varargs or len(positional) >= 2:
                callback(ok, msg)
            elif len(positional) == 1:
                callback(ok)
            else:
                callback()
        except (TypeError, ValueError):
            try:
                callback(ok, msg)
            except TypeError:
                callback()

    def play_pink_noise_test(
        self,
        duration_sec: float = 3.0,
        on_finish: Callable[..., None] | None = None,
        on_finished: Callable[..., None] | None = None,
    ) -> bool:
        """
        Genera ruido rosa suave (-16 dBFS, fades 50 ms) en NumPy, lo procesa mediante la
        cadena Biquad activa y lo envía directamente a la salida física seleccionada.
        """
        callbacks = [cb for cb in (on_finish, on_finished) if cb is not None]

        if pyaudio is None or np is None:
            msg, full_details = self._format_backend_unavailable()
            log_audio(full_details, "ERROR")
            for cb in callbacks:
                self._invoke_test_callback(cb, False, msg)
            return False

        if not self._test_lock.acquire(blocking=False):
            return False

        self.stop_resonance_tone()
        self._test_stop_event.clear()
        with self._telemetry_lock:
            self._is_testing_speaker = True

        def _worker() -> None:
            pa = None
            stream = None
            pa_marked_active = False
            ok = False
            result_msg = ""
            with com_thread_scope():
                try:
                    out_dev = resolve_output_device(self._output_device_name)
                    if out_dev is None:
                        raise RuntimeError("No hay bocina física WASAPI disponible para la prueba.")

                    req_out_sr = int(out_dev.default_sample_rate)
                    req_out_ch = max(1, int(out_dev.max_output_channels))
                    preferred_in_rate = (
                        self._in_sr if (self._in_sr > 0 and self._in_sr <= 96000) else 48000
                    )

                    with PORTAUDIO_LOCK:
                        mark_portaudio_stream_active()
                        pa_marked_active = True
                        pa = pyaudio.PyAudio()
                        live_out_idx = resolve_live_device_index(pa, out_dev, is_input=False)
                        stream, actual_out_sr, actual_out_ch, out_fmt_name = _open_stream_with_fallback(
                            pa,
                            device_index=live_out_idx,
                            channels=req_out_ch,
                            rate=req_out_sr,
                            is_input=False,
                            frames_per_buffer=self.block_frames,
                            stream_callback=None,
                            in_rate=preferred_in_rate,
                        )
                    out_is_f32 = out_fmt_name == "float32"

                    if not self.is_running or self._same_endpoint_conflict:
                        with self._telemetry_lock:
                            self._out_sr = actual_out_sr
                            self._out_ch = actual_out_ch
                            self._out_fmt_name = out_fmt_name
                            self._out_is_float32 = out_is_f32
                            self._active_output_label = out_dev.name

                    total_frames = max(1024, int(round(duration_sec * actual_out_sr)))
                    test_proc = BiquadBlockProcessor(
                        sample_rate_hz=float(actual_out_sr),
                        max_block_frames=max(4096, self.block_frames * 2),
                    )
                    last_cfg_sig = self._sync_aux_processor(test_proc, float(actual_out_sr))
                    test_proc.reset_states()
                    with self._telemetry_lock:
                        self._active_test_proc = test_proc

                    noise_stereo = _generate_pink_noise_stereo(
                        total_frames,
                        sample_rate_hz=actual_out_sr,
                    )
                    if noise_stereo is None:
                        raise RuntimeError("No se pudo generar el búfer de ruido rosa.")

                    idx = 0
                    while idx < total_frames and not self._closing_or_stopped():
                        current_sig = self._current_dsp_signature()
                        if current_sig != last_cfg_sig:
                            last_cfg_sig = self._sync_aux_processor(test_proc, float(actual_out_sr))

                        end = min(total_frames, idx + self.block_frames)
                        block = noise_stereo[idx:end, :]
                        processed, peak, rms, lim_hit = test_proc.process_block_numpy(block)
                        self._push_rta_mono(processed)
                        out_bytes = _stereo_float32_to_output_bytes(
                            processed, actual_out_ch, out_is_f32
                        )
                        if out_bytes:
                            stream.write(out_bytes)

                        out_db = _rms_to_dbfs(rms, floor_db=-96.0)
                        with self._telemetry_lock:
                            self._peak_level = 0.45 * self._peak_level + 0.55 * peak
                            self._rms_db = max(-60.0, out_db)
                            self._out_rms_db = out_db
                            self._last_rms_linear = rms
                            self._limiter_engaged = lim_hit
                            self._last_audio_ts = time.monotonic()

                        idx = end

                    ok = True
                    result_msg = (
                        f"Prueba de ruido rosa completada en {out_dev.name} "
                        f"({actual_out_sr} Hz, {actual_out_ch} ch, {out_fmt_name})"
                    )
                    log_audio(result_msg, "INFO")
                except Exception as exc:
                    tb = traceback.format_exc()
                    ok = False
                    result_msg = f"Error probando bocina: {exc}"
                    with self._telemetry_lock:
                        self._last_error = str(exc)
                        self._last_error_details = f"{exc}\n{tb}"
                    log_audio(f"{result_msg}\n{tb}", "ERROR")
                finally:
                    with self._telemetry_lock:
                        if self._active_test_proc is not None:
                            self._active_test_proc = None
                    with PORTAUDIO_LOCK:
                        if stream is not None:
                            try:
                                stream.stop_stream()
                            except Exception as exc:
                                log_audio(f"Error deteniendo stream de prueba: {exc}", "WARN")
                            try:
                                stream.close()
                            except Exception as exc:
                                log_audio(f"Error cerrando stream de prueba: {exc}", "WARN")
                        if pa is not None:
                            try:
                                pa.terminate()
                            except Exception as exc:
                                log_audio(f"Error cerrando PyAudio en prueba: {exc}", "WARN")
                        if pa_marked_active:
                            mark_portaudio_stream_inactive()
                    self._out_a_fifo.clear()
                    self.dsp_processor.reset_states()
                    with self._telemetry_lock:
                        self._is_testing_speaker = False
                    self._test_lock.release()
                    for cb in callbacks:
                        try:
                            self._invoke_test_callback(cb, ok, result_msg)
                        except Exception as exc:
                            log_audio(f"Error en callback on_finish de prueba: {exc}", "ERROR", exc_info=True)

        threading.Thread(target=_worker, name="OpenSpeakerPinkTest", daemon=True).start()
        return True

    def play_dual_sync_pulse(
        self,
        duration_sec: float = 10.0,
        on_finish: Callable[..., None] | None = None,
    ) -> bool:
        """
        Reproduce el Pulso de Sincronía Rápida (10 s) simultáneamente en Bocina A y Bocina B
        aplicando el RingBufferDelayLine en vivo para alinear ambos altavoces sin eco.
        """
        if pyaudio is None or np is None:
            msg, full_details = self._format_backend_unavailable()
            log_audio(full_details, "ERROR")
            self._invoke_test_callback(on_finish, False, msg)
            return False

        if not self._test_lock.acquire(blocking=False):
            return False

        self.stop_resonance_tone()
        self._test_stop_event.clear()
        with self._telemetry_lock:
            self._is_testing_speaker = True

        def _pulse_worker() -> None:
            pa = None
            stream_a = None
            stream_b = None
            pa_marked_active = False
            ok = False
            result_msg = ""
            with com_thread_scope():
                try:
                    out_a = resolve_output_device(self._output_device_name)
                    out_b = resolve_secondary_output_device(self._secondary_device_name, primary_device=out_a)
                    if out_a is None or out_b is None:
                        raise RuntimeError("Selecciona Bocina Principal y Bocina Secundaria (B) para calibrar sincronía.")

                    with PORTAUDIO_LOCK:
                        mark_portaudio_stream_active()
                        pa_marked_active = True
                        pa = pyaudio.PyAudio()
                        base_sr = 48000
                        live_a_idx = resolve_live_device_index(pa, out_a, is_input=False)
                        stream_a, sr_a, ch_a, fmt_a = _open_stream_with_fallback(
                            pa,
                            device_index=live_a_idx,
                            channels=max(1, int(out_a.max_output_channels)),
                            rate=int(out_a.default_sample_rate),
                            is_input=False,
                            frames_per_buffer=self.block_frames,
                            stream_callback=None,
                            in_rate=base_sr,
                        )
                        live_b_idx = resolve_live_device_index(pa, out_b, is_input=False)
                        stream_b, sr_b, ch_b, fmt_b = _open_stream_with_fallback(
                            pa,
                            device_index=live_b_idx,
                            channels=max(1, int(out_b.max_output_channels)),
                            rate=int(out_b.default_sample_rate),
                            is_input=False,
                            frames_per_buffer=self.block_frames,
                            stream_callback=None,
                            in_rate=sr_a,
                        )
                    f32_a = fmt_a == "float32"
                    f32_b = fmt_b == "float32"

                    total_frames = max(4800, int(round(clamp(duration_sec, 2.0, 15.0) * sr_a)))
                    pulse_stereo = generate_sync_pulse_stereo(total_frames, sample_rate_hz=sr_a)
                    if pulse_stereo is None:
                        raise RuntimeError("No se pudo generar el pulso de sincronía.")

                    pulse_delay = RingBufferDelayLine(sample_rate_hz=sr_a, max_block=max(4096, self.block_frames * 2))
                    idx = 0
                    while idx < total_frames and not self._closing_or_stopped():
                        pulse_delay.set_delay_ms(self._dual_delay_ms)
                        end = min(total_frames, idx + self.block_frames)
                        block = pulse_stereo[idx:end, :]
                        delayed = pulse_delay.process(block)
                        sig_a = delayed if self._dual_delay_target == "A" else block
                        sig_b = delayed if self._dual_delay_target == "B" else block

                        sig_a = apply_dual_spatial_and_trim(
                            sig_a, role="A", spatial_mode=self._dual_spatial_mode, trim_db=self._dual_trim_a_db
                        )
                        sig_b = apply_dual_spatial_and_trim(
                            sig_b, role="B", spatial_mode=self._dual_spatial_mode, trim_db=self._dual_trim_b_db
                        )
                        sig_b_rs = _resample_stereo(sig_b, sr_a, sr_b)
                        bytes_a = _stereo_float32_to_output_bytes(sig_a, ch_a, f32_a)
                        bytes_b = _stereo_float32_to_output_bytes(sig_b_rs, ch_b, f32_b)
                        if bytes_a:
                            stream_a.write(bytes_a)
                        if bytes_b:
                            stream_b.write(bytes_b)
                        idx = end

                    ok = True
                    result_msg = f"Calibración de pulso dual finalizada ({self._dual_delay_ms:.1f} ms en {self._dual_delay_target})."
                    log_audio(result_msg, "INFO")
                except Exception as exc:
                    tb = traceback.format_exc()
                    ok = False
                    result_msg = f"Error en pulso de sincronía dual: {exc}"
                    log_audio(f"{result_msg}\n{tb}", "ERROR")
                finally:
                    with PORTAUDIO_LOCK:
                        for label, st in (("pulso A", stream_a), ("pulso B", stream_b)):
                            if st is not None:
                                try:
                                    st.stop_stream()
                                except Exception as exc:
                                    log_audio(f"Error deteniendo {label}: {exc}", "WARN")
                                try:
                                    st.close()
                                except Exception as exc:
                                    log_audio(f"Error cerrando {label}: {exc}", "WARN")
                        if pa is not None:
                            try:
                                pa.terminate()
                            except Exception as exc:
                                log_audio(f"Error cerrando PyAudio en pulso dual: {exc}", "WARN")
                        if pa_marked_active:
                            mark_portaudio_stream_inactive()
                    with self._telemetry_lock:
                        self._is_testing_speaker = False
                    self._test_lock.release()
                    self._invoke_test_callback(on_finish, ok, result_msg)

        threading.Thread(target=_pulse_worker, name="OpenSpeakerDualPulse", daemon=True).start()
        return True

    def stop_audio_tests(self) -> None:
        self._test_stop_event.set()
        self.stop_resonance_tone()

    def _closing_or_stopped(self) -> bool:
        return self._test_stop_event.is_set()
