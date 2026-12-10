"""
Controlador de bandeja del sistema (System Tray) usando pystray y Pillow.
Permite minimizar la ventana manteniendo el motor DSP WASAPI activo en segundo plano,
alternar Bypass A/B, abrir/cerrar la Mini-Barra flotante, alternar Salida Dual A+B,
cambiar presets y salir restaurando el audio de Windows.
"""

from __future__ import annotations

import threading
from typing import Any, Callable

from audio.device_manager import log_audio
from core.eq_calculator import (
    HEADPHONE_PRESETS,
    HEADPHONE_PRESET_ORDER,
    PRESET_ORDER,
    USE_PRESETS,
    get_preset_definition,
)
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


def format_tray_tooltip(
    bypassed: bool,
    preset_id: str,
    speaker_name: str,
    extended: dict[str, Any] | None = None,
) -> str:
    """Genera el texto del tooltip del icono en bandeja (máx. 120 caracteres en Windows)."""
    preset_label = get_preset_definition(preset_id).get("label", preset_id)
    mode = "BYPASS" if bypassed else "EQ ON"
    ext = extended or {}
    dual_tag = ""
    if ext.get("dual_degraded"):
        dual_tag = " · DUAL DEGRADADO"
    elif ext.get("dual_active"):
        dual_tag = " · DUAL A+B"
    return f"OpenSpeaker EQ ({mode}{dual_tag}) · {preset_label} · {speaker_name}"[:120]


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
            except Exception as exc:
                log_audio(f"No se pudo cargar icono de bandeja {path}: {exc}", "WARN")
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
        on_toggle_mini: Callable[[], None] | None = None,
        on_toggle_dual: Callable[[], None] | None = None,
        get_extended_state: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        self.on_open_window = on_open_window
        self.on_toggle_bypass = on_toggle_bypass
        self.on_select_preset = on_select_preset
        self.on_exit_app = on_exit_app
        self.get_state = get_state
        self.on_toggle_mini = on_toggle_mini
        self.on_toggle_dual = on_toggle_dual
        self.get_extended_state = get_extended_state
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
        hp_preset_items = tuple(
            pystray.MenuItem(
                HEADPHONE_PRESETS[pid]["label"],
                self._make_preset_handler(pid),
                checked=self._make_preset_checker(pid),
                radio=True,
            )
            for pid in HEADPHONE_PRESET_ORDER
        )

        menu_entries: list[Any] = [
            pystray.MenuItem(
                "Abrir Consola Principal",
                lambda _icon, _item: self._safe_call(self.on_open_window, label="Abrir Consola"),
                default=True,
            ),
        ]
        if self.on_toggle_mini is not None:
            menu_entries.append(
                pystray.MenuItem(
                    "Mini-Barra Flotante",
                    lambda _icon, _item: self._safe_call(self.on_toggle_mini, label="Mini-Barra"),
                    checked=lambda _item: bool((self._safe_ext()).get("mini_open", False)),
                )
            )
        menu_entries.append(
            pystray.MenuItem(
                "Ecualizador activo (EQ ON)",
                lambda _icon, _item: self._safe_call(self.on_toggle_bypass, label="Bypass EQ"),
                checked=lambda _item: not self._safe_get_state()[0],
            )
        )
        if self.on_toggle_dual is not None:
            menu_entries.append(
                pystray.MenuItem(
                    "Salida Dual Sincronizada (A+B)",
                    lambda _icon, _item: self._safe_call(self.on_toggle_dual, label="Dual A+B"),
                    checked=lambda _item: bool((self._safe_ext()).get("dual_enabled", False)),
                )
            )
        menu_entries.extend(
            [
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Presets Bocinas", pystray.Menu(*preset_items)),
                pystray.MenuItem("Presets Audífonos", pystray.Menu(*hp_preset_items)),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(
                    "Salir y restaurar audio",
                    lambda _icon, _item: self._safe_call(self.on_exit_app, label="Salir"),
                ),
            ]
        )

        menu = pystray.Menu(*menu_entries)
        self._icon = pystray.Icon("OpenSpeakerEQ", image, "OpenSpeaker EQ", menu)
        self._thread = threading.Thread(target=self._run_icon_loop, name="OpenSpeakerTray", daemon=True)
        self._thread.start()
        return True

    def _run_icon_loop(self) -> None:
        if self._icon is None:
            return
        try:
            self._icon.run()
        except Exception as exc:
            log_audio(f"Excepción en hilo de bandeja del sistema: {exc}", "ERROR", exc_info=True)

    def _safe_call(self, fn: Callable[..., Any] | None, *args: Any, label: str = "Tray") -> None:
        if fn is None:
            return
        try:
            fn(*args)
        except Exception as exc:
            log_audio(f"Error en acción de bandeja ({label}): {exc}", "ERROR", exc_info=True)

    def _safe_get_state(self) -> tuple[bool, str, str]:
        try:
            return self.get_state()
        except Exception as exc:
            log_audio(f"Error leyendo estado de bandeja: {exc}", "WARN")
            return (False, "flat_target", "OpenSpeaker EQ")

    def _safe_ext(self) -> dict[str, Any]:
        if self.get_extended_state is None:
            return {}
        try:
            return self.get_extended_state() or {}
        except Exception as exc:
            log_audio(f"Error leyendo estado extendido de bandeja: {exc}", "WARN")
            return {}

    def _make_preset_handler(self, preset_id: str):
        return lambda _icon, _item: self._safe_call(self.on_select_preset, preset_id, label=f"Preset {preset_id}")

    def _make_preset_checker(self, preset_id: str):
        return lambda _item: self._safe_get_state()[1] == preset_id

    def refresh(self) -> None:
        if self._icon is None:
            return
        try:
            bypassed, preset_id, speaker_name = self.get_state()
            ext = self._safe_ext()
            self._icon.title = format_tray_tooltip(bypassed, preset_id, speaker_name, ext)
            self._icon.update_menu()
        except Exception as exc:
            log_audio(f"Error actualizando menú de bandeja: {exc}", "WARN")

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception as exc:
                log_audio(f"Error deteniendo icono de bandeja: {exc}", "WARN")
            self._icon = None
