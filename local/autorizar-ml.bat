@echo off
chcp 65001 >nul
rem Radar de Preco: autoriza o app com a sua conta do Mercado Livre (uma vez so) e testa.
cd /d "%~dp0.."
python scripts\autorizar_ml.py
pause
