"""
Subsistema de Sincronización Dual-Speaker sin eco ni desfase (Función 13) para OpenSpeaker EQ v2.0.

Incluye:
  - RingBufferDelayLine: línea de retardo preasignada (0.0 a 400.0 ms, pasos 0.5 ms)
    con transición suavizada (crossfade sin clics) al mover el control deslizante en vivo.
  - DriftLockController: compensación activa de deriva de reloj (Clock Drift Lock ±0.15 %)
    mediante monitoreo de nivel de llenado y micro-remuestreo fraccional en NumPy.
  - Cálculo automático de retardo inicial a partir de get_output_latency() de WASAPI
    y heurística segura de enlace Bluetooth A2DP vs cableado.
  - DualSyncProfileStore: persistencia atómica por pareja de dispositivos en
    %APPDATA%\\OpenSpeakerEQ\\dual_sync_profiles.json.
  - Generador de Pulso de Sincronía Rápida (clics secos rítmicos de 10 s para calibrar al oído).
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import threading
from typing import Any

from audio.device_manager import (
    AudioDeviceInfo,
    are_same_physical_endpoint,
    find_non_colliding_capture_device,
    is_likely_bluetooth_device,
    log_audio,
    normalize_endpoint_name,
    validate_dual_device_routing,
)
from core.eq_calculator import clamp, safe_float
from core.speaker_repository import get_app_data_dir

try:
    import numpy as np  # type: ignore[import-not-found]
except Exception:  # pragma: no cover
    np = None  # type: ignore[assignment]

MAX_DUAL_DELAY_MS = 400.0
MIN_DRIFT_RATIO = 0.9985   # -0.15 %
MAX_DRIFT_RATIO = 1.0015   # +0.15 %
DUAL_SPATIAL_MODES = ("dual_stereo", "dual_mono", "stereo_pair_lr")


DUAL_MSG_NO_PRIMARY = "Salida Dual en pausa: Selecciona una salida física principal en 'Bocina A'."
DUAL_MSG_EMPTY_B = "Salida Dual en pausa: Selecciona una segunda salida física en 'Bocina B'."
DUAL_MSG_SAME_DEVICE = (
    "Salida Dual omitida: 'Bocina A' y 'Bocina B' son el mismo dispositivo. Elige dos bocinas físicas distintas."
)


@dataclass(frozen=True)
class DualRoutingResolution:
    ok: bool
    dual_active: bool
    input_device: AudioDeviceInfo | None
    output_a: AudioDeviceInfo | None
    output_b: AudioDeviceInfo | None
    message: str = ""
    warning_msg: str = ""
    origin_reassigned: bool = False
    case: str = "ok"


def resolve_dual_output_routing(
    in_dev: AudioDeviceInfo | None,
    out_a_dev: AudioDeviceInfo | None,
    out_b_dev: AudioDeviceInfo | None,
    *,
    dual_enabled: bool = True,
    available_inputs: list[AudioDeviceInfo] | None = None,
) -> DualRoutingResolution:
    """
    Valida y resuelve la ruta de Salida Dual (Bocina A + Bocina B) distinguiendo 3 casos:
      1) Salida B vacía -> 'Salida Dual en pausa: Selecciona una segunda salida física en \\'Bocina B\\'.'
      2) Salida A == Salida B (índice o nombre base) -> 'Salida Dual omitida: ...'
      3) Origen coincide con Bocina A o Bocina B -> reasigna automáticamente Origen por
         Prioridad #1 (virtual_loopbacks loopback=True) o Prioridad #2 (otro physical_loopback libre).
    """
    if not dual_enabled:
        return DualRoutingResolution(
            ok=True,
            dual_active=False,
            input_device=in_dev,
            output_a=out_a_dev,
            output_b=None,
            case="disabled",
        )

    if out_a_dev is None:
        return DualRoutingResolution(
            ok=False,
            dual_active=False,
            input_device=in_dev,
            output_a=None,
            output_b=None,
            message=DUAL_MSG_NO_PRIMARY,
            warning_msg=DUAL_MSG_NO_PRIMARY,
            case="missing_primary",
        )

    # Caso 1: Salida B vacía
    if out_b_dev is None:
        return DualRoutingResolution(
            ok=False,
            dual_active=False,
            input_device=in_dev,
            output_a=out_a_dev,
            output_b=None,
            message=DUAL_MSG_EMPTY_B,
            warning_msg=DUAL_MSG_EMPTY_B,
            case="empty_secondary",
        )

    # Caso 2: Salida A y Salida B tienen el mismo índice o nombre base
    if are_same_physical_endpoint(out_a_dev, out_b_dev):
        return DualRoutingResolution(
            ok=False,
            dual_active=False,
            input_device=in_dev,
            output_a=out_a_dev,
            output_b=None,
            message=DUAL_MSG_SAME_DEVICE,
            warning_msg=DUAL_MSG_SAME_DEVICE,
            case="same_a_b",
        )

    # Caso 3: Origen coincide con Bocina A o Bocina B -> reasignar Origen (Prioridad #1 o #2)
    if in_dev is not None and (
        are_same_physical_endpoint(in_dev, out_a_dev)
        or are_same_physical_endpoint(in_dev, out_b_dev)
    ):
        safe_cap = find_non_colliding_capture_device(
            out_a_dev,
            secondary_output=out_b_dev,
            inputs=available_inputs,
        )
        if safe_cap is not None:
            warn = (
                f"Auto-colisión Dual evitada: Origen '{in_dev.name}' coincidía con salida -> "
                f"reasignado automáticamente a '{safe_cap.name}'."
            )
            log_audio(warn, "INFO")
            return DualRoutingResolution(
                ok=True,
                dual_active=True,
                input_device=safe_cap,
                output_a=out_a_dev,
                output_b=out_b_dev,
                message="",
                warning_msg=warn,
                origin_reassigned=True,
                case="origin_reassigned",
            )

        _ok, err_msg = validate_dual_device_routing(in_dev, out_a_dev, out_b_dev)
        return DualRoutingResolution(
            ok=False,
            dual_active=False,
            input_device=in_dev,
            output_a=out_a_dev,
            output_b=None,
            message=err_msg,
            warning_msg=err_msg,
            origin_reassigned=False,
            case="origin_collision_unresolved",
        )

    return DualRoutingResolution(
        ok=True,
        dual_active=True,
        input_device=in_dev,
        output_a=out_a_dev,
        output_b=out_b_dev,
        message="",
        warning_msg="",
        origin_reassigned=False,
        case="ok",
    )


def pair_key(device_a_name: str, device_b_name: str) -> str:
    a = normalize_endpoint_name(device_a_name)
    b = normalize_endpoint_name(device_b_name)
    if not a or not b:
        return ""
    return f"{a}||{b}"


def estimate_initial_dual_delay_ms(
    latency_a_sec: float,
    latency_b_sec: float,
    device_a_name: str = "",
    device_b_name: str = "",
) -> tuple[float, str]:
    """
    Calcula el retardo inicial en milisegundos y cuál salida debe esperar ('A' o 'B'):
      - Si B tiene mayor latencia hardware (ej. Bluetooth A2DP vs cable), A espera (retardo en A).
      - Si A tiene mayor latencia hardware, B espera (retardo en B).
      - Si WASAPI reporta latencias casi idénticas pero un dispositivo es Bluetooth,
        sugiere una base conservadora de 145.0 ms sobre la salida cableada.
    """
    lat_a_ms = max(0.0, safe_float(latency_a_sec, 0.0) * 1000.0)
    lat_b_ms = max(0.0, safe_float(latency_b_sec, 0.0) * 1000.0)
    diff_ms = lat_b_ms - lat_a_ms

    if abs(diff_ms) >= 4.0:
        clamped = round(clamp(abs(diff_ms), 0.0, MAX_DUAL_DELAY_MS) * 2.0) / 2.0
        target = "A" if diff_ms > 0 else "B"
        return clamped, target

    a_bt = is_likely_bluetooth_device(device_a_name)
    b_bt = is_likely_bluetooth_device(device_b_name)
    if b_bt and not a_bt:
        return 145.0, "A"
    if a_bt and not b_bt:
        return 145.0, "B"
    return 0.0, "A"


class RingBufferDelayLine:
    """
    Línea de retardo circular preasignada (Zero-Allocation en la ruta crítica) para estéreo float32.
    Soporta cambios en vivo de delay_ms sin desbordamientos ni clics audibles.
    """

    def __init__(self, sample_rate_hz: int = 48000, max_delay_ms: float = MAX_DUAL_DELAY_MS, max_block: int = 4096) -> None:
        self.sample_rate_hz = max(8000, int(sample_rate_hz))
        self.max_delay_ms = float(max_delay_ms)
        self.max_delay_frames = int(math.ceil((self.max_delay_ms / 1000.0) * self.sample_rate_hz)) + 64
        self.capacity = self.max_delay_frames + max(1024, int(max_block) * 2)
        self._delay_frames: float = 0.0
        self._prev_delay_frames: float = 0.0
        self._xfade_remaining: int = 0
        self._xfade_total: int = max(32, int(0.012 * self.sample_rate_hz))  # 12 ms anti-clic
        self._write_pos: int = 0

        if np is not None:
            buf_cap = max(2048, int(max_block))
            self._ring = np.zeros((self.capacity, 2), dtype=np.float32)
            self._scratch_out = np.zeros((buf_cap, 2), dtype=np.float32)
            self._scratch_old = np.zeros((buf_cap, 2), dtype=np.float32)
            self._idx_ramp = np.arange(buf_cap, dtype=np.int64)
            self._idx_tmp = np.zeros(buf_cap, dtype=np.int64)
            self._idx_next_tmp = np.zeros(buf_cap, dtype=np.int64)
            self._xfade_t_buf = np.zeros((buf_cap, 1), dtype=np.float32)
        else:
            self._ring = [[0.0, 0.0] for _ in range(self.capacity)]
            self._scratch_out = None
            self._scratch_old = None
            self._idx_ramp = None
            self._idx_tmp = None
            self._idx_next_tmp = None
            self._xfade_t_buf = None

    def reset(self) -> None:
        self._write_pos = 0
        self._prev_delay_frames = self._delay_frames
        self._xfade_remaining = 0
        if np is not None:
            self._ring.fill(0.0)
        else:
            for row in self._ring:
                row[0] = 0.0
                row[1] = 0.0

    def set_delay_ms(self, delay_ms: float) -> None:
        clamped_ms = clamp(safe_float(delay_ms, 0.0), 0.0, self.max_delay_ms)
        target_frames = clamp((clamped_ms / 1000.0) * self.sample_rate_hz, 0.0, float(self.max_delay_frames))
        if abs(target_frames - self._delay_frames) >= 0.5:
            self._prev_delay_frames = self._delay_frames
            self._delay_frames = target_frames
            self._xfade_remaining = self._xfade_total

    @property
    def delay_ms(self) -> float:
        return (self._delay_frames * 1000.0) / float(self.sample_rate_hz)

    def _read_block_numpy(self, n_frames: int, delay_frames: float, dest: Any) -> None:
        cap = self.capacity
        base_read = (self._write_pos - n_frames - delay_frames) % cap
        idx0 = int(math.floor(base_read))
        frac = float(base_read - idx0)

        if frac < 1e-5:
            start = idx0 % cap
            end = start + n_frames
            if end <= cap:
                np.copyto(dest[:n_frames], self._ring[start:end])
            else:
                first = cap - start
                np.copyto(dest[:first], self._ring[start:cap])
                np.copyto(dest[first:n_frames], self._ring[0 : n_frames - first])
            return

        # Interpolación lineal fraccional usando búferes preasignados (Zero-Allocation)
        i_arr = self._idx_tmp[:n_frames]
        i_next = self._idx_next_tmp[:n_frames]
        np.add(self._idx_ramp[:n_frames], idx0, out=i_arr)
        np.remainder(i_arr, cap, out=i_arr)
        np.add(i_arr, 1, out=i_next)
        np.remainder(i_next, cap, out=i_next)
        np.multiply(self._ring[i_arr], 1.0 - frac, out=dest[:n_frames])
        dest[:n_frames] += self._ring[i_next] * frac

    def process(self, stereo: Any) -> Any:
        """Escribe `stereo` (N, 2) en el anillo y devuelve la vista retardada (N, 2) sin desbordes."""
        if np is None or stereo is None or stereo.shape[0] == 0:
            return stereo

        n_frames = int(stereo.shape[0])
        if n_frames > self._scratch_out.shape[0]:
            self._scratch_out = np.zeros((n_frames, 2), dtype=np.float32)
            self._scratch_old = np.zeros((n_frames, 2), dtype=np.float32)
            self._idx_ramp = np.arange(n_frames, dtype=np.int64)
            self._idx_tmp = np.zeros(n_frames, dtype=np.int64)
            self._idx_next_tmp = np.zeros(n_frames, dtype=np.int64)
            self._xfade_t_buf = np.zeros((n_frames, 1), dtype=np.float32)

        cap = self.capacity
        if n_frames >= cap:
            return stereo

        # 1. Escritura circular sin asignación
        wp = self._write_pos
        end = wp + n_frames
        if end <= cap:
            np.copyto(self._ring[wp:end], stereo)
        else:
            first = cap - wp
            np.copyto(self._ring[wp:cap], stereo[:first])
            np.copyto(self._ring[0 : n_frames - first], stereo[first:n_frames])
        self._write_pos = end % cap

        # Si el retardo y el crossfade son cero, devolvemos directo sin copia extra
        if self._delay_frames < 0.25 and self._xfade_remaining <= 0:
            return stereo

        self._read_block_numpy(n_frames, self._delay_frames, self._scratch_out)

        if self._xfade_remaining > 0:
            self._read_block_numpy(n_frames, self._prev_delay_frames, self._scratch_old)
            fade_count = min(n_frames, self._xfade_remaining)
            done = self._xfade_total - self._xfade_remaining
            t_view = self._xfade_t_buf[:fade_count, 0]
            t_view[:] = (done + self._idx_ramp[:fade_count]) / float(self._xfade_total)
            t_col = self._xfade_t_buf[:fade_count]
            self._scratch_out[:fade_count] = (
                self._scratch_old[:fade_count] * (1.0 - t_col)
                + self._scratch_out[:fade_count] * t_col
            )
            self._xfade_remaining = max(0, self._xfade_remaining - fade_count)

        return self._scratch_out[:n_frames]


class DriftLockController:
    """
    Compensador activo de deriva de reloj entre Bocina A y Bocina B (±0.15 %).
    Monitorea el nivel de llenado relativo de la cola B respecto a su objetivo
    y ajusta suavemente la tasa de micro-remuestreo para evitar ecos o cortes tras horas de uso.
    """

    def __init__(self, target_fill_frames: float = 2048.0, sample_rate_hz: int = 48000) -> None:
        self.target_fill_frames = max(256.0, float(target_fill_frames))
        self.sample_rate_hz = max(8000, int(sample_rate_hz))
        self.enabled: bool = True
        self._smoothed_error: float = 0.0
        self._ratio: float = 1.0
        self._scratch_resampled: Any = np.zeros((4096, 2), dtype=np.float32) if np is not None else None

    def reset(self) -> None:
        self._smoothed_error = 0.0
        self._ratio = 1.0

    @property
    def current_ratio(self) -> float:
        return self._ratio

    @property
    def drift_ppm(self) -> float:
        return round((self._ratio - 1.0) * 1_000_000.0, 1)

    def update(self, current_fill_frames: float) -> float:
        if not self.enabled:
            self._ratio = 1.0
            return 1.0
        err = float(current_fill_frames) - self.target_fill_frames
        self._smoothed_error = 0.94 * self._smoothed_error + 0.06 * err
        # Banda muerta de ±64 tramas (~1.3 ms) para no modular innecesariamente
        if abs(self._smoothed_error) < 64.0:
            self._ratio = 0.98 * self._ratio + 0.02 * 1.0
        else:
            # Si la cola B se está llenando (> target), consumimos/comprimimos ligeramente (<1.0 salida);
            # si la cola B se vacía (< target), entregamos ligeramente más tramas (>1.0).
            adj = clamp(-self._smoothed_error / (self.sample_rate_hz * 1.8), -0.0015, 0.0015)
            target_ratio = clamp(1.0 + adj, MIN_DRIFT_RATIO, MAX_DRIFT_RATIO)
            self._ratio = 0.90 * self._ratio + 0.10 * target_ratio
        return self._ratio

    def resample_block(self, stereo: Any, in_sr: int, out_sr: int) -> Any:
        """Combina conversión de frecuencia de muestreo + micro-ajuste Drift Lock en un único paso."""
        if np is None or stereo is None or stereo.shape[0] == 0:
            return stereo
        n_in = int(stereo.shape[0])
        base_ratio = float(out_sr) / float(max(8000, int(in_sr)))
        effective_ratio = base_ratio * self._ratio
        n_out = max(1, int(round(n_in * effective_ratio)))
        if n_in == n_out:
            return stereo

        if self._scratch_resampled is None or self._scratch_resampled.shape[0] < n_out:
            self._scratch_resampled = np.zeros((max(4096, n_out), 2), dtype=np.float32)

        x_in = np.linspace(0.0, 1.0, num=n_in, endpoint=False, dtype=np.float32)
        x_out = np.linspace(0.0, 1.0, num=n_out, endpoint=False, dtype=np.float32)
        self._scratch_resampled[:n_out, 0] = np.interp(x_out, x_in, stereo[:, 0])
        self._scratch_resampled[:n_out, 1] = np.interp(x_out, x_in, stereo[:, 1])
        return self._scratch_resampled[:n_out]


def apply_dual_spatial_and_trim(
    stereo: Any,
    *,
    role: str,
    spatial_mode: str,
    trim_db: float,
) -> Any:
    """
    Aplica modo espacial Dual y ganancia de nivel (-12..0 dB) sin saturar:
      - 'dual_stereo': conserva L/R en ambas bocinas
      - 'dual_mono': mezcla segura (L+R)*0.7071 en ambas
      - 'stereo_pair_lr': Bocina A reproduce canal L en ambos lados, Bocina B reproduce canal R
    """
    if np is None or stereo is None or stereo.shape[0] == 0:
        return stereo

    trim_lin = float(10.0 ** (clamp(trim_db, -12.0, 0.0) / 20.0))
    mode = spatial_mode if spatial_mode in DUAL_SPATIAL_MODES else "dual_stereo"

    if mode == "dual_mono":
        mono = (stereo[:, 0] + stereo[:, 1]) * (0.70710678 * trim_lin)
        return np.column_stack((mono, mono)).astype(np.float32, copy=False)
    if mode == "stereo_pair_lr":
        col_idx = 0 if role == "A" else 1
        ch = stereo[:, col_idx] * trim_lin
        return np.column_stack((ch, ch)).astype(np.float32, copy=False)

    if abs(trim_lin - 1.0) < 1e-4:
        return stereo
    return (stereo * trim_lin).astype(np.float32, copy=False)


def generate_sync_pulse_stereo(num_frames: int, sample_rate_hz: int = 48000) -> Any:
    """
    Genera un patrón rítmico de clics secos (cada 500 ms, impulso de 5 ms a 1.6 kHz + 3.2 kHz)
    a -12 dBFS para alinear al oído dos bocinas hasta escuchar un solo clic sin eco.
    """
    if np is None or num_frames <= 0:
        return None
    sr = max(8000, int(sample_rate_hz))
    out = np.zeros((num_frames, 2), dtype=np.float32)
    interval_frames = max(1, int(round(0.50 * sr)))
    pulse_len = max(16, int(round(0.005 * sr)))
    t = np.arange(pulse_len, dtype=np.float32) / float(sr)
    env = np.hanning(pulse_len).astype(np.float32)
    burst = (
        0.65 * np.sin(2.0 * math.pi * 1600.0 * t)
        + 0.35 * np.sin(2.0 * math.pi * 3200.0 * t)
    ) * env * 0.28  # ~-11 dBFS pico, limpio y no fatigante

    pos = int(0.10 * sr)
    while pos + pulse_len <= num_frames:
        out[pos : pos + pulse_len, 0] = burst
        out[pos : pos + pulse_len, 1] = burst
        pos += interval_frames
    return out


class DualSyncProfileStore:
    """Persiste calibraciones de retardo Dual por pareja de dispositivos en dual_sync_profiles.json."""

    def __init__(self, app_dir: Path | None = None) -> None:
        self.app_dir = app_dir or get_app_data_dir()
        self.app_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.app_dir / "dual_sync_profiles.json"
        self._lock = threading.Lock()

    def load_all(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            if not self.path.is_file():
                return {}
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
                if isinstance(raw, dict):
                    pairs = raw.get("pairs") if isinstance(raw.get("pairs"), dict) else raw
                    if isinstance(pairs, dict):
                        return {str(k): dict(v) for k, v in pairs.items() if isinstance(v, dict)}
            except Exception as exc:
                log_audio(f"Error leyendo dual_sync_profiles.json: {exc}", "WARN")
            return {}

    def get_pair(self, device_a_name: str, device_b_name: str) -> dict[str, Any] | None:
        key = pair_key(device_a_name, device_b_name)
        if not key:
            return None
        return self.load_all().get(key)

    def save_pair(self, device_a_name: str, device_b_name: str, config: dict[str, Any]) -> None:
        key = pair_key(device_a_name, device_b_name)
        if not key or not isinstance(config, dict):
            return
        with self._lock:
            current: dict[str, dict[str, Any]] = {}
            if self.path.is_file():
                try:
                    raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
                    if isinstance(raw, dict):
                        p = raw.get("pairs") if isinstance(raw.get("pairs"), dict) else raw
                        if isinstance(p, dict):
                            current = {str(k): dict(v) for k, v in p.items() if isinstance(v, dict)}
                except Exception as exc:
                    log_audio(f"No se pudo leer dual_sync_profiles.json previo al guardar: {exc}", "WARN")
                    current = {}

            delay_ms = round(clamp(safe_float(config.get("delay_ms"), 0.0), 0.0, MAX_DUAL_DELAY_MS) * 2.0) / 2.0
            delay_target = "B" if str(config.get("delay_target") or "A").upper() == "B" else "A"
            spatial = str(config.get("spatial_mode") or "dual_stereo")
            if spatial not in DUAL_SPATIAL_MODES:
                spatial = "dual_stereo"

            current[key] = {
                "device_a_name": str(device_a_name).strip(),
                "device_b_name": str(device_b_name).strip(),
                "delay_ms": delay_ms,
                "delay_target": delay_target,
                "spatial_mode": spatial,
                "trim_a_db": round(clamp(safe_float(config.get("trim_a_db"), 0.0), -12.0, 0.0) * 2.0) / 2.0,
                "trim_b_db": round(clamp(safe_float(config.get("trim_b_db"), 0.0), -12.0, 0.0) * 2.0) / 2.0,
                "drift_lock_enabled": bool(config.get("drift_lock_enabled", True)),
            }
            payload = json.dumps({"schema_version": "2.0.0", "pairs": current}, ensure_ascii=False, indent=2)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(payload, encoding="utf-8", newline="\n")
            os.replace(tmp, self.path)
