#!/usr/bin/env python3
# harvestwright: bsky-everyclock https://bsky.app/profile/badpantssituation.bsky.social/post/3n5weu7fslk23 tier - 2026-12-31
"""clockwork.py: random gear trains that always keep time, for procwright (standard library only).

Provenance: written fresh for procwright (2026-12-31). The idea of a clock that is rolled anew and still right is the
Everyclock by @badpantssituation, shown as a clip without a method; the construction and the checks here are our own.

A clock is never searched for and then tested; it cannot come out wrong:
  1. Hour hand: every pair of wheel and pinion steps with (b/a) x (d/c) = 12 exactly and a + b = c + d, so that the hour
     wheel comes back to the middle of the dial. One is drawn from the full list.
  2. Second hand: the same for 60, without the way back; its arbor carries a small dial.
  3. From there to the escape wheel any wheels will do, since the pendulum comes last: its beat is whatever makes the
     escape wheel turn at the speed the train asks for, and its length follows from the beat.
  4. Arbors are placed by the seed at the exact distance of their two gears, each pair in its own layer, and moved
     until no gear touches a gear of its layer or an arbor that passes through it.
All ratios are exact fractions. Teeth are turned so that they sit in the gaps of the next wheel.

Commands:
  gen     one clock (--svg clock.svg turns, --speed 60 to see it move; --png, --json)
  sheet   N clocks, seeds <seed>-1..N (--png)
  range   stats over many seeds (check failures, distinct trains)
"""
import argparse, json, math, os, sys
from fractions import Fraction as F
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pcg import Rng, write_png  # noqa: E402

VERSION = "0.1.0"
PINION, WHEEL = range(8, 17), range(24, 97)
G = 9.80665
TOOTH = 1.0      # radius beyond the pitch circle, in modules; the root lies 1.25 inside
SHAFT = 1.6      # arbor radius in modules
GAP = 0.8        # least free space in modules


def steps(ratio, home):
    """Every [(pinion, wheel), (pinion, wheel)] with that exact ratio; home: both pairs have one axis distance."""
    out = []
    for a in PINION:
        for b in WHEEL:
            r = F(ratio) * a / b      # what the second pair must give
            for c in PINION:
                d = r * c
                if d.denominator == 1 and int(d) in WHEEL and (not home or a + b == c + d):
                    out.append(((a, b), (c, int(d))))
    return out


HOUR, SECOND = steps(12, True), steps(60, False)


def train(rng):
    """The gears: [layer, arbor that carries the first, its teeth, next arbor, its teeth], and the escapement."""
    (a, b), (c, d) = rng.pick(HOUR)
    (e, f), (g, h) = rng.pick(SECOND)
    # arbors: 0 middle (minute hand), 1 hour helper, 2 between, 3 seconds, 4.. on to the escape wheel
    pairs = [(1, 0, a, 1, b), (0, 1, c, "hour", d), (2, 0, f, 2, e), (3, 2, h, 3, g)]
    speed, at, layer = F(60), 3, 4    # turns an hour
    for _ in range(rng.range(0, 1)):
        w, p = rng.range(24, 60), rng.range(10, 20)
        pairs.append((layer, at, w, at + 1, p))
        speed, at, layer = speed * w / p, at + 1, layer + 1
    lo = max(12, math.ceil(3600 / (2.4 * speed)))      # full swings of 0.7 to 2.4 s
    hi = min(48, math.floor(3600 / (0.7 * speed)))
    if lo > hi:
        return None
    teeth = rng.range(lo, hi)
    swing = F(3600) / (speed * teeth)                  # one tooth passes at each full swing
    return {"pairs": pairs, "escape": {"arbor": at, "teeth": teeth, "layer": layer}, "swing": swing}


def _gears(tr):
    """[(arbor, teeth, layer, pitch radius)]; the hour wheel sits on the middle arbor's pipe."""
    out = []
    for layer, a, za, b, zb in tr["pairs"]:
        out += [(a, za, layer, za / 2.0), (0 if b == "hour" else b, zb, layer, zb / 2.0)]
    esc = tr["escape"]
    return out + [(esc["arbor"], esc["teeth"], esc["layer"], esc["teeth"] * 0.55)]


def collisions(tr, pos):
    """Pairs of parts that touch: gears of one layer that do not mesh, and arbors that run into a gear."""
    gears, bad = _gears(tr), []
    mesh = {(layer, a, 0 if b == "hour" else b) for layer, a, _, b, _ in tr["pairs"]}
    span = {}
    for a, _, layer, _ in gears:
        lo, hi = span.get(a, (layer, layer))
        span[a] = (min(lo, layer), max(hi, layer))
    for a in (0, 3):                   # these carry hands and run through to the front
        span[a] = (0, span[a][1])
    for i, (a, _, la, ra) in enumerate(gears):
        for b, _, lb, rb in gears[i + 1:]:
            if la == lb and a != b and (la, a, b) not in mesh and (la, b, a) not in mesh:
                if math.dist(pos[a], pos[b]) < ra + rb + 2 * TOOTH + GAP:
                    bad.append("gears of arbors %d and %d touch in layer %d" % (a, b, la))
        for b, (lo, hi) in sorted(span.items()):
            if b != a and lo <= la <= hi and math.dist(pos[a], pos[b]) < ra + TOOTH + SHAFT + GAP:
                bad.append("arbor %d runs into a gear of arbor %d in layer %d" % (b, a, la))
    return bad


def pendulum(swing, x, y, radius):
    """(top, length) of the pendulum as drawn: 1 cm = 1 module, held to 14 to 70."""
    cm = 100 * G * (float(swing) / (2 * math.pi)) ** 2
    return (x, y - radius - 5), min(70.0, max(14.0, cm))


def hidden(tr, pos):
    """How much of the escapement lies behind wheels, 0 to 2: the middle of the escape wheel and the bob."""
    esc = tr["escape"]
    x, y = pos[esc["arbor"]]
    (px, py), ln = pendulum(tr["swing"], x, y, esc["teeth"] * 0.55)
    wheels = [(pos[a], r) for a, _, layer, r in _gears(tr) if layer < esc["layer"] and r > 8]
    return sum(any(math.dist(p, q) < r for q, r in wheels) for p in ((x, y), (px, py + ln)))


def dial_size(gears):
    """Inner radius of the minute ring; gears: (arbor, pitch radius)."""
    return max(26.0, max(r for a, r in gears if a == 0) + 8)


def crowded(tr, pos):
    """Does the small second dial lie on the minute ring?"""
    r, d = dial_size([(a, r) for a, _, _, r in _gears(tr)]), math.hypot(*pos[3])
    return r - 10.4 < d < r + 15.4


def place(tr, rng, tries=400):
    """Arbor positions at exact distances; of the first placements without a collision the most compact one,
    where an escapement in plain view and a second dial clear of the minute ring count for more than size."""
    best, found = None, 0
    for _ in range(tries):
        pos = {0: (0.0, 0.0)}
        for _, a, za, b, zb in tr["pairs"]:
            if b != "hour":
                t, r = rng.unit() * 2 * math.pi, (za + zb) / 2.0
                pos[b] = (pos[a][0] + r * math.cos(t), pos[a][1] + r * math.sin(t))
        if collisions(tr, pos):
            continue
        size = max(math.hypot(*pos[a]) + r for a, _, _, r in _gears(tr)) * (1 + 0.6 * hidden(tr, pos) + 0.6 * crowded(tr, pos))
        if best is None or size < best[0]:
            best = (size, pos)
        found += 1
        if found >= 48:
            break
    return best and best[1]


def phases(tr, pos):
    """Turn of every gear at noon (radians) so that each tooth meets a gap: {(arbor, layer): angle}."""
    out = {}
    for layer, a, za, b, zb in tr["pairs"]:
        b = 0 if b == "hour" else b
        t = math.atan2(pos[b][1] - pos[a][1], pos[b][0] - pos[a][0])
        u = t * za / (2 * math.pi)
        out[(a, layer)] = 0.0
        out[(b, layer)] = t + math.pi - (0.5 - u) * 2 * math.pi / zb
    out[(tr["escape"]["arbor"], tr["escape"]["layer"])] = 0.0
    return out


def speeds(tr):
    """Exact turns an hour, clockwise positive: {arbor or 'hour': fraction}."""
    out = {0: F(1)}
    for _, a, za, b, zb in tr["pairs"]:
        out[b] = -out[a] * za / zb
    return out


def generate(seed, tries=60):
    """One clock: gears, positions, speeds, pendulum. Rolls again (up to tries) when no placement fits."""
    for attempt in range(tries):
        rng = Rng(str(seed), "clockwork", attempt)
        tr = train(rng)
        pos = tr and place(tr, rng)
        if pos:
            break
    else:
        raise ValueError("seed %s gives no clock in %d tries" % (seed, tries))
    sp, turn = speeds(tr), phases(tr, pos)
    gears = [{"arbor": a, "teeth": z, "layer": la, "radius": r, "x": round(pos[a][0], 4), "y": round(pos[a][1], 4),
              "turn": round(turn[(a, la)], 6), "per_hour": str(sp["hour"] if la == 0 and a == 0 else sp[a]),
              "escape": k == len(_gears(tr)) - 1} for k, (a, z, la, r) in enumerate(_gears(tr))]
    swing = tr["swing"]
    ck = {"seed": str(seed), "attempt": attempt, "version": VERSION, "gears": gears,
          "pairs": [[la, a, za, b, zb] for la, a, za, b, zb in tr["pairs"]],
          "arbors": {str(k): [round(v[0], 4), round(v[1], 4)] for k, v in pos.items()},
          "swing_s": str(swing), "beats_per_minute": round(float(120 / swing), 2),
          "pendulum_cm": round(100 * G * (float(swing) / (2 * math.pi)) ** 2, 1)}
    ck["check"] = check(ck)
    return ck


def check(ck):
    """Problems as strings, worked out from the finished clock alone: ratios, direction, distances, teeth, collisions."""
    bad, sp = [], {0: F(1)}
    for _, a, za, b, zb in ck["pairs"]:
        sp[b] = -sp[a] * F(za, zb)
    if sp["hour"] != F(1, 12):
        bad.append("the hour hand makes %s of a turn an hour, not 1/12" % sp["hour"])
    if sp[3] != 60:
        bad.append("the second hand makes %s turns an hour, not 60" % sp[3])
    esc = next(g for g in ck["gears"] if g["escape"])
    if abs(sp[esc["arbor"]]) * esc["teeth"] * F(ck["swing_s"]) != 3600:
        bad.append("the pendulum does not fit the train")
    if not 0.65 <= float(F(ck["swing_s"])) <= 2.45:
        bad.append("a pendulum that swings in %s s" % ck["swing_s"])
    pos = {int(k): v for k, v in ck["arbors"].items()}
    turn = {(g["arbor"], g["layer"]): g["turn"] for g in ck["gears"]}
    for layer, a, za, b, zb in ck["pairs"]:
        b = 0 if b == "hour" else b
        dx, dy = pos[b][0] - pos[a][0], pos[b][1] - pos[a][1]
        if abs(math.hypot(dx, dy) - (za + zb) / 2.0) > 0.001:
            bad.append("arbors %d and %d are not at the distance of their gears" % (a, b))
        t = math.atan2(dy, dx)
        u = (t - turn[(a, layer)]) * za / (2 * math.pi) + (t + math.pi - turn[(b, layer)]) * zb / (2 * math.pi)
        if abs((u % 1) - 0.5) > 0.01:
            bad.append("teeth of arbors %d and %d meet tooth on tooth" % (a, b))
    tr = {"pairs": [tuple(p) for p in ck["pairs"]], "escape": esc}
    return bad + collisions(tr, pos)


# ---------------------------------------------------------------- drawing
def outline(g):
    """Corner points of a gear at rest, tooth 0 pointing along +x."""
    z, r, pts = g["teeth"], g["radius"], []
    p = 2 * math.pi / z
    shape = ((-0.30, -1.25), (-0.13, TOOTH), (0.13, TOOTH), (0.30, -1.25))
    if g["escape"]:
        shape = ((-0.30, -2.2), (0.10, TOOTH + 0.4), (0.16, TOOTH + 0.4), (0.16, -2.2))
        if F(g["per_hour"]) < 0:       # the teeth lean the way the wheel turns
            shape = tuple((-u, d) for u, d in shape[::-1])
    for k in range(z):
        pts += [((r + d) * math.cos((k + u) * p), (r + d) * math.sin((k + u) * p)) for u, d in shape]
    return pts


def windows(g):
    """Openings between spokes for wheels big enough to have them: lists of points."""
    r1, r0 = g["radius"] - 4.0, SHAFT + 2.6
    if r1 - r0 < 3:
        return []
    n = 5 if g["teeth"] > 40 else 4
    out = []
    for k in range(n):
        a0, a1 = 2 * math.pi * k / n, 2 * math.pi * (k + 1) / n
        o = [(r1 * math.cos(t), r1 * math.sin(t)) for t in (a0 + 1.2 / r1 + (a1 - a0 - 2.4 / r1) * i / 12 for i in range(13))]
        w = min(1.2 / r0, (a1 - a0) / 2)
        out.append(o + [(r0 * math.cos(t), r0 * math.sin(t)) for t in (a1 - w - (a1 - a0 - 2 * w) * i / 4 for i in range(5))])
    return out


def anchor(r):
    """The two arms that the pendulum rocks over the escape wheel, around their pivot 5 above the wheel."""
    x, y = (r + 3) * math.sin(0.6), r + 5 - (r + 3) * math.cos(0.6)
    half = [(x + 0.5, y - 0.8), (x - 0.3, y + 0.9), (x - 1.0, y - 0.7)]
    return [(0, -1.6)] + half + [(0, 1.0)] + [(-a, b) for a, b in half[::-1]]


def parts(ck, t=0.0):
    """Everything to draw, back to front, at t seconds after 10:08:00: (kind, colour, list of rings)."""
    start = 10 * 3600 + 8 * 60
    pos, out = {int(k): v for k, v in ck["arbors"].items()}, []
    gold, steel, ink, paper = (196, 148, 62), (150, 156, 164), (36, 34, 38), (238, 234, 222)

    def ring(pts, x, y, a):
        c, s = math.cos(a), math.sin(a)
        return [(x + px * c - py * s, y + px * s + py * c) for px, py in pts]

    def disc(x, y, r, n=48):
        return [(x + r * math.cos(2 * math.pi * i / n), y + r * math.sin(2 * math.pi * i / n)) for i in range(n)]
    esc = next(g for g in ck["gears"] if g["escape"])
    top = max(g["layer"] for g in ck["gears"])
    (px, py), ln = pendulum(F(ck["swing_s"]), esc["x"], esc["y"], esc["radius"])
    swung = 0.16 * math.cos(2 * math.pi * t / float(F(ck["swing_s"])))
    for g in sorted(ck["gears"], key=lambda g: (-g["layer"], -g["radius"])):
        a = g["turn"] + 2 * math.pi * float(F(g["per_hour"])) * t / 3600
        shade = 0.62 + 0.38 * (top - g["layer"]) / max(1, top)
        col = tuple(int(shade * c) for c in (steel if g["escape"] or g["teeth"] < 24 else gold))
        holes = [ring(w, g["x"], g["y"], a) for w in windows(g)]
        out.append(("gear", tuple(c // 3 for c in col), [ring(outline(dict(g, radius=g["radius"] + 0.25)), g["x"], g["y"], a)] + holes))
        out.append(("gear", col, [ring(outline(g), g["x"], g["y"], a)] + holes))
        if g["escape"]:
            out.append(("pendulum", tuple(int(0.8 * c) for c in steel), [ring(anchor(g["radius"]), px, py, -swung)]))
        if g["layer"] == min(h["layer"] for h in ck["gears"] if h["arbor"] == g["arbor"]):
            out.append(("arbor", ink, [disc(g["x"], g["y"], SHAFT, 16)]))
    dial = dial_size([(g["arbor"], g["radius"]) for g in ck["gears"]])
    out.append(("dial", ink, [disc(0, 0, dial + 5.4, 96), disc(0, 0, dial - 0.4, 96)]))
    out.append(("dial", paper, [disc(0, 0, dial + 5, 96), disc(0, 0, dial, 96)]))
    for k in range(60):
        w, l = (0.55, 3.6) if k % 5 == 0 else (0.22, 1.6)
        out.append(("mark", ink, [ring([(dial + 4.6 - l, -w), (dial + 4.6, -w), (dial + 4.6, w), (dial + 4.6 - l, w)], 0, 0, math.pi * k / 30)]))
    sx, sy = pos[3]
    out.append(("dial", ink, [disc(sx, sy, 9.4), disc(sx, sy, 7.0)]))
    out.append(("dial", paper, [disc(sx, sy, 9.0), disc(sx, sy, 7.4)]))
    now = start + t
    for x, y, frac, length, width, col in ((0, 0, now / 43200, dial * 0.60, 1.5, paper), (0, 0, now / 3600, dial * 0.92, 1.0, paper),
                                           (sx, sy, now / 60, 7.8, 0.5, (206, 60, 48))):
        a = 2 * math.pi * (frac % 1) - math.pi / 2
        for grow, c in ((0.45, ink), (0.0, col)):
            w = width + grow
            out.append(("hand", c, [ring([(-3 - grow, -w), (length * 0.8, -w), (length + grow, 0), (length * 0.8, w), (-3 - grow, w)], x, y, a)]))
    out.append(("arbor", ink, [disc(0, 0, 1.6, 16)]))
    ex, ey = px + ln * math.sin(swung), py + ln * math.cos(swung)
    nx, ny = 0.35 * math.cos(swung), -0.35 * math.sin(swung)
    rod = [(px - nx, py - ny), (px + nx, py + ny), (ex + nx, ey + ny), (ex - nx, ey - ny)]
    out[:0] = [("pendulum", steel, [rod]), ("pendulum", tuple(int(0.8 * c) for c in gold), [disc(ex, ey, 4.2)])]
    return out


def bounds(ps):
    xs = [x for _, _, rings in ps for r in rings for x, _ in r]
    ys = [y for _, _, rings in ps for r in rings for _, y in r]
    return min(xs), min(ys), max(xs), max(ys)


def raster(ps, size, bg=(28, 30, 38), box=None):
    """Even-odd scanline fill at twice the size, then averaged down: rows of rgb bytes."""
    x0, y0, x1, y1 = box or bounds(ps)
    n = size * 2
    k = n * 0.94 / max(x1 - x0, y1 - y0)
    ox, oy = (n - k * (x0 + x1)) / 2, (n - k * (y0 + y1)) / 2
    img = [bytearray(bytes(bg) * n) for _ in range(n)]
    for _, col, rings in ps:
        edges = []
        for r in rings:
            q = [(ox + k * x, oy + k * y) for x, y in r]
            edges += [(a, b) if a[1] < b[1] else (b, a) for a, b in zip(q, q[1:] + q[:1]) if a[1] != b[1]]
        if not edges:
            continue
        for y in range(max(0, int(min(a[1] for a, _ in edges))), min(n - 1, int(max(b[1] for _, b in edges))) + 1):
            c = y + 0.5
            xs = sorted(a[0] + (c - a[1]) * (b[0] - a[0]) / (b[1] - a[1]) for a, b in edges if a[1] <= c < b[1])
            for l, r in zip(xs[::2], xs[1::2]):
                i, j = max(0, int(l + 0.5)), min(n, int(r + 0.5))
                if j > i:
                    img[y][3 * i:3 * j] = bytes(col) * (j - i)
    return [bytes((img[2 * y][6 * x + c] + img[2 * y][6 * x + 3 + c] + img[2 * y + 1][6 * x + c] + img[2 * y + 1][6 * x + 3 + c]) // 4
                  for x in range(size) for c in range(3)) for y in range(size)]


def loop(seconds, most):
    """(turns, duration) with duration = turns * seconds as close to whole microseconds as `most` turns allow: browsers
    round a duration to that, and a rounding repeated each turn would let the teeth drift apart."""
    us = F(seconds) * 1000000
    n = min(range(1, most + 1), key=lambda k: (abs(k * us - round(k * us)) / k, k))
    return n, "%d.%06d" % divmod(max(1, round(n * us)), 1000000)


def svg(ck, speed=1):
    """The clock as an SVG that turns by itself; speed 60 = a minute a second."""
    speed = F(str(speed))
    x0, y0, x1, y1 = bounds(parts(ck) + parts(ck, float(F(ck["swing_s"])) / 2))
    hexa = lambda c: "#%02x%02x%02x" % c  # noqa: E731
    path = lambda rings: "".join("M" + "L".join("%.2f %.2f" % p for p in r) + "Z" for r in rings)  # noqa: E731
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="%.1f %.1f %.1f %.1f"><rect x="%.1f" y="%.1f" width="100%%" height="100%%" fill="#1c1e26"/>'
           % (x0 - 4, y0 - 4, x1 - x0 + 8, y1 - y0 + 8, x0 - 4, y0 - 4)]
    gears = sorted(ck["gears"], key=lambda g: (-g["layer"], -g["radius"]))
    pos = ck["arbors"]
    esc = next(g for g in gears if g["escape"])
    spins = [(g["x"], g["y"], F(g["per_hour"])) for g in gears for _ in (0, 1)]
    hands = [(0, 0, F(1, 12))] * 2 + [(0, 0, F(1))] * 2 + [(pos["3"][0], pos["3"][1], F(60))] * 2
    for kind, col, rings in parts(ck):
        move = ""
        if kind in ("gear", "hand"):
            x, y, v = (spins if kind == "gear" else hands).pop(0)
            n, dur = loop(3600 / abs(v) / speed, 200)
            move = ('<animateTransform attributeName="transform" type="rotate" from="0 %.4f %.4f" to="%d %.4f %.4f" dur="%ss" repeatCount="indefinite"/>'
                    % (x, y, 360 * n if v > 0 else -360 * n, x, y, dur))
        elif kind == "pendulum":
            (x, y), _ = pendulum(F(ck["swing_s"]), esc["x"], esc["y"], esc["radius"])
            n, dur = loop(F(ck["swing_s"]) / speed, 30)
            rest, far = "0 %.4f %.4f" % (x, y), "%.3f %.4f %.4f" % (2 * math.degrees(0.16), x, y)
            move = ('<animateTransform attributeName="transform" type="rotate" values="%s" keyTimes="%s" calcMode="spline" keySplines="%s" dur="%ss" repeatCount="indefinite"/>'
                    % (";".join([rest, far] * n + [rest]), ";".join("%.7g" % (k / (2.0 * n)) for k in range(2 * n + 1)),
                       ";".join(["0.37 0 0.63 1"] * (2 * n)), dur))
        out.append('<path fill="%s" fill-rule="evenodd" d="%s">%s</path>' % (hexa(col), path(rings), move))
    return "".join(out) + "</svg>\n"


def describe(ck):
    p = ck["pairs"]
    return "hour 12 = %d/%d x %d/%d, second 60 = %d/%d x %d/%d, escape wheel %d teeth, pendulum %.1f cm at %.2f beats a minute" % (
        p[0][4], p[0][2], p[1][4], p[1][2], p[2][2], p[2][4], p[3][2], p[3][4],
        next(g["teeth"] for g in ck["gears"] if g["escape"]), ck["pendulum_cm"], ck["beats_per_minute"])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("gen", "sheet", "range"):
        s = sub.add_parser(name)
        s.add_argument("--seed", default="1")
        if name != "range":
            s.add_argument("--png")
            s.add_argument("--size", type=int, default=720 if name == "gen" else 300, help="pixels a side for one clock")
        if name == "gen":
            s.add_argument("--svg", help="a clock that turns by itself in any browser")
            s.add_argument("--speed", type=float, default=1.0, help="60 = one minute passes each second")
            s.add_argument("--json", action="store_true")
        elif name == "sheet":
            s.add_argument("--count", type=int, default=9)
        else:
            s.add_argument("--seeds", type=int, default=50)
    a = ap.parse_args(argv)
    count = 1 if a.cmd == "gen" else a.count if a.cmd == "sheet" else a.seeds
    if not 1 <= count <= 1000:
        ap.error("--count and --seeds go from 1 to 1000")
    if a.cmd != "range" and not 32 <= a.size <= 2000:
        ap.error("--size goes from 32 to 2000")
    if a.cmd == "gen" and not 0.01 <= a.speed <= 3600:
        ap.error("--speed goes from 0.01 to 3600")
    try:
        cks = [generate(a.seed if a.cmd == "gen" else "%s-%d" % (a.seed, i + 1)) for i in range(count)]
        if a.cmd != "range" and a.png:
            cols = min(count, max(1, math.ceil(math.sqrt(count))))
            tiles = [raster(parts(c), a.size) for c in cks]
            blank = [bytes((28, 30, 38)) * a.size] * a.size
            tiles += [blank] * (-count % cols)
            write_png(a.png, cols * a.size, len(tiles) // cols * a.size,
                      [b"".join(t[y] for t in tiles[r:r + cols]) for r in range(0, len(tiles), cols) for y in range(a.size)], rgb=True)
        if a.cmd == "gen" and a.svg:
            with open(a.svg, "w", encoding="utf-8", newline="\n") as f:
                f.write(svg(cks[0], a.speed))
    except (ValueError, OSError) as e:
        print("clockwork: %s" % e, file=sys.stderr)
        return 2
    fails = sum(bool(c["check"]) for c in cks)
    if a.cmd == "gen":
        print(json.dumps(cks[0]) if a.json else describe(cks[0]) + ", check: " + ("; ".join(cks[0]["check"]) or "ok"))
    elif a.cmd == "sheet":
        print("%d clocks, %d check failures%s" % (count, fails, (", png " + a.png) if a.png else ""))
    else:
        cm = sorted(c["pendulum_cm"] for c in cks)
        print(json.dumps({"seeds": count, "check_failures": fails, "distinct": len({json.dumps(c["pairs"]) for c in cks}),
                          "pendulum_cm_p10": cm[count // 10], "pendulum_cm_p50": cm[count // 2],
                          "pendulum_cm_p90": cm[9 * count // 10], "rerolls": sum(c["attempt"] for c in cks)}))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
