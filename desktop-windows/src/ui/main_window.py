"""
Ventana principal de OpenSpeaker EQ Desktop v2.0 (Windows 11 Fluent Dark OLED, Bento Grid).

Motor DSP autónomo en tiempo real (WASAPI Loopback + pycaw + Biquad IIR Zero-Allocation):
  - Barra superior redondeada con estado DSP/Dual en vivo, comparador, Mini-Barra flotante,
    Pantalla Completa (F11) y Bypass A/B.
  - Columna izquierda (34 % dentro de SmoothScrollFrame):
      1. Selección de bocina + "+ Nueva Bocina" + Posición Acústica (Libre/Pared/Esquina/Exterior).
      2. Presets rápidos 3x2 + Comparador A/B/Original igualado en volumen perceptual (RMS).
      3. Centro de Control en 3 pestañas:
         - WASAPI: Origen Loopback, Salida Principal, Auto-Perfil por Bocina, Prueba Ruido Rosa,
           AutoEQ, Respaldo JSON y Diagnóstico.
         - Dual A+B: Salida Dual Sincronizada sin eco (Delay 0–400 ms, Auto-Calibrar, Pulso 10 s,
           Modos Espaciales, Trims A/B, Clock Drift Lock ±0.15 % y EQ Independiente para B).
         - Canal & Sueño: Mono (-3 dB), Balance L/R, Swap L/R, Polaridad 180° L/R y Sleep Timer.
  - Columna derecha (66 %):
      1. Monitor Acústico en Vivo con RTA FFT 32 bandas (0 % CPU al ocultar) y curva interactiva.
      2. Ecualizador 10 bandas ISO + Perfiles guardados + Barra de Filtros Notch + Asistente 3 pasos.
      3. 4 bloques de efectos y protección: Bajos Seguros, Claridad Vocal, Sonoridad Segura y HPF/Limitador.
"""

from __future__ import annotations

import copy
from datetime import datetime
import os
from pathlib import Path
import sys
import threading
import traceback
from typing import Any

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    TK_AVAILABLE = True
except ImportError:  # pragma: no cover - entorno CLI headless sin python3-tk
    TK_AVAILABLE = False
    tk = None  # type: ignore[assignment]
    filedialog = None  # type: ignore[assignment]
    messagebox = None  # type: ignore[assignment]
    ttk = None  # type: ignore[assignment]

from audio.device_manager import (
    AudioDeviceInfo,
    DeviceProfileStore,
    are_same_physical_endpoint,
    assess_headphone_bridge_routing,
    com_thread_scope,
    compute_device_signature,
    find_preferred_virtual_capture_device,
    get_mixer_target_name,
    is_autostart_enabled,
    is_likely_headphone_device,
    is_physical_output_device,
    is_virtual_loopback_device,
    list_input_devices,
    list_output_devices,
    log_audio,
    open_vb_cable_download,
    open_windows_app_volume_settings,
    refresh_wasapi_device_cache,
    resolve_capture_device,
    resolve_output_device,
    resolve_secondary_output_device,
    select_physical_output_for_mode,
    set_autostart_with_windows,
    strip_loopback_suffix,
)
from audio.dsp_engine import NativeDspEngine, get_audio_engine_log_path
from audio.dual_sync import DualSyncProfileStore, resolve_dual_output_routing
from audio.session_isolator import emergency_unmute_all
from core.speaker_repository import (
    SpeakerRepository,
    get_app_data_dir,
    resolve_resource_path,
    sanitize_speaker,
)
from core.eq_calculator import (
    ALL_PRESETS,
    FIT_MODES,
    FIT_ORDER,
    HEADPHONE_PRESETS,
    HEADPHONE_PRESET_ORDER,
    ISO_BANDS_HZ,
    MAX_NOTCH_FILTERS,
    PLACEMENT_MODES,
    PLACEMENT_ORDER,
    PRESET_ORDER,
    USE_PRESETS,
    calculate_dsp_profile,
    compare_dsp_profiles,
    compute_loudness_matched_linear,
    format_db,
    get_preset_definition,
    normalize_notch_filters,
    parse_autoeq_and_project,
    round_to_half_db,
    to_slug,
)
from ui.calibration_wizard import CalibrationWizardDialog, merge_notch_filters
from ui.curve_canvas import FrequencyCurveCanvas
from ui.mini_window import OpenSpeakerMiniWindow
from ui.theme import (
    COLORS,
    FONTS,
    apply_dark_theme,
    apply_windows11_dwm_attributes,
    get_color,
    get_font,
)
from ui.tray_icon import TrayController
from ui.widgets import (
    ModernSlider,
    RoundedButton,
    RoundedCard,
    RoundedEntryBox,
    RoundedLevelMeter,
    RoundedPillBadge,
    RoundedToggle,
    SegmentedControl,
    SmoothScrollFrame,
)

CATEGORY_LABELS = {
    "compact_portable": "Compacta / Escritorio",
    "tower_subwoofer": "Torre Multimedia",
    "party_trolley": "Cabina de Fiesta",
    "soundbar": "Barra de Sonido",
    "bookshelf": "Monitor / Estantería",
    "over_ear_closed": "Over-Ear Cerrado",
    "on_ear_portable": "On-Ear Portátil",
    "iem_wired": "In-Ear (IEM)",
    "tws_in_ear": "TWS Inalámbrico",
    "gaming_headset": "Diadema Gaming",
    "open_ear_bone": "Open-Ear / Óseo",
}

DRIVER_LABELS = {
    "full_range": "Rango completo",
    "2_way_woofer_tweeter": "2 vías (Woofer + Tweeter)",
    "dynamic_headphone": "Dinámico de audífono",
    "iem_dynamic": "Dinámico IEM",
    "hybrid_dd_ba": "Híbrido DD + BA",
    "bone_conduction": "Conducción ósea",
}

HEADPHONE_ARCHETYPE_FILTERS: tuple[tuple[str, str], ...] = (
    ("all", "Todos"),
    ("over_ear_closed", "Over-Ear"),
    ("on_ear_portable", "On-Ear"),
    ("iem_wired", "IEM / Chi-Fi"),
    ("tws_in_ear", "TWS"),
    ("gaming_headset", "Gaming"),
    ("open_ear_bone", "Open-Ear"),
)


def _format_freq_compact(hz: int) -> str:
    return f"{hz // 1000}k" if hz >= 1000 else str(hz)


class OpenSpeakerDesktopApp:
    """Consola OLED Fluent Dark v2.0 para OpenSpeaker EQ en Windows 10/11."""

    def __init__(self, root: Any, start_minimized: bool = False) -> None:
        if not TK_AVAILABLE or tk is None:
            raise RuntimeError("Tkinter no está disponible en este entorno Python.")

        self.root = root
        self.root.title("OpenSpeaker EQ")
        self.root.minsize(1180, 720)
        self.root.report_callback_exception = self._on_tk_callback_exception

        apply_dark_theme(self.root)
        self._apply_window_icon()
        self._configure_initial_window_geometry(start_minimized=start_minimized)
        apply_windows11_dwm_attributes(self.root)

        self.repo = SpeakerRepository()
        self.device_profile_store = DeviceProfileStore(self.repo.app_dir)
        self.dual_sync_store = DualSyncProfileStore(self.repo.app_dir)
        self.settings: dict[str, Any] = self.repo.load_settings()
        if str(self.settings.get("active_device_class") or "speaker") == "headphone":
            init_id = str(self.settings.get("headphone_id") or "hp-over-ear-closed-generic")
        else:
            init_id = str(self.settings.get("speaker_id") or "")
        self.settings.setdefault(
            "speaker_preset_id",
            str(self.settings.get("preset_id") if self.settings.get("preset_id") in USE_PRESETS else "flat_target"),
        )

        self.filtered_speakers: list[dict[str, Any]] = []
        self.active_speaker: dict[str, Any] = self.repo.find_speaker_by_id(
            init_id,
            self.settings.get("custom_speakers"),
        )
        self.settings["active_device_class"] = self.repo.get_device_class(self.active_speaker)
        self._hp_category_filter: str = "all"
        self.current_dsp: dict[str, Any] | None = None

        self._output_devices: list[AudioDeviceInfo] = []
        self._input_devices: list[AudioDeviceInfo] = []
        self._last_device_sig: tuple[tuple[str, bool, int, bool], ...] = ()
        self._device_scan_inflight = False
        self._manual_input_override = False
        self._manual_output_override = False

        self.audio_engine = NativeDspEngine(
            block_frames=1024,
            on_routing_resolved=self._on_engine_routing_resolved,
        )
        self.mini_window: OpenSpeakerMiniWindow | None = None

        self._save_after_id: str | None = None
        self._telemetry_after_id: str | None = None
        self._hotplug_after_id: str | None = None
        self._updating_ui = False
        self._is_fullscreen = False
        self._closing = False
        self._ui_visible = not start_minimized

        # Variables Tkinter
        self.search_var = tk.StringVar()
        self.compare_var = tk.StringVar(value="Sin comparación")
        self.profile_name_var = tk.StringVar()
        self.output_device_var = tk.StringVar(value="Predeterminado de Windows")
        self.input_device_var = tk.StringVar(value="Automático (Loopback predeterminado)")
        self.secondary_device_var = tk.StringVar(value="Sin bocina secundaria")
        self.speaker_b_var = tk.StringVar()
        self.preset_b_var = tk.StringVar()
        self.placement_b_var = tk.StringVar()

        self.band_sliders: list[ModernSlider] = []
        self.band_db_labels: list[Any] = []
        self.preset_slots: list[RoundedButton] = []
        self.preset_buttons: dict[str, RoundedButton] = {}
        self.hp_filter_buttons: dict[str, RoundedButton] = {}
        self._left_tabs: dict[str, Any] = {}

        self._build_layout()
        self._bind_shortcuts()
        self._bind_visibility_lifecycle()

        self._populate_speaker_list()
        self._sync_preset_grid_for_class()
        self._populate_compare_combo()
        self._populate_saved_profiles()
        self._populate_dual_b_selectors()
        self._refresh_audio_devices(restart_engine=False)
        self._sync_ui_widgets_from_settings()
        self._recalculate_dsp(sync_immediately=True)

        self.audio_engine.set_ui_visible(self._ui_visible)
        self.audio_engine.set_rta_enabled(bool(self.settings.get("rta_enabled", True)))
        self.curve_canvas.set_visible(self._ui_visible)

        self.audio_engine.configure_routing(
            audio_mode="smart_global",
            output_device_name=str(self.settings.get("output_device_name", "")),
            input_device_name=str(self.settings.get("input_device_name", "")),
            device_class=str(self.settings.get("active_device_class") or "speaker"),
            restart_if_running=False,
        )
        self._push_dual_config_to_engine(restart_if_running=False)
        self.audio_engine.start()

        self.tray = TrayController(
            on_open_window=lambda: self._safe_ui_call(self.show_window),
            on_toggle_bypass=lambda: self._safe_ui_call(self.toggle_bypass),
            on_select_preset=lambda pid: self._safe_ui_call(lambda p=pid: self.select_preset(p)),
            on_exit_app=lambda: self._safe_ui_call(self.quit_completely),
            get_state=lambda: (
                bool(self.settings.get("bypassed", False)),
                str(self.settings.get("preset_id", "flat_target")),
                str(self.active_speaker.get("model_name", "OpenSpeaker EQ")),
            ),
            on_toggle_mini=lambda: self._safe_ui_call(self.toggle_mini_window),
            on_toggle_dual=lambda: self._safe_ui_call(self._toggle_dual_from_tray),
            get_extended_state=lambda: {
                "mini_open": bool(self.mini_window and self.mini_window.is_open()),
                "dual_enabled": bool((self.settings.get("dual_output") or {}).get("enabled", False)),
                "dual_active": bool(self.audio_engine.get_telemetry().get("dual_active", False)),
                "dual_degraded": bool(self.audio_engine.get_telemetry().get("dual_degraded", False)),
            },
        )
        self.tray.start()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close_requested)
        if start_minimized and self.tray.is_supported:
            self.root.withdraw()
            self._set_ui_visibility(False)

        self._telemetry_after_id = self.root.after(120, self._poll_audio_status)

    def _configure_initial_window_geometry(self, start_minimized: bool = False) -> None:
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        if start_minimized:
            self.root.geometry("1280x780")
            return

        if screen_w >= 1600:
            self.root.geometry(f"{min(1680, screen_w - 40)}x{min(980, screen_h - 60)}+10+10")
            try:
                if sys.platform == "win32":
                    self.root.state("zoomed")
                else:
                    self.root.attributes("-zoomed", True)
            except Exception as exc:
                log_audio(f"No se pudo maximizar ventana inicial: {exc}", "WARN")
        else:
            w = min(1320, max(1180, screen_w - 48))
            h = min(820, max(720, screen_h - 72))
            self.root.geometry(f"{w}x{h}")

    def _apply_window_icon(self) -> None:
        ico_path = resolve_resource_path("assets/app_icon.ico") or resolve_resource_path("installer/app_icon.ico")
        if ico_path and ico_path.is_file() and sys.platform == "win32":
            try:
                self.root.iconbitmap(str(ico_path))
                return
            except Exception as exc:
                log_audio(f"No se pudo cargar iconbitmap {ico_path}: {exc}", "WARN")
        png_path = resolve_resource_path("web-pwa/icons/icon-192.png")
        if png_path and png_path.is_file():
            try:
                img = tk.PhotoImage(file=str(png_path))
                self.root.iconphoto(True, img)
                self._icon_ref = img
            except Exception as exc:
                log_audio(f"No se pudo cargar iconphoto {png_path}: {exc}", "WARN")

    def _bind_shortcuts(self) -> None:
        self.root.bind("<F11>", lambda _e: self.toggle_fullscreen())
        self.root.bind("<Escape>", lambda _e: self.exit_fullscreen())

    def _bind_visibility_lifecycle(self) -> None:
        self.root.bind("<Map>", lambda _e: self._set_ui_visibility(True))
        self.root.bind("<Unmap>", lambda _e: self._set_ui_visibility(False))

    def _set_ui_visibility(self, visible: bool) -> None:
        vis = bool(visible)
        self._ui_visible = vis
        self.audio_engine.set_ui_visible(vis)
        if hasattr(self, "curve_canvas"):
            self.curve_canvas.set_visible(vis)

    def _widget_alive(self, widget: Any) -> bool:
        if widget is None or self._closing:
            return False
        try:
            return bool(widget.winfo_exists())
        except Exception:
            return False

    def _safe_ui_call(self, callback: Any) -> None:
        if self._closing or callback is None or not self._widget_alive(self.root):
            return

        def _dispatch() -> None:
            if self._closing or not self._widget_alive(self.root):
                return
            try:
                callback()
            except Exception as exc:
                log_audio(f"Excepción en callback seguro UI: {exc}", "ERROR", exc_info=True)

        try:
            self.root.after(0, _dispatch)
        except Exception as exc:
            log_audio(f"No se pudo encolar callback UI: {exc}", "DEBUG")

    def _on_tk_callback_exception(self, exc_type: Any, exc_value: Any, exc_tb: Any) -> None:
        formatted = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        log_audio(f"Excepción en callback Tkinter: {exc_value}\n{formatted}", "ERROR")
        try:
            app_dir = get_app_data_dir()
            os.makedirs(app_dir, exist_ok=True)
            ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with open(app_dir / "crash.log", "a", encoding="utf-8", errors="replace", newline="\n") as fh:
                fh.write(f"[{ts}] EXCEPCION_TKINTER:\n{formatted}\n")
        except OSError:
            pass
        if hasattr(self, "diag_feedback_lbl") and self._widget_alive(self.diag_feedback_lbl):
            try:
                self.diag_feedback_lbl.configure(text=f"Error UI controlado: {exc_value}")
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Construcción Bento Grid v2.0
    # ------------------------------------------------------------------
    def _build_layout(self) -> None:
        self.main_shell = tk.Frame(self.root, bg=COLORS["bg_app"])
        self.main_shell.pack(fill="both", expand=True, padx=14, pady=12)

        self._build_header(self.main_shell)
        self._build_routing_alert_card(self.main_shell)

        self.bento = tk.Frame(self.main_shell, bg=COLORS["bg_app"])
        self.bento.pack(fill="both", expand=True, pady=(10, 0))
        self.bento.columnconfigure(0, weight=34, uniform="bento_cols")
        self.bento.columnconfigure(1, weight=66, uniform="bento_cols")
        self.bento.rowconfigure(0, weight=1)

        left_scroll = SmoothScrollFrame(self.bento, bg=COLORS["bg_app"])
        left_scroll.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        left_col = left_scroll.inner
        left_col.columnconfigure(0, weight=1)

        right_col = tk.Frame(self.bento, bg=COLORS["bg_app"])
        right_col.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        right_col.columnconfigure(0, weight=1)
        right_col.rowconfigure(0, weight=42)
        right_col.rowconfigure(1, weight=40)

        self._build_speaker_card(left_col)
        self._build_presets_card(left_col)
        self._build_control_tabs_card(left_col)

        self._build_monitor_card(right_col)
        self._build_eq_card(right_col)
        self._build_effects_card(right_col)

    def _build_routing_alert_card(self, parent: Any) -> None:
        self.routing_alert_card = RoundedCard(
            parent,
            radius=12,
            fill=COLORS["accent_amber_bg"],
            border_color="#6B440C",
            parent_bg=COLORS["bg_app"],
            padding=(14, 8),
            auto_height=True,
        )
        row = self.routing_alert_card.body

        self.routing_alert_actions = tk.Frame(row, bg=COLORS["accent_amber_bg"])
        self.routing_alert_actions.pack(side="right", padx=(12, 0))

        self.routing_alert_mixer_btn = RoundedButton(
            self.routing_alert_actions,
            text="Abrir Mezclador de Windows",
            command=self._open_win_app_volume,
            radius=8,
            height=28,
            width=188,
            font=get_font("small_bold"),
            bg_normal=COLORS["accent_amber"],
            bg_hover="#FBBF24",
            fg_normal=COLORS["bg_app"],
            border_color=COLORS["accent_amber"],
            parent_bg=COLORS["accent_amber_bg"],
        )
        self.routing_alert_mixer_btn.pack(side="right")

        self.routing_alert_sync_btn = RoundedButton(
            self.routing_alert_actions,
            text="Sincronizar Origen",
            command=self._sync_browser_audio_endpoint,
            radius=8,
            height=28,
            width=136,
            font=get_font("small_bold"),
            bg_normal=COLORS["bg_control"],
            bg_hover=COLORS["bg_control_hover"],
            fg_normal=COLORS["accent_cyan"],
            border_color="#1A4463",
            parent_bg=COLORS["accent_amber_bg"],
        )

        txt_col = tk.Frame(row, bg=COLORS["accent_amber_bg"])
        txt_col.pack(side="left", fill="both", expand=True)

        self.routing_alert_title_lbl = tk.Label(
            txt_col,
            text="ACTIVO (SIN SEÑAL EN ORIGEN)",
            bg=COLORS["accent_amber_bg"],
            fg=COLORS["accent_amber_text"],
            font=get_font("small_bold"),
            anchor="w",
        )
        self.routing_alert_title_lbl.pack(fill="x")

        self.routing_alert_lbl = tk.Label(
            txt_col,
            text="",
            bg=COLORS["accent_amber_bg"],
            fg=COLORS["text_primary"],
            font=FONTS["small"],
            anchor="w",
            justify="left",
            wraplength=760,
        )
        self.routing_alert_lbl.pack(fill="x", pady=(1, 0))
        txt_col.bind(
            "<Configure>",
            lambda ev: self.routing_alert_lbl.configure(wraplength=max(320, int(ev.width) - 8)),
        )

    def _build_header(self, parent: Any) -> None:
        header_card = RoundedCard(
            parent,
            radius=14,
            fill=COLORS["bg_surface"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_app"],
            padding=(16, 10),
            auto_height=False,
            height=68,
        )
        header_card.pack(fill="x")
        bar = header_card.body

        left = tk.Frame(bar, bg=COLORS["bg_surface"])
        left.pack(side="left", fill="y")

        logo_pill = RoundedPillBadge(
            left,
            text="EQ",
            bg_pill=COLORS["accent_cyan"],
            fg_pill=COLORS["bg_app"],
            border_color=COLORS["accent_cyan"],
            radius=10,
            height=34,
            min_width=44,
            font=("Consolas", 11, "bold"),
            parent_bg=COLORS["bg_surface"],
        )
        logo_pill.pack(side="left", padx=(0, 12), pady=5)

        title_stack = tk.Frame(left, bg=COLORS["bg_surface"])
        title_stack.pack(side="left", pady=2)
        tk.Label(
            title_stack,
            text="OpenSpeaker EQ",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_primary"],
            font=FONTS["brand"],
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            title_stack,
            text="Motor DSP Autónomo WASAPI v2.0 · Dual Sync + RTA FFT",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            anchor="w",
        ).pack(anchor="w")

        right = tk.Frame(bar, bg=COLORS["bg_surface"])
        right.pack(side="right", fill="y")

        self.bypass_btn = RoundedButton(
            right,
            text="EQ ACTIVO",
            command=self.toggle_bypass,
            radius=10,
            height=38,
            width=136,
            font=FONTS["mono_bold"],
            bg_normal=COLORS["accent_cyan"],
            bg_hover=COLORS["accent_cyan_hover"],
            bg_active=COLORS["accent_cyan"],
            fg_normal=COLORS["bg_app"],
            fg_active=COLORS["bg_app"],
            border_color=COLORS["accent_cyan"],
            parent_bg=COLORS["bg_surface"],
        )
        self.bypass_btn.pack(side="right", padx=(8, 0), pady=4)

        self.fullscreen_btn = RoundedButton(
            right,
            text="Completa (F11)",
            command=self.toggle_fullscreen,
            radius=10,
            height=36,
            width=128,
            font=get_font("small_bold"),
            bg_normal=COLORS["bg_control"],
            bg_hover=COLORS["bg_control_hover"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_surface"],
        )
        self.fullscreen_btn.pack(side="right", padx=(8, 0), pady=5)

        self.mini_btn = RoundedButton(
            right,
            text="Mini-Barra",
            command=self.toggle_mini_window,
            radius=10,
            height=36,
            width=98,
            font=get_font("small_bold"),
            bg_normal=COLORS["bg_control"],
            bg_hover=COLORS["bg_control_hover"],
            fg_normal=COLORS["accent_cyan"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_surface"],
        )
        self.mini_btn.pack(side="right", padx=(8, 0), pady=5)

        cmp_wrap = tk.Frame(right, bg=COLORS["bg_surface"])
        cmp_wrap.pack(side="right", padx=(10, 0), pady=6)
        tk.Label(
            cmp_wrap,
            text="Comparar:",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(side="left", padx=(0, 6))

        cmp_shell = RoundedCard(
            cmp_wrap,
            radius=10,
            fill=COLORS["bg_input"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_surface"],
            padding=(4, 2),
            auto_height=False,
            height=34,
            width=205,
        )
        cmp_shell.pack(side="left")
        self.compare_combo = ttk.Combobox(
            cmp_shell.body,
            textvariable=self.compare_var,
            state="readonly",
            style="Dark.TCombobox",
            width=22,
        )
        self.compare_combo.pack(fill="both", expand=True)
        self.compare_combo.bind("<<ComboboxSelected>>", self._on_compare_changed)

        self.dsp_status_pill = RoundedPillBadge(
            right,
            text="MOTOR LISTO — REPRODUCE AUDIO",
            bg_pill=COLORS["accent_cyan_bg"],
            fg_pill=COLORS["accent_cyan"],
            border_color="#1A4463",
            dot_color=COLORS["accent_cyan"],
            radius=12,
            height=30,
            min_width=240,
            parent_bg=COLORS["bg_surface"],
        )
        self.dsp_status_pill.pack(side="right", padx=(0, 4), pady=8)

    # ------------------------------------------------------------------
    # Columna Izquierda: Tarjeta 1 (Bocina + Posición Acústica)
    # ------------------------------------------------------------------
    def _build_speaker_card(self, parent: Any) -> None:
        card = RoundedCard(
            parent,
            radius=16,
            fill=COLORS["bg_card"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_app"],
            padding=(14, 12),
            auto_height=True,
        )
        card.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        body = card.body

        hdr = tk.Frame(body, bg=COLORS["bg_card"])
        hdr.pack(fill="x", pady=(0, 8))
        self.device_card_title_lbl = tk.Label(
            hdr,
            text="Selección de Bocina",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
        )
        self.device_card_title_lbl.pack(side="left")

        RoundedButton(
            hdr,
            text="+ Nueva",
            command=self._show_add_speaker_dialog,
            radius=8,
            height=24,
            width=74,
            font=get_font("small_bold"),
            bg_normal=COLORS["accent_cyan_bg"],
            fg_normal=COLORS["accent_cyan"],
            border_color="#1A4463",
            parent_bg=COLORS["bg_card"],
        ).pack(side="right", padx=(6, 0))

        self.conf_badge = RoundedPillBadge(
            hdr,
            text="ESTIMADO",
            bg_pill=COLORS["accent_amber_bg"],
            fg_pill=COLORS["accent_amber_text"],
            border_color="#4B3410",
            dot_color=COLORS["accent_amber"],
            radius=11,
            height=24,
            min_width=88,
            parent_bg=COLORS["bg_card"],
        )
        self.conf_badge.pack(side="right")

        self.device_class_seg = SegmentedControl(
            body,
            options=[("speaker", "Bocinas"), ("headphone", "Audífonos")],
            selected_key=str(self.settings.get("active_device_class") or "speaker"),
            command=self._on_device_class_changed,
            height=28,
            radius=9,
            active_bg=COLORS["accent_cyan"],
            parent_bg=COLORS["bg_card"],
        )
        self.device_class_seg.pack(fill="x", pady=(0, 7))

        self.hp_filter_frame = tk.Frame(body, bg=COLORS["bg_card"])
        hp_r1 = tk.Frame(self.hp_filter_frame, bg=COLORS["bg_card"])
        hp_r1.pack(fill="x", pady=(0, 3))
        hp_r2 = tk.Frame(self.hp_filter_frame, bg=COLORS["bg_card"])
        hp_r2.pack(fill="x")
        for idx, (fkey, flabel) in enumerate(HEADPHONE_ARCHETYPE_FILTERS):
            row_target = hp_r1 if idx < 4 else hp_r2
            btn = RoundedButton(
                row_target,
                text=flabel,
                command=lambda k=fkey: self._on_hp_filter_changed(k),
                radius=7,
                height=22,
                width=68,
                font=FONTS["micro_bold"],
                bg_normal=COLORS["bg_control"],
                bg_hover=COLORS["bg_control_hover"],
                bg_active=COLORS["accent_cyan"],
                fg_normal=COLORS["text_secondary"],
                fg_active=COLORS["bg_app"],
                border_color=COLORS["border_subtle"],
                parent_bg=COLORS["bg_card"],
            )
            btn.pack(side="left", fill="x", expand=True, padx=(0 if idx in (0, 4) else 3, 0))
            btn.set_selected(fkey == self._hp_category_filter)
            self.hp_filter_buttons[fkey] = btn

        self.search_box = RoundedEntryBox(
            body,
            textvariable=self.search_var,
            radius=10,
            height=30,
            bg_input=COLORS["bg_input"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_card"],
        )
        self.search_box.pack(fill="x", pady=(0, 7))
        self.search_var.trace_add("write", lambda *_: self._populate_speaker_list())

        list_card = RoundedCard(
            body,
            radius=12,
            fill=COLORS["bg_input"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_card"],
            padding=(6, 5),
            auto_height=False,
            height=104,
        )
        list_card.pack(fill="x", pady=(0, 8))

        self.speaker_listbox = tk.Listbox(
            list_card.body,
            bg=COLORS["bg_input"],
            fg=COLORS["text_primary"],
            selectbackground=COLORS["accent_cyan"],
            selectforeground=COLORS["bg_app"],
            activestyle="none",
            highlightthickness=0,
            bd=0,
            font=FONTS["body"],
            height=5,
            exportselection=False,
        )
        sb = ttk.Scrollbar(
            list_card.body,
            orient="vertical",
            command=self.speaker_listbox.yview,
            style="Dark.Vertical.TScrollbar",
        )
        self.speaker_listbox.configure(yscrollcommand=sb.set)
        self.speaker_listbox.pack(side="left", fill="both", expand=True, padx=(2, 4))
        sb.pack(side="right", fill="y")
        self.speaker_listbox.bind("<<ListboxSelect>>", self._on_speaker_selected)

        info_box = RoundedCard(
            body,
            radius=12,
            fill=COLORS["bg_control"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_card"],
            padding=(11, 8),
            auto_height=True,
        )
        info_box.pack(fill="x", pady=(0, 8))

        self.info_name_lbl = tk.Label(
            info_box.body,
            text="",
            bg=COLORS["bg_control"],
            fg=COLORS["text_primary"],
            font=FONTS["body_bold"],
            anchor="w",
            justify="left",
            wraplength=320,
        )
        self.info_name_lbl.pack(fill="x")

        self.info_specs_lbl = tk.Label(
            info_box.body,
            text="",
            bg=COLORS["bg_control"],
            fg=COLORS["accent_cyan"],
            font=FONTS["mono_small"],
            anchor="w",
            justify="left",
            wraplength=320,
        )
        self.info_specs_lbl.pack(fill="x", pady=(2, 1))

        self.info_pmpo_lbl = tk.Label(
            info_box.body,
            text="",
            bg=COLORS["bg_control"],
            fg=COLORS["accent_amber_text"],
            font=FONTS["small"],
            anchor="w",
            justify="left",
            wraplength=320,
        )
        self.info_pmpo_lbl.pack(fill="x")

        self.info_notes_lbl = tk.Label(
            info_box.body,
            text="",
            bg=COLORS["bg_control"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            anchor="w",
            justify="left",
            wraplength=320,
        )
        self.info_notes_lbl.pack(fill="x", pady=(2, 0))

        def _sync_info_wrap(event: Any) -> None:
            wrap = max(230, int(event.width) - 8)
            for lbl in (
                self.info_name_lbl,
                self.info_specs_lbl,
                self.info_pmpo_lbl,
                self.info_notes_lbl,
            ):
                lbl.configure(wraplength=wrap)

        info_box.body.bind("<Configure>", _sync_info_wrap)

        # Posición Acústica (Boundary Gain para Bocinas)
        self.placement_box = tk.Frame(body, bg=COLORS["bg_card"])
        pl_hdr = tk.Frame(self.placement_box, bg=COLORS["bg_card"])
        pl_hdr.pack(fill="x", pady=(0, 4))
        tk.Label(
            pl_hdr,
            text="Posición Acústica:",
            bg=COLORS["bg_card"],
            fg=COLORS["text_secondary"],
            font=get_font("small_bold"),
        ).pack(side="left")
        self.placement_hint_lbl = tk.Label(
            pl_hdr,
            text="",
            bg=COLORS["bg_card"],
            fg=COLORS["accent_cyan"],
            font=FONTS["mono_micro"],
        )
        self.placement_hint_lbl.pack(side="right")

        self.placement_seg = SegmentedControl(
            self.placement_box,
            options=[(pid, PLACEMENT_MODES[pid]["short_label"]) for pid in PLACEMENT_ORDER],
            selected_key=str(self.settings.get("placement_mode", "free")),
            command=self._on_placement_changed,
            height=29,
            radius=9,
            parent_bg=COLORS["bg_card"],
        )
        self.placement_seg.pack(fill="x")

        # Controles específicos para Audífonos (Ajuste/Sello + Crossfeed + Anti-Sibilancia)
        self.headphone_ctrl_box = tk.Frame(body, bg=COLORS["bg_card"])
        fit_hdr = tk.Frame(self.headphone_ctrl_box, bg=COLORS["bg_card"])
        fit_hdr.pack(fill="x", pady=(0, 4))
        tk.Label(
            fit_hdr,
            text="Ajuste / Sello:",
            bg=COLORS["bg_card"],
            fg=COLORS["text_secondary"],
            font=get_font("small_bold"),
        ).pack(side="left")
        self.fit_hint_lbl = tk.Label(
            fit_hdr,
            text="",
            bg=COLORS["bg_card"],
            fg=COLORS["accent_cyan"],
            font=FONTS["mono_micro"],
        )
        self.fit_hint_lbl.pack(side="right")

        self.fit_seg = SegmentedControl(
            self.headphone_ctrl_box,
            options=[(fid, FIT_MODES[fid]["short_label"]) for fid in FIT_ORDER],
            selected_key=str(self.settings.get("fit_mode", "sealed")),
            command=self._on_fit_changed,
            height=29,
            radius=9,
            parent_bg=COLORS["bg_card"],
        )
        self.fit_seg.pack(fill="x", pady=(0, 6))

        cf_row = tk.Frame(self.headphone_ctrl_box, bg=COLORS["bg_card"])
        cf_row.pack(fill="x", pady=(0, 4))
        self.crossfeed_toggle = RoundedToggle(
            cf_row,
            value=bool(self.settings.get("crossfeed_enabled", True)),
            on_color=COLORS["accent_cyan"],
            command=self._on_crossfeed_toggled,
            parent_bg=COLORS["bg_card"],
        )
        self.crossfeed_toggle.pack(side="left")
        tk.Label(
            cf_row,
            text="Crossfeed Natural (<700 Hz, anti-fatiga)",
            bg=COLORS["bg_card"],
            fg=COLORS["text_secondary"],
            font=FONTS["small"],
        ).pack(side="left", padx=(6, 0))

        sib_row = tk.Frame(self.headphone_ctrl_box, bg=COLORS["bg_card"])
        sib_row.pack(fill="x")
        self.sibilance_toggle = RoundedToggle(
            sib_row,
            value=bool(self.settings.get("sibilance_guard_enabled", False)),
            on_color=COLORS["accent_purple"],
            command=self._on_sibilance_toggled,
            parent_bg=COLORS["bg_card"],
        )
        self.sibilance_toggle.pack(side="left")
        self.sibilance_lbl = tk.Label(
            sib_row,
            text="Guardia Anti-Sibilancia (6.5–8 kHz)",
            bg=COLORS["bg_card"],
            fg=COLORS["text_secondary"],
            font=FONTS["small"],
        )
        self.sibilance_lbl.pack(side="left", padx=(6, 0))

        self._sync_device_class_containers()

    # ------------------------------------------------------------------
    # Columna Izquierda: Tarjeta 2 (Presets + Comparador A/B/C Igualado en Volumen)
    # ------------------------------------------------------------------
    def _build_presets_card(self, parent: Any) -> None:
        card = RoundedCard(
            parent,
            radius=16,
            fill=COLORS["bg_card"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_app"],
            padding=(14, 10),
            auto_height=True,
        )
        card.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        body = card.body

        hdr = tk.Frame(body, bg=COLORS["bg_card"])
        hdr.pack(fill="x", pady=(0, 6))
        tk.Label(
            hdr,
            text="Presets y Comparador A/B/C",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
        ).pack(side="left")
        tk.Label(
            hdr,
            text="Igualado en sonoridad",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(side="right")

        grid = tk.Frame(body, bg=COLORS["bg_card"])
        grid.pack(fill="x", pady=(0, 8))
        for col in range(3):
            grid.columnconfigure(col, weight=1, uniform="preset_cols")

        for idx, pid in enumerate(PRESET_ORDER):
            info = USE_PRESETS[pid]
            btn = RoundedButton(
                grid,
                text=info["label"],
                command=lambda p=pid: self.select_preset(p),
                radius=10,
                height=30,
                width=105,
                font=FONTS["body_bold"],
                bg_normal=COLORS["bg_control"],
                bg_hover=COLORS["bg_control_hover"],
                bg_active=COLORS["accent_cyan"],
                fg_normal=COLORS["text_primary"],
                fg_active=COLORS["bg_app"],
                border_color=COLORS["border_subtle"],
                parent_bg=COLORS["bg_card"],
            )
            btn.grid(row=idx // 3, column=idx % 3, sticky="ew", padx=3, pady=3)
            self.preset_slots.append(btn)
            self.preset_buttons[pid] = btn

        # Comparador A/B/C con igualación RMS perceptual
        self.ab_seg = SegmentedControl(
            body,
            options=[("A", "Memoria A"), ("B", "Memoria B"), ("bypass", "Original")],
            selected_key="bypass" if self.settings.get("bypassed") else str(self.settings.get("active_compare_slot", "A")),
            command=self._on_ab_slot_selected,
            height=29,
            radius=9,
            parent_bg=COLORS["bg_card"],
        )
        self.ab_seg.pack(fill="x", pady=(0, 6))

        ab_actions = tk.Frame(body, bg=COLORS["bg_card"])
        ab_actions.pack(fill="x")
        RoundedButton(
            ab_actions,
            text="Guardar en A",
            command=lambda: self._save_ab_slot("A"),
            radius=8,
            height=25,
            width=96,
            font=FONTS["small"],
            parent_bg=COLORS["bg_card"],
        ).pack(side="left", padx=(0, 5))
        RoundedButton(
            ab_actions,
            text="Guardar en B",
            command=lambda: self._save_ab_slot("B"),
            radius=8,
            height=25,
            width=96,
            font=FONTS["small"],
            parent_bg=COLORS["bg_card"],
        ).pack(side="left")

        self.loudness_match_toggle = RoundedToggle(
            ab_actions,
            value=bool(self.settings.get("loudness_matched_ab", True)),
            on_color=COLORS["accent_green"],
            command=self._on_loudness_match_toggled,
            parent_bg=COLORS["bg_card"],
        )
        self.loudness_match_toggle.pack(side="right")
        tk.Label(
            ab_actions,
            text="Igualar vol.",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(side="right", padx=(0, 6))

    # ------------------------------------------------------------------
    # Columna Izquierda: Tarjeta 3 (Pestañas WASAPI | Dual A+B | Canal & Sueño)
    # ------------------------------------------------------------------
    def _build_control_tabs_card(self, parent: Any) -> None:
        card = RoundedCard(
            parent,
            radius=16,
            fill=COLORS["bg_card"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_app"],
            padding=(14, 11),
            auto_height=True,
        )
        card.grid(row=2, column=0, sticky="ew")
        body = card.body

        self.left_tab_seg = SegmentedControl(
            body,
            options=[
                ("wasapi", "WASAPI"),
                ("dual", "Dual A+B"),
                ("channel", "Canal & Sueño"),
            ],
            selected_key="wasapi",
            command=self._switch_left_tab,
            height=30,
            radius=9,
            active_bg=COLORS["accent_cyan"],
            parent_bg=COLORS["bg_card"],
        )
        self.left_tab_seg.pack(fill="x", pady=(0, 8))

        self.left_tab_host = tk.Frame(body, bg=COLORS["bg_card"])
        self.left_tab_host.pack(fill="x")

        tab_wasapi = tk.Frame(self.left_tab_host, bg=COLORS["bg_card"])
        tab_dual = tk.Frame(self.left_tab_host, bg=COLORS["bg_card"])
        tab_channel = tk.Frame(self.left_tab_host, bg=COLORS["bg_card"])
        self._left_tabs = {
            "wasapi": tab_wasapi,
            "dual": tab_dual,
            "channel": tab_channel,
        }

        self._build_wasapi_tab(tab_wasapi)
        self._build_dual_tab(tab_dual)
        self._build_channel_sleep_tab(tab_channel)
        self._switch_left_tab("wasapi")

    def _switch_left_tab(self, tab_key: str) -> None:
        for key, frame in self._left_tabs.items():
            if key == tab_key:
                frame.pack(fill="x")
            else:
                frame.pack_forget()

    def _build_wasapi_tab(self, body: Any) -> None:
        hdr = tk.Frame(body, bg=COLORS["bg_card"])
        hdr.pack(fill="x", pady=(0, 6))
        tk.Label(
            hdr,
            text="Enrutamiento WASAPI en Vivo",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["body_bold"],
        ).pack(side="left")

        RoundedButton(
            hdr,
            text="Actualizar dispositivos",
            command=lambda: self._refresh_audio_devices(restart_engine=True, force_refresh=True),
            radius=8,
            height=24,
            width=148,
            font=FONTS["small"],
            parent_bg=COLORS["bg_card"],
        ).pack(side="right")

        tk.Label(
            body,
            text="1. Origen de Audio (Loopback WASAPI / Entrada):",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            anchor="w",
        ).pack(fill="x")

        in_shell = RoundedCard(
            body,
            radius=9,
            fill=COLORS["bg_input"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_card"],
            padding=(4, 2),
            auto_height=False,
            height=30,
        )
        in_shell.pack(fill="x", pady=(2, 6))
        self.input_combo = ttk.Combobox(
            in_shell.body,
            textvariable=self.input_device_var,
            state="readonly",
            style="Dark.TCombobox",
        )
        self.input_combo.pack(fill="both", expand=True)
        self.input_combo.bind("<<ComboboxSelected>>", self._on_input_device_selected)

        tk.Label(
            body,
            text="2. Bocina Física Principal (A):",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            anchor="w",
        ).pack(fill="x")

        out_shell = RoundedCard(
            body,
            radius=9,
            fill=COLORS["bg_input"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_card"],
            padding=(4, 2),
            auto_height=False,
            height=30,
        )
        out_shell.pack(fill="x", pady=(2, 6))
        self.output_combo = ttk.Combobox(
            out_shell.body,
            textvariable=self.output_device_var,
            state="readonly",
            style="Dark.TCombobox",
        )
        self.output_combo.pack(fill="both", expand=True)
        self.output_combo.bind("<<ComboboxSelected>>", self._on_output_device_selected)

        auto_prof_row = tk.Frame(body, bg=COLORS["bg_card"])
        auto_prof_row.pack(fill="x", pady=(0, 6))
        self.auto_dev_toggle = RoundedToggle(
            auto_prof_row,
            value=bool(self.settings.get("auto_device_profile", True)),
            on_color=COLORS["accent_cyan"],
            command=self._on_auto_device_profile_toggled,
            parent_bg=COLORS["bg_card"],
        )
        self.auto_dev_toggle.pack(side="left")
        tk.Label(
            auto_prof_row,
            text="Auto-Perfil por bocina conectada",
            bg=COLORS["bg_card"],
            fg=COLORS["text_secondary"],
            font=FONTS["small"],
        ).pack(side="left", padx=(6, 0))

        self.hp_bridge_note_card = RoundedCard(
            body,
            radius=10,
            fill=COLORS["accent_amber_bg"],
            border_color="#4B3410",
            parent_bg=COLORS["bg_card"],
            padding=(9, 7),
            auto_height=True,
        )
        self.hp_bridge_note_lbl = tk.Label(
            self.hp_bridge_note_card.body,
            text="",
            bg=COLORS["accent_amber_bg"],
            fg=COLORS["accent_amber_text"],
            font=FONTS["small"],
            anchor="w",
            justify="left",
            wraplength=290,
        )
        self.hp_bridge_note_lbl.pack(fill="x", pady=(0, 5))
        self.hp_bridge_note_card.body.bind(
            "<Configure>",
            lambda ev: self.hp_bridge_note_lbl.configure(wraplength=max(200, int(ev.width) - 8)),
        )
        RoundedButton(
            self.hp_bridge_note_card.body,
            text="Instalar VB-Cable gratis (evita audio en bocinas)",
            command=self._open_vb_cable_download,
            radius=8,
            height=24,
            font=FONTS["micro_bold"],
            bg_normal=COLORS["bg_control"],
            bg_hover=COLORS["bg_control_hover"],
            fg_normal=COLORS["accent_cyan"],
            border_color="#1A4463",
            parent_bg=COLORS["accent_amber_bg"],
        ).pack(fill="x")

        self.meter_hdr = tk.Frame(body, bg=COLORS["bg_card"])
        self.meter_hdr.pack(fill="x")
        tk.Label(
            self.meter_hdr,
            text="Flujo DSP:",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(side="left")
        self.flow_status_badge = RoundedPillBadge(
            self.meter_hdr,
            text="EN ESPERA",
            bg_pill=COLORS["bg_control"],
            fg_pill=COLORS["text_muted"],
            border_color=COLORS["border_subtle"],
            dot_color=COLORS["text_muted"],
            radius=9,
            height=20,
            min_width=108,
            font=FONTS["mono_micro"],
            parent_bg=COLORS["bg_card"],
        )
        self.flow_status_badge.pack(side="left", padx=(6, 0))
        self.audio_detail_lbl = tk.Label(
            self.meter_hdr,
            text="48 kHz · Biquad IIR",
            bg=COLORS["bg_card"],
            fg=COLORS["accent_cyan"],
            font=FONTS["mono_small"],
        )
        self.audio_detail_lbl.pack(side="right")

        self.level_meter = RoundedLevelMeter(body, height=20, parent_bg=COLORS["bg_card"])
        self.level_meter.pack(fill="x", pady=(3, 3))

        self.telemetry_line_lbl = tk.Label(
            body,
            text="In: 48000Hz/2ch | Out: 48000Hz/2ch | Tramas: 0 | Nivel: -60.0 dBFS",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["mono_small"],
            anchor="w",
        )
        self.telemetry_line_lbl.pack(fill="x", pady=(0, 6))

        self.test_speaker_btn = RoundedButton(
            body,
            text="Probar Bocina (Ruido Rosa 3 s)",
            command=self._run_speaker_pink_noise_test,
            radius=9,
            height=30,
            font=get_font("small_bold"),
            bg_normal=COLORS["accent_cyan_bg"],
            bg_hover="#163E5B",
            fg_normal=COLORS["accent_cyan"],
            border_color="#1A4463",
            parent_bg=COLORS["bg_card"],
        )
        self.test_speaker_btn.pack(fill="x", pady=(0, 5))

        btn_grid = tk.Frame(body, bg=COLORS["bg_card"])
        btn_grid.pack(fill="x")
        btn_grid.columnconfigure(0, weight=1, uniform="sys_btns")
        btn_grid.columnconfigure(1, weight=1, uniform="sys_btns")

        RoundedButton(
            btn_grid,
            text="Reiniciar Motor DSP",
            command=self._restart_audio_engine,
            radius=9,
            height=28,
            font=FONTS["small"],
            parent_bg=COLORS["bg_card"],
        ).grid(row=0, column=0, sticky="ew", padx=(0, 3), pady=(0, 5))

        RoundedButton(
            btn_grid,
            text="Importar AutoEQ/REW (.txt)",
            command=self._import_autoeq_file,
            radius=9,
            height=28,
            font=FONTS["small"],
            parent_bg=COLORS["bg_card"],
        ).grid(row=0, column=1, sticky="ew", padx=(3, 0), pady=(0, 5))

        RoundedButton(
            btn_grid,
            text="Exportar Respaldo JSON",
            command=self._export_backup_json,
            radius=9,
            height=28,
            font=FONTS["small"],
            parent_bg=COLORS["bg_card"],
        ).grid(row=1, column=0, sticky="ew", padx=(0, 3))

        RoundedButton(
            btn_grid,
            text="Restaurar Respaldo JSON",
            command=self._import_backup_json,
            radius=9,
            height=28,
            font=FONTS["small"],
            parent_bg=COLORS["bg_card"],
        ).grid(row=1, column=1, sticky="ew", padx=(3, 0))

        browser_card = RoundedCard(
            body,
            radius=11,
            fill=COLORS["bg_control"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_card"],
            padding=(9, 7),
            auto_height=True,
        )
        browser_card.pack(fill="x", pady=(7, 0))
        b_hdr = tk.Frame(browser_card.body, bg=COLORS["bg_control"])
        b_hdr.pack(fill="x", pady=(0, 3))
        tk.Label(
            b_hdr,
            text="Navegadores y Audio Web:",
            bg=COLORS["bg_control"],
            fg=COLORS["text_primary"],
            font=get_font("small_bold"),
        ).pack(side="left")
        self.browser_diag_badge = RoundedPillBadge(
            b_hdr,
            text="SIN NAVEGADOR",
            bg_pill=COLORS["bg_input"],
            fg_pill=COLORS["text_muted"],
            border_color=COLORS["border_subtle"],
            radius=9,
            height=20,
            min_width=98,
            font=FONTS["mono_micro"],
            parent_bg=COLORS["bg_control"],
        )
        self.browser_diag_badge.pack(side="right")

        self.browser_diag_lbl = tk.Label(
            browser_card.body,
            text="Detectando sesiones de Chrome, Edge, Firefox, Brave u Opera...",
            bg=COLORS["bg_control"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            anchor="w",
            justify="left",
            wraplength=300,
        )
        self.browser_diag_lbl.pack(fill="x", pady=(0, 5))
        browser_card.body.bind(
            "<Configure>",
            lambda ev: self.browser_diag_lbl.configure(wraplength=max(210, int(ev.width) - 8)),
        )

        b_btns = tk.Frame(browser_card.body, bg=COLORS["bg_control"])
        b_btns.pack(fill="x")
        b_btns.columnconfigure(0, weight=1, uniform="br_btns")
        b_btns.columnconfigure(1, weight=1, uniform="br_btns")
        RoundedButton(
            b_btns,
            text="Sincronizar Navegador",
            command=self._sync_browser_audio_endpoint,
            radius=8,
            height=24,
            font=FONTS["micro_bold"],
            bg_normal=COLORS["accent_cyan_bg"],
            fg_normal=COLORS["accent_cyan"],
            border_color="#1A4463",
            parent_bg=COLORS["bg_control"],
        ).grid(row=0, column=0, sticky="ew", padx=(0, 3))
        RoundedButton(
            b_btns,
            text="Volumen por App (Win)",
            command=self._open_win_app_volume,
            radius=8,
            height=24,
            font=FONTS["micro_bold"],
            bg_normal=COLORS["bg_input"],
            fg_normal=COLORS["text_secondary"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_control"],
        ).grid(row=0, column=1, sticky="ew", padx=(3, 0))

        prefs = tk.Frame(body, bg=COLORS["bg_card"])
        prefs.pack(fill="x", pady=(7, 0))

        self.autostart_toggle = RoundedToggle(
            prefs,
            value=is_autostart_enabled(),
            on_color=COLORS["accent_cyan"],
            command=self._on_autostart_toggled,
            parent_bg=COLORS["bg_card"],
        )
        self.autostart_toggle.pack(side="left")
        tk.Label(
            prefs,
            text="Inicio automático",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(side="left", padx=(6, 10))

        self.tray_toggle = RoundedToggle(
            prefs,
            value=bool(self.settings.get("minimize_to_tray", True)),
            on_color=COLORS["accent_cyan"],
            command=self._on_minimize_tray_toggled,
            parent_bg=COLORS["bg_card"],
        )
        self.tray_toggle.pack(side="left")
        tk.Label(
            prefs,
            text="Bandeja",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(side="left", padx=(6, 0))

        self.diag_btn = RoundedButton(
            prefs,
            text="Diagnóstico",
            command=self._show_diagnostics_dialog,
            bg_normal=get_color("bg_control"),
            fg_normal=get_color("accent_cyan"),
            bg_hover=get_color("bg_control_hover"),
            radius=8,
            height=26,
            padx=10,
            parent_bg=get_color("bg_card"),
            font=get_font("small_bold"),
        )
        self.diag_btn.pack(side="right", padx=(4, 0))

        self.diag_feedback_lbl = tk.Label(
            body,
            text="",
            bg=COLORS["bg_card"],
            fg=COLORS["text_secondary"],
            font=FONTS["small"],
            anchor="w",
            justify="left",
            wraplength=320,
        )
        self.diag_feedback_lbl.pack(fill="x", pady=(5, 0))
        body.bind("<Configure>", lambda ev: self.diag_feedback_lbl.configure(wraplength=max(230, int(ev.width) - 8)))

    def _build_dual_tab(self, body: Any) -> None:
        dual_cfg = self.settings.get("dual_output") or {}

        hdr = tk.Frame(body, bg=COLORS["bg_card"])
        hdr.pack(fill="x", pady=(0, 6))
        self.dual_enable_toggle = RoundedToggle(
            hdr,
            value=bool(dual_cfg.get("enabled", False)),
            on_color=COLORS["accent_purple"],
            command=self._on_dual_enabled_toggled,
            parent_bg=COLORS["bg_card"],
        )
        self.dual_enable_toggle.pack(side="left")
        tk.Label(
            hdr,
            text="Salida Dual Sincronizada (Bocina A + B)",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["body_bold"],
        ).pack(side="left", padx=(8, 0))

        self.dual_state_badge = RoundedPillBadge(
            hdr,
            text="APAGADO",
            bg_pill=COLORS["bg_control"],
            fg_pill=COLORS["text_muted"],
            height=22,
            min_width=84,
            font=FONTS["mono_micro"],
            parent_bg=COLORS["bg_card"],
        )
        self.dual_state_badge.pack(side="right")

        tk.Label(
            body,
            text="Bocina Secundaria (B):",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            anchor="w",
        ).pack(fill="x")
        sec_shell = RoundedCard(
            body,
            radius=9,
            fill=COLORS["bg_input"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_card"],
            padding=(4, 2),
            auto_height=False,
            height=30,
        )
        sec_shell.pack(fill="x", pady=(2, 6))
        self.secondary_combo = ttk.Combobox(
            sec_shell.body,
            textvariable=self.secondary_device_var,
            state="readonly",
            style="Dark.TCombobox",
        )
        self.secondary_combo.pack(fill="both", expand=True)
        self.secondary_combo.bind("<<ComboboxSelected>>", self._on_secondary_device_selected)

        delay_hdr = tk.Frame(body, bg=COLORS["bg_card"])
        delay_hdr.pack(fill="x")
        tk.Label(
            delay_hdr,
            text="Alineación sin eco (Delay):",
            bg=COLORS["bg_card"],
            fg=COLORS["text_secondary"],
            font=FONTS["small"],
        ).pack(side="left")
        self.dual_delay_lbl = tk.Label(
            delay_hdr,
            text=f"{float(dual_cfg.get('delay_ms', 0.0)):.1f} ms en A",
            bg=COLORS["bg_card"],
            fg=COLORS["accent_purple_text"],
            font=FONTS["mono_bold"],
        )
        self.dual_delay_lbl.pack(side="right")

        self.dual_delay_slider = ModernSlider(
            body,
            orient="horizontal",
            min_val=0.0,
            max_val=400.0,
            step=0.5,
            wheel_step=1.0,
            value=float(dual_cfg.get("delay_ms", 0.0)),
            height=24,
            active_color=COLORS["accent_purple"],
            hover_color=COLORS["accent_purple_hover"],
            command=self._on_dual_delay_changed,
            on_double_click=lambda: self.dual_delay_slider.set(0.0, trigger=True),
            value_formatter=lambda v: f"{v:.1f} ms",
            parent_bg=COLORS["bg_card"],
        )
        self.dual_delay_slider.pack(fill="x", pady=(2, 5))

        self.dual_target_seg = SegmentedControl(
            body,
            options=[("A", "Retrasar A (Cable)"), ("B", "Retrasar B")],
            selected_key=str(dual_cfg.get("delay_target") or "A"),
            command=self._on_dual_target_changed,
            height=26,
            radius=8,
            active_bg=COLORS["accent_purple"],
            active_fg=COLORS["text_primary"],
            parent_bg=COLORS["bg_card"],
        )
        self.dual_target_seg.pack(fill="x", pady=(0, 6))

        cal_row = tk.Frame(body, bg=COLORS["bg_card"])
        cal_row.pack(fill="x", pady=(0, 6))
        for c in range(3):
            cal_row.columnconfigure(c, weight=1, uniform="dual_cal")

        RoundedButton(
            cal_row,
            text="Auto-Calibrar",
            command=self._auto_calibrate_dual,
            radius=8,
            height=26,
            font=FONTS["small"],
            parent_bg=COLORS["bg_card"],
        ).grid(row=0, column=0, sticky="ew", padx=(0, 3))

        self.dual_pulse_btn = RoundedButton(
            cal_row,
            text="Pulso 10 s",
            command=self._run_dual_sync_pulse,
            radius=8,
            height=26,
            font=get_font("small_bold"),
            bg_normal=COLORS["accent_purple_bg"],
            fg_normal=COLORS["accent_purple_text"],
            border_color="#4C1D95",
            parent_bg=COLORS["bg_card"],
        )
        self.dual_pulse_btn.grid(row=0, column=1, sticky="ew", padx=2)

        RoundedButton(
            cal_row,
            text="Guardar Pareja",
            command=self._save_dual_pair,
            radius=8,
            height=26,
            font=FONTS["small"],
            parent_bg=COLORS["bg_card"],
        ).grid(row=0, column=2, sticky="ew", padx=(3, 0))

        self.dual_spatial_seg = SegmentedControl(
            body,
            options=[
                ("dual_stereo", "Dual Estéreo"),
                ("dual_mono", "Dual Mono"),
                ("stereo_pair_lr", "Par L / R"),
            ],
            selected_key=str(dual_cfg.get("spatial_mode") or "dual_stereo"),
            command=self._on_dual_spatial_changed,
            height=26,
            radius=8,
            active_bg=COLORS["accent_purple"],
            active_fg=COLORS["text_primary"],
            parent_bg=COLORS["bg_card"],
        )
        self.dual_spatial_seg.pack(fill="x", pady=(0, 6))

        trims = tk.Frame(body, bg=COLORS["bg_card"])
        trims.pack(fill="x", pady=(0, 5))
        trims.columnconfigure(0, weight=1)
        trims.columnconfigure(1, weight=1)

        ta_col = tk.Frame(trims, bg=COLORS["bg_card"])
        ta_col.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        ta_h = tk.Frame(ta_col, bg=COLORS["bg_card"])
        ta_h.pack(fill="x")
        tk.Label(ta_h, text="Nivel A:", bg=COLORS["bg_card"], fg=COLORS["text_muted"], font=FONTS["micro"]).pack(side="left")
        self.trim_a_lbl = tk.Label(ta_h, text=f"{float(dual_cfg.get('trim_a_db', 0.0)):.1f} dB", bg=COLORS["bg_card"], fg=COLORS["accent_cyan"], font=FONTS["mono_micro"])
        self.trim_a_lbl.pack(side="right")
        self.trim_a_slider = ModernSlider(
            ta_col,
            orient="horizontal",
            min_val=-12.0,
            max_val=0.0,
            step=0.5,
            value=float(dual_cfg.get("trim_a_db", 0.0)),
            height=22,
            command=self._on_dual_trim_a_changed,
            value_formatter=lambda v: f"{v:.1f} dB",
            parent_bg=COLORS["bg_card"],
        )
        self.trim_a_slider.pack(fill="x")

        tb_col = tk.Frame(trims, bg=COLORS["bg_card"])
        tb_col.grid(row=0, column=1, sticky="ew", padx=(4, 0))
        tb_h = tk.Frame(tb_col, bg=COLORS["bg_card"])
        tb_h.pack(fill="x")
        tk.Label(tb_h, text="Nivel B:", bg=COLORS["bg_card"], fg=COLORS["text_muted"], font=FONTS["micro"]).pack(side="left")
        self.trim_b_lbl = tk.Label(tb_h, text=f"{float(dual_cfg.get('trim_b_db', 0.0)):.1f} dB", bg=COLORS["bg_card"], fg=COLORS["accent_purple_text"], font=FONTS["mono_micro"])
        self.trim_b_lbl.pack(side="right")
        self.trim_b_slider = ModernSlider(
            tb_col,
            orient="horizontal",
            min_val=-12.0,
            max_val=0.0,
            step=0.5,
            value=float(dual_cfg.get("trim_b_db", 0.0)),
            height=22,
            active_color=COLORS["accent_purple"],
            command=self._on_dual_trim_b_changed,
            value_formatter=lambda v: f"{v:.1f} dB",
            parent_bg=COLORS["bg_card"],
        )
        self.trim_b_slider.pack(fill="x")

        drift_row = tk.Frame(body, bg=COLORS["bg_card"])
        drift_row.pack(fill="x", pady=(2, 5))
        self.drift_lock_toggle = RoundedToggle(
            drift_row,
            value=bool(dual_cfg.get("drift_lock_enabled", True)),
            on_color=COLORS["accent_purple"],
            command=self._on_drift_lock_toggled,
            parent_bg=COLORS["bg_card"],
        )
        self.drift_lock_toggle.pack(side="left")
        tk.Label(
            drift_row,
            text="Clock Drift Lock (±0.15 %)",
            bg=COLORS["bg_card"],
            fg=COLORS["text_secondary"],
            font=FONTS["small"],
        ).pack(side="left", padx=(6, 0))
        self.drift_telemetry_lbl = tk.Label(
            drift_row,
            text="0.0 ppm",
            bg=COLORS["bg_card"],
            fg=COLORS["accent_purple_text"],
            font=FONTS["mono_micro"],
        )
        self.drift_telemetry_lbl.pack(side="right")

        ind_row = tk.Frame(body, bg=COLORS["bg_card"])
        ind_row.pack(fill="x", pady=(0, 4))
        self.dual_indep_toggle = RoundedToggle(
            ind_row,
            value=bool(dual_cfg.get("independent_eq", False)),
            on_color=COLORS["accent_purple"],
            command=self._on_dual_indep_toggled,
            parent_bg=COLORS["bg_card"],
        )
        self.dual_indep_toggle.pack(side="left")
        tk.Label(
            ind_row,
            text="EQ independiente para Bocina B",
            bg=COLORS["bg_card"],
            fg=COLORS["text_secondary"],
            font=FONTS["small"],
        ).pack(side="left", padx=(6, 0))

        self.dual_b_panel = tk.Frame(body, bg=COLORS["bg_card"])
        self.speaker_b_combo = ttk.Combobox(
            self.dual_b_panel,
            textvariable=self.speaker_b_var,
            state="readonly",
            style="Dark.TCombobox",
        )
        self.speaker_b_combo.pack(fill="x", pady=(0, 3))
        self.speaker_b_combo.bind("<<ComboboxSelected>>", self._on_dual_b_eq_changed)

        b_sub = tk.Frame(self.dual_b_panel, bg=COLORS["bg_card"])
        b_sub.pack(fill="x")
        b_sub.columnconfigure(0, weight=1)
        b_sub.columnconfigure(1, weight=1)
        self.preset_b_combo = ttk.Combobox(
            b_sub,
            textvariable=self.preset_b_var,
            state="readonly",
            style="Dark.TCombobox",
        )
        self.preset_b_combo.grid(row=0, column=0, sticky="ew", padx=(0, 3))
        self.preset_b_combo.bind("<<ComboboxSelected>>", self._on_dual_b_eq_changed)

        self.placement_b_combo = ttk.Combobox(
            b_sub,
            textvariable=self.placement_b_var,
            state="readonly",
            style="Dark.TCombobox",
        )
        self.placement_b_combo.grid(row=0, column=1, sticky="ew", padx=(3, 0))
        self.placement_b_combo.bind("<<ComboboxSelected>>", self._on_dual_b_eq_changed)

        self.dual_feedback_lbl = tk.Label(
            body,
            text="",
            bg=COLORS["bg_card"],
            fg=COLORS["accent_amber_text"],
            font=FONTS["small"],
            anchor="w",
            wraplength=320,
        )
        self.dual_feedback_lbl.pack(fill="x", pady=(3, 0))
        self._toggle_dual_b_panel_visibility(bool(dual_cfg.get("independent_eq", False)))

    def _build_channel_sleep_tab(self, body: Any) -> None:
        tk.Label(
            body,
            text="Enrutamiento de Canal y Fase (L/R)",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["body_bold"],
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        mono_row = tk.Frame(body, bg=COLORS["bg_card"])
        mono_row.pack(fill="x", pady=(0, 6))
        self.mono_toggle = RoundedToggle(
            mono_row,
            value=bool(self.settings.get("mono_mode", False)),
            on_color=COLORS["accent_cyan"],
            command=self._on_mono_toggled,
            parent_bg=COLORS["bg_card"],
        )
        self.mono_toggle.pack(side="left")
        tk.Label(
            mono_row,
            text="Downmix Mono Seguro (-3 dB)",
            bg=COLORS["bg_card"],
            fg=COLORS["text_secondary"],
            font=FONTS["small"],
        ).pack(side="left", padx=(6, 0))
        self.mono_rec_badge = RoundedPillBadge(
            mono_row,
            text="MONO REC.",
            bg_pill=COLORS["accent_amber_bg"],
            fg_pill=COLORS["accent_amber_text"],
            height=20,
            min_width=76,
            font=FONTS["mono_micro"],
            parent_bg=COLORS["bg_card"],
        )

        bal_hdr = tk.Frame(body, bg=COLORS["bg_card"])
        bal_hdr.pack(fill="x")
        tk.Label(bal_hdr, text="Balance Estéreo L / R:", bg=COLORS["bg_card"], fg=COLORS["text_muted"], font=FONTS["small"]).pack(side="left")
        self.balance_lbl = tk.Label(bal_hdr, text="Centro", bg=COLORS["bg_card"], fg=COLORS["accent_cyan"], font=FONTS["mono_small"])
        self.balance_lbl.pack(side="right")
        self.balance_slider = ModernSlider(
            body,
            orient="horizontal",
            min_val=-1.0,
            max_val=1.0,
            step=0.05,
            wheel_step=0.05,
            value=float(self.settings.get("balance_lr", 0.0)),
            bipolar=True,
            height=24,
            command=self._on_balance_changed,
            on_double_click=lambda: self.balance_slider.set(0.0, trigger=True),
            value_formatter=lambda v: "Centro" if abs(v) < 0.02 else f"{v:+.2f}",
            parent_bg=COLORS["bg_card"],
        )
        self.balance_slider.pack(fill="x", pady=(2, 6))

        swap_row = tk.Frame(body, bg=COLORS["bg_card"])
        swap_row.pack(fill="x", pady=(0, 5))
        self.swap_lr_toggle = RoundedToggle(
            swap_row,
            value=bool(self.settings.get("swap_lr", False)),
            on_color=COLORS["accent_cyan"],
            command=self._on_swap_lr_toggled,
            parent_bg=COLORS["bg_card"],
        )
        self.swap_lr_toggle.pack(side="left")
        tk.Label(swap_row, text="Intercambiar canales L ↔ R", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small"]).pack(side="left", padx=(6, 0))

        pol_row = tk.Frame(body, bg=COLORS["bg_card"])
        pol_row.pack(fill="x", pady=(0, 10))
        self.pol_l_toggle = RoundedToggle(
            pol_row,
            value=bool(self.settings.get("invert_left", False)),
            on_color=COLORS["accent_rose"],
            command=self._on_pol_l_toggled,
            parent_bg=COLORS["bg_card"],
        )
        self.pol_l_toggle.pack(side="left")
        tk.Label(pol_row, text="180° L", bg=COLORS["bg_card"], fg=COLORS["text_muted"], font=FONTS["small"]).pack(side="left", padx=(6, 14))

        self.pol_r_toggle = RoundedToggle(
            pol_row,
            value=bool(self.settings.get("invert_right", False)),
            on_color=COLORS["accent_rose"],
            command=self._on_pol_r_toggled,
            parent_bg=COLORS["bg_card"],
        )
        self.pol_r_toggle.pack(side="left")
        tk.Label(pol_row, text="180° R", bg=COLORS["bg_card"], fg=COLORS["text_muted"], font=FONTS["small"]).pack(side="left", padx=(6, 0))

        # Temporizador de Sueño con fade-out de 5 s
        sleep_hdr = tk.Frame(body, bg=COLORS["bg_card"])
        sleep_hdr.pack(fill="x", pady=(4, 5))
        tk.Label(
            sleep_hdr,
            text="Temporizador de Sueño (Fade-out 5 s)",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["body_bold"],
        ).pack(side="left")
        self.sleep_countdown_lbl = tk.Label(
            sleep_hdr,
            text="Inactivo",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["mono_small"],
        )
        self.sleep_countdown_lbl.pack(side="right")

        sleep_grid = tk.Frame(body, bg=COLORS["bg_card"])
        sleep_grid.pack(fill="x")
        for col_idx in range(6):
            sleep_grid.columnconfigure(col_idx, weight=1, uniform="sleep_btns")
        for col_idx, mins in enumerate((15, 30, 45, 60, 90)):
            RoundedButton(
                sleep_grid,
                text=f"{mins}m",
                command=lambda m=mins: self._start_sleep_timer(m),
                radius=8,
                height=26,
                font=FONTS["mono_small"],
                parent_bg=COLORS["bg_card"],
            ).grid(row=0, column=col_idx, sticky="ew", padx=2)
        RoundedButton(
            sleep_grid,
            text="Off",
            command=self._cancel_sleep_timer,
            radius=8,
            height=26,
            font=FONTS["small"],
            bg_normal=COLORS["accent_rose_bg"],
            fg_normal=COLORS["accent_rose_text"],
            border_color="#531C34",
            parent_bg=COLORS["bg_card"],
        ).grid(row=0, column=5, sticky="ew", padx=(2, 0))

    # ------------------------------------------------------------------
    # Columna Derecha (66 %)
    # ------------------------------------------------------------------
    def _build_monitor_card(self, parent: Any) -> None:
        card = RoundedCard(
            parent,
            radius=16,
            fill=COLORS["bg_card"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_app"],
            padding=(14, 12),
            auto_height=False,
            height=260,
        )
        card.grid(row=0, column=0, sticky="nsew", pady=(0, 10))
        body = card.body

        hdr = tk.Frame(body, bg=COLORS["bg_card"])
        hdr.pack(fill="x", pady=(0, 8))

        tk.Label(
            hdr,
            text="Monitor Acústico + RTA FFT",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
        ).pack(side="left")

        rta_wrap = tk.Frame(hdr, bg=COLORS["bg_card"])
        rta_wrap.pack(side="left", padx=(12, 0))
        self.rta_toggle = RoundedToggle(
            rta_wrap,
            value=bool(self.settings.get("rta_enabled", True)),
            on_color=COLORS["accent_cyan"],
            command=self._on_rta_toggled,
            parent_bg=COLORS["bg_card"],
        )
        self.rta_toggle.pack(side="left")
        tk.Label(
            rta_wrap,
            text="RTA en vivo",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(side="left", padx=(5, 0))

        metrics = tk.Frame(hdr, bg=COLORS["bg_card"])
        metrics.pack(side="right")

        self.metric_delta_badge = RoundedPillBadge(
            metrics,
            text="EQ Δ: en espera",
            bg_pill=COLORS["bg_control"],
            fg_pill=COLORS["text_muted"],
            border_color=COLORS["border_subtle"],
            radius=11,
            height=26,
            min_width=126,
            parent_bg=COLORS["bg_card"],
        )
        self.metric_delta_badge.pack(side="right", padx=(6, 0))

        self.metric_peak_badge = RoundedPillBadge(
            metrics,
            text="Pico Máx: +0.0 dB",
            bg_pill=COLORS["accent_cyan_bg"],
            fg_pill=COLORS["accent_cyan"],
            border_color="#1A4463",
            radius=11,
            height=26,
            min_width=130,
            parent_bg=COLORS["bg_card"],
        )
        self.metric_peak_badge.pack(side="right", padx=(6, 0))

        self.metric_hpf_badge = RoundedPillBadge(
            metrics,
            text="Corte HPF: 100 Hz",
            bg_pill=COLORS["accent_rose_bg"],
            fg_pill=COLORS["accent_rose_text"],
            border_color="#531C34",
            radius=11,
            height=26,
            min_width=130,
            parent_bg=COLORS["bg_card"],
        )
        self.metric_hpf_badge.pack(side="right", padx=(6, 0))

        self.metric_pregain_badge = RoundedPillBadge(
            metrics,
            text="Pre-Ganancia: -3.0 dB",
            bg_pill=COLORS["accent_green_bg"],
            fg_pill=COLORS["accent_green_text"],
            border_color="#14492E",
            radius=11,
            height=26,
            min_width=150,
            parent_bg=COLORS["bg_card"],
        )
        self.metric_pregain_badge.pack(side="right")

        self.compare_banner_lbl = tk.Label(
            body,
            text="",
            bg=COLORS["bg_card"],
            fg=COLORS["accent_amber_text"],
            font=FONTS["small"],
            anchor="w",
        )

        self.curve_canvas = FrequencyCurveCanvas(
            body,
            height=208,
            parent_bg=COLORS["bg_card"],
            on_band_drag=self._on_band_slider_moved,
            on_band_double_click=self._reset_single_band,
        )
        self.curve_canvas.pack(fill="both", expand=True)

    def _build_eq_card(self, parent: Any) -> None:
        card = RoundedCard(
            parent,
            radius=16,
            fill=COLORS["bg_card"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_app"],
            padding=(14, 12),
            auto_height=False,
            height=264,
        )
        card.grid(row=1, column=0, sticky="nsew", pady=(0, 10))
        body = card.body

        hdr = tk.Frame(body, bg=COLORS["bg_card"])
        hdr.pack(fill="x", pady=(0, 6))

        tk.Label(
            hdr,
            text="Ecualizador 10 Bandas ISO",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
        ).pack(side="left")

        tk.Label(
            hdr,
            text="Arrastra puntos o faders · Doble clic: 0 dB",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(side="left", padx=(10, 0))

        actions = tk.Frame(hdr, bg=COLORS["bg_card"])
        actions.pack(side="right")

        RoundedButton(
            actions,
            text="Restablecer",
            command=self._reset_eq_and_effects,
            radius=9,
            height=28,
            width=96,
            font=FONTS["small"],
            parent_bg=COLORS["bg_card"],
        ).pack(side="right")

        self.saved_profiles_combo = ttk.Combobox(
            actions,
            state="readonly",
            style="Dark.TCombobox",
            width=14,
        )
        self.saved_profiles_combo.pack(side="right", padx=(6, 6))

        RoundedButton(
            actions,
            text="Cargar",
            command=self._load_selected_profile,
            radius=8,
            height=28,
            width=60,
            font=FONTS["small"],
            parent_bg=COLORS["bg_card"],
        ).pack(side="right", padx=(4, 0))

        RoundedButton(
            actions,
            text="Guardar",
            command=self._save_custom_profile,
            radius=8,
            height=28,
            width=66,
            font=FONTS["small"],
            parent_bg=COLORS["bg_card"],
        ).pack(side="right", padx=(6, 0))

        self.profile_name_box = RoundedEntryBox(
            actions,
            textvariable=self.profile_name_var,
            radius=8,
            height=28,
            width=116,
            bg_input=COLORS["bg_input"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_card"],
        )
        self.profile_name_box.pack(side="right")

        # Barra compacta de Filtros Notch + Asistente de Resonancias
        notch_bar = tk.Frame(body, bg=COLORS["bg_card"])
        notch_bar.pack(fill="x", pady=(0, 6))

        RoundedButton(
            notch_bar,
            text="Asistente Resonancias (3 pasos)",
            command=self._open_calibration_wizard,
            radius=8,
            height=26,
            width=215,
            font=get_font("small_bold"),
            bg_normal=COLORS["accent_rose_bg"],
            bg_hover="#4A172F",
            fg_normal=COLORS["accent_rose_text"],
            border_color="#531C34",
            parent_bg=COLORS["bg_card"],
        ).pack(side="right")

        self.notch_chips_frame = tk.Frame(notch_bar, bg=COLORS["bg_card"])
        self.notch_chips_frame.pack(side="left", fill="x", expand=True)

        grid = tk.Frame(body, bg=COLORS["bg_card"])
        grid.pack(fill="both", expand=True)
        grid.rowconfigure(0, weight=1)

        for idx, hz in enumerate(ISO_BANDS_HZ):
            grid.columnconfigure(idx, weight=1, uniform="eq_bands")
            col = tk.Frame(grid, bg=COLORS["bg_card"])
            col.grid(row=0, column=idx, sticky="nsew", padx=3)

            db_lbl = tk.Label(
                col,
                text="+0.0",
                bg=COLORS["bg_card"],
                fg=COLORS["accent_cyan"],
                font=FONTS["mono_bold"],
            )
            db_lbl.pack(pady=(0, 4))

            slider = ModernSlider(
                col,
                orient="vertical",
                min_val=-12.0,
                max_val=12.0,
                step=0.5,
                wheel_step=0.5,
                value=0.0,
                bipolar=True,
                width=40,
                height=150,
                command=lambda val, i=idx: self._on_band_slider_moved(i, val),
                on_double_click=lambda i=idx: self._reset_single_band(i),
                value_formatter=lambda v, f=hz: f"{_format_freq_compact(f)} Hz: {v:+.1f} dB",
                parent_bg=COLORS["bg_card"],
            )
            slider.pack(fill="y", expand=True)

            hz_lbl = tk.Label(
                col,
                text=_format_freq_compact(hz),
                bg=COLORS["bg_card"],
                fg=COLORS["text_muted"],
                font=FONTS["mono_small"],
            )
            hz_lbl.pack(pady=(4, 0))

            self.band_sliders.append(slider)
            self.band_db_labels.append(db_lbl)

    def _build_effects_card(self, parent: Any) -> None:
        card = RoundedCard(
            parent,
            radius=16,
            fill=COLORS["bg_card"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_app"],
            padding=(14, 12),
            auto_height=True,
        )
        card.grid(row=2, column=0, sticky="ew")
        body = card.body

        cols = tk.Frame(body, bg=COLORS["bg_card"])
        cols.pack(fill="x")
        for c_idx in range(4):
            cols.columnconfigure(c_idx, weight=1, uniform="fx_blocks")

        # Bloque 1: Refuerzo de Bajos Seguro (%)
        b1_card = RoundedCard(
            cols,
            radius=12,
            fill=COLORS["bg_control"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_card"],
            padding=(10, 9),
            auto_height=True,
        )
        b1_card.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        b1_hdr = tk.Frame(b1_card.body, bg=COLORS["bg_control"])
        b1_hdr.pack(fill="x")
        tk.Label(b1_hdr, text="Bajos Seguros", bg=COLORS["bg_control"], fg=COLORS["text_primary"], font=FONTS["body_bold"]).pack(side="left")
        self.bass_val_lbl = tk.Label(b1_hdr, text="0%", bg=COLORS["bg_control"], fg=COLORS["accent_cyan"], font=FONTS["mono_val"])
        self.bass_val_lbl.pack(side="right")
        self.bass_slider = ModernSlider(
            b1_card.body,
            orient="horizontal",
            min_val=0.0,
            max_val=100.0,
            step=5.0,
            wheel_step=5.0,
            value=float(self.settings.get("bass_boost_pct", 0)),
            height=26,
            command=self._on_bass_boost_changed,
            on_double_click=lambda: self.bass_slider.set(0.0, trigger=True),
            value_formatter=lambda v: f"{v:.0f}%",
            parent_bg=COLORS["bg_control"],
        )
        self.bass_slider.pack(fill="x", pady=(4, 2))
        self.bass_sub_lbl = tk.Label(b1_card.body, text="", bg=COLORS["bg_control"], fg=COLORS["text_muted"], font=FONTS["small"], anchor="w")
        self.bass_sub_lbl.pack(fill="x")

        # Bloque 2: Claridad Vocal (%)
        b2_card = RoundedCard(
            cols,
            radius=12,
            fill=COLORS["bg_control"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_card"],
            padding=(10, 9),
            auto_height=True,
        )
        b2_card.grid(row=0, column=1, sticky="nsew", padx=3)
        b2_hdr = tk.Frame(b2_card.body, bg=COLORS["bg_control"])
        b2_hdr.pack(fill="x")
        tk.Label(b2_hdr, text="Claridad Vocal", bg=COLORS["bg_control"], fg=COLORS["text_primary"], font=FONTS["body_bold"]).pack(side="left")
        self.vocal_val_lbl = tk.Label(b2_hdr, text="0%", bg=COLORS["bg_control"], fg=COLORS["accent_cyan"], font=FONTS["mono_val"])
        self.vocal_val_lbl.pack(side="right")
        self.vocal_slider = ModernSlider(
            b2_card.body,
            orient="horizontal",
            min_val=0.0,
            max_val=100.0,
            step=5.0,
            wheel_step=5.0,
            value=float(self.settings.get("vocal_clarity_pct", 0)),
            height=26,
            command=self._on_vocal_clarity_changed,
            on_double_click=lambda: self.vocal_slider.set(0.0, trigger=True),
            value_formatter=lambda v: f"{v:.0f}%",
            parent_bg=COLORS["bg_control"],
        )
        self.vocal_slider.pack(fill="x", pady=(4, 2))
        self.vocal_sub_lbl = tk.Label(b2_card.body, text="", bg=COLORS["bg_control"], fg=COLORS["text_muted"], font=FONTS["small"], anchor="w")
        self.vocal_sub_lbl.pack(fill="x")

        # Bloque 3: Sonoridad Segura (%)
        b3_card = RoundedCard(
            cols,
            radius=12,
            fill=COLORS["bg_control"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_card"],
            padding=(10, 9),
            auto_height=True,
        )
        b3_card.grid(row=0, column=2, sticky="nsew", padx=3)
        b3_hdr = tk.Frame(b3_card.body, bg=COLORS["bg_control"])
        b3_hdr.pack(fill="x")
        tk.Label(b3_hdr, text="Sonoridad Segura", bg=COLORS["bg_control"], fg=COLORS["text_primary"], font=FONTS["body_bold"]).pack(side="left")
        self.loud_val_lbl = tk.Label(b3_hdr, text="0%", bg=COLORS["bg_control"], fg=COLORS["accent_green_text"], font=FONTS["mono_val"])
        self.loud_val_lbl.pack(side="right")
        self.loud_slider = ModernSlider(
            b3_card.body,
            orient="horizontal",
            min_val=0.0,
            max_val=100.0,
            step=5.0,
            wheel_step=5.0,
            value=float(self.settings.get("safe_loudness_pct", 0)),
            height=26,
            active_color=COLORS["accent_green"],
            command=self._on_safe_loudness_changed,
            on_double_click=lambda: self.loud_slider.set(0.0, trigger=True),
            value_formatter=lambda v: f"{v:.0f}%",
            parent_bg=COLORS["bg_control"],
        )
        self.loud_slider.pack(fill="x", pady=(4, 2))
        self.loud_sub_lbl = tk.Label(b3_card.body, text="", bg=COLORS["bg_control"], fg=COLORS["text_muted"], font=FONTS["small"], anchor="w")
        self.loud_sub_lbl.pack(fill="x")

        # Bloque 4: HPF + Limitador Anti-Clipping
        b4_card = RoundedCard(
            cols,
            radius=12,
            fill=COLORS["bg_control"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_card"],
            padding=(10, 9),
            auto_height=True,
        )
        b4_card.grid(row=0, column=3, sticky="nsew", padx=(5, 0))

        row_hpf = tk.Frame(b4_card.body, bg=COLORS["bg_control"])
        row_hpf.pack(fill="x", pady=(1, 7))
        hpf_txt = tk.Frame(row_hpf, bg=COLORS["bg_control"])
        hpf_txt.pack(side="left", fill="x", expand=True)
        tk.Label(hpf_txt, text="HPF 24 dB/oct", bg=COLORS["bg_control"], fg=COLORS["text_primary"], font=FONTS["body_bold"], anchor="w").pack(anchor="w")
        self.hpf_sub_lbl = tk.Label(hpf_txt, text="Corte 100 Hz", bg=COLORS["bg_control"], fg=COLORS["accent_rose_text"], font=FONTS["mono_small"], anchor="w")
        self.hpf_sub_lbl.pack(anchor="w")
        self.hpf_toggle = RoundedToggle(
            row_hpf,
            value=bool(self.settings.get("hpf_enabled", True)),
            on_color=COLORS["accent_cyan"],
            command=self._on_hpf_toggled,
            parent_bg=COLORS["bg_control"],
        )
        self.hpf_toggle.pack(side="right", padx=(6, 0))

        row_lim = tk.Frame(b4_card.body, bg=COLORS["bg_control"])
        row_lim.pack(fill="x")
        lim_txt = tk.Frame(row_lim, bg=COLORS["bg_control"])
        lim_txt.pack(side="left", fill="x", expand=True)
        tk.Label(lim_txt, text="Limitador Pico", bg=COLORS["bg_control"], fg=COLORS["text_primary"], font=FONTS["body_bold"], anchor="w").pack(anchor="w")
        self.lim_sub_lbl = tk.Label(lim_txt, text="Techo -3.0 dBFS", bg=COLORS["bg_control"], fg=COLORS["accent_green_text"], font=FONTS["mono_small"], anchor="w")
        self.lim_sub_lbl.pack(anchor="w")
        self.limiter_toggle = RoundedToggle(
            row_lim,
            value=bool(self.settings.get("limiter_enabled", True)),
            on_color=COLORS["accent_green"],
            command=self._on_limiter_toggled,
            parent_bg=COLORS["bg_control"],
        )
        self.limiter_toggle.pack(side="right", padx=(6, 0))

    # ------------------------------------------------------------------
    # Audio Nativo WASAPI, Auto-Perfil por Bocina y Salida Dual A+B
    # ------------------------------------------------------------------
    def _refresh_audio_devices(
        self,
        restart_engine: bool = True,
        force_refresh: bool = False,
    ) -> None:
        was_running = bool(force_refresh and restart_engine and self.audio_engine.is_running)
        if was_running:
            try:
                self.audio_engine.stop()
            except Exception as stop_exc:
                log_audio(f"Advertencia deteniendo motor antes de actualizar dispositivos: {stop_exc}", "WARN")

        try:
            if force_refresh:
                refresh_wasapi_device_cache(force_refresh=True)
            self._output_devices = list_output_devices(force_refresh=False)
            self._input_devices = list_input_devices(include_loopbacks=True, force_refresh=False)
            self._last_device_sig = compute_device_signature(force_refresh=False)
        except Exception as exc:
            log_audio(f"Error enumerando dispositivos WASAPI en interfaz: {exc}", "ERROR", exc_info=True)
            if self._widget_alive(getattr(self, "diag_feedback_lbl", None)):
                self.diag_feedback_lbl.configure(text=f"Error listando audio: {exc}")
            if was_running:
                self.audio_engine.start()
            return

        selected_primary: AudioDeviceInfo | None = None
        physical_outputs = [d for d in self._output_devices if is_physical_output_device(d)]
        dev_cls = str(self.settings.get("active_device_class") or "speaker")
        if self._output_devices:
            out_labels = [d.label for d in self._output_devices]
            self.output_combo.configure(values=out_labels)
            saved_out = str(self.settings.get("output_device_name", "")).strip().lower()
            if saved_out:
                candidate = next(
                    (d for d in self._output_devices if d.name.lower() == saved_out),
                    None,
                )
                if candidate is not None and (
                    is_physical_output_device(candidate)
                    or self._manual_output_override
                    or not physical_outputs
                ):
                    selected_primary = candidate
            if selected_primary is None:
                selected_primary = (
                    select_physical_output_for_mode(dev_cls, outputs=self._output_devices)
                    or (physical_outputs[0] if physical_outputs else self._output_devices[0])
                )
            self.output_device_var.set(selected_primary.label)
            self.settings["output_device_name"] = selected_primary.name
        else:
            self.output_combo.configure(values=["Sin bocinas físicas WASAPI activas"])
            self.output_device_var.set("Sin bocinas físicas WASAPI activas")

        auto_option = "Automático (Loopback predeterminado)"
        if self._input_devices:
            in_labels = [auto_option, *[d.capture_label for d in self._input_devices]]
            self.input_combo.configure(values=in_labels)
            saved_in = str(self.settings.get("input_device_name", "")).strip().lower()
            if not saved_in or saved_in.startswith("automático"):
                self.input_device_var.set(auto_option)
                self.settings["input_device_name"] = ""
            else:
                selected_in = next(
                    (
                        d
                        for d in self._input_devices
                        if d.name.lower() == saved_in or d.capture_label.lower() == saved_in
                    ),
                    None,
                )
                if selected_in is not None:
                    self.input_device_var.set(selected_in.capture_label)
                    self.settings["input_device_name"] = selected_in.name
                else:
                    self.input_device_var.set(auto_option)
                    self.settings["input_device_name"] = ""
        else:
            self.input_combo.configure(values=[auto_option])
            self.input_device_var.set(auto_option)

        # Poblar combo de Bocina Secundaria (B) únicamente con salidas físicas distintas a Bocina A
        sec_none = "Sin bocina secundaria"
        sec_candidates = [
            d
            for d in physical_outputs
            if selected_primary is None or not are_same_physical_endpoint(d, selected_primary)
        ]
        self.secondary_combo.configure(values=[sec_none, *[d.label for d in sec_candidates]])
        dual_cfg = self.settings.get("dual_output") or {}
        saved_sec = str(dual_cfg.get("secondary_device_name") or "").strip().lower()
        sec_match = next((d for d in sec_candidates if d.name.lower() == saved_sec), None) if saved_sec else None
        if sec_match is not None:
            self.secondary_device_var.set(sec_match.label)
            dual_cfg["secondary_device_name"] = sec_match.name
        else:
            self.secondary_device_var.set(sec_none)

        if (
            dev_cls == "headphone"
            and not self._manual_input_override
        ):
            self._ensure_headphone_capture_priority(
                primary_output=selected_primary,
                secondary_output=sec_match,
                restart_engine=False,
            )
        self._update_headphone_bridge_warning()

        if restart_engine:
            self.audio_engine.configure_routing(
                audio_mode="smart_global",
                output_device_name=str(self.settings.get("output_device_name", "")),
                input_device_name=str(self.settings.get("input_device_name", "")),
                device_class=dev_cls,
                restart_if_running=not was_running,
            )
            self._push_dual_config_to_engine(restart_if_running=not was_running)
            if was_running or not self.audio_engine.is_running:
                self.audio_engine.start()

    def _ensure_headphone_capture_priority(
        self,
        primary_output: AudioDeviceInfo | None = None,
        secondary_output: AudioDeviceInfo | None = None,
        restart_engine: bool = False,
    ) -> bool:
        """En pestaña Audífonos prioriza CABLE Input/Output o VoiceMeeter sobre altavoces físicos."""
        if str(self.settings.get("active_device_class") or "speaker") != "headphone":
            return False
        if not self._input_devices:
            return False

        out_a = primary_output or resolve_output_device(str(self.settings.get("output_device_name") or ""))
        dual_cfg = self.settings.get("dual_output") or {}
        out_b = secondary_output or (
            resolve_secondary_output_device(str(dual_cfg.get("secondary_device_name") or ""), primary_device=out_a)
            if (dual_cfg.get("enabled") and dual_cfg.get("secondary_device_name"))
            else None
        )
        vc_dev = find_preferred_virtual_capture_device(
            out_a,
            secondary_output=out_b,
            inputs=self._input_devices,
        )
        if vc_dev is None:
            return False

        current_in = str(self.settings.get("input_device_name") or "").strip()
        if current_in:
            cur_dev = next(
                (d for d in self._input_devices if d.name.lower() == current_in.lower()),
                None,
            )
            if cur_dev is not None and is_virtual_loopback_device(cur_dev):
                return False

        self.settings["input_device_name"] = vc_dev.name
        if hasattr(self, "input_device_var"):
            self.input_device_var.set(vc_dev.capture_label)
        if hasattr(self, "diag_feedback_lbl") and self._widget_alive(self.diag_feedback_lbl):
            self.diag_feedback_lbl.configure(
                text=f"Loopback virtual priorizado automáticamente para Audífonos: {vc_dev.name}"
            )
        if restart_engine:
            self.audio_engine.configure_routing(
                audio_mode="smart_global",
                output_device_name=str(self.settings.get("output_device_name", "")),
                input_device_name=vc_dev.name,
                device_class="headphone",
                restart_if_running=True,
            )
        return True

    def _on_engine_routing_resolved(
        self,
        origin_dev: AudioDeviceInfo | None,
        out_a_dev: AudioDeviceInfo | None,
        out_b_dev: AudioDeviceInfo | None,
        warning_msg: str = "",
    ) -> None:
        """Recibe del motor la ruta WASAPI final resuelta y sincroniza selectores/avisos en la UI."""
        def _apply() -> None:
            if self._closing or not self._widget_alive(self.root):
                return
            self._updating_ui = True
            try:
                if out_a_dev is not None and hasattr(self, "output_device_var"):
                    cur_out = str(self.settings.get("output_device_name") or "").strip().lower()
                    if not cur_out or cur_out != out_a_dev.name.lower():
                        self.settings["output_device_name"] = out_a_dev.name
                    out_vals = tuple(self.output_combo.cget("values") or ()) if hasattr(self, "output_combo") else ()
                    if (not out_vals or out_a_dev.label in out_vals) and self.output_device_var.get() != out_a_dev.label:
                        self.output_device_var.set(out_a_dev.label)

                if origin_dev is not None and hasattr(self, "input_device_var"):
                    saved_in = str(self.settings.get("input_device_name") or "").strip()
                    in_vals = tuple(self.input_combo.cget("values") or ()) if hasattr(self, "input_combo") else ()
                    if saved_in and saved_in.lower() != origin_dev.name.lower():
                        self.settings["input_device_name"] = origin_dev.name
                        if not in_vals or origin_dev.capture_label in in_vals:
                            self.input_device_var.set(origin_dev.capture_label)
                    elif saved_in and self.input_device_var.get() != origin_dev.capture_label:
                        if not in_vals or origin_dev.capture_label in in_vals:
                            self.input_device_var.set(origin_dev.capture_label)

                dual_enabled = bool((self.settings.get("dual_output") or {}).get("enabled", False))
                if dual_enabled and self._widget_alive(getattr(self, "dual_feedback_lbl", None)):
                    if warning_msg:
                        self.dual_feedback_lbl.configure(text=warning_msg)
                    elif out_b_dev is not None:
                        self.dual_feedback_lbl.configure(text="")
                elif warning_msg and self._widget_alive(getattr(self, "diag_feedback_lbl", None)):
                    self.diag_feedback_lbl.configure(text=warning_msg)
            finally:
                self._updating_ui = False
            self._update_headphone_bridge_warning()

        self._safe_ui_call(_apply)

    def _update_headphone_bridge_warning(self) -> None:
        if not hasattr(self, "hp_bridge_note_card") or not hasattr(self, "meter_hdr"):
            return
        dev_cls = str(self.settings.get("active_device_class") or "speaker")
        tel = self.audio_engine.get_telemetry() if hasattr(self, "audio_engine") else {}
        cap_name = str(tel.get("capture_name") or self.settings.get("input_device_name") or "").strip()
        out_name = str(tel.get("output_name") or self.settings.get("output_device_name") or "").strip()
        if not cap_name and self._input_devices:
            cap_name = self._input_devices[0].name
        info = assess_headphone_bridge_routing(
            cap_name,
            out_name,
            device_class=dev_cls,
            inputs=self._input_devices,
            outputs=self._output_devices,
        )
        if info.get("uses_physical_bridge") and info.get("warning_text"):
            self.hp_bridge_note_lbl.configure(text=str(info["warning_text"]))
            if not self.hp_bridge_note_card.winfo_manager():
                self.hp_bridge_note_card.pack(fill="x", pady=(0, 6), before=self.meter_hdr)
        elif self.hp_bridge_note_card.winfo_manager():
            self.hp_bridge_note_card.pack_forget()

    def _open_vb_cable_download(self) -> None:
        ok, msg = open_vb_cable_download()
        if hasattr(self, "diag_feedback_lbl") and self._widget_alive(self.diag_feedback_lbl):
            self.diag_feedback_lbl.configure(text=msg if ok else f"No se pudo abrir descarga: {msg}")

    def _on_output_device_selected(self, _event: Any) -> None:
        chosen_label = self.output_device_var.get()
        dev = next((d for d in self._output_devices if d.label == chosen_label), None)
        if not dev:
            return
        self.settings["output_device_name"] = dev.name
        self._manual_output_override = True

        if bool(self.settings.get("auto_device_profile", True)):
            self._apply_saved_device_profile(dev.name)

        self._load_dual_pair_if_saved()
        self._refresh_audio_devices(restart_engine=False)
        self.audio_engine.configure_routing(
            audio_mode="smart_global",
            output_device_name=dev.name,
            input_device_name=str(self.settings.get("input_device_name", "")),
            device_class=str(self.settings.get("active_device_class") or "speaker"),
            restart_if_running=True,
        )
        self._push_dual_config_to_engine(restart_if_running=True)
        self._update_headphone_bridge_warning()
        self._schedule_settings_save()

    def _apply_saved_device_profile(self, device_name: str) -> None:
        prof = self.device_profile_store.get_profile(device_name)
        if not prof:
            if (
                is_likely_headphone_device(device_name)
                and self.settings.get("active_device_class") != "headphone"
            ):
                self._on_device_class_changed("headphone")
                self.diag_feedback_lbl.configure(
                    text=f"Modo Audífonos sugerido automáticamente para {device_name}"
                )
            return
        self._updating_ui = True
        try:
            self.active_speaker = self.repo.find_speaker_by_id(
                str(prof.get("speaker_id") or self.active_speaker["id"]),
                self.settings.get("custom_speakers"),
            )
            dev_cls = str(
                prof.get("device_class") or self.repo.get_device_class(self.active_speaker)
            )
            self.settings["active_device_class"] = (
                "headphone" if dev_cls == "headphone" else "speaker"
            )
            if self.settings["active_device_class"] == "headphone":
                self.settings["headphone_id"] = self.active_speaker["id"]
                self.settings["headphone_preset_id"] = prof.get("preset_id") or "harman_smooth"
            else:
                self.settings["speaker_id"] = self.active_speaker["id"]
                self.settings["speaker_preset_id"] = prof.get("preset_id") or "flat_target"
            self.settings["preset_id"] = prof.get("preset_id") or "flat_target"
            self.settings["placement_mode"] = prof.get("placement_mode") or "free"
            if prof.get("fit_mode") in FIT_MODES:
                self.settings["fit_mode"] = str(prof["fit_mode"])
            if "crossfeed_enabled" in prof:
                self.settings["crossfeed_enabled"] = bool(prof["crossfeed_enabled"])
            if "sibilance_guard_enabled" in prof:
                self.settings["sibilance_guard_enabled"] = bool(prof["sibilance_guard_enabled"])
            if prof.get("sibilance_guard_hz") is not None:
                self.settings["sibilance_guard_hz"] = float(prof["sibilance_guard_hz"])
            self.settings["mono_mode"] = bool(prof.get("mono_mode", False))
            self.settings["user_offsets_db"] = list(prof.get("user_offsets_db") or [0.0] * 10)[:10]
            self.settings["notch_filters"] = normalize_notch_filters(prof.get("notch_filters"))
            self._sync_preset_grid_for_class()
            self._sync_ui_widgets_from_settings()
            self._populate_speaker_list()
        finally:
            self._updating_ui = False
        self._recalculate_dsp(sync_immediately=False)
        self.diag_feedback_lbl.configure(text=f"Auto-Perfil restaurado para {device_name}")

    def _persist_current_device_profile(self) -> None:
        if not bool(self.settings.get("auto_device_profile", True)):
            return
        dev_name = str(self.settings.get("output_device_name") or "").strip()
        if not dev_name:
            return
        dev_cls = self.repo.get_device_class(self.active_speaker)
        self.device_profile_store.save_profile(
            dev_name,
            {
                "device_class": dev_cls,
                "speaker_id": self.active_speaker["id"],
                "preset_id": self.settings.get("preset_id", "flat_target"),
                "placement_mode": self.settings.get("placement_mode", "free"),
                "fit_mode": self.settings.get("fit_mode", "sealed"),
                "crossfeed_enabled": bool(self.settings.get("crossfeed_enabled", True)),
                "sibilance_guard_enabled": bool(self.settings.get("sibilance_guard_enabled", False)),
                "sibilance_guard_hz": float(self.settings.get("sibilance_guard_hz", 6800.0)),
                "mono_mode": bool(self.settings.get("mono_mode", False)),
                "user_offsets_db": list(self.settings.get("user_offsets_db") or [0.0] * 10),
                "notch_filters": list(self.settings.get("notch_filters") or []),
            },
        )

    def _on_auto_device_profile_toggled(self, enabled: bool) -> None:
        self.settings["auto_device_profile"] = bool(enabled)
        if enabled:
            self._persist_current_device_profile()
        self._schedule_settings_save()

    def _sync_browser_audio_endpoint(self) -> None:
        ok, msg = self.audio_engine.sync_capture_to_browser_endpoint()
        if ok:
            self._manual_input_override = True
            self.settings["input_device_name"] = str(self.audio_engine._input_device_name or "")
            self._refresh_audio_devices(restart_engine=False)
            self._update_headphone_bridge_warning()
            self._schedule_settings_save()
        self.diag_feedback_lbl.configure(text=msg)

    def _open_win_app_volume(self) -> None:
        ok, msg = open_windows_app_volume_settings()
        self.diag_feedback_lbl.configure(text=msg)

    def _on_input_device_selected(self, _event: Any) -> None:
        chosen_label = self.input_device_var.get()
        if chosen_label.startswith("Automático"):
            self.settings["input_device_name"] = ""
            self._manual_input_override = False
        else:
            dev = next(
                (
                    d
                    for d in self._input_devices
                    if d.capture_label == chosen_label or d.name == chosen_label
                ),
                None,
            )
            if not dev:
                return
            self.settings["input_device_name"] = dev.name
            self._manual_input_override = not is_virtual_loopback_device(dev)

        self.audio_engine.configure_routing(
            audio_mode="smart_global",
            output_device_name=str(self.settings.get("output_device_name", "")),
            input_device_name=str(self.settings.get("input_device_name", "")),
            device_class=str(self.settings.get("active_device_class") or "speaker"),
            restart_if_running=True,
        )
        self._update_headphone_bridge_warning()
        self._schedule_settings_save()

    def _restart_audio_engine(self) -> None:
        self._refresh_audio_devices(restart_engine=False)
        self.audio_engine.configure_routing(
            audio_mode="smart_global",
            output_device_name=str(self.settings.get("output_device_name", "")),
            input_device_name=str(self.settings.get("input_device_name", "")),
            device_class=str(self.settings.get("active_device_class") or "speaker"),
            restart_if_running=False,
        )
        self._push_dual_config_to_engine(restart_if_running=False)
        self.audio_engine.restart()

    def _run_speaker_pink_noise_test(self) -> None:
        if getattr(self.test_speaker_btn, "disabled", False):
            return
        is_hp = self.repo.get_device_class(self.active_speaker) == "headphone"
        idle_lbl = "Probar Audífono (Ruido Rosa 3 s)" if is_hp else "Probar Bocina (Ruido Rosa 3 s)"
        self.test_speaker_btn.set_disabled(True)
        self.test_speaker_btn.set_text("Reproduciendo ruido rosa...")
        self.diag_feedback_lbl.configure(
            text="Reproduciendo prueba directa de Ruido Rosa (-16 dBFS) con la cadena DSP activa..."
        )

        def _on_done(_ok: bool, msg: str) -> None:
            def _ui_restore() -> None:
                if not self._widget_alive(self.test_speaker_btn):
                    return
                is_hp_now = self.repo.get_device_class(self.active_speaker) == "headphone"
                self.test_speaker_btn.set_disabled(False)
                self.test_speaker_btn.set_text(
                    "Probar Audífono (Ruido Rosa 3 s)" if is_hp_now else "Probar Bocina (Ruido Rosa 3 s)"
                )
                if self._widget_alive(self.diag_feedback_lbl):
                    self.diag_feedback_lbl.configure(text=msg)

            self._safe_ui_call(_ui_restore)

        started = self.audio_engine.play_pink_noise_test(duration_sec=3.0, on_finish=_on_done)
        if not started:
            self.test_speaker_btn.set_disabled(False)
            self.test_speaker_btn.set_text(idle_lbl)

    # ------------------------------------------------------------------
    # Salida Dual Sincronizada (Bocina A + Bocina B)
    # ------------------------------------------------------------------
    def _push_dual_config_to_engine(self, restart_if_running: bool = False) -> None:
        dual = self.settings.get("dual_output") or {}
        if bool(dual.get("enabled")):
            dev_cls = str(self.settings.get("active_device_class") or "speaker")
            out_name = str(self.settings.get("output_device_name") or "").strip()
            out_a = resolve_output_device(
                out_name,
                device_class=dev_cls,
                physical_only=(not out_name),
            )
            sec_name = str(dual.get("secondary_device_name") or "").strip()
            out_b: AudioDeviceInfo | None = None
            if sec_name:
                raw_b = resolve_output_device(sec_name, physical_only=False)
                if raw_b is not None and out_a is not None and are_same_physical_endpoint(raw_b, out_a):
                    out_b = raw_b
                else:
                    out_b = resolve_secondary_output_device(
                        sec_name,
                        primary_device=out_a,
                        physical_only=True,
                    )
            in_dev = resolve_capture_device(
                str(self.settings.get("input_device_name") or ""),
                preferred_output=out_a,
                secondary_output=out_b,
                avoid_collision=True,
                prefer_virtual_cable=(dev_cls == "headphone"),
            )
            dual_res = resolve_dual_output_routing(
                in_dev,
                out_a,
                out_b,
                dual_enabled=True,
                available_inputs=self._input_devices or None,
            )
            fb_text = dual_res.warning_msg or dual_res.message
            self.dual_feedback_lbl.configure(text=fb_text)
        else:
            self.dual_feedback_lbl.configure(text="")

        self.audio_engine.configure_dual_output(
            enabled=bool(dual.get("enabled", False)),
            secondary_device_name=str(dual.get("secondary_device_name") or ""),
            delay_ms=float(dual.get("delay_ms", 0.0)),
            delay_target=str(dual.get("delay_target") or "A"),
            spatial_mode=str(dual.get("spatial_mode") or "dual_stereo"),
            trim_a_db=float(dual.get("trim_a_db", 0.0)),
            trim_b_db=float(dual.get("trim_b_db", 0.0)),
            drift_lock_enabled=bool(dual.get("drift_lock_enabled", True)),
            independent_eq=bool(dual.get("independent_eq", False)),
            restart_if_running=restart_if_running,
        )
        self._push_dual_b_dsp_profile()

    def _push_dual_b_dsp_profile(self) -> None:
        dual = self.settings.get("dual_output") or {}
        if not bool(dual.get("independent_eq")):
            return
        spk_b = self.repo.find_speaker_by_id(
            str(dual.get("speaker_b_id") or self.active_speaker["id"]),
            self.settings.get("custom_speakers"),
        )
        dsp_b = calculate_dsp_profile(
            spk_b,
            preset_id=str(dual.get("preset_b_id") or "flat_target"),
            placement_mode=str(dual.get("placement_b_mode") or "free"),
            mono_mode=bool(self.settings.get("mono_mode", False)),
        )
        self.audio_engine.update_dual_b_dsp_settings(
            dsp_b=dsp_b,
            hpf_enabled=bool(self.settings.get("hpf_enabled", True)),
            limiter_enabled=bool(self.settings.get("limiter_enabled", True)),
            bass_db=float(self.settings.get("bass_db", 0.0)),
            treble_db=float(self.settings.get("treble_db", 0.0)),
        )

    def _toggle_dual_from_tray(self) -> None:
        dual = self.settings.setdefault("dual_output", {})
        new_val = not bool(dual.get("enabled", False))
        self.dual_enable_toggle.set(new_val, trigger=True)

    def _on_dual_enabled_toggled(self, enabled: bool) -> None:
        if self._updating_ui:
            return
        dual = self.settings.setdefault("dual_output", {})
        dual["enabled"] = bool(enabled)
        self._push_dual_config_to_engine(restart_if_running=True)
        self._schedule_settings_save()
        if hasattr(self, "tray"):
            self.tray.refresh()

    def _on_secondary_device_selected(self, _event: Any) -> None:
        chosen = self.secondary_device_var.get()
        dual = self.settings.setdefault("dual_output", {})
        if chosen.startswith("Sin bocina"):
            dual["secondary_device_name"] = ""
            dual["enabled"] = False
            self.dual_enable_toggle.set(False, trigger=False)
        else:
            dev = next((d for d in self._output_devices if d.label == chosen), None)
            if dev:
                dual["secondary_device_name"] = dev.name
                self._load_dual_pair_if_saved()
        self._push_dual_config_to_engine(restart_if_running=True)
        self._schedule_settings_save()

    def _load_dual_pair_if_saved(self) -> None:
        dual = self.settings.get("dual_output") or {}
        dev_a = str(self.settings.get("output_device_name") or "").strip()
        dev_b = str(dual.get("secondary_device_name") or "").strip()
        if not dev_a or not dev_b:
            return
        saved = self.dual_sync_store.get_pair(dev_a, dev_b)
        if not saved:
            return
        self._updating_ui = True
        try:
            dual["delay_ms"] = float(saved.get("delay_ms", 0.0))
            dual["delay_target"] = str(saved.get("delay_target") or "A")
            dual["spatial_mode"] = str(saved.get("spatial_mode") or "dual_stereo")
            dual["trim_a_db"] = float(saved.get("trim_a_db", 0.0))
            dual["trim_b_db"] = float(saved.get("trim_b_db", 0.0))
            dual["drift_lock_enabled"] = bool(saved.get("drift_lock_enabled", True))
            self._sync_dual_widgets_from_settings()
        finally:
            self._updating_ui = False
        self.dual_feedback_lbl.configure(text=f"Calibración dual restaurada ({dual['delay_ms']:.1f} ms)")

    def _on_dual_delay_changed(self, val: float) -> None:
        dual = self.settings.setdefault("dual_output", {})
        delay = round(float(val) * 2.0) / 2.0
        dual["delay_ms"] = delay
        tgt = str(dual.get("delay_target") or "A")
        self.dual_delay_lbl.configure(text=f"{delay:.1f} ms en {tgt}")
        self.audio_engine.set_dual_delay_ms(delay, delay_target=tgt)
        if not self._updating_ui:
            self._schedule_settings_save()

    def _on_dual_target_changed(self, target: str) -> None:
        dual = self.settings.setdefault("dual_output", {})
        dual["delay_target"] = "B" if target == "B" else "A"
        delay = float(dual.get("delay_ms", 0.0))
        self.dual_delay_lbl.configure(text=f"{delay:.1f} ms en {dual['delay_target']}")
        self.audio_engine.set_dual_delay_ms(delay, delay_target=dual["delay_target"])
        self._schedule_settings_save()

    def _auto_calibrate_dual(self) -> None:
        delay_ms, target = self.audio_engine.auto_calibrate_dual_delay()
        dual = self.settings.setdefault("dual_output", {})
        dual["delay_ms"] = delay_ms
        dual["delay_target"] = target
        self._updating_ui = True
        try:
            self.dual_delay_slider.set(delay_ms)
            self.dual_target_seg.set(target, trigger=False)
            self.dual_delay_lbl.configure(text=f"{delay_ms:.1f} ms en {target}")
        finally:
            self._updating_ui = False
        self.dual_feedback_lbl.configure(text=f"Auto-calibrado inicial: {delay_ms:.1f} ms aplicado en {target}.")
        self._schedule_settings_save()

    def _run_dual_sync_pulse(self) -> None:
        if getattr(self.dual_pulse_btn, "disabled", False):
            return
        self.dual_pulse_btn.set_disabled(True)
        self.dual_pulse_btn.set_text("Pulso 10s...")

        def _done(_ok: bool, msg: str) -> None:
            def _ui() -> None:
                if not self._widget_alive(self.dual_pulse_btn):
                    return
                self.dual_pulse_btn.set_disabled(False)
                self.dual_pulse_btn.set_text("Pulso 10 s")
                if self._widget_alive(self.dual_feedback_lbl):
                    self.dual_feedback_lbl.configure(text=msg)

            self._safe_ui_call(_ui)

        started = self.audio_engine.play_dual_sync_pulse(duration_sec=10.0, on_finish=_done)
        if not started:
            self.dual_pulse_btn.set_disabled(False)
            self.dual_pulse_btn.set_text("Pulso 10 s")

    def _save_dual_pair(self) -> None:
        dual = self.settings.get("dual_output") or {}
        dev_a = str(self.settings.get("output_device_name") or "").strip()
        dev_b = str(dual.get("secondary_device_name") or "").strip()
        if not dev_a or not dev_b:
            self.dual_feedback_lbl.configure(text="Selecciona Bocina A y Bocina B antes de guardar pareja.")
            return
        self.dual_sync_store.save_pair(dev_a, dev_b, dual)
        self.dual_feedback_lbl.configure(text=f"Pareja dual guardada ({dual.get('delay_ms', 0.0):.1f} ms).")

    def _on_dual_spatial_changed(self, spatial_mode: str) -> None:
        dual = self.settings.setdefault("dual_output", {})
        dual["spatial_mode"] = spatial_mode
        self.audio_engine.set_dual_spatial_and_trims(
            spatial_mode,
            float(dual.get("trim_a_db", 0.0)),
            float(dual.get("trim_b_db", 0.0)),
        )
        self._schedule_settings_save()

    def _on_dual_trim_a_changed(self, val: float) -> None:
        dual = self.settings.setdefault("dual_output", {})
        trim = round(float(val) * 2.0) / 2.0
        dual["trim_a_db"] = trim
        self.trim_a_lbl.configure(text=f"{trim:.1f} dB")
        self.audio_engine.set_dual_spatial_and_trims(
            str(dual.get("spatial_mode") or "dual_stereo"),
            trim,
            float(dual.get("trim_b_db", 0.0)),
        )
        if not self._updating_ui:
            self._schedule_settings_save()

    def _on_dual_trim_b_changed(self, val: float) -> None:
        dual = self.settings.setdefault("dual_output", {})
        trim = round(float(val) * 2.0) / 2.0
        dual["trim_b_db"] = trim
        self.trim_b_lbl.configure(text=f"{trim:.1f} dB")
        self.audio_engine.set_dual_spatial_and_trims(
            str(dual.get("spatial_mode") or "dual_stereo"),
            float(dual.get("trim_a_db", 0.0)),
            trim,
        )
        if not self._updating_ui:
            self._schedule_settings_save()

    def _on_drift_lock_toggled(self, enabled: bool) -> None:
        dual = self.settings.setdefault("dual_output", {})
        dual["drift_lock_enabled"] = bool(enabled)
        self.audio_engine.set_dual_drift_lock(bool(enabled))
        self._schedule_settings_save()

    def _on_dual_indep_toggled(self, enabled: bool) -> None:
        dual = self.settings.setdefault("dual_output", {})
        dual["independent_eq"] = bool(enabled)
        self._toggle_dual_b_panel_visibility(bool(enabled))
        self._push_dual_config_to_engine(restart_if_running=False)
        self._schedule_settings_save()

    def _toggle_dual_b_panel_visibility(self, show: bool) -> None:
        if not hasattr(self, "dual_b_panel"):
            return
        if show:
            self.dual_b_panel.pack(fill="x", pady=(2, 4), before=self.dual_feedback_lbl)
        else:
            self.dual_b_panel.pack_forget()

    def _populate_dual_b_selectors(self) -> None:
        all_spk = self.repo.get_all_speakers(self.settings.get("custom_speakers"))
        spk_names = [s["model_name"] for s in all_spk]
        self.speaker_b_combo.configure(values=spk_names)

        preset_labels = [USE_PRESETS[p]["label"] for p in PRESET_ORDER]
        self.preset_b_combo.configure(values=preset_labels)

        place_labels = [PLACEMENT_MODES[p]["short_label"] for p in PLACEMENT_ORDER]
        self.placement_b_combo.configure(values=place_labels)

        dual = self.settings.get("dual_output") or {}
        spk_b = self.repo.find_speaker_by_id(str(dual.get("speaker_b_id") or ""), self.settings.get("custom_speakers"))
        self.speaker_b_var.set(spk_b["model_name"])
        p_id = str(dual.get("preset_b_id") or "flat_target")
        self.preset_b_var.set(USE_PRESETS.get(p_id, USE_PRESETS["flat_target"])["label"])
        pl_id = str(dual.get("placement_b_mode") or "free")
        self.placement_b_var.set(PLACEMENT_MODES.get(pl_id, PLACEMENT_MODES["free"])["short_label"])

    def _on_dual_b_eq_changed(self, _event: Any = None) -> None:
        dual = self.settings.setdefault("dual_output", {})
        all_spk = self.repo.get_all_speakers(self.settings.get("custom_speakers"))
        chosen_spk = next((s for s in all_spk if s["model_name"] == self.speaker_b_var.get()), None)
        if chosen_spk:
            dual["speaker_b_id"] = chosen_spk["id"]
        chosen_p = next((pid for pid in PRESET_ORDER if USE_PRESETS[pid]["label"] == self.preset_b_var.get()), "flat_target")
        dual["preset_b_id"] = chosen_p
        chosen_pl = next((pl for pl in PLACEMENT_ORDER if PLACEMENT_MODES[pl]["short_label"] == self.placement_b_var.get()), "free")
        dual["placement_b_mode"] = chosen_pl
        self._push_dual_b_dsp_profile()
        self._schedule_settings_save()

    # ------------------------------------------------------------------
    # Canal L/R, Mono, Polaridad, Sleep Timer, RTA y Mini-Ventana
    # ------------------------------------------------------------------
    def _on_mono_toggled(self, val: bool) -> None:
        if self._updating_ui:
            return
        self.settings["mono_mode"] = bool(val)
        self._recalculate_dsp()

    def _on_balance_changed(self, val: float) -> None:
        if self._updating_ui:
            return
        bal = round(float(val), 2)
        if abs(bal) < 0.02:
            bal = 0.0
        self.settings["balance_lr"] = bal
        self.balance_lbl.configure(text="Centro" if bal == 0.0 else f"{bal:+.2f}")
        self._recalculate_dsp()

    def _on_swap_lr_toggled(self, val: bool) -> None:
        if self._updating_ui:
            return
        self.settings["swap_lr"] = bool(val)
        self._recalculate_dsp()

    def _on_pol_l_toggled(self, val: bool) -> None:
        if self._updating_ui:
            return
        self.settings["invert_left"] = bool(val)
        self._recalculate_dsp()

    def _on_pol_r_toggled(self, val: bool) -> None:
        if self._updating_ui:
            return
        self.settings["invert_right"] = bool(val)
        self._recalculate_dsp()

    def _start_sleep_timer(self, minutes: int) -> None:
        def _on_sleep_done() -> None:
            def _ui() -> None:
                if not self._widget_alive(self.sleep_countdown_lbl):
                    return
                self.sleep_countdown_lbl.configure(text="Finalizado", fg=COLORS["accent_amber_text"])
                if self._widget_alive(self.diag_feedback_lbl):
                    self.diag_feedback_lbl.configure(
                        text="Temporizador de sueño finalizado tras fade-out suave."
                    )

            self._safe_ui_call(_ui)

        self.audio_engine.start_sleep_timer(float(minutes), fade_sec=5.0, on_complete=_on_sleep_done)
        self.sleep_countdown_lbl.configure(text=f"{minutes:02d}:00", fg=COLORS["accent_cyan"])

    def _cancel_sleep_timer(self) -> None:
        self.audio_engine.cancel_sleep_timer()
        self.sleep_countdown_lbl.configure(text="Inactivo", fg=COLORS["text_muted"])

    def _on_rta_toggled(self, enabled: bool) -> None:
        self.settings["rta_enabled"] = bool(enabled)
        self.audio_engine.set_rta_enabled(bool(enabled))
        if not enabled:
            self.curve_canvas.update_rta(None)
        self._schedule_settings_save()

    def toggle_mini_window(self) -> None:
        if self.mini_window is not None and self.mini_window.is_open():
            self.mini_window.close()
            self.mini_window = None
            return
        self.mini_window = OpenSpeakerMiniWindow(
            self.root,
            on_restore_main=self.show_window,
            on_toggle_bypass=self.toggle_bypass,
            on_select_preset=self.select_preset,
            on_select_ab_slot=self._on_ab_slot_selected,
            on_closed=self._on_mini_closed,
        )
        self.mini_window.update_state(
            self.audio_engine.get_telemetry(),
            self.settings,
            str(self.active_speaker.get("model_name", "OpenSpeaker EQ")),
        )
        if hasattr(self, "tray"):
            self.tray.refresh()

    def _on_mini_closed(self) -> None:
        self.mini_window = None
        if hasattr(self, "tray"):
            self.tray.refresh()

    # ------------------------------------------------------------------
    # Comparador A/B/C Igualado en Volumen Perceptual
    # ------------------------------------------------------------------
    def _capture_current_ab_slot_state(self) -> dict[str, Any]:
        return {
            "active_device_class": self.repo.get_device_class(self.active_speaker),
            "speaker_id": self.active_speaker["id"],
            "preset_id": str(self.settings.get("preset_id") or "flat_target"),
            "placement_mode": str(self.settings.get("placement_mode") or "free"),
            "fit_mode": str(self.settings.get("fit_mode") or "sealed"),
            "crossfeed_enabled": bool(self.settings.get("crossfeed_enabled", True)),
            "crossfeed_strength": float(self.settings.get("crossfeed_strength", 0.28)),
            "sibilance_guard_enabled": bool(self.settings.get("sibilance_guard_enabled", False)),
            "sibilance_guard_hz": float(self.settings.get("sibilance_guard_hz", 6800.0)),
            "user_offsets_db": list(self.settings.get("user_offsets_db") or [0.0] * 10),
            "notch_filters": copy.deepcopy(self.settings.get("notch_filters") or []),
            "bass_boost_pct": int(self.settings.get("bass_boost_pct", 0)),
            "vocal_clarity_pct": int(self.settings.get("vocal_clarity_pct", 0)),
            "safe_loudness_pct": int(self.settings.get("safe_loudness_pct", 0)),
            "bass_db": float(self.settings.get("bass_db", 0.0)),
            "treble_db": float(self.settings.get("treble_db", 0.0)),
            "hpf_enabled": bool(self.settings.get("hpf_enabled", True)),
            "limiter_enabled": bool(self.settings.get("limiter_enabled", True)),
            "mono_mode": bool(self.settings.get("mono_mode", False)),
            "balance_lr": float(self.settings.get("balance_lr", 0.0)),
            "swap_lr": bool(self.settings.get("swap_lr", False)),
            "invert_left": bool(self.settings.get("invert_left", False)),
            "invert_right": bool(self.settings.get("invert_right", False)),
        }

    def _save_ab_slot(self, slot: str) -> None:
        slots = self.settings.setdefault("ab_slots", {})
        slots[slot] = self._capture_current_ab_slot_state()
        self.settings["active_compare_slot"] = slot
        self.settings["bypassed"] = False
        self._apply_loudness_matched_trim()
        self._schedule_settings_save()
        self.diag_feedback_lbl.configure(text=f"Ajustes actuales guardados en Memoria {slot}.")

    def _on_ab_slot_selected(self, slot: str) -> None:
        if slot == "bypass":
            self.settings["bypassed"] = True
            self._recalculate_dsp(sync_immediately=False)
            return

        self.settings["bypassed"] = False
        self.settings["active_compare_slot"] = slot
        slots = self.settings.setdefault("ab_slots", {})
        stored = slots.get(slot)
        if isinstance(stored, dict) and stored:
            self._updating_ui = True
            try:
                self.active_speaker = self.repo.find_speaker_by_id(
                    str(stored.get("speaker_id") or self.active_speaker["id"]),
                    self.settings.get("custom_speakers"),
                )
                dev_cls = self.repo.get_device_class(self.active_speaker)
                self.settings["active_device_class"] = dev_cls
                if dev_cls == "headphone":
                    self.settings["headphone_id"] = self.active_speaker["id"]
                else:
                    self.settings["speaker_id"] = self.active_speaker["id"]
                for k in (
                    "preset_id",
                    "placement_mode",
                    "fit_mode",
                    "crossfeed_enabled",
                    "crossfeed_strength",
                    "sibilance_guard_enabled",
                    "sibilance_guard_hz",
                    "user_offsets_db",
                    "notch_filters",
                    "bass_boost_pct",
                    "vocal_clarity_pct",
                    "safe_loudness_pct",
                    "bass_db",
                    "treble_db",
                    "hpf_enabled",
                    "limiter_enabled",
                    "mono_mode",
                    "balance_lr",
                    "swap_lr",
                    "invert_left",
                    "invert_right",
                ):
                    if k in stored:
                        self.settings[k] = copy.deepcopy(stored[k])
                self._sync_preset_grid_for_class()
                self._sync_ui_widgets_from_settings()
                self._populate_speaker_list()
            finally:
                self._updating_ui = False
        else:
            slots[slot] = self._capture_current_ab_slot_state()
        self._recalculate_dsp(sync_immediately=False)

    def _on_loudness_match_toggled(self, enabled: bool) -> None:
        self.settings["loudness_matched_ab"] = bool(enabled)
        self._apply_loudness_matched_trim()
        self._schedule_settings_save()

    def _apply_loudness_matched_trim(self) -> None:
        if not bool(self.settings.get("loudness_matched_ab", True)):
            self.audio_engine.set_loudness_trim_linear(1.0)
            return
        slots_raw = self.settings.get("ab_slots") or {}
        eval_slots: dict[str, dict[str, Any] | None] = {"bypass": None}
        for key in ("A", "B"):
            cfg = slots_raw.get(key)
            if isinstance(cfg, dict):
                spk = self.repo.find_speaker_by_id(
                    str(cfg.get("speaker_id") or self.active_speaker["id"]),
                    self.settings.get("custom_speakers"),
                )
                dsp_slot = calculate_dsp_profile(
                    spk,
                    preset_id=str(cfg.get("preset_id") or "flat_target"),
                    user_offsets_db=cfg.get("user_offsets_db"),
                    bass_boost_pct=float(cfg.get("bass_boost_pct", 0)),
                    vocal_clarity_pct=float(cfg.get("vocal_clarity_pct", 0)),
                    safe_loudness_pct=float(cfg.get("safe_loudness_pct", 0)),
                    bass_db=float(cfg.get("bass_db", 0.0)),
                    treble_db=float(cfg.get("treble_db", 0.0)),
                    placement_mode=str(cfg.get("placement_mode") or "free"),
                    notch_filters=cfg.get("notch_filters"),
                    fit_mode=str(cfg.get("fit_mode") or "sealed"),
                    crossfeed_enabled=bool(cfg.get("crossfeed_enabled", False)),
                    crossfeed_strength=float(cfg.get("crossfeed_strength", 0.28)),
                    sibilance_guard_enabled=bool(cfg.get("sibilance_guard_enabled", False)),
                    sibilance_guard_hz=float(cfg.get("sibilance_guard_hz", 6800.0)),
                )
                eval_slots[key] = {
                    "dsp": dsp_slot,
                    "hpf_enabled": bool(cfg.get("hpf_enabled", True)),
                    "bass_db": float(cfg.get("bass_db", 0.0)),
                    "treble_db": float(cfg.get("treble_db", 0.0)),
                }
        if "A" not in eval_slots and self.current_dsp is not None:
            eval_slots["A"] = {
                "dsp": self.current_dsp,
                "hpf_enabled": bool(self.settings.get("hpf_enabled", True)),
                "bass_db": float(self.settings.get("bass_db", 0.0)),
                "treble_db": float(self.settings.get("treble_db", 0.0)),
            }

        linears = compute_loudness_matched_linear(eval_slots)
        active_key = "bypass" if self.settings.get("bypassed") else str(self.settings.get("active_compare_slot") or "A")
        trim_lin = linears.get(active_key, 1.0)
        self.audio_engine.set_loudness_trim_linear(trim_lin)

    # ------------------------------------------------------------------
    # Telemetría UI (0 % CPU FFT cuando oculta, cero except pass)
    # ------------------------------------------------------------------
    def _poll_audio_status(self) -> None:
        if self._closing or not self._widget_alive(self.root):
            return
        try:
            tel = self.audio_engine.get_telemetry()
            bypassed = bool(self.settings.get("bypassed", False))
            state = str(tel.get("state", "ready"))
            out_sr = int(tel.get("sample_rate") or 48000)
            in_sr = int(tel.get("in_sample_rate") or 48000)
            in_ch = int(tel.get("in_channels") or 2)
            out_ch = int(tel.get("out_channels") or 2)
            frames_cap = int(tel.get("frames_captured") or 0)
            rms_db = float(tel.get("rms_db") or -60.0)
            in_rms_db = float(
                tel.get("input_rms_db")
                if tel.get("input_rms_db") is not None
                else tel.get("in_rms_db", -96.0)
            )
            origin_signal_active = bool(
                tel.get("input_signal_active")
                or tel.get("origin_has_signal")
                or in_rms_db > -60.0
            )
            silent_sec = float(tel.get("silent_input_seconds") or 0.0)
            is_testing = bool(tel.get("is_testing_speaker") or tel.get("tone_active"))

            sr_khz = out_sr / 1000.0
            sr_txt = f"{int(sr_khz)}" if sr_khz.is_integer() else f"{sr_khz:.1f}"

            if self._ui_visible:
                self.level_meter.set_level(
                    peak_linear=float(tel.get("peak_level") or 0.0),
                    rms_db=rms_db,
                    limiter_hit=bool(tel.get("limiter_engaged")),
                    bypassed=bypassed,
                )

                if bool(self.settings.get("rta_enabled", True)):
                    self.curve_canvas.update_rta(self.audio_engine.get_rta_snapshot())

                if state == "error":
                    short_err = str(tel.get("last_error") or tel.get("message") or "Fallo WASAPI")
                    if len(short_err) > 28:
                        short_err = short_err[:25] + "..."
                    self.dsp_status_pill.set_badge(
                        f"ERROR DE MOTOR: {short_err}",
                        bg_pill="#2D1515",
                        fg_pill="#F87171",
                        border_color="#5C1D1D",
                        dot_color="#EF4444",
                    )
                    self.flow_status_badge.set_badge(
                        "ERROR WASAPI",
                        bg_pill="#2D1515",
                        fg_pill="#F87171",
                        border_color="#5C1D1D",
                        dot_color="#EF4444",
                    )
                elif state == "same_endpoint":
                    self.dsp_status_pill.set_badge(
                        "EN ESPERA (1 SALIDA)",
                        bg_pill=COLORS["accent_amber_bg"],
                        fg_pill=COLORS["accent_amber_text"],
                        border_color="#4B3410",
                        dot_color="#F59E0B",
                    )
                    self.flow_status_badge.set_badge(
                        "1 SALIDA (ESPERA)",
                        bg_pill=COLORS["accent_amber_bg"],
                        fg_pill=COLORS["accent_amber_text"],
                        border_color="#4B3410",
                        dot_color="#F59E0B",
                    )
                elif state == "route_conflict":
                    self.dsp_status_pill.set_badge(
                        "CONFLICTO DE RUTA",
                        bg_pill=COLORS["accent_amber_bg"],
                        fg_pill=COLORS["accent_amber_text"],
                        border_color="#4B3410",
                        dot_color="#F59E0B",
                    )
                    self.flow_status_badge.set_badge(
                        "ORIGEN == SALIDA",
                        bg_pill=COLORS["accent_amber_bg"],
                        fg_pill=COLORS["accent_amber_text"],
                        border_color="#4B3410",
                        dot_color="#F59E0B",
                    )
                elif bypassed or state == "bypass":
                    self.dsp_status_pill.set_badge(
                        "BYPASS A/B (ORIGINAL)",
                        bg_pill=COLORS["accent_amber_bg"],
                        fg_pill=COLORS["accent_amber_text"],
                        border_color="#4B3410",
                        dot_color="#F59E0B",
                    )
                    self.flow_status_badge.set_badge(
                        "BYPASS A/B",
                        bg_pill=COLORS["accent_amber_bg"],
                        fg_pill=COLORS["accent_amber_text"],
                        border_color="#4B3410",
                        dot_color="#F59E0B",
                    )
                elif state == "stopped":
                    self.dsp_status_pill.set_badge(
                        "MOTOR DETENIDO",
                        bg_pill=COLORS["bg_control"],
                        fg_pill=COLORS["text_secondary"],
                        border_color=COLORS["border_subtle"],
                        dot_color=COLORS["text_muted"],
                    )
                    self.flow_status_badge.set_badge(
                        "DETENIDO",
                        bg_pill=COLORS["bg_control"],
                        fg_pill=COLORS["text_muted"],
                        border_color=COLORS["border_subtle"],
                        dot_color=COLORS["text_muted"],
                    )
                elif is_testing:
                    self.dsp_status_pill.set_badge(
                        f"ECUALIZANDO AUDIO EN VIVO ({sr_txt} kHz · PRUEBA)",
                        bg_pill=COLORS["accent_green_bg"],
                        fg_pill=COLORS["accent_green_text"],
                        border_color="#14492E",
                        dot_color="#22C55E",
                    )
                    self.flow_status_badge.set_badge(
                        "ECUALIZANDO AUDIO EN VIVO",
                        bg_pill=COLORS["accent_green_bg"],
                        fg_pill=COLORS["accent_green_text"],
                        border_color="#14492E",
                        dot_color="#22C55E",
                    )
                elif origin_signal_active:
                    dual_tag = " · DUAL A+B" if tel.get("dual_active") else (" · DUAL DEGRAD." if tel.get("dual_degraded") else "")
                    self.dsp_status_pill.set_badge(
                        f"ECUALIZANDO AUDIO EN VIVO ({sr_txt} kHz{dual_tag})",
                        bg_pill=COLORS["accent_green_bg"],
                        fg_pill=COLORS["accent_green_text"],
                        border_color="#14492E",
                        dot_color="#22C55E",
                    )
                    self.flow_status_badge.set_badge(
                        "ECUALIZANDO AUDIO EN VIVO",
                        bg_pill=COLORS["accent_green_bg"],
                        fg_pill=COLORS["accent_green_text"],
                        border_color="#14492E",
                        dot_color="#22C55E",
                    )
                elif silent_sec >= 2.0:
                    self.dsp_status_pill.set_badge(
                        "ACTIVO (SIN SEÑAL EN ORIGEN)",
                        bg_pill=COLORS["accent_amber_bg"],
                        fg_pill=COLORS["accent_amber_text"],
                        border_color="#4B3410",
                        dot_color="#F59E0B",
                    )
                    self.flow_status_badge.set_badge(
                        "ACTIVO (SIN SEÑAL EN ORIGEN)",
                        bg_pill=COLORS["accent_amber_bg"],
                        fg_pill=COLORS["accent_amber_text"],
                        border_color="#4B3410",
                        dot_color="#F59E0B",
                    )
                else:
                    self.dsp_status_pill.set_badge(
                        "MOTOR LISTO — REPRODUCE AUDIO",
                        bg_pill=COLORS["accent_cyan_bg"],
                        fg_pill=COLORS["accent_cyan"],
                        border_color="#1A4463",
                        dot_color="#38BDF8",
                    )
                    self.flow_status_badge.set_badge(
                        "EN ESPERA",
                        bg_pill=COLORS["bg_control"],
                        fg_pill=COLORS["text_muted"],
                        border_color=COLORS["border_subtle"],
                        dot_color=COLORS["text_muted"],
                    )

                in_fmt = str(tel.get("in_format") or "float32")
                out_fmt = str(tel.get("out_format") or "float32")
                self.audio_detail_lbl.configure(text=f"{sr_txt} kHz · {in_fmt}→{out_fmt}")
                self.telemetry_line_lbl.configure(
                    text=f"In: {in_sr}Hz ({in_rms_db:.0f} dB) | Out: {out_sr}Hz ({rms_db:.1f} dBFS) | Tramas: {frames_cap}"
                )
                if is_testing:
                    self.diag_feedback_lbl.configure(
                        text="Reproduciendo prueba directa de audio DSP en la(s) bocina(s) física(s)..."
                    )
                else:
                    self.diag_feedback_lbl.configure(text=str(tel.get("message") or ""))

                # Verificación real de cambio EQ en muestras DSP (eq_delta_db)
                eq_delta_db = float(tel.get("eq_delta_db") or 0.0)
                eq_verified = bool(tel.get("eq_processing_verified"))
                has_signal = bool(tel.get("has_signal"))
                if bypassed or state == "bypass":
                    self.metric_delta_badge.set_badge(
                        "EQ Δ: BYPASS",
                        bg_pill=COLORS["accent_amber_bg"],
                        fg_pill=COLORS["accent_amber_text"],
                        border_color="#4B3410",
                    )
                elif eq_verified and eq_delta_db >= 0.05:
                    self.metric_delta_badge.set_badge(
                        f"EQ ACTIVO Δ {eq_delta_db:.1f} dB",
                        bg_pill=COLORS["accent_green_bg"],
                        fg_pill=COLORS["accent_green_text"],
                        border_color="#14492E",
                    )
                elif has_signal:
                    self.metric_delta_badge.set_badge(
                        f"EQ Δ {eq_delta_db:.1f} dB (plano)",
                        bg_pill=COLORS["accent_cyan_bg"],
                        fg_pill=COLORS["accent_cyan"],
                        border_color="#1A4463",
                    )
                else:
                    self.metric_delta_badge.set_badge(
                        "EQ Δ: en espera",
                        bg_pill=COLORS["bg_control"],
                        fg_pill=COLORS["text_muted"],
                        border_color=COLORS["border_subtle"],
                    )

                # Diagnóstico de sesiones de navegadores web (pycaw) + Alerta directa de entrada muda
                b_diag = tel.get("browser_diagnostics") or {}
                b_status = str(b_diag.get("status") or "idle")
                b_summary = str(b_diag.get("summary") or b_diag.get("headline") or "Sin navegador activo")
                b_detail = str(b_diag.get("detail") or "")
                if b_status == "ok":
                    self.browser_diag_badge.set_badge(
                        "NAVEGADOR OK",
                        bg_pill=COLORS["accent_green_bg"],
                        fg_pill=COLORS["accent_green_text"],
                        border_color="#14492E",
                    )
                elif b_status in (
                    "device_mismatch",
                    "bypassing_eq_same_endpoint",
                    "bypassing_eq_direct_output",
                    "mismatch",
                    "same_endpoint_loop",
                    "virtual_cable_recommended",
                ):
                    self.browser_diag_badge.set_badge(
                        "REVISAR WEB",
                        bg_pill=COLORS["accent_amber_bg"],
                        fg_pill=COLORS["accent_amber_text"],
                        border_color="#4B3410",
                    )
                else:
                    self.browser_diag_badge.set_badge(
                        "SIN NAVEGADOR",
                        bg_pill=COLORS["bg_input"],
                        fg_pill=COLORS["text_muted"],
                        border_color=COLORS["border_subtle"],
                    )
                diag_txt = b_detail or b_summary
                self.browser_diag_lbl.configure(text=diag_txt)

                # Aviso en vivo de entrada muda (>2 s <= -60 dBFS) cuando apps/navegadores saltan el EQ
                show_silent_alert = bool(
                    state in ("ready", "active")
                    and not bypassed
                    and not is_testing
                    and not origin_signal_active
                    and silent_sec >= 2.0
                )
                if show_silent_alert:
                    cap_lbl = str(tel.get("capture_name") or self.settings.get("input_device_name") or "Origen Loopback")
                    out_lbl = str(tel.get("output_name") or self.settings.get("output_device_name") or "Salida A")
                    mixer_target = get_mixer_target_name(cap_lbl)
                    offenders = (
                        b_diag.get("offending_browsers")
                        or b_diag.get("direct_output_browsers")
                        or ([] if b_status == "ok" else (b_diag.get("sessions") or []))
                    )
                    if offenders:
                        unique_apps = list(
                            dict.fromkeys(str(o.get("browser_name") or "Navegador") for o in offenders)
                        )
                        app_txt = ", ".join(unique_apps)
                        alert_msg = (
                            f"{app_txt} está sonando directo en {out_lbl} y se salta el EQ. "
                            f"Cámbialo a '{mixer_target}' en el Mezclador de Windows."
                        )
                    else:
                        alert_msg = (
                            f"El Origen '{strip_loopback_suffix(cap_lbl)}' recibe silencio ({in_rms_db:.0f} dBFS). "
                            f"En el Mezclador de Windows, envía tu navegador/app a '{mixer_target}' (no directo a {out_lbl})."
                        )
                    self.routing_alert_lbl.configure(text=alert_msg)
                    if b_diag.get("can_sync_capture"):
                        if not self.routing_alert_sync_btn.winfo_manager():
                            self.routing_alert_sync_btn.pack(side="right", padx=(0, 8))
                    elif self.routing_alert_sync_btn.winfo_manager():
                        self.routing_alert_sync_btn.pack_forget()
                    if not self.routing_alert_card.winfo_manager():
                        self.routing_alert_card.pack(fill="x", pady=(8, 0), before=self.bento)
                elif self.routing_alert_card.winfo_manager():
                    self.routing_alert_card.pack_forget()

                self._update_headphone_bridge_warning()

                # Telemetría Dual A+B
                if tel.get("dual_degraded"):
                    self.dual_state_badge.set_badge("DEGRADADO", bg_pill=COLORS["accent_amber_bg"], fg_pill=COLORS["accent_amber_text"])
                    if tel.get("dual_error"):
                        self.dual_feedback_lbl.configure(text=str(tel.get("dual_error")))
                elif tel.get("dual_active"):
                    self.dual_state_badge.set_badge("DUAL A+B", bg_pill=COLORS["accent_purple_bg"], fg_pill=COLORS["accent_purple_text"])
                elif (self.settings.get("dual_output") or {}).get("enabled"):
                    self.dual_state_badge.set_badge("ESPERA", bg_pill=COLORS["bg_control"], fg_pill=COLORS["text_secondary"])
                    if tel.get("dual_error"):
                        self.dual_feedback_lbl.configure(text=str(tel.get("dual_error")))
                else:
                    self.dual_state_badge.set_badge("APAGADO", bg_pill=COLORS["bg_control"], fg_pill=COLORS["text_muted"])

                ppm = float(tel.get("dual_drift_ppm") or 0.0)
                lat_a = float(tel.get("dual_latency_a_ms") or 0.0)
                lat_b = float(tel.get("dual_latency_b_ms") or 0.0)
                self.drift_telemetry_lbl.configure(text=f"{ppm:+.1f} ppm · A {lat_a:.0f}ms / B {lat_b:.0f}ms")

                # Sleep countdown
                rem_sec = float(tel.get("sleep_remaining_sec") or 0.0)
                if rem_sec > 0.5:
                    mins = int(rem_sec // 60)
                    secs = int(rem_sec % 60)
                    prefix = "Fade " if tel.get("sleep_fading") else ""
                    self.sleep_countdown_lbl.configure(
                        text=f"{prefix}{mins:02d}:{secs:02d}",
                        fg=COLORS["accent_amber_text"] if tel.get("sleep_fading") else COLORS["accent_cyan"],
                    )
                elif self.sleep_countdown_lbl.cget("text") not in ("Inactivo", "Finalizado"):
                    self.sleep_countdown_lbl.configure(text="Inactivo", fg=COLORS["text_muted"])

            if self.mini_window is not None and self.mini_window.is_open():
                self.mini_window.update_state(
                    tel,
                    self.settings,
                    str(self.active_speaker.get("model_name", "OpenSpeaker EQ")),
                )
        except Exception as exc:
            log_audio(f"Excepción en _poll_audio_status(): {exc}", "ERROR", exc_info=True)
            try:
                self.diag_feedback_lbl.configure(text=f"Error de telemetría UI: {exc}")
            except Exception as ui_exc:
                log_audio(f"Error reportando telemetría UI: {ui_exc}", "WARN")
        finally:
            if not self._closing and self._widget_alive(self.root):
                self._telemetry_after_id = self.root.after(120, self._poll_audio_status)

    def _poll_device_hotplug(self) -> None:
        """
        Desactivado el sondeo periódico con PyAudio() en segundo plano para evitar
        corrupción de índices en PortAudio. El usuario refresca manualmente con 'Actualizar dispositivos'.
        """
        if self._closing:
            return
        try:
            self._hotplug_after_id = None
        except Exception as exc:
            log_audio(f"Advertencia limpiando estado de hotplug: {exc}", "DEBUG")

    # ------------------------------------------------------------------
    # Modos de pantalla (Maximizado / F11 / Esc)
    # ------------------------------------------------------------------
    def toggle_fullscreen(self) -> None:
        self._is_fullscreen = not self._is_fullscreen
        try:
            self.root.attributes("-fullscreen", self._is_fullscreen)
        except Exception as exc:
            log_audio(f"No se pudo activar pantalla completa: {exc}", "WARN")
            self._is_fullscreen = False
        self.fullscreen_btn.set_text("Salir (Esc)" if self._is_fullscreen else "Completa (F11)")
        self.fullscreen_btn.set_selected(self._is_fullscreen)
        self.root.after(40, self._redraw_curve)

    def exit_fullscreen(self) -> None:
        if self._is_fullscreen:
            self._is_fullscreen = False
            try:
                self.root.attributes("-fullscreen", False)
            except Exception as exc:
                log_audio(f"Error saliendo de pantalla completa: {exc}", "WARN")
            self.fullscreen_btn.set_text("Completa (F11)")
            self.fullscreen_btn.set_selected(False)
            self.root.after(40, self._redraw_curve)

    # ------------------------------------------------------------------
    # Catálogo, Agregar Bocina Personalizada, Notch y Cálculo DSP
    # ------------------------------------------------------------------
    def _sync_device_class_containers(self) -> None:
        is_hp = str(self.settings.get("active_device_class") or "speaker") == "headphone"
        if hasattr(self, "device_card_title_lbl"):
            self.device_card_title_lbl.configure(
                text="Selección de Audífono" if is_hp else "Selección de Bocina"
            )
        if hasattr(self, "hp_filter_frame") and hasattr(self, "search_box"):
            if is_hp:
                if not self.hp_filter_frame.winfo_manager():
                    self.hp_filter_frame.pack(fill="x", pady=(0, 6), before=self.search_box)
            elif self.hp_filter_frame.winfo_manager():
                self.hp_filter_frame.pack_forget()
        if hasattr(self, "placement_box") and hasattr(self, "headphone_ctrl_box"):
            if is_hp:
                if self.placement_box.winfo_manager():
                    self.placement_box.pack_forget()
                if not self.headphone_ctrl_box.winfo_manager():
                    self.headphone_ctrl_box.pack(fill="x")
            else:
                if self.headphone_ctrl_box.winfo_manager():
                    self.headphone_ctrl_box.pack_forget()
                if not self.placement_box.winfo_manager():
                    self.placement_box.pack(fill="x")

    def _sync_preset_grid_for_class(self) -> None:
        if not self.preset_slots:
            return
        is_hp = str(self.settings.get("active_device_class") or "speaker") == "headphone"
        order = HEADPHONE_PRESET_ORDER if is_hp else PRESET_ORDER
        new_map: dict[str, RoundedButton] = {}
        for btn, pid in zip(self.preset_slots, order):
            info = ALL_PRESETS[pid]
            btn.set_text(info["label"])
            btn.command = lambda p=pid: self.select_preset(p)
            new_map[pid] = btn
        self.preset_buttons = new_map

    def _populate_speaker_list(self) -> None:
        query = self.search_var.get()
        dev_cls = str(self.settings.get("active_device_class") or "speaker")
        items = self.repo.search_speakers(
            query,
            self.settings.get("custom_speakers"),
            device_class=dev_cls,
        )
        if dev_cls == "headphone" and self._hp_category_filter != "all":
            items = [
                s for s in items if str(s.get("category") or "") == self._hp_category_filter
            ]
        self.filtered_speakers = items
        self.speaker_listbox.delete(0, "end")
        if not self.filtered_speakers:
            self.speaker_listbox.insert("end", "Sin coincidencias en el catálogo")
            return

        selected_idx = 0
        for idx, spk in enumerate(self.filtered_speakers):
            self.speaker_listbox.insert("end", spk["model_name"])
            if spk["id"] == self.active_speaker.get("id"):
                selected_idx = idx
        self.speaker_listbox.selection_clear(0, "end")
        self.speaker_listbox.selection_set(selected_idx)
        self.speaker_listbox.see(selected_idx)

    def _populate_compare_combo(self) -> None:
        all_spk = self.repo.get_all_speakers(self.settings.get("custom_speakers"))
        options = ["Sin comparación", *[s["model_name"] for s in all_spk]]
        self.compare_combo.configure(values=options)

        cmp_id = str(self.settings.get("compare_speaker_id") or "")
        matched = next((s["model_name"] for s in all_spk if s["id"] == cmp_id), "Sin comparación")
        self.compare_var.set(matched)

    def _populate_saved_profiles(self) -> None:
        profiles = self.settings.get("saved_profiles") or []
        names = [str(p.get("name") or "Perfil") for p in profiles]
        self.saved_profiles_combo.configure(values=names)
        self.saved_profiles_combo.set(names[0] if names else "")

    def _show_add_speaker_dialog(self) -> None:
        is_hp = str(self.settings.get("active_device_class") or "speaker") == "headphone"
        dlg = tk.Toplevel(self.root)
        dlg.title(
            "Agregar Audífono Personalizado — OpenSpeaker EQ"
            if is_hp
            else "Agregar Bocina Personalizada — OpenSpeaker EQ"
        )
        dlg.configure(bg=COLORS["bg_app"])
        dlg.geometry("470x475" if is_hp else "460x430")
        dlg.resizable(False, False)
        dlg.transient(self.root)
        dlg.grab_set()
        apply_windows11_dwm_attributes(dlg, bg_color=COLORS["bg_app"])

        body = tk.Frame(dlg, bg=COLORS["bg_app"], padx=18, pady=16)
        body.pack(fill="both", expand=True)

        tk.Label(
            body,
            text="Agregar Audífono Personalizado" if is_hp else "Agregar Bocina Personalizada",
            bg=COLORS["bg_app"],
            fg=COLORS["text_primary"],
            font=FONTS["header"],
        ).pack(anchor="w", pady=(0, 10))

        name_var = tk.StringVar()
        brand_var = tk.StringVar(value="Genérico Personalizado" if is_hp else "Personalizada")
        fmin_var = tk.StringVar(value="20" if is_hp else "90")
        fmax_var = tk.StringVar(value="20000" if is_hp else "16000")
        rms_var = tk.StringVar(value="0.03" if is_hp else "10")
        cat_var = tk.StringVar(value="over_ear_closed" if is_hp else "compact_portable")
        driver_var = tk.StringVar(value="dynamic_headphone" if is_hp else "full_range")
        enclosure_var = tk.StringVar(
            value="closed_back_plastic" if is_hp else "passive_radiator_compact"
        )
        mono_var = tk.BooleanVar(value=False)

        fields = (
            ("Nombre del modelo:", name_var),
            ("Marca / Etiqueta:", brand_var),
            ("Frecuencia mínima fMin (Hz, 18–200):" if is_hp else "Frecuencia mínima fMin (Hz, 30–300):", fmin_var),
            ("Frecuencia máxima fMax (Hz, 8000–22000):", fmax_var),
            ("Potencia RMS (W, ej. 0.03 = 30 mW):" if is_hp else "Potencia RMS real (W, nunca PMPO):", rms_var),
        )
        for label_txt, var in fields:
            tk.Label(body, text=label_txt, bg=COLORS["bg_app"], fg=COLORS["text_secondary"], font=FONTS["small"]).pack(anchor="w")
            RoundedEntryBox(body, textvariable=var, height=28, bg_input=COLORS["bg_input"], parent_bg=COLORS["bg_app"]).pack(fill="x", pady=(2, 6))

        if is_hp:
            ttk.Combobox(
                body,
                textvariable=cat_var,
                values=("over_ear_closed", "on_ear_portable", "iem_wired", "tws_in_ear", "gaming_headset", "open_ear_bone"),
                state="readonly",
                style="Dark.TCombobox",
            ).pack(fill="x", pady=(2, 6))

        combos = tk.Frame(body, bg=COLORS["bg_app"])
        combos.pack(fill="x", pady=(2, 8))
        combos.columnconfigure(0, weight=1)
        combos.columnconfigure(1, weight=1)
        driver_opts = (
            ("dynamic_headphone", "iem_dynamic", "hybrid_dd_ba", "bone_conduction")
            if is_hp
            else ("full_range", "2_way_woofer_tweeter")
        )
        encl_opts = (
            ("closed_back_plastic", "in_ear_sealed", "semi_in_ear", "open_back_foam", "open_ear_acoustic")
            if is_hp
            else ("passive_radiator_compact", "bass_reflex_plastic", "bass_reflex_plastic_large")
        )
        ttk.Combobox(combos, textvariable=driver_var, values=driver_opts, state="readonly", style="Dark.TCombobox").grid(row=0, column=0, sticky="ew", padx=(0, 4))
        ttk.Combobox(combos, textvariable=enclosure_var, values=encl_opts, state="readonly", style="Dark.TCombobox").grid(row=0, column=1, sticky="ew", padx=(4, 0))

        mono_row = tk.Frame(body, bg=COLORS["bg_app"])
        mono_row.pack(fill="x", pady=(0, 10))
        mono_tg = RoundedToggle(mono_row, value=False, on_color=COLORS["accent_cyan"], command=lambda v: mono_var.set(bool(v)), parent_bg=COLORS["bg_app"])
        mono_tg.pack(side="left")
        tk.Label(
            mono_row,
            text="Forzar modo MONO de seguridad" if is_hp else "Bocina de 1 altavoz (MONO recomendado)",
            bg=COLORS["bg_app"],
            fg=COLORS["text_secondary"],
            font=FONTS["small"],
        ).pack(side="left", padx=(6, 0))

        def _save_custom() -> None:
            model_name = name_var.get().strip()
            if len(model_name) < 2:
                messagebox.showwarning("Nombre requerido", "Introduce al menos 2 caracteres para el modelo.", parent=dlg)
                return
            payload: dict[str, Any] = {
                "id": f"custom-{'hp-' if is_hp else ''}{to_slug(model_name)}",
                "deviceClass": "headphone" if is_hp else "speaker",
                "model_name": model_name,
                "brand": brand_var.get().strip() or ("Genérico Personalizado" if is_hp else "Personalizada"),
                "category": cat_var.get() if is_hp else "compact_portable",
                "is_generic_category_profile": False,
                "confidence_level": "estimado",
                "specs": {
                    "freq_min_hz": fmin_var.get(),
                    "freq_max_hz": fmax_var.get(),
                    "power_rms_watts": rms_var.get(),
                    "impedance_ohms": 32 if is_hp else 4,
                    "driver_type": driver_var.get(),
                    "enclosure_type": enclosure_var.get(),
                },
                "channel_mode": "mono" if mono_var.get() else "stereo",
                "monoRecommended": mono_var.get(),
                "recommendedPlacement": "free",
                "notchHintsHz": [250, 6800] if is_hp else [250, 2400],
                "notes": (
                    "Perfil de audífono personalizado creado localmente por el usuario."
                    if is_hp
                    else "Perfil personalizado creado localmente por el usuario (cifras PMPO ignoradas)."
                ),
            }
            if is_hp:
                payload["recommendedFit"] = "open" if cat_var.get() == "open_ear_bone" else "sealed"
                payload["crossfeedDefault"] = True
                payload["sibilanceGuardDefault"] = cat_var.get() in ("iem_wired", "tws_in_ear", "gaming_headset")
                payload["sibilanceGuardHz"] = 6800
            candidate = sanitize_speaker(payload)
            if not candidate:
                messagebox.showerror("Datos inválidos", "Verifica los parámetros acústicos ingresados.", parent=dlg)
                return
            customs = [s for s in (self.settings.get("custom_speakers") or []) if s.get("id") != candidate["id"]]
            customs.insert(0, candidate)
            self.settings["custom_speakers"] = customs
            self.active_speaker = candidate
            self.settings["active_device_class"] = "headphone" if is_hp else "speaker"
            if is_hp:
                self.settings["headphone_id"] = candidate["id"]
            else:
                self.settings["speaker_id"] = candidate["id"]
            self.settings["user_offsets_db"] = [0.0] * 10
            self._populate_speaker_list()
            self._populate_compare_combo()
            self._populate_dual_b_selectors()
            self._recalculate_dsp(sync_immediately=True)
            dlg.destroy()

        bar = tk.Frame(body, bg=COLORS["bg_app"])
        bar.pack(fill="x")
        RoundedButton(bar, text="Cancelar", command=dlg.destroy, radius=8, height=30, width=90, parent_bg=COLORS["bg_app"]).pack(side="right", padx=(8, 0))
        RoundedButton(
            bar,
            text="Guardar Audífono" if is_hp else "Guardar Bocina",
            command=_save_custom,
            radius=8,
            height=30,
            width=140,
            bg_normal=COLORS["accent_cyan"],
            fg_normal=COLORS["bg_app"],
            parent_bg=COLORS["bg_app"],
        ).pack(side="right")

    def _on_device_class_changed(self, device_class: str) -> None:
        if self._updating_ui:
            return
        target_cls = "headphone" if device_class == "headphone" else "speaker"
        if target_cls == self.settings.get("active_device_class"):
            return

        cur_pid = str(self.settings.get("preset_id") or "")
        if target_cls == "headphone":
            if cur_pid in USE_PRESETS:
                self.settings["speaker_preset_id"] = cur_pid
            next_pid = str(self.settings.get("headphone_preset_id") or "harman_smooth")
            if next_pid not in HEADPHONE_PRESETS:
                next_pid = "harman_smooth"
            target_id = str(self.settings.get("headphone_id") or "hp-over-ear-closed-generic")
        else:
            if cur_pid in HEADPHONE_PRESETS:
                self.settings["headphone_preset_id"] = cur_pid
            next_pid = str(self.settings.get("speaker_preset_id") or "flat_target")
            if next_pid not in USE_PRESETS:
                next_pid = "flat_target"
            target_id = str(self.settings.get("speaker_id") or "cat-compact-passive-radiator")

        pool = self.repo.get_speakers_by_class(target_cls, self.settings.get("custom_speakers"))
        chosen = next((s for s in pool if s["id"] == target_id), pool[0] if pool else self.active_speaker)

        self._updating_ui = True
        try:
            self.settings["active_device_class"] = target_cls
            self.settings["preset_id"] = next_pid
            self.settings["user_offsets_db"] = [0.0] * 10
            self.active_speaker = chosen
            if target_cls == "headphone":
                self.settings["headphone_id"] = chosen["id"]
                if chosen.get("recommendedFit") in FIT_MODES:
                    self.settings["fit_mode"] = str(chosen["recommendedFit"])
                if "crossfeedDefault" in chosen:
                    self.settings["crossfeed_enabled"] = bool(chosen["crossfeedDefault"])
                if "sibilanceGuardDefault" in chosen:
                    self.settings["sibilance_guard_enabled"] = bool(chosen["sibilanceGuardDefault"])
                if chosen.get("sibilanceGuardHz"):
                    self.settings["sibilance_guard_hz"] = float(chosen["sibilanceGuardHz"])
            else:
                self.settings["speaker_id"] = chosen["id"]
            self._hp_category_filter = "all"
            for fkey, btn in self.hp_filter_buttons.items():
                btn.set_selected(fkey == "all")
            self.search_var.set("")
            self._sync_preset_grid_for_class()
            self._sync_ui_widgets_from_settings()
            self._populate_speaker_list()
        finally:
            self._updating_ui = False
        self._recalculate_dsp(sync_immediately=True)
        self._manual_output_override = False
        mode_out = select_physical_output_for_mode(
            target_cls,
            outputs=self._output_devices,
            preferred_name=str(self.settings.get("output_device_name") or ""),
        )
        if mode_out is not None:
            self.settings["output_device_name"] = mode_out.name
            if hasattr(self, "output_device_var"):
                self.output_device_var.set(mode_out.label)
        if target_cls == "headphone":
            self._manual_input_override = False
            self._ensure_headphone_capture_priority(primary_output=mode_out, restart_engine=False)
        self._refresh_audio_devices(restart_engine=False)
        self.audio_engine.configure_routing(
            audio_mode="smart_global",
            output_device_name=str(self.settings.get("output_device_name", "")),
            input_device_name=str(self.settings.get("input_device_name", "")),
            device_class=target_cls,
            restart_if_running=True,
        )
        self._push_dual_config_to_engine(restart_if_running=False)
        self._update_headphone_bridge_warning()

    def _on_hp_filter_changed(self, filter_key: str) -> None:
        self._hp_category_filter = filter_key
        for fkey, btn in self.hp_filter_buttons.items():
            btn.set_selected(fkey == filter_key)
        self._populate_speaker_list()

    def _on_speaker_selected(self, _event: Any) -> None:
        sel = self.speaker_listbox.curselection()
        if not sel or not self.filtered_speakers:
            return
        idx = int(sel[0])
        if idx < 0 or idx >= len(self.filtered_speakers):
            return
        chosen = self.filtered_speakers[idx]
        if chosen["id"] == self.active_speaker.get("id"):
            return
        self.active_speaker = chosen
        dev_cls = self.repo.get_device_class(chosen)
        self.settings["active_device_class"] = dev_cls
        if dev_cls == "headphone":
            self.settings["headphone_id"] = chosen["id"]
            if chosen.get("recommendedFit") in FIT_MODES:
                self.settings["fit_mode"] = str(chosen["recommendedFit"])
            if "crossfeedDefault" in chosen:
                self.settings["crossfeed_enabled"] = bool(chosen["crossfeedDefault"])
            if "sibilanceGuardDefault" in chosen:
                self.settings["sibilance_guard_enabled"] = bool(chosen["sibilanceGuardDefault"])
            if chosen.get("sibilanceGuardHz"):
                self.settings["sibilance_guard_hz"] = float(chosen["sibilanceGuardHz"])
        else:
            self.settings["speaker_id"] = chosen["id"]
        self.settings["user_offsets_db"] = [0.0] * 10
        self._updating_ui = True
        try:
            self._sync_ui_widgets_from_settings()
        finally:
            self._updating_ui = False
        self._recalculate_dsp()

    def _on_placement_changed(self, placement_key: str) -> None:
        if self._updating_ui or placement_key not in PLACEMENT_MODES:
            return
        self.settings["placement_mode"] = placement_key
        self._recalculate_dsp()

    def _on_fit_changed(self, fit_key: str) -> None:
        if self._updating_ui or fit_key not in FIT_MODES:
            return
        self.settings["fit_mode"] = fit_key
        self._recalculate_dsp()

    def _on_crossfeed_toggled(self, val: bool) -> None:
        if self._updating_ui:
            return
        self.settings["crossfeed_enabled"] = bool(val)
        self._recalculate_dsp()

    def _on_sibilance_toggled(self, val: bool) -> None:
        if self._updating_ui:
            return
        self.settings["sibilance_guard_enabled"] = bool(val)
        self._recalculate_dsp()

    def _on_compare_changed(self, _event: Any) -> None:
        chosen_name = self.compare_var.get()
        if chosen_name == "Sin comparación":
            self.settings["compare_speaker_id"] = ""
        else:
            all_spk = self.repo.get_all_speakers(self.settings.get("custom_speakers"))
            found = next((s for s in all_spk if s["model_name"] == chosen_name), None)
            self.settings["compare_speaker_id"] = found["id"] if found else ""
        self._recalculate_dsp(sync_immediately=False)

    def select_preset(self, preset_id: str) -> None:
        if preset_id not in ALL_PRESETS:
            return
        self.settings["preset_id"] = preset_id
        if preset_id in HEADPHONE_PRESETS:
            self.settings["headphone_preset_id"] = preset_id
        elif preset_id in USE_PRESETS:
            self.settings["speaker_preset_id"] = preset_id
        self.settings["bypassed"] = False
        self._recalculate_dsp()

    def toggle_bypass(self) -> None:
        self.settings["bypassed"] = not bool(self.settings.get("bypassed", False))
        self._recalculate_dsp(sync_immediately=True)

    def _on_band_slider_moved(self, band_idx: int, val: float) -> None:
        if self._updating_ui:
            return
        desired = round_to_half_db(val)
        baseline = calculate_dsp_profile(
            self.active_speaker,
            preset_id=str(self.settings.get("preset_id", "flat_target")),
            placement_mode=str(self.settings.get("placement_mode", "free")),
            fit_mode=str(self.settings.get("fit_mode", "sealed")),
            crossfeed_enabled=bool(self.settings.get("crossfeed_enabled", False)),
            crossfeed_strength=float(self.settings.get("crossfeed_strength", 0.28)),
            sibilance_guard_enabled=bool(self.settings.get("sibilance_guard_enabled", False)),
            sibilance_guard_hz=float(self.settings.get("sibilance_guard_hz", 6800.0)),
        )["final_gains"][band_idx]
        offsets = list(self.settings.get("user_offsets_db") or [0.0] * 10)
        offsets[band_idx] = round_to_half_db(desired - baseline)
        self.settings["user_offsets_db"] = offsets
        self._recalculate_dsp()

    def _reset_single_band(self, band_idx: int) -> None:
        offsets = list(self.settings.get("user_offsets_db") or [0.0] * 10)
        offsets[band_idx] = 0.0
        self.settings["user_offsets_db"] = offsets
        self._recalculate_dsp()

    def _on_bass_boost_changed(self, val: float) -> None:
        if self._updating_ui:
            return
        self.settings["bass_boost_pct"] = int(round(val))
        self._recalculate_dsp()

    def _on_vocal_clarity_changed(self, val: float) -> None:
        if self._updating_ui:
            return
        self.settings["vocal_clarity_pct"] = int(round(val))
        self._recalculate_dsp()

    def _on_safe_loudness_changed(self, val: float) -> None:
        if self._updating_ui:
            return
        self.settings["safe_loudness_pct"] = int(round(val))
        self._recalculate_dsp()

    def _on_hpf_toggled(self, val: bool) -> None:
        if self._updating_ui:
            return
        self.settings["hpf_enabled"] = bool(val)
        self._recalculate_dsp()

    def _on_limiter_toggled(self, val: bool) -> None:
        if self._updating_ui:
            return
        self.settings["limiter_enabled"] = bool(val)
        self._recalculate_dsp()

    def _reset_eq_and_effects(self) -> None:
        is_hp = self.repo.get_device_class(self.active_speaker) == "headphone"
        default_pid = "harman_smooth" if is_hp else "flat_target"
        self._updating_ui = True
        try:
            self.settings["preset_id"] = default_pid
            if is_hp:
                self.settings["headphone_preset_id"] = default_pid
            else:
                self.settings["speaker_preset_id"] = default_pid
            self.settings["user_offsets_db"] = [0.0] * 10
            self.settings["notch_filters"] = []
            self.settings["bass_boost_pct"] = 0
            self.settings["vocal_clarity_pct"] = 0
            self.settings["safe_loudness_pct"] = 0
            self.settings["bass_db"] = 0.0
            self.settings["treble_db"] = 0.0
            self._sync_ui_widgets_from_settings()
        finally:
            self._updating_ui = False
        self._recalculate_dsp()

    # ------------------------------------------------------------------
    # Filtros Notch + Asistente de Calibración en 3 Pasos
    # ------------------------------------------------------------------
    def _open_calibration_wizard(self) -> None:
        hpf_hz = int((self.current_dsp or {}).get("hpf_hz", 100))
        CalibrationWizardDialog(
            self.root,
            audio_engine=self.audio_engine,
            speaker=self.active_speaker,
            current_notches=self.settings.get("notch_filters") or [],
            hpf_hz=hpf_hz,
            on_apply_notches=self._apply_wizard_notches,
            on_toggle_bypass=self.toggle_bypass,
            is_bypassed=lambda: bool(self.settings.get("bypassed", False)),
        )

    def _apply_wizard_notches(self, notches: list[dict[str, float]]) -> None:
        self.settings["notch_filters"] = normalize_notch_filters(notches)
        self._recalculate_dsp(sync_immediately=True)

    def _quick_add_hint_notch(self, freq_hz: float) -> None:
        current = self.settings.get("notch_filters") or []
        updated = merge_notch_filters(
            current,
            {"fc": freq_hz, "gain_db": -3.5, "q": 6.0},
            max_count=MAX_NOTCH_FILTERS,
        )
        self.settings["notch_filters"] = normalize_notch_filters(updated)
        self._recalculate_dsp(sync_immediately=False)

    def _remove_notch_at(self, idx: int) -> None:
        current = list(self.settings.get("notch_filters") or [])
        if 0 <= idx < len(current):
            current.pop(idx)
            self.settings["notch_filters"] = normalize_notch_filters(current)
            self._recalculate_dsp(sync_immediately=False)

    def _refresh_notch_chips(self) -> None:
        for child in self.notch_chips_frame.winfo_children():
            child.destroy()

        notches = normalize_notch_filters(self.settings.get("notch_filters"))
        if not notches:
            hints = self.active_speaker.get("notchHintsHz") or []
            tk.Label(
                self.notch_chips_frame,
                text="Notch: sin resonancias activas",
                bg=COLORS["bg_card"],
                fg=COLORS["text_muted"],
                font=FONTS["small"],
            ).pack(side="left", padx=(0, 6))
            for hz in hints[:2]:
                RoundedButton(
                    self.notch_chips_frame,
                    text=f"+Notch {int(round(float(hz)))}Hz",
                    command=lambda f=float(hz): self._quick_add_hint_notch(f),
                    radius=7,
                    height=22,
                    width=88,
                    font=FONTS["mono_micro"],
                    parent_bg=COLORS["bg_card"],
                ).pack(side="left", padx=(0, 4))
            return

        for idx, nf in enumerate(notches):
            RoundedButton(
                self.notch_chips_frame,
                text=f"N:{int(round(nf['fc']))}Hz {nf['gain_db']:+.1f}dB ×",
                command=lambda i=idx: self._remove_notch_at(i),
                radius=7,
                height=22,
                width=112,
                font=FONTS["mono_micro"],
                bg_normal=COLORS["accent_rose_bg"],
                fg_normal=COLORS["accent_rose_text"],
                border_color="#531C34",
                parent_bg=COLORS["bg_card"],
            ).pack(side="left", padx=(0, 4))

    def _sync_ui_widgets_from_settings(self) -> None:
        dev_cls = str(self.settings.get("active_device_class") or "speaker")
        self.device_class_seg.set(dev_cls, trigger=False)
        self._sync_device_class_containers()
        self.bass_slider.set(float(self.settings.get("bass_boost_pct", 0)))
        self.vocal_slider.set(float(self.settings.get("vocal_clarity_pct", 0)))
        self.loud_slider.set(float(self.settings.get("safe_loudness_pct", 0)))
        self.hpf_toggle.set(bool(self.settings.get("hpf_enabled", True)))
        self.limiter_toggle.set(bool(self.settings.get("limiter_enabled", True)))
        self.tray_toggle.set(bool(self.settings.get("minimize_to_tray", True)))
        self.rta_toggle.set(bool(self.settings.get("rta_enabled", True)))
        self.auto_dev_toggle.set(bool(self.settings.get("auto_device_profile", True)))
        self.loudness_match_toggle.set(bool(self.settings.get("loudness_matched_ab", True)))
        self.placement_seg.set(str(self.settings.get("placement_mode", "free")), trigger=False)
        self.fit_seg.set(str(self.settings.get("fit_mode", "sealed")), trigger=False)
        self.crossfeed_toggle.set(bool(self.settings.get("crossfeed_enabled", True)))
        self.sibilance_toggle.set(bool(self.settings.get("sibilance_guard_enabled", False)))
        self.mono_toggle.set(bool(self.settings.get("mono_mode", False)))
        bal = float(self.settings.get("balance_lr", 0.0))
        self.balance_slider.set(bal)
        self.balance_lbl.configure(text="Centro" if abs(bal) < 0.02 else f"{bal:+.2f}")
        self.swap_lr_toggle.set(bool(self.settings.get("swap_lr", False)))
        self.pol_l_toggle.set(bool(self.settings.get("invert_left", False)))
        self.pol_r_toggle.set(bool(self.settings.get("invert_right", False)))
        self._sync_dual_widgets_from_settings()

    def _sync_dual_widgets_from_settings(self) -> None:
        dual = self.settings.get("dual_output") or {}
        self.dual_enable_toggle.set(bool(dual.get("enabled", False)))
        delay = float(dual.get("delay_ms", 0.0))
        tgt = str(dual.get("delay_target") or "A")
        self.dual_delay_slider.set(delay)
        self.dual_target_seg.set(tgt, trigger=False)
        self.dual_delay_lbl.configure(text=f"{delay:.1f} ms en {tgt}")
        self.dual_spatial_seg.set(str(dual.get("spatial_mode") or "dual_stereo"), trigger=False)
        ta = float(dual.get("trim_a_db", 0.0))
        tb = float(dual.get("trim_b_db", 0.0))
        self.trim_a_slider.set(ta)
        self.trim_b_slider.set(tb)
        self.trim_a_lbl.configure(text=f"{ta:.1f} dB")
        self.trim_b_lbl.configure(text=f"{tb:.1f} dB")
        self.drift_lock_toggle.set(bool(dual.get("drift_lock_enabled", True)))
        self.dual_indep_toggle.set(bool(dual.get("independent_eq", False)))
        self._toggle_dual_b_panel_visibility(bool(dual.get("independent_eq", False)))

    # ------------------------------------------------------------------
    # Cálculo DSP, actualización atómica en tiempo real y refresco visual
    # ------------------------------------------------------------------
    def _recalculate_dsp(self, sync_immediately: bool = False) -> None:
        fit_mode = str(self.settings.get("fit_mode") or "sealed")
        crossfeed_on = bool(self.settings.get("crossfeed_enabled", True))
        crossfeed_str = float(self.settings.get("crossfeed_strength", 0.28))
        sib_on = bool(self.settings.get("sibilance_guard_enabled", False))
        sib_hz = float(self.settings.get("sibilance_guard_hz", 6800.0))

        dsp = calculate_dsp_profile(
            self.active_speaker,
            preset_id=str(self.settings.get("preset_id", "flat_target")),
            user_offsets_db=self.settings.get("user_offsets_db"),
            mic_offsets_db=self.settings.get("mic_offsets_db"),
            bass_boost_pct=float(self.settings.get("bass_boost_pct", 0)),
            vocal_clarity_pct=float(self.settings.get("vocal_clarity_pct", 0)),
            safe_loudness_pct=float(self.settings.get("safe_loudness_pct", 0)),
            bass_db=float(self.settings.get("bass_db", 0.0)),
            treble_db=float(self.settings.get("treble_db", 0.0)),
            placement_mode=str(self.settings.get("placement_mode", "free")),
            notch_filters=self.settings.get("notch_filters"),
            mono_mode=bool(self.settings.get("mono_mode", False)),
            balance_lr=float(self.settings.get("balance_lr", 0.0)),
            swap_lr=bool(self.settings.get("swap_lr", False)),
            invert_left=bool(self.settings.get("invert_left", False)),
            invert_right=bool(self.settings.get("invert_right", False)),
            fit_mode=fit_mode,
            crossfeed_enabled=crossfeed_on,
            crossfeed_strength=crossfeed_str,
            sibilance_guard_enabled=sib_on,
            sibilance_guard_hz=sib_hz,
        )
        self.current_dsp = dsp

        self.audio_engine.update_dsp_settings(
            dsp=dsp,
            bypassed=bool(self.settings.get("bypassed", False)),
            hpf_enabled=bool(self.settings.get("hpf_enabled", True)),
            limiter_enabled=bool(self.settings.get("limiter_enabled", True)),
            bass_db=float(self.settings.get("bass_db", 0.0)),
            treble_db=float(self.settings.get("treble_db", 0.0)),
            fit_mode=fit_mode,
            crossfeed_enabled=crossfeed_on,
            crossfeed_strength=crossfeed_str,
            sibilance_guard_enabled=sib_on,
            sibilance_guard_hz=sib_hz,
        )
        self._apply_loudness_matched_trim()
        self._refresh_ui_from_dsp(dsp)
        self._persist_current_device_profile()

        if sync_immediately:
            self.repo.save_settings(self.settings)
        else:
            self._schedule_settings_save()

        if hasattr(self, "tray"):
            self.tray.refresh()

    def _get_active_comparison(self, dsp: dict[str, Any]) -> dict[str, Any] | None:
        cmp_id = str(self.settings.get("compare_speaker_id") or "")
        if not cmp_id:
            return None
        all_spk = self.repo.get_all_speakers(self.settings.get("custom_speakers"))
        target = next((s for s in all_spk if s["id"] == cmp_id), None)
        if not target:
            return None
        return compare_dsp_profiles(self.active_speaker, dsp, target, preset_id=dsp["preset_id"])

    def _refresh_ui_from_dsp(self, dsp: dict[str, Any]) -> None:
        bypassed = bool(self.settings.get("bypassed", False))
        hpf_on = bool(self.settings.get("hpf_enabled", True))
        limiter_on = bool(self.settings.get("limiter_enabled", True))
        is_hp = str(dsp.get("device_class") or self.repo.get_device_class(self.active_speaker)) == "headphone"
        self.settings["active_device_class"] = "headphone" if is_hp else "speaker"
        self.device_class_seg.set(self.settings["active_device_class"], trigger=False)
        self._sync_device_class_containers()
        self._sync_preset_grid_for_class()

        if bypassed:
            self.bypass_btn.set_text("BYPASS (A/B)")
            self.bypass_btn.set_palette(
                bg_normal=COLORS["accent_amber"],
                bg_hover="#FBBF24",
                bg_active=COLORS["accent_amber"],
                fg_normal=COLORS["bg_app"],
                fg_active=COLORS["bg_app"],
                border_color=COLORS["accent_amber"],
            )
        else:
            self.bypass_btn.set_text("EQ ACTIVO")
            self.bypass_btn.set_palette(
                bg_normal=COLORS["accent_cyan"],
                bg_hover=COLORS["accent_cyan_hover"],
                bg_active=COLORS["accent_cyan"],
                fg_normal=COLORS["bg_app"],
                fg_active=COLORS["bg_app"],
                border_color=COLORS["accent_cyan"],
            )

        spk = self.active_speaker
        specs = spk.get("specs", {})
        self.info_name_lbl.configure(text=spk.get("model_name", ""))
        self.conf_badge.set_badge(str(spk.get("confidence_level", "estimado")).upper())
        cat_lbl = CATEGORY_LABELS.get(spk.get("category", ""), "Audífono" if is_hp else "Altavoz")
        drv_lbl = DRIVER_LABELS.get(specs.get("driver_type", ""), "Rango completo")
        p_rms = float(specs.get("power_rms_watts") or (0.03 if is_hp else 6.0))
        if is_hp or p_rms < 1.0:
            pwr_txt = f"{round(p_rms * 1000):.0f} mW · {int(specs.get('impedance_ohms') or 32)} Ω"
        else:
            pwr_txt = f"{int(round(p_rms))} W RMS"
        mono_tag = " · MONO" if spk.get("channel_mode") == "mono" else " · Estéreo"
        self.info_specs_lbl.configure(
            text=(
                f"{pwr_txt} · "
                f"fMin {int(specs.get('freq_min_hz', 20 if is_hp else 100))} Hz · HPF {dsp['hpf_hz']} Hz · "
                f"{cat_lbl}{mono_tag} · {drv_lbl}"
            )
        )
        pmpo = spk.get("claimed_pmpo_label")
        if is_hp:
            sib_hz = int(round(float((dsp.get("sibilance_guard") or {}).get("freq_hz") or 6800)))
            self.info_pmpo_lbl.configure(
                text=f"Seguridad auditiva · Anti-Sibilancia {sib_hz} Hz · Límite seguro activo"
            )
            self.sibilance_lbl.configure(text=f"Guardia Anti-Sibilancia ({sib_hz} Hz)")
        else:
            self.info_pmpo_lbl.configure(
                text=f"Etiqueta comercial: {pmpo}" if pmpo else "Cifras PMPO ignoradas en todo cálculo DSP."
            )
        self.info_notes_lbl.configure(text=spk.get("notes", ""))

        if not getattr(self.test_speaker_btn, "disabled", False):
            self.test_speaker_btn.set_text(
                "Probar Audífono (Ruido Rosa 3 s)" if is_hp else "Probar Bocina (Ruido Rosa 3 s)"
            )

        rec_pl = str(dsp.get("recommended_placement") or "free")
        rec_short = PLACEMENT_MODES.get(rec_pl, PLACEMENT_MODES["free"])["short_label"]
        act_pl = dsp["placement"]["label"]
        self.placement_hint_lbl.configure(text=f"Rec: {rec_short} · {act_pl}")

        if is_hp:
            fit_info = dsp.get("fit") or FIT_MODES["sealed"]
            rec_fit = str(spk.get("recommendedFit") or "sealed")
            rec_fit_short = FIT_MODES.get(rec_fit, FIT_MODES["sealed"])["short_label"]
            self.fit_hint_lbl.configure(text=f"Rec: {rec_fit_short} · {fit_info['label']}")

        if dsp.get("mono_recommended"):
            if not self.mono_rec_badge.winfo_manager():
                self.mono_rec_badge.pack(side="right")
        else:
            if self.mono_rec_badge.winfo_manager():
                self.mono_rec_badge.pack_forget()

        active_pid = str(self.settings.get("preset_id", "harman_smooth" if is_hp else "flat_target"))
        for pid, btn in self.preset_buttons.items():
            btn.set_selected(pid == active_pid and not bypassed)

        slot_key = "bypass" if bypassed else str(self.settings.get("active_compare_slot") or "A")
        self.ab_seg.set(slot_key, trigger=False)

        self.metric_pregain_badge.set_badge(f"Pre-Ganancia: {format_db(dsp['pre_gain_db'], signed=True)} dB")
        self.metric_hpf_badge.set_badge(f"Corte HPF: {dsp['hpf_hz']} Hz" if hpf_on else "Corte HPF: OFF")
        peak_val = max(dsp.get("combined_gains") or dsp["final_gains"])
        self.metric_peak_badge.set_badge(f"Pico Máx: {format_db(peak_val, signed=True)} dB")

        comparison = self._get_active_comparison(dsp)
        if comparison:
            self.compare_banner_lbl.configure(
                text=(
                    f"Comparando contra {comparison['compare_speaker']['model_name']} · "
                    f"HPF: {comparison['hpf_text']} · {comparison['tonal_summary']}"
                )
            )
            if not self.compare_banner_lbl.winfo_manager():
                self.compare_banner_lbl.pack(fill="x", pady=(0, 6), before=self.curve_canvas)
        else:
            if self.compare_banner_lbl.winfo_manager():
                self.compare_banner_lbl.pack_forget()

        self._refresh_notch_chips()

        self._updating_ui = True
        try:
            for idx, gain_db in enumerate(dsp["final_gains"]):
                if idx < len(self.band_sliders):
                    self.band_sliders[idx].set(gain_db)
                    self.band_sliders[idx].set_muted(bypassed)
                if idx < len(self.band_db_labels):
                    self.band_db_labels[idx].configure(
                        text=f"{format_db(gain_db, signed=True)}",
                        fg=COLORS["text_muted"] if bypassed else COLORS["accent_cyan"],
                    )
        finally:
            self._updating_ui = False

        fx = dsp["effects"]
        bass_floor = 45 if is_hp else 85
        eff_bass_hz = max(int(fx["safe_bass_hz"]), bass_floor, int(dsp["hpf_hz"]) if hpf_on else 0)
        self.bass_val_lbl.configure(text=f"{fx['bass_boost_pct']}%")
        self.bass_sub_lbl.configure(text=f"{eff_bass_hz} Hz · +{fx['safe_bass_gain_db']:.1f} dB")
        self.vocal_val_lbl.configure(text=f"{fx['vocal_clarity_pct']}%")
        self.vocal_sub_lbl.configure(text=f"2.5k +{fx['vocal_clarity_boost_db']:.1f} · 250 {fx['vocal_clarity_cut_db']:.1f}")
        self.loud_val_lbl.configure(text=f"{fx['safe_loudness_pct']}%")
        self.loud_sub_lbl.configure(text=f"Comp. suave +{fx['safe_loudness_gain_db']:.1f} dB")
        self.bass_slider.set_muted(bypassed)
        self.vocal_slider.set_muted(bypassed)
        self.loud_slider.set_muted(bypassed)

        self.hpf_sub_lbl.configure(text=f"Corte {dsp['hpf_hz']} Hz" if hpf_on else "Desactivado")
        lim_db = min(-0.5, float(dsp["limiter"]["threshold_db"]))
        self.lim_sub_lbl.configure(
            text=f"Techo {lim_db:.1f} dBFS" if limiter_on else "Seguridad -0.5 dBFS"
        )

        self._redraw_curve(comparison)

    def _redraw_curve(self, comparison: dict[str, Any] | None = None) -> None:
        if not self.current_dsp:
            return
        cmp_obj = comparison if comparison is not None else self._get_active_comparison(self.current_dsp)
        self.curve_canvas.render(
            dsp=self.current_dsp,
            active_name=str(self.active_speaker.get("model_name", "Bocina")),
            hpf_enabled=bool(self.settings.get("hpf_enabled", True)),
            bypassed=bool(self.settings.get("bypassed", False)),
            bass_db=float(self.settings.get("bass_db", 0.0)),
            treble_db=float(self.settings.get("treble_db", 0.0)),
            comparison=cmp_obj,
        )

    def _schedule_settings_save(self) -> None:
        if self._save_after_id is not None:
            try:
                self.root.after_cancel(self._save_after_id)
            except Exception:
                pass
        self._save_after_id = self.root.after(350, lambda: self.repo.save_settings(self.settings))

    def _on_autostart_toggled(self, enabled: bool) -> None:
        ok = set_autostart_with_windows(bool(enabled), minimized=True)
        if not ok and sys.platform == "win32":
            self.diag_feedback_lbl.configure(text="No se pudo actualizar el Registro de Windows.")
        else:
            self.diag_feedback_lbl.configure(
                text="Inicio automático minimizado activado." if enabled else "Inicio automático desactivado."
            )

    def _on_minimize_tray_toggled(self, enabled: bool) -> None:
        self.settings["minimize_to_tray"] = bool(enabled)
        self.repo.save_settings(self.settings)

    # ------------------------------------------------------------------
    # Perfiles, AutoEQ y Respaldos JSON
    # ------------------------------------------------------------------
    def _save_custom_profile(self) -> None:
        name = self.profile_name_var.get().strip()
        if not name:
            messagebox.showwarning("Nombre requerido", "Escribe un nombre antes de guardar el perfil.", parent=self.root)
            return
        profiles = list(self.settings.get("saved_profiles") or [])
        profiles = [p for p in profiles if p.get("name") != name]
        dev_cls = self.repo.get_device_class(self.active_speaker)
        profiles.insert(
            0,
            {
                "name": name,
                "active_device_class": dev_cls,
                "speaker_id": self.active_speaker["id"],
                "preset_id": self.settings.get("preset_id", "flat_target"),
                "placement_mode": self.settings.get("placement_mode", "free"),
                "fit_mode": self.settings.get("fit_mode", "sealed"),
                "crossfeed_enabled": bool(self.settings.get("crossfeed_enabled", True)),
                "crossfeed_strength": float(self.settings.get("crossfeed_strength", 0.28)),
                "sibilance_guard_enabled": bool(self.settings.get("sibilance_guard_enabled", False)),
                "sibilance_guard_hz": float(self.settings.get("sibilance_guard_hz", 6800.0)),
                "user_offsets_db": list(self.settings.get("user_offsets_db") or [0.0] * 10),
                "notch_filters": list(self.settings.get("notch_filters") or []),
                "bass_boost_pct": int(self.settings.get("bass_boost_pct", 0)),
                "vocal_clarity_pct": int(self.settings.get("vocal_clarity_pct", 0)),
                "safe_loudness_pct": int(self.settings.get("safe_loudness_pct", 0)),
                "bass_db": float(self.settings.get("bass_db", 0.0)),
                "treble_db": float(self.settings.get("treble_db", 0.0)),
                "mono_mode": bool(self.settings.get("mono_mode", False)),
                "hpf_enabled": bool(self.settings.get("hpf_enabled", True)),
                "limiter_enabled": bool(self.settings.get("limiter_enabled", True)),
            },
        )
        self.settings["saved_profiles"] = profiles[:30]
        self.profile_name_var.set("")
        self._populate_saved_profiles()
        self.repo.save_settings(self.settings)

    def _load_selected_profile(self) -> None:
        selected = self.saved_profiles_combo.get()
        profiles = self.settings.get("saved_profiles") or []
        prof = next((p for p in profiles if p.get("name") == selected), None)
        if not prof:
            return
        self._updating_ui = True
        try:
            self.active_speaker = self.repo.find_speaker_by_id(
                str(prof.get("speaker_id", "")),
                self.settings.get("custom_speakers"),
            )
            dev_cls = str(
                prof.get("active_device_class") or self.repo.get_device_class(self.active_speaker)
            )
            self.settings["active_device_class"] = "headphone" if dev_cls == "headphone" else "speaker"
            if self.settings["active_device_class"] == "headphone":
                self.settings["headphone_id"] = self.active_speaker["id"]
                self.settings["headphone_preset_id"] = prof.get("preset_id", "harman_smooth")
            else:
                self.settings["speaker_id"] = self.active_speaker["id"]
                self.settings["speaker_preset_id"] = prof.get("preset_id", "flat_target")
            self.settings["preset_id"] = prof.get("preset_id", "flat_target")
            self.settings["placement_mode"] = prof.get("placement_mode", "free")
            if prof.get("fit_mode") in FIT_MODES:
                self.settings["fit_mode"] = str(prof["fit_mode"])
            if "crossfeed_enabled" in prof:
                self.settings["crossfeed_enabled"] = bool(prof["crossfeed_enabled"])
            if "crossfeed_strength" in prof:
                self.settings["crossfeed_strength"] = float(prof["crossfeed_strength"])
            if "sibilance_guard_enabled" in prof:
                self.settings["sibilance_guard_enabled"] = bool(prof["sibilance_guard_enabled"])
            if prof.get("sibilance_guard_hz") is not None:
                self.settings["sibilance_guard_hz"] = float(prof["sibilance_guard_hz"])
            self.settings["user_offsets_db"] = list(prof.get("user_offsets_db") or [0.0] * 10)
            self.settings["notch_filters"] = normalize_notch_filters(prof.get("notch_filters"))
            self.settings["bass_boost_pct"] = int(prof.get("bass_boost_pct", 0))
            self.settings["vocal_clarity_pct"] = int(prof.get("vocal_clarity_pct", 0))
            self.settings["safe_loudness_pct"] = int(prof.get("safe_loudness_pct", 0))
            self.settings["bass_db"] = float(prof.get("bass_db", 0.0))
            self.settings["treble_db"] = float(prof.get("treble_db", 0.0))
            self.settings["mono_mode"] = bool(prof.get("mono_mode", False))
            self.settings["hpf_enabled"] = bool(prof.get("hpf_enabled", True))
            self.settings["limiter_enabled"] = bool(prof.get("limiter_enabled", True))
            self._sync_preset_grid_for_class()
            self._sync_ui_widgets_from_settings()
        finally:
            self._updating_ui = False

        self._populate_speaker_list()
        self._recalculate_dsp(sync_immediately=True)

    def _import_autoeq_file(self) -> None:
        file_path = filedialog.askopenfilename(
            parent=self.root,
            title="Importar curva AutoEQ / REW (.txt)",
            filetypes=[("Archivos de texto AutoEQ / REW", "*.txt"), ("Todos los archivos", "*.*")],
        )
        if not file_path:
            return
        try:
            raw_text = Path(file_path).read_text(encoding="utf-8-sig", errors="replace")
            res = parse_autoeq_and_project(raw_text, ISO_BANDS_HZ)
            if not res["valid"]:
                messagebox.showwarning("Archivo no compatible", str(res["error"]), parent=self.root)
                return
            self.settings["user_offsets_db"] = res["bands10"]
            self._recalculate_dsp(sync_immediately=True)
            messagebox.showinfo(
                "Curva importada",
                f"Se proyectaron {res['filter_count']} filtros sobre las 10 bandas ISO.\n"
                f"Pre-Ganancia segura recalculada: {format_db(self.current_dsp['pre_gain_db'])} dB.",
                parent=self.root,
            )
        except Exception as exc:
            messagebox.showerror("Error al importar", f"No se pudo leer el archivo:\n{exc}", parent=self.root)

    def _export_backup_json(self) -> None:
        target = filedialog.asksaveasfilename(
            parent=self.root,
            title="Exportar respaldo de perfiles",
            defaultextension=".json",
            initialfile="openspeaker_eq_respaldo.json",
            filetypes=[("Archivo JSON", "*.json")],
        )
        if not target:
            return
        try:
            self.repo.export_backup_json(Path(target), self.settings)
            self.diag_feedback_lbl.configure(text=f"Respaldo guardado en {target}")
        except Exception as exc:
            messagebox.showerror("Error al exportar", str(exc), parent=self.root)

    def _import_backup_json(self) -> None:
        source = filedialog.askopenfilename(
            parent=self.root,
            title="Restaurar respaldo de perfiles",
            filetypes=[("Archivo JSON", "*.json")],
        )
        if not source:
            return
        try:
            restored = self.repo.import_backup_json(Path(source))
            self._updating_ui = True
            try:
                self.settings = restored
                self.active_speaker = self.repo.find_speaker_by_id(
                    str(self.settings.get("speaker_id", "")),
                    self.settings.get("custom_speakers"),
                )
                self._sync_ui_widgets_from_settings()
            finally:
                self._updating_ui = False

            self._populate_speaker_list()
            self._populate_compare_combo()
            self._populate_saved_profiles()
            self._populate_dual_b_selectors()
            self._refresh_audio_devices(restart_engine=True)
            self._recalculate_dsp(sync_immediately=True)
            self.diag_feedback_lbl.configure(text="Respaldo restaurado correctamente.")
        except Exception as exc:
            messagebox.showerror("Error al restaurar", str(exc), parent=self.root)

    # ------------------------------------------------------------------
    # Ciclo de ventana, Diagnóstico y Bandeja
    # ------------------------------------------------------------------
    def _on_close_requested(self) -> None:
        try:
            if hasattr(self, "tray_toggle") and self.tray_toggle.get() and self.tray.is_supported:
                self.root.withdraw()
                self._set_ui_visibility(False)
                self.repo.save_settings(self.settings)
                return
        except Exception as exc:
            log_audio(f"Error ocultando ventana en bandeja al cerrar: {exc}", "WARN", exc_info=True)
        self.quit_completely()

    def show_window(self) -> None:
        self.root.deiconify()
        if self.root.winfo_screenwidth() >= 1600 and not self._is_fullscreen and sys.platform == "win32":
            try:
                self.root.state("zoomed")
            except Exception:
                self.root.state("normal")
        else:
            self.root.state("normal")
        apply_windows11_dwm_attributes(self.root)
        self.root.lift()
        self.root.focus_force()
        self._set_ui_visibility(True)
        self.root.after(40, self._redraw_curve)

    def _show_diagnostics_dialog(self) -> None:
        dlg = tk.Toplevel(self.root)
        dlg.title("Diagnóstico de Audio WASAPI - OpenSpeaker EQ")
        dlg.configure(bg=COLORS["bg_app"])
        dlg.geometry("660x560")
        dlg.minsize(520, 420)
        dlg.transient(self.root)
        dlg.grab_set()
        apply_windows11_dwm_attributes(dlg, bg_color=COLORS["bg_app"])

        body = tk.Frame(dlg, bg=COLORS["bg_app"], padx=16, pady=16)
        body.pack(fill="both", expand=True)

        tk.Label(
            body,
            text="Diagnóstico del Motor de Audio WASAPI v2.0",
            font=get_font("header"),
            bg=get_color("bg_app"),
            fg=get_color("text_primary"),
        ).pack(anchor="w", pady=(0, 10))

        tel = self.audio_engine.get_telemetry()
        out_sr = int(tel.get("sample_rate") or 0)
        in_sr = int(tel.get("in_sample_rate") or 0)
        in_ch = int(tel.get("in_channels") or 0)
        out_ch = int(tel.get("out_channels") or 0)
        in_fmt = str(tel.get("in_format") or "N/D")
        out_fmt = str(tel.get("out_format") or "N/D")
        frames_cap = int(tel.get("frames_captured") or 0)
        frames_play = int(tel.get("frames_played") or 0)
        rms_db = float(tel.get("rms_db") or -60.0)
        dual_desc = (
            f"Activo -> {tel.get('dual_output_name')} | Delay={tel.get('dual_delay_ms', 0):.1f}ms "
            f"({tel.get('dual_delay_target', 'A')}) | Drift={tel.get('dual_drift_ppm', 0.0):+.1f} ppm"
            if tel.get("dual_active")
            else ("Degradado -> " + str(tel.get("dual_error") or "B desconectada") if tel.get("dual_degraded") else "Inactivo")
        )
        b_diag = tel.get("browser_diagnostics") or {}
        eq_d = float(tel.get("eq_delta_db") or 0.0)
        eq_rms_d = float(tel.get("eq_rms_delta_db") or 0.0)
        probe_d = float(tel.get("startup_probe_delta_db") or 0.0)
        info_lines = [
            f"• Estado del motor: {str(tel.get('state', '')).upper()} — {tel.get('message', '')}",
            f"• Origen (Loopback/Entrada): {tel.get('capture_name') or 'Automático'} ({in_sr} Hz, {in_ch} ch, {in_fmt})",
            f"• Salida Principal (A): {tel.get('output_name') or 'Predeterminado'} ({out_sr} Hz, {out_ch} ch, {out_fmt})",
            f"• Salida Dual (B): {dual_desc}",
            f"• Verificación DSP en muestras: Δ Pico={eq_d:.2f} dB · Δ RMS={eq_rms_d:.2f} dB · Probe arranque={probe_d:.2f} dB · Activo={'SÍ' if tel.get('eq_processing_verified') else 'En espera/Plano'}",
            f"• Navegadores web (pycaw): [{b_diag.get('status', 'idle')}] {b_diag.get('summary') or b_diag.get('headline', 'Sin sesiones')} — {b_diag.get('detail', '')}",
            f"• Tramas: Capturadas={frames_cap} · Reproducidas={frames_play} · Nivel={rms_db:.1f} dBFS · Headroom={tel.get('headroom_db', 0):.1f} dB",
            f"• Último error: {tel.get('last_error') or 'Ninguno'}",
        ]

        info_box = tk.Frame(body, bg=COLORS["bg_card"], padx=12, pady=10)
        info_box.pack(fill="x", pady=(0, 12))
        for line in info_lines:
            tk.Label(
                info_box,
                text=line,
                font=FONTS["small"],
                bg=COLORS["bg_card"],
                fg=COLORS["text_secondary"],
                anchor="w",
            ).pack(fill="x", pady=1)

        tk.Label(
            body,
            text="Registro de eventos (audio_engine.log):",
            font=FONTS["body_bold"],
            bg=COLORS["bg_app"],
            fg=COLORS["text_secondary"],
        ).pack(anchor="w", pady=(0, 4))

        log_path = get_audio_engine_log_path()
        if log_path.exists():
            try:
                lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
                log_content = "\n".join(lines[-60:])
            except Exception as exc:
                log_content = f"Error al leer log: {exc}"
        else:
            log_content = "El archivo de registro aún no contiene eventos."

        text_frame = tk.Frame(body, bg="#0B1120")
        text_frame.pack(fill="both", expand=True, pady=(0, 12))

        txt = tk.Text(
            text_frame,
            bg="#0B1120",
            fg="#94A3B8",
            insertbackground="#38BDF8",
            font=("Consolas", 9),
            wrap="none",
            borderwidth=0,
            padx=8,
            pady=8,
        )
        txt.insert("1.0", log_content)
        txt.configure(state="disabled")
        txt.pack(side="left", fill="both", expand=True)

        sb = ttk.Scrollbar(text_frame, orient="vertical", command=txt.yview)
        sb.pack(side="right", fill="y")
        txt.configure(yscrollcommand=sb.set)

        btn_bar = tk.Frame(body, bg=COLORS["bg_app"])
        btn_bar.pack(fill="x")

        def _copy_log() -> None:
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(
                    "--- DIAGNÓSTICO OPENSPEAKER EQ ---\n"
                    + "\n".join(info_lines)
                    + f"\n\n--- REGISTRO ---\n{log_content}"
                )
                copy_btn.set_text("¡Copiado!")
                self.root.after(
                    1500,
                    lambda: copy_btn.set_text("Copiar diagnóstico") if copy_btn.winfo_exists() else None,
                )
            except Exception as exc:
                log_audio(f"No se pudo copiar diagnóstico al portapapeles: {exc}", "WARN")

        def _open_folder() -> None:
            try:
                if sys.platform == "win32":
                    os.startfile(log_path.parent)
            except Exception as exc:
                log_audio(f"No se pudo abrir carpeta de logs: {exc}", "WARN")

        copy_btn = RoundedButton(
            btn_bar,
            text="Copiar diagnóstico",
            command=_copy_log,
            bg_normal=get_color("bg_control"),
            fg_normal=get_color("text_primary"),
            bg_hover=get_color("bg_control_hover"),
            radius=8,
            height=30,
            padx=12,
            parent_bg=get_color("bg_app"),
            font=get_font("small_bold"),
        )
        copy_btn.pack(side="left", padx=(0, 8))

        if sys.platform == "win32":
            RoundedButton(
                btn_bar,
                text="Abrir carpeta de logs",
                command=_open_folder,
                bg_normal=get_color("bg_control"),
                fg_normal=get_color("text_secondary"),
                bg_hover=get_color("bg_control_hover"),
                radius=8,
                height=30,
                padx=12,
                parent_bg=get_color("bg_app"),
                font=get_font("small"),
            ).pack(side="left", padx=(0, 8))

        RoundedButton(
            btn_bar,
            text="Cerrar",
            command=dlg.destroy,
            bg_normal=get_color("accent_blue"),
            fg_normal="#FFFFFF",
            bg_hover=get_color("accent_blue_hover"),
            radius=8,
            height=30,
            padx=16,
            parent_bg=get_color("bg_app"),
            font=get_font("small_bold"),
        ).pack(side="right")

    def quit_completely(self) -> None:
        self._closing = True
        for after_id in (self._save_after_id, self._telemetry_after_id, self._hotplug_after_id):
            if after_id is not None:
                try:
                    self.root.after_cancel(after_id)
                except Exception:
                    pass
        if self.mini_window is not None:
            self.mini_window.close()
            self.mini_window = None
        try:
            self.audio_engine.stop()
        finally:
            emergency_unmute_all()
        self.repo.save_settings(self.settings)
        if hasattr(self, "tray"):
            self.tray.stop()
        try:
            self.root.destroy()
        except Exception:
            pass


def run_desktop_app(start_minimized: bool = False) -> int:
    if not TK_AVAILABLE or tk is None:
        raise RuntimeError("Tkinter no está disponible para ejecutar la interfaz de escritorio.")
    root = tk.Tk()
    app = OpenSpeakerDesktopApp(root, start_minimized=start_minimized)
    try:
        root.mainloop()
    finally:
        try:
            app.audio_engine.stop()
        except Exception as exc:
            log_audio(f"Error deteniendo motor al cerrar mainloop: {exc}", "WARN")
        emergency_unmute_all()
    return 0
