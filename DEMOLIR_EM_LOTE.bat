@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo  2/2 - Demolidor Automatico por Visao Computacional (Sem Calibracao)
echo ============================================================
python -c "import cv2, mss, numpy" >nul 2>&1
if errorlevel 1 (
    echo Instalando visao computacional ^(opencv-python-headless + mss^)...
    pip install opencv-python-headless mss numpy pyautogui
)
python main.py --demolir-lote --live
echo.
pause
