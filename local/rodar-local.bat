@echo off
rem Radar de Preço: roda a atualização de preços uma vez neste PC (reserva do GitHub Actions).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0rodar-local.ps1" %*
pause
