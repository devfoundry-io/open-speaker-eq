#!/usr/bin/env python3
"""
scripts/generate_icons.py
Genera automáticamente todos los íconos oficiales de OpenSpeaker EQ para
la Web PWA (web-pwa/icons/) y Android (android-app/app/src/main/res/)
a partir de una única imagen maestra en assets/logo-master.png o assets/logo-master.jpg.
"""

from pathlib import Path
import sys

try:
    from PIL import Image, ImageDraw, ImageOps
except ImportError:
    print(
        "Error: Falta la librería 'Pillow'. Instálala con: python3 -m pip install pillow",
        file=sys.stderr,
    )
    sys.exit(1)

ROOT_DIR = Path(__file__).resolve().parent.parent
MASTER_CANDIDATES = (
    ROOT_DIR / "assets" / "logo-master.png",
    ROOT_DIR / "assets" / "logo-master.jpg",
)

WEB_ICONS_DIR = ROOT_DIR / "web-pwa" / "icons"
EXT_ICONS_DIR = ROOT_DIR / "browser-extension" / "icons"
ANDROID_RES_DIR = ROOT_DIR / "android-app" / "app" / "src" / "main" / "res"

BG_COLOR_RGBA = (11, 17, 32, 255)  # #0B1120

LEGACY_DENSITIES = {
    "mipmap-mdpi": 48,
    "mipmap-hdpi": 72,
    "mipmap-xhdpi": 96,
    "mipmap-xxhdpi": 144,
    "mipmap-xxxhdpi": 192,
}

ADAPTIVE_FOREGROUND_DENSITIES = {
    "mipmap-mdpi": 108,
    "mipmap-hdpi": 162,
    "mipmap-xhdpi": 216,
    "mipmap-xxhdpi": 324,
    "mipmap-xxxhdpi": 432,
}


def find_master_image() -> Path:
    for candidate in MASTER_CANDIDATES:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        "No se encontró la imagen maestra del logotipo. "
        "Coloca el archivo en 'assets/logo-master.png' o 'assets/logo-master.jpg'."
    )


def center_crop_square_rgba(img: Image.Image) -> Image.Image:
    transposed = ImageOps.exif_transpose(img)
    rgba = transposed.convert("RGBA")
    width, height = rgba.size
    if width == height:
        return rgba
    side = min(width, height)
    left = (width - side) // 2
    top = (height - side) // 2
    return rgba.crop((left, top, left + side, top + side))


def resize_lanczos(img: Image.Image, size: int) -> Image.Image:
    return img.resize((size, size), Image.Resampling.LANCZOS)


def has_transparent_corners(img: Image.Image) -> bool:
    w, h = img.size
    alpha = img.getchannel("A")
    corners = [
        alpha.getpixel((0, 0)),
        alpha.getpixel((w - 1, 0)),
        alpha.getpixel((0, h - 1)),
        alpha.getpixel((w - 1, h - 1)),
    ]
    return any(c < 250 for c in corners)


def apply_rounded_mask(img: Image.Image, radius_ratio: float = 0.22) -> Image.Image:
    size = img.size[0]
    scale = 4
    hi = size * scale
    radius = int(round(hi * radius_ratio))
    mask = Image.new("L", (hi, hi), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle([(0, 0), (hi - 1, hi - 1)], radius=radius, fill=255)
    mask = mask.resize((size, size), Image.Resampling.LANCZOS)

    out = img.copy()
    existing_alpha = out.getchannel("A")
    combined_alpha = Image.composite(existing_alpha, Image.new("L", (size, size), 0), mask)
    out.putalpha(combined_alpha)
    return out


def apply_circle_mask(img: Image.Image) -> Image.Image:
    size = img.size[0]
    scale = 4
    hi = size * scale
    mask = Image.new("L", (hi, hi), 0)
    draw = ImageDraw.Draw(mask)
    draw.ellipse([(0, 0), (hi - 1, hi - 1)], fill=255)
    mask = mask.resize((size, size), Image.Resampling.LANCZOS)

    out = img.copy()
    existing_alpha = out.getchannel("A")
    combined_alpha = Image.composite(existing_alpha, Image.new("L", (size, size), 0), mask)
    out.putalpha(combined_alpha)
    return out


def generate_web_icons(master_rgba: Image.Image) -> None:
    WEB_ICONS_DIR.mkdir(parents=True, exist_ok=True)

    # Favicon PNG 32x32 y multi-resolución ICO (16, 32, 48)
    icon_32 = resize_lanczos(master_rgba, 32)
    icon_32.save(WEB_ICONS_DIR / "favicon-32.png", format="PNG")

    icon_48 = resize_lanczos(master_rgba, 48)
    icon_48.save(
        WEB_ICONS_DIR / "favicon.ico",
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48)],
    )

    # Apple Touch Icon 180x180 (iOS Safari requiere PNG opaco sin bordes transparentes raros)
    apple_icon = resize_lanczos(master_rgba, 180)
    apple_bg = Image.new("RGBA", (180, 180), BG_COLOR_RGBA)
    apple_bg.paste(apple_icon, (0, 0), apple_icon)
    apple_bg.convert("RGB").save(WEB_ICONS_DIR / "apple-touch-icon.png", format="PNG")

    # Íconos PWA y extensión de navegador estándar
    icon_48 = resize_lanczos(master_rgba, 48)
    icon_128 = resize_lanczos(master_rgba, 128)
    icon_192 = resize_lanczos(master_rgba, 192)
    icon_512 = resize_lanczos(master_rgba, 512)

    icon_48.save(WEB_ICONS_DIR / "icon-48.png", format="PNG")
    icon_128.save(WEB_ICONS_DIR / "icon-128.png", format="PNG")
    icon_192.save(WEB_ICONS_DIR / "icon-192.png", format="PNG")
    icon_512.save(WEB_ICONS_DIR / "icon-512.png", format="PNG")

    EXT_ICONS_DIR.mkdir(parents=True, exist_ok=True)
    icon_32.save(EXT_ICONS_DIR / "favicon-32.png", format="PNG")
    icon_48.save(EXT_ICONS_DIR / "icon-48.png", format="PNG")
    icon_128.save(EXT_ICONS_DIR / "icon-128.png", format="PNG")
    icon_192.save(EXT_ICONS_DIR / "icon-192.png", format="PNG")

    # Ícono Maskable 512x512 con margen de seguridad del 12% sobre fondo sólido #0B1120
    canvas = Image.new("RGBA", (512, 512), BG_COLOR_RGBA)
    inner_size = round(512 * (1.0 - 2.0 * 0.12))  # 76% = 389 px
    inner_icon = resize_lanczos(master_rgba, inner_size)
    if not has_transparent_corners(inner_icon):
        inner_icon = apply_rounded_mask(inner_icon, radius_ratio=0.22)
    offset = (512 - inner_size) // 2
    canvas.paste(inner_icon, (offset, offset), inner_icon)
    canvas.save(WEB_ICONS_DIR / "icon-maskable-512.png", format="PNG")


def generate_android_icons(master_rgba: Image.Image) -> None:
    ANDROID_RES_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Densidades clásicas: ic_launcher.png e ic_launcher_round.png
    for folder, size in LEGACY_DENSITIES.items():
        target_dir = ANDROID_RES_DIR / folder
        target_dir.mkdir(parents=True, exist_ok=True)

        classic = resize_lanczos(master_rgba, size)
        if not has_transparent_corners(classic):
            classic = apply_rounded_mask(classic, radius_ratio=0.20)
        classic.save(target_dir / "ic_launcher.png", format="PNG")

        rounded = apply_circle_mask(resize_lanczos(master_rgba, size))
        rounded.save(target_dir / "ic_launcher_round.png", format="PNG")

    # 2. Android Adaptive Icon Foreground (66% zona segura interna sobre fondo transparente)
    for folder, size in ADAPTIVE_FOREGROUND_DENSITIES.items():
        target_dir = ANDROID_RES_DIR / folder
        target_dir.mkdir(parents=True, exist_ok=True)

        safe_size = round(size * 0.66)
        fg_canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        inner = resize_lanczos(master_rgba, safe_size)
        if not has_transparent_corners(inner):
            inner = apply_rounded_mask(inner, radius_ratio=0.22)
        offset = (size - safe_size) // 2
        fg_canvas.paste(inner, (offset, offset), inner)
        fg_canvas.save(target_dir / "ic_launcher_foreground.png", format="PNG")

    # 3. Copia UI en drawable-nodpi/app_logo_header.png (256x256 con bordes redondeados suaves)
    nodpi_dir = ANDROID_RES_DIR / "drawable-nodpi"
    nodpi_dir.mkdir(parents=True, exist_ok=True)
    header_logo = apply_rounded_mask(resize_lanczos(master_rgba, 256), radius_ratio=0.20)
    header_logo.save(nodpi_dir / "app_logo_header.png", format="PNG")


def main() -> int:
    try:
        master_path = find_master_image()
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    with Image.open(master_path) as raw_img:
        master_rgba = center_crop_square_rgba(raw_img)

    generate_web_icons(master_rgba)
    generate_android_icons(master_rgba)

    print(f"OK: Íconos Web PWA y Android generados correctamente desde {master_path.relative_to(ROOT_DIR)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
