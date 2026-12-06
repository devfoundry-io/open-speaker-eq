# OpenSpeaker EQ

![Licencia Código: MIT](https://img.shields.io/badge/C%C3%B3digo-MIT-blue.svg)
![Licencia Datos: CC BY 4.0](https://img.shields.io/badge/Datos-CC%20BY%204.0-green.svg)
![Plataformas: PC & Navegadores Web](https://img.shields.io/badge/Plataformas-Windows%20%7C%20Linux%20%7C%20macOS%20%7C%20Navegadores-38BDF8.svg)
![Presupuesto: 100% Gratuito](https://img.shields.io/badge/Costo-100%25%20Gratuito-22C55E.svg)

**Optimizador acústico y sistema de protección DSP de código abierto para computadora (PC) y navegadores web, diseñado para bocinas Bluetooth genéricas, torres de sonido y equipos portátiles económicos.**

---

## ¿Qué problema resuelve?

En tiendas locales y ventas en línea abundan las bocinas económicas (torres con luces LED, cabinas tipo *trolley* y bocinas portátiles compactas) que suelen:
1. Tener respuestas de frecuencia desequilibradas (sonido "encajonado" en medios-graves o agudos chillones).
2. Distorsionar o vibrar excesivamente cuando reciben subgraves que sus parlantes pequeños no pueden reproducir.
3. Publicitar potencias irreales de marketing (como *"5000W PMPO"*) sin fichas técnicas confiables.

**OpenSpeaker EQ** procesa el audio **en tu PC o navegador antes de enviarlo por Bluetooth, USB o cable AUX**, aplicando ecualización calculada, filtros de seguridad y control dinámico para lograr un sonido más limpio, claro y seguro.

---

## Arquitectura en PC y Navegadores (2 Pilares)

### 1. Extensión Universal Multi-Navegador (`browser-extension/`)
Ecualiza cualquier pestaña del navegador (**YouTube, Spotify Web, Twitch, Netflix, clases en línea**, etc.) usando Manifest V3 y un motor dual automático:
* **Motor A — Chromium (`tabCapture` + `offscreen`):** Compatible con **Chrome, Microsoft Edge, Brave, Opera y Vivaldi**. Captura y procesa el audio completo de cada pestaña de forma independiente incluso tras cerrar el popup.
* **Motor B — Universal WebExtension (`audioHook.js`):** Compatible con **Firefox, LibreWolf, Floorp, Zen Browser** y base conversible para **Safari en macOS**. Detecta `<audio>` y `<video>` mediante `MutationObserver` y `WeakMap`, respetando estrictamente restricciones CORS sin silenciar nunca la reproducción.

### 2. Audio Global de Toda la PC (`web-pwa/` + `desktop/`)
Ecualiza juegos, Spotify de escritorio, Discord, VLC y todo el sistema operativo:
* **Windows en tiempo real (Equalizer APO):** Conecta directamente `openspeaker_eq.txt` mediante *File System Access API* desde Chrome/Edge/Brave/Opera (actualización automática cada 80 ms) e incluye el vinculador de 1 clic **`desktop/windows/vincular-openspeaker-apo.bat`**.
* **Linux (PipeWire / EasyEffects):** Exportador directo de presets JSON válidos (`equalizer#0`, HPF 24 dB/oct, compresor y limitador).
* **macOS / Linux (CamillaDSP):** Exportador directo en formato YAML listo para tu cadena de audio.

---

## Cadena de Protección DSP Segura

Todas las plataformas comparten exactamente el mismo orden y matemática DSP:

`Pre-Ganancia Anti-Clipping -> Filtro Paso Alto (HPF 24 dB/oct) -> EQ 10 Bandas -> Refuerzo de Bajos Seguro (dinámico sobre fMin) -> Claridad Vocal -> Volumen Inteligente -> Expansor Estéreo -> Limitador Anti-Distorsión`

* **Pre-Ganancia automática:** Calcula el margen negativo necesario para evitar saturación digital al subir bandas o activar efectos.
* **HPF de 24 dB/octava:** Corta subgraves inaudibles que sobrecargan el cono.
* **Refuerzo de Bajos Seguro (`0 % – 100 %`):** Realza dinámicamente sobre `1.35 × fMin` (entre `80 Hz` y `160 Hz`, hasta `+6.0 dB`) protegiendo `20–40 Hz`.
* **Claridad Vocal (`0 % – 100 %`):** Presencia en `1–3 kHz` (`+4.5 dB`) con limpieza en `250 Hz` (`-1.5 dB`).
* **Volumen Inteligente y Expansor Estéreo:** Nivelador suave hasta `+5.0 dB` y matriz *Mid-Side* (`50 % – 150 %`) con compensación RMS.
* **Potencia PMPO ignorada:** Todas las fórmulas operan exclusivamente sobre vatios **RMS** reales o estimados.

---

## Categorías base incluidas

| ID del Perfil | Categoría | Rango útil estimado | RMS estimado | HPF |
| :--- | :--- | :---: | :---: | :---: |
| `cat-compact-passive-radiator` | **Bocina portátil compacta con radiadores pasivos** *(ej. bocina tipo Charge 3 genérica)* | 100 Hz – 14 kHz | 6 W | 100 Hz |
| `cat-tower-subwoofer` | **Torre de sonido económica con subwoofer** *(ej. torres con luces LED y radio FM)* | 65 Hz – 16 kHz | 20 W | 62 Hz |
| `cat-party-trolley` | **Bocina portátil grande tipo trolley de fiesta** *(ej. cabinas con ruedas para karaoke)* | 55 Hz – 16.5 kHz | 35 W | 50 Hz |

> **Nota sobre réplicas:** Las imitaciones suelen copiar especificaciones ajenas (*65 Hz–20 kHz, 20 W RMS*). El perfil compacto aplica protección conservadora (`estimado`) para evitar distorsión.

---

## Estructura del repositorio

```text
open-speaker-eq/
├── LICENSE                         # Licencia MIT para el código fuente
├── README.md                       # Documentación principal enfocada en PC y navegadores
├── CONTRIBUTING.md                 # Guía para aportar mediciones de bocinas
├── data/
│   ├── speakers.json               # Catálogo de perfiles y niveles de confianza (CC BY 4.0)
│   └── schema.json                 # Validador de estructura y rangos físicos
├── web-pwa/                        # App Web ligera (HTML5/CSS3/JS puro) + puente PC
├── browser-extension/              # Extensión Manifest V3 multi-navegador (Chromium + Firefox/Safari)
│   ├── INSTALACION.md              # Guía rápida en 3 pasos por navegador
│   ├── manifests/                  # Manifiestos separados Chromium y Firefox/Gecko
│   ├── shared/                     # browserApi.js, eqCalculator.js y dspEngine.js
│   ├── content/audioHook.js        # Motor universal para Firefox, LibreWolf, Floorp, Zen y Safari
│   └── popup/                      # Interfaz oscura compacta (380 px, 3 pestañas)
├── desktop/
│   └── windows/vincular-openspeaker-apo.bat  # Script de 1 clic para Equalizer APO
└── .github/workflows/
    ├── build-browser-extensions.yml # Genera OpenSpeaker-EQ-Chromium.zip y OpenSpeaker-EQ-Firefox.zip
    └── deploy-pages.yml            # Publica web-pwa/ en GitHub Pages
```

---

## Instalación en PC

### 1. Extensión de Navegador (YouTube, Spotify Web, Twitch, Netflix)
1. Ve a la pestaña **[Actions](https://github.com/devfoundry-io/open-speaker-eq/actions/workflows/build-browser-extensions.yml)** del repositorio y abre la última ejecución exitosa.
2. Descarga **`OpenSpeaker-EQ-Chromium.zip`** (Chrome, Edge, Brave, Opera, Vivaldi) o **`OpenSpeaker-EQ-Firefox.zip`** (Firefox, LibreWolf, Floorp, Zen, base Safari).
3. Sigue los 3 pasos descritos en [`browser-extension/INSTALACION.md`](browser-extension/INSTALACION.md).

### 2. Audio Global de Windows (Juegos, Spotify Desktop, Discord, VLC)
1. Instala **[Equalizer APO](https://sourceforge.net/projects/equalizerapo/)** y selecciona tu bocina en su *Configurator*.
2. Descarga y ejecuta como administrador [`desktop/windows/vincular-openspeaker-apo.bat`](desktop/windows/vincular-openspeaker-apo.bat) (crea respaldo `config.txt.bak` y enlaza `openspeaker_eq.txt`).
3. Abre **OpenSpeaker EQ Web**, ve a la tarjeta **Ecualizar toda tu PC** y pulsa **"Vincular openspeaker_eq.txt en vivo (Windows)"**.

### 3. Linux (PipeWire / EasyEffects) y macOS (CamillaDSP)
* En la tarjeta **Ecualizar toda tu PC**, haz clic en **Linux (PipeWire): EasyEffects (.json)** o **macOS / Linux: CamillaDSP (.yml)** e importa el archivo descargado en tu procesador de audio del sistema.

---

## Aviso legal y Licencias

* **Marcas registradas:** Proyecto independiente sin afiliación ni respaldo de JBL, Harman International, Sony ni ningún fabricante. Toda referencia comparativa es descriptiva (*"bocina tipo..."*).
* **Licencia del código (`web-pwa/`, `browser-extension/`, `desktop/`):** **MIT** ([`LICENSE`](LICENSE)).
* **Licencia de datos (`data/speakers.json`):** **CC BY 4.0**.
