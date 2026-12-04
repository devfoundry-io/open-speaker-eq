# OpenSpeaker EQ

![Licencia Código: MIT](https://img.shields.io/badge/C%C3%B3digo-MIT-blue.svg)
![Licencia Datos: CC BY 4.0](https://img.shields.io/badge/Datos-CC%20BY%204.0-green.svg)
![Plataformas: Web PWA & Android](https://img.shields.io/badge/Plataformas-Web%20PWA%20%7C%20Android-38BDF8.svg)
![Presupuesto: 100% Gratuito](https://img.shields.io/badge/Costo-100%25%20Gratuito-22C55E.svg)

**Optimizador acústico y sistema de protección DSP de código abierto para bocinas Bluetooth genéricas, torres de sonido y equipos portátiles económicos.**

---

## ¿Qué problema resuelve?

En tiendas locales, mercados y ventas en línea abundan las bocinas económicas (torres con luces LED, cabinas tipo *trolley* y bocinas portátiles compactas) que suelen:
1. Tener respuestas de frecuencia desequilibradas (sonido "encajonado" en medios-graves o agudos chillones).
2. Distorsionar o vibrar excesivamente cuando reciben subgraves que sus parlantes pequeños no pueden reproducir.
3. Publicitar potencias irreales de marketing (como *"5000W PMPO"*) sin fichas técnicas confiables.

**OpenSpeaker EQ** procesa el audio **en tu teléfono o navegador antes de enviarlo por Bluetooth o cable AUX**, aplicando ecualización calculada, filtros de seguridad y control dinámico para lograr un sonido más limpio, claro y seguro sin gastar dinero en equipos nuevos.

---

## Características principales

* **Perfiles por categoría física:** Configuraciones conservadoras listas para usar según el tamaño y tipo de caja acústica, además de **ingreso manual** de especificaciones.
* **Cadena DSP segura (`Pre-Ganancia -> HPF 24 dB/oct -> EQ 10 Bandas -> Efectos -> Limitador`):**
  * **Pre-Ganancia anti-clipping automática:** Recalcula dinámicamente la atenuación previa para evitar saturación digital al subir bandas o activar efectos.
  * **Filtro Pasa-Altos (HPF) de 24 dB/octava:** Corta subgraves inaudibles que sobrecargan el cono y gastan batería.
  * **Ecualizador de 10 bandas ISO** (`31 Hz` a `16 kHz`, `Q = 1.414`) con gráfica de respuesta en tiempo real.
  * **Refuerzo de Bajos Seguro (`0 % – 100 %`):** Realza dinámicamente justo por encima del corte HPF (`1.35 × fMin`, entre `80 Hz` y `160 Hz`, hasta `+6.0 dB`) sin inflar frecuencias destructivas de `20–40 Hz`.
  * **Claridad Vocal / Diálogos (`0 % – 100 %`):** Presencia controlada en `1–3 kHz` (`0` a `+4.5 dB`) con ligera limpieza en `250 Hz` (`-1.5 dB`).
  * **Volumen Inteligente / Nivelador (`0 % – 100 %`):** Compresión suave previa al limitador con ganancia controlada (`+5 dB` en Web, tope estricto `+6 dB` en Android).
  * **Expansor Estéreo (`50 % – 150 %`):** Matriz *Mid-Side* con compensación de volumen en Web y `Virtualizer` seguro en Android.
  * **Limitador anti-distorsión:** Controla picos repentinos según la potencia RMS estimada.
* **Comparación A/B instantánea:** Barra superior fija siempre visible con indicador de estado y botón `EQ: ON / BYPASS`.
* **Interfaz de 4 pestañas:** *Inicio*, *Ecualizador*, *Efectos y Protección* y *Calibrar y Ajustes*.
* **Motor global en Android (Android 9 a 16):** Servicio en primer plano (`AudioGlobalService`) con acciones rápidas en notificación, detección automática por sesión de reproductores externos (`Spotify`, `YouTube`, `VLC`, etc.), modo global experimental opcional y auto-perfil opcional por bocina Bluetooth.

---

## Transparencia técnica y limitaciones

Este proyecto se rige por la **honestidad de ingeniería**. No prometemos milagros físicos ni inventamos datos:

1. **El procesamiento ocurre en el dispositivo emisor, no dentro de la bocina:** Las bocinas Bluetooth genéricas utilizan chips de bajo costo cerrados que no permiten reprogramar su DSP interno. Esta app optimiza la señal antes de transmitirla.
2. **Alcance en Web (PWA) vs. Android:**
   * **En la Web (PWA):** Por seguridad de los navegadores, el ecualizador procesa únicamente audio local reproducido dentro de la página (**MP3, WAV, FLAC**, Ruido Rosa y Barrido de tonos). Para ecualizar otras apps del teléfono está disponible el **APK nativo de Android**.
   * **En Android (Kotlin):** Utiliza la API nativa `DynamicsProcessing` (Android 9 hasta Android 16) mediante detección inteligente de sesiones de audio y un modo global experimental opcional (`sessionId = 0`, con respaldo automático si el sistema no lo permite). Si tu teléfono tiene otro ecualizador del sistema activo, desactívalo en Ajustes de sonido para evitar doble procesamiento.
3. **Potencia PMPO ignorada:** Cualquier etiqueta comercial PMPO se conserva solo como referencia visual de caja, pero el algoritmo la ignora por completo y trabaja exclusivamente con potencia **RMS** real o estimada.
4. **Calibración con micrófono orientativa:** Los micrófonos integrados atenúan graves profundos y la habitación altera la respuesta; por ello, la calibración automática ignora frecuencias bajo `125 Hz` y limita las correcciones al 50 % con tope de `±4.5 dB`.
5. **Niveles de confianza explícitos:** Cada perfil muestra siempre su nivel de confianza (`estimado`, `medido_comunidad`, `medido_verificado` u `oficial`).

---

## Categorías base incluidas

| ID del Perfil | Categoría | Rango útil estimado | RMS estimado | HPF |
| :--- | :--- | :---: | :---: | :---: |
| `cat-compact-passive-radiator` | **Bocina portátil compacta con radiadores pasivos** *(ej. bocina tipo Charge 3 genérica)* | 100 Hz – 14 kHz | 6 W | 100 Hz |
| `cat-tower-subwoofer` | **Torre de sonido económica con subwoofer** *(ej. torres con luces LED y radio FM)* | 65 Hz – 16 kHz | 20 W | 62 Hz |
| `cat-party-trolley` | **Bocina portátil grande tipo trolley de fiesta** *(ej. cabinas con ruedas para karaoke)* | 55 Hz – 16.5 kHz | 35 W | 50 Hz |

> **Nota sobre réplicas:** Las imitaciones de bocinas de marca suelen copiar en sus cajas especificaciones ajenas (*65 Hz–20 kHz, 20 W RMS*), pero internamente utilizan parlantes más pequeños y menor potencia real. El perfil compacto aplica protección conservadora para evitar distorsión.

---

## Estructura del repositorio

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
│   ├── sw.js                    # Soporte sin conexión (Offline)
│   ├── css/styles.css
│   └── js/                      # Motor Web Audio API, calculadora EQ y calibrador de mic
├── android-app/                 # Aplicación nativa en Kotlin (DynamicsProcessing + Material 3)
└── .github/workflows/           # Automatización gratuita (Pages, validación JSON y compilación APK)
```

---

## Cómo usar e instalar

### Opción 1: Usar la App Web (PWA) en teléfono o PC
1. **En línea (GitHub Pages):** Abre `https://devfoundry-io.github.io/open-speaker-eq/` desde Chrome o Edge.
   * *Para instalarla en Android:* Toca el menú (`⋮`) y selecciona **"Agregar a la pantalla principal"**. Funcionará sin conexión.
2. **En tu PC sin internet:** Descarga este repositorio, entra a la carpeta `web-pwa/` y abre `index.html`. No requiere instalar Node.js ni servidores.

### Opción 2: Descargar el APK para Android (compilado en GitHub Actions)
1. Ve a la pestaña **[Actions](https://github.com/devfoundry-io/open-speaker-eq/actions)** en GitHub.
2. Abre la ejecución más reciente con marca verde (`✓`) de **Compilar APK Android (Debug)**.
3. Baja a **Artifacts** y descarga **`open-speaker-eq-debug-apk`**.
4. Descomprime el `.zip`, transfiere el archivo `.apk` a tu teléfono (Android 9 a Android 16) e instálalo habilitando *"Instalar apps desconocidas"*.

---

## Cómo contribuir con tu bocina

1. Abre la PWA **Open Speaker EQ**, selecciona la categoría más parecida a tu bocina o ingresa los datos manualmente.
2. Ve a la pestaña **Ecualizador** y pulsa **"Exportar JSON"**.
3. Abre un nuevo **[Issue](https://github.com/devfoundry-io/open-speaker-eq/issues)** con la plantilla **"Agregar bocina"** y pega el JSON junto con 2 fotos reales de tu equipo.

Consulta [`CONTRIBUTING.md`](CONTRIBUTING.md) para más detalles.

---

## Apoya el proyecto

**OpenSpeaker EQ** y su base de datos son y seguirán siendo **100 % gratuitos, libres de anuncios y de código abierto**.

Si esta herramienta mejoró el sonido de tu equipo, puedes apoyar el desarrollo en Patreon:

**[Apoyar OpenSpeaker EQ en Patreon (@devfoundry_io)](https://www.patreon.com/devfoundry_io)**

---

## Aviso legal y Licencias

* **Marcas registradas:** Este proyecto es independiente y **no está afiliado, patrocinado ni respaldado por JBL, Harman International, Sony ni ningún fabricante mencionado**. Cualquier referencia de forma o compatibilidad es estrictamente descriptiva bajo identificación genérica (*"bocina tipo..."*).
* **Licencia del código (`web-pwa/`, `android-app/`):** Distribuido bajo la **Licencia MIT**. Consulta [`LICENSE`](LICENSE).
* **Licencia de los datos (`data/speakers.json`):** Distribuido bajo **Creative Commons Atribución 4.0 Internacional (CC BY 4.0)**.
