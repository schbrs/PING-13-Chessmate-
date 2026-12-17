"""French ASR evaluation: python3 eval_asr.py phrases_fr.csv dataset/ [model]
Transcribes every recorded wav and reports the word error rate (WER) per speaker/condition
and per phrase category, the share of phrases understood perfectly, and the ASR time."""
import collections
import csv
import glob
import os
import statistics
import sys
import time
import wave

import numpy as np
from faster_whisper import WhisperModel

from chessmate_voice.filters import is_hallucination
from chessmate_voice.metrics import normalize, word_errors

phrases_csv, dataset = sys.argv[1:3]
model_name = sys.argv[3] if len(sys.argv) > 3 else "small"
model = WhisperModel(model_name, device="cpu", compute_type="int8")
phrases = {r["id"]: r for r in csv.DictReader(open(phrases_csv, encoding="utf-8"))}

# key -> [word errors, reference words, perfect phrases, phrases]
stats = collections.defaultdict(lambda: [0, 0, 0, 0])
times, rows = [], []
for path in sorted(glob.glob(os.path.join(dataset, "*", "*.wav"))):
    group = os.path.basename(os.path.dirname(path))            # e.g. "thomas_quiet"
    row = phrases[os.path.splitext(os.path.basename(path))[0]]
    with wave.open(path) as w:
        audio = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    t0 = time.monotonic()
    segments, _ = model.transcribe(audio, language="fr", beam_size=5,
                                   condition_on_previous_text=False)
    hyp = " ".join(s.text.strip() for s in segments)
    times.append(time.monotonic() - t0)
    if is_hallucination(hyp):
        hyp = ""
    errors, n = word_errors(row["text"], hyp)
    perfect = normalize(row["text"]) == normalize(hyp)
    for key in (f"group:{group}", f"category:{row['category']}", "ALL"):
        s = stats[key]
        s[0] += errors
        s[1] += n
        s[2] += perfect
        s[3] += 1
    rows.append((errors / max(n, 1), group, row["id"], row["text"], hyp))

print(f"model: {model_name}\n")
print(f"{'':26s} {'phrases':>7s} {'WER':>7s} {'perfect':>8s}")
for key in sorted(stats, key=lambda k: (k == "ALL", k)):
    e, n, ok, total = stats[key]
    print(f"{key:26s} {total:7d} {100 * e / max(n, 1):6.1f}% {100 * ok / total:7.1f}%")
print(f"\nASR time per phrase: median {statistics.median(times):.2f} s, max {max(times):.2f} s")

print("\nWorst phrases:")
for w, group, pid, ref, hyp in sorted(rows, reverse=True)[:15]:
    if w == 0:
        break
    print(f"  {w:5.0%}  {group}/{pid}: said «{ref}»  heard «{hyp}»")
