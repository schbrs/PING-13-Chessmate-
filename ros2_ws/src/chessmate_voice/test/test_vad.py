import sys
import types

sys.modules.setdefault("webrtcvad", types.SimpleNamespace(Vad=lambda a: None))
from chessmate_voice.vad import FRAME_BYTES, VadSegmenter  # noqa: E402


def run(pattern, seg=None):
    seg = seg or VadSegmenter()
    it = iter(pattern)
    seg.vad = types.SimpleNamespace(is_speech=lambda f, sr: next(it))
    out = []
    for _ in pattern:
        u = seg.push(b"\0" * FRAME_BYTES)
        if u:
            out.append(len(u) // FRAME_BYTES)
    return out


def test_silence_gives_nothing():
    assert run([False] * 100) == []


def test_one_utterance():
    # 20 silence, 30 speech, 25 silence -> starts after 8 voiced frames, ends after 20 silent
    frames = run([False] * 20 + [True] * 30 + [False] * 25)
    assert len(frames) == 1
    assert frames[0] == 10 + 22 + 20   # 10 pre-roll + remaining 22 speech + 20 silent frames


def test_short_click_ignored():
    assert run([False] * 10 + [True] * 3 + [False] * 50) == []


def test_max_length_cut():
    frames = run([True] * 600)
    assert frames and frames[0] == int(8000 / 30)


def test_forced_cut_is_flagged():
    seg = VadSegmenter()
    run([True] * 600, seg)
    assert seg.last_cut_forced


def test_silence_end_is_not_forced():
    seg = VadSegmenter()
    run([False] * 20 + [True] * 30 + [False] * 25, seg)
    assert not seg.last_cut_forced
