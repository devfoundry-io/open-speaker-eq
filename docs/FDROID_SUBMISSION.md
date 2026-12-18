# Envío oficial de OpenSpeaker EQ (`com.openspeakereq`) a F-Droid y IzzyOnDroid

Guía con el flujo de verificación y los textos listos para copiar y pegar tanto en el Merge Request de **`fdroid/fdroiddata`** como en la inclusión rápida en **IzzyOnDroid**.

---

## 1. Merge Request en `gitlab.com/fdroid/fdroiddata`

### Pasos previos antes de abrir el MR
1. Haz fork de `https://gitlab.com/fdroid/fdroiddata` y crea una rama `add-com.openspeakereq`.
2. Copia `docs/fdroid/com.openspeakereq.yml` de este repositorio a `metadata/com.openspeakereq.yml` en tu fork de `fdroiddata`.
3. Valida localmente (si cuentas con `fdroidserver`):
   ```bash
   fdroid lint com.openspeakereq
   fdroid build -v -l com.openspeakereq
   ```

### Texto listo para copiar y pegar en el Merge Request

**Título del MR:**
```text
New App: OpenSpeaker EQ (com.openspeakereq)
```

**Descripción del MR:**
```markdown
### New App Request: OpenSpeaker EQ (`com.openspeakereq`)

- **App Name:** OpenSpeaker EQ
- **Application ID:** `com.openspeakereq`
- **License:** MIT (source code) / CC BY 4.0 (acoustic speaker/headphone JSON catalog in `data/speakers.json`)
- **Source Code:** https://github.com/devfoundry-io/open-speaker-eq
- **Website:** https://devfoundry-io.github.io/open-speaker-eq/
- **Category:** Multimedia

OpenSpeaker EQ is a 100% offline, zero-telemetry system-wide Android DSP equalizer powered by Android's native `DynamicsProcessing` API (API 28–35). It protects compact speakers and generic headphones with a 24 dB/oct Butterworth high-pass filter, automatic negative anti-clipping pre-gain, narrow resonance notches, and a peak limiter, alongside 19 RMS-calibrated profiles, Bluetooth auto-switching, and 1×1 / 4×1 home-screen widgets.

Fastlane metadata (`es-ES` and `en-US`, including `icon.png`, `featureGraphic.png`, and `changelogs/<versionCode>.txt`) is hosted directly in the upstream repository under `fastlane/metadata/android/`. `dependenciesInfo` is disabled (`includeInApk = false`, `includeInBundle = false`), and no proprietary Google Play / Firebase / GMS dependencies are included.

### Checklist
- [x] The app is under an OSI-approved Free Software license (`MIT`).
- [x] All source code is publicly available and builds reproducibly from source with Gradle (`subdir: android-app/app`, `gradle: [yes]`).
- [x] No proprietary libraries, Google Play Services (`com.google.android.gms`), Firebase, ads, or telemetry trackers are used.
- [x] `dependenciesInfo` (`includeInApk = false`, `includeInBundle = false`) is disabled in `android-app/app/build.gradle.kts`.
- [x] `assembleRelease` builds cleanly without requiring private signing credentials.
- [x] Fastlane metadata (`title.txt`, `short_description.txt`, `full_description.txt`, `changelogs/20102.txt`, `icon.png`, `featureGraphic.png`) is present in `fastlane/metadata/android/`.
- [x] The upstream tag (`v2.1.2`) matches `versionName` (`2.1.2`) and `versionCode` (`20102`).
```

---

## 2. Inclusión rápida en **IzzyOnDroid** (`apt.izzysoft.de`)

IzzyOnDroid publica el APK ya firmado por el desarrollador desde **GitHub Releases** (`OpenSpeaker-EQ-v2.1.2-Android.apk`) en cuestión de días mientras se completa la revisión de F-Droid oficial.

### Pasos
1. Verifica que exista una Release publicada en GitHub con el APK **firmado con tu keystore de release** (o generado por `bundle exec fastlane build_apk_release`).
2. Abre un issue en el repositorio oficial de seguimiento de IzzyOnDroid (`https://gitlab.com/IzzyOnDroid/repo/-/issues/new`) usando el siguiente texto:

**Título del Issue:**
```text
[App Request] OpenSpeaker EQ (com.openspeakereq)
```

**Descripción del Issue:**
```markdown
Hello Izzy! Could you please consider adding **OpenSpeaker EQ** to the IzzyOnDroid repository?

- **Package ID:** `com.openspeakereq`
- **Source Code:** https://github.com/devfoundry-io/open-speaker-eq
- **License:** MIT (code) / CC BY 4.0 (acoustic profile JSON catalog)
- **Category:** Multimedia
- **Release Asset Pattern (GitHub Releases):** `OpenSpeaker-EQ-v.*-Android\.apk`
- **Fastlane Metadata:** Included upstream in `fastlane/metadata/android/` (`en-US`, `es-ES` with `icon.png`, `featureGraphic.png`, and changelogs).

**Privacy & FOSS Notes:**
- 100% offline execution (`DynamicsProcessing` Android API 28+), zero telemetry, zero ads, zero internet permission (`INTERNET` is not requested in `AndroidManifest.xml`).
- `dependenciesInfo` is disabled (`includeInApk = false`, `includeInBundle = false`), and zero proprietary Google/Firebase dependencies exist.
- Signed release APK is attached directly to each GitHub Release.

Thank you!
```
