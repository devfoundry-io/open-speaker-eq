#!/usr/bin/env python3
"""Pruebas unitarias de Fase 1 para OpenSpeaker EQ v2.0 (Núcleo de Datos y DSP Matemático)."""

from __future__ import annotations

import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DESKTOP_SRC = REPO_ROOT / "desktop-windows" / "src"
SCRIPTS_DIR = REPO_ROOT / "scripts"

if str(DESKTOP_SRC) not in sys.path:
    sys.path.insert(0, str(DESKTOP_SRC))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from core.eq_calculator import (  # noqa: E402
    FIXED_BIQUAD_SLOT_COUNT,
    IDENTITY_BIQUAD,
    MONO_SUM_GAIN,
    build_biquad_chain,
    calculate_dsp_profile,
    compare_dsp_profiles,
    compute_channel_routing,
    compute_loudness_matched_linear,
    compute_loudness_matched_trims,
    downmix_stereo_to_mono_sample,
    estimate_perceived_loudness_db,
    evaluate_combined_response_db,
    normalize_notch_filters,
)
from core.speaker_repository import EMBEDDED_SPEAKERS, SpeakerRepository  # noqa: E402
import validate_speakers  # noqa: E402


class Phase1CoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.speakers_json = json.loads((REPO_ROOT / "data/speakers.json").read_text(encoding="utf-8"))
        cls.schema_json = json.loads((REPO_ROOT / "data/schema.json").read_text(encoding="utf-8"))

    def test_01_speakers_catalog_v2_and_sync(self) -> None:
        speakers = self.speakers_json["speakers"]
        self.assertEqual(len(speakers), 19)
        ids = {s["id"] for s in speakers}
        self.assertIn("compact-tv-soundbar", ids)
        self.assertIn("desktop-2-0-monitors", ids)
        self.assertIn("cylindrical-portable-360", ids)
        self.assertIn("kbroad-kts-2466", ids)
        for hp_id in (
            "hp-over-ear-closed-generic",
            "hp-on-ear-portable-generic",
            "hp-iem-wired-generic",
            "hp-chifi-hybrid-iem",
            "hp-tws-silicone-tips",
            "hp-tws-semi-in-ear",
            "hp-gaming-headset-generic",
            "hp-open-ear-bone-conduction",
            "hp-retro-mini-headband",
            "hp-usbc-dac-flat-earbud",
        ):
            self.assertIn(hp_id, ids)
        self.assertEqual(len(EMBEDDED_SPEAKERS), 19)
        self.assertEqual([s["id"] for s in EMBEDDED_SPEAKERS], [s["id"] for s in speakers])

        errors = validate_speakers.validate_speaker_database(self.speakers_json, self.schema_json)
        self.assertEqual(errors, [])
        sync_errors = validate_speakers.check_sync_copies(
            REPO_ROOT, REPO_ROOT / "data/speakers.json", self.speakers_json
        )
        self.assertEqual(sync_errors, [])

    def test_02_mono_downmix_minus_3db_no_saturation(self) -> None:
        self.assertAlmostEqual(MONO_SUM_GAIN, 1.0 / math.sqrt(2.0), places=7)
        # Señal correlada a escala completa (1.0, 1.0) -> 1.4142 * 0.7071 = 1.0 sin saturar
        mono_full = downmix_stereo_to_mono_sample(1.0, 1.0) * MONO_SUM_GAIN
        self.assertLessEqual(abs(mono_full), 1.0 + 1e-6)
        self.assertAlmostEqual(downmix_stereo_to_mono_sample(0.5, 0.5), 0.70710678, places=6)

    def test_03_boundary_gain_placements_and_safe_preamp(self) -> None:
        compact = self.speakers_json["speakers"][0]
        free_dsp = calculate_dsp_profile(compact, placement_mode="free")
        wall_dsp = calculate_dsp_profile(compact, placement_mode="wall")
        corner_dsp = calculate_dsp_profile(compact, placement_mode="corner")
        outdoor_dsp = calculate_dsp_profile(compact, placement_mode="outdoor")

        self.assertEqual(free_dsp["placement"]["id"], "free")
        self.assertEqual(wall_dsp["placement"]["gain_db"], -2.5)
        self.assertEqual(corner_dsp["placement"]["gain_db"], -4.5)
        self.assertEqual(outdoor_dsp["placement"]["gain_db"], 2.0)

        # Pared y Esquina deben atenuar por debajo de 180 Hz
        resp_free = evaluate_combined_response_db([100.0, 1000.0], free_dsp)
        resp_wall = evaluate_combined_response_db([100.0, 1000.0], wall_dsp)
        resp_corner = evaluate_combined_response_db([100.0, 1000.0], corner_dsp)
        self.assertLess(resp_wall[0], resp_free[0])
        self.assertLess(resp_corner[0], resp_wall[0])

        # Exterior agrega +2.0 dB seguro sobre fMin y reduce aún más la pre-ganancia para evitar clipping
        self.assertLessEqual(outdoor_dsp["pre_gain_db"], free_dsp["pre_gain_db"] - 1.5)
        chain_out = build_biquad_chain(outdoor_dsp, fs=48000.0)
        self.assertEqual(len(chain_out["biquads"]), FIXED_BIQUAD_SLOT_COUNT)
        self.assertNotEqual(chain_out["biquads"][18], IDENTITY_BIQUAD)

    def test_04_loudness_matched_abc_comparator_never_clips(self) -> None:
        echo = next(s for s in self.speakers_json["speakers"] if s["id"] == "amazon-echo-show-5-2021")
        trolley = next(s for s in self.speakers_json["speakers"] if s["id"] == "cat-party-trolley")
        dsp_a = calculate_dsp_profile(echo, preset_id="bass_safe", bass_boost_pct=70)
        dsp_b = calculate_dsp_profile(trolley, preset_id="music")

        l_a = estimate_perceived_loudness_db(dsp_a)
        l_b = estimate_perceived_loudness_db(dsp_b)
        self.assertTrue(math.isfinite(l_a) and math.isfinite(l_b))

        trims = compute_loudness_matched_trims({"A": {"dsp": dsp_a}, "B": {"dsp": dsp_b}, "bypass": None})
        linear = compute_loudness_matched_linear({"A": {"dsp": dsp_a}, "B": {"dsp": dsp_b}, "bypass": None})
        self.assertEqual(set(trims.keys()), {"A", "B", "bypass"})
        for k, val in trims.items():
            self.assertLessEqual(val, 0.0, f"Trim for {k} must be <= 0 dB to guarantee zero clipping")
            self.assertLessEqual(linear[k], 1.0)
        # Bypass es 0 dB sin pre-gain negativo, por lo que debe atenuarse para igualar volumen con perfiles DSP
        self.assertLess(trims["bypass"], 0.0)

        cmp_res = compare_dsp_profiles(echo, dsp_a, trolley)
        self.assertIsNotNone(cmp_res)
        self.assertIn("loudness_matched_trims_db", cmp_res)

    def test_05_balance_swap_and_polarity_routing(self) -> None:
        r_left = compute_channel_routing(mono_mode=True, balance_lr=-0.6, swap_lr=True, invert_left=True, invert_right=False)
        self.assertTrue(r_left["mono_mode"])
        self.assertTrue(r_left["swap_lr"])
        self.assertEqual(r_left["left_gain"], 1.0)
        self.assertAlmostEqual(r_left["right_gain"], 0.4, places=3)
        self.assertEqual(r_left["polarity_left"], -1.0)
        self.assertEqual(r_left["polarity_right"], 1.0)

        r_both = compute_channel_routing(invert_polarity=True)
        self.assertEqual(r_both["polarity_left"], -1.0)
        self.assertEqual(r_both["polarity_right"], -1.0)

    def test_06_notch_filters_and_nyquist_safety_across_sample_rates(self) -> None:
        compact = self.speakers_json["speakers"][0]
        notches = normalize_notch_filters(
            [{"fc": 250.0, "gain_db": -4.0, "q": 6.0}, {"fc": 2400.0, "gain_db": -3.5, "q": 5.0}],
            f_max=14000.0,
        )
        self.assertEqual(len(notches), 2)
        dsp_notch = calculate_dsp_profile(compact, notch_filters=notches)
        for fs in (44100.0, 48000.0, 96000.0, 192000.0):
            chain = build_biquad_chain(dsp_notch, fs=fs)
            self.assertEqual(len(chain["biquads"]), FIXED_BIQUAD_SLOT_COUNT)
            for coeffs in chain["biquads"]:
                self.assertTrue(all(math.isfinite(x) for x in coeffs))

        resp_no_notch = evaluate_combined_response_db([250.0], calculate_dsp_profile(compact))
        resp_with_notch = evaluate_combined_response_db([250.0], dsp_notch)
        self.assertAlmostEqual(resp_with_notch[0] - resp_no_notch[0], -4.0, delta=0.4)

    def test_07_repository_sanitizes_v2_settings(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            repo = SpeakerRepository(app_dir=Path(tmpdir), speakers_path=REPO_ROOT / "data/speakers.json")
            self.assertEqual(len(repo.get_all_speakers()), 19)
            self.assertEqual(len(repo.get_speakers_by_class("speaker")), 9)
            self.assertEqual(len(repo.get_speakers_by_class("headphone")), 10)
            raw_dirty = {
                "active_device_class": "headphone",
                "placement_mode": "invalid_zone",
                "fit_mode": "invalid_fit",
                "crossfeed_strength": 5.0,
                "sibilance_guard_hz": 99999.0,
                "balance_lr": 99.0,
                "dual_output": {"delay_ms": 999.0, "spatial_mode": "stereo_pair_lr", "trim_b_db": -50.0},
                "notch_filters": [{"fc": 250, "gain_db": -4.0, "q": 6.0}],
            }
            clean = repo._sanitize_settings(raw_dirty)
            self.assertEqual(clean["active_device_class"], "headphone")
            self.assertEqual(clean["placement_mode"], "free")
            self.assertEqual(clean["fit_mode"], "sealed")
            self.assertEqual(clean["crossfeed_strength"], 0.45)
            self.assertEqual(clean["sibilance_guard_hz"], 10000.0)
            self.assertEqual(clean["balance_lr"], 1.0)
            self.assertEqual(clean["dual_output"]["delay_ms"], 400.0)
            self.assertEqual(clean["dual_output"]["spatial_mode"], "stereo_pair_lr")
            self.assertEqual(clean["dual_output"]["trim_b_db"], -12.0)
            self.assertEqual(len(clean["notch_filters"]), 1)

    def test_08_all_10_generic_headphone_archetypes_dsp_and_safety(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            repo = SpeakerRepository(app_dir=Path(tmpdir), speakers_path=REPO_ROOT / "data/speakers.json")
            headphones = repo.get_speakers_by_class("headphone")
            self.assertEqual(len(headphones), 10)
            for hp in headphones:
                self.assertEqual(hp["deviceClass"], "headphone")
                self.assertIsNone(hp.get("claimed_pmpo_label"))
                dsp = calculate_dsp_profile(
                    hp,
                    preset_id="harman_smooth",
                    fit_mode=hp.get("recommendedFit", "sealed"),
                )
                self.assertEqual(dsp["device_class"], "headphone")
                self.assertLessEqual(dsp["pre_gain_db"], 0.0)
                self.assertLessEqual(dsp["limiter"]["threshold_db"], -1.5)
                chain = build_biquad_chain(dsp, fs=48000.0)
                self.assertEqual(len(chain["biquads"]), FIXED_BIQUAD_SLOT_COUNT)
                for coeffs in chain["biquads"]:
                    self.assertTrue(all(math.isfinite(x) for x in coeffs))

    def test_09_kbroad_kts_2466_profile_dsp_and_preset_bundle(self) -> None:
        kbroad = next(s for s in self.speakers_json["speakers"] if s["id"] == "kbroad-kts-2466")
        self.assertEqual(kbroad["deviceClass"], "speaker")
        self.assertEqual(kbroad["confidence_level"], "estimado")
        self.assertEqual(kbroad["specs"]["power_rms_watts"], 15)
        self.assertIsNone(kbroad.get("claimed_pmpo_label"))
        self.assertEqual(kbroad["recommendedPlacement"], "wall")
        self.assertTrue(kbroad["monoRecommended"])
        self.assertEqual(kbroad["notchHintsHz"], [185, 950])
        self.assertEqual(
            kbroad["base_eq_gains"],
            [-4.5, 1.5, 2.5, -3.0, -1.0, -1.5, 1.5, 2.5, 1.5, 3.5],
        )

        dsp = calculate_dsp_profile(kbroad, preset_id="flat_target", placement_mode="wall")
        self.assertEqual(dsp["hpf_hz"], 60)
        self.assertLessEqual(dsp["pre_gain_db"], -3.5)
        self.assertAlmostEqual(dsp["pre_gain_db"], -4.12, places=2)
        self.assertEqual(dsp["final_gains"], [-4.5, 1.5, 2.5, -3.0, -1.0, -1.5, 1.5, 2.5, 1.5, 3.5])
        self.assertLessEqual(dsp["limiter"]["threshold_db"], -1.5)
        chain = build_biquad_chain(dsp, fs=48000.0)
        self.assertEqual(len(chain["biquads"]), FIXED_BIQUAD_SLOT_COUNT)
        for coeffs in chain["biquads"]:
            self.assertTrue(all(math.isfinite(x) for x in coeffs))

        preset_path = REPO_ROOT / "presets" / "kbroad-kts-2466.json"
        self.assertTrue(preset_path.is_file())
        preset_raw = preset_path.read_text(encoding="utf-8")
        self.assertNotIn("pmpo", preset_raw.lower())
        preset_json = json.loads(preset_raw)
        self.assertEqual(preset_json["id"], "kbroad-kts-2466")
        self.assertEqual(len(preset_json["submodes"]), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
