"""Main Textual TUI application for piano-studio (Sequoia Monochrome Light)."""

from __future__ import annotations

from pathlib import Path

from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.widgets import ContentSwitcher, Static

from piano_studio.midi_engine import MidiEngine
from piano_studio.synth import FeltPianoSynth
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
    """Unified 88-key MIDI visualizer, trainer, telemetry, and Braille art TUI."""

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
        Binding("d", "toggle_demo", "Demo", show=False),
        Binding("m", "toggle_synth", "Audio", show=False),
        Binding("g", "toggle_companion", "Companion", show=False),
        Binding("p", "toggle_play_mode", "Keys", show=False),
        Binding("R", "toggle_recording", "Record", show=False),
        Binding("t", "cycle_trainer_mode", "Drill", show=False),
        Binding("n", "skip_challenge", "Skip", show=False),
        Binding("r", "replay_prompt", "Replay", show=False),
        Binding("x", "reset_telemetry", "Reset", show=False),
    ]

    def __init__(self, *, enable_audio: bool = True, recordings_dir: Path | None = None) -> None:
        super().__init__()
        self.recordings_dir = recordings_dir or RECORDINGS_DIR
        self.synth = FeltPianoSynth(enabled=enable_audio, start_stream=enable_audio)
        self.telemetry = SessionTelemetry()
        self.trainer = TrainerEngine()
        self.midi = MidiEngine(self.synth, self.telemetry, self.trainer)

        self.active_mode: str = "studio"
        self.play_mode: bool = False
        self.virtual_octave: int = 4  # C4 = MIDI 60
        self.status_message: str = ""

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
        yield PianoKeyboardWidget(id="piano-keyboard")
        yield Static(id="footer-bar")

    def on_mount(self) -> None:
        self.midi.scan_and_connect(force=True)
        self._refresh_ui()
        self.set_interval(1 / 30, self._on_tick)

    def on_unmount(self) -> None:
        self.midi.close()

    def _on_tick(self) -> None:
        self.midi.tick()
        self._refresh_ui()

    def _refresh_ui(self) -> None:
        active = self.midi.active_notes()
        chord = self.midi.active_chord()

        # Header
        port_txt = (
            f"MIDI: {self.midi.connected_port_name}"
            if self.midi.connected_port_name
            else "MIDI: No device (plug USB or press [p]/[d])"
        )
        audio_txt = "ON" if self.synth.enabled else "OFF"
        rec_txt = "  ● REC" if self.telemetry.is_recording else ""
        demo_txt = "  DEMO" if self.midi.demo_enabled else ""
        arp_txt = "  ARP" if self.midi.companion_enabled else ""
        keys_txt = f"  KEYS(C{self.virtual_octave})" if self.play_mode else ""
        mode_tabs = "  ".join(
            f"[bold reverse] {idx} {label} [/]" if self.active_mode == key else f" {idx} {label} "
            for idx, key, label in (
                (1, "studio", "Studio"),
                (2, "trainer", "Trainer"),
                (3, "telemetry", "Telemetry"),
                (4, "art", "Art"),
            )
        )
        self.query_one("#header-bar", Static).update(
            f"{mode_tabs}   │   {port_txt}   │   Audio:{audio_txt}{keys_txt}{demo_txt}{arp_txt}{rec_txt}"
        )

        # Active mode panel
        if self.active_mode == "studio":
            scales = "  ·  ".join(chord.suggested_scales) if chord.suggested_scales else "—"
            notes_str = "  ".join(chord.note_names) if chord.note_names else "—"
            intervals_str = " ".join(chord.intervals) if chord.intervals else "—"
            pedal_str = "SUS ON" if self.midi.sustain_on else "SUS off"
            self.query_one("#studio-readout", Static).update(
                f"[bold]{chord.name}[/]   [dim]{chord.quality}[/]   │   {pedal_str}   │   Vel: {self.midi.last_velocity:>3}\n"
                f"Notes: {notes_str}   │   Intervals: {intervals_str}\n"
                f"Scales: {scales}"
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
                f"   [dim][t] cycle drill   [r] replay audio   [n] skip[/]"
            )

        elif self.active_mode == "telemetry":
            elapsed = self.telemetry.elapsed_seconds
            mins, secs = divmod(elapsed, 60)
            saved = (
                f"Last saved: {self.telemetry.last_saved_path.name}"
                if self.telemetry.last_saved_path
                else "Press [Shift+R] to record a .mid session"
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

        # Persistent 88-key piano keyboard at bottom
        self.query_one("#piano-keyboard", PianoKeyboardWidget).update_state(
            pressed=dict(self.midi.pressed),
            sustained=set(self.midi.sustained),
            key_counts=self.telemetry.key_counts,
            show_heatmap=(self.active_mode == "telemetry"),
        )

        # Footer
        if self.play_mode:
            footer = (
                f"PLAY MODE (C{self.virtual_octave}–C{self.virtual_octave + 1}): "
                "a w s e d f t g y h u j k  │  \\[ / ] oct  │  Space sustain  │  Esc/p exit play mode"
            )
        else:
            footer = (
                "1-4 Views  │  p Play Keys  │  d Demo  │  m Audio  │  "
                "g Companion  │  Shift+R Rec .mid  │  q Quit"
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
