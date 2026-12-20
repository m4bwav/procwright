# Chip-era sound: seeded sounds that obey a real chip

`pcg.py sfx --chip NAME --preset P` draws the usual seeded sfx parameters, turns them into the register writes a sound driver of that chip would make (one row per 60 Hz frame), checks every value against the chip's limits (`breaks` must be 0) and renders through a model of the chip's channels and mixer (`scripts/chip.py`). `--range N` reports breaks, distinct sounds, channels used and the worst tuning error over seeds 1..N. `--mp4` gives a clip with one lit row per channel (jingle) or a waveform with a playhead (one-shots).

Categories on every chip: jump, coin, laser, explosion, powerup, hit, blip (menu), select, hurt, teleport, jingle (a fanfare using all channels). Generic only: no game names, characters or ripped samples. One chip at a time; the catalog grows in this order: NES, Game Boy, SNES SPC700, Genesis YM2612+SN76489, C64 SID, Apple II speaker, PC speaker, AdLib OPL2, Sound Blaster, Amiga Paula.

## NES (Ricoh 2A03, NTSC) - `--chip NES` since 0.80.0

| Channel | Limits the generator obeys |
|---|---|
| pulse 1, pulse 2 | f = 1789773 / (16 (t+1)), t 11-bit, t < 8 silent; duty 12.5/25/50/75 % only; volume 0..15 |
| triangle | f = 1789773 / (32 (t+1)); 32-step 4-bit ramp; **no volume**, on or off only; one octave lower than a pulse at the same t |
| noise | 15-bit LFSR, 16 fixed periods (4 .. 4068 CPU cycles); mode 1 = 93-step metallic loop; volume 0..15 |
| DPCM | 1-bit delta samples; unused here (no samples) |
| mixer | nonlinear: pulse = 95.88 / (8128 / (p1+p2) + 100), tnd = 159.79 / (1 / (tri/8227 + noise/12241) + 100); 90 Hz and 440 Hz high-pass, 14 kHz low-pass |

Mapping choices: no saw or sine on the chip, so saw becomes a 12.5 % pulse and sine the triangle; pitch and volume change only once per frame (the stepped slides are the sound of the era); hit uses the 93-step noise. Tuning: the 11-bit timer detunes high notes; `max_cents_off` in the stats shows it (about 5 cents at A4, 15-20 cents above C7).

Recipe per category: jump = pulse, upward slide 0.8-1.5 octaves, 25-50 % duty; coin = pulse two-step arpeggio (+5/+7/+4); laser = fast downward slide, thin duty; explosion = noise, period stepping down from fine to coarse with a punchy decay; powerup = rising arpeggio of 6 steps; hit = short 93-step noise burst; blip = 3-5 frame pulse or triangle tick; jingle = pulse 1 lead, pulse 2 a diatonic third below at 25 % and quieter, triangle root bass, noise tick each beat, last note held.

Sources (primary references for the hardware):
- NESdev Wiki, APU and its channel pages (Pulse, Triangle, Noise, DMC, Mixer): https://www.nesdev.org/wiki/APU , https://www.nesdev.org/wiki/APU_Mixer , https://www.nesdev.org/wiki/APU_Noise
- Blargg, "NES APU Sound Hardware Reference" (2004), measured on hardware: https://www.nesdev.org/apu_ref.txt
- 2A03 die analysis (Visual 2A03): https://www.nesdev.org/wiki/Visual_2A03
sfxwright holds the synthesis detail (kb on per-channel timbre), musicwright the chiptune arranging side (channel roles, arpeggio chords).
