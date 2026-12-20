"""Thread-safe USB-MIDI engine, waterfall history, demo mode, and companion arpeggiator."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import threading
import time

import mido

from piano_studio import MAX_MIDI, MIN_MIDI
from piano_studio.synth import FeltPianoSynth
from piano_studio.telemetry import SessionTelemetry
from piano_studio.theory import ChordInfo, TrainerEngine, detect_chord

# Tasteful monochrome jazz/ambient progression for Demo Mode
DEMO_PROGRESSION: tuple[tuple[int, ...], ...] = (
    (48, 55, 59, 62, 64, 67),  # Cmaj9
    (45, 52, 55, 59, 60, 64),  # Am9
    (50, 57, 60, 64, 65, 69),  # Dm9
    (43, 50, 53, 59, 64, 67),  # G13
    (41, 48, 52, 57, 60, 64),  # Fmaj7
    (40, 47, 50, 55, 59, 62),  # Em7
)


@dataclass
class NoteEvent:
    note: int
    velocity: int
    start_time: float
    end_time: float | None = None


class MidiEngine:
    """Manages live USB-MIDI input, virtual keys, demo playback, and reactive companion."""

    def __init__(
        self,
        synth: FeltPianoSynth,
        telemetry: SessionTelemetry,
        trainer: TrainerEngine,
    ) -> None:
        self.synth = synth
        self.telemetry = telemetry
        self.trainer = trainer

        self._lock = threading.Lock()
        self._port = None
        self.connected_port_name: str = ""
        self._last_scan: float = 0.0

        self.pressed: dict[int, int] = {}
        self.sustained: set[int] = set()
        self.sustain_on: bool = False
        self.history: deque[NoteEvent] = deque(maxlen=400)
        self._active_events: dict[int, NoteEvent] = {}
        self._virtual_deadlines: dict[int, float] = {}

        # Demo showcase mode
        self.demo_enabled: bool = False
        self._demo_step: int = 0
        self._demo_last_step: float = 0.0
        self._demo_active_notes: list[int] = []

        # Generative reactive companion arpeggiator
        self.companion_enabled: bool = False
        self._companion_idx: int = 0
        self._companion_last: float = 0.0

        self.last_velocity: int = 0
        self.last_event_ts: float = time.monotonic()

    def scan_and_connect(self, force: bool = False) -> bool:
        """Scan for USB-MIDI keyboards (preferring Alesis / Piano) and connect."""
        now = time.monotonic()
        if not force and (now - self._last_scan) < 2.0:
            return self._port is not None
        self._last_scan = now

        try:
            names = mido.get_input_names()
        except Exception:
            return False

        if self._port is not None:
            if self.connected_port_name in names:
                return True
            self.disconnect()

        if not names:
            return False

        preferred = next(
            (n for n in names if any(k in n.lower() for k in ("alesis", "recital", "piano", "midi"))),
            names[0],
        )
        try:
            self._port = mido.open_input(preferred, callback=self._on_midi_message)
            self.connected_port_name = preferred
            return True
        except Exception:
            self._port = None
            self.connected_port_name = ""
            return False

    def disconnect(self) -> None:
        if self._port is not None:
            try:
                self._port.close()
            except Exception:
                pass
        self._port = None
        self.connected_port_name = ""

    def _on_midi_message(self, msg: mido.Message) -> None:  # pragma: no cover - hardware callback
        if msg.type == "note_on" and msg.velocity > 0:
            self.note_on(msg.note, msg.velocity)
        elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
            self.note_off(msg.note)
        elif msg.type == "control_change" and msg.control == 64:
            self.set_sustain(msg.value >= 64)

    def note_on(
        self,
        note: int,
        velocity: int = 92,
        *,
        from_virtual: bool = False,
        virtual_hold: float = 0.55,
    ) -> None:
        if not (MIN_MIDI <= note <= MAX_MIDI):
            return
        now = time.monotonic()
        with self._lock:
            self.pressed[note] = velocity
            self.sustained.discard(note)
            ev = NoteEvent(note=note, velocity=velocity, start_time=now)
            self._active_events[note] = ev
            self.history.append(ev)
            self.last_velocity = velocity
            self.last_event_ts = now
            if from_virtual:
                self._virtual_deadlines[note] = now + virtual_hold
            held = set(self.pressed.keys()) | self.sustained

        self.telemetry.record_note_on(note, velocity)
        self.synth.note_on(note, velocity)
        self.trainer.evaluate(held)

    def note_off(self, note: int) -> None:
        now = time.monotonic()
        with self._lock:
            self.pressed.pop(note, None)
            self._virtual_deadlines.pop(note, None)
            if self.sustain_on:
                self.sustained.add(note)
            else:
                ev = self._active_events.pop(note, None)
                if ev is not None:
                    ev.end_time = now

        self.telemetry.record_note_off(note)
        if not self.sustain_on:
            self.synth.note_off(note)

    def set_sustain(self, on: bool) -> None:
        now = time.monotonic()
        to_release: list[int] = []
        with self._lock:
            self.sustain_on = on
            if not on:
                for n in list(self.sustained):
                    if n not in self.pressed:
                        to_release.append(n)
                        ev = self._active_events.pop(n, None)
                        if ev is not None:
                            ev.end_time = now
                self.sustained.clear()

        self.telemetry.record_sustain(on)
        self.synth.set_sustain(on)
        for n in to_release:
            self.synth.note_off(n)

    def release_all(self) -> None:
        now = time.monotonic()
        with self._lock:
            notes = list(set(self.pressed.keys()) | self.sustained)
            self.pressed.clear()
            self.sustained.clear()
            self._virtual_deadlines.clear()
            for ev in self._active_events.values():
                ev.end_time = now
            self._active_events.clear()
        for n in notes:
            self.synth.note_off(n)

    def toggle_demo(self) -> bool:
        self.demo_enabled = not self.demo_enabled
        self._demo_last_step = 0.0
        if not self.demo_enabled:
            for n in self._demo_active_notes:
                self.note_off(n)
            self._demo_active_notes.clear()
        return self.demo_enabled

    def toggle_companion(self) -> bool:
        self.companion_enabled = not self.companion_enabled
        self._companion_last = 0.0
        return self.companion_enabled

    def tick(self) -> None:
        """Periodic ~30 FPS update for virtual releases, hot-plug, demo, and companion."""
        now = time.monotonic()
        self.scan_and_connect(force=False)

        # Auto-release virtual keyboard notes
        expired: list[int] = []
        with self._lock:
            for note, deadline in self._virtual_deadlines.items():
                if now >= deadline:
                    expired.append(note)
        for note in expired:
            self.note_off(note)

        # Demo chord progression
        if self.demo_enabled and (now - self._demo_last_step) >= 2.2:
            for old in self._demo_active_notes:
                self.note_off(old)
            self._demo_active_notes.clear()
            chord = DEMO_PROGRESSION[self._demo_step % len(DEMO_PROGRESSION)]
            self._demo_step += 1
            self._demo_last_step = now
            for idx, n in enumerate(chord):
                vel = 68 + ((idx * 11) % 36)
                self.note_on(n, vel)
                self._demo_active_notes.append(n)

        # Reactive companion arpeggiator (triggers upper-register sparkle from held bass/chords)
        if self.companion_enabled and (now - self._companion_last) >= 0.34:
            active = sorted(self.active_notes())
            if active:
                bass = active[0]
                if bass < 60:
                    pattern = [n + 12 for n in active if n + 12 <= 96]
                    if pattern:
                        arp_note = pattern[self._companion_idx % len(pattern)]
                        self._companion_idx += 1
                        self._companion_last = now
                        self.synth.note_on(arp_note, velocity=52, auto_release=0.38)

    def active_notes(self) -> dict[int, int]:
        """Return mapping of currently sounding MIDI note -> velocity."""
        with self._lock:
            out: dict[int, int] = {n: 55 for n in self.sustained}
            out.update(self.pressed)
            return out

    def active_chord(self) -> ChordInfo:
        return detect_chord(set(self.active_notes().keys()))

    def recent_events(self, window_sec: float = 3.2) -> list[NoteEvent]:
        cutoff = time.monotonic() - window_sec
        with self._lock:
            return [
                ev
                for ev in self.history
                if ev.end_time is None or ev.end_time >= cutoff
            ]

    def close(self) -> None:
        self.disconnect()
        self.synth.close()
