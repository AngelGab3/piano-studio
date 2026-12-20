# piano-studio

Estudio interactivo MIDI para terminales (**Kitty** / **macOS**) diseñado para tu **Alesis Recital Play (88 teclas)** con estética **Sequoia Monochrome Light**.

## Modos incluidos

1. **Studio (`1`)** — Cascada de notas (*waterfall*) alineada a las 88 teclas, detector de acordes en vivo (incluyendo inversiones `Cmaj7/E`), intervalos, escalas sugeridas, pedal sustain y velocidad.
2. **Trainer (`2`)** — Entrenador interactivo con 3 modos (`t` para alternar):
   * **Acordes** (`chords`)
   * **Intervalos de oído** (`intervals`, `r` repite el audio)
   * **Lectura en pentagrama** (`notes`, clave de sol ASCII)
3. **Telemetry (`3`)** — Mapa de calor de las 88 teclas por octava, balance mano izquierda / derecha, BPM estimado, dinámicas (velocidad promedio / min / max) y grabación real a archivos `.mid` en `recordings/`.
4. **Art (`4`)** — Lienzo generativo de alta resolución con caracteres **Unicode Braille** (`U+2800`–`U+28FF`) que reacciona en tiempo real a las frecuencias y fuerza de cada acorde.

## Atajos principales

| Tecla | Acción |
| :--- | :--- |
| `1` / `2` / `3` / `4` | Cambiar de modo (`Studio`, `Trainer`, `Telemetry`, `Art`) |
| `p` | Activar/desactivar **Play Mode** (usar teclado del Mac como piano cromático: `a w s e d f t g y h u j k`, `[` `]` octava, `Space` sustain, `Esc` salir) |
| `d` | Modo **Demo** (progresión `Cmaj9 → Am9 → Dm9 → G13 → Fmaj7 → Em7`) |
| `m` | Activar/silenciar el sintetizador *felt piano* integrado |
| `g` | Activar/desactivar acompañante generativo (arpegios reactivos si sostienes notas bajo `C4`) |
| `Shift + R` | Iniciar / detener grabación de sesión `.mid` |
| `t` / `r` / `n` | En `Trainer`: cambiar reto / repetir audio / saltar |
| `x` | En `Telemetry`: reiniciar estadísticas |
| `q` | Salir |

## Ejecutar

```bash
uv run --project ~/Documents/piano-studio piano-studio
```

Al conectar tu **Alesis Recital Play** por USB, `piano-studio` lo detecta automáticamente (*hot-plug*) cada 2 segundos sin necesidad de reiniciar.
