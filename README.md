<div align="center">
  <img src="web-pwa/icons/icon-192.png" alt="Logo de OpenSpeaker EQ" width="128" height="128" />
  <h1>OpenSpeaker EQ v2.0</h1>
  <p><strong>Ecosistema abierto de optimización acústica, Salida Dual Sincronizada y protección física DSP para bocinas Bluetooth, torres multimedia y equipos portátiles económicos.</strong></p>

  <p>
    <a href="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/deploy-pages.yml"><img src="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/deploy-pages.yml/badge.svg" alt="Deploy Pages" /></a>
    <a href="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-windows-installer.yml"><img src="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-windows-installer.yml/badge.svg" alt="Build Windows Installer" /></a>
    <a href="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-browser-extensions.yml"><img src="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-browser-extensions.yml/badge.svg" alt="Build Browser Extensions" /></a>
    <a href="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-android-apk.yml"><img src="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-android-apk.yml/badge.svg" alt="Build Android APK" /></a>
    <a href="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/validate-data.yml"><img src="https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/validate-data.yml/badge.svg" alt="Validate Data" /></a>
  </p>
  <p>
    <a href="LICENSE"><img src="https://img.shields.io/badge/C%C3%B3digo-MIT-blue.svg" alt="Licencia de código: MIT" /></a>
    <a href="data/speakers.json"><img src="https://img.shields.io/badge/Datos-CC%20BY%204.0-22C55E.svg" alt="Licencia de datos: CC BY 4.0" /></a>
    <img src="https://img.shields.io/badge/Versi%C3%B3n-2.0.0-38BDF8.svg" alt="Versión 2.0.0" />
    <img src="https://img.shields.io/badge/Plataformas-Web%20PWA%20%7C%20Windows%2010%2F11%20Aut%C3%B3nomo%20%7C%20Navegadores%20%7C%20Android%209--17-38BDF8.svg" alt="Plataformas soportadas" />
    <img src="https://img.shields.io/badge/Privacidad-100%25%20Local%20%C2%B7%20%240-0EA5E9.svg" alt="100% local y gratuito" />
  </p>
</div>

**OpenSpeaker EQ v2.0** corrige respuestas de frecuencia desequilibradas, neutraliza resonancias plásticas de gabinete y protege físicamente bocinas compactas, genéricas o económicas mediante procesamiento digital de señales (DSP) calculado a partir de la física real del transductor (potencia **RMS**, frecuencia mínima útil `fMin` y tipo de gabinete). Toda la ejecución ocurre **100 % en local**, con presupuesto **$0**, código abierto, **sin cuentas de usuario, sin servidores externos, sin CDNs de fuentes/íconos y sin telemetría**.

---

## Novedades Clave de OpenSpeaker EQ v2.0 (25 Mejoras Integradas)

1. **Salida Dual Sincronizada (2 Bocinas Simultáneas sin Eco ni Desfase en Windows):** Envía el mismo audio loopback WASAPI hacia una **Bocina A** y una **Bocina B** negociando frecuencias (`48000 Hz`/`44100 Hz`) y formatos (`float32`/`int16`) de forma independiente, con línea de retardo de precisión (*ring buffer* `0.0 ms` a `400.0 ms` en pasos de `0.5 ms`), compensación de deriva de reloj (*clock drift*), ganancia individual por bocina y pulso de calibración auditiva para eliminar el eco Bluetooth + cable.
2. **Motor DSP *Zero-Allocation* para PCs de 4 GB de RAM:** Búferes preasignados, coeficientes Biquad precalculados y transición en rampa (*gain smoothing*) libre de clics al cambiar de perfil o usar *Bypass* instantáneo.
3. **Analizador de Espectro FFT en Tiempo Real (RTA) con *Peak Hold*:** Visualiza el espectro de frecuencia en vivo detrás de la curva de ecualización tanto en **Windows** (`numpy.fft.rfft` con ventana Hann) como en **Web PWA** (`AnalyserNode` con botón ON/OFF).
4. **Detector de Resonancias + Filtros *Notch* (`-4.0 dB`, `Q=6.0`):** Generador de barrido senoidal manual (`40 Hz – 4000 Hz`) y Ruido Rosa (`3 s` / continuo) con marcado rápido de picos resonantes y sugerencias por bocina (`notchHintsHz`, hasta 4 filtros simultáneos).
5. **Compensación de Posición Acústica (*Boundary Gain*):** Modos **Libre / Escritorio** (`0 dB`), **Contra Pared** (`-2.5 dB <180 Hz`), **En Esquina** (`-4.5 dB <180 Hz`) y **Exterior** (`+2.0 dB` seguro sobre `fMin`), sincronizados en las 4 plataformas.
6. **Downmix Estéreo a Mono (`-3 dB`) y Matriz Estéreo L/R:** Suma `(L + R) * 0.7071` sin saturación para parlantes de un solo driver, acompañada de **Balance L/R**, **Intercambio de Canales (Swap L↔R)** e **Inversión de Polaridad (`180°`)**.
7. **Comparador A/B/C Igualado en Volumen (*Loudness-Matched `≡dB`*):** Memorias `Slot A`, `Slot B` y `Original (Bypass)` compensando automáticamente el volumen perceptual RMS (`computeLoudnessMatchedTrims`) para comparar calidad acústica real sin sesgo de volumen.
8. **Modo Noche / Diálogos (`night-dialogue`):** Sube el HPF (`+25%`, mínimo `110 Hz`), limpia barros en `62–250 Hz`, realza voces en `2–4 kHz`, limita picos a `-3.0 dBFS` y activa compresión suave.
9. **Asistente de Calibración Auditiva en 3 Pasos (Windows):** Modal Fluent Dark guiado sin micrófono para ajustar graves (`fMin`), claridad vocal (`2.5 kHz`) y aire (`10 kHz`) en menos de 60 segundos.
10. **Modo Mini-Consola Flotante (*Always-on-Top*, `Ctrl+Shift+M`):** Píldora compacta flotante siempre visible en Windows con Bypass, selector de preset, pre-ganancia y vúmetro en vivo.
11. **Auto-Cambio por Dispositivo de Salida:** Guarda el perfil asociado a cada salida física WASAPI (`%APPDATA%\OpenSpeakerEQ\device_profiles.json`), dispositivo `setSinkId` en Web PWA o bocina Bluetooth en Android.
12. **Historial Deshacer/Rehacer + Reset por Banda + Sleep Timer + Catálogo v2 de 8 Perfiles:** Revertir cambios paso a paso (`Ctrl+Z`/`Ctrl+Y` y botones UI), doble clic para devolver una banda a `0.0 dB`, **Temporizador de Sueño (`15 / 30 / 60 min`)** con *fade-out* suave en las 4 plataformas y **3 perfiles base nuevos** (`compact-tv-soundbar`, `desktop-2-0-monitors`, `cylindrical-portable-360`).

---

## Ecosistema Multiplataforma (4 Pilares)

| Plataforma | Carpeta | Enfoque principal | Capacidades clave v2.0 |
| :--- | :--- | :--- | :--- |
| **App de Escritorio Windows** | [`desktop-windows/`](desktop-windows/) | Audio global en Windows 10/11 **100 % autónomo (sin Equalizer APO ni drivers externos)** | Motor WASAPI Loopback *Zero-Allocation* (`numpy`, `pyaudiowpatch`, `pycaw`) con negociación automática (`48000`/`44100 Hz`, `float32`/`int16`), **Salida Dual Sincronizada (Bocina A + B con retardo `0–400 ms`)**, RTA FFT + *Peak Hold*, detector de resonancias senoidal/Ruido Rosa, calibración auditiva 3 pasos, Mini-Consola (`Ctrl+Shift+M`), atajos (`Ctrl+B`, `Ctrl+M`, `Ctrl+Z`/`Y`, `Ctrl+1..6`, `F11`), *Sleep Timer*, auto-cambio por salida, bandeja del sistema y restauración `emergency_unmute_all`. |
| **App Web (PWA)** | [`web-pwa/`](web-pwa/) | Uso inmediato en navegador (computadoras y dispositivos móviles, incluso sin conexión) | Reproductor local (`MP3`, `WAV`, `FLAC`, `OGG`, `M4A`, `AAC`, `OPUS`) con cola *gapless* y `Media Session API`, graves psicoacústicos (`AudioWorklet`), RTA FFT con *Peak Hold*, comparador `Slot A / Slot B / Original` con igualación `≡dB`, detector de resonancias, 4 modos de Posición Acústica, filtros *Notch*, Matriz L/R (Mono `-3 dB`, Balance, Swap, Polaridad `180°`), importador AutoEQ/REW, *Sleep Timer*, Modo Ligero (`4 GB RAM`) y exportadores (Equalizer APO, EasyEffects, CamillaDSP). |
| **Extensión Multi-Navegador** | [`browser-extension/`](browser-extension/) | Ecualización directa por pestaña (YouTube, Spotify Web, Twitch, Netflix) | Manifest V3 v2.0 para Chromium (`tabCapture` + *offscreen*) y Firefox/Gecko (`audioHook.js`) con curva analítica en vivo, igualación `≡dB`, 4 modos de Posición Acústica, filtros *Notch* con sugerencias, Mono `-3 dB`, Balance L/R, Swap, Polaridad `180°` y *Sleep Timer* global con *fade-out*. |
| **App Nativa Android** | [`android-app/`](android-app/) | Ecualización global del sistema en Android 9 a 17 (API 28–35) | Arquitectura Dual-Stage `DynamicsProcessing` (`PreEQ` 12 bandas + `MBC` 3 bandas + `PostEQ` 10 bandas + Limitador), preset `Modo Noche`, 4 modos de Posición Acústica, hasta 4 filtros *Notch* con sugerencias por perfil, conmutador `≡dB` para igualar A/B, historial `↶`/`↷`, *Sleep Timer* en `AudioGlobalService`, auto-perfil Bluetooth, widgets `1×1` y `4×1` y respaldos `.json`. |

---

## Cadena de Procesamiento DSP y Protección de Hardware

Todas las plataformas aplican la misma arquitectura de biquads RBJ de 2.º orden respetando estrictamente la cadena de seguridad física:

```text
[ Señal de Entrada de Audio ]
        │
        ▼
1. Pre-Ganancia Negativa Automática (Anti-Clipping) + Trim ≡dB
        │   Margen estricto <= -(pico_máximo + 1.0 dB) para 0 recortes digitales
        ▼
2. Filtro Paso Alto HPF (Butterworth de 24 dB/octava)
        │   Dos biquads en cascada que suprimen subgraves destructivos bajo fMin
        ▼
3. Ecualizador 10 Bandas ISO + Filtros Notch (-4 dB Q=6) + Posición Acústica
        │   Corrección física de gabinete + preset + usuario + Boundary Gain
        ▼
4. Enrutamiento y Matriz Estéreo L/R
        │   Downmix Mono -3 dB (0.7071) · Balance L/R · Swap L↔R · Polaridad 180°
        ▼
5. Efectos Seguros (Safe Bass / Graves Psicoacústicos / Claridad / Modo Noche / MBC)
        │   Compresión controlada, presencia vocal 1–3 kHz y expansión Mid-Side
        ▼
6. Limitador Anti-Clipping -> [ Bocina A ] (+ Ring Buffer 0–400 ms -> [ Bocina B ])
```

* **Rechazo estricto de cifras comerciales `PMPO`:** Todos los cálculos parten de potencia **RMS** y parámetros electromecánicos conservadores.
* **Restauración automática de audio en Windows:** Al pausar, cambiar de modo o cerrar inesperadamente (`atexit` + manejo de excepciones), `emergency_unmute_all` restaura las sesiones activas de Windows para evitar dejar el equipo en silencio.

---

## Catálogo de Perfiles Acústicos v2 (`data/speakers.json`)

| ID del Perfil | Modelo / Categoría | Nivel | Rango útil | RMS | Corte HPF | Posición Rec. | Modo Rec. |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `cat-compact-passive-radiator` | **Bocina portátil compacta con radiadores pasivos** | `estimado` | `100 Hz – 14 kHz` | `6 W` | `100 Hz` | `Libre` | Estéreo |
| `cat-tower-subwoofer` | **Torre de sonido económica con subwoofer** | `estimado` | `65 Hz – 16 kHz` | `20 W` | `62 Hz` | `Pared` | Estéreo |
| `cat-party-trolley` | **Bocina portátil grande tipo trolley de fiesta** | `estimado` | `55 Hz – 16.5 kHz` | `35 W` | `50 Hz` | `Exterior` | **Mono `-3 dB`** |
| `amazon-echo-show-5-2021` | **Amazon Echo Show 5 (2.ª gen, 2021)** | `estimado` | `100 Hz – 15 kHz` | `4 W` | `100 Hz` | `Pared` | **Mono `-3 dB`** |
| `generic-hm-805` | **Bocina portátil HM 805 (genérica)** | `estimado` | `90 Hz – 15 kHz` | `5 W` | `90 Hz` | `Libre` | Estéreo |
| `compact-tv-soundbar` | **Barra de sonido compacta para TV / escritorio (genérica)** | `estimado` | `85 Hz – 17 kHz` | `24 W` | `81 Hz` | `Pared` | Estéreo |
| `desktop-2-0-monitors` | **Monitores de escritorio 2.0 multimedia (genéricos)** | `estimado` | `70 Hz – 19 kHz` | `20 W` | `67 Hz` | `Libre` | Estéreo |
| `cylindrical-portable-360` | **Bocina portátil cilíndrica 360° con difusor cónico (genérica)** | `estimado` | `95 Hz – 15 kHz` | `8 W` | `95 Hz` | `Exterior` | **Mono `-3 dB`** |

---

## Guía Rápida de Instalación y Uso por Plataforma

### Opción A — Windows 10/11 (Instalador Autónomo `.exe`, Sin Equalizer APO)
1. Descarga **`OpenSpeaker-EQ-Setup.exe`** desde **[GitHub Releases](https://github.com/devfoundry-io/open-speaker-eq/releases)** o los artefactos de **[Build Windows Installer](https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-windows-installer.yml)**.
2. Ejecuta el asistente (no requiere permisos de Administrador ni drivers externos).
3. En **OpenSpeaker EQ**:
   * Elige tu perfil de bocina y posición física (**Libre / Pared / Esquina / Exterior**), o ejecuta **Calibración Auditiva (3 Pasos)** y **Probar Bocina (Ruido Rosa)** / detector de resonancias.
   * Selecciona **Salida Principal (Bocina A)** y, opcionalmente, activa **Salida Dual Sincronizada (Bocina B)** ajustando el retardo (`0.0–400.0 ms`) con el pulso de sincronización para eliminar ecos entre dos bocinas.
   * Usa `Ctrl+Shift+M` para abrir la **Mini-Consola Flotante**, `Ctrl+B` para **Bypass**, `Ctrl+M` para **Mono `-3 dB`**, `Ctrl+1..6` para presets y `F11` para pantalla completa.

### Opción B — App Web PWA (Directa en navegador, sin instalar)
1. Abre **[https://devfoundry-io.github.io/open-speaker-eq/](https://devfoundry-io.github.io/open-speaker-eq/)**.
2. Arrastra archivos o carpetas de audio locales, alterna entre **Slot A / Slot B / Original** con **Igualar Sonoridad (`≡dB`)** y activa el **Analizador RTA** o los controles de **Posición / Notch / Matriz L/R**.
3. Instala la PWA desde la cabecera para uso 100 % sin conexión (*Service Worker* `openspeaker-eq-v10`).

### Opción C — Extensión Multi-Navegador (YouTube, Spotify Web, Twitch, Netflix)
1. Descarga **`OpenSpeaker-EQ-Chromium.zip`** o **`OpenSpeaker-EQ-Firefox.zip`** desde **[Build Browser Extensions](https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-browser-extensions.yml)**.
2. Carga la extensión siguiendo **[`browser-extension/INSTALACION.md`](browser-extension/INSTALACION.md)**.

### Opción D — Android 9 a 17 (`.apk` nativo)
1. Descarga **`open-speaker-eq-debug-apk`** desde **[Build Android APK](https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-android-apk.yml)**.
2. Instala el `.apk`, activa el **Servicio Global** y configura perfil, Posición Acústica, filtros Notch, `≡dB` y *Sleep Timer* o añade los **widgets `1×1` / `4×1`**.

---

## Estructura del Repositorio y Automatización (CI/CD)

```text
open-speaker-eq/
├── README.md
├── LICENSE / CONTRIBUTING.md / SECURITY.md / CODE_OF_CONDUCT.md
├── data/
│   ├── speakers.json / presets.json / schema.json / schema.sql
├── scripts/
│   ├── validate_speakers.py                   # Valida esquema v2, reglas DSP, marcas y copias sincronizadas
│   └── generate_icons.py                      # Genera PNG, ICO y mipmap-* desde assets/logo-master.png
├── web-pwa/                                   # PWA HTML5/CSS3/JS + psychoBassWorklet.js + autoEqParser.js + sw.js
├── desktop-windows/
│   ├── requirements.txt                       # numpy, pyaudiowpatch, pycaw, comtypes, pillow, pystray
│   ├── installer/                             # build_icon.py + openspeaker_eq.iss
│   └── src/
│       ├── main.py                            # HiDPI, mutex único, --check-audio-deps
│       ├── core/                              # eq_calculator.py, speaker_repository.py
│       ├── audio/                             # device_manager.py, session_isolator.py, dsp_engine.py, dual_sync.py
│       └── ui/                                # theme.py, widgets.py, curve_canvas.py, calibration_wizard.py, mini_window.py, tray_icon.py, main_window.py
├── desktop/windows/vincular-openspeaker-apo.bat
├── browser-extension/                         # MV3 v2.0 (background, offscreen, audioHook, popup, shared, manifests)
├── android-app/                               # Kotlin XML MD3 v2.0 (EqCalculator, SpeakerEqEngine, AudioGlobalService, SessionManager, BackupManager, EqCurveView, MainActivity, Widgets)
├── tests/                                     # Pruebas automatizadas Python (unittest) y TypeScript (node:test)
└── .github/workflows/                         # validate-data, deploy-pages, build-windows-installer, build-browser-extensions, build-android-apk
```

### Scripts y Pruebas de Verificación Local
* **Catálogo y copias sincronizadas:** `python scripts/validate_speakers.py`
* **Suite Python (Core DSP, Audio Zero-Alloc/Dual-Sync, UI Windows):** `python -m unittest discover -s tests -p "test_*.py"`
* **Suite TypeScript (Paridad Web/Extensión, AutoEQ, Exportadores, HTML/MV3):** `npx tsx --test tests/eqCalculator.test.ts tests/desktopBridge.test.ts`

---

## Contribución, Seguridad, Licencias y Aviso Legal

* **Licencias duales:** Código fuente bajo **MIT** ([`LICENSE`](LICENSE)) y catálogo acústico `data/speakers.json` bajo **CC BY 4.0**.
* **Privacidad y seguridad:** Consulta [`SECURITY.md`](SECURITY.md) y [`CONTRIBUTING.md`](CONTRIBUTING.md).
* **Aviso de independencia comercial:** **OpenSpeaker EQ** es un proyecto abierto independiente sin afiliación ni patrocinio de fabricantes de hardware o plataformas. Cualquier denominación comercial citada cumple un rol estrictamente referencial de compatibilidad acústica.
