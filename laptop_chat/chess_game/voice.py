"""Push-to-talk for the chess game: hold the button, speak, release -> Whisper -> question to Chessmate.

The audio comes from the robot's microphone (robot/mic_streamer.py on the robot, RobotStream here) or
from the laptop's microphone. The stream runs all the time in a background thread, but the audio is
kept only while the button is held: nothing is recorded or transcribed otherwise.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from typing import Protocol

from chessmate_chat.vad import SAMPLE_RATE

BYTES_PER_S = SAMPLE_RATE * 2          # 16 kHz, 16-bit mono


class Source(Protocol):
    def read(self) -> Iterator[bytes]: ...
    def describe(self) -> str: ...
    def close(self) -> None: ...


class PushToTalk:
    def __init__(self, source: Source, max_s: float = 30.0, log: Callable[[str], object] = print) -> None:
        self.source = source
        self.max_bytes = int(max_s * BYTES_PER_S)
        self.log = log
        self.lock = threading.Lock()
        self.recording = False
        self.buffer = bytearray()
        self.last_chunk = float("-inf")     # time.monotonic() of the last audio received
        self.stopped = False

    def start(self) -> None:
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self) -> None:
        try:
            for chunk in self.source.read():
                self.last_chunk = time.monotonic()
                with self.lock:
                    if self.recording and len(self.buffer) < self.max_bytes:
                        self.buffer.extend(chunk)
        except Exception as e:  # noqa: BLE001 - report audio failures instead of dying silently
            if not self.stopped:
                self.log(f"Micro arrêté : {e}")

    def connected(self, now: float | None = None) -> bool:
        return (now if now is not None else time.monotonic()) - self.last_chunk < 1.0

    def press(self) -> None:
        with self.lock:
            self.buffer.clear()
            self.recording = True

    def release(self) -> bytes:
        with self.lock:
            self.recording = False
            pcm = bytes(self.buffer)
            self.buffer.clear()
        return pcm

    def close(self) -> None:
        self.stopped = True
        try:
            self.source.close()
        except OSError:
            pass


def seconds(pcm: bytes) -> float:
    return len(pcm) / BYTES_PER_S


def make_source(voice: dict, log: Callable[[str], object]) -> Source:
    from chessmate_chat.audio import LocalMic, RobotStream
    from chessmate_chat.config import input_device_value

    if voice["source"] == "robot":
        return RobotStream(voice["listen_host"], int(voice["listen_port"]), log=log)
    return LocalMic(device=input_device_value(voice["input_device"]))


def make_transcriber(asr: dict, log: Callable[[str], object]):
    from chessmate_chat.asr import Transcriber

    return Transcriber(model=asr["model"], device=asr["device"], compute_type=asr["compute_type"],
                       language=asr["language"], beam_size=int(asr["beam_size"]),
                       initial_prompt=asr["initial_prompt"],
                       max_no_speech_prob=float(asr["max_no_speech_prob"]), log=log)
