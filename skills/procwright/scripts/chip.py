#!/usr/bin/env python3
"""chip.py: chip-era constraint layer for procwright's `sfx --chip NAME`.

A seeded sound (pcg.sfx parameters, or a generated jingle) is turned into the
register writes a sound driver of that chip would make, one row per video frame,
and every value is checked against the chip's limits before it is rendered by a
model of the chip's own channels and mixer. Standard library only; pcg.py hands
in its own module (Rng, sfx, write_wav, note_name) so seeds match pcg exactly.

Chips: NES (Ricoh 2A03/2A07 APU, NTSC timing). Later chips plug into CHIPS.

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

VERSION = "0.1.0"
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
        for ch in CHANNELS:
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
    return base.write_wav(path, out, rate)
