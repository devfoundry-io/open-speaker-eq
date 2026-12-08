"""
Paleta Windows 11 Fluent Dark OLED, tipografía Segoe UI Variable / Consolas y
vinculación nativa con dwmapi.dll (barra de título oscura y esquinas redondeadas).

Incluye diccionarios seguros a prueba de fallos (SafeFontDict / SafeColorDict)
y get_font() / get_color() para evitar KeyError en tiempo de ejecución, además
de degradación segura si tkinter no está presente en entornos CLI headless.
"""

from __future__ import annotations

import ctypes
import sys
from typing import Any

try:
    import tkinter as tk
    from tkinter import font as tkfont
    from tkinter import ttk

    TK_AVAILABLE = True
except ImportError:  # pragma: no cover - entorno CLI sin python3-tk
    TK_AVAILABLE = False
    tk = None  # type: ignore[assignment]
    tkfont = None  # type: ignore[assignment]
    ttk = None  # type: ignore[assignment]


class SafeFontDict(dict):
    """Diccionario de fuentes a prueba de fallos que nunca lanza KeyError."""

    def __getitem__(self, key: str) -> tuple:
        if key in self:
            return super().__getitem__(key)
        k = str(key).lower()
        if any(h in k for h in ("brand", "title", "header", "heading", "h1")):
            return self.get("h1", ("Segoe UI", 12, "bold"))
        if any(h in k for h in ("h2", "subtitle")):
            return self.get("h2", ("Segoe UI", 10, "bold"))
        if "mono" in k:
            if "val" in k or "bold" in k or "metric" in k:
                return self.get("mono_bold", ("Consolas", 9, "bold"))
            if "micro" in k:
                return self.get("mono_micro", ("Consolas", 7))
            if "small" in k:
                return self.get("mono_small", ("Consolas", 8))
            return self.get("mono", ("Consolas", 9))
        if any(s in k for s in ("small_bold", "caption_bold", "tiny_bold")):
            return self.get("small_bold", ("Segoe UI", 8, "bold"))
        if any(s in k for s in ("small", "caption", "tiny", "micro")):
            return self.get("small", ("Segoe UI", 8))
        if "bold" in k:
            return self.get("body_bold", ("Segoe UI", 9, "bold"))
        return self.get("body", ("Segoe UI", 9))

    def __missing__(self, key: str) -> tuple:
        return self.__getitem__(key)


class SafeColorDict(dict):
    """Diccionario de colores a prueba de fallos que nunca lanza KeyError."""

    def __getitem__(self, key: str) -> str:
        if key in self:
            return super().__getitem__(key)
        k = str(key).lower()
        if "purple" in k or "violet" in k:
            return "#A855F7"
        if "blue" in k:
            return "#0284C7"
        if "cyan" in k:
            return "#38BDF8"
        if "green" in k:
            return "#22C55E"
        if "amber" in k or "yellow" in k:
            return "#F59E0B"
        if "rose" in k or "red" in k:
            return "#F43F5E"
        if "text" in k:
            return self.get("text_primary", "#F8FAFC")
        if "bg" in k:
            return self.get("bg_control", "#1A2333")
        if "border" in k:
            return self.get("border_subtle", "#243044")
        return "#38BDF8"

    def __missing__(self, key: str) -> str:
        return self.__getitem__(key)


COLORS = SafeColorDict(
    {
        "bg_app": "#090D16",
        "bg_surface": "#0E1422",
        "bg_card": "#111827",
        "bg_control": "#1A2333",
        "bg_control_hover": "#233044",
        "bg_input": "#0B101B",
        "bg_canvas": "#090E1A",
        "bg_tooltip": "#0F172A",
        "border_subtle": "#243044",
        "border_strong": "#334155",
        "text_primary": "#F8FAFC",
        "text_secondary": "#CBD5E1",
        "text_muted": "#94A3B8",
        # Cian primario
        "accent_cyan": "#38BDF8",
        "accent_cyan_hover": "#7DD3FC",
        "accent_cyan_active": "#0EA5E9",
        "accent_cyan_bg": "#0E293D",
        "accent_cyan_fill": "#0D2438",
        # Azul
        "accent_blue": "#0284C7",
        "accent_blue_hover": "#0369A1",
        "accent_blue_active": "#075985",
        "accent_blue_bg": "#0B2545",
        "accent_blue_text": "#7DD3FC",
        # Verde
        "accent_green": "#22C55E",
        "accent_green_bg": "#0B291C",
        "accent_green_text": "#86EFAC",
        # Ámbar
        "accent_amber": "#F59E0B",
        "accent_amber_bg": "#2B1E09",
        "accent_amber_text": "#FCD34D",
        # Rosa / Notch / HPF
        "accent_rose": "#F43F5E",
        "accent_rose_bg": "#311020",
        "accent_rose_text": "#FDA4AF",
        # Rojo
        "accent_red": "#EF4444",
        "accent_red_bg": "#2D1515",
        "accent_red_text": "#F87171",
        # Púrpura (Salida Dual A+B)
        "accent_purple": "#A855F7",
        "accent_purple_hover": "#C084FC",
        "accent_purple_bg": "#24133B",
        "accent_purple_text": "#E9D5FF",
        # RTA FFT
        "rta_bar": "#144861",
        "rta_bar_mid": "#1D688C",
        "rta_peak": "#38BDF8",
    }
)

FONTS = SafeFontDict(
    {
        "brand": ("Segoe UI", 14, "bold"),
        "title": ("Segoe UI", 14, "bold"),
        "header": ("Segoe UI", 12, "bold"),
        "heading": ("Segoe UI", 12, "bold"),
        "h1": ("Segoe UI", 12, "bold"),
        "h2": ("Segoe UI", 10, "bold"),
        "subtitle": ("Segoe UI", 10, "bold"),
        "body": ("Segoe UI", 9),
        "body_bold": ("Segoe UI", 9, "bold"),
        "small": ("Segoe UI", 8),
        "small_bold": ("Segoe UI", 8, "bold"),
        "caption": ("Segoe UI", 8),
        "caption_bold": ("Segoe UI", 8, "bold"),
        "tiny": ("Segoe UI", 8),
        "micro": ("Segoe UI", 7),
        "micro_bold": ("Segoe UI", 7, "bold"),
        "mono": ("Consolas", 9),
        "mono_bold": ("Consolas", 9, "bold"),
        "mono_small": ("Consolas", 8),
        "mono_micro": ("Consolas", 7),
        "mono_val": ("Consolas", 10, "bold"),
        "mono_metric": ("Consolas", 10, "bold"),
    }
)

THEME = {
    "colors": COLORS,
    "fonts": FONTS,
}
PALETTE = COLORS


def get_font(name: str, fallback: str = "body") -> tuple:
    """Devuelve una tupla de fuente válida evitando KeyError en tiempo de ejecución."""
    if name in FONTS:
        return FONTS[name]
    if fallback in FONTS:
        return FONTS[fallback]
    return ("Segoe UI", 9)


def get_color(name: str, fallback: str = "text_primary") -> str:
    """Devuelve un código hexadecimal de color válido evitando KeyError en tiempo de ejecución."""
    if name in COLORS:
        return COLORS[name]
    if fallback in COLORS:
        return COLORS[fallback]
    return "#F8FAFC"


def resolve_fluent_fonts(root: Any) -> dict[str, tuple]:
    """Selecciona Segoe UI Variable (Windows 11) con fallback automático a Segoe UI."""
    available: set[str] = set()
    if TK_AVAILABLE and tkfont is not None and root is not None:
        try:
            available = set(tkfont.families(root))
        except Exception:
            available = set()

    display_family = (
        "Segoe UI Variable Display"
        if "Segoe UI Variable Display" in available
        else ("Segoe UI Variable Text" if "Segoe UI Variable Text" in available else "Segoe UI")
    )
    text_family = (
        "Segoe UI Variable Text"
        if "Segoe UI Variable Text" in available
        else "Segoe UI"
    )
    mono_family = "Consolas" if "Consolas" in available else ("Courier New" if available else "Consolas")

    FONTS.update(
        {
            "brand": (display_family, 14, "bold"),
            "title": (display_family, 14, "bold"),
            "header": (display_family, 12, "bold"),
            "heading": (display_family, 12, "bold"),
            "h1": (display_family, 12, "bold"),
            "h2": (display_family, 10, "bold"),
            "subtitle": (display_family, 10, "bold"),
            "body": (text_family, 9),
            "body_bold": (text_family, 9, "bold"),
            "small": (text_family, 8),
            "small_bold": (text_family, 8, "bold"),
            "caption": (text_family, 8),
            "caption_bold": (text_family, 8, "bold"),
            "tiny": (text_family, 8),
            "micro": (text_family, 7),
            "micro_bold": (text_family, 7, "bold"),
            "mono": (mono_family, 9),
            "mono_bold": (mono_family, 9, "bold"),
            "mono_small": (mono_family, 8),
            "mono_micro": (mono_family, 7),
            "mono_val": (mono_family, 10, "bold"),
            "mono_metric": (mono_family, 10, "bold"),
        }
    )
    return FONTS


def apply_windows11_dwm_attributes(root: Any, bg_color: str = "#090D16") -> None:
    """
    Aplica atributos nativos de Windows 11 DWM sobre el HWND real:
      - Barra de título oscura (DWMWA_USE_IMMERSIVE_DARK_MODE = 20)
      - Esquinas exteriores redondeadas (DWMWA_WINDOW_CORNER_PREFERENCE = 33 -> 2)
      - Borde sutil #1E293B (DWMWA_BORDER_COLOR = 34 -> COLORREF BGR 0x003B291E)
    """
    if sys.platform != "win32" or not TK_AVAILABLE or root is None:
        return

    try:
        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        if not hwnd:
            hwnd = root.winfo_id()
        if not hwnd:
            return

        dwm = ctypes.windll.dwmapi
        dark_mode = ctypes.c_int(1)
        rc = dwm.DwmSetWindowAttribute(
            hwnd, 20, ctypes.byref(dark_mode), ctypes.sizeof(dark_mode)
        )
        if rc != 0:
            dwm.DwmSetWindowAttribute(
                hwnd, 19, ctypes.byref(dark_mode), ctypes.sizeof(dark_mode)
            )

        corner_pref = ctypes.c_int(2)  # DWMWCP_ROUND
        dwm.DwmSetWindowAttribute(
            hwnd, 33, ctypes.byref(corner_pref), ctypes.sizeof(corner_pref)
        )

        border_color = ctypes.c_uint32(0x003B291E)
        dwm.DwmSetWindowAttribute(
            hwnd, 34, ctypes.byref(border_color), ctypes.sizeof(border_color)
        )
    except Exception:
        pass


def apply_dark_theme(root: Any) -> Any:
    """Configura la paleta OLED Fluent Dark, tipografía y estilos ttk limpios."""
    resolve_fluent_fonts(root)
    if not TK_AVAILABLE or ttk is None or root is None:
        return None

    root.configure(bg=COLORS["bg_app"])

    root.option_add("*TCombobox*Listbox.background", COLORS["bg_input"])
    root.option_add("*TCombobox*Listbox.foreground", COLORS["text_primary"])
    root.option_add("*TCombobox*Listbox.selectBackground", COLORS["accent_cyan"])
    root.option_add("*TCombobox*Listbox.selectForeground", COLORS["bg_app"])
    root.option_add("*TCombobox*Listbox.font", FONTS["body"])

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass

    style.configure(
        ".",
        background=COLORS["bg_app"],
        foreground=COLORS["text_primary"],
        font=FONTS["body"],
        borderwidth=0,
        focuscolor=COLORS["accent_cyan"],
    )

    style.configure("App.TFrame", background=COLORS["bg_app"])
    style.configure("Surface.TFrame", background=COLORS["bg_surface"])
    style.configure("Card.TFrame", background=COLORS["bg_card"])

    style.configure(
        "Dark.TCombobox",
        fieldbackground=COLORS["bg_input"],
        background=COLORS["bg_control"],
        foreground=COLORS["text_primary"],
        arrowcolor=COLORS["text_secondary"],
        bordercolor=COLORS["border_subtle"],
        lightcolor=COLORS["border_subtle"],
        darkcolor=COLORS["border_subtle"],
        padding=(8, 4),
    )
    style.map(
        "Dark.TCombobox",
        fieldbackground=[("readonly", COLORS["bg_input"])],
        foreground=[("readonly", COLORS["text_primary"])],
        selectbackground=[("readonly", COLORS["bg_input"])],
        selectforeground=[("readonly", COLORS["text_primary"])],
    )

    style.configure(
        "Dark.Vertical.TScrollbar",
        background=COLORS["bg_control"],
        troughcolor=COLORS["bg_input"],
        bordercolor=COLORS["bg_input"],
        arrowcolor=COLORS["text_secondary"],
        gripcount=0,
        width=8,
    )
    style.map(
        "Dark.Vertical.TScrollbar",
        background=[("active", COLORS["border_strong"])],
    )

    return style
