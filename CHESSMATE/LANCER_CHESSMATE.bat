@echo off
setlocal
cd /d "%~dp0"
where py.exe >nul 2>nul
if not errorlevel 1 (
    py -3 -c "import sys, tkinter; assert sys.version_info >= (3, 10)" >nul 2>nul
    if not errorlevel 1 (
        py -3 "%~dp0chessmate.py"
        goto finished
    )
)
where python.exe >nul 2>nul
if not errorlevel 1 (
    python -c "import sys, tkinter; assert sys.version_info >= (3, 10)" >nul 2>nul
    if not errorlevel 1 (
        python "%~dp0chessmate.py"
        goto finished
    )
)
echo Python 3.10 ou plus recent avec Tkinter est necessaire.
echo Installez Python depuis https://www.python.org/downloads/windows/
echo puis relancez ce fichier.
pause
exit /b 1
:finished
if errorlevel 1 pause
endlocal
