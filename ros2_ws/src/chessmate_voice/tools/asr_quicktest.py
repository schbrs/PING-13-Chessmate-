"""Quick French ASR test, no ROS: python3 asr_quicktest.py [model] [seconds]
Press Enter, speak French, read the transcription and the time it took."""
import sys
import time

import sounddevice as sd
from faster_whisper import WhisperModel

SR = 16000
MODEL = sys.argv[1] if len(sys.argv) > 1 else "small"
SECONDS = float(sys.argv[2]) if len(sys.argv) > 2 else 5.0

t0 = time.monotonic()
model = WhisperModel(MODEL, device="cpu", compute_type="int8")
print(f"model '{MODEL}' loaded in {time.monotonic() - t0:.1f} s")

while True:
    input(f"\n[Entrée] puis parle pendant {SECONDS:.0f} s... ")
    audio = sd.rec(int(SECONDS * SR), samplerate=SR, channels=1, dtype="float32")
    sd.wait()
    t0 = time.monotonic()
    segments, _ = model.transcribe(audio[:, 0], language="fr", beam_size=5,
                                   condition_on_previous_text=False)
    text = " ".join(s.text.strip() for s in segments)   # transcription really runs here
    print(f"[{time.monotonic() - t0:.2f} s] {text}")
