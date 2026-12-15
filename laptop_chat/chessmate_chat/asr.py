"""Speech recognition with faster-whisper on the laptop GPU (falls back to the CPU)."""
from __future__ import annotations

import time
from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:             # only for the type hints: numpy and Whisper load when needed
    import numpy as np
    from faster_whisper.transcribe import Segment

# On silence or noise, Whisper (French) sometimes "hears" subtitle credits from its
# training data. These texts are never real speech: drop them.
HALLUCINATIONS = (
    "amara.org", "sous-titres", "sous-titrage", "merci d'avoir regardé",
    "abonnez-vous", "merci de votre attention",
)


def is_hallucination(text: str) -> bool:
    t = text.lower()
    return any(h in t for h in HALLUCINATIONS)


class Transcriber:
    def __init__(self, model: str = "large-v3", device: str = "cuda", compute_type: str = "float16",
                 language: str = "fr", beam_size: int = 5, initial_prompt: str = "",
                 max_no_speech_prob: float = 0.6, log: Callable[[str], object] = print) -> None:
        self.language = language
        self.beam_size = beam_size
        self.initial_prompt = initial_prompt or None
        self.max_no_speech = max_no_speech_prob
        self.log = log
        try:
            self._load(model, device, compute_type)
        except Exception as e:  # noqa: BLE001 - any CUDA/driver problem: keep working on CPU
            if device == "cpu":
                raise
            log(f"Whisper could not start on {device} ({e}). Falling back to the CPU: "
                "it works, but slower. See README > Troubleshooting.")
            self._load(model, "cpu", "int8")

    def _load(self, model: str, device: str, compute_type: str) -> None:
        import numpy as np
        from faster_whisper import WhisperModel

        t0 = time.monotonic()
        self.model = WhisperModel(model, device=device, compute_type=compute_type)
        # A first transcription loads the GPU kernels; CUDA problems show up here, not above.
        self._run(np.zeros(16000, dtype=np.float32))
        self.device = device
        self.log(f"Whisper '{model}' ready on {device}/{compute_type} "
                 f"({time.monotonic() - t0:.1f} s)")

    def _run(self, audio: np.ndarray) -> list[Segment]:
        segments, _ = self.model.transcribe(
            audio, language=self.language, beam_size=self.beam_size, temperature=0.0,
            initial_prompt=self.initial_prompt, condition_on_previous_text=False,
            vad_filter=False)
        return list(segments)   # the generator is lazy: transcription really happens here

    def transcribe(self, pcm: bytes) -> tuple[str, float, float]:
        """16 kHz mono int16 PCM -> (text, confidence 0-1, seconds spent). Text may be ''."""
        import numpy as np

        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        t0 = time.monotonic()
        segments = [s for s in self._run(audio) if s.no_speech_prob < self.max_no_speech]
        elapsed = time.monotonic() - t0
        text = " ".join(s.text.strip() for s in segments).strip()
        if not text or is_hallucination(text):
            return "", 0.0, elapsed
        confidence = float(np.exp(np.mean([s.avg_logprob for s in segments])))
        return text, confidence, elapsed
