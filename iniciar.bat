@echo off
cd /d "%~dp0"
title Local Tatooine
echo.
echo   Iniciando Local Tatooine...
echo   O navegador vai abrir sozinho em http://localhost:8000
echo   Para encerrar, feche esta janela.
echo.
start "" powershell -WindowStyle Hidden -Command "Start-Sleep -Seconds 3; Start-Process 'http://localhost:8000'"
python app.py
echo.
echo   Local Tatooine encerrado.
pause
