"""
Componentes visuales personalizados con bordes redondeados reales dibujados sobre tk.Canvas.
Permiten eliminar por completo las esquinas cuadradas nativas de Tkinter manteniendo
arranque instantáneo y mínimo consumo de RAM (< 35 MB).
"""

from __future__ import annotations

import tkinter as tk
from typing import Any, Callable, Tuple

from ui.theme import COLORS, FONTS


def _resolve_outer_bg(master: tk.Misc, parent_bg: str | None = None) -> str:
    """Obtiene de forma segura el color de fondo del contenedor padre."""
    if parent_bg:
        return str(parent_bg)
    try:
        bg = master.cget("bg")
        if bg:
            return str(bg)
    except Exception:
        pass
    return COLORS["bg_app"]


def _parse_padding(padding: Any, default_x: int, default_y: int) -> tuple[int, int]:
    """Normaliza parámetros de padding como entero o tupla/lista (px, py)."""
    if isinstance(padding, (tuple, list)):
        if len(padding) >= 2:
            return int(padding[0]), int(padding[1])
        if len(padding) == 1:
            val = int(padding[0])
            return val, val
    elif isinstance(padding, (int, float)):
        val = int(padding)
        return val, val
    return default_x, default_y


def draw_rounded_rect(
    canvas: tk.Canvas,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    radius: float,
    fill: str = "",
    outline: str = "",
    width: float = 1.0,
    tags: str | Tuple[str, ...] = (),
) -> None:
    """Dibuja un rectángulo redondeado nítido usando primitivas nativas sin distorsión."""
    if x1 <= x0 or y1 <= y0:
        return

    r = max(0.0, min(float(radius), (x1 - x0) / 2.0, (y1 - y0) / 2.0))
    d = 2.0 * r

    if fill:
        if r <= 0.5:
            canvas.create_rectangle(x0, y0, x1, y1, fill=fill, outline="", tags=tags)
        else:
            canvas.create_oval(x0, y0, x0 + d, y0 + d, fill=fill, outline="", tags=tags)
            canvas.create_oval(x1 - d, y0, x1, y0 + d, fill=fill, outline="", tags=tags)
            canvas.create_oval(x0, y1 - d, x0 + d, y1, fill=fill, outline="", tags=tags)
            canvas.create_oval(x1 - d, y1 - d, x1, y1, fill=fill, outline="", tags=tags)
            canvas.create_rectangle(x0 + r, y0, x1 - r, y1, fill=fill, outline="", tags=tags)
            canvas.create_rectangle(x0, y0 + r, x1, y1 - r, fill=fill, outline="", tags=tags)

    if outline and width > 0:
        if r <= 0.5:
            canvas.create_rectangle(
                x0, y0, x1, y1, fill="", outline=outline, width=width, tags=tags
            )
        else:
            canvas.create_arc(
                x0, y0, x0 + d, y0 + d, start=90, extent=90, style=tk.ARC, outline=outline, width=width, tags=tags
            )
            canvas.create_arc(
                x1 - d, y0, x1, y0 + d, start=0, extent=90, style=tk.ARC, outline=outline, width=width, tags=tags
            )
            canvas.create_arc(
                x0, y1 - d, x0 + d, y1, start=180, extent=90, style=tk.ARC, outline=outline, width=width, tags=tags
            )
            canvas.create_arc(
                x1 - d, y1 - d, x1, y1, start=270, extent=90, style=tk.ARC, outline=outline, width=width, tags=tags
            )
            canvas.create_line(x0 + r, y0, x1 - r, y0, fill=outline, width=width, tags=tags)
            canvas.create_line(x0 + r, y1, x1 - r, y1, fill=outline, width=width, tags=tags)
            canvas.create_line(x0, y0 + r, x0, y1 - r, fill=outline, width=width, tags=tags)
            canvas.create_line(x1, y0 + r, x1, y1 - r, fill=outline, width=width, tags=tags)


class RoundedCard(tk.Canvas):
    """Contenedor tarjeta con esquinas redondeadas (radius=16), borde 1 px y cuerpo interno."""

    def __init__(
        self,
        master: tk.Misc,
        radius: int = 16,
        fill: str | None = None,
        border_color: str | None = None,
        parent_bg: str | None = None,
        padding: tuple[int, int] | int = (14, 12),
        auto_height: bool = True,
        height: int | None = None,
        width: int | None = None,
        **kwargs: Any,
    ) -> None:
        # Alias retrocompatibles para evitar TypeError
        corner_radius = kwargs.pop("corner_radius", None)
        if corner_radius is not None:
            radius = int(corner_radius)
        bg_alias = kwargs.pop("bg_color", None) or kwargs.pop("bg", None)
        if fill is None and bg_alias is not None:
            fill = str(bg_alias)
        outline_alias = kwargs.pop("outline", None)
        if border_color is None and outline_alias is not None:
            border_color = str(outline_alias)
        self.border_width = float(kwargs.pop("border_width", 1.0))

        padx_alias = kwargs.pop("padx", None)
        pady_alias = kwargs.pop("pady", None)
        pad_x, pad_y = _parse_padding(padding, 14, 12)
        if padx_alias is not None:
            pad_x = int(padx_alias)
        if pady_alias is not None:
            pad_y = int(pady_alias)

        outer_bg = _resolve_outer_bg(master, parent_bg)
        canvas_kwargs: dict[str, Any] = {
            "bg": outer_bg,
            "highlightthickness": 0,
            "bd": 0,
            "height": height if height is not None else 120,
        }
        if width is not None:
            canvas_kwargs["width"] = int(width)

        super().__init__(master, **canvas_kwargs)
        self.radius = int(radius)
        self.fill = fill or COLORS["bg_card"]
        self.border_color = border_color or COLORS["border_subtle"]
        self.pad_x, self.pad_y = pad_x, pad_y
        self.auto_height = auto_height and (height is None)
        self._last_size: tuple[int, int] = (0, 0)

        self.body = tk.Frame(self, bg=self.fill, bd=0, highlightthickness=0)
        self._win_id = self.create_window(
            self.pad_x,
            self.pad_y,
            window=self.body,
            anchor="nw",
        )

        self.bind("<Configure>", self._on_canvas_configure)
        if self.auto_height:
            self.body.bind("<Configure>", self._on_body_configure)

    def _on_body_configure(self, _event: tk.Event) -> None:
        if not self.auto_height:
            return
        req_h = max(32, self.body.winfo_reqheight() + self.pad_y * 2)
        current_h = int(float(self.cget("height")))
        if abs(req_h - current_h) >= 2:
            super().configure(height=req_h)

    def _on_canvas_configure(self, event: tk.Event) -> None:
        w = max(24, int(event.width))
        h = max(24, int(event.height))
        if (w, h) != self._last_size:
            self._last_size = (w, h)
            self._redraw(w, h)

        inner_w = max(10, w - self.pad_x * 2)
        inner_h = max(10, h - self.pad_y * 2)
        self.coords(self._win_id, self.pad_x, self.pad_y)
        self.itemconfigure(self._win_id, width=inner_w, height=inner_h)

    def _redraw(self, w: int, h: int) -> None:
        self.delete("card_bg")
        draw_rounded_rect(
            self,
            0.5,
            0.5,
            w - 1.5,
            h - 1.5,
            radius=self.radius,
            fill=self.fill,
            outline=self.border_color,
            width=self.border_width,
            tags="card_bg",
        )
        self.tag_lower("card_bg")


class RoundedButton(tk.Canvas):
    """
    Botón redondeado moderno con estados reales (normal, hover, active/selected, disabled)
    y tolerancia completa de alias de firma y .configure(...).
    """

    def __init__(
        self,
        master: tk.Misc,
        text: str = "",
        command: Callable[[], None] | None = None,
        radius: int = 10,
        height: int | None = None,
        width: int | None = None,
        font: tuple | None = None,
        bg_normal: str | None = None,
        bg_hover: str | None = None,
        bg_active: str | None = None,
        fg_normal: str | None = None,
        fg_active: str | None = None,
        border_color: str | None = None,
        selected: bool = False,
        disabled: bool = False,
        parent_bg: str | None = None,
        padx: int = 14,
        **kwargs: Any,
    ) -> None:
        # Absorción retrocompatible de alias comunes
        bg_alias = kwargs.pop("bg_color", None) or kwargs.pop("bg", None)
        fg_alias = kwargs.pop("fg_color", None) or kwargs.pop("fg", None)
        hover_alias = kwargs.pop("hover_color", None) or kwargs.pop("hover_bg", None)
        active_bg_alias = kwargs.pop("active_color", None) or kwargs.pop("active_bg", None)
        active_fg_alias = kwargs.pop("active_fg", None)
        outline_alias = kwargs.pop("outline", None)
        corner_alias = kwargs.pop("corner_radius", None)
        padding_alias = kwargs.pop("padding", None)
        state_alias = kwargs.pop("state", None)

        if corner_alias is not None:
            radius = int(corner_alias)

        pad_x, pad_y = _parse_padding(padding_alias, int(padx), 6)
        if padding_alias is None:
            pad_x = int(padx)
            pad_y = 6

        if height is None:
            resolved_height = max(24, 18 + pad_y * 2) if padding_alias is not None else 34
        else:
            resolved_height = int(height)

        if state_alias == "disabled":
            disabled = True

        outer_bg = _resolve_outer_bg(master, parent_bg)
        self.text = str(text)
        self.command = command
        self.radius = int(radius)
        self.font = font or FONTS["body_bold"]
        self.bg_normal = bg_normal or bg_alias or COLORS["bg_control"]
        self.bg_hover = bg_hover or hover_alias or COLORS["bg_control_hover"]
        self.bg_active = bg_active or active_bg_alias or COLORS["accent_cyan"]
        self.fg_normal = fg_normal or fg_alias or COLORS["text_primary"]
        self.fg_active = fg_active or active_fg_alias or COLORS["bg_app"]
        self.border_color = border_color or outline_alias or COLORS["border_subtle"]
        self.selected = bool(selected)
        self.disabled = bool(disabled)
        self._pad_x = pad_x
        self._hovered = False
        self._pressed = False

        init_w = int(width) if width is not None else max(84, int(len(self.text) * 7.6 + pad_x * 2))
        super().__init__(
            master,
            bg=outer_bg,
            width=init_w,
            height=resolved_height,
            highlightthickness=0,
            bd=0,
            cursor="arrow" if self.disabled else "hand2",
        )

        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self._draw()

    def configure(self, cnf: dict[str, Any] | None = None, **kwargs: Any) -> Any:
        merged: dict[str, Any] = {}
        if isinstance(cnf, dict):
            merged.update(cnf)
        merged.update(kwargs)

        if not merged:
            return super().configure()

        redraw_needed = False

        if "text" in merged:
            self.text = str(merged.pop("text"))
            redraw_needed = True
        if "command" in merged:
            self.command = merged.pop("command")
        if "font" in merged:
            self.font = merged.pop("font") or FONTS["body_bold"]
            redraw_needed = True
        if "radius" in merged or "corner_radius" in merged:
            r_val = merged.pop("corner_radius", None)
            if "radius" in merged:
                r_val = merged.pop("radius")
            if r_val is not None:
                self.radius = int(r_val)
                redraw_needed = True

        for key in ("bg_normal", "bg_color", "bg"):
            if key in merged:
                val = merged.pop(key)
                if val is not None:
                    self.bg_normal = str(val)
                    redraw_needed = True

        for key in ("bg_hover", "hover_bg", "hover_color"):
            if key in merged:
                val = merged.pop(key)
                if val is not None:
                    self.bg_hover = str(val)
                    redraw_needed = True

        for key in ("bg_active", "active_bg", "active_color"):
            if key in merged:
                val = merged.pop(key)
                if val is not None:
                    self.bg_active = str(val)
                    redraw_needed = True

        for key in ("fg_normal", "fg_color", "fg"):
            if key in merged:
                val = merged.pop(key)
                if val is not None:
                    self.fg_normal = str(val)
                    redraw_needed = True

        for key in ("fg_active", "active_fg"):
            if key in merged:
                val = merged.pop(key)
                if val is not None:
                    self.fg_active = str(val)
                    redraw_needed = True

        for key in ("border_color", "outline"):
            if key in merged:
                val = merged.pop(key)
                if val is not None:
                    self.border_color = str(val)
                    redraw_needed = True

        if "selected" in merged:
            self.selected = bool(merged.pop("selected"))
            redraw_needed = True

        if "disabled" in merged:
            self.disabled = bool(merged.pop("disabled"))
            merged["cursor"] = "arrow" if self.disabled else "hand2"
            redraw_needed = True

        if "state" in merged:
            st = str(merged.pop("state")).lower()
            self.disabled = st == "disabled"
            merged["cursor"] = "arrow" if self.disabled else "hand2"
            redraw_needed = True

        if "parent_bg" in merged:
            pbg = merged.pop("parent_bg")
            if pbg is not None:
                merged["bg"] = str(pbg)

        merged.pop("padding", None)

        res = super().configure(**merged) if merged else None
        if redraw_needed:
            self._draw()
        return res

    config = configure

    def set_text(self, text: str) -> None:
        self.text = str(text)
        self._draw()

    def set_selected(self, selected: bool) -> None:
        self.selected = bool(selected)
        self._draw()

    def set_disabled(self, disabled: bool) -> None:
        self.disabled = bool(disabled)
        super().configure(cursor="arrow" if self.disabled else "hand2")
        self._draw()

    def set_palette(
        self,
        bg_normal: str | None = None,
        bg_hover: str | None = None,
        bg_active: str | None = None,
        fg_normal: str | None = None,
        fg_active: str | None = None,
        border_color: str | None = None,
    ) -> None:
        if bg_normal is not None:
            self.bg_normal = bg_normal
        if bg_hover is not None:
            self.bg_hover = bg_hover
        if bg_active is not None:
            self.bg_active = bg_active
        if fg_normal is not None:
            self.fg_normal = fg_normal
        if fg_active is not None:
            self.fg_active = fg_active
        if border_color is not None:
            self.border_color = border_color
        self._draw()

    def _on_enter(self, _event: tk.Event) -> None:
        if not self.disabled:
            self._hovered = True
            self._draw()

    def _on_leave(self, _event: tk.Event) -> None:
        self._hovered = False
        self._pressed = False
        self._draw()

    def _on_press(self, _event: tk.Event) -> None:
        if not self.disabled:
            self._pressed = True
            self._draw()

    def _on_release(self, event: tk.Event) -> None:
        was_pressed = self._pressed
        self._pressed = False
        self._draw()
        if was_pressed and not self.disabled and self.command is not None:
            w = self.winfo_width()
            h = self.winfo_height()
            if 0 <= event.x <= w and 0 <= event.y <= h:
                self.command()

    def _draw(self) -> None:
        self.delete("all")
        w = max(24, self.winfo_width() if self.winfo_width() > 1 else int(float(self.cget("width"))))
        h = max(20, self.winfo_height() if self.winfo_height() > 1 else int(float(self.cget("height"))))

        if self.disabled:
            fill = COLORS["bg_input"]
            fg = COLORS["text_muted"]
            border = COLORS["border_subtle"]
        elif self.selected:
            fill = COLORS["accent_cyan_hover"] if self._hovered else self.bg_active
            fg = self.fg_active
            border = fill
        elif self._pressed:
            fill = self.bg_active
            fg = self.fg_active
            border = fill
        elif self._hovered:
            fill = self.bg_hover
            fg = self.fg_normal
            border = COLORS["border_strong"]
        else:
            fill = self.bg_normal
            fg = self.fg_normal
            border = self.border_color

        draw_rounded_rect(
            self,
            0.5,
            0.5,
            w - 1.5,
            h - 1.5,
            radius=self.radius,
            fill=fill,
            outline=border,
            width=1.0,
        )
        self.create_text(
            w / 2.0,
            h / 2.0,
            text=self.text,
            fill=fg,
            font=self.font,
            anchor="center",
        )


class RoundedPillBadge(tk.Canvas):
    """Insignia tipo píldora redondeada (radius=12) para estado DSP, confianza y métricas."""

    def __init__(
        self,
        master: tk.Misc,
        text: str = "",
        bg_pill: str | None = None,
        fg_pill: str | None = None,
        border_color: str | None = None,
        dot_color: str | None = None,
        radius: int = 12,
        height: int = 26,
        min_width: int = 84,
        font: tuple | None = None,
        parent_bg: str | None = None,
        **kwargs: Any,
    ) -> None:
        bg_alias = kwargs.pop("bg_color", None) or kwargs.pop("bg", None)
        fg_alias = kwargs.pop("fg_color", None) or kwargs.pop("fg", None)
        outline_alias = kwargs.pop("outline", None)
        corner_alias = kwargs.pop("corner_radius", None)
        width_alias = kwargs.pop("width", None)
        kwargs.pop("padding", None)

        if corner_alias is not None:
            radius = int(corner_alias)
        if width_alias is not None:
            min_width = max(int(min_width), int(width_alias))

        outer_bg = _resolve_outer_bg(master, parent_bg)
        self.text = str(text)
        self.bg_pill = bg_pill or bg_alias or COLORS["bg_control"]
        self.fg_pill = fg_pill or fg_alias or COLORS["text_secondary"]
        self.border_color = border_color or outline_alias or COLORS["border_subtle"]
        self.dot_color = dot_color
        self.radius = int(radius)
        self.min_width = int(min_width)
        self.font = font or FONTS["mono_small"]

        super().__init__(
            master,
            bg=outer_bg,
            width=self._compute_width(self.text),
            height=int(height),
            highlightthickness=0,
            bd=0,
        )
        self.bind("<Configure>", lambda _e: self._draw())
        self._draw()

    def _compute_width(self, text: str) -> int:
        extra_dot = 14 if self.dot_color else 0
        return max(self.min_width, int(len(text) * 7.1 + 22 + extra_dot))

    def configure(self, cnf: dict[str, Any] | None = None, **kwargs: Any) -> Any:
        merged: dict[str, Any] = {}
        if isinstance(cnf, dict):
            merged.update(cnf)
        merged.update(kwargs)

        if not merged:
            return super().configure()

        redraw_needed = False
        if "text" in merged:
            self.text = str(merged.pop("text"))
            merged.setdefault("width", self._compute_width(self.text))
            redraw_needed = True
        for key in ("bg_pill", "bg_color", "bg"):
            if key in merged:
                val = merged.pop(key)
                if val is not None:
                    self.bg_pill = str(val)
                    redraw_needed = True
        for key in ("fg_pill", "fg_color", "fg"):
            if key in merged:
                val = merged.pop(key)
                if val is not None:
                    self.fg_pill = str(val)
                    redraw_needed = True
        for key in ("border_color", "outline"):
            if key in merged:
                val = merged.pop(key)
                if val is not None:
                    self.border_color = str(val)
                    redraw_needed = True
        if "dot_color" in merged:
            self.dot_color = merged.pop("dot_color")
            redraw_needed = True
        if "parent_bg" in merged:
            pbg = merged.pop("parent_bg")
            if pbg is not None:
                merged["bg"] = str(pbg)

        res = super().configure(**merged) if merged else None
        if redraw_needed:
            self._draw()
        return res

    config = configure

    def set_badge(
        self,
        text: str,
        bg_pill: str | None = None,
        fg_pill: str | None = None,
        border_color: str | None = None,
        dot_color: str | None = None,
    ) -> None:
        self.text = str(text)
        if bg_pill is not None:
            self.bg_pill = bg_pill
        if fg_pill is not None:
            self.fg_pill = fg_pill
        if border_color is not None:
            self.border_color = border_color
        if dot_color is not None:
            self.dot_color = dot_color
        super().configure(width=self._compute_width(self.text))
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        w = max(24, self.winfo_width() if self.winfo_width() > 1 else int(float(self.cget("width"))))
        h = max(18, self.winfo_height() if self.winfo_height() > 1 else int(float(self.cget("height"))))

        draw_rounded_rect(
            self,
            0.5,
            0.5,
            w - 1.5,
            h - 1.5,
            radius=min(self.radius, int(h // 2)),
            fill=self.bg_pill,
            outline=self.border_color,
            width=1.0,
        )

        if self.dot_color:
            cx = 13
            cy = h / 2.0
            self.create_oval(cx - 3.5, cy - 3.5, cx + 3.5, cy + 3.5, fill=self.dot_color, outline="")
            self.create_text(
                23,
                cy,
                text=self.text,
                fill=self.fg_pill,
                font=self.font,
                anchor="w",
            )
        else:
            self.create_text(
                w / 2.0,
                h / 2.0,
                text=self.text,
                fill=self.fg_pill,
                font=self.font,
                anchor="center",
            )


class RoundedEntryBox(tk.Canvas):
    """Campo de entrada de texto alojado dentro de un contenedor redondeado oscuro."""

    def __init__(
        self,
        master: tk.Misc,
        textvariable: tk.StringVar,
        placeholder: str = "",
        radius: int = 10,
        height: int = 34,
        width: int | None = None,
        bg_input: str | None = None,
        border_color: str | None = None,
        parent_bg: str | None = None,
        **kwargs: Any,
    ) -> None:
        bg_alias = kwargs.pop("bg_color", None) or kwargs.pop("bg", None)
        fg_alias = kwargs.pop("fg_color", None) or kwargs.pop("fg", None)
        outline_alias = kwargs.pop("outline", None)
        corner_alias = kwargs.pop("corner_radius", None)
        entry_font = kwargs.pop("font", None) or FONTS["body"]

        if corner_alias is not None:
            radius = int(corner_alias)

        outer_bg = _resolve_outer_bg(master, parent_bg)
        self.bg_input = bg_input or bg_alias or COLORS["bg_input"]
        self.border_color = border_color or outline_alias or COLORS["border_subtle"]
        self.radius = int(radius)
        self._focused = False

        super().__init__(
            master,
            bg=outer_bg,
            height=int(height),
            width=int(width) if width is not None else 180,
            highlightthickness=0,
            bd=0,
        )

        self.entry = tk.Entry(
            self,
            textvariable=textvariable,
            bg=self.bg_input,
            fg=fg_alias or COLORS["text_primary"],
            insertbackground=COLORS["accent_cyan"],
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
            font=entry_font,
        )
        self._win_id = self.create_window(10, float(height) / 2.0, window=self.entry, anchor="w")

        self.placeholder = placeholder
        self._placeholder_active = False
        if placeholder and not textvariable.get():
            self._show_placeholder()

        self.entry.bind("<FocusIn>", self._on_focus_in)
        self.entry.bind("<FocusOut>", self._on_focus_out)
        self.bind("<Configure>", self._on_configure)

    def _show_placeholder(self) -> None:
        self._placeholder_active = True

    def _on_focus_in(self, _e: tk.Event) -> None:
        self._focused = True
        self._draw()

    def _on_focus_out(self, _e: tk.Event) -> None:
        self._focused = False
        self._draw()

    def _on_configure(self, event: tk.Event) -> None:
        w = max(40, int(event.width))
        h = max(24, int(event.height))
        self._draw()
        self.coords(self._win_id, 11, h / 2.0)
        self.itemconfigure(self._win_id, width=max(20, w - 22))

    def _draw(self) -> None:
        self.delete("entry_bg")
        w = max(40, self.winfo_width() if self.winfo_width() > 1 else int(float(self.cget("width"))))
        h = max(24, self.winfo_height() if self.winfo_height() > 1 else int(float(self.cget("height"))))
        border = COLORS["accent_cyan"] if self._focused else self.border_color
        draw_rounded_rect(
            self,
            0.5,
            0.5,
            w - 1.5,
            h - 1.5,
            radius=self.radius,
            fill=self.bg_input,
            outline=border,
            width=1.0,
            tags="entry_bg",
        )
        self.tag_lower("entry_bg")


class ModernSlider(tk.Canvas):
    """
    Deslizador moderno dibujado en tk.Canvas (vertical u horizontal):
      - Pista redondeada con borde sutil.
      - Barra de progreso iluminada en cian (#38BDF8) desde 0 dB (bipolar) o desde el mínimo.
      - Tirador circular limpio con anillo cian al pasar el ratón o arrastrar.
      - Soporte completo para clic directo, arrastre fluido, rueda del ratón y doble clic.
    """

    def __init__(
        self,
        master: tk.Misc,
        orient: str = "horizontal",
        min_val: float = 0.0,
        max_val: float = 100.0,
        step: float = 1.0,
        wheel_step: float | None = None,
        value: float = 0.0,
        bipolar: bool = False,
        width: int | None = None,
        height: int | None = None,
        command: Callable[[float], None] | None = None,
        on_double_click: Callable[[], None] | None = None,
        parent_bg: str | None = None,
        **kwargs: Any,
    ) -> None:
        # Alias comunes
        orient = str(kwargs.pop("orientation", orient))
        if "from_" in kwargs:
            min_val = float(kwargs.pop("from_"))
        if "to" in kwargs:
            max_val = float(kwargs.pop("to"))
        active_color = kwargs.pop("active_color", None) or kwargs.pop("accent_color", None)
        hover_color = kwargs.pop("hover_color", None)
        track_color = kwargs.pop("track_color", None)
        kwargs.pop("corner_radius", None)
        kwargs.pop("radius", None)
        if parent_bg is None:
            parent_bg = kwargs.pop("bg_color", None) or kwargs.pop("bg", None)

        outer_bg = _resolve_outer_bg(master, parent_bg)
        self.orient = orient
        self.min_val = float(min_val)
        self.max_val = float(max_val)
        self.step = max(0.01, float(step))
        self.wheel_step = float(wheel_step) if wheel_step is not None else self.step
        self.bipolar = bool(bipolar)
        self.command = command
        self.on_double_click = on_double_click
        self.accent_color = str(active_color) if active_color else COLORS["accent_cyan"]
        self.accent_hover_color = str(hover_color) if hover_color else COLORS["accent_cyan_hover"]
        self.track_color = str(track_color) if track_color else COLORS["bg_control"]
        self._value = self._snap(float(value))
        self._hovered = False
        self._dragging = False
        self._muted = False

        default_w = 38 if self.orient == "vertical" else 220
        default_h = 180 if self.orient == "vertical" else 28
        super().__init__(
            master,
            bg=outer_bg,
            width=int(width) if width is not None else default_w,
            height=int(height) if height is not None else default_h,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )

        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<MouseWheel>", self._on_wheel)
        self.bind("<Button-4>", lambda ev: self._on_wheel(ev, forced_dir=1))
        self.bind("<Button-5>", lambda ev: self._on_wheel(ev, forced_dir=-1))
        if self.on_double_click is not None:
            self.bind("<Double-Button-1>", lambda _e: self.on_double_click())

        self._draw()

    def _snap(self, raw: float) -> float:
        clamped = max(self.min_val, min(self.max_val, raw))
        snapped = round(clamped / self.step) * self.step
        snapped = max(self.min_val, min(self.max_val, round(snapped, 4)))
        if abs(snapped) < 1e-6:
            return 0.0
        return snapped

    def get(self) -> float:
        return self._value

    def set(self, value: float, trigger: bool = False) -> None:
        new_val = self._snap(value)
        if abs(new_val - self._value) >= 1e-6:
            self._value = new_val
            self._draw()
            if trigger and self.command is not None:
                self.command(self._value)

    set_value = set

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)
        self._draw()

    def _on_enter(self, _e: tk.Event) -> None:
        self._hovered = True
        self._draw()

    def _on_leave(self, _e: tk.Event) -> None:
        self._hovered = False
        if not self._dragging:
            self._draw()

    def _coord_to_value(self, x: float, y: float) -> float:
        w = max(24, self.winfo_width())
        h = max(24, self.winfo_height())
        pad = 11.0
        if self.orient == "vertical":
            span = max(1.0, h - 2.0 * pad)
            norm = 1.0 - max(0.0, min(1.0, (y - pad) / span))
        else:
            span = max(1.0, w - 2.0 * pad)
            norm = max(0.0, min(1.0, (x - pad) / span))
        return self._snap(self.min_val + norm * (self.max_val - self.min_val))

    def _on_press(self, event: tk.Event) -> None:
        self._dragging = True
        self.set(self._coord_to_value(event.x, event.y), trigger=True)
        self._draw()

    def _on_drag(self, event: tk.Event) -> None:
        if self._dragging:
            self.set(self._coord_to_value(event.x, event.y), trigger=True)

    def _on_release(self, _event: tk.Event) -> None:
        self._dragging = False
        self._draw()

    def _on_wheel(self, event: tk.Event, forced_dir: int | None = None) -> str:
        direction = forced_dir if forced_dir is not None else (1 if getattr(event, "delta", 0) > 0 else -1)
        self.set(self._value + direction * self.wheel_step, trigger=True)
        return "break"

    def _draw(self) -> None:
        self.delete("all")
        w = max(24, self.winfo_width() if self.winfo_width() > 1 else int(float(self.cget("width"))))
        h = max(24, self.winfo_height() if self.winfo_height() > 1 else int(float(self.cget("height"))))
        pad = 11.0
        span_val = max(1e-6, self.max_val - self.min_val)
        norm = (self._value - self.min_val) / span_val
        zero_norm = max(0.0, min(1.0, (0.0 - self.min_val) / span_val))

        accent = COLORS["text_muted"] if self._muted else (
            self.accent_hover_color if (self._hovered or self._dragging) else self.accent_color
        )

        if self.orient == "vertical":
            cx = w / 2.0
            track_w = 6.0
            top = pad
            bottom = h - pad
            track_span = max(1.0, bottom - top)

            # Pista completa
            draw_rounded_rect(
                self,
                cx - track_w / 2.0,
                top,
                cx + track_w / 2.0,
                bottom,
                radius=3.0,
                fill=self.track_color,
                outline=COLORS["border_subtle"],
                width=1.0,
            )

            # Línea sutil en 0 dB si es bipolar
            if self.bipolar:
                y0 = bottom - zero_norm * track_span
                self.create_line(cx - 8, y0, cx + 8, y0, fill=COLORS["border_strong"], width=1.0)

            thumb_y = bottom - norm * track_span
            fill_a = (bottom - zero_norm * track_span) if self.bipolar else bottom
            y_lo, y_hi = min(fill_a, thumb_y), max(fill_a, thumb_y)
            if y_hi - y_lo >= 1.5:
                draw_rounded_rect(
                    self,
                    cx - track_w / 2.0,
                    y_lo,
                    cx + track_w / 2.0,
                    y_hi,
                    radius=3.0,
                    fill=accent,
                    outline="",
                )

            r = 8.0 if (self._hovered or self._dragging) else 7.0
            self.create_oval(
                cx - r,
                thumb_y - r,
                cx + r,
                thumb_y + r,
                fill=COLORS["text_primary"],
                outline=accent,
                width=2.5,
            )
        else:
            cy = h / 2.0
            track_h = 6.0
            left = pad
            right = w - pad
            track_span = max(1.0, right - left)

            draw_rounded_rect(
                self,
                left,
                cy - track_h / 2.0,
                right,
                cy + track_h / 2.0,
                radius=3.0,
                fill=self.track_color,
                outline=COLORS["border_subtle"],
                width=1.0,
            )

            thumb_x = left + norm * track_span
            fill_a = (left + zero_norm * track_span) if self.bipolar else left
            x_lo, x_hi = min(fill_a, thumb_x), max(fill_a, thumb_x)
            if x_hi - x_lo >= 1.5:
                draw_rounded_rect(
                    self,
                    x_lo,
                    cy - track_h / 2.0,
                    x_hi,
                    cy + track_h / 2.0,
                    radius=3.0,
                    fill=accent,
                    outline="",
                )

            r = 8.0 if (self._hovered or self._dragging) else 7.0
            self.create_oval(
                thumb_x - r,
                cy - r,
                thumb_x + r,
                cy + r,
                fill=COLORS["text_primary"],
                outline=accent,
                width=2.5,
            )


class RoundedToggle(tk.Canvas):
    """Interruptor tipo Fluent pill switch (activo verde/cian o apagado)."""

    def __init__(
        self,
        master: tk.Misc,
        value: bool = True,
        on_color: str | None = None,
        command: Callable[[bool], None] | None = None,
        parent_bg: str | None = None,
        **kwargs: Any,
    ) -> None:
        if "checked" in kwargs:
            value = bool(kwargs.pop("checked"))
        if "initial" in kwargs:
            value = bool(kwargs.pop("initial"))
        color_alias = kwargs.pop("active_color", None) or kwargs.pop("bg_active", None)
        if parent_bg is None:
            parent_bg = kwargs.pop("bg_color", None) or kwargs.pop("bg", None)

        outer_bg = _resolve_outer_bg(master, parent_bg)
        self._value = bool(value)
        self.on_color = on_color or color_alias or COLORS["accent_cyan"]
        self.command = command
        self._hovered = False

        super().__init__(
            master,
            bg=outer_bg,
            width=44,
            height=24,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<ButtonRelease-1>", self._toggle)
        self._draw()

    def _set_hover(self, hovered: bool) -> None:
        self._hovered = hovered
        self._draw()

    def get(self) -> bool:
        return self._value

    def set(self, value: bool, trigger: bool = False) -> None:
        self._value = bool(value)
        self._draw()
        if trigger and self.command is not None:
            self.command(self._value)

    def _toggle(self, _event: tk.Event) -> None:
        self.set(not self._value, trigger=True)

    def _draw(self) -> None:
        self.delete("all")
        w, h = 44, 24
        if self._value:
            fill = self.on_color
            border = self.on_color
            cx = w - 12
            knob = COLORS["bg_app"]
        else:
            fill = COLORS["bg_control_hover"] if self._hovered else COLORS["bg_input"]
            border = COLORS["border_strong"]
            cx = 12
            knob = COLORS["text_secondary"]

        draw_rounded_rect(self, 1, 1, w - 2, h - 2, radius=11, fill=fill, outline=border, width=1.0)
        self.create_oval(cx - 7, 5, cx + 7, h - 5, fill=knob, outline="")


class RoundedLevelMeter(tk.Canvas):
    """Medidor ligero de nivel y actividad DSP en tiempo real con bordes redondeados."""

    def __init__(
        self,
        master: tk.Misc,
        height: int = 22,
        parent_bg: str | None = None,
        **kwargs: Any,
    ) -> None:
        if parent_bg is None:
            parent_bg = kwargs.pop("bg_color", None) or kwargs.pop("bg", None)
        outer_bg = _resolve_outer_bg(master, parent_bg)
        super().__init__(
            master,
            bg=outer_bg,
            height=int(height),
            highlightthickness=0,
            bd=0,
        )
        self._level = 0.0
        self._rms_db = -60.0
        self._limiter_hit = False
        self._bypassed = False
        self.bind("<Configure>", lambda _e: self._draw())
        self._draw()

    def set_level(
        self,
        peak_linear: float,
        rms_db: float,
        limiter_hit: bool = False,
        bypassed: bool = False,
    ) -> None:
        self._level = max(0.0, min(1.0, float(peak_linear)))
        self._rms_db = max(-60.0, min(0.0, float(rms_db)))
        self._limiter_hit = bool(limiter_hit)
        self._bypassed = bool(bypassed)
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        w = max(80, self.winfo_width() if self.winfo_width() > 1 else 260)
        h = max(18, self.winfo_height() if self.winfo_height() > 1 else 22)

        draw_rounded_rect(
            self,
            0.5,
            0.5,
            w - 1.5,
            h - 1.5,
            radius=8,
            fill=COLORS["bg_input"],
            outline=COLORS["border_subtle"],
            width=1.0,
        )

        bar_pad = 4.0
        bar_w = max(20.0, w - 86.0)
        norm = max(0.0, min(1.0, (self._rms_db + 54.0) / 54.0))
        norm = max(norm, self._level * 0.92)
        fill_w = norm * bar_w

        if fill_w >= 4.0:
            if self._bypassed:
                bar_color = COLORS["accent_amber"]
            elif self._limiter_hit or norm > 0.88:
                bar_color = COLORS["accent_amber"]
            elif norm > 0.62:
                bar_color = COLORS["accent_cyan"]
            else:
                bar_color = COLORS["accent_green"]
            draw_rounded_rect(
                self,
                bar_pad,
                bar_pad,
                bar_pad + fill_w,
                h - bar_pad,
                radius=5,
                fill=bar_color,
                outline="",
            )

        readout = "LIMIT" if self._limiter_hit else (
            f"{self._rms_db:.0f} dBFS" if self._rms_db > -59.0 else "SILENCIO"
        )
        fg = COLORS["accent_amber_text"] if self._limiter_hit else COLORS["text_secondary"]
        self.create_text(
            w - 8,
            h / 2.0,
            text=readout,
            fill=fg,
            font=FONTS["mono_small"],
            anchor="e",
        )
