"""Chess clock: two countdowns, one running at a time, with an optional increment per move.

Times are given by the caller (time.monotonic() in the game), so the clock can be tested without waiting.
"""
from __future__ import annotations

import chess

# Time controls offered in the window: name -> (minutes per player, seconds added after each move), or None.
CONTROLS: dict[str, tuple[int, int] | None] = {
    "Sans pendule": None,
    "3 min + 2 s": (3, 2),
    "5 min": (5, 0),
    "10 min": (10, 0),
    "15 min + 10 s": (15, 10),
    "30 min": (30, 0),
}
DEFAULT_CONTROL = "10 min"


class ChessClock:
    def __init__(self, minutes: float, increment_s: float = 0.0) -> None:
        self.remaining: dict[chess.Color, float] = {chess.WHITE: minutes * 60.0, chess.BLACK: minutes * 60.0}
        self.increment_s = increment_s
        self.running: chess.Color | None = None     # whose clock is counting down
        self.since = 0.0                             # when it started counting

    @classmethod
    def from_control(cls, name: str) -> ChessClock | None:
        control = CONTROLS.get(name)
        return None if control is None else cls(*control)

    def start(self, color: chess.Color, now: float) -> None:
        self.stop(now)
        self.running, self.since = color, now

    def stop(self, now: float) -> None:
        if self.running is not None:
            self.remaining[self.running] = max(0.0, self.remaining[self.running] - (now - self.since))
            self.running = None

    def moved(self, color: chess.Color, now: float) -> None:
        self.stop(now)
        if self.remaining[color] > 0:
            self.remaining[color] += self.increment_s
        self.start(not color, now)

    def left(self, color: chess.Color, now: float) -> float:
        spent = now - self.since if self.running == color else 0.0
        return max(0.0, self.remaining[color] - spent)

    def flagged(self, now: float) -> chess.Color | None:
        for color in (chess.WHITE, chess.BLACK):
            if self.left(color, now) <= 0.0:
                return color
        return None


def clock_text(seconds: float) -> str:
    if seconds < 10:
        return f"0:{seconds:04.1f}"                  # 0:09.4 in the last ten seconds
    minutes, secs = divmod(int(seconds), 60)
    return f"{minutes}:{secs:02d}"


def clock_words(seconds: float) -> str:
    minutes, secs = divmod(int(seconds), 60)
    if minutes == 0:
        return f"{secs} secondes"
    return f"{minutes} min {secs:02d} s"
