@echo off
setlocal
title Recuperar Vectorizador antes de prueba multiparte
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Restaurar_Vectorizador_Multiparte.ps1"
pause
