#!/usr/bin/env python3
"""
sync_version.py
Fuente única de verdad de versión para todo el ecosistema OpenSpeaker EQ.

Lee el archivo raíz `VERSION` (formato SemVer X.Y.Z) y sincroniza o verifica:
  - desktop-windows/src/core/__init__.py (APP_VERSION / VERSION)
  - desktop-windows/installer/openspeaker_eq.iss (y installer.iss si existe)
  - web-pwa/manifest.json, web-pwa/sw.js, web-pwa/index.html, web-pwa/llms.txt
  - browser-extension/manifest.json y manifests/{chromium,firefox}.json
  - android-app/app/build.gradle.kts (versionName + versionCode determinista)
  - ios-app/project.yml, Info.plist y SafariExtension manifest/handler
  - README.md y README.es.md
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def parse_version(raw: str) -> tuple[str, int]:
    clean = str(raw or "").strip()
    match = SEMVER_RE.match(clean)
    if not match:
        raise ValueError(
            f"Versión inválida '{clean}'. Debe cumplir el formato SemVer estricto X.Y.Z (ej. 2.1.1)."
        )
    major, minor, patch = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
    version_code = major * 10000 + minor * 100 + patch
    return clean, version_code


def read_repo_version(repo_root: Path) -> tuple[str, int]:
    version_file = repo_root / "VERSION"
    if not version_file.is_file():
        raise FileNotFoundError(f"No existe el archivo raíz VERSION en: {version_file}")
    return parse_version(version_file.read_text(encoding="utf-8"))


def _sub_required(pattern: str, repl: str, text: str, *, flags: int = 0) -> str:
    new_text, count = re.subn(pattern, repl, text, flags=flags)
    if count == 0:
        return text
    return new_text


def _sync_json_version(text: str, version: str) -> str:
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("El archivo JSON debe contener un objeto en la raíz.")

    if "version" in data:
        data["version"] = version
    else:
        ordered: dict[str, object] = {}
        inserted = False
        for key, val in data.items():
            ordered[key] = val
            if key == "short_name" and not inserted:
                ordered["version"] = version
                inserted = True
        if not inserted:
            ordered["version"] = version
        data = ordered

    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _sync_desktop_init(text: str, version: str) -> str:
    if re.search(r'^APP_VERSION\s*=\s*["\'][^"\']+["\']', text, flags=re.MULTILINE):
        out = re.sub(
            r'^(APP_VERSION\s*=\s*)["\'][^"\']+["\']',
            rf'\1"{version}"',
            text,
            flags=re.MULTILINE,
        )
    else:
        out = text.rstrip() + f'\n\nAPP_VERSION = "{version}"\n'

    if re.search(r'^VERSION\s*=\s*["\'][^"\']+["\']', out, flags=re.MULTILINE):
        out = re.sub(
            r'^(VERSION\s*=\s*)["\'][^"\']+["\']',
            rf'\1"{version}"',
            out,
            flags=re.MULTILINE,
        )
    return out


def _sync_iss(text: str, version: str) -> str:
    out = re.sub(
        r'(#define\s+AppVersion\s+")[^"]+(")',
        rf"\g<1>{version}\g<2>",
        text,
    )
    out = re.sub(
        r'^(AppVersion=)([0-9]+\.[0-9]+\.[0-9]+.*)$',
        rf"\g<1>{version}",
        out,
        flags=re.MULTILINE,
    )
    return out


def _sync_sw_js(text: str, version: str) -> str:
    return re.sub(
        r"(const\s+CACHE_NAME\s*=\s*['\"])openspeaker-eq-v[^'\"]+(['\"])",
        rf"\g<1>openspeaker-eq-v{version}\g<2>",
        text,
    )


def _sync_web_index(text: str, version: str) -> str:
    out = re.sub(
        r'("softwareVersion"\s*:\s*")[^"]+(")',
        rf"\g<1>{version}\g<2>",
        text,
    )
    out = re.sub(r"(Descargas\s+v)\d+\.\d+\.\d+", rf"\g<1>{version}", out)
    out = re.sub(r"(Ecosistema OpenSpeaker EQ\s+v)\d+\.\d+\.\d+", rf"\g<1>{version}", out)
    out = re.sub(r"(Descargar Apps \(v)\d+\.\d+\.\d+(\))", rf"\g<1>{version}\g<2>", out)
    return out


def _sync_web_llms(text: str, version: str) -> str:
    return re.sub(
        r"(Latest Release Downloads \(v)\d+\.\d+\.\d+(\))",
        rf"\g<1>{version}\g<2>",
        text,
    )


def _sync_android_gradle(text: str, version: str, version_code: int) -> str:
    out = re.sub(
        r"(\bversionCode\s*=?\s*)\d+",
        rf"\g<1>{version_code}",
        text,
    )
    out = re.sub(
        r'(\bversionName\s*=?\s*")[^"]+(")',
        rf"\g<1>{version}\g<2>",
        out,
    )
    return out


def _sync_ios_project_yml(text: str, version: str, version_code: int) -> str:
    out = re.sub(
        r'(MARKETING_VERSION:\s*")[^"]+(")',
        rf"\g<1>{version}\g<2>",
        text,
    )
    out = re.sub(
        r'(CURRENT_PROJECT_VERSION:\s*")[^"]+(")',
        rf"\g<1>{version_code}\g<2>",
        out,
    )
    return out


def _sync_ios_plist(text: str, version: str, version_code: int) -> str:
    out = re.sub(
        r"(<key>CFBundleShortVersionString</key>\s*<string>)[^<]+(</string>)",
        rf"\g<1>{version}\g<2>",
        text,
    )
    out = re.sub(
        r"(<key>CFBundleVersion</key>\s*<string>)[^<]+(</string>)",
        rf"\g<1>{version_code}\g<2>",
        out,
    )
    return out


def _sync_safari_handler(text: str, version: str) -> str:
    return re.sub(
        r'(OpenSpeaker EQ Safari Web Extension v)\d+\.\d+\.\d+',
        rf"\g<1>{version}",
        text,
    )


def _sync_readme_en(text: str, version: str) -> str:
    out = re.sub(r"(Release-v)\d+\.\d+\.\d+(-)", rf"\g<1>{version}\g<2>", text)
    out = re.sub(r'(alt="Release v)\d+\.\d+\.\d+(")', rf"\g<1>{version}\g<2>", out)
    out = re.sub(r"(Download v)\d+\.\d+\.\d+", rf"\g<1>{version}", out)
    return out


def _sync_readme_es(text: str, version: str) -> str:
    out = re.sub(r"(Versi%C3%B3n-)\d+\.\d+\.\d+(-)", rf"\g<1>{version}\g<2>", text)
    out = re.sub(r'(alt="Versi(?:ó|o)n )\d+\.\d+\.\d+(")', rf"\g<1>{version}\g<2>", out)
    out = re.sub(r"(Descargar v)\d+\.\d+\.\d+", rf"\g<1>{version}", out)
    out = re.sub(r"`openspeaker-eq-v[^`]+`", f"`openspeaker-eq-v{version}`", out)
    return out


def run_sync(repo_root: Path, *, apply: bool, version_override: str | None = None) -> int:
    if version_override is not None:
        version, version_code = parse_version(version_override)
    else:
        version, version_code = read_repo_version(repo_root)

    targets: list[tuple[Path, bool, object]] = [
        (repo_root / "desktop-windows/src/core/__init__.py", True, lambda s: _sync_desktop_init(s, version)),
        (repo_root / "desktop-windows/installer/openspeaker_eq.iss", True, lambda s: _sync_iss(s, version)),
        (repo_root / "desktop-windows/installer/installer.iss", False, lambda s: _sync_iss(s, version)),
        (repo_root / "web-pwa/manifest.json", True, lambda s: _sync_json_version(s, version)),
        (repo_root / "web-pwa/sw.js", True, lambda s: _sync_sw_js(s, version)),
        (repo_root / "web-pwa/index.html", True, lambda s: _sync_web_index(s, version)),
        (repo_root / "web-pwa/llms.txt", True, lambda s: _sync_web_llms(s, version)),
        (repo_root / "browser-extension/manifest.json", True, lambda s: _sync_json_version(s, version)),
        (repo_root / "browser-extension/manifests/manifest.chromium.json", True, lambda s: _sync_json_version(s, version)),
        (repo_root / "browser-extension/manifests/manifest.firefox.json", True, lambda s: _sync_json_version(s, version)),
        (repo_root / "android-app/app/build.gradle.kts", True, lambda s: _sync_android_gradle(s, version, version_code)),
        (repo_root / "android-app/app/build.gradle", False, lambda s: _sync_android_gradle(s, version, version_code)),
        (repo_root / "ios-app/project.yml", True, lambda s: _sync_ios_project_yml(s, version, version_code)),
        (repo_root / "ios-app/OpenSpeakerEQ/Info.plist", True, lambda s: _sync_ios_plist(s, version, version_code)),
        (repo_root / "ios-app/SafariExtension/Info.plist", True, lambda s: _sync_ios_plist(s, version, version_code)),
        (repo_root / "ios-app/SafariExtension/Resources/manifest.json", True, lambda s: _sync_json_version(s, version)),
        (repo_root / "ios-app/SafariExtension/SafariWebExtensionHandler.swift", True, lambda s: _sync_safari_handler(s, version)),
        (repo_root / "README.md", True, lambda s: _sync_readme_en(s, version)),
        (repo_root / "README.es.md", True, lambda s: _sync_readme_es(s, version)),
    ]

    missing_required: list[str] = []
    out_of_sync: list[str] = []
    updated: list[str] = []

    for file_path, required, transform in targets:
        rel = str(file_path.relative_to(repo_root))
        if not file_path.is_file():
            if required:
                missing_required.append(rel)
            continue

        raw_bytes = file_path.read_bytes()
        use_crlf = b"\r\n" in raw_bytes
        original_text = raw_bytes.decode("utf-8")
        normalized_in = original_text.replace("\r\n", "\n")
        transformed = transform(normalized_in)  # type: ignore[operator]

        if transformed != normalized_in:
            out_of_sync.append(rel)
            if apply:
                final_text = transformed.replace("\n", "\r\n") if use_crlf else transformed
                file_path.write_text(final_text, encoding="utf-8")
                updated.append(rel)

    if missing_required:
        print("ERROR: Faltan archivos obligatorios para sincronizar versión:", file=sys.stderr)
        for rel in missing_required:
            print(f" - {rel}", file=sys.stderr)
        return 1

    if apply:
        print(
            f"SYNC VERSION APPLY OK: v{version} (versionCode={version_code}) — "
            f"{len(updated)} archivo(s) actualizado(s)."
        )
        for rel in updated:
            print(f" * {rel}")
        return 0

    if out_of_sync:
        print(
            f"DESFASE DE VERSIÓN DETECTADO respecto a VERSION={version} (versionCode={version_code}):",
            file=sys.stderr,
        )
        for rel in out_of_sync:
            print(f" - {rel}", file=sys.stderr)
        print("Ejecuta: python scripts/sync_version.py --apply", file=sys.stderr)
        return 1

    print(
        f"SYNC VERSION CHECK OK: Todas las plataformas coinciden con v{version} (versionCode={version_code})."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    default_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(
        description="Sincroniza y valida VERSION en todas las plataformas de OpenSpeaker EQ."
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--apply",
        action="store_true",
        help="Aplica la versión de VERSION a todos los archivos de plataforma.",
    )
    mode_group.add_argument(
        "--check",
        action="store_true",
        help="Verifica sin modificar archivos que todas las plataformas coincidan con VERSION.",
    )
    parser.add_argument(
        "--root",
        default=str(default_root),
        help="Ruta raíz del repositorio.",
    )
    parser.add_argument(
        "--version",
        default=None,
        help="Versión explícita X.Y.Z opcional (por defecto lee VERSION).",
    )
    args = parser.parse_args(argv)

    repo_root = Path(args.root).resolve()
    try:
        return run_sync(repo_root, apply=bool(args.apply), version_override=args.version)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
