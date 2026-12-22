#!/usr/bin/env python3
"""
build_fdroid_repo.py
Genera un repositorio F-Droid propio, firmado y listo para publicarse en GitHub Pages
bajo https://devfoundry-io.github.io/open-speaker-eq/fdroid/repo sin subir APKs a main.

Flujo:
  1. Detecta el applicationId real del flavor `foss` en android-app/app/build.gradle.kts.
  2. Construye el workspace temporal esperado por fdroidserver:
     - repo/ con los APK descargados y repo-icon.png (512x512).
     - metadata/<foss_application_id>.yml y metadatos localizados Fastlane (es-ES, en-US).
     - config.yml con permisos estrictos 0o600 (requisito obligatorio de fdroidserver).
  3. Ejecuta `fdroid update --create-metadata --pretty` con ANDROID_HOME y build-tools en PATH.
  4. Valida los índices firmados (repo/index-v1.jar y/o repo/index-v2.json + repo/entry.jar).
  5. Extrae la huella SHA-256 del keystore con `keytool -list -v` (sin exponer contraseñas).
  6. Publica en --out-dir únicamente:
     - repo/ (NUNCA config.yml, .jks ni archivos temporales con credenciales).
     - qr.svg generado con segno.
     - index.html en tema oscuro con botón fdroidrepos://, QR, URL copiable y huella SHA-256.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_URL = "https://devfoundry-io.github.io/open-speaker-eq/fdroid/repo"
REPO_DEEP_LINK_BASE = "fdroidrepos://devfoundry-io.github.io/open-speaker-eq/fdroid/repo"
REPO_NAME = "OpenSpeaker EQ (FOSS)"
REPO_DESCRIPTION = (
    "Repositorio oficial F-Droid de OpenSpeaker EQ. Actualizaciones automáticas y "
    "verificadas desde GitHub Releases (100 % offline, 0 telemetría)."
)
SOURCE_CODE_URL = "https://github.com/devfoundry-io/open-speaker-eq"
ISSUE_TRACKER_URL = "https://github.com/devfoundry-io/open-speaker-eq/issues"
CHANGELOG_URL = "https://github.com/devfoundry-io/open-speaker-eq/releases"
WEBSITE_URL = "https://devfoundry-io.github.io/open-speaker-eq/"
DEFAULT_FOSS_APP_ID = "com.openspeakereq.foss"
LOCALES = ("es-ES", "en-US")


def detect_foss_application_id(repo_root: Path) -> str:
    """Extrae el applicationId real del flavor `foss` desde android-app/app/build.gradle.kts."""
    gradle_kts = repo_root / "android-app" / "app" / "build.gradle.kts"
    if not gradle_kts.is_file():
        return DEFAULT_FOSS_APP_ID

    content = gradle_kts.read_text(encoding="utf-8")
    base_match = re.search(r'applicationId\s*=\s*"([^"]+)"', content)
    base_id = base_match.group(1).strip() if base_match else "com.openspeakereq"

    foss_block = re.search(
        r'create\s*\(\s*"foss"\s*\)\s*\{([^}]*)\}',
        content,
        flags=re.DOTALL,
    )
    if foss_block:
        suffix_match = re.search(
            r'applicationIdSuffix\s*=\s*"([^"]*)"',
            foss_block.group(1),
        )
        suffix = suffix_match.group(1).strip() if suffix_match else ""
        return f"{base_id}{suffix}"

    return DEFAULT_FOSS_APP_ID


def read_keystore_env() -> dict[str, str]:
    """Lee y valida las 4 variables de entorno obligatorias del keystore F-Droid."""
    keys = (
        "FDROID_KEYSTORE_PATH",
        "FDROID_KEYSTORE_PASSWORD",
        "FDROID_KEY_ALIAS",
        "FDROID_KEY_PASSWORD",
    )
    values = {k: os.environ.get(k, "").strip() for k in keys}
    missing = [k for k, v in values.items() if not v]
    if missing:
        raise ValueError(
            f"Faltan variables de entorno del keystore F-Droid: {', '.join(missing)}"
        )

    keystore_path = Path(values["FDROID_KEYSTORE_PATH"]).resolve()
    if not keystore_path.is_file():
        raise FileNotFoundError(f"No existe el keystore F-Droid en: {keystore_path}")

    values["FDROID_KEYSTORE_PATH"] = str(keystore_path)
    return values


def generate_repo_icon(logo_path: Path, dest_path: Path) -> None:
    """Genera repo-icon.png de 512x512 desde assets/logo-master.png usando Pillow."""
    if not logo_path.is_file():
        raise FileNotFoundError(f"No se encontró el logo maestro en: {logo_path}")

    from PIL import Image

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    resampling = getattr(Image, "Resampling", Image).LANCZOS
    with Image.open(logo_path) as raw:
        img = raw.convert("RGBA").resize((512, 512), resampling)
        img.save(dest_path, format="PNG")


def copy_apks(apks_dir: Path, repo_dir: Path) -> list[Path]:
    """Copia los APKs válidos (.apk no vacíos) al directorio repo/ de fdroidserver."""
    if not apks_dir.is_dir():
        raise FileNotFoundError(f"No existe el directorio de APKs: {apks_dir}")

    apks = sorted(p for p in apks_dir.glob("*.apk") if p.is_file() and p.stat().st_size > 0)
    if not apks:
        raise ValueError(f"No se encontraron archivos .apk válidos en: {apks_dir}")

    repo_dir.mkdir(parents=True, exist_ok=True)
    copied: list[Path] = []
    for apk in apks:
        dest = repo_dir / apk.name
        shutil.copy2(apk, dest)
        copied.append(dest)
    return copied


def write_metadata_yaml(metadata_dir: Path, app_id: str) -> Path:
    """Genera metadata/<foss_application_id>.yml con los campos base para fdroidserver."""
    metadata_dir.mkdir(parents=True, exist_ok=True)
    yaml_path = metadata_dir / f"{app_id}.yml"
    content = "\n".join(
        [
            "Categories:",
            "  - Multimedia",
            "License: MIT",
            "AuthorName: DevFoundry",
            "Name: OpenSpeaker EQ",
            f"SourceCode: {SOURCE_CODE_URL}",
            f"IssueTracker: {ISSUE_TRACKER_URL}",
            f"Changelog: {CHANGELOG_URL}",
            f"WebSite: {WEBSITE_URL}",
            "AutoName: OpenSpeaker EQ",
            "",
        ]
    )
    yaml_path.write_text(content, encoding="utf-8")
    return yaml_path


def copy_fastlane_metadata(repo_root: Path, metadata_dir: Path, app_id: str) -> list[str]:
    """Copia metadatos localizados Fastlane (es-ES y en-US) hacia metadata/<app_id>/."""
    src_base = repo_root / "fastlane" / "metadata" / "android"
    if not src_base.is_dir():
        return []

    dst_base = metadata_dir / app_id
    copied_locales: list[str] = []
    for locale in LOCALES:
        src_locale = src_base / locale
        if not src_locale.is_dir():
            continue
        dst_locale = dst_base / locale
        dst_locale.mkdir(parents=True, exist_ok=True)

        for filename in ("title.txt", "short_description.txt", "full_description.txt"):
            src_file = src_locale / filename
            if src_file.is_file():
                shutil.copy2(src_file, dst_locale / filename)

        for subdir in ("changelogs", "images"):
            src_sub = src_locale / subdir
            if src_sub.is_dir():
                shutil.copytree(src_sub, dst_locale / subdir, dirs_exist_ok=True)

        copied_locales.append(locale)
    return copied_locales


def render_config_yml(keystore_env: dict[str, str]) -> str:
    """Construye el contenido YAML seguro de config.yml para fdroidserver."""
    def q(value: str) -> str:
        return json.dumps(value, ensure_ascii=False)

    return "\n".join(
        [
            f"repo_url: {q(REPO_URL)}",
            f"repo_name: {q(REPO_NAME)}",
            'repo_icon: "repo-icon.png"',
            f"repo_description: {q(REPO_DESCRIPTION)}",
            "archive_older: 0",
            f"keystore: {q(keystore_env['FDROID_KEYSTORE_PATH'])}",
            f"repo_keyalias: {q(keystore_env['FDROID_KEY_ALIAS'])}",
            f"keystorepass: {q(keystore_env['FDROID_KEYSTORE_PASSWORD'])}",
            f"keypass: {q(keystore_env['FDROID_KEY_PASSWORD'])}",
            "",
        ]
    )


def write_secure_config_yml(work_dir: Path, keystore_env: dict[str, str]) -> Path:
    """Escribe config.yml con permisos estrictos 0o600 desde su creación."""
    config_path = work_dir / "config.yml"
    if config_path.exists():
        config_path.unlink()

    fd = os.open(
        str(config_path),
        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
        0o600,
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(render_config_yml(keystore_env))
    except Exception:
        if config_path.exists():
            config_path.unlink()
        raise

    os.chmod(config_path, 0o600)
    return config_path


def _version_sort_key(text: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", text)
    return tuple(int(n) for n in nums) if nums else (0,)


def build_android_env() -> dict[str, str]:
    """Asegura ANDROID_HOME y la versión más reciente de build-tools en PATH."""
    env = os.environ.copy()
    sdk_root = (
        env.get("ANDROID_HOME")
        or env.get("ANDROID_SDK_ROOT")
        or "/usr/local/lib/android/sdk"
    )
    sdk_path = Path(sdk_root)
    if sdk_path.is_dir():
        env["ANDROID_HOME"] = str(sdk_path)
        env["ANDROID_SDK_ROOT"] = str(sdk_path)
        build_tools_root = sdk_path / "build-tools"
        if build_tools_root.is_dir():
            versions = [p for p in build_tools_root.iterdir() if p.is_dir()]
            if versions:
                versions.sort(key=lambda p: _version_sort_key(p.name), reverse=True)
                latest_bt = str(versions[0])
                current_path = env.get("PATH", "")
                if latest_bt not in current_path.split(os.pathsep):
                    env["PATH"] = f"{latest_bt}{os.pathsep}{current_path}"
    return env


def run_fdroid_update(work_dir: Path, env: dict[str, str]) -> None:
    """Ejecuta `fdroid update --create-metadata --pretty` y valida los índices firmados."""
    fdroid_bin = shutil.which("fdroid", path=env.get("PATH"))
    if not fdroid_bin:
        raise FileNotFoundError(
            "No se encontró el binario 'fdroid' en PATH. Instala con: pip install fdroidserver"
        )

    cmd = [fdroid_bin, "update", "--create-metadata", "--pretty"]
    print(f"Ejecutando: {' '.join(cmd)} (cwd={work_dir})")
    subprocess.run(cmd, cwd=str(work_dir), env=env, check=True)

    repo_dir = work_dir / "repo"
    index_v1_jar = repo_dir / "index-v1.jar"
    index_v2_json = repo_dir / "index-v2.json"
    entry_jar = repo_dir / "entry.jar"

    has_v1 = index_v1_jar.is_file() and index_v1_jar.stat().st_size > 0
    has_v2 = (
        index_v2_json.is_file()
        and index_v2_json.stat().st_size > 0
        and entry_jar.is_file()
        and entry_jar.stat().st_size > 0
    )
    if not (has_v1 or has_v2):
        raise RuntimeError(
            "fdroid update finalizó sin generar índices firmados válidos "
            "(repo/index-v1.jar o repo/index-v2.json + repo/entry.jar)."
        )


def parse_sha256_fingerprint(keytool_output: str) -> tuple[str, str]:
    """Extrae la huella SHA-256 en formato hex continuo y agrupado de 4 en 4."""
    match = re.search(r"SHA256:\s*([0-9A-Fa-f:]+)", keytool_output)
    if not match:
        raise ValueError("No se pudo extraer la huella SHA256 de la salida de keytool.")
    raw_hex = re.sub(r"[^0-9A-Fa-f]", "", match.group(1)).upper()
    if len(raw_hex) != 64:
        raise ValueError(f"Longitud inesperada de huella SHA-256 ({len(raw_hex)} caracteres).")
    grouped = " ".join(raw_hex[i : i + 4] for i in range(0, 64, 4))
    return raw_hex, grouped


def extract_keystore_fingerprint(keystore_env: dict[str, str]) -> tuple[str, str]:
    """Obtiene la huella SHA-256 del keystore usando keytool sin pasar la clave por CLI."""
    keytool_bin = shutil.which("keytool")
    if not keytool_bin:
        raise FileNotFoundError("No se encontró 'keytool' en PATH (se requiere JDK 17).")

    env = os.environ.copy()
    env["FDROID_KEYTOOL_STOREPASS"] = keystore_env["FDROID_KEYSTORE_PASSWORD"]
    cmd = [
        keytool_bin,
        "-list",
        "-v",
        "-keystore",
        keystore_env["FDROID_KEYSTORE_PATH"],
        "-alias",
        keystore_env["FDROID_KEY_ALIAS"],
        "-storepass:env",
        "FDROID_KEYTOOL_STOREPASS",
    ]
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, check=True)
    return parse_sha256_fingerprint(proc.stdout)


def generate_qr_svg(url: str, dest_path: Path) -> None:
    """Genera qr.svg determinista con segno apuntando a la URL del repositorio con fingerprint."""
    import segno

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    qr = segno.make(url, error="m")
    qr.save(str(dest_path), scale=6, border=2, dark="#0B1120", light="#FFFFFF")


def render_index_html(
    fingerprint_hex: str,
    fingerprint_grouped: str,
    app_id: str,
    apk_names: list[str],
) -> str:
    """Genera la página oscura de instalación del repositorio F-Droid (0 recursos externos)."""
    repo_url_with_fp = f"{REPO_URL}?fingerprint={fingerprint_hex}"
    deep_link = f"{REPO_DEEP_LINK_BASE}?fingerprint={fingerprint_hex}"

    safe_repo_url = html.escape(REPO_URL, quote=True)
    safe_repo_url_fp = html.escape(repo_url_with_fp, quote=True)
    safe_deep_link = html.escape(deep_link, quote=True)
    safe_fp_hex = html.escape(fingerprint_hex, quote=True)
    safe_fp_grouped = html.escape(fingerprint_grouped, quote=True)
    safe_app_id = html.escape(app_id, quote=True)
    apks_html = "".join(
        f'<li><code>{html.escape(name)}</code></li>' for name in apk_names
    )

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>OpenSpeaker EQ — Repositorio F-Droid Oficial</title>
  <meta name="description" content="Repositorio F-Droid propio de OpenSpeaker EQ ({safe_app_id}) para actualizaciones automáticas y verificadas. 100 % offline, 0 telemetría." />
  <meta name="theme-color" content="#0B1120" />
  <link rel="icon" type="image/png" href="./repo/repo-icon.png" />
  <style>
    :root {{
      color-scheme: dark;
      --bg: #0B1120;
      --surface: #111827;
      --surface-alt: #0F172A;
      --border: #1E293B;
      --text: #F8FAFC;
      --muted: #94A3B8;
      --accent: #38BDF8;
      --accent-hover: #0EA5E9;
      --ok: #22C55E;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      min-height: 100vh;
      font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
      background: radial-gradient(circle at top, #132038 0%, var(--bg) 55%);
      color: var(--text);
      display: flex;
      justify-content: center;
      padding: 2rem 1rem 3rem;
      line-height: 1.55;
    }}
    main {{
      width: 100%;
      max-width: 720px;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 18px;
      padding: 2rem;
      box-shadow: 0 24px 64px rgba(0, 0, 0, 0.45);
    }}
    header {{
      display: flex;
      align-items: center;
      gap: 1rem;
      margin-bottom: 1.5rem;
    }}
    header img {{
      width: 64px;
      height: 64px;
      border-radius: 14px;
      border: 1px solid var(--border);
      flex-shrink: 0;
    }}
    h1 {{
      margin: 0;
      font-size: 1.5rem;
      letter-spacing: -0.02em;
    }}
    .subtitle {{
      margin: 0.2rem 0 0;
      color: var(--muted);
      font-size: 0.95rem;
    }}
    .install-grid {{
      display: grid;
      grid-template-columns: 196px 1fr;
      gap: 1.5rem;
      align-items: center;
      background: var(--surface-alt);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 1.25rem;
      margin-bottom: 1.5rem;
    }}
    .qr-box {{
      background: #FFFFFF;
      padding: 0.65rem;
      border-radius: 12px;
      display: flex;
      align-items: center;
      justify-content: center;
    }}
    .qr-box img {{
      width: 100%;
      height: auto;
      display: block;
    }}
    .cta {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 100%;
      padding: 0.85rem 1.2rem;
      background: var(--accent);
      color: #06131F;
      font-weight: 700;
      font-size: 1rem;
      text-decoration: none;
      border-radius: 10px;
      transition: background 0.15s ease;
    }}
    .cta:hover {{
      background: var(--accent-hover);
    }}
    .hint {{
      margin: 0.75rem 0 0;
      font-size: 0.88rem;
      color: var(--muted);
    }}
    .field {{
      margin-bottom: 1.1rem;
    }}
    label {{
      display: block;
      font-size: 0.82rem;
      font-weight: 600;
      color: var(--muted);
      text-transform: uppercase;
      letter-spacing: 0.05em;
      margin-bottom: 0.35rem;
    }}
    .copy-row {{
      display: flex;
      gap: 0.5rem;
      align-items: stretch;
    }}
    code.block {{
      flex: 1;
      display: block;
      background: var(--surface-alt);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 0.7rem 0.85rem;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 0.84rem;
      color: var(--text);
      word-break: break-all;
    }}
    button.copy-btn {{
      background: transparent;
      color: var(--accent);
      border: 1px solid var(--accent);
      border-radius: 8px;
      padding: 0 0.9rem;
      font-weight: 600;
      font-size: 0.85rem;
      cursor: pointer;
      white-space: nowrap;
    }}
    button.copy-btn:hover {{
      background: rgba(56, 189, 248, 0.12);
    }}
    button.copy-btn.copied {{
      color: var(--ok);
      border-color: var(--ok);
    }}
    details {{
      margin-top: 1.25rem;
      background: var(--surface-alt);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 0.75rem 1rem;
      font-size: 0.9rem;
    }}
    summary {{
      cursor: pointer;
      font-weight: 600;
      color: var(--text);
    }}
    details ul {{
      margin: 0.65rem 0 0;
      padding-left: 1.2rem;
      color: var(--muted);
    }}
    footer {{
      margin-top: 1.75rem;
      padding-top: 1.1rem;
      border-top: 1px solid var(--border);
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      gap: 0.75rem;
      font-size: 0.88rem;
      color: var(--muted);
    }}
    footer a {{
      color: var(--accent);
      text-decoration: none;
    }}
    footer a:hover {{
      text-decoration: underline;
    }}
    @media (max-width: 600px) {{
      main {{ padding: 1.35rem; }}
      .install-grid {{ grid-template-columns: 1fr; text-align: center; }}
      .qr-box {{ max-width: 210px; margin: 0 auto; }}
      .copy-row {{ flex-direction: column; }}
      button.copy-btn {{ padding: 0.65rem; }}
    }}
  </style>
</head>
<body>
  <main>
    <header>
      <img src="./repo/repo-icon.png" alt="Logo de OpenSpeaker EQ" width="64" height="64" />
      <div>
        <h1>OpenSpeaker EQ · Repositorio F-Droid</h1>
        <p class="subtitle">Paquete FOSS <code>{safe_app_id}</code> · 100 % offline · $0 · 0 telemetría</p>
      </div>
    </header>

    <section class="install-grid" aria-label="Instalación rápida en F-Droid">
      <div class="qr-box">
        <img src="./qr.svg" alt="Código QR del repositorio F-Droid de OpenSpeaker EQ" width="180" height="180" />
      </div>
      <div>
        <a class="cta" href="{safe_deep_link}">Añadir a F-Droid / Droid-ify / Neo Store</a>
        <p class="hint">
          Pulsa el botón desde tu Android o escanea el código QR dentro de <strong>F-Droid</strong>,
          <strong>Droid-ify</strong> o <strong>Neo Store</strong> para recibir actualizaciones automáticas y verificadas.
        </p>
      </div>
    </section>

    <section aria-label="Datos manuales del repositorio">
      <div class="field">
        <label for="repo-url">URL del repositorio</label>
        <div class="copy-row">
          <code id="repo-url" class="block">{safe_repo_url}</code>
          <button type="button" class="copy-btn" data-copy="{safe_repo_url}">Copiar URL</button>
        </div>
      </div>

      <div class="field">
        <label for="repo-fp">Huella digital SHA-256 (verificación de firma)</label>
        <div class="copy-row">
          <code id="repo-fp" class="block">{safe_fp_grouped}</code>
          <button type="button" class="copy-btn" data-copy="{safe_fp_hex}">Copiar hex</button>
        </div>
      </div>
    </section>

    <details>
      <summary>APKs incluidos en este índice ({len(apk_names)})</summary>
      <ul>
        {apks_html}
      </ul>
      <p class="hint">URL completa con huella: <code>{safe_repo_url_fp}</code></p>
    </details>

    <footer>
      <a href="../">&larr; Volver a la Web PWA de OpenSpeaker EQ</a>
      <a href="{SOURCE_CODE_URL}/releases" target="_blank" rel="noopener noreferrer">GitHub Releases</a>
    </footer>
  </main>

  <script>
    (function () {{
      var buttons = document.querySelectorAll(".copy-btn");
      buttons.forEach(function (btn) {{
        btn.addEventListener("click", function () {{
          var value = btn.getAttribute("data-copy") || "";
          var original = btn.textContent;
          function markCopied() {{
            btn.textContent = "Copiado";
            btn.classList.add("copied");
            window.setTimeout(function () {{
              btn.textContent = original;
              btn.classList.remove("copied");
            }}, 1800);
          }}
          if (navigator.clipboard && navigator.clipboard.writeText) {{
            navigator.clipboard.writeText(value).then(markCopied).catch(function () {{
              fallbackCopy(value, markCopied);
            }});
          }} else {{
            fallbackCopy(value, markCopied);
          }}
        }});
      }});
      function fallbackCopy(text, done) {{
        var ta = document.createElement("textarea");
        ta.value = text;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        try {{
          document.execCommand("copy");
          done();
        }} catch (_) {{}}
        document.body.removeChild(ta);
      }}
    }})();
  </script>
</body>
</html>
"""


def assert_public_dir_clean(out_dir: Path) -> None:
    """Garantiza que ningún archivo secreto (config.yml, .jks, .keystore) llegue a --out-dir."""
    forbidden_names = {"config.yml", "config.py"}
    forbidden_suffixes = {".jks", ".keystore", ".p12", ".pfx"}
    for item in out_dir.rglob("*"):
        if not item.is_file():
            continue
        if item.name.lower() in forbidden_names or item.suffix.lower() in forbidden_suffixes:
            raise RuntimeError(
                f"ERROR DE SEGURIDAD: Archivo prohibido detectado en salida pública: {item}"
            )


def publish_public_output(
    work_dir: Path,
    out_dir: Path,
    fingerprint_hex: str,
    fingerprint_grouped: str,
    app_id: str,
    apk_names: list[str],
) -> None:
    """Copia únicamente repo/ + qr.svg + index.html hacia --out-dir."""
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    shutil.copytree(work_dir / "repo", out_dir / "repo")
    repo_url_with_fp = f"{REPO_URL}?fingerprint={fingerprint_hex}"
    generate_qr_svg(repo_url_with_fp, out_dir / "qr.svg")
    index_html = render_index_html(
        fingerprint_hex=fingerprint_hex,
        fingerprint_grouped=fingerprint_grouped,
        app_id=app_id,
        apk_names=apk_names,
    )
    (out_dir / "index.html").write_text(index_html, encoding="utf-8")

    assert_public_dir_clean(out_dir)


def main(argv: list[str] | None = None) -> int:
    default_repo_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(
        description="Construye el repositorio F-Droid propio de OpenSpeaker EQ para GitHub Pages."
    )
    parser.add_argument(
        "--work-dir",
        default=os.environ.get("FDROID_WORK_DIR", ""),
        help="Directorio temporal de trabajo para fdroidserver.",
    )
    parser.add_argument(
        "--apks-dir",
        default=os.environ.get("FDROID_APKS_DIR", ""),
        help="Directorio con los APK FOSS descargados desde GitHub Releases.",
    )
    parser.add_argument(
        "--out-dir",
        default=os.environ.get("FDROID_OUT_DIR", ""),
        help="Directorio de salida pública (repo/, qr.svg, index.html).",
    )
    parser.add_argument(
        "--repo-root",
        default=str(default_repo_root),
        help="Ruta raíz del repositorio git OpenSpeaker EQ.",
    )
    args = parser.parse_args(argv)

    if not args.work_dir or not args.apks_dir or not args.out_dir:
        parser.error("Debes especificar --work-dir, --apks-dir y --out-dir.")

    repo_root = Path(args.repo_root).resolve()
    work_dir = Path(args.work_dir).resolve()
    apks_dir = Path(args.apks_dir).resolve()
    out_dir = Path(args.out_dir).resolve()

    if work_dir == out_dir or work_dir in out_dir.parents or out_dir in work_dir.parents:
        raise ValueError("--work-dir y --out-dir deben ser directorios completamente separados.")

    keystore_env = read_keystore_env()
    app_id = detect_foss_application_id(repo_root)
    print(f"Paquete FOSS detectado: {app_id}")

    if work_dir.exists():
        shutil.rmtree(work_dir)
    repo_dir = work_dir / "repo"
    metadata_dir = work_dir / "metadata"
    repo_dir.mkdir(parents=True, exist_ok=True)
    metadata_dir.mkdir(parents=True, exist_ok=True)

    copied_apks = copy_apks(apks_dir, repo_dir)
    generate_repo_icon(repo_root / "assets" / "logo-master.png", repo_dir / "repo-icon.png")
    write_metadata_yaml(metadata_dir, app_id)
    locales = copy_fastlane_metadata(repo_root, metadata_dir, app_id)
    print(f"Metadatos Fastlane copiados para: {', '.join(locales) if locales else 'ninguno'}")

    write_secure_config_yml(work_dir, keystore_env)
    android_env = build_android_env()
    run_fdroid_update(work_dir, android_env)

    fingerprint_hex, fingerprint_grouped = extract_keystore_fingerprint(keystore_env)
    publish_public_output(
        work_dir=work_dir,
        out_dir=out_dir,
        fingerprint_hex=fingerprint_hex,
        fingerprint_grouped=fingerprint_grouped,
        app_id=app_id,
        apk_names=[p.name for p in copied_apks],
    )

    print(f"Repositorio F-Droid generado en: {out_dir}")
    print(f"APKs indexados: {len(copied_apks)} | SHA-256: {fingerprint_grouped}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
