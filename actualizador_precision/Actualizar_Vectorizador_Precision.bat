@echo off
setlocal
title Actualizar Vectorizador - Precision geometrica PRUEBA 03
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Actualizar_Vectorizador_Precision.ps1"
set "resultado=%ERRORLEVEL%"
pause
exit /b %resultado%
