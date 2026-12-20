# Chip-era sound: seeded sounds that obey a real chip

`pcg.py sfx --chip NAME --preset P` draws the usual seeded sfx parameters, turns them into the register writes a sound driver of that chip would make (one row per 60 Hz frame), checks every value against the chip's limits (`breaks` must be 0) and renders through a model of the chip's channels and mixer (`scripts/chip.py`). `--range N` reports breaks, distinct sounds, channels used and the worst tuning error over seeds 1..N. `--mp4` gives a clip with one lit row per channel (jingle) or a waveform with a playhead (one-shots).

Categories on every chip: jump, coin, laser, explosion, powerup, hit, blip (menu), select, hurt, teleport, jingle (a fanfare using all channels). Generic only: no game names, characters or ripped samples. One chip at a time; the catalog grows in this order: NES, Game Boy, SNES SPC700, Genesis YM2612+SN76489, C64 SID, Apple II speaker, PC speaker, AdLib OPL2, Sound Blaster, Amiga Paula (all ten shipped by 0.92.0).

## NES (Ricoh 2A03, NTSC) - `--chip NES` since 0.80.0

| Channel | Limits the generator obeys |
|---|---|
| pulse 1, pulse 2 | f = 1789773 / (16 (t+1)), t 11-bit, t < 8 silent; duty 12.5/25/50/75 % only; volume 0..15 |
| triangle | f = 1789773 / (32 (t+1)); 32-step 4-bit ramp; **no volume**, on or off only; one octave lower than a pulse at the same t |
| noise | 15-bit LFSR, 16 fixed periods (4 .. 4068 CPU cycles); mode 1 = 93-step metallic loop; volume 0..15 |
| DPCM | 1-bit delta samples; unused here (no samples) |
| mixer | nonlinear: pulse = 95.88 / (8128 / (p1+p2) + 100), tnd = 159.79 / (1 / (tri/8227 + noise/12241) + 100); 90 Hz and 440 Hz high-pass, 14 kHz low-pass |

Mapping choices (NES): no saw or sine on the chip, so saw becomes a 12.5 % pulse and sine the triangle; pitch and volume change only once per frame (the stepped slides are the sound of the era); hit uses the 93-step noise. Tuning: the 11-bit timer detunes high notes; `max_cents_off` in the stats shows it (about 5 cents at A4, 15-20 cents above C7).

Recipe per category: jump = pulse, upward slide 0.8-1.5 octaves, 25-50 % duty; coin = pulse two-step arpeggio (+5/+7/+4); laser = fast downward slide, thin duty; explosion = noise, period stepping down from fine to coarse with a punchy decay; powerup = rising arpeggio of 6 steps; hit = short 93-step noise burst; blip = 3-5 frame pulse or triangle tick; jingle = pulse 1 lead, pulse 2 a diatonic third below at 25 % and quieter, triangle root bass, noise tick each beat, last note held.

## Game Boy (DMG APU) - `--chip GB` since 0.81.0

| Channel | Limits the generator obeys |
|---|---|
| pulse 1, pulse 2 | f = 131072 / (2048 - x), x 11-bit 0..2047; duty 12.5/25/50/75 %; volume 0..15 (pulse 1 also has a hardware sweep; the driver writes x per frame instead) |
| wave | 32 x 4-bit samples of wave RAM, f = 65536 / (2048 - x); **no volume**, only output level mute/100/50/25 % (a right shift of each sample); one table per sound |
| noise | LFSR clocked at 262144 / (r 2^s) Hz, r 0..7 (0 counts as 0.5), s 0..13; width 1 = 7-bit short loop (metallic); volume 0..15 |
| mixer | linear: the four DAC levels are summed; the output capacitor high-pass (charge 0.999958 per 4.19 MHz clock, about 28 Hz) |

Mapping choices (GB): the wave channel takes saw (a saw table) and sine (a sine table), so those sounds keep their timbre where the NES had to use a thin pulse or the triangle; volume slides on the wave channel step through only 4 levels, so its sounds fade in coarse steps; hit uses the 7-bit noise. Jingle: pulse 1 lead (duty seeded from 12.5/25/50 %), pulse 2 a third below at 25 % and 6 steps quieter, wave-channel bass from a seeded table (triangle, sine, organ, 25 % square), noise tick per beat alternating 15- and 7-bit. The frame rate is really 59.73 Hz (VBlank); 60 is used for both chips. Tuning is finer than the NES in the bass (x counts down from 2048) and coarser at the top: `max_cents_off` reaches about 40 cents on high teleport sweeps.

## Apple II (1-bit speaker) - `--chip APPLE2` since 0.88.0

| Part | Limits the generator obeys |
|---|---|
| speaker | one bit: any read or write of $C030 flips the cone between two positions; no tone generator, timer, volume or interrupt |
| timing | the 6502 at 1020484 Hz (NTSC) makes every edge in a counted loop: a half lasts 13 + 5 n cycles (toggle and set-up, then DEX 2 + BNE 3 per count), n 1..65535 as a 16-bit count; the CPU does nothing else while a sound plays, so one sound at a time |
| volume | none in hardware; a narrower pulse moves the cone less (the fundamental scales with sin(pi x duty)), so drivers fade by shortening the high half |
| two voices | a duet loop of 32 cycles counts two 8-bit counters down and flips the speaker when either expires: the XOR of two squares, f = CPU / (2 x 32 x n), n 1..255, so high notes go out of tune (near 1 kHz one count is about a semitone; with the lead kept under 750 Hz the worst seen over 25 seeds is 36 cents) |
| noise | a software 16-bit Galois LFSR (taps 0xB400) stepped every 13 + 5 n cycles; the speaker flips when the bit shifted out is 1 |
| monitor bell | the ROM BELL routine is WAIT with A = $0C between flips (WAIT lasts (26 + 27A + 5A^2) / 2 cycles), about 940 Hz for 0.1 s; not used here, shown for scale |

Mapping choices (APPLE2): square sounds keep their duty (folded to 0.5 or less), saw becomes a thin 20 % pulse and sine a 50 % square (a 1-bit speaker has no other shapes); the volume curve becomes the high half narrowing to as little as 3 %; noise steps the LFSR at four times the sound's pitch and skips flips as it fades. Driver segments are 1/60 s of CPU time each so the check and the clip line up with the other chips, though the real machine has no frame interrupt. Jingle: a duet, lead and bass counters in one loop, with a one-segment rest between notes (the routine leaves the loop to fetch the next pair). Simplified in the renderer: the cone is a one-pole 7 kHz low-pass plus a DC high-pass, cycle counts ignore page-crossing and the outer-loop overhead of a 16-bit count, and no speaker-DAC playback (rapid flips used as a 5- or 6-bit DAC, as in later digitized-speech routines).

Sources for the Apple II:
- Apple Computer, "Apple II Reference Manual" (1979), "The Speaker" ($C030 soft switch) and the monitor listing (BELL1, WAIT at $FCA8 with its cycle formula)
- Jim Sather, "Understanding the Apple II" (Quality Software, 1983), chapter 7 (speaker toggle, cycle timing at 1.0205 MHz)
- Paul Lutus, "Electric Duet" (1981), the two-voice speaker music routine (two counters in one loop, XOR output); later 1-bit engines (e.g. the ZX Spectrum beeper engines) use the same idea

## IBM PC speaker (8253/8254 PIT channel 2) - `--chip PCSPK` since 0.89.0

| Part | Limits the generator obeys |
|---|---|
| timer | Intel 8253 (8254 on the AT) clocked at 1193182 Hz (14.31818 MHz / 12); channel 2 in mode 3 gives a square f = 1193182 / d, d a 16-bit divisor (0 means 65536), so 18.2 Hz up to ultrasonic; tuning is fine (under 2 cents over 25 seeds) |
| port 61h | bit 0 gates channel 2, bit 1 connects its output to the speaker; clearing them is the only "note off" |
| voices and volume | one voice, one 50 % square (odd divisors make the high half one tick longer); no volume, envelope or noise in hardware |
| PWM playback | channel 0 interrupts at a carrier rate (here PIT / 64 = 18.6 kHz) and each handler loads channel 2 as a one-shot whose high time is the sample level (1..63 ticks), so the cone averages a 6-bit sample; the carrier must stay above hearing and the CPU does little else (the "RealSound" approach) |

Mapping choices (PCSPK): square, saw and sine all become the timer square; their volume curve cannot be followed, so a sound stops when the envelope falls under a quarter (the abrupt ending of many PC games). Noise sounds are PWM playback of a 16-bit Galois LFSR (taps 0xB400) held for a number of carrier periods set by the pitch, scaled by the envelope: the one way the speaker fades. Jingle: one timer voice that arpeggiates the chord once per 60 Hz segment on held notes (the usual trick for harmony on one square), a one-segment gap between notes, and a single PWM noise segment as a beat tick. Simplified in the renderer: the cone is a one-pole 10 kHz low-pass plus a DC high-pass; the interrupt latency jitter of real PWM playback and the 8254 read-back are ignored.

Sources for the PC speaker:
- Intel, "8253/8253-5 Programmable Interval Timer" datasheet (modes 0 and 3, 16-bit counters) and "8254 Programmable Interval Timer" datasheet
- IBM, "Technical Reference: Personal Computer" (1981) and "Personal Computer AT Technical Reference" (1984): timer at 1.19318 MHz, channel 2 and port 61h to the speaker
- Access Software's RealSound (1988-) and the PC-speaker PWM technique as documented in period demos and Ralf Brown's port list (port 61h, 40h-43h)

## AdLib (Yamaha YM3812 "OPL2") - `--chip OPL2` since 0.90.0

| Part | Limits the generator obeys |
|---|---|
| FM | 9 channels x 2 operators (modulator, carrier); clock 3579545 Hz, sample rate / 72 = 49716 Hz; pitch f = fnum * 49716 * 2^block / 2^20, fnum 10-bit, block 3-bit |
| connection | CNT 0 = modulator into carrier (FM), 1 = both heard (additive); feedback 0..7 on the modulator only |
| operator | MULT 4-bit (0.5, 1..10, 10, 12, 12, 15, 15), TL 6-bit in 0.75 dB steps, AR/DR/SL/RR 4-bit, EG-TYP sustain bit, KSL/KSR, tremolo and vibrato bits |
| waveforms | 4 on the OPL2 (sine, half-sine, abs-sine, quarter "pulse" sine) once register 01h bit 5 (WSE) is set; 8 only on the OPL3 |
| rhythm mode | register BDh bit 5: channels 7-9 become bass drum, snare, tom, cymbal and hi-hat (noise from an LFSR) and cannot carry melody |
| DAC | YM3014B serial floating-point DAC, 10-bit mantissa, 3-bit exponent |

Mapping choices (OPL2): square is FM with the modulator at 2x the carrier (only odd harmonics), saw is feedback 6, sine is an additive organ, noise is feedback-7 self-modulation (no noise channel outside rhythm mode). Jingle: lead (brass, e-piano or bell patch) on channel 1, a diatonic third below on 2, bass on 3, rhythm mode for kick, snare and hat. Simplified in the renderer: envelope times from the YM3812 table (attack 2826 ms and decay 39280 ms at rate 1, halving each step), no KSL/KSR, no tremolo/vibrato LFO, the rhythm voices drawn as a pitched-sine kick, LFSR snare and differenced LFSR hat rather than the chip's operator-sharing tricks.

Sources for the OPL2:
- Yamaha, "YM3812 Application Manual" (FM Operator Type-L II), and the YM3014B datasheet (floating-point DAC)
- Ad Lib Inc., "Programmer's Guide" for the Ad Lib Music Synthesizer Card (1987): registers 20h-F5h, rhythm mode, port 388h
- Jeffrey S. Lee, "Programming the AdLib/Sound Blaster FM Music Chips" (1992)

## Amiga Paula (OCS/ECS 8364) - `--chip PAULA` since 0.92.0

| Part | Limits the generator obeys |
|---|---|
| channels | 4 DMA channels, 8-bit signed samples from chip RAM; hard stereo: 0 and 3 left, 1 and 2 right |
| rate | AUDxPER period in colour clocks, rate = 3546895 / period (PAL); period >= 124 (DMA fetch limit, about 28.6 kHz), 16-bit |
| length | AUDxLEN in 16-bit words (1..65535): even byte length, at most 131070 bytes; the channel always loops, so a one-shot loops a 2-byte silent word |
| volume | AUDxVOL 0..64 linear; no envelope hardware, the driver writes it each vertical blank (50 Hz PAL) |
| output | no interpolation (zero-order hold); fixed RC low-pass near 4.4 kHz (A500) and the switchable LED filter, 2-pole near 3.3 kHz |
| memory | samples in chip RAM, 512 KB on a stock A500; 256 KB budget for samples here |

Mapping choices (PAULA): tonal presets play a procedural single cycle (square with the preset's duty, saw, sine or seeded additive) on channel 0, its length the longest of 64..2 bytes that keeps the highest pitch at period >= 124, period recomputed each 50 Hz frame; noise presets play a seeded 8 KB noise one-shot whose period slides with the pitch; the jingle uses all four channels the tracker way (lead, harmony a third below, bass, kick and noise hat on channel 3); the LED filter is on for about a third of seeds. Simplified: the WAV is the mono sum (pan kept in the frames and stats), no audio interrupts or attach modulation (AM/PM between channels), and the LED filter is two one-poles.

Sources for Paula:
- Commodore-Amiga, "Amiga Hardware Reference Manual", 3rd ed. (1991), chapter 5 "Audio Hardware" (AUDxLC/LEN/PER/VOL/DAT, period limit, stereo assignment)
- Commodore A500 schematics (output low-pass and LED filter stages)

## Sound Blaster 1.x/2.0 (OPL2 + DSP 8-bit PCM) - `--chip SB` since 0.91.0

| Part | Limits the generator obeys |
|---|---|
| FM | the AdLib's YM3812 (OPL2), same limits as `--chip OPL2`, at ports 388h and base+8 |
| DSP DAC | one mono 8-bit unsigned PCM stream, 128 = silence; a new sample cuts the one playing (no hardware mixing) |
| rate | time constant TC = 256 - 1000000 / rate, one byte; DSP 1.xx/2.00 normal mode tops out near 23 kHz (TC <= 212 here), 4 kHz floor (TC >= 6) |
| DMA | 8-bit single-cycle (command 14h), at most 64 KB per transfer (one DMA page) |
| output | fixed output low-pass on the card, summed with the FM |

Mapping choices (SB): tonal presets are the OPL2 mapping unchanged; noise presets (explosion, hit and any noise wave) are a seeded digitized noise burst (sample-and-hold LFSR at a falling pitch, envelope) at 8000, 11025, 15000 or 22050 Hz; the jingle is the OPL2 jingle with rhythm mode off and PCM kick and snare samples on the beats (the common split: music on FM, drums and effects on the DAC). Simplified: the output filter is a one-pole low-pass at 0.45 x the sample rate; no DMA start latency or speaker on/off click.

Sources for the Sound Blaster:
- Creative Labs, "Sound Blaster Series Hardware Programming Guide" (DSP commands 14h, 40h, D1h/D3h, time constant)
- Creative Labs, "Developer Kit for Sound Blaster Series", 2nd ed. (1993)
- The YM3812 sources under AdLib above

## Commodore 64 (MOS 6581 / 8580 SID) - `--chip SID` since 0.86.0

| Part | Limits the generator obeys |
|---|---|
| voices | 3, clock 1022727 Hz (NTSC; PAL 985248); pitch = 16-bit register Fn, f = Fn x clock / 2^24 (0.061 Hz steps, top about 3995 Hz) |
| waveforms | triangle, sawtooth, pulse, noise per voice (combined waveforms AND together on real chips; not used); pulse width 12-bit 0..4095, duty = PW / 4096 |
| noise | 23-bit LFSR (taps 22 and 17), clocked when oscillator bit 19 rises, so the noise pitch follows the voice frequency |
| ring mod / sync | ring mod swaps voice N's triangle for its XOR with voice N-1's oscillator top bit (voice 1 by voice 3) and needs the triangle; hard sync resets voice N when voice N-1 wraps. The modulator voice needs a frequency but may stay silent (gate off) |
| ADSR | 4 bits each per voice: attack 2 ms..8 s, decay and release 6 ms..24 s (3x the attack table), sustain a level 0..15; runs while GATE is set, releases when cleared, so a retrigger needs gate off for a frame |
| filter | one multimode filter (low, band, high pass) that any voice can be routed through; cutoff 11-bit 0..2047, resonance 4-bit; master volume 4-bit |

Mapping choices (SID): square sounds play as pulse with the sfx duty as PW (a `teleport` sweeps PW, the C64's pulse-width modulation); saw stays sawtooth, and a saw `laser` is hard-synced to a silent voice 3 for the sync sweep; sine becomes a triangle ring-modulated by voice 3 at a seeded ratio (metallic bell blips); noise goes through the resonant low-pass with the cutoff sweeping shut. The volume curve becomes one ADSR per sound (attack 0, decay near the sound's length), since a SID voice has no per-frame volume register. Jingle: voice 1 pulse lead with a slow PW sweep, voice 2 sawtooth bass through the low-pass at a seeded cutoff and resonance, voice 3 multiplexed: two noise frames for a hat on each eighth, then a triangle a diatonic third below the lead (the period trick for drums plus harmony on three voices). Simplified in the renderer: the 8580's near-linear cutoff curve (30 Hz + 5.8 Hz a step; every 6581 differs), a Chamberlin state-variable filter capped at rate/6, decay and release approximated as a level-proportional slope, no combined waveforms, no ADSR delay bug, no digi playback through the volume register.

Sources for the C64 SID:
- MOS Technology, "6581 Sound Interface Device (SID)" datasheet (register map, ADSR table, frequency formula)
- Commodore, "Commodore 64 Programmer's Reference Guide" (1982), chapter 4 "Programming sound and music" and appendix O (SID registers)
- reSID by Dag Lem (cycle-exact emulation notes: noise LFSR taps, envelope exponential counter, filter curves): https://github.com/libsidplayfp/resid
- Codebase64, "SID" articles (ring mod, hard sync, ADSR bug): https://codebase64.org/doku.php?id=base:sid_programming

## Genesis / Mega Drive (YM2612 + SN76489 PSG) - `--chip GEN` since 0.85.0

| Part | Limits the generator obeys |
|---|---|
| FM channels | 6 (YM2612, clock 7670453 Hz NTSC, sample rate clock / 144 = 53267 Hz); pitch = 11-bit F-number 0..2047 and 3-bit block 0..7, f = fnum x 53267 x 2^(block-1) / 2^20; channel 6 may instead be an 8-bit PCM DAC (not used: no samples) |
| operators | 4 per channel, 8 algorithms (0 = 1>2>3>4 chain ... 4 = two pairs ... 7 = four carriers); feedback 0..7 on operator 1 only; per operator MUL 0..15 (0 = x0.5), DT 0..7, TL 0..127 in 0.75 dB steps, AR/D1R/D2R 0..31, SL 0..15 in 3 dB steps, RR 0..15 |
| PSG tones | 3 squares (SN76489 in the VDP, clock 3579545 Hz), f = clock / (32 N), N 10-bit 1..1023; attenuation 4-bit, 2 dB a step, 15 = off |
| PSG noise | 16-bit LFSR, Sega variant: white taps bits 0 and 3, periodic is a plain rotate; shifted at clock / 16 / N with N = 16, 32, 64 or tone 3's N (rate code 3, so a silent tone 3 can sweep the noise pitch) |
| output | one 9-bit DAC per FM channel, summed with the PSG; Model 1 boards add a low-pass around 3.4 kHz (board revisions differ) |

Mapping choices (Genesis): square sounds play on a PSG tone, which is a true square; saw becomes a one-operator FM voice driven into a saw by feedback 6; sine becomes a seeded two-operator bell or e-piano (algorithm 4); noise uses the PSG noise through tone 3's counter so the sweep keeps its pitch motion, periodic for `hit`. Volume envelopes are written as carrier TL (FM) or PSG attenuation once a frame. Jingle: FM lead (seeded brass, e-piano or bell patch), FM bass (algorithm 0 chain), PSG tone a diatonic third below the lead, PSG noise hat each eighth (periodic on the off-beat). Simplified in the renderer: envelope rates come from an approximate table (time for 96 dB = 25 s x 2^(-rate/2), attack 6x faster), DT is a fixed few-cents offset, no LFO, SSG-EG, key scaling or the DAC ladder distortion; the low-pass is first-order at 3390 Hz.

Sources for the Genesis:
- Sega, "Genesis Technical Overview" / Genesis Software Manual, the YM2612 and PSG sections (period developer document)
- Plutiedev, "YM2612 registers" and "PSG": https://plutiedev.com/ym2612-registers , https://plutiedev.com/psg
- SMS Power, "SN76489" (Sega LFSR taps, noise rates, attenuation): https://www.smspower.org/Development/SN76489
- Yamaha YM2612 application manual (register map; OPN2 is the YM2203/OPN family)

## SNES (S-SMP SPC700 + S-DSP) - `--chip SNES` since 0.84.0

| Part | Limits the generator obeys |
|---|---|
| voices | 8; each plays a BRR sample from the 64 KB audio RAM at a 14-bit pitch P (0..0x3FFF): f = 32000 P / 4096 / L for a looped L-sample cycle; volume signed 8-bit |
| BRR | 9-byte blocks: header shift 0..12, filter 0..3 (0, p1 15/16, p1 61/32 - p2 15/16, p1 115/64 - p2 13/16), loop/end flags, 16 signed 4-bit nibbles; block 0 of a loop uses filter 0 |
| envelope | ADSR: attack 0..15, decay 0..7, sustain level 0..7, sustain rate 0..31 on an 11-bit level, steps from one shared rate table (samples per step) |
| noise | one global LFSR at rate 0..31 (same table); a voice switched to noise plays it, so all noise voices share one rate |
| echo | delay EDL 0..15 (16 ms and 2 KB of ARAM per step), feedback and echo volume signed 8-bit, 8-tap signed FIR (keep the tap sum <= 128 or the loop blows up) |
| budget | BRR samples (9 bytes per 16 samples) + 4-byte directory entries + echo buffer within the free ARAM (48 KB kept here; the rest is driver and sequence data) |

Mapping choices (SNES): there are no oscillators, only samples, so every sound starts as a procedural single-cycle wave (32 samples) encoded to BRR: square, saw and sine keep their timbre, and the jingle's lead is a seeded additive wave (6 harmonics); noise sounds use the DSP noise. Echo is what makes the console sound like itself: laser, coin, powerup, teleport and explosion get a seeded delay (32-96 ms), feedback and FIR (flat, lowpass, soft, bright). Jingle: lead and a third-below harmony on the additive instrument, sine bass, a noise snare tick, echo on the lead. The DSP mixes at 32 kHz, so the WAVs are 32 kHz. Simplified: linear interpolation where the chip uses its 4-tap Gaussian table (real output is a little duller), and left = right volume.

Sources for the SNES:
- fullsnes (Martin Korth), "SNES APU" (DSP registers, BRR, ADSR/GAIN, noise, echo, rate table): https://problemkaputt.de/fullsnes.htm#snesapudspbrrsamples
- SNESdev wiki, "S-DSP" and "BRR samples": https://snes.nesdev.org/wiki/S-DSP_registers , https://snes.nesdev.org/wiki/BRR_samples
- Nintendo, SNES Development Manual, Book 1, chapter on the sound system (period developer document)
- Anomie's S-DSP doc (cycle-accurate behaviour): https://www.romhacking.net/documents/191/

Sources for the Game Boy:
- Pan Docs, "Audio", "Audio Registers" and "Audio details": https://gbdev.io/pandocs/Audio.html , https://gbdev.io/pandocs/Audio_Registers.html , https://gbdev.io/pandocs/Audio_details.html
- gbdev wiki, "Gameboy sound hardware" (frame sequencer, LFSR, wave RAM quirks): https://gbdev.gg8.se/wiki/articles/Gameboy_sound_hardware

Sources (primary references for the NES):
- NESdev Wiki, APU and its channel pages (Pulse, Triangle, Noise, DMC, Mixer): https://www.nesdev.org/wiki/APU , https://www.nesdev.org/wiki/APU_Mixer , https://www.nesdev.org/wiki/APU_Noise
- Blargg, "NES APU Sound Hardware Reference" (2004), measured on hardware: https://www.nesdev.org/apu_ref.txt
- 2A03 die analysis (Visual 2A03): https://www.nesdev.org/wiki/Visual_2A03
sfxwright holds the synthesis detail (kb on per-channel timbre), musicwright the chiptune arranging side (channel roles, arpeggio chords).
