"""
Ventana principal de OpenSpeaker EQ Desktop (Tkinter Dark OLED, HiDPI, 4 pestañas).
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any
import webbrowser

from bridge.apo_manager import (
    detect_equalizer_apo,
    generate_equalizer_apo_config,
    get_live_config_path,
    is_autostart_enabled,
    launch_apo_configurator,
    link_equalizer_apo,
    request_elevated_link,
    set_autostart_with_windows,
    write_live_config_atomic,
)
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
from core.speaker_repository import SpeakerRepository, get_app_data_dir, resolve_resource_path
from ui.curve_canvas import FrequencyCurveCanvas
from ui.theme import COLORS, FONTS, apply_dark_theme
from ui.tray_icon import TrayController

APO_DOWNLOAD_URL = "https://sourceforge.net/projects/equalizerapo/"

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


def _format_freq_short(hz: int) -> str:
    return f"{hz // 1000}k" if hz >= 1000 else str(hz)


class OpenSpeakerDesktopApp:
    """Aplicación principal de escritorio para Windows 10/11."""

    def __init__(self, root: tk.Tk, start_minimized: bool = False) -> None:
        self.root = root
        self.root.title("OpenSpeaker EQ")
        self.root.geometry("980x690")
        self.root.minsize(840, 580)
        apply_dark_theme(self.root)
        self._apply_window_icon()

        self.repo = SpeakerRepository()
        self.settings: dict[str, Any] = self.repo.load_settings()
        self.filtered_speakers: list[dict[str, Any]] = []
        self.active_speaker: dict[str, Any] = self.repo.find_speaker_by_id(
            self.settings.get("speaker_id", ""),
            self.settings.get("custom_speakers"),
        )
        self.current_dsp: dict[str, Any] | None = None
        self.apo_status: dict[str, Any] = detect_equalizer_apo()

        self._sync_after_id: str | None = None
        self._save_after_id: str | None = None
        self._updating_ui = False
        self._active_tab = "inicio"

        # Variables Tkinter vinculadas a UI
        self.search_var = tk.StringVar()
        self.compare_var = tk.StringVar(value="Sin comparación")
        self.profile_name_var = tk.StringVar()
        self.hpf_enabled_var = tk.BooleanVar(value=bool(self.settings.get("hpf_enabled", True)))
        self.limiter_enabled_var = tk.BooleanVar(value=bool(self.settings.get("limiter_enabled", True)))
        self.minimize_tray_var = tk.BooleanVar(value=bool(self.settings.get("minimize_to_tray", True)))
        self.autostart_var = tk.BooleanVar(value=is_autostart_enabled())

        self.bass_boost_var = tk.DoubleVar(value=float(self.settings.get("bass_boost_pct", 0)))
        self.vocal_clarity_var = tk.DoubleVar(value=float(self.settings.get("vocal_clarity_pct", 0)))
        self.safe_loudness_var = tk.DoubleVar(value=float(self.settings.get("safe_loudness_pct", 0)))
        self.bass_shelf_var = tk.DoubleVar(value=float(self.settings.get("bass_db", 0.0)))
        self.treble_shelf_var = tk.DoubleVar(value=float(self.settings.get("treble_db", 0.0)))

        self.band_scales: list[tk.Scale] = []
        self.band_db_labels: list[tk.Label] = []
        self.preset_buttons: dict[str, tk.Button] = {}
        self.tab_buttons: dict[str, tk.Button] = {}
        self.tab_frames: dict[str, tk.Frame] = {}

        self._build_layout()
        self._populate_speaker_list()
        self._populate_compare_combo()
        self._populate_saved_profiles()
        self._update_apo_status_ui()
        self._recalculate_dsp(write_immediately=True)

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

    # ------------------------------------------------------------------
    # Construcción de UI
    # ------------------------------------------------------------------
    def _build_layout(self) -> None:
        self._build_topbar()
        self._build_tab_bar()

        self.content_area = tk.Frame(self.root, bg=COLORS["bg_app"])
        self.content_area.pack(fill=tk.BOTH, expand=True, padx=14, pady=(6, 14))

        self.tab_frames["inicio"] = self._build_tab_inicio()
        self.tab_frames["ecualizador"] = self._build_tab_ecualizador()
        self.tab_frames["efectos"] = self._build_tab_efectos()
        self.tab_frames["sistema"] = self._build_tab_sistema()

        self.switch_tab("inicio")

    def _build_topbar(self) -> None:
        bar = tk.Frame(
            self.root,
            bg=COLORS["bg_surface"],
            height=58,
            highlightthickness=1,
            highlightbackground=COLORS["border_subtle"],
        )
        bar.pack(fill=tk.X, side=tk.TOP)
        bar.pack_propagate(False)

        left = tk.Frame(bar, bg=COLORS["bg_surface"])
        left.pack(side=tk.LEFT, padx=14, pady=8)

        badge = tk.Label(
            left,
            text="EQ",
            bg=COLORS["accent_cyan"],
            fg=COLORS["bg_app"],
            font=("Consolas", 10, "bold"),
            padx=7,
            pady=3,
        )
        badge.pack(side=tk.LEFT, padx=(0, 9))

        tk.Label(
            left,
            text="OpenSpeaker EQ",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_primary"],
            font=FONTS["brand"],
        ).pack(side=tk.LEFT)

        tk.Label(
            left,
            text="Windows DSP",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            padx=8,
        ).pack(side=tk.LEFT)

        right = tk.Frame(bar, bg=COLORS["bg_surface"])
        right.pack(side=tk.RIGHT, padx=14, pady=8)

        self.apo_pill_label = tk.Label(
            right,
            text="VERIFICANDO EQUALIZER APO...",
            bg=COLORS["bg_elevated"],
            fg=COLORS["text_secondary"],
            font=FONTS["mono_small"],
            padx=10,
            pady=5,
        )
        self.apo_pill_label.pack(side=tk.LEFT, padx=(0, 8))

        self.apo_action_btn = tk.Button(
            right,
            text="Vincular APO",
            bg=COLORS["bg_elevated"],
            fg=COLORS["accent_cyan"],
            activebackground=COLORS["border_strong"],
            activeforeground=COLORS["text_primary"],
            relief=tk.FLAT,
            bd=0,
            font=FONTS["body_bold"],
            padx=10,
            pady=5,
            cursor="hand2",
            command=self._handle_apo_topbar_action,
        )
        self.apo_action_btn.pack(side=tk.LEFT, padx=(0, 10))

        self.bypass_btn = tk.Button(
            right,
            text="EQ: ON",
            bg=COLORS["accent_cyan"],
            fg=COLORS["bg_app"],
            activebackground=COLORS["accent_cyan_hover"],
            activeforeground=COLORS["bg_app"],
            relief=tk.FLAT,
            bd=0,
            font=FONTS["mono_bold"],
            width=12,
            pady=6,
            cursor="hand2",
            command=self.toggle_bypass,
        )
        self.bypass_btn.pack(side=tk.LEFT)

    def _build_tab_bar(self) -> None:
        nav = tk.Frame(self.root, bg=COLORS["bg_app"])
        nav.pack(fill=tk.X, padx=14, pady=(10, 2))

        tabs = [
            ("inicio", "Inicio y Bocina"),
            ("ecualizador", "Ecualizador 10 Bandas"),
            ("efectos", "Efectos y Protección"),
            ("sistema", "Diagnóstico y Sistema"),
        ]
        for tid, label in tabs:
            btn = tk.Button(
                nav,
                text=label,
                bg=COLORS["bg_surface"],
                fg=COLORS["text_secondary"],
                activebackground=COLORS["bg_elevated"],
                activeforeground=COLORS["text_primary"],
                relief=tk.FLAT,
                bd=0,
                font=FONTS["body_bold"],
                padx=14,
                pady=7,
                cursor="hand2",
                command=lambda t=tid: self.switch_tab(t),
            )
            btn.pack(side=tk.LEFT, padx=(0, 6))
            self.tab_buttons[tid] = btn

    def _make_card(self, parent: tk.Misc) -> tk.Frame:
        return tk.Frame(
            parent,
            bg=COLORS["bg_card"],
            highlightthickness=1,
            highlightbackground=COLORS["border_subtle"],
            padx=14,
            pady=12,
        )

    def _build_tab_inicio(self) -> tk.Frame:
        frame = tk.Frame(self.content_area, bg=COLORS["bg_app"])
        frame.columnconfigure(0, weight=5)
        frame.columnconfigure(1, weight=4)
        frame.rowconfigure(0, weight=1)

        # Columna izquierda: buscador, selector, ficha y comparador
        left_col = tk.Frame(frame, bg=COLORS["bg_app"])
        left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        select_card = self._make_card(left_col)
        select_card.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        tk.Label(
            select_card,
            text="Seleccionar Bocina o Categoría Base",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
        ).pack(anchor="w")

        search_row = tk.Frame(select_card, bg=COLORS["bg_card"])
        search_row.pack(fill=tk.X, pady=(8, 6))
        tk.Label(
            search_row,
            text="Buscar:",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(side=tk.LEFT, padx=(0, 6))

        search_entry = ttk.Entry(search_row, textvariable=self.search_var, style="Dark.TEntry")
        search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.search_var.trace_add("write", lambda *_: self._populate_speaker_list())

        list_wrap = tk.Frame(
            select_card,
            bg=COLORS["bg_input"],
            highlightthickness=1,
            highlightbackground=COLORS["border_strong"],
        )
        list_wrap.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        self.speaker_listbox = tk.Listbox(
            list_wrap,
            bg=COLORS["bg_input"],
            fg=COLORS["text_primary"],
            selectbackground=COLORS["accent_cyan"],
            selectforeground=COLORS["bg_app"],
            activestyle="none",
            highlightthickness=0,
            bd=0,
            font=FONTS["body"],
            height=7,
            exportselection=False,
        )
        sb = ttk.Scrollbar(list_wrap, orient=tk.VERTICAL, command=self.speaker_listbox.yview, style="Dark.Vertical.TScrollbar")
        self.speaker_listbox.configure(yscrollcommand=sb.set)
        self.speaker_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=4, pady=4)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.speaker_listbox.bind("<<ListboxSelect>>", self._on_speaker_selected)

        # Tarjeta de ficha acústica y confianza
        info_card = self._make_card(left_col)
        info_card.pack(fill=tk.X)

        info_hdr = tk.Frame(info_card, bg=COLORS["bg_card"])
        info_hdr.pack(fill=tk.X)
        self.info_name_lbl = tk.Label(
            info_hdr,
            text="",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
            anchor="w",
            wraplength=400,
            justify="left",
        )
        self.info_name_lbl.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.info_conf_badge = tk.Label(
            info_hdr,
            text="ESTIMADO",
            bg=COLORS["accent_amber_bg"],
            fg=COLORS["accent_amber_text"],
            font=FONTS["mono_small"],
            padx=7,
            pady=2,
        )
        self.info_conf_badge.pack(side=tk.RIGHT, padx=(8, 0))

        self.info_specs_lbl = tk.Label(
            info_card,
            text="",
            bg=COLORS["bg_card"],
            fg=COLORS["accent_cyan"],
            font=FONTS["mono_small"],
            anchor="w",
        )
        self.info_specs_lbl.pack(fill=tk.X, pady=(6, 4))

        self.info_source_lbl = tk.Label(
            info_card,
            text="",
            bg=COLORS["bg_card"],
            fg=COLORS["text_secondary"],
            font=FONTS["small"],
            anchor="w",
            wraplength=460,
            justify="left",
        )
        self.info_source_lbl.pack(fill=tk.X)

        self.info_pmpo_lbl = tk.Label(
            info_card,
            text="",
            bg=COLORS["bg_card"],
            fg=COLORS["accent_amber_text"],
            font=FONTS["small"],
            anchor="w",
            wraplength=460,
            justify="left",
        )
        self.info_pmpo_lbl.pack(fill=tk.X, pady=(3, 3))

        self.info_notes_lbl = tk.Label(
            info_card,
            text="",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            anchor="w",
            wraplength=460,
            justify="left",
        )
        self.info_notes_lbl.pack(fill=tk.X)

        # Columna derecha: Presets rápidos y comparador
        right_col = tk.Frame(frame, bg=COLORS["bg_app"])
        right_col.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        preset_card = self._make_card(right_col)
        preset_card.pack(fill=tk.X, pady=(0, 8))

        tk.Label(
            preset_card,
            text="Presets Rápidos de Escucha",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
        ).pack(anchor="w")
        tk.Label(
            preset_card,
            text="Se suman con seguridad sobre la curva física del altavoz.",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(anchor="w", pady=(2, 8))

        preset_grid = tk.Frame(preset_card, bg=COLORS["bg_card"])
        preset_grid.pack(fill=tk.X)
        preset_grid.columnconfigure(0, weight=1)
        preset_grid.columnconfigure(1, weight=1)

        for idx, pid in enumerate(PRESET_ORDER):
            info = USE_PRESETS[pid]
            btn = tk.Button(
                preset_grid,
                text=info["label"],
                bg=COLORS["bg_elevated"],
                fg=COLORS["text_primary"],
                activebackground=COLORS["accent_cyan"],
                activeforeground=COLORS["bg_app"],
                relief=tk.FLAT,
                bd=0,
                font=FONTS["body_bold"],
                pady=9,
                cursor="hand2",
                command=lambda p=pid: self.select_preset(p),
            )
            btn.grid(row=idx // 2, column=idx % 2, sticky="ew", padx=3, pady=3)
            self.preset_buttons[pid] = btn

        # Comparador de curva
        cmp_card = self._make_card(right_col)
        cmp_card.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            cmp_card,
            text="Comparador Dual en Tiempo Real",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
        ).pack(anchor="w")
        tk.Label(
            cmp_card,
            text="Superpone un segundo perfil (ámbar) sobre el gráfico de la pestaña Ecualizador.",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            wraplength=360,
            justify="left",
        ).pack(anchor="w", pady=(2, 8))

        self.compare_combo = ttk.Combobox(
            cmp_card,
            textvariable=self.compare_var,
            state="readonly",
            style="Dark.TCombobox",
        )
        self.compare_combo.pack(fill=tk.X, pady=(0, 8))
        self.compare_combo.bind("<<ComboboxSelected>>", self._on_compare_changed)

        self.compare_summary_lbl = tk.Label(
            cmp_card,
            text="Selecciona otra bocina para ver diferencias exactas de HPF, Pre-Ganancia y tono.",
            bg=COLORS["bg_input"],
            fg=COLORS["text_secondary"],
            font=FONTS["small"],
            padx=10,
            pady=10,
            anchor="nw",
            justify="left",
            wraplength=340,
        )
        self.compare_summary_lbl.pack(fill=tk.BOTH, expand=True)

        return frame

    def _build_tab_ecualizador(self) -> tk.Frame:
        frame = tk.Frame(self.content_area, bg=COLORS["bg_app"])

        # Barra de telemetría rápida
        tele = self._make_card(frame)
        tele.pack(fill=tk.X, pady=(0, 8))

        self.tele_pregain_lbl = tk.Label(
            tele,
            text="Pre-Ganancia Segura: -3.0 dB",
            bg=COLORS["bg_card"],
            fg=COLORS["accent_green_text"],
            font=FONTS["mono_bold"],
        )
        self.tele_pregain_lbl.pack(side=tk.LEFT, padx=(0, 18))

        self.tele_hpf_lbl = tk.Label(
            tele,
            text="HPF 24 dB/oct: 100 Hz",
            bg=COLORS["bg_card"],
            fg=COLORS["accent_rose_text"],
            font=FONTS["mono_bold"],
        )
        self.tele_hpf_lbl.pack(side=tk.LEFT, padx=(0, 18))

        self.tele_limiter_lbl = tk.Label(
            tele,
            text="Limitador Ref: -3.0 dBFS",
            bg=COLORS["bg_card"],
            fg=COLORS["accent_cyan"],
            font=FONTS["mono_bold"],
        )
        self.tele_limiter_lbl.pack(side=tk.LEFT)

        tk.Label(
            tele,
            text="Rueda: ±0.5 dB · Doble clic: 0",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(side=tk.RIGHT)

        # Gráfico vectorial
        self.curve_canvas = FrequencyCurveCanvas(frame, height=205)
        self.curve_canvas.pack(fill=tk.X, pady=(0, 8))

        # 10 faders verticales
        sliders_card = self._make_card(frame)
        sliders_card.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        grid = tk.Frame(sliders_card, bg=COLORS["bg_card"])
        grid.pack(fill=tk.BOTH, expand=True)

        for idx, hz in enumerate(ISO_BANDS_HZ):
            grid.columnconfigure(idx, weight=1)
            col = tk.Frame(grid, bg=COLORS["bg_card"])
            col.grid(row=0, column=idx, sticky="nsew", padx=2)

            db_lbl = tk.Label(
                col,
                text="0.0",
                bg=COLORS["bg_card"],
                fg=COLORS["accent_cyan"],
                font=FONTS["mono_small"],
            )
            db_lbl.pack(pady=(0, 2))

            scale = tk.Scale(
                col,
                from_=12.0,
                to=-12.0,
                resolution=0.5,
                orient=tk.VERTICAL,
                showvalue=False,
                bg=COLORS["bg_card"],
                fg=COLORS["text_primary"],
                troughcolor=COLORS["bg_input"],
                activebackground=COLORS["accent_cyan_hover"],
                highlightthickness=0,
                bd=0,
                sliderlength=18,
                width=12,
                length=145,
                command=lambda val, i=idx: self._on_band_slider_moved(i, val),
            )
            scale.pack(fill=tk.Y, expand=True)
            scale.bind("<MouseWheel>", lambda ev, i=idx: self._on_band_wheel(i, ev))
            scale.bind("<Button-4>", lambda ev, i=idx: self._on_band_wheel(i, ev, delta=1))
            scale.bind("<Button-5>", lambda ev, i=idx: self._on_band_wheel(i, ev, delta=-1))
            scale.bind("<Double-Button-1>", lambda _ev, i=idx: self._reset_single_band(i))

            hz_lbl = tk.Label(
                col,
                text=_format_freq_short(hz),
                bg=COLORS["bg_card"],
                fg=COLORS["text_muted"],
                font=FONTS["mono_small"],
            )
            hz_lbl.pack(pady=(2, 0))

            self.band_scales.append(scale)
            self.band_db_labels.append(db_lbl)

        # Barra de acciones (AutoEQ, guardar perfil, restablecer)
        actions = self._make_card(frame)
        actions.pack(fill=tk.X)

        tk.Label(
            actions,
            text="Perfil:",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Entry(actions, textvariable=self.profile_name_var, style="Dark.TEntry", width=18).pack(
            side=tk.LEFT, padx=(0, 6)
        )

        self._make_action_btn(actions, "Guardar perfil", self._save_custom_profile, primary=True).pack(
            side=tk.LEFT, padx=(0, 8)
        )

        self.saved_profiles_combo = ttk.Combobox(actions, state="readonly", style="Dark.TCombobox", width=22)
        self.saved_profiles_combo.pack(side=tk.LEFT, padx=(0, 6))

        self._make_action_btn(actions, "Cargar", self._load_selected_profile).pack(side=tk.LEFT, padx=(0, 4))
        self._make_action_btn(actions, "Borrar", self._delete_selected_profile).pack(side=tk.LEFT, padx=(0, 10))

        self._make_action_btn(actions, "Restablecer", self._reset_eq_and_effects).pack(side=tk.RIGHT)
        self._make_action_btn(actions, "Importar AutoEQ/REW (.txt)", self._import_autoeq_file).pack(
            side=tk.RIGHT, padx=(0, 6)
        )

        return frame

    def _build_tab_efectos(self) -> tk.Frame:
        frame = tk.Frame(self.content_area, bg=COLORS["bg_app"])
        frame.columnconfigure(0, weight=1)
        frame.columnconfigure(1, weight=1)

        # Columna izquierda: Efectos psicoacústicos y dinámica
        fx_card = self._make_card(frame)
        fx_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=(0, 8))

        tk.Label(
            fx_card,
            text="Efectos DSP Seguros",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
        ).pack(anchor="w", pady=(0, 10))

        self.bass_boost_val_lbl, self.bass_boost_sub_lbl = self._add_hslider(
            fx_card,
            "Refuerzo de Bajos Seguro",
            self.bass_boost_var,
            0,
            100,
            5,
            self._on_effect_changed,
        )
        self.vocal_clarity_val_lbl, self.vocal_clarity_sub_lbl = self._add_hslider(
            fx_card,
            "Claridad Vocal",
            self.vocal_clarity_var,
            0,
            100,
            5,
            self._on_effect_changed,
        )
        self.safe_loudness_val_lbl, self.safe_loudness_sub_lbl = self._add_hslider(
            fx_card,
            "Nivelador Inteligente (Referencia)",
            self.safe_loudness_var,
            0,
            100,
            5,
            self._on_effect_changed,
        )

        # Columna derecha: Protección física y tono fino
        prot_card = self._make_card(frame)
        prot_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0), pady=(0, 8))

        tk.Label(
            prot_card,
            text="Protección Física del Transductor",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
        ).pack(anchor="w", pady=(0, 10))

        ttk.Checkbutton(
            prot_card,
            text="Filtro Paso Alto Protector (HPF 24 dB/oct)",
            variable=self.hpf_enabled_var,
            style="Dark.TCheckbutton",
            command=self._on_effect_changed,
        ).pack(anchor="w")

        self.hpf_desc_lbl = tk.Label(
            prot_card,
            text="Corte actual: 100 Hz",
            bg=COLORS["bg_card"],
            fg=COLORS["accent_rose_text"],
            font=FONTS["mono_small"],
        )
        self.hpf_desc_lbl.pack(anchor="w", padx=24, pady=(2, 12))

        ttk.Checkbutton(
            prot_card,
            text="Limitador de Seguridad Anti-Clipping",
            variable=self.limiter_enabled_var,
            style="Dark.TCheckbutton",
            command=self._on_effect_changed,
        ).pack(anchor="w")

        self.limiter_desc_lbl = tk.Label(
            prot_card,
            text="Pre-ganancia negativa automática activada",
            bg=COLORS["bg_card"],
            fg=COLORS["accent_green_text"],
            font=FONTS["mono_small"],
        )
        self.limiter_desc_lbl.pack(anchor="w", padx=24, pady=(2, 16))

        tk.Label(
            prot_card,
            text="Tono Fino (Shelves APO)",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
        ).pack(anchor="w", pady=(4, 8))

        self.bass_shelf_val_lbl, _ = self._add_hslider(
            prot_card,
            "Graves Shelf (140 Hz)",
            self.bass_shelf_var,
            -6.0,
            6.0,
            0.5,
            self._on_effect_changed,
        )
        self.treble_shelf_val_lbl, _ = self._add_hslider(
            prot_card,
            "Agudos Shelf (6 kHz)",
            self.treble_shelf_var,
            -6.0,
            6.0,
            0.5,
            self._on_effect_changed,
        )

        # Vista previa de archivo Equalizer APO generado
        preview_card = self._make_card(frame)
        preview_card.grid(row=1, column=0, columnspan=2, sticky="nsew")
        frame.rowconfigure(1, weight=1)

        tk.Label(
            preview_card,
            text="Configuración generada en vivo (%APPDATA%\\OpenSpeakerEQ\\openspeaker_eq.txt)",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(anchor="w", pady=(0, 6))

        self.apo_preview_text = tk.Text(
            preview_card,
            height=7,
            bg=COLORS["bg_input"],
            fg=COLORS["text_secondary"],
            font=FONTS["mono_small"],
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground=COLORS["border_subtle"],
            padx=8,
            pady=6,
            state=tk.DISABLED,
        )
        self.apo_preview_text.pack(fill=tk.BOTH, expand=True)

        return frame

    def _build_tab_sistema(self) -> tk.Frame:
        frame = tk.Frame(self.content_area, bg=COLORS["bg_app"])
        frame.columnconfigure(0, weight=1)
        frame.columnconfigure(1, weight=1)

        apo_card = self._make_card(frame)
        apo_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        tk.Label(
            apo_card,
            text="Estado de Equalizer APO en Windows",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
        ).pack(anchor="w", pady=(0, 8))

        self.diag_status_lbl = tk.Label(
            apo_card,
            text="",
            bg=COLORS["bg_input"],
            fg=COLORS["text_secondary"],
            font=FONTS["mono_small"],
            justify="left",
            anchor="nw",
            padx=10,
            pady=10,
            wraplength=420,
        )
        self.diag_status_lbl.pack(fill=tk.X, pady=(0, 10))

        btn_row1 = tk.Frame(apo_card, bg=COLORS["bg_card"])
        btn_row1.pack(fill=tk.X, pady=(0, 6))
        self._make_action_btn(btn_row1, "Re-detectar APO", self._refresh_apo_status).pack(side=tk.LEFT, padx=(0, 6))
        self._make_action_btn(btn_row1, "Vincular config.txt", self._link_apo_now, primary=True).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        self._make_action_btn(btn_row1, "Abrir Configurator.exe", self._open_configurator).pack(side=tk.LEFT)

        btn_row2 = tk.Frame(apo_card, bg=COLORS["bg_card"])
        btn_row2.pack(fill=tk.X, pady=(4, 0))
        self._make_action_btn(btn_row2, "Abrir carpeta AppData", self._open_appdata_folder).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        self._make_action_btn(btn_row2, "Descargar Equalizer APO", lambda: webbrowser.open(APO_DOWNLOAD_URL)).pack(
            side=tk.LEFT
        )

        sys_card = self._make_card(frame)
        sys_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        tk.Label(
            sys_card,
            text="Comportamiento y Respaldos",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
        ).pack(anchor="w", pady=(0, 10))

        ttk.Checkbutton(
            sys_card,
            text="Iniciar minimizado automáticamente con Windows",
            variable=self.autostart_var,
            style="Dark.TCheckbutton",
            command=self._on_autostart_toggled,
        ).pack(anchor="w", pady=(0, 8))

        ttk.Checkbutton(
            sys_card,
            text="Al cerrar ventana (X), minimizar en la bandeja del sistema",
            variable=self.minimize_tray_var,
            style="Dark.TCheckbutton",
            command=self._on_minimize_tray_toggled,
        ).pack(anchor="w", pady=(0, 16))

        tk.Label(
            sys_card,
            text="Copias de Seguridad Locales (.json)",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
        ).pack(anchor="w", pady=(0, 8))

        backup_row = tk.Frame(sys_card, bg=COLORS["bg_card"])
        backup_row.pack(fill=tk.X)
        self._make_action_btn(backup_row, "Exportar respaldo (.json)", self._export_backup_json, primary=True).pack(
            side=tk.LEFT, padx=(0, 8)
        )
        self._make_action_btn(backup_row, "Restaurar respaldo (.json)", self._import_backup_json).pack(side=tk.LEFT)

        self.diag_feedback_lbl = tk.Label(
            sys_card,
            text="",
            bg=COLORS["bg_card"],
            fg=COLORS["accent_cyan"],
            font=FONTS["small"],
            wraplength=400,
            justify="left",
            anchor="w",
        )
        self.diag_feedback_lbl.pack(fill=tk.X, pady=(12, 0))

        return frame

    def _add_hslider(
        self,
        parent: tk.Misc,
        title: str,
        variable: tk.DoubleVar,
        min_val: float,
        max_val: float,
        step: float,
        command,
    ) -> tuple[tk.Label, tk.Label]:
        box = tk.Frame(parent, bg=COLORS["bg_card"])
        box.pack(fill=tk.X, pady=(0, 10))

        hdr = tk.Frame(box, bg=COLORS["bg_card"])
        hdr.pack(fill=tk.X)
        tk.Label(hdr, text=title, bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=FONTS["body_bold"]).pack(
            side=tk.LEFT
        )
        val_lbl = tk.Label(hdr, text="0", bg=COLORS["bg_card"], fg=COLORS["accent_cyan"], font=FONTS["mono_bold"])
        val_lbl.pack(side=tk.RIGHT)

        scale = tk.Scale(
            box,
            from_=min_val,
            to=max_val,
            resolution=step,
            orient=tk.HORIZONTAL,
            showvalue=False,
            variable=variable,
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            troughcolor=COLORS["bg_input"],
            activebackground=COLORS["accent_cyan_hover"],
            highlightthickness=0,
            bd=0,
            sliderlength=18,
            width=12,
            command=lambda _v: command(),
        )
        scale.pack(fill=tk.X, pady=(2, 1))
        scale.bind("<MouseWheel>", lambda ev, var=variable, lo=min_val, hi=max_val, st=step: self._nudge_var(var, lo, hi, st, ev.delta, command))

        sub_lbl = tk.Label(box, text="", bg=COLORS["bg_card"], fg=COLORS["text_muted"], font=FONTS["small"])
        sub_lbl.pack(anchor="w")
        return val_lbl, sub_lbl

    def _make_action_btn(self, parent: tk.Misc, text: str, command, primary: bool = False) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            bg=COLORS["accent_cyan"] if primary else COLORS["bg_elevated"],
            fg=COLORS["bg_app"] if primary else COLORS["text_primary"],
            activebackground=COLORS["accent_cyan_hover"] if primary else COLORS["border_strong"],
            activeforeground=COLORS["bg_app"] if primary else COLORS["text_primary"],
            relief=tk.FLAT,
            bd=0,
            font=FONTS["body_bold"],
            padx=11,
            pady=6,
            cursor="hand2",
            command=command,
        )

    # ------------------------------------------------------------------
    # Navegación y actualizaciones de estado
    # ------------------------------------------------------------------
    def switch_tab(self, tab_id: str) -> None:
        if tab_id not in self.tab_frames:
            return
        self._active_tab = tab_id
        for key, frame in self.tab_frames.items():
            if key == tab_id:
                frame.pack(fill=tk.BOTH, expand=True)
            else:
                frame.pack_forget()

        for key, btn in self.tab_buttons.items():
            active = key == tab_id
            btn.configure(
                bg=COLORS["accent_cyan"] if active else COLORS["bg_surface"],
                fg=COLORS["bg_app"] if active else COLORS["text_secondary"],
            )

        if tab_id == "ecualizador" and self.current_dsp:
            self.root.after(20, self._redraw_curve)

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
        if names:
            self.saved_profiles_combo.set(names[0])
        else:
            self.saved_profiles_combo.set("")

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
        self._recalculate_dsp(write_immediately=False)

    def select_preset(self, preset_id: str) -> None:
        if preset_id not in USE_PRESETS:
            return
        self.settings["preset_id"] = preset_id
        self._recalculate_dsp()

    def toggle_bypass(self) -> None:
        self.settings["bypassed"] = not bool(self.settings.get("bypassed", False))
        self._recalculate_dsp()

    def _nudge_var(self, var: tk.DoubleVar, lo: float, hi: float, step: float, delta: int, cb) -> None:
        direction = 1 if delta > 0 else -1
        next_val = max(lo, min(hi, round((var.get() + direction * step) / step) * step))
        var.set(next_val)
        cb()

    def _on_band_wheel(self, band_idx: int, event: tk.Event, delta: int | None = None) -> str:
        direction = delta if delta is not None else (1 if getattr(event, "delta", 0) > 0 else -1)
        cur = float(self.band_scales[band_idx].get())
        next_val = max(-12.0, min(12.0, round_to_half_db(cur + direction * 0.5)))
        self.band_scales[band_idx].set(next_val)
        self._on_band_slider_moved(band_idx, str(next_val))
        return "break"

    def _on_band_slider_moved(self, band_idx: int, raw_val: str) -> None:
        if self._updating_ui:
            return
        desired = round_to_half_db(float(raw_val))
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

    def _on_effect_changed(self) -> None:
        if self._updating_ui:
            return
        self.settings["bass_boost_pct"] = int(round(self.bass_boost_var.get()))
        self.settings["vocal_clarity_pct"] = int(round(self.vocal_clarity_var.get()))
        self.settings["safe_loudness_pct"] = int(round(self.safe_loudness_var.get()))
        self.settings["bass_db"] = round_to_half_db(self.bass_shelf_var.get())
        self.settings["treble_db"] = round_to_half_db(self.treble_shelf_var.get())
        self.settings["hpf_enabled"] = bool(self.hpf_enabled_var.get())
        self.settings["limiter_enabled"] = bool(self.limiter_enabled_var.get())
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
            self.bass_boost_var.set(0.0)
            self.vocal_clarity_var.set(0.0)
            self.safe_loudness_var.set(0.0)
            self.bass_shelf_var.set(0.0)
            self.treble_shelf_var.set(0.0)
        finally:
            self._updating_ui = False
        self._recalculate_dsp()

    # ------------------------------------------------------------------
    # Cálculo DSP, escritura atómica y refresco UI
    # ------------------------------------------------------------------
    def _recalculate_dsp(self, write_immediately: bool = False) -> None:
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
        self._refresh_ui_from_dsp(dsp)

        if write_immediately:
            self._write_live_apo_now()
            self.repo.save_settings(self.settings)
        else:
            self._schedule_live_write()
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

        # Botón Bypass A/B
        if bypassed:
            self.bypass_btn.configure(text="BYPASS (A/B)", bg=COLORS["accent_amber"], fg=COLORS["bg_app"])
        else:
            self.bypass_btn.configure(text="EQ: ON", bg=COLORS["accent_cyan"], fg=COLORS["bg_app"])

        # Ficha bocina
        spk = self.active_speaker
        specs = spk.get("specs", {})
        self.info_name_lbl.configure(text=spk.get("model_name", ""))
        conf = str(spk.get("confidence_level", "estimado")).upper()
        self.info_conf_badge.configure(text=conf)
        cat_lbl = CATEGORY_LABELS.get(spk.get("category", ""), "Altavoz")
        drv_lbl = DRIVER_LABELS.get(specs.get("driver_type", ""), "Rango completo")
        mono_tag = " · MONO" if spk.get("channel_mode") == "mono" else ""
        self.info_specs_lbl.configure(
            text=(
                f"{int(specs.get('power_rms_watts', 6))} W RMS · "
                f"{int(specs.get('freq_min_hz', 100))}–{int(specs.get('freq_max_hz', 14000))} Hz · "
                f"{cat_lbl}{mono_tag} · {drv_lbl}"
            )
        )
        self.info_source_lbl.configure(text=f"Fuente: {spk.get('data_source', '')}")
        pmpo = spk.get("claimed_pmpo_label")
        self.info_pmpo_lbl.configure(
            text=f"Etiqueta comercial: {pmpo}" if pmpo else "Cifras PMPO ignoradas en el cálculo DSP."
        )
        self.info_notes_lbl.configure(text=spk.get("notes", ""))

        # Botones Preset
        active_pid = str(self.settings.get("preset_id", "flat_target"))
        for pid, btn in self.preset_buttons.items():
            selected = pid == active_pid
            btn.configure(
                bg=COLORS["accent_cyan"] if selected else COLORS["bg_elevated"],
                fg=COLORS["bg_app"] if selected else COLORS["text_primary"],
            )

        # Comparador resumen
        comparison = self._get_active_comparison(dsp)
        if comparison:
            self.compare_summary_lbl.configure(
                text=(
                    f"A: {spk['model_name']}\n"
                    f"B: {comparison['compare_speaker']['model_name']}\n\n"
                    f"• HPF: {comparison['hpf_text']}\n"
                    f"• Pre-Ganancia: {comparison['pre_gain_text']}\n"
                    f"• {comparison['tonal_summary']}"
                )
            )
        else:
            self.compare_summary_lbl.configure(
                text="Selecciona otra bocina para ver diferencias exactas de HPF, Pre-Ganancia y tono."
            )

        # Telemetría EQ
        self.tele_pregain_lbl.configure(text=f"Pre-Ganancia Segura: {format_db(dsp['pre_gain_db'], signed=True)} dB")
        self.tele_hpf_lbl.configure(
            text=f"HPF 24 dB/oct: {dsp['hpf_hz']} Hz" if hpf_on else "HPF 24 dB/oct: Desactivado"
        )
        lim_db = dsp["limiter"]["threshold_db"]
        self.tele_limiter_lbl.configure(
            text=f"Limitador Ref: {lim_db:.1f} dBFS" if limiter_on else "Limitador Ref: Desactivado"
        )

        # 10 faders
        self._updating_ui = True
        try:
            for idx, gain_db in enumerate(dsp["final_gains"]):
                if idx < len(self.band_scales):
                    self.band_scales[idx].set(gain_db)
                if idx < len(self.band_db_labels):
                    self.band_db_labels[idx].configure(text=format_db(gain_db, signed=True))
        finally:
            self._updating_ui = False

        # Efectos y protección
        fx = dsp["effects"]
        self.bass_boost_val_lbl.configure(text=f"{fx['bass_boost_pct']}%")
        self.bass_boost_sub_lbl.configure(
            text=f"Centrado en {fx['safe_bass_hz']} Hz · +{fx['safe_bass_gain_db']:.1f} dB (sin sobrecargar subgraves)"
        )
        self.vocal_clarity_val_lbl.configure(text=f"{fx['vocal_clarity_pct']}%")
        self.vocal_clarity_sub_lbl.configure(
            text=f"Presencia 1–3 kHz: +{fx['vocal_clarity_boost_db']:.1f} dB · Limpieza 250 Hz: {fx['vocal_clarity_cut_db']:.1f} dB"
        )
        self.safe_loudness_val_lbl.configure(text=f"{fx['safe_loudness_pct']}%")
        self.safe_loudness_sub_lbl.configure(
            text=f"Ganancia objetivo: +{fx['safe_loudness_gain_db']:.1f} dB"
        )
        self.bass_shelf_val_lbl.configure(text=f"{format_db(self.bass_shelf_var.get(), signed=True)} dB")
        self.treble_shelf_val_lbl.configure(text=f"{format_db(self.treble_shelf_var.get(), signed=True)} dB")
        self.hpf_desc_lbl.configure(
            text=f"Corte actual: {dsp['hpf_hz']} Hz (protege excursión del cono)" if hpf_on else "HPF desactivado"
        )
        self.limiter_desc_lbl.configure(
            text=f"Pre-Ganancia {format_db(dsp['pre_gain_db'])} dB · Umbral ref. {lim_db:.1f} dBFS"
            if limiter_on
            else "Limitador de referencia desactivado"
        )

        # Vista previa texto Equalizer APO
        apo_txt = generate_equalizer_apo_config(
            self.active_speaker,
            dsp,
            bypassed=bypassed,
            hpf_enabled=hpf_on,
            bass_db=float(self.settings.get("bass_db", 0.0)),
            treble_db=float(self.settings.get("treble_db", 0.0)),
        )
        self.apo_preview_text.configure(state=tk.NORMAL)
        self.apo_preview_text.delete("1.0", tk.END)
        self.apo_preview_text.insert("1.0", apo_txt)
        self.apo_preview_text.configure(state=tk.DISABLED)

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

    def _schedule_live_write(self) -> None:
        if self._sync_after_id is not None:
            try:
                self.root.after_cancel(self._sync_after_id)
            except tk.TclError:
                pass
        self._sync_after_id = self.root.after(60, self._write_live_apo_now)

    def _write_live_apo_now(self) -> None:
        self._sync_after_id = None
        if not self.current_dsp:
            return
        content = generate_equalizer_apo_config(
            self.active_speaker,
            self.current_dsp,
            bypassed=bool(self.settings.get("bypassed", False)),
            hpf_enabled=bool(self.settings.get("hpf_enabled", True)),
            bass_db=float(self.settings.get("bass_db", 0.0)),
            treble_db=float(self.settings.get("treble_db", 0.0)),
        )
        try:
            write_live_config_atomic(content, get_live_config_path())
        except Exception:
            pass

    def _schedule_settings_save(self) -> None:
        if self._save_after_id is not None:
            try:
                self.root.after_cancel(self._save_after_id)
            except tk.TclError:
                pass
        self._save_after_id = self.root.after(350, lambda: self.repo.save_settings(self.settings))

    # ------------------------------------------------------------------
    # Equalizer APO y Sistema
    # ------------------------------------------------------------------
    def _update_apo_status_ui(self) -> None:
        self.apo_status = detect_equalizer_apo()
        installed = bool(self.apo_status.get("installed"))
        linked = bool(self.apo_status.get("linked"))

        if installed and linked:
            self.apo_pill_label.configure(
                text="CONECTADO A EQUALIZER APO",
                bg=COLORS["accent_green_bg"],
                fg=COLORS["accent_green_text"],
            )
            self.apo_action_btn.configure(text="Re-vincular", fg=COLORS["accent_cyan"])
        elif installed:
            self.apo_pill_label.configure(
                text="APO DETECTADO — FALTA VINCULAR",
                bg=COLORS["accent_amber_bg"],
                fg=COLORS["accent_amber_text"],
            )
            self.apo_action_btn.configure(text="Vincular ahora", fg=COLORS["accent_amber_text"])
        else:
            self.apo_pill_label.configure(
                text="APO NO DETECTADO — MODO VISTA PREVIA",
                bg=COLORS["accent_amber_bg"],
                fg=COLORS["accent_amber_text"],
            )
            self.apo_action_btn.configure(text="Instalar Equalizer APO", fg=COLORS["accent_amber_text"])

        diag_lines = [
            f"Equalizer APO instalado: {'Sí' if installed else 'No detectado'}",
            f"Vínculo en config.txt:   {'Activo' if linked else 'Pendiente'}",
            f"Carpeta config APO:      {self.apo_status.get('config_dir') or 'No detectada'}",
            f"Archivo DSP en vivo:     {self.apo_status.get('live_file')}",
            f"Configurator.exe:        {self.apo_status.get('configurator_exe') or 'No detectado'}",
        ]
        self.diag_status_lbl.configure(text="\n".join(diag_lines))

    def _handle_apo_topbar_action(self) -> None:
        if not self.apo_status.get("installed"):
            webbrowser.open(APO_DOWNLOAD_URL)
            return
        self._link_apo_now()

    def _refresh_apo_status(self) -> None:
        self._update_apo_status_ui()
        self.diag_feedback_lbl.configure(text="Estado de Equalizer APO actualizado.")

    def _link_apo_now(self) -> None:
        self._write_live_apo_now()
        try:
            self.apo_status = link_equalizer_apo()
            self._update_apo_status_ui()
            self.diag_feedback_lbl.configure(text="config.txt vinculado correctamente y respaldo creado.")
            return
        except FileNotFoundError:
            self.diag_feedback_lbl.configure(
                text="No se encontró Equalizer APO. Instálalo primero y pulsa Re-detectar APO."
            )
            return
        except PermissionError:
            launched = request_elevated_link()
            if launched:
                self.diag_feedback_lbl.configure(
                    text="Acepta el aviso de Administrador (UAC) para finalizar el vínculo único..."
                )
                self.root.after(1800, self._update_apo_status_ui)
                self.root.after(4000, self._update_apo_status_ui)
            else:
                self.diag_feedback_lbl.configure(
                    text="Se requieren permisos de Administrador sobre Program Files\\EqualizerAPO\\config."
                )

    def _open_configurator(self) -> None:
        ok = launch_apo_configurator(self.apo_status.get("configurator_exe"))
        if not ok:
            messagebox.showinfo(
                "Configurator.exe no encontrado",
                "No se detectó Equalizer APO Configurator en el equipo.",
                parent=self.root,
            )

    def _open_appdata_folder(self) -> None:
        folder = str(get_app_data_dir())
        if sys.platform == "win32":
            os.startfile(folder)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", folder])

    def _on_autostart_toggled(self) -> None:
        ok = set_autostart_with_windows(bool(self.autostart_var.get()), minimized=True)
        if not ok and sys.platform == "win32":
            self.diag_feedback_lbl.configure(text="No se pudo actualizar el inicio automático en el Registro.")
        else:
            self.diag_feedback_lbl.configure(
                text="Inicio automático minimizado actualizado."
                if self.autostart_var.get()
                else "Inicio automático desactivado."
            )

    def _on_minimize_tray_toggled(self) -> None:
        self.settings["minimize_to_tray"] = bool(self.minimize_tray_var.get())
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

            self.bass_boost_var.set(float(self.settings["bass_boost_pct"]))
            self.vocal_clarity_var.set(float(self.settings["vocal_clarity_pct"]))
            self.safe_loudness_var.set(float(self.settings["safe_loudness_pct"]))
            self.bass_shelf_var.set(float(self.settings["bass_db"]))
            self.treble_shelf_var.set(float(self.settings["treble_db"]))
            self.hpf_enabled_var.set(self.settings["hpf_enabled"])
            self.limiter_enabled_var.set(self.settings["limiter_enabled"])
        finally:
            self._updating_ui = False

        self._populate_speaker_list()
        self._recalculate_dsp(write_immediately=True)

    def _delete_selected_profile(self) -> None:
        selected = self.saved_profiles_combo.get()
        if not selected:
            return
        profiles = [p for p in (self.settings.get("saved_profiles") or []) if p.get("name") != selected]
        self.settings["saved_profiles"] = profiles
        self._populate_saved_profiles()
        self.repo.save_settings(self.settings)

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
            self._recalculate_dsp(write_immediately=True)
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
                self.bass_boost_var.set(float(self.settings.get("bass_boost_pct", 0)))
                self.vocal_clarity_var.set(float(self.settings.get("vocal_clarity_pct", 0)))
                self.safe_loudness_var.set(float(self.settings.get("safe_loudness_pct", 0)))
                self.bass_shelf_var.set(float(self.settings.get("bass_db", 0.0)))
                self.treble_shelf_var.set(float(self.settings.get("treble_db", 0.0)))
                self.hpf_enabled_var.set(bool(self.settings.get("hpf_enabled", True)))
                self.limiter_enabled_var.set(bool(self.settings.get("limiter_enabled", True)))
                self.minimize_tray_var.set(bool(self.settings.get("minimize_to_tray", True)))
            finally:
                self._updating_ui = False

            self._populate_speaker_list()
            self._populate_compare_combo()
            self._populate_saved_profiles()
            self._recalculate_dsp(write_immediately=True)
            self.diag_feedback_lbl.configure(text="Respaldo restaurado correctamente.")
        except Exception as exc:
            messagebox.showerror("Error al restaurar", str(exc), parent=self.root)

    # ------------------------------------------------------------------
    # Ciclo de ventana y bandeja
    # ------------------------------------------------------------------
    def _on_close_requested(self) -> None:
        if self.minimize_tray_var.get() and self.tray.is_supported:
            self.root.withdraw()
            self._write_live_apo_now()
            self.repo.save_settings(self.settings)
        else:
            self.quit_completely()

    def show_window(self) -> None:
        self.root.deiconify()
        self.root.state("normal")
        self.root.lift()
        self.root.focus_force()
        self.root.after(40, self._redraw_curve)

    def quit_completely(self) -> None:
        self._write_live_apo_now()
        self.repo.save_settings(self.settings)
        if hasattr(self, "tray"):
            self.tray.stop()
        try:
            self.root.destroy()
        except tk.TclError:
            pass


def run_desktop_app(start_minimized: bool = False) -> int:
    root = tk.Tk()
    OpenSpeakerDesktopApp(root, start_minimized=start_minimized)
    root.mainloop()
    return 0
