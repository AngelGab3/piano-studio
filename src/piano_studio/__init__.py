"""piano-studio: Sequoia Monochrome Light terminal MIDI studio."""

__version__ = "0.1.0"

MIN_MIDI = 21  # A0
MAX_MIDI = 108  # C8
NUM_KEYS = MAX_MIDI - MIN_MIDI + 1  # 88

NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
BLACK_PITCH_CLASSES = frozenset({1, 3, 6, 8, 10})
WHITE_PITCH_CLASSES = frozenset({0, 2, 4, 5, 7, 9, 11})
WHITE_KEYS = tuple(n for n in range(MIN_MIDI, MAX_MIDI + 1) if (n % 12) in WHITE_PITCH_CLASSES)
BLACK_KEYS = tuple(n for n in range(MIN_MIDI, MAX_MIDI + 1) if (n % 12) in BLACK_PITCH_CLASSES)
