#!/usr/bin/env python3
"""Pruebas deterministas de verificación DSP real, audífonos y diagnóstico de navegadores."""

from __future__ import annotations

import math
import struct
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
DESKTOP_SRC = REPO_ROOT / "desktop-windows" / "src"

if str(DESKTOP_SRC) not in sys.path:
    sys.path.insert(0, str(DESKTOP_SRC))

from audio import device_manager, dsp_engine, session_isolator  # noqa: E402
from core.eq_calculator import (  # noqa: E402
    FIXED_BIQUAD_SLOT_COUNT,
    build_biquad_chain,
    calculate_dsp_profile,
    evaluate_combined_response_db,
)


def _mock_headphone_profile(**overrides):
    base = {
        "id": "generic-over-ear-test",
        "deviceClass": "headphone",
        "specs": {
            "freq_min_hz": 20,
            "freq_max_hz": 20000,
            "power_rms_watts": 0.05,
            "driver_type": "dynamic_headphone",
            "enclosure_type": "closed_back_plastic",
            "form_factor": "over_ear",
        },
        "base_eq_gains": [0.0] * 10,
        "crossfeedDefault": False,
        "sibilanceGuardDefault": False,
        "sibilanceGuardHz": 7000,
    }
    base.update(overrides)
    return base


def _sine_stereo_list(freq_hz: float, frames: int, fs: float = 48000.0, amp_l: float = 0.4, amp_r: float = 0.4):
    return [
        (
            amp_l * math.sin(2.0 * math.pi * freq_hz * i / fs),
            amp_r * math.sin(2.0 * math.pi * freq_hz * i / fs),
        )
        for i in range(frames)
    ]


class DspVerificationTests(unittest.TestCase):
    def test_01_biquad_eq_cut_62hz_actually_attenuates_audio_and_reports_delta(self) -> None:
        hp = _mock_headphone_profile()
        offsets = [0.0] * 10
        offsets[1] = -12.0  # 62 Hz cut -12 dB
        dsp = calculate_dsp_profile(hp, preset_id="flat_target", user_offsets_db=offsets)
        chain = build_biquad_chain(dsp, fs=48000.0, hpf_enabled=True, limiter_enabled=True)
        self.assertEqual(len(chain["biquads"]), FIXED_BIQUAD_SLOT_COUNT)

        proc = dsp_engine.BiquadBlockProcessor(sample_rate_hz=48000.0, max_block_frames=4096)
        proc.update_chain(chain, bypassed=False)

        # 62 Hz sine wave (4096 frames -> ~5 cycles para estabilizar IIR)
        tone = _sine_stereo_list(62.0, 4096, 48000.0, 0.35, 0.35)
        tail_in = tone[2048:]
        in_rms = math.sqrt(sum(l * l + r * r for l, r in tail_in) / (2.0 * len(tail_in)))

        if dsp_engine.np is not None:
            np = dsp_engine.np
            arr = np.array(tone, dtype=np.float32)
            out_np, _, _, _ = proc.process_block_numpy(arr)
            tail_out = out_np[2048:]
            out_rms = float(np.sqrt(np.mean(tail_out * tail_out)))
        else:
            out_py = proc.process_block_python(tone)
            tail_out = out_py[2048:]
            out_rms = math.sqrt(sum(l * l + r * r for l, r in tail_out) / (2.0 * len(tail_out)))

        drop_db = 20.0 * math.log10(in_rms / max(1e-8, out_rms))
        self.assertGreaterEqual(drop_db, 10.0, f"Corte -12 dB @ 62 Hz debe atenuar >=10 dB (obtenido {drop_db:.2f} dB)")

        eq_delta_db, eq_rms_delta_db, verified = proc.get_eq_verification_metrics()
        self.assertTrue(verified)
        self.assertGreater(eq_delta_db, 5.0)
        self.assertGreater(eq_rms_delta_db, 5.0)

        # Con bypass=True no debe modificar la señal y delta debe caer a 0.0 dB
        proc.set_bypassed(True)
        if dsp_engine.np is not None:
            out_byp, _, _, _ = proc.process_block_numpy(dsp_engine.np.array(tone, dtype=np.float32))
            self.assertAlmostEqual(float(dsp_engine.np.max(dsp_engine.np.abs(out_byp - dsp_engine.np.array(tone, dtype=np.float32)))), 0.0, places=5)
        else:
            out_byp = proc.process_block_python(tone)
            self.assertAlmostEqual(max(abs(a[0] - b[0]) for a, b in zip(out_byp, tone)), 0.0, places=5)
        b_delta, b_rms_delta, b_verified = proc.get_eq_verification_metrics()
        self.assertFalse(b_verified)
        self.assertEqual(b_delta, 0.0)
        self.assertEqual(b_rms_delta, 0.0)

    def test_02_stereo_separation_and_nan_inf_recovery(self) -> None:
        hp = _mock_headphone_profile(crossfeedDefault=False)
        dsp = calculate_dsp_profile(hp, preset_id="harman_smooth", crossfeed_enabled=False)
        chain = build_biquad_chain(dsp, fs=48000.0)
        proc = dsp_engine.BiquadBlockProcessor(sample_rate_hz=48000.0, max_block_frames=2048)
        proc.update_chain(chain, bypassed=False)

        left_only = _sine_stereo_list(1000.0, 1024, 48000.0, 0.4, 0.0)
        if dsp_engine.np is not None:
            np = dsp_engine.np
            out, _, _, _ = proc.process_block_numpy(np.array(left_only, dtype=np.float32))
            self.assertLess(float(np.max(np.abs(out[:, 1]))), 1e-6)
            self.assertGreater(float(np.max(np.abs(out[:, 0]))), 0.1)

            # Inyectar NaN e Inf -> debe sanearse sin bloquear los estados IIR en el bloque siguiente
            dirty = np.array(left_only, dtype=np.float32)
            dirty[10, 0] = float("nan")
            dirty[20, 1] = float("inf")
            out_dirty, _, _, _ = proc.process_block_numpy(dirty)
            self.assertTrue(bool(np.all(np.isfinite(out_dirty))))

            out_after, _, _, _ = proc.process_block_numpy(np.array(left_only, dtype=np.float32))
            self.assertTrue(bool(np.all(np.isfinite(out_after))))
            self.assertGreater(float(np.max(np.abs(out_after[:, 0]))), 0.1)
        else:
            out_py = proc.process_block_python(left_only)
            self.assertLess(max(abs(r) for _, r in out_py), 1e-6)
            dirty_py = list(left_only)
            dirty_py[10] = (float("nan"), 0.0)
            dirty_py[20] = (0.2, float("inf"))
            out_dirty = proc.process_block_python(dirty_py)
            self.assertTrue(all(math.isfinite(l) and math.isfinite(r) for l, r in out_dirty))

    def test_03_headphone_crossfeed_fit_and_sibilance_guard(self) -> None:
        hp = _mock_headphone_profile()
        dsp_sib = calculate_dsp_profile(
            hp,
            preset_id="anti_fatigue",
            fit_mode="commute",
            crossfeed_enabled=True,
            crossfeed_strength=0.35,
            sibilance_guard_enabled=True,
            sibilance_guard_hz=7000.0,
        )
        self.assertEqual(dsp_sib["device_class"], "headphone")
        self.assertEqual(dsp_sib["fit"]["id"], "commute")
        self.assertTrue(dsp_sib["crossfeed"]["enabled"])
        self.assertTrue(dsp_sib["sibilance_guard"]["enabled"])
        # Modo transporte limita techo de seguridad <= -2.5 dBFS
        self.assertLessEqual(dsp_sib["limiter"]["threshold_db"], -2.5)
        # Pre-gain negativo protege contra el boost de ajuste
        self.assertLess(dsp_sib["pre_gain_db"], -1.5)

        dsp_no_sib = calculate_dsp_profile(
            hp,
            preset_id="flat_target",
            fit_mode="sealed",
            crossfeed_enabled=False,
            sibilance_guard_enabled=False,
        )
        resp_sib = evaluate_combined_response_db([100.0, 1000.0, 7000.0], dsp_sib)
        resp_flat = evaluate_combined_response_db([100.0, 1000.0, 7000.0], dsp_no_sib)
        # Anti-sibilancia + Anti-Fatiga recortan agudos duros en 7 kHz notablemente
        self.assertLess(resp_sib[2], resp_flat[2] - 4.0)

        # Verificar Crossfeed <700 Hz: graves en L se mezclan suavemente a R, pero 3.5 kHz mantiene separación
        chain_cf = build_biquad_chain(
            calculate_dsp_profile(hp, preset_id="flat_target", crossfeed_enabled=True, crossfeed_strength=0.35),
            fs=48000.0,
        )
        proc_cf = dsp_engine.BiquadBlockProcessor(sample_rate_hz=48000.0, max_block_frames=4096)
        proc_cf.update_chain(chain_cf, bypassed=False)

        low_left = _sine_stereo_list(150.0, 2048, 48000.0, 0.5, 0.0)
        high_left = _sine_stereo_list(3500.0, 2048, 48000.0, 0.5, 0.0)
        if dsp_engine.np is not None:
            np = dsp_engine.np
            out_low, _, _, _ = proc_cf.process_block_numpy(np.array(low_left, dtype=np.float32))
            out_low = out_low.copy()
            proc_cf.reset_states()
            out_high, _, _, _ = proc_cf.process_block_numpy(np.array(high_left, dtype=np.float32))
            out_high = out_high.copy()
            low_r_ratio = float(np.sqrt(np.mean(out_low[512:, 1] ** 2))) / max(
                1e-6, float(np.sqrt(np.mean(out_low[512:, 0] ** 2)))
            )
            high_r_ratio = float(np.sqrt(np.mean(out_high[512:, 1] ** 2))) / max(
                1e-6, float(np.sqrt(np.mean(out_high[512:, 0] ** 2)))
            )
            self.assertGreater(low_r_ratio, 0.20, "Crossfeed debe mezclar frecuencias <700 Hz entre canales")
            self.assertLess(high_r_ratio, 0.08, "Crossfeed debe preservar separación estéreo >2 kHz")

    def test_04_bytes_conversion_handles_unaligned_tails_and_nan(self) -> None:
        if dsp_engine.np is None:
            self.skipTest("NumPy no disponible")
        raw_2frames = struct.pack("<ffff", 0.5, -0.5, float("nan"), 0.25) + b"\x99\x88"  # +2 bytes sobrantes
        stereo = dsp_engine._bytes_to_stereo_float32(raw_2frames, channels=2, is_float32=True)
        self.assertEqual(stereo.shape, (2, 2))
        self.assertTrue(bool(dsp_engine.np.all(dsp_engine.np.isfinite(stereo))))
        self.assertTrue(stereo.flags["C_CONTIGUOUS"])
        self.assertAlmostEqual(float(stereo[1, 0]), 0.0, places=6)

        out_bytes = dsp_engine._stereo_float32_to_output_bytes(stereo, out_channels=2, is_float32=False)
        self.assertEqual(len(out_bytes), 2 * 2 * 2)  # 2 tramas * 2 canales * 2 bytes int16

    def test_05_dsp_revision_tracks_inplace_dict_updates(self) -> None:
        eng = dsp_engine.NativeDspEngine(block_frames=512)
        hp = _mock_headphone_profile()
        dsp = calculate_dsp_profile(hp, preset_id="flat_target")
        eng.update_dsp_settings(dsp)
        rev1 = eng.get_telemetry()["dsp_revision"]

        # Mutar el mismo dict en memoria (id(dsp) idéntico) debe incrementar dsp_revision
        dsp["final_gains"][1] = -9.0
        eng.update_dsp_settings(dsp, crossfeed_enabled=True, fit_mode="loose")
        rev2 = eng.get_telemetry()["dsp_revision"]
        self.assertGreater(rev2, rev1)

    def test_06_browser_session_diagnostics_and_never_setmute_true(self) -> None:
        # Verificar que apply_isolation nunca llama SetMute(1) ni altera volumen
        iso = session_isolator.SessionIsolator()
        self.assertEqual(iso.apply_isolation(), 0)
        self.assertEqual(iso.refresh_isolation(), 0)

        fake_inputs = [
            device_manager.AudioDeviceInfo(
                index=20,
                name="CABLE Output (VB-Audio Virtual Cable)",
                max_input_channels=2,
                max_output_channels=0,
                default_sample_rate=48000,
                host_api_name="Windows WASAPI",
                is_wasapi=True,
                is_loopback=False,
                is_default_output=False,
                is_default_input=False,
            ),
            device_manager.AudioDeviceInfo(
                index=21,
                name="Altavoces (Realtek Audio) [Loopback]",
                max_input_channels=2,
                max_output_channels=0,
                default_sample_rate=48000,
                host_api_name="Windows WASAPI",
                is_wasapi=True,
                is_loopback=True,
                is_default_output=False,
                is_default_input=True,
            ),
        ]
        fake_outputs = [
            device_manager.AudioDeviceInfo(
                index=30,
                name="Audífonos Bluetooth A2DP",
                max_input_channels=0,
                max_output_channels=2,
                default_sample_rate=48000,
                host_api_name="Windows WASAPI",
                is_wasapi=True,
                is_loopback=False,
                is_default_output=False,
                is_default_input=False,
            ),
            device_manager.AudioDeviceInfo(
                index=31,
                name="CABLE Input (VB-Audio Virtual Cable)",
                max_input_channels=0,
                max_output_channels=2,
                default_sample_rate=48000,
                host_api_name="Windows WASAPI",
                is_wasapi=True,
                is_loopback=False,
                is_default_output=True,
                is_default_input=False,
            ),
        ]

        # Caso A: Chrome reproduciendo directo a Audífonos Bluetooth (salta OpenSpeaker EQ)
        diag_direct = session_isolator.diagnose_browser_routing(
            "CABLE Output (VB-Audio Virtual Cable)",
            "Audífonos Bluetooth A2DP",
            sessions=[
                {
                    "process_name": "chrome.exe",
                    "browser_name": "Google Chrome",
                    "pid": 1234,
                    "endpoint_name": "Audífonos Bluetooth A2DP",
                    "is_active": True,
                }
            ],
            available_inputs=fake_inputs,
            available_outputs=fake_outputs,
        )
        self.assertEqual(diag_direct["status"], "bypassing_eq_direct_output")
        self.assertFalse(diag_direct["ok"])
        self.assertTrue(diag_direct["has_virtual_cable"])
        self.assertEqual(diag_direct["browsers_direct_output_count"], 1)

        # Caso B: Edge suena en Altavoces (Realtek), pero el motor escucha CABLE Output -> permite Sincronizar Origen
        diag_mismatch = session_isolator.diagnose_browser_routing(
            "CABLE Output (VB-Audio Virtual Cable)",
            "Audífonos Bluetooth A2DP",
            sessions=[
                {
                    "process_name": "msedge.exe",
                    "browser_name": "Microsoft Edge",
                    "pid": 5678,
                    "endpoint_name": "Altavoces (Realtek Audio)",
                    "is_active": True,
                }
            ],
            available_inputs=fake_inputs,
            available_outputs=fake_outputs,
        )
        self.assertEqual(diag_mismatch["status"], "device_mismatch")
        self.assertTrue(diag_mismatch["can_sync_capture"])
        self.assertEqual(diag_mismatch["recommended_capture_name"], "Altavoces (Realtek Audio) [Loopback]")

        # Caso C: Firefox reproduciendo en CABLE Input mientras Origen = CABLE Output -> OK
        diag_ok = session_isolator.diagnose_browser_routing(
            "CABLE Output (VB-Audio Virtual Cable)",
            "Audífonos Bluetooth A2DP",
            sessions=[
                {
                    "process_name": "firefox.exe",
                    "browser_name": "Mozilla Firefox",
                    "pid": 9012,
                    "endpoint_name": "CABLE Input (VB-Audio Virtual Cable)",
                    "is_active": True,
                }
            ],
            available_inputs=fake_inputs,
            available_outputs=fake_outputs,
        )
        self.assertEqual(diag_ok["status"], "ok")
        self.assertTrue(diag_ok["ok"])

        # Verificar sync_capture_to_browser_endpoint en NativeDspEngine
        eng = dsp_engine.NativeDspEngine(block_frames=512)
        eng.configure_routing(
            audio_mode="device_bridge",
            output_device_name="Audífonos Bluetooth A2DP",
            input_device_name="CABLE Output (VB-Audio Virtual Cable)",
            restart_if_running=False,
        )
        with mock.patch.object(dsp_engine, "list_input_devices", return_value=fake_inputs), mock.patch.object(
            dsp_engine, "list_output_devices", return_value=fake_outputs
        ), mock.patch.object(
            eng.isolator,
            "scan_browser_sessions",
            return_value=[
                {
                    "process_name": "chrome.exe",
                    "browser_name": "Google Chrome",
                    "pid": 2222,
                    "endpoint_name": "Altavoces (Realtek Audio)",
                    "is_active": True,
                }
            ],
        ):
            ok_sync, sync_msg = eng.sync_capture_to_browser_endpoint()
        self.assertTrue(ok_sync, sync_msg)
        self.assertEqual(eng._input_device_name, "Altavoces (Realtek Audio) [Loopback]")

        # Confirmar que scan_browser_sessions filtra solo navegadores y nunca llama SetMute
        fake_vol = mock.MagicMock()
        fake_vol.GetMute.return_value = 0
        fake_vol.GetMasterVolume.return_value = 0.85
        fake_ctl = mock.MagicMock()
        fake_ctl.QueryInterface.return_value = fake_vol
        fake_sess_chrome = SimpleNamespace(
            Process=SimpleNamespace(pid=4321, name=lambda: "chrome.exe"),
            State=1,
            _ctl=fake_ctl,
        )
        fake_sess_vlc = SimpleNamespace(
            Process=SimpleNamespace(pid=4322, name=lambda: "vlc.exe"),
            State=1,
            _ctl=fake_ctl,
        )
        with mock.patch.object(
            session_isolator,
            "_enumerate_sessions_all_endpoints",
            return_value=[("Altavoces (Realtek)", fake_sess_chrome), ("Altavoces (Realtek)", fake_sess_vlc)],
        ), mock.patch.object(session_isolator, "AudioUtilities", object()):
            scanned = session_isolator.scan_browser_sessions()
        self.assertEqual(len(scanned), 1)
        self.assertEqual(scanned[0]["browser_name"], "Google Chrome")
        fake_vol.SetMute.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
