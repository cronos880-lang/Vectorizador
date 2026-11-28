@echo off
setlocal
title Restaurar Vectorizador anterior a Precision geometrica PRUEBA 03
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Restaurar_Vectorizador_Precision.ps1"
set "resultado=%ERRORLEVEL%"
pause
exit /b %resultado%
