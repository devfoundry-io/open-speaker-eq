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

from audio import device_manager, dsp_engine, dual_sync, session_isolator  # noqa: E402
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
            return_value=[("Altavoces (Realtek)", fake_sess_chrome)],
        ), mock.patch.object(session_isolator, "AudioUtilities", object()):
            scanned = session_isolator.scan_browser_sessions()
        self.assertEqual(len(scanned), 1)
        self.assertEqual(scanned[0]["browser_name"], "Google Chrome")
        fake_vol.SetMute.assert_not_called()

    def test_07_headphone_virtual_cable_priority_and_physical_bridge_warning(self) -> None:
        inputs_with_vc = [
            device_manager.AudioDeviceInfo(
                index=13,
                name="Altavoces (Realtek High Definition Audio) [Loopback]",
                max_input_channels=2,
                max_output_channels=0,
                default_sample_rate=48000,
                host_api_name="Windows WASAPI",
                is_wasapi=True,
                is_loopback=True,
                is_default_output=False,
                is_default_input=False,
            ),
            device_manager.AudioDeviceInfo(
                index=15,
                name="CABLE Input (VB-Audio Virtual Cable) [Loopback]",
                max_input_channels=2,
                max_output_channels=0,
                default_sample_rate=48000,
                host_api_name="Windows WASAPI",
                is_wasapi=True,
                is_loopback=True,
                is_default_output=False,
                is_default_input=False,
            ),
            device_manager.AudioDeviceInfo(
                index=16,
                name="VoiceMeeter Input (VB-Audio VoiceMeeter VAIO) [Loopback]",
                max_input_channels=2,
                max_output_channels=0,
                default_sample_rate=48000,
                host_api_name="Windows WASAPI",
                is_wasapi=True,
                is_loopback=True,
                is_default_output=False,
                is_default_input=False,
            ),
        ]
        hp_out = device_manager.AudioDeviceInfo(
            index=11,
            name="Auriculares (PBH-360BK)",
            max_input_channels=0,
            max_output_channels=2,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=False,
            is_default_output=True,
            is_default_input=False,
        )
        with mock.patch.object(device_manager, "list_input_devices", return_value=inputs_with_vc):
            chosen = device_manager.resolve_capture_device(
                preferred_name="Altavoces (Realtek High Definition Audio) [Loopback]",
                preferred_output=hp_out,
                avoid_collision=True,
                prefer_virtual_cable=True,
            )
        self.assertIsNotNone(chosen)
        self.assertEqual(chosen.name, "CABLE Input (VB-Audio Virtual Cable) [Loopback]")

        # Sin VB-Cable instalado y usando Altavoces Realtek como puente hacia audífonos -> advertencia física
        inputs_no_vc = [inputs_with_vc[0]]
        outputs_no_vc = [
            hp_out,
            device_manager.AudioDeviceInfo(
                index=12,
                name="Altavoces (Realtek High Definition Audio)",
                max_input_channels=0,
                max_output_channels=2,
                default_sample_rate=48000,
                host_api_name="Windows WASAPI",
                is_wasapi=True,
                is_loopback=False,
                is_default_output=False,
                is_default_input=False,
            ),
        ]
        bridge_warn = device_manager.assess_headphone_bridge_routing(
            "Altavoces (Realtek High Definition Audio) [Loopback]",
            "Auriculares (PBH-360BK)",
            device_class="headphone",
            inputs=inputs_no_vc,
            outputs=outputs_no_vc,
        )
        self.assertTrue(bridge_warn["uses_physical_bridge"])
        self.assertFalse(bridge_warn["has_virtual_cable"])
        self.assertIn("NO silencies", bridge_warn["warning_text"])
        self.assertIn("VB-Cable", bridge_warn["warning_text"])

        # En modo bocina o con VB-Cable presente no debe mostrar la advertencia de puente físico
        speaker_mode = device_manager.assess_headphone_bridge_routing(
            "Altavoces (Realtek High Definition Audio) [Loopback]",
            "Auriculares (PBH-360BK)",
            device_class="speaker",
            inputs=inputs_no_vc,
            outputs=outputs_no_vc,
        )
        self.assertFalse(speaker_mode["uses_physical_bridge"])

        with_vc = device_manager.assess_headphone_bridge_routing(
            "CABLE Input (VB-Audio Virtual Cable) [Loopback]",
            "Auriculares (PBH-360BK)",
            device_class="headphone",
            inputs=inputs_with_vc,
            outputs=outputs_no_vc,
        )
        self.assertFalse(with_vc["uses_physical_bridge"])

        # Nombres recomendados para el Mezclador de Windows
        self.assertEqual(
            device_manager.get_mixer_target_name("CABLE Output (VB-Audio Virtual Cable)"),
            "CABLE Input (VB-Audio Virtual Cable)",
        )
        self.assertEqual(
            device_manager.get_mixer_target_name("Altavoces (Realtek High Definition Audio) [Loopback]"),
            "Altavoces (Realtek High Definition Audio)",
        )

    def test_08_live_silent_input_detector_and_opera_gx_bypass_diagnosis(self) -> None:
        eng = dsp_engine.NativeDspEngine(block_frames=512)
        now = dsp_engine.time.monotonic()
        with eng._telemetry_lock:
            eng._state = "ready"
            eng._stream_started_ts = now - 3.2
            eng._last_input_cb_ts = now - 0.05
            eng._in_rms_db = -84.5
            eng._out_rms_db = -84.5
            eng._rms_db = -60.0
            eng._last_in_audio_ts = 0.0
            eng._first_silent_in_ts = now - 3.2
            eng._active_capture_label = "Altavoces (Realtek High Definition Audio) [Loopback]"
            eng._active_output_label = "Auriculares (PBH-360BK)"

        tel_silent = eng.get_telemetry()
        self.assertAlmostEqual(tel_silent["input_rms_db"], -84.5, places=1)
        self.assertFalse(tel_silent["input_signal_active"])
        self.assertFalse(tel_silent["origin_has_signal"])
        self.assertGreaterEqual(tel_silent["silent_input_seconds"], 2.0)

        # Cuando entra señal real (> -60 dBFS), cambia inmediatamente a flujo activo sin alerta de silencio
        with eng._telemetry_lock:
            eng._in_rms_db = -18.2
            eng._out_rms_db = -17.8
            eng._rms_db = -17.8
            eng._last_rms_linear = 0.13
            eng._last_in_audio_ts = dsp_engine.time.monotonic()
            eng._last_audio_ts = eng._last_in_audio_ts
            eng._first_silent_in_ts = 0.0

        tel_active = eng.get_telemetry()
        self.assertAlmostEqual(tel_active["input_rms_db"], -18.2, places=1)
        self.assertTrue(tel_active["input_signal_active"])
        self.assertTrue(tel_active["origin_has_signal"])
        self.assertEqual(tel_active["silent_input_seconds"], 0.0)

        # Verificar también el diagnóstico exacto cuando Opera GX suena directo en Salida A
        diag = session_isolator.diagnose_browser_routing(
            "Altavoces (Realtek High Definition Audio) [Loopback]",
            "Auriculares (PBH-360BK)",
            sessions=[
                {
                    "process_name": "opera_gx.exe",
                    "browser_name": "Opera GX",
                    "pid": 7777,
                    "endpoint_name": "Auriculares (PBH-360BK)",
                    "is_active": True,
                }
            ],
            available_inputs=[],
            available_outputs=[],
        )
        self.assertEqual(diag["status"], "bypassing_eq_direct_output")
        self.assertEqual(diag["offending_browsers"][0]["browser_name"], "Opera GX")

    def test_09_aux_test_processor_live_eq_and_bypass_sync(self) -> None:
        eng = dsp_engine.NativeDspEngine(block_frames=512)
        hp = _mock_headphone_profile()
        offsets = [0.0] * 10
        offsets[1] = -12.0  # -12 dB @ 62 Hz
        dsp_cut = calculate_dsp_profile(hp, preset_id="flat_target", user_offsets_db=offsets)
        eng.update_dsp_settings(dsp_cut, bypassed=False)
        eng.set_loudness_trim_linear(0.85)

        aux_proc = dsp_engine.BiquadBlockProcessor(sample_rate_hz=48000.0, max_block_frames=4096)
        sig1 = eng._sync_aux_processor(aux_proc, 48000.0)
        self.assertEqual(sig1, eng._current_dsp_signature())
        self.assertAlmostEqual(aux_proc._snapshot.loudness_trim_linear, 0.85, places=3)

        # Procesar tono 62 Hz por BiquadBlockProcessor.process() en tiempo real
        tone = _sine_stereo_list(62.0, 2048, 48000.0, 0.4, 0.4)
        if dsp_engine.np is not None:
            in_blk = dsp_engine.np.array(tone, dtype=dsp_engine.np.float32)
            out_blk = aux_proc.process(in_blk)
            tail = out_blk[1024:]
            out_rms = float(dsp_engine.np.sqrt(dsp_engine.np.mean(tail * tail)))
        else:
            out_blk = aux_proc.process(tone)
            tail = out_blk[1024:]
            out_rms = math.sqrt(sum(l * l + r * r for l, r in tail) / (2.0 * len(tail)))
        in_rms = 0.4 / math.sqrt(2.0)
        drop_db = 20.0 * math.log10(in_rms / max(1e-8, out_rms))
        self.assertGreaterEqual(drop_db, 8.0)

        # Telemetría en vivo durante Prueba de Ruido Rosa / Tono debe reflejar active_test_proc
        with eng._telemetry_lock:
            eng._active_test_proc = aux_proc
            eng._last_rms_linear = out_rms
            eng._last_audio_ts = dsp_engine.time.monotonic()
        tel_live = eng.get_telemetry()
        self.assertTrue(tel_live["eq_processing_verified"])
        self.assertGreater(tel_live["eq_delta_db"], 4.0)

        # Simular clic en Bypass A/B en vivo durante la prueba
        eng.update_dsp_settings(dsp_cut, bypassed=True)
        self.assertNotEqual(eng._current_dsp_signature(), sig1)
        sig2 = eng._sync_aux_processor(aux_proc, 48000.0)
        self.assertEqual(sig2, eng._current_dsp_signature())

        if dsp_engine.np is not None:
            out_byp = aux_proc.process(dsp_engine.np.array(tone, dtype=dsp_engine.np.float32))
            byp_rms = float(dsp_engine.np.sqrt(dsp_engine.np.mean(out_byp[1024:] ** 2)))
        else:
            out_byp = aux_proc.process(tone)
            byp_rms = math.sqrt(sum(l * l + r * r for l, r in out_byp[1024:]) / (2.0 * len(out_byp[1024:])))
        self.assertAlmostEqual(byp_rms, in_rms * 0.85, delta=0.02)
        self.assertFalse(eng.get_telemetry()["eq_processing_verified"])

    def test_10_ui_live_flow_badges_and_silent_origin_alerts_wired(self) -> None:
        mw_src = (DESKTOP_SRC / "ui" / "main_window.py").read_text(encoding="utf-8")
        for expected in (
            "ECUALIZANDO AUDIO EN VIVO",
            "ACTIVO (SIN SEÑAL EN ORIGEN)",
            "routing_alert_card",
            "hp_bridge_note_card",
            "flow_status_badge",
            "_ensure_headphone_capture_priority",
            "_update_headphone_bridge_warning",
            "Instalar VB-Cable gratis",
        ):
            self.assertIn(expected, mw_src)

    def test_11_wasapi_taxonomy_physical_only_selection_and_mode_switch(self) -> None:
        realtek_out = device_manager.AudioDeviceInfo(
            index=10,
            name="Altavoces (Realtek High Definition Audio)",
            max_input_channels=0,
            max_output_channels=2,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=False,
            is_default_output=True,
            is_default_input=False,
        )
        pbh_hp = device_manager.AudioDeviceInfo(
            index=11,
            name="Auriculares (PBH-360BK)",
            max_input_channels=0,
            max_output_channels=2,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=False,
            is_default_output=False,
            is_default_input=False,
        )
        vm_in_render = device_manager.AudioDeviceInfo(
            index=45,
            name="Voicemeeter Input (VB-Audio Voicemeeter VAIO)",
            max_input_channels=0,
            max_output_channels=2,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=False,
            is_default_output=False,
            is_default_input=False,
        )
        vm_vaio3_render = device_manager.AudioDeviceInfo(
            index=44,
            name="Voicemeeter VAIO3 Input (VB-Audio Voicemeeter VAIO)",
            max_input_channels=0,
            max_output_channels=2,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=False,
            is_default_output=False,
            is_default_input=False,
        )
        realtek_lb = device_manager.AudioDeviceInfo(
            index=13,
            name="Altavoces (Realtek High Definition Audio) [Loopback]",
            max_input_channels=2,
            max_output_channels=0,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=True,
            is_default_output=False,
            is_default_input=False,
        )
        vm_in_lb = device_manager.AudioDeviceInfo(
            index=46,
            name="Voicemeeter Input (VB-Audio Voicemeeter VAIO) [Loopback]",
            max_input_channels=2,
            max_output_channels=0,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=True,
            is_default_output=False,
            is_default_input=False,
        )
        vm_out_a1_bus = device_manager.AudioDeviceInfo(
            index=52,
            name="Voicemeeter Out A1 (VB-Audio Voicemeeter VAIO)",
            max_input_channels=2,
            max_output_channels=0,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=False,
            is_default_output=False,
            is_default_input=False,
        )

        outs = [realtek_out, pbh_hp, vm_in_render, vm_vaio3_render]
        ins = [realtek_lb, vm_in_lb, vm_out_a1_bus]
        tax = device_manager.classify_wasapi_devices(outputs=outs, inputs=ins)

        self.assertEqual([d.index for d in tax["physical_outputs"]], [10, 11])
        self.assertEqual([d.index for d in tax["virtual_loopbacks"]], [46])
        self.assertEqual([d.index for d in tax["physical_loopbacks"]], [13])
        self.assertEqual([d.index for d in tax["virtual_inputs"]], [52])
        self.assertTrue(vm_in_render.label.startswith("[Virtual - No recomendado como salida]"))
        self.assertTrue(vm_vaio3_render.label.startswith("[Virtual - No recomendado como salida]"))

        hp_out = device_manager.select_physical_output_for_mode(
            "headphone", outputs=outs, preferred_name=realtek_out.name
        )
        self.assertIsNotNone(hp_out)
        self.assertEqual(hp_out.index, 11)

        spk_out = device_manager.select_physical_output_for_mode(
            "speaker", outputs=outs, preferred_name=pbh_hp.name
        )
        self.assertIsNotNone(spk_out)
        self.assertEqual(spk_out.index, 10)

        with mock.patch.object(device_manager, "list_output_devices", return_value=[vm_in_render, vm_vaio3_render, realtek_out, pbh_hp]):
            auto_out = device_manager.resolve_output_device("", device_class="speaker", physical_only=True)
            self.assertIsNotNone(auto_out)
            self.assertEqual(auto_out.index, 10)
            self.assertIsNone(
                device_manager.resolve_secondary_output_device(
                    vm_in_render.name, primary_device=realtek_out, physical_only=True
                )
            )
            sec_out = device_manager.resolve_secondary_output_device(
                pbh_hp.name, primary_device=realtek_out, physical_only=True
            )
            self.assertIsNotNone(sec_out)
            self.assertEqual(sec_out.index, 11)

    def test_12_anticollision_virtual_loopback_priority_and_manual_bus(self) -> None:
        realtek_out = device_manager.AudioDeviceInfo(
            index=10,
            name="Altavoces (Realtek High Definition Audio)",
            max_input_channels=0,
            max_output_channels=2,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=False,
            is_default_output=True,
            is_default_input=False,
        )
        pbh_hp = device_manager.AudioDeviceInfo(
            index=11,
            name="Auriculares (PBH-360BK)",
            max_input_channels=0,
            max_output_channels=2,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=False,
            is_default_output=False,
            is_default_input=False,
        )
        realtek_lb = device_manager.AudioDeviceInfo(
            index=13,
            name="Altavoces (Realtek High Definition Audio) [Loopback]",
            max_input_channels=2,
            max_output_channels=0,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=True,
            is_default_output=False,
            is_default_input=False,
        )
        pbh_lb = device_manager.AudioDeviceInfo(
            index=14,
            name="Auriculares (PBH-360BK) [Loopback]",
            max_input_channels=2,
            max_output_channels=0,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=True,
            is_default_output=False,
            is_default_input=False,
        )
        vm_out_a1 = device_manager.AudioDeviceInfo(
            index=52,
            name="Voicemeeter Out A1 (VB-Audio Voicemeeter VAIO)",
            max_input_channels=2,
            max_output_channels=0,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=False,
            is_default_output=False,
            is_default_input=False,
        )
        vm_in_lb = device_manager.AudioDeviceInfo(
            index=46,
            name="Voicemeeter Input (VB-Audio Voicemeeter VAIO) [Loopback]",
            max_input_channels=2,
            max_output_channels=0,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=True,
            is_default_output=False,
            is_default_input=False,
        )
        cable_in_lb = device_manager.AudioDeviceInfo(
            index=60,
            name="CABLE Input (VB-Audio Virtual Cable) [Loopback]",
            max_input_channels=2,
            max_output_channels=0,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=True,
            is_default_output=False,
            is_default_input=False,
        )

        # Caso A: Cable + Voicemeeter disponibles -> colisión con Realtek debe elegir CABLE Input [Loopback]
        inputs_full = [vm_out_a1, realtek_lb, pbh_lb, vm_in_lb, cable_in_lb]
        with mock.patch.object(device_manager, "list_input_devices", return_value=inputs_full):
            resolved = device_manager.resolve_capture_device(
                realtek_lb.name,
                preferred_output=realtek_out,
                avoid_collision=True,
            )
            self.assertIsNotNone(resolved)
            self.assertEqual(resolved.index, 60)
            self.assertTrue(resolved.is_loopback)

            # Selección manual explícita de bus loopback=False (Voicemeeter Out A1) SÍ se respeta
            manual = device_manager.resolve_capture_device(
                vm_out_a1.name,
                preferred_output=realtek_out,
                avoid_collision=True,
            )
            self.assertIsNotNone(manual)
            self.assertEqual(manual.index, 52)
            self.assertFalse(manual.is_loopback)

        # Caso B: Solo Voicemeeter Out A1 (loopback=False) + Voicemeeter Input [Loopback] -> elige loopback=True (46), jamás 52
        with mock.patch.object(device_manager, "list_input_devices", return_value=[vm_out_a1, realtek_lb, vm_in_lb]):
            resolved_vm = device_manager.resolve_capture_device(
                realtek_lb.name,
                preferred_output=realtek_out,
                avoid_collision=True,
            )
            self.assertIsNotNone(resolved_vm)
            self.assertEqual(resolved_vm.index, 46)
            self.assertTrue(resolved_vm.is_loopback)

        # Caso C: Sin virtual_loopbacks -> fallback a physical_loopback libre (PBH-360BK [Loopback])
        with mock.patch.object(device_manager, "list_input_devices", return_value=[vm_out_a1, realtek_lb, pbh_lb]):
            resolved_phys = device_manager.resolve_capture_device(
                realtek_lb.name,
                preferred_output=realtek_out,
                avoid_collision=True,
            )
            self.assertIsNotNone(resolved_phys)
            self.assertEqual(resolved_phys.index, 14)
            self.assertTrue(resolved_phys.is_loopback)
            # Evitar regresión: Voicemeeter Out A1 nunca gana como fallback automático
            self.assertNotEqual(resolved_phys.index, 52)
            self.assertIs(pbh_hp.is_physical_output if hasattr(pbh_hp, "is_physical_output") else True, True)

    def test_13_dual_routing_three_cases_and_ui_engine_callbacks(self) -> None:
        realtek_out = device_manager.AudioDeviceInfo(
            index=10,
            name="Altavoces (Realtek High Definition Audio)",
            max_input_channels=0,
            max_output_channels=2,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=False,
            is_default_output=True,
            is_default_input=False,
        )
        pbh_hp = device_manager.AudioDeviceInfo(
            index=11,
            name="Auriculares (PBH-360BK)",
            max_input_channels=0,
            max_output_channels=2,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=False,
            is_default_output=False,
            is_default_input=False,
        )
        realtek_lb = device_manager.AudioDeviceInfo(
            index=13,
            name="Altavoces (Realtek High Definition Audio) [Loopback]",
            max_input_channels=2,
            max_output_channels=0,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=True,
            is_default_output=False,
            is_default_input=False,
        )
        vm_in_lb = device_manager.AudioDeviceInfo(
            index=46,
            name="Voicemeeter Input (VB-Audio Voicemeeter VAIO) [Loopback]",
            max_input_channels=2,
            max_output_channels=0,
            default_sample_rate=48000,
            host_api_name="Windows WASAPI",
            is_wasapi=True,
            is_loopback=True,
            is_default_output=False,
            is_default_input=False,
        )

        # Caso 1: Salida B vacía
        res1 = dual_sync.resolve_dual_output_routing(
            realtek_lb, realtek_out, None, dual_enabled=True, available_inputs=[realtek_lb, vm_in_lb]
        )
        self.assertFalse(res1.dual_active)
        self.assertEqual(res1.case, "empty_secondary")
        self.assertIn("Selecciona una segunda salida física en 'Bocina B'", res1.message)

        # Caso 2: Bocina A == Bocina B
        res2 = dual_sync.resolve_dual_output_routing(
            vm_in_lb, realtek_out, realtek_out, dual_enabled=True, available_inputs=[realtek_lb, vm_in_lb]
        )
        self.assertFalse(res2.dual_active)
        self.assertEqual(res2.case, "same_a_b")
        self.assertIn("Salida Dual omitida: 'Bocina A' y 'Bocina B' son el mismo dispositivo", res2.message)

        # Caso 3: Origen coincide con A -> reasigna automáticamente Origen a virtual_loopback (loopback=True)
        res3 = dual_sync.resolve_dual_output_routing(
            realtek_lb, realtek_out, pbh_hp, dual_enabled=True, available_inputs=[realtek_lb, vm_in_lb]
        )
        self.assertTrue(res3.dual_active)
        self.assertTrue(res3.origin_reassigned)
        self.assertEqual(res3.case, "origin_reassigned")
        self.assertIsNotNone(res3.input_device)
        self.assertEqual(res3.input_device.index, 46)
        self.assertTrue(res3.input_device.is_loopback)

        # Callback on_routing_resolved en NativeDspEngine
        captured: list[tuple] = []
        eng = dsp_engine.NativeDspEngine(
            on_routing_resolved=lambda orig, oa, ob, warn: captured.append((orig, oa, ob, warn))
        )
        eng._notify_routing_resolved(vm_in_lb, realtek_out, pbh_hp, res3.warning_msg)
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0][0].index, 46)
        self.assertEqual(captured[0][1].index, 10)
        self.assertEqual(captured[0][2].index, 11)
        self.assertIn("reasignado automáticamente", captured[0][3])

        # Cableado obligatorio en UI main_window.py
        mw_src = (DESKTOP_SRC / "ui" / "main_window.py").read_text(encoding="utf-8")
        for expected in (
            "on_routing_resolved=self._on_engine_routing_resolved",
            "def _on_engine_routing_resolved(",
            "is_physical_output_device",
            "is_virtual_loopback_device",
            "select_physical_output_for_mode",
            "resolve_dual_output_routing",
        ):
            self.assertIn(expected, mw_src)


if __name__ == "__main__":
    unittest.main(verbosity=2)


