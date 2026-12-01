"""Record the CV06 test set: python3 record_dataset.py phrases.csv dataset/ <speaker> [quiet|noisy]
phrases.csv columns: id,fen,text,expected_type,expected_uci  (fen empty = start position)"""
import csv
import os
import sys
import wave

import sounddevice as sd

SR, SECONDS = 16000, 4.0
phrases_csv, out_root, speaker = sys.argv[1:4]
condition = sys.argv[4] if len(sys.argv) > 4 else "quiet"
out_dir = os.path.join(out_root, f"{speaker}_{condition}")
os.makedirs(out_dir, exist_ok=True)

with open(phrases_csv, encoding="utf-8") as f:
    for row in csv.DictReader(f):
        path = os.path.join(out_dir, f"{row['id']}.wav")
        if os.path.exists(path):
            continue                                   # resume an interrupted session
        input(f"\n[{row['id']}] Dis : « {row['text']} »   ([Entrée] pour enregistrer)")
        audio = sd.rec(int(SECONDS * SR), samplerate=SR, channels=1, dtype="int16")
        sd.wait()
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(audio.tobytes())
        print("  saved", path)
