@echo off
setlocal
title Actualizacion multiparte - Vectorizador V2.6 (PRUEBA)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Actualizar_Vectorizador_Multiparte.ps1"
if errorlevel 1 (
 echo.
 echo NO SE HA COMPLETADO la actualizacion. Revisa el mensaje anterior.
) else (
 echo.
 echo Actualizacion aplicada. Usa el acceso directo habitual de Vectorizador.
)
pause
