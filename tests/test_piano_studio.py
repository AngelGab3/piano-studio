"""Unit and headless Textual integration tests for piano-studio."""

from __future__ import annotations

import asyncio
from pathlib import Path
import tempfile
import unittest

import mido
import numpy as np

from piano_studio.app import PianoStudioApp
from piano_studio.metronome import MetronomeEngine
from piano_studio.synth import FeltPianoSynth, FluidSynthBackend, PianoAudioEngine, discover_soundfonts
from piano_studio.telemetry import SessionTelemetry
from piano_studio.theory import TrainerEngine, detect_chord, midi_to_name


class TheoryTests(unittest.TestCase):
    def test_chord_detection_core(self) -> None:
        self.assertEqual(detect_chord(set()).name, "—")
        self.assertEqual(detect_chord({60}).name, "C")
        self.assertEqual(detect_chord({60, 64, 67}).name, "C")
        self.assertEqual(detect_chord({60, 63, 67}).name, "Cm")
        self.assertEqual(detect_chord({60, 64, 67, 71}).name, "Cmaj7")
        self.assertEqual(detect_chord({50, 57, 60, 64, 65}).name, "Dm9")
        self.assertEqual(detect_chord({55, 59, 62, 65}).name, "G7")
        self.assertEqual(detect_chord({52, 60, 67}).name, "C/E")
        self.assertEqual(midi_to_name(60), "C4")

    def test_trainer_modes_and_validation(self) -> None:
        trainer = TrainerEngine(seed=42)
        for expected_mode in ("chords", "intervals", "notes"):
            self.assertEqual(trainer.mode, expected_mode)
            target_notes = set(trainer.challenge.prompt_notes)
            self.assertTrue(trainer.evaluate(target_notes))
            self.assertGreaterEqual(trainer.streak, 1)
            if expected_mode == "notes":
                self.assertIn("𝄞", trainer.challenge.staff_ascii)
            trainer.cycle_mode()


class TelemetryTests(unittest.TestCase):
    def test_stats_and_midi_export(self) -> None:
        tel = SessionTelemetry()
        tel.start_recording()
        tel.record_note_on(48, 80)  # LH
        tel.record_note_on(64, 100)  # RH
        tel.record_sustain(True)
        tel.record_note_off(48)
        tel.record_note_off(64)
        tel.record_sustain(False)

        self.assertEqual(tel.total_notes, 2)
        self.assertEqual(tel.left_hand_notes, 1)
        self.assertEqual(tel.right_hand_notes, 1)
        self.assertEqual(tel.key_counts[48], 1)
        self.assertEqual(tel.key_counts[64], 1)
        self.assertEqual(tel.left_right_ratio, (50.0, 50.0))

        with tempfile.TemporaryDirectory() as tmp:
            out_path = tel.stop_recording(Path(tmp))
            self.assertTrue(out_path.exists())
            parsed = mido.MidiFile(str(out_path))
            note_ons = [m for m in parsed.tracks[0] if m.type == "note_on"]
            self.assertEqual(len(note_ons), 2)


class SynthTests(unittest.TestCase):
    def test_dsp_buffer_finite_and_bounded(self) -> None:
        synth = FeltPianoSynth(enabled=True, start_stream=False)
        synth.note_on(60, 100)
        synth.note_on(64, 90)
        synth.note_on(67, 95)
        block = synth.render_block(512)
        self.assertEqual(block.dtype, np.float32)
        self.assertEqual(block.shape, (512,))
        self.assertTrue(np.all(np.isfinite(block)))
        self.assertLessEqual(float(np.max(np.abs(block))), 1.0)
        self.assertGreater(float(np.max(np.abs(block))), 0.01)


class FluidSynthTests(unittest.TestCase):
    def test_fluidsynth_loads_generaluser_headless(self) -> None:
        soundfonts = discover_soundfonts()
        self.assertTrue(soundfonts, "Expected at least one .sf2 SoundFont in soundfonts/")
        backend = FluidSynthBackend(soundfonts[0], start_driver=False)
        try:
            for prog in (0, 4, 89):
                backend.set_program(prog)
                self.assertEqual(backend.program, prog)
            backend.set_reverb(False)
            self.assertFalse(backend.reverb_on)
            backend.set_reverb(True)
            self.assertTrue(backend.reverb_on)
            backend.set_chorus(True)
            self.assertTrue(backend.chorus_on)
            backend.set_sustain(True)
            backend.note_on(60, 96)
            backend.note_off(60)
            backend.set_sustain(False)
        finally:
            backend.close()


class MetronomeTests(unittest.TestCase):
    def test_metronome_beats_bpm_and_signatures(self) -> None:
        m = MetronomeEngine(bpm=120)
        self.assertEqual(m.adjust_bpm(-200), 40)
        self.assertEqual(m.adjust_bpm(500), 220)
        m.bpm = 120  # 0.5s per beat
        self.assertEqual(m.signature_label, "4/4")
        self.assertTrue(m.toggle(now=10.0))
        self.assertEqual(m.tick(now=10.0), 1)
        self.assertIn("◆", m.visual_dots())
        self.assertIsNone(m.tick(now=10.2))
        self.assertEqual(m.tick(now=10.5), 2)
        self.assertIn("●", m.visual_dots())
        self.assertEqual(m.cycle_signature(), "3/4")
        self.assertEqual(m.beats_per_bar, 3)


class SplitAndClickTests(unittest.TestCase):
    def test_split_routing_and_drum_clicks_headless(self) -> None:
        engine = PianoAudioEngine(enabled=True, start_driver=False)
        try:
            self.assertEqual(engine.backend_name, "FluidSynth")
            self.assertTrue(engine.toggle_split())
            engine.set_program(32, hand="left")
            engine.set_program(4, hand="right")
            self.assertEqual(engine.left_program, 32)
            self.assertEqual(engine.program, 4)

            engine.note_on(48, 90)  # below C4 -> channel 1
            engine.note_on(64, 90)  # above C4 -> channel 0
            self.assertEqual(engine._note_channels[48], 1)
            self.assertEqual(engine._note_channels[64], 0)

            # Shifting split point and turning off mid-note must still release cleanly
            engine.shift_split_point(2)
            self.assertEqual(engine.split_point, 62)
            engine.note_off(48)
            engine.note_off(64)
            engine.play_click(accent=True)
            engine.play_click(accent=False)
        finally:
            engine.close()


class AppHeadlessTests(unittest.TestCase):
    def test_tui_views_sounds_play_mode_demo_and_recording(self) -> None:
        async def _run() -> None:
            with tempfile.TemporaryDirectory() as tmp:
                rec_dir = Path(tmp)
                app = PianoStudioApp(enable_audio=False, recordings_dir=rec_dir)
                async with app.run_test(size=(120, 36)) as pilot:
                    await pilot.pause()
                    self.assertEqual(app.active_mode, "studio")

                    # Switch through all 5 modes
                    for key, mode in (
                        ("2", "trainer"),
                        ("3", "telemetry"),
                        ("4", "art"),
                        ("5", "sounds"),
                        ("1", "studio"),
                    ):
                        await pilot.press(key)
                        await pilot.pause()
                        self.assertEqual(app.active_mode, mode)

                    # Quick cycle sound with 's'
                    await pilot.press("s")
                    await pilot.pause()
                    self.assertNotEqual(app.synth.program, 0)

                    # Test Sounds tab browsing, filter toggle, and FX toggles
                    await pilot.press("5")
                    await pilot.pause()
                    await pilot.press("f")
                    await pilot.pause()
                    self.assertTrue(app.show_all_gm)
                    await pilot.press("down")
                    await pilot.press("enter")
                    await pilot.pause()
                    initial_rev = app.synth.reverb_on
                    await pilot.press("v")
                    self.assertNotEqual(app.synth.reverb_on, initial_rev)
                    initial_cho = app.synth.chorus_on
                    await pilot.press("c")
                    self.assertNotEqual(app.synth.chorus_on, initial_cho)

                    # Assign left-hand instrument via Tab in Sounds tab
                    await pilot.press("tab")
                    await pilot.pause()
                    self.assertEqual(app.sound_target_hand, "left")
                    await pilot.press("down")
                    await pilot.press("enter")
                    await pilot.pause()
                    self.assertNotEqual(app.synth.left_program, 32)

                    # Test Metronome (M, =, -, b) and Split (S, ., ,)
                    await pilot.press("M")
                    self.assertTrue(app.metronome.enabled)
                    bpm0 = app.metronome.bpm
                    await pilot.press("equals_sign")
                    self.assertEqual(app.metronome.bpm, bpm0 + 5)
                    await pilot.press("minus")
                    self.assertEqual(app.metronome.bpm, bpm0)
                    await pilot.press("b")
                    self.assertEqual(app.metronome.signature_label, "3/4")

                    await pilot.press("S")
                    self.assertTrue(app.synth.split_enabled)
                    sp0 = app.synth.split_point
                    await pilot.press("full_stop")
                    self.assertEqual(app.synth.split_point, sp0 + 1)
                    await pilot.press("comma")
                    self.assertEqual(app.synth.split_point, sp0)

                    # Start recording, play Cm via virtual play mode (a, e, g)
                    await pilot.press("1")
                    await pilot.press("R")
                    self.assertTrue(app.telemetry.is_recording)

                    await pilot.press("p")
                    self.assertTrue(app.play_mode)
                    await pilot.press("a")  # C4
                    await pilot.press("e")  # D#4
                    await pilot.press("g")  # G4
                    await pilot.pause()
                    self.assertEqual(app.midi.active_chord().name, "Cm")

                    # Exit play mode, stop recording, verify .mid written
                    await pilot.press("escape")
                    self.assertFalse(app.play_mode)
                    await pilot.press("R")
                    self.assertFalse(app.telemetry.is_recording)
                    self.assertEqual(len(list(rec_dir.glob("*.mid"))), 1)

                    # Toggle Demo mode on & off
                    await pilot.press("d")
                    self.assertTrue(app.midi.demo_enabled)
                    await pilot.press("d")
                    self.assertFalse(app.midi.demo_enabled)

                    await pilot.press("q")

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
