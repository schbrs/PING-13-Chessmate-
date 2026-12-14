@echo off
rem Chess game with Chessmate's comments, on Windows. All arguments are passed on, e.g.:
rem   run_chess.bat                                          models of chess_config.toml
rem   run_chess.bat --commentator-model ministral-3:8b       small commentator
rem   run_chess.bat --no-llm                                 just play against Stockfish
rem The benchmark has its own script: bench_chess.bat
setlocal
cd /d "%~dp0"
set "PY=%USERPROFILE%\chessmate_venv_win\Scripts\python.exe"
if not exist "%PY%" (
    echo No Python environment: run setup_windows.bat first.
    exit /b 1
)
"%PY%" -m chess_game %*
exit /b %errorlevel%
