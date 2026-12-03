# 🔒 Política de Seguridad — OpenSpeaker EQ

La seguridad de los usuarios y la integridad de sus dispositivos (teléfonos, navegadores y bocinas) son una prioridad en **OpenSpeaker EQ**.

---

## 📦 Versiones soportadas

Al ser un proyecto comunitario en desarrollo activo, las actualizaciones de seguridad se aplican únicamente sobre la rama principal y la última versión publicada:

| Versión / Componente | Estado |
| :--- | :--- |
| **Web PWA (`main` / GitHub Pages)** | ✅ Soportada (actualización continua) |
| **Android APK (último Release / Action)** | ✅ Soportada |
| Versiones anteriores o bifurcaciones (*forks*) | ❌ No soportadas |

---

## 🛡️ Privacidad y seguridad por diseño

Para tranquilidad de quienes usan la aplicación en Android o navegador:

1. **Procesamiento 100 % local del micrófono:** Durante la calibración acústica opcional, el audio captado por el micrófono se analiza exclusivamente en la memoria RAM del dispositivo en tiempo real y se descarta al instante al finalizar los 5 segundos. **Nunca se graba, almacena ni envía audio a ningún servidor.**
2. **Archivos de música privados:** Tus archivos locales (`MP3`, `WAV`, `FLAC`) se leen directamente en tu navegador/teléfono sin subirse a internet.
3. **Sin rastreadores ni publicidad:** El código no contiene telemetría oculta, anuncios ni SDKs de terceros que recolecten datos personales.
4. **Protección de hardware:** El motor DSP incorpora filtros paso alto (HPF) y limitadores conservadores para reducir el riesgo de daños físicos en bocinas pequeñas, aunque el usuario sigue siendo responsable del volumen final de su amplificador.

---

## 🚨 Cómo reportar una vulnerabilidad

**Por favor, NO abras un *Issue* público para reportar un fallo de seguridad** (como inyección de código en perfiles JSON, ejecución de scripts XSS en la PWA o problemas de permisos en Android), ya que expondrías el fallo antes de que podamos corregirlo.

Usa el sistema gratuito de **Reporte Privado de Vulnerabilidades de GitHub**:

1. Ve a la pestaña **[Security](https://github.com/devfoundry-io/open-speaker-eq/security)** de este repositorio.
2. Haz clic en **Advisories** (en el menú izquierdo) y pulsa el botón verde **Report a vulnerability**.
3. Describe el problema con el mayor detalle posible:
   * Componente afectado (`web-pwa`, `android-app` o `data/speakers.json`).
   * Pasos exactos para reproducir el fallo.
   * Impacto potencial y, si tienes una idea, cómo solucionarlo.

### Tiempos de respuesta estimados
* **Confirmación de recepción:** Dentro de los primeros **3 a 5 días** tras el reporte.
* **Publicación de la corrección:** Una vez verificado el problema, se publicará un parche en la rama `main` y se acreditará al investigador (si así lo desea) en las notas de la versión.

---

## ✅ Recomendación al descargar el APK de Android

Descarga el archivo `.apk` únicamente desde las secciones oficiales de este repositorio:
* Pestaña **[Releases](https://github.com/devfoundry-io/open-speaker-eq/releases)**
* Artefactos oficiales generados por **[GitHub Actions](https://github.com/devfoundry-io/open-speaker-eq/actions)** dentro de `devfoundry-io/open-speaker-eq`.

Evita instalar versiones modificadas compartidas en sitios externos no verificados.
