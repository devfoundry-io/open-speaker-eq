#!/usr/bin/env python3
"""
scripts/generate_icons.py
Genera automáticamente todos los íconos oficiales de OpenSpeaker EQ para
la Web PWA (web-pwa/icons/), extensiones (browser-extension/icons/),
Android (android-app/app/src/main/res/) y metadatos F-Droid / Google Play
(fastlane/metadata/android/<locale>/images/) a partir de una única imagen
maestra en assets/logo-master.png o assets/logo-master.jpg.
"""

from pathlib import Path
import sys

try:
    from PIL import Image, ImageDraw, ImageFont, ImageOps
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
FASTLANE_METADATA_DIR = ROOT_DIR / "fastlane" / "metadata" / "android"

BG_COLOR_RGBA = (11, 17, 32, 255)  # #0B1120
ACCENT_CYAN_RGBA = (56, 189, 248, 255)  # #38BDF8
TEXT_PRIMARY_RGBA = (248, 250, 252, 255)  # #F8FAFC
TEXT_MUTED_RGBA = (148, 163, 184, 255)  # #94A3B8

FDROID_LOCALES = {
    "en-US": (
        "OpenSpeaker EQ",
        "Offline DSP Equalizer & Acoustic Driver Protection",
        "100% Local  ·  Zero Telemetry  ·  MIT Open Source",
    ),
    "es-ES": (
        "OpenSpeaker EQ",
        "Ecualizador DSP Offline y Protección Acústica",
        "100 % Local  ·  Cero Telemetría  ·  Código Abierto MIT",
    ),
}

FONT_CANDIDATES_BOLD = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
)

FONT_CANDIDATES_REGULAR = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
)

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


def load_font(candidates: tuple[str, ...], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path_str in candidates:
        font_path = Path(path_str)
        if font_path.is_file():
            try:
                return ImageFont.truetype(str(font_path), size=size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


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


def build_feature_graphic(
    master_rgba: Image.Image,
    title: str,
    subtitle: str,
    tagline: str,
) -> Image.Image:
    width, height = 1024, 500
    canvas = Image.new("RGBA", (width, height), BG_COLOR_RGBA)
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ov_draw = ImageDraw.Draw(overlay)

    # Halo radial sutil detrás del logotipo (#0EA5E9)
    logo_cx, logo_cy = 212, height // 2
    for radius, alpha in ((175, 16), (145, 24), (115, 32)):
        ov_draw.ellipse(
            [
                (logo_cx - radius, logo_cy - radius),
                (logo_cx + radius, logo_cy + radius),
            ],
            fill=(14, 165, 233, alpha),
        )

    # Barras ecualizadoras decorativas sutiles en la parte inferior derecha
    bar_heights = (28, 52, 86, 64, 108, 74, 46, 92, 58, 34)
    bar_w = 10
    bar_gap = 12
    bars_start_x = 368
    bars_base_y = height - 44
    for idx, bh in enumerate(bar_heights):
        bx = bars_start_x + idx * (bar_w + bar_gap)
        ov_draw.rounded_rectangle(
            [(bx, bars_base_y - bh), (bx + bar_w, bars_base_y)],
            radius=4,
            fill=(56, 189, 248, 36),
        )

    canvas = Image.alpha_composite(canvas, overlay)
    draw = ImageDraw.Draw(canvas)

    # Logotipo redondeado a la izquierda
    logo_size = 228
    logo = resize_lanczos(master_rgba, logo_size)
    if not has_transparent_corners(logo):
        logo = apply_rounded_mask(logo, radius_ratio=0.22)
    canvas.paste(logo, (logo_cx - logo_size // 2, logo_cy - logo_size // 2), logo)

    # Tipografía principal
    title_font = load_font(FONT_CANDIDATES_BOLD, 62)
    subtitle_font = load_font(FONT_CANDIDATES_REGULAR, 24)
    tagline_font = load_font(FONT_CANDIDATES_BOLD, 18)

    text_x = 368
    draw.text((text_x, 148), title, font=title_font, fill=TEXT_PRIMARY_RGBA)
    draw.text((text_x, 226), subtitle, font=subtitle_font, fill=TEXT_MUTED_RGBA)
    draw.rectangle([(text_x, 278), (text_x + 88, 282)], fill=ACCENT_CYAN_RGBA)
    draw.text((text_x, 302), tagline, font=tagline_font, fill=ACCENT_CYAN_RGBA)

    return canvas.convert("RGB")


def generate_fdroid_assets(master_rgba: Image.Image) -> None:
    icon_512 = resize_lanczos(master_rgba, 512)
    if not has_transparent_corners(icon_512):
        icon_512 = apply_rounded_mask(icon_512, radius_ratio=0.20)

    for locale, (title, subtitle, tagline) in FDROID_LOCALES.items():
        images_dir = FASTLANE_METADATA_DIR / locale / "images"
        images_dir.mkdir(parents=True, exist_ok=True)

        icon_512.save(images_dir / "icon.png", format="PNG")
        feature = build_feature_graphic(master_rgba, title, subtitle, tagline)
        feature.save(images_dir / "featureGraphic.png", format="PNG")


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
    generate_fdroid_assets(master_rgba)

    print(
        "OK: Íconos Web PWA, Android y recursos gráficos F-Droid/Play "
        f"generados correctamente desde {master_path.relative_to(ROOT_DIR)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
