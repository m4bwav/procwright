# 2026-12-19 child 91: MIDI export (0.79.0)

- Module split checked first: pcg.py is 616 KB on origin/main, under the 650 KB trigger in ai-docs/decisions/2026-12-19-package-size-budget.md, so no split yet (MIDI writer is ~6 KB).
- Added `write_midi`, `read_midi`, `midi_parts_rhythm/_chords/_melody` and `--mid PATH` on rhythm, chords, melody. Type 1, 480 PPQ, drums on channel 10 with GM keys 36/38/42/45, track 0 named after the command and seed.
- Independent reader check: musicwright `mw.py render song.mid --synth builtin` lists the 7 tracks with the right note counts and ranges. mido and music21 are not installed on this host.
- Wiki: MIDI export section on Generator-rhythm/-chords/-melody, a Recipes-Audio line, Commands note. Pages 200.
- HANDOFF item 0 closed; next is the chip-era catalog (0b), NES first.
