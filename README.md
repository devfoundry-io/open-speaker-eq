<div align="center">
  <img src="web-pwa/icons/icon-192.png" alt="Logo de OpenSpeaker EQ" width="128" height="128" />
  <h1>OpenSpeaker EQ</h1>
  <p><strong>Ecosistema abierto de optimización acústica y protección física DSP para bocinas Bluetooth, torres multimedia y equipos portátiles económicos.</strong></p>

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
    <img src="https://img.shields.io/badge/Plataformas-Web%20PWA%20%7C%20Windows%2010%2F11%20%7C%20Navegadores%20%7C%20Android%209--17-38BDF8.svg" alt="Plataformas soportadas" />
    <img src="https://img.shields.io/badge/Privacidad-100%25%20Local%20%C2%B7%20%240-0EA5E9.svg" alt="100% local y gratuito" />
  </p>
</div>

**OpenSpeaker EQ** corrige respuestas de frecuencia desequilibradas y protege físicamente bocinas compactas, genéricas o económicas mediante procesamiento digital de señales (DSP) calculado a partir de la física real del transductor (potencia **RMS**, frecuencia mínima útil y tipo de gabinete), evitando distorsión por subgraves imposibles y recortes digitales. Todo el procesamiento ocurre **100 % en local** en tu dispositivo, con presupuesto **$0**, código abierto, **sin cuentas de usuario, sin servidores externos y sin telemetría**.

---

## Ecosistema Multiplataforma (4 Pilares)

| Plataforma | Carpeta | Enfoque principal | Capacidades clave |
| :--- | :--- | :--- | :--- |
| **App Web (PWA)** | [`web-pwa/`](web-pwa/) | Uso inmediato en navegador (PC y dispositivos móviles, incluso sin conexión) | Reproductor local (`MP3`, `WAV`, `FLAC`, `OGG`, `M4A`, `AAC`, `OPUS`) con cola y reproducción continua (*gapless*), controles del sistema (`Media Session API`), graves psicoacústicos (`AudioWorklet`), comparador visual de dos bocinas, calibración opcional por micrófono, importador AutoEQ/REW (`.txt`) y puente para Windows (Equalizer APO), Linux (EasyEffects `.json`) y macOS/Linux (CamillaDSP `.yml`). |
| **App de Escritorio Windows** | [`desktop-windows/`](desktop-windows/) | Audio global en Windows 10/11 (juegos, música, llamadas y reproductores) | Interfaz oscura nativa estilo **Fluent Design** (`dwmapi.dll` con esquinas y bordes redondeados, escalado HiDPI, panel Bento `1920×1080` y pantalla completa `F11`), consumo ligero en Python + `tkinter`, minimizado en bandeja del sistema (*System Tray*), escritura atómica en `%APPDATA%\OpenSpeakerEQ\openspeaker_eq.txt` para Equalizer APO e instalador **`OpenSpeaker-EQ-Setup.exe`**. |
| **Extensión Multi-Navegador** | [`browser-extension/`](browser-extension/) | Ecualización directa por pestaña (YouTube, Spotify Web, Twitch, Netflix) | Motor dual Manifest V3: paquete Chromium (`OpenSpeaker-EQ-Chromium.zip` con `tabCapture` + documento *offscreen* para Chrome, Edge, Brave, Opera y Vivaldi) y paquete Firefox (`OpenSpeaker-EQ-Firefox.zip` con `audioHook.js` para Firefox, Zen, Floorp, LibreWolf y base convertible a Safari en macOS). |
| **App Nativa Android** | [`android-app/`](android-app/) | Ecualización global del sistema en Android 9 a 17 (API 28–35) | Arquitectura de doble etapa en `DynamicsProcessing` (`PreEQ` de 12 bandas para protección física + `MBC` multibanda + `PostEQ` de 10 bandas para presets, ajustes personales y *Loudness Adaptativo*), servicio global híbrido (`AudioGlobalService` + `SessionManager` + detección Bluetooth), widgets de inicio `1×1` y `4×1`, generador de ruido rosa/barrido y respaldos `.json`. |

---

## Cadena de Procesamiento DSP y Protección de Hardware

Todas las plataformas comparten la misma matemática acústica y respetan un orden estricto de procesamiento para garantizar cero recorte digital (*clipping*) y proteger conos pequeños:

```text
[ Señal de Entrada ]
        │
        ▼
1. Pre-Ganancia Negativa Automática (Anti-Clipping)
        │   Compensa el pico positivo total (base + preset + usuario + efectos)
        ▼
2. Filtro Paso Alto HPF (24 dB/octava)
        │   Elimina subgraves inaudibles por debajo de la frecuencia mínima útil (fMin)
        ▼
3. Ecualizador Paramétrico de 10 Bandas ISO (31 Hz – 16 kHz)
        │   Corrección física de gabinete + preset de uso + ajuste personal ([-12, +6] dB)
        ▼
4. Refuerzo de Bajos Seguro / Graves Psicoacústicos
        │   Realce controlado en 1.35 × fMin (80–160 Hz) o armónicos en Web AudioWorklet
        ▼
5. Claridad Vocal / Modo Noche / Volumen Inteligente / Expansor Estéreo
        │   Presencia en 1–3 kHz, limpieza en 250 Hz, nivelador MBC y matriz Mid-Side
        ▼
6. Limitador de Seguridad Anti-Distorsión
        │   Contiene picos transitorios antes de la salida Bluetooth, USB o AUX
        ▼
[ Salida Segura hacia la Bocina ]
```

* **Pre-Ganancia negativa automática:** Calcula dinámicamente el atenuador previo (`pre_gain_db <= -pico_máximo`) para que ningún realce provoque saturación digital.
* **Filtro Paso Alto (HPF 24 dB/oct):** Recorta las frecuencias subgraves que un transductor compacto no puede emitir, reduciendo vibraciones mecánicas y sobrecalentamiento de bobina.
* **Refuerzo de Bajos Seguro (`0 % – 100 %`):** Suma pegada justo por encima de la frecuencia de corte física (`1.35 × fMin`, limitada al rango seguro `80 Hz – 160 Hz`) sin forzar `20–40 Hz`. En la **App Web (PWA)** se complementa con **Graves Psicoacústicos (`AudioWorklet`)** para generar armónicos perceptuales.
* **Claridad Vocal (`0 % – 100 %`) y Modo Noche:** Realza inteligibilidad en `1–3 kHz`, atenúa resonancias plásticas en `250 Hz` y suaviza el rango dinámico en escucha nocturna.
* **Limitador de seguridad y Bypass A/B:** Todas las aplicaciones incluyen un botón **Bypass A/B** (`EQ ON` / `BYPASS`) para comparar al instante la respuesta procesada frente al audio original sin alterar tus ajustes guardados.
* **Rechazo estricto de cifras `PMPO`:** Todo cálculo usa exclusivamente potencia **RMS** real o estimada; las cifras comerciales tipo *"5000W PMPO"* se ignoran por completo en el motor DSP.

---

## Catálogo de Perfiles Acústicos (`data/speakers.json`)

El proyecto distingue de forma transparente entre mediciones verificadas y estimaciones físicas:
* **`estimado`:** Curvas calculadas por geometría del transductor, tamaño de gabinete y límites físicos conservadores (sin cámara anecoica).
* **`medido_comunidad` / `medido_verificado`:** Perfiles respaldados por mediciones acústicas reproducibles enviadas y contrastadas por colaboradores.

| ID del Perfil | Modelo / Categoría | Nivel | Rango útil | RMS | Corte HPF | Alias de búsqueda |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `cat-compact-passive-radiator` | **Bocina portátil compacta con radiadores pasivos** | `estimado` | `100 Hz – 14 kHz` | `6 W` | `100 Hz` | `Charge 3`, `clon`, `radiadores laterales` |
| `cat-tower-subwoofer` | **Torre de sonido económica con subwoofer** | `estimado` | `65 Hz – 16 kHz` | `20 W` | `62 Hz` | `Kimiso`, `GTS`, `torre LED`, `FM` |
| `cat-party-trolley` | **Bocina portátil grande tipo trolley de fiesta** | `estimado` | `55 Hz – 16.5 kHz` | `35 W` | `50 Hz` | `trolley`, `ruedas`, `karaoke`, `Hopestar` |
| `amazon-echo-show-5-2021` | **Amazon Echo Show 5 (2.ª gen, 2021)** *(canal `mono`)* | `estimado` | `100 Hz – 15 kHz` | `4 W` | `100 Hz` | `Alexa`, `Echo Show 5`, `Echo Show 5 2021`, `Echo Show 2da gen`, `Amazon Alexa 5` |
| `generic-hm-805` | **Bocina portátil HM 805 (genérica)** *(canal `stereo`)* | `estimado` | `90 Hz – 15 kHz` | `5 W` | `90 Hz` | `HM 805`, `HM-805`, `HM805`, `Bocina HM 805`, `Parlante HM805` |

> **Nota sobre perfiles mono:** En dispositivos de transductor único como `amazon-echo-show-5-2021`, mantén el **Expansor Estéreo en 100 % (neutro)** para evitar cancelaciones de fase.

---

## Guía Rápida de Instalación y Uso por Plataforma

### Opción A — Web PWA (Sin instalar nada)
1. Abre la aplicación publicada en GitHub Pages: **[https://devfoundry-io.github.io/open-speaker-eq/](https://devfoundry-io.github.io/open-speaker-eq/)**
2. Selecciona tu bocina o categoría base, carga archivos locales o usa el puente hacia tu sistema operativo en la tarjeta **Ecualizar toda tu PC**.
3. **Instalar como aplicación:** Pulsa el botón **Instalar** en la barra superior (o el ícono de instalar en la barra de direcciones en Chrome/Edge, o *Compartir → Añadir a pantalla de inicio* en navegadores móviles). El *Service Worker* (`web-pwa/sw.js`) permite usarla sin conexión a internet.

### Opción B — Windows 10/11 (Instalador `.exe` + Equalizer APO)
1. Instala **[Equalizer APO](https://sourceforge.net/projects/equalizerapo/)** y marca tu dispositivo de salida en su herramienta `Configurator.exe` (reinicia si Windows lo solicita).
2. Descarga **`OpenSpeaker-EQ-Setup.exe`** desde **[Releases](https://github.com/devfoundry-io/open-speaker-eq/releases)** o desde los artefactos de la última ejecución exitosa del workflow **[Build Windows Installer](https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-windows-installer.yml)**.
3. Ejecuta el instalador y abre **OpenSpeaker EQ**.
4. Pulsa **"Vincular Equalizer APO"** (1 clic). La aplicación creará un respaldo `config.txt.bak`, enlazará la ruta segura `%APPDATA%\OpenSpeakerEQ\openspeaker_eq.txt` y aplicará cada cambio en tiempo real con escritura atómica.
   *(Si prefieres vincular la Web PWA directamente con Equalizer APO sin instalar la app nativa, también dispones del script [`desktop/windows/vincular-openspeaker-apo.bat`](desktop/windows/vincular-openspeaker-apo.bat)).*

### Opción C — Extensión de Navegador (YouTube, Spotify Web, Twitch, Netflix)
1. Ve al workflow **[Empaquetar Extensión Multi-Navegador](https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-browser-extensions.yml)** y descarga:
   * **`OpenSpeaker-EQ-Chromium.zip`** para Chrome, Microsoft Edge, Brave, Opera y Vivaldi.
   * **`OpenSpeaker-EQ-Firefox.zip`** para Firefox, LibreWolf, Floorp, Zen y conversión a Safari en macOS.
2. Sigue la guía paso a paso en **[`browser-extension/INSTALACION.md`](browser-extension/INSTALACION.md)**.

### Opción D — Android 9 a 17 (`.apk` nativo)
1. Descarga el artefacto **`open-speaker-eq-debug-apk`** desde **[GitHub Actions](https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-android-apk.yml)** (o el `.apk` publicado en **[Releases](https://github.com/devfoundry-io/open-speaker-eq/releases)**).
2. Instala el paquete permitiendo la instalación desde tu navegador o gestor de archivos.
3. Abre **OpenSpeaker EQ**, activa el interruptor del **Servicio Global** para enlazar `DynamicsProcessing` en dos etapas (`PreEQ` + `MBC` + `PostEQ`) sobre la salida multimedia del sistema y añade opcionalmente los **widgets `1×1` o `4×1`** a tu pantalla de inicio para alternar **Bypass A/B** o cambiar presets al instante.

---

## Estructura del Repositorio y Automatización (CI/CD)

```text
open-speaker-eq/
├── README.md                                  # Documentación principal del ecosistema
├── LICENSE                                    # Licencia MIT para el código fuente
├── CONTRIBUTING.md                            # Guía comunitaria para aportar perfiles y código
├── SECURITY.md                                # Política de seguridad y privacidad local
├── CODE_OF_CONDUCT.md                         # Código de conducta del proyecto
├── assets/
│   ├── logo-master.png                        # Imagen maestra oficial del logotipo
│   └── logo-master.jpg
├── data/
│   ├── speakers.json                          # Catálogo acústico maestro (CC BY 4.0)
│   ├── presets.json                           # Presets transversales (incluye night-dialogue)
│   ├── schema.json                            # Esquema JSON de validación estructural
│   └── schema.sql                             # Definición relacional de referencia
├── scripts/
│   ├── validate_speakers.py                   # Validador de esquema, seguridad DSP, marcas y sincronización
│   └── generate_icons.py                      # Generador automático de íconos Web, Extensión y Android
├── web-pwa/                                   # Aplicación Web Progresiva (HTML5 / CSS3 / Vanilla JS)
│   ├── index.html
│   ├── manifest.json
│   ├── sw.js                                  # Caché offline (Service Worker)
│   ├── css/styles.css
│   ├── icons/                                 # Íconos PWA y favicon generados
│   └── js/
│       ├── app.js                             # Interfaz, reproductor gapless, Media Session y comparador
│       ├── audioEngine.js                     # Grafo Web Audio API + HPF + EQ + Limitador
│       ├── psychoBassWorklet.js               # Procesador AudioWorklet de graves psicoacústicos
│       ├── eqCalculator.js                    # Motor matemático DSP compartido
│       ├── autoEqParser.js                    # Importador AutoEQ / REW (.txt)
│       ├── micCalibrator.js                   # Calibración orientativa local por micrófono
│       └── desktopBridge.js                   # Exportación / enlace Windows, Linux y macOS
├── desktop-windows/                           # Aplicación nativa de escritorio para Windows 10/11
│   ├── requirements.txt                       # Dependencias mínimas (pystray, Pillow)
│   ├── installer/
│   │   ├── build_icon.py                      # Genera app_icon.ico multi-resolución
│   │   └── openspeaker_eq.iss                 # Script Inno Setup 6 -> OpenSpeaker-EQ-Setup.exe
│   └── src/
│       ├── main.py                            # Entrada HiDPI, mutex de instancia única y flags CLI
│       ├── core/
│       │   ├── eq_calculator.py               # Paridad DSP exacta con la PWA y AutoEQ
│       │   └── speaker_repository.py          # Carga segura de data/speakers.json y ajustes en %APPDATA%
│       ├── bridge/
│       │   └── apo_manager.py                 # Escritura atómica UTF-8 sin BOM y enlace UAC Equalizer APO
│       └── ui/
│           ├── theme.py                       # Paleta Fluent Dark y atributos DWM nativos Windows 11
│           ├── widgets.py                     # Tarjetas, botones, badges, toggles y faders redondeados
│           ├── curve_canvas.py                # Gráfica vectorial logarítmica en tiempo real
│           ├── main_window.py                 # Tablero Bento 1920x1080 y pantalla completa F11
│           └── tray_icon.py                   # Controlador de bandeja del sistema (System Tray)
├── desktop/
│   └── windows/
│       └── vincular-openspeaker-apo.bat       # Vinculador directo para usar Equalizer APO desde la Web PWA
├── browser-extension/                         # Extensión WebExtensions Manifest V3
│   ├── INSTALACION.md
│   ├── background.js
│   ├── offscreen.html
│   ├── offscreen.js
│   ├── manifests/                             # Manifiestos dedicados Chromium y Firefox/Gecko
│   ├── content/audioHook.js                   # Captura universal para Firefox/Zen/Floorp/LibreWolf/Safari
│   ├── shared/                                # browserApi.js, eqCalculator.js, dspEngine.js
│   ├── popup/                                 # Interfaz emergente oscura
│   └── data/speakers.json                     # Copia sincronizada del catálogo maestro
├── android-app/                               # Aplicación nativa Android (Kotlin + XML Material Design 3)
│   ├── build.gradle.kts
│   ├── settings.gradle.kts
│   └── app/src/main/
│       ├── AndroidManifest.xml
│       ├── assets/speakers.json               # Copia sincronizada del catálogo maestro
│       └── java/com/openspeakereq/
│           ├── dsp/                           # SpeakerEqEngine, EqCalculator, AdaptiveLoudnessController, ToneGeneratorEngine
│           ├── service/                       # AudioGlobalService, SessionManager
│           ├── bluetooth/                     # BluetoothProfileManager
│           ├── data/                          # BackupManager (.json)
│           ├── ui/                            # MainActivity, EqCurveView
│           └── widget/                        # OpenSpeakerWidgetProvider (widgets 1x1 y 4x1)
├── tests/                                     # Pruebas unitarias de paridad DSP y puente de escritorio
└── .github/workflows/
    ├── validate-data.yml                      # Verifica esquema, reglas acústicas, marcas y copias sincronizadas
    ├── deploy-pages.yml                       # Publica web-pwa/ en GitHub Pages
    ├── build-windows-installer.yml            # Compila OpenSpeaker-EQ-Setup.exe con PyInstaller + Inno Setup
    ├── build-browser-extensions.yml           # Genera OpenSpeaker-EQ-Chromium.zip y OpenSpeaker-EQ-Firefox.zip
    └── build-android-apk.yml                  # Compila app-debug.apk en Android SDK API 35
```

### Scripts de mantenimiento y verificación
* **`python scripts/validate_speakers.py`**: Valida `data/speakers.json` contra `data/schema.json`, audita límites seguros (`[-12, +6] dB`, pre-ganancia negativa y corte HPF mínimo), prohíbe marcas registradas sin calificador en perfiles genéricos y comprueba que las copias en `browser-extension/data/speakers.json` y `android-app/app/src/main/assets/speakers.json` estén exactamente sincronizadas.
* **`python scripts/generate_icons.py`**: Regenera automáticamente todos los íconos PNG/ICO para `web-pwa/icons/`, `browser-extension/icons/` y las densidades `mipmap-*` / adaptativas de `android-app/app/src/main/res/` a partir de `assets/logo-master.png` (requiere `Pillow`).

---

## Contribución, Seguridad, Licencias y Aviso Legal

* **Cómo contribuir:** Consulta [`CONTRIBUTING.md`](CONTRIBUTING.md) para aprender a medir o estimar una bocina nueva sin saber programar (usando datos reales de voltaje/corriente y potencia RMS) o para enviar mejoras de código mediante *Pull Request*. Revisa también nuestro [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md).
* **Reglas estrictas para nuevos perfiles:**
  * Nunca ingreses cifras comerciales **PMPO** como potencia real (anótalas únicamente en `claimed_pmpo_label` si deseas documentar la etiqueta de caja).
  * Si un producto es genérico o réplica, **no uses logotipos ni nombres comerciales como si fueran originales**: utiliza una descripción física clara como `"Bocina tipo [Modelo] (genérica)"`.
* **Seguridad y privacidad:** Consulta [`SECURITY.md`](SECURITY.md) para conocer nuestras garantías de ejecución 100 % local y cómo reportar vulnerabilidades de forma privada en GitHub Security Advisories.
* **Licencias duales:**
  * **Código fuente (`web-pwa/`, `desktop-windows/`, `desktop/`, `browser-extension/`, `android-app/`, `scripts/`):** Licencia **MIT** ([`LICENSE`](LICENSE)).
  * **Base de datos acústica (`data/speakers.json`):** Licencia **Creative Commons Atribución 4.0 Internacional (CC BY 4.0)**.
* **Aviso de independencia comercial:** **OpenSpeaker EQ** es un proyecto comunitario independiente sin afiliación, patrocinio ni respaldo de Amazon, Harman International, JBL, Sony ni de ningún otro fabricante de hardware o software. Cualquier referencia a nombres de modelos comerciales se incluye exclusivamente con fines descriptivos de compatibilidad y referencia acústica.
