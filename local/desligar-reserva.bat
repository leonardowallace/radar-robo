@echo off
schtasks /Delete /F /TN "RadarDePreco\ReservaLocal"
schtasks /Delete /F /TN "RadarDePreco\ReservaLocalNoite"
echo Reserva desligada.
pause
