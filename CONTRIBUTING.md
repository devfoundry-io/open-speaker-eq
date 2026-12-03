# 🤝 Guía para Contribuir a OpenSpeaker EQ

¡Gracias por tu interés en mejorar **OpenSpeaker EQ**! Este es un proyecto abierto pensado para que **cualquier persona pueda colaborar, incluso sin saber programar**.

Al enviar cualquier aporte a este repositorio, aceptas que:
* El **código fuente** se publique bajo la **Licencia MIT**.
* Los **datos y perfiles de bocinas** (`data/speakers.json`) se publiquen bajo **Creative Commons Atribución 4.0 (CC BY 4.0)** para que sigan siendo libres para toda la comunidad.

---

## 1. Cómo agregar una bocina nueva (Sin saber programar)

Si compraste una bocina genérica, una torre de sonido o un equipo portátil que aún no está en la lista, puedes ayudarnos a crear su perfil en 3 pasos sencillos:

### Paso A: Observa los datos físicos reales (sin abrir la bocina)
Las cajas suelen exagerar la potencia (ej. *"5000W PMPO"*). Para obtener datos útiles:
1. **Mira la etiqueta trasera de carga o corriente:**
   * Si dice `DC 5V 1A` (cargador normal de celular), su potencia continua real ronda los **5 W a 8 W RMS**.
   * Si dice `DC 5V 2A` o `9V 2A`, suele rondar los **10 W a 20 W RMS**.
   * Si tiene batería interna de `7.4V` o `11.1V` (torres grandes o *trolleys*), suele entregar entre **20 W y 45 W RMS**.
2. **Mide el diámetro aproximado del parlante** (a través de la rejilla, en pulgadas o centímetros) y anota si tiene tubo de salida de aire (*bass reflex*) o radiadores pasivos laterales.

### Paso B: Mide y exporta el perfil desde la App Web
1. Abre **OpenSpeaker EQ** en tu teléfono o computadora en una habitación lo más silenciosa posible.
2. Selecciona la **categoría base** que más se parezca a tu bocina.
3. Coloca el micrófono del teléfono a unos **50 cm frente a la bocina** (a la altura del parlante principal) y pulsa **"Medir respuesta (5 segundos)"**.
4. Ajusta ligeramente a oído si notas algún brillo o grave excesivo y pulsa el botón **"Exportar JSON para GitHub"**. Se descargará un archivo `.json`.

### Paso C: Envía tu medición en GitHub
1. Ve a la pestaña **[Issues](https://github.com/devfoundry-io/open-speaker-eq/issues)** de este repositorio.
2. Pulsa el botón verde **New Issue** y selecciona la plantilla **"Agregar bocina"**.
3. Pega el contenido de tu archivo `.json` descargado, escribe el nombre con el que se vende en tiendas locales y adjunta **2 fotos**:
   * Una foto de frente donde se vea el diseño y tamaño de la bocina.
   * Una foto de la etiqueta trasera donde se vean las conexiones y el voltaje (`DC 5V`, etc.).

---

## 2. Reglas obligatorias de calidad y marcas

Para mantener el proyecto confiable y evitar problemas legales en GitHub, todo perfil enviado debe cumplir estas reglas:

1. **Prohibido usar marcas registradas en imitaciones:** Si tu bocina es una réplica o clon con diseño similar a una marca comercial (por ejemplo, estilo JBL, Sony, Bose), **nunca** la nombres como original ni subas logotipos oficiales. Nómbrala siempre como **`"Bocina tipo [Modelo] (genérica)"`**.
2. **Nunca ingreses potencias PMPO como reales:** Las cifras PMPO se ignoran en el algoritmo. Si el empaque dice *"3000W PMPO"*, anótalo únicamente en el campo informativo `claimed_pmpo_label`.
3. **Nivel de confianza honesto:** Toda medición hecha con micrófono de teléfono entra inicialmente con nivel de confianza `"medido_comunidad"`. Solo pasa a `"medido_verificado"` cuando otro usuario confirma una medición similar en el mismo modelo.

---

## 3. Para desarrolladores (Mejoras de código Web o Android)

Si sabes programar en **HTML/CSS/JavaScript** o **Kotlin (Android)** y quieres mejorar el motor DSP o la interfaz:

1. **Mantén la arquitectura ligera:** El proyecto está diseñado para funcionar sin dependencias pesadas (sin React, Webpack ni librerías de pago en la PWA) para que cualquier principiante con una computadora básica pueda editarlo y probarlo.
2. **Flujo de trabajo:**
   * Haz un **Fork** de `https://github.com/devfoundry-io/open-speaker-eq`.
   * Crea una rama descriptiva (`git checkout -b mejora-calibrador-mic`).
   * Verifica que el flujo automático de validación (`validate-data.yml`) pase sin errores si modificaste `data/speakers.json`.
   * Envía tu **Pull Request** explicando qué problema resuelve tu cambio.

---

## 4. Otras formas de apoyar el proyecto

* **Comparte la aplicación:** Envía el enlace de la web (`https://devfoundry-io.github.io/open-speaker-eq/`) a amigos o grupos donde compren bocinas económicas para que protejan sus parlantes y nos ayuden a medir más modelos.
* **Reporta fallos:** Si notas que un botón no responde bien en tu teléfono o navegador, abre un *Issue* indicando el modelo de tu celular y versión de Android/navegador.
* **Apoyo en Patreon:** Este proyecto es **100 % gratuito y libre de anuncios**. Si deseas contribuir económicamente para adquirir bocinas locales de prueba y un micrófono calibrado de medición, puedes hacerlo aquí:
  👉 **[Apoyar OpenSpeaker EQ en Patreon (@devfoundry_io)](https://www.patreon.com/devfoundry_io)**
