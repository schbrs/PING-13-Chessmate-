"""Audio sources. Each one yields raw 16 kHz mono signed 16-bit little-endian PCM bytes.

- LocalMic:    the laptop's own microphone (PortAudio / sounddevice).
- RobotStream: audio sent by robot/mic_streamer.py over TCP (the robot's microphone).
"""
from __future__ import annotations

import json
import queue
import socket
from collections.abc import Callable, Iterator

from chessmate_chat.vad import SAMPLE_RATE

# First line sent by robot/mic_streamer.py, then raw PCM follows.
STREAM_HEADER = {"format": "s16le", "rate": SAMPLE_RATE, "channels": 1}


class AudioSourceError(RuntimeError):
    pass


def encode_header() -> bytes:
    return (json.dumps(STREAM_HEADER) + "\n").encode()


def check_header(line: bytes) -> None:
    """Raise AudioSourceError if the robot does not send the format we expect."""
    try:
        header = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as e:
        raise AudioSourceError(f"invalid stream header: {line[:80]!r}") from e
    if header != STREAM_HEADER:
        raise AudioSourceError(f"unsupported audio format {header}, expected {STREAM_HEADER}")


class LocalMic:
    """The laptop's microphone. `device` is a sounddevice name/index, or None for the default."""

    def __init__(self, device: int | str | None = None, block_frames: int = 480) -> None:
        import sounddevice as sd  # imported here so tests and text mode do not need PortAudio

        self.chunks: queue.Queue[bytes] = queue.Queue(maxsize=200)   # ~6 s of audio; older data is dropped if full
        self.stream = sd.RawInputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                                        blocksize=block_frames, device=device,
                                        callback=self._on_audio)

    def describe(self) -> str:
        return f"laptop microphone ({self.stream.device})"

    def _on_audio(self, indata: memoryview, frames: int, time_info: object, status: object) -> None:
        try:
            self.chunks.put_nowait(bytes(indata))
        except queue.Full:
            pass

    def read(self) -> Iterator[bytes]:
        """Generator of PCM chunks, forever."""
        self.stream.start()
        while True:
            yield self.chunks.get()

    def close(self) -> None:
        self.stream.stop()
        self.stream.close()


class RobotStream:
    """TCP server on the laptop. robot/mic_streamer.py connects to it and sends PCM.

    One robot at a time. If the connection drops, waits for the robot to reconnect.
    """

    def __init__(self, host: str = "0.0.0.0", port: int = 5005, log: Callable[[str], object] = print) -> None:
        self.log = log
        self.server = socket.create_server((host, port), reuse_port=False)
        self.addr = f"{host}:{port}"

    def describe(self) -> str:
        return f"robot microphone over TCP (listening on {self.addr})"

    def read(self) -> Iterator[bytes]:
        """Generator of PCM chunks, forever (across reconnections)."""
        while True:
            self.log(f"Waiting for the robot's mic_streamer on {self.addr} ...")
            conn, peer = self.server.accept()
            with conn:
                try:
                    reader = conn.makefile("rb")
                    check_header(reader.readline(256))
                    self.log(f"Robot connected from {peer[0]}")
                    while True:
                        data = reader.read1(4096)
                        if not data:
                            break
                        yield data
                except (AudioSourceError, OSError) as e:
                    self.log(f"Robot stream error: {e}")
            self.log("Robot disconnected")

    def close(self) -> None:
        self.server.close()
