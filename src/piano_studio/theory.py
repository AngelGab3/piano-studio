"""Music theory utilities, chord detector, and interactive trainer engine."""

from __future__ import annotations

from dataclasses import dataclass, field
import random
import time

from piano_studio import BLACK_PITCH_CLASSES, NOTE_NAMES


def midi_to_name(note: int) -> str:
    """Convert MIDI note number (21..108) to scientific pitch notation (e.g. C4)."""
    octave = (note // 12) - 1
    return f"{NOTE_NAMES[note % 12]}{octave}"


def midi_to_pc_name(note: int) -> str:
    """Return pitch class name without octave."""
    return NOTE_NAMES[note % 12]


def is_black_key(note: int) -> bool:
    """Return True if MIDI note is a sharp/flat black key."""
    return (note % 12) in BLACK_PITCH_CLASSES


def midi_to_freq(note: int) -> float:
    """Convert MIDI note number to frequency in Hz (A4 = 440)."""
    return 440.0 * (2.0 ** ((note - 69) / 12.0))


INTERVAL_NAMES = {
    0: "1",
    1: "b2",
    2: "2",
    3: "b3",
    4: "3",
    5: "4",
    6: "b5",
    7: "5",
    8: "#5",
    9: "6",
    10: "b7",
    11: "7",
}

FULL_INTERVAL_NAMES = {
    1: "Minor 2nd",
    2: "Major 2nd",
    3: "Minor 3rd",
    4: "Major 3rd",
    5: "Perfect 4th",
    6: "Tritone",
    7: "Perfect 5th",
    8: "Minor 6th",
    9: "Major 6th",
    10: "Minor 7th",
    11: "Major 7th",
    12: "Octave",
}

# Ordered by preference/specificity for matching.
CHORD_TEMPLATES: tuple[tuple[str, frozenset[int], str], ...] = (
    ("maj9", frozenset({0, 2, 4, 7, 11}), "Major 9th"),
    ("m9", frozenset({0, 2, 3, 7, 10}), "Minor 9th"),
    ("9", frozenset({0, 2, 4, 7, 10}), "Dominant 9th"),
    ("maj7", frozenset({0, 4, 7, 11}), "Major 7th"),
    ("m7", frozenset({0, 3, 7, 10}), "Minor 7th"),
    ("7", frozenset({0, 4, 7, 10}), "Dominant 7th"),
    ("m7b5", frozenset({0, 3, 6, 10}), "Half-diminished 7th"),
    ("dim7", frozenset({0, 3, 6, 9}), "Diminished 7th"),
    ("6", frozenset({0, 4, 7, 9}), "Major 6th"),
    ("m6", frozenset({0, 3, 7, 9}), "Minor 6th"),
    ("add9", frozenset({0, 2, 4, 7}), "Add 9"),
    ("m(add9)", frozenset({0, 2, 3, 7}), "Minor Add 9"),
    ("maj9", frozenset({0, 2, 4, 11}), "Major 9th (no 5)"),
    ("m9", frozenset({0, 2, 3, 10}), "Minor 9th (no 5)"),
    ("9", frozenset({0, 2, 4, 10}), "Dominant 9th (no 5)"),
    ("maj7", frozenset({0, 4, 11}), "Major 7th (no 5)"),
    ("m7", frozenset({0, 3, 10}), "Minor 7th (no 5)"),
    ("7", frozenset({0, 4, 10}), "Dominant 7th (no 5)"),
    ("", frozenset({0, 4, 7}), "Major"),
    ("m", frozenset({0, 3, 7}), "Minor"),
    ("dim", frozenset({0, 3, 6}), "Diminished"),
    ("aug", frozenset({0, 4, 8}), "Augmented"),
    ("sus2", frozenset({0, 2, 7}), "Suspended 2nd"),
    ("sus4", frozenset({0, 5, 7}), "Suspended 4th"),
    ("5", frozenset({0, 7}), "Power chord"),
)

SCALE_PATTERNS: tuple[tuple[str, frozenset[int]], ...] = (
    ("Major (Ionian)", frozenset({0, 2, 4, 5, 7, 9, 11})),
    ("Natural Minor (Aeolian)", frozenset({0, 2, 3, 5, 7, 8, 10})),
    ("Dorian", frozenset({0, 2, 3, 5, 7, 9, 10})),
    ("Mixolydian", frozenset({0, 2, 4, 5, 7, 9, 10})),
    ("Lydian", frozenset({0, 2, 4, 6, 7, 9, 11})),
    ("Major Pentatonic", frozenset({0, 2, 4, 7, 9})),
    ("Minor Pentatonic", frozenset({0, 3, 5, 7, 10})),
    ("Blues", frozenset({0, 3, 5, 6, 7, 10})),
)


@dataclass
class ChordInfo:
    name: str
    root: str
    quality: str
    intervals: list[str] = field(default_factory=list)
    note_names: list[str] = field(default_factory=list)
    suggested_scales: list[str] = field(default_factory=list)


def suggest_scales(root_pc: int, pcs: frozenset[int]) -> list[str]:
    """Suggest up to 3 compatible scales containing the active pitch classes."""
    matches: list[str] = []
    root_name = NOTE_NAMES[root_pc]
    rel = frozenset((p - root_pc) % 12 for p in pcs)
    for scale_name, pattern in SCALE_PATTERNS:
        if rel.issubset(pattern):
            matches.append(f"{root_name} {scale_name}")
            if len(matches) == 3:
                break
    return matches


def detect_chord(notes: set[int] | frozenset[int] | list[int]) -> ChordInfo:
    """Identify the chord name, inversion, intervals, and compatible scales."""
    if not notes:
        return ChordInfo(name="—", root="—", quality="Waiting for notes…")

    sorted_notes = sorted(notes)
    bass = sorted_notes[0]
    bass_pc = bass % 12
    pcs = frozenset(n % 12 for n in sorted_notes)
    note_names = [midi_to_name(n) for n in sorted_notes]

    if len(pcs) == 1:
        root_name = NOTE_NAMES[bass_pc]
        return ChordInfo(
            name=root_name,
            root=root_name,
            quality="Single note" if len(sorted_notes) == 1 else "Octaves / Unison",
            intervals=["1"],
            note_names=note_names,
            suggested_scales=suggest_scales(bass_pc, pcs),
        )

    best_score = -1
    best_match: tuple[int, str, str, frozenset[int]] | None = None

    for root_pc in sorted(pcs):
        rel = frozenset((p - root_pc) % 12 for p in pcs)
        for suffix, template, quality in CHORD_TEMPLATES:
            if rel == template:
                # Prefer root position (bass == root), then fuller chord definitions
                score = 100 + len(template) * 5 + (25 if root_pc == bass_pc else 0)
                if score > best_score:
                    best_score = score
                    best_match = (root_pc, suffix, quality, rel)

    if best_match is None:
        # Check for dyad interval
        if len(pcs) == 2:
            semitones = (sorted_notes[-1] - bass) % 12 or 12
            interval_label = FULL_INTERVAL_NAMES.get(semitones, f"{semitones} st")
            root_name = NOTE_NAMES[bass_pc]
            return ChordInfo(
                name=f"{root_name} + {NOTE_NAMES[sorted_notes[-1] % 12]}",
                root=root_name,
                quality=f"Interval: {interval_label}",
                intervals=["1", INTERVAL_NAMES.get(semitones % 12, "?")],
                note_names=note_names,
                suggested_scales=suggest_scales(bass_pc, pcs),
            )

        # Fallback: show bass-relative voicing cluster
        rel_list = sorted((p - bass_pc) % 12 for p in pcs)
        root_name = NOTE_NAMES[bass_pc]
        return ChordInfo(
            name=f"{root_name} cluster",
            root=root_name,
            quality="Custom voicing",
            intervals=[INTERVAL_NAMES[r] for r in rel_list],
            note_names=note_names,
            suggested_scales=suggest_scales(bass_pc, pcs),
        )

    root_pc, suffix, quality, rel = best_match
    root_name = NOTE_NAMES[root_pc]
    chord_name = f"{root_name}{suffix}"
    if root_pc != bass_pc:
        chord_name = f"{chord_name}/{NOTE_NAMES[bass_pc]}"
        quality = f"{quality} (inversion)"

    return ChordInfo(
        name=chord_name,
        root=root_name,
        quality=quality,
        intervals=[INTERVAL_NAMES[i] for i in sorted(rel)],
        note_names=note_names,
        suggested_scales=suggest_scales(root_pc, pcs),
    )


# Staff rendering (treble clef E4=64 bottom line -> F5=77 top line)
DIATONIC_INDEX = {0: 0, 1: 0, 2: 1, 3: 1, 4: 2, 5: 3, 6: 3, 7: 4, 8: 4, 9: 5, 10: 5, 11: 6}


def diatonic_step(midi_note: int) -> int:
    octave = (midi_note // 12) - 1
    return octave * 7 + DIATONIC_INDEX[midi_note % 12]


def render_staff_ascii(midi_note: int) -> str:
    """Render a crisp single-note treble clef staff (C4..A5)."""
    target_step = diatonic_step(midi_note)
    accidental = "#" if is_black_key(midi_note) else " "

    # Steps from F5 (top line = 38) down to C4 (middle C ledger = 28)
    lines: list[str] = []
    staff_steps = {38, 36, 34, 32, 30}  # F5, D5, B4, G4, E4
    for step in range(39, 27, -1):
        is_line = step in staff_steps
        fill = "─" if is_line else " "
        clef_hint = "𝄞" if step == 34 else " "
        if step == target_step:
            marker = f"{accidental}●"
        elif step == 28 and target_step == 28:
            marker = f"{accidental}●"
        else:
            marker = f"{fill}{fill}"
        if step == 28 and target_step == 28:
            body = f"────{accidental}●────"
        elif step == 28:
            body = "          "
        elif step == target_step:
            body = f"{fill * 4}{marker}{fill * 4}"
        else:
            body = fill * 10
        lines.append(f"  {clef_hint} {body}")
    return "\n".join(lines)


@dataclass
class TrainerChallenge:
    mode: str  # "chords" | "intervals" | "notes"
    prompt_label: str
    hint: str
    target_pcs: frozenset[int]
    target_midi: int | None
    prompt_notes: tuple[int, ...]
    staff_ascii: str = ""
    created_at: float = field(default_factory=time.monotonic)


CHORD_DRILLS: tuple[tuple[str, tuple[int, ...]], ...] = (
    ("Major", (0, 4, 7)),
    ("Minor", (0, 3, 7)),
    ("Maj7", (0, 4, 7, 11)),
    ("m7", (0, 3, 7, 10)),
    ("7", (0, 4, 7, 10)),
    ("sus4", (0, 5, 7)),
    ("sus2", (0, 2, 7)),
    ("dim", (0, 3, 6)),
    ("add9", (0, 2, 4, 7)),
)


class TrainerEngine:
    """Interactive chord, ear-interval, and staff-reading trainer."""

    MODES = ("chords", "intervals", "notes")

    def __init__(self, seed: int | None = None) -> None:
        self._rng = random.Random(seed)
        self.mode: str = "chords"
        self.streak: int = 0
        self.best_streak: int = 0
        self.correct: int = 0
        self.attempts: int = 0
        self.response_times: list[float] = []
        self.last_feedback: str = "Play the requested notes on your Alesis or virtual keys."
        self.challenge: TrainerChallenge = self._generate_challenge()

    def cycle_mode(self) -> str:
        idx = self.MODES.index(self.mode)
        self.mode = self.MODES[(idx + 1) % len(self.MODES)]
        self.last_feedback = f"Switched trainer mode to {self.mode.upper()}."
        self.challenge = self._generate_challenge()
        return self.mode

    def skip(self) -> TrainerChallenge:
        self.attempts += 1
        self.streak = 0
        self.last_feedback = f"Skipped {self.challenge.prompt_label}."
        self.challenge = self._generate_challenge()
        return self.challenge

    def _generate_challenge(self) -> TrainerChallenge:
        if self.mode == "chords":
            root_pc = self._rng.randint(0, 11)
            suffix, offsets = self._rng.choice(CHORD_DRILLS)
            root_midi = 60 + root_pc if root_pc <= 5 else 48 + root_pc
            notes = tuple(root_midi + o for o in offsets)
            label = f"{NOTE_NAMES[root_pc]}{'' if suffix == 'Major' else suffix}"
            if suffix == "Major":
                label = f"{NOTE_NAMES[root_pc]} Major"
            hint_names = " · ".join(NOTE_NAMES[(root_pc + o) % 12] for o in offsets)
            return TrainerChallenge(
                mode="chords",
                prompt_label=label,
                hint=f"Pitch classes: {hint_names}",
                target_pcs=frozenset((root_pc + o) % 12 for o in offsets),
                target_midi=None,
                prompt_notes=notes,
            )

        if self.mode == "intervals":
            root_midi = self._rng.randint(55, 67)
            semitones = self._rng.choice([2, 3, 4, 5, 7, 8, 9, 10, 11, 12])
            top_midi = root_midi + semitones
            interval_name = FULL_INTERVAL_NAMES[semitones]
            return TrainerChallenge(
                mode="intervals",
                prompt_label=f"{interval_name} above {midi_to_name(root_midi)}",
                hint="Press [r] to replay the ear prompt.",
                target_pcs=frozenset({root_midi % 12, top_midi % 12}),
                target_midi=None,
                prompt_notes=(root_midi, top_midi),
            )

        # notes (treble clef sight reading)
        target_midi = self._rng.randint(60, 77)
        return TrainerChallenge(
            mode="notes",
            prompt_label=f"Read & play: {midi_to_pc_name(target_midi)}",
            hint=f"Target octave: {midi_to_name(target_midi)} (any matching pitch class accepted)",
            target_pcs=frozenset({target_midi % 12}),
            target_midi=target_midi,
            prompt_notes=(target_midi,),
            staff_ascii=render_staff_ascii(target_midi),
        )

    def evaluate(self, held_notes: set[int]) -> bool:
        """Check currently held notes against the active challenge."""
        if not held_notes:
            return False

        pcs = frozenset(n % 12 for n in held_notes)
        if pcs == self.challenge.target_pcs:
            elapsed = max(0.1, time.monotonic() - self.challenge.created_at)
            self.response_times.append(elapsed)
            self.correct += 1
            self.attempts += 1
            self.streak += 1
            if self.streak > self.best_streak:
                self.best_streak = self.streak
            self.last_feedback = (
                f"✓ {self.challenge.prompt_label} nailed in {elapsed:.1f}s! "
                f"(streak: {self.streak})"
            )
            self.challenge = self._generate_challenge()
            return True
        return False

    @property
    def accuracy(self) -> float:
        if self.attempts == 0:
            return 0.0
        return (self.correct / self.attempts) * 100.0

    @property
    def avg_response_time(self) -> float:
        if not self.response_times:
            return 0.0
        return sum(self.response_times) / len(self.response_times)
