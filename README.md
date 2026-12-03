# 🔊 OpenSpeaker EQ

![Licencia Código: MIT](https://img.shields.io/badge/C%C3%B3digo-MIT-blue.svg)
![Licencia Datos: CC BY 4.0](https://img.shields.io/badge/Datos-CC%20BY%204.0-green.svg)
![Plataformas: Web PWA & Android](https://img.shields.io/badge/Plataformas-Web%20PWA%20%7C%20Android-orange.svg)
![Presupuesto: 100% Gratuito](https://img.shields.io/badge/Costo-100%25%20Gratuito-brightgreen.svg)

**Optimizador acústico y sistema de protección DSP de código abierto para bocinas Bluetooth genéricas, torres de sonido y equipos portátiles económicos.**

---

## 🎯 ¿Qué problema resuelve?

En tiendas locales, mercados y ventas en línea de Latinoamérica abundan las bocinas económicas (torres con luces LED, cabinas tipo *trolley* y bocinas portátiles compactas) que suelen:
1. Tener respuestas de frecuencia desequilibradas (sonido "encajonado" en medios-graves o agudos chillones).
2. Distorsionar o vibrar excesivamente cuando reciben subgraves que sus parlantes pequeños no pueden reproducir.
3. Publicitar potencias irreales de marketing (como *"5000W PMPO"*) sin fichas técnicas confiables.

**OpenSpeaker EQ** procesa el audio **en tu teléfono o navegador antes de enviarlo por Bluetooth o cable AUX**, aplicando ecualización calculada y filtros de seguridad para lograr un sonido más limpio, claro y seguro sin gastar dinero en equipos nuevos.

---

## ✨ Características principales

* **Perfiles por categoría física:** Configuraciones conservadoras listas para usar según el tamaño y tipo de caja acústica, además de **ingreso manual** de especificaciones.
* **Cadena DSP de protección y ajuste:**
  * **Pre-Ganancia segura automática:** Evita la saturación digital (*clipping*) al subir bandas del ecualizador.
  * **Filtro Paso Alto (HPF) de 24 dB/octava:** Corta subgraves inaudibles que sobrecargan el cono y gastan batería.
  * **Ecualizador paramétrico de 10 bandas ISO** (`31 Hz` a `16 kHz`, `Q = 1.414`).
  * **Limitador anti-distorsión:** Controla picos repentinos según la potencia RMS estimada.
  * **Controles rápidos:** Graves extra, agudos extra y ancho estéreo (*Mid-Side*).
* **Comparación A/B instantánea:** Botón superior (`EQ: ACTIVADO / APAGADO`) sin cortes ni pausas para escuchar la diferencia real.
* **Presets por uso:** *Corrección Base*, *Música Balanceada*, *Voz / Podcast*, *Cine / Diálogos* y *Graves Reforzados Seguros*, más guardado de perfiles propios.
* **Herramientas acústicas integradas (PWA):** Reproductor local (**MP3, WAV, FLAC**), generador de **Ruido Rosa**, **Barrido de tonos (40 Hz–16 kHz)** y **calibración orientativa con el micrófono** del dispositivo.

---

## 🔍 Transparencia técnica y limitaciones (léelo primero)

Este proyecto se rige por la **honestidad de ingeniería**. No prometemos milagros físicos ni inventamos datos:

1. **El procesamiento ocurre en el teléfono/navegador, no dentro de la bocina:** Las bocinas Bluetooth genéricas utilizan chips de bajo costo cerrados que no permiten reprogramar su DSP interno. Esta app optimiza la señal antes de transmitirla.
2. **Alcance en Web (PWA) vs. Android:**
   * **En la Web (PWA):** Por seguridad de los navegadores, el ecualizador procesa únicamente el audio reproducido **dentro de la propia aplicación** (tus archivos MP3, WAV, FLAC o señales de prueba). No puede ecualizar Spotify o YouTube en otras pestañas/apps.
   * **En Android (Kotlin):** Utiliza la API nativa `DynamicsProcessing` (Android 9 hasta Android 16+) para acoplarse a sesiones de audio compatibles. *Nota para usuarios de Xiaomi / Redmi / HyperOS:* desactiva temporalmente **"Xiaomi Sound / Dolby Atmos"** en los ajustes de sonido del teléfono para evitar que choquen con el ecualizador de la app.
3. **Potencia PMPO ignorada:** Cualquier etiqueta de *"3000W PMPO"* o *"5000W PMPO"* se guarda solo como referencia visual de caja, pero el algoritmo la ignora por completo y trabaja exclusivamente con potencia **RMS** estimada o medida.
4. **Calibración con micrófono orientativa:** Los micrófonos de celular están diseñados para voz humana (pierden sensibilidad debajo de 125 Hz) y las paredes del cuarto generan ecos. Por ello, la calibración automática ignora frecuencias bajo 125 Hz y limita las correcciones a `±4.5 dB` para evitar errores.
5. **Niveles de confianza explícitos:** Ninguna bocina genérica sin hoja de datos verificada se marca como "oficial". Cada perfil muestra siempre su nivel de confianza (`estimado`, `medido_comunidad`, `medido_verificado` u `oficial`).

---

## 📦 Categorías base incluidas

Debido a que muchas marcas de importación directa (como *Kimiso*, *GTS*, *Hopestar*, *Single Electronics* o clones genéricos) comparten chasis y no publican mediciones verificables, la base de datos parte de **3 perfiles físicos conservadores**:

| ID del Perfil | Categoría | Rango útil estimado | RMS estimado | HPF |
| :--- | :--- | :---: | :---: | :---: |
| `cat-compact-passive-radiator` | **Bocina portátil compacta con radiadores pasivos** *(ej. bocina tipo Charge 3 genérica)* | 100 Hz – 14 kHz | 6 W | 100 Hz |
| `cat-tower-subwoofer` | **Torre de sonido económica con subwoofer** *(ej. torres con luces LED y radio FM)* | 65 Hz – 16 kHz | 20 W | 62 Hz |
| `cat-party-trolley` | **Bocina portátil grande tipo trolley de fiesta** *(ej. cabinas con ruedas para karaoke)* | 55 Hz – 16.5 kHz | 35 W | 50 Hz |

> **Nota sobre réplicas:** Las imitaciones de bocinas de marca suelen copiar en sus cajas los datos del producto original (ej. *65 Hz–20 kHz, 2x50 mm, 20 W RMS*), pero internamente utilizan parlantes más pequeños y menor potencia real. El perfil compacto aplica protección conservadora para evitar distorsión.

---

## 📁 Estructura del repositorio

```text
open-speaker-eq/
├── LICENSE                      # Licencia MIT para el código fuente
├── README.md                    # Documentación principal
├── CONTRIBUTING.md              # Guía para aportar mediciones de bocinas
├── data/                        # Base de datos comunitaria (Licencia CC BY 4.0)
│   ├── speakers.json            # Catálogo de perfiles y niveles de confianza
│   ├── schema.json              # Validador de estructura y rangos físicos
│   └── schema.sql               # Esquema SQLite para Android
├── web-pwa/                     # Aplicación Web Progresiva (HTML/CSS/JS puro, sin dependencias)
│   ├── index.html
│   ├── manifest.json
│   ├── sw.js                    # Soporte 100% sin conexión (Offline)
│   ├── css/styles.css
│   └── js/                      # Motor Web Audio API, calculadora EQ y calibrador de mic
├── android-app/                 # Aplicación nativa en Kotlin (DynamicsProcessing)
└── .github/workflows/           # Automatización gratuita (Pages, validación JSON y compilación APK)
```

---

## 🚀 Cómo usar e instalar (Guía para principiantes)

### Opción 1: Usar la App Web (PWA) en teléfono o PC
1. **En línea (GitHub Pages):** Abre `https://devfoundry-io.github.io/open-speaker-eq/` desde Chrome o Edge.
   * *Para instalarla en Android:* Toca el menú de los tres puntos (`⋮`) en Chrome y selecciona **"Agregar a la pantalla principal"**. Funcionará incluso sin internet.
2. **En tu PC sin internet:** Descarga este repositorio, entra a la carpeta `web-pwa/` y haz doble clic sobre `index.html`. No requiere instalar Node.js ni servidores.

### Opción 2: Descargar el APK para Android (sin compilar en tu PC)
Este repositorio usa **GitHub Actions** para compilar automáticamente el instalador de Android en la nube (ideal si tienes una computadora con poca memoria RAM):
1. Ve a la pestaña **[Actions](https://github.com/devfoundry-io/open-speaker-eq/actions)** en la parte superior de este repositorio en GitHub.
2. Selecciona la ejecución más reciente del flujo **Build Android APK** con marca verde (`✓`).
3. Baja hasta la sección **Artifacts** y descarga **`OpenSpeakerEQ-debug-apk`**.
4. Descomprime el archivo `.zip`, pasa el `.apk` a tu teléfono Android (Android 9 a Android 16+) e instálalo habilitando *"Instalar apps desconocidas"*.

---

## 🤝 Cómo contribuir con tu bocina

¡Puedes ayudar a ampliar el catálogo comunitario sin saber programar!
1. Abre la app web **OpenSpeaker EQ**, selecciona la categoría más parecida a tu bocina y ejecuta la **Calibración con micrófono** (o ajústala a oído).
2. Pulsa el botón **"Exportar JSON para GitHub"**.
3. Ve a la pestaña **[Issues](https://github.com/devfoundry-io/open-speaker-eq/issues)** de este repositorio, pulsa **New Issue**, elige la plantilla **"Agregar bocina"** y pega el contenido del archivo JSON junto con una foto frontal y otra de la etiqueta trasera de voltaje/conexiones.

Lee [`CONTRIBUTING.md`](CONTRIBUTING.md) para más detalles.

---

## ☕ Apoya el proyecto

**OpenSpeaker EQ** y su base de datos son y seguirán siendo **100 % gratuitos, libres de anuncios y de código abierto**.

Si esta herramienta mejoró el sonido de tu bocina o evitó que compraras otra, puedes apoyar el desarrollo (para conseguir más bocinas locales y un micrófono calibrado de medición) en Patreon:

👉 **[Apoyar OpenSpeaker EQ en Patreon (@devfoundry_io)](https://www.patreon.com/devfoundry_io)**

---

## ⚖️ Aviso legal y Licencias

* **Marcas registradas:** Este proyecto es independiente y **no está afiliado, patrocinado ni respaldado por JBL, Harman International, Sony ni ningún fabricante mencionado**. Los nombres de marcas de terceros se citan únicamente con fines descriptivos de compatibilidad bajo identificación genérica (*"bocina tipo..."*).
* **Licencia del código (`web-pwa/`, `android-app/`):** Distribuido bajo la **Licencia MIT**. Consulta el archivo [`LICENSE`](LICENSE).
* **Licencia de los datos (`data/speakers.json`):** Distribuido bajo **Creative Commons Atribución 4.0 Internacional (CC BY 4.0)**.
