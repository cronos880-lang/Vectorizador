@echo off
setlocal
title Actualizar Vectorizador - Edicion CAD PRUEBA 03
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Edicion_CAD.ps1"
set "resultado=%ERRORLEVEL%"
pause
exit /b %resultado%
