"""
Asistente Interactivo de Calibración Auditiva en 3 Pasos (OpenSpeaker EQ v2.0).

Pasos:
  1. Prueba de Ruido Rosa y Sub-graves: valida ausencia de vibración o saturación bajo HPF.
  2. Buscador de Resonancias de Gabinete: reproduce tono sinusoidal continuo (40–4000 Hz)
     para localizar frecuencias donde vibra el plástico y crear Filtros Notch precisos.
  3. Confirmación y Guardado: compara Bypass vs EQ + Notch con ruido rosa y guarda hasta 4 filtros.
"""

from __future__ import annotations

from typing import Any, Callable, Sequence

try:
    import tkinter as tk

    TK_AVAILABLE = True
except ImportError:  # pragma: no cover
    TK_AVAILABLE = False
    tk = None  # type: ignore[assignment]

from core.eq_calculator import MAX_NOTCH_FILTERS, clamp, round_to_half_db, safe_float
from ui.theme import COLORS, FONTS, apply_windows11_dwm_attributes, get_font
from ui.widgets import ModernSlider, RoundedButton, RoundedCard, RoundedPillBadge


def build_notch_filter_spec(
    fc_hz: float,
    gain_db: float = -3.5,
    q: float = 6.0,
) -> dict[str, float]:
    """Crea un diccionario normalizado y seguro para un filtro Notch de resonancia."""
    clean_fc = round(clamp(safe_float(fc_hz, 250.0), 30.0, 16000.0), 1)
    clean_gain = clamp(round_to_half_db(safe_float(gain_db, -3.5)), -12.0, -0.5)
    clean_q = round(clamp(safe_float(q, 6.0), 1.0, 16.0), 2)
    return {
        "fc": clean_fc,
        "gain_db": clean_gain,
        "q": clean_q,
    }


def merge_notch_filters(
    existing: Sequence[dict[str, Any]] | None,
    new_notch: dict[str, Any],
    max_count: int = MAX_NOTCH_FILTERS,
) -> list[dict[str, float]]:
    """
    Inserta o reemplaza un filtro Notch si ya existe uno en ±12 % de la misma frecuencia,
    respetando el límite fijo de max_count (4 slots DSP).
    """
    target = build_notch_filter_spec(
        fc_hz=safe_float(new_notch.get("fc"), 250.0),
        gain_db=safe_float(new_notch.get("gain_db"), -3.5),
        q=safe_float(new_notch.get("q"), 6.0),
    )

    cleaned: list[dict[str, float]] = []
    replaced = False
    for item in existing or []:
        if not isinstance(item, dict):
            continue
        spec = build_notch_filter_spec(
            fc_hz=safe_float(item.get("fc", item.get("freq_hz")), 250.0),
            gain_db=safe_float(item.get("gain_db"), -3.5),
            q=safe_float(item.get("q"), 6.0),
        )
        if abs(spec["fc"] - target["fc"]) <= max(18.0, target["fc"] * 0.12):
            if not replaced:
                cleaned.append(target)
                replaced = True
        else:
            cleaned.append(spec)

    if not replaced:
        if len(cleaned) >= max_count:
            cleaned[-1] = target
        else:
            cleaned.append(target)

    cleaned.sort(key=lambda n: n["fc"])
    return cleaned[:max_count]


def suggest_wizard_frequencies(speaker: dict[str, Any] | None) -> list[float]:
    """Sugiere frecuencias sospechosas de resonancia a partir de notchHintsHz del perfil."""
    hints: list[float] = []
    is_hp = isinstance(speaker, dict) and str(speaker.get("deviceClass") or "") == "headphone"
    max_hint_hz = 8500.0 if is_hp else 6000.0
    if isinstance(speaker, dict):
        for raw in speaker.get("notchHintsHz") or []:
            val = safe_float(raw, 0.0)
            if 40.0 <= val <= max_hint_hz and val not in hints:
                hints.append(round(val, 1))
    if not hints:
        hints = [250.0, 4200.0, 6800.0] if is_hp else [180.0, 250.0, 2400.0]
    return hints[:4]


class CalibrationWizardDialog:
    """Modal guiado en 3 pasos para calibrar cortes HPF y filtros Notch de gabinete."""

    def __init__(
        self,
        parent: Any,
        *,
        audio_engine: Any,
        speaker: dict[str, Any],
        current_notches: Sequence[dict[str, Any]],
        hpf_hz: int,
        on_apply_notches: Callable[[list[dict[str, float]]], None],
        on_toggle_bypass: Callable[[], None] | None = None,
        is_bypassed: Callable[[], bool] | None = None,
    ) -> None:
        if not TK_AVAILABLE or tk is None:
            raise RuntimeError("Tkinter no está disponible para abrir CalibrationWizardDialog.")

        self.parent = parent
        self.audio_engine = audio_engine
        self.speaker = speaker
        self.notches: list[dict[str, float]] = [
            build_notch_filter_spec(n.get("fc", 250.0), n.get("gain_db", -3.5), n.get("q", 6.0))
            for n in (current_notches or [])
        ][:MAX_NOTCH_FILTERS]
        self.hpf_hz = int(hpf_hz)
        self.on_apply_notches = on_apply_notches
        self.on_toggle_bypass = on_toggle_bypass
        self.is_bypassed = is_bypassed

        self._step = 1
        self._tone_running = False
        self._hints = suggest_wizard_frequencies(speaker)
        self._freq_hz = float(self._hints[0] if self._hints else 250.0)
        self._cut_db = -3.5
        self._q_val = 6.0

        self.dlg = tk.Toplevel(parent)
        self.dlg.title("Asistente de Calibración Auditiva — OpenSpeaker EQ")
        self.dlg.configure(bg=COLORS["bg_app"])
        self.dlg.geometry("620x520")
        self.dlg.minsize(560, 460)
        self.dlg.transient(parent)
        self.dlg.grab_set()
        apply_windows11_dwm_attributes(self.dlg, bg_color=COLORS["bg_app"])
        self.dlg.protocol("WM_DELETE_WINDOW", self._close)

        self._build_ui()
        self._render_step()

    def _build_ui(self) -> None:
        shell = tk.Frame(self.dlg, bg=COLORS["bg_app"], padx=18, pady=16)
        shell.pack(fill="both", expand=True)

        hdr = tk.Frame(shell, bg=COLORS["bg_app"])
        hdr.pack(fill="x", pady=(0, 12))
        tk.Label(
            hdr,
            text="Asistente de Calibración de Resonancias",
            bg=COLORS["bg_app"],
            fg=COLORS["text_primary"],
            font=FONTS["header"],
        ).pack(side="left")

        self.step_badge = RoundedPillBadge(
            hdr,
            text="PASO 1 / 3",
            bg_pill=COLORS["accent_cyan_bg"],
            fg_pill=COLORS["accent_cyan"],
            border_color="#1A4463",
            height=26,
            min_width=94,
            parent_bg=COLORS["bg_app"],
        )
        self.step_badge.pack(side="right")

        self.content_card = RoundedCard(
            shell,
            radius=16,
            fill=COLORS["bg_card"],
            border_color=COLORS["border_subtle"],
            parent_bg=COLORS["bg_app"],
            padding=(16, 14),
            auto_height=False,
            height=355,
        )
        self.content_card.pack(fill="both", expand=True, pady=(0, 12))

        footer = tk.Frame(shell, bg=COLORS["bg_app"])
        footer.pack(fill="x")

        self.prev_btn = RoundedButton(
            footer,
            text="Anterior",
            command=self._prev_step,
            radius=9,
            height=34,
            width=105,
            font=FONTS["body_bold"],
            parent_bg=COLORS["bg_app"],
        )
        self.prev_btn.pack(side="left")

        self.cancel_btn = RoundedButton(
            footer,
            text="Cancelar",
            command=self._close,
            radius=9,
            height=34,
            width=96,
            font=FONTS["body"],
            parent_bg=COLORS["bg_app"],
        )
        self.cancel_btn.pack(side="right", padx=(8, 0))

        self.next_btn = RoundedButton(
            footer,
            text="Siguiente",
            command=self._next_step,
            radius=9,
            height=34,
            width=140,
            font=FONTS["body_bold"],
            bg_normal=COLORS["accent_cyan"],
            bg_hover=COLORS["accent_cyan_hover"],
            fg_normal=COLORS["bg_app"],
            border_color=COLORS["accent_cyan"],
            parent_bg=COLORS["bg_app"],
        )
        self.next_btn.pack(side="right")

    def _clear_content(self) -> None:
        for child in self.content_card.body.winfo_children():
            child.destroy()

    def _render_step(self) -> None:
        self._clear_content()
        self.step_badge.set_badge(f"PASO {self._step} / 3")
        self.prev_btn.set_disabled(self._step <= 1)

        if self._step == 1:
            self.next_btn.set_text("Siguiente: Buscar Resonancia")
            self._build_step_1(self.content_card.body)
        elif self._step == 2:
            self.next_btn.set_text("Siguiente: Confirmar")
            self._build_step_2(self.content_card.body)
        else:
            self.next_btn.set_text("Confirmar y Guardar")
            self._build_step_3(self.content_card.body)

    def _build_step_1(self, body: Any) -> None:
        tk.Label(
            body,
            text="1. Verificación de Ruido Rosa y Protección Sub-graves (HPF)",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
            anchor="w",
        ).pack(fill="x", pady=(0, 8))

        is_hp = str(self.speaker.get("deviceClass") or "") == "headphone"
        dev_label = "Audífono activo" if is_hp else "Bocina activa"
        tk.Label(
            body,
            text=(
                f"{dev_label}: {self.speaker.get('model_name', 'Equipo')}\n"
                f"El Filtro Paso Alto protege el transductor cortando debajo de {self.hpf_hz} Hz (24 dB/oct).\n"
                "Reproduce 3 segundos de Ruido Rosa a volumen moderado y verifica balance sin distorsión."
            ),
            bg=COLORS["bg_card"],
            fg=COLORS["text_secondary"],
            font=FONTS["body"],
            justify="left",
            wraplength=540,
            anchor="w",
        ).pack(fill="x", pady=(0, 14))

        self.step1_status_lbl = tk.Label(
            body,
            text="Consejo: puedes alternar Bypass A/B mientras suena para notar el control del HPF.",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            anchor="w",
            wraplength=540,
        )
        self.step1_status_lbl.pack(fill="x", pady=(0, 12))

        row = tk.Frame(body, bg=COLORS["bg_card"])
        row.pack(fill="x")

        self.step1_pink_btn = RoundedButton(
            row,
            text="Reproducir Ruido Rosa (3 s)",
            command=self._play_pink_noise,
            radius=10,
            height=36,
            width=220,
            font=get_font("body_bold"),
            bg_normal=COLORS["accent_cyan_bg"],
            bg_hover="#163E5B",
            fg_normal=COLORS["accent_cyan"],
            border_color="#1A4463",
            parent_bg=COLORS["bg_card"],
        )
        self.step1_pink_btn.pack(side="left", padx=(0, 10))

        if self.on_toggle_bypass is not None:
            RoundedButton(
                row,
                text="Alternar EQ / Bypass",
                command=self.on_toggle_bypass,
                radius=10,
                height=36,
                width=170,
                font=get_font("small_bold"),
                parent_bg=COLORS["bg_card"],
            ).pack(side="left")

    def _build_step_2(self, body: Any) -> None:
        tk.Label(
            body,
            text="2. Buscador de Resonancias de Gabinete (Tono Sinusoidal)",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        tk.Label(
            body,
            text=(
                "Activa el tono y desliza la frecuencia hasta escuchar un zumbido o vibración exagerada del plástico; "
                "luego agrega un filtro Notch estrecho para atenuarla."
            ),
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            justify="left",
            wraplength=540,
            anchor="w",
        ).pack(fill="x", pady=(0, 10))

        # Botones de pistas rápidas (notchHintsHz)
        hint_row = tk.Frame(body, bg=COLORS["bg_card"])
        hint_row.pack(fill="x", pady=(0, 8))
        tk.Label(
            hint_row,
            text="Zonas frecuentes:",
            bg=COLORS["bg_card"],
            fg=COLORS["text_secondary"],
            font=FONTS["small"],
        ).pack(side="left", padx=(0, 8))
        for hz in self._hints:
            RoundedButton(
                hint_row,
                text=f"{int(round(hz))} Hz",
                command=lambda f=hz: self._set_frequency(f),
                radius=8,
                height=26,
                width=74,
                font=FONTS["mono_small"],
                parent_bg=COLORS["bg_card"],
            ).pack(side="left", padx=(0, 6))

        freq_hdr = tk.Frame(body, bg=COLORS["bg_card"])
        freq_hdr.pack(fill="x", pady=(4, 0))
        tk.Label(freq_hdr, text="Frecuencia de barrido:", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small"]).pack(side="left")
        self.freq_val_lbl = tk.Label(freq_hdr, text=f"{int(round(self._freq_hz))} Hz", bg=COLORS["bg_card"], fg=COLORS["accent_cyan"], font=FONTS["mono_val"])
        self.freq_val_lbl.pack(side="right")

        is_hp = str(self.speaker.get("deviceClass") or "") == "headphone"
        self.freq_slider = ModernSlider(
            body,
            orient="horizontal",
            min_val=40.0,
            max_val=9000.0 if is_hp else 4000.0,
            step=5.0,
            wheel_step=5.0,
            value=self._freq_hz,
            height=26,
            command=self._on_freq_slider,
            value_formatter=lambda v: f"{int(round(v))} Hz",
            parent_bg=COLORS["bg_card"],
        )
        self.freq_slider.pack(fill="x", pady=(2, 8))

        notch_row = tk.Frame(body, bg=COLORS["bg_card"])
        notch_row.pack(fill="x", pady=(2, 10))
        notch_row.columnconfigure(0, weight=1)
        notch_row.columnconfigure(1, weight=1)

        cut_col = tk.Frame(notch_row, bg=COLORS["bg_card"])
        cut_col.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        cut_hdr = tk.Frame(cut_col, bg=COLORS["bg_card"])
        cut_hdr.pack(fill="x")
        tk.Label(cut_hdr, text="Atenuación Notch:", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small"]).pack(side="left")
        self.cut_val_lbl = tk.Label(cut_hdr, text=f"{self._cut_db:.1f} dB", bg=COLORS["bg_card"], fg=COLORS["accent_rose_text"], font=FONTS["mono_bold"])
        self.cut_val_lbl.pack(side="right")
        self.cut_slider = ModernSlider(
            cut_col,
            orient="horizontal",
            min_val=-12.0,
            max_val=-0.5,
            step=0.5,
            value=self._cut_db,
            height=24,
            active_color=COLORS["accent_rose"],
            command=self._on_cut_slider,
            value_formatter=lambda v: f"{v:.1f} dB",
            parent_bg=COLORS["bg_card"],
        )
        self.cut_slider.pack(fill="x")

        q_col = tk.Frame(notch_row, bg=COLORS["bg_card"])
        q_col.grid(row=0, column=1, sticky="ew", padx=(8, 0))
        q_hdr = tk.Frame(q_col, bg=COLORS["bg_card"])
        q_hdr.pack(fill="x")
        tk.Label(q_hdr, text="Ancho Q (precisión):", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small"]).pack(side="left")
        self.q_val_lbl = tk.Label(q_hdr, text=f"Q {self._q_val:.1f}", bg=COLORS["bg_card"], fg=COLORS["accent_cyan"], font=FONTS["mono_bold"])
        self.q_val_lbl.pack(side="right")
        self.q_slider = ModernSlider(
            q_col,
            orient="horizontal",
            min_val=2.0,
            max_val=14.0,
            step=0.5,
            value=self._q_val,
            height=24,
            command=self._on_q_slider,
            value_formatter=lambda v: f"Q {v:.1f}",
            parent_bg=COLORS["bg_card"],
        )
        self.q_slider.pack(fill="x")

        ctrl_row = tk.Frame(body, bg=COLORS["bg_card"])
        ctrl_row.pack(fill="x", pady=(6, 6))

        self.tone_btn = RoundedButton(
            ctrl_row,
            text="Detener Tono" if self._tone_running else "Reproducir Tono de Barrido",
            command=self._toggle_tone,
            radius=9,
            height=32,
            width=215,
            font=get_font("small_bold"),
            bg_normal=COLORS["accent_amber"] if self._tone_running else COLORS["bg_control"],
            fg_normal=COLORS["bg_app"] if self._tone_running else COLORS["text_primary"],
            parent_bg=COLORS["bg_card"],
        )
        self.tone_btn.pack(side="left", padx=(0, 8))

        RoundedButton(
            ctrl_row,
            text="Agregar Notch Aquí",
            command=self._add_current_notch,
            radius=9,
            height=32,
            width=155,
            font=get_font("small_bold"),
            bg_normal=COLORS["accent_rose_bg"],
            bg_hover="#4A172F",
            fg_normal=COLORS["accent_rose_text"],
            border_color="#531C34",
            parent_bg=COLORS["bg_card"],
        ).pack(side="left")

        self.step2_summary_lbl = tk.Label(
            body,
            text=self._format_notches_summary(),
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["mono_small"],
            anchor="w",
        )
        self.step2_summary_lbl.pack(fill="x", pady=(4, 0))

    def _build_step_3(self, body: Any) -> None:
        self._stop_tone()
        tk.Label(
            body,
            text="3. Confirmar Filtros Notch y Comprobación Final",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["h2"],
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        tk.Label(
            body,
            text="Revisa los filtros Notch que neutralizan resonancias del gabinete antes de guardarlos (máx. 4).",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            anchor="w",
        ).pack(fill="x", pady=(0, 10))

        list_box = tk.Frame(body, bg=COLORS["bg_card"])
        list_box.pack(fill="both", expand=True, pady=(0, 10))

        if not self.notches:
            tk.Label(
                list_box,
                text="Sin filtros Notch agregados. Puedes regresar al Paso 2 para añadir uno o guardar limpio.",
                bg=COLORS["bg_card"],
                fg=COLORS["text_secondary"],
                font=FONTS["body"],
                anchor="w",
            ).pack(fill="x", pady=12)
        else:
            for idx, nf in enumerate(self.notches):
                row = tk.Frame(list_box, bg=COLORS["bg_control"], padx=10, pady=6)
                row.pack(fill="x", pady=3)
                tk.Label(
                    row,
                    text=f"Notch {idx + 1}: {nf['fc']:.0f} Hz   |   Ganancia {nf['gain_db']:+.1f} dB   |   Q {nf['q']:.1f}",
                    bg=COLORS["bg_control"],
                    fg=COLORS["text_primary"],
                    font=FONTS["mono_small"],
                ).pack(side="left")
                RoundedButton(
                    row,
                    text="Quitar",
                    command=lambda i=idx: self._remove_notch(i),
                    radius=7,
                    height=24,
                    width=68,
                    font=FONTS["small"],
                    parent_bg=COLORS["bg_control"],
                ).pack(side="right")

        self.step1_status_lbl = tk.Label(
            body,
            text="",
            bg=COLORS["bg_card"],
            fg=COLORS["accent_cyan"],
            font=FONTS["small"],
            anchor="w",
        )
        self.step1_status_lbl.pack(fill="x")

        RoundedButton(
            body,
            text="Probar Ruido Rosa con esta calibración",
            command=self._play_pink_noise,
            radius=9,
            height=32,
            width=260,
            font=get_font("small_bold"),
            bg_normal=COLORS["accent_cyan_bg"],
            fg_normal=COLORS["accent_cyan"],
            border_color="#1A4463",
            parent_bg=COLORS["bg_card"],
        ).pack(anchor="w", pady=(6, 0))

    def _format_notches_summary(self) -> str:
        if not self.notches:
            return "Filtros activos: ninguno (0/4)"
        items = ", ".join(f"{n['fc']:.0f}Hz ({n['gain_db']:+.1f}dB)" for n in self.notches)
        return f"Filtros activos ({len(self.notches)}/{MAX_NOTCH_FILTERS}): {items}"

    def _set_frequency(self, hz: float) -> None:
        self._freq_hz = float(hz)
        if hasattr(self, "freq_slider"):
            self.freq_slider.set(self._freq_hz)
        if hasattr(self, "freq_val_lbl"):
            self.freq_val_lbl.configure(text=f"{int(round(self._freq_hz))} Hz")
        if self._tone_running:
            self.audio_engine.set_resonance_frequency(self._freq_hz)

    def _on_freq_slider(self, val: float) -> None:
        self._freq_hz = float(val)
        if hasattr(self, "freq_val_lbl"):
            self.freq_val_lbl.configure(text=f"{int(round(val))} Hz")
        if self._tone_running:
            self.audio_engine.set_resonance_frequency(self._freq_hz)

    def _on_cut_slider(self, val: float) -> None:
        self._cut_db = round_to_half_db(val)
        if hasattr(self, "cut_val_lbl"):
            self.cut_val_lbl.configure(text=f"{self._cut_db:.1f} dB")

    def _on_q_slider(self, val: float) -> None:
        self._q_val = round(float(val), 1)
        if hasattr(self, "q_val_lbl"):
            self.q_val_lbl.configure(text=f"Q {self._q_val:.1f}")

    def _toggle_tone(self) -> None:
        if self._tone_running:
            self._stop_tone()
        else:
            ok = self.audio_engine.start_resonance_tone(freq_hz=self._freq_hz)
            self._tone_running = bool(ok)
        if hasattr(self, "tone_btn") and self.tone_btn.winfo_exists():
            self.tone_btn.set_text("Detener Tono" if self._tone_running else "Reproducir Tono de Barrido")
            self.tone_btn.set_palette(
                bg_normal=COLORS["accent_amber"] if self._tone_running else COLORS["bg_control"],
                fg_normal=COLORS["bg_app"] if self._tone_running else COLORS["text_primary"],
            )

    def _stop_tone(self) -> None:
        if self._tone_running:
            self._tone_running = False
            self.audio_engine.stop_resonance_tone()

    def _add_current_notch(self) -> None:
        self.notches = merge_notch_filters(
            self.notches,
            {"fc": self._freq_hz, "gain_db": self._cut_db, "q": self._q_val},
            max_count=MAX_NOTCH_FILTERS,
        )
        self.on_apply_notches(list(self.notches))
        if hasattr(self, "step2_summary_lbl"):
            self.step2_summary_lbl.configure(text=self._format_notches_summary())

    def _remove_notch(self, idx: int) -> None:
        if 0 <= idx < len(self.notches):
            self.notches.pop(idx)
            self.on_apply_notches(list(self.notches))
            self._render_step()

    def _play_pink_noise(self) -> None:
        self._stop_tone()

        def _done(_ok: bool, msg: str) -> None:
            def _update() -> None:
                if hasattr(self, "step1_status_lbl") and self.step1_status_lbl.winfo_exists():
                    self.step1_status_lbl.configure(text=msg)

            try:
                self.dlg.after(0, _update)
            except Exception:
                pass

        self.audio_engine.play_pink_noise_test(duration_sec=3.0, on_finish=_done)

    def _prev_step(self) -> None:
        if self._step > 1:
            self._stop_tone()
            self._step -= 1
            self._render_step()

    def _next_step(self) -> None:
        self._stop_tone()
        if self._step < 3:
            self._step += 1
            self._render_step()
        else:
            self.on_apply_notches(list(self.notches))
            self._close()

    def _close(self) -> None:
        self._stop_tone()
        try:
            self.dlg.grab_release()
        except Exception:
            pass
        try:
            self.dlg.destroy()
        except Exception:
            pass
