# Distribución Dual de OpenSpeaker EQ (FOSS + Tiendas)

OpenSpeaker EQ mantiene **un único código base**, sin telemetría ni DRM, con dos canales de distribución completamente independientes:

| Plataforma | Canal `foss` (GitHub Releases / Libre) | Canal `store` (Tiendas de pago único) |
| :--- | :--- | :--- |
| **Android** | Flavor `foss` (`com.openspeakereq.foss`) — APK `:app:assembleFossRelease` | Flavor `store` (`com.openspeakereq`) — AAB `:app:bundleStoreRelease` (Google Play) |
| **Windows** | Instalador Inno Setup (`.exe`) y Portable (`.zip`) | Paquete MSIX con `runFullTrust` (`OpenSpeaker-EQ-vX.Y.Z-MicrosoftStore.msix`) |
| **iOS** | IPA sin firma en GitHub Releases | TestFlight / App Store vía Fastlane (`ios-app/fastlane`) |
| **Web / Extensiones** | Web PWA y extensiones de navegador | — |

## Coexistencia `foss` vs `store`

- **Android**: ambos *product flavors* comparten la misma clave `versionCode` / `versionName` sincronizada desde `VERSION` mediante `scripts/sync_version.py`. El flavor `foss` agrega el sufijo `.foss` para poder coexistir instalado junto a la versión de Google Play (`com.openspeakereq`), y conserva `dependenciesInfo` deshabilitado (`includeInApk = false`, `includeInBundle = false`) para cumplir con F-Droid.
- **Windows**: el instalador tradicional e Inno Setup/portable mantienen `%APPDATA%\OpenSpeakerEQ`. Cuando la app corre empaquetada como MSIX dentro de `WindowsApps` (o si `%APPDATA%` es de solo lectura), `get_app_data_dir()` redirige automáticamente las escrituras de configuración y logs a `%LOCALAPPDATA%\OpenSpeakerEQ`.
- **Automatización separada**:
  - `.github/workflows/auto-ecosystem-release.yml` genera únicamente los artefactos públicos de GitHub Releases (en Android compila `:app:assembleFossRelease` y lo publica como `OpenSpeaker-EQ-v<VERSION>-Android.apk`).
  - `.github/workflows/publish-stores.yml` gestiona las tiendas con `workflow_dispatch` (`android-internal`, `android-production`, `windows-msix`, `ios-testflight`, `all`) y al publicarse una Release.

## Secretos de Microsoft Partner Center (Windows MSIX)

Para generar un paquete MSIX vinculado a tu ficha real de Microsoft Store, configura estos 3 secretos en **GitHub → Settings → Secrets and variables → Actions**:

| Secreto | Valor en Partner Center | Valor por defecto si falta |
| :--- | :--- | :--- |
| `MSIX_IDENTITY_NAME` | **Package/Identity/Name** (ej. `DevFoundry.OpenSpeakerEQ`) | `DevFoundry.OpenSpeakerEQ` |
| `MSIX_PUBLISHER` | **Package/Identity/Publisher** (ej. `CN=XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX`) | `CN=DevFoundry` |
| `MSIX_PUBLISHER_DISPLAY_NAME` | **Package/Properties/PublisherDisplayName** | `DevFoundry` |

Si alguno de los tres secretos no está configurado, el job `package-windows-msix` emite un aviso `::notice::` y continúa generando el paquete de prueba usando los placeholders por defecto para validar el empaquetado sin romper el workflow.

## Cómo descargar y subir `store-windows-msix` a Partner Center

1. Ejecuta **Actions → Publish Stores (Fastlane) → Run workflow** eligiendo `target: windows-msix` (o `all`), o espera a que se publique una nueva Release en GitHub.
2. Al finalizar el job **`package-windows-msix`**, abre la ejecución y descarga el artefacto **`store-windows-msix`** (contiene `OpenSpeaker-EQ-v<VERSION>-MicrosoftStore.msix` y su checksum `.sha256`).
3. En **Microsoft Partner Center → Apps and games → OpenSpeaker EQ**, crea o actualiza la submission, ve a **Packages** y sube `OpenSpeaker-EQ-v<VERSION>-MicrosoftStore.msix`.
4. Completa la declaración de la capacidad restringida **`runFullTrust`** (requerida para aplicaciones Win32/PyInstaller con acceso a dispositivos de audio WASAPI/DirectSound/MME) y envía a certificación: **Microsoft firma automáticamente el paquete MSIX durante el proceso de certificación**, por lo que no necesitas un certificado EV propio para publicarlo en la Store.
