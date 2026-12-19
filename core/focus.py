"""One session timer shared by local commands, the voice tool and the HUD."""
from __future__ import annotations

import math
import threading
import time
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Countdown:
    phase: str
    remaining: int
    duration: int
    paused: bool

    @property
    def label(self):
        minutes, seconds = divmod(self.remaining, 60)
        state = self.phase + (" paused" if self.paused else "")
        return f"{state}  {minutes:02d}:{seconds:02d}"


def _minutes(value, minimum, maximum):
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError
    number = float(value)
    if not number.is_integer() or not minimum <= number <= maximum:
        raise ValueError
    return int(number)


class FocusTimer:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._phase = ""
        self._paused_at = None
        self._notices = deque(maxlen=8)

    def _advance(self, now):
        # Anchor the next phase to the previous deadline even if Qt was busy.
        while self._phase and self._paused_at is None and now >= self._deadline:
            if self._phase == "Focus" and self._break:
                self._notices.append("Focus complete. Time for a break.")
                self._phase = "Break"
                self._duration = self._break
                self._deadline += self._duration
            else:
                self._notices.append(f"{self._phase} complete. Session finished.")
                self._phase = ""

    def _view(self, now):
        if not self._phase:
            return None
        paused = self._paused_at is not None
        remaining = math.ceil(self._deadline - (self._paused_at if paused else now))
        return Countdown(self._phase, remaining, self._duration, paused)

    def poll(self):
        """Only the UI drains transition messages, at most once per event."""
        with self._lock:
            now = self._clock()
            self._advance(now)
            notices = list(self._notices)
            self._notices.clear()
            return self._view(now), notices

    def command(self, action, minutes=25, break_minutes=5):
        with self._lock:
            now = self._clock()
            self._advance(now)
            if action == "start":
                if self._phase:
                    return "A session is already active. Cancel it before starting another."
                try:
                    duration = _minutes(minutes, 1, 180)
                    rest = _minutes(break_minutes, 0, 60)
                except (ValueError, OverflowError):
                    return "Use whole minutes, 1–180 for focus and 0–60 for the break."
                self._phase = "Focus"
                self._duration = duration * 60
                self._deadline = now + self._duration
                self._paused_at = None
                self._break = rest * 60
                tail = f" followed by a {rest}-minute break" if rest else ""
                return f"Started a {duration}-minute focus session{tail}."
            if action not in ("pause", "resume", "cancel", "status"):
                return "Choose start, pause, resume, cancel or status."
            if not self._phase:
                return "No active focus session."
            if action == "cancel":
                self._phase = ""
                return "Focus session cancelled."
            if action == "pause" and self._paused_at is None:
                self._paused_at = now
            if action == "resume" and self._paused_at is not None:
                self._deadline += now - self._paused_at
                self._paused_at = None
            view = self._view(now)
            state = "paused" if view.paused else "running"
            mins, secs = divmod(view.remaining, 60)
            return f"{view.phase} {state} with {mins} min {secs} sec left."


timer = FocusTimer()
