# CHESSMATE : test du jeu + LLM sur un PC Windows sans ROS (voir docs/tests/GAME_TEST_PC_WINDOWS.md).
#
#   .\tests_game\test_game_windows.ps1                  vérifications + tests unitaires + partie (ministral-3:3b)
#   .\tests_game\test_game_windows.ps1 -Step check      vérifications seulement
#   .\tests_game\test_game_windows.ps1 -Step unit       tests unitaires seulement (niveau 1)
#   .\tests_game\test_game_windows.ps1 -Step game       partie seulement (niveau 3)
#   .\tests_game\test_game_windows.ps1 -Model ministral-3:8b -Cooldown 10
#
# Si l'exécution des scripts est bloquée :
#   powershell -ExecutionPolicy Bypass -File .\tests_game\test_game_windows.ps1

param(
    [ValidateSet("all", "check", "unit", "game")] [string]$Step = "all",
    [string]$Model = "ministral-3:3b",
    [string]$OllamaHost = "",
    [double]$Cooldown = -1,
    [switch]$NoEngineTests
)

$ErrorActionPreference = "Stop"
$Repo = Split-Path -Parent $PSScriptRoot
Set-Location $Repo
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONDONTWRITEBYTECODE = "1"

function Write-Step($text) { Write-Host "`n=== $text ===" -ForegroundColor Cyan }
function Write-Ok($text)   { Write-Host "  OK  $text" -ForegroundColor Green }
function Write-Bad($text)  { Write-Host "  !!  $text" -ForegroundColor Yellow }

# --- Stockfish : $env:STOCKFISH_PATH, sinon l'exe extrait de la branche motor dans $HOME\stockfish ---
$DefaultStockfish = Join-Path $HOME "stockfish\CHESSMATE\stockfish\stockfish-windows-x86-64-universal.exe"
if (-not $env:STOCKFISH_PATH -and (Test-Path $DefaultStockfish)) { $env:STOCKFISH_PATH = $DefaultStockfish }

function Test-Setup {
    Write-Step "Vérifications"
    $ok = $true
    $python = Get-Command python -ErrorAction SilentlyContinue
    if ($python) {
        Write-Ok ("Python : " + (python --version 2>&1))
        python -c "import tkinter" 2>$null
        if ($LASTEXITCODE -eq 0) { Write-Ok "tkinter" } else { Write-Bad "tkinter manquant"; $ok = $false }
    } else { Write-Bad "python introuvable"; $ok = $false }

    foreach ($path in "CHESSMATE\chessmate.py", "CHESSMATE\vendor\chess\__init__.py",
                      "ros2_ws\src\chessmate_game\chessmate_game\analyzer.py",
                      "ros2_ws\src\chessmate_llm\chessmate_llm\chat_session.py") {
        if (Test-Path $path) { Write-Ok $path } else { Write-Bad "$path manquant"; $ok = $false }
    }

    if ($env:STOCKFISH_PATH -and (Test-Path $env:STOCKFISH_PATH)) {
        Write-Ok "Stockfish : $env:STOCKFISH_PATH"
    } else {
        Write-Bad "Stockfish introuvable. Extraire l'exe de la branche motor (hors du dépôt) :"
        Write-Host '      New-Item -ItemType Directory -Force "$HOME\stockfish" | Out-Null'
        Write-Host '      git archive --output "$HOME\stockfish\stockfish.tar" motor CHESSMATE/stockfish/stockfish-windows-x86-64-universal.exe'
        Write-Host '      tar -xf "$HOME\stockfish\stockfish.tar" -C "$HOME\stockfish"'
        $ok = $false
    }

    $base = if ($OllamaHost) { $OllamaHost } elseif ($env:CHESSMATE_OLLAMA_HOST) { $env:CHESSMATE_OLLAMA_HOST } else { "http://localhost:11434" }
    try {
        $models = (Invoke-RestMethod "$base/api/tags" -TimeoutSec 5).models.name
        Write-Ok "Ollama joignable ($base)"
        if ($models -contains $Model) { Write-Ok "Modèle $Model présent" }
        else { Write-Bad "Modèle $Model absent : ollama pull $Model"; $ok = $false }
    } catch {
        Write-Bad "Ollama injoignable sur $base (lancer l'application Ollama)"
        $ok = $false
    }
    return $ok
}

function Invoke-UnitTests {
    Write-Step "Niveau 1 : tests unitaires (chessmate_game, chessmate_llm)"
    if ($NoEngineTests) { $saved = $env:STOCKFISH_PATH; $env:STOCKFISH_PATH = "C:\absent\stockfish.exe" }
    python -B -m unittest discover -s ros2_ws\src\chessmate_game\test -v
    $game = $LASTEXITCODE
    python -B -m unittest discover -s ros2_ws\src\chessmate_llm\test -v
    $llm = $LASTEXITCODE
    if ($NoEngineTests) { $env:STOCKFISH_PATH = $saved }
    if ($game -ne 0 -or $llm -ne 0) { Write-Bad "Des tests ont échoué"; return $false }
    Write-Ok "Tous les tests passent"
    return $true
}

function Start-Game {
    Write-Step "Niveau 3 : partie virtuelle avec $Model"
    $gameArgs = @("-B", "CHESSMATE\chessmate.py", "--llm", "--model", $Model)
    if ($OllamaHost) { $gameArgs += @("--host", $OllamaHost) }
    if ($Cooldown -ge 0) { $gameArgs += @("--cooldown", "$Cooldown") }
    Write-Host "  python $($gameArgs -join ' ')"
    Write-Host "  (le journal s'affiche ici et dans le panneau de droite ; fermer la fenêtre pour finir)"
    python @gameArgs
}

switch ($Step) {
    "check" { [void](Test-Setup) }
    "unit"  { if (-not (Invoke-UnitTests)) { exit 1 } }
    "game"  { Start-Game }
    "all"   {
        if (-not (Test-Setup)) { Write-Bad "Corriger les points ci-dessus, puis relancer."; exit 1 }
        if (-not (Invoke-UnitTests)) { exit 1 }
        Start-Game
    }
}
