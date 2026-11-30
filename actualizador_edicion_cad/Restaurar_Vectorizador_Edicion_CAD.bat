@echo off
setlocal
title Restaurar Vectorizador - Edicion CAD PRUEBA 05
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Edicion_CAD.ps1" -Restaurar
set "resultado=%ERRORLEVEL%"
pause
exit /b %resultado%
