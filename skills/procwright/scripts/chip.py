#!/usr/bin/env python3
"""chip.py: chip-era constraint layer for procwright's `sfx --chip NAME`.

A seeded sound (pcg.sfx parameters, or a generated jingle) is turned into the
register writes a sound driver of that chip would make, one row per video frame,
and every value is checked against the chip's limits before it is rendered by a
model of the chip's own channels and mixer. Standard library only; pcg.py hands
in its own module (Rng, sfx, write_wav, note_name) so seeds match pcg exactly.

Chips: NES (Ricoh 2A03/2A07 APU, NTSC timing), GB (Game Boy DMG APU),
SNES (S-SMP/SPC700 + S-DSP: 8 BRR sample voices, ADSR, noise, echo + FIR).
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

VERSION = "0.3.0"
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
        lead, harm = tonic + 12 + d, tonic + 12 + third_below(d)
        bass = tonic - 12 + (0 if i == len(notes) - 1 or d % 12 in (0, 4) else 7 if d % 12 in (7, 11, 2) else 5)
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
        lead, harm = tonic + 12 + d, tonic + 12 + third_below(d)
        bass = tonic - 12 + (0 if i == len(notes) - 1 or d % 12 in (0, 4) else 7 if d % 12 in (7, 11, 2) else 5)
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


CHIPS = {"NES": (nes, nes_range, render_nes), "GB": (gb, gb_range, render_gb),
         "SNES": (snes, snes_range, render_snes)}
