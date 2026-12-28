@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -c "import pyautogui" >nul 2>&1
if errorlevel 1 (
    pip install pyautogui
)
python main.py --calibrar
pause
