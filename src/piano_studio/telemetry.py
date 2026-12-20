"""Session telemetry, 88-key heatmap, BPM estimator, and .mid file recording."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import time

import mido

from piano_studio import MAX_MIDI, MIN_MIDI


@dataclass
class RecordedEvent:
    timestamp: float
    msg_type: str  # "note_on" | "note_off" | "control_change"
    note_or_cc: int
    value: int


class SessionTelemetry:
    """Tracks practice dynamics, hand balance, BPM, key heatmap, and MIDI recording."""

    def __init__(self) -> None:
        self.start_time: float = time.monotonic()
        self.total_notes: int = 0
        self.left_hand_notes: int = 0
        self.right_hand_notes: int = 0
        self.key_counts: dict[int, int] = {k: 0 for k in range(MIN_MIDI, MAX_MIDI + 1)}
        self.velocities: deque[int] = deque(maxlen=256)
        self.onset_times: deque[float] = deque(maxlen=32)

        self.is_recording: bool = False
        self._record_start: float = 0.0
        self._events: list[RecordedEvent] = []
        self.last_saved_path: Path | None = None

    def reset_stats(self) -> None:
        self.start_time = time.monotonic()
        self.total_notes = 0
        self.left_hand_notes = 0
        self.right_hand_notes = 0
        self.key_counts = {k: 0 for k in range(MIN_MIDI, MAX_MIDI + 1)}
        self.velocities.clear()
        self.onset_times.clear()

    def record_note_on(self, note: int, velocity: int) -> None:
        now = time.monotonic()
        if MIN_MIDI <= note <= MAX_MIDI:
            self.key_counts[note] = self.key_counts.get(note, 0) + 1
        self.total_notes += 1
        if note < 60:
            self.left_hand_notes += 1
        else:
            self.right_hand_notes += 1
        self.velocities.append(velocity)

        # Group simultaneous chord notes within 80ms as a single onset for BPM estimation
        if not self.onset_times or (now - self.onset_times[-1]) > 0.08:
            self.onset_times.append(now)

        if self.is_recording:
            self._events.append(RecordedEvent(now - self._record_start, "note_on", note, velocity))

    def record_note_off(self, note: int) -> None:
        if self.is_recording:
            self._events.append(
                RecordedEvent(time.monotonic() - self._record_start, "note_off", note, 0)
            )

    def record_sustain(self, on: bool) -> None:
        if self.is_recording:
            self._events.append(
                RecordedEvent(
                    time.monotonic() - self._record_start,
                    "control_change",
                    64,
                    127 if on else 0,
                )
            )

    def start_recording(self) -> None:
        self._events.clear()
        self._record_start = time.monotonic()
        self.is_recording = True

    def stop_recording(self, output_dir: Path) -> Path:
        """Stop recording and write a standard .mid file."""
        self.is_recording = False
        output_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = output_dir / f"session_{stamp}.mid"

        mid = mido.MidiFile(ticks_per_beat=480)
        track = mido.MidiTrack()
        mid.tracks.append(track)
        tempo = 500000  # 120 BPM
        track.append(mido.MetaMessage("set_tempo", tempo=tempo, time=0))

        last_time = 0.0
        for ev in self._events:
            delta_sec = max(0.0, ev.timestamp - last_time)
            last_time = ev.timestamp
            delta_ticks = int(mido.second2tick(delta_sec, mid.ticks_per_beat, tempo))
            if ev.msg_type == "note_on":
                track.append(mido.Message("note_on", note=ev.note_or_cc, velocity=ev.value, time=delta_ticks))
            elif ev.msg_type == "note_off":
                track.append(mido.Message("note_off", note=ev.note_or_cc, velocity=0, time=delta_ticks))
            elif ev.msg_type == "control_change":
                track.append(
                    mido.Message("control_change", control=ev.note_or_cc, value=ev.value, time=delta_ticks)
                )

        track.append(mido.MetaMessage("end_of_track", time=0))
        mid.save(str(out_path))
        self.last_saved_path = out_path
        return out_path

    @property
    def elapsed_seconds(self) -> int:
        return int(time.monotonic() - self.start_time)

    @property
    def estimated_bpm(self) -> float:
        if len(self.onset_times) < 3:
            return 0.0
        intervals = [
            self.onset_times[i] - self.onset_times[i - 1]
            for i in range(1, len(self.onset_times))
            if 0.15 <= (self.onset_times[i] - self.onset_times[i - 1]) <= 2.5
        ]
        if not intervals:
            return 0.0
        avg = sum(intervals) / len(intervals)
        return min(240.0, 60.0 / avg) if avg > 0 else 0.0

    @property
    def avg_velocity(self) -> float:
        return (sum(self.velocities) / len(self.velocities)) if self.velocities else 0.0

    @property
    def min_velocity(self) -> int:
        return min(self.velocities) if self.velocities else 0

    @property
    def max_velocity(self) -> int:
        return max(self.velocities) if self.velocities else 0

    @property
    def left_right_ratio(self) -> tuple[float, float]:
        if self.total_notes == 0:
            return (50.0, 50.0)
        left = (self.left_hand_notes / self.total_notes) * 100.0
        return (left, 100.0 - left)
