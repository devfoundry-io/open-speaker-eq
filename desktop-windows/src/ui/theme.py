"""
Paleta Windows 11 Fluent Dark, tipografía Segoe UI Variable / Consolas y
vinculación nativa con dwmapi.dll (barra de título oscura y esquinas redondeadas).
"""

from __future__ import annotations

import ctypes
import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

COLORS = {
    "bg_app": "#090D16",
    "bg_surface": "#0E1422",
    "bg_card": "#111827",
    "bg_control": "#1A2333",
    "bg_control_hover": "#233044",
    "bg_input": "#0B101B",
    "bg_canvas": "#090E1A",
    "border_subtle": "#243044",
    "border_strong": "#334155",
    "text_primary": "#F8FAFC",
    "text_secondary": "#CBD5E1",
    "text_muted": "#94A3B8",
    "accent_cyan": "#38BDF8",
    "accent_cyan_hover": "#7DD3FC",
    "accent_cyan_active": "#0EA5E9",
    "accent_cyan_bg": "#0E293D",
    "accent_cyan_fill": "#0D2438",
    "accent_green": "#22C55E",
    "accent_green_bg": "#0B291C",
    "accent_green_text": "#86EFAC",
    "accent_amber": "#F59E0B",
    "accent_amber_bg": "#2B1E09",
    "accent_amber_text": "#FCD34D",
    "accent_rose": "#F43F5E",
    "accent_rose_bg": "#311020",
    "accent_rose_text": "#FDA4AF",
}

FONTS = {
    "brand": ("Segoe UI", 14, "bold"),
    "h1": ("Segoe UI", 12, "bold"),
    "h2": ("Segoe UI", 10, "bold"),
    "body": ("Segoe UI", 9),
    "body_bold": ("Segoe UI", 9, "bold"),
    "small": ("Segoe UI", 8),
    "tiny": ("Segoe UI", 8),
    "mono": ("Consolas", 9),
    "mono_bold": ("Consolas", 9, "bold"),
    "mono_small": ("Consolas", 8),
    "mono_val": ("Consolas", 10, "bold"),
}


def resolve_fluent_fonts(root: tk.Tk) -> dict[str, tuple]:
    """Selecciona Segoe UI Variable (Windows 11) con fallback automático a Segoe UI."""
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
    mono_family = "Consolas" if "Consolas" in available else "Courier New"

    FONTS.update(
        {
            "brand": (display_family, 14, "bold"),
            "h1": (display_family, 12, "bold"),
            "h2": (display_family, 10, "bold"),
            "body": (text_family, 9),
            "body_bold": (text_family, 9, "bold"),
            "small": (text_family, 8),
            "tiny": (text_family, 8),
            "mono": (mono_family, 9),
            "mono_bold": (mono_family, 9, "bold"),
            "mono_small": (mono_family, 8),
            "mono_val": (mono_family, 10, "bold"),
        }
    )
    return FONTS


def apply_windows11_dwm_attributes(root: tk.Tk) -> None:
    """
    Aplica atributos nativos de Windows 11 DWM sobre el HWND real:
      - Barra de título oscura (DWMWA_USE_IMMERSIVE_DARK_MODE = 20)
      - Esquinas exteriores redondeadas (DWMWA_WINDOW_CORNER_PREFERENCE = 33 -> 2)
      - Borde sutil #1E293B (DWMWA_BORDER_COLOR = 34 -> COLORREF BGR 0x003B291E)

    Envuelto en try/except seguros para mantener compatibilidad total con Windows 10.
    """
    if sys.platform != "win32":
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
            # Respaldo para compilaciones tempranas de Windows 10 (1903/1909)
            dwm.DwmSetWindowAttribute(
                hwnd, 19, ctypes.byref(dark_mode), ctypes.sizeof(dark_mode)
            )

        corner_pref = ctypes.c_int(2)  # DWMWCP_ROUND
        dwm.DwmSetWindowAttribute(
            hwnd, 33, ctypes.byref(corner_pref), ctypes.sizeof(corner_pref)
        )

        # #1E293B -> BGR 0x003B291E
        border_color = ctypes.c_uint32(0x003B291E)
        dwm.DwmSetWindowAttribute(
            hwnd, 34, ctypes.byref(border_color), ctypes.sizeof(border_color)
        )
    except Exception:
        pass


def apply_dark_theme(root: tk.Tk) -> ttk.Style:
    """Configura la paleta Mica oscura, tipografía Fluent y estilos ttk limpios."""
    resolve_fluent_fonts(root)
    root.configure(bg=COLORS["bg_app"])

    # Estilizar lista desplegable interna de ttk.Combobox
    root.option_add("*TCombobox*Listbox.background", COLORS["bg_input"])
    root.option_add("*TCombobox*Listbox.foreground", COLORS["text_primary"])
    root.option_add("*TCombobox*Listbox.selectBackground", COLORS["accent_cyan"])
    root.option_add("*TCombobox*Listbox.selectForeground", COLORS["bg_app"])
    root.option_add("*TCombobox*Listbox.font", FONTS["body"])

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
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
        padding=(8, 5),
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
        width=9,
    )
    style.map(
        "Dark.Vertical.TScrollbar",
        background=[("active", COLORS["border_strong"])],
    )

    return style
