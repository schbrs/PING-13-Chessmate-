import queue
import time

from chess_game.__main__ import parse_args
from chess_game.commentator import DEFAULT_CONFIG, load_config
from chess_game.voice import BYTES_PER_S, PushToTalk, seconds


class FakeSource:
    def __init__(self):
        self.chunks: queue.Queue[bytes | None] = queue.Queue()
        self.closed = False

    def read(self):
        while (chunk := self.chunks.get()) is not None:
            yield chunk

    def describe(self):
        return "fake"

    def close(self):
        self.closed = True
        self.chunks.put(None)


def wait_until(condition, timeout=2.0):
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "timeout"
        time.sleep(0.01)


def feed(source, ptt, chunk):
    before = ptt.last_chunk
    source.chunks.put(chunk)
    wait_until(lambda: ptt.last_chunk != before)


def test_keeps_audio_only_while_pressed():
    source = FakeSource()
    ptt = PushToTalk(source, log=lambda _t: None)
    ptt.start()
    assert not ptt.connected()
    feed(source, ptt, b"a" * 10)
    assert ptt.connected()
    ptt.press()
    feed(source, ptt, b"b" * 10)
    feed(source, ptt, b"c" * 10)
    assert ptt.release() == b"b" * 10 + b"c" * 10
    feed(source, ptt, b"d" * 10)
    ptt.press()
    assert ptt.release() == b""        # a new press starts empty
    ptt.close()
    assert source.closed


def test_long_speech_is_cut():
    source = FakeSource()
    ptt = PushToTalk(source, max_s=0.5, log=lambda _t: None)
    ptt.start()
    ptt.press()
    for _ in range(4):
        feed(source, ptt, b"x" * (BYTES_PER_S // 4))
    pcm = ptt.release()
    assert seconds(pcm) == 0.5
    ptt.close()


def test_connected_only_while_audio_arrives():
    ptt = PushToTalk(FakeSource(), log=lambda _t: None)
    ptt.last_chunk = 100.0
    assert ptt.connected(now=100.5)
    assert not ptt.connected(now=101.5)


def test_voice_config_and_option():
    cfg = load_config(DEFAULT_CONFIG)
    assert cfg["voice"]["source"] == "robot"
    assert cfg["voice"]["listen_port"] == 5005
    args = parse_args(["--voice", "local"])
    cfg = load_config(DEFAULT_CONFIG, {("voice", "source"): args.voice})
    assert cfg["voice"]["source"] == "local"
    assert parse_args([]).voice is None
