"""
Controlador de bandeja del sistema (System Tray) usando pystray y Pillow.
Permite minimizar la ventana manteniendo el motor DSP WASAPI activo en segundo plano,
alternar Bypass A/B, cambiar presets y salir restaurando el audio de Windows.
"""

from __future__ import annotations

import threading
from typing import Callable

from core.eq_calculator import PRESET_ORDER, USE_PRESETS
from core.speaker_repository import resolve_resource_path

try:
    from PIL import Image, ImageDraw
except ImportError:  # pragma: no cover - degradación segura en entornos sin Pillow
    Image = None  # type: ignore[assignment]
    ImageDraw = None  # type: ignore[assignment]

try:
    import pystray
except ImportError:  # pragma: no cover - degradación segura en entornos headless
    pystray = None  # type: ignore[assignment]


def _build_fallback_tray_image():
    if Image is None or ImageDraw is None:
        return None
    size = 64
    img = Image.new("RGBA", (size, size), (11, 17, 32, 255))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle(
        [(4, 4), (59, 59)],
        radius=14,
        fill=(17, 24, 39, 255),
        outline=(56, 189, 248, 255),
        width=3,
    )
    bars = [(16, 36, 22, 48), (29, 18, 35, 48), (42, 26, 48, 48)]
    for x0, y0, x1, y1 in bars:
        draw.rounded_rectangle([(x0, y0), (x1, y1)], radius=2, fill=(56, 189, 248, 255))
    return img


def _load_tray_image():
    if Image is None:
        return None
    candidates = [
        resolve_resource_path("assets/app_icon.ico"),
        resolve_resource_path("installer/app_icon.ico"),
        resolve_resource_path("web-pwa/icons/icon-192.png"),
        resolve_resource_path("assets/logo-master.png"),
    ]
    for path in candidates:
        if path and path.is_file():
            try:
                with Image.open(path) as raw:
                    return raw.convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS)
            except Exception:
                continue
    return _build_fallback_tray_image()


class TrayController:
    """Gestiona el icono residente en la bandeja del sistema de Windows."""

    def __init__(
        self,
        on_open_window: Callable[[], None],
        on_toggle_bypass: Callable[[], None],
        on_select_preset: Callable[[str], None],
        on_exit_app: Callable[[], None],
        get_state: Callable[[], tuple[bool, str, str]],
    ) -> None:
        self.on_open_window = on_open_window
        self.on_toggle_bypass = on_toggle_bypass
        self.on_select_preset = on_select_preset
        self.on_exit_app = on_exit_app
        self.get_state = get_state
        self._icon = None
        self._thread: threading.Thread | None = None

    @property
    def is_supported(self) -> bool:
        return pystray is not None and Image is not None

    def start(self) -> bool:
        if not self.is_supported or self._icon is not None:
            return False

        image = _load_tray_image()
        if image is None:
            return False

        preset_items = tuple(
            pystray.MenuItem(
                USE_PRESETS[pid]["label"],
                self._make_preset_handler(pid),
                checked=self._make_preset_checker(pid),
                radio=True,
            )
            for pid in PRESET_ORDER
        )

        menu = pystray.Menu(
            pystray.MenuItem(
                "Abrir OpenSpeaker EQ",
                lambda _icon, _item: self.on_open_window(),
                default=True,
            ),
            pystray.MenuItem(
                "Ecualizador activo (EQ ON)",
                lambda _icon, _item: self.on_toggle_bypass(),
                checked=lambda _item: not self.get_state()[0],
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Cambiar preset rápido", pystray.Menu(*preset_items)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Salir y restaurar audio",
                lambda _icon, _item: self.on_exit_app(),
            ),
        )

        self._icon = pystray.Icon("OpenSpeakerEQ", image, "OpenSpeaker EQ", menu)
        self._thread = threading.Thread(target=self._icon.run, daemon=True)
        self._thread.start()
        return True

    def _make_preset_handler(self, preset_id: str):
        return lambda _icon, _item: self.on_select_preset(preset_id)

    def _make_preset_checker(self, preset_id: str):
        return lambda _item: self.get_state()[1] == preset_id

    def refresh(self) -> None:
        if self._icon is None:
            return
        try:
            bypassed, preset_id, speaker_name = self.get_state()
            preset_label = USE_PRESETS.get(preset_id, {}).get("label", preset_id)
            mode = "BYPASS" if bypassed else "EQ ON"
            self._icon.title = f"OpenSpeaker EQ ({mode}) · {preset_label} · {speaker_name}"[:120]
            self._icon.update_menu()
        except Exception:
            pass

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None
