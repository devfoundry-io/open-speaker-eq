"""
Monitor acústico vectorial en tiempo real v2.0 (20 Hz – 20 kHz, -15 dB a +15 dB).

Incluye:
  - Rejilla logarítmica OLED Fluent Dark y relleno degradado en capas bajo la curva activa.
  - Analizador de Espectro RTA FFT en vivo (32 bandas con Peak Hold) en capa Canvas
    separada ('rta_layer') y puesta a 0 % CPU cuando la ventana está oculta o minimizada.
  - Puntos interactivos arrastrables para las 10 bandas ISO (clic/arrastre + doble clic 0 dB).
  - Marcadores de Filtros Notch de resonancias de gabinete, corte HPF 24 dB/oct, Pre-Ganancia
    y comparador dual A/B en línea ámbar discontinua.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Sequence

try:
    import tkinter as tk

    TK_AVAILABLE = True
except ImportError:  # pragma: no cover - entorno CLI sin python3-tk
    TK_AVAILABLE = False
    tk = None  # type: ignore[assignment]

from core.eq_calculator import (
    ISO_BANDS_HZ,
    clamp,
    evaluate_combined_response_db,
    format_db,
    round_to_half_db,
)
from ui.theme import COLORS, FONTS
from ui.widgets import FloatingTooltip, draw_rounded_rect

_FrameBase: Any = tk.Frame if TK_AVAILABLE and tk is not None else object

MIN_HZ: float = 20.0
MAX_HZ: float = 20000.0
MIN_DB: float = -15.0
MAX_DB: float = 15.0
LOG_SPAN: float = math.log10(MAX_HZ / MIN_HZ)


def _format_freq_short(hz: int | float) -> str:
    val = int(round(hz))
    return f"{val // 1000}k" if val >= 1000 else str(val)


def _truncate_label(text: str, max_len: int) -> str:
    clean = str(text or "").strip()
    if len(clean) <= max_len:
        return clean
    return f"{clean[: max(4, max_len - 1)]}…"


def build_plot_geometry(width: float, height: float) -> dict[str, float]:
    """Calcula la geometría interna del gráfico para trazado e interacción."""
    w = max(320.0, float(width))
    h = max(160.0, float(height))
    pad_left = 44.0
    pad_right = 18.0
    pad_top = 18.0
    pad_bottom = 26.0
    plot_w = max(120.0, w - pad_left - pad_right)
    plot_h = max(80.0, h - pad_top - pad_bottom)
    return {
        "width": w,
        "height": h,
        "pad_left": pad_left,
        "pad_right": pad_right,
        "pad_top": pad_top,
        "pad_bottom": pad_bottom,
        "plot_w": plot_w,
        "plot_h": plot_h,
    }


def freq_to_x(freq_hz: float, geom: dict[str, float]) -> float:
    safe_f = max(MIN_HZ, min(MAX_HZ, float(freq_hz)))
    norm = math.log10(safe_f / MIN_HZ) / LOG_SPAN
    return float(geom["pad_left"]) + norm * float(geom["plot_w"])


def x_to_freq(x: float, geom: dict[str, float]) -> float:
    plot_w = max(1.0, float(geom["plot_w"]))
    norm = max(0.0, min(1.0, (float(x) - float(geom["pad_left"])) / plot_w))
    return MIN_HZ * (10.0 ** (norm * LOG_SPAN))


def db_to_y(db: float, geom: dict[str, float]) -> float:
    clamped = max(MIN_DB, min(MAX_DB, float(db)))
    norm = (MAX_DB - clamped) / (MAX_DB - MIN_DB)
    return float(geom["pad_top"]) + norm * float(geom["plot_h"])


def y_to_db(y: float, geom: dict[str, float]) -> float:
    plot_h = max(1.0, float(geom["plot_h"]))
    norm = max(0.0, min(1.0, (float(y) - float(geom["pad_top"])) / plot_h))
    return MAX_DB - norm * (MAX_DB - MIN_DB)


def nearest_iso_band_handle(
    x: float,
    y: float,
    bands_hz: Sequence[float],
    gains_db: Sequence[float],
    geom: dict[str, float],
    max_dist_px: float = 18.0,
) -> int | None:
    """Devuelve el índice de la banda ISO más cercana dentro del radio de agarre."""
    best_idx: int | None = None
    best_dist = float(max_dist_px)
    for idx, (hz, gain) in enumerate(zip(bands_hz, gains_db)):
        hx = freq_to_x(float(hz), geom)
        hy = db_to_y(float(gain), geom)
        dist = math.hypot(float(x) - hx, float(y) - hy)
        if dist <= best_dist:
            best_dist = dist
            best_idx = idx
    return best_idx


class FrequencyCurveCanvas(_FrameBase):
    """Canvas HiDPI de alto rendimiento para respuesta DSP + RTA FFT en capas."""

    def __init__(
        self,
        master: Any,
        height: int = 240,
        parent_bg: str | None = None,
        on_band_drag: Callable[[int, float], None] | None = None,
        on_band_double_click: Callable[[int], None] | None = None,
    ) -> None:
        bg = parent_bg or COLORS["bg_card"]
        self._visible: bool = True
        self._last_args: dict[str, Any] | None = None
        self._last_rta: dict[str, Any] | None = None
        self._resize_after_id: str | None = None
        self._geom: dict[str, float] = build_plot_geometry(640, height)
        self.on_band_drag = on_band_drag
        self.on_band_double_click = on_band_double_click
        self._drag_band_idx: int | None = None
        self._hover_band_idx: int | None = None

        if not TK_AVAILABLE or tk is None:
            self.canvas = None
            self._tooltip = None
            return

        super().__init__(master, bg=bg, bd=0, highlightthickness=0)
        self.canvas = tk.Canvas(
            self,
            height=height,
            bg=bg,
            highlightthickness=0,
            bd=0,
            cursor="crosshair",
        )
        self.canvas.pack(fill="both", expand=True)
        self._tooltip = FloatingTooltip(self.canvas)

        self.canvas.bind("<Configure>", self._on_resize)
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", self._on_leave)
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Double-Button-1>", self._on_double_click)

    def set_interaction_callbacks(
        self,
        on_band_drag: Callable[[int, float], None] | None = None,
        on_band_double_click: Callable[[int], None] | None = None,
    ) -> None:
        self.on_band_drag = on_band_drag
        self.on_band_double_click = on_band_double_click

    def set_visible(self, visible: bool) -> None:
        """Detiene el repintado cuando la consola está oculta/minimizada (0 % CPU)."""
        new_vis = bool(visible)
        if new_vis == self._visible:
            return
        self._visible = new_vis
        if new_vis and self._last_args is not None:
            self.render(**self._last_args)
            if self._last_rta is not None:
                self.update_rta(self._last_rta)

    def _on_resize(self, _event: Any) -> None:
        if not TK_AVAILABLE or not self._visible:
            return
        if self._resize_after_id is not None:
            try:
                self.after_cancel(self._resize_after_id)
            except Exception:
                pass
        self._resize_after_id = self.after(24, self._redraw_cached)

    def _redraw_cached(self) -> None:
        self._resize_after_id = None
        if self._visible and self._last_args is not None:
            self.render(**self._last_args)
            if self._last_rta is not None:
                self.update_rta(self._last_rta)

    # ------------------------------------------------------------------
    # Interacción directa sobre las 10 bandas del gráfico
    # ------------------------------------------------------------------
    def _current_bands_and_gains(self) -> tuple[list[float], list[float]]:
        if not self._last_args:
            return list(ISO_BANDS_HZ), [0.0] * len(ISO_BANDS_HZ)
        dsp = self._last_args.get("dsp") or {}
        bands = [float(b) for b in (dsp.get("bands_hz") or ISO_BANDS_HZ)]
        gains = [float(g) for g in (dsp.get("final_gains") or [0.0] * len(bands))]
        return bands, gains

    def _on_motion(self, event: Any) -> None:
        if not TK_AVAILABLE or self.canvas is None or self._drag_band_idx is not None:
            return
        bands, gains = self._current_bands_and_gains()
        hit = nearest_iso_band_handle(event.x, event.y, bands, gains, self._geom, max_dist_px=15.0)
        if hit != self._hover_band_idx:
            self._hover_band_idx = hit
            self.canvas.configure(cursor="hand2" if hit is not None else "crosshair")
            if hit is not None and self._tooltip is not None and hasattr(event, "x_root"):
                hz_txt = _format_freq_short(bands[hit])
                self._tooltip.show(f"{hz_txt} Hz: {format_db(gains[hit], signed=True)} dB", event.x_root, event.y_root)
            elif self._tooltip is not None:
                self._tooltip.hide()

    def _on_leave(self, _event: Any) -> None:
        if self._drag_band_idx is None:
            self._hover_band_idx = None
            if self._tooltip is not None:
                self._tooltip.hide()

    def _on_press(self, event: Any) -> None:
        bands, gains = self._current_bands_and_gains()
        hit = nearest_iso_band_handle(event.x, event.y, bands, gains, self._geom, max_dist_px=18.0)
        if hit is not None:
            self._drag_band_idx = hit
            self._apply_drag_at_y(hit, event.y, event)

    def _on_drag(self, event: Any) -> None:
        if self._drag_band_idx is not None:
            self._apply_drag_at_y(self._drag_band_idx, event.y, event)

    def _on_release(self, _event: Any) -> None:
        self._drag_band_idx = None
        if self._tooltip is not None:
            self._tooltip.hide()

    def _on_double_click(self, event: Any) -> None:
        bands, gains = self._current_bands_and_gains()
        hit = nearest_iso_band_handle(event.x, event.y, bands, gains, self._geom, max_dist_px=18.0)
        if hit is not None and self.on_band_double_click is not None:
            self.on_band_double_click(hit)

    def _apply_drag_at_y(self, band_idx: int, y: float, event: Any) -> None:
        gain_db = clamp(round_to_half_db(y_to_db(y, self._geom)), -12.0, 12.0)
        bands, _ = self._current_bands_and_gains()
        if self._tooltip is not None and hasattr(event, "x_root"):
            hz_txt = _format_freq_short(bands[band_idx])
            self._tooltip.show(f"{hz_txt} Hz: {format_db(gain_db, signed=True)} dB", event.x_root, event.y_root)
        if self.on_band_drag is not None:
            self.on_band_drag(band_idx, gain_db)

    # ------------------------------------------------------------------
    # Renderizado de la curva EQ/DSP y capa RTA FFT separada
    # ------------------------------------------------------------------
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

        if not self._visible or not TK_AVAILABLE or self.canvas is None:
            return

        c = self.canvas
        width = max(360, c.winfo_width())
        height = max(190, c.winfo_height())
        geom = build_plot_geometry(width, height)
        self._geom = geom
        pad_left = geom["pad_left"]
        pad_right = geom["pad_right"]
        pad_top = geom["pad_top"]
        plot_w = geom["plot_w"]
        plot_h = geom["plot_h"]

        # Solo redibujamos fondo, rejilla y curva DSP; la capa RTA se preserva o repinta encima del fondo
        c.delete("all")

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
            tags=("bg_layer",),
        )

        # Rejilla horizontal (dB)
        for db in (-12, -6, 0, 6, 12):
            y = db_to_y(float(db), geom)
            c.create_line(
                pad_left,
                y,
                width - pad_right,
                y,
                fill="#2B3950" if db == 0 else "#141D2F",
                width=1.3 if db == 0 else 1.0,
                tags=("grid_layer",),
            )
            label = f"+{db}" if db > 0 else str(db)
            c.create_text(
                pad_left - 8,
                y,
                text=label,
                anchor="e",
                fill=COLORS["text_secondary"] if db == 0 else COLORS["text_muted"],
                font=FONTS["mono_small"],
                tags=("grid_layer",),
            )

        # Marcadores verticales ISO
        for freq_hz in ISO_BANDS_HZ:
            x = freq_to_x(float(freq_hz), geom)
            c.create_line(x, pad_top, x, pad_top + plot_h, fill="#141D2F", width=1.0, tags=("grid_layer",))
            c.create_text(
                x,
                pad_top + plot_h + 7,
                text=_format_freq_short(freq_hz),
                anchor="n",
                fill=COLORS["text_muted"],
                font=FONTS["mono_small"],
                tags=("grid_layer",),
            )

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
            x_hpf_a = freq_to_x(float(dsp.get("hpf_hz", 100)), geom)
            c.create_line(
                x_hpf_a,
                pad_top,
                x_hpf_a,
                pad_top + plot_h,
                fill=COLORS["accent_rose"],
                width=1.4,
                dash=(4, 4),
                tags=("eq_layer",),
            )
            if comparison:
                cmp_hpf = float(comparison["compare_dsp"].get("hpf_hz", 100))
                x_hpf_b = freq_to_x(cmp_hpf, geom)
                c.create_line(
                    x_hpf_b,
                    pad_top,
                    x_hpf_b,
                    pad_top + plot_h,
                    fill=COLORS["accent_amber"],
                    width=1.4,
                    dash=(4, 4),
                    tags=("eq_layer",),
                )
                right_limit = legend_box[0] - 10 if legend_box else width - pad_right - 6
                y_b = pad_top + (20 if abs(x_hpf_a - x_hpf_b) < 96 else 5)
                c.create_text(
                    min(right_limit, x_hpf_a + 6),
                    pad_top + 5,
                    text=f"HPF A: {int(dsp['hpf_hz'])}Hz",
                    anchor="nw",
                    fill=COLORS["accent_rose_text"],
                    font=FONTS["mono_small"],
                    tags=("eq_layer",),
                )
                c.create_text(
                    min(right_limit, x_hpf_b + 6),
                    y_b,
                    text=f"HPF B: {int(cmp_hpf)}Hz",
                    anchor="nw",
                    fill=COLORS["accent_amber_text"],
                    font=FONTS["mono_small"],
                    tags=("eq_layer",),
                )
            else:
                c.create_text(
                    min(width - pad_right - 74, x_hpf_a + 6),
                    pad_top + 5,
                    text=f"HPF {int(dsp['hpf_hz'])} Hz",
                    anchor="nw",
                    fill=COLORS["accent_rose_text"],
                    font=FONTS["mono_small"],
                    tags=("eq_layer",),
                )

        # Línea horizontal Pre-Ganancia segura
        pre_db = float(dsp.get("pre_gain_db", -3.0))
        y_pre = db_to_y(pre_db, geom)
        c.create_line(
            pad_left,
            y_pre,
            width - pad_right,
            y_pre,
            fill=COLORS["accent_green"],
            width=1.1,
            dash=(3, 4),
            tags=("eq_layer",),
        )

        # Curva Biquad combinada (incluye Boundary Gain y Notch)
        num_points = 160
        freqs = [MIN_HZ * ((MAX_HZ / MIN_HZ) ** (i / (num_points - 1))) for i in range(num_points)]
        resp_a = evaluate_combined_response_db(
            freqs,
            dsp,
            hpf_enabled=hpf_enabled,
            bass_db=bass_db,
            treble_db=treble_db,
        )

        zero_y = db_to_y(0.0, geom)
        xs = [freq_to_x(f, geom) for f in freqs]
        ys_a = [db_to_y(db_val, geom) for db_val in resp_a]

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
            c.create_polygon(*poly, fill=layer_color, outline="", tags=("eq_fill",))

        line_coords_a: list[float] = []
        for px, py in zip(xs, ys_a):
            line_coords_a.extend([px, py])

        if comparison:
            resp_b = evaluate_combined_response_db(
                freqs,
                comparison["compare_dsp"],
                hpf_enabled=hpf_enabled,
            )
            line_coords_b: list[float] = []
            for px, db_val in zip(xs, resp_b):
                line_coords_b.extend([px, db_to_y(db_val, geom)])
            c.create_line(
                *line_coords_b,
                fill=COLORS["accent_amber"],
                width=2.2,
                dash=(6, 4),
                smooth=True,
                tags=("eq_layer",),
            )

        c.create_line(
            *line_coords_a,
            fill="#64748B" if bypassed else COLORS["accent_cyan"],
            width=2.6,
            smooth=True,
            tags=("eq_layer",),
        )

        # Marcadores de Filtros Notch activos
        for nf in dsp.get("notch_filters") or []:
            nx = freq_to_x(float(nf.get("fc", 250.0)), geom)
            ny = db_to_y(float(nf.get("gain_db", -3.0)), geom)
            c.create_polygon(
                nx,
                ny - 5.5,
                nx + 5.5,
                ny,
                nx,
                ny + 5.5,
                nx - 5.5,
                ny,
                fill=COLORS["accent_rose"],
                outline=COLORS["text_primary"],
                width=1.2,
                tags=("eq_layer",),
            )
            c.create_text(
                nx,
                ny + 11,
                text=f"N {_format_freq_short(float(nf.get('fc', 250.0)))}",
                anchor="n",
                fill=COLORS["accent_rose_text"],
                font=FONTS["mono_micro"],
                tags=("eq_layer",),
            )

        # Marcador de Guardia Anti-Sibilancia en audífonos
        sib = dsp.get("sibilance_guard") or {}
        if dsp.get("device_class") == "headphone" and sib.get("enabled"):
            sx = freq_to_x(float(sib.get("freq_hz", 6800.0)), geom)
            sy = db_to_y(float(sib.get("cut_db", -3.5)), geom)
            c.create_line(
                sx,
                pad_top,
                sx,
                pad_top + plot_h,
                fill=COLORS["accent_purple"],
                width=1.1,
                dash=(3, 4),
                tags=("eq_layer",),
            )
            c.create_text(
                min(width - pad_right - 64, sx + 5),
                pad_top + 18,
                text=f"De-Ess {_format_freq_short(float(sib.get('freq_hz', 6800.0)))}",
                anchor="nw",
                fill=COLORS["accent_purple_text"],
                font=FONTS["mono_micro"],
                tags=("eq_layer",),
            )

        # Puntos interactivos de control (10 bandas ISO)
        dot_fill = "#94A3B8" if bypassed else COLORS["text_primary"]
        dot_ring = "#475569" if bypassed else COLORS["accent_cyan"]
        for band_hz, gain_db in zip(dsp.get("bands_hz", []), dsp.get("final_gains", [])):
            bx = freq_to_x(float(band_hz), geom)
            by = db_to_y(float(gain_db), geom)
            c.create_oval(
                bx - 4.2,
                by - 4.2,
                bx + 4.2,
                by + 4.2,
                fill=dot_fill,
                outline=dot_ring,
                width=1.8,
                tags=("eq_layer",),
            )

        # Leyenda flotante de comparación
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
                tags=("eq_layer",),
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
                tags=("eq_layer",),
            )
            c.create_text(
                bx + 30,
                row1_y,
                text=label_a,
                anchor="w",
                fill=COLORS["text_primary"],
                font=FONTS["mono_small"],
                tags=("eq_layer",),
            )
            c.create_line(
                bx + 10,
                row2_y,
                bx + 24,
                row2_y,
                fill=COLORS["accent_amber"],
                width=2.1,
                dash=(4, 3),
                tags=("eq_layer",),
            )
            c.create_text(
                bx + 30,
                row2_y,
                text=label_b,
                anchor="w",
                fill=COLORS["accent_amber_text"],
                font=FONTS["mono_small"],
                tags=("eq_layer",),
            )

        if self._last_rta is not None:
            self.update_rta(self._last_rta)

    def update_rta(self, rta_snapshot: dict[str, Any] | None) -> None:
        """
        Actualiza únicamente la capa 'rta_layer' (barras FFT + peak hold) sin recalcular
        la curva Biquad ni limpiar el resto del lienzo.
        """
        self._last_rta = rta_snapshot
        if not self._visible or not TK_AVAILABLE or self.canvas is None:
            return

        c = self.canvas
        c.delete("rta_layer")

        if not rta_snapshot or not rta_snapshot.get("active"):
            return

        freqs = rta_snapshot.get("freqs_hz") or []
        levels = rta_snapshot.get("levels_db") or []
        peaks = rta_snapshot.get("peaks_db") or []
        if not freqs or len(freqs) != len(levels):
            return

        geom = self._geom
        bottom_y = geom["pad_top"] + geom["plot_h"]
        max_bar_h = geom["plot_h"] * 0.92
        bar_half_w = max(2.0, min(6.5, (geom["plot_w"] / max(1, len(freqs))) * 0.34))

        for idx, (hz, lvl_db) in enumerate(zip(freqs, levels)):
            cx = freq_to_x(float(hz), geom)
            norm = clamp((float(lvl_db) + 72.0) / 72.0, 0.0, 1.0)
            bar_h = norm * max_bar_h
            if bar_h >= 2.0:
                bar_color = COLORS["rta_bar_mid"] if norm > 0.55 else COLORS["rta_bar"]
                c.create_rectangle(
                    cx - bar_half_w,
                    bottom_y - bar_h,
                    cx + bar_half_w,
                    bottom_y,
                    fill=bar_color,
                    outline="",
                    tags=("rta_layer",),
                )

            if idx < len(peaks):
                p_norm = clamp((float(peaks[idx]) + 72.0) / 72.0, 0.0, 1.0)
                if p_norm > 0.05:
                    py = bottom_y - p_norm * max_bar_h
                    c.create_line(
                        cx - bar_half_w,
                        py,
                        cx + bar_half_w,
                        py,
                        fill=COLORS["rta_peak"],
                        width=1.4,
                        tags=("rta_layer",),
                    )

        # Orden estricto de capas: fondo -> relleno EQ -> RTA FFT -> rejilla -> curva EQ
        try:
            c.tag_raise("rta_layer", "eq_fill")
            c.tag_lower("rta_layer", "grid_layer")
            c.tag_raise("eq_layer")
        except Exception:
            pass
