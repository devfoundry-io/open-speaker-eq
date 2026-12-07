<#
.SYNOPSIS
    Crea la estructura completa de carpetas del proyecto open-speaker-eq en Windows.
.DESCRIPTION
    Script pensado para principiantes con hardware modesto (4 GB de RAM).
    No instala dependencias pesadas ni requiere Node.js.
    Ejecutar con clic derecho -> "Ejecutar con PowerShell" o desde la terminal.
#>

$ErrorActionPreference = "Stop"

Write-Host "Creando estructura de carpetas para open-speaker-eq..." -ForegroundColor Cyan

$directories = @(
    ".github",
    ".github\ISSUE_TEMPLATE",
    ".github\workflows",
    "assets",
    "data",
    "scripts",
    "tests",
    "web-pwa",
    "web-pwa\icons",
    "web-pwa\css",
    "web-pwa\js",
    "browser-extension",
    "browser-extension\content",
    "browser-extension\data",
    "browser-extension\icons",
    "browser-extension\manifests",
    "browser-extension\popup",
    "browser-extension\shared",
    "desktop",
    "desktop\windows",
    "desktop-windows",
    "desktop-windows\src",
    "desktop-windows\src\core",
    "desktop-windows\src\bridge",
    "desktop-windows\src\ui",
    "desktop-windows\installer",
    "android-app",
    "android-app\app",
    "android-app\app\src",
    "android-app\app\src\main",
    "android-app\app\src\main\assets",
    "android-app\app\src\main\java",
    "android-app\app\src\main\java\com",
    "android-app\app\src\main\java\com\openspeakereq",
    "android-app\app\src\main\java\com\openspeakereq\dsp",
    "android-app\app\src\main\java\com\openspeakereq\service",
    "android-app\app\src\main\java\com\openspeakereq\ui"
)

foreach ($dir in $directories) {
    if (-not (Test-Path -Path $dir)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
        Write-Host "  [+] Carpeta creada: $dir" -ForegroundColor Green
    } else {
        Write-Host "  [=] Ya existe: $dir" -ForegroundColor DarkGray
    }
}

Write-Host ""
Write-Host "Listo. Ahora puedes colocar cada archivo en su carpeta correspondiente." -ForegroundColor Cyan
Write-Host "Para probar la PWA en local, solo abre web-pwa\index.html en tu navegador." -ForegroundColor Yellow
