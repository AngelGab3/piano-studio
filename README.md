# piano-studio

Estudio interactivo MIDI para terminales (**Kitty** / **macOS**) diseñado para tu **Alesis Recital Play (88 teclas)** con estética **Sequoia Monochrome Light** y motor **FluidSynth** (128 instrumentos reales vía SoundFont `.sf2`).

## Modos incluidos

1. **Studio (`1`)** — Cascada de notas (*waterfall*) alineada a las 88 teclas, detector de acordes en vivo (incluyendo inversiones `Cmaj7/E`), intervalos, escalas sugeridas, pedal sustain y velocidad.
2. **Trainer (`2`)** — Entrenador interactivo con 3 modos (`t` para alternar):
   * **Acordes** (`chords`)
   * **Intervalos de oído** (`intervals`, `r` repite el audio)
   * **Lectura en pentagrama** (`notes`, clave de sol ASCII)
3. **Telemetry (`3`)** — Mapa de calor de las 88 teclas por octava, balance mano izquierda / derecha, BPM estimado, dinámicas y grabación real a archivos `.mid` en `recordings/`.
4. **Art (`4`)** — Lienzo generativo de alta resolución con caracteres **Unicode Braille** (`U+2800`–`U+28FF`) que reacciona en tiempo real a las frecuencias y fuerza de cada acorde.
5. **Sounds (`5`)** — Selector de **128 instrumentos General MIDI** (16 favoritos por defecto: Grand Piano, Rhodes, DX7, Harpsichord, Clavi, Vibraphone, Organs, Strings, Choir, Warm Pad, etc.) con control de **Reverb** (`v`), **Chorus** (`c`) y cambio de archivos `.sf2` (`l`).

## Atajos principales

| Tecla | Acción |
| :--- | :--- |
| `1` / `2` / `3` / `4` / `5` | Cambiar de modo (`Studio`, `Trainer`, `Telemetry`, `Art`, `Sounds`) |
| `s` | Cambiar rápido al siguiente instrumento favorito (desde cualquier pestaña) |
| `Shift + S` | Activar/desactivar modo **Split** (2 instrumentos: mano izquierda / derecha) |
| `,` / `.` | Mover el punto de corte del Split (por defecto `C4`) |
| `Shift + M` | Activar/desactivar **Metrónomo** visual + audio (woodblock GM) |
| `-` / `=` · `b` | Bajar/subir BPM (±5, `40–220`) · cambiar compás (`4/4`, `3/4`, `6/8`, `2/4`) |
| `p` | Activar/desactivar **Play Mode** (teclado del Mac como piano cromático: `a w s e d f t g y h u j k`, `[` `]` octava, `Space` sustain, `Esc` salir) |
| `d` | Modo **Demo** (progresión `Cmaj9 → Am9 → Dm9 → G13 → Fmaj7 → Em7`) |
| `m` | Activar/silenciar el audio |
| `g` | Activar/desactivar acompañante generativo (arpegios reactivos bajo `C4`) |
| `Shift + R` | Iniciar / detener grabación de sesión `.mid` |
| `Tab` · `↑/↓` o `j/k` · `Enter` | En `Sounds`: elegir mano (RH/LH), navegar y cargar instrumento con prueba |
| `f` · `v` · `c` · `l` | En `Sounds`: favoritos/128 GM · reverb · chorus · cambiar `.sf2` |
| `t` / `r` / `n` | En `Trainer`: cambiar reto / repetir audio / saltar |
| `x` | En `Telemetry`: reiniciar estadísticas |
| `q` | Salir |

## SoundFonts (`.sf2`)

`piano-studio` busca automáticamente cualquier archivo `.sf2` en:
* `~/Documents/piano-studio/soundfonts/` (incluye `GeneralUser-GS.sf2`, descargado localmente e ignorado por git)
* `~/.local/share/soundfonts/`

Si descargas otro SoundFont gratuito (ej. `FluidR3_GM.sf2` o algún piano de cola `.sf2`), solo cópialo a `soundfonts/` y alterna entre ellos con la tecla **`l`** dentro de la pestaña **`5 Sounds`**.

## Requisitos y ejecución

```bash
brew install fluid-synth
uv run --project ~/Documents/piano-studio piano-studio
```

Si no hay `FluidSynth` o archivos `.sf2`, `piano-studio` hace fallback automático a su sintetizador interno *Felt Piano* hecho en `numpy`. Al conectar tu **Alesis Recital Play** por USB, lo detecta automáticamente (*hot-plug*) cada 2 segundos.
