#!/usr/bin/env python3
"""chip.py: chip-era constraint layer for procwright's `sfx --chip NAME`.

A seeded sound (pcg.sfx parameters, or a generated jingle) is turned into the
register writes a sound driver of that chip would make, one row per video frame,
and every value is checked against the chip's limits before it is rendered by a
model of the chip's own channels and mixer. Standard library only; pcg.py hands
in its own module (Rng, sfx, write_wav, note_name) so seeds match pcg exactly.

Chips: NES (Ricoh 2A03/2A07 APU, NTSC timing), GB (Game Boy DMG APU),
SNES (S-SMP/SPC700 + S-DSP: 8 BRR sample voices, ADSR, noise, echo + FIR),
GEN (Sega Genesis / Mega Drive: YM2612 6-channel 4-op FM + SN76489 PSG),
SID (Commodore 64 MOS 6581/8580: 3 voices, ADSR, ring mod, hard sync, filter),
APPLE2 (Apple II 1-bit speaker: counted delay loops, pulse-width volume, duet XOR),
PCSPK (IBM PC speaker: 8253 PIT channel 2 square, PWM sample playback),
OPL2 (AdLib YM3812: 9 channels x 2-op FM, 4 waveforms, rhythm mode),
SB (Sound Blaster 1.x/2.0: OPL2 FM + one 8-bit mono PCM DAC on DMA),
PAULA (Commodore Amiga: 4 DMA 8-bit sample channels, period, volume 0..64, hard stereo).
Later chips plug into CHIPS (name -> one, range, render).

NES 2A03 facts used (kb/chip-nes.md has the sources):
  CPU clock 1789773 Hz (NTSC); drivers write registers once per 60 Hz frame.
  pulse x2: f = CPU / (16 * (t + 1)), timer t 11-bit 0..2047, t < 8 is silent;
            duty 12.5 / 25 / 50 / 75 %; 4-bit volume 0..15.
  triangle: f = CPU / (32 * (t + 1)), 32-step 4-bit ramp, no volume control
            (on or off only), t < 2 is ultrasonic and treated as off.
  noise:    15-bit LFSR clocked every NOISE_PERIOD[i] CPU cycles, i 0..15;
            mode 0 taps bit 1 (32767-step), mode 1 taps bit 6 (93-step,
            metallic); 4-bit volume.
  DPCM:     1-bit delta samples; not used (no ripped samples, generic only).
  mixer:    pulse = 95.88 / (8128 / (p1 + p2) + 100)
            tnd   = 159.79 / (1 / (tri / 8227 + noise / 12241) + 100)
            then the console's 90 Hz and 440 Hz high-passes and 14 kHz low-pass.
"""
import math

VERSION = "0.10.0"
NES_CPU = 1789773.0
FRAME_HZ = 60
DUTIES = (0.125, 0.25, 0.5, 0.75)
DUTY_SEQ = {0.125: (0, 1, 0, 0, 0, 0, 0, 0), 0.25: (0, 1, 1, 0, 0, 0, 0, 0),
            0.5: (0, 1, 1, 1, 1, 0, 0, 0), 0.75: (1, 0, 0, 1, 1, 1, 1, 1)}
TRI_SEQ = tuple(range(15, -1, -1)) + tuple(range(16))
NOISE_PERIOD = (4, 8, 16, 32, 64, 96, 128, 160, 202, 254, 380, 508, 762, 1016, 2034, 4068)
CHANNELS = ("pulse1", "pulse2", "triangle", "noise")
# Which channel each pcg oscillator lands on: the 2A03 has no saw or sine, so
# saw becomes a thin 12.5 % pulse and sine the triangle (the closest timbres).
WAVE_TO_CH = {"square": "pulse1", "saw": "pulse1", "sine": "triangle", "noise": "noise"}
CATEGORIES = ("jump", "coin", "laser", "explosion", "powerup", "hit", "blip", "select", "hurt", "teleport", "jingle")


def pulse_timer(f):
    return int(round(NES_CPU / (16.0 * f) - 1))


def tri_timer(f):
    return int(round(NES_CPU / (32.0 * f) - 1))


def timer_hz(ch, t):
    return NES_CPU / ((32.0 if ch == "triangle" else 16.0) * (t + 1))


def cents(f_real, f_want):
    return 1200.0 * math.log2(f_real / f_want)


def snap_duty(d):
    return min(DUTIES, key=lambda x: (abs(x - d), x))


def noise_index(f):
    """sfx noise flips ~2f times a second; pick the LFSR period nearest that rate."""
    want = NES_CPU / max(2.0 * f, 1.0)
    return min(range(16), key=lambda i: (abs(math.log(NOISE_PERIOD[i] / want)), i))


def _off():
    return {"on": 0}


def nes_from_sfx(res):
    """Driver frames for one pcg.sfx result: one channel, values per 60 Hz frame."""
    p = res["params"]
    ch = WAVE_TO_CH[p["wave"]]
    n = max(2, int(round(p["dur"] * FRAME_HZ)))
    duty = 0.125 if p["wave"] == "saw" else snap_duty(p["duty"])
    peak = 1.0 + p["punch"]
    frames, want = [], []
    for k in range(n):
        t = k / float(n)
        if p["arp"]:
            f = p["f0"] * 2 ** (p["arp"][min(len(p["arp"]) - 1, int(t * len(p["arp"])))] / 12.0)
        else:
            f = p["f0"] * 2 ** (p["slide_oct"] * t)
        if p["vib"]:
            f *= 1 + p["vib"] * math.sin(2 * math.pi * 14 * k / FRAME_HZ)
        env = (1 + p["punch"] * math.exp(-t * 20)) * (1 - t) ** 1.5 / peak
        vol = max(0, min(15, int(round(15 * env))))
        row = {c: _off() for c in CHANNELS}
        if ch == "noise":
            row["noise"] = {"on": int(vol > 0), "period": noise_index(f), "mode": 1 if p["preset"] == "hit" else 0, "vol": vol}
        elif ch == "triangle":
            row["triangle"] = {"on": int(vol > 0), "timer": min(2047, max(2, tri_timer(f)))}
            want.append((ch, f))
        else:
            row[ch] = {"on": int(vol > 0), "timer": min(2047, max(8, pulse_timer(f))), "duty": duty, "vol": vol}
            want.append((ch, f))
        frames.append(row)
    return frames, want


JINGLE_SHAPES = ((0, 2, 4, 7), (0, 4, 7, 9, 7), (4, 2, 0, 4, 7), (0, 4, 7, 12), (7, 4, 2, 4, 7, 12))
MAJOR = (0, 2, 4, 5, 7, 9, 11)


def nes_jingle(seed, base):
    """A short seeded fanfare: pulse1 lead, pulse2 a diatonic third below at
    25 % duty, triangle root bass, a noise tick on each beat; ends on the tonic."""
    r = base.Rng(seed, "chip", "nes", "jingle")
    tonic = 60 + r.range(0, 11)
    shape = list(r.pick(JINGLE_SHAPES))
    shape += [r.pick((7, 12))]
    bpm = r.pick((140, 150, 160, 180))
    lead_duty = r.pick((0.5, 0.25))
    fpb = int(round(FRAME_HZ * 60.0 / bpm / 2))          # frames per eighth note
    notes = []                                             # (degree, eighths)
    for i, d in enumerate(shape):
        notes.append((d, 4 if i == len(shape) - 1 else r.pick((1, 1, 2))))

    def third_below(d):
        semis = d % 12
        idx = min(range(7), key=lambda i: abs(MAJOR[i] - semis))
        lo = MAJOR[(idx - 2) % 7] - (12 if idx < 2 else 0)
        return (d - semis) + lo

    frames, want = [], []
    for i, (d, ln) in enumerate(notes):
        lead = tonic + 12 + d
        harm = tonic + 12 + third_below(d)
        bass = tonic - 12 + (0 if i == len(notes) - 1 or d % 12 in (0, 4) else 7 if d % 12 in (7, 11, 2) else 5)
        nf = ln * fpb
        for k in range(nf):
            t = k / float(nf)
            vol = max(1, int(round(15 * (1 - 0.6 * t)))) if k < nf - 1 else 0
            row = {c: _off() for c in CHANNELS}
            for ch, m, dv, duty in (("pulse1", lead, vol, lead_duty), ("pulse2", harm, max(0, vol - 5), 0.25)):
                f = 440.0 * 2 ** ((m - 69) / 12.0)
                row[ch] = {"on": int(dv > 0), "timer": pulse_timer(f), "duty": duty, "vol": dv, "midi": m}
                want.append((ch, f))
            fb = 440.0 * 2 ** ((bass - 69) / 12.0)
            row["triangle"] = {"on": int(k < nf - 1), "timer": tri_timer(fb), "midi": bass}
            want.append(("triangle", fb))
            nk = k % (2 * fpb)
            row["noise"] = {"on": int(nk < 3), "period": 3 if nk < 3 else 0, "mode": 0, "vol": [12, 7, 3][nk] if nk < 3 else 0}
            frames.append(row)
    params = {"preset": "jingle", "tonic": base.note_name(tonic), "bpm": bpm, "lead_duty": lead_duty,
              "notes": [base.note_name(tonic + 12 + d) for d, _ in notes], "eighths": [ln for _, ln in notes]}
    return params, frames, want


def nes_check(frames):
    """Every register value inside the 2A03's limits; returns a list of breaks."""
    bad = []
    for k, row in enumerate(frames):
        if set(row) != set(CHANNELS):
            bad.append("frame %d: channels %s" % (k, sorted(row)))
        for ch in ("pulse1", "pulse2"):
            v = row[ch]
            if v["on"] and not (8 <= v["timer"] <= 2047 and v["duty"] in DUTIES and 0 <= v["vol"] <= 15):
                bad.append("frame %d %s: %s" % (k, ch, v))
        v = row["triangle"]
        if v["on"] and not (2 <= v["timer"] <= 2047) or "vol" in v:
            bad.append("frame %d triangle: %s" % (k, v))
        v = row["noise"]
        if v["on"] and not (0 <= v["period"] <= 15 and v["mode"] in (0, 1) and 0 <= v["vol"] <= 15):
            bad.append("frame %d noise: %s" % (k, v))
    return bad


def nes_stats(frames, want):
    tuned = [abs(cents(timer_hz(ch, (pulse_timer(f) if ch != "triangle" else tri_timer(f))), f)) for ch, f in want]
    used = [c for c in CHANNELS if any(r[c]["on"] for r in frames)]
    return {"frames": len(frames), "seconds": round(len(frames) / float(FRAME_HZ), 3), "channels": used,
            "max_cents_off": round(max(tuned), 2) if tuned else 0.0,
            "mean_cents_off": round(sum(tuned) / len(tuned), 2) if tuned else 0.0,
            "breaks": len(nes_check(frames))}


def nes(seed, preset, mutate, base):
    """One seeded NES sound: params, driver frames, chip check and stats."""
    if preset == "jingle":
        params, frames, want = nes_jingle(seed, base)
    else:
        res = base.sfx(seed, preset, mutate)
        params = res["params"]
        frames, want = nes_from_sfx(res)
    return {"seed": str(seed), "chip": "NES", "params": params, "stats": nes_stats(frames, want),
            "breaks": nes_check(frames)[:5], "frames": frames}


def nes_range(n, preset, mutate, base):
    rows = [nes(sd, preset, mutate, base) for sd in range(1, n + 1)]
    import json
    st = [x["stats"] for x in rows]
    return {"chip": "NES", "preset": preset, "seeds": n, "breaks": sum(s["breaks"] for s in st),
            "distinct": len({json.dumps(x["frames"], sort_keys=True) for x in rows}),
            "max_cents_off": max(s["max_cents_off"] for s in st),
            "seconds": {"min": min(s["seconds"] for s in st), "max": max(s["seconds"] for s in st)},
            "channels": sorted({c for s in st for c in s["channels"]})}


class _HP:
    def __init__(self, hz, rate):
        self.a = rate / (rate + 2 * math.pi * hz)
        self.x = self.y = 0.0

    def __call__(self, x):
        self.y = self.a * (self.y + x - self.x)
        self.x = x
        return self.y


def render_nes(res, path, base, rate=None, events=None):
    """Model the 2A03 channels and mixer sample by sample; write a WAV.
    events (for avclip) get one row per channel, lit while it sounds."""
    rate = rate or base.WAV_RATE
    frames = res["frames"]
    n = int(len(frames) * rate / FRAME_HZ)
    out = [0.0] * n
    ph = {"pulse1": 0.0, "pulse2": 0.0, "triangle": 0.0}
    lfsr, nacc = 1, 0.0
    hp1, hp2 = _HP(90, rate), _HP(440, rate)
    lp_a, y = 1.0 - math.exp(-2 * math.pi * 14000 / rate), 0.0
    for i in range(n):
        row = frames[min(len(frames) - 1, i * FRAME_HZ // rate)]
        lvl = {}
        for ch in ("pulse1", "pulse2"):
            v = row[ch]
            if v["on"] and v["timer"] >= 8:
                ph[ch] = (ph[ch] + timer_hz(ch, v["timer"]) / rate) % 1.0
                lvl[ch] = v["vol"] * DUTY_SEQ[v["duty"]][int(ph[ch] * 8)]
            else:
                lvl[ch] = 0
        v = row["triangle"]
        if v["on"] and v["timer"] >= 2:           # a halted triangle holds its step
            ph["triangle"] = (ph["triangle"] + timer_hz("triangle", v["timer"]) / rate) % 1.0
        tri = TRI_SEQ[int(ph["triangle"] * 32)]
        v = row["noise"]
        nz = 0
        if v["on"]:
            nacc += NES_CPU / NOISE_PERIOD[v["period"]] / rate
            tap = 6 if v["mode"] else 1
            while nacc >= 1.0:
                fb = (lfsr & 1) ^ ((lfsr >> tap) & 1)
                lfsr = (lfsr >> 1) | (fb << 14)
                nacc -= 1.0
            nz = v["vol"] if not (lfsr & 1) else 0
        p = lvl["pulse1"] + lvl["pulse2"]
        po = 95.88 / (8128.0 / p + 100) if p else 0.0
        d = tri / 8227.0 + nz / 12241.0
        to = 159.79 / (1.0 / d + 100) if d else 0.0
        y += lp_a * (hp2(hp1(po + to)) - y)
        out[i] = y
    if events is not None:
        _events(frames, CHANNELS, base, events)
    return base.write_wav(path, out, rate)


def _events(frames, channels, base, events):
    """avclip rows: one per channel, an event per run of frames on one note."""
    if True:
        for ch in channels:
            k = 0
            while k < len(frames):
                if not frames[k][ch]["on"]:
                    k += 1
                    continue
                m = frames[k][ch].get("midi")
                j = k + 1
                while j < len(frames) and frames[j][ch]["on"] and frames[j][ch].get("midi") == m:
                    j += 1
                label = base.note_name(m) if m is not None else ch
                events.append({"t": k / float(FRAME_HZ), "d": (j - k) / float(FRAME_HZ), "row": ch,
                               "label": label, "group": "drum", "midi": None})
                k = j


# ------------------------------------------------------------------ Game Boy
# Game Boy (DMG, also CGB in DMG mode) APU facts used (kb/chip-era.md has the
# sources: Pan Docs "Audio" and "Audio Registers", gbdev.io):
#   pulse ch1, ch2: f = 131072 / (2048 - x), x 11-bit 0..2047; duty
#            12.5 / 25 / 50 / 75 %; 4-bit volume; ch1 also has a hardware
#            frequency sweep (the driver here writes x per frame instead).
#   wave ch3: 32 x 4-bit samples in wave RAM, played at f = 65536 / (2048 - x);
#            no volume, only an output level: code 0 mute, 1 100 %, 2 50 %,
#            3 25 % (a right shift of each sample by 0 / 1 / 2).
#            Wave RAM is one table per sound (rewriting it mid-note clicks).
#   noise ch4: LFSR clocked at 262144 / (r * 2^s) Hz, r 0..7 (r = 0 counts as
#            0.5), s 0..13 (14, 15 stop the clock); width 0 = 15-bit, 1 = 7-bit
#            (short metallic loop); 4-bit volume.
#   mixer: each DAC turns 0..15 into an analog level, the four are summed (no
#            nonlinear mix as on the NES), then the cartridge-port capacitor
#            high-pass (charge factor 0.999958 per 4.19 MHz clock, ~28 Hz).
GB_CHANNELS = ("pulse1", "pulse2", "wave", "noise")
GB_LEVEL_SHIFT = {1: 0, 2: 1, 3: 2}
GB_WAVES = {
    "sine": tuple(int(round(7.5 + 7.5 * math.sin(2 * math.pi * (i + 0.5) / 32))) for i in range(32)),
    "triangle": tuple(list(range(0, 16)) + list(range(15, -1, -1))),
    "saw": tuple(i // 2 for i in range(32)),
    "square25": tuple([15] * 8 + [0] * 24),
    "organ": tuple(int(round(7.5 + 4.5 * math.sin(2 * math.pi * i / 32) + 3 * math.sin(4 * math.pi * i / 32))) for i in range(32)),
}
GB_WAVE_TO_CH = {"square": "pulse1", "saw": "wave", "sine": "wave", "noise": "noise"}


def gb_pulse_x(f):
    return min(2047, max(0, int(round(2048 - 131072.0 / f))))


def gb_wave_x(f):
    return min(2047, max(0, int(round(2048 - 65536.0 / f))))


def gb_hz(ch, x):
    return (65536.0 if ch == "wave" else 131072.0) / (2048 - x)


def gb_noise_hz(r, s):
    return 262144.0 / ((r if r else 0.5) * 2 ** s)


def gb_noise_code(f):
    """sfx noise flips ~2f times a second; pick the (r, s) clock nearest that."""
    want = max(2.0 * f, 1.0)
    return min(((r, s) for s in range(14) for r in range(8)),
               key=lambda rs: (abs(math.log(gb_noise_hz(*rs) / want)), rs[1], rs[0]))


def gb_level(vol):
    return 1 if vol >= 10 else 2 if vol >= 5 else 3 if vol > 0 else 0


def gb_from_sfx(res):
    """Driver frames for one pcg.sfx result on the Game Boy APU."""
    p = res["params"]
    ch = GB_WAVE_TO_CH[p["wave"]]
    n = max(2, int(round(p["dur"] * FRAME_HZ)))
    duty = snap_duty(p["duty"])
    peak = 1.0 + p["punch"]
    frames, want = [], []
    for k in range(n):
        t = k / float(n)
        if p["arp"]:
            f = p["f0"] * 2 ** (p["arp"][min(len(p["arp"]) - 1, int(t * len(p["arp"])))] / 12.0)
        else:
            f = p["f0"] * 2 ** (p["slide_oct"] * t)
        if p["vib"]:
            f *= 1 + p["vib"] * math.sin(2 * math.pi * 14 * k / FRAME_HZ)
        env = (1 + p["punch"] * math.exp(-t * 20)) * (1 - t) ** 1.5 / peak
        vol = max(0, min(15, int(round(15 * env))))
        row = {c: _off() for c in GB_CHANNELS}
        if ch == "noise":
            r, s = gb_noise_code(f)
            row["noise"] = {"on": int(vol > 0), "r": r, "s": s, "width": 1 if p["preset"] == "hit" else 0, "vol": vol}
        elif ch == "wave":
            lv = gb_level(vol)
            row["wave"] = {"on": int(lv > 0), "x": gb_wave_x(f), "level": lv}
            want.append((ch, f))
        else:
            row[ch] = {"on": int(vol > 0), "x": gb_pulse_x(f), "duty": duty, "vol": vol}
            want.append((ch, f))
        frames.append(row)
    table = "saw" if p["wave"] == "saw" else "sine"
    return frames, want, table


def gb_jingle(seed, base):
    """Seeded fanfare: pulse1 lead, pulse2 a diatonic third below at 25 %
    duty and quieter, wave-channel bass from a seeded wave-RAM table, noise
    tick on each beat (7-bit width on the off-beat); ends on the tonic."""
    r = base.Rng(seed, "chip", "gb", "jingle")
    tonic = 60 + r.range(0, 11)
    shape = list(r.pick(JINGLE_SHAPES)) + [r.pick((7, 12))]
    bpm = r.pick((132, 144, 160, 176))
    lead_duty = r.pick((0.5, 0.25, 0.125))
    table = r.pick(("triangle", "sine", "organ", "square25"))
    fpb = int(round(FRAME_HZ * 60.0 / bpm / 2))
    notes = [(d, 4 if i == len(shape) - 1 else r.pick((1, 1, 2))) for i, d in enumerate(shape)]

    def third_below(d):
        semis = d % 12
        idx = min(range(7), key=lambda i: abs(MAJOR[i] - semis))
        return (d - semis) + MAJOR[(idx - 2) % 7] - (12 if idx < 2 else 0)

    frames, want = [], []
    for i, (d, ln) in enumerate(notes):
        lead, harm = tonic + d, tonic + third_below(d)
        bass = tonic - 24 + (0 if i == len(notes) - 1 or d % 12 in (0, 4) else 7 if d % 12 in (7, 11, 2) else 5)
        nf = ln * fpb
        for k in range(nf):
            t = k / float(nf)
            vol = max(1, int(round(15 * (1 - 0.6 * t)))) if k < nf - 1 else 0
            row = {c: _off() for c in GB_CHANNELS}
            for ch, m, dv, duty in (("pulse1", lead, vol, lead_duty), ("pulse2", harm, max(0, vol - 6), 0.25)):
                f = 440.0 * 2 ** ((m - 69) / 12.0)
                row[ch] = {"on": int(dv > 0), "x": gb_pulse_x(f), "duty": duty, "vol": dv, "midi": m}
                want.append((ch, f))
            fb = 440.0 * 2 ** ((bass - 69) / 12.0)
            row["wave"] = {"on": int(k < nf - 1), "x": gb_wave_x(fb), "level": 1 if t < 0.5 else 2, "midi": bass}
            want.append(("wave", fb))
            nk = k % (2 * fpb)
            beat = (k // (2 * fpb)) % 2
            row["noise"] = {"on": int(nk < 3), "r": 1, "s": 2 if nk < 3 else 0, "width": beat,
                            "vol": [11, 6, 2][nk] if nk < 3 else 0}
            frames.append(row)
    params = {"preset": "jingle", "tonic": base.note_name(tonic), "bpm": bpm, "lead_duty": lead_duty,
              "wave_table": table, "notes": [base.note_name(tonic + 12 + d) for d, _ in notes],
              "eighths": [ln for _, ln in notes]}
    return params, frames, want, table


def gb_check(frames, wave_ram=None):
    """Every register value inside the DMG APU's limits; returns the breaks."""
    bad = []
    if wave_ram is not None and not (len(wave_ram) == 32 and all(isinstance(v, int) and 0 <= v <= 15 for v in wave_ram)):
        bad.append("wave RAM: %s" % (wave_ram,))
    for k, row in enumerate(frames):
        if set(row) != set(GB_CHANNELS):
            bad.append("frame %d: channels %s" % (k, sorted(row)))
            continue
        for ch in ("pulse1", "pulse2"):
            v = row[ch]
            if v["on"] and not (0 <= v["x"] <= 2047 and v["duty"] in DUTIES and 0 <= v["vol"] <= 15):
                bad.append("frame %d %s: %s" % (k, ch, v))
        v = row["wave"]
        if v["on"] and not (0 <= v["x"] <= 2047 and v["level"] in (1, 2, 3)) or "vol" in v:
            bad.append("frame %d wave: %s" % (k, v))
        v = row["noise"]
        if v["on"] and not (0 <= v["r"] <= 7 and 0 <= v["s"] <= 13 and v["width"] in (0, 1) and 0 <= v["vol"] <= 15):
            bad.append("frame %d noise: %s" % (k, v))
    return bad


def gb_stats(frames, want, wave_ram):
    tuned = [abs(cents(gb_hz(ch, gb_wave_x(f) if ch == "wave" else gb_pulse_x(f)), f)) for ch, f in want]
    used = [c for c in GB_CHANNELS if any(r[c]["on"] for r in frames)]
    return {"frames": len(frames), "seconds": round(len(frames) / float(FRAME_HZ), 3), "channels": used,
            "max_cents_off": round(max(tuned), 2) if tuned else 0.0,
            "mean_cents_off": round(sum(tuned) / len(tuned), 2) if tuned else 0.0,
            "breaks": len(gb_check(frames, wave_ram))}


def gb(seed, preset, mutate, base):
    """One seeded Game Boy sound: params, wave RAM, driver frames, check, stats."""
    if preset == "jingle":
        params, frames, want, table = gb_jingle(seed, base)
    else:
        res = base.sfx(seed, preset, mutate)
        params = res["params"]
        frames, want, table = gb_from_sfx(res)
    ram = list(GB_WAVES[table])
    return {"seed": str(seed), "chip": "GB", "params": params, "wave_ram": ram,
            "stats": gb_stats(frames, want, ram), "breaks": gb_check(frames, ram)[:5], "frames": frames}


def gb_range(n, preset, mutate, base):
    return _range("GB", gb, n, preset, mutate, base)


def _range(name, fn, n, preset, mutate, base):
    import json
    rows = [fn(sd, preset, mutate, base) for sd in range(1, n + 1)]
    st = [x["stats"] for x in rows]
    return {"chip": name, "preset": preset, "seeds": n, "breaks": sum(s["breaks"] for s in st),
            "distinct": len({json.dumps(x["frames"], sort_keys=True) for x in rows}),
            "max_cents_off": max(s["max_cents_off"] for s in st),
            "seconds": {"min": min(s["seconds"] for s in st), "max": max(s["seconds"] for s in st)},
            "channels": sorted({c for s in st for c in s["channels"]})}


def render_gb(res, path, base, rate=None, events=None):
    """Model the DMG APU's four channels, linear DAC sum and output high-pass."""
    rate = rate or base.WAV_RATE
    frames, ram = res["frames"], res["wave_ram"]
    n = int(len(frames) * rate / FRAME_HZ)
    out = [0.0] * n
    ph = {"pulse1": 0.0, "pulse2": 0.0, "wave": 0.0}
    lfsr, nacc = 0x7FFF, 0.0
    charge = 0.999958 ** (4194304.0 / rate)
    cap = 0.0
    for i in range(n):
        row = frames[min(len(frames) - 1, i * FRAME_HZ // rate)]
        mix = 0.0
        for ch in ("pulse1", "pulse2"):
            v = row[ch]
            if v["on"]:
                ph[ch] = (ph[ch] + gb_hz(ch, v["x"]) / rate) % 1.0
                mix += v["vol"] * DUTY_SEQ[v["duty"]][int(ph[ch] * 8)] / 15.0
        v = row["wave"]
        if v["on"]:
            ph["wave"] = (ph["wave"] + gb_hz("wave", v["x"]) / rate) % 1.0
            mix += (ram[int(ph["wave"] * 32)] >> GB_LEVEL_SHIFT[v["level"]]) / 15.0
        v = row["noise"]
        if v["on"]:
            nacc += gb_noise_hz(v["r"], v["s"]) / rate
            while nacc >= 1.0:
                fb = (lfsr & 1) ^ ((lfsr >> 1) & 1)
                lfsr = (lfsr >> 1) | (fb << 14)
                if v["width"]:
                    lfsr = (lfsr & ~0x40) | (fb << 6)
                nacc -= 1.0
            mix += (v["vol"] if not (lfsr & 1) else 0) / 15.0
        x = mix / 4.0
        y = x - cap
        cap = x - y * charge
        out[i] = y
    if events is not None:
        _events(frames, GB_CHANNELS, base, events)
    return base.write_wav(path, out, rate)


# ---------------------------------------------------------------------- SNES
# SNES audio (S-SMP with the SPC700 CPU, 64 KB ARAM, and the S-DSP) facts used
# (kb/chip-era.md has the sources: fullsnes "SNES APU", the SNES Development
# Manual book 1 chapter on sound, snes.nesdev.org "S-DSP"):
#   8 voices, each plays a BRR sample from ARAM at a 14-bit pitch P
#            (0..0x3FFF): sample step P / 0x1000 at the 32000 Hz output rate,
#            so a looped cycle of L samples sounds at 32000 * P / 4096 / L Hz.
#   BRR: 9-byte blocks, a header (shift 0..12, filter 0..3, loop, end) and
#            16 signed 4-bit nibbles; filters 1..3 add p1*15/16,
#            p1*61/32 - p2*15/16, p1*115/64 - p2*13/16.
#   envelope: ADSR (attack 0..15, decay 0..7, sustain level 0..7, sustain
#            rate 0..31) on an 11-bit level; shared rate table in samples.
#   noise: one global LFSR at rate index 0..31 (same table); a voice switched
#            to noise (NON) plays it instead of its sample.
#   volume: signed 8-bit per voice; master volume; echo: delay EDL 0..15
#            (16 ms and 2 KB of ARAM per step), feedback EFB and echo volume
#            signed 8-bit, an 8-tap signed 8-bit FIR on the echo path.
#   ARAM budget: samples + echo buffer must fit; 64 KB minus the driver and
#            sequence data is kept as SNES_ARAM_FREE here.
#   Simplification: linear instead of the 4-tap Gaussian interpolation, mono
#            mix (left = right volume); stated in the kb note.
SNES_RATE = 32000
SNES_VOICES = tuple("v%d" % i for i in range(8))
SNES_ARAM_FREE = 48 * 1024
SNES_RATES = (0, 2048, 1536, 1280, 1024, 768, 640, 512, 384, 320, 256, 192, 160, 128, 96, 80,
              64, 48, 40, 32, 24, 20, 16, 12, 10, 8, 6, 5, 4, 3, 2, 1)   # samples per step, 0 = never
SNES_FIRS = {"flat": (127, 0, 0, 0, 0, 0, 0, 0), "lowpass": (64, 32, 16, 8, 4, 2, 1, 0),
             "soft": (48, 32, 24, 12, 6, 3, 1, 1), "bright": (96, 24, 8, 0, 0, 0, 0, -1)}
SNES_WAVE_TO_INST = {"square": "square", "saw": "saw", "sine": "sine", "noise": "noise"}


def snes_cycle(kind, r=None, n=32):
    """One cycle of a procedural instrument as 16-bit values (no ripped samples)."""
    if kind == "square":
        return [12000 if i < n // 2 else -12000 for i in range(n)]
    if kind == "saw":
        return [int(12000 * (1 - 2.0 * i / n)) for i in range(n)]
    if kind == "sine":
        return [int(round(12000 * math.sin(2 * math.pi * i / n))) for i in range(n)]
    amps = [1.0] + [r.range(0, 100) / 100.0 / (h + 1) for h in range(1, 6)]   # seeded additive
    vals = [sum(a * math.sin(2 * math.pi * (h + 1) * i / n) for h, a in enumerate(amps)) for i in range(n)]
    pk = max(abs(v) for v in vals) or 1.0
    return [int(round(12000 * v / pk)) for v in vals]


def _brr_filter(f, p1, p2):
    if f == 1:
        return p1 * 15 // 16
    if f == 2:
        return (p1 * 61) // 32 - (p2 * 15) // 16
    if f == 3:
        return (p1 * 115) // 64 - (p2 * 13) // 16
    return 0


def _clamp16(v):
    return max(-32768, min(32767, v))


def brr_encode(pcm):
    """Encode 16-bit PCM (length a multiple of 16) as looping BRR blocks.
    Each block tries every shift and filter and keeps the least error."""
    blocks, p1, p2 = [], 0, 0
    nb = len(pcm) // 16
    for b in range(nb):
        chunk = pcm[16 * b:16 * b + 16]
        best = None
        for f in ((0,) if b == 0 else (0, 1, 2, 3)):     # block 0 uses filter 0 so the loop restarts clean
            for sh in range(13):
                q1, q2, nib, err = p1, p2, [], 0
                for x in chunk:
                    pred = _brr_filter(f, q1, q2)
                    n = int(round((x - pred) * 2.0 / (1 << sh)))
                    n = max(-8, min(7, n))
                    y = _clamp16(((n << sh) >> 1) + pred)
                    err += (y - x) ** 2
                    q2, q1 = q1, y
                    nib.append(n)
                if best is None or err < best[0]:
                    best = (err, sh, f, nib, q1, q2)
        _, sh, f, nib, p1, p2 = best
        blocks.append({"shift": sh, "filter": f, "loop": 1, "end": int(b == nb - 1), "nibbles": nib})
    return blocks


def brr_decode(blocks):
    out, p1, p2 = [], 0, 0
    for bl in blocks:
        for n in bl["nibbles"]:
            y = _clamp16(((n << bl["shift"]) >> 1) + _brr_filter(bl["filter"], p1, p2))
            out.append(y)
            p2, p1 = p1, y
    return out


def snes_pitch(f, length=32):
    return int(round(f * length * 4096.0 / SNES_RATE))


def snes_hz(p, length=32):
    return SNES_RATE * p / 4096.0 / length


def snes_noise_rate(f):
    """sfx noise flips ~2f times a second; the nearest global noise rate index."""
    want = max(2.0 * f, 1.0)
    return min(range(1, 32), key=lambda i: (abs(math.log(SNES_RATE / float(SNES_RATES[i]) / want)), i))


def _snes_inst(kind, blocks, adsr):
    return {"kind": kind, "brr": blocks, "adsr": adsr, "loop": 0}


def _snes_echo(r, on):
    if not on:
        return {"edl": 0, "efb": 0, "evol": 0, "fir": list(SNES_FIRS["flat"]), "mvol": 127}
    return {"edl": r.pick((2, 3, 4, 5, 6)), "efb": r.pick((32, 48, 64, 80)), "evol": r.pick((40, 56, 72)),
            "fir": list(SNES_FIRS[r.pick(sorted(SNES_FIRS))]), "mvol": 127}


def snes_from_sfx(res, base):
    """One pcg.sfx result on one S-DSP voice (v0), echo seeded per sound."""
    p = res["params"]
    r = base.Rng(res.get("seed", 0), "chip", "snes", p["preset"])
    kind = SNES_WAVE_TO_INST[p["wave"]]
    insts = []
    if kind != "noise":
        insts.append(_snes_inst(kind, brr_encode(snes_cycle(kind)), {"ar": 15, "dr": 7, "sl": 7, "sr": 0}))
    echo = _snes_echo(r, p["preset"] in ("laser", "powerup", "teleport", "coin", "explosion"))
    n = max(2, int(round(p["dur"] * FRAME_HZ)))
    peak = 1.0 + p["punch"]
    frames, want = [], []
    for k in range(n):
        t = k / float(n)
        if p["arp"]:
            f = p["f0"] * 2 ** (p["arp"][min(len(p["arp"]) - 1, int(t * len(p["arp"])))] / 12.0)
        else:
            f = p["f0"] * 2 ** (p["slide_oct"] * t)
        if p["vib"]:
            f *= 1 + p["vib"] * math.sin(2 * math.pi * 14 * k / FRAME_HZ)
        env = (1 + p["punch"] * math.exp(-t * 20)) * (1 - t) ** 1.5 / peak
        vol = max(0, min(127, int(round(127 * env))))
        row = {c: _off() for c in SNES_VOICES}
        if kind == "noise":
            row["v0"] = {"on": int(vol > 0), "noise": snes_noise_rate(f), "vol": vol, "echo": int(echo["edl"] > 0),
                         "key": int(k == 0)}
        else:
            row["v0"] = {"on": int(vol > 0), "inst": 0, "pitch": min(0x3FFF, max(1, snes_pitch(f))), "vol": vol,
                         "echo": int(echo["edl"] > 0), "key": int(k == 0)}
            want.append(f)
        frames.append(row)
    return insts, echo, frames, want


def snes_jingle(seed, base):
    """Seeded fanfare over five voices: lead and a third-below harmony on a
    seeded additive instrument, bass on a sine, a noise snare tick and the
    lead's echo; ends on the tonic."""
    r = base.Rng(seed, "chip", "snes", "jingle")
    tonic = 60 + r.range(0, 11)
    shape = list(r.pick(JINGLE_SHAPES)) + [r.pick((7, 12))]
    bpm = r.pick((120, 132, 144, 160))
    fpb = int(round(FRAME_HZ * 60.0 / bpm / 2))
    notes = [(d, 4 if i == len(shape) - 1 else r.pick((1, 1, 2))) for i, d in enumerate(shape)]
    lead_pcm = snes_cycle("additive", r)
    insts = [_snes_inst("additive", brr_encode(lead_pcm), {"ar": 14, "dr": 5, "sl": 5, "sr": 12}),
             _snes_inst("sine", brr_encode(snes_cycle("sine")), {"ar": 15, "dr": 6, "sl": 6, "sr": 8})]
    echo = _snes_echo(r, True)

    def third_below(d):
        semis = d % 12
        idx = min(range(7), key=lambda i: abs(MAJOR[i] - semis))
        return (d - semis) + MAJOR[(idx - 2) % 7] - (12 if idx < 2 else 0)

    frames, want = [], []
    for i, (d, ln) in enumerate(notes):
        lead, harm = tonic + d, tonic + third_below(d)
        bass = tonic - 24 + (0 if i == len(notes) - 1 or d % 12 in (0, 4) else 7 if d % 12 in (7, 11, 2) else 5)
        nf = ln * fpb
        for k in range(nf):
            row = {c: _off() for c in SNES_VOICES}
            live = int(k < nf - 1)
            for v, m, inst, vol in (("v0", lead, 0, 100), ("v1", harm, 0, 60), ("v2", bass, 1, 110)):
                f = 440.0 * 2 ** ((m - 69) / 12.0)
                row[v] = {"on": live, "inst": inst, "pitch": snes_pitch(f), "vol": vol, "echo": int(v == "v0"),
                          "key": int(k == 0), "midi": m}
                want.append(f)
            nk = k % (2 * fpb)
            row["v3"] = {"on": int(nk < 4), "noise": 26 if nk < 4 else 1, "vol": [90, 60, 30, 12][nk] if nk < 4 else 0,
                         "echo": 0, "key": int(nk == 0)}
            frames.append(row)
    params = {"preset": "jingle", "tonic": base.note_name(tonic), "bpm": bpm,
              "notes": [base.note_name(tonic + 12 + d) for d, _ in notes], "eighths": [ln for _, ln in notes]}
    return params, insts, echo, frames, want


def snes_aram(insts, echo):
    """Bytes of ARAM the sound needs: 9 per BRR block, 4 per directory entry, 2 KB per echo step."""
    return sum(9 * len(i["brr"]) + 4 for i in insts) + 2048 * echo["edl"]


def snes_check(frames, insts, echo):
    """Every DSP register value, BRR block and the ARAM budget inside the chip's limits."""
    bad = []
    for j, ins in enumerate(insts):
        a = ins["adsr"]
        if not (0 <= a["ar"] <= 15 and 0 <= a["dr"] <= 7 and 0 <= a["sl"] <= 7 and 0 <= a["sr"] <= 31):
            bad.append("inst %d adsr: %s" % (j, a))
        for b, bl in enumerate(ins["brr"]):
            if not (0 <= bl["shift"] <= 12 and bl["filter"] in (0, 1, 2, 3) and len(bl["nibbles"]) == 16
                    and all(-8 <= n <= 7 for n in bl["nibbles"])):
                bad.append("inst %d brr block %d" % (j, b))
        if not ins["brr"] or not ins["brr"][-1]["end"] or ins["brr"][0]["filter"] != 0:
            bad.append("inst %d: brr must start with filter 0 and set end on the last block" % j)
    e = echo
    if not (0 <= e["edl"] <= 15 and all(-128 <= e[k] <= 127 for k in ("efb", "evol", "mvol"))
            and len(e["fir"]) == 8 and all(-128 <= c <= 127 for c in e["fir"]) and abs(sum(e["fir"])) <= 128):
        bad.append("echo: %s" % (e,))
    if snes_aram(insts, echo) > SNES_ARAM_FREE:
        bad.append("ARAM: %d bytes > %d" % (snes_aram(insts, echo), SNES_ARAM_FREE))
    for k, row in enumerate(frames):
        if set(row) != set(SNES_VOICES):
            bad.append("frame %d: voices %s" % (k, sorted(row)))
            continue
        for v in SNES_VOICES:
            x = row[v]
            if not x["on"]:
                continue
            ok = -128 <= x["vol"] <= 127 and x.get("echo", 0) in (0, 1)
            if "noise" in x:
                ok = ok and 0 <= x["noise"] <= 31 and "pitch" not in x
            else:
                ok = ok and 0 <= x["inst"] < len(insts) and 0 < x["pitch"] <= 0x3FFF
            if not ok:
                bad.append("frame %d %s: %s" % (k, v, x))
        if len({row[v]["noise"] for v in SNES_VOICES if row[v]["on"] and "noise" in row[v]}) > 1:
            bad.append("frame %d: two noise rates (the DSP has one noise clock)" % k)
    return bad


def snes_stats(frames, insts, echo, want):
    tuned = [abs(cents(snes_hz(min(0x3FFF, max(1, snes_pitch(f)))), f)) for f in want]
    used = [c for c in SNES_VOICES if any(r[c]["on"] for r in frames)]
    return {"frames": len(frames), "seconds": round(len(frames) / float(FRAME_HZ), 3), "channels": used,
            "max_cents_off": round(max(tuned), 2) if tuned else 0.0,
            "mean_cents_off": round(sum(tuned) / len(tuned), 2) if tuned else 0.0,
            "aram_bytes": snes_aram(insts, echo), "echo_ms": 16 * echo["edl"],
            "breaks": len(snes_check(frames, insts, echo))}


def snes(seed, preset, mutate, base):
    """One seeded SNES sound: params, BRR instruments, echo, voice frames, check, stats."""
    if preset == "jingle":
        params, insts, echo, frames, want = snes_jingle(seed, base)
    else:
        res = base.sfx(seed, preset, mutate)
        params = res["params"]
        insts, echo, frames, want = snes_from_sfx(dict(res, seed=str(seed)), base)
    return {"seed": str(seed), "chip": "SNES", "params": params, "instruments": insts, "echo": echo,
            "stats": snes_stats(frames, insts, echo, want), "breaks": snes_check(frames, insts, echo)[:5],
            "frames": frames}


def snes_range(n, preset, mutate, base):
    return _range("SNES", snes, n, preset, mutate, base)


def _snes_env(adsr):
    """Per-sample ADSR levels (0..0x7FF) after key-on, as a generator."""
    lvl, stage, cnt = 0, 0, 0
    ar = adsr["ar"] * 2 + 1
    dr = adsr["dr"] * 2 + 16
    sb = (adsr["sl"] + 1) * 0x100
    while True:
        rate = ar if stage == 0 else dr if stage == 1 else adsr["sr"]
        period = SNES_RATES[rate]
        cnt += 1
        if period and cnt >= period:
            cnt = 0
            if stage == 0:
                lvl += 1024 if adsr["ar"] == 15 else 32
                if lvl >= 0x7E0:
                    lvl, stage = min(lvl, 0x7FF), 1
            else:
                lvl -= ((lvl - 1) >> 8) + 1
                lvl = max(lvl, 0)
                if stage == 1 and lvl <= sb:
                    stage = 2
        yield lvl


def render_snes(res, path, base, rate=None, events=None):
    """Model the S-DSP: BRR voices with ADSR, global noise, voice volume,
    echo with an 8-tap FIR and feedback, at the DSP's own 32 kHz."""
    rate = SNES_RATE
    frames, insts, e = res["frames"], res["instruments"], res["echo"]
    pcm = [brr_decode(i["brr"]) for i in insts]
    n = int(len(frames) * rate / FRAME_HZ) + 512 * e["edl"] * 3
    out = [0.0] * n
    pos = {v: 0.0 for v in SNES_VOICES}
    env = {v: None for v in SNES_VOICES}
    lfsr, ncnt = 0x4000, 0
    ebuf = [0.0] * max(1, 512 * e["edl"])
    ehist = [0.0] * 8
    ep = 0
    for i in range(n):
        fi = i * FRAME_HZ // rate
        row = frames[fi] if fi < len(frames) else None
        first = row is not None and (i * FRAME_HZ) % rate < FRAME_HZ
        nrate = 0
        if row:
            for v in SNES_VOICES:
                if row[v]["on"] and "noise" in row[v]:
                    nrate = row[v]["noise"]
        if nrate and SNES_RATES[nrate]:
            ncnt += 1
            if ncnt >= SNES_RATES[nrate]:
                ncnt = 0
                lfsr = (lfsr >> 1) | ((((lfsr << 13) ^ (lfsr << 14)) & 0x4000))
        noise = (lfsr << 1) & 0xFFFE                 # the DSP outputs the LFSR doubled, as signed 16-bit
        noise = (noise - 0x10000 if noise & 0x8000 else noise) / 32768.0
        main = echo_in = 0.0
        if row:
            for v in SNES_VOICES:
                x = row[v]
                if not x["on"]:
                    env[v] = None
                    continue
                if x.get("key") and first or env[v] is None:
                    adsr = insts[x["inst"]]["adsr"] if "inst" in x else {"ar": 15, "dr": 7, "sl": 7, "sr": 0}
                    env[v], pos[v] = _snes_env(adsr), 0.0
                lv = next(env[v]) / 2047.0
                if "noise" in x:
                    s = noise
                else:
                    smp = pcm[x["inst"]]
                    L = len(smp)
                    a = int(pos[v]) % L
                    fr = pos[v] - int(pos[v])
                    s = (smp[a] * (1 - fr) + smp[(a + 1) % L] * fr) / 32768.0
                    pos[v] += x["pitch"] / 4096.0
                y = s * lv * x["vol"] / 128.0
                main += y
                if x.get("echo"):
                    echo_in += y
        if e["edl"]:
            back = ebuf[ep]
            ehist = ehist[1:] + [back]
            fir = sum(c * h for c, h in zip(e["fir"], reversed(ehist))) / 128.0
            ebuf[ep] = echo_in + fir * e["efb"] / 128.0
            ep = (ep + 1) % len(ebuf)
            out[i] = main * e["mvol"] / 128.0 + fir * e["evol"] / 128.0
        else:
            out[i] = main * e["mvol"] / 128.0
    if events is not None:
        _events(frames, [v for v in SNES_VOICES if any(r[v]["on"] for r in frames)], base, events)
    return base.write_wav(path, out, rate)


# ------------------------------------------------------------------- Genesis
# Sega Genesis / Mega Drive sound (YM2612 FM + SN76489-compatible PSG in the
# VDP) facts used (kb/chip-era.md has the sources: the YM2612 section of the
# Sega Genesis Technical Overview / "Genesis Software Manual", plutiedev.com
# "YM2612 registers", smspower.org "SN76489"):
#   YM2612: 6 FM channels, 4 operators each; master clock 7670453 Hz (NTSC),
#            sample rate clock / 144 = 53267 Hz. Pitch per channel: 11-bit
#            F-number and 3-bit block, f = fnum * 53267 * 2^(block-1) / 2^20.
#            8 algorithms connect the operators; operator 1 has feedback 0..7.
#            Per operator: MUL 0..15 (0 = x0.5), DT 0..7, TL 0..127 (0.75 dB
#            steps), AR, D1R, D2R 0..31, SL 0..15 (3 dB steps), RR 0..15.
#            Channel 6 can be an 8-bit PCM DAC instead (not used: no samples).
#            Output: 9-bit DAC per channel, summed.
#   PSG (SN76489 in the VDP): clock 3579545 Hz; 3 square tones, f = clock /
#            (32 * N), N 10-bit 1..1023; 4-bit attenuation, 2 dB a step,
#            15 = off; noise: 16-bit LFSR (Sega taps bits 0 and 3 for white,
#            plain shift for periodic), shifted at clock / 16 / N with N 16,
#            32, 64 or tone 3's N (rate code 3).
#   Simplifications (stated in kb): envelopes run in dB at an approximate
#            rate table (time for 96 dB = 25 s * 2^(-rate/2)), DT is a small
#            fixed cents offset, no LFO, no SSG-EG, no key scaling; mixer
#            FM sum + PSG at about a third of an FM channel, then the Model 1
#            board's first-order low-pass near 3.4 kHz and a DC high-pass.
GEN_FM_RATE = 7670453.0 / 144
GEN_PSG_CLOCK = 3579545.0
GEN_CHANNELS = ("fm1", "fm2", "fm3", "fm4", "fm5", "fm6", "psg1", "psg2", "psg3", "noise")
GEN_CARRIERS = {0: (3,), 1: (3,), 2: (3,), 3: (3,), 4: (1, 3), 5: (1, 2, 3), 6: (1, 2, 3), 7: (0, 1, 2, 3)}
GEN_DT_CENTS = (0, 1, 2, 3, 0, -1, -2, -3)
GEN_NOISE_N = (16, 32, 64)
GEN_WAVE_TO_CH = {"square": "psg1", "saw": "fm1", "sine": "fm1", "noise": "noise"}


def _op(mul=1, tl=127, ar=31, d1r=0, sl=0, d2r=0, rr=15, dt=0):
    return {"mul": mul, "dt": dt, "tl": tl, "ar": ar, "d1r": d1r, "sl": sl, "d2r": d2r, "rr": rr}


GEN_PATCHES = {
    "saw": {"alg": 7, "fb": 6, "ops": [_op(1, 0, 31, 4, 2, 2, 8), _op(), _op(), _op()]},
    "bell": {"alg": 4, "fb": 0, "ops": [_op(7, 34, 31, 8, 4, 3, 6), _op(1, 0, 31, 6, 6, 3, 6), _op(), _op()]},
    "epiano": {"alg": 4, "fb": 3, "ops": [_op(1, 28, 31, 9, 5, 4, 8), _op(1, 0, 31, 5, 4, 3, 7),
                                         _op(14, 44, 31, 12, 10, 6, 8, 3), _op(1, 6, 31, 5, 4, 3, 7)]},
    "brass": {"alg": 4, "fb": 5, "ops": [_op(1, 24, 26, 4, 3, 2, 8), _op(1, 0, 24, 3, 2, 1, 8),
                                        _op(2, 32, 26, 4, 3, 2, 8, 2), _op(1, 8, 24, 3, 2, 1, 8)]},
    "bass": {"alg": 0, "fb": 5, "ops": [_op(1, 30, 31, 10, 6, 4, 10), _op(2, 36, 31, 12, 8, 6, 10),
                                       _op(1, 26, 31, 12, 6, 5, 10), _op(1, 0, 31, 7, 3, 4, 10)]},
}


def gen_fnum(f):
    """(block, fnum) with the lowest block that keeps fnum within 11 bits."""
    for block in range(8):
        fn = int(round(f * 2 ** 20 / (GEN_FM_RATE * 2 ** (block - 1))))
        if fn <= 2047:
            return block, max(0, fn)
    return 7, 2047


def gen_fm_hz(block, fnum):
    return fnum * GEN_FM_RATE * 2 ** (block - 1) / 2 ** 20


def gen_psg_n(f):
    return min(1023, max(1, int(round(GEN_PSG_CLOCK / (32.0 * f)))))


def gen_psg_hz(n):
    return GEN_PSG_CLOCK / (32.0 * n)


def gen_att(env, step):
    """Linear envelope 0..1 to an attenuation code of `step` dB a unit."""
    return 999 if env <= 0 else int(round(-20.0 * math.log10(env) / step))


def gen_from_sfx(res, base):
    """Driver frames for one pcg.sfx result: square on a PSG tone, saw and
    sine on an FM channel (one-operator saw by feedback, or a seeded
    two-operator bell/e-piano), noise on the PSG noise channel."""
    p = res["params"]
    r = base.Rng(res.get("seed", 0), "chip", "gen", p["preset"])
    ch = GEN_WAVE_TO_CH[p["wave"]]
    patches = []
    if ch == "fm1":
        name = "saw" if p["wave"] == "saw" else r.pick(("bell", "epiano"))
        patches.append(dict(GEN_PATCHES[name], name=name))
    n = max(2, int(round(p["dur"] * FRAME_HZ)))
    peak = 1.0 + p["punch"]
    frames, want = [], []
    for k in range(n):
        t = k / float(n)
        if p["arp"]:
            f = p["f0"] * 2 ** (p["arp"][min(len(p["arp"]) - 1, int(t * len(p["arp"])))] / 12.0)
        else:
            f = p["f0"] * 2 ** (p["slide_oct"] * t)
        if p["vib"]:
            f *= 1 + p["vib"] * math.sin(2 * math.pi * 14 * k / FRAME_HZ)
        env = (1 + p["punch"] * math.exp(-t * 20)) * (1 - t) ** 1.5 / peak
        row = {c: _off() for c in GEN_CHANNELS}
        if ch == "noise":
            att = min(15, gen_att(env, 2.0))
            n3 = gen_psg_n(max(f, 30.0) / 4.0)
            row["noise"] = {"on": int(att < 15), "white": 0 if p["preset"] == "hit" else 1, "rate": 3, "att": att}
            row["psg3"] = {"on": 0, "n": n3, "att": 15}
        elif ch == "psg1":
            att = min(15, gen_att(env, 2.0))
            row["psg1"] = {"on": int(att < 15), "n": gen_psg_n(f), "att": att}
            want.append(("psg", f))
        else:
            vol = min(127, gen_att(env, 0.75))
            block, fnum = gen_fnum(f)
            row["fm1"] = {"on": int(vol < 127), "key": int(k == 0), "block": block, "fnum": fnum, "patch": 0, "vol": vol}
            want.append(("fm", f))
        frames.append(row)
    return patches, frames, want


def gen_jingle(seed, base):
    """Seeded fanfare across both chips: FM lead (brass or e-piano), FM bass,
    PSG tone a diatonic third below the lead, PSG noise hat on each eighth
    (periodic on the off-beat); ends on the tonic."""
    r = base.Rng(seed, "chip", "gen", "jingle")
    tonic = 60 + r.range(0, 11)
    shape = list(r.pick(JINGLE_SHAPES)) + [r.pick((7, 12))]
    bpm = r.pick((132, 144, 160, 176))
    lead = r.pick(("brass", "epiano", "bell"))
    patches = [dict(GEN_PATCHES[lead], name=lead), dict(GEN_PATCHES["bass"], name="bass")]
    fpb = int(round(FRAME_HZ * 60.0 / bpm / 2))
    notes = [(d, 4 if i == len(shape) - 1 else r.pick((1, 1, 2))) for i, d in enumerate(shape)]

    def third_below(d):
        semis = d % 12
        idx = min(range(7), key=lambda i: abs(MAJOR[i] - semis))
        return (d - semis) + MAJOR[(idx - 2) % 7] - (12 if idx < 2 else 0)

    frames, want = [], []
    for i, (d, ln) in enumerate(notes):
        lm, hm = tonic + 12 + d, tonic + 12 + third_below(d)
        bm = tonic - 12 + (0 if i == len(notes) - 1 or d % 12 in (0, 4) else 7 if d % 12 in (7, 11, 2) else 5)
        nf = ln * fpb
        for k in range(nf):
            row = {c: _off() for c in GEN_CHANNELS}
            held = k < nf - 1
            for ch, m, pi, vol in (("fm1", lm, 0, 0), ("fm2", bm, 1, 4)):
                f = 440.0 * 2 ** ((m - 69) / 12.0)
                block, fnum = gen_fnum(f)
                row[ch] = {"on": int(held), "key": int(k == 0), "block": block, "fnum": fnum, "patch": pi,
                           "vol": vol, "midi": m}
                want.append(("fm", f))
            fh = 440.0 * 2 ** ((hm - 69) / 12.0)
            row["psg1"] = {"on": int(held), "n": gen_psg_n(fh), "att": 6 + min(6, k // 4) if held else 15, "midi": hm}
            want.append(("psg", fh))
            nk = k % fpb
            row["noise"] = {"on": int(nk < 3), "white": 1 - (k // fpb) % 2, "rate": 0, "att": (2, 6, 10)[nk] if nk < 3 else 15}
            frames.append(row)
    params = {"preset": "jingle", "tonic": base.note_name(tonic), "bpm": bpm, "lead_patch": lead,
              "notes": [base.note_name(tonic + 12 + d) for d, _ in notes], "eighths": [ln for _, ln in notes]}
    return params, patches, frames, want


def gen_check(frames, patches):
    """Every register value inside the YM2612's and the PSG's limits."""
    bad = []
    lim = {"mul": 15, "dt": 7, "tl": 127, "ar": 31, "d1r": 31, "sl": 15, "d2r": 31, "rr": 15}
    for i, pt in enumerate(patches):
        if pt.get("alg") not in range(8) or pt.get("fb") not in range(8) or len(pt.get("ops", ())) != 4:
            bad.append("patch %d: alg/fb/ops %s" % (i, {k: pt.get(k) for k in ("alg", "fb")}))
            continue
        for j, o in enumerate(pt["ops"]):
            for key, hi in lim.items():
                if not (isinstance(o.get(key), int) and 0 <= o[key] <= hi):
                    bad.append("patch %d op %d: %s=%s" % (i, j + 1, key, o.get(key)))
    for k, row in enumerate(frames):
        if set(row) != set(GEN_CHANNELS):
            bad.append("frame %d: channels %s" % (k, sorted(row)))
            continue
        for ch in GEN_CHANNELS[:6]:
            v = row[ch]
            if v["on"] and not (0 <= v["block"] <= 7 and 0 <= v["fnum"] <= 2047 and 0 <= v["patch"] < len(patches)
                                and 0 <= v["vol"] <= 127):
                bad.append("frame %d %s: %s" % (k, ch, v))
        for ch in ("psg1", "psg2", "psg3"):
            v = row[ch]
            if (v["on"] or "n" in v) and not (1 <= v["n"] <= 1023 and 0 <= v["att"] <= 15):
                bad.append("frame %d %s: %s" % (k, ch, v))
        v = row["noise"]
        if v["on"] and not (v["rate"] in (0, 1, 2, 3) and v["white"] in (0, 1) and 0 <= v["att"] <= 15
                            and (v["rate"] < 3 or "n" in row["psg3"])):
            bad.append("frame %d noise: %s" % (k, v))
    return bad


def gen_stats(frames, patches, want):
    tuned = [abs(cents(gen_fm_hz(*gen_fnum(f)) if kind == "fm" else gen_psg_hz(gen_psg_n(f)), f)) for kind, f in want]
    used = [c for c in GEN_CHANNELS if any(r[c]["on"] for r in frames)]
    return {"frames": len(frames), "seconds": round(len(frames) / float(FRAME_HZ), 3), "channels": used,
            "max_cents_off": round(max(tuned), 2) if tuned else 0.0,
            "mean_cents_off": round(sum(tuned) / len(tuned), 2) if tuned else 0.0,
            "breaks": len(gen_check(frames, patches))}


def gen(seed, preset, mutate, base):
    """One seeded Genesis sound: params, FM patches, driver frames, check, stats."""
    if preset == "jingle":
        params, patches, frames, want = gen_jingle(seed, base)
    else:
        res = base.sfx(seed, preset, mutate)
        params = res["params"]
        patches, frames, want = gen_from_sfx(dict(res, seed=str(seed)), base)
    return {"seed": str(seed), "chip": "GEN", "params": params, "patches": patches,
            "stats": gen_stats(frames, patches, want), "breaks": gen_check(frames, patches)[:5], "frames": frames}


def gen_range(n, preset, mutate, base):
    return _range("GEN", gen, n, preset, mutate, base)


def _gen_rate_db(rate):
    """dB per second for an envelope rate 0..31 (0 holds)."""
    return 0.0 if rate <= 0 else 96.0 / (25.0 * 2 ** (-rate / 2.0))


def render_gen(res, path, base, rate=None, events=None):
    """Model the YM2612 (4-op FM, 8 algorithms, op-1 feedback, ADSR in dB,
    9-bit channel DAC) plus the PSG (3 squares, Sega 16-bit noise LFSR),
    then the Model 1 output low-pass and a DC high-pass."""
    rate = rate or base.WAV_RATE
    frames, patches = res["frames"], res["patches"]
    tail = int(0.15 * rate)
    n = int(len(frames) * rate / FRAME_HZ) + tail
    out = [0.0] * n
    tau = 2 * math.pi
    st = {}
    for ch in GEN_CHANNELS[:6]:
        st[ch] = {"ph": [0.0] * 4, "att": [96.0] * 4, "stage": ["off"] * 4, "fb": [0.0, 0.0], "pi": 0, "f": 0.0, "vol": 0}
    psg_ph = {"psg1": 0.0, "psg2": 0.0, "psg3": 0.0}
    lfsr, nacc, nbit = 0x8000, 0.0, 0
    lp_a = 1.0 - math.exp(-tau * 3390.0 / rate)
    lp, hp_x, hp_y = 0.0, 0.0, 0.0
    dt = 1.0 / rate
    last = {c: _off() for c in GEN_CHANNELS}
    for i in range(n):
        fi = i * FRAME_HZ // rate
        row = frames[fi] if fi < len(frames) else last
        newframe = fi < len(frames) and (i * FRAME_HZ) % rate < FRAME_HZ
        mix = 0.0
        for ch in GEN_CHANNELS[:6]:
            s, v = st[ch], row[ch]
            if newframe:
                if v["on"] and (v.get("key") or s["stage"][3] in ("off", "rel") and all(x in ("off", "rel") for x in s["stage"])):
                    s["stage"] = ["att"] * 4
                    s["pi"] = v["patch"]
                elif not v["on"]:
                    s["stage"] = ["rel" if x != "off" else "off" for x in s["stage"]]
                if v["on"]:
                    s["f"], s["vol"], s["pi"] = gen_fm_hz(v["block"], v["fnum"]), v["vol"], v["patch"]
            if all(x == "off" for x in s["stage"]):
                continue
            pt = patches[s["pi"]]
            ops, alg = pt["ops"], pt["alg"]
            o = [0.0] * 4
            for j in range(4):
                op = ops[j]
                a, stg = s["att"][j], s["stage"][j]
                if stg == "att":
                    a -= _gen_rate_db(op["ar"]) * 6 * dt if op["ar"] < 31 else 96.0
                    if a <= 0:
                        a, stg = 0.0, "d1"
                elif stg == "d1":
                    a += _gen_rate_db(op["d1r"]) * dt
                    if a >= op["sl"] * 3.0 * (1 if op["sl"] < 15 else 31 / 15.0):
                        stg = "d2"
                elif stg == "d2":
                    a += _gen_rate_db(op["d2r"]) * dt
                elif stg == "rel":
                    a += _gen_rate_db(op["rr"] * 2 + 1) * dt
                if a >= 96.0 and stg in ("rel", "d2"):
                    a, stg = 96.0, "off"
                s["att"][j], s["stage"][j] = a, stg
                mul = op["mul"] if op["mul"] else 0.5
                s["ph"][j] = (s["ph"][j] + s["f"] * mul * 2 ** (GEN_DT_CENTS[op["dt"]] * 3 / 1200.0) * dt) % 1.0
            tot = [s["att"][j] + ops[j]["tl"] * 0.75 + (s["vol"] * 0.75 if j in GEN_CARRIERS[alg] else 0) for j in range(4)]
            g = [0.0 if x >= 96 else 10 ** (-x / 20.0) for x in tot]
            fbm = (s["fb"][0] + s["fb"][1]) * 0.5 * (math.pi / 2 ** (7 - pt["fb"]) * 2 if pt["fb"] else 0.0)

            def opv(j, mod):
                return g[j] * math.sin(tau * s["ph"][j] + mod * math.pi * 2)
            o[0] = g[0] * math.sin(tau * s["ph"][0] + fbm)
            s["fb"] = [o[0], s["fb"][0]]
            if alg == 0:
                o[1] = opv(1, o[0]); o[2] = opv(2, o[1]); o[3] = opv(3, o[2])
            elif alg == 1:
                o[1] = opv(1, 0); o[2] = opv(2, o[0] + o[1]); o[3] = opv(3, o[2])
            elif alg == 2:
                o[1] = opv(1, 0); o[2] = opv(2, o[1]); o[3] = opv(3, o[0] + o[2])
            elif alg == 3:
                o[1] = opv(1, o[0]); o[2] = opv(2, 0); o[3] = opv(3, o[1] + o[2])
            elif alg == 4:
                o[1] = opv(1, o[0]); o[2] = opv(2, 0); o[3] = opv(3, o[2])
            elif alg in (5, 6):
                o[1] = opv(1, o[0]); o[2] = opv(2, o[0] if alg == 5 else 0); o[3] = opv(3, o[0] if alg == 5 else 0)
            else:
                o[1] = opv(1, 0); o[2] = opv(2, 0); o[3] = opv(3, 0)
            c = sum(o[j] for j in GEN_CARRIERS[alg])
            c = max(-1.0, min(1.0, c))
            mix += round(c * 255) / 255.0
        for ch in ("psg1", "psg2", "psg3"):
            v = row[ch]
            if "n" in v:
                psg_ph[ch] = (psg_ph[ch] + gen_psg_hz(v["n"]) * dt) % 1.0
            if v["on"] and v["att"] < 15:
                mix += 0.35 * 10 ** (-v["att"] * 2 / 20.0) * (1 if psg_ph[ch] < 0.5 else -1)
        v = row["noise"]
        if v["on"]:
            nn = row["psg3"].get("n", 1) if v["rate"] == 3 else GEN_NOISE_N[v["rate"]]
            nacc += GEN_PSG_CLOCK / 16.0 / nn * dt
            while nacc >= 1.0:
                nbit = lfsr & 1
                fb = ((lfsr & 1) ^ ((lfsr >> 3) & 1)) if v["white"] else (lfsr & 1)
                lfsr = (lfsr >> 1) | (fb << 15)
                nacc -= 1.0
            if v["att"] < 15:
                mix += 0.35 * 10 ** (-v["att"] * 2 / 20.0) * (1 if nbit else -1)
        lp += lp_a * (mix / 3.0 - lp)
        hp_y = lp - hp_x + 0.995 * hp_y
        hp_x = lp
        out[i] = hp_y
        if fi < len(frames):
            last = {c: (dict(frames[fi][c], on=0) if c.startswith("fm") else _off()) for c in GEN_CHANNELS}
    if events is not None:
        _events(frames, [c for c in GEN_CHANNELS if any(r[c]["on"] for r in frames)], base, events)
    return base.write_wav(path, out, rate)


# ----------------------------------------------------------------------- SID
# Commodore 64 SID (MOS 6581, later 8580) facts used (kb/chip-era.md has the
# sources: the MOS 6581 SID datasheet, the Commodore 64 Programmer's Reference
# Guide chapter 4 and appendix O, reSID notes):
#   3 voices, clock 1022727 Hz (NTSC; PAL 985248). Pitch: 16-bit register,
#            f = Fn * clock / 2^24 (0.061 Hz steps, top about 3995 Hz).
#   Waveform bits per voice: triangle, sawtooth, pulse, noise (one each here;
#            combined waveforms AND together on real chips and are not used).
#            Pulse width: 12-bit PW, duty = PW / 4096.
#   Noise: 23-bit LFSR (taps 22 and 17), clocked when oscillator bit 19 rises,
#            so its pitch follows the voice frequency.
#   Ring mod: voice N's triangle is replaced by its XOR with voice N-1's
#            oscillator MSB (voice 1 by voice 3); needs the triangle waveform.
#   Hard sync: voice N's oscillator resets when voice N-1's wraps.
#   ADSR per voice, 4 bits each: attack 2 ms..8 s, decay and release 6 ms..24 s,
#            sustain a level 0..15; the envelope runs while GATE is set and
#            releases when it is cleared (a new note needs gate off, then on).
#   Filter: one multimode filter (low, band, high pass) any voice can be routed
#            through; 11-bit cutoff, 4-bit resonance; 4-bit master volume.
#   Simplifications (stated in kb): the 8580's near-linear cutoff curve (30 Hz
#            + 5.8 Hz a step; the 6581's curve differs chip to chip), a
#            Chamberlin state-variable filter, the exponential decay counter
#            approximated, no combined waveforms, no ADSR delay bug.
SID_CLOCK = 1022727.0
SID_VOICES = ("v1", "v2", "v3")
SID_WAVES = ("tri", "saw", "pulse", "noise")
SID_ATTACK_MS = (2, 8, 16, 24, 38, 56, 68, 80, 100, 250, 500, 800, 1000, 3000, 5000, 8000)
SID_DECAY_MS = tuple(3 * x for x in SID_ATTACK_MS)
SID_WAVE_TO = {"square": "pulse", "saw": "saw", "sine": "tri", "noise": "noise"}
SID_MOD = {"v1": "v3", "v2": "v1", "v3": "v2"}


def sid_freq(f):
    return min(65535, max(0, int(round(f * 2 ** 24 / SID_CLOCK))))


def sid_hz(n):
    return n * SID_CLOCK / 2 ** 24


def sid_ms_index(ms, table):
    return min(range(16), key=lambda i: abs(table[i] - ms))


def sid_cutoff_hz(fc):
    return 30.0 + 5.8 * fc


def _sid_filter_off():
    return {"fc": 0, "res": 0, "mode": "lp", "vol": 15}


def sid_from_sfx(res, base):
    """Driver frames for one pcg.sfx result on voice 1: square as pulse (a
    teleport sweeps the pulse width), saw as sawtooth (a laser is hard-synced
    to voice 3 for the sync sweep), sine as a triangle ring-modulated by voice 3,
    noise as noise through the low-pass filter sweeping shut."""
    p = res["params"]
    r = base.Rng(res.get("seed", 0), "chip", "sid", p["preset"])
    wave = SID_WAVE_TO[p["wave"]]
    n = max(2, int(round(p["dur"] * FRAME_HZ)))
    ms = p["dur"] * 1000.0
    adsr = {"a": 0, "d": sid_ms_index(ms * 0.9, SID_DECAY_MS), "s": 0 if p["punch"] > 0.3 else 4,
            "r": sid_ms_index(ms * 0.3, SID_DECAY_MS)}
    ring = int(wave == "tri")
    sync = int(wave == "saw" and p["preset"] == "laser")
    ratio = r.pick((1.41, 1.5, 2.37, 3.11)) if ring else r.pick((0.25, 0.33, 0.5))
    res_q = r.range(6, 15)
    frames, want = [], []
    for k in range(n):
        t = k / float(n)
        if p["arp"]:
            f = p["f0"] * 2 ** (p["arp"][min(len(p["arp"]) - 1, int(t * len(p["arp"])))] / 12.0)
        else:
            f = p["f0"] * 2 ** (p["slide_oct"] * t)
        if p["vib"]:
            f *= 1 + p["vib"] * math.sin(2 * math.pi * 14 * k / FRAME_HZ)
        row = {v: _off() for v in SID_VOICES}
        row["filter"] = _sid_filter_off()
        held = int(k < n - 1)
        if wave == "noise":
            fn = sid_freq(max(f, 30.0) * 2.0)
        else:
            fn = sid_freq(f)
            want.append(f)
        pw = int(round(p["duty"] * 4095)) if wave == "pulse" else 2048
        if wave == "pulse" and p["preset"] == "teleport":
            pw = int(2048 + 1800 * math.sin(2 * math.pi * 3 * t))
        v1 = dict(adsr, on=held, key=int(k == 0), wave=wave, freq=fn, pw=max(0, min(4095, pw)),
                  ring=ring, sync=sync, filt=int(wave == "noise"))
        row["v1"] = v1
        if ring or sync:
            row["v3"] = {"on": 0, "freq": sid_freq(f * ratio), "wave": "tri", "pw": 2048}
        if wave == "noise":
            row["filter"] = {"fc": max(0, min(2047, int(round(1400 * (1 - t) ** 2)) + 60)), "res": res_q,
                             "mode": "lp", "vol": 15}
        frames.append(row)
    return frames, want


def sid_jingle(seed, base):
    """Seeded fanfare in the C64 style: voice 1 a pulse lead with a pulse-width
    sweep, voice 2 a sawtooth bass through the resonant low-pass, voice 3
    multiplexed (two noise frames for a hat on each eighth, then a triangle a
    diatonic third below the lead); ends on the tonic."""
    r = base.Rng(seed, "chip", "sid", "jingle")
    tonic = 60 + r.range(0, 11)
    shape = list(r.pick(JINGLE_SHAPES)) + [r.pick((7, 12))]
    bpm = r.pick((132, 144, 160, 176))
    fc0 = r.range(500, 1100)
    res_q = r.range(8, 15)
    fpb = int(round(FRAME_HZ * 60.0 / bpm / 2))
    notes = [(d, 4 if i == len(shape) - 1 else r.pick((1, 1, 2))) for i, d in enumerate(shape)]

    def third_below(d):
        semis = d % 12
        idx = min(range(7), key=lambda i: abs(MAJOR[i] - semis))
        return (d - semis) + MAJOR[(idx - 2) % 7] - (12 if idx < 2 else 0)

    frames, want = [], []
    fr = 0
    for i, (d, ln) in enumerate(notes):
        lm, hm = tonic + 12 + d, tonic + third_below(d)
        bm = tonic - 24 + (0 if i == len(notes) - 1 or d % 12 in (0, 4) else 7 if d % 12 in (7, 11, 2) else 5)
        nf = ln * fpb
        for k in range(nf):
            held = int(k < nf - 1)
            fl, fb, fh = (440.0 * 2 ** ((m - 69) / 12.0) for m in (lm, bm, hm))
            row = {"v1": {"on": held, "key": int(k == 0), "wave": "pulse", "freq": sid_freq(fl),
                          "pw": int(1024 + 900 * math.sin(2 * math.pi * fr / 48.0)), "a": 1, "d": 6, "s": 10, "r": 4,
                          "ring": 0, "sync": 0, "filt": 0, "midi": lm},
                   "v2": {"on": held, "key": int(k == 0), "wave": "saw", "freq": sid_freq(fb), "pw": 2048,
                          "a": 0, "d": 5, "s": 8, "r": 3, "ring": 0, "sync": 0, "filt": 1, "midi": bm}}
            want += [fl, fb]
            nk = k % fpb
            if nk < 2:
                row["v3"] = {"on": 1, "key": int(nk == 0), "wave": "noise", "freq": sid_freq(3000.0), "pw": 2048,
                             "a": 0, "d": 1, "s": 0, "r": 0, "ring": 0, "sync": 0, "filt": 0}
            else:
                row["v3"] = {"on": int(nk < fpb - 1), "key": int(nk == 2), "wave": "tri", "freq": sid_freq(fh),
                             "pw": 2048, "a": 0, "d": 4, "s": 6, "r": 2, "ring": 0, "sync": 0, "filt": 0, "midi": hm}
                want.append(fh)
            row["filter"] = {"fc": max(0, min(2047, fc0 + int(500 * (1 - k / float(nf))))), "res": res_q,
                             "mode": "lp", "vol": 15}
            frames.append(row)
            fr += 1
    params = {"preset": "jingle", "tonic": base.note_name(tonic), "bpm": bpm, "cutoff": fc0, "resonance": res_q,
              "notes": [base.note_name(tonic + 12 + d) for d, _ in notes], "eighths": [ln for _, ln in notes]}
    return params, frames, want


def sid_check(frames):
    """Every register value inside the SID's limits."""
    bad = []
    for k, row in enumerate(frames):
        if set(row) != set(SID_VOICES) | {"filter"}:
            bad.append("frame %d: registers %s" % (k, sorted(row)))
            continue
        for v in SID_VOICES:
            x = row[v]
            if "freq" in x and not (isinstance(x["freq"], int) and 0 <= x["freq"] <= 65535):
                bad.append("frame %d %s: freq %s" % (k, v, x["freq"]))
            if not x["on"]:
                continue
            ok = (x.get("wave") in SID_WAVES and 0 <= x.get("pw", -1) <= 4095
                  and all(isinstance(x.get(e), int) and 0 <= x[e] <= 15 for e in "adsr")
                  and x.get("ring") in (0, 1) and x.get("sync") in (0, 1) and x.get("filt") in (0, 1))
            if not ok:
                bad.append("frame %d %s: %s" % (k, v, x))
                continue
            if x["ring"] and x["wave"] != "tri":
                bad.append("frame %d %s: ring mod needs the triangle" % (k, v))
            if (x["ring"] or x["sync"]) and "freq" not in row[SID_MOD[v]]:
                bad.append("frame %d %s: modulator %s has no frequency" % (k, v, SID_MOD[v]))
        fl = row["filter"]
        if not (0 <= fl.get("fc", -1) <= 2047 and 0 <= fl.get("res", -1) <= 15 and 0 <= fl.get("vol", -1) <= 15
                and fl.get("mode") in ("lp", "bp", "hp")):
            bad.append("frame %d filter: %s" % (k, fl))
    return bad


def sid_stats(frames, want):
    tuned = [abs(cents(sid_hz(sid_freq(f)), f)) for f in want if f < sid_hz(65535)]
    used = [v for v in SID_VOICES if any(r[v]["on"] for r in frames)]
    return {"frames": len(frames), "seconds": round(len(frames) / float(FRAME_HZ), 3), "channels": used,
            "max_cents_off": round(max(tuned), 2) if tuned else 0.0,
            "mean_cents_off": round(sum(tuned) / len(tuned), 2) if tuned else 0.0,
            "ring_or_sync": any(r[v].get("ring") or r[v].get("sync") for r in frames for v in SID_VOICES),
            "breaks": len(sid_check(frames))}


def sid(seed, preset, mutate, base):
    """One seeded C64 SID sound: params, driver frames, check, stats."""
    if preset == "jingle":
        params, frames, want = sid_jingle(seed, base)
    else:
        res = base.sfx(seed, preset, mutate)
        params = res["params"]
        frames, want = sid_from_sfx(dict(res, seed=str(seed)), base)
    return {"seed": str(seed), "chip": "SID", "params": params, "stats": sid_stats(frames, want),
            "breaks": sid_check(frames)[:5], "frames": frames}


def sid_range(n, preset, mutate, base):
    return _range("SID", sid, n, preset, mutate, base)


def render_sid(res, path, base, rate=None, events=None):
    """Model the SID: 24-bit phase accumulators, the four waveforms, the 23-bit
    noise LFSR, ring mod and hard sync, ADSR envelopes, the multimode filter
    (Chamberlin state-variable), master volume and a DC high-pass."""
    rate = rate or base.WAV_RATE
    frames = res["frames"]
    tail = int(0.25 * rate)
    n = int(len(frames) * rate / FRAME_HZ) + tail
    out = [0.0] * n
    dt = 1.0 / rate
    st = {v: {"acc": 0, "env": 0.0, "stage": "off", "lfsr": 0x7FFFF8, "noise": 0.0, "wrap": False} for v in SID_VOICES}
    lo = bp = 0.0
    hp_x = hp_y = 0.0
    last = {v: _off() for v in SID_VOICES}
    last["filter"] = _sid_filter_off()
    for i in range(n):
        fi = i * FRAME_HZ // rate
        row = frames[fi] if fi < len(frames) else last
        newframe = fi < len(frames) and (i * FRAME_HZ) % rate < FRAME_HZ
        msb = {}
        for v in SID_VOICES:
            s, x = st[v], row[v]
            step = int(x.get("freq", 0) * SID_CLOCK / rate)
            old = s["acc"]
            s["acc"] = (old + step) & 0xFFFFFF
            s["wrap"] = s["acc"] < old
            if (old >> 19) & 1 == 0 and (s["acc"] >> 19) & 1 or step >= 1 << 20:
                for _ in range(max(1, step >> 20)):
                    b = ((s["lfsr"] >> 22) ^ (s["lfsr"] >> 17)) & 1
                    s["lfsr"] = ((s["lfsr"] << 1) | b) & 0x7FFFFF
                s["noise"] = ((s["lfsr"] >> 15) & 0xFF) / 127.5 - 1.0
            msb[v] = s["acc"] >> 23
        for v in SID_VOICES:
            if row[v].get("sync") and st[SID_MOD[v]]["wrap"]:
                st[v]["acc"] = 0
        unf = filt = 0.0
        for v in SID_VOICES:
            s, x = st[v], row[v]
            if newframe:
                if x["on"] and (x.get("key") or s["stage"] in ("off", "rel")):
                    s["stage"] = "att"
                elif not x["on"] and s["stage"] not in ("off", "rel"):
                    s["stage"] = "rel"
                if x["on"]:
                    s["adsr"] = (x["a"], x["d"], x["s"], x["r"])
            if s["stage"] == "off":
                continue
            a, d, su, rl = s["adsr"]
            if s["stage"] == "att":
                s["env"] += dt * 1000.0 / SID_ATTACK_MS[a]
                if s["env"] >= 1.0:
                    s["env"], s["stage"] = 1.0, "dec"
            elif s["stage"] == "dec":
                s["env"] = max(su / 15.0, s["env"] - dt * 1000.0 / SID_DECAY_MS[d] * max(0.15, s["env"]) * 2.5)
            elif s["stage"] == "rel":
                s["env"] -= dt * 1000.0 / SID_DECAY_MS[rl] * max(0.15, s["env"]) * 2.5
                if s["env"] <= 0.001:
                    s["env"], s["stage"] = 0.0, "off"
                    continue
            ph = s["acc"] / float(1 << 24)
            w = x.get("wave", s.get("wave", "tri"))
            s["wave"] = w
            if w == "tri":
                up = s["acc"] >> 23
                if x.get("ring"):
                    up ^= msb[SID_MOD[v]]
                tv = ((s["acc"] >> 11) & 0xFFF) / 4095.0
                y = (1.0 - tv if up else tv) * 2 - 1
            elif w == "saw":
                y = ph * 2 - 1
            elif w == "pulse":
                y = 1.0 if ph < x.get("pw", 2048) / 4096.0 else -1.0
            else:
                y = s["noise"]
            y *= s["env"]
            if x.get("filt"):
                filt += y
            else:
                unf += y
        fl = row["filter"]
        fhz = min(sid_cutoff_hz(fl["fc"]), rate / 6.0)
        f1 = 2 * math.sin(math.pi * fhz / rate)
        q = 1.0 / (0.707 + fl["res"] / 15.0 * 1.7)
        hi = filt - lo - q * bp
        bp += f1 * hi
        lo += f1 * bp
        fo = {"lp": lo, "bp": bp, "hp": hi}[fl["mode"]]
        mix = (unf + fo) * fl["vol"] / 15.0 / 3.0
        hp_y = mix - hp_x + 0.995 * hp_y
        hp_x = mix
        out[i] = max(-1.0, min(1.0, hp_y))
        if fi < len(frames):
            last = {v: dict(frames[fi][v], on=0) for v in SID_VOICES}
            last["filter"] = frames[fi]["filter"]
    if events is not None:
        _events(frames, [v for v in SID_VOICES if any(r[v]["on"] for r in frames)], base, events)
    return base.write_wav(path, out, rate)


# ------------------------------------------------------------------ Apple II
# Apple II speaker facts used (kb/chip-era.md has the sources):
#   CPU 6502 at 1020484 Hz (NTSC, 14.31818 MHz / 14 with the long cycle).
#   Speaker: one bit. Any access to $C030 flips the cone between in and out;
#   there is no tone generator, no volume, no timer and no interrupt, so the
#   CPU makes every edge itself in a counted delay loop and does nothing else
#   while a sound plays (one sound at a time).
#   Delay loop: LDA $C030 then a 16-bit count-down; each count costs 5 cycles
#   (DEX 2 + BNE taken 3), the toggle and loop set-up A2_OVER cycles, so a
#   high or low half lasts A2_OVER + 5 n cycles, n 1..65535.
#   Volume: only by pulse width. A narrow pulse moves the cone less (its
#   fundamental is ~sin(pi * duty)), so drivers fade a note by narrowing it.
#   Two voices ("duet" routines): one loop of A2_DUET cycles counts down two
#   8-bit counters and flips the speaker whenever either expires, so the
#   output is the XOR of two square waves; f = CPU / (2 n A2_DUET), n 1..255.
#   Noise: a software 16-bit LFSR stepped every A2_OVER + 5 n cycles; the
#   speaker flips when the bit shifted out is 1.
#   Speaker: a small paper cone driven through a transistor; modelled as a
#   one-pole low-pass near 7 kHz plus a DC high-pass.
A2_CPU = 1020484.0
A2_OVER = 13
A2_DUET = 32
A2_MIN_N = 1
A2_MAX_N = 65535
A2_MODES = ("tone", "noise", "duet")


def a2_half(n):
    return A2_OVER + 5 * n


def a2_n(cycles):
    """Loop count for a half lasting `cycles` CPU cycles."""
    return max(A2_MIN_N, min(A2_MAX_N, int(round((cycles - A2_OVER) / 5.0))))


def a2_tone_hz(nh, nl):
    return A2_CPU / (a2_half(nh) + a2_half(nl))


def a2_duet_n(f):
    return max(1, min(255, int(round(A2_CPU / (2.0 * A2_DUET * f)))))


def a2_duet_hz(n):
    return A2_CPU / (2.0 * A2_DUET * n)


def a2_tone(f, duty):
    """(nh, nl) for frequency f with the high half `duty` of the period."""
    per = A2_CPU / f
    nh = a2_n(per * duty)
    nl = a2_n(per - a2_half(nh))
    return nh, nl


def a2_from_sfx(res, base):
    """Driver segments (one per 60 Hz frame of CPU time) for one pcg.sfx
    result: tones as a counted square wave whose high half narrows as the sound
    fades (the only volume a 1-bit speaker has), saw as a thin 20 % pulse,
    noise as a software LFSR whose step delay follows the pitch."""
    p = res["params"]
    n = max(2, int(round(p["dur"] * FRAME_HZ)))
    frames, want = [], []
    base_duty = {"square": p["duty"], "saw": 0.2, "sine": 0.5, "noise": 0.5}[p["wave"]]
    base_duty = min(0.5, max(0.08, base_duty if base_duty <= 0.5 else 1 - base_duty))
    for k in range(n):
        t = k / float(n)
        if p["arp"]:
            f = p["f0"] * 2 ** (p["arp"][min(len(p["arp"]) - 1, int(t * len(p["arp"])))] / 12.0)
        else:
            f = p["f0"] * 2 ** (p["slide_oct"] * t)
        if p["vib"]:
            f *= 1 + p["vib"] * math.sin(2 * math.pi * 14 * k / FRAME_HZ)
        amp = (1 - t) ** (0.6 + 1.5 * p["punch"])
        f = max(40.0, min(8000.0, f))
        if p["wave"] == "noise":
            step = A2_CPU / (max(f, 30.0) * 4.0)
            row = {"spk": {"on": 1, "mode": "noise", "n": a2_n(step), "duty": round(amp, 3)}}
        else:
            nh, nl = a2_tone(f, max(0.03, base_duty * amp))
            row = {"spk": {"on": 1, "mode": "tone", "nh": nh, "nl": nl}}
            want.append(f)
        frames.append(row)
    return frames, want


def a2_jingle(seed, base):
    """Seeded fanfare as a two-voice duet routine: lead and bass counters in one
    loop, the speaker flipping when either runs out (XOR of two squares); a
    one-frame rest between notes (the loop exits to fetch the next pair) and
    the last note held. Lead stays below ~750 Hz, where 8-bit counters still
    tune within a quarter tone."""
    r = base.Rng(seed, "chip", "apple2", "jingle")
    tonic = 55 + r.range(0, 11)
    shape = list(r.pick(JINGLE_SHAPES)) + [r.pick((7, 12))]
    bpm = r.pick((120, 132, 144, 160))
    fpb = int(round(FRAME_HZ * 60.0 / bpm / 2))
    notes = [(d, 4 if i == len(shape) - 1 else r.pick((1, 1, 2))) for i, d in enumerate(shape)]
    frames, want = [], []
    for i, (d, ln) in enumerate(notes):
        lm = tonic + d
        bm = tonic - 12 + (0 if i == len(notes) - 1 or d % 12 in (0, 4) else 7 if d % 12 in (7, 11, 2) else 5)
        fl, fb = (440.0 * 2 ** ((m - 69) / 12.0) for m in (lm, bm))
        nf = ln * fpb
        for k in range(nf):
            if k == nf - 1 and i < len(notes) - 1:
                frames.append({"spk": {"on": 0}})
                continue
            frames.append({"spk": {"on": 1, "mode": "duet", "n1": a2_duet_n(fl), "n2": a2_duet_n(fb),
                                   "midi1": lm, "midi2": bm}})
            want += [fl, fb]
    params = {"preset": "jingle", "tonic": base.note_name(tonic), "bpm": bpm,
              "notes": [base.note_name(tonic + d) for d, _ in notes], "eighths": [ln for _, ln in notes]}
    return params, frames, want


def a2_check(frames):
    """Every segment is something a counted loop on a 1-bit speaker can do."""
    bad = []
    for k, row in enumerate(frames):
        if set(row) != {"spk"}:
            bad.append("frame %d: one speaker only, got %s" % (k, sorted(row)))
            continue
        x = row["spk"]
        if not x.get("on"):
            continue
        m = x.get("mode")
        if m == "tone":
            ok = all(isinstance(x.get(c), int) and A2_MIN_N <= x[c] <= A2_MAX_N for c in ("nh", "nl"))
        elif m == "noise":
            ok = isinstance(x.get("n"), int) and A2_MIN_N <= x["n"] <= A2_MAX_N and 0 <= x.get("duty", -1) <= 1
        elif m == "duet":
            ok = all(isinstance(x.get(c), int) and 1 <= x[c] <= 255 for c in ("n1", "n2"))
        else:
            ok = False
        if not ok:
            bad.append("frame %d spk: %s" % (k, x))
    return bad


def a2_stats(frames, want):
    duet = any(r["spk"].get("mode") == "duet" for r in frames)
    if duet:
        tuned = [abs(cents(a2_duet_hz(a2_duet_n(f)), f)) for f in want]
    else:
        tuned = [abs(cents(a2_tone_hz(*a2_tone(f, 0.5)), f)) for f in want]
    on = [r["spk"] for r in frames if r["spk"].get("on")]
    return {"frames": len(frames), "seconds": round(len(frames) / float(FRAME_HZ), 3),
            "channels": (["lead", "bass"] if duet else ["spk"]) if on else [],
            "max_cents_off": round(max(tuned), 2) if tuned else 0.0,
            "mean_cents_off": round(sum(tuned) / len(tuned), 2) if tuned else 0.0,
            "min_duty": round(min((a2_half(x["nh"]) / float(a2_half(x["nh"]) + a2_half(x["nl"]))
                                   for x in on if x["mode"] == "tone"), default=0.5), 3),
            "breaks": len(a2_check(frames))}


def apple2(seed, preset, mutate, base):
    """One seeded Apple II speaker sound: params, driver segments, check, stats."""
    if preset == "jingle":
        params, frames, want = a2_jingle(seed, base)
    else:
        res = base.sfx(seed, preset, mutate)
        params = res["params"]
        frames, want = a2_from_sfx(dict(res, seed=str(seed)), base)
    return {"seed": str(seed), "chip": "APPLE2", "params": params, "stats": a2_stats(frames, want),
            "breaks": a2_check(frames)[:5], "frames": frames}


def apple2_range(n, preset, mutate, base):
    return _range("APPLE2", apple2, n, preset, mutate, base)


def a2_edges(frames):
    """Speaker flip times in CPU cycles, made by running each segment's loop for
    one frame of CPU time (A2_CPU / 60 cycles); rests leave the cone still."""
    seg = A2_CPU / FRAME_HZ
    edges, t, lfsr = [], 0.0, 0xACE1
    for k, row in enumerate(frames):
        end = (k + 1) * seg
        x = row["spk"]
        if not x.get("on"):
            t = end
            continue
        if x["mode"] == "tone":
            hi, lo = a2_half(x["nh"]), a2_half(x["nl"])
            while t < end:
                edges.append(t)
                t += hi
                edges.append(t)
                t += lo
        elif x["mode"] == "noise":
            step = a2_half(x["n"])
            gate = x.get("duty", 1.0)
            while t < end:
                bit = lfsr & 1
                lfsr = (lfsr >> 1) ^ (0xB400 if bit else 0)
                # a fading noise skips flips: fewer edges, less cone travel
                if bit and ((lfsr >> 3) & 0xFF) < 256 * gate:
                    edges.append(t)
                t += step
        else:
            c1 = c2 = 0
            step = float(A2_DUET)
            while t < end:
                c1, c2 = c1 - 1, c2 - 1
                flip = 0
                if c1 <= 0:
                    c1, flip = x["n1"], flip ^ 1
                if c2 <= 0:
                    c2, flip = x["n2"], flip ^ 1
                if flip:
                    edges.append(t)
                t += step
        t = max(t, end)
    return edges


def render_apple2(res, path, base, rate=None, events=None):
    """The 1-bit stream integrated exactly per output sample (the share of each
    sample the cone spends out), through the cone's one-pole low-pass and a DC
    high-pass."""
    rate = rate or base.WAV_RATE
    frames = res["frames"]
    edges = a2_edges(frames)
    n = int(len(frames) * rate / FRAME_HZ) + int(0.1 * rate)
    cyc = A2_CPU / rate
    level = [0.0] * n
    state, prev = -1.0, 0.0
    for e in edges + [n * cyc]:
        a, b = prev / cyc, min(e, n * cyc) / cyc
        i = int(a)
        while i < n and i < b:
            lo, hi = max(a, i), min(b, i + 1)
            level[i] += state * (hi - lo)
            i += 1
        prev, state = e, -state
    out = [0.0] * n
    g = 1 - math.exp(-2 * math.pi * 7000.0 / rate)
    y = hp_x = hp_y = 0.0
    for i in range(n):
        y += g * (level[i] - y)
        hp_y = y - hp_x + 0.995 * hp_y
        hp_x = y
        out[i] = max(-1.0, min(1.0, 0.6 * hp_y))
    if events is not None:
        if frames and frames[0]["spk"].get("mode") == "duet" or any(r["spk"].get("mode") == "duet" for r in frames):
            for ch, key in (("lead", "midi1"), ("bass", "midi2")):
                k = 0
                while k < len(frames):
                    m = frames[k]["spk"].get(key)
                    if m is None:
                        k += 1
                        continue
                    j = k + 1
                    while j < len(frames) and frames[j]["spk"].get(key) == m:
                        j += 1
                    events.append({"t": k / float(FRAME_HZ), "d": (j - k) / float(FRAME_HZ), "row": ch,
                                   "label": base.note_name(m), "group": "drum", "midi": None})
                    k = j
        else:
            _events(frames, ["spk"], base, events)
    return base.write_wav(path, out, rate)


# ------------------------------------------------------------------ PC speaker
# IBM PC / XT / AT speaker facts used (kb/chip-era.md has the sources):
#   Intel 8253/8254 PIT clocked at 1193182 Hz (14.31818 MHz / 12). Channel 2
#   drives the speaker through port 61h (bit 0 gates the timer, bit 1 enables
#   the speaker). In mode 3 the output is a square wave f = PIT / d, d a
#   16-bit divisor (1..65535 here; 0 would mean 65536); odd d gives a high
#   half one tick longer. No volume, no envelope, one voice, no noise.
#   PWM sample playback (the "RealSound" trick): channel 0 interrupts at a
#   carrier rate PIT / C and each interrupt reprograms channel 2 as a
#   one-shot whose high time is a level 1..C-1 ticks; the cone averages the
#   pulse, so the speaker plays log2(C)-bit samples (C 32..128 keeps the
#   carrier at 9.3-37 kHz and at least 5 bits). The CPU does nothing else.
#   Speaker: a small cone with a resonant, roughly 10 kHz low-pass.
PC_PIT = 1193182.0
PC_MIN_D = 1
PC_MAX_D = 65535
PC_PWM_C = 64
PC_PWM_MIN, PC_PWM_MAX = 32, 128
PC_MODES = ("tone", "pwm")


def pc_div(f):
    return max(PC_MIN_D, min(PC_MAX_D, int(round(PC_PIT / f))))


def pc_hz(d):
    return PC_PIT / d


def pc_from_sfx(res, base):
    """Driver segments (one per 60 Hz frame) for one pcg.sfx result. Square,
    saw and sine become the timer's 50 % square (it has no other shape and no
    volume), cut off once the envelope falls below a quarter (the hard ending
    of timer sounds); noise becomes PWM sample playback of a seeded LFSR whose
    amplitude follows the envelope, the only way the speaker fades."""
    p = res["params"]
    n = max(2, int(round(p["dur"] * FRAME_HZ)))
    frames, want = [], []
    for k in range(n):
        t = k / float(n)
        if p["arp"]:
            f = p["f0"] * 2 ** (p["arp"][min(len(p["arp"]) - 1, int(t * len(p["arp"])))] / 12.0)
        else:
            f = p["f0"] * 2 ** (p["slide_oct"] * t)
        if p["vib"]:
            f *= 1 + p["vib"] * math.sin(2 * math.pi * 14 * k / FRAME_HZ)
        amp = (1 - t) ** (0.6 + 1.5 * p["punch"])
        f = max(40.0, min(8000.0, f))
        if p["wave"] == "noise":
            hold = max(1, int(round(PC_PIT / PC_PWM_C / (2.0 * f))))
            frames.append({"spk": {"on": 1, "mode": "pwm", "div": PC_PWM_C, "src": "noise",
                                   "hold": hold, "amp": round(amp, 3)}})
        elif amp < 0.25 and k > 0:
            frames.append({"spk": {"on": 0}})
        else:
            frames.append({"spk": {"on": 1, "mode": "tone", "div": pc_div(f)}})
            want.append(f)
    return frames, want


def pc_jingle(seed, base):
    """Seeded fanfare on the one timer voice: the lead with a 60 Hz arpeggio
    through the chord on held notes (the usual way to fake harmony on one
    square), a one-frame gap between notes, and a PWM noise tick on each beat."""
    r = base.Rng(seed, "chip", "pcspk", "jingle")
    tonic = 60 + r.range(0, 11)
    shape = list(r.pick(JINGLE_SHAPES)) + [r.pick((7, 12))]
    bpm = r.pick((120, 140, 150, 160))
    fpb = int(round(FRAME_HZ * 60.0 / bpm / 2))
    notes = [(d, 4 if i == len(shape) - 1 else r.pick((1, 1, 2))) for i, d in enumerate(shape)]
    frames, want = [], []
    beat = 0
    for i, (d, ln) in enumerate(notes):
        m = tonic + d
        chord = (0, 4, 7) if d % 12 in (0, 4, 7) else (0, 3, 7)
        nf = ln * fpb
        for k in range(nf):
            if k == nf - 1 and i < len(notes) - 1:
                frames.append({"spk": {"on": 0}})
            elif k == 0 and beat % 2 == 0 and i:
                frames.append({"spk": {"on": 1, "mode": "pwm", "div": PC_PWM_C, "src": "noise",
                                       "hold": 1, "amp": 0.6}})
            else:
                mm = m + (chord[k % 3] if ln > 1 else 0)
                f = 440.0 * 2 ** ((mm - 69) / 12.0)
                frames.append({"spk": {"on": 1, "mode": "tone", "div": pc_div(f), "midi": m}})
                want.append(f)
        beat += ln
    params = {"preset": "jingle", "tonic": base.note_name(tonic), "bpm": bpm,
              "notes": [base.note_name(tonic + d) for d, _ in notes], "eighths": [ln for _, ln in notes]}
    return params, frames, want


def pc_check(frames):
    """Every segment is something PIT channel 2 and port 61h can do."""
    bad = []
    for k, row in enumerate(frames):
        if set(row) != {"spk"}:
            bad.append("frame %d: one speaker only, got %s" % (k, sorted(row)))
            continue
        x = row["spk"]
        if not x.get("on"):
            continue
        m = x.get("mode")
        if m == "tone":
            ok = isinstance(x.get("div"), int) and PC_MIN_D <= x["div"] <= PC_MAX_D
        elif m == "pwm":
            ok = (isinstance(x.get("div"), int) and PC_PWM_MIN <= x["div"] <= PC_PWM_MAX
                  and x.get("src") == "noise" and isinstance(x.get("hold"), int) and x["hold"] >= 1
                  and 0 <= x.get("amp", -1) <= 1)
        else:
            ok = False
        if not ok:
            bad.append("frame %d spk: %s" % (k, x))
    return bad


def pc_stats(frames, want):
    tuned = [abs(cents(pc_hz(pc_div(f)), f)) for f in want]
    on = [r["spk"] for r in frames if r["spk"].get("on")]
    pwm = [x for x in on if x["mode"] == "pwm"]
    return {"frames": len(frames), "seconds": round(len(frames) / float(FRAME_HZ), 3),
            "channels": ["spk"] if on else [],
            "max_cents_off": round(max(tuned), 2) if tuned else 0.0,
            "mean_cents_off": round(sum(tuned) / len(tuned), 2) if tuned else 0.0,
            "pwm_frames": len(pwm),
            "pwm_bits": round(math.log2(PC_PWM_C), 2) if pwm else 0,
            "breaks": len(pc_check(frames))}


def pcspk(seed, preset, mutate, base):
    """One seeded PC speaker sound: params, driver segments, check, stats."""
    if preset == "jingle":
        params, frames, want = pc_jingle(seed, base)
    else:
        res = base.sfx(seed, preset, mutate)
        params = res["params"]
        frames, want = pc_from_sfx(dict(res, seed=str(seed)), base)
    return {"seed": str(seed), "chip": "PCSPK", "params": params, "stats": pc_stats(frames, want),
            "breaks": pc_check(frames)[:5], "frames": frames}


def pcspk_range(n, preset, mutate, base):
    return _range("PCSPK", pcspk, n, preset, mutate, base)


def pc_edges(frames, seed_word=0xACE1):
    """(tick, level) changes of the speaker line in PIT ticks: mode 3 squares
    from the divisor, PWM carrier periods with a high time from the sample."""
    seg = PC_PIT / FRAME_HZ
    edges, t, lfsr = [], 0.0, seed_word
    for k, row in enumerate(frames):
        end = (k + 1) * seg
        x = row["spk"]
        if not x.get("on"):
            edges.append((t, -1.0))
            t = end
            continue
        if x["mode"] == "tone":
            d = x["div"]
            hi, lo = (d + 1) // 2, d // 2
            while t < end:
                edges.append((t, 1.0))
                edges.append((t + hi, -1.0))
                t += hi + lo
        else:
            c, hold, amp = x["div"], x["hold"], x["amp"]
            j, s = 0, 1.0
            while t < end:
                if j % hold == 0:
                    bit = lfsr & 1
                    lfsr = (lfsr >> 1) ^ (0xB400 if bit else 0)
                    s = 1.0 if bit else -1.0
                level = int(round((c - 1) / 2.0 * (1 + amp * s)))
                level = max(1, min(c - 1, level))
                edges.append((t, 1.0))
                edges.append((t + level, -1.0))
                t += c
                j += 1
        t = max(t, end)
    return edges


def render_pcspk(res, path, base, rate=None, events=None):
    """The speaker line integrated exactly per output sample, then the cone's
    one-pole ~10 kHz low-pass and a DC high-pass."""
    rate = rate or base.WAV_RATE
    frames = res["frames"]
    edges = pc_edges(frames)
    n = int(len(frames) * rate / FRAME_HZ) + int(0.1 * rate)
    tick = PC_PIT / rate
    level = [0.0] * n
    state, prev = -1.0, 0.0
    for e, new in edges + [(n * tick, -1.0)]:
        a, b = prev / tick, min(e, n * tick) / tick
        i = int(a)
        while i < n and i < b:
            lo, hi = max(a, i), min(b, i + 1)
            level[i] += state * (hi - lo)
            i += 1
        prev, state = max(prev, min(e, n * tick)), new
    out = [0.0] * n
    g = 1 - math.exp(-2 * math.pi * 10000.0 / rate)
    y = hp_x = hp_y = 0.0
    for i in range(n):
        y += g * (level[i] - y)
        hp_y = y - hp_x + 0.995 * hp_y
        hp_x = y
        out[i] = max(-1.0, min(1.0, 0.6 * hp_y))
    if events is not None:
        if any(r["spk"].get("midi") is not None for r in frames):
            k = 0
            while k < len(frames):
                m = frames[k]["spk"].get("midi")
                if m is None:
                    if frames[k]["spk"].get("mode") == "pwm":
                        events.append({"t": k / float(FRAME_HZ), "d": 1.0 / FRAME_HZ, "row": "pwm",
                                       "label": "tick", "group": "drum", "midi": None})
                    k += 1
                    continue
                j = k + 1
                while j < len(frames) and frames[j]["spk"].get("midi") == m:
                    j += 1
                events.append({"t": k / float(FRAME_HZ), "d": (j - k) / float(FRAME_HZ), "row": "spk",
                               "label": base.note_name(m), "group": "drum", "midi": None})
                k = j
        else:
            _events(frames, ["spk"], base, events)
    return base.write_wav(path, out, rate)


# ---------------------------------------------------------------- AdLib OPL2
# AdLib Music Synthesizer Card (Yamaha YM3812 "OPL2" + YM3014B DAC) facts used
# (kb/chip-era.md has the sources: the Yamaha YM3812 application manual, the
# AdLib "Programming Guide" (1987), Jeffrey S. Lee's "Programming the AdLib/
# Sound Blaster FM Music Chips"):
#   clock 3579545 Hz, sample rate clock / 72 = 49716 Hz. 9 channels, 2
#            operators each (modulator, carrier). Pitch per channel: 10-bit
#            F-number and 3-bit block, f = fnum * 49716 * 2^block / 2^20.
#   Connection bit (CNT): 0 = FM (modulator into carrier), 1 = additive.
#            Feedback 0..7 on the modulator only.
#   Per operator: MULT 0..15 (factor 0.5,1..10,10,12,12,15,15), TL 0..63
#            (0.75 dB steps), AR, DR, SL, RR 0..15 (SL 3 dB steps, 15 = 93 dB),
#            EG-TYP (1 = hold at sustain while keyed), waveform select 0..3
#            (sine, half-sine, abs-sine, quarter "pulse" sine) once WSE
#            (register 01h bit 5) is set; 4..7 are OPL3 only.
#   No noise channel: noise comes from feedback 7 self-modulation or from
#            rhythm mode (register BDh bit 5), which turns channels 7-9 into
#            bass drum, snare, tom, cymbal and hi-hat (noise from a 23-bit
#            LFSR); those three channels then cannot play melody.
#   YM3014B: floating-point DAC, 10-bit mantissa and 3-bit exponent.
#   Simplifications (stated in kb): envelope times from the YM3812 table
#            (attack 2826 ms, decay 39280 ms at rate 1, halving a step; rate
#            15 attack instant), no KSL/KSR, no tremolo/vibrato LFO, rhythm
#            voices drawn as a pitched-sine kick, LFSR snare and high-passed
#            LFSR hat instead of the exact operator tricks.
OPL_RATE = 3579545.0 / 72
OPL_CHANNELS = tuple("c%d" % i for i in range(1, 10))
OPL_MULT = (0.5, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 10, 12, 12, 15, 15)
OPL_WAVE_TO = {"square": "square", "saw": "saw", "sine": "organ", "noise": "noise"}


def _oop(mult=1, tl=63, ar=15, dr=0, sl=0, rr=8, ws=0, eg=1):
    return {"mult": mult, "tl": tl, "ar": ar, "dr": dr, "sl": sl, "rr": rr, "ws": ws, "eg": eg}


OPL_PATCHES = {
    "square": {"fb": 0, "cnt": 0, "ops": [_oop(2, 18, 15, 2, 4, 8), _oop(1, 0, 15, 1, 2, 8)]},
    "saw": {"fb": 6, "cnt": 0, "ops": [_oop(1, 14, 15, 2, 3, 8), _oop(1, 0, 15, 1, 2, 8)]},
    "organ": {"fb": 0, "cnt": 1, "ops": [_oop(1, 4, 15, 1, 2, 8), _oop(2, 10, 15, 1, 2, 8, 1)]},
    "noise": {"fb": 7, "cnt": 0, "ops": [_oop(15, 0, 15, 0, 0, 8), _oop(1, 0, 15, 2, 4, 8)]},
    "brass": {"fb": 5, "cnt": 0, "ops": [_oop(1, 22, 11, 3, 3, 7), _oop(1, 0, 12, 2, 2, 7)]},
    "epiano": {"fb": 3, "cnt": 0, "ops": [_oop(14, 34, 15, 6, 8, 7, 0, 0), _oop(1, 0, 15, 4, 5, 7, 1, 0)]},
    "bell": {"fb": 0, "cnt": 0, "ops": [_oop(7, 26, 15, 5, 7, 6, 0, 0), _oop(1, 0, 15, 4, 6, 6, 0, 0)]},
    "bass": {"fb": 4, "cnt": 0, "ops": [_oop(1, 24, 15, 5, 5, 9, 0, 0), _oop(1, 0, 15, 4, 4, 9, 0, 0)]},
}


def opl_fnum(f):
    """(block, fnum) with the lowest block that keeps fnum within 10 bits."""
    for block in range(8):
        fn = int(round(f * 2 ** 20 / (OPL_RATE * 2 ** block)))
        if fn <= 1023:
            return block, max(0, fn)
    return 7, 1023


def opl_hz(block, fnum):
    return fnum * OPL_RATE * 2 ** block / 2 ** 20


def _opl_patch(name):
    pt = OPL_PATCHES[name]
    return {"name": name, "fb": pt["fb"], "cnt": pt["cnt"], "ops": [dict(o) for o in pt["ops"]]}


def opl_from_sfx(res, base):
    """Driver frames for one pcg.sfx result on channel 1: square as an FM
    patch with the modulator at 2x (odd harmonics), saw by feedback 6, sine
    as an additive organ, noise as feedback-7 self-modulation."""
    p = res["params"]
    patches = [_opl_patch(OPL_WAVE_TO[p["wave"]])]
    n = max(2, int(round(p["dur"] * FRAME_HZ)))
    peak = 1.0 + p["punch"]
    frames, want = [], []
    for k in range(n):
        t = k / float(n)
        if p["arp"]:
            f = p["f0"] * 2 ** (p["arp"][min(len(p["arp"]) - 1, int(t * len(p["arp"])))] / 12.0)
        else:
            f = p["f0"] * 2 ** (p["slide_oct"] * t)
        if p["vib"]:
            f *= 1 + p["vib"] * math.sin(2 * math.pi * 14 * k / FRAME_HZ)
        f = max(30.0, min(6000.0, f))
        env = (1 + p["punch"] * math.exp(-t * 20)) * (1 - t) ** 1.5 / peak
        vol = min(63, gen_att(env, 0.75))
        row = {c: _off() for c in OPL_CHANNELS}
        row["rhy"] = {"on": 0}
        block, fnum = opl_fnum(f)
        row["c1"] = {"on": int(vol < 63), "key": int(k == 0), "block": block, "fnum": fnum, "patch": 0, "vol": vol}
        if p["wave"] != "noise":
            want.append(f)
        frames.append(row)
    return patches, frames, want


def opl_jingle(seed, base):
    """Seeded fanfare in rhythm mode: FM lead (brass, e-piano or bell) on
    channel 1, the third below on channel 2, bass on channel 3; channels 7-9
    are the rhythm section (kick on beats, snare on the off-beat, hat on each
    eighth); ends on the tonic."""
    r = base.Rng(seed, "chip", "opl2", "jingle")
    tonic = 60 + r.range(0, 11)
    shape = list(r.pick(JINGLE_SHAPES)) + [r.pick((7, 12))]
    bpm = r.pick((120, 132, 144, 160))
    lead = r.pick(("brass", "epiano", "bell"))
    patches = [_opl_patch(lead), _opl_patch("organ"), _opl_patch("bass")]
    fpb = int(round(FRAME_HZ * 60.0 / bpm / 2))
    notes = [(d, 4 if i == len(shape) - 1 else r.pick((1, 1, 2))) for i, d in enumerate(shape)]

    def third_below(d):
        semis = d % 12
        idx = min(range(7), key=lambda i: abs(MAJOR[i] - semis))
        return (d - semis) + MAJOR[(idx - 2) % 7] - (12 if idx < 2 else 0)

    frames, want = [], []
    eighth = 0
    for i, (d, ln) in enumerate(notes):
        lm, hm = tonic + d, tonic + third_below(d)
        bm = tonic - 24 + (0 if i == len(notes) - 1 or d % 12 in (0, 4) else 7 if d % 12 in (7, 11, 2) else 5)
        nf = ln * fpb
        for k in range(nf):
            row = {c: _off() for c in OPL_CHANNELS}
            held = k < nf - 1
            for ch, m, pi, vol in (("c1", lm, 0, 0), ("c2", hm, 1, 10), ("c3", bm, 2, 4)):
                f = 440.0 * 2 ** ((m - 69) / 12.0)
                block, fnum = opl_fnum(f)
                row[ch] = {"on": int(held), "key": int(k == 0), "block": block, "fnum": fnum, "patch": pi,
                           "vol": vol, "midi": m}
                want.append(f)
            e = eighth + k // fpb
            hit = k % fpb == 0
            row["rhy"] = {"on": 1, "bd": int(hit and e % 4 == 0), "sd": int(hit and e % 4 == 2), "hh": int(hit)}
            frames.append(row)
        eighth += ln
    params = {"preset": "jingle", "tonic": base.note_name(tonic), "bpm": bpm, "lead_patch": lead,
              "notes": [base.note_name(tonic + d) for d, _ in notes], "eighths": [ln for _, ln in notes]}
    return params, patches, frames, want


def opl_check(frames, patches):
    """Every register value inside the YM3812's limits; rhythm mode leaves
    channels 7-9 to the drums."""
    bad = []
    lim = {"mult": 15, "tl": 63, "ar": 15, "dr": 15, "sl": 15, "rr": 15, "ws": 3, "eg": 1}
    for i, pt in enumerate(patches):
        if pt.get("fb") not in range(8) or pt.get("cnt") not in (0, 1) or len(pt.get("ops", ())) != 2:
            bad.append("patch %d: fb/cnt/ops %s" % (i, {k: pt.get(k) for k in ("fb", "cnt")}))
            continue
        for j, o in enumerate(pt["ops"]):
            for key, hi in lim.items():
                if not (isinstance(o.get(key), int) and 0 <= o[key] <= hi):
                    bad.append("patch %d op %d: %s=%s" % (i, j + 1, key, o.get(key)))
    for k, row in enumerate(frames):
        if set(row) != set(OPL_CHANNELS) | {"rhy"}:
            bad.append("frame %d: channels %s" % (k, sorted(row)))
            continue
        for ch in OPL_CHANNELS:
            v = row[ch]
            if v["on"] and not (0 <= v["block"] <= 7 and 0 <= v["fnum"] <= 1023 and 0 <= v["patch"] < len(patches)
                                and 0 <= v["vol"] <= 63):
                bad.append("frame %d %s: %s" % (k, ch, v))
        if row["rhy"].get("on") and any(row[c]["on"] for c in ("c7", "c8", "c9")):
            bad.append("frame %d: rhythm mode owns channels 7-9" % k)
    return bad


def opl_stats(frames, patches, want):
    tuned = [abs(cents(opl_hz(*opl_fnum(f)), f)) for f in want]
    used = [c for c in OPL_CHANNELS if any(r[c]["on"] for r in frames)]
    if any(r["rhy"].get("on") for r in frames):
        used.append("rhy")
    return {"frames": len(frames), "seconds": round(len(frames) / float(FRAME_HZ), 3), "channels": used,
            "max_cents_off": round(max(tuned), 2) if tuned else 0.0,
            "mean_cents_off": round(sum(tuned) / len(tuned), 2) if tuned else 0.0,
            "waveforms": sorted({o["ws"] for pt in patches for o in pt["ops"]}),
            "breaks": len(opl_check(frames, patches))}


def opl2(seed, preset, mutate, base):
    """One seeded AdLib sound: params, 2-op patches, driver frames, check, stats."""
    if preset == "jingle":
        params, patches, frames, want = opl_jingle(seed, base)
    else:
        res = base.sfx(seed, preset, mutate)
        params = res["params"]
        patches, frames, want = opl_from_sfx(dict(res, seed=str(seed)), base)
    return {"seed": str(seed), "chip": "OPL2", "params": params, "patches": patches,
            "stats": opl_stats(frames, patches, want), "breaks": opl_check(frames, patches)[:5], "frames": frames}


def opl2_range(n, preset, mutate, base):
    return _range("OPL2", opl2, n, preset, mutate, base)


def _opl_db_s(rate, attack=False):
    """dB per second for an envelope rate 0..15 (0 holds)."""
    if rate <= 0:
        return 0.0
    ms = (2826.0 if attack else 39280.0) * 2 ** (1 - rate)
    return 96.0 / (ms / 1000.0)


def opl_wave(ws, ph):
    s = math.sin(2 * math.pi * ph)
    if ws == 1:
        return s if s > 0 else 0.0
    if ws == 2:
        return abs(s)
    if ws == 3:
        return abs(s) if (ph % 0.5) < 0.25 else 0.0
    return s


def opl_dac(x):
    """YM3014B: 10-bit mantissa, 3-bit exponent over a 16-bit range."""
    v = int(round(max(-1.0, min(1.0, x)) * 32767))
    e = max(0, min(7, abs(v).bit_length() - 10))
    return ((abs(v) >> e) << e) * (1 if v >= 0 else -1) / 32767.0


def render_opl2(res, path, base, rate=None, events=None):
    """Model the YM3812 (9 x 2-op FM, CNT, modulator feedback, 4 waveforms,
    ADSR in dB, rhythm mode) and the YM3014B floating-point DAC, then a DC
    high-pass (the AdLib card's output stage)."""
    rate = rate or base.WAV_RATE
    frames, patches = res["frames"], res["patches"]
    tail = int(0.2 * rate)
    n = int(len(frames) * rate / FRAME_HZ) + tail
    out = [0.0] * n
    dt = 1.0 / rate
    st = {ch: {"ph": [0.0, 0.0], "att": [96.0, 96.0], "stage": ["off", "off"], "fb": [0.0, 0.0],
               "pi": 0, "f": 0.0, "vol": 0} for ch in OPL_CHANNELS}
    drum = {"bd": 1.0, "sd": 1.0, "hh": 1.0}
    bd_ph, lfsr, hh_prev, hp_x, hp_y = 0.0, 1, 0.0, 0.0, 0.0
    last = {c: _off() for c in OPL_CHANNELS}
    last["rhy"] = {"on": 0}
    for i in range(n):
        fi = i * FRAME_HZ // rate
        row = frames[fi] if fi < len(frames) else last
        newframe = fi < len(frames) and (i * FRAME_HZ) % rate < FRAME_HZ
        mix = 0.0
        for ch in OPL_CHANNELS:
            s, v = st[ch], row[ch]
            if newframe:
                if v["on"] and (v.get("key") or all(x in ("off", "rel") for x in s["stage"])):
                    s["stage"] = ["att", "att"]
                elif not v["on"]:
                    s["stage"] = ["rel" if x != "off" else "off" for x in s["stage"]]
                if v["on"]:
                    s["f"], s["vol"], s["pi"] = opl_hz(v["block"], v["fnum"]), v["vol"], v["patch"]
            if s["stage"] == ["off", "off"]:
                continue
            pt = patches[s["pi"]]
            ops = pt["ops"]
            g = [0.0, 0.0]
            for j in range(2):
                op = ops[j]
                a, stg = s["att"][j], s["stage"][j]
                if stg == "att":
                    a = 0.0 if op["ar"] >= 15 else a - _opl_db_s(op["ar"], True) * dt
                    if a <= 0:
                        a, stg = 0.0, "dec"
                elif stg == "dec":
                    a += _opl_db_s(op["dr"]) * dt
                    if a >= op["sl"] * 3.0 * (31 / 15.0 if op["sl"] == 15 else 1):
                        stg = "sus" if op["eg"] else "rel"
                elif stg == "rel":
                    a += _opl_db_s(op["rr"]) * dt
                if a >= 96.0 and stg == "rel":
                    a, stg = 96.0, "off"
                s["att"][j], s["stage"][j] = a, stg
                s["ph"][j] = (s["ph"][j] + s["f"] * OPL_MULT[op["mult"]] * dt) % 1.0
                tot = a + op["tl"] * 0.75 + (s["vol"] * 0.75 if (j == 1 or pt["cnt"]) else 0)
                g[j] = 0.0 if tot >= 96 else 10 ** (-tot / 20.0)
            fbm = (s["fb"][0] + s["fb"][1]) * 0.5 * (math.pi * 2 ** (pt["fb"] - 5) if pt["fb"] else 0.0)
            m = g[0] * opl_wave(ops[0]["ws"], (s["ph"][0] + fbm / (2 * math.pi)) % 1.0)
            s["fb"] = [m, s["fb"][0]]
            if pt["cnt"]:
                c = m + g[1] * opl_wave(ops[1]["ws"], s["ph"][1])
            else:
                c = g[1] * opl_wave(ops[1]["ws"], (s["ph"][1] + 2 * m) % 1.0)
            mix += c
        rh = row["rhy"]
        if rh.get("on") and newframe:
            for d in ("bd", "sd", "hh"):
                if rh.get(d):
                    drum[d] = 0.0
        for d in drum:
            drum[d] += dt
        bit = lfsr & 1
        lfsr = (lfsr >> 1) ^ (0x400181 if bit else 0)
        nz = 1.0 if bit else -1.0
        if drum["bd"] < 0.3:
            bd_ph = (bd_ph + (50 + 90 * math.exp(-drum["bd"] * 30)) * dt) % 1.0
            mix += 0.9 * math.exp(-drum["bd"] * 12) * math.sin(2 * math.pi * bd_ph)
        if drum["sd"] < 0.25:
            mix += 0.35 * math.exp(-drum["sd"] * 25) * nz
        if drum["hh"] < 0.08:
            mix += 0.25 * math.exp(-drum["hh"] * 70) * (nz - hh_prev) * 0.5
        hh_prev = nz
        y = opl_dac(mix / 3.0)
        hp_y = y - hp_x + 0.995 * hp_y
        hp_x = y
        out[i] = hp_y
        if fi < len(frames):
            last = {c: dict(frames[fi][c], on=0) for c in OPL_CHANNELS}
            last["rhy"] = {"on": 0}
    if events is not None:
        _events(frames, [c for c in OPL_CHANNELS if any(r[c]["on"] for r in frames)], base, events)
        for k, r in enumerate(frames):
            for d in ("bd", "sd", "hh"):
                if r["rhy"].get(d):
                    events.append({"t": k / float(FRAME_HZ), "d": 2.0 / FRAME_HZ, "row": d,
                                   "label": d, "group": "drum", "midi": None})
    return base.write_wav(path, out, rate)


# ------------------------------------------------------------- Sound Blaster
# Creative Sound Blaster 1.x/2.0 facts used (kb/chip-era.md has the sources:
# Creative Labs "Sound Blaster Series Hardware Programming Guide", the
# "Developer Kit for Sound Blaster Series" (1993), and the YM3812 sources):
#   FM: the same YM3812 (OPL2) as the AdLib card, at 388h (and base+8).
#   DSP: one mono 8-bit unsigned PCM DAC (128 = silence), fed by 8-bit DMA
#            (command 14h, single-cycle). Rate from the time constant
#            TC = 256 - 1000000 / rate (one byte); DSP 1.xx/2.00 play up to
#            about 23 kHz (TC <= 212 here), 4 kHz minimum used (TC >= 6).
#            One DMA transfer is at most 64 KB (one DMA page) and there is one
#            PCM stream: a new sample cuts the one playing (no hardware mix).
#   Output: the card's fixed output low-pass (simplified here to a one-pole
#            at 0.45 x the sample rate), summed with the FM.
#   Driver split used here: tonal sounds on the OPL2 (as `--chip OPL2`),
#   noise sounds as seeded digitized PCM; the jingle plays FM lead, third and
#   bass with PCM kick and snare samples instead of OPL rhythm mode.
SB_MAX_TC = 212
SB_MIN_TC = 6
SB_RATES = (8000, 11025, 15000, 22050)


def sb_tc(rate):
    return 256 - int(round(1000000.0 / rate))


def sb_rate(tc):
    return 1000000.0 / (256 - tc)


def _sb_noise_sample(r, dur, f0, slide, punch, tc):
    """Seeded digitized noise burst: sample-and-hold LFSR at a falling pitch,
    envelope, quantised to 8-bit unsigned."""
    rate = sb_rate(tc)
    n = max(8, int(dur * rate))
    lfsr = 1 + r.below(0x7FFF)
    held, acc, out = 0.0, 0.0, []
    for i in range(n):
        t = i / float(n)
        f = max(40.0, f0 * 2 ** (slide * t)) * 8
        acc += f / rate
        while acc >= 1.0:
            acc -= 1.0
            bit = (lfsr ^ (lfsr >> 1)) & 1
            lfsr = (lfsr >> 1) | (bit << 14)
            held = 1.0 if lfsr & 1 else -1.0
        env = (1 + punch * math.exp(-t * 20)) * (1 - t) ** 1.5 / (1.0 + punch)
        out.append(max(0, min(255, 128 + int(round(127 * env * held)))))
    return out


def _sb_drum(kind, tc):
    rate = sb_rate(tc)
    n = int((0.18 if kind == "kick" else 0.14) * rate)
    out, ph, lfsr = [], 0.0, 0x4A5
    for i in range(n):
        t = i / rate
        if kind == "kick":
            ph += (55 + 110 * math.exp(-t * 35)) / rate
            v = math.exp(-t * 14) * math.sin(2 * math.pi * ph)
        else:
            bit = (lfsr ^ (lfsr >> 2)) & 1
            lfsr = (lfsr >> 1) | (bit << 14)
            ph += 190.0 / rate
            v = math.exp(-t * 22) * (0.7 * (1.0 if lfsr & 1 else -1.0) + 0.3 * math.sin(2 * math.pi * ph))
        out.append(max(0, min(255, 128 + int(round(120 * v)))))
    return out


def _sb_row(row, pcm):
    r = dict(row)
    r["pcm"] = pcm
    return r


def sb(seed, preset, mutate, base):
    """One seeded Sound Blaster sound: OPL2 frames plus a PCM track."""
    r = base.Rng(seed, "chip", "sb", preset)
    if preset == "jingle":
        params, patches, frames, want = opl_jingle(seed, base)
        tc = sb_tc(r.pick(SB_RATES[1:]))
        samples = [_sb_drum("kick", tc), _sb_drum("snare", tc)]
        rows = []
        for k, row in enumerate(frames):
            rh = row["rhy"]
            pcm = {"on": 0}
            if rh.get("bd") or rh.get("sd"):
                pcm = {"on": 1, "key": 1, "sample": 0 if rh.get("bd") else 1, "tc": tc}
            rows.append(_sb_row(dict(row, rhy={"on": 0}), pcm))
        frames = rows
        params = dict(params, pcm_rate=round(sb_rate(tc)), drums="pcm kick + snare")
    else:
        res = base.sfx(seed, preset, mutate)
        params = res["params"]
        if params["wave"] == "noise":
            patches = [_opl_patch("organ")]
            tc = sb_tc(r.pick(SB_RATES))
            smp = _sb_noise_sample(r, params["dur"], params["f0"], params["slide_oct"], params["punch"], tc)
            samples = [smp]
            n = max(2, int(round(params["dur"] * FRAME_HZ)))
            frames, want = [], []
            for k in range(n):
                row = {c: _off() for c in OPL_CHANNELS}
                row["rhy"] = {"on": 0}
                pcm = {"on": 1, "key": int(k == 0), "sample": 0, "tc": tc}
                if k == 0:
                    pcm["crc"] = sum((i + 1) * v for i, v in enumerate(smp)) % 65521
                frames.append(_sb_row(row, pcm))
        else:
            patches, frames, want = opl_from_sfx(dict(res, seed=str(seed)), base)
            samples = []
            frames = [_sb_row(f, {"on": 0}) for f in frames]
    return {"seed": str(seed), "chip": "SB", "params": params, "patches": patches, "samples": samples,
            "stats": sb_stats(frames, patches, samples, want), "breaks": sb_check(frames, patches, samples)[:5],
            "frames": frames}


def sb_check(frames, patches, samples):
    """OPL2 limits on the FM part; one 8-bit PCM stream with a legal time
    constant and DMA length on the DSP."""
    bad = opl_check([{k: v for k, v in f.items() if k != "pcm"} for f in frames], patches)
    for i, smp in enumerate(samples):
        if not 1 <= len(smp) <= 65536:
            bad.append("sample %d: %d bytes (one DMA page is 64 KB)" % (i, len(smp)))
        if any(not isinstance(v, int) or not 0 <= v <= 255 for v in smp):
            bad.append("sample %d: not 8-bit unsigned" % i)
    for k, f in enumerate(frames):
        p = f.get("pcm")
        if not isinstance(p, dict):
            bad.append("frame %d: no pcm" % k)
        elif p.get("on") and not (SB_MIN_TC <= p.get("tc", -1) <= SB_MAX_TC and 0 <= p.get("sample", -1) < len(samples)):
            bad.append("frame %d pcm: %s" % (k, p))
        if f.get("rhy", {}).get("on"):
            bad.append("frame %d: SB driver plays drums as PCM, not rhythm mode" % k)
    return bad


def sb_stats(frames, patches, samples, want):
    st = opl_stats([{k: v for k, v in f.items() if k != "pcm"} for f in frames], patches, want)
    tcs = sorted({f["pcm"]["tc"] for f in frames if f["pcm"].get("on")})
    if tcs:
        st["channels"] = st["channels"] + ["pcm"]
    st.update(pcm_rates=[round(sb_rate(t)) for t in tcs], pcm_bytes=sum(len(s) for s in samples),
              breaks=len(sb_check(frames, patches, samples)))
    return st


def sb_range(n, preset, mutate, base):
    return _range("SB", sb, n, preset, mutate, base)


class _Capture(object):
    """Stand-in for pcg that keeps render_opl2's raw buffer instead of
    writing it, so the FM part renders exactly as `--chip OPL2` does."""
    def __init__(self, base):
        self._b, self.buf = base, None

    def __getattr__(self, k):
        return getattr(self._b, k)

    def write_wav(self, path, buf, rate=None):
        self.buf = buf
        return {}


def render_sb(res, path, base, rate=None, events=None):
    """OPL2 FM through render_opl2, plus the DSP: each PCM trigger plays its
    8-bit sample at 1e6 / (256 - TC) Hz (zero-order hold, cutting the one
    before), then the output low-pass, summed."""
    rate = rate or base.WAV_RATE
    frames = res["frames"]
    cap = _Capture(base)
    fm_res = dict(res, frames=[dict({k: v for k, v in f.items() if k != "pcm"}) for f in frames])
    render_opl2(fm_res, path, cap, rate=rate, events=events)
    fm = cap.buf
    out = list(fm)
    cur, pos, step, lp = None, 0.0, 0.0, 0.0
    for i in range(len(out)):
        fi = i * FRAME_HZ // rate
        if fi < len(frames) and (i * FRAME_HZ) % rate < FRAME_HZ:
            p = frames[fi]["pcm"]
            if p.get("on") and p.get("key"):
                cur, pos, step = res["samples"][p["sample"]], 0.0, sb_rate(p["tc"]) / rate
                a = min(1.0, 2 * math.pi * 0.45 * sb_rate(p["tc"]) / rate)
        v = 0.0
        if cur is not None:
            j = int(pos)
            if j < len(cur):
                v = (cur[j] - 128) / 128.0
                pos += step
            else:
                cur = None
            lp += a * (v - lp)
        else:
            lp *= 0.999
        out[i] = fm[i] + 0.8 * lp
    if events is not None:
        for k, f in enumerate(frames):
            p = f["pcm"]
            if p.get("on") and p.get("key"):
                ln = len(res["samples"][p["sample"]]) / sb_rate(p["tc"])
                events.append({"t": k / float(FRAME_HZ), "d": ln, "row": "pcm",
                               "label": "pcm %d" % p["sample"], "group": "drum", "midi": None})
    return base.write_wav(path, out, rate)


# ------------------------------------------------------------- Amiga Paula
# Commodore Amiga (OCS/ECS, 8364 "Paula") audio facts used (kb/chip-era.md
# has the sources: Amiga Hardware Reference Manual 3rd ed., chapter 5
# "Audio Hardware"; the A500 schematics for the output filters):
#   4 DMA channels, each plays 8-bit signed samples (-128..127) from chip RAM.
#   AUDxLEN: length in 16-bit words (1..65535), so samples are an even number
#            of bytes, at most 131070. Paula always loops what AUDxLC/LEN
#            point at: a one-shot is played by pointing the loop at a 2-byte
#            silent word after the first pass (the usual driver trick).
#   AUDxPER: period in colour clocks, rate = 3546895 / period (PAL); DMA
#            fetches limit the period to >= 124 (about 28.6 kHz).
#   AUDxVOL: 0..64 (64 = full), linear, no envelope hardware: the driver
#            writes volume once per vertical blank (50 Hz on PAL).
#   No interpolation: each byte is held until the next (zero-order hold).
#   Hard stereo: channels 0 and 3 go left, 1 and 2 right (rendered here as a
#            mono sum; the pan is kept in the frames and checked).
#   Output: a fixed one-pole RC low-pass near 4.4 kHz (A500) and the
#            switchable "LED" 2-pole Butterworth near 3.3 kHz (modelled as
#            two one-poles). Chip RAM: 512 KB on a stock A500 (samples must
#            fit, with the rest of the program, so the budget here is 256 KB).
#   Driver here: instruments are procedural single-cycle tables (square with
#   duty, saw, sine, seeded additive) and seeded noise / drum one-shots; no
#   ripped samples. The jingle is the four-channel tracker layout: lead
#   (ch0, left), harmony (ch1, right), bass (ch2, right), drums (ch3, left).
PAULA_CLOCK = 3546895.0
PAULA_HZ = 50
PAULA_MIN_PER = 124
PAULA_CHANNELS = ("ch0", "ch1", "ch2", "ch3")
PAULA_PAN = {"ch0": "L", "ch1": "R", "ch2": "R", "ch3": "L"}
PAULA_RAM = 256 * 1024
PAULA_CYCLES = (64, 32, 16, 8, 4, 2)


def paula_per(f, length):
    """Period that plays a `length`-byte single cycle at f Hz."""
    return int(round(PAULA_CLOCK / (f * length)))


def paula_hz(per, length):
    return PAULA_CLOCK / (per * length)


def paula_cycle(kind, n, r=None, duty=0.5):
    """One 8-bit signed single cycle, n bytes (even)."""
    if kind == "square":
        h = max(1, min(n - 1, int(round(n * duty))))
        return [100 if i < h else -100 for i in range(n)]
    if kind == "saw":
        return [int(round(110 * (1 - 2.0 * i / n))) for i in range(n)]
    if kind == "sine":
        return [int(round(110 * math.sin(2 * math.pi * i / n))) for i in range(n)]
    amps = [1.0] + [r.range(0, 100) / 100.0 / (h + 1) for h in range(1, 5)]
    vals = [sum(a * math.sin(2 * math.pi * (h + 1) * i / n) for h, a in enumerate(amps)) for i in range(n)]
    pk = max(abs(v) for v in vals) or 1.0
    return [int(round(110 * v / pk)) for v in vals]


def paula_noise(r, n):
    """Seeded white-noise one-shot, n bytes, 8-bit signed."""
    lfsr = 1 + r.below(0x7FFF)
    out = []
    for _ in range(n):
        bit = (lfsr ^ (lfsr >> 1)) & 1
        lfsr = (lfsr >> 1) | (bit << 14)
        out.append((lfsr & 0xFF) - 128)
    return out


def paula_kick(n=2400):
    """Procedural kick one-shot (sine with a falling pitch), meant for ~16.7 kHz."""
    out, ph = [], 0.0
    for i in range(n):
        t = i / 16726.0
        ph += (50 + 120 * math.exp(-t * 30)) / 16726.0
        out.append(int(round(118 * math.exp(-t * 12) * math.sin(2 * math.pi * ph))))
    return out[: n - n % 2]


def _paula_len(fmax):
    for n in PAULA_CYCLES:
        if paula_per(fmax, n) >= PAULA_MIN_PER:
            return n
    return 2


def paula_from_sfx(res, r):
    p = res["params"]
    n = max(2, int(round(p["dur"] * PAULA_HZ)))
    peak = 1.0 + p["punch"]
    freqs, vols = [], []
    for k in range(n):
        t = k / float(n)
        if p["arp"]:
            f = p["f0"] * 2 ** (p["arp"][min(len(p["arp"]) - 1, int(t * len(p["arp"])))] / 12.0)
        else:
            f = p["f0"] * 2 ** (p["slide_oct"] * t)
        if p["vib"]:
            f *= 1 + p["vib"] * math.sin(2 * math.pi * 14 * k / PAULA_HZ)
        freqs.append(max(20.0, f))
        env = (1 + p["punch"] * math.exp(-t * 20)) * (1 - t) ** 1.5 / peak
        vols.append(max(0, min(64, int(round(64 * env)))))
    frames, want = [], []
    if p["wave"] == "noise":
        smp = paula_noise(r, 8192)
        samples = [{"name": "noise", "data": smp, "loop": 0}]
        for k in range(n):
            row = {c: _off() for c in PAULA_CHANNELS}
            per = max(PAULA_MIN_PER, min(65535, int(round(PAULA_CLOCK / (freqs[k] * 16)))))
            row["ch0"] = {"on": int(vols[k] > 0), "key": int(k == 0), "sample": 0, "per": per, "vol": vols[k]}
            frames.append(row)
    else:
        kind = {"square": "square", "saw": "saw", "sine": "sine"}.get(p["wave"], "additive")
        ln = _paula_len(max(freqs))
        samples = [{"name": kind, "data": paula_cycle(kind, ln, r, p.get("duty", 0.5)), "loop": 1}]
        for k in range(n):
            row = {c: _off() for c in PAULA_CHANNELS}
            per = max(PAULA_MIN_PER, min(65535, paula_per(freqs[k], ln)))
            row["ch0"] = {"on": int(vols[k] > 0), "key": int(k == 0), "sample": 0, "per": per, "vol": vols[k]}
            want.append((per, ln, freqs[k]))
            frames.append(row)
    return samples, frames, want


def paula_jingle(seed, base, r):
    """Four-channel tracker fanfare: lead, third below, bass, kick + noise hat."""
    tonic = 60 + r.range(0, 11)
    shape = list(r.pick(JINGLE_SHAPES)) + [r.pick((7, 12))]
    bpm = r.pick((125, 140, 150))
    fpb = max(2, int(round(PAULA_HZ * 60.0 / bpm / 2)))
    notes = [(d, 4 if i == len(shape) - 1 else r.pick((1, 1, 2))) for i, d in enumerate(shape)]
    lead_kind = r.pick(("square", "saw", "additive"))
    samples = [{"name": lead_kind, "data": paula_cycle(lead_kind, 16, r, 0.5), "loop": 1},
               {"name": "square25", "data": paula_cycle("square", 16, r, 0.25), "loop": 1},
               {"name": "sine", "data": paula_cycle("sine", 64), "loop": 1},
               {"name": "kick", "data": paula_kick(), "loop": 0},
               {"name": "hat", "data": paula_noise(r, 1024), "loop": 0}]

    def third_below(d):
        semis = d % 12
        idx = min(range(7), key=lambda i: abs(MAJOR[i] - semis))
        return (d - semis) + MAJOR[(idx - 2) % 7] - (12 if idx < 2 else 0)

    frames, want = [], []
    for i, (d, ln) in enumerate(notes):
        lead, harm = tonic + d, tonic + third_below(d)
        bass = tonic - 24 + (0 if i == len(notes) - 1 or d % 12 in (0, 4) else 7 if d % 12 in (7, 11, 2) else 5)
        nf = ln * fpb
        for k in range(nf):
            t = k / float(nf)
            vol = max(1, int(round(64 * (1 - 0.6 * t)))) if k < nf - 1 else 0
            row = {c: _off() for c in PAULA_CHANNELS}
            for ch, m, smp, v in (("ch0", lead, 0, vol), ("ch1", harm, 1, max(0, vol - 24)), ("ch2", bass, 2, 48 if k < nf - 1 else 0)):
                cl = len(samples[smp]["data"])
                f = 440.0 * 2 ** ((m - 69) / 12.0)
                per = paula_per(f, cl)
                row[ch] = {"on": int(v > 0), "key": int(k == 0), "sample": smp, "per": per, "vol": v, "midi": m}
                want.append((per, cl, f))
            nk = k % (2 * fpb)
            beat = (len(frames) // (2 * fpb)) % 2
            if nk == 0:
                row["ch3"] = {"on": 1, "key": 1, "sample": 3 if beat == 0 else 4,
                              "per": 212 if beat == 0 else 160, "vol": 64 if beat == 0 else 40}
            elif nk < 6:
                row["ch3"] = {"on": 1, "key": 0, "sample": 3 if beat == 0 else 4,
                              "per": 212 if beat == 0 else 160, "vol": 64 if beat == 0 else 40}
            frames.append(row)
    params = {"preset": "jingle", "tonic": base.note_name(tonic), "bpm": bpm, "lead": lead_kind,
              "notes": [base.note_name(tonic + d) for d, _ in notes], "eighths": [ln for _, ln in notes]}
    return params, samples, frames, want


def paula_check(frames, samples, led=0):
    """Paula limits: 4 channels with fixed pan, period >= 124 and 16-bit,
    volume 0..64, samples 8-bit signed, even length <= 131070 bytes, chip RAM."""
    bad = []
    for i, s in enumerate(samples):
        d = s["data"]
        if not 2 <= len(d) <= 131070 or len(d) % 2:
            bad.append("sample %d: %d bytes (AUDxLEN counts words, 1..65535)" % (i, len(d)))
        if any(not isinstance(v, int) or not -128 <= v <= 127 for v in d):
            bad.append("sample %d: not 8-bit signed" % i)
    if sum(len(s["data"]) for s in samples) > PAULA_RAM:
        bad.append("samples exceed the %d KB chip RAM budget" % (PAULA_RAM // 1024))
    if led not in (0, 1):
        bad.append("led filter must be 0 or 1")
    for k, row in enumerate(frames):
        if set(row) != set(PAULA_CHANNELS):
            bad.append("frame %d: channels %s" % (k, sorted(row)))
            continue
        for ch in PAULA_CHANNELS:
            v = row[ch]
            if v["on"] and not (PAULA_MIN_PER <= v.get("per", 0) <= 65535 and 0 <= v.get("vol", -1) <= 64
                                and 0 <= v.get("sample", -1) < len(samples)):
                bad.append("frame %d %s: %s" % (k, ch, v))
    return bad


def paula_stats(frames, samples, want, led):
    tuned = [abs(cents(paula_hz(p, n), f)) for p, n, f in want]
    used = [c for c in PAULA_CHANNELS if any(r[c]["on"] for r in frames)]
    return {"frames": len(frames), "seconds": round(len(frames) / float(PAULA_HZ), 3), "channels": used,
            "pan": {c: PAULA_PAN[c] for c in used}, "led_filter": led,
            "sample_bytes": sum(len(s["data"]) for s in samples),
            "max_cents_off": round(max(tuned), 2) if tuned else 0.0,
            "mean_cents_off": round(sum(tuned) / len(tuned), 2) if tuned else 0.0,
            "breaks": len(paula_check(frames, samples, led))}


def paula(seed, preset, mutate, base):
    """One seeded Amiga sound: samples, 50 Hz driver frames, check and stats."""
    r = base.Rng(seed, "chip", "paula", preset)
    led = int(r.chance(1, 3))
    if preset == "jingle":
        params, samples, frames, want = paula_jingle(seed, base, r)
    else:
        res = base.sfx(seed, preset, mutate)
        params = res["params"]
        samples, frames, want = paula_from_sfx(res, r)
    return {"seed": str(seed), "chip": "PAULA", "params": params, "led": led,
            "samples": samples, "stats": paula_stats(frames, samples, want, led),
            "breaks": paula_check(frames, samples, led)[:5], "frames": frames}


def paula_range(n, preset, mutate, base):
    return _range("PAULA", paula, n, preset, mutate, base)


def render_paula(res, path, base, rate=None, events=None):
    """Four DMA channels, zero-order hold at clock / period, volume / 64,
    hard-panned then summed to mono, the fixed RC low-pass and the LED filter."""
    rate = rate or base.WAV_RATE
    frames, samples = res["frames"], res["samples"]
    n = int(len(frames) * rate / PAULA_HZ)
    out = [0.0] * n
    pos = {c: 0.0 for c in PAULA_CHANNELS}
    cur = {c: None for c in PAULA_CHANNELS}
    a_rc = 1 - math.exp(-2 * math.pi * 4420.0 / rate)
    a_led = 1 - math.exp(-2 * math.pi * 3275.0 / rate)
    lp1 = lp2 = lp3 = 0.0
    last = -1
    for i in range(n):
        fi = min(len(frames) - 1, i * PAULA_HZ // rate)
        row = frames[fi]
        if fi != last:
            for c in PAULA_CHANNELS:
                v = row[c]
                if v["on"] and (v.get("key") or cur[c] is None or cur[c] != v["sample"]):
                    if v.get("key") or cur[c] != v["sample"]:
                        pos[c] = 0.0
                    cur[c] = v["sample"]
            last = fi
        acc = 0.0
        for c in PAULA_CHANNELS:
            v = row[c]
            if not v["on"] or cur[c] is None:
                continue
            s = samples[cur[c]]
            d = s["data"]
            j = int(pos[c])
            if j >= len(d):
                if not s["loop"]:
                    continue
                pos[c] %= len(d)
                j = int(pos[c])
            acc += d[j] / 128.0 * v["vol"] / 64.0
            pos[c] += PAULA_CLOCK / v["per"] / rate
        lp1 += a_rc * (acc / 2.0 - lp1)
        y = lp1
        if res.get("led"):
            lp2 += a_led * (y - lp2)
            lp3 += a_led * (lp2 - lp3)
            y = lp3
        out[i] = y
    if events is not None:
        for ch in PAULA_CHANNELS:
            k = 0
            while k < len(frames):
                v = frames[k][ch]
                if not v["on"]:
                    k += 1
                    continue
                j = k + 1
                while j < len(frames) and frames[j][ch]["on"] and not frames[j][ch].get("key"):
                    j += 1
                m = v.get("midi")
                label = base.note_name(m) if m is not None else samples[v["sample"]]["name"]
                events.append({"t": k / float(PAULA_HZ), "d": (j - k) / float(PAULA_HZ), "row": ch,
                               "label": label, "group": "drum", "midi": None})
                k = j
    return base.write_wav(path, out, rate)


CHIPS = {"NES": (nes, nes_range, render_nes), "GB": (gb, gb_range, render_gb),
         "SNES": (snes, snes_range, render_snes), "GEN": (gen, gen_range, render_gen),
         "SID": (sid, sid_range, render_sid), "APPLE2": (apple2, apple2_range, render_apple2),
         "PCSPK": (pcspk, pcspk_range, render_pcspk),
         "OPL2": (opl2, opl2_range, render_opl2),
         "SB": (sb, sb_range, render_sb),
         "PAULA": (paula, paula_range, render_paula)}
