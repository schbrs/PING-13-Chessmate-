"""CV06 evaluation: python3 eval_asr.py phrases.csv dataset/ [model]
Runs Whisper + the French parser on every recorded wav and prints accuracy per phrase type."""
import collections
import csv
import glob
import os
import statistics
import sys
import time
import wave

import chess
import numpy as np
from faster_whisper import WhisperModel

from chessmate_voice.french_chess import classify
from chessmate_voice.vocab import CHESS_PROMPT

phrases_csv, dataset = sys.argv[1:3]
model = WhisperModel(sys.argv[3] if len(sys.argv) > 3 else "small", device="cpu", compute_type="int8")
phrases = {r["id"]: r for r in csv.DictReader(open(phrases_csv, encoding="utf-8"))}

ok, total, times, errors = collections.Counter(), collections.Counter(), [], []
for path in sorted(glob.glob(os.path.join(dataset, "*", "*.wav"))):
    row = phrases[os.path.splitext(os.path.basename(path))[0]]
    with wave.open(path) as w:
        audio = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    t0 = time.monotonic()
    segments, _ = model.transcribe(audio, language="fr", beam_size=5, initial_prompt=CHESS_PROMPT,
                                   condition_on_previous_text=False)
    text = " ".join(s.text.strip() for s in segments)
    times.append(time.monotonic() - t0)
    got = classify(text, chess.Board(row["fen"] or chess.STARTING_FEN))
    exp_type = row["expected_type"]
    good = got["type"] == exp_type and (exp_type != "move" or got.get("uci") == row["expected_uci"])
    if exp_type == "command":
        good = good and got.get("name") == row["expected_uci"]   # command name in that column
    total[exp_type] += 1
    ok[exp_type] += good
    if not good:
        errors.append(f"{path}: said «{row['text']}» heard «{text}» -> {got}")

for t in total:
    print(f"{t:8s} {ok[t]:3d}/{total[t]:3d}  = {100 * ok[t] / total[t]:5.1f} %")
print(f"ASR time: median {statistics.median(times):.2f} s, max {max(times):.2f} s")
print("\nErrors:\n" + "\n".join(errors))
