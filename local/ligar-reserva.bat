@echo off
rem Radar de Preco: este PC vira o motor do robo.
rem Precos a cada 6 horas (00:10, 06:10, 12:10, 18:10) e busca de produtos novos todo dia 03:25.
rem Desligar: desligar-reserva.bat
schtasks /Delete /F /TN "RadarDePreco\ReservaLocal" >nul 2>&1
schtasks /Delete /F /TN "RadarDePreco\ReservaLocalNoite" >nul 2>&1
schtasks /Create /F /TN "RadarDePreco\Precos" /SC DAILY /ST 00:10 /RI 360 /DU 24:00 /TR "powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"%~dp0rodar-local.ps1\""
schtasks /Create /F /TN "RadarDePreco\Descobrir" /SC DAILY /ST 03:25 /TR "powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"%~dp0rodar-local.ps1\" -Descobrir"
echo Motor local ligado. Log da ultima execucao: %~dp0ultimo-log.txt
pause
