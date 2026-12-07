"""
Generador de icono multi-resolución (.ico) para OpenSpeaker EQ Desktop.

Toma la imagen maestra `assets/logo-master.png` (o `assets/logo-master.jpg`),
aplica recorte centrado cuadrado y esquinas redondeadas sutiles, y genera un
archivo `.ico` compatible con Windows 10/11 e Inno Setup (`16` a `256` px).

Si no se encuentra la imagen maestra (por ejemplo en compilaciones aisladas),
renderiza un logotipo vectorial limpio de respaldo con Pillow.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable, Tuple

from PIL import Image, ImageDraw

ICON_SIZES: Tuple[Tuple[int, int], ...] = (
    (16, 16),
    (24, 24),
    (32, 32),
    (48, 48),
    (64, 64),
    (128, 128),
    (256, 256),
)


def _find_master_logo(repo_root: Path) -> Path | None:
    candidates = [
        repo_root / "assets" / "logo-master.png",
        repo_root / "assets" / "logo-master.jpg",
        repo_root / "web-pwa" / "icons" / "icon-512.png",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _center_crop_square(img: Image.Image) -> Image.Image:
    width, height = img.size
    side = min(width, height)
    left = (width - side) // 2
    top = (height - side) // 2
    return img.crop((left, top, left + side, top + side))


def _apply_rounded_mask(img: Image.Image, radius_ratio: float = 0.18) -> Image.Image:
    rgba = img.convert("RGBA")
    size = rgba.size[0]
    radius = max(4, int(size * radius_ratio))

    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)

    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(rgba, (0, 0), mask)
    return out


def _create_fallback_master(size: int = 512) -> Image.Image:
    img = Image.new("RGBA", (size, size), (11, 17, 32, 255))
    draw = ImageDraw.Draw(img)

    # Anillo exterior cian (#38BDF8)
    pad = int(size * 0.08)
    stroke = max(10, int(size * 0.045))
    draw.rounded_rectangle(
        (pad, pad, size - pad, size - pad),
        radius=int(size * 0.22),
        fill=(15, 23, 42, 255),
        outline=(56, 189, 248, 255),
        width=stroke,
    )

    # Barras ecualizadoras estilizadas en el centro
    bar_specs = [
        (0.28, 0.42, 0.72, (56, 189, 248, 255)),
        (0.41, 0.25, 0.75, (14, 165, 233, 255)),
        (0.54, 0.34, 0.72, (16, 185, 129, 255)),
        (0.67, 0.46, 0.70, (245, 158, 11, 255)),
    ]
    bar_w = max(8, int(size * 0.075))
    for cx_ratio, top_ratio, bot_ratio, color in bar_specs:
        cx = int(size * cx_ratio)
        x0 = cx - bar_w // 2
        x1 = cx + bar_w // 2
        y0 = int(size * top_ratio)
        y1 = int(size * bot_ratio)
        draw.rounded_rectangle((x0, y0, x1, y1), radius=bar_w // 2, fill=color)

    return img


def build_ico(
    output_path: Path | None = None,
    sizes: Iterable[Tuple[int, int]] = ICON_SIZES,
) -> Path:
    installer_dir = Path(__file__).resolve().parent
    repo_root = installer_dir.parent.parent
    target = output_path or (installer_dir / "app_icon.ico")
    target.parent.mkdir(parents=True, exist_ok=True)

    master_path = _find_master_logo(repo_root)
    if master_path is not None:
        with Image.open(master_path) as raw:
            square = _center_crop_square(raw.convert("RGBA"))
            master = square.resize((512, 512), Image.Resampling.LANCZOS)
            master = _apply_rounded_mask(master, radius_ratio=0.16)
    else:
        master = _create_fallback_master(512)

    size_list = list(sizes)
    tmp_path = target.with_suffix(".ico.tmp")
    master.save(tmp_path, format="ICO", sizes=size_list)
    os.replace(tmp_path, target)
    return target


if __name__ == "__main__":
    generated = build_ico()
    print(f"Icono generado correctamente en: {generated}")
