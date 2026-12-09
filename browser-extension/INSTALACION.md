# Instalación de la Extensión OpenSpeaker EQ v2.0 en PC

Descarga el paquete correspondiente desde la pestaña **Actions** del repositorio (o la sección **Releases**):
- **`OpenSpeaker-EQ-Chromium.zip`** → Chrome, Microsoft Edge, Brave, Opera y Vivaldi (con `tabCapture` + Offscreen Audio DSP).
- **`OpenSpeaker-EQ-Firefox.zip`** → Firefox, LibreWolf, Floorp y Zen (y base para Safari).

---

## Novedades v2.0 en la Extensión
- **Comparación A/B igualada en volumen (`≡dB`):** Evita que un preset suene "mejor" solo por sonar más fuerte.
- **Compensación por Posición Física:** Modos *Libre*, *Contra Pared* (`-2.5 dB <180 Hz`), *En Esquina* (`-4.5 dB <180 Hz`) y *Exterior* (`+2.0 dB` seguro sobre `fMin`).
- **Catálogo ampliado (8 perfiles):** Incluye barras compactas de TV/escritorio, monitores 2.0 y bocinas cilíndricas 360°.
- **Hasta 4 filtros Notch de resonancia + Enrutamiento Mono (`-3 dB`), Balance L/R, Swap L↔R y Polaridad `180°` + Temporizador de Sueño.**

---

## 1. Chrome, Edge, Brave, Opera y Vivaldi (3 pasos)
1. Descomprime **`OpenSpeaker-EQ-Chromium.zip`** en una carpeta fija de tu PC (por ejemplo `C:\OpenSpeaker-EQ-Ext`).
2. Abre la página de extensiones de tu navegador (`chrome://extensions`, `edge://extensions`, `brave://extensions` u `opera://extensions`) y activa **Modo de desarrollador** en la esquina superior derecha.
3. Pulsa **Cargar descomprimida** (*Load unpacked*), selecciona la carpeta descomprimida y fija el ícono de **OpenSpeaker EQ** en tu barra superior.

---

## 2. Firefox, LibreWolf, Floorp y Zen (3 pasos)
1. Abre **`about:debugging#/runtime/this-firefox`** en la barra de direcciones de tu navegador.
2. Pulsa **Cargar complemento temporal...** (*Load Temporary Add-on...*).
3. Selecciona directamente el archivo **`OpenSpeaker-EQ-Firefox.zip`** (o el `manifest.json` dentro de la carpeta descomprimida). *(Nota: En navegadores basados en Firefox sin firma de Mozilla, el complemento temporal se recarga en `about:debugging` al reiniciar el navegador, o se instala permanente en Firefox Developer Edition / LibreWolf con `xpinstall.signatures.required = false`)*.

---

## 3. Safari en macOS (3 pasos)
1. Descomprime **`OpenSpeaker-EQ-Firefox.zip`** en una carpeta local de tu Mac.
2. En la Terminal de macOS (con Xcode instalado), ejecuta el conversor oficial de Apple:
   ```bash
   xcrun safari-web-extension-converter /ruta/a/OpenSpeaker-EQ-Firefox
   ```
3. Compila el proyecto generado en Xcode y activa **OpenSpeaker EQ** en **Safari → Ajustes → Extensiones**.
