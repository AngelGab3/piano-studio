"""Visual and drift-compensated audio metronome engine."""

from __future__ import annotations

import time


TIME_SIGNATURES: tuple[tuple[int, int], ...] = (
    (4, 4),
    (3, 4),
    (6, 8),
    (2, 4),
)


class MetronomeEngine:
    """Tracks beat position, BPM (40..220), and time signature for live practice."""

    def __init__(self, bpm: int = 100) -> None:
        self.enabled: bool = False
        self.bpm: int = max(40, min(220, int(bpm)))
        self.sig_index: int = 0
        self.current_beat: int = 0
        self._next_tick: float = 0.0

    @property
    def beats_per_bar(self) -> int:
        return TIME_SIGNATURES[self.sig_index][0]

    @property
    def beat_unit(self) -> int:
        return TIME_SIGNATURES[self.sig_index][1]

    @property
    def signature_label(self) -> str:
        return f"{self.beats_per_bar}/{self.beat_unit}"

    def toggle(self, now: float | None = None) -> bool:
        self.enabled = not self.enabled
        ts = time.monotonic() if now is None else now
        if self.enabled:
            self.current_beat = 0
            self._next_tick = ts
        else:
            self.current_beat = 0
        return self.enabled

    def adjust_bpm(self, delta: int) -> int:
        self.bpm = max(40, min(220, self.bpm + int(delta)))
        return self.bpm

    def cycle_signature(self) -> str:
        self.sig_index = (self.sig_index + 1) % len(TIME_SIGNATURES)
        self.current_beat = 0
        return self.signature_label

    def tick(self, now: float | None = None) -> int | None:
        """Advance beat clock. Returns 1..beats_per_bar when a click fires, else None."""
        if not self.enabled:
            return None
        ts = time.monotonic() if now is None else now
        if ts < self._next_tick:
            return None

        interval = 60.0 / float(self.bpm)
        self.current_beat = (self.current_beat % self.beats_per_bar) + 1
        next_time = self._next_tick + interval
        # Resync cleanly if the loop stalled by more than 2 beats
        if ts - next_time > interval * 2.0:
            next_time = ts + interval
        self._next_tick = next_time
        return self.current_beat

    def visual_dots(self) -> str:
        """Render monochrome beat dots, e.g. '◆ ○ ○ ○' or '○ ● ○ ○'."""
        dots: list[str] = []
        for beat in range(1, self.beats_per_bar + 1):
            if self.enabled and beat == self.current_beat:
                dots.append("◆" if beat == 1 else "●")
            else:
                dots.append("○")
        return " ".join(dots)
