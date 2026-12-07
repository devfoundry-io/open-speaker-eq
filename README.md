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
    <img src="https://img.shields.io/badge/Plataformas-Web%20PWA%20%7C%20Windows%2010%2F11%20Aut%C3%B3nomo%20%7C%20Navegadores%20%7C%20Android%209--17-38BDF8.svg" alt="Plataformas soportadas" />
    <img src="https://img.shields.io/badge/Privacidad-100%25%20Local%20%C2%B7%20%240-0EA5E9.svg" alt="100% local y gratuito" />
  </p>
</div>

**OpenSpeaker EQ** corrige respuestas de frecuencia desequilibradas y protege físicamente bocinas compactas, genéricas o económicas mediante procesamiento digital de señales (DSP) calculado a partir de la física real del transductor (potencia **RMS**, frecuencia mínima útil y tipo de gabinete), evitando distorsión por subgraves imposibles y recortes digitales. Todo el procesamiento ocurre **100 % en local** en tu dispositivo, con presupuesto **$0**, código abierto, **sin cuentas de usuario, sin servidores externos y sin telemetría**.

---

## Ecosistema Multiplataforma (4 Pilares)

| Plataforma | Carpeta | Enfoque principal | Capacidades clave |
| :--- | :--- | :--- | :--- |
| **App de Escritorio Windows** | [`desktop-windows/`](desktop-windows/) | Audio global en Windows 10/11 **100 % autónomo (sin necesidad de Equalizer APO ni drivers externos)** | Motor DSP nativo en tiempo real con bloques estéreo `float32` a `48000 Hz` sobre WASAPI (`numpy`, `pyaudiowpatch`, `pycaw`). Dispone de dos modos de operación: **Captura Global Inteligente** (WASAPI Loopback con aislamiento selectivo de sesiones mediante Core Audio API para eliminar bucles de eco) y **Puente Dispositivo a Dispositivo** (enrutamiento de cable virtual a bocina física). Interfaz moderna Fluent Dark (`dwmapi.dll` con esquinas redondeadas, escalado HiDPI, panel Bento `1920×1080` y pantalla completa `F11`), minimizado en bandeja del sistema (*System Tray*), **restauración inmediata de audio** (`emergency_unmute_all`) ante salidas o pausas, e instalador profesional **`OpenSpeaker-EQ-Setup.exe`**. |
| **App Web (PWA)** | [`web-pwa/`](web-pwa/) | Uso inmediato en navegador (computadoras y dispositivos móviles, incluso sin conexión) | Reproductor local (`MP3`, `WAV`, `FLAC`, `OGG`, `M4A`, `AAC`, `OPUS`) con cola y reproducción continua (*gapless*), controles del sistema (`Media Session API`), graves psicoacústicos (`AudioWorklet`), comparador visual de dos bocinas, calibración orientativa por micrófono, importador AutoEQ/REW (`.txt`), *Modo Noche* y exportadores de perfiles para escritorio (Equalizer APO `.txt`, EasyEffects `.json` y CamillaDSP `.yml`). |
| **Extensión Multi-Navegador** | [`browser-extension/`](browser-extension/) | Ecualización directa por pestaña (YouTube, Spotify Web, Twitch, Netflix) | Motor dual Manifest V3: paquete Chromium (`OpenSpeaker-EQ-Chromium.zip` con `tabCapture` + documento *offscreen* para Chrome, Edge, Brave, Opera y Vivaldi) y paquete Firefox (`OpenSpeaker-EQ-Firefox.zip` con inyección `audioHook.js` para Firefox, Zen, Floorp, LibreWolf y base convertible a Safari en macOS). |
| **App Nativa Android** | [`android-app/`](android-app/) | Ecualización global del sistema en Android 9 a 17 (API 28–35) | Arquitectura de doble etapa en `DynamicsProcessing` (`PreEQ` de 12 bandas para protección física + `MBC` multibanda + `PostEQ` de 10 bandas para presets, ajustes personales y *Loudness Adaptativo*), servicio global híbrido (`AudioGlobalService` + `SessionManager` + detección Bluetooth), widgets de inicio `1×1` y `4×1`, mosaico de Ajustes Rápidos, generador de ruido rosa/barrido y respaldos `.json`. |

---

## Cadena de Procesamiento DSP y Protección de Hardware

Todas las aplicaciones del ecosistema comparten la misma formulación acústica (filtros Biquad IIR de segundo orden según las fórmulas RBJ) y respetan un orden riguroso de procesamiento para evitar recortes digitales (*clipping*) y proteger la integridad mecánica de los conos:

```text
[ Señal de Entrada de Audio ]
        │
        ▼
1. Pre-Ganancia Negativa Automática (Anti-Clipping)
        │   Atenuación previa estricta basada en la suma de picos máximos positivos
        ▼
2. Filtro Paso Alto HPF (Butterworth de 24 dB/octava)
        │   Corte en cascada (dos biquads Q=0.5412 y Q=1.3065) que suprime subgraves destructivos
        ▼
3. Ecualizador Paramétrico de 10 Bandas ISO (31 Hz – 16 kHz)
        │   Corrección de gabinete + preset de escucha + ecualización de usuario ([-12, +6] dB)
        ▼
4. Refuerzo de Bajos Seguro / Graves Psicoacústicos
        │   Realce controlado en 1.35 × fMin (80–160 Hz) o síntesis de armónicos perceptuales
        ▼
5. Claridad Vocal / Modo Noche / Volumen Inteligente / Expansor Estéreo
        │   Presencia en 1–3 kHz, limpieza en 250 Hz, compresión suave y matriz Mid-Side
        ▼
6. Limitador de Seguridad Anti-Distorsión
        │   Compresor/limitador suave antes del envío final al hardware
        ▼
[ Salida Segura hacia la Bocina ]
```

* **Pre-Ganancia negativa automática:** Calcula en tiempo real el atenuador previo (`pre_gain_db <= -pico_máximo`) de modo que ningún realce individual o combinado provoque saturación digital en la etapa de mezcla.
* **Filtro Paso Alto (HPF 24 dB/oct):** Elimina la energía subgrave inaudible por debajo de la frecuencia mínima útil del transductor (`fMin`), evitando sobre-excursión mecánica del cono, distorsión por intermodulación y sobrecalentamiento de la bobina.
* **Refuerzo de Bajos Seguro (`0 % – 100 %`):** Concentra la pegada justo en la zona segura del transductor (`1.35 × fMin`, acotada entre `80 Hz` y `160 Hz`) sin forzar frecuencias imposibles de `20–50 Hz`. En la **App Web (PWA)** se complementa con **Graves Psicoacústicos (`AudioWorklet`)** mediante generación de armónicos superiores.
* **Claridad Vocal (`0 % – 100 %`) y Modo Noche:** Aumenta la inteligibilidad de diálogos en `1–3 kHz`, atenúa resonancias plásticas o nasales en `250 Hz` y comprime suavemente el rango dinámico para escuchar con comodidad a bajo volumen.
* **Limitador de seguridad y Bypass A/B:** Todas las versiones disponen de un conmutador **Bypass A/B** (`EQ ACTIVO` / `BYPASS`) para comparar en milisegundos el sonido procesado contra la señal original sin perder las configuraciones guardadas.
* **Restauración segura del audio de Windows:** La aplicación de escritorio implementa un subsistema de seguridad con `atexit` y gestión de excepciones que desactiva de inmediato cualquier silencio en las sesiones de Windows (`emergency_unmute_all`), asegurando que el equipo **nunca se quede sin sonido** al pausar, cerrar o sufrir un cierre inesperado.
* **Rechazo estricto de cifras comerciales `PMPO`:** Los cálculos se basan exclusivamente en potencia **RMS** y parámetros electromecánicos reales. Las cifras publicitarias (por ejemplo *"3000W PMPO"*) se descartan por completo en el motor DSP.

---

## Catálogo de Perfiles Acústicos (`data/speakers.json`)

El catálogo maestro distingue con honestidad técnica entre estimaciones físicas y mediciones verificadas:
* **`estimado`:** Curvas calculadas a partir del diámetro del cono, potencia RMS, tipo de gabinete y límites mecánicos conservadores (sin cámara anecoica).
* **`medido_comunidad` / `medido_verificado`:** Perfiles basados en mediciones acústicas reproducibles enviadas y contrastadas por la comunidad.

| ID del Perfil | Modelo / Categoría | Nivel | Rango útil | RMS | Corte HPF | Modo | Alias de búsqueda |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `cat-compact-passive-radiator` | **Bocina portátil compacta con radiadores pasivos** | `estimado` | `100 Hz – 14 kHz` | `6 W` | `100 Hz` | Estéreo | `Charge 3`, `clon`, `radiadores laterales` |
| `cat-tower-subwoofer` | **Torre de sonido económica con subwoofer** | `estimado` | `65 Hz – 16 kHz` | `20 W` | `62 Hz` | Estéreo | `Kimiso`, `GTS`, `torre LED`, `FM` |
| `cat-party-trolley` | **Bocina portátil grande tipo trolley de fiesta** | `estimado` | `55 Hz – 16.5 kHz` | `35 W` | `50 Hz` | Estéreo | `trolley`, `ruedas`, `karaoke`, `Hopestar` |
| `amazon-echo-show-5-2021` | **Amazon Echo Show 5 (2.ª gen, 2021)** | `estimado` | `100 Hz – 15 kHz` | `4 W` | `100 Hz` | **Mono** | `Alexa`, `Echo Show 5`, `Echo Show 5 2021`, `Echo Show 2da gen`, `Amazon Alexa 5` |
| `generic-hm-805` | **Bocina portátil HM 805 (genérica)** | `estimado` | `90 Hz – 15 kHz` | `5 W` | `90 Hz` | Estéreo | `HM 805`, `HM-805`, `HM805`, `Bocina HM 805`, `Parlante HM805` |

> **Nota sobre perfiles mono:** En transductores individuales como el del perfil `amazon-echo-show-5-2021`, mantén el control **Expansor Estéreo en 100 % (neutro)** para evitar cancelaciones de fase acústica.

---

## Guía Rápida de Instalación y Uso por Plataforma

### Opción A — Windows 10/11 (Instalador Autónomo `.exe`, Sin Equalizer APO)

La aplicación de escritorio para Windows ahora es **totalmente independiente**: no requiere instalar Equalizer APO, no modifica archivos de configuración del sistema y no solicita permisos elevados de Administrador (UAC).

1. Descarga el instalador oficial **`OpenSpeaker-EQ-Setup.exe`** desde **[GitHub Releases](https://github.com/devfoundry-io/open-speaker-eq/releases)** o desde los artefactos del workflow **[Build Windows Installer](https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-windows-installer.yml)**.
2. Ejecuta el asistente de instalación para crear los accesos directos en el Menú Inicio y Escritorio.
3. Abre **OpenSpeaker EQ**:
   * **Modo Captura Global Inteligente (Recomendado):** Selecciona tu bocina de salida. El motor capturará el audio general del sistema vía WASAPI Loopback y aislará automáticamente las sesiones de audio para evitar bucles o ecos.
   * **Modo Puente Dispositivo a Dispositivo:** Selecciona un dispositivo de entrada (por ejemplo, un cable de audio virtual como VB-Cable) y tu bocina física de salida.
4. Elige el perfil de tu bocina y pulsa el interruptor **PROCESANDO (EQ ACTIVO)**. Puedes cerrar la ventana principal y la aplicación continuará funcionando en segundo plano desde la bandeja del sistema (*System Tray*).

*(Nota: Si utilizas la App Web PWA en el navegador y deseas exportar perfiles manuales hacia Equalizer APO, puedes seguir utilizando el archivo bat opcional [`desktop/windows/vincular-openspeaker-apo.bat`](desktop/windows/vincular-openspeaker-apo.bat)).*

### Opción B — App Web PWA (Directa en navegador, sin instalar)

1. Abre la versión web publicada en GitHub Pages: **[https://devfoundry-io.github.io/open-speaker-eq/](https://devfoundry-io.github.io/open-speaker-eq/)**
2. Selecciona la bocina, carga tus archivos de audio locales o prueba los tonos de prueba acústicos.
3. **Instalación como PWA:** Pulsa el botón **Instalar** en la cabecera (o el icono de instalación del navegador en Chrome, Edge o navegadores móviles). Gracias al *Service Worker* (`web-pwa/sw.js`), la aplicación funcionará de manera fluida incluso sin conexión a internet.

### Opción C — Extensión Multi-Navegador (YouTube, Spotify Web, Twitch, Netflix)

1. Descarga el archivo comprimido correspondiente desde **[Build Browser Extensions](https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-browser-extensions.yml)**:
   * **`OpenSpeaker-EQ-Chromium.zip`** para Google Chrome, Microsoft Edge, Brave, Opera y Vivaldi.
   * **`OpenSpeaker-EQ-Firefox.zip`** para Mozilla Firefox, Floorp, LibreWolf, Zen y Safari en macOS.
2. Sigue las instrucciones paso a paso detalladas en **[`browser-extension/INSTALACION.md`](browser-extension/INSTALACION.md)** para cargarla en modo desarrollador en menos de un minuto.

### Opción D — Android 9 a 17 (`.apk` nativo)

1. Descarga el paquete **`open-speaker-eq-debug-apk`** desde los artefactos de **[Build Android APK](https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-android-apk.yml)** o desde **[GitHub Releases](https://github.com/devfoundry-io/open-speaker-eq/releases)**.
2. Instala el archivo `.apk` habilitando la instalación desde orígenes desconocidos si tu gestor de archivos lo solicita.
3. Abre **OpenSpeaker EQ**, selecciona tu bocina y activa el **Servicio Global** para habilitar la ecualización `DynamicsProcessing` sobre todo el audio del sistema. Puedes añadir los **widgets `1×1` o `4×1`** o el mosaico de Ajustes Rápidos para alternar el ecualizador con un solo toque.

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
│   ├── logo-master.png                        # Logotipo maestro oficial en alta resolución
│   └── logo-master.jpg
├── data/
│   ├── speakers.json                          # Catálogo acústico maestro (CC BY 4.0)
│   ├── presets.json                           # Presets de uso (general, música, diálogo nocturno)
│   ├── schema.json                            # Esquema JSON de validación estructural
│   └── schema.sql                             # Definición relacional de referencia
├── scripts/
│   ├── validate_speakers.py                   # Validador de esquema, seguridad DSP, marcas y copias
│   └── generate_icons.py                      # Generador automático de íconos Web, Extensión y Android
├── web-pwa/                                   # Aplicación Web Progresiva (HTML5 / CSS3 / Vanilla JS)
│   ├── index.html
│   ├── manifest.json
│   ├── sw.js                                  # Caché y funcionamiento sin conexión (Service Worker)
│   ├── css/styles.css
│   ├── icons/                                 # Favicon e íconos PWA adaptativos
│   └── js/
│       ├── app.js                             # Interfaz, reproductor gapless, Media Session y comparador
│       ├── audioEngine.js                     # Grafo Web Audio API + HPF + EQ + Limitador
│       ├── psychoBassWorklet.js               # Procesador AudioWorklet de armónicos psicoacústicos
│       ├── eqCalculator.js                    # Motor matemático DSP compartido
│       ├── autoEqParser.js                    # Importador AutoEQ / REW (.txt)
│       ├── micCalibrator.js                   # Calibración orientativa local por micrófono
│       └── desktopBridge.js                   # Exportación de perfiles (Equalizer APO, EasyEffects, CamillaDSP)
├── desktop-windows/                           # Aplicación autónoma de escritorio para Windows 10/11
│   ├── requirements.txt                       # Dependencias: numpy, pyaudiowpatch, pycaw, comtypes, pillow, pystray
│   ├── installer/
│   │   ├── build_icon.py                      # Generador de app_icon.ico multi-resolución
│   │   └── openspeaker_eq.iss                 # Script Inno Setup 6 -> OpenSpeaker-EQ-Setup.exe
│   └── src/
│       ├── main.py                            # Entrada HiDPI, mutex de instancia única y banderas CLI
│       ├── core/
│       │   ├── eq_calculator.py               # Algoritmos biquad IIR, pre-ganancia y limitador
│       │   └── speaker_repository.py          # Carga de data/speakers.json y persistencia en %APPDATA%
│       ├── audio/
│       │   ├── device_manager.py              # Enumeración WASAPI Loopback y endpoints de renderizado
│       │   ├── session_isolator.py            # Aislamiento de sesiones con Core Audio API y fail-safe unmute
│       │   └── dsp_engine.py                  # Motor de streaming WASAPI en tiempo real a 48 kHz
│       └── ui/
│           ├── theme.py                       # Paleta Fluent Dark y atributos DWM nativos Windows 11
│           ├── widgets.py                     # Tarjetas, faders, botones y conmutadores redondeados
│           ├── curve_canvas.py                # Gráfica de respuesta de frecuencia logarítmica vectorial
│           ├── tray_icon.py                   # Icono interactivo en bandeja del sistema (System Tray)
│           └── main_window.py                 # Ventana Bento 1920x1080 con esquinas redondeadas y F11
├── desktop/
│   └── windows/
│       └── vincular-openspeaker-apo.bat       # Script opcional para enlazar la Web PWA con Equalizer APO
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
│           ├── dsp/                           # SpeakerEqEngine, EqCalculator, AdaptiveLoudnessController
│           ├── service/                       # AudioGlobalService, SessionManager
│           ├── bluetooth/                     # BluetoothProfileManager
│           ├── data/                          # BackupManager (.json)
│           ├── ui/                            # MainActivity, EqCurveView
│           └── widget/                        # OpenSpeakerWidgetProvider (widgets 1x1 y 4x1)
├── tests/                                     # Pruebas automatizadas de paridad DSP y puentes
└── .github/workflows/
    ├── validate-data.yml                      # Verifica esquema JSON, reglas acústicas y copias sincronizadas
    ├── deploy-pages.yml                       # Despliega automáticamente web-pwa/ en GitHub Pages
    ├── build-windows-installer.yml            # Compila OpenSpeaker-EQ-Setup.exe con PyInstaller + Inno Setup
    ├── build-browser-extensions.yml           # Empaqueta OpenSpeaker-EQ-Chromium.zip y OpenSpeaker-EQ-Firefox.zip
    └── build-android-apk.yml                  # Compila app-debug.apk con Android SDK API 35
```

### Scripts de Mantenimiento y Verificación
* **`python scripts/validate_speakers.py`**: Valida `data/speakers.json` contra `data/schema.json`, comprueba que las ganancias se mantengan dentro del rango seguro (`[-12, +6] dB`), verifica el filtro de corte mínimo, audita que no se incluyan marcas registradas de teléfonos y verifica que las copias en `browser-extension/data/speakers.json` y `android-app/app/src/main/assets/speakers.json` sean idénticas.
* **`python scripts/generate_icons.py`**: Genera todos los recursos gráficos (PNG, ICO, densidades Android `mipmap-*`) a partir de `assets/logo-master.png`.

---

## Contribución, Seguridad, Licencias y Aviso Legal

* **Cómo contribuir:** Consulta la guía en [`CONTRIBUTING.md`](CONTRIBUTING.md) para enviar perfiles acústicos nuevos mediante mediciones físicas reales o estimaciones fundamentadas, o para proponer mejoras en el código mediante *Pull Request*. Consulta también el [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md).
* **Reglas estrictas para nuevos perfiles:**
  * No ingresar cifras comerciales **PMPO** como potencia real; documentarlas únicamente en el campo informativo `claimed_pmpo_label`.
  * En bocinas genéricas o réplicas, utilizar descripciones objetivas como `"Bocina portátil compacta con radiadores pasivos (genérica)"` sin pretender que sean modelos originales.
* **Seguridad y privacidad:** Consulta [`SECURITY.md`](SECURITY.md) para conocer los compromisos de ejecución 100 % local y los canales para reportar incidencias de seguridad de forma privada.
* **Licencias duales:**
  * **Código fuente (`desktop-windows/`, `web-pwa/`, `browser-extension/`, `android-app/`, `scripts/`):** Licencia **MIT** ([`LICENSE`](LICENSE)).
  * **Base de datos acústica (`data/speakers.json`):** Licencia **Creative Commons Atribución 4.0 Internacional (CC BY 4.0)**.
* **Aviso de independencia comercial:** **OpenSpeaker EQ** es un desarrollo independiente de código abierto sin afiliación, patrocinio ni relación comercial con Amazon, Harman International, JBL, Sony ni con ningún fabricante de dispositivos. Cualquier marca o denominación comercial se menciona con fines estrictamente referenciales de compatibilidad acústica.
