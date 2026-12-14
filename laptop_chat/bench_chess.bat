@echo off
rem Chess commentator benchmark on Windows. All arguments are passed on unchanged, e.g.:
rem   bench_chess.bat --limit 5
rem   bench_chess.bat --models mistral-small3.2:24b,ministral-3:8b
rem   bench_chess.bat --models ministral-3:8b --also-load mistral-small3.2:24b
setlocal
cd /d "%~dp0"
set "PY=%USERPROFILE%\chessmate_venv_win\Scripts\python.exe"
if not exist "%PY%" (
    echo No Python environment: run setup_windows.bat first.
    exit /b 1
)
"%PY%" -m chess_game.bench %*
exit /b %errorlevel%
