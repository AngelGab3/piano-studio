"""Audio backends for piano-studio: FluidSynth (.sf2, multi-channel split + drum clicks) + FeltPianoSynth fallback."""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
from pathlib import Path
import threading
import time

import numpy as np

from piano_studio.gm_instruments import FAVORITE_PROGRAMS, instrument_name
from piano_studio.theory import midi_to_freq, midi_to_name

try:
    import sounddevice as sd
except Exception:  # pragma: no cover - optional runtime dependency fallback
    sd = None  # type: ignore[assignment]


SAMPLE_RATE = 44100
BLOCK_SIZE = 512

DEFAULT_SOUNDFONT_DIRS: tuple[Path, ...] = (
    Path(__file__).resolve().parents[2] / "soundfonts",
    Path.home() / ".local" / "share" / "soundfonts",
)

_FLUIDSYNTH_CANDIDATES: tuple[str, ...] = (
    "/opt/homebrew/lib/libfluidsynth.dylib",
    "/usr/local/lib/libfluidsynth.dylib",
    "libfluidsynth.3.dylib",
    "libfluidsynth.dylib",
)


def discover_soundfonts(extra_dirs: tuple[Path, ...] | list[Path] = ()) -> list[Path]:
    """Return sorted list of unique .sf2 SoundFont files found on disk."""
    seen: set[Path] = set()
    results: list[Path] = []
    for directory in (*extra_dirs, *DEFAULT_SOUNDFONT_DIRS):
        if directory.is_dir():
            for path in sorted(directory.glob("*.sf2")):
                resolved = path.resolve()
                if resolved not in seen and resolved.is_file():
                    seen.add(resolved)
                    results.append(resolved)
    return results


def _load_fluidsynth_lib() -> ctypes.CDLL | None:
    for candidate in _FLUIDSYNTH_CANDIDATES:
        try:
            lib = ctypes.CDLL(candidate)
            break
        except OSError:
            continue
    else:
        return None

    lib.new_fluid_settings.restype = ctypes.c_void_p
    lib.delete_fluid_settings.argtypes = [ctypes.c_void_p]
    lib.fluid_settings_setstr.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
    lib.fluid_settings_setnum.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_double]
    lib.fluid_settings_setint.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]

    lib.new_fluid_synth.argtypes = [ctypes.c_void_p]
    lib.new_fluid_synth.restype = ctypes.c_void_p
    lib.delete_fluid_synth.argtypes = [ctypes.c_void_p]

    lib.fluid_synth_sfload.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    lib.fluid_synth_sfload.restype = ctypes.c_int
    lib.fluid_synth_program_select.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
    ]
    lib.fluid_synth_noteon.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    lib.fluid_synth_noteoff.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    lib.fluid_synth_cc.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    lib.fluid_synth_all_notes_off.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.fluid_synth_set_reverb_on.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.fluid_synth_set_chorus_on.argtypes = [ctypes.c_void_p, ctypes.c_int]

    lib.new_fluid_audio_driver.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.new_fluid_audio_driver.restype = ctypes.c_void_p
    lib.delete_fluid_audio_driver.argtypes = [ctypes.c_void_p]
    return lib


class FluidSynthBackend:
    """Real-time SoundFont2 synthesizer backed by libfluidsynth + CoreAudio."""

    def __init__(self, soundfont_path: Path, *, start_driver: bool = True) -> None:
        lib = _load_fluidsynth_lib()
        if lib is None:
            raise RuntimeError("libfluidsynth not found")

        self._lib = lib
        self._lock = threading.Lock()
        self._sfid = -1
        self.soundfont_path = soundfont_path
        self.channel_programs: dict[int, int] = {0: 0, 1: 32}
        self.reverb_on = True
        self.chorus_on = False

        self._settings = lib.new_fluid_settings()
        if not self._settings:
            raise RuntimeError("Failed to create FluidSynth settings")

        lib.fluid_settings_setnum(self._settings, b"synth.gain", 0.7)
        lib.fluid_settings_setint(self._settings, b"synth.reverb.active", 1)
        lib.fluid_settings_setint(self._settings, b"synth.chorus.active", 0)
        if start_driver:
            lib.fluid_settings_setstr(self._settings, b"audio.driver", b"coreaudio")
            lib.fluid_settings_setint(self._settings, b"audio.periods", 2)
            lib.fluid_settings_setint(self._settings, b"audio.period-size", 256)

        self._synth = lib.new_fluid_synth(self._settings)
        if not self._synth:
            lib.delete_fluid_settings(self._settings)
            raise RuntimeError("Failed to create FluidSynth instance")

        self._driver = None
        try:
            self.load_soundfont(soundfont_path)
            if start_driver:
                self._driver = lib.new_fluid_audio_driver(self._settings, self._synth)
                if not self._driver:
                    raise RuntimeError("Failed to start FluidSynth CoreAudio driver")
        except Exception:
            self.close()
            raise

    @property
    def program(self) -> int:
        return self.channel_programs.get(0, 0)

    def load_soundfont(self, soundfont_path: Path) -> None:
        with self._lock:
            sfid = int(self._lib.fluid_synth_sfload(self._synth, str(soundfont_path).encode("utf-8"), 1))
            if sfid < 0:
                raise RuntimeError(f"Failed to load SoundFont: {soundfont_path}")
            self._sfid = sfid
            self.soundfont_path = soundfont_path
            for chan, prog in self.channel_programs.items():
                self._lib.fluid_synth_program_select(self._synth, chan, self._sfid, 0, prog)

    def set_program(self, program: int, channel: int = 0) -> None:
        clamped = max(0, min(127, int(program)))
        with self._lock:
            if self._synth and self._sfid >= 0:
                self._lib.fluid_synth_all_notes_off(self._synth, int(channel))
                self._lib.fluid_synth_program_select(self._synth, int(channel), self._sfid, 0, clamped)
            self.channel_programs[int(channel)] = clamped

    def note_on(self, midi: int, velocity: int = 90, channel: int = 0) -> None:
        vel = max(1, min(127, int(velocity)))
        with self._lock:
            if self._synth:
                self._lib.fluid_synth_noteon(self._synth, int(channel), int(midi), vel)

    def note_off(self, midi: int, channel: int = 0) -> None:
        with self._lock:
            if self._synth:
                self._lib.fluid_synth_noteoff(self._synth, int(channel), int(midi))

    def set_sustain(self, on: bool, channel: int = 0) -> None:
        with self._lock:
            if self._synth:
                self._lib.fluid_synth_cc(self._synth, int(channel), 64, 127 if on else 0)

    def play_click(self, accent: bool = False) -> None:
        """Play GM channel 9 Hi/Lo Wood Block metronome click."""
        note = 76 if accent else 77
        vel = 108 if accent else 76
        self.note_on(note, vel, channel=9)
        timer = threading.Timer(0.08, self.note_off, args=(note, 9))
        timer.daemon = True
        timer.start()

    def set_reverb(self, on: bool) -> None:
        with self._lock:
            self.reverb_on = bool(on)
            if self._synth:
                self._lib.fluid_synth_set_reverb_on(self._synth, 1 if on else 0)

    def set_chorus(self, on: bool) -> None:
        with self._lock:
            self.chorus_on = bool(on)
            if self._synth:
                self._lib.fluid_synth_set_chorus_on(self._synth, 1 if on else 0)

    def all_notes_off(self, channel: int = 0) -> None:
        with self._lock:
            if self._synth:
                self._lib.fluid_synth_all_notes_off(self._synth, int(channel))

    def close(self) -> None:
        with self._lock:
            if self._driver:
                try:
                    self._lib.delete_fluid_audio_driver(self._driver)
                except Exception:
                    pass
                self._driver = None
            if self._synth:
                try:
                    self._lib.delete_fluid_synth(self._synth)
                except Exception:
                    pass
                self._synth = None
            if self._settings:
                try:
                    self._lib.delete_fluid_settings(self._settings)
                except Exception:
                    pass
                self._settings = None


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

    def play_click(self, accent: bool = False) -> None:
        self.note_on(96 if accent else 88, velocity=100 if accent else 70, auto_release=0.05)

    def play_preview(self, notes: tuple[int, ...] | list[int], duration: float = 0.9) -> None:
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
        outdata[:, 0] = self.render_block(frames)

    def close(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        self.available = False


class PianoAudioEngine:
    """Unified audio engine with FluidSynth 2-channel split, drum clicks, and FeltPianoSynth fallback."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        start_driver: bool = True,
        soundfonts_dir: Path | None = None,
    ) -> None:
        self.enabled: bool = enabled
        self.program: int = 0       # Channel 0: right / main hand
        self.left_program: int = 32  # Channel 1: left hand when split is active (Acoustic Bass)
        self.split_enabled: bool = False
        self.split_point: int = 60  # C4
        self._note_channels: dict[int, int] = {}
        self._chan_lock = threading.Lock()

        self.reverb_on: bool = True
        self.chorus_on: bool = False
        extra = (soundfonts_dir,) if soundfonts_dir is not None else ()
        self.soundfonts: list[Path] = discover_soundfonts(extra)
        self._sf_index: int = 0

        self._fluid: FluidSynthBackend | None = None
        self._felt: FeltPianoSynth | None = None

        if self.soundfonts:
            try:
                self._fluid = FluidSynthBackend(self.soundfonts[0], start_driver=start_driver)
                self.reverb_on = self._fluid.reverb_on
                self.chorus_on = self._fluid.chorus_on
            except Exception:
                self._fluid = None

        if self._fluid is None:
            self._felt = FeltPianoSynth(enabled=enabled, start_stream=start_driver)

    @property
    def backend_name(self) -> str:
        return "FluidSynth" if self._fluid is not None else "Felt Synth"

    @property
    def soundfont_name(self) -> str:
        if self._fluid is not None:
            return self._fluid.soundfont_path.name
        return "Built-in"

    @property
    def instrument_label(self) -> str:
        if self._fluid is None:
            return "Felt Piano (Built-in)"
        return f"#{self.program:03d} {instrument_name(self.program)}"

    @property
    def left_instrument_label(self) -> str:
        if self._fluid is None:
            return "Felt Piano (Built-in)"
        return f"#{self.left_program:03d} {instrument_name(self.left_program)}"

    @property
    def split_point_name(self) -> str:
        return midi_to_name(self.split_point)

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        if self._fluid is not None and not enabled:
            self._fluid.all_notes_off(0)
            self._fluid.all_notes_off(1)
        if self._felt is not None:
            self._felt.set_enabled(enabled)

    def set_program(self, program: int, hand: str = "right") -> None:
        clamped = max(0, min(127, int(program)))
        if hand == "left":
            self.left_program = clamped
            if self._fluid is not None:
                self._fluid.set_program(clamped, channel=1)
        else:
            self.program = clamped
            if self._fluid is not None:
                self._fluid.set_program(clamped, channel=0)

    def cycle_favorite(self, step: int = 1, hand: str = "right") -> int:
        current = self.left_program if hand == "left" else self.program
        if current in FAVORITE_PROGRAMS:
            idx = FAVORITE_PROGRAMS.index(current)
            next_prog = FAVORITE_PROGRAMS[(idx + step) % len(FAVORITE_PROGRAMS)]
        else:
            next_prog = FAVORITE_PROGRAMS[0]
        self.set_program(next_prog, hand=hand)
        return next_prog

    def toggle_split(self) -> bool:
        self.split_enabled = not self.split_enabled
        if self._fluid is not None:
            self._fluid.all_notes_off(0)
            self._fluid.all_notes_off(1)
        with self._chan_lock:
            self._note_channels.clear()
        return self.split_enabled

    def shift_split_point(self, delta: int) -> int:
        self.split_point = max(36, min(84, self.split_point + int(delta)))
        return self.split_point

    def cycle_soundfont(self) -> str:
        if self._fluid is None or len(self.soundfonts) <= 1:
            return self.soundfont_name
        self._sf_index = (self._sf_index + 1) % len(self.soundfonts)
        sf_path = self.soundfonts[self._sf_index]
        self._fluid.load_soundfont(sf_path)
        return self.soundfont_name

    def toggle_reverb(self) -> bool:
        self.reverb_on = not self.reverb_on
        if self._fluid is not None:
            self._fluid.set_reverb(self.reverb_on)
        return self.reverb_on

    def toggle_chorus(self) -> bool:
        self.chorus_on = not self.chorus_on
        if self._fluid is not None:
            self._fluid.set_chorus(self.chorus_on)
        return self.chorus_on

    def play_click(self, accent: bool = False) -> None:
        if not self.enabled:
            return
        if self._fluid is not None:
            self._fluid.play_click(accent=accent)
        elif self._felt is not None:
            self._felt.play_click(accent=accent)

    def note_on(
        self,
        midi: int,
        velocity: int = 90,
        auto_release: float | None = None,
        channel: int | None = None,
    ) -> None:
        if not self.enabled:
            return
        if channel is None:
            chan = 1 if (self.split_enabled and midi < self.split_point) else 0
        else:
            chan = int(channel)

        with self._chan_lock:
            self._note_channels[midi] = chan

        if self._fluid is not None:
            self._fluid.note_on(midi, velocity, channel=chan)
            if auto_release is not None:
                timer = threading.Timer(auto_release, self._fluid.note_off, args=(midi, chan))
                timer.daemon = True
                timer.start()
        elif self._felt is not None:
            self._felt.note_on(midi, velocity, auto_release=auto_release)

    def note_off(self, midi: int) -> None:
        with self._chan_lock:
            chan = self._note_channels.pop(midi, 0)
        if self._fluid is not None:
            self._fluid.note_off(midi, channel=chan)
        elif self._felt is not None:
            self._felt.note_off(midi)

    def set_sustain(self, on: bool) -> None:
        if self._fluid is not None:
            self._fluid.set_sustain(on, channel=0)
            self._fluid.set_sustain(on, channel=1)
        elif self._felt is not None:
            self._felt.set_sustain(on)

    def play_preview(
        self,
        notes: tuple[int, ...] | list[int],
        duration: float = 0.9,
        channel: int | None = None,
    ) -> None:
        if not self.enabled:
            return
        for idx, midi in enumerate(notes):
            def _trigger(n: int = midi, delay: float = idx * 0.12) -> None:
                if delay > 0:
                    time.sleep(delay)
                self.note_on(n, velocity=82, auto_release=duration, channel=channel)

            threading.Thread(target=_trigger, daemon=True).start()

    def close(self) -> None:
        if self._fluid is not None:
            self._fluid.close()
            self._fluid = None
        if self._felt is not None:
            self._felt.close()
            self._felt = None
