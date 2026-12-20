"""Custom Textual widgets styled in Sequoia Monochrome Light."""

from __future__ import annotations

import math
import time

from rich.text import Text
from textual.widget import Widget

from piano_studio import MAX_MIDI, MIN_MIDI, WHITE_KEYS
from piano_studio.midi_engine import NoteEvent
from piano_studio.theory import is_black_key, midi_to_freq

# Sequoia Monochrome Light palette
BG = "#edeef2"
BG_SOFT = "#e3e4eb"
INK = "#282930"
SLATE_DARK = "#454752"
SLATE = "#525666"
SLATE_MID = "#5f6370"
MUTED = "#8b8f9c"
BORDER = "#d4d5dc"
SEL = "#d5d5df"
WHITE_KEY = "#f7f8fb"


def _note_x(note: int, width: int) -> int:
    """Map MIDI note (21..108) cleanly to a terminal column (0..width-1)."""
    if width <= 1:
        return 0
    ratio = (note - MIN_MIDI) / max(1, MAX_MIDI - MIN_MIDI)
    return min(width - 1, max(0, int(round(ratio * (width - 1)))))


def _white_key_index(note: int) -> float:
    """Return fractional white-key coordinate (0..51) for crisp 88-key alignment."""
    if not is_black_key(note):
        return float(WHITE_KEYS.index(note))
    # Position black key right between its neighboring white keys
    return float(WHITE_KEYS.index(note - 1)) + 0.5


def _vel_shade(velocity: int) -> str:
    if velocity >= 100:
        return INK
    if velocity >= 72:
        return SLATE
    return SLATE_MID


class PianoKeyboardWidget(Widget):
    """Adaptive 88-key (A0..C8) monochrome piano keyboard with velocity & heatmap shading."""

    DEFAULT_CSS = """
    PianoKeyboardWidget {
        height: 6;
        width: 100%;
        background: #edeef2;
        border-top: solid #d4d5dc;
    }
    """

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.pressed: dict[int, int] = {}
        self.sustained: set[int] = set()
        self.key_counts: dict[int, int] = {}
        self.show_heatmap: bool = False
        self.split_point: int | None = None

    def update_state(
        self,
        pressed: dict[int, int],
        sustained: set[int],
        key_counts: dict[int, int] | None = None,
        show_heatmap: bool = False,
        split_point: int | None = None,
    ) -> None:
        self.pressed = pressed
        self.sustained = sustained
        if key_counts is not None:
            self.key_counts = key_counts
        self.show_heatmap = show_heatmap
        self.split_point = split_point
        self.refresh()

    def render(self) -> Text:
        width = max(52, self.size.width)
        num_whites = len(WHITE_KEYS)  # 52
        col_to_white = [WHITE_KEYS[min(num_whites - 1, int(c * num_whites / width))] for c in range(width)]

        # Map each black key to a column index centered between its adjacent white keys
        black_cols: dict[int, int] = {}
        for note in range(MIN_MIDI, MAX_MIDI + 1):
            if is_black_key(note):
                pos = _white_key_index(note)
                col = int(round((pos + 0.5) * width / num_whites))
                col = min(width - 1, max(0, col))
                black_cols[col] = note

        max_count = max(self.key_counts.values(), default=0)

        def heat_bg(note: int, fallback: str) -> str:
            if not self.show_heatmap or max_count == 0:
                return fallback
            cnt = self.key_counts.get(note, 0)
            if cnt == 0:
                return fallback
            frac = cnt / max_count
            if frac > 0.7:
                return INK
            if frac > 0.4:
                return SLATE
            if frac > 0.15:
                return MUTED
            return SEL

        text = Text(no_wrap=True)

        # Rows 0..2: upper keyboard area (black + white keys)
        for row in range(3):
            for c in range(width):
                wk = col_to_white[c]
                bk = black_cols.get(c)
                if bk is not None:
                    if bk in self.pressed:
                        color = _vel_shade(self.pressed[bk])
                        text.append("█", style=f"{color} on {BG}")
                    elif bk in self.sustained:
                        text.append("▓", style=f"{SLATE_MID} on {BG}")
                    else:
                        fg = heat_bg(bk, SLATE_DARK)
                        text.append("█", style=f"{fg} on {WHITE_KEY}")
                else:
                    if wk in self.pressed:
                        bg = _vel_shade(self.pressed[wk])
                        text.append(" ", style=f"{WHITE_KEY} on {bg}")
                    elif wk in self.sustained:
                        text.append("░", style=f"{SLATE_MID} on {SEL}")
                    else:
                        bg = heat_bg(wk, WHITE_KEY)
                        sep = "│" if (c > 0 and col_to_white[c - 1] != wk and width >= 104) else " "
                        text.append(sep, style=f"{BORDER} on {bg}")
            text.append("\n")

        # Row 3: lower white key faces (with optional split marker)
        split_col: int | None = None
        if self.split_point is not None:
            split_col = _note_x(self.split_point, width)
        for c in range(width):
            wk = col_to_white[c]
            is_c = (wk % 12) == 0
            if split_col is not None and c == split_col:
                text.append("┃", style=f"bold {INK} on {SEL}")
            elif wk in self.pressed:
                bg = _vel_shade(self.pressed[wk])
                text.append("▄", style=f"{INK} on {bg}")
            elif wk in self.sustained:
                text.append("▒", style=f"{SLATE_MID} on {SEL}")
            else:
                bg = heat_bg(wk, WHITE_KEY)
                ch = "·" if is_c else "▁"
                text.append(ch, style=f"{MUTED if is_c else BORDER} on {bg}")
        text.append("\n")

        # Row 4: octave labels under each C key (plus L┃R split marker)
        label_row = [" "] * width
        for note in range(24, MAX_MIDI + 1, 12):  # C1..C8
            octave = (note // 12) - 1
            lbl = f"C{octave}"
            idx = WHITE_KEYS.index(note)
            col = int(round((idx + 0.5) * width / num_whites))
            if 0 <= col < width - len(lbl) + 1:
                for i, ch in enumerate(lbl):
                    label_row[col + i] = ch
        if split_col is not None:
            for offset, ch in ((-1, "L"), (0, "┃"), (1, "R")):
                pos = split_col + offset
                if 0 <= pos < width:
                    label_row[pos] = ch
        text.append("".join(label_row), style=f"{MUTED} on {BG}")
        return text


class WaterfallWidget(Widget):
    """30 FPS monochrome waterfall aligned to the 88 keys."""

    DEFAULT_CSS = """
    WaterfallWidget {
        height: 1fr;
        width: 100%;
        background: #edeef2;
    }
    """

    def __init__(self, window_sec: float = 3.0, **kwargs) -> None:
        super().__init__(**kwargs)
        self.window_sec = window_sec
        self.events: list[NoteEvent] = []

    def update_events(self, events: list[NoteEvent]) -> None:
        self.events = events
        self.refresh()

    def render(self) -> Text:
        width = max(52, self.size.width)
        height = max(4, self.size.height)
        now = time.monotonic()

        grid = [[" "] * width for _ in range(height)]
        styles = [[""] * width for _ in range(height)]

        # Subtle vertical octave guide lines (C1..C8)
        for note in range(24, MAX_MIDI + 1, 12):
            col = int(round((WHITE_KEYS.index(note) + 0.5) * width / len(WHITE_KEYS)))
            if 0 <= col < width:
                for r in range(height):
                    grid[r][col] = "┆"
                    styles[r][col] = "#dcdfe6"

        for ev in self.events:
            start_age = now - ev.start_time
            end_age = 0.0 if ev.end_time is None else max(0.0, now - ev.end_time)
            if end_age > self.window_sec:
                continue

            # Newest notes sit right above the keyboard (row height-1)
            y_bottom = height - 1 - int((end_age / self.window_sec) * (height - 1))
            y_top = height - 1 - int((min(self.window_sec, start_age) / self.window_sec) * (height - 1))
            y_top = max(0, min(height - 1, y_top))
            y_bottom = max(0, min(height - 1, y_bottom))
            if y_top > y_bottom:
                y_top, y_bottom = y_bottom, y_top

            col = _note_x(ev.note, width)
            if ev.velocity >= 100:
                ch, st = "█", INK
            elif ev.velocity >= 75:
                ch, st = "▓", SLATE
            elif ev.velocity >= 50:
                ch, st = "▒", SLATE_MID
            else:
                ch, st = "░", MUTED

            col_span = 2 if (not is_black_key(ev.note) and col + 1 < width) else 1
            for r in range(y_top, y_bottom + 1):
                for dx in range(col_span):
                    grid[r][col + dx] = ch
                    styles[r][col + dx] = st

        text = Text(no_wrap=True)
        for r in range(height):
            for c in range(width):
                st = styles[r][c]
                if st:
                    text.append(grid[r][c], style=st)
                else:
                    text.append(grid[r][c])
            if r < height - 1:
                text.append("\n")
        return text


# Unicode Braille dot bit layout:
# (0,0)=0x01 (1,0)=0x08
# (0,1)=0x02 (1,1)=0x10
# (0,2)=0x04 (1,2)=0x20
# (0,3)=0x40 (1,3)=0x80
_BRAILLE_BITS = (
    (0x01, 0x08),
    (0x02, 0x10),
    (0x04, 0x20),
    (0x40, 0x80),
)


class BrailleArtWidget(Widget):
    """High-resolution Unicode Braille harmonic wave canvas reacting to live MIDI."""

    DEFAULT_CSS = """
    BrailleArtWidget {
        height: 1fr;
        width: 100%;
        background: #edeef2;
        padding: 0 1;
    }
    """

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.active_notes: dict[int, int] = {}
        self.sustain_on: bool = False
        self._phase: float = 0.0

    def update_state(self, active_notes: dict[int, int], sustain_on: bool) -> None:
        self.active_notes = active_notes
        self.sustain_on = sustain_on
        self._phase += 0.14 if active_notes else 0.04
        self.refresh()

    def render(self) -> Text:
        cw = max(20, self.size.width - 2)
        ch = max(8, self.size.height)
        pw = cw * 2
        ph = ch * 4

        buf = [[0] * cw for _ in range(ch)]

        def plot(px: int, py: int) -> None:
            if 0 <= px < pw and 0 <= py < ph:
                buf[py // 4][px // 2] |= _BRAILLE_BITS[py % 4][px % 2]

        notes = sorted(self.active_notes.items())
        mid_y = ph / 2.0
        amp_scale = ph * (0.38 if self.sustain_on else 0.30)

        if not notes:
            # Calm idle monochrome breathing sine wave
            for px in range(pw):
                nx = px / max(1, pw - 1)
                y = mid_y + math.sin(nx * math.tau * 2.0 + self._phase) * (ph * 0.12)
                plot(px, int(round(y)))
                y2 = mid_y + math.sin(nx * math.tau * 3.0 - self._phase * 0.7) * (ph * 0.05)
                plot(px, int(round(y2)))
        else:
            total_weight = sum(v / 127.0 for _, v in notes) or 1.0
            # Plot summed harmonic composite wave
            for px in range(pw):
                nx = px / max(1, pw - 1)
                env = math.sin(nx * math.pi)
                y_sum = 0.0
                for note, vel in notes:
                    freq_cycles = max(1.0, midi_to_freq(note) / 65.0)
                    w = (vel / 127.0) / total_weight
                    y_sum += w * math.sin(nx * math.tau * freq_cycles + self._phase * (1.0 + note * 0.008))
                py = int(round(mid_y + y_sum * env * amp_scale * 1.45))
                plot(px, py)
                if self.sustain_on:
                    plot(px, py + 1)

            # Plot orbital harmonic rings/particles per active note
            for idx, (note, vel) in enumerate(notes[:10]):
                cx = int(_note_x(note, pw))
                radius = 3 + (vel / 127.0) * min(ph * 0.36, 14.0)
                steps = 28
                for s in range(steps):
                    ang = (s / steps) * math.tau + self._phase * (0.4 + idx * 0.12)
                    px = int(round(cx + math.cos(ang) * radius * 1.35))
                    py = int(round(mid_y + math.sin(ang) * radius))
                    plot(px, py)

        text = Text(no_wrap=True)
        shade = INK if notes else MUTED
        for r in range(ch):
            row_chars = "".join(chr(0x2800 + val) for val in buf[r])
            text.append(row_chars, style=shade)
            if r < ch - 1:
                text.append("\n")
        return text


class HeatmapWidget(Widget):
    """Octave-by-octave 88-key practice heatmap and hand balance bars."""

    DEFAULT_CSS = """
    HeatmapWidget {
        height: 1fr;
        width: 100%;
        background: #edeef2;
        padding: 1 2;
    }
    """

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.key_counts: dict[int, int] = {}
        self.left_pct: float = 50.0
        self.right_pct: float = 50.0

    def update_stats(self, key_counts: dict[int, int], left_pct: float, right_pct: float) -> None:
        self.key_counts = key_counts
        self.left_pct = left_pct
        self.right_pct = right_pct
        self.refresh()

    def render(self) -> Text:
        text = Text()
        bar_width = max(20, min(48, self.size.width - 24))

        # Octave usage distribution (Octaves 0..8)
        octave_totals: list[tuple[str, int]] = []
        for octv in range(0, 9):
            lo = max(MIN_MIDI, (octv + 1) * 12)
            hi = min(MAX_MIDI, (octv + 1) * 12 + 11)
            if lo <= hi:
                total = sum(self.key_counts.get(n, 0) for n in range(lo, hi + 1))
                octave_totals.append((f"Oct {octv}", total))

        max_oct = max((v for _, v in octave_totals), default=1) or 1
        text.append("88-KEY OCTAVE HEATMAP\n", style=f"bold {INK}")
        text.append("─" * (bar_width + 16) + "\n", style=BORDER)
        for label, count in octave_totals:
            filled = int(round((count / max_oct) * bar_width))
            text.append(f" {label}  ", style=SLATE_DARK)
            text.append("█" * filled, style=INK if count > 0 else BORDER)
            text.append("░" * (bar_width - filled), style=BORDER)
            text.append(f"  {count:>4}\n", style=SLATE_MID)

        text.append("\nHAND BALANCE  (Split at C4)\n", style=f"bold {INK}")
        lh_fill = int(round((self.left_pct / 100.0) * bar_width))
        rh_fill = bar_width - lh_fill
        text.append("  LH ", style=SLATE_DARK)
        text.append("█" * lh_fill, style=SLATE)
        text.append("▒" * rh_fill, style=MUTED)
        text.append(f" RH   ({self.left_pct:.0f}% / {self.right_pct:.0f}%)\n", style=SLATE_MID)
        return text
