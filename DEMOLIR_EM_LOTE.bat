@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo  2/2 - Demolidor Automatico com Leitura OCR do Nome da Firma
echo ============================================================
python -c "import cv2, mss, numpy, rapidocr_onnxruntime" >nul 2>&1
if errorlevel 1 (
    echo Instalando leitor OCR de nomes e visao computacional ^(rapidocr-onnxruntime + opencv + mss^)...
    pip install rapidocr-onnxruntime opencv-python-headless mss numpy pyautogui
)
python main.py --demolir-lote --live
echo.
pause
