#!/usr/bin/env python3
"""Pruebas unitarias de Fase 3 para OpenSpeaker EQ v2.0 (Interfaz Windows OLED Fluent Dark)."""

from __future__ import annotations

import ast
from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
DESKTOP_SRC = REPO_ROOT / "desktop-windows" / "src"

if str(DESKTOP_SRC) not in sys.path:
    sys.path.insert(0, str(DESKTOP_SRC))

from core.eq_calculator import ISO_BANDS_HZ, MAX_NOTCH_FILTERS  # noqa: E402
from ui import calibration_wizard, curve_canvas, main_window, mini_window, theme, tray_icon, widgets  # noqa: E402


class Phase3UITests(unittest.TestCase):
    def test_01_theme_preserves_small_bold_and_oled_tokens(self) -> None:
        self.assertIn("small_bold", theme.FONTS)
        self.assertEqual(theme.get_font("small_bold"), theme.FONTS["small_bold"])
        self.assertEqual(theme.get_font("nonexistent_font_xyz"), theme.FONTS["body"])
        self.assertEqual(theme.FONTS["nonexistent_small_bold"][2], "bold")

        self.assertEqual(theme.COLORS["bg_app"], "#090D16")
        self.assertEqual(theme.COLORS["accent_purple"], "#A855F7")
        self.assertTrue(theme.get_color("unknown_color_xyz").startswith("#"))
        self.assertEqual(theme.get_color("nonexistent_bg", fallback="bg_card"), theme.COLORS["bg_card"])

    def test_02_widget_button_kwargs_aliases_preserved(self) -> None:
        norm = widgets.normalize_button_kwargs(
            bg_color="#112233",
            fg_color="#DDEEFF",
            hover_color="#223344",
            active_color="#334455",
            border_color="#445566",
            corner_radius=14,
            padding=(18, 8),
            state="disabled",
        )
        self.assertEqual(norm["bg_normal"], "#112233")
        self.assertEqual(norm["fg_normal"], "#DDEEFF")
        self.assertEqual(norm["bg_hover"], "#223344")
        self.assertEqual(norm["bg_active"], "#334455")
        self.assertEqual(norm["border_color"], "#445566")
        self.assertEqual(norm["radius"], 14)
        self.assertEqual(norm["pad_x"], 18)
        self.assertGreaterEqual(norm["height"], 34)
        self.assertTrue(norm["disabled"])

    def test_03_curve_canvas_geometry_math_and_visibility_gating(self) -> None:
        geom = curve_canvas.build_plot_geometry(800, 300)
        for freq in (20.0, 62.0, 250.0, 1000.0, 4000.0, 16000.0, 20000.0):
            x = curve_canvas.freq_to_x(freq, geom)
            restored = curve_canvas.x_to_freq(x, geom)
            self.assertAlmostEqual(restored, freq, delta=max(0.5, freq * 0.002))

        for db in (-15.0, -6.0, 0.0, 4.5, 15.0):
            y = curve_canvas.db_to_y(db, geom)
            restored_db = curve_canvas.y_to_db(y, geom)
            self.assertAlmostEqual(restored_db, db, places=4)

        gains = [0.0] * len(ISO_BANDS_HZ)
        gains[3] = 3.5  # 250 Hz
        hx = curve_canvas.freq_to_x(250.0, geom)
        hy = curve_canvas.db_to_y(3.5, geom)
        hit = curve_canvas.nearest_iso_band_handle(hx + 3.0, hy - 2.0, ISO_BANDS_HZ, gains, geom)
        self.assertEqual(hit, 3)
        miss = curve_canvas.nearest_iso_band_handle(hx + 50.0, hy - 50.0, ISO_BANDS_HZ, gains, geom, max_dist_px=12.0)
        self.assertIsNone(miss)

        # Headless FrequencyCurveCanvas visibility gating preserves last state without crashing
        canvas = curve_canvas.FrequencyCurveCanvas(None)
        canvas.set_visible(False)
        self.assertFalse(canvas._visible)
        canvas.update_rta({"active": True, "freqs_hz": [100, 1000], "levels_db": [-20, -15], "peaks_db": [-10, -8]})
        self.assertIsNotNone(canvas._last_rta)
        canvas.set_visible(True)
        self.assertTrue(canvas._visible)

    def test_04_calibration_wizard_notch_builder_and_merge_limit(self) -> None:
        n1 = calibration_wizard.build_notch_filter_spec(250.4, -3.7, 6.2)
        self.assertEqual(n1["fc"], 250.4)
        self.assertEqual(n1["gain_db"], -3.5)
        self.assertEqual(n1["q"], 6.2)

        merged: list[dict[str, float]] = []
        for fc in (120.0, 250.0, 1200.0, 3400.0, 6200.0):
            merged = calibration_wizard.merge_notch_filters(merged, {"fc": fc, "gain_db": -4.0, "q": 6.0})
        self.assertEqual(len(merged), MAX_NOTCH_FILTERS)
        self.assertTrue(all(merged[i]["fc"] <= merged[i + 1]["fc"] for i in range(len(merged) - 1)))

        # Actualizar dentro del ±12 % reemplaza en vez de duplicar
        replaced = calibration_wizard.merge_notch_filters(
            [{"fc": 250.0, "gain_db": -3.0, "q": 5.0}],
            {"fc": 258.0, "gain_db": -5.5, "q": 8.0},
        )
        self.assertEqual(len(replaced), 1)
        self.assertEqual(replaced[0]["fc"], 258.0)
        self.assertEqual(replaced[0]["gain_db"], -5.5)

        hints = calibration_wizard.suggest_wizard_frequencies({"notchHintsHz": [220, 3200]})
        self.assertEqual(hints, [220.0, 3200.0])

    def test_05_mini_window_and_tray_status_formatting(self) -> None:
        line_dual = mini_window.format_mini_status_line(
            {"sample_rate": 48000, "dual_active": True, "dual_delay_ms": 42.5, "sleep_remaining_sec": 125.0},
            {"bypassed": False},
        )
        self.assertIn("EQ ON · 48kHz", line_dual)
        self.assertIn("DUAL A+B (42.5ms)", line_dual)
        self.assertIn("SUEÑO 02:05", line_dual)

        line_deg = mini_window.format_mini_status_line(
            {"sample_rate": 44100, "dual_degraded": True},
            {"bypassed": True},
        )
        self.assertIn("BYPASS", line_deg)
        self.assertIn("DUAL DEGRADADO", line_deg)

        tip = tray_icon.format_tray_tooltip(
            False,
            "music",
            "Bocina Principal",
            {"dual_active": True, "dual_degraded": False},
        )
        self.assertIn("EQ ON", tip)
        self.assertIn("DUAL A+B", tip)
        self.assertLessEqual(len(tip), 120)

        ctrl = tray_icon.TrayController(
            on_open_window=lambda: None,
            on_toggle_bypass=lambda: None,
            on_select_preset=lambda _p: None,
            on_exit_app=lambda: None,
            get_state=lambda: (False, "flat_target", "Test"),
            on_toggle_mini=lambda: None,
            on_toggle_dual=lambda: None,
        )
        self.assertIsNotNone(ctrl.on_toggle_mini)
        self.assertIsNotNone(ctrl.on_toggle_dual)

    def test_06_main_window_v2_hooks_and_no_silent_audio_or_polling_exceptions(self) -> None:
        mw_path = DESKTOP_SRC / "ui" / "main_window.py"
        mw_src = mw_path.read_text(encoding="utf-8")
        for expected in (
            '"OpenSpeaker EQ"',
            'get_font("small_bold")',
            "set_ui_visible",
            "DualSyncProfileStore",
            "DeviceProfileStore",
            "compute_loudness_matched_linear",
            "CalibrationWizardDialog",
            "OpenSpeakerMiniWindow",
            "SmoothScrollFrame",
        ):
            self.assertIn(expected, mw_src)

        tree = ast.parse(mw_src, filename=str(mw_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in ("_poll_audio_status", "_poll_device_hotplug", "_refresh_audio_devices"):
                for sub in ast.walk(node):
                    if isinstance(sub, ast.ExceptHandler):
                        self.assertFalse(
                            len(sub.body) == 1 and isinstance(sub.body[0], ast.Pass),
                            f"Fallo silencioso prohibido encontrado en {node.name}",
                        )

    def test_07_phase3_headphone_ui_and_browser_diagnostics_hooks(self) -> None:
        mw_path = DESKTOP_SRC / "ui" / "main_window.py"
        mw_src = mw_path.read_text(encoding="utf-8")
        for expected in (
            "HEADPHONE_PRESET_ORDER",
            "FIT_ORDER",
            "HEADPHONE_ARCHETYPE_FILTERS",
            "device_class_seg",
            "fit_seg",
            "crossfeed_toggle",
            "sibilance_toggle",
            "metric_delta_badge",
            "browser_diag_badge",
            "sync_capture_to_browser_endpoint",
            "open_windows_app_volume_settings",
            "is_likely_headphone_device",
        ):
            self.assertIn(expected, mw_src)

        line_delta = mini_window.format_mini_status_line(
            {"sample_rate": 48000, "eq_delta_db": 4.2, "eq_processing_verified": True},
            {"bypassed": False},
        )
        self.assertIn("Δ 4.2dB", line_delta)

        hp_tip = tray_icon.format_tray_tooltip(
            False,
            "harman_smooth",
            "Audífonos Over-Ear Cerrados",
        )
        self.assertIn("Harman Suave", hp_tip)

        hp_hints = calibration_wizard.suggest_wizard_frequencies(
            {"deviceClass": "headphone", "notchHintsHz": [250, 4200, 7600]}
        )
        self.assertEqual(hp_hints, [250.0, 4200.0, 7600.0])


if __name__ == "__main__":
    unittest.main()
