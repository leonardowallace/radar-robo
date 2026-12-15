@echo off
rem Liga a reserva automática: roda a atualização de preços neste PC 2x por dia (07:10 e 19:10).
rem Desligar: desligar-reserva.bat
schtasks /Create /F /TN "RadarDePreco\ReservaLocal" /SC DAILY /ST 07:10 /TR "powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"%~dp0rodar-local.ps1\""
schtasks /Create /F /TN "RadarDePreco\ReservaLocalNoite" /SC DAILY /ST 19:10 /TR "powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"%~dp0rodar-local.ps1\""
echo Reserva ligada. Log da ultima execucao: %~dp0ultimo-log.txt
pause
