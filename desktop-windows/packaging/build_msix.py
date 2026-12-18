#!/usr/bin/env python3
"""
build_msix.py
Empaqueta OpenSpeaker EQ para Windows en formato MSIX (Microsoft Store).

Flujo:
  1. Lee VERSION desde la raíz del repositorio y calcula MSIX_VERSION = X.Y.Z.0.
  2. Renderiza AppxManifest.xml desde AppxManifest.xml.template con escape XML seguro.
  3. Genera los 4 íconos PNG obligatorios de MSIX desde assets/logo-master.png con Pillow:
     - StoreLogo.png (50x50)
     - Square44x44Logo.png (44x44)
     - Square150x150Logo.png (150x150)
     - Wide310x150Logo.png (310x150 centrado sobre #0B1120)
  4. Prepara el directorio de staging copiando dist/OpenSpeakerEQ/*, presets/, data/,
     README.md, README.es.md, LICENSE y AppxManifest.xml.
  5. Localiza la versión más reciente de makeappx.exe en Windows Kits 10 y ejecuta:
     makeappx.exe pack /d <staging> /p <output_msix> /o
  6. Verifica que OpenSpeaker-EQ-v<VERSION>-MicrosoftStore.msix exista y no esté vacío.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
MSIX_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+\.0$")
DARK_BG_RGBA = (11, 17, 32, 255)  # #0B1120

DEFAULT_IDENTITY_NAME = "DevFoundry.OpenSpeakerEQ"
DEFAULT_PUBLISHER = "CN=DevFoundry"
DEFAULT_PUBLISHER_DISPLAY_NAME = "DevFoundry"


def read_msix_version(repo_root: Path) -> tuple[str, str]:
    """Lee VERSION (X.Y.Z) y deriva la versión MSIX estricta (X.Y.Z.0)."""
    version_file = repo_root / "VERSION"
    if not version_file.is_file():
        raise FileNotFoundError(f"No existe el archivo VERSION en: {version_file}")
    semver = version_file.read_text(encoding="utf-8").strip()
    if not SEMVER_RE.match(semver):
        raise ValueError(f"VERSION inválida '{semver}'. Debe tener formato X.Y.Z.")
    msix_version = f"{semver}.0"
    if not MSIX_VERSION_RE.match(msix_version):
        raise ValueError(f"MSIX_VERSION inválida '{msix_version}'. Debe tener formato X.Y.Z.0.")
    return semver, msix_version


def get_msix_identity() -> tuple[str, str, str]:
    """Lee la identidad de Partner Center desde variables de entorno con defaults seguros."""
    identity_name = os.environ.get("MSIX_IDENTITY_NAME", "").strip() or DEFAULT_IDENTITY_NAME
    publisher = os.environ.get("MSIX_PUBLISHER", "").strip() or DEFAULT_PUBLISHER
    publisher_display = (
        os.environ.get("MSIX_PUBLISHER_DISPLAY_NAME", "").strip()
        or DEFAULT_PUBLISHER_DISPLAY_NAME
    )
    return identity_name, publisher, publisher_display


def render_manifest(
    template_path: Path,
    identity_name: str,
    publisher: str,
    publisher_display_name: str,
    msix_version: str,
) -> str:
    """Renderiza AppxManifest.xml reemplazando marcadores con escape XML."""
    if not template_path.is_file():
        raise FileNotFoundError(f"No existe la plantilla AppxManifest: {template_path}")

    template = template_path.read_text(encoding="utf-8")
    replacements = {
        "__MSIX_IDENTITY_NAME__": xml_escape(identity_name, {'"': "&quot;"}),
        "__MSIX_PUBLISHER__": xml_escape(publisher, {'"': "&quot;"}),
        "__MSIX_PUBLISHER_DISPLAY_NAME__": xml_escape(publisher_display_name, {'"': "&quot;"}),
        "__MSIX_VERSION__": xml_escape(msix_version, {'"': "&quot;"}),
    }

    rendered = template
    for marker, value in replacements.items():
        if marker not in rendered:
            raise ValueError(f"Falta el marcador obligatorio {marker} en {template_path}")
        rendered = rendered.replace(marker, value)
    return rendered


def generate_msix_assets(logo_path: Path, assets_dir: Path) -> None:
    """Genera los 4 PNG requeridos por Microsoft Store desde assets/logo-master.png."""
    if not logo_path.is_file():
        raise FileNotFoundError(f"No se encontró el logo maestro en: {logo_path}")

    try:
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError(
            "Pillow es requerido para generar los íconos MSIX. Instala con: pip install Pillow"
        ) from exc

    assets_dir.mkdir(parents=True, exist_ok=True)
    resampling = getattr(Image, "Resampling", Image).LANCZOS

    with Image.open(logo_path) as raw_logo:
        logo = raw_logo.convert("RGBA")

        for filename, size in (
            ("StoreLogo.png", (50, 50)),
            ("Square44x44Logo.png", (44, 44)),
            ("Square150x150Logo.png", (150, 150)),
        ):
            resized = logo.resize(size, resampling)
            resized.save(assets_dir / filename, format="PNG")

        wide_canvas = Image.new("RGBA", (310, 150), DARK_BG_RGBA)
        logo_height = 116
        aspect = logo.width / max(logo.height, 1)
        logo_width = min(int(round(logo_height * aspect)), 280)
        wide_logo = logo.resize((logo_width, logo_height), resampling)
        offset_x = (310 - logo_width) // 2
        offset_y = (150 - logo_height) // 2
        wide_canvas.alpha_composite(wide_logo, dest=(offset_x, offset_y))
        wide_canvas.save(assets_dir / "Wide310x150Logo.png", format="PNG")


def stage_package_files(
    repo_root: Path,
    dist_dir: Path,
    staging_dir: Path,
    manifest_xml: str,
    logo_path: Path,
) -> None:
    """Construye el árbol de staging listo para makeappx.exe pack."""
    if not dist_dir.is_dir():
        raise FileNotFoundError(f"No existe el directorio PyInstaller --onedir: {dist_dir}")

    exe_path = dist_dir / "OpenSpeakerEQ.exe"
    if not exe_path.is_file():
        raise FileNotFoundError(f"No se encontró OpenSpeakerEQ.exe en: {exe_path}")

    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)

    for item in dist_dir.iterdir():
        dest = staging_dir / item.name
        if item.is_dir():
            shutil.copytree(item, dest, dirs_exist_ok=True)
        else:
            shutil.copy2(item, dest)

    for dir_name in ("presets", "data"):
        src_dir = repo_root / dir_name
        if src_dir.is_dir():
            shutil.copytree(src_dir, staging_dir / dir_name, dirs_exist_ok=True)

    for doc_name in ("README.md", "README.es.md", "LICENSE"):
        src_file = repo_root / doc_name
        if src_file.is_file():
            shutil.copy2(src_file, staging_dir / doc_name)

    generate_msix_assets(logo_path, staging_dir / "Assets")
    (staging_dir / "AppxManifest.xml").write_text(manifest_xml, encoding="utf-8")


def _version_sort_key(version_text: str) -> tuple[int, ...]:
    parts = re.findall(r"\d+", version_text)
    return tuple(int(p) for p in parts) if parts else (0,)


def find_makeappx() -> Path | None:
    """Localiza la versión más reciente de makeappx.exe en Windows Kits 10 o en PATH."""
    kits_root = Path(r"C:\Program Files (x86)\Windows Kits\10\bin")
    candidates: list[Path] = []
    if kits_root.is_dir():
        for match in kits_root.glob("*/x64/makeappx.exe"):
            if match.is_file():
                candidates.append(match)
    if candidates:
        candidates.sort(key=lambda p: _version_sort_key(p.parent.parent.name), reverse=True)
        return candidates[0]

    which_path = shutil.which("makeappx.exe") or shutil.which("makeappx")
    return Path(which_path) if which_path else None


def pack_msix(makeappx_path: Path, staging_dir: Path, output_msix: Path) -> None:
    """Empaqueta el directorio staging en un archivo MSIX usando makeappx.exe."""
    output_msix.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(makeappx_path),
        "pack",
        "/d",
        str(staging_dir),
        "/p",
        str(output_msix),
        "/o",
    ]
    print(f"Ejecutando: {' '.join(cmd)}")
    subprocess.run(cmd, check=True)

    if not output_msix.is_file() or output_msix.stat().st_size <= 0:
        raise RuntimeError(f"El paquete MSIX no se generó o está vacío: {output_msix}")


def main(argv: list[str] | None = None) -> int:
    default_repo_root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(
        description="Empaqueta OpenSpeaker EQ (PyInstaller --onedir) como MSIX para Microsoft Store."
    )
    parser.add_argument(
        "--dist-dir",
        default=str(default_repo_root / "dist" / "OpenSpeakerEQ"),
        help="Ruta a la salida --onedir de PyInstaller (dist/OpenSpeakerEQ).",
    )
    parser.add_argument(
        "--staging-dir",
        default=str(default_repo_root / "build" / "msix-staging"),
        help="Directorio temporal de staging para makeappx.exe.",
    )
    parser.add_argument(
        "--output-dir",
        default=str(default_repo_root / "dist-msix"),
        help="Directorio de salida donde se escribirá el archivo .msix.",
    )
    parser.add_argument(
        "--skip-pack",
        action="store_true",
        help="Genera el staging y AppxManifest.xml sin invocar makeappx.exe.",
    )
    args = parser.parse_args(argv)

    repo_root = default_repo_root
    packaging_dir = Path(__file__).resolve().parent
    template_path = packaging_dir / "AppxManifest.xml.template"
    logo_path = repo_root / "assets" / "logo-master.png"

    semver, msix_version = read_msix_version(repo_root)
    identity_name, publisher, publisher_display_name = get_msix_identity()

    manifest_xml = render_manifest(
        template_path=template_path,
        identity_name=identity_name,
        publisher=publisher,
        publisher_display_name=publisher_display_name,
        msix_version=msix_version,
    )

    dist_dir = Path(args.dist_dir).resolve()
    staging_dir = Path(args.staging_dir).resolve()
    output_dir = Path(args.output_dir).resolve()
    output_msix = output_dir / f"OpenSpeaker-EQ-v{semver}-MicrosoftStore.msix"

    stage_package_files(
        repo_root=repo_root,
        dist_dir=dist_dir,
        staging_dir=staging_dir,
        manifest_xml=manifest_xml,
        logo_path=logo_path,
    )

    print(f"Staging MSIX listo en: {staging_dir}")
    print(f"Identity={identity_name} | Publisher={publisher} | Version={msix_version}")

    if args.skip_pack:
        print("Modo --skip-pack activo: se omite la ejecución de makeappx.exe.")
        return 0

    makeappx = find_makeappx()
    if makeappx is None:
        raise FileNotFoundError(
            "No se encontró makeappx.exe en C:\\Program Files (x86)\\Windows Kits\\10\\bin\\*\\x64\\makeappx.exe ni en PATH."
        )

    pack_msix(makeappx, staging_dir, output_msix)
    size_bytes = output_msix.stat().st_size
    print(f"MSIX generado correctamente: {output_msix} ({size_bytes} bytes)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
