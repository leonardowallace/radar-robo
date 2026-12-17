@echo off
schtasks /Delete /F /TN "RadarDePreco\Precos"
schtasks /Delete /F /TN "RadarDePreco\Descobrir"
schtasks /Delete /F /TN "RadarDePreco\ReservaLocal" >nul 2>&1
schtasks /Delete /F /TN "RadarDePreco\ReservaLocalNoite" >nul 2>&1
echo Motor local desligado.
pause
