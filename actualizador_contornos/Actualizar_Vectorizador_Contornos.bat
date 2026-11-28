@echo off
setlocal
title Vectorizador V2.6 - Contornos Multiparte PRUEBA 02
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Actualizar_Vectorizador_Contornos.ps1"
if errorlevel 1 (
 echo.
 echo ATENCION: la actualizacion no ha terminado correctamente.
) else (
 echo.
 echo Actualizacion realizada. Abre Vectorizador desde su acceso directo habitual.
)
pause
