@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo  2/2 - Demolidor Automatico em Lote (Capitalism Lab)
echo ============================================================
python -c "import pyautogui" >nul 2>&1
if errorlevel 1 (
    echo Instalando PyAutoGUI para controlar os cliques no jogo...
    pip install pyautogui
)
python main.py --demolir-lote --live
echo.
pause
