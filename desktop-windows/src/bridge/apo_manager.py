"""
Puente en tiempo real y gestor seguro de permisos para Equalizer APO (Windows).

Arquitectura anti-UAC y cero corrupción:
  1. La configuración activa se escribe en %APPDATA%\\OpenSpeakerEQ\\openspeaker_eq.txt
     usando escritura atómica (.tmp + os.replace) en UTF-8 SIN BOM ni coma decimal.
  2. La carpeta protegida C:\\Program Files\\EqualizerAPO\\config\\config.txt solo se
     modifica UNA única vez para añadir `Include: <ruta_appdata>` tras crear `config.txt.bak`.
  3. Si Windows exige privilegios UAC sobre Program Files, solicita elevación puntual
     exclusivamente para `--link-apo` mediante ShellExecuteW("runas").
"""

from __future__ import annotations

import ctypes
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

from core.eq_calculator import ISO_BANDS_HZ, format_db, round_js, safe_float
from core.speaker_repository import get_app_data_dir

if sys.platform == "win32":
    import winreg
else:
    winreg = None  # type: ignore[assignment]

LIVE_FILENAME = "openspeaker_eq.txt"
DEFAULT_APO_CONFIG_DIR = Path(r"C:\Program Files\EqualizerAPO\config")
AUTOSTART_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_VALUE_NAME = "OpenSpeakerEQ"
INCLUDE_COMMENT = "# OpenSpeaker EQ - Inclusion automatica"


def get_live_config_path(app_dir: Path | None = None) -> Path:
    base = app_dir or get_app_data_dir()
    base.mkdir(parents=True, exist_ok=True)
    return base / LIVE_FILENAME


def generate_equalizer_apo_config(
    speaker: dict[str, Any] | None,
    dsp: dict[str, Any] | None,
    bypassed: bool = False,
    hpf_enabled: bool = True,
    bass_db: float = 0.0,
    treble_db: float = 0.0,
) -> str:
    """Genera el archivo de filtros de Equalizer APO en UTF-8 sin BOM con punto decimal."""
    spk_name = str((speaker or {}).get("model_name") or "Bocina genérica")
    preset_id = str((dsp or {}).get("preset_id") or "flat_target")

    lines = [
        "# OpenSpeaker EQ - Configuracion en vivo para Equalizer APO (Windows)",
        f"# Bocina: {spk_name}",
        f"# Preset: {preset_id} | PMPO ignorado (solo RMS)",
        "",
    ]

    if bypassed:
        lines.extend([
            "# Estado: Bypass A/B activo (audio sin procesar)",
            "Preamp: 0 dB",
            "",
        ])
        return "\n".join(lines)

    pre_gain_db = safe_float((dsp or {}).get("pre_gain_db"), -3.0)
    lines.append("# Pre-Ganancia automatica anti-clipping")
    lines.append(f"Preamp: {format_db(pre_gain_db)} dB")
    lines.append("")

    hpf_hz = int(round_js(safe_float((dsp or {}).get("hpf_hz"), 100.0)))
    if hpf_enabled and hpf_hz > 0:
        lines.append("# Filtro Paso Alto protector 24 dB/oct (2x Butterworth Q=0.707)")
        lines.append(f"Filter: ON HPQ Fc {hpf_hz} Hz Q 0.707")
        lines.append(f"Filter: ON HPQ Fc {hpf_hz} Hz Q 0.707")
        lines.append("")

    lines.append("# Ecualizador de 10 bandas ISO (Q=1.414)")
    bands = (dsp or {}).get("bands_hz") or list(ISO_BANDS_HZ)
    gains = (dsp or {}).get("final_gains") or [0.0] * 10
    for freq_hz, gain_db in zip(bands, gains):
        lines.append(
            f"Filter: ON PK Fc {int(freq_hz)} Hz Gain {format_db(safe_float(gain_db))} dB Q 1.414"
        )

    fx = (dsp or {}).get("effects") or {}
    safe_bass_gain = safe_float(fx.get("safe_bass_gain_db"), 0.0)
    safe_bass_hz = int(round_js(safe_float(fx.get("safe_bass_hz"), 135.0)))
    if abs(safe_bass_gain) >= 0.1:
        lines.append("")
        lines.append("# Refuerzo de Bajos Seguro (dinamico sobre fMin)")
        lines.append(
            f"Filter: ON PK Fc {safe_bass_hz} Hz Gain {format_db(safe_bass_gain)} dB Q 1.050"
        )

    vocal_pct = safe_float(fx.get("vocal_clarity_pct"), 0.0)
    vocal_cut = safe_float(fx.get("vocal_clarity_cut_db"), 0.0)
    vocal_boost = safe_float(fx.get("vocal_clarity_boost_db"), 0.0)
    if vocal_pct > 0:
        lines.append("")
        lines.append("# Claridad Vocal")
        if abs(vocal_cut) >= 0.1:
            lines.append(f"Filter: ON PK Fc 250 Hz Gain {format_db(vocal_cut)} dB Q 1.400")
        if abs(vocal_boost) >= 0.1:
            lines.append(f"Filter: ON PK Fc 1750 Hz Gain {format_db(vocal_boost)} dB Q 0.850")

    if abs(bass_db) >= 0.1 or abs(treble_db) >= 0.1:
        lines.append("")
        lines.append("# Ajuste fino de tono (Shelves)")
        if abs(bass_db) >= 0.1:
            lines.append(f"Filter: ON LSC Fc 140 Hz Gain {format_db(bass_db)} dB")
        if abs(treble_db) >= 0.1:
            lines.append(f"Filter: ON HSC Fc 6000 Hz Gain {format_db(treble_db)} dB")

    lines.append("")
    return "\n".join(lines)


def write_live_config_atomic(content: str, target_path: Path | None = None) -> Path:
    """Escribe de forma atómica en %APPDATA% en UTF-8 SIN BOM para evitar lecturas parciales."""
    dest = target_path or get_live_config_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_suffix(".tmp")
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp_path, dest)
    return dest


def _read_registry_apo_paths() -> tuple[Path | None, Path | None]:
    if winreg is None:
        return None, None

    reg_candidates = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\EqualizerAPO", getattr(winreg, "KEY_WOW64_64KEY", 0)),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\EqualizerAPO", 0),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\EqualizerAPO", 0),
    ]
    for root, subkey, extra_flag in reg_candidates:
        try:
            with winreg.OpenKey(root, subkey, 0, winreg.KEY_READ | extra_flag) as key:
                config_path_val = None
                install_path_val = None
                try:
                    config_path_val, _ = winreg.QueryValueEx(key, "ConfigPath")
                except OSError:
                    pass
                try:
                    install_path_val, _ = winreg.QueryValueEx(key, "InstallPath")
                except OSError:
                    pass

                cfg = Path(str(config_path_val)) if config_path_val else None
                inst = Path(str(install_path_val)) if install_path_val else None
                if cfg and cfg.exists():
                    return cfg, inst
                if inst and (inst / "config").exists():
                    return inst / "config", inst
        except OSError:
            continue
    return None, None


def _is_include_present(config_text: str, live_file: Path) -> bool:
    expected = str(live_file.resolve()).lower()
    expected_name = live_file.name.lower()
    for raw_line in config_text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.lower().startswith("include:"):
            target = stripped[len("include:") :].strip().strip('"').lower()
            if target == expected or target == expected_name:
                return True
    return False


def detect_equalizer_apo(
    override_config_dir: Path | None = None,
    live_file: Path | None = None,
) -> dict[str, Any]:
    """Detecta instalación de Equalizer APO, Configurator.exe y estado de config.txt."""
    live_path = live_file or get_live_config_path()
    cfg_dir: Path | None = None
    install_dir: Path | None = None

    if override_config_dir is not None:
        if override_config_dir.exists():
            cfg_dir = override_config_dir
            install_dir = override_config_dir.parent
    else:
        cfg_dir, install_dir = _read_registry_apo_paths()
        if cfg_dir is None and DEFAULT_APO_CONFIG_DIR.exists():
            cfg_dir = DEFAULT_APO_CONFIG_DIR
            install_dir = DEFAULT_APO_CONFIG_DIR.parent

    if cfg_dir is None:
        return {
            "installed": False,
            "linked": False,
            "config_dir": "",
            "config_file": "",
            "configurator_exe": "",
            "live_file": str(live_path),
        }

    config_file = cfg_dir / "config.txt"
    configurator_exe = ""
    for cand_dir in (install_dir, cfg_dir.parent):
        if cand_dir and (cand_dir / "Configurator.exe").is_file():
            configurator_exe = str(cand_dir / "Configurator.exe")
            break

    linked = False
    if config_file.is_file():
        try:
            text = config_file.read_text(encoding="utf-8-sig", errors="replace")
            linked = _is_include_present(text, live_path)
        except OSError:
            linked = False

    return {
        "installed": True,
        "linked": linked,
        "config_dir": str(cfg_dir),
        "config_file": str(config_file),
        "configurator_exe": configurator_exe,
        "live_file": str(live_path),
    }


def _strip_openspeaker_include_lines(text: str, live_file: Path) -> str:
    live_lower = str(live_file).lower()
    live_resolved_lower = str(live_file.resolve()).lower()
    live_name = live_file.name.lower()
    kept: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        lowered = stripped.lower()
        if stripped == INCLUDE_COMMENT or lowered == "# openspeaker eq - inclusion automatica":
            continue
        if lowered.startswith("include:"):
            target = stripped[len("include:") :].strip().strip('"').lower()
            if (
                target == live_lower
                or target == live_resolved_lower
                or target == live_name
                or target.endswith(f"\\{live_name}")
                or target.endswith(f"/{live_name}")
            ):
                continue
        kept.append(line)

    while kept and not kept[-1].strip():
        kept.pop()
    return "\n".join(kept) + ("\n" if kept else "")


def _write_config_txt_preserving_permissions(config_file: Path, content: str) -> None:
    """Escribe config.txt en UTF-8 sin BOM usando respaldo temporal atómico o escritura directa."""
    tmp_file = config_file.with_suffix(".tmp")
    try:
        with open(tmp_file, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_file, config_file)
    except PermissionError:
        if tmp_file.exists():
            try:
                tmp_file.unlink()
            except OSError:
                pass
        raise
    except OSError:
        if tmp_file.exists():
            try:
                tmp_file.unlink()
            except OSError:
                pass
        with open(config_file, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)


def link_equalizer_apo(
    config_dir: Path | None = None,
    live_file: Path | None = None,
) -> dict[str, Any]:
    """
    Crea respaldo config.txt.bak y agrega Include: <ruta_appdata> en config.txt.
    Nota técnica: Equalizer APO lee la ruta literal después de `Include:` sin comillas,
    permitiendo espacios y acentos en nombres de usuario de Windows.
    """
    live_path = (live_file or get_live_config_path()).resolve()
    if not live_path.exists():
        write_live_config_atomic("# OpenSpeaker EQ - Inicial\nPreamp: 0 dB\n", live_path)

    info = detect_equalizer_apo(override_config_dir=config_dir, live_file=live_path)
    if not info["installed"]:
        raise FileNotFoundError(
            "No se encontró Equalizer APO instalado en el sistema."
        )

    cfg_path = Path(info["config_dir"])
    config_file = cfg_path / "config.txt"
    backup_file = cfg_path / "config.txt.bak"

    if not config_file.exists():
        _write_config_txt_preserving_permissions(
            config_file,
            "# Configuracion principal de Equalizer APO\n",
        )

    if not backup_file.exists():
        shutil.copy2(config_file, backup_file)

    existing_text = config_file.read_text(encoding="utf-8-sig", errors="replace")
    cleaned = _strip_openspeaker_include_lines(existing_text, live_path)
    include_block = f"\n{INCLUDE_COMMENT}\nInclude: {str(live_path)}\n"
    final_text = (cleaned + include_block) if cleaned else (f"{INCLUDE_COMMENT}\nInclude: {str(live_path)}\n")
    _write_config_txt_preserving_permissions(config_file, final_text)

    return detect_equalizer_apo(override_config_dir=cfg_path, live_file=live_path)


def unlink_equalizer_apo(
    config_dir: Path | None = None,
    live_file: Path | None = None,
) -> bool:
    """Elimina la línea Include de OpenSpeaker EQ de config.txt (limpieza al desinstalar)."""
    live_path = live_file or get_live_config_path()
    info = detect_equalizer_apo(override_config_dir=config_dir, live_file=live_path)
    if not info["installed"]:
        return False

    config_file = Path(info["config_file"])
    if not config_file.is_file():
        return False

    existing_text = config_file.read_text(encoding="utf-8-sig", errors="replace")
    cleaned = _strip_openspeaker_include_lines(existing_text, live_path)
    if cleaned != existing_text:
        _write_config_txt_preserving_permissions(config_file, cleaned)
        return True
    return False


def request_elevated_link(live_file: Path | None = None, config_dir: Path | None = None) -> bool:
    """
    Solicita elevación UAC puntual en Windows solo para vincular config.txt en Program Files.
    Devuelve True si el comando elevado pudo lanzarse.
    """
    if sys.platform != "win32":
        return False

    live_path = (live_file or get_live_config_path()).resolve()
    args: list[str] = []
    if not getattr(sys, "frozen", False):
        main_script = Path(__file__).resolve().parents[1] / "main.py"
        args.append(f'"{main_script}"')

    args.append("--link-apo")
    args.append(f'--live-file "{live_path}"')
    if config_dir is not None:
        args.append(f'--config-dir "{config_dir}"')

    params = " ".join(args)
    rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
    return int(rc) > 32


def launch_apo_configurator(configurator_exe: str | None = None) -> bool:
    """Abre Configurator.exe de Equalizer APO para seleccionar la salida de audio."""
    exe_path = configurator_exe or detect_equalizer_apo().get("configurator_exe", "")
    if not exe_path or not Path(exe_path).is_file():
        return False
    if sys.platform == "win32":
        try:
            os.startfile(exe_path)  # type: ignore[attr-defined]
            return True
        except OSError:
            rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe_path, None, None, 1)
            return int(rc) > 32
    try:
        subprocess.Popen([exe_path])
        return True
    except OSError:
        return False


def is_autostart_enabled() -> bool:
    if winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, AUTOSTART_VALUE_NAME)
            return bool(str(val).strip())
    except OSError:
        return False


def set_autostart_with_windows(enabled: bool, minimized: bool = True) -> bool:
    """Configura inicio automático ligero en HKCU\\...\\Run sin requerir administrador."""
    if winreg is None:
        return False
    try:
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, winreg.KEY_SET_VALUE
        ) as key:
            if enabled:
                flag = " --minimized" if minimized else ""
                if getattr(sys, "frozen", False):
                    cmd = f'"{sys.executable}"{flag}'
                else:
                    main_script = Path(__file__).resolve().parents[1] / "main.py"
                    cmd = f'"{sys.executable}" "{main_script}"{flag}'
                winreg.SetValueEx(key, AUTOSTART_VALUE_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, AUTOSTART_VALUE_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False
