"""Step 2 smoke test, no ROS: python3 asr_quicktest.py [model] [seconds]
Press Enter, speak, read the transcription and the time it took."""
import sys
import time

import sounddevice as sd
from faster_whisper import WhisperModel

SR = 16000
MODEL = sys.argv[1] if len(sys.argv) > 1 else "small"
SECONDS = float(sys.argv[2]) if len(sys.argv) > 2 else 4.0
PROMPT = "Partie d'échecs. Cavalier f3, fou c4, dame d1, pion e4, petit roque, échec."

t0 = time.monotonic()
model = WhisperModel(MODEL, device="cpu", compute_type="int8")
print(f"model '{MODEL}' loaded in {time.monotonic() - t0:.1f} s")

while True:
    input(f"\n[Entrée] puis parle pendant {SECONDS:.0f} s... ")
    audio = sd.rec(int(SECONDS * SR), samplerate=SR, channels=1, dtype="float32")
    sd.wait()
    t0 = time.monotonic()
    segments, _ = model.transcribe(audio[:, 0], language="fr", beam_size=5, initial_prompt=PROMPT)
    text = " ".join(s.text.strip() for s in segments)   # transcription really runs here
    print(f"[{time.monotonic() - t0:.2f} s] {text}")
