"""Main Textual TUI application for piano-studio (Sequoia Monochrome Light)."""

from __future__ import annotations

from pathlib import Path

from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.widgets import ContentSwitcher, Static

from piano_studio.gm_instruments import FAVORITE_PROGRAMS, instrument_name
from piano_studio.metronome import MetronomeEngine
from piano_studio.midi_engine import MidiEngine
from piano_studio.synth import PianoAudioEngine
from piano_studio.telemetry import SessionTelemetry
from piano_studio.theory import TrainerEngine
from piano_studio.widgets import (
    BrailleArtWidget,
    HeatmapWidget,
    PianoKeyboardWidget,
    WaterfallWidget,
)

# Virtual MacBook keyboard mapping (chromatic octave starting at octave * 12)
VIRTUAL_KEY_OFFSETS: dict[str, int] = {
    "a": 0,   # C
    "w": 1,   # C#
    "s": 2,   # D
    "e": 3,   # D#
    "d": 4,   # E
    "f": 5,   # F
    "t": 6,   # F#
    "g": 7,   # G
    "y": 8,   # G#
    "h": 9,   # A
    "u": 10,  # A#
    "j": 11,  # B
    "k": 12,  # C (next octave)
}

RECORDINGS_DIR = Path(__file__).resolve().parents[2] / "recordings"


class PianoStudioApp(App[None]):
    """Unified 88-key MIDI visualizer, trainer, telemetry, Braille art, and FluidSynth TUI."""

    TITLE = "piano-studio"
    CSS = """
    Screen {
        background: #edeef2;
        color: #282930;
    }

    #header-bar {
        height: 2;
        background: #e3e4eb;
        color: #282930;
        border-bottom: solid #d4d5dc;
        padding: 0 2;
        content-align: left middle;
    }

    #mode-switcher {
        height: 1fr;
        background: #edeef2;
    }

    #studio-readout {
        height: 5;
        background: #edeef2;
        border-bottom: solid #d4d5dc;
        padding: 0 2;
        content-align: center middle;
    }

    #trainer-panel {
        height: 1fr;
        padding: 1 3;
        background: #edeef2;
    }

    #telemetry-summary {
        height: 6;
        padding: 1 2;
        border-bottom: solid #d4d5dc;
        background: #e9eaef;
    }

    #art-caption {
        height: 2;
        padding: 0 2;
        border-top: solid #d4d5dc;
        background: #e9eaef;
        color: #525666;
        content-align: center middle;
    }

    #sounds-panel {
        height: 1fr;
        padding: 1 3;
        background: #edeef2;
    }

    #footer-bar {
        height: 1;
        background: #d4d5dc;
        color: #282930;
        padding: 0 1;
    }
    """

    BINDINGS = [
        Binding("q", "quit", "Quit", show=False),
        Binding("1", "mode('studio')", "Studio", show=False),
        Binding("2", "mode('trainer')", "Trainer", show=False),
        Binding("3", "mode('telemetry')", "Telemetry", show=False),
        Binding("4", "mode('art')", "Art", show=False),
        Binding("5", "mode('sounds')", "Sounds", show=False),
        Binding("s", "cycle_sound", "Sound", show=False),
        Binding("d", "toggle_demo", "Demo", show=False),
        Binding("m", "toggle_synth", "Audio", show=False),
        Binding("g", "toggle_companion", "Companion", show=False),
        Binding("p", "toggle_play_mode", "Keys", show=False),
        Binding("R", "toggle_recording", "Record", show=False),
        Binding("t", "cycle_trainer_mode", "Drill", show=False),
        Binding("n", "skip_challenge", "Skip", show=False),
        Binding("r", "replay_prompt", "Replay", show=False),
        Binding("x", "reset_telemetry", "Reset", show=False),
        Binding("f", "toggle_sounds_filter", "Filter", show=False),
        Binding("v", "toggle_reverb", "Reverb", show=False),
        Binding("c", "toggle_chorus", "Chorus", show=False),
        Binding("l", "cycle_soundfont", "SoundFont", show=False),
        Binding("M", "toggle_metronome", "Metronome", show=False),
        Binding("minus", "adjust_bpm(-5)", "BPM -", show=False),
        Binding("equals_sign", "adjust_bpm(5)", "BPM +", show=False),
        Binding("b", "cycle_signature", "Signature", show=False),
        Binding("S", "toggle_split", "Split", show=False),
        Binding("comma", "shift_split(-1)", "Split -", show=False),
        Binding("full_stop", "shift_split(1)", "Split +", show=False),
        Binding("tab", "toggle_sound_hand", "Hand", show=False, priority=True),
        Binding("up", "sound_cursor(-1)", "Up", show=False),
        Binding("down", "sound_cursor(1)", "Down", show=False),
        Binding("k", "sound_cursor(-1)", "Up", show=False),
        Binding("j", "sound_cursor(1)", "Down", show=False),
        Binding("enter", "select_sound", "Select", show=False),
    ]

    def __init__(
        self,
        *,
        enable_audio: bool = True,
        recordings_dir: Path | None = None,
        soundfonts_dir: Path | None = None,
    ) -> None:
        super().__init__()
        self.recordings_dir = recordings_dir or RECORDINGS_DIR
        self.synth = PianoAudioEngine(
            enabled=enable_audio,
            start_driver=enable_audio,
            soundfonts_dir=soundfonts_dir,
        )
        self.telemetry = SessionTelemetry()
        self.trainer = TrainerEngine()
        self.metronome = MetronomeEngine()
        self.midi = MidiEngine(self.synth, self.telemetry, self.trainer)

        self.active_mode: str = "studio"
        self.play_mode: bool = False
        self.virtual_octave: int = 4  # C4 = MIDI 60
        self.status_message: str = ""

        self.show_all_gm: bool = False
        self.sound_cursor_idx: int = 0
        self.sound_target_hand: str = "right"

    def _sound_catalog(self) -> list[int]:
        if self.show_all_gm:
            return list(range(128))
        return list(FAVORITE_PROGRAMS)

    def compose(self) -> ComposeResult:
        yield Static(id="header-bar")
        with ContentSwitcher(id="mode-switcher", initial="studio"):
            with Vertical(id="studio"):
                yield Static(id="studio-readout")
                yield WaterfallWidget(id="waterfall")
            with Vertical(id="trainer"):
                yield Static(id="trainer-panel")
            with Vertical(id="telemetry"):
                yield Static(id="telemetry-summary")
                yield HeatmapWidget(id="heatmap")
            with Vertical(id="art"):
                yield BrailleArtWidget(id="braille-art")
                yield Static(id="art-caption")
            with Vertical(id="sounds"):
                yield Static(id="sounds-panel")
        yield PianoKeyboardWidget(id="piano-keyboard")
        yield Static(id="footer-bar")

    def on_mount(self) -> None:
        self.midi.scan_and_connect(force=True)
        self._refresh_ui()
        self.set_interval(1 / 30, self._on_tick)

    def on_unmount(self) -> None:
        self.midi.close()

    def _on_tick(self) -> None:
        if not self.is_mounted:
            return
        self.midi.tick()
        beat = self.metronome.tick()
        if beat is not None:
            self.synth.play_click(accent=(beat == 1))
        self._refresh_ui()

    def _refresh_ui(self) -> None:
        if not self.is_mounted:
            return
        active = self.midi.active_notes()
        chord = self.midi.active_chord()

        # Header
        port_txt = (
            f"MIDI: {self.midi.connected_port_name}"
            if self.midi.connected_port_name
            else "MIDI: No USB"
        )
        audio_txt = "ON" if self.synth.enabled else "OFF"
        rec_txt = "  ● REC" if self.telemetry.is_recording else ""
        demo_txt = "  DEMO" if self.midi.demo_enabled else ""
        arp_txt = "  ARP" if self.midi.companion_enabled else ""
        split_txt = f"  SPLIT@{self.synth.split_point_name}" if self.synth.split_enabled else ""
        metro_txt = (
            f"  {self.metronome.bpm}bpm {self.metronome.visual_dots()}"
            if self.metronome.enabled
            else ""
        )
        keys_txt = f"  KEYS(C{self.virtual_octave})" if self.play_mode else ""
        mode_tabs = " ".join(
            f"[bold reverse] {idx} {label} [/]" if self.active_mode == key else f" {idx} {label} "
            for idx, key, label in (
                (1, "studio", "Studio"),
                (2, "trainer", "Trainer"),
                (3, "telemetry", "Telemetry"),
                (4, "art", "Art"),
                (5, "sounds", "Sounds"),
            )
        )
        self.query_one("#header-bar", Static).update(
            f"{mode_tabs}  │  {port_txt}  │  {self.synth.instrument_label}  │  Audio:{audio_txt}"
            f"{split_txt}{metro_txt}{keys_txt}{demo_txt}{arp_txt}{rec_txt}"
        )

        # Active mode panel
        if self.active_mode == "studio":
            scales = "  ·  ".join(chord.suggested_scales) if chord.suggested_scales else "—"
            notes_str = "  ".join(chord.note_names) if chord.note_names else "—"
            intervals_str = " ".join(chord.intervals) if chord.intervals else "—"
            pedal_str = "SUS ON" if self.midi.sustain_on else "SUS off"
            metro_line = (
                f"Metronome: {self.metronome.bpm} BPM {self.metronome.signature_label} {self.metronome.visual_dots()}"
                if self.metronome.enabled
                else f"Metronome: OFF ({self.metronome.bpm} BPM {self.metronome.signature_label})"
            )
            if self.synth.split_enabled:
                third_line = (
                    f"Split @{self.synth.split_point_name}: LH {self.synth.left_instrument_label}  │  "
                    f"RH {self.synth.instrument_label}"
                )
            else:
                third_line = f"Scales: {scales}   │   {metro_line}"
            self.query_one("#studio-readout", Static).update(
                f"[bold]{chord.name}[/]   [dim]{chord.quality}[/]   │   {pedal_str}   │   "
                f"Vel: {self.midi.last_velocity:>3}   │   {metro_line if self.synth.split_enabled else ''}\n"
                f"Notes: {notes_str}   │   Intervals: {intervals_str}\n"
                f"{third_line}"
            )
            self.query_one("#waterfall", WaterfallWidget).update_events(self.midi.recent_events(3.0))

        elif self.active_mode == "trainer":
            ch = self.trainer.challenge
            staff_block = f"\n{ch.staff_ascii}\n" if ch.staff_ascii else "\n"
            held_str = ", ".join(chord.note_names) if chord.note_names else "—"
            self.query_one("#trainer-panel", Static).update(
                f"[bold]MODE: {self.trainer.mode.upper()}[/]    "
                f"Streak: {self.trainer.streak} (Best: {self.trainer.best_streak})    "
                f"Accuracy: {self.trainer.accuracy:.0f}%    "
                f"Avg: {self.trainer.avg_response_time:.1f}s\n"
                f"{'─' * 68}\n\n"
                f"   [bold reverse]  {ch.prompt_label}  [/]\n"
                f"   {ch.hint}\n"
                f"{staff_block}\n"
                f"   Playing: {held_str}  ({chord.name})\n"
                f"   {self.trainer.last_feedback}\n\n"
                f"   [dim]t: cycle drill   r: replay audio   n: skip[/]"
            )

        elif self.active_mode == "telemetry":
            elapsed = self.telemetry.elapsed_seconds
            mins, secs = divmod(elapsed, 60)
            saved = (
                f"Last saved: {self.telemetry.last_saved_path.name}"
                if self.telemetry.last_saved_path
                else "Press Shift+R to record a .mid session"
            )
            if self.status_message:
                saved = self.status_message
            self.query_one("#telemetry-summary", Static).update(
                f"[bold]SESSION TELEMETRY[/]   │   Time: {mins:02d}:{secs:02d}   │   "
                f"Notes: {self.telemetry.total_notes}   │   Est. BPM: {self.telemetry.estimated_bpm:.0f}\n"
                f"Dynamics (Velocity): avg {self.telemetry.avg_velocity:.0f}  "
                f"(min {self.telemetry.min_velocity} / max {self.telemetry.max_velocity})   │   "
                f"{saved}"
            )
            lh, rh = self.telemetry.left_right_ratio
            self.query_one("#heatmap", HeatmapWidget).update_stats(self.telemetry.key_counts, lh, rh)

        elif self.active_mode == "art":
            self.query_one("#braille-art", BrailleArtWidget).update_state(active, self.midi.sustain_on)
            self.query_one("#art-caption", Static).update(
                f"{chord.name}   ·   {len(active)} active voices   ·   "
                f"Sustain: {'ON' if self.midi.sustain_on else 'OFF'}   ·   "
                f"Companion Arp: {'ON' if self.midi.companion_enabled else 'OFF'}"
            )

        elif self.active_mode == "sounds":
            catalog = self._sound_catalog()
            self.sound_cursor_idx = max(0, min(len(catalog) - 1, self.sound_cursor_idx))
            view_rows = max(8, self.size.height - 18)
            start = max(0, min(self.sound_cursor_idx - view_rows // 2, len(catalog) - view_rows))
            end = min(len(catalog), start + view_rows)

            active_prog = self.synth.left_program if self.sound_target_hand == "left" else self.synth.program
            lines: list[str] = []
            for idx in range(start, end):
                prog = catalog[idx]
                name = instrument_name(prog)
                is_cursor = idx == self.sound_cursor_idx
                is_active = prog == active_prog
                pointer = "▶ " if is_cursor else "  "
                badge = "  ● ACTIVE" if is_active else ""
                row = f"{pointer}#{prog:03d}  {name}{badge}"
                if is_cursor:
                    lines.append(f"[bold reverse]{row:<48}[/]")
                elif is_active:
                    lines.append(f"[bold]{row}[/]")
                else:
                    lines.append(row)

            filter_lbl = "All 128 GM" if self.show_all_gm else f"Favorites ({len(FAVORITE_PROGRAMS)})"
            rev_lbl = "ON" if self.synth.reverb_on else "OFF"
            cho_lbl = "ON" if self.synth.chorus_on else "OFF"
            split_lbl = f"ON @ {self.synth.split_point_name}" if self.synth.split_enabled else "OFF"
            hand_lbl = "LEFT (SPLIT)" if self.sound_target_hand == "left" else "RIGHT / MAIN"
            sf_count = len(self.synth.soundfonts)
            sf_hint = f" ({sf_count} .sf2)" if sf_count > 1 else ""
            header = (
                f"[bold]SOUND ENGINE: {self.synth.backend_name}[/]  ·  "
                f"{self.synth.soundfont_name}{sf_hint}   │   "
                f"Split: {split_lbl}   │   Editing: [bold reverse] {hand_lbl} [/]\n"
                f"RH: [bold]{self.synth.instrument_label}[/]   │   "
                f"LH: [bold]{self.synth.left_instrument_label}[/]   │   "
                f"Rev:{rev_lbl}  Cho:{cho_lbl}  List:{filter_lbl}\n"
                f"{'─' * 68}\n"
            )
            footer_hint = (
                "\n[dim]Tab: switch hand   ↑/↓ j/k: move   Enter: load & preview   "
                "Shift+S: split   ,/.: split key   f: 16/128   v: rev   c: cho   l: .sf2[/]"
            )
            self.query_one("#sounds-panel", Static).update(header + "\n".join(lines) + footer_hint)

        # Persistent 88-key piano keyboard at bottom
        self.query_one("#piano-keyboard", PianoKeyboardWidget).update_state(
            pressed=dict(self.midi.pressed),
            sustained=set(self.midi.sustained),
            key_counts=self.telemetry.key_counts,
            show_heatmap=(self.active_mode == "telemetry"),
            split_point=(self.synth.split_point if self.synth.split_enabled else None),
        )

        # Footer
        if self.play_mode:
            footer = (
                f"PLAY MODE (C{self.virtual_octave}–C{self.virtual_octave + 1}): "
                "a w s e d f t g y h u j k  │  \\[ / ] oct  │  Space sustain  │  Esc/p exit play mode"
            )
        else:
            footer = (
                "1-5 Views  │  s Sound  │  S Split  │  M Metro (-/= bpm, b sig)  │  "
                "p Keys  │  d Demo  │  m Audio  │  g Arp  │  R Rec  │  q Quit"
            )
        self.query_one("#footer-bar", Static).update(footer)

    def on_key(self, event: events.Key) -> None:
        if not self.play_mode:
            return

        key = event.key
        if key in ("escape", "p"):
            self.play_mode = False
            event.prevent_default()
            event.stop()
            self._refresh_ui()
            return
        if key == "space":
            self.midi.set_sustain(not self.midi.sustain_on)
            event.prevent_default()
            event.stop()
            self._refresh_ui()
            return
        if key in ("[", "left_square_bracket"):
            self.virtual_octave = max(1, self.virtual_octave - 1)
            event.prevent_default()
            event.stop()
            self._refresh_ui()
            return
        if key in ("]", "right_square_bracket"):
            self.virtual_octave = min(7, self.virtual_octave + 1)
            event.prevent_default()
            event.stop()
            self._refresh_ui()
            return
        if key in VIRTUAL_KEY_OFFSETS:
            midi_note = (self.virtual_octave + 1) * 12 + VIRTUAL_KEY_OFFSETS[key]
            self.midi.note_on(midi_note, velocity=96, from_virtual=True, virtual_hold=0.65)
            event.prevent_default()
            event.stop()
            self._refresh_ui()

    def action_mode(self, mode: str) -> None:
        self.active_mode = mode
        self.query_one("#mode-switcher", ContentSwitcher).current = mode
        self._refresh_ui()

    def action_cycle_sound(self) -> None:
        prog = self.synth.cycle_favorite(1, hand="right")
        catalog = self._sound_catalog()
        if prog in catalog and self.sound_target_hand == "right":
            self.sound_cursor_idx = catalog.index(prog)
        self._refresh_ui()

    def action_toggle_sound_hand(self) -> None:
        if self.active_mode != "sounds":
            return
        self.sound_target_hand = "left" if self.sound_target_hand == "right" else "right"
        catalog = self._sound_catalog()
        target_prog = self.synth.left_program if self.sound_target_hand == "left" else self.synth.program
        if target_prog in catalog:
            self.sound_cursor_idx = catalog.index(target_prog)
        self._refresh_ui()

    def action_toggle_sounds_filter(self) -> None:
        if self.active_mode != "sounds":
            return
        self.show_all_gm = not self.show_all_gm
        catalog = self._sound_catalog()
        target_prog = self.synth.left_program if self.sound_target_hand == "left" else self.synth.program
        if target_prog in catalog:
            self.sound_cursor_idx = catalog.index(target_prog)
        else:
            self.sound_cursor_idx = 0
        self._refresh_ui()

    def action_sound_cursor(self, delta: int) -> None:
        if self.active_mode != "sounds":
            return
        catalog = self._sound_catalog()
        self.sound_cursor_idx = (self.sound_cursor_idx + delta) % len(catalog)
        self._refresh_ui()

    def action_select_sound(self) -> None:
        if self.active_mode != "sounds":
            return
        catalog = self._sound_catalog()
        prog = catalog[self.sound_cursor_idx]
        self.synth.set_program(prog, hand=self.sound_target_hand)
        if self.sound_target_hand == "left":
            self.synth.play_preview((48, 52, 55), duration=0.7, channel=1)
        else:
            self.synth.play_preview((60, 64, 67, 71), duration=0.7, channel=0)
        self._refresh_ui()

    def action_toggle_metronome(self) -> None:
        self.metronome.toggle()
        self._refresh_ui()

    def action_adjust_bpm(self, delta: int) -> None:
        self.metronome.adjust_bpm(delta)
        self._refresh_ui()

    def action_cycle_signature(self) -> None:
        self.metronome.cycle_signature()
        self._refresh_ui()

    def action_toggle_split(self) -> None:
        self.synth.toggle_split()
        self._refresh_ui()

    def action_shift_split(self, delta: int) -> None:
        self.synth.shift_split_point(delta)
        self._refresh_ui()

    def action_toggle_reverb(self) -> None:
        if self.active_mode != "sounds":
            return
        self.synth.toggle_reverb()
        self._refresh_ui()

    def action_toggle_chorus(self) -> None:
        if self.active_mode != "sounds":
            return
        self.synth.toggle_chorus()
        self._refresh_ui()

    def action_cycle_soundfont(self) -> None:
        if self.active_mode != "sounds":
            return
        self.synth.cycle_soundfont()
        self._refresh_ui()

    def action_toggle_play_mode(self) -> None:
        self.play_mode = not self.play_mode
        self._refresh_ui()

    def action_toggle_demo(self) -> None:
        self.midi.toggle_demo()
        self._refresh_ui()

    def action_toggle_synth(self) -> None:
        self.synth.set_enabled(not self.synth.enabled)
        self._refresh_ui()

    def action_toggle_companion(self) -> None:
        self.midi.toggle_companion()
        self._refresh_ui()

    def action_toggle_recording(self) -> None:
        if self.telemetry.is_recording:
            path = self.telemetry.stop_recording(self.recordings_dir)
            self.status_message = f"Saved {path.name}"
        else:
            self.telemetry.start_recording()
            self.status_message = "Recording MIDI…"
        self._refresh_ui()

    def action_cycle_trainer_mode(self) -> None:
        if self.active_mode == "trainer":
            self.trainer.cycle_mode()
            self.synth.play_preview(self.trainer.challenge.prompt_notes)
            self._refresh_ui()

    def action_skip_challenge(self) -> None:
        if self.active_mode == "trainer":
            self.trainer.skip()
            self.synth.play_preview(self.trainer.challenge.prompt_notes)
            self._refresh_ui()

    def action_replay_prompt(self) -> None:
        if self.active_mode == "trainer":
            self.synth.play_preview(self.trainer.challenge.prompt_notes)

    def action_reset_telemetry(self) -> None:
        if self.active_mode == "telemetry":
            self.telemetry.reset_stats()
            self.status_message = "Telemetry reset."
            self._refresh_ui()


def main() -> None:
    app = PianoStudioApp(enable_audio=True)
    app.run()


if __name__ == "__main__":
    main()
