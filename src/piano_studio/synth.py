"""Lightweight polyphonic felt-piano synthesizer using numpy + sounddevice."""

from __future__ import annotations

from dataclasses import dataclass
import threading
import time

import numpy as np

from piano_studio.theory import midi_to_freq

try:
    import sounddevice as sd
except Exception:  # pragma: no cover - optional runtime dependency fallback
    sd = None  # type: ignore[assignment]


SAMPLE_RATE = 44100
BLOCK_SIZE = 512


@dataclass
class _Voice:
    midi: int
    freq: float
    velocity: float
    phase: float = 0.0
    age: float = 0.0
    released: bool = False
    release_age: float = 0.0
    auto_release_at: float | None = None


class FeltPianoSynth:
    """Warm additive felt-piano synth that degrades cleanly when headless."""

    def __init__(self, enabled: bool = True, start_stream: bool = True) -> None:
        self.enabled: bool = enabled
        self.available: bool = False
        self.sustain_on: bool = False
        self._lock = threading.Lock()
        self._voices: dict[int, _Voice] = {}
        self._stream = None
        if start_stream:
            self._init_stream()

    def _init_stream(self) -> None:
        if sd is None:
            self.available = False
            return
        try:
            self._stream = sd.OutputStream(
                samplerate=SAMPLE_RATE,
                blocksize=BLOCK_SIZE,
                channels=1,
                dtype="float32",
                callback=self._audio_callback,
            )
            self._stream.start()
            self.available = True
        except Exception:
            self._stream = None
            self.available = False

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        if not enabled:
            with self._lock:
                self._voices.clear()

    def note_on(self, midi: int, velocity: int = 90, auto_release: float | None = None) -> None:
        if not self.enabled:
            return
        amp = max(0.05, min(1.0, velocity / 127.0)) * 0.24
        now = time.monotonic()
        with self._lock:
            self._voices[midi] = _Voice(
                midi=midi,
                freq=midi_to_freq(midi),
                velocity=amp,
                auto_release_at=(now + auto_release) if auto_release is not None else None,
            )

    def note_off(self, midi: int) -> None:
        with self._lock:
            voice = self._voices.get(midi)
            if voice is not None and not self.sustain_on:
                voice.released = True

    def set_sustain(self, on: bool) -> None:
        with self._lock:
            self.sustain_on = on
            if not on:
                for voice in self._voices.values():
                    voice.released = True

    def play_preview(self, notes: tuple[int, ...] | list[int], duration: float = 0.9) -> None:
        """Play notes gently as a short ear-training preview."""
        if not self.enabled:
            return
        for idx, midi in enumerate(notes):
            def _trigger(n: int = midi, delay: float = idx * 0.14) -> None:
                if delay > 0:
                    time.sleep(delay)
                self.note_on(n, velocity=82, auto_release=duration)

            threading.Thread(target=_trigger, daemon=True).start()

    def render_block(self, frames: int) -> np.ndarray:
        """Render a mono float32 block (exposed for deterministic DSP testing)."""
        out = np.zeros(frames, dtype=np.float32)
        if not self.enabled:
            return out

        now = time.monotonic()
        t_step = 1.0 / SAMPLE_RATE
        t_offsets = np.arange(frames, dtype=np.float32) * t_step
        dead: list[int] = []

        with self._lock:
            voices = list(self._voices.items())

        for midi, voice in voices:
            if voice.auto_release_at is not None and now >= voice.auto_release_at:
                voice.released = True
                voice.auto_release_at = None

            t_local = voice.age + t_offsets
            # Soft attack (~8ms) + warm felt decay
            attack = np.minimum(1.0, t_local / 0.008)
            decay = np.exp(-t_local * (1.25 + (midi - 21) * 0.015))
            if voice.released:
                rel_t = voice.release_age + t_offsets
                release_env = np.exp(-rel_t * 14.0)
                env = attack * decay * release_env
                voice.release_age += frames * t_step
            else:
                env = attack * decay

            phase_inc = 2.0 * np.pi * voice.freq
            phases = voice.phase + phase_inc * t_offsets
            # Felt-piano harmonic blend: strong fundamental + gentle 2nd/3rd harmonics
            wave = (
                np.sin(phases)
                + 0.28 * np.sin(2.0 * phases) * np.exp(-t_local * 2.2)
                + 0.10 * np.sin(3.0 * phases) * np.exp(-t_local * 3.8)
            )
            out += (wave * env * voice.velocity).astype(np.float32)

            voice.phase = float((voice.phase + phase_inc * frames * t_step) % (2.0 * np.pi))
            voice.age += frames * t_step

            if float(env[-1]) < 0.002 or voice.age > 8.0 or voice.release_age > 0.6:
                dead.append(midi)

        if dead:
            with self._lock:
                for midi in dead:
                    if self._voices.get(midi) is not None:
                        self._voices.pop(midi, None)

        np.tanh(out, out=out)
        return out

    def _audio_callback(self, outdata, frames, _time_info, _status) -> None:  # pragma: no cover
        block = self.render_block(frames)
        outdata[:, 0] = block

    def close(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        self.available = False
