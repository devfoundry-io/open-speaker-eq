#!/usr/bin/env python3
"""Pruebas unitarias de Fase 2 para OpenSpeaker EQ v2.0 (Motor WASAPI, Zero-Allocation y Salida Dual)."""

from __future__ import annotations

import math
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
DESKTOP_SRC = REPO_ROOT / "desktop-windows" / "src"

if str(DESKTOP_SRC) not in sys.path:
    sys.path.insert(0, str(DESKTOP_SRC))

from audio import device_manager, dsp_engine, dual_sync  # noqa: E402
import main as desktop_main  # noqa: E402
from core.eq_calculator import (  # noqa: E402
    FIXED_BIQUAD_SLOT_COUNT,
    MONO_SUM_GAIN,
    build_biquad_chain,
    calculate_dsp_profile,
)
from core.speaker_repository import EMBEDDED_SPEAKERS  # noqa: E402


class Phase2AudioTests(unittest.TestCase):
    def test_01_biquad_processor_23_stages_mono_polarity_and_limiter(self) -> None:
        spk = EMBEDDED_SPEAKERS[0]
        dsp = calculate_dsp_profile(
            spk,
            preset_id="music",
            placement_mode="wall",
            notch_filters=[{"fc": 280.0, "gain_db": -4.0, "q": 6.0}],
            mono_mode=True,
            balance_lr=-0.5,
            swap_lr=True,
            invert_left=True,
        )
        chain = build_biquad_chain(dsp, fs=48000.0, hpf_enabled=True, limiter_enabled=True)
        self.assertEqual(len(chain["biquads"]), FIXED_BIQUAD_SLOT_COUNT)

        proc = dsp_engine.BiquadBlockProcessor(sample_rate_hz=48000.0)
        proc.update_chain(chain, bypassed=False)
        self.assertEqual(len(proc._snapshot.stages), FIXED_BIQUAD_SLOT_COUNT)
        self.assertTrue(proc._snapshot.mono_mode)
        self.assertAlmostEqual(proc._snapshot.mono_sum_gain, MONO_SUM_GAIN, places=6)
        self.assertTrue(proc._snapshot.swap_lr)
        self.assertAlmostEqual(proc._snapshot.left_scale, -1.0, places=5)
        self.assertAlmostEqual(proc._snapshot.right_scale, 0.5, places=5)

        # Procesar bloque Python con señal fuerte -> límite <= 0.999 y polaridad L invertida vs R
        hot_block = [(0.9, 0.9) for _ in range(128)]
        out_py = proc.process_block_python(hot_block)
        self.assertEqual(len(out_py), 128)
        for l_val, r_val in out_py:
            self.assertLessEqual(abs(l_val), 0.999)
            self.assertLessEqual(abs(r_val), 0.999)
        # Tras estabilización, L tiene signo contrario a R y magnitud ~2x (balance -0.5)
        self.assertLess(out_py[-1][0] * out_py[-1][1], 0.0)

        # Sleep fade-out gain a 0.0 -> salida silenciosa aunque haya señal
        proc.set_sleep_gain_linear(0.0)
        out_silent = proc.process_block_python(hot_block)
        self.assertTrue(all(abs(l) < 1e-6 and abs(r) < 1e-6 for l, r in out_silent))

    @unittest.skipIf(dsp_engine.np is None, "NumPy no instalado en este entorno")
    def test_02_numpy_zero_allocation_biquad_and_pink_noise(self) -> None:
        np = dsp_engine.np
        spk = EMBEDDED_SPEAKERS[0]
        dsp = calculate_dsp_profile(spk, preset_id="bass_safe", bass_boost_pct=50)
        chain = build_biquad_chain(dsp, fs=48000.0)
        proc = dsp_engine.BiquadBlockProcessor(sample_rate_hz=48000.0)
        proc.update_chain(chain, bypassed=False)

        pink = dsp_engine._generate_pink_noise_stereo(1024, sample_rate_hz=48000)
        self.assertIsNotNone(pink)
        self.assertEqual(pink.shape, (1024, 2))
        out, peak, rms, _ = proc.process_block_numpy(pink)
        self.assertEqual(out.shape, (1024, 2))
        self.assertGreater(rms, 0.0)
        self.assertLessEqual(peak, 0.999)
        # Segundo bloque reutiliza el mismo buffer preasignado _out_f32_buf
        out2, _, _, _ = proc.process_block_numpy(pink)
        self.assertTrue(np.shares_memory(out, out2))

    def test_03_rate_negotiation_192khz_and_channel_fallbacks(self) -> None:
        rates_192 = dsp_engine._build_candidate_rates(192000, is_input=False, in_rate=48000)
        self.assertEqual(rates_192[0], 48000)
        self.assertIn(44100, rates_192)
        self.assertLess(rates_192.index(44100), rates_192.index(192000))

        ch_cands = dsp_engine._build_candidate_channels(6)
        self.assertEqual(ch_cands, [6, 2, 1])

        # Simular driver Realtek que rechaza 192000 Hz con Errno -9997 y acepta 48000 Hz int16
        opened_calls: list[tuple[int, int, int]] = []

        class _FakePa:
            def open(self, **kwargs):
                rate = kwargs["rate"]
                fmt = kwargs["format"]
                ch = kwargs["channels"]
                opened_calls.append((rate, ch, fmt))
                if rate == 192000:
                    raise OSError(-9997, "Invalid sample rate")
                if fmt == 1:  # paFloat32 rechazado en favor de paInt16
                    raise OSError(-9999, "Unsupported float32")
                return mock.MagicMock()

        fake_pyaudio = SimpleNamespace(paFloat32=1, paInt16=8)
        with mock.patch.object(dsp_engine, "pyaudio", fake_pyaudio):
            stream, actual_sr, actual_ch, actual_fmt = dsp_engine._open_stream_with_fallback(
                _FakePa(),
                device_index=46,
                channels=2,
                rate=192000,
                is_input=False,
                frames_per_buffer=1024,
                in_rate=48000,
            )
        self.assertIsNotNone(stream)
        self.assertEqual((actual_sr, actual_ch, actual_fmt), (48000, 2, "int16"))
        self.assertGreaterEqual(len(opened_calls), 2)

    def test_04_dual_routing_anti_loopback_and_latency_estimation(self) -> None:
        lb = device_manager.AudioDeviceInfo(
            index=10,
            name="Altavoces (Realtek) [Loopback]",
            max_input_channels=2,
            max_output_channels=0,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=True,
            is_default_output=False,
            is_default_input=True,
        )
        out_realtek = device_manager.AudioDeviceInfo(
            index=11,
            name="Altavoces (Realtek)",
            max_input_channels=0,
            max_output_channels=2,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=False,
            is_default_output=True,
            is_default_input=False,
        )
        out_cable = device_manager.AudioDeviceInfo(
            index=12,
            name="CABLE Input (VB-Audio Virtual Cable)",
            max_input_channels=0,
            max_output_channels=2,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=False,
            is_default_output=False,
            is_default_input=False,
        )
        out_bt = device_manager.AudioDeviceInfo(
            index=13,
            name="Echo Show 5 Bluetooth A2DP Stereo",
            max_input_channels=0,
            max_output_channels=2,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=False,
            is_default_output=False,
            is_default_input=False,
        )

        # Misma salida A y B prohibida
        ok_same, _ = device_manager.validate_dual_device_routing(lb, out_bt, out_bt)
        self.assertFalse(ok_same)
        # Bucle loopback == Bocina A prohibido
        ok_loop, _ = device_manager.validate_dual_device_routing(lb, out_realtek, out_bt)
        self.assertFalse(ok_loop)
        # Combinación válida (Loopback Realtek -> Cable Virtual + BT)
        ok_valid, err_valid = device_manager.validate_dual_device_routing(lb, out_cable, out_bt)
        self.assertTrue(ok_valid)
        self.assertEqual(err_valid, "")

        # Estimación automática de retardo cuando BT tiene ~160 ms más de latencia
        d_ms, target = dual_sync.estimate_initial_dual_delay_ms(
            0.020, 0.180, out_cable.name, out_bt.name
        )
        self.assertAlmostEqual(d_ms, 160.0, places=1)
        self.assertEqual(target, "A")

        # Respaldo heurístico cuando WASAPI reporta latencias similares pero B es Bluetooth
        d_bt, target_bt = dual_sync.estimate_initial_dual_delay_ms(
            0.020, 0.021, "Altavoces AUX Cable", "Bocina Bluetooth A2DP"
        )
        self.assertEqual(d_bt, 145.0)
        self.assertEqual(target_bt, "A")

    def test_05_drift_lock_bounds_and_stores(self) -> None:
        ctrl = dual_sync.DriftLockController(target_fill_frames=2048.0, sample_rate_hz=48000)
        for _ in range(120):
            r_high = ctrl.update(12000.0)
            self.assertGreaterEqual(r_high, dual_sync.MIN_DRIFT_RATIO)
            self.assertLessEqual(r_high, dual_sync.MAX_DRIFT_RATIO)
        for _ in range(200):
            r_low = ctrl.update(0.0)
            self.assertGreaterEqual(r_low, dual_sync.MIN_DRIFT_RATIO)
            self.assertLessEqual(r_low, dual_sync.MAX_DRIFT_RATIO)

        with tempfile.TemporaryDirectory() as tmpdir:
            app_dir = Path(tmpdir)
            dev_store = device_manager.DeviceProfileStore(app_dir=app_dir)
            dev_store.save_profile(
                "Echo Dot A2DP",
                {"speaker_id": "amazon-echo-dot-4-5", "preset_id": "voice", "placement_mode": "corner", "mono_mode": True},
            )
            loaded = dev_store.get_profile("Echo Dot A2DP")
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded["speaker_id"], "amazon-echo-dot-4-5")
            self.assertEqual(loaded["placement_mode"], "corner")

            dual_store = dual_sync.DualSyncProfileStore(app_dir=app_dir)
            dual_store.save_pair(
                "Altavoces Cable",
                "Bocina Bluetooth",
                {"delay_ms": 148.3, "delay_target": "A", "spatial_mode": "stereo_pair_lr", "trim_b_db": -2.5},
            )
            pair = dual_store.get_pair("Altavoces Cable", "Bocina Bluetooth")
            self.assertIsNotNone(pair)
            self.assertEqual(pair["delay_ms"], 148.5)
            self.assertEqual(pair["spatial_mode"], "stereo_pair_lr")
            self.assertEqual(pair["trim_b_db"], -2.5)

    @unittest.skipIf(dual_sync.np is None, "NumPy no instalado en este entorno")
    def test_06_ring_buffer_delay_accuracy_and_crossfade(self) -> None:
        np = dual_sync.np
        dl = dual_sync.RingBufferDelayLine(sample_rate_hz=48000, max_delay_ms=400.0, max_block=1024)
        dl.set_delay_ms(10.0)  # 480 tramas exactas a 48 kHz
        dl.reset()

        inp = np.zeros((1024, 2), dtype=np.float32)
        inp[0, :] = 1.0  # Impulso en t=0
        out = dl.process(inp)
        peak_idx = int(np.argmax(np.abs(out[:, 0])))
        self.assertEqual(peak_idx, 480)

        # Cambio dinámico de retardo en vivo no genera NaNs ni overflow
        dl.set_delay_ms(85.5)
        out2 = dl.process(np.ones((1024, 2), dtype=np.float32) * 0.25)
        self.assertTrue(np.all(np.isfinite(out2)))
        self.assertLessEqual(float(np.max(np.abs(out2))), 0.30)

    def test_07_engine_rta_zero_cpu_when_hidden_and_graceful_b_disconnect(self) -> None:
        eng = dsp_engine.NativeDspEngine(block_frames=512)
        # Cuando UI está oculta o RTA desactivado, get_rta_snapshot() no procesa FFT
        eng.set_ui_visible(False)
        snap_hidden = eng.get_rta_snapshot()
        self.assertFalse(snap_hidden["active"])

        eng.set_ui_visible(True)
        eng.set_rta_enabled(False)
        snap_off = eng.get_rta_snapshot()
        self.assertFalse(snap_off["active"])

        # Sleep timer programación, cancelación y expiración segura en el mismo hilo sin deadlock
        eng.start_sleep_timer(15.0, fade_sec=5.0)
        rem = eng.get_sleep_timer_remaining_sec()
        self.assertGreater(rem, 800.0)
        eng.cancel_sleep_timer()
        self.assertEqual(eng.get_sleep_timer_remaining_sec(), 0.0)

        completed_hits: list[bool] = []
        eng.start_sleep_timer(0.05, fade_sec=1.0, on_complete=lambda: completed_hits.append(True))
        eng._sleep_end_ts = 0.0001  # fuerza expiración inmediata
        import threading as _thr
        eng._thread = _thr.current_thread()
        eng._stop_event.clear()
        eng._tick_sleep_timer()
        self.assertTrue(eng._stop_event.is_set())
        self.assertTrue(eng._sleep_stopped_by_timer)
        eng._thread = None
        eng._sleep_stopped_by_timer = False
        eng._sleep_completed_pending = None
        eng._stop_event.clear()

        # Expiración desde hilo externo ejecuta stop() y on_complete
        eng.start_sleep_timer(0.05, fade_sec=1.0, on_complete=lambda: completed_hits.append(True))
        eng._sleep_end_ts = 0.0001
        eng._tick_sleep_timer()
        self.assertEqual(completed_hits, [True])

        # Desconexión repentina en _on_output_b_data degrada solo B sin detener Bocina A
        eng._stop_event.clear()
        eng._dual_active = True
        eng._dual_degraded = False
        fake_pa = SimpleNamespace(paContinue=0, paComplete=1, paAbort=2)
        with mock.patch.object(dsp_engine, "pyaudio", fake_pa), mock.patch.object(
            eng._audio_b_queue, "get_nowait", side_effect=OSError("Bluetooth disconnected")
        ):
            chunk, status = eng._on_output_b_data(None, 256, {}, 0)
        self.assertEqual(status, fake_pa.paComplete)
        self.assertEqual(len(chunk), 256 * 2 * 4)
        self.assertTrue(eng._dual_degraded)
        self.assertFalse(eng._stop_event.is_set())

    def test_08_main_cli_flags(self) -> None:
        args = desktop_main.parse_args(["--check-audio-deps", "--minimized"])
        self.assertTrue(args.check_audio_deps)
        self.assertTrue(args.minimized)


if __name__ == "__main__":
    unittest.main(verbosity=2)
