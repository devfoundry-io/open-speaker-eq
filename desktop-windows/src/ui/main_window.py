"""
Ventana principal de OpenSpeaker EQ Desktop (Windows 11 Fluent Dark, Bento Grid 1920x1080).

Motor DSP autónomo en tiempo real (WASAPI Loopback + pycaw + Biquad IIR nativo):
  - Barra superior redondeada fija con insignia de estado DSP en vivo, comparador rápido,
    botón Pantalla Completa (F11) y Bypass A/B.
  - Columna izquierda (33 %): Selección de bocina + ficha técnica, Presets rápidos 3x2
    y Salida WASAPI / Modo de Captura / Medidor de Actividad en Vivo.
  - Columna derecha (67 %): Monitor acústico vectorial, Ecualizador de 10 bandas ISO
    con faders ModernSlider y bloques de Protección y Efectos Acústicos.
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any

from audio.device_manager import (
    AudioDeviceInfo,
    com_thread_scope,
    compute_device_signature,
    is_autostart_enabled,
    list_input_devices,
    list_output_devices,
    log_audio,
    set_autostart_with_windows,
)
from audio.dsp_engine import NativeDspEngine, get_audio_engine_log_path
from audio.session_isolator import emergency_unmute_all
from core.eq_calculator import (
    ISO_BANDS_HZ,
    PRESET_ORDER,
    USE_PRESETS,
    calculate_dsp_profile,
    compare_dsp_profiles,
    format_db,
    parse_autoeq_and_project,
    round_to_half_db,
)
from core.speaker_repository import SpeakerRepository, resolve_resource_path
from ui.curve_canvas import FrequencyCurveCanvas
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
)

CATEGORY_LABELS = {
    "compact_portable": "Compacta / Escritorio",
    "tower_subwoofer": "Torre Multimedia",
    "party_trolley": "Cabina de Fiesta",
    "soundbar": "Barra de Sonido",
    "bookshelf": "Monitor / Estantería",
}

DRIVER_LABELS = {
    "full_range": "Rango completo",
    "2_way_woofer_tweeter": "2 vías (Woofer + Tweeter)",
}


def _format_freq_compact(hz: int) -> str:
    return f"{hz // 1000}k" if hz >= 1000 else str(hz)


class OpenSpeakerDesktopApp:
    """Consola Fluent Dark autónoma para OpenSpeaker EQ en Windows 10/11."""

    def __init__(self, root: tk.Tk, start_minimized: bool = False) -> None:
        self.root = root
        self.root.title("OpenSpeaker EQ")
        self.root.minsize(1180, 720)

        apply_dark_theme(self.root)
        self._apply_window_icon()
        self._configure_initial_window_geometry(start_minimized=start_minimized)
        apply_windows11_dwm_attributes(self.root)

        self.repo = SpeakerRepository()
        self.settings: dict[str, Any] = self.repo.load_settings()
        self.filtered_speakers: list[dict[str, Any]] = []
        self.active_speaker: dict[str, Any] = self.repo.find_speaker_by_id(
            self.settings.get("speaker_id", ""),
            self.settings.get("custom_speakers"),
        )
        self.current_dsp: dict[str, Any] | None = None

        self._output_devices: list[AudioDeviceInfo] = []
        self._input_devices: list[AudioDeviceInfo] = []
        self._last_device_sig: tuple[tuple[str, bool], ...] = ()
        self._device_scan_inflight = False

        self.audio_engine = NativeDspEngine(block_frames=1024)

        self._save_after_id: str | None = None
        self._telemetry_after_id: str | None = None
        self._hotplug_after_id: str | None = None
        self._updating_ui = False
        self._is_fullscreen = False
        self._closing = False

        # Variables Tkinter
        self.search_var = tk.StringVar()
        self.compare_var = tk.StringVar(value="Sin comparación")
        self.profile_name_var = tk.StringVar()
        self.output_device_var = tk.StringVar(value="Predeterminado de Windows")
        self.input_device_var = tk.StringVar(value="Automático (Loopback predeterminado)")

        self.band_sliders: list[ModernSlider] = []
        self.band_db_labels: list[tk.Label] = []
        self.preset_buttons: dict[str, RoundedButton] = {}

        self._build_layout()
        self._bind_shortcuts()

        self._populate_speaker_list()
        self._populate_compare_combo()
        self._populate_saved_profiles()
        self._refresh_audio_devices(restart_engine=False)
        self._recalculate_dsp(sync_immediately=True)

        self.audio_engine.configure_routing(
            audio_mode="smart_global",
            output_device_name=str(self.settings.get("output_device_name", "")),
            input_device_name=str(self.settings.get("input_device_name", "")),
            restart_if_running=False,
        )
        self.audio_engine.start()

        self.tray = TrayController(
            on_open_window=lambda: self.root.after(0, self.show_window),
            on_toggle_bypass=lambda: self.root.after(0, self.toggle_bypass),
            on_select_preset=lambda pid: self.root.after(0, lambda: self.select_preset(pid)),
            on_exit_app=lambda: self.root.after(0, self.quit_completely),
            get_state=lambda: (
                bool(self.settings.get("bypassed", False)),
                str(self.settings.get("preset_id", "flat_target")),
                str(self.active_speaker.get("model_name", "OpenSpeaker EQ")),
            ),
        )
        self.tray.start()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close_requested)
        if start_minimized and self.tray.is_supported:
            self.root.withdraw()

        self._telemetry_after_id = self.root.after(120, self._poll_audio_status)
        self._hotplug_after_id = self.root.after(2500, self._poll_device_hotplug)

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
            except Exception:
                pass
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
            except Exception:
                pass
        png_path = resolve_resource_path("web-pwa/icons/icon-192.png")
        if png_path and png_path.is_file():
            try:
                img = tk.PhotoImage(file=str(png_path))
                self.root.iconphoto(True, img)
                self._icon_ref = img
            except Exception:
                pass

    def _bind_shortcuts(self) -> None:
        self.root.bind("<F11>", lambda _e: self.toggle_fullscreen())
        self.root.bind("<Escape>", lambda _e: self.exit_fullscreen())

    # ------------------------------------------------------------------
    # Construcción Bento Grid 1920x1080
    # ------------------------------------------------------------------
    def _build_layout(self) -> None:
        self.main_shell = tk.Frame(self.root, bg=COLORS["bg_app"])
        self.main_shell.pack(fill=tk.BOTH, expand=True, padx=14, pady=12)

        self._build_header(self.main_shell)

        bento = tk.Frame(self.main_shell, bg=COLORS["bg_app"])
        bento.pack(fill=tk.BOTH, expand=True, pady=(10, 0))
        bento.columnconfigure(0, weight=33, uniform="bento_cols")
        bento.columnconfigure(1, weight=67, uniform="bento_cols")
        bento.rowconfigure(0, weight=1)

        left_col = tk.Frame(bento, bg=COLORS["bg_app"])
        left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        left_col.columnconfigure(0, weight=1)
        left_col.rowconfigure(0, weight=1)

        right_col = tk.Frame(bento, bg=COLORS["bg_app"])
        right_col.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        right_col.columnconfigure(0, weight=1)
        right_col.rowconfigure(0, weight=42)
        right_col.rowconfigure(1, weight=40)

        self._build_speaker_card(left_col)
        self._build_presets_card(left_col)
        self._build_system_card(left_col)

        self._build_monitor_card(right_col)
        self._build_eq_card(right_col)
        self._build_effects_card(right_col)

    def _build_header(self, parent: tk.Misc) -> None:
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
        header_card.pack(fill=tk.X)
        bar = header_card.body

        # Izquierda: Identidad
        left = tk.Frame(bar, bg=COLORS["bg_surface"])
        left.pack(side=tk.LEFT, fill=tk.Y)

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
        logo_pill.pack(side=tk.LEFT, padx=(0, 12), pady=5)

        title_stack = tk.Frame(left, bg=COLORS["bg_surface"])
        title_stack.pack(side=tk.LEFT, pady=2)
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
            text="Motor DSP Autónomo WASAPI · Windows 10/11",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            anchor="w",
        ).pack(anchor="w")

        # Derecha: Bypass, Pantalla Completa, Comparador y Estado DSP en vivo
        right = tk.Frame(bar, bg=COLORS["bg_surface"])
        right.pack(side=tk.RIGHT, fill=tk.Y)

        self.bypass_btn = RoundedButton(
            right,
            text="EQ ACTIVO",
            command=self.toggle_bypass,
            radius=10,
            height=38,
            width=142,
            font=FONTS["mono_bold"],
            bg_normal=COLORS["accent_cyan"],
            bg_hover=COLORS["accent_cyan_hover"],
            bg_active=COLORS["accent_cyan"],
            fg_normal=COLORS["bg_app"],
            fg_active=COLORS["bg_app"],
            border_color=COLORS["accent_cyan"],
            parent_bg=COLORS["bg_surface"],
        )
        self.bypass_btn.pack(side=tk.RIGHT, padx=(10, 0), pady=4)

        self.fullscreen_btn = RoundedButton(
            right,
            text="Pantalla Completa (F11)",
            command=self.toggle_fullscreen,
            radius=10,
            height=36,
            width=182,
            font=FONTS["body_bold"],
            bg_normal=COLORS["bg_control"],
            bg_hover=COLORS["bg_control_hover"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_surface"],
        )
        self.fullscreen_btn.pack(side=tk.RIGHT, padx=(10, 0), pady=5)

        cmp_wrap = tk.Frame(right, bg=COLORS["bg_surface"])
        cmp_wrap.pack(side=tk.RIGHT, padx=(12, 0), pady=6)
        tk.Label(
            cmp_wrap,
            text="Comparar:",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(side=tk.LEFT, padx=(0, 6))

        cmp_shell = RoundedCard(
            cmp_wrap,
            radius=10,
            fill=COLORS["bg_input"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_surface"],
            padding=(4, 2),
            auto_height=False,
            height=34,
        )
        cmp_shell.configure(width=220)
        cmp_shell.pack(side=tk.LEFT)
        self.compare_combo = ttk.Combobox(
            cmp_shell.body,
            textvariable=self.compare_var,
            state="readonly",
            style="Dark.TCombobox",
            width=25,
        )
        self.compare_combo.pack(fill=tk.BOTH, expand=True)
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
            min_width=255,
            parent_bg=COLORS["bg_surface"],
        )
        self.dsp_status_pill.pack(side=tk.RIGHT, padx=(0, 4), pady=8)

    # ------------------------------------------------------------------
    # Columna Izquierda (33 %)
    # ------------------------------------------------------------------
    def _build_speaker_card(self, parent: tk.Misc) -> None:
        card = RoundedCard(
            parent,
            radius=16,
            fill=COLORS["bg_card"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_app"],
            padding=(14, 12),
            auto_height=False,
            height=290,
        )
        card.grid(row=0, column=0, sticky="nsew", pady=(0, 10))
        body = card.body

        hdr = tk.Frame(body, bg=COLORS["bg_card"])
        hdr.pack(fill=tk.X, pady=(0, 8))
        tk.Label(
            hdr,
            text="Selección de Bocina",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
        ).pack(side=tk.LEFT)

        self.conf_badge = RoundedPillBadge(
            hdr,
            text="ESTIMADO",
            bg_pill=COLORS["accent_amber_bg"],
            fg_pill=COLORS["accent_amber_text"],
            border_color="#4B3410",
            dot_color=COLORS["accent_amber"],
            radius=11,
            height=24,
            min_width=92,
            parent_bg=COLORS["bg_card"],
        )
        self.conf_badge.pack(side=tk.RIGHT)

        search_row = tk.Frame(body, bg=COLORS["bg_card"])
        search_row.pack(fill=tk.X, pady=(0, 8))
        self.search_box = RoundedEntryBox(
            search_row,
            textvariable=self.search_var,
            radius=10,
            height=32,
            bg_input=COLORS["bg_input"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_card"],
        )
        self.search_box.pack(fill=tk.X)
        self.search_var.trace_add("write", lambda *_: self._populate_speaker_list())

        list_card = RoundedCard(
            body,
            radius=12,
            fill=COLORS["bg_input"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_card"],
            padding=(6, 5),
            auto_height=False,
            height=112,
        )
        list_card.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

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
            orient=tk.VERTICAL,
            command=self.speaker_listbox.yview,
            style="Dark.Vertical.TScrollbar",
        )
        self.speaker_listbox.configure(yscrollcommand=sb.set)
        self.speaker_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(2, 4))
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.speaker_listbox.bind("<<ListboxSelect>>", self._on_speaker_selected)

        info_box = RoundedCard(
            body,
            radius=12,
            fill=COLORS["bg_control"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_card"],
            padding=(12, 8),
            auto_height=True,
        )
        info_box.pack(fill=tk.X)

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
        self.info_name_lbl.pack(fill=tk.X)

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
        self.info_specs_lbl.pack(fill=tk.X, pady=(2, 1))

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
        self.info_pmpo_lbl.pack(fill=tk.X)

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
        self.info_notes_lbl.pack(fill=tk.X, pady=(2, 0))

        def _sync_info_wrap(event: tk.Event) -> None:
            wrap = max(240, int(event.width) - 6)
            for lbl in (
                self.info_name_lbl,
                self.info_specs_lbl,
                self.info_pmpo_lbl,
                self.info_notes_lbl,
            ):
                lbl.configure(wraplength=wrap)

        info_box.body.bind("<Configure>", _sync_info_wrap)

    def _build_presets_card(self, parent: tk.Misc) -> None:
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
        hdr.pack(fill=tk.X, pady=(0, 6))
        tk.Label(
            hdr,
            text="Presets Rápidos",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
        ).pack(side=tk.LEFT)
        tk.Label(
            hdr,
            text="Suma segura sobre curva física",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(side=tk.RIGHT)

        grid = tk.Frame(body, bg=COLORS["bg_card"])
        grid.pack(fill=tk.X)
        for col in range(3):
            grid.columnconfigure(col, weight=1, uniform="preset_cols")

        for idx, pid in enumerate(PRESET_ORDER):
            info = USE_PRESETS[pid]
            btn = RoundedButton(
                grid,
                text=info["label"],
                command=lambda p=pid: self.select_preset(p),
                radius=10,
                height=32,
                width=110,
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
            self.preset_buttons[pid] = btn

    def _build_system_card(self, parent: tk.Misc) -> None:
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

        hdr = tk.Frame(body, bg=COLORS["bg_card"])
        hdr.pack(fill=tk.X, pady=(0, 6))
        tk.Label(
            hdr,
            text="Enrutamiento WASAPI y Motor Autónomo",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
        ).pack(side=tk.LEFT)

        RoundedButton(
            hdr,
            text="Refrescar",
            command=lambda: self._refresh_audio_devices(restart_engine=True),
            radius=8,
            height=24,
            width=82,
            font=FONTS["small"],
            parent_bg=COLORS["bg_card"],
        ).pack(side=tk.RIGHT)

        # 1. Selector SIEMPRE visible de Origen de Audio (Loopback WASAPI / Entrada)
        tk.Label(
            body,
            text="1. Origen de Audio (Dispositivo Loopback WASAPI / Entrada):",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            anchor="w",
        ).pack(fill=tk.X)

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
        in_shell.pack(fill=tk.X, pady=(2, 6))
        self.input_combo = ttk.Combobox(
            in_shell.body,
            textvariable=self.input_device_var,
            state="readonly",
            style="Dark.TCombobox",
        )
        self.input_combo.pack(fill=tk.BOTH, expand=True)
        self.input_combo.bind("<<ComboboxSelected>>", self._on_input_device_selected)

        # 2. Selector SIEMPRE visible de Bocina Física de Salida (WASAPI)
        tk.Label(
            body,
            text="2. Bocina Física de Salida (WASAPI):",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            anchor="w",
        ).pack(fill=tk.X)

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
        out_shell.pack(fill=tk.X, pady=(2, 6))
        self.output_combo = ttk.Combobox(
            out_shell.body,
            textvariable=self.output_device_var,
            state="readonly",
            style="Dark.TCombobox",
        )
        self.output_combo.pack(fill=tk.BOTH, expand=True)
        self.output_combo.bind("<<ComboboxSelected>>", self._on_output_device_selected)

        # Medidor de nivel / actividad DSP en vivo + línea de telemetría compacta
        self.meter_hdr = tk.Frame(body, bg=COLORS["bg_card"])
        self.meter_hdr.pack(fill=tk.X)
        tk.Label(
            self.meter_hdr,
            text="Actividad DSP en vivo:",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(side=tk.LEFT)
        self.audio_detail_lbl = tk.Label(
            self.meter_hdr,
            text="48 kHz · Biquad IIR",
            bg=COLORS["bg_card"],
            fg=COLORS["accent_cyan"],
            font=FONTS["mono_small"],
        )
        self.audio_detail_lbl.pack(side=tk.RIGHT)

        self.level_meter = RoundedLevelMeter(body, height=20, parent_bg=COLORS["bg_card"])
        self.level_meter.pack(fill=tk.X, pady=(3, 3))

        self.telemetry_line_lbl = tk.Label(
            body,
            text="In: 48000Hz/2ch | Out: 48000Hz/2ch | Tramas: 0 | Nivel: -60.0 dBFS",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["mono_small"],
            anchor="w",
        )
        self.telemetry_line_lbl.pack(fill=tk.X, pady=(0, 6))

        # Botón directo de prueba de bocina (Ruido Rosa 3 s) + acciones de respaldo y AutoEQ
        self.test_speaker_btn = RoundedButton(
            body,
            text="Probar Bocina (Ruido Rosa)",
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
        self.test_speaker_btn.pack(fill=tk.X, pady=(0, 5))

        btn_grid = tk.Frame(body, bg=COLORS["bg_card"])
        btn_grid.pack(fill=tk.X)
        btn_grid.columnconfigure(0, weight=1, uniform="sys_btns")
        btn_grid.columnconfigure(1, weight=1, uniform="sys_btns")

        RoundedButton(
            btn_grid,
            text="Reiniciar Motor DSP",
            command=self._restart_audio_engine,
            radius=9,
            height=28,
            font=FONTS["small"],
            bg_normal=COLORS["bg_control"],
            bg_hover=COLORS["bg_control_hover"],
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

        prefs = tk.Frame(body, bg=COLORS["bg_card"])
        prefs.pack(fill=tk.X, pady=(7, 0))

        self.autostart_toggle = RoundedToggle(
            prefs,
            value=is_autostart_enabled(),
            on_color=COLORS["accent_cyan"],
            command=self._on_autostart_toggled,
            parent_bg=COLORS["bg_card"],
        )
        self.autostart_toggle.pack(side=tk.LEFT)
        tk.Label(
            prefs,
            text="Inicio automático",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(side=tk.LEFT, padx=(6, 12))

        self.tray_toggle = RoundedToggle(
            prefs,
            value=bool(self.settings.get("minimize_to_tray", True)),
            on_color=COLORS["accent_cyan"],
            command=self._on_minimize_tray_toggled,
            parent_bg=COLORS["bg_card"],
        )
        self.tray_toggle.pack(side=tk.LEFT)
        tk.Label(
            prefs,
            text="Bandeja al cerrar",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(side=tk.LEFT, padx=(6, 0))

        self.diag_btn = RoundedButton(
            prefs,
            text="Ver diagnóstico",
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
        self.diag_btn.pack(side=tk.RIGHT, padx=(4, 0))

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
        self.diag_feedback_lbl.pack(fill=tk.X, pady=(4, 0))

        def _sync_sys_wrap(event: tk.Event) -> None:
            self.diag_feedback_lbl.configure(wraplength=max(240, int(event.width) - 8))

        body.bind("<Configure>", _sync_sys_wrap)

    # ------------------------------------------------------------------
    # Columna Derecha (67 %)
    # ------------------------------------------------------------------
    def _build_monitor_card(self, parent: tk.Misc) -> None:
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
        hdr.pack(fill=tk.X, pady=(0, 8))

        tk.Label(
            hdr,
            text="Monitor Acústico en Tiempo Real",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
        ).pack(side=tk.LEFT)

        metrics = tk.Frame(hdr, bg=COLORS["bg_card"])
        metrics.pack(side=tk.RIGHT)

        self.metric_peak_badge = RoundedPillBadge(
            metrics,
            text="Pico Máx: +0.0 dB",
            bg_pill=COLORS["accent_cyan_bg"],
            fg_pill=COLORS["accent_cyan"],
            border_color="#1A4463",
            radius=11,
            height=26,
            min_width=136,
            parent_bg=COLORS["bg_card"],
        )
        self.metric_peak_badge.pack(side=tk.RIGHT, padx=(6, 0))

        self.metric_hpf_badge = RoundedPillBadge(
            metrics,
            text="Corte HPF: 100 Hz",
            bg_pill=COLORS["accent_rose_bg"],
            fg_pill=COLORS["accent_rose_text"],
            border_color="#531C34",
            radius=11,
            height=26,
            min_width=138,
            parent_bg=COLORS["bg_card"],
        )
        self.metric_hpf_badge.pack(side=tk.RIGHT, padx=(6, 0))

        self.metric_pregain_badge = RoundedPillBadge(
            metrics,
            text="Pre-Ganancia: -3.0 dB",
            bg_pill=COLORS["accent_green_bg"],
            fg_pill=COLORS["accent_green_text"],
            border_color="#14492E",
            radius=11,
            height=26,
            min_width=158,
            parent_bg=COLORS["bg_card"],
        )
        self.metric_pregain_badge.pack(side=tk.RIGHT)

        self.compare_banner_lbl = tk.Label(
            body,
            text="",
            bg=COLORS["bg_card"],
            fg=COLORS["accent_amber_text"],
            font=FONTS["small"],
            anchor="w",
        )

        self.curve_canvas = FrequencyCurveCanvas(body, height=210, parent_bg=COLORS["bg_card"])
        self.curve_canvas.pack(fill=tk.BOTH, expand=True)

    def _build_eq_card(self, parent: tk.Misc) -> None:
        card = RoundedCard(
            parent,
            radius=16,
            fill=COLORS["bg_card"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_app"],
            padding=(14, 12),
            auto_height=False,
            height=250,
        )
        card.grid(row=1, column=0, sticky="nsew", pady=(0, 10))
        body = card.body

        hdr = tk.Frame(body, bg=COLORS["bg_card"])
        hdr.pack(fill=tk.X, pady=(0, 8))

        tk.Label(
            hdr,
            text="Ecualizador Paramétrico de 10 Bandas",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
        ).pack(side=tk.LEFT)

        tk.Label(
            hdr,
            text="Rueda: ±0.5 dB · Doble clic: 0.0 dB",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(side=tk.LEFT, padx=(12, 0))

        actions = tk.Frame(hdr, bg=COLORS["bg_card"])
        actions.pack(side=tk.RIGHT)

        RoundedButton(
            actions,
            text="Restablecer plano",
            command=self._reset_eq_and_effects,
            radius=9,
            height=28,
            width=130,
            font=FONTS["small"],
            bg_normal=COLORS["bg_control"],
            bg_hover=COLORS["bg_control_hover"],
            parent_bg=COLORS["bg_card"],
        ).pack(side=tk.RIGHT)

        self.saved_profiles_combo = ttk.Combobox(
            actions,
            state="readonly",
            style="Dark.TCombobox",
            width=15,
        )
        self.saved_profiles_combo.pack(side=tk.RIGHT, padx=(6, 8))

        RoundedButton(
            actions,
            text="Cargar",
            command=self._load_selected_profile,
            radius=8,
            height=28,
            width=64,
            font=FONTS["small"],
            parent_bg=COLORS["bg_card"],
        ).pack(side=tk.RIGHT, padx=(4, 0))

        RoundedButton(
            actions,
            text="Guardar",
            command=self._save_custom_profile,
            radius=8,
            height=28,
            width=70,
            font=FONTS["small"],
            parent_bg=COLORS["bg_card"],
        ).pack(side=tk.RIGHT, padx=(6, 0))

        self.profile_name_box = RoundedEntryBox(
            actions,
            textvariable=self.profile_name_var,
            radius=8,
            height=28,
            width=124,
            bg_input=COLORS["bg_input"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_card"],
        )
        self.profile_name_box.pack(side=tk.RIGHT)

        grid = tk.Frame(body, bg=COLORS["bg_card"])
        grid.pack(fill=tk.BOTH, expand=True)
        grid.rowconfigure(0, weight=1)

        for idx, hz in enumerate(ISO_BANDS_HZ):
            grid.columnconfigure(idx, weight=1, uniform="eq_bands")
            col = tk.Frame(grid, bg=COLORS["bg_card"])
            col.grid(row=0, column=idx, sticky="nsew", padx=3)

            db_lbl = tk.Label(
                col,
                text="+0.0 dB",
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
                height=165,
                command=lambda val, i=idx: self._on_band_slider_moved(i, val),
                on_double_click=lambda i=idx: self._reset_single_band(i),
                parent_bg=COLORS["bg_card"],
            )
            slider.pack(fill=tk.Y, expand=True)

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

    def _build_effects_card(self, parent: tk.Misc) -> None:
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
        cols.pack(fill=tk.X)
        for c_idx in range(3):
            cols.columnconfigure(c_idx, weight=1, uniform="fx_blocks")

        # Bloque 1: Refuerzo de Bajos Seguro (%)
        b1_card = RoundedCard(
            cols,
            radius=12,
            fill=COLORS["bg_control"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_card"],
            padding=(12, 10),
            auto_height=True,
        )
        b1_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        b1_hdr = tk.Frame(b1_card.body, bg=COLORS["bg_control"])
        b1_hdr.pack(fill=tk.X)
        tk.Label(
            b1_hdr,
            text="Refuerzo de Bajos Seguro",
            bg=COLORS["bg_control"],
            fg=COLORS["text_primary"],
            font=FONTS["body_bold"],
        ).pack(side=tk.LEFT)
        self.bass_val_lbl = tk.Label(
            b1_hdr,
            text="0%",
            bg=COLORS["bg_control"],
            fg=COLORS["accent_cyan"],
            font=FONTS["mono_val"],
        )
        self.bass_val_lbl.pack(side=tk.RIGHT)

        self.bass_slider = ModernSlider(
            b1_card.body,
            orient="horizontal",
            min_val=0.0,
            max_val=100.0,
            step=5.0,
            wheel_step=5.0,
            value=float(self.settings.get("bass_boost_pct", 0)),
            bipolar=False,
            height=28,
            command=self._on_bass_boost_changed,
            on_double_click=lambda: self.bass_slider.set(0.0, trigger=True),
            parent_bg=COLORS["bg_control"],
        )
        self.bass_slider.pack(fill=tk.X, pady=(4, 2))
        self.bass_sub_lbl = tk.Label(
            b1_card.body,
            text="",
            bg=COLORS["bg_control"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            anchor="w",
        )
        self.bass_sub_lbl.pack(fill=tk.X)

        # Bloque 2: Claridad Vocal (%)
        b2_card = RoundedCard(
            cols,
            radius=12,
            fill=COLORS["bg_control"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_card"],
            padding=(12, 10),
            auto_height=True,
        )
        b2_card.grid(row=0, column=1, sticky="nsew", padx=3)
        b2_hdr = tk.Frame(b2_card.body, bg=COLORS["bg_control"])
        b2_hdr.pack(fill=tk.X)
        tk.Label(
            b2_hdr,
            text="Claridad Vocal",
            bg=COLORS["bg_control"],
            fg=COLORS["text_primary"],
            font=FONTS["body_bold"],
        ).pack(side=tk.LEFT)
        self.vocal_val_lbl = tk.Label(
            b2_hdr,
            text="0%",
            bg=COLORS["bg_control"],
            fg=COLORS["accent_cyan"],
            font=FONTS["mono_val"],
        )
        self.vocal_val_lbl.pack(side=tk.RIGHT)

        self.vocal_slider = ModernSlider(
            b2_card.body,
            orient="horizontal",
            min_val=0.0,
            max_val=100.0,
            step=5.0,
            wheel_step=5.0,
            value=float(self.settings.get("vocal_clarity_pct", 0)),
            bipolar=False,
            height=28,
            command=self._on_vocal_clarity_changed,
            on_double_click=lambda: self.vocal_slider.set(0.0, trigger=True),
            parent_bg=COLORS["bg_control"],
        )
        self.vocal_slider.pack(fill=tk.X, pady=(4, 2))
        self.vocal_sub_lbl = tk.Label(
            b2_card.body,
            text="",
            bg=COLORS["bg_control"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            anchor="w",
        )
        self.vocal_sub_lbl.pack(fill=tk.X)

        # Bloque 3: Interruptores HPF + Limitador Anti-Clipping
        b3_card = RoundedCard(
            cols,
            radius=12,
            fill=COLORS["bg_control"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_card"],
            padding=(12, 10),
            auto_height=True,
        )
        b3_card.grid(row=0, column=2, sticky="nsew", padx=(6, 0))

        row_hpf = tk.Frame(b3_card.body, bg=COLORS["bg_control"])
        row_hpf.pack(fill=tk.X, pady=(2, 8))
        hpf_txt = tk.Frame(row_hpf, bg=COLORS["bg_control"])
        hpf_txt.pack(side=tk.LEFT, fill=tk.X, expand=True)
        tk.Label(
            hpf_txt,
            text="Filtro Paso Alto (HPF 24 dB/oct)",
            bg=COLORS["bg_control"],
            fg=COLORS["text_primary"],
            font=FONTS["body_bold"],
            anchor="w",
        ).pack(anchor="w")
        self.hpf_sub_lbl = tk.Label(
            hpf_txt,
            text="Corte protector en 100 Hz",
            bg=COLORS["bg_control"],
            fg=COLORS["accent_rose_text"],
            font=FONTS["mono_small"],
            anchor="w",
        )
        self.hpf_sub_lbl.pack(anchor="w")
        self.hpf_toggle = RoundedToggle(
            row_hpf,
            value=bool(self.settings.get("hpf_enabled", True)),
            on_color=COLORS["accent_cyan"],
            command=self._on_hpf_toggled,
            parent_bg=COLORS["bg_control"],
        )
        self.hpf_toggle.pack(side=tk.RIGHT, padx=(8, 0))

        row_lim = tk.Frame(b3_card.body, bg=COLORS["bg_control"])
        row_lim.pack(fill=tk.X)
        lim_txt = tk.Frame(row_lim, bg=COLORS["bg_control"])
        lim_txt.pack(side=tk.LEFT, fill=tk.X, expand=True)
        tk.Label(
            lim_txt,
            text="Limitador Anti-Clipping",
            bg=COLORS["bg_control"],
            fg=COLORS["text_primary"],
            font=FONTS["body_bold"],
            anchor="w",
        ).pack(anchor="w")
        self.lim_sub_lbl = tk.Label(
            lim_txt,
            text="Techo protector -3.0 dBFS",
            bg=COLORS["bg_control"],
            fg=COLORS["accent_green_text"],
            font=FONTS["mono_small"],
            anchor="w",
        )
        self.lim_sub_lbl.pack(anchor="w")
        self.limiter_toggle = RoundedToggle(
            row_lim,
            value=bool(self.settings.get("limiter_enabled", True)),
            on_color=COLORS["accent_green"],
            command=self._on_limiter_toggled,
            parent_bg=COLORS["bg_control"],
        )
        self.limiter_toggle.pack(side=tk.RIGHT, padx=(8, 0))

    # ------------------------------------------------------------------
    # Audio Nativo WASAPI, Enrutamiento Explícito, Prueba y Telemetría
    # ------------------------------------------------------------------
    def _refresh_audio_devices(self, restart_engine: bool = True) -> None:
        try:
            self._output_devices = list_output_devices()
            self._input_devices = list_input_devices(include_loopbacks=True)
            self._last_device_sig = compute_device_signature()
        except Exception as exc:
            log_audio(f"Error enumerando dispositivos WASAPI en interfaz: {exc}", "ERROR", exc_info=True)
            self.diag_feedback_lbl.configure(text=f"Error listando audio: {exc}")
            return

        if self._output_devices:
            out_labels = [d.label for d in self._output_devices]
            self.output_combo.configure(values=out_labels)
            saved_out = str(self.settings.get("output_device_name", "")).strip().lower()
            selected_dev = None
            if saved_out:
                selected_dev = next((d for d in self._output_devices if d.name.lower() == saved_out), None)
            if selected_dev is None:
                selected_dev = next((d for d in self._output_devices if d.is_default_output), self._output_devices[0])
            self.output_device_var.set(selected_dev.label)
            self.settings["output_device_name"] = selected_dev.name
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

        if restart_engine:
            self.audio_engine.configure_routing(
                audio_mode="smart_global",
                output_device_name=str(self.settings.get("output_device_name", "")),
                input_device_name=str(self.settings.get("input_device_name", "")),
                restart_if_running=True,
            )

    def _on_output_device_selected(self, _event: tk.Event) -> None:
        chosen_label = self.output_device_var.get()
        dev = next((d for d in self._output_devices if d.label == chosen_label), None)
        if not dev:
            return
        self.settings["output_device_name"] = dev.name
        self.audio_engine.configure_routing(
            audio_mode="smart_global",
            output_device_name=dev.name,
            input_device_name=str(self.settings.get("input_device_name", "")),
            restart_if_running=True,
        )
        self._schedule_settings_save()

    def _on_input_device_selected(self, _event: tk.Event) -> None:
        chosen_label = self.input_device_var.get()
        if chosen_label.startswith("Automático"):
            self.settings["input_device_name"] = ""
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

        self.audio_engine.configure_routing(
            audio_mode="smart_global",
            output_device_name=str(self.settings.get("output_device_name", "")),
            input_device_name=str(self.settings.get("input_device_name", "")),
            restart_if_running=True,
        )
        self._schedule_settings_save()

    def _restart_audio_engine(self) -> None:
        self._refresh_audio_devices(restart_engine=False)
        self.audio_engine.configure_routing(
            audio_mode="smart_global",
            output_device_name=str(self.settings.get("output_device_name", "")),
            input_device_name=str(self.settings.get("input_device_name", "")),
            restart_if_running=False,
        )
        self.audio_engine.restart()

    def _run_speaker_pink_noise_test(self) -> None:
        """Envía 3 s de ruido rosa procesado con el EQ activo directamente a la bocina elegida."""
        if getattr(self.test_speaker_btn, "disabled", False):
            return
        self.test_speaker_btn.set_disabled(True)
        self.test_speaker_btn.set_text("Reproduciendo ruido rosa...")
        self.diag_feedback_lbl.configure(
            text="Reproduciendo prueba directa de Ruido Rosa (-16 dBFS) con la cadena DSP activa..."
        )

        def _on_done(ok: bool, msg: str) -> None:
            def _ui_restore() -> None:
                if self._closing:
                    return
                self.test_speaker_btn.set_disabled(False)
                self.test_speaker_btn.set_text("Probar Bocina (Ruido Rosa)")
                self.diag_feedback_lbl.configure(text=msg)

            try:
                self.root.after(0, _ui_restore)
            except tk.TclError as exc:
                log_audio(f"Error restaurando botón de prueba de bocina: {exc}", "WARN")

        started = self.audio_engine.play_pink_noise_test(duration_sec=3.0, on_finish=_on_done)
        if not started:
            self.test_speaker_btn.set_disabled(False)
            self.test_speaker_btn.set_text("Probar Bocina (Ruido Rosa)")

    def _poll_audio_status(self) -> None:
        if self._closing:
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

            sr_khz = out_sr / 1000.0
            sr_txt = f"{int(sr_khz)}" if sr_khz.is_integer() else f"{sr_khz:.1f}"

            self.level_meter.set_level(
                peak_linear=float(tel.get("peak_level") or 0.0),
                rms_db=rms_db,
                limiter_hit=bool(tel.get("limiter_engaged")),
                bypassed=bypassed,
            )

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
            elif state == "same_endpoint":
                self.dsp_status_pill.set_badge(
                    "SELECCIONA OTRA SALIDA O CABLE VIRTUAL",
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
            elif state == "active":
                self.dsp_status_pill.set_badge(
                    f"PROCESANDO AUDIO ({sr_txt} kHz)",
                    bg_pill=COLORS["accent_green_bg"],
                    fg_pill=COLORS["accent_green_text"],
                    border_color="#14492E",
                    dot_color="#22C55E",
                )
            elif state == "stopped":
                self.dsp_status_pill.set_badge(
                    "MOTOR DETENIDO",
                    bg_pill=COLORS["bg_control"],
                    fg_pill=COLORS["text_secondary"],
                    border_color=COLORS["border_subtle"],
                    dot_color=COLORS["text_muted"],
                )
            else:
                self.dsp_status_pill.set_badge(
                    "MOTOR LISTO — REPRODUCE AUDIO",
                    bg_pill=COLORS["accent_cyan_bg"],
                    fg_pill=COLORS["accent_cyan"],
                    border_color="#1A4463",
                    dot_color="#38BDF8",
                )

            in_fmt = str(tel.get("in_format") or "float32")
            out_fmt = str(tel.get("out_format") or "float32")
            self.audio_detail_lbl.configure(
                text=f"{sr_txt} kHz · {in_fmt}→{out_fmt}"
            )
            self.telemetry_line_lbl.configure(
                text=f"In: {in_sr}Hz/{in_ch}ch | Out: {out_sr}Hz/{out_ch}ch | Tramas: {frames_cap} | Nivel: {rms_db:.1f} dBFS"
            )
            if tel.get("is_testing_speaker"):
                self.diag_feedback_lbl.configure(
                    text="Reproduciendo prueba directa de Ruido Rosa (-16 dBFS) en la bocina física..."
                )
            else:
                self.diag_feedback_lbl.configure(text=str(tel.get("message") or ""))
        except Exception as exc:
            log_audio(f"Excepción en _poll_audio_status(): {exc}", "ERROR", exc_info=True)
            try:
                self.diag_feedback_lbl.configure(text=f"Error de telemetría UI: {exc}")
            except tk.TclError:
                pass
        finally:
            if not self._closing:
                self._telemetry_after_id = self.root.after(120, self._poll_audio_status)

    def _poll_device_hotplug(self) -> None:
        if self._closing:
            return
        if not self._device_scan_inflight:
            self._device_scan_inflight = True

            def _scan() -> None:
                with com_thread_scope():
                    try:
                        sig = compute_device_signature()
                        if sig != self._last_device_sig and not self._closing:
                            self.root.after(0, lambda: self._refresh_audio_devices(restart_engine=True))
                    except Exception as exc:
                        log_audio(f"Error detectando hot-plug de audio: {exc}", "WARN", exc_info=True)
                    finally:
                        self._device_scan_inflight = False

            threading.Thread(target=_scan, daemon=True).start()

        self._hotplug_after_id = self.root.after(2500, self._poll_device_hotplug)

    # ------------------------------------------------------------------
    # Modos de pantalla (Maximizado / F11 / Esc)
    # ------------------------------------------------------------------
    def toggle_fullscreen(self) -> None:
        self._is_fullscreen = not self._is_fullscreen
        try:
            self.root.attributes("-fullscreen", self._is_fullscreen)
        except Exception:
            self._is_fullscreen = False
        self.fullscreen_btn.set_text(
            "Salir Completa (Esc)" if self._is_fullscreen else "Pantalla Completa (F11)"
        )
        self.fullscreen_btn.set_selected(self._is_fullscreen)
        self.root.after(40, self._redraw_curve)

    def exit_fullscreen(self) -> None:
        if self._is_fullscreen:
            self._is_fullscreen = False
            try:
                self.root.attributes("-fullscreen", False)
            except Exception:
                pass
            self.fullscreen_btn.set_text("Pantalla Completa (F11)")
            self.fullscreen_btn.set_selected(False)
            self.root.after(40, self._redraw_curve)

    # ------------------------------------------------------------------
    # Poblado de listas y eventos de control
    # ------------------------------------------------------------------
    def _populate_speaker_list(self) -> None:
        query = self.search_var.get()
        self.filtered_speakers = self.repo.search_speakers(query, self.settings.get("custom_speakers"))
        self.speaker_listbox.delete(0, tk.END)
        if not self.filtered_speakers:
            self.speaker_listbox.insert(tk.END, "Sin coincidencias en el catálogo")
            return

        selected_idx = 0
        for idx, spk in enumerate(self.filtered_speakers):
            self.speaker_listbox.insert(tk.END, spk["model_name"])
            if spk["id"] == self.active_speaker.get("id"):
                selected_idx = idx
        self.speaker_listbox.selection_clear(0, tk.END)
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

    def _on_speaker_selected(self, _event: tk.Event) -> None:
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
        self.settings["speaker_id"] = chosen["id"]
        self.settings["user_offsets_db"] = [0.0] * 10
        self._recalculate_dsp()

    def _on_compare_changed(self, _event: tk.Event) -> None:
        chosen_name = self.compare_var.get()
        if chosen_name == "Sin comparación":
            self.settings["compare_speaker_id"] = ""
        else:
            all_spk = self.repo.get_all_speakers(self.settings.get("custom_speakers"))
            found = next((s for s in all_spk if s["model_name"] == chosen_name), None)
            self.settings["compare_speaker_id"] = found["id"] if found else ""
        self._recalculate_dsp(sync_immediately=False)

    def select_preset(self, preset_id: str) -> None:
        if preset_id not in USE_PRESETS:
            return
        self.settings["preset_id"] = preset_id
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
        self._updating_ui = True
        try:
            self.settings["preset_id"] = "flat_target"
            self.settings["user_offsets_db"] = [0.0] * 10
            self.settings["bass_boost_pct"] = 0
            self.settings["vocal_clarity_pct"] = 0
            self.settings["safe_loudness_pct"] = 0
            self.settings["bass_db"] = 0.0
            self.settings["treble_db"] = 0.0
            self.bass_slider.set(0.0)
            self.vocal_slider.set(0.0)
        finally:
            self._updating_ui = False
        self._recalculate_dsp()

    # ------------------------------------------------------------------
    # Cálculo DSP, actualización atómica en tiempo real y refresco visual
    # ------------------------------------------------------------------
    def _recalculate_dsp(self, sync_immediately: bool = False) -> None:
        dsp = calculate_dsp_profile(
            self.active_speaker,
            preset_id=str(self.settings.get("preset_id", "flat_target")),
            user_offsets_db=self.settings.get("user_offsets_db"),
            bass_boost_pct=float(self.settings.get("bass_boost_pct", 0)),
            vocal_clarity_pct=float(self.settings.get("vocal_clarity_pct", 0)),
            safe_loudness_pct=float(self.settings.get("safe_loudness_pct", 0)),
            bass_db=float(self.settings.get("bass_db", 0.0)),
            treble_db=float(self.settings.get("treble_db", 0.0)),
        )
        self.current_dsp = dsp

        self.audio_engine.update_dsp_settings(
            dsp=dsp,
            bypassed=bool(self.settings.get("bypassed", False)),
            hpf_enabled=bool(self.settings.get("hpf_enabled", True)),
            limiter_enabled=bool(self.settings.get("limiter_enabled", True)),
            bass_db=float(self.settings.get("bass_db", 0.0)),
            treble_db=float(self.settings.get("treble_db", 0.0)),
        )

        self._refresh_ui_from_dsp(dsp)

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
        cat_lbl = CATEGORY_LABELS.get(spk.get("category", ""), "Altavoz")
        drv_lbl = DRIVER_LABELS.get(specs.get("driver_type", ""), "Rango completo")
        mono_tag = " · MONO" if spk.get("channel_mode") == "mono" else " · Estéreo"
        self.info_specs_lbl.configure(
            text=(
                f"{int(specs.get('power_rms_watts', 6))} W RMS · "
                f"fMin {int(specs.get('freq_min_hz', 100))} Hz · HPF {dsp['hpf_hz']} Hz · "
                f"{cat_lbl}{mono_tag} · {drv_lbl}"
            )
        )
        pmpo = spk.get("claimed_pmpo_label")
        self.info_pmpo_lbl.configure(
            text=f"Etiqueta comercial: {pmpo}" if pmpo else "Cifras PMPO ignoradas en todo cálculo DSP."
        )
        self.info_notes_lbl.configure(text=spk.get("notes", ""))

        active_pid = str(self.settings.get("preset_id", "flat_target"))
        for pid, btn in self.preset_buttons.items():
            btn.set_selected(pid == active_pid)

        self.metric_pregain_badge.set_badge(f"Pre-Ganancia: {format_db(dsp['pre_gain_db'], signed=True)} dB")
        self.metric_hpf_badge.set_badge(
            f"Corte HPF: {dsp['hpf_hz']} Hz" if hpf_on else "Corte HPF: OFF"
        )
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
                self.compare_banner_lbl.pack(fill=tk.X, pady=(0, 6), before=self.curve_canvas)
        else:
            if self.compare_banner_lbl.winfo_manager():
                self.compare_banner_lbl.pack_forget()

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
        eff_bass_hz = max(int(fx["safe_bass_hz"]), 85, int(dsp["hpf_hz"]) if hpf_on else 0)
        self.bass_val_lbl.configure(text=f"{fx['bass_boost_pct']}%")
        self.bass_sub_lbl.configure(
            text=f"Centro dinámico {eff_bass_hz} Hz · +{fx['safe_bass_gain_db']:.1f} dB"
        )
        self.vocal_val_lbl.configure(text=f"{fx['vocal_clarity_pct']}%")
        self.vocal_sub_lbl.configure(
            text=f"2.5–4.5 kHz: +{fx['vocal_clarity_boost_db']:.1f} dB · 250 Hz: {fx['vocal_clarity_cut_db']:.1f} dB"
        )
        self.bass_slider.set_muted(bypassed)
        self.vocal_slider.set_muted(bypassed)

        self.hpf_sub_lbl.configure(
            text=f"Corte protector en {dsp['hpf_hz']} Hz" if hpf_on else "Desactivado (sin corte)"
        )
        lim_db = min(-0.5, float(dsp["limiter"]["threshold_db"]))
        self.lim_sub_lbl.configure(
            text=f"Pre-Gain {format_db(dsp['pre_gain_db'])} dB · Techo {lim_db:.1f} dBFS"
            if limiter_on
            else "Techo de seguridad -0.5 dBFS activo"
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
            except tk.TclError:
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
        profiles.insert(
            0,
            {
                "name": name,
                "speaker_id": self.active_speaker["id"],
                "preset_id": self.settings.get("preset_id", "flat_target"),
                "user_offsets_db": list(self.settings.get("user_offsets_db") or [0.0] * 10),
                "bass_boost_pct": int(self.settings.get("bass_boost_pct", 0)),
                "vocal_clarity_pct": int(self.settings.get("vocal_clarity_pct", 0)),
                "safe_loudness_pct": int(self.settings.get("safe_loudness_pct", 0)),
                "bass_db": float(self.settings.get("bass_db", 0.0)),
                "treble_db": float(self.settings.get("treble_db", 0.0)),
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
            self.settings["speaker_id"] = self.active_speaker["id"]
            self.settings["preset_id"] = prof.get("preset_id", "flat_target")
            self.settings["user_offsets_db"] = list(prof.get("user_offsets_db") or [0.0] * 10)
            self.settings["bass_boost_pct"] = int(prof.get("bass_boost_pct", 0))
            self.settings["vocal_clarity_pct"] = int(prof.get("vocal_clarity_pct", 0))
            self.settings["safe_loudness_pct"] = int(prof.get("safe_loudness_pct", 0))
            self.settings["bass_db"] = float(prof.get("bass_db", 0.0))
            self.settings["treble_db"] = float(prof.get("treble_db", 0.0))
            self.settings["hpf_enabled"] = bool(prof.get("hpf_enabled", True))
            self.settings["limiter_enabled"] = bool(prof.get("limiter_enabled", True))

            self.bass_slider.set(float(self.settings["bass_boost_pct"]))
            self.vocal_slider.set(float(self.settings["vocal_clarity_pct"]))
            self.hpf_toggle.set(self.settings["hpf_enabled"])
            self.limiter_toggle.set(self.settings["limiter_enabled"])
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
                self.bass_slider.set(float(self.settings.get("bass_boost_pct", 0)))
                self.vocal_slider.set(float(self.settings.get("vocal_clarity_pct", 0)))
                self.hpf_toggle.set(bool(self.settings.get("hpf_enabled", True)))
                self.limiter_toggle.set(bool(self.settings.get("limiter_enabled", True)))
                self.tray_toggle.set(bool(self.settings.get("minimize_to_tray", True)))
            finally:
                self._updating_ui = False

            self._populate_speaker_list()
            self._populate_compare_combo()
            self._populate_saved_profiles()
            self._refresh_audio_devices(restart_engine=True)
            self._recalculate_dsp(sync_immediately=True)
            self.diag_feedback_lbl.configure(text="Respaldo restaurado correctamente.")
        except Exception as exc:
            messagebox.showerror("Error al restaurar", str(exc), parent=self.root)

    # ------------------------------------------------------------------
    # Ciclo de ventana y bandeja (restauración garantizada de audio)
    # ------------------------------------------------------------------
    def _on_close_requested(self) -> None:
        if self.tray_toggle.get() and self.tray.is_supported:
            self.root.withdraw()
            self.repo.save_settings(self.settings)
        else:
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
        self.root.after(40, self._redraw_curve)

    def _show_diagnostics_dialog(self) -> None:
        """Abre un diálogo modal oscuro con telemetría en vivo y el registro de audio_engine.log."""
        dlg = tk.Toplevel(self.root)
        dlg.title("Diagnóstico de Audio WASAPI - OpenSpeaker EQ")
        dlg.configure(bg=COLORS["bg_app"])
        dlg.geometry("640x540")
        dlg.minsize(500, 400)
        dlg.transient(self.root)
        dlg.grab_set()

        apply_windows11_dwm_attributes(dlg, bg_color=COLORS["bg_app"])

        body = tk.Frame(dlg, bg=COLORS["bg_app"], padx=16, pady=16)
        body.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            body,
            text="Diagnóstico del Motor de Audio WASAPI",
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
        info_lines = [
            f"• Estado del motor: {str(tel.get('state', '')).upper()} — {tel.get('message', '')}",
            f"• Origen (Loopback/Entrada): {tel.get('capture_name') or 'Automático'} ({in_sr} Hz, {in_ch} ch, {in_fmt})",
            f"• Salida física (Bocina): {tel.get('output_name') or 'Predeterminado'} ({out_sr} Hz, {out_ch} ch, {out_fmt})",
            f"• Contadores en vivo: Capturadas={frames_cap} tramas · Reproducidas={frames_play} tramas · Nivel={rms_db:.1f} dBFS",
            f"• Mismo endpoint físico: {'Sí (selecciona otra salida o Cable Virtual)' if tel.get('same_endpoint') else 'No (ruta directa limpia)'}",
            f"• Último error: {tel.get('last_error') or 'Ninguno'}",
        ]

        info_box = tk.Frame(body, bg=COLORS["bg_card"], padx=12, pady=10)
        info_box.pack(fill=tk.X, pady=(0, 12))
        for line in info_lines:
            tk.Label(
                info_box,
                text=line,
                font=FONTS["small"],
                bg=COLORS["bg_card"],
                fg=COLORS["text_secondary"],
                anchor="w",
            ).pack(fill=tk.X, pady=1)

        tk.Label(
            body,
            text="Registro de eventos (audio_engine.log):",
            font=FONTS["body_bold"],
            bg=COLORS["bg_app"],
            fg=COLORS["text_secondary"],
        ).pack(anchor="w", pady=(0, 4))

        log_path = get_audio_engine_log_path()
        log_content = ""
        if log_path.exists():
            try:
                lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
                log_content = "\n".join(lines[-60:])
            except Exception as e:
                log_content = f"Error al leer log: {e}"
        else:
            log_content = "El archivo de registro aún no contiene eventos."

        text_frame = tk.Frame(body, bg="#0B1120")
        text_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 12))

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
        txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        sb = ttk.Scrollbar(text_frame, orient="vertical", command=txt.yview)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        txt.configure(yscrollcommand=sb.set)

        btn_bar = tk.Frame(body, bg=COLORS["bg_app"])
        btn_bar.pack(fill=tk.X)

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
            except Exception:
                pass

        def _open_folder() -> None:
            try:
                folder = log_path.parent
                if sys.platform == "win32":
                    os.startfile(folder)
            except Exception:
                pass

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
        copy_btn.pack(side=tk.LEFT, padx=(0, 8))

        if sys.platform == "win32":
            open_btn = RoundedButton(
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
            )
            open_btn.pack(side=tk.LEFT, padx=(0, 8))

        close_btn = RoundedButton(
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
        )
        close_btn.pack(side=tk.RIGHT)

    def quit_completely(self) -> None:
        self._closing = True
        for after_id in (self._save_after_id, self._telemetry_after_id, self._hotplug_after_id):
            if after_id is not None:
                try:
                    self.root.after_cancel(after_id)
                except tk.TclError:
                    pass
        try:
            self.audio_engine.stop()
        finally:
            emergency_unmute_all()
        self.repo.save_settings(self.settings)
        if hasattr(self, "tray"):
            self.tray.stop()
        try:
            self.root.destroy()
        except tk.TclError:
            pass


def run_desktop_app(start_minimized: bool = False) -> int:
    root = tk.Tk()
    app = OpenSpeakerDesktopApp(root, start_minimized=start_minimized)
    try:
        root.mainloop()
    finally:
        try:
            app.audio_engine.stop()
        except Exception:
            pass
        emergency_unmute_all()
    return 0
