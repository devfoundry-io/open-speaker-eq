"""
Motor DSP autónomo en tiempo real para Windows 10/11 (WASAPI + Biquad IIR nativo).

Arquitectura sin bloqueos ni silencios destructivos:
  - Captura WASAPI Loopback / Entrada mediante PyAudioWPatch con stream_callback
    no bloqueante conectado a queue.Queue(maxsize=6) y búfer de arrastre en salida.
  - Negociación automática de formato (paFloat32 con respaldo automático a paInt16),
    canales nativos (downmix limpio mono/multicanal -> estéreo -> salida física)
    y remuestreo lineal NumPy si in_sr != out_sr.
  - Cadena DSP exacta por sub-bloques C-BLAS float64:
      Pre-Ganancia -> HPF 24 dB/oct -> EQ 10 Bandas -> Refuerzo de Bajos Seguro ->
      Claridad Vocal -> Compresor suave -> Limitador Anti-Clipping.
  - Prohibido silenciar sesiones de aplicaciones con SetMute(1): cuando el origen
    Loopback y la salida física son el mismo endpoint, informa 'same_endpoint' sin
    generar eco ni bloquear Windows.
  - Prueba directa de bocina física con Ruido Rosa (3 s) procesado por la cadena activa.
"""

from __future__ import annotations

from dataclasses import dataclass
import inspect
import math
import queue
import sys
import threading
import time
import traceback
from typing import Any, Callable, Sequence

from audio.device_manager import (
    IMPORT_ERROR_DETAIL as DEVICE_IMPORT_ERROR_DETAIL,
    AudioDeviceInfo,
    are_same_physical_endpoint,
    com_thread_scope,
    configure_audio_logger,
    get_audio_engine_log_path,
    log_audio,
    resolve_capture_device,
    resolve_output_device,
)
from audio.session_isolator import SessionIsolator
from core.eq_calculator import (
    DEFAULT_SAMPLE_RATE_HZ,
    build_biquad_chain,
)

NUMPY_IMPORT_ERROR_DETAIL: str = ""
NUMPY_IMPORT_TRACEBACK: str = ""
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

__all__ = [
    "BiquadBlockProcessor",
    "IMPORT_ERROR_DETAIL",
    "NUMPY_IMPORT_ERROR_DETAIL",
    "NativeDspEngine",
    "PYAUDIO_IMPORT_ERROR_DETAIL",
    "SUBBLOCK_SIZE",
    "get_audio_engine_log_path",
    "log_audio",
]


def _bytes_to_stereo_float32(raw_bytes: bytes, channels: int, is_float32: bool) -> Any:
    """Convierte audio PCM (float32 o int16) de N canales a matriz estéreo (N, 2) float32."""
    if np is None or not raw_bytes:
        return None
    ch = max(1, int(channels))
    if is_float32:
        raw = np.frombuffer(raw_bytes, dtype=np.float32)
    else:
        raw = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32) / 32768.0

    n_frames = len(raw) // ch
    if n_frames <= 0:
        return np.zeros((0, 2), dtype=np.float32)

    frames = raw[: n_frames * ch].reshape(n_frames, ch)
    if ch == 1:
        mono = frames[:, 0]
        return np.column_stack((mono, mono)).astype(np.float32, copy=False)
    if ch == 2:
        return frames.astype(np.float32, copy=False)

    # Downmix multicanal limpio a estéreo (4.0, 5.1, 7.1 u otros)
    if ch >= 6:
        # Canales estándar SMPTE/WASAPI: 0=FL, 1=FR, 2=FC, 3=LFE, 4=BL/SL, 5=BR/SR (, 6=SL, 7=SR)
        left = frames[:, 0] + 0.7071 * frames[:, 2] + 0.7071 * frames[:, 4]
        right = frames[:, 1] + 0.7071 * frames[:, 2] + 0.7071 * frames[:, 5]
        if ch >= 8:
            left = left + 0.5 * frames[:, 6]
            right = right + 0.5 * frames[:, 7]
        stereo = np.column_stack((left * 0.7071, right * 0.7071))
        return np.clip(stereo, -1.0, 1.0).astype(np.float32, copy=False)
    if ch == 4:
        left = 0.7071 * (frames[:, 0] + frames[:, 2])
        right = 0.7071 * (frames[:, 1] + frames[:, 3])
        return np.clip(np.column_stack((left, right)), -1.0, 1.0).astype(np.float32, copy=False)

    # Respaldo genérico para configuraciones poco comunes (ej. 3 ch o 5 ch)
    left = frames[:, 0] + (0.7071 * frames[:, 2] if ch > 2 else 0.0)
    right = frames[:, 1] + (0.7071 * frames[:, 2] if ch > 2 else 0.0)
    return np.clip(np.column_stack((left * 0.85, right * 0.85)), -1.0, 1.0).astype(np.float32, copy=False)


def _stereo_float32_to_output_bytes(stereo: Any, out_channels: int, is_float32: bool) -> bytes:
    """Adapta matriz estéreo (M, 2) float32 al conteo exacto de canales y formato de salida."""
    if np is None or stereo is None or stereo.shape[0] == 0:
        return b""
    ch = max(1, int(out_channels))
    n_frames = stereo.shape[0]
    if ch == 1:
        out_arr = np.mean(stereo, axis=1, keepdims=True)
    elif ch == 2:
        out_arr = stereo
    else:
        out_arr = np.zeros((n_frames, ch), dtype=np.float32)
        out_arr[:, 0] = stereo[:, 0]
        out_arr[:, 1] = stereo[:, 1]

    if is_float32:
        return out_arr.astype(np.float32, copy=False).tobytes()
    scaled = np.clip(out_arr * 32767.0, -32768.0, 32767.0).astype(np.int16)
    return scaled.tobytes()


def _resample_stereo(stereo: Any, in_sr: int, out_sr: int) -> Any:
    """Remuestreo lineal rápido por canal cuando captura y salida usan frecuencias distintas."""
    if np is None or stereo is None or in_sr == out_sr or stereo.shape[0] == 0:
        return stereo
    n_in = stereo.shape[0]
    n_out = max(1, int(round(n_in * out_sr / in_sr)))
    x_in = np.linspace(0.0, 1.0, num=n_in, endpoint=False, dtype=np.float32)
    x_out = np.linspace(0.0, 1.0, num=n_out, endpoint=False, dtype=np.float32)
    r_l = np.interp(x_out, x_in, stereo[:, 0])
    r_r = np.interp(x_out, x_in, stereo[:, 1])
    return np.column_stack((r_l, r_r)).astype(np.float32)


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

    # Filtro IIR clásico de Paul Kellet para pendiente -3 dB/oct (ruido rosa natural 1/f)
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

    # Normalizar a -16 dBFS RMS (~0.1585 lineal) y aplicar fade-in / fade-out de 50 ms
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
    Negocia automáticamente (rate, channels, sample_format) al abrir el stream WASAPI.
    Captura OSError (-9997 Invalid sample rate, -9998 Invalid number of channels,
    -9999 Unanticipated host error, etc.) y prueba la siguiente combinación candidata.

    Devuelve (stream, actual_rate, actual_channels, actual_format).
    """
    candidate_rates = _build_candidate_rates(rate, is_input=is_input, in_rate=in_rate)
    candidate_channels = _build_candidate_channels(channels)
    format_candidates = (
        (pyaudio.paFloat32, "float32"),
        (pyaudio.paInt16, "int16"),
    )

    last_exc: Exception | None = None
    direction = "entrada" if is_input else "salida"

    for cand_rate in candidate_rates:
        for cand_ch in candidate_channels:
            for pa_fmt, fmt_name in format_candidates:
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
                    stream = pa.open(**kwargs)
                    log_audio(
                        f"Stream {direction} idx={device_index} abierto con éxito: "
                        f"{fmt_name} | {cand_rate} Hz | {cand_ch} ch",
                        "INFO",
                    )
                    return stream, int(cand_rate), int(cand_ch), fmt_name
                except OSError as exc:
                    last_exc = exc
                    log_audio(
                        f"Stream {direction} idx={device_index} rechazó {fmt_name} "
                        f"({cand_rate} Hz, {cand_ch} ch): {exc}. Probando siguiente combinación...",
                        "WARN",
                    )

    if last_exc is not None:
        raise last_exc
    raise RuntimeError(
        f"No se pudo abrir stream de {direction} idx={device_index} con ninguna combinación."
    )


@dataclass
class _PreparedStage:
    """Etapa Biquad precompilada (matricial en NumPy float64 + respaldo DF2T)."""

    coeffs: tuple[float, float, float, float, float]
    is_identity: bool
    h_mat: Any = None       # (B, B) float64
    z_out_mat: Any = None   # (B, 2) float64
    s_x_mat: Any = None     # (2, B) float64
    s_z_mat: Any = None     # (2, 2) float64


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
    Procesador de cadena Biquad en tiempo real con preservación de estados z1/z2
    y actualización atómica de parámetros libre de clics.
    """

    def __init__(self, sample_rate_hz: float = DEFAULT_SAMPLE_RATE_HZ) -> None:
        self._lock = threading.Lock()
        self.sample_rate_hz = float(sample_rate_hz)
        self._stages: list[_PreparedStage] = []
        self._z_states: list[Any] = []
        self._pre_gain_linear: float = 1.0
        self._limiter_enabled: bool = True
        self._limiter_ceiling: float = 10.0 ** (-0.5 / 20.0)
        self._comp_enabled: bool = False
        self._comp_threshold_lin: float = 10.0 ** (-22.0 / 20.0)
        self._comp_ratio: float = 1.0
        self._comp_makeup_lin: float = 1.0
        self._comp_env: float = 0.0
        self._bypassed: bool = False

    def set_bypassed(self, bypassed: bool) -> None:
        with self._lock:
            self._bypassed = bool(bypassed)

    def reset_states(self) -> None:
        with self._lock:
            if np is not None:
                self._z_states = [np.zeros((2, 2), dtype=np.float64) for _ in self._stages]
            else:
                self._z_states = [[[0.0, 0.0], [0.0, 0.0]] for _ in self._stages]
            self._comp_env = 0.0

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

        compiled: list[_PreparedStage] = []
        for item in stages_raw:
            cf = item.get("coeffs") if isinstance(item, dict) else item
            compiled.append(_compile_stage(tuple(float(v) for v in cf)))

        with self._lock:
            old_count = len(self._stages)
            self._stages = compiled
            self._pre_gain_linear = pre_gain
            self._limiter_enabled = lim_enabled
            self._limiter_ceiling = lim_ceiling
            self._comp_enabled = comp_enabled
            self._comp_threshold_lin = comp_threshold_lin
            self._comp_ratio = comp_ratio
            self._comp_makeup_lin = comp_makeup_lin
            self._bypassed = bool(bypassed)

            if len(compiled) != old_count:
                if np is not None:
                    self._z_states = [np.zeros((2, 2), dtype=np.float64) for _ in compiled]
                else:
                    self._z_states = [[[0.0, 0.0], [0.0, 0.0]] for _ in compiled]

    def process_block_numpy(self, frames_stereo: Any) -> tuple[Any, float, float, bool]:
        """Procesamiento por sub-bloques vectorizados C-BLAS."""
        if np is None or frames_stereo is None:
            return frames_stereo, 0.0, 0.0, False

        with self._lock:
            stages = list(self._stages)
            z_states = self._z_states
            pre_gain = self._pre_gain_linear
            lim_on = self._limiter_enabled
            lim_ceil = self._limiter_ceiling
            comp_on = self._comp_enabled
            comp_th = self._comp_threshold_lin
            comp_ratio = self._comp_ratio
            comp_mk = self._comp_makeup_lin
            bypassed = self._bypassed

        total_frames = frames_stereo.shape[0]
        if total_frames == 0:
            return frames_stereo.astype(np.float32, copy=False), 0.0, 0.0, False

        if bypassed or not stages:
            peak = float(np.max(np.abs(frames_stereo)))
            rms = float(np.sqrt(np.mean(frames_stereo * frames_stereo)))
            return frames_stereo.astype(np.float32, copy=False), peak, rms, False

        work = (frames_stereo * pre_gain).astype(np.float64)

        bsz = SUBBLOCK_SIZE
        num_sub = total_frames // bsz
        rem = total_frames % bsz

        for st_idx, st in enumerate(stages):
            if st.is_identity:
                continue
            z = z_states[st_idx]
            h_mat = st.h_mat
            z_out_mat = st.z_out_mat
            s_x_mat = st.s_x_mat
            s_z_mat = st.s_z_mat

            if h_mat is not None and num_sub > 0:
                for s in range(num_sub):
                    start = s * bsz
                    end = start + bsz
                    x_sub = work[start:end, :]
                    y_sub = h_mat @ x_sub + z_out_mat @ z
                    work[start:end, :] = y_sub
                    z = s_x_mat @ x_sub + s_z_mat @ z

            if rem > 0:
                start = num_sub * bsz
                rem_slice = work[start:, :]
                b0, b1, b2, a1, a2 = st.coeffs
                for n in range(rem_slice.shape[0]):
                    xn = rem_slice[n, :]
                    yn = b0 * xn + z[0, :]
                    z1_n = b1 * xn - a1 * yn + z[1, :]
                    z2_n = b2 * xn - a2 * yn
                    rem_slice[n, :] = yn
                    z[0, :] = z1_n
                    z[1, :] = z2_n

            z_states[st_idx] = z

        if comp_on and comp_ratio > 1.0:
            env = float(np.max(np.abs(work)))
            if env > comp_th:
                over_db = 20.0 * math.log10(max(1e-6, env / comp_th))
                gain_red_db = over_db * (1.0 - 1.0 / comp_ratio)
                dyn_gain = (10.0 ** (-gain_red_db / 20.0)) * comp_mk
            else:
                dyn_gain = comp_mk
            work *= min(1.8, dyn_gain)

        ceiling = lim_ceil if lim_on else 0.944
        abs_max = float(np.max(np.abs(work)))
        limiter_hit = abs_max > ceiling
        if limiter_hit:
            knee = ceiling * 0.85
            head = max(1e-6, ceiling - knee)
            mag = np.abs(work)
            mask = mag > knee
            if np.any(mask):
                excess = mag[mask] - knee
                shaped = knee + head * np.tanh(excess / head)
                work[mask] = np.sign(work[mask]) * shaped

        out = np.clip(work, -0.999, 0.999).astype(np.float32)
        peak = float(np.max(np.abs(out)))
        rms = float(np.sqrt(np.mean(out * out)))
        return out, peak, rms, limiter_hit

    def process_block_python(self, frames_stereo: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
        """Respaldo puro en Python para pruebas sin NumPy."""
        with self._lock:
            stages = list(self._stages)
            z_states = self._z_states
            pre_gain = self._pre_gain_linear
            lim_ceil = self._limiter_ceiling if self._limiter_enabled else 0.944
            bypassed = self._bypassed

        if bypassed or not stages:
            return [(max(-1.0, min(1.0, l)), max(-1.0, min(1.0, r))) for l, r in frames_stereo]

        work = [[l * pre_gain, r * pre_gain] for l, r in frames_stereo]
        for st, z in zip(stages, z_states):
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

        knee = lim_ceil * 0.85
        head = max(1e-6, lim_ceil - knee)
        out: list[tuple[float, float]] = []
        for l, r in work:
            vals = []
            for v in (l, r):
                av = abs(v)
                if av > knee:
                    v = math.copysign(knee + head * math.tanh((av - knee) / head), v)
                vals.append(max(-0.999, min(0.999, v)))
            out.append((vals[0], vals[1]))
        return out


class NativeDspEngine:
    """
    Orquestador WASAPI no bloqueante mediante callbacks + queue.Queue + heartbeat
    para Windows 10/11 sin depender de Equalizer APO ni silenciar sesiones con SetMute(1).
    """

    def __init__(
        self,
        block_frames: int = 1024,
        on_status_change: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.block_frames = int(block_frames)
        self.on_status_change = on_status_change
        self.processor = BiquadBlockProcessor(DEFAULT_SAMPLE_RATE_HZ)
        self.isolator = SessionIsolator()

        self._ctrl_lock = threading.RLock()
        self._telemetry_lock = threading.Lock()
        self._carry_lock = threading.Lock()
        self._test_lock = threading.Lock()

        self._stop_event = threading.Event()
        self._test_stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._audio_mode: str = "smart_global"
        self._output_device_name: str = ""
        self._input_device_name: str = ""
        self._bypassed: bool = False

        self._last_dsp: dict[str, Any] | None = None
        self._last_hpf_enabled: bool = True
        self._last_limiter_enabled: bool = True
        self._last_bass_db: float = 0.0
        self._last_treble_db: float = 0.0

        # Cola y búferes para callback no bloqueante
        self._audio_queue: queue.Queue[bytes] = queue.Queue(maxsize=6)
        self._out_carry = bytearray()

        # Parámetros del stream abierto actualmente
        self._in_sr: int = 48000
        self._out_sr: int = 48000
        self._in_ch: int = 2
        self._out_ch: int = 2
        self._in_is_float32: bool = True
        self._out_is_float32: bool = True
        self._in_fmt_name: str = "float32"
        self._out_fmt_name: str = "float32"

        # Telemetría en tiempo real
        self._state: str = "stopped"  # "active" | "ready" | "bypass" | "same_endpoint" | "error" | "stopped"
        self._status_message: str = "Listo para iniciar motor WASAPI"
        self._active_output_label: str = ""
        self._active_capture_label: str = ""
        self._peak_level: float = 0.0
        self._rms_db: float = -60.0
        self._last_rms_linear: float = 0.0
        self._limiter_engaged: bool = False
        self._last_audio_ts: float = 0.0
        self._frames_captured: int = 0
        self._frames_played: int = 0
        self._last_error: str = ""
        self._last_error_details: str = ""
        self._same_endpoint_conflict: bool = False
        self._is_testing_speaker: bool = False

    def update_dsp_settings(
        self,
        dsp: dict[str, Any],
        bypassed: bool = False,
        hpf_enabled: bool = True,
        limiter_enabled: bool = True,
        bass_db: float = 0.0,
        treble_db: float = 0.0,
    ) -> None:
        was_bypassed = self._bypassed
        self._last_dsp = dsp
        self._bypassed = bool(bypassed)
        self._last_hpf_enabled = bool(hpf_enabled)
        self._last_limiter_enabled = bool(limiter_enabled)
        self._last_bass_db = float(bass_db)
        self._last_treble_db = float(treble_db)

        active_fs = float(self._in_sr or DEFAULT_SAMPLE_RATE_HZ)
        self.processor.sample_rate_hz = active_fs
        chain = build_biquad_chain(
            dsp=dsp,
            fs=active_fs,
            hpf_enabled=self._last_hpf_enabled,
            limiter_enabled=self._last_limiter_enabled,
            bass_db=self._last_bass_db,
            treble_db=self._last_treble_db,
        )
        self.processor.update_chain(chain, bypassed=self._bypassed)

        if self.is_running and not self._same_endpoint_conflict:
            if self._bypassed and not was_bypassed:
                self._set_status("bypass", "BYPASS A/B (Sonido original sin EQ)")
            elif not self._bypassed and was_bypassed:
                self._set_status("ready", "Motor listo — reproduce audio en Windows")

    def configure_routing(
        self,
        audio_mode: str = "smart_global",
        output_device_name: str = "",
        input_device_name: str = "",
        restart_if_running: bool = True,
    ) -> None:
        normalized_mode = "device_bridge" if audio_mode == "device_bridge" else "smart_global"
        changed = (
            normalized_mode != self._audio_mode
            or output_device_name != self._output_device_name
            or input_device_name != self._input_device_name
        )
        self._audio_mode = normalized_mode
        self._output_device_name = output_device_name
        self._input_device_name = input_device_name

        if changed and restart_if_running and (
            self.is_running or self._state in ("error", "same_endpoint")
        ):
            self.restart()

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
            self._thread = threading.Thread(
                target=self._stream_worker,
                name="OpenSpeakerDSPStream",
                daemon=True,
            )
            self._thread.start()
            return True

    def stop(self) -> None:
        with self._ctrl_lock:
            self._stop_event.set()
            self._test_stop_event.set()
            thr = self._thread
            self._thread = None
        if thr is not None and thr.is_alive():
            thr.join(timeout=2.5)
        try:
            self.isolator.restore_all(unmute_all_fallback=True)
        finally:
            self._clear_queues_and_counters()
            self._set_status("stopped", "Motor DSP detenido")
            log_audio("Motor DSP detenido limpiamente", "INFO")

    def restart(self) -> bool:
        self.stop()
        return self.start()

    def _clear_queues_and_counters(self) -> None:
        while True:
            try:
                self._audio_queue.get_nowait()
            except queue.Empty:
                break
        with self._carry_lock:
            self._out_carry.clear()
        with self._telemetry_lock:
            self._peak_level = 0.0
            self._rms_db = -60.0
            self._last_rms_linear = 0.0
            self._limiter_engaged = False
            self._last_audio_ts = 0.0
            self._frames_captured = 0
            self._frames_played = 0
            self._same_endpoint_conflict = False

    def get_telemetry(self) -> dict[str, Any]:
        now = time.monotonic()
        with self._telemetry_lock:
            has_signal = (now - self._last_audio_ts) < 0.75 and self._last_rms_linear > 1e-5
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
                "peak_level": self._peak_level if has_signal else 0.0,
                "rms_db": self._rms_db if has_signal else -60.0,
                "limiter_engaged": self._limiter_engaged and has_signal,
                "frames_captured": self._frames_captured,
                "frames_played": self._frames_played,
                "isolated_sessions": 0,
                "same_endpoint": self._same_endpoint_conflict,
                "driver_blocks_loopback": False,
                "has_signal": has_signal,
                "last_error": self._last_error,
                "last_error_details": self._last_error_details,
                "is_testing_speaker": self._is_testing_speaker,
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

    def _resolve_stream_devices(self) -> tuple[AudioDeviceInfo | None, AudioDeviceInfo | None]:
        out_dev = resolve_output_device(self._output_device_name)
        in_dev = resolve_capture_device(self._input_device_name, preferred_output=out_dev)
        return in_dev, out_dev

    # ------------------------------------------------------------------
    # Callbacks no bloqueantes de PyAudioWPatch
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
        if self._is_testing_speaker or not in_data:
            return (None, pyaudio.paContinue)

        try:
            stereo = _bytes_to_stereo_float32(in_data, self._in_ch, self._in_is_float32)
            if stereo is None or stereo.shape[0] == 0:
                return (None, pyaudio.paContinue)

            n_frames = int(stereo.shape[0])
            processed, peak, rms, lim_hit = self.processor.process_block_numpy(stereo)

            rms_db = max(-60.0, 20.0 * math.log10(max(1e-4, rms)))
            now = time.monotonic()
            with self._telemetry_lock:
                self._frames_captured += n_frames
                self._peak_level = 0.45 * self._peak_level + 0.55 * peak
                self._rms_db = rms_db
                self._last_rms_linear = rms
                self._limiter_engaged = lim_hit
                if rms > 1e-5:
                    self._last_audio_ts = now

            out_stereo = _resample_stereo(processed, self._in_sr, self._out_sr)
            out_bytes = _stereo_float32_to_output_bytes(
                out_stereo, self._out_ch, self._out_is_float32
            )
            if out_bytes:
                try:
                    self._audio_queue.put_nowait(out_bytes)
                except queue.Full:
                    try:
                        self._audio_queue.get_nowait()
                    except queue.Empty:
                        return (None, pyaudio.paContinue)
                    try:
                        self._audio_queue.put_nowait(out_bytes)
                    except queue.Full:
                        return (None, pyaudio.paContinue)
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
        if self._is_testing_speaker:
            return (b"\x00" * expected_bytes, pyaudio.paContinue)

        try:
            with self._carry_lock:
                while len(self._out_carry) < expected_bytes:
                    try:
                        blk = self._audio_queue.get_nowait()
                        self._out_carry.extend(blk)
                    except queue.Empty:
                        break

                if len(self._out_carry) >= expected_bytes:
                    chunk = bytes(self._out_carry[:expected_bytes])
                    del self._out_carry[:expected_bytes]
                else:
                    have = bytes(self._out_carry)
                    self._out_carry.clear()
                    chunk = have + (b"\x00" * (expected_bytes - len(have)))

            with self._telemetry_lock:
                self._frames_played += int(frame_count)

            return (chunk, pyaudio.paContinue)
        except Exception as exc:
            tb = traceback.format_exc()
            log_audio(f"Excepción en callback de salida (_on_output_data): {exc}\n{tb}", "ERROR")
            with self._telemetry_lock:
                self._last_error = str(exc)
                self._last_error_details = f"{exc}\n{tb}"
            self._stop_event.set()
            return (b"\x00" * expected_bytes, pyaudio.paAbort)

    # ------------------------------------------------------------------
    # Hilo supervisor / Heartbeat
    # ------------------------------------------------------------------
    def _stream_worker(self) -> None:
        pa = None
        in_stream = None
        out_stream = None

        with com_thread_scope():
            try:
                log_audio("Iniciando motor WASAPI en modo callback...", "INFO")
                in_dev, out_dev = self._resolve_stream_devices()
                if in_dev is None or out_dev is None:
                    msg = "No se encontraron dispositivos WASAPI válidos para origen y salida"
                    with self._telemetry_lock:
                        self._last_error = msg
                        self._last_error_details = msg
                    self._set_status("error", msg)
                    log_audio(msg, "ERROR")
                    return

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
                    f"  - Salida física (Bocina):     [{out_dev.index}] {out_dev.name} | {req_out_sr} Hz | {req_out_ch} ch",
                    "INFO",
                )

                if are_same_physical_endpoint(in_dev, out_dev):
                    with self._telemetry_lock:
                        self._same_endpoint_conflict = True
                    msg = (
                        f"El origen '{in_dev.name}' y la salida '{out_dev.name}' son el mismo dispositivo. "
                        "Elige otra bocina física, usa Cable Virtual (VB-Cable) o prueba la bocina directamente."
                    )
                    log_audio(msg, "WARN")
                    self._set_status("same_endpoint", msg)
                    while not self._stop_event.wait(0.25):
                        pass
                    return

                pa = pyaudio.PyAudio()

                in_stream, actual_in_sr, actual_in_ch, in_fmt_name = _open_stream_with_fallback(
                    pa,
                    device_index=in_dev.index,
                    channels=req_in_ch,
                    rate=req_in_sr,
                    is_input=True,
                    frames_per_buffer=self.block_frames,
                    stream_callback=self._on_input_data,
                )

                out_stream, actual_out_sr, actual_out_ch, out_fmt_name = _open_stream_with_fallback(
                    pa,
                    device_index=out_dev.index,
                    channels=req_out_ch,
                    rate=req_out_sr,
                    is_input=False,
                    frames_per_buffer=self.block_frames,
                    stream_callback=self._on_output_data,
                    in_rate=actual_in_sr,
                )

                in_is_f32 = in_fmt_name == "float32"
                out_is_f32 = out_fmt_name == "float32"
                with self._telemetry_lock:
                    self._in_sr = actual_in_sr
                    self._out_sr = actual_out_sr
                    self._in_ch = actual_in_ch
                    self._out_ch = actual_out_ch
                    self._in_fmt_name = in_fmt_name
                    self._out_fmt_name = out_fmt_name
                    self._in_is_float32 = in_is_f32
                    self._out_is_float32 = out_is_f32

                # Reconstruir cadena DSP usando exclusivamente la frecuencia real negociada
                self.processor.sample_rate_hz = float(actual_in_sr)
                if self._last_dsp is not None:
                    chain = build_biquad_chain(
                        dsp=self._last_dsp,
                        fs=float(actual_in_sr),
                        hpf_enabled=self._last_hpf_enabled,
                        limiter_enabled=self._last_limiter_enabled,
                        bass_db=self._last_bass_db,
                        treble_db=self._last_treble_db,
                    )
                    self.processor.update_chain(chain, bypassed=self._bypassed)
                self.processor.reset_states()

                resampling_note = (
                    f"activo ({actual_in_sr} -> {actual_out_sr} Hz)"
                    if actual_in_sr != actual_out_sr
                    else "inactivo (frecuencias sincronizadas)"
                )
                log_audio(
                    f"Streams WASAPI abiertos correctamente: "
                    f"In={actual_in_sr} Hz/{actual_in_ch} ch ({in_fmt_name}) -> "
                    f"Out={actual_out_sr} Hz/{actual_out_ch} ch ({out_fmt_name}) | "
                    f"Remuestreo={resampling_note}",
                    "INFO",
                )

                if hasattr(out_stream, "start_stream"):
                    out_stream.start_stream()
                if hasattr(in_stream, "start_stream"):
                    in_stream.start_stream()

                if self._bypassed:
                    self._set_status("bypass", "BYPASS A/B (Sonido original sin EQ)")
                else:
                    self._set_status("ready", "Motor listo — reproduce audio en Windows")

                # Heartbeat cada 100 ms: evalúa estado honesto sin bloquear audio
                while not self._stop_event.wait(0.10):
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
                            self._set_status("active", f"Procesando audio en tiempo real ({sr_txt} kHz)")
                    else:
                        if cur_state != "ready":
                            self._set_status("ready", "Motor listo — reproduce audio en Windows")

            except Exception as exc:
                tb = traceback.format_exc()
                short_reason = str(exc).strip() or exc.__class__.__name__
                with self._telemetry_lock:
                    self._last_error = short_reason
                    self._last_error_details = f"{exc}\n{tb}"
                self._set_status("error", f"Error de motor: {short_reason}")
                log_audio(f"Excepción fatal en _stream_worker: {exc}\n{tb}", "ERROR")
            finally:
                for label, stream in (("entrada", in_stream), ("salida", out_stream)):
                    if stream is not None:
                        try:
                            stream.stop_stream()
                        except Exception as exc:
                            log_audio(f"Error deteniendo stream de {label}: {exc}", "WARN")
                        try:
                            stream.close()
                        except Exception as exc:
                            log_audio(f"Error cerrando stream de {label}: {exc}", "WARN")
                if pa is not None:
                    try:
                        pa.terminate()
                    except Exception as exc:
                        log_audio(f"Error cerrando PyAudioWPatch: {exc}", "WARN")

    # ------------------------------------------------------------------
    # Prueba directa de bocina física (Ruido Rosa 3 s con cadena Biquad activa)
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
        cadena Biquad activa (Pre-Ganancia -> HPF -> 10 bandas -> Efectos -> Limitador /
        Bypass A/B en vivo) y lo envía directamente a la salida física seleccionada.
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

        self._test_stop_event.clear()
        with self._telemetry_lock:
            self._is_testing_speaker = True

        def _worker() -> None:
            pa = None
            stream = None
            ok = False
            result_msg = ""
            with com_thread_scope():
                try:
                    out_dev = resolve_output_device(self._output_device_name)
                    if out_dev is None:
                        raise RuntimeError("No hay bocina física WASAPI disponible para la prueba.")

                    req_out_sr = int(out_dev.default_sample_rate)
                    req_out_ch = max(1, int(out_dev.max_output_channels))
                    preferred_in_rate = self._in_sr if self._in_sr > 0 else None

                    log_audio(
                        f"Iniciando prueba directa de bocina (Ruido Rosa {duration_sec:.1f}s) -> "
                        f"[{out_dev.index}] {out_dev.name} (reportado: {req_out_sr} Hz, {req_out_ch} ch)",
                        "INFO",
                    )

                    pa = pyaudio.PyAudio()
                    stream, actual_out_sr, actual_out_ch, out_fmt_name = _open_stream_with_fallback(
                        pa,
                        device_index=out_dev.index,
                        channels=req_out_ch,
                        rate=req_out_sr,
                        is_input=False,
                        frames_per_buffer=self.block_frames,
                        stream_callback=None,
                        in_rate=preferred_in_rate,
                    )
                    out_is_f32 = out_fmt_name == "float32"

                    if not self.is_running:
                        with self._telemetry_lock:
                            self._out_sr = actual_out_sr
                            self._out_ch = actual_out_ch
                            self._out_fmt_name = out_fmt_name
                            self._out_is_float32 = out_is_f32
                            self._active_output_label = out_dev.name

                    total_frames = max(1024, int(round(duration_sec * actual_out_sr)))
                    test_proc = BiquadBlockProcessor(sample_rate_hz=float(actual_out_sr))

                    def _sync_test_chain() -> tuple[Any, ...]:
                        dsp_ref = self._last_dsp
                        bypassed_val = self._bypassed
                        hpf_val = self._last_hpf_enabled
                        lim_val = self._last_limiter_enabled
                        bass_val = self._last_bass_db
                        treble_val = self._last_treble_db
                        if dsp_ref is not None:
                            chain = build_biquad_chain(
                                dsp=dsp_ref,
                                fs=float(actual_out_sr),
                                hpf_enabled=hpf_val,
                                limiter_enabled=lim_val,
                                bass_db=bass_val,
                                treble_db=treble_val,
                            )
                            test_proc.update_chain(chain, bypassed=bypassed_val)
                        else:
                            test_proc.set_bypassed(bypassed_val)
                        return (id(dsp_ref), bypassed_val, hpf_val, lim_val, bass_val, treble_val)

                    last_cfg_sig = _sync_test_chain()
                    test_proc.reset_states()

                    noise_stereo = _generate_pink_noise_stereo(
                        total_frames,
                        sample_rate_hz=actual_out_sr,
                    )
                    if noise_stereo is None:
                        raise RuntimeError("No se pudo generar el búfer de ruido rosa.")

                    log_audio(
                        f"Stream directo de prueba abierto: {actual_out_sr} Hz/{actual_out_ch} ch ({out_fmt_name})",
                        "INFO",
                    )

                    idx = 0
                    while idx < total_frames and not self._closing_or_stopped():
                        # Reflejar cambios en vivo de EQ, HPF, Limitador o Bypass A/B durante la prueba
                        current_sig = (
                            id(self._last_dsp),
                            self._bypassed,
                            self._last_hpf_enabled,
                            self._last_limiter_enabled,
                            self._last_bass_db,
                            self._last_treble_db,
                        )
                        if current_sig != last_cfg_sig:
                            last_cfg_sig = _sync_test_chain()

                        end = min(total_frames, idx + self.block_frames)
                        block = noise_stereo[idx:end, :]
                        processed, peak, rms, lim_hit = test_proc.process_block_numpy(block)
                        out_bytes = _stereo_float32_to_output_bytes(
                            processed, actual_out_ch, out_is_f32
                        )
                        if out_bytes:
                            stream.write(out_bytes)

                        with self._telemetry_lock:
                            self._peak_level = 0.45 * self._peak_level + 0.55 * peak
                            self._rms_db = max(-60.0, 20.0 * math.log10(max(1e-4, rms)))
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

    def _closing_or_stopped(self) -> bool:
        return self._test_stop_event.is_set()
