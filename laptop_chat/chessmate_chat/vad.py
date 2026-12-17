"""Cuts a 16 kHz mono int16 audio stream into utterances with WebRTC VAD.

Same logic as ros2_ws/src/chessmate_voice/chessmate_voice/vad.py, kept here so the
laptop program does not depend on ROS.
"""
from __future__ import annotations

import collections

import webrtcvad

SAMPLE_RATE = 16000
FRAME_MS = 30                                          # webrtcvad accepts 10, 20 or 30 ms
FRAME_BYTES = SAMPLE_RATE * FRAME_MS // 1000 * 2       # 480 samples * 2 bytes = 960


class VadSegmenter:
    def __init__(self, aggressiveness: int = 2, preroll_ms: int = 300, start_ratio: float = 0.8,
                 end_silence_ms: int = 700, max_utterance_s: float = 15.0) -> None:
        self.vad = webrtcvad.Vad(aggressiveness)        # 0 = permissive ... 3 = strict
        self.ring: collections.deque[tuple[bytes, bool]] = collections.deque(maxlen=preroll_ms // FRAME_MS)
        self.start_count = int(self.ring.maxlen * start_ratio)
        self.end_frames = end_silence_ms // FRAME_MS
        self.max_frames = int(max_utterance_s * 1000 / FRAME_MS)
        self.last_cut_forced = False   # True if the last utterance hit max_utterance_s
        self.reset()

    def reset(self) -> None:
        self.ring.clear()
        self.frames: list[bytes] = []
        self.in_speech = False
        self.silent = 0

    def push(self, frame: bytes) -> bytes | None:
        """Feed one 30 ms frame. Returns the utterance bytes when it ends, else None."""
        speech = self.vad.is_speech(frame, SAMPLE_RATE)
        if not self.in_speech:
            self.ring.append((frame, speech))
            if sum(s for _, s in self.ring) >= self.start_count:
                self.in_speech = True                    # keep the pre-roll: no cut first syllable
                self.frames = [f for f, _ in self.ring]
                self.ring.clear()
                self.silent = 0
            return None
        self.frames.append(frame)
        self.silent = 0 if speech else self.silent + 1
        if self.silent >= self.end_frames or len(self.frames) >= self.max_frames:
            # Cut by length while still talking: the sentence goes on in the next utterance.
            self.last_cut_forced = self.silent < self.end_frames
            utterance = b"".join(self.frames)
            self.reset()
            return utterance
        return None
