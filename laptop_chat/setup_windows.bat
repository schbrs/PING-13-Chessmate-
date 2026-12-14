@echo off
rem One-time setup of the chess game on a Windows PC (no voice part).
rem   setup_windows.bat [ollama-model]          default model: mistral-small3.2:24b
rem Needs: Python 3.11+ (python.org, "Add to PATH" ticked), Git, Ollama for Windows (ollama.com/download).
rem Like setup_alienware.sh, each step is skipped when it is already done.
setlocal
cd /d "%~dp0"
set "VENV=%USERPROFILE%\chessmate_venv_win"
set "MODEL=%~1"
if "%MODEL%"=="" set "MODEL=mistral-small3.2:24b"
set "SF_DIR=%~dp0chess_game\bin"
set "SF_EXE=%SF_DIR%\stockfish.exe"
set "SF_IN_GIT=CHESSMATE/stockfish/stockfish-windows-x86-64-universal.exe"

echo == 1/4 Python
where python >nul 2>nul || (echo Python is missing: install it from python.org, tick "Add python.exe to PATH". & exit /b 1)
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" || (echo Python 3.11 or newer is needed. & exit /b 1)
python -c "import tkinter" || (echo Tkinter is missing: reinstall Python with "tcl/tk and IDLE" ticked. & exit /b 1)

echo == 2/4 Python environment in %VENV%
if exist "%VENV%\Scripts\python.exe" (
    "%VENV%\Scripts\python.exe" -c "import chess, pytest" 2>nul && (echo already installed, skipped) && goto stockfish
)
python -m venv "%VENV%" || exit /b 1
"%VENV%\Scripts\python.exe" -m pip install --upgrade pip
"%VENV%\Scripts\python.exe" -m pip install -r requirements-chess.txt || exit /b 1

:stockfish
echo == 3/4 Stockfish in chess_game\bin
if exist "%SF_EXE%" (
    echo already there, skipped
    goto ollama
)
rem The team's prototype (git branch "motor") contains the official Stockfish 19 for Windows.
git fetch origin motor || (echo Could not fetch the "motor" branch. Copy a Stockfish .exe to %SF_EXE% by hand. & exit /b 1)
if not exist "%SF_DIR%" mkdir "%SF_DIR%"
rem cmd's ">" copies the bytes unchanged (PowerShell 5's ">" would corrupt the .exe).
git show "origin/motor:%SF_IN_GIT%" > "%SF_EXE%" || (del "%SF_EXE%" 2>nul & exit /b 1)
echo Stockfish copied to %SF_EXE% (ignored by git)

:ollama
echo == 4/4 Ollama and the LLM (%MODEL%)
where ollama >nul 2>nul || (echo Ollama is missing: install it from https://ollama.com/download then rerun. & exit /b 1)
ollama list | findstr /b /c:"%MODEL% " >nul && (echo %MODEL% already downloaded, skipped) && goto done
ollama pull %MODEL% || exit /b 1

:done
echo.
echo Done. Play:              run_chess.bat
echo Benchmark:               bench_chess.bat --limit 5
endlocal
