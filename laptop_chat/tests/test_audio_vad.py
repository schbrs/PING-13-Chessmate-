import socket
import threading
import types

import pytest

from chessmate_chat.audio import AudioSourceError, RobotStream, check_header, encode_header
from chessmate_chat.vad import FRAME_BYTES, VadSegmenter


def run_vad(pattern, seg=None):
    seg = seg or VadSegmenter(end_silence_ms=600, max_utterance_s=8.0)
    it = iter(pattern)
    seg.vad = types.SimpleNamespace(is_speech=lambda f, sr: next(it))
    out = []
    for _ in pattern:
        u = seg.push(b"\0" * FRAME_BYTES)
        if u:
            out.append((len(u) // FRAME_BYTES, seg.last_cut_forced))
    return out


def test_vad_one_sentence_ended_by_silence():
    assert run_vad([False] * 20 + [True] * 30 + [False] * 25) == [(10 + 22 + 20, False)]


def test_vad_ignores_short_click():
    assert run_vad([False] * 10 + [True] * 3 + [False] * 50) == []


def test_vad_long_sentence_is_cut_and_flagged():
    out = run_vad([True] * 600)
    assert out[0] == (int(8000 / 30), True)


def test_stream_header_roundtrip_and_rejection():
    check_header(encode_header())
    with pytest.raises(AudioSourceError):
        check_header(b'{"format": "s16le", "rate": 48000, "channels": 2}\n')
    with pytest.raises(AudioSourceError):
        check_header(b"not json\n")


def test_robot_stream_receives_audio_and_survives_reconnection():
    src = RobotStream("127.0.0.1", 0, log=lambda *_: None)
    port = src.server.getsockname()[1]
    received = []

    def consume():
        for chunk in src.read():
            received.append(chunk)
            if sum(map(len, received)) >= 2 * FRAME_BYTES:
                return

    t = threading.Thread(target=consume, daemon=True)
    t.start()
    with socket.create_connection(("127.0.0.1", port)) as bad:      # wrong format: rejected
        bad.sendall(b'{"format": "f32le"}\n' + b"\1" * 100)
    with socket.create_connection(("127.0.0.1", port)) as good:     # robot reconnects properly
        good.sendall(encode_header() + b"\2" * (2 * FRAME_BYTES))
        t.join(timeout=5)
    src.close()
    data = b"".join(received)
    assert len(data) >= 2 * FRAME_BYTES and set(data) == {2}
