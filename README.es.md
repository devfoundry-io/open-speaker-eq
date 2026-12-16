<p align="right">[🇺🇸 <a href="README.md">English</a>] | [🇪🇸 <strong>Español</strong>]</p>

<div align="center">
  <img src="web-pwa/icons/icon-192.png" alt="Logo de OpenSpeaker EQ" width="128" height="128" />
  <h1>OpenSpeaker EQ — Ecualizador DSP Multiplataforma Gratuito, Optimizador de Audífonos y Salida Dual Sincronizada</h1>
  <p><strong>Ecosistema abierto multiplataforma de optimización acústica, Salida Dual Sincronizada y protección física/auditiva DSP para bocinas Bluetooth, torres multimedia, audífonos genéricos de todo tipo e iPhone/iPad.</strong></p>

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
    <a href="https://github.com/devfoundry-io/open-speaker-eq/releases/latest"><img src="https://img.shields.io/badge/Versi%C3%B3n-2.1.2-38BDF8.svg" alt="Versión 2.1.2" /></a>
    <img src="https://img.shields.io/badge/Plataformas-Windows%2011%20%7C%20Web%20PWA%20%7C%20Browser%20Extensions%20%7C%20Android%20%7C%20iOS%2FiPadOS-38BDF8.svg" alt="Plataformas soportadas" />
    <img src="https://img.shields.io/badge/Privacidad-100%25%20Local%20%C2%B7%20%240%20%C2%B7%20%3C50MB%20RAM-0EA5E9.svg" alt="100% local, gratuito y ligero" />
  </p>
  <p>
    <a href="https://devfoundry-io.github.io/open-speaker-eq/"><strong>🌐 Abrir Web PWA</strong></a> ·
    <a href="https://github.com/devfoundry-io/open-speaker-eq/releases/latest"><strong>⬇️ Descargar v2.1.2 (Releases)</strong></a>
  </p>
</div>

**OpenSpeaker EQ v2.1** es una solución integral de código abierto para corregir respuestas de frecuencia desequilibradas, neutralizar resonancias de gabinete o copa y proteger tanto transductores compactos como la audición humana mediante procesamiento digital de señales (DSP) basado en física acústica real (potencia **RMS** en `mW`/`W`, impedancia `Ω`, frecuencia mínima útil `fMin` y tipo de recinto/ajuste). Toda la ejecución ocurre **100 % en local**, con presupuesto **$0**, **sin cuentas de usuario, sin servidores externos, sin CDNs de fuentes/íconos y sin telemetría**, manteniendo un consumo menor a **50 MB de RAM** (altamente fluido incluso en equipos de 4 GB de RAM).

---

## 1. Tabla Comparativa del Ecosistema (Las 5 Plataformas)

| Plataforma | Motor de Audio | Alcance y Aislamiento de Audio | Formato e Instalación |
| :--- | :--- | :--- | :--- |
| **Windows 11** (`desktop-windows/`) | WASAPI Loopback (`pyaudiowpatch`, `numpy`, `pycaw`) | Sistema completo + aislamiento de navegadores (**Opera GX**, Chrome, Edge, Firefox, Brave) + **Salida Dual Sincronizada (Bocina A + B con retardo `0–400 ms`)**. | Instalador autónomo Inno Setup (`OpenSpeaker-EQ-Setup.exe`) o script PowerShell sin Equalizer APO. |
| **Web PWA** (`web-pwa/`) | Web Audio API / `AudioWorklet` / `Media Session API` | Reproductor local de archivos (`MP3`, `WAV`, `FLAC`, `OGG`, `M4A`, `AAC`, `OPUS`) y transmisión web en pestaña. | Instalación instantánea desde navegador (PWA con *Service Worker* offline) o uso directo en [GitHub Pages](https://devfoundry-io.github.io/open-speaker-eq/). |
| **Extensión de Navegador** (`browser-extension/`) | Manifest V3 (`tabCapture` + `offscreen` en Chromium / `audioHook.js` en Firefox) | Ecualización directa por pestaña (YouTube, Spotify Web, Twitch, Netflix, SoundCloud). | Paquetes `.zip` para Chromium y AMO (*Add-ons Mozilla*) para Firefox (0 errores / 0 avisos). |
| **Android 9 a 17** (`android-app/`) | `DynamicsProcessing` (`PreEQ` 12 bandas + `MBC` 3 bandas + `PostEQ` 10 bandas + Limitador) | Ecualización global del sistema en Android (API 28–35) con auto-perfil por Bluetooth. | APK nativo descargable desde [GitHub Releases](https://github.com/devfoundry-io/open-speaker-eq/releases/latest) (`OpenSpeaker-EQ-Android.apk`). |
| **iOS / iPadOS** (`ios-app/`) | `AVAudioEngine`, `AVAudioUnitEQ`, `Accelerate.vDSP` + Extensión de Safari | Reproductor local Hi-Fi con segundo plano y pantalla de bloqueo + **Extensión de Safari para iOS** (`SafariWebExtension`) para YouTube y web audio. | IPA sin firma (`OpenSpeaker-EQ-iOS-unsigned.ipa`) instalable vía AltStore/SideStore/Sideloadly, o Xcode con Apple ID gratuito. |

---

## 2. Núcleo DSP de Seguridad y Catálogo Acústico (`data/speakers.json` v2)

Todas las plataformas ejecutan la misma arquitectura de filtros biquad RBJ de 2.º orden en cascada bajo una cadena de seguridad estricta:

```text
[ Señal de Entrada de Audio ]
        │
        ▼
1. Pre-Ganancia Negativa Automática (Anti-Clipping) + Trim ±dB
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

### Funciones Transversales del Núcleo:
1. **Downmix Estéreo a Mono Inteligente (`-3 dB`, `0.7071`):** Suma coherente de canales para bocinas de un solo altavoz o audífonos mono sin saturación.
2. **Compensación de Posición Acústica (*Boundary Gain*):** Modos **Libre/Escritorio**, **Contra Pared**, **En Esquina** y **Exterior**.
3. **Comparador A/B/C con Igualación de Volumen (*Loudness-Matched Bypass*)**: Alterna entre `Slot A`, `Slot B` y `Original` manteniendo idéntica sonoridad subjetiva.
4. **Matriz Estéreo Avanzada:** Balance L/R de precisión, Intercambio de Canales (*Swap L↔R*) e Inversión de Polaridad (`180°`).
5. **Validador Automático:** El script `scripts/validate_speakers.py` audita la integridad del esquema v2.1 y asegura que todos los perfiles cumplan con las reglas de potencia RMS y DSP antes de compilar.

---

## 3. Sección Especial: Catálogo de Bocinas y 10 Arquetipos de Audífonos Genéricos

OpenSpeaker EQ v2.1 incorpora un conmutador superior **`[ Bocinas | Audífonos ]`** y filtros por categorías (`Over-Ear`, `IEM`, `TWS`, `On-Ear`, `Gaming`, `Open-Ear`), cubriendo **19 perfiles acústicos totales** (**9 bocinas multimedia y 10 arquetipos de audífonos genéricos sin marcas comerciales ni cifras PMPO**):

| ID del Perfil | Arquetipo / Categoría | Rango Útil | RMS / Impedancia | HPF | Ajuste / Sello (*Fit*) | Protecciones / Filtros Activos |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `cat-compact-passive-radiator` | **Bocina portátil compacta con radiador pasivo** | `100 Hz – 14 kHz` | `6 W · 4 Ω` | `100 Hz` | Libre | Estéreo (Radiador pasivo optimizado) |
| `cat-tower-subwoofer` | **Torre de sonido económica con subwoofer** | `65 Hz – 16 kHz` | `20 W · 4 Ω` | `62 Hz` | Pared | Graves profundos controlados |
| `cat-party-trolley` | **Bocina portátil grande tipo trolley de fiesta** | `55 Hz – 16.5 kHz` | `35 W · 4 Ω` | `50 Hz` | Exterior | **Mono `-3 dB`** + Presencia |
| `kbroad-kts-2466` | **Kbroad KTS-2466 (Bocina Portátil Bass-Reflex)** | `63 Hz – 17 kHz` | `15 W · 4 Ω` | `60 Hz` | Pared | **Mono `-3 dB`** + Notch `185 Hz` / `950 Hz` + Limitador `-2 dBFS` |
| `amazon-echo-show-5-2021` | **Asistente inteligente con pantalla (2.ª gen)** | `100 Hz – 15 kHz` | `4 W · 4 Ω` | `100 Hz` | Pared | **Mono `-3 dB`** + Claridad vocal |
| `generic-hm-805` | **Bocina portátil genérica HM 805** | `90 Hz – 15 kHz` | `5 W · 4 Ω` | `90 Hz` | Libre | Estéreo equilibrado |
| `compact-tv-soundbar` | **Barra de sonido compacta para TV / escritorio** | `85 Hz – 17 kHz` | `24 W · 4 Ω` | `81 Hz` | Pared | Amplitud espacial ensanchada |
| `desktop-2-0-monitors` | **Monitores de escritorio 2.0 multimedia** | `70 Hz – 19 kHz` | `20 W · 4 Ω` | `67 Hz` | Libre | Respuesta plana de referencia |
| `cylindrical-portable-360` | **Bocina portátil cilíndrica 360° con difusor** | `95 Hz – 15 kHz` | `8 W · 4 Ω` | `95 Hz` | Exterior | **Mono `-3 dB`** 360° omnidireccional |
| `hp-over-ear-closed-generic` | **Over-Ear Cerrados de Diadema (genéricos)** | `24 Hz – 20 kHz` | `50 mW · 32 Ω` | `23 Hz` | Sellado | Crossfeed `<700 Hz` anti-fatiga |
| `hp-on-ear-portable-generic` | **On-Ear Portátiles Plegables (genéricos)** | `32 Hz – 18.5 kHz` | `40 mW · 32 Ω` | `30 Hz` | Suelto | Crossfeed `<700 Hz` |
| `hp-iem-wired-generic` | **In-Ear Alámbricos IEM 3.5 mm (genéricos)** | `20 Hz – 20 kHz` | `20 mW · 16 Ω` | `19 Hz` | Sellado | Crossfeed + De-Ess `6.8 kHz` |
| `hp-chifi-hybrid-iem` | **IEM Chi-Fi Híbridos Multi-Driver DD+BA** | `18 Hz – 22 kHz` | `20 mW · 24 Ω` | `18 Hz` | Sellado | Crossfeed + De-Ess `7.5 kHz` |
| `hp-tws-silicone-tips` | **Auriculares TWS con Gomitas de Silicón** | `22 Hz – 20 kHz` | `15 mW · 16 Ω` | `21 Hz` | Sellado | Crossfeed + De-Ess `6.6 kHz` |
| `hp-tws-semi-in-ear` | **Auriculares TWS Semi-In-Ear Tipo Bastón** | `45 Hz – 18.5 kHz` | `15 mW · 32 Ω` | `43 Hz` | Suelto | Crossfeed + De-Ess `6.5 kHz` |
| `hp-gaming-headset-generic` | **Diadema Gamer USB / 3.5 mm (genérica)** | `28 Hz – 20 kHz` | `50 mW · 32 Ω` | `27 Hz` | Sellado | Crossfeed `<700 Hz` + Posicionamiento |
| `hp-open-ear-bone-conduction` | **Audífonos Open-Ear / Conducción Ósea** | `110 Hz – 16 kHz` | `30 mW · 8 Ω` | `105 Hz` | Tela/Abierto | De-Ess `6.4 kHz` (Crossfeed Off) |
| `hp-retro-mini-headband` | **Mini-Diadema Retro con Almohadillas de Espuma** | `50 Hz – 18 kHz` | `30 mW · 32 Ω` | `48 Hz` | Tela/Abierto | Crossfeed `<700 Hz` |
| `hp-usbc-dac-flat-earbud` | **Audífonos USB-C con DAC Integrado / Planos** | `35 Hz – 20 kHz` | `25 mW · 32 Ω` | `33 Hz` | Sellado | Crossfeed + De-Ess `7.0 kHz` |

### Controles Exclusivos para Audífonos:
* **Compensación de Sello / Almohadilla (*Fit & Seal*):** Modos **Sellado óptimo** (`0 dB`), **Ajuste Suelto / Lentes** (`+2.5 dB <115 Hz`), **Tela / Abierto** (`+1.5 dB <105 Hz`, `-1.0 dB @ 6 kHz`) y **Transporte / Ruido Urbano** (refuerzo de graves en tránsito).
* **Crossfeed Psicoacústico (`< 700 Hz`):** Mezcla cruzada natural L↔R (`LPF 700 Hz`, `28 %`) que elimina la fatiga auditiva en grabaciones antiguas o paneadas en exceso.
* **Guardia Anti-Sibilancia (*De-Esser* `4.5–10 kHz`, `Q=2.6`):** Atenuación ajustable (`-3.5 dB` por defecto) para neutralizar los picos metálicos de drivers económicos.
* **6 Presets Dedicados para Audífonos:** *Harman Suave*, *Anti-Fatiga*, *Sub-Grave Limpio*, *Voces / Podcast*, *Gaming / Pasos* y *Cine Espacial*.

---

## 4. Todas las Funciones por Plataforma

### 🖥️ Windows 11 (`desktop-windows/`)
* **Motor WASAPI Endurecido (*Zero-Allocation*):** Concurrencia segura mediante `PORTAUDIO_LOCK`, negociación automática de frecuencias (`48000 Hz` / `44100 Hz` cuando el hardware reporta `192000 Hz`), y fallback `float32 -> int16`.
* **Salida Dual Sincronizada (*Dual Sync*):** Reproduce en **2 bocinas físicas simultáneamente sin eco ni desfase** (`dual_sync.py`): retardo de precisión `0.0–400.0 ms`, compensación de latencia hardware, *Clock Drift Lock* (`±0.15 %`), Pulso de Sincronía, Trim de volumen independiente, EQ independiente por bocina y modo Par Estéreo L/R.
* **Aislamiento Inteligente de Navegadores:** Inspecciona sesiones de reproducción con `pycaw` (**Opera GX**, Chrome, Edge, Firefox, Brave), evitando conflictos de enrutamiento y prohibiendo el silenciado destructivo (`SetMute(1)` sobre la captura loopback).
* **Analizador RTA FFT y Detector de Resonancias:** Espectro en tiempo real con *Peak Hold* y `0 %` de consumo de CPU al minimizar a la bandeja del sistema (`pystray`). Generador de tono senoidal continuo (`40–4000 Hz`) con botón instantáneo *"Marcar Resonancia (-4 dB, Q=6)"* y prueba de ruido rosa filtrada.
* **Comodidades de Interfaz:** Selector de perfiles por dispositivo WASAPI (`device_profiles.json`), asistente de calibración en 3 pasos, Mini-Consola flotante (*Always-on-Top*, `Ctrl+Shift+M`), Historial Deshacer/Rehacer (`Ctrl+Z` / `Ctrl+Y`), imán en `0.0 dB`, tooltips modernos y *Sleep Timer* (`15 / 30 / 60 min` con *fade-out* suave de 5 s).

### 🌐 App Web PWA (`web-pwa/`)
* **Ejecución Local Inmediata:** Funciona en cualquier navegador moderno e incluye instalación offline completa (*Service Worker* Network-First, caché `openspeaker-eq-v2.1.2`).
* **Reproductor Local Hi-Fi:** Soporte para arrastrar y soltar archivos (`MP3`, `WAV`, `FLAC`, `OGG`, `M4A`, `AAC`, `OPUS`) con lista de reproducción *gapless* y controles de la `Media Session API`.
* **Exportadores Universales y Código QR:** Exporta perfiles a **Equalizer APO (`.txt`)**, **EasyEffects (`.json`)** y **Wavelet/AutoEQ (`.txt`)**, comparte enlaces `#profile=...` y genera un **Código QR 100 % local en Canvas** para transferir ajustes al instante a PC o móvil.
* **Pruebas Acústicas Avanzadas:** Ruido rosa, blanco, marrón, barrido logarítmico completo (`20 Hz–20 kHz`), prueba de fase estéreo y Solo/Mute por banda.

### 🧩 Extensión Multi-Navegador (`browser-extension/`, Chromium + Firefox)
* **Manifest V3 Optimizado:** Validación estricta con **0 errores y 0 avisos** en AMO (*Add-ons Mozilla*). Construcción de nodos DOM seguros sin `innerHTML` (`replaceChildren`, `createElementNS`).
* **Ecualización por Pestaña:** Activación independiente en `youtube.com`, `open.spotify.com`, `twitch.tv`, `netflix.com` y `soundcloud.com` mediante `tabCapture` (*offscreen*) en Chromium y `audioHook.js` en Firefox.
* **Controles Rápidos en Popup:** Selector de 6 categorías de audífonos y bocinas, control deslizante de volumen de pestaña hasta `150%`, limitador `-1.0 dBFS` y conmutador mono.

### 🤖 App Nativa Android (`android-app/`)
* **Arquitectura Dual-Stage Material 3 OLED:** Implementación nativa en Kotlin con `DynamicsProcessing` (`PreEQ` de 12 bandas desde `18 Hz` + `MBC` de 3 bandas + `PostEQ` de 10 bandas + Limitador `-1.5` / `-2.5 dBFS`).
* **Optimización Móvil:** Auto-cambio de perfil por dispositivo Bluetooth A2DP / USB-C / Aux conectado, *Dynamic Safe Bass* (atenuación automática de graves por encima del `80 %` de volumen del sistema para proteger transductores portátiles), notificaciones multimedia y widgets de escritorio `1×1` y `4×1`.

### 🍎 App Nativa iOS / iPadOS + Extensión de Safari (`ios-app/`)
* **Stack Nativo Swift 5.9 + SwiftUI:** Motor DSP ejecutado con `AVAudioEngine`, `AVAudioUnitEQ` y `Accelerate.vDSP` (analizador RTA con pausa automática en segundo plano para ahorrar batería).
* **Dos Vías Reales en iOS:**
  1. **Reproductor Local Hi-Fi:** Importación segura desde la app *Archivos* (`.mp3`, `.wav`, `.m4a`, `.flac`, `.aac`) con reproducción en segundo plano y controles en la pantalla de bloqueo (`MPNowPlayingInfoCenter` / `MPRemoteCommandCenter`).
  2. **Extensión de Safari (`SafariWebExtension`):** Ecualiza en vivo YouTube, SoundCloud y cualquier sitio web con audio en Safari para iOS y iPadOS usando `EqCalc`.

---

## 5. Guía Práctica: Salida Dual Sincronizada (2 Bocinas sin Eco ni Desfase en Windows)

Para conectar dos bocinas distintas (por ejemplo, una conectada por cable auxiliar y otra por Bluetooth) y lograr un sonido sincronizado perfecto:
1. Abre **OpenSpeaker EQ** en Windows.
2. Selecciona tu **Salida Principal (Bocina A)** en el selector superior.
3. Activa la casilla de **Salida Dual Sincronizada (Bocina B)** y elige el segundo dispositivo físico en el desplegable.
4. Pulsa el botón **"Emitir Pulso de Sincronía"**: escucharás un chasquido corto en ambas bocinas.
5. Ajusta el deslizador de retardo en milisegundos (`0.0–400.0 ms`) hasta que el eco desaparezca por completo y percibas un único chasquido unificado.
6. Habilita el **Clock Drift Lock** para corregir automáticamente pequeñas desviaciones de reloj entre tarjetas de sonido, y elige entre **Dual Estéreo**, **Dual Mono** o **Par Estéreo L/R**.

---

## 6. Guía Práctica: Enrutar Opera GX / Chrome / Edge / Firefox en Windows (y uso de VB-Cable)

* **Evitar el estado `EN ESPERA`:** OpenSpeaker EQ requiere que el dispositivo de origen (captura loopback) y la salida física no sean exactamente el mismo hardware simultáneamente para evitar bucles de realimentación.
* **Asignar Navegadores con el Mezclador de Windows:**
  1. Abre **Opera GX** (o tu navegador preferido) y reproduce música o un video.
  2. En Windows, ve a `Configuración > Sistema > Sonido > Mezclador de volumen`.
  3. Selecciona el dispositivo de entrada virtual o secundario como origen en OpenSpeaker EQ, o utiliza el botón **"Sincronizar Origen con Navegador"**.
* **Uso de VB-Cable (Opcional para 1 sola salida física):** Si tu ordenador solo cuenta con una tarjeta Realtek integrada y ningún otro dispositivo físico, instala **VB-Audio Virtual Cable** (gratuito). Configura *CABLE Input* como la salida predeterminada de tus navegadores y selecciona *CABLE Output [Loopback]* como origen en OpenSpeaker EQ.

---

## 7. Tabla Completa de Atajos de Teclado (Windows 11)

| Atajos / Gesto | Acción Ejecutada |
| :--- | :--- |
| `Ctrl + B` | Alterna entre **Bypass (A/B)** y **EQ Activo**. |
| `Ctrl + M` | Activa / Desactiva el **Downmix Mono `-3 dB`**. |
| `Ctrl + Shift + M` | Abre o cierra la **Mini-Consola Flotante** (*Always-on-Top*). |
| `Ctrl + 1` a `6` | Carga rápida de los 6 presets principales. |
| `Ctrl + Z` / `Ctrl + Y` | Historial de **Deshacer / Rehacer** cambios de ecualización. |
| `F11` | Alterna el modo de **Pantalla Completa**. |
| **Doble clic en slider** | Restablece instantáneamente la banda o parámetro a `0.0 dB` (o valor neutro). |
| **Rueda del ratón en slider** | Ajusta con precisión de `±0.5 dB` o `±1.0 %` sobre cualquier control deslizante. |

---

## 8. Instalación y Compilación por Plataforma

### 🪟 Windows 11 (`desktop-windows/`)
* **Instalador Autónomo:** Descarga **`OpenSpeaker-EQ-Setup.exe`** desde [GitHub Releases](https://github.com/devfoundry-io/open-speaker-eq/releases/latest) o los artefactos de [Build Windows Installer](https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-windows-installer.yml).
* **Desarrollo Local:**
  ```powershell
  cd desktop-windows
  pip install -r requirements.txt
  python src/main.py --check-audio-deps
  ```

### 🌐 Web PWA (`web-pwa/`)
* Abre **[https://devfoundry-io.github.io/open-speaker-eq/](https://devfoundry-io.github.io/open-speaker-eq/)** o levanta un servidor local estático:
  ```bash
  npx http-server web-pwa -p 3000
  ```

### 🧩 Extensión de Navegador (`browser-extension/`)
* **Chromium (Chrome, Edge, Brave, Opera GX):** Abre `chrome://extensions`, activa el *Modo de desarrollador*, pulsa *Cargar descomprimida* y selecciona la carpeta `browser-extension/`.
* **Firefox:** Abre `about:debugging#/runtime`, pulsa *Cargar complemento temporal* y selecciona el archivo `manifest.json`.

### 🤖 Android (`android-app/`)
* Abre la carpeta `android-app/` en **Android Studio Arctic Fox o superior**, sincroniza Gradle y compila o instala el APK generado por [Build Android APK](https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-android-apk.yml).

### 🍎 iOS / iPadOS (`ios-app/`)
1. Descarga **`OpenSpeaker-EQ-iOS-unsigned.ipa`** desde [Build iOS App](https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-ios.yml) e instálala con **AltStore, SideStore o Sideloadly**.
2. **Desarrollo con XcodeGen:**
   ```bash
   cd ios-app
   xcodegen generate
   # Abre OpenSpeakerEQ.xcodeproj en Xcode y despliega en tu dispositivo con un Apple ID gratuito.
   ```
3. Activa la extensión en **Ajustes de iOS > Safari > Extensiones > OpenSpeaker EQ**.

---

## 9. Estructura del Repositorio (`tree`)

```text
open-speaker-eq/
├── README.md / README.es.md
├── LICENSE / CONTRIBUTING.md / SECURITY.md / CODE_OF_CONDUCT.md
├── docs/
│   └── LAUNCH_KIT.md                          # Kit de lanzamiento v2.1.0, directorios y manifiesto winget
├── data/
│   ├── speakers.json / presets.json / schema.json / schema.sql
├── presets/
│   └── kbroad-kts-2466.json                   # Bundle técnico completo para Kbroad KTS-2466 (3 submodos)
├── scripts/
│   ├── validate_speakers.py                   # Valida esquema v2.1, reglas DSP (W y mW/Ω), marcas y copias sincronizadas
│   └── generate_icons.py                      # Genera PNG, ICO y mipmap-* desde assets/logo-master.png
├── web-pwa/                                   # PWA HTML5/CSS3/JS v2.1 + llms.txt + robots.txt + sitemap.xml + sw.js (v12)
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
├── tests/                                     # Pruebas automatizadas Python (unittest)
└── .github/workflows/                         # validate-data, deploy-pages, build-windows-installer, build-browser-extensions, build-android-apk, build-ios, release-artifacts
```

---

## 10. Pruebas Automáticas y CI/CD (GitHub Actions)

* **Validación de Datos y Perfiles Acústicos:**
  ```bash
  python3 scripts/validate_speakers.py
  ```
* **Suite de Pruebas Unitarias Python (Core DSP, WASAPI, Navegadores, Dual Sync):**
  ```bash
  python3 -m unittest discover -s tests -p "test_*.py" -v
  ```
* **Pruebas JS / Node.js (Paridad Python↔JS 19 perfiles, Extensión `EqCalc`, AutoEQ):**
  ```bash
  node --check browser-extension/shared/eqCalculator.js
  ```
* **Workflows Activos en GitHub Actions:**
  * `validate-data.yml`: Audita esquemas y paridad de perfiles.
  * `deploy-pages.yml`: Publica automáticamente la Web PWA junto con `llms.txt`, `robots.txt` y `sitemap.xml`.
  * `build-windows-installer.yml`: Compila el binario autónomo `.exe` y el instalador Inno Setup.
  * `build-browser-extensions.yml`: Valida MV3, ejecuta verificación anti-`innerHTML` y genera `.zip` para Chromium y Firefox.
  * `build-android-apk.yml`: Compila el APK oficial con Gradle.
  * `build-ios.yml`: Genera el proyecto con XcodeGen, ejecuta pruebas unitarias en Simulador iOS y compila el IPA sin firmar para iPhone/iPad.
  * `release-artifacts.yml`: Al crear un tag `v*`, recopila y adjunta todos los instaladores y paquetes al Release de GitHub.

---

## 11. Licencias y Contribuciones

* **Licencia Dual:**
  * **Código Fuente:** Bajo la licencia permisiva **MIT** ([`LICENSE`](LICENSE)).
  * **Catálogo Acústico (`data/speakers.json`):** Bajo la licencia **CC BY 4.0**.
* **Normas de Contribución:** Al añadir nuevos perfiles de bocinas o audífonos, asegúrate de mantener **cero marcas comerciales en modelos genéricos**, usar exclusivamente potencia **RMS** (`W` o `mW`/`Ω`), cumplir con el esquema JSON v2.1 y superar el validador `python3 scripts/validate_speakers.py`.
* **Aviso Legal:** OpenSpeaker EQ es un proyecto independiente de código abierto sin afiliación ni patrocinio de fabricantes de hardware o plataformas. Las referencias a marcas o denominaciones comerciales cumplen un propósito estrictamente técnico de compatibilidad acústica.
