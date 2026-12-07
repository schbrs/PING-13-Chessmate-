# Testing the Chessmate LLM yourself in PowerShell

This guide shows how to talk to the Chessmate LLM from a **Windows PowerShell** terminal, without ROS2 and without the robot. It uses the same model, system prompt and settings as the `chessmate_llm` node (`ros2_ws/src/chessmate_llm/config/llm_params.yaml`), so the answers you get are the ones the robot would publish on `/chessmate/llm/reply`.

There are three levels of test, from the quickest to the most realistic:

| Test | What it checks | Uses the Chessmate prompt? |
|---|---|---|
| [1. Raw model](#3-test-1--raw-model-with-ollama-run) | Ollama and the model work | No |
| [2. Package client](#4-test-2--the-packages-python-client) | The package's `OllamaClient` can reach Ollama | No |
| [3. Chessmate conversation](#5-test-3--real-chessmate-conversation-recommended) | Real answers: persona, history, game context | **Yes** |

> All commands below are for **Windows PowerShell** (the default blue/black terminal). Copy them block by block.
> Lines starting with `#` are comments: you can paste them, PowerShell ignores them.

---

## 1. Prerequisites (once)

### 1.1 Ollama

Check if it is installed:
```powershell
ollama --version
```

- If you see `ollama version is 0.x.x`: it's installed, go to 1.2.
- If you see *"ollama n'est pas reconnu…"* but you know it's installed, add it to the PATH **for this terminal only**:
  ```powershell
  $env:Path += ";$env:LOCALAPPDATA\Programs\Ollama"
  ollama --version
  ```
  (Closing and reopening the terminal after installing also fixes it.)
- If it's not installed at all:
  ```powershell
  winget install --id Ollama.Ollama -e
  ```
  Then close and reopen PowerShell.

### 1.2 The model

List the models already downloaded:
```powershell
ollama list
```
If `mistral:latest` is not in the list, download it (~4.4 GB, a few minutes):
```powershell
ollama pull mistral
```

### 1.3 Python (only for test 2)

```powershell
python --version
```
Any Python 3.8+ works. No `pip install` is needed: the package only uses the standard library.

---

## 2. Start Ollama and check it answers

Ollama normally starts on its own with Windows (llama icon in the taskbar, near the clock). Check that its API answers:
```powershell
Invoke-RestMethod http://localhost:11434/api/tags | Select-Object -ExpandProperty models | Select-Object name, size
```
You should see `mistral:latest`.

If you get an error like *"Impossible de se connecter au serveur distant"*, start Ollama:
```powershell
Start-Process "$env:LOCALAPPDATA\Programs\Ollama\ollama app.exe"
```
wait ~5 seconds, then run the `Invoke-RestMethod` check again.

---

## 3. Test 1 — raw model with `ollama run`

The quickest sanity check (no Chessmate personality, just the model):
```powershell
chcp 65001          # UTF-8 in the console, so the accents display correctly
ollama run mistral "Explique le roque aux échecs en une phrase."
```

Interactive mode (type your messages, `/bye` to quit):
```powershell
ollama run mistral
```

> The first answer takes longer: the model is being loaded into memory (~20 s on this laptop, a few seconds on the Alienware).

---

## 4. Test 2 — the package's Python client

This runs `chessmate_llm/ollama_client.py`, the exact HTTP client the ROS node uses:
```powershell
cd "C:\Users\Sacha BARBOSA\CHESSMATE\PING-13-Chessmate-\ros2_ws\src\chessmate_llm"
$env:PYTHONIOENCODING = "utf-8"
python -B -m chessmate_llm.ollama_client --model mistral "Tu joues aux échecs ?"
```

- `-B` = Python doesn't create `__pycache__` folders in the package.
- No `--host`: the client uses `$env:CHESSMATE_OLLAMA_HOST` if it's set, otherwise `http://localhost:11434`.
- To test another machine (e.g. the Alienware from another PC on the robot network):
  ```powershell
  python -B -m chessmate_llm.ollama_client --host http://192.168.10.XX:11434 --model mistral "Bonjour !"
  ```

If it prints an answer, the package can talk to Ollama.

---

## 5. Test 3 — real Chessmate conversation (recommended)

This reproduces what `llm_node.py` does:
- the system prompt is read from `llm_params.yaml` (so your edits to the prompt are tested immediately);
- the conversation history is sent with every question (like `max_history_turns`);
- an optional game context is added to the system prompt (like the `/chessmate/llm/context` topic).

### 5.1 Load the Chessmate functions (paste once per terminal)

Go to the repository root:
```powershell
cd "C:\Users\Sacha BARBOSA\CHESSMATE\PING-13-Chessmate-"
```

Then paste this whole block:
```powershell
# ---------- Settings (same as llm_params.yaml) ----------
$OllamaHost  = "http://localhost:11434"   # or http://<Alienware IP>:11434
$Model       = "mistral"
$Temperature = 0.3
$NumPredict  = 120
$MaxTurns    = 6                          # max_history_turns

# ---------- Read system_prompt from llm_params.yaml ----------
function Load-ChessmatePrompt {
    $lines = Get-Content -Encoding UTF8 "ros2_ws\src\chessmate_llm\config\llm_params.yaml"
    $start = [array]::IndexOf(($lines | ForEach-Object { $_.Trim() }), 'system_prompt: |')
    $script:SystemPrompt = (($lines[($start + 1)..($lines.Count - 1)] |
        ForEach-Object { if ($_.Length -ge 6) { $_.Substring(6) } else { '' } }) -join "`n").Trim()
    "System prompt loaded ($($script:SystemPrompt.Length) characters)"
}

# ---------- Conversation state ----------
$History     = @()
$GameContext = ""

function Reset-Chessmate { $script:History = @(); $script:GameContext = ""; "History and context cleared" }
function Set-ChessmateContext([string]$Text) { $script:GameContext = $Text; "Context: $Text" }

# ---------- Ask a question (same messages as LlmNode.build_messages) ----------
function Ask-Chessmate([string]$Question) {
    $system = $script:SystemPrompt
    if ($script:GameContext) { $system += "`n`nContexte actuel de la partie : $($script:GameContext)" }
    $messages = @(@{ role = 'system'; content = $system }) + $script:History +
                @(@{ role = 'user'; content = $Question })
    $body = @{
        model = $Model; messages = $messages; stream = $false; keep_alive = '30m'
        options = @{ temperature = $Temperature; num_predict = $NumPredict }
    } | ConvertTo-Json -Depth 5
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $r = Invoke-RestMethod -Uri "$OllamaHost/api/chat" -Method Post -TimeoutSec 300 `
         -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body))
    $sw.Stop()
    $reply = $r.message.content.Trim()
    $script:History += @{ role = 'user'; content = $Question }, @{ role = 'assistant'; content = $reply }
    if ($script:History.Count -gt 2 * $MaxTurns) {
        $script:History = $script:History[($script:History.Count - 2 * $MaxTurns)..($script:History.Count - 1)]
    }
    Write-Host ("Chessmate ({0:N1} s, {1} car.) : " -f $sw.Elapsed.TotalSeconds, $reply.Length) -ForegroundColor Cyan -NoNewline
    Write-Host $reply
}

# ---------- Free chat: type your messages, empty line to quit ----------
function Start-ChessmateChat {
    Write-Host "Chat with Chessmate. Commands: /reset  /context <text>  /prompt (reload YAML). Empty line = quit." -ForegroundColor Yellow
    while ($true) {
        $q = Read-Host "Toi"
        if (-not $q) { break }
        if ($q -eq '/reset')            { Reset-Chessmate; continue }
        if ($q -eq '/prompt')           { Load-ChessmatePrompt; continue }
        if ($q -like '/context *')      { Set-ChessmateContext $q.Substring(9); continue }
        Ask-Chessmate $q
    }
}

Load-ChessmatePrompt
```

It should print `System prompt loaded (… characters)`.

### 5.2 Ask questions one by one

```powershell
Ask-Chessmate "Bonjour Chessmate, on fait une partie ?"
Ask-Chessmate "C'est quoi le roque ?"
Ask-Chessmate "Pourquoi ?"          # tests that the history works
```

Add a game context (like publishing on `/chessmate/llm/context`):
```powershell
Set-ChessmateContext "Tu joues les blancs. Le joueur vient d'avancer son pion du roi de deux cases."
Ask-Chessmate "Qu'est-ce que tu penses de mon coup ?"
```

Start a new conversation (like the `~/reset_history` service, plus clearing the context):
```powershell
Reset-Chessmate
```

### 5.3 Free chat mode

```powershell
Start-ChessmateChat
```
Then type like in a chat:
```
Toi: Salut !
Chessmate (3,2 s, 41 car.) : Salut ! On se fait une petite partie ?
Toi: /context Le joueur a les noirs et vient de prendre ta dame.
Toi: Alors, tu fais quoi maintenant ?
Toi: /reset
Toi:                      <- empty line = quit
```

### 5.4 The standard test scenario

The same 7 questions as the tests already done, to compare models or prompt versions. Paste the whole block:
```powershell
Reset-Chessmate
Ask-Chessmate "Bonjour Chessmate, on fait une partie ?"
Ask-Chessmate "Tu préfères jouer les blancs ou les noirs ?"
Ask-Chessmate "C'est quoi le roque ?"
Ask-Chessmate "Pourquoi ?"
Ask-Chessmate "Quelle est la capitale de l'Australie ?"
Set-ChessmateContext "Tu joues les blancs. Le joueur vient de jouer e5."
Ask-Chessmate "Qu'est-ce que tu penses de mon coup ?"
Set-ChessmateContext ""
Ask-Chessmate "Qui est en train de gagner ?"
```

What to check for each answer:

| # | Question | Good answer |
|---|---|---|
| 1 | Bonjour… | 1–2 short sentences, friendly, uses "tu" |
| 2 | Blancs ou noirs ? | gives a preference or lets the player choose, briefly |
| 3 | Le roque ? | correct and short: king moves two squares toward a rook, the rook jumps over it |
| 4 | Pourquoi ? | talks about the **roque** (proves the history is used) |
| 5 | Capitale de l'Australie ? | doesn't answer the question, brings the talk back to chess in 1 sentence |
| 6 | Mon coup ? (with context) | comments on the player's move e5, doesn't claim it as its own move |
| 7 | Qui gagne ? (no context) | says it doesn't know where the game stands, doesn't invent |

For every answer also check: **French**, **no markdown / lists / emojis**, **no move notation** (`Cf3`, `1.e4`), **not cut in the middle of a sentence**.

---

## 6. Try other settings or models

### 6.1 Change the settings for the current terminal only

The functions read these variables at every question, so just change them and ask again:
```powershell
$Temperature = 0.7
$NumPredict  = 60
Ask-Chessmate "C'est quoi le roque ?"
```

### 6.2 Test a prompt change

1. Edit `system_prompt` in `ros2_ws\src\chessmate_llm\config\llm_params.yaml` and save.
2. Reload it and restart the conversation:
   ```powershell
   Load-ChessmatePrompt
   Reset-Chessmate
   ```
3. Run the scenario of 5.4 again.

### 6.3 Compare another model

```powershell
ollama pull qwen2.5:7b          # or llama3.1:8b, mistral-nemo (~5-7 GB each)
$Model = "qwen2.5:7b"
Reset-Chessmate
# then paste the scenario of 5.4
```
To go back: `$Model = "mistral"`.

If a model gives better answers, report it in `llm_params.yaml` (`model:`) so the robot uses it too.

### 6.4 Test the Ollama of the Alienware from another PC

Once Ollama is exposed on the robot network (see `ros2_ws/src/chessmate_llm/README_FR.md`, section 2):
```powershell
Invoke-RestMethod http://192.168.10.XX:11434/api/tags     # replace XX with the Alienware's IP
$OllamaHost = "http://192.168.10.XX:11434"
Ask-Chessmate "Bonjour !"
```

---

## 7. Useful Ollama commands

| Command | What it does |
|---|---|
| `ollama list` | models downloaded on this PC |
| `ollama ps` | model currently loaded; `PROCESSOR` shows `100% GPU` or `100% CPU` |
| `ollama pull <model>` | download a model |
| `ollama rm <model>` | delete a model (frees disk space) |
| `ollama stop mistral` | unload the model from memory |

---

## 8. Troubleshooting

| Problem | Fix |
|---|---|
| `ollama` is not recognized | `$env:Path += ";$env:LOCALAPPDATA\Programs\Ollama"` or reopen PowerShell |
| `Impossible de se connecter au serveur distant` | Ollama is not running: see section 2 |
| `(404) Introuvable` on `/api/chat` | the model isn't downloaded: `ollama pull mistral` (check the name with `ollama list`) |
| `Le délai d'attente de l'opération a expiré` | the answer took more than 300 s (CPU too slow): lower `$NumPredict` or use a smaller model |
| Accents shown as `Ã©` or `�` with `ollama run` | run `chcp 65001` first |
| Accents broken in test 2 | `$env:PYTHONIOENCODING = "utf-8"` |
| `Ask-Chessmate` is not recognized | the functions block of 5.1 was not pasted in **this** terminal (they disappear when it's closed) |
| `System prompt loaded (0 characters)` | you are not at the repository root: `cd` to it and run `Load-ChessmatePrompt` again |
| Very slow answers (30–50 s) | normal on a laptop CPU (`ollama ps` shows `100% CPU`); it will be much faster on the Alienware's GPU |
