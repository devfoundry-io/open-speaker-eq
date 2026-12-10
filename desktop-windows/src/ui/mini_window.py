"""
Mini-Ventana Flotante Siempre Encima (420x186) para OpenSpeaker EQ Desktop v2.0.

Permite controlar Presets, Memorias A/B/Original igualadas en volumen, Bypass,
medidor RMS en vivo y acceso directo a la consola principal sin ocupar espacio en pantalla.
"""

from __future__ import annotations

from typing import Any, Callable

try:
    import tkinter as tk

    TK_AVAILABLE = True
except ImportError:  # pragma: no cover
    TK_AVAILABLE = False
    tk = None  # type: ignore[assignment]

from core.eq_calculator import (
    ALL_PRESETS,
    HEADPHONE_PRESET_ORDER,
    PRESET_ORDER,
    get_preset_definition,
)
from ui.theme import COLORS, FONTS, apply_windows11_dwm_attributes, get_font
from ui.widgets import RoundedButton, RoundedLevelMeter, RoundedPillBadge, SegmentedControl


def format_mini_status_line(
    telemetry: dict[str, Any] | None,
    settings: dict[str, Any] | None,
) -> str:
    """Construye una línea compacta de estado DSP + Delta + Dual + Sleep Timer."""
    tel = telemetry or {}
    cfg = settings or {}
    bypassed = bool(cfg.get("bypassed", False) or tel.get("state") == "bypass")
    sr = int(tel.get("sample_rate") or 48000)
    sr_khz = sr / 1000.0
    sr_txt = f"{int(sr_khz)}kHz" if sr_khz.is_integer() else f"{sr_khz:.1f}kHz"

    parts = ["BYPASS" if bypassed else f"EQ ON · {sr_txt}"]

    if not bypassed:
        eq_delta_db = float(tel.get("eq_delta_db") or 0.0)
        if eq_delta_db >= 0.05 and tel.get("eq_processing_verified", True):
            parts.append(f"Δ {eq_delta_db:.1f}dB")

    if tel.get("dual_degraded"):
        parts.append("DUAL DEGRADADO")
    elif tel.get("dual_active"):
        delay_ms = float(tel.get("dual_delay_ms") or 0.0)
        parts.append(f"DUAL A+B ({delay_ms:.1f}ms)")
    elif (cfg.get("dual_output") or {}).get("enabled"):
        parts.append("DUAL ESPERA")

    rem_sec = float(tel.get("sleep_remaining_sec") or 0.0)
    if rem_sec > 0.5:
        mins = int(rem_sec // 60)
        secs = int(rem_sec % 60)
        parts.append(f"SUEÑO {mins:02d}:{secs:02d}")

    return " · ".join(parts)


class OpenSpeakerMiniWindow:
    """Barra flotante compacta Always-On-Top con control rápido en tiempo real."""

    def __init__(
        self,
        root: Any,
        *,
        on_restore_main: Callable[[], None],
        on_toggle_bypass: Callable[[], None],
        on_select_preset: Callable[[str], None],
        on_select_ab_slot: Callable[[str], None],
        on_closed: Callable[[], None] | None = None,
    ) -> None:
        if not TK_AVAILABLE or tk is None:
            raise RuntimeError("Tkinter no disponible para OpenSpeakerMiniWindow.")

        self.root = root
        self.on_restore_main = on_restore_main
        self.on_toggle_bypass = on_toggle_bypass
        self.on_select_preset = on_select_preset
        self.on_select_ab_slot = on_select_ab_slot
        self.on_closed = on_closed

        self.win = tk.Toplevel(root)
        self.win.title("OpenSpeaker EQ — Mini-Barra")
        self.win.configure(bg=COLORS["bg_app"])
        self.win.geometry("430x190+40+40")
        self.win.resizable(False, False)
        self.win.attributes("-topmost", True)
        apply_windows11_dwm_attributes(self.win, bg_color=COLORS["bg_app"])
        self.win.protocol("WM_DELETE_WINDOW", self.close)

        self._preset_slots: list[RoundedButton] = []
        self._preset_ids: list[str] = list(PRESET_ORDER)
        self.preset_btns: dict[str, RoundedButton] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        shell = tk.Frame(self.win, bg=COLORS["bg_app"], padx=12, pady=10)
        shell.pack(fill="both", expand=True)

        top = tk.Frame(shell, bg=COLORS["bg_app"])
        top.pack(fill="x", pady=(0, 6))

        left = tk.Frame(top, bg=COLORS["bg_app"])
        left.pack(side="left", fill="x", expand=True)

        self.speaker_lbl = tk.Label(
            left,
            text="OpenSpeaker EQ",
            bg=COLORS["bg_app"],
            fg=COLORS["text_primary"],
            font=FONTS["body_bold"],
            anchor="w",
        )
        self.speaker_lbl.pack(fill="x")

        self.status_lbl = tk.Label(
            left,
            text="EQ ON · 48kHz",
            bg=COLORS["bg_app"],
            fg=COLORS["accent_cyan"],
            font=FONTS["mono_micro"],
            anchor="w",
        )
        self.status_lbl.pack(fill="x")

        self.restore_btn = RoundedButton(
            top,
            text="Consola",
            command=self.on_restore_main,
            radius=8,
            height=28,
            width=76,
            font=get_font("small_bold"),
            parent_bg=COLORS["bg_app"],
        )
        self.restore_btn.pack(side="right", padx=(6, 0))

        self.bypass_btn = RoundedButton(
            top,
            text="EQ ON",
            command=self.on_toggle_bypass,
            radius=8,
            height=28,
            width=84,
            font=FONTS["mono_bold"],
            bg_normal=COLORS["accent_cyan"],
            fg_normal=COLORS["bg_app"],
            border_color=COLORS["accent_cyan"],
            parent_bg=COLORS["bg_app"],
        )
        self.bypass_btn.pack(side="right")

        self.meter = RoundedLevelMeter(shell, height=18, parent_bg=COLORS["bg_app"])
        self.meter.pack(fill="x", pady=(0, 8))

        p_row = tk.Frame(shell, bg=COLORS["bg_app"])
        p_row.pack(fill="x", pady=(0, 8))
        for idx, pid in enumerate(PRESET_ORDER):
            p_row.columnconfigure(idx, weight=1, uniform="mini_p")
            btn = RoundedButton(
                p_row,
                text=get_preset_definition(pid)["label"][:6],
                command=lambda p=pid: self.on_select_preset(p),
                radius=7,
                height=26,
                width=58,
                font=FONTS["micro_bold"],
                parent_bg=COLORS["bg_app"],
            )
            btn.grid(row=0, column=idx, sticky="ew", padx=2)
            self._preset_slots.append(btn)
            self.preset_btns[pid] = btn

        ab_row = tk.Frame(shell, bg=COLORS["bg_app"])
        ab_row.pack(fill="x")

        self.ab_seg = SegmentedControl(
            ab_row,
            options=[("A", "Memoria A"), ("B", "Memoria B"), ("bypass", "Original")],
            selected_key="A",
            command=self.on_select_ab_slot,
            height=28,
            radius=8,
            parent_bg=COLORS["bg_app"],
        )
        self.ab_seg.pack(side="left", fill="x", expand=True)

        self.dual_badge = RoundedPillBadge(
            ab_row,
            text="1 SALIDA",
            height=24,
            min_width=88,
            font=FONTS["mono_micro"],
            parent_bg=COLORS["bg_app"],
        )
        self.dual_badge.pack(side="right", padx=(8, 0))

    def _sync_preset_buttons_for_class(self, device_class: str) -> None:
        target_order = list(
            HEADPHONE_PRESET_ORDER if device_class == "headphone" else PRESET_ORDER
        )
        if target_order == self._preset_ids:
            return
        self._preset_ids = target_order
        new_map: dict[str, RoundedButton] = {}
        for btn, pid in zip(self._preset_slots, target_order):
            btn.set_text(ALL_PRESETS[pid]["label"][:6])
            btn.command = lambda p=pid: self.on_select_preset(p)
            new_map[pid] = btn
        self.preset_btns = new_map

    def is_open(self) -> bool:
        try:
            return bool(self.win is not None and self.win.winfo_exists())
        except Exception:
            return False

    def update_state(
        self,
        telemetry: dict[str, Any] | None,
        settings: dict[str, Any] | None,
        speaker_name: str,
    ) -> None:
        if not self.is_open():
            return
        tel = telemetry or {}
        cfg = settings or {}
        bypassed = bool(cfg.get("bypassed", False))
        device_class = (
            "headphone"
            if str(cfg.get("active_device_class") or "speaker") == "headphone"
            else "speaker"
        )
        self._sync_preset_buttons_for_class(device_class)

        short_spk = str(speaker_name or "OpenSpeaker EQ").strip()
        if len(short_spk) > 42:
            short_spk = short_spk[:39] + "..."
        self.speaker_lbl.configure(text=short_spk)
        self.status_lbl.configure(text=format_mini_status_line(tel, cfg))

        if bypassed:
            self.bypass_btn.set_text("BYPASS")
            self.bypass_btn.set_palette(
                bg_normal=COLORS["accent_amber"],
                fg_normal=COLORS["bg_app"],
                border_color=COLORS["accent_amber"],
            )
        else:
            self.bypass_btn.set_text("EQ ON")
            self.bypass_btn.set_palette(
                bg_normal=COLORS["accent_cyan"],
                fg_normal=COLORS["bg_app"],
                border_color=COLORS["accent_cyan"],
            )

        self.meter.set_level(
            peak_linear=float(tel.get("peak_level") or 0.0),
            rms_db=float(tel.get("rms_db") or -60.0),
            limiter_hit=bool(tel.get("limiter_engaged")),
            bypassed=bypassed,
        )

        default_pid = "harman_smooth" if device_class == "headphone" else "flat_target"
        active_pid = str(cfg.get("preset_id") or default_pid)
        for pid, btn in self.preset_btns.items():
            btn.set_selected(pid == active_pid and not bypassed)

        slot = "bypass" if bypassed else str(cfg.get("active_compare_slot") or "A")
        self.ab_seg.set(slot, trigger=False)

        if tel.get("dual_degraded"):
            self.dual_badge.set_badge(
                "B DESCONECT",
                bg_pill=COLORS["accent_amber_bg"],
                fg_pill=COLORS["accent_amber_text"],
                border_color="#4B3410",
            )
        elif tel.get("dual_active"):
            self.dual_badge.set_badge(
                "DUAL A+B",
                bg_pill=COLORS["accent_purple_bg"],
                fg_pill=COLORS["accent_purple_text"],
                border_color="#4C1D95",
            )
        else:
            self.dual_badge.set_badge(
                "1 SALIDA",
                bg_pill=COLORS["bg_control"],
                fg_pill=COLORS["text_muted"],
                border_color=COLORS["border_subtle"],
            )

    def close(self) -> None:
        if self.win is not None:
            try:
                self.win.destroy()
            except Exception:
                pass
        if self.on_closed is not None:
            self.on_closed()
