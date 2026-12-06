@echo off
setlocal enabledelayedexpansion
title Vinculador OpenSpeaker EQ para Equalizer APO (Windows)

echo ====================================================================
echo   OpenSpeaker EQ - Vinculador de Audio Global para Windows
echo ====================================================================
echo.

set "APO_CONFIG_DIR=C:\Program Files\EqualizerAPO\config"
set "MAIN_CONFIG=%APO_CONFIG_DIR%\config.txt"
set "BACKUP_CONFIG=%APO_CONFIG_DIR%\config.txt.bak"
set "OPEN_EQ_FILE=%APO_CONFIG_DIR%\openspeaker_eq.txt"

if not exist "%APO_CONFIG_DIR%" (
  echo [AVISO] No se encontro Equalizer APO en:
  echo   "%APO_CONFIG_DIR%"
  echo.
  echo Descarga e instala Equalizer APO gratis desde:
  echo   https://sourceforge.net/projects/equalizerapo/
  echo Selecciona tu bocina o salida de audio en Configurator, reinicia Windows
  echo y vuelve a ejecutar este archivo.
  echo.
  pause
  exit /b 1
)

if not exist "%MAIN_CONFIG%" (
  echo # Configuracion principal de Equalizer APO > "%MAIN_CONFIG%" 2>nul
  if errorlevel 1 (
    echo [ERROR] Permiso denegado en "%APO_CONFIG_DIR%".
    echo Haz clic derecho sobre este archivo y elige "Ejecutar como administrador".
    echo.
    pause
    exit /b 1
  )
)

if not exist "%BACKUP_CONFIG%" (
  copy /Y "%MAIN_CONFIG%" "%BACKUP_CONFIG%" >nul 2>&1
  if errorlevel 1 (
    echo [ERROR] No se pudo crear el respaldo config.txt.bak.
    echo Haz clic derecho sobre este archivo y elige "Ejecutar como administrador".
    echo.
    pause
    exit /b 1
  )
  echo [OK] Respaldo creado: "%BACKUP_CONFIG%"
) else (
  echo [OK] Respaldo existente conservado: "%BACKUP_CONFIG%"
)

if not exist "%OPEN_EQ_FILE%" (
  (
    echo # OpenSpeaker EQ - Archivo vinculado en tiempo real
    echo Preamp: 0 dB
  ) > "%OPEN_EQ_FILE%" 2>nul
  if errorlevel 1 (
    echo [ERROR] No se pudo crear "%OPEN_EQ_FILE%". Ejecuta como administrador.
    echo.
    pause
    exit /b 1
  )
  echo [OK] Creado archivo inicial: "%OPEN_EQ_FILE%"
) else (
  echo [OK] Archivo encontrado: "%OPEN_EQ_FILE%"
)

findstr /I /C:"Include: openspeaker_eq.txt" "%MAIN_CONFIG%" >nul 2>&1
if errorlevel 1 (
  (
    echo.
    echo # OpenSpeaker EQ - Inclusion automatica
    echo Include: openspeaker_eq.txt
  ) >> "%MAIN_CONFIG%" 2>nul
  if errorlevel 1 (
    echo [ERROR] No se pudo actualizar "%MAIN_CONFIG%". Ejecuta como administrador.
    echo.
    pause
    exit /b 1
  )
  echo [OK] Agregada linea "Include: openspeaker_eq.txt" en config.txt.
) else (
  echo [OK] "Include: openspeaker_eq.txt" ya estaba configurado en config.txt.
)

echo.
echo Listo! Ahora abre OpenSpeaker EQ en Chrome, Edge, Brave u Opera,
echo pulsa "Vincular openspeaker_eq.txt en vivo" y selecciona:
echo   %OPEN_EQ_FILE%
echo.
pause
exit /b 0
