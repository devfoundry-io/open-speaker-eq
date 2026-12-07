"""
Paleta OLED Dark (#0B1120) y configuración de estilos ttk para Windows HiDPI.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

COLORS = {
    "bg_app": "#0B1120",
    "bg_surface": "#111827",
    "bg_card": "#162033",
    "bg_elevated": "#1E293B",
    "bg_input": "#0F172A",
    "bg_canvas": "#070C18",
    "border_subtle": "#24324A",
    "border_strong": "#334155",
    "text_primary": "#F8FAFC",
    "text_secondary": "#CBD5E1",
    "text_muted": "#94A3B8",
    "accent_cyan": "#38BDF8",
    "accent_cyan_hover": "#7DD3FC",
    "accent_cyan_fill": "#11283F",
    "accent_amber": "#F59E0B",
    "accent_amber_bg": "#2B1E09",
    "accent_amber_text": "#FCD34D",
    "accent_green": "#22C55E",
    "accent_green_bg": "#0B291C",
    "accent_green_text": "#86EFAC",
    "accent_rose": "#F43F5E",
    "accent_rose_text": "#FDA4AF",
}

FONTS = {
    "brand": ("Segoe UI", 13, "bold"),
    "h1": ("Segoe UI", 12, "bold"),
    "h2": ("Segoe UI", 10, "bold"),
    "body": ("Segoe UI", 9),
    "body_bold": ("Segoe UI", 9, "bold"),
    "small": ("Segoe UI", 8),
    "mono": ("Consolas", 9),
    "mono_bold": ("Consolas", 9, "bold"),
    "mono_small": ("Consolas", 8),
}


def apply_dark_theme(root: tk.Tk) -> ttk.Style:
    """Aplica tema oscuro uniforme a Tkinter y widgets ttk sin bordes blancos."""
    root.configure(bg=COLORS["bg_app"])

    # Estilizar menú desplegable de TCombobox (Tk listbox subyacente)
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
        "Title.TLabel",
        background=COLORS["bg_card"],
        foreground=COLORS["text_primary"],
        font=FONTS["h1"],
    )
    style.configure(
        "Section.TLabel",
        background=COLORS["bg_card"],
        foreground=COLORS["text_primary"],
        font=FONTS["h2"],
    )
    style.configure(
        "Body.TLabel",
        background=COLORS["bg_card"],
        foreground=COLORS["text_secondary"],
        font=FONTS["body"],
    )
    style.configure(
        "Muted.TLabel",
        background=COLORS["bg_card"],
        foreground=COLORS["text_muted"],
        font=FONTS["small"],
    )
    style.configure(
        "Mono.TLabel",
        background=COLORS["bg_card"],
        foreground=COLORS["accent_cyan"],
        font=FONTS["mono_bold"],
    )

    style.configure(
        "Dark.TEntry",
        fieldbackground=COLORS["bg_input"],
        foreground=COLORS["text_primary"],
        insertcolor=COLORS["text_primary"],
        bordercolor=COLORS["border_strong"],
        lightcolor=COLORS["border_strong"],
        darkcolor=COLORS["border_strong"],
        padding=6,
    )

    style.configure(
        "Dark.TCombobox",
        fieldbackground=COLORS["bg_input"],
        background=COLORS["bg_elevated"],
        foreground=COLORS["text_primary"],
        arrowcolor=COLORS["text_secondary"],
        bordercolor=COLORS["border_strong"],
        lightcolor=COLORS["border_strong"],
        darkcolor=COLORS["border_strong"],
        padding=5,
    )
    style.map(
        "Dark.TCombobox",
        fieldbackground=[("readonly", COLORS["bg_input"])],
        foreground=[("readonly", COLORS["text_primary"])],
        selectbackground=[("readonly", COLORS["bg_input"])],
        selectforeground=[("readonly", COLORS["text_primary"])],
    )

    style.configure(
        "Dark.TCheckbutton",
        background=COLORS["bg_card"],
        foreground=COLORS["text_primary"],
        font=FONTS["body_bold"],
        indicatorcolor=COLORS["bg_input"],
        indicatormargin=6,
    )
    style.map(
        "Dark.TCheckbutton",
        background=[("active", COLORS["bg_card"])],
        indicatorcolor=[("selected", COLORS["accent_cyan"]), ("!selected", COLORS["bg_input"])],
    )

    style.configure(
        "Dark.Vertical.TScrollbar",
        background=COLORS["bg_elevated"],
        troughcolor=COLORS["bg_input"],
        bordercolor=COLORS["bg_input"],
        arrowcolor=COLORS["text_secondary"],
    )

    return style
