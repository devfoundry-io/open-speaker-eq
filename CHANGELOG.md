# Changelog

Todos los cambios notables de **OpenSpeaker EQ** (`devfoundry-io/open-speaker-eq`) se documentan en este archivo.

## [2.1.3] — 2026-12-18

- **Doble distribución (`foss` / `store`)**: Separación limpia desde un único código base para Android (`com.openspeakereq.foss` y `com.openspeakereq`), Google Play (`.aab` `storeRelease`), GitHub Releases (`.apk` `fossRelease`), Microsoft Store (`.msix` con `runFullTrust`) y Apple App Store (TestFlight vía Fastlane).
- **Windows MSIX**: Incorporación de `desktop-windows/packaging/AppxManifest.xml.template`, `desktop-windows/packaging/build_msix.py` y fallback automático de escritura a `%LOCALAPPDATA%\OpenSpeakerEQ` en `get_app_data_dir()` cuando la aplicación corre en `WindowsApps`.
- **CI/CD Node.js 24**: Actualización de las acciones de GitHub en todos los workflows de `.github/workflows/*.yml` a versiones nativas de Node.js 24 (`checkout@v7`, `setup-python@v7`, `setup-java@v6`, `upload-artifact@v7`, `download-artifact@v8`, `configure-pages@v6`, `upload-pages-artifact@v5`, `deploy-pages@v5`, `setup-node@v7`, `gradle/actions/setup-gradle@v5`, manteniendo `ruby/setup-ruby@v1`).
- **Versión del ecosistema**: Sincronización de `VERSION` a `2.1.3` (`versionCode = 20103`) mediante `scripts/sync_version.py`.

## [2.1.2] — Anterior

- Integración inicial de Fastlane, metadatos F-Droid (`dependenciesInfo` deshabilitado y firma opcional), y aviso de consentimiento Microsoft Clarity v2 en `web-pwa/`.
- Publicación atómica de Releases inmutables en GitHub con `gh release` y verificación segura de `VERIFY_JSON`.
