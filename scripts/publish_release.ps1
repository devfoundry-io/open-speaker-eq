<#
.SYNOPSIS
    Prepara, valida, sincroniza y publica una nueva versión de OpenSpeaker EQ en 1 clic.
.EXAMPLE
    .\scripts\publish_release.ps1 -Version "2.1.2"
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Version
)

$ErrorActionPreference = "Stop"

if ($Version -notmatch '^\d+\.\d+\.\d+$') {
    throw "Versión inválida '$Version'. Usa formato SemVer estricto X.Y.Z (ejemplo: 2.1.2)."
}

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Push-Location $RepoRoot
try {
    # 1. Verificar ausencia de conflictos Git sin resolver
    $unmerged = git status --porcelain | Where-Object { $_ -match '^(UU|AA|DD|AU|UA|DU|UD)\s' }
    if ($unmerged) {
        throw "El árbol Git tiene conflictos sin resolver. Resuélvelos antes de publicar."
    }

    $pythonCmd = if (Get-Command python -ErrorAction SilentlyContinue) { "python" } else { "py" }

    # 2. Actualizar VERSION y sincronizar todas las plataformas
    Set-Content -Path (Join-Path $RepoRoot "VERSION") -Value $Version -NoNewline -Encoding UTF8
    Add-Content -Path (Join-Path $RepoRoot "VERSION") -Value "" -Encoding UTF8

    & $pythonCmd scripts/sync_version.py --apply
    if ($LASTEXITCODE -ne 0) { throw "Falló scripts/sync_version.py --apply" }

    & $pythonCmd scripts/sync_version.py --check
    if ($LASTEXITCODE -ne 0) { throw "Falló scripts/sync_version.py --check" }

    # 3. Validar catálogo maestro de bocinas y audífonos
    & $pythonCmd scripts/validate_speakers.py
    if ($LASTEXITCODE -ne 0) { throw "Falló scripts/validate_speakers.py" }

    # 4. Commit, tag anotado y push
    $tagName = "v$Version"
    $existingLocalTag = git tag --list $tagName
    if ($existingLocalTag) {
        throw "El tag '$tagName' ya existe localmente."
    }

    git add -A
    if ($LASTEXITCODE -ne 0) { throw "Falló git add -A" }

    git commit -m "chore(release): $tagName"
    if ($LASTEXITCODE -ne 0) { throw "Falló git commit" }

    git tag -a $tagName -m "OpenSpeaker EQ $tagName"
    if ($LASTEXITCODE -ne 0) { throw "Falló git tag" }

    git push origin main --follow-tags
    if ($LASTEXITCODE -ne 0) { throw "Falló git push origin main --follow-tags" }

    Write-Host "Release $tagName enviada a GitHub. El workflow Auto Ecosystem Release publicará los binarios."
}
finally {
    Pop-Location
}
