#!/usr/bin/env python3
"""ambience.py: seeded, seamless weather and day-night ambience loops for procwright
(standard library; ffmpeg only for --mp4).

Provenance: written clean-room for procwright (2026-12-20). Layers are classic
subtractive-synthesis recipes (filtered noise beds, decaying sine droplets, brown-noise
thunder rumble, amplitude-pulsed sine cricket chirps). No samples, no code taken.

Presets (layers):  rain (bed + drops), wind (gusting brown noise), thunder (wind + strikes),
  crickets (chirping crickets), storm (rain + wind + thunder), night (crickets + soft wind).

How the loop stays seamless
  * Every slow modulation (wind gusts, cutoff sweeps) has a whole number of cycles per loop,
    so its value at the end equals its value at the start.
  * Noise beds are rendered loop + overlap long and the overlap is cross-faded (equal power)
    into the head, so the last sample runs straight on into the first.
  * Discrete events (drops, strikes, chirps) are placed inside the loop and added with a
    wrapped index (i mod N): a thunder tail that runs past the end sounds at the start.
  Every run checks itself: the seam step |x[N-1] - x[0]| is no bigger than the 99.9th
  percentile of all adjacent steps, and head and tail RMS of the noise beds
  (0.25 s either side of the seam) differ by no more than 1 dB over the worst such jump at 15 cuts
  inside the loop, so the seam is no louder or quieter a step than the loop itself makes.

Commands:
  gen    one loop: --preset P --seed S [--seconds 8] [--wav out.wav] [--mp4 out.mp4] [--json]
  range  check stats over many seeds (seam ok, level ok, events) for one preset
--mp4 renders an H.264+AAC clip through avclip.py (wave view): the full waveform with a
playhead, the played part tinted, and a strip on top cut into segments named by what sounds
(rain, gust, thunder, c1..c4 crickets, e.g. 'rain+thunder'); the box lights while it sounds and its
name shows large.
"""
import argparse, json, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pcg import Rng, write_wav  # noqa: E402

VERSION = "0.1.0"
RATE = 22050
XFADE = 0.5  # seconds of overlap cross-faded into the head of a bed
PRESETS = {
    "rain": ["rain"],
    "wind": ["wind"],
    "thunder": ["wind:0.5", "thunder"],
    "crickets": ["crickets"],
    "storm": ["rain", "wind:0.7", "thunder"],
    "night": ["crickets", "wind:0.25"],
}


def _lp(alpha):
    """One-pole low-pass step factory: y += alpha * (x - y)."""
    state = [0.0]

    def step(x):
        state[0] += alpha * (x - state[0])
        return state[0]
    return step


def _alpha(fc):
    return 1.0 - math.exp(-2.0 * math.pi * fc / RATE)


def _crossfade(buf, n):
    """Fold a bed of n + overlap samples into n samples with an equal-power cross-fade."""
    x = len(buf) - n
    out = buf[:n]
    for i in range(x):
        w = (i + 0.5) / x
        out[i] = buf[i] * math.sin(w * math.pi / 2) + buf[n + i] * math.cos(w * math.pi / 2)
    return out


def _lfo(rng, n, count, lo, hi):
    """Sum of sines with whole cycles per loop, mapped to [lo, hi]; returns f(i)."""
    parts = [(rng.range(1, 4), rng.unit() * 2 * math.pi, 0.5 + rng.unit()) for _ in range(count)]
    tot = sum(a for _, _, a in parts)

    def f(i):
        v = sum(a * math.sin(2 * math.pi * c * i / n + p) for c, p, a in parts) / tot
        return lo + (hi - lo) * (0.5 + 0.5 * v)
    return f, parts


def layer_wind(rng, n, gain):
    m = n + int(XFADE * RATE)
    amp, gusts = _lfo(rng, n, 3, 0.25, 1.0)
    cut, _ = _lfo(rng, n, 2, 250.0, 900.0)
    a1, a2 = _lp(_alpha(80)), [0.0]
    buf = []
    for i in range(m):
        b = a1(rng.unit() * 2 - 1)                       # brown-ish rumble
        a2[0] += _alpha(cut(i % n)) * ((rng.unit() * 2 - 1) - a2[0])  # swept whistle band
        buf.append(gain * amp(i % n) * (2.5 * b + 0.6 * a2[0]))
    ev = []
    for c, p, _ in gusts:                                # one event per gust crest
        for k in range(c):
            t = ((math.pi / 2 - p) / (2 * math.pi) + k) / c % 1.0 * n / RATE
            t0 = max(0.0, t - 0.6)
            ev.append({"t": round(t0, 3), "d": round(min(1.2, n / RATE - t0), 3), "row": "wind", "label": "gust", "group": "chord", "midi": None})
    out = _crossfade(buf, n)
    return out, ev, out


def layer_rain(rng, n, gain):
    m = n + int(XFADE * RATE)
    sway, _ = _lfo(rng, n, 2, 0.7, 1.0)
    hp = _lp(_alpha(1500))
    soft = _lp(_alpha(6000))
    bed = []
    for i in range(m):
        w = rng.unit() * 2 - 1
        bed.append(gain * 0.35 * sway(i % n) * soft(w - hp(w)))
    out = _crossfade(bed, n)
    bed = list(out)
    per_s = rng.range(18, 40)
    drops = int(per_s * n / RATE)
    counts = [0] * (int(n / RATE) + 1)
    for _ in range(drops):
        t0 = rng.below(n)
        f = 1800 + rng.unit() * 4200
        dec = 0.004 + rng.unit() * 0.012
        a = gain * (0.15 + rng.unit() * 0.45)
        L = int(dec * 6 * RATE)
        for j in range(L):
            e = math.exp(-j / (dec * RATE))
            out[(t0 + j) % n] += a * e * (math.sin(2 * math.pi * f * j / RATE) + 0.3 * (rng.unit() * 2 - 1))
        counts[t0 // RATE] += 1
    ev = [{"t": float(s), "d": min(1.0, n / RATE - s), "row": "rain", "label": "rain", "group": "chord", "midi": None}
          for s, c in enumerate(counts) if c and s < n / RATE]
    return out, ev, bed


def layer_thunder(rng, n, gain):
    out = [0.0] * n
    ev = []
    strikes = rng.range(1, 2) if n / RATE < 10 else rng.range(2, 3)
    slots = n // strikes
    for s in range(strikes):
        t0 = s * slots + rng.below(max(1, slots // 2))
        tail = 2.0 + rng.unit() * 2.0
        rolls = [(rng.unit() * tail * 0.6, 0.3 + rng.unit() * 0.7) for _ in range(rng.range(2, 4))]
        lpf, hp = _lp(_alpha(120)), _lp(_alpha(2000))
        L = int(tail * RATE)
        for j in range(L):
            tt = j / RATE
            w = rng.unit() * 2 - 1
            env = math.exp(-tt / (tail * 0.35)) * (1 - math.exp(-tt / 0.08))
            env *= 1 + sum(a * math.exp(-((tt - c) / 0.25) ** 2) for c, a in rolls)
            crack = (w - hp(w)) * 1.5 * math.exp(-tt / 0.05)
            out[(t0 + j) % n] += gain * (5.0 * env * lpf(w) + crack)
        ev.append({"t": round(t0 / RATE, 3), "d": round(min(tail, n / RATE - t0 / RATE), 3), "row": "thunder",
                   "label": "thunder", "group": "chord", "midi": None})
    return out, ev, None


def layer_crickets(rng, n, gain):
    out = [0.0] * n
    ev = []
    secs = n / RATE
    for c in range(rng.range(2, 4)):
        f = 3800 + rng.unit() * 1400
        chirps = max(1, int(round(secs / (0.6 + rng.unit() * 0.7))))  # whole chirps per loop
        period = n / chirps
        off = rng.unit() * period
        pulses = rng.range(2, 4)
        pgap = 1.0 / (22 + rng.unit() * 14)
        plen = pgap * 0.6
        a = gain * (0.3 + rng.unit() * 0.4)
        row = "cricket %d" % (c + 1)
        for k in range(chirps):
            t0 = int(off + k * period)
            for p in range(pulses):
                s0 = t0 + int(p * pgap * RATE)
                L = int(plen * RATE)
                for j in range(L):
                    e = math.sin(math.pi * j / L) ** 2
                    out[(s0 + j) % n] += a * e * math.sin(2 * math.pi * f * j / RATE)
            ev.append({"t": round((t0 % n) / RATE, 3), "d": round(pulses * pgap, 3), "row": row,
                       "label": "c%d" % (c + 1), "group": "chord", "midi": None})
    return out, ev, None


LAYERS = {"rain": layer_rain, "wind": layer_wind, "thunder": layer_thunder, "crickets": layer_crickets}


def strip(events, seconds):
    """Cut overlapping events into back-to-back segments named by what sounds ("rain+thunder"),
    so the video strip lights one box at a time and its big label reads cleanly."""
    cuts = sorted({0.0, seconds} | {e["t"] for e in events} | {min(seconds, e["t"] + e["d"]) for e in events})
    segs = []
    for a, b in zip(cuts, cuts[1:]):
        if b - a < 1e-6:
            continue
        m = (a + b) / 2
        names = sorted({e["label"] for e in events if e["t"] <= m < e["t"] + e["d"]},
                       key=lambda x: (x != "rain", x))
        if not names:
            continue
        if len(names) > 1 and names[0] == "rain":  # rain is the always-on bed: named only alone
            names = names[1:]
        lab = "+".join(names)
        if segs and segs[-1]["label"] == lab and abs(segs[-1]["t"] + segs[-1]["d"] - a) < 1e-6:
            segs[-1]["d"] = round(b - segs[-1]["t"], 3)
        else:
            segs.append({"t": round(a, 3), "d": round(b - a, 3), "row": "chord", "label": lab, "group": "chord", "midi": None})
    return segs


def check(buf, bed=None):
    """Seam step over the mix; head/tail level over the noise beds only (chirps and strikes are bursty)."""
    n = len(buf)
    steps = sorted(abs(buf[i + 1] - buf[i]) for i in range(n - 1))
    p999 = steps[int(0.999 * (len(steps) - 1))]
    seam = abs(buf[0] - buf[-1])
    h = int(0.25 * RATE)
    rms = lambda s: math.sqrt(sum(v * v for v in s) / len(s)) or 1e-12  # noqa: E731
    if bed and any(bed):
        db = 20 * math.log10(rms(bed[:h]) / rms(bed[-h:]))
        # the same jump measured at 16 cuts inside the loop: the seam may be no worse than the worst of them
        inner = [abs(20 * math.log10(rms(bed[c:c + h]) / rms(bed[c - h:c]))) for c in
                 (h + k * (n - 2 * h) // 16 for k in range(1, 16))]
        lim = max(inner) + 1.0
    else:
        db, lim = 0.0, 1.0
    return {"seam_step": round(seam, 5), "p999_step": round(p999, 5), "seam_ok": seam <= p999,
            "head_tail_db": round(db, 2), "inner_db_max": round(lim - 1.0, 2),
            "level_ok": abs(db) <= lim, "ok": seam <= p999 and abs(db) <= lim}


def gen(preset, seed, seconds=8.0):
    if preset not in PRESETS:
        raise ValueError("unknown preset %r (have %s)" % (preset, ", ".join(PRESETS)))
    n = int(seconds * RATE)
    mix = [0.0] * n
    bed = [0.0] * n
    events = []
    for spec in PRESETS[preset]:
        name, _, g = spec.partition(":")
        buf, ev, bedpart = LAYERS[name](Rng("ambience", preset, seed, name), n, float(g or 1.0))
        for i in range(n):
            mix[i] += buf[i]
        if bedpart:
            for i in range(n):
                bed[i] += bedpart[i]
        events += ev
    peak = max(abs(v) for v in mix) or 1.0
    mix = [v / peak for v in mix]
    events.sort(key=lambda e: (e["t"], e["row"]))
    return {"preset": preset, "seed": seed, "seconds": seconds, "rate": RATE, "layers": PRESETS[preset],
            "events": events, "check": check(mix, bed), "samples": mix}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gen")
    g.add_argument("--preset", choices=sorted(PRESETS), default="rain")
    g.add_argument("--seed", default="1")
    g.add_argument("--seconds", type=float, default=8.0)
    g.add_argument("--wav")
    g.add_argument("--mp4")
    g.add_argument("--json", action="store_true")
    r = sub.add_parser("range")
    r.add_argument("--preset", choices=sorted(PRESETS), default="rain")
    r.add_argument("--seeds", type=int, default=10)
    r.add_argument("--seconds", type=float, default=4.0)
    ap.add_argument("--version", action="version", version=VERSION)
    a = ap.parse_args(argv)
    if a.cmd == "range":
        fails, evs = [], []
        for s in range(1, a.seeds + 1):
            res = gen(a.preset, str(s), a.seconds)
            evs.append(len(res["events"]))
            if not res["check"]["ok"]:
                fails.append({"seed": s, **res["check"]})
        print(json.dumps({"preset": a.preset, "seeds": a.seeds, "failures": fails,
                          "events_min": min(evs), "events_max": max(evs)}, indent=1))
        return 1 if fails else 0
    res = gen(a.preset, a.seed, a.seconds)
    samples = res.pop("samples")
    if a.wav or a.mp4:
        wav = a.wav or os.path.splitext(a.mp4)[0] + ".wav"
        res["wav"] = write_wav(wav, samples, RATE)
        if a.mp4:
            import avclip
            res["mp4"] = avclip.render(wav, a.mp4, strip(res["events"], a.seconds), "wave",
                                       "ambience %s seed %s (loop)" % (a.preset, a.seed))
    if a.json:
        print(json.dumps(res, indent=1))
    else:
        c = res["check"]
        print("ambience %s seed %s: %.1f s loop, layers %s, %d events, seam %s (%.4f <= %.4f), head/tail %+.2f dB -> %s"
              % (a.preset, a.seed, a.seconds, "+".join(res["layers"]), len(res["events"]),
                 "ok" if c["seam_ok"] else "JUMP", c["seam_step"], c["p999_step"], c["head_tail_db"],
                 "OK" if c["ok"] else "FAIL"))
    return 0 if res["check"]["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
