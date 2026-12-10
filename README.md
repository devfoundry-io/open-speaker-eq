<div align="center">
  <img src="web-pwa/icons/icon-192.png" alt="Logo de OpenSpeaker EQ" width="128" height="128" />
  <h1>OpenSpeaker EQ v2.1</h1>
  <p><strong>Ecosistema abierto de optimización acústica, Salida Dual Sincronizada y protección física/auditiva DSP para bocinas Bluetooth, torres multimedia, audífonos genéricos de todo tipo e iPhone/iPad.</strong></p>

  <p>
    <a href="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/deploy-pages.yml"><img src="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/deploy-pages.yml/badge.svg" alt="Deploy Pages" /></a>
    <a href="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-windows-installer.yml"><img src="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-windows-installer.yml/badge.svg" alt="Build Windows Installer" /></a>
    <a href="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-browser-extensions.yml"><img src="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-browser-extensions.yml/badge.svg" alt="Build Browser Extensions" /></a>
    <a href="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-android-apk.yml"><img src="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-android-apk.yml/badge.svg" alt="Build Android APK" /></a>
    <a href="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-ios.yml"><img src="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-ios.yml/badge.svg" alt="Build iOS App" /></a>
    <a href="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/validate-data.yml"><img src="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/validate-data.yml/badge.svg" alt="Validate Data" /></a>
  </p>
  <p>
    <a href="LICENSE"><img src="https://img.shields.io/badge/C%C3%B3digo-MIT-blue.svg" alt="Licencia de código: MIT" /></a>
    <a href="data/speakers.json"><img src="https://img.shields.io/badge/Datos-CC%20BY%204.0-22C55E.svg" alt="Licencia de datos: CC BY 4.0" /></a>
    <img src="https://img.shields.io/badge/Versi%C3%B3n-2.1.0-38BDF8.svg" alt="Versión 2.1.0" />
    <img src="https://img.shields.io/badge/Plataformas-Web%20PWA%20%7C%20Windows%20%7C%20Browser%20Extensions%20%7C%20Android%20%7C%20iOS%2FiPadOS-38BDF8.svg" alt="Plataformas soportadas" />
    <img src="https://img.shields.io/badge/Privacidad-100%25%20Local%20%C2%B7%20%240-0EA5E9.svg" alt="100% local y gratuito" />
  </p>
</div>

**OpenSpeaker EQ v2.1** corrige respuestas de frecuencia desequilibradas, neutraliza resonancias de gabinete o copa y protege tanto transductores compactos como la audición en audífonos mediante procesamiento digital de señales (DSP) basado en física acústica real (potencia **RMS** en `mW`/`W`, impedancia `Ω`, frecuencia mínima útil `fMin` y tipo de recinto/ajuste). Toda la ejecución ocurre **100 % en local**, con presupuesto **$0**, código abierto, **sin cuentas de usuario, sin servidores externos, sin CDNs de fuentes/íconos y sin telemetría**.

---

## Novedades Clave de OpenSpeaker EQ v2.1

1. **Sección Completa de Audífonos Chinos Genéricos (10 Arquetipos) + Seguridad Auditiva:** Conmutador **Bocinas | Audífonos** y filtro por categorías (**Over-Ear**, **On-Ear / Retro**, **IEM / Chi-Fi DD+BA**, **TWS con gomitas / Semi-In-Ear**, **Gaming**, **Open-Ear / Conducción Ósea** y **USB-C DAC Flat**). Incluye:
   * **Ajuste y Sello (*Fit & Seal*):** Modos **Sellado** (`0 dB`), **Ajuste Suelto** (`+2.5 dB <115 Hz`), **Tela / Abierto** (`+1.5 dB <105 Hz`, `-1.0 dB @ 6 kHz`) y **Calle / Transporte** (compensación de ruido urbano + **techo de seguridad estricto a `-2.5 dBFS`**).
   * **Crossfeed Psicoacústico (`< 700 Hz`):** Mezcla suave cruzada L↔R (`LPF 700 Hz`, fuerza `28 %`) para evitar fatiga auditiva en grabaciones con paneo extremo (desactivado automáticamente en modo Mono o Conducción Ósea).
   * **Guardia Anti-Sibilancia (`4.5 – 10 kHz`, `Q=2.6`):** Filtro *De-Ess* paramétrico ajustable (`-3.5 dB` por defecto, hasta `-8.0 dB`) para domar picos metálicos de drivers IEM/Chi-Fi híbridos.
   * **6 Presets Acústicos para Audífonos:** *Harman Suave*, *Anti-Fatiga*, *Graves Limpios*, *Voces / Clases*, *Juegos / Pasos* y *Cine Espacial*, además de HPF desde **`18 Hz`** y Safe Bass desde **`45 Hz`**.
2. **Motor WASAPI Windows Endurecido y Procesamiento Real en Navegadores (Chrome, Edge, Firefox, Brave, Opera):**
   * Enrutamiento loopback/render sin dependencia de cable virtual externo: selecciona automáticamente el dispositivo predeterminado, aísla el volumen de las sesiones fuente sin dejar navegadores en silencio gracias a `session_isolator` + manejo de procesos multi-sesión, y garantiza que la ecualización sea **100 % audible** tanto en **Bocina A** como en **Salida Dual Sincronizada (Bocina A + B, retardo `0.0–400.0 ms`)**.
   * Negociación automática de frecuencia (`48000 Hz`/`44100 Hz`) y formato (`float32`/`int16`), salida limpia en `--check-audio-deps` sin falsos avisos de `emergency_unmute_all`, y restauración inmediata al cerrar o pausar.
3. **Motor DSP *Zero-Allocation*, Analizador RTA FFT + *Peak Hold*, Detector de Resonancias y Filtros *Notch*:** Búferes preasignados en Windows, biquads RBJ de 2.º orden en cascada y hasta 4 filtros *Notch* (`-4.0 dB`, `Q=6.0`) sincronizados entre escritorio, Web PWA, extensión MV3, Android e iOS.
4. **Comparador `Slot A / Slot B / Original` Igualado en Volumen (`≡dB`), Matriz Estéreo L/R y App Nativa iOS (*AVAudioEngine* + *Safari Web Extension*):** Downmix Mono `-3 dB` (`0.7071`), Balance L/R, Swap L↔R, Polaridad `180°`, **Posición Acústica (*Boundary Gain*)**, **Modo Noche**, **Temporizador de Sueño (`15 / 30 / 60 min`)**, **Reproductor Hi-Fi local en iOS** y **Extensión de Safari para iOS** (`SafariWebExtension`).

---

## Ecosistema Multiplataforma (5 Pilares)

| Plataforma | Carpeta | Enfoque principal | Capacidades clave v2.1 |
| :--- | :--- | :--- | :--- |
| **App de Escritorio Windows** | [`desktop-windows/`](desktop-windows/) | Audio global en Windows 10/11 **100 % autónomo (sin Equalizer APO ni drivers externos)** | Motor WASAPI Loopback *Zero-Allocation* (`numpy`, `pyaudiowpatch`, `pycaw`) con aislamiento efectivo de navegadores (**Chrome, Edge, Firefox, Brave, Opera**), negociación automática (`48000`/`44100 Hz`, `float32`/`int16`), **Salida Dual Sincronizada (Bocina A + B con retardo `0–400 ms`)**, conmutador **Bocinas \| Audífonos** (Fit & Seal, Crossfeed `<700 Hz`, Anti-Sibilancia, 6 presets), RTA FFT + *Peak Hold*, detector de resonancias, calibración auditiva 3 pasos, Mini-Consola (`Ctrl+Shift+M`), *Sleep Timer*, auto-cambio por salida y restauración segura `emergency_unmute_all`. |
| **App Web (PWA)** | [`web-pwa/`](web-pwa/) | Uso inmediato en navegador (computadoras y teléfonos, incluso sin conexión) | Reproductor local (`MP3`, `WAV`, `FLAC`, `OGG`, `M4A`, `AAC`, `OPUS`) con cola *gapless* y `Media Session API`, modo **Bocinas \| Audífonos** con filtros por categoría, Fit & Seal, Crossfeed `<700 Hz`, Anti-Sibilancia, graves psicoacústicos (`AudioWorklet`), RTA FFT + *Peak Hold*, comparador `Slot A / Slot B / Original` (`≡dB`), *Notch*, Matriz L/R, importador AutoEQ/REW, *Sleep Timer*, Modo Ligero (`4 GB RAM`) y exportadores (Equalizer APO, EasyEffects, CamillaDSP). |
| **Extensión Multi-Navegador** | [`browser-extension/`](browser-extension/) | Ecualización directa por pestaña (YouTube, Spotify Web, Twitch, Netflix) | Manifest V3 v2.1 para Chromium (`tabCapture` + *offscreen*) y Firefox/Gecko (`audioHook.js`) con exportación universal `EqCalc`, conmutador **Bocinas \| Audífonos** + 6 filtros de categoría, Fit & Seal, Crossfeed `<700 Hz`, Anti-Sibilancia (`4.5–10 kHz`), curva analítica en vivo, igualación `≡dB`, Posición Acústica, *Notch*, Matriz L/R y *Sleep Timer* global. |
| **App Nativa Android** | [`android-app/`](android-app/) | Ecualización global del sistema en Android 9 a 17 (API 28–35) | Arquitectura Dual-Stage `DynamicsProcessing` (`PreEQ` 12 bandas desde `18 Hz` + `MBC` 3 bandas + `PostEQ` 10 bandas + Limitador `-1.5`/`-2.5 dBFS`), conmutador **Bocinas \| Audífonos** + 6 categorías + 6 presets de audífono, Fit & Seal, Crossfeed y sintonía Anti-Sibilancia en vivo, Posición Acústica, hasta 4 *Notch*, `≡dB`, historial `↶`/`↷`, *Sleep Timer*, auto-perfil Bluetooth, widgets `1×1` y `4×1` y respaldos `.json` v2.1. |
| **App Nativa iOS / iPadOS** | [`ios-app/`](ios-app/) | Reproductor Hi-Fi local y Extensión de Safari en iPhone y iPad | Proyecto XcodeGen nativo en Swift 5.9 + SwiftUI, motor DSP con `AVAudioEngine`, `AVAudioUnitEQ` (10 bandas ISO + HPF + Notch + Sibilance Guard), limitador estricto `-0.8 dBFS` (`AVAudioUnitDynamicsProcessor`), reproductor local con controles de pantalla de bloqueo (`MPNowPlayingInfoCenter`), generador de pruebas acústicas (ruido rosa, blanco, senoidal de resonancia) y **Extensión de Safari para iOS** (`SafariWebExtension`) para ecualizar YouTube y web audio en vivo. |

---

## Cadena de Procesamiento DSP y Seguridad Física / Auditiva

Todas las plataformas comparten exactamente la misma matemática de filtros RBJ de 2.º orden respetando la cadena de seguridad:

```text
[ Señal de Entrada de Audio ]
        │
        ▼
1. Pre-Ganancia Negativa Automática (Anti-Clipping) + Trim ≡dB
        │   Margen estricto <= -(pico_máximo + 1.0 dB) para 0 recortes digitales
        ▼
2. Filtro Paso Alto HPF (Butterworth de 24 dB/octava)
        │   Bocinas: >= 30 Hz (o 110+ Hz Modo Noche) · Audífonos: >= 18 Hz
        ▼
3. Ecualizador 10 Bandas ISO + Notch (-4 dB Q=6) + Posición / Fit & Seal + Anti-Sibilancia
        │   Compensación física, ajuste de gomita/tela/transporte y De-Ess 4.5–10 kHz
        ▼
4. Crossfeed (<700 Hz) y Matriz Estéreo L/R
        │   Crossfeed anti-fatiga · Downmix Mono -3 dB (0.7071) · Balance · Swap · Polaridad 180°
        ▼
5. Efectos Seguros (Safe Bass >=45/85 Hz · Graves Psicoacústicos · Claridad · MBC)
        │   Compresión controlada y presencia vocal 1–3 kHz sin saturar graves bajos
        ▼
6. Limitador Protector (-1.0..-3.0 dBFS bocinas / -1.5..-2.5 dBFS audífonos)
        │
        └──► [ Salida A ] (+ Ring Buffer 0–400 ms -> [ Salida B Dual Sync en Windows ])
```

* **Rechazo estricto de cifras comerciales `PMPO`:** Todos los cálculos parten de potencia **RMS** real/estimada (`W` en bocinas, `mW` y `Ω` en audífonos).
* **Restauración automática de audio en Windows:** Al pausar, cambiar de modo o cerrar inesperadamente (`atexit`), `emergency_unmute_all` restaura las sesiones activas de Windows (y en verificación CI `--check-audio-deps` finaliza limpiamente sin disparar advertencias).

---

## Catálogo de Perfiles Acústicos v2.1 (`data/speakers.json` — 18 Perfiles)

### Bocinas y Equipos Multimedia (8 Perfiles)

| ID del Perfil | Modelo / Categoría | Rango útil | RMS · Ω | Corte HPF | Posición Rec. | Modo Rec. |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `cat-compact-passive-radiator` | **Bocina portátil compacta con radiadores pasivos** | `100 Hz – 14 kHz` | `6 W · 4 Ω` | `100 Hz` | `Libre` | Estéreo |
| `cat-tower-subwoofer` | **Torre de sonido económica con subwoofer** | `65 Hz – 16 kHz` | `20 W · 4 Ω` | `62 Hz` | `Pared` | Estéreo |
| `cat-party-trolley` | **Bocina portátil grande tipo trolley de fiesta** | `55 Hz – 16.5 kHz` | `35 W · 4 Ω` | `50 Hz` | `Exterior` | **Mono `-3 dB`** |
| `amazon-echo-show-5-2021` | **Amazon Echo Show 5 (2.ª gen, 2021)** | `100 Hz – 15 kHz` | `4 W · 4 Ω` | `100 Hz` | `Pared` | **Mono `-3 dB`** |
| `generic-hm-805` | **Bocina portátil HM 805 (genérica)** | `90 Hz – 15 kHz` | `5 W · 4 Ω` | `90 Hz` | `Libre` | Estéreo |
| `compact-tv-soundbar` | **Barra de sonido compacta para TV / escritorio (genérica)** | `85 Hz – 17 kHz` | `24 W · 4 Ω` | `81 Hz` | `Pared` | Estéreo |
| `desktop-2-0-monitors` | **Monitores de escritorio 2.0 multimedia (genéricos)** | `70 Hz – 19 kHz` | `20 W · 4 Ω` | `67 Hz` | `Libre` | Estéreo |
| `cylindrical-portable-360` | **Bocina portátil cilíndrica 360° con difusor cónico (genérica)** | `95 Hz – 15 kHz` | `8 W · 4 Ω` | `95 Hz` | `Exterior` | **Mono `-3 dB`** |

### Audífonos Genéricos y Chi-Fi (10 Arquetipos)

| ID del Perfil | Arquetipo / Categoría | Rango útil | RMS · Ω | HPF | Fit Rec. | Protecciones Activas |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `hp-over-ear-closed-generic` | **Over-Ear Cerrados de Diadema (genéricos)** | `24 Hz – 20 kHz` | `50 mW · 32 Ω` | `23 Hz` | `Sellado` | Crossfeed `<700 Hz` |
| `hp-on-ear-portable-generic` | **On-Ear Portátiles Plegables (genéricos)** | `32 Hz – 18.5 kHz` | `40 mW · 32 Ω` | `30 Hz` | `Suelto` | Crossfeed `<700 Hz` |
| `hp-iem-wired-generic` | **In-Ear Alámbricos IEM 3.5 mm (genéricos)** | `20 Hz – 20 kHz` | `20 mW · 16 Ω` | `19 Hz` | `Sellado` | Crossfeed + De-Ess `6.8 kHz` |
| `hp-chifi-hybrid-iem` | **IEM Chi-Fi Híbridos Multi-Driver DD+BA (genéricos)** | `18 Hz – 22 kHz` | `20 mW · 24 Ω` | `18 Hz` | `Sellado` | Crossfeed + De-Ess `7.5 kHz` |
| `hp-tws-silicone-tips` | **Auriculares TWS con Gomitas de Silicón (genéricos)** | `22 Hz – 20 kHz` | `15 mW · 16 Ω` | `21 Hz` | `Sellado` | Crossfeed + De-Ess `6.6 kHz` |
| `hp-tws-semi-in-ear` | **Auriculares TWS Semi-In-Ear Tipo Bastón (genéricos)** | `45 Hz – 18.5 kHz` | `15 mW · 32 Ω` | `43 Hz` | `Suelto` | Crossfeed + De-Ess `6.5 kHz` |
| `hp-gaming-headset-generic` | **Diadema Gamer USB / 3.5 mm (genérica)** | `28 Hz – 20 kHz` | `50 mW · 32 Ω` | `27 Hz` | `Sellado` | Crossfeed `<700 Hz` |
| `hp-open-ear-bone-conduction` | **Audífonos Open-Ear / Conducción Ósea (genéricos)** | `110 Hz – 16 kHz` | `30 mW · 8 Ω` | `105 Hz` | `Tela/Abierto` | De-Ess `6.4 kHz` (Crossfeed Off) |
| `hp-retro-mini-headband` | **Mini-Diadema Retro con Almohadillas de Espuma (genérica)** | `50 Hz – 18 kHz` | `30 mW · 32 Ω` | `48 Hz` | `Tela/Abierto` | Crossfeed `<700 Hz` |
| `hp-usbc-dac-flat-earbud` | **Audífonos USB-C con DAC Integrado / Planos (genéricos)** | `35 Hz – 20 kHz` | `25 mW · 32 Ω` | `33 Hz` | `Sellado` | Crossfeed + De-Ess `7.0 kHz` |

---

## Guía Rápida de Instalación y Uso por Plataforma

### Opción A — Windows 10/11 (Instalador Autónomo `.exe`, Sin Equalizer APO)
1. Descarga **`OpenSpeaker-EQ-Setup.exe`** desde **[GitHub Releases](https://github.com/devfoundry-io/open-speaker-eq/releases)** o los artefactos de **[Build Windows Installer](https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-windows-installer.yml)**.
2. Ejecuta el asistente (no requiere permisos de Administrador ni drivers externos).
3. En **OpenSpeaker EQ**:
   * Elige **Bocinas** o **Audífonos**, tu perfil y ajuste (**Libre / Pared / Esquina / Exterior** o **Sellado / Suelto / Tela / Transporte**), o ejecuta **Calibración Auditiva (3 Pasos)** y **Ruido Rosa**.
   * Selecciona **Salida Principal (Bocina/Audífono A)** y, opcionalmente, activa **Salida Dual Sincronizada (Bocina B)** ajustando el retardo (`0.0–400.0 ms`). Todas las pestañas de **Chrome, Edge, Firefox, Brave y Opera** y reproductores del sistema pasan en vivo por el motor DSP.
   * Usa `Ctrl+Shift+M` para abrir la **Mini-Consola Flotante**, `Ctrl+B` para **Bypass**, `Ctrl+M` para **Mono `-3 dB`**, `Ctrl+1..6` para presets y `F11` para pantalla completa.

### Opción B — App Web PWA (Directa en navegador, sin instalar)
1. Abre **[https://devfoundry-io.github.io/open-speaker-eq/](https://devfoundry-io.github.io/open-speaker-eq/)**.
2. Selecciona **Bocinas** o **Audífonos**, arrastra archivos o carpetas de audio locales, alterna entre **Slot A / Slot B / Original** con **Igualار Sonoridad (`≡dB`)** y activa el **Analizador RTA** o los controles de **Posición / Fit & Seal / Crossfeed / Anti-Sibilancia / Notch / Matriz L/R**.
3. Instala la PWA desde la cabecera para uso 100 % sin conexión (*Service Worker* `openspeaker-eq-v11`).

### Opción C — Extensión Multi-Navegador (YouTube, Spotify Web, Twitch, Netflix)
1. Descarga **`OpenSpeaker-EQ-Chromium.zip`** o **`OpenSpeaker-EQ-Firefox.zip`** desde **[Build Browser Extensions](https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-browser-extensions.yml)**.
2. Carga la extensión siguiendo **[`browser-extension/INSTALACION.md`](browser-extension/INSTALACION.md)**.

### Opción D — Android 9 a 17 (`.apk` nativo)
1. Descarga **`open-speaker-eq-debug-apk`** desde **[Build Android APK](https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-android-apk.yml)**.
2. Instala el `.apk`, activa el **Servicio Global** y selecciona **Bocinas | Audífonos**, categorías de audífono, Fit & Seal, Crossfeed, Anti-Sibilancia, Posición Acústica, filtros Notch, `≡dB` y *Sleep Timer* o añade los **widgets `1×1` / `4×1`**.

### Opción E — iPhone y iPad (App Nativa iOS + Extensión de Safari)
1. Descarga **`OpenSpeaker-EQ-iOS-unsigned.ipa`** desde **[Build iOS App](https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-ios.yml)** e instálala mediante **AltStore / SideStore / Sideloadly**, o abre la carpeta `ios-app/` en Xcode con un Apple ID gratuito y pulsa Play.
2. Abre **Ajustes de iOS > Safari > Extensiones** y activa **OpenSpeaker EQ** para ecualizar YouTube y audio web en Safari en vivo.
3. Usa la app nativa para reproducir música local Hi-Fi con ecualización en segundo plano y controles de pantalla de bloqueo.

---

## Estructura del Repositorio y Automatización (CI/CD)

```text
open-speaker-eq/
├── README.md
├── LICENSE / CONTRIBUTING.md / SECURITY.md / CODE_OF_CONDUCT.md
├── data/
│   ├── speakers.json / presets.json / schema.json / schema.sql
├── scripts/
│   ├── validate_speakers.py                   # Valida esquema v2.1, reglas DSP (W y mW/Ω), marcas y copias sincronizadas
│   └── generate_icons.py                      # Genera PNG, ICO y mipmap-* desde assets/logo-master.png
├── web-pwa/                                   # PWA HTML5/CSS3/JS v2.1 + psychoBassWorklet.js + autoEqParser.js + sw.js (v11)
├── desktop-windows/
│   ├── requirements.txt                       # numpy, pyaudiowpatch, pycaw, comtypes, pillow, pystray
│   ├── installer/                             # build_icon.py + openspeaker_eq.iss
│   └── src/
│       ├── main.py                            # HiDPI, mutex único, --check-audio-deps sin falsos avisos atexit
│       ├── core/                              # eq_calculator.py (26 biquads + Crossfeed), speaker_repository.py
│       ├── audio/                             # device_manager.py, session_isolator.py, dsp_engine.py, dual_sync.py
│       └── ui/                                # theme.py, widgets.py, curve_canvas.py, calibration_wizard.py, mini_window.py, tray_icon.py, main_window.py
├── desktop/windows/vincular-openspeaker-apo.bat
├── browser-extension/                         # MV3 v2.1 (background, offscreen, audioHook, popup, shared/eqCalculator.js, manifests)
├── android-app/                               # Kotlin XML MD3 v2.1 (EqCalculator, SpeakerEqEngine, AudioGlobalService, SessionManager, BackupManager, EqCurveView, MainActivity, Widgets)
├── ios-app/                                   # Swift 5.9 SwiftUI v2.1 (XcodeGen project.yml, Core, Audio AVAudioEngine, UI, SafariExtension)
├── tests/                                     # Pruebas automatizadas Python (unittest) y TypeScript (node:test)
└── .github/workflows/                         # validate-data, deploy-pages, build-windows-installer, build-browser-extensions, build-android-apk, build-ios
```

### Scripts y Pruebas de Verificación Local
* **Catálogo y copias sincronizadas:** `python scripts/validate_speakers.py`
* **Suite Python (Core DSP, Audio Zero-Alloc/Dual-Sync/Navegadores, UI Windows):** `python -m unittest discover -s tests -p "test_*.py" -v`
* **Suite JS / Node.js (Paridad Python↔JS 18 perfiles, Extensión `EqCalc`, AutoEQ, Exportadores):** `node --check browser-extension/shared/eqCalculator.js` y matriz de paridad Node `node:test`.

---

## Contribución, Seguridad, Licencias y Aviso Legal

* **Licencias duales:** Código fuente bajo **MIT** ([`LICENSE`](LICENSE)) y catálogo acústico `data/speakers.json` bajo **CC BY 4.0**.
* **Privacidad y seguridad:** Consulta [`SECURITY.md`](SECURITY.md) y [`CONTRIBUTING.md`](CONTRIBUTING.md).
* **Aviso de independencia comercial:** **OpenSpeaker EQ** es un proyecto abierto independiente sin afiliación ni patrocinio de fabricantes de hardware o plataformas. Cualquier denominación comercial citada cumple un rol estrictamente referencial de compatibilidad acústica.
