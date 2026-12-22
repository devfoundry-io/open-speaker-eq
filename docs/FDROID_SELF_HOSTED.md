# Repositorio F-Droid Propio en GitHub Pages

OpenSpeaker EQ publica automáticamente su propio repositorio **F-Droid** en:

- **Página de instalación con QR:** `https://devfoundry-io.github.io/open-speaker-eq/fdroid/`
- **URL del repositorio:** `https://devfoundry-io.github.io/open-speaker-eq/fdroid/repo`
- **Paquete FOSS:** `com.openspeakereq.foss`

No depende de F-Droid oficial ni de IzzyOnDroid, y **no sube archivos `.apk` a la rama `main`**: el workflow `.github/workflows/update-fdroid-repo.yml` descarga los APKs FOSS de las últimas GitHub Releases, genera y firma el índice con `fdroidserver`, y lo publica en la rama huérfana **`fdroid-dist`**. Luego `.github/workflows/deploy-pages.yml` fusiona `fdroid-dist` dentro de `/fdroid/` al desplegar GitHub Pages.

---

## 1. Generar el keystore dedicado (`fdroid-repo.jks`) en Windows PowerShell

Usa un keystore **distinto** al de firma del APK (`release.keystore`). Guárdalo en un lugar seguro y **respalda siempre la contraseña**: si se pierde este archivo, los usuarios tendrán que volver a añadir el repositorio por cambiar su huella SHA-256.

```powershell
# 1. Crear el keystore RSA 4096 bits para firmar los índices del repositorio F-Droid
keytool -genkeypair `
  -v `
  -keystore "$HOME\fdroid-repo.jks" `
  -alias "openspeaker-fdroid" `
  -keyalg RSA `
  -keysize 4096 `
  -validity 10000 `
  -dname "CN=OpenSpeaker EQ F-Droid Repo, O=DevFoundry, C=CR"

# 2. Verificar la huella SHA-256 (anótala para referencia)
keytool -list -v -keystore "$HOME\fdroid-repo.jks" -alias "openspeaker-fdroid"

# 3. Convertir el keystore a Base64 en una sola línea y copiarlo al portapapeles
[Convert]::ToBase64String([IO.File]::ReadAllBytes("$HOME\fdroid-repo.jks")) | Set-Clipboard
Write-Host "Base64 copiado al portapapeles."
```

> **Seguridad:** nunca subas `fdroid-repo.jks` ni `config.yml` al repositorio git.

---

## 2. Configurar los 4 Secrets en GitHub

En **GitHub → Settings → Secrets and variables → Actions → New repository secret**, crea exactamente estos 4 Secrets:

| Nombre del Secret | Valor |
| :--- | :--- |
| `FDROID_KEYSTORE_BASE64` | El texto Base64 de una sola línea copiado en el paso anterior. |
| `FDROID_KEYSTORE_PASSWORD` | La contraseña del keystore elegida al ejecutar `keytool`. |
| `FDROID_KEY_ALIAS` | El alias de la llave (`openspeaker-fdroid`). |
| `FDROID_KEY_PASSWORD` | La contraseña de la llave (normalmente igual a la del keystore). |

Si falta cualquiera de estos 4 Secrets, el workflow `Update F-Droid Repo` emite un aviso `::notice::` y finaliza en verde sin bloquear el resto de las Releases ni el despliegue de la Web PWA.

---

## 3. Ejecutar el primer despliegue manual

1. Ve a **Actions → Update F-Droid Repo → Run workflow**.
2. Deja `max_releases` en `2` (conserva hasta las últimas 2 versiones FOSS en el índice) y pulsa **Run workflow**.
3. Al finalizar en verde:
   - Se habrá creado/actualizado la rama huérfana **`fdroid-dist`** con `repo/`, `qr.svg` e `index.html` (sin `config.yml` ni `.jks`).
   - Se disparará automáticamente **`Publicar PWA en GitHub Pages`**, que fusionará `fdroid-dist` dentro de `_pages_dist/fdroid/`.
4. Abre **`https://devfoundry-io.github.io/open-speaker-eq/fdroid/`** para comprobar el botón `fdroidrepos://`, el código QR y la huella SHA-256.

A partir de ese momento, cada nueva Release publicada actualizará el repositorio F-Droid y el sitio de GitHub Pages automáticamente.
