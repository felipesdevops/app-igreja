@echo off
setlocal
cd /d %~dp0

where python >nul 2>nul
if errorlevel 1 (
    echo Python nao foi encontrado no PATH.
    echo Instale o Python 3.11+ e marque a opcao "Add Python to PATH".
    pause
    exit /b 1
)

if not exist .venv (
    python -m venv .venv
    if errorlevel 1 goto :error
)

call .venv\Scripts\activate.bat
if errorlevel 1 goto :error

python -m pip install --upgrade pip
if errorlevel 1 goto :error

pip install -r requirements.txt
if errorlevel 1 goto :error

pip install pyinstaller
if errorlevel 1 goto :error

pyinstaller --clean app.spec
if errorlevel 1 goto :error

echo.
echo Build finalizado. O executavel esta em dist\app\app.exe
pause
endlocal
exit /b 0

:error
echo.
echo O build falhou. Revise as mensagens acima.
pause
endlocal
exit /b 1
