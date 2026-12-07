"""
Motor DSP autónomo en tiempo real para Windows 10/11 (WASAPI + Biquad IIR nativo).

Características principales:
  - Cadena exacta en streaming:
      Pre-Ganancia -> HPF 24 dB/oct (2x Biquad) -> EQ 10 Bandas ->
      Refuerzo de Bajos Seguro -> Claridad Vocal -> Compresor suave ->
      Limitador Anti-Clipping (-0.5 dBFS / perfil RMS).
  - Cero clics y bajo uso de CPU (< 4 % en CPU básica, < 50 MB RAM):
      * Usa bloques estéreo float32 (512 o 1024 frames) a 48000 / 44100 Hz.
      * Preserva estados de filtro z1, z2 por canal entre bloques y actualiza
        coeficientes de forma atómica (thread-safe).
      * Procesamiento Biquad en sub-bloques C-BLAS (NumPy float64 exacto a 1e-12)
        cuando NumPy está disponible, con respaldo puro Python para pruebas.
  - Dos modos seleccionables:
      * "smart_global" (Modo A): WASAPI Loopback + aislamiento seguro pycaw -> Bocina física.
      * "device_bridge" (Modo B): Entrada / Cable Virtual -> Bocina física directa.
  - Seguridad total del audio de Windows:
      * Al pausar (Bypass A/B), detener o sufrir cualquier error, restaura al
        instante SetMute(0) en todas las sesiones vía SessionIsolator + try/finally.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import threading
import time
from typing import Any, Callable, Sequence

try:
    import numpy as np  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - respaldo para validación sin numpy
    np = None  # type: ignore[assignment]

try:
    import pyaudiowpatch as pyaudio  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover
    pyaudio = None  # type: ignore[assignment]

from audio.device_manager import (
    AudioDeviceInfo,
    find_loopback_for_output,
    list_input_devices,
    resolve_output_device,
)
from audio.session_isolator import SessionIsolator
from core.eq_calculator import (
    DEFAULT_SAMPLE_RATE_HZ,
    IDENTITY_BIQUAD,
    build_biquad_chain,
)

SUBBLOCK_SIZE = 128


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
        # Estados por etapa y canal: z_states[stage_idx] -> shape (2, 2) [z1/z2, L/R]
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

    def update_chain(self, chain: dict[str, Any], bypassed: bool = False) -> None:
        new_stages = [_compile_stage(c) for c in chain.get("biquads", ())]
        comp = chain.get("compressor") or {}
        with self._lock:
            self.sample_rate_hz = float(chain.get("sample_rate_hz", self.sample_rate_hz))
            self._pre_gain_linear = float(chain.get("pre_gain_linear", 1.0))
            self._limiter_enabled = bool(chain.get("limiter_enabled", True))
            self._limiter_ceiling = float(chain.get("limiter_ceiling_linear", 0.944))
            self._comp_enabled = bool(comp.get("enabled", False))
            self._comp_threshold_lin = 10.0 ** (float(comp.get("threshold_db", -22.0)) / 20.0)
            self._comp_ratio = max(1.0, float(comp.get("ratio", 1.0)))
            self._comp_makeup_lin = 10.0 ** (float(comp.get("makeup_db", 0.0)) / 20.0)
            self._bypassed = bool(bypassed)

            # Conservar los registros z1/z2 existentes si la cantidad de slots coincide
            if len(self._z_states) != len(new_stages):
                if np is not None:
                    self._z_states = [np.zeros((2, 2), dtype=np.float64) for _ in new_stages]
                else:
                    self._z_states = [[[0.0, 0.0], [0.0, 0.0]] for _ in new_stages]
            self._stages = new_stages

    def reset_states(self) -> None:
        with self._lock:
            for z in self._z_states:
                if np is not None and hasattr(z, "fill"):
                    z.fill(0.0)
                else:
                    z[0][0] = z[0][1] = z[1][0] = z[1][1] = 0.0
            self._comp_env = 0.0

    def process_block_numpy(self, audio_f32: Any) -> tuple[Any, float, float, bool]:
        """
        Procesa un array NumPy shape (frames, 2) dtype float32 in-place/copy
        y retorna (output_f32, peak_linear, rms_linear, limiter_hit).
        """
        assert np is not None
        if audio_f32.size == 0:
            return audio_f32, 0.0, 0.0, False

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

        if bypassed or not stages:
            out = np.clip(audio_f32, -1.0, 1.0).astype(np.float32, copy=False)
            peak = float(np.max(np.abs(out)))
            rms = float(np.sqrt(np.mean(out * out)))
            return out, peak, rms, False

        work = audio_f32.astype(np.float64, copy=True)
        work *= pre_gain

        frames = work.shape[0]
        bsz = SUBBLOCK_SIZE

        for st, z in zip(stages, z_states):
            if st.is_identity:
                z.fill(0.0)
                continue

            offset = 0
            while offset + bsz <= frames:
                xb = work[offset : offset + bsz]
                yb = (st.h_mat @ xb) + (st.z_out_mat @ z)
                z[:, :] = (st.s_x_mat @ xb) + (st.s_z_mat @ z)
                work[offset : offset + bsz] = yb
                offset += bsz

            if offset < frames:
                b0, b1, b2, a1, a2 = st.coeffs
                for ch in (0, 1):
                    z1 = float(z[0, ch])
                    z2 = float(z[1, ch])
                    for n in range(offset, frames):
                        xn = float(work[n, ch])
                        yn = b0 * xn + z1
                        z1 = b1 * xn - a1 * yn + z2
                        z2 = b2 * xn - a2 * yn
                        work[n, ch] = yn
                    z[0, ch] = z1
                    z[1, ch] = z2

        # Compresión dinámica suave (Modo Noche / Volumen Inteligente)
        if comp_on and comp_ratio > 1.01:
            block_rms = float(np.sqrt(np.mean(work * work)))
            self._comp_env = 0.85 * self._comp_env + 0.15 * block_rms
            if self._comp_env > comp_th:
                over_db = 20.0 * math.log10(max(1e-9, self._comp_env / comp_th))
                gain_red_db = over_db * (1.0 - 1.0 / comp_ratio)
                dyn_gain = (10.0 ** (-gain_red_db / 20.0)) * comp_mk
            else:
                dyn_gain = comp_mk
            work *= min(1.8, dyn_gain)

        # Limitador Anti-Clipping suave (soft-knee tanh hacia techo seguro)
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
        """Respaldo puro en Python (útil para pruebas unitarias cuando no hay NumPy)."""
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
    Orquestador de captura y reproducción WASAPI en hilo dedicado para Windows 10/11.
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
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._audio_mode: str = "smart_global"  # "smart_global" | "device_bridge"
        self._output_device_name: str = ""
        self._input_device_name: str = ""
        self._bypassed: bool = False

        # Último perfil DSP para reconstruir si cambia la frecuencia de muestreo del dispositivo
        self._last_dsp: dict[str, Any] | None = None
        self._last_hpf_enabled: bool = True
        self._last_limiter_enabled: bool = True
        self._last_bass_db: float = 0.0
        self._last_treble_db: float = 0.0

        # Telemetría ligera para la interfaz (lectura atómica)
        self._state: str = "stopped"  # "active" | "bypass" | "waiting" | "error" | "stopped"
        self._status_message: str = "Listo para iniciar audio autónomo"
        self._active_sample_rate: int = 48000
        self._active_output_label: str = ""
        self._active_capture_label: str = ""
        self._peak_level: float = 0.0
        self._rms_db: float = -60.0
        self._limiter_engaged: bool = False
        self._last_audio_ts: float = 0.0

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

        chain = build_biquad_chain(
            dsp=dsp,
            fs=float(self._active_sample_rate),
            hpf_enabled=self._last_hpf_enabled,
            limiter_enabled=self._last_limiter_enabled,
            bass_db=self._last_bass_db,
            treble_db=self._last_treble_db,
        )
        self.processor.update_chain(chain, bypassed=self._bypassed)

        if self._audio_mode == "smart_global" and self._thread and self._thread.is_alive():
            if self._bypassed and not was_bypassed:
                self.isolator.restore_all()
                self._set_status("bypass", "BYPASS A/B (Sonido original de Windows)")
            elif not self._bypassed and was_bypassed:
                self.isolator.apply_isolation()
                self._set_status("active", f"Motor DSP activo ({self._active_sample_rate // 1000} kHz)")
        elif self._thread and self._thread.is_alive():
            if self._bypassed:
                self._set_status("bypass", "BYPASS A/B (Puente directo)")
            else:
                self._set_status("active", f"Puente DSP activo ({self._active_sample_rate // 1000} kHz)")

    def configure_routing(
        self,
        audio_mode: str,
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

        if changed and restart_if_running and self.is_running:
            self.restart()

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> bool:
        with self._ctrl_lock:
            if self.is_running:
                return True
            if pyaudio is None or np is None:
                self._set_status(
                    "waiting",
                    "Vista previa sin motor de audio (instala numpy + PyAudioWPatch en Windows)",
                )
                return False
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
            thr = self._thread
            self._thread = None
        if thr is not None and thr.is_alive():
            thr.join(timeout=2.0)
        try:
            self.isolator.restore_all(unmute_all_fallback=True)
        finally:
            self._peak_level = 0.0
            self._rms_db = -60.0
            self._set_status("stopped", "Motor DSP detenido · Audio de Windows restaurado")

    def restart(self) -> bool:
        self.stop()
        return self.start()

    def get_telemetry(self) -> dict[str, Any]:
        now = time.monotonic()
        has_signal = (now - self._last_audio_ts) < 0.45 and self._peak_level > 1e-4
        return {
            "state": self._state,
            "message": self._status_message,
            "sample_rate": self._active_sample_rate,
            "output_name": self._active_output_label,
            "capture_name": self._active_capture_label,
            "audio_mode": self._audio_mode,
            "peak_level": self._peak_level if has_signal else 0.0,
            "rms_db": self._rms_db if has_signal else -60.0,
            "limiter_engaged": self._limiter_engaged and has_signal,
            "isolated_sessions": self.isolator.isolated_count,
            "has_signal": has_signal,
        }

    def _set_status(self, state: str, message: str) -> None:
        self._state = state
        self._status_message = message
        if self.on_status_change is not None:
            try:
                self.on_status_change(self.get_telemetry())
            except Exception:
                pass

    def _resolve_stream_devices(self) -> tuple[AudioDeviceInfo | None, AudioDeviceInfo | None]:
        out_dev = resolve_output_device(self._output_device_name)
        if out_dev is None:
            return None, None

        if self._audio_mode == "device_bridge":
            inputs = list_input_devices(include_loopbacks=True)
            in_dev: AudioDeviceInfo | None = None
            if self._input_device_name:
                target = self._input_device_name.strip().lower()
                in_dev = next((d for d in inputs if d.name.lower() == target), None)
                if in_dev is None:
                    in_dev = next((d for d in inputs if target in d.name.lower()), None)
            if in_dev is None and inputs:
                in_dev = inputs[0]
            return in_dev, out_dev

        # Modo A: Loopback del endpoint activo
        in_dev = find_loopback_for_output(out_dev)
        return in_dev, out_dev

    def _stream_worker(self) -> None:
        pa = None
        in_stream = None
        out_stream = None
        last_iso_refresh = 0.0

        try:
            in_dev, out_dev = self._resolve_stream_devices()
            if in_dev is None or out_dev is None:
                self._set_status("waiting", "En espera de dispositivo de audio WASAPI activo")
                return

            sr = out_dev.default_sample_rate if out_dev.default_sample_rate in (44100, 48000) else 48000
            self._active_sample_rate = sr
            self._active_output_label = out_dev.name
            self._active_capture_label = in_dev.name

            if self._last_dsp is not None:
                chain = build_biquad_chain(
                    dsp=self._last_dsp,
                    fs=float(sr),
                    hpf_enabled=self._last_hpf_enabled,
                    limiter_enabled=self._last_limiter_enabled,
                    bass_db=self._last_bass_db,
                    treble_db=self._last_treble_db,
                )
                self.processor.update_chain(chain, bypassed=self._bypassed)
            self.processor.reset_states()

            pa = pyaudio.PyAudio()
            in_ch = max(1, min(2, in_dev.max_input_channels))
            out_ch = max(1, min(2, out_dev.max_output_channels))

            in_stream = pa.open(
                format=pyaudio.paFloat32,
                channels=in_ch,
                rate=sr,
                input=True,
                input_device_index=in_dev.index,
                frames_per_buffer=self.block_frames,
            )
            out_stream = pa.open(
                format=pyaudio.paFloat32,
                channels=out_ch,
                rate=sr,
                output=True,
                output_device_index=out_dev.index,
                frames_per_buffer=self.block_frames,
            )

            if self._audio_mode == "smart_global" and not self._bypassed:
                self.isolator.apply_isolation()
                last_iso_refresh = time.monotonic()

            self._set_status(
                "bypass" if self._bypassed else "active",
                "BYPASS A/B (Sonido original)" if self._bypassed else f"Motor DSP activo ({sr // 1000} kHz)",
            )

            while not self._stop_event.is_set():
                if self._audio_mode == "smart_global" and not self._bypassed:
                    now = time.monotonic()
                    if (now - last_iso_refresh) >= 1.5:
                        self.isolator.refresh_isolation()
                        last_iso_refresh = now

                raw_bytes = in_stream.read(self.block_frames, exception_on_overflow=False)
                if not raw_bytes:
                    continue

                buf = np.frombuffer(raw_bytes, dtype=np.float32)
                if in_ch == 1:
                    stereo = np.column_stack((buf, buf))
                else:
                    stereo = buf.reshape(-1, in_ch)[:, :2]

                processed, peak, rms, lim_hit = self.processor.process_block_numpy(stereo)

                self._peak_level = 0.45 * self._peak_level + 0.55 * peak
                self._rms_db = max(-60.0, 20.0 * math.log10(max(1e-4, rms)))
                self._limiter_engaged = lim_hit
                if peak > 1e-4:
                    self._last_audio_ts = time.monotonic()

                if self._bypassed and self._audio_mode == "smart_global":
                    # En Bypass en Modo A las apps reproducen directo sin mute; enviamos silencio limpio
                    continue

                out_buf = processed[:, :1] if out_ch == 1 else processed
                out_stream.write(out_buf.astype(np.float32, copy=False).tobytes())

        except Exception as exc:
            self._set_status("error", f"En espera / reconectando audio: {exc}")
        finally:
            self.isolator.restore_all(unmute_all_fallback=True)
            for stream in (in_stream, out_stream):
                if stream is not None:
                    try:
                        stream.stop_stream()
                    except Exception:
                        pass
                    try:
                        stream.close()
                    except Exception:
                        pass
            if pa is not None:
                try:
                    pa.terminate()
                except Exception:
                    pass
