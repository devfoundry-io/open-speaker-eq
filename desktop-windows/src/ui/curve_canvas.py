"""
Monitor acústico vectorial en tiempo real (20 Hz – 20 kHz, -15 dB a +15 dB).
Renderiza rejilla logarítmica sutil, relleno degradado en capas bajo la curva activa,
caída del Filtro Paso Alto (24 dB/oct), Pre-Ganancia segura y comparador dual ámbar.
"""

from __future__ import annotations

import math
import tkinter as tk
from typing import Any

from core.eq_calculator import evaluate_combined_response_db
from ui.theme import COLORS, FONTS
from ui.widgets import draw_rounded_rect


def _format_freq_short(hz: int) -> str:
    return f"{hz // 1000}k" if hz >= 1000 else str(hz)


def _truncate_label(text: str, max_len: int) -> str:
    clean = str(text or "").strip()
    if len(clean) <= max_len:
        return clean
    return f"{clean[: max(4, max_len - 1)]}…"


class FrequencyCurveCanvas(tk.Frame):
    """Canvas HiDPI de alto rendimiento para respuesta de frecuencia en vivo."""

    def __init__(self, master: tk.Misc, height: int = 260, parent_bg: str | None = None) -> None:
        bg = parent_bg or COLORS["bg_card"]
        super().__init__(master, bg=bg, bd=0, highlightthickness=0)
        self.canvas = tk.Canvas(
            self,
            height=height,
            bg=bg,
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)

        self._last_args: dict[str, Any] | None = None
        self._resize_after_id: str | None = None
        self.canvas.bind("<Configure>", self._on_resize)

    def _on_resize(self, _event: tk.Event) -> None:
        if self._resize_after_id is not None:
            try:
                self.after_cancel(self._resize_after_id)
            except tk.TclError:
                pass
        self._resize_after_id = self.after(24, self._redraw_cached)

    def _redraw_cached(self) -> None:
        self._resize_after_id = None
        if self._last_args is not None:
            self.render(**self._last_args)

    def render(
        self,
        dsp: dict[str, Any],
        active_name: str,
        hpf_enabled: bool = True,
        bypassed: bool = False,
        bass_db: float = 0.0,
        treble_db: float = 0.0,
        comparison: dict[str, Any] | None = None,
    ) -> None:
        self._last_args = {
            "dsp": dsp,
            "active_name": active_name,
            "hpf_enabled": hpf_enabled,
            "bypassed": bypassed,
            "bass_db": bass_db,
            "treble_db": treble_db,
            "comparison": comparison,
        }

        c = self.canvas
        width = max(360, c.winfo_width())
        height = max(190, c.winfo_height())
        c.delete("all")

        # Fondo redondeado interior del osciloscopio
        draw_rounded_rect(
            c,
            0.5,
            0.5,
            width - 1.5,
            height - 1.5,
            radius=12,
            fill=COLORS["bg_canvas"],
            outline=COLORS["border_subtle"],
            width=1.0,
        )

        pad_left = 44
        pad_right = 18
        pad_top = 18
        pad_bottom = 26
        plot_w = max(120, width - pad_left - pad_right)
        plot_h = max(80, height - pad_top - pad_bottom)

        min_hz = 20.0
        max_hz = 20000.0
        min_db = -15.0
        max_db = 15.0
        log_span = math.log10(max_hz / min_hz)

        def freq_to_x(f: float) -> float:
            safe_f = max(min_hz, min(max_hz, f))
            norm = math.log10(safe_f / min_hz) / log_span
            return pad_left + norm * plot_w

        def db_to_y(db: float) -> float:
            clamped = max(min_db, min(max_db, db))
            norm = (max_db - clamped) / (max_db - min_db)
            return pad_top + norm * plot_h

        # Rejilla horizontal (dB)
        for db in (-12, -6, 0, 6, 12):
            y = db_to_y(float(db))
            c.create_line(
                pad_left,
                y,
                width - pad_right,
                y,
                fill="#2B3950" if db == 0 else "#141D2F",
                width=1.3 if db == 0 else 1.0,
            )
            label = f"+{db}" if db > 0 else str(db)
            c.create_text(
                pad_left - 8,
                y,
                text=label,
                anchor=tk.E,
                fill=COLORS["text_secondary"] if db == 0 else COLORS["text_muted"],
                font=FONTS["mono_small"],
            )

        # Marcadores verticales ISO
        for freq_hz in (31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000):
            x = freq_to_x(float(freq_hz))
            c.create_line(x, pad_top, x, pad_top + plot_h, fill="#141D2F", width=1.0)
            c.create_text(
                x,
                pad_top + plot_h + 7,
                text=_format_freq_short(freq_hz),
                anchor=tk.N,
                fill=COLORS["text_muted"],
                font=FONTS["mono_small"],
            )

        # Geometría de leyenda para comparación
        is_narrow = width < 560
        legend_box: tuple[float, float, float, float] | None = None
        label_a = ""
        label_b = ""
        if comparison:
            max_chars = 16 if is_narrow else 28
            label_a = f"A: {_truncate_label(active_name, max_chars)}"
            label_b = f"B: {_truncate_label(comparison['compare_speaker']['model_name'], max_chars)}"
            box_w = min(plot_w * 0.44, max(len(label_a), len(label_b)) * 6.8 + 42)
            box_h = 42.0
            box_x = width - pad_right - box_w - 8
            box_y = pad_top + 6
            legend_box = (box_x, box_y, box_w, box_h)

        # Marcadores HPF
        if hpf_enabled:
            x_hpf_a = freq_to_x(float(dsp.get("hpf_hz", 100)))
            c.create_line(
                x_hpf_a,
                pad_top,
                x_hpf_a,
                pad_top + plot_h,
                fill=COLORS["accent_rose"],
                width=1.4,
                dash=(4, 4),
            )
            if comparison:
                cmp_hpf = float(comparison["compare_dsp"].get("hpf_hz", 100))
                x_hpf_b = freq_to_x(cmp_hpf)
                c.create_line(
                    x_hpf_b,
                    pad_top,
                    x_hpf_b,
                    pad_top + plot_h,
                    fill=COLORS["accent_amber"],
                    width=1.4,
                    dash=(4, 4),
                )
                right_limit = legend_box[0] - 10 if legend_box else width - pad_right - 6
                txt_a = f"HPF A: {int(dsp['hpf_hz'])}Hz"
                txt_b = f"HPF B: {int(cmp_hpf)}Hz"
                y_b = pad_top + (20 if abs(x_hpf_a - x_hpf_b) < 96 else 5)
                c.create_text(
                    min(right_limit, x_hpf_a + 6),
                    pad_top + 5,
                    text=txt_a,
                    anchor=tk.NW,
                    fill=COLORS["accent_rose_text"],
                    font=FONTS["mono_small"],
                )
                c.create_text(
                    min(right_limit, x_hpf_b + 6),
                    y_b,
                    text=txt_b,
                    anchor=tk.NW,
                    fill=COLORS["accent_amber_text"],
                    font=FONTS["mono_small"],
                )
            else:
                c.create_text(
                    min(width - pad_right - 74, x_hpf_a + 6),
                    pad_top + 5,
                    text=f"HPF {int(dsp['hpf_hz'])} Hz",
                    anchor=tk.NW,
                    fill=COLORS["accent_rose_text"],
                    font=FONTS["mono_small"],
                )

        # Línea horizontal Pre-Ganancia segura
        pre_db = float(dsp.get("pre_gain_db", -3.0))
        y_pre = db_to_y(pre_db)
        c.create_line(
            pad_left,
            y_pre,
            width - pad_right,
            y_pre,
            fill=COLORS["accent_green"],
            width=1.1,
            dash=(3, 4),
        )

        # Muestreo logarítmico de alta resolución
        num_points = 160
        freqs = [min_hz * ((max_hz / min_hz) ** (i / (num_points - 1))) for i in range(num_points)]
        resp_a = evaluate_combined_response_db(
            freqs,
            dsp,
            hpf_enabled=hpf_enabled,
            bass_db=bass_db,
            treble_db=treble_db,
        )

        # Relleno degradado en capas suaves hacia la línea de 0 dB
        zero_y = db_to_y(0.0)
        xs = [freq_to_x(f) for f in freqs]
        ys_a = [db_to_y(db_val) for db_val in resp_a]

        if bypassed:
            grad_layers = [(1.0, "#121A2B")]
        else:
            grad_layers = [
                (1.00, "#0C2134"),
                (0.66, "#0F2F49"),
                (0.35, "#123C5D"),
            ]

        for factor, layer_color in grad_layers:
            poly: list[float] = []
            for px, py in zip(xs, ys_a):
                blend_y = zero_y + (py - zero_y) * factor
                poly.extend([px, blend_y])
            poly.extend([xs[-1], zero_y, xs[0], zero_y])
            c.create_polygon(*poly, fill=layer_color, outline="")

        line_coords_a: list[float] = []
        for px, py in zip(xs, ys_a):
            line_coords_a.extend([px, py])

        # Curva comparada (B) discontinua ámbar
        if comparison:
            resp_b = evaluate_combined_response_db(
                freqs,
                comparison["compare_dsp"],
                hpf_enabled=hpf_enabled,
            )
            line_coords_b: list[float] = []
            for px, db_val in zip(xs, resp_b):
                line_coords_b.extend([px, db_to_y(db_val)])
            c.create_line(
                *line_coords_b,
                fill=COLORS["accent_amber"],
                width=2.2,
                dash=(6, 4),
                smooth=True,
            )

        # Curva activa (A) sólida cian
        c.create_line(
            *line_coords_a,
            fill="#64748B" if bypassed else COLORS["accent_cyan"],
            width=2.6,
            smooth=True,
        )

        # Puntos de control de las 10 bandas ISO
        dot_fill = "#94A3B8" if bypassed else COLORS["text_primary"]
        dot_ring = "#475569" if bypassed else COLORS["accent_cyan"]
        for band_hz, gain_db in zip(dsp.get("bands_hz", []), dsp.get("final_gains", [])):
            bx = freq_to_x(float(band_hz))
            by = db_to_y(float(gain_db))
            c.create_oval(
                bx - 3.8,
                by - 3.8,
                bx + 3.8,
                by + 3.8,
                fill=dot_fill,
                outline=dot_ring,
                width=1.6,
            )

        # Leyenda flotante redondeada si hay comparación activa
        if comparison and legend_box:
            bx, by, bw, bh = legend_box
            draw_rounded_rect(
                c,
                bx,
                by,
                bx + bw,
                by + bh,
                radius=9,
                fill=COLORS["bg_app"],
                outline=COLORS["border_subtle"],
                width=1.0,
            )
            row1_y = by + 13
            row2_y = by + 29
            c.create_line(
                bx + 10,
                row1_y,
                bx + 24,
                row1_y,
                fill="#64748B" if bypassed else COLORS["accent_cyan"],
                width=2.4,
            )
            c.create_text(
                bx + 30,
                row1_y,
                text=label_a,
                anchor=tk.W,
                fill=COLORS["text_primary"],
                font=FONTS["mono_small"],
            )
            c.create_line(
                bx + 10,
                row2_y,
                bx + 24,
                row2_y,
                fill=COLORS["accent_amber"],
                width=2.1,
                dash=(4, 3),
            )
            c.create_text(
                bx + 30,
                row2_y,
                text=label_b,
                anchor=tk.W,
                fill=COLORS["accent_amber_text"],
                font=FONTS["mono_small"],
            )
