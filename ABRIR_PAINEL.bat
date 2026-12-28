@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo  1/2 - Lendo seu save do Capitalism Lab (Insight) e abrindo painel...
echo ============================================================
python main.py --insight --abrir-painel
if errorlevel 1 (
    echo.
    echo [ERRO] Nao foi possivel ler o Insight automaticamente.
    pause
    exit /b 1
)
echo.
echo Painel aberto no navegador!
echo Marque/desmarque as empresas que sairam do planejamento e clique em "Baixar fila_demolicao.json".
echo Depois, de dois cliques em DEMOLIR_EM_LOTE.bat para demolir todas de uma vez no jogo.
pause
