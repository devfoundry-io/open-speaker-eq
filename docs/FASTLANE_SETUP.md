# Configuración de Fastlane, Google Play, TestFlight y F-Droid — OpenSpeaker EQ

Guía operativa para configurar firma criptográfica, credenciales de tiendas y despliegues reproducibles mediante **Fastlane** para **Android** (`com.openspeakereq`), **iOS** (`io.devfoundry.openspeakereq` + `io.devfoundry.openspeakereq.SafariExtension`) y **F-Droid**.

> Este flujo es **independiente** de `.github/workflows/auto-ecosystem-release.yml` (GitHub Releases) y `.github/workflows/deploy-pages.yml` (GitHub Pages). Si los secretos aún no están configurados en GitHub, `.github/workflows/publish-stores.yml` emite un aviso (`::notice::`) y finaliza en verde sin romper el repositorio.

---

## 1. Configuración de Android (Keystore + Google Play Service Account)

### 1.1 Generar el Keystore de firma de lanzamiento
Ejecuta `keytool` (incluido con JDK 17) fuera del repositorio para generar el almacén de llaves PKCS12:

```bash
keytool -genkeypair -v \
  -keystore openspeaker-release.jks \
  -storetype PKCS12 \
  -alias openspeaker-release \
  -keyalg RSA \
  -keysize 2048 \
  -validity 10000
```

> **Advertencia:** Guarda `openspeaker-release.jks` y sus contraseñas en un gestor de secretos seguro. Google Play exige la misma clave de subida (o Play App Signing configurado) en todas las actualizaciones futuras. Nunca comitees archivos `.jks` o `.keystore` al repositorio (`.gitignore` ya los bloquea).

### 1.2 Convertir el Keystore a Base64 (una sola línea)
- **Linux / macOS:**
  ```bash
  base64 -w 0 openspeaker-release.jks > keystore.b64.txt
  # En macOS: base64 -i openspeaker-release.jks | tr -d '\n' > keystore.b64.txt
  ```
- **Windows (PowerShell):**
  ```powershell
  [Convert]::ToBase64String([IO.File]::ReadAllBytes("openspeaker-release.jks")) | Set-Content keystore.b64.txt -NoNewline
  ```

El contenido de `keystore.b64.txt` corresponde al secreto **`ANDROID_KEYSTORE_BASE64`**.

### 1.3 Crear la Cuenta de Servicio de Google Play (`PLAY_STORE_JSON_KEY`)
1. En **Google Cloud Console**, habilita la API **Google Play Android Developer API**.
2. Crea una **Cuenta de Servicio** (por ejemplo, `fastlane-publisher`) y genera una clave nueva en formato **JSON**.
3. En **Google Play Console** (`Configuración > Acceso a la API` o `Usuarios y permisos`), invita el correo de la cuenta de servicio (`...@...iam.gserviceaccount.com`) y otorga permisos de **Lanzamientos** (Pruebas internas / Producción) sobre la app `com.openspeakereq`.
4. Copia el contenido completo del archivo `.json` descargado en el secreto **`PLAY_STORE_JSON_KEY`**.

---

## 2. Configuración de iOS (App Store Connect API Key + Fastlane Match)

### 2.1 Crear la clave API de App Store Connect (`.p8` → Base64)
1. Ingresa a **App Store Connect > Usuarios y acceso > Integraciones > App Store Connect API**.
2. Genera una clave con rol **App Manager** (o **Admin**), descarga el archivo `AuthKey_XXXXXXXXXX.p8` y anota:
   - **`ASC_KEY_ID`**: ID de la clave (ej. `AB12CD34EF`).
   - **`ASC_ISSUER_ID`**: UUID del emisor visible en la parte superior de la tabla.
3. Codifica el `.p8` en Base64 en una sola línea para **`ASC_KEY_CONTENT`**:
   ```bash
   base64 -i AuthKey_XXXXXXXXXX.p8 | tr -d '\n'
   ```

### 2.2 Inicializar Fastlane Match (repositorio privado de certificados)
`OpenSpeakerEQ` (`io.devfoundry.openspeakereq`) embebe la extensión `OpenSpeakerSafariExtension` (`io.devfoundry.openspeakereq.SafariExtension`), por lo que ambos identificadores deben estar registrados en Apple Developer Portal y gestionados por `Matchfile`:

```bash
cd ios-app
bundle install
export MATCH_GIT_URL="https://github.com/tu-org/ios-certificates-private.git"
export MATCH_PASSWORD="tu-frase-secreta-de-cifrado"
bundle exec fastlane match appstore
```

Si GitHub Actions accede al repositorio privado de certificados por HTTPS en lugar de SSH, genera un Personal Access Token codificado en Base64 (`usuario:token`) para `MATCH_GIT_BASIC_AUTHORIZATION`:
```bash
printf 'x-access-token:%s' "ghp_TU_TOKEN" | base64 | tr -d '\n'
```

---

## 3. Tabla de Secretos en GitHub Actions

Configura los siguientes secretos en **Settings > Secrets and variables > Actions**:

| Secreto | Plataforma | Propósito | Formato / Origen |
| :--- | :--- | :--- | :--- |
| `ANDROID_KEYSTORE_BASE64` | Android | Keystore PKCS12/JKS para firmar APK y AAB | Cadena Base64 en una línea del archivo `.jks`/`.keystore` |
| `ANDROID_KEYSTORE_PASSWORD` | Android | Contraseña del almacén keystore | Texto plano |
| `ANDROID_KEY_ALIAS` | Android | Alias de la llave dentro del keystore | Ej. `openspeaker-release` |
| `ANDROID_KEY_PASSWORD` | Android | Contraseña de la llave privada del alias | Texto plano |
| `PLAY_STORE_JSON_KEY` | Android | Credenciales de la cuenta de servicio de Google Play | JSON completo descargado desde Google Cloud |
| `ASC_KEY_ID` | iOS | Identificador de la clave API de App Store Connect | String alfanumérico (10 caracteres) |
| `ASC_ISSUER_ID` | iOS | Issuer ID de App Store Connect | UUID |
| `ASC_KEY_CONTENT` | iOS | Clave privada `.p8` de App Store Connect | Cadena Base64 en una línea del `.p8` |
| `MATCH_GIT_URL` | iOS | URL del repositorio privado de certificados Match | URL HTTPS o SSH (`git@...`) |
| `MATCH_PASSWORD` | iOS | Contraseña de descifrado de certificados en Match | Texto plano |
| `APPLE_TEAM_ID` | iOS | Team ID de Apple Developer Program | String de 10 caracteres (ej. `ABCDE12345`) |
| `APPLE_ID` | iOS *(opcional)* | Correo de Apple Developer usado por `Appfile` | Email |
| `MATCH_GIT_BASIC_AUTHORIZATION` | iOS *(opcional)* | Token Basic Auth en Base64 si `MATCH_GIT_URL` usa HTTPS privado | `base64("x-access-token:<PAT>")` |

---

## 4. Ejecución Local y Envío de Metadatos a F-Droid

### 4.1 Comandos locales de Fastlane
**Android (`android-app/`):**
```bash
cd android-app
bundle install

export ANDROID_KEYSTORE_PATH="/ruta/segura/openspeaker-release.jks"
export ANDROID_KEYSTORE_PASSWORD="..."
export ANDROID_KEY_ALIAS="openspeaker-release"
export ANDROID_KEY_PASSWORD="..."
export PLAY_STORE_JSON_KEY_PATH="/ruta/segura/play-store-key.json"

# Validar credenciales JSON de Google Play
bundle exec fastlane validate_play_credentials

# Compilar APK o AAB release firmado
bundle exec fastlane build_apk_release
bundle exec fastlane build_aab_release

# Subir AAB al track interno (opcionalmente con metadatos)
bundle exec fastlane deploy_internal upload_metadata:true

# Promover de internal a production
bundle exec fastlane promote_to_production upload_metadata:true
```

**iOS (`ios-app/`, requiere macOS + Xcode + XcodeGen):**
```bash
cd ios-app
bundle install

# Sincronizar recursos y generar OpenSpeakerEQ.xcodeproj
bundle exec fastlane generate_project

# Compilar, firmar con Match y subir a TestFlight
export ASC_KEY_ID="..."
export ASC_ISSUER_ID="..."
export ASC_KEY_CONTENT="..."
export MATCH_GIT_URL="..."
export MATCH_PASSWORD="..."
export APPLE_TEAM_ID="..."
bundle exec fastlane beta
```

### 4.2 Integración oficial con F-Droid (`fastlane/metadata/android/`)
F-Droid lee automáticamente la estructura Fastlane Supply alojada en la raíz del repositorio:

- `fastlane/metadata/android/es-ES/` (`title.txt`, `short_description.txt`, `full_description.txt`, `changelogs/20102.txt`)
- `fastlane/metadata/android/en-US/` (`title.txt`, `short_description.txt`, `full_description.txt`, `changelogs/20102.txt`)

Pasos para someter o actualizar en **F-Droid Data (`fdroiddata`)**:
1. Verifica que cada release etiquetado (`v2.1.2`) tenga su changelog correspondiente bajo `changelogs/<versionCode>.txt` (`20102.txt`, máximo 500 caracteres).
2. Haz fork de `https://gitlab.com/fdroid/fdroiddata` y agrega o actualiza `metadata/com.openspeakereq.yml` apuntando a `https://github.com/devfoundry-io/open-speaker-eq`, especificando `subdir: android-app` y compilación reproducible Gradle sin blobs propietarios.
3. Ejecuta `fdroid lint com.openspeakereq` y `fdroid build -v -l com.openspeakereq` antes de abrir el Merge Request en `fdroiddata`.
