#!/usr/bin/env python3
# harvestwright: bsky-ca-critter https://bsky.app/profile/badpantssituation.bsky.social/post/3mbym5dk5c22t tier - 2026-12-31
"""critter.py: seeded creatures grown by a cellular automaton, with an idle loop, for procwright (standard library only).

Provenance: written fresh for procwright (2026-12-31) from a short description by @badpantssituation, who credits
Reddit user Deep-Fold: a mirrored automaton under the rule B3/S45678 (born on 3 neighbours, alive on 4 or more),
its generations played as animation so that the edge ripples, colours by Voronoi cells. No code was read or taken.

  1. Noise on the left half, denser near the middle, is mirrored and run under the rule until it has settled
     into a body with a restless edge. The largest piece stays; holes are closed unless every frame has them.
  2. The next generations are the frames. Played forward and back they close into a loop.
  3. Voronoi cells give each region its hue, distance from the edge its tone. Both are fixed over the loop, so only
     the edge moves. Eyes sit where every frame has solid body.

Commands:
  gen     one creature (--out strip.png and --still one.png at 1x, --anim loop.png as animated PNG, --png view.png, --json)
  sheet   first frames of N creatures, seeds <seed>-1..N (--png)
  range   stats over many seeds (check failures, distinct, share of the body that moves)
Every creature is checked: mirrored, one piece and closed outline in every frame, a size band, no hole that
opens or closes, no colour that changes under a still pixel, an edge that moves in every step but not too much.
"""
import argparse, colorsys, json, os, struct, sys, zlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pcg import Rng, life_rule, life_step  # noqa: E402
from breed import N4, _depth, _pieces, sheet_png, write_rgba  # noqa: E402

VERSION = "0.1.0"
RULE = "B3/S45678"
FILL = (0.16, 0.62)   # share of the canvas that is body
MOVE = (0.01, 0.12)   # share of the body that changes from one frame to the next


def _largest4(cells):
    left, best = set(cells), []
    for s in sorted(cells):
        if s in left:
            left.discard(s)
            comp, stack = [s], [s]
            while stack:
                x, y = stack.pop()
                for i, j in N4:
                    q = (x + i, y + j)
                    if q in left:
                        left.discard(q)
                        comp.append(q)
                        stack.append(q)
            if len(comp) > len(best):
                best = comp
    return set(best)


def _holes(cells, w, h):
    """Enclosed empty areas, as sets of cells."""
    empty, out = {(x, y) for x in range(-1, w + 1) for y in range(-1, h + 1)} - cells, []
    while empty:
        hole = _largest4(empty)
        empty -= hole
        if (-1, -1) not in hole:
            out.append(hole)
    return out


def _close(cells, w, h, most):
    """Fill holes of up to `most` cells."""
    return cells.union(*[hole for hole in _holes(cells, w, h) if len(hole) <= most])


def _calm(bodies, size):
    """Fill every hole that is not a hole in all frames, so that nothing opens and closes inside the body."""
    holes = [set().union(*_holes(b, size, size)) for b in bodies]
    still = set.intersection(*holes)
    return [b | (h - still) for b, h in zip(bodies, holes)]


def _shape(g, w, h):
    return _close(_largest4({(x, y) for y in range(h) for x in range(w) if g[y][x]}), w, h, 3)


def _grow(rng, size, frames, last=40):
    """Bodies of the first `frames` generations in a row that move a little but not much; None when none do."""
    n, half = size, size // 2
    mid = 0.42 + 0.16 * rng.unit()
    tall, wide = 0.40 + 0.08 * rng.unit(), 0.34 + 0.14 * rng.unit()
    fill = 0.50 + 0.12 * rng.unit()
    g, room = [[0] * n for _ in range(n)], [[False] * n for _ in range(n)]
    for y in range(n):
        for x in range(half):
            dx, dy = (half - 0.5 - x) / (wide * n), (y - mid * n) / (tall * n)
            d = dx * dx + dy * dy
            v = rng.unit() < fill * (1.25 - 0.5 * d)
            if 2 <= x and 2 <= y < n - 2 and d < 1.3:
                room[y][x] = room[y][n - 1 - x] = True
                if d < 1 and v:
                    g[y][x] = g[y][n - 1 - x] = 1
    rule, out = life_rule(RULE), []
    for k in range(last):
        if k >= 5:
            out.append(_shape(g, n, n))
            if len(out) > 1 and not MOVE[0] <= _moved(out[-2], out[-1]) <= MOVE[1]:
                out = out[-1:]
            if not FILL[0] <= len(out[-1]) / float(n * n) <= FILL[1]:
                out = []
            if len(out) == frames:
                return out
        g = [[v if room[y][x] else 0 for x, v in enumerate(r)] for y, r in enumerate(life_step(g, rule))]
    return None


def _moved(a, b):
    return len(a ^ b) / float(max(1, len(a | b)))


def _paint(rng, size, solid, everything):
    """One colour for every cell that is ever body, mirrored: hue by Voronoi cell, tone by depth in the solid part."""
    base = rng.unit()
    hues = [base, base + 0.08 + 0.08 * rng.unit(), base + 0.42 + 0.16 * rng.unit()]
    sat = 0.45 + 0.35 * rng.unit()
    spots = [(rng.unit() * size / 2, rng.unit() * size, hues[(0, 1, 0, 2, 1)[k]]) for k in range(5)]
    depth, tones = _depth(solid), {}
    for x, y in everything:
        mx = min(x, size - 1 - x)
        hue = min(spots, key=lambda s: (s[0] - mx) ** 2 + (s[1] - y) ** 2)[2]
        lv = min(3, depth.get((x, y), 0))
        key = (hue, lv)
        if key not in tones:
            rgb = colorsys.hls_to_rgb(hue % 1.0, (0.36, 0.46, 0.57, 0.68)[lv], sat)
            tones[key] = tuple(int(round(255 * v)) for v in rgb)
        tones[(x, y)] = tones[key]
    line = colorsys.hls_to_rgb(base % 1.0, 0.09, 0.4)
    return tones, tuple(int(round(255 * v)) for v in line)


def _eyes(solid, size):
    """Top left cell of the left eye (2x2), high up and inside every frame with a cell of body round it; or None."""
    best = None
    for x in range(1, size // 2 - 2):
        for y in range(1, size - 3):
            if all((x + i, y + j) in solid for i in range(-1, 3) for j in range(-1, 3)):
                cost = (y * 2 + abs(size // 2 - 4 - x) * 3, x, y)
                if best is None or cost < best:
                    best = cost
    return best and best[1:]


def generate(seed, size=24, frames=4, eyes=True, tries=100):
    """One creature: {"loop": frames as rows of rgb or None, ...}. Rerolls (up to tries) until it passes check."""
    if size % 2 or not 16 <= size <= 64:
        raise ValueError("--size is an even number from 16 to 64")
    if not 2 <= frames <= 12:
        raise ValueError("--frames goes from 2 to 12")
    cr = None
    for attempt in range(tries):
        rng = Rng(str(seed), "critter", size, attempt)
        bodies = _grow(rng, size, frames)
        if bodies is None:
            continue
        bodies = _calm(bodies, size)
        solid, ever = set.intersection(*bodies), set.union(*bodies)
        cr = {"seed": str(seed), "size": size, "attempt": attempt, "version": VERSION, "eyes": None}
        tones, line = _paint(Rng(str(seed), "critter-col"), size, solid, ever)
        at = _eyes(solid, size) if eyes else None
        if at:
            cr["eyes"] = list(at)
            for i, j in ((0, 0), (1, 0), (0, 1), (1, 1)):
                for x in (at[0] + i, size - 1 - at[0] - i):
                    tones[(x, at[1] + j)] = line if (i, j) == (1, 1) else (245, 245, 240)
        pics = []
        for body in bodies:
            pix = [[tones[(x, y)] if (x, y) in body else None for x in range(size)] for y in range(size)]
            for x, y in body:
                for i, j in N4:
                    if (x + i, y + j) not in body:
                        pix[y + j][x + i] = line
            pics.append(pix)
        cr["loop"] = pics + pics[-2:0:-1]
        cr["bodies"] = [len(b) for b in bodies]
        cr["moves"] = [round(_moved(a, b), 3) for a, b in zip(bodies, bodies[1:])]
        cr["check"] = check(cr, bodies, solid) + (["no room for eyes"] if eyes and not at else [])
        if not cr["check"]:
            return cr
    if cr is None:
        raise ValueError("seed %s gives no creature at --size %d --frames %d; take another seed" % (seed, size, frames))
    return cr


def check(cr, bodies, solid):
    """Problems as strings; [] for a creature that is whole, mirrored, outlined and alive in every frame."""
    size, bad = cr["size"], []
    for k, (body, pix) in enumerate(zip(bodies, cr["loop"])):
        if not FILL[0] <= len(body) / float(size * size) <= FILL[1]:
            bad.append("frame %d fills %.2f of the canvas" % (k, len(body) / float(size * size)))
        if any(r != r[::-1] for r in pix):
            bad.append("frame %d is not mirrored" % k)
        drawn = {(x, y) for y, r in enumerate(pix) for x, c in enumerate(r) if c is not None}
        if len(_pieces(drawn)) != 1:
            bad.append("frame %d is not one piece" % k)
        if any((x + i, y + j) not in drawn for x, y in body for i, j in N4):
            bad.append("frame %d has an open outline" % k)
    if len({frozenset().union(*_holes(b, size, size)) for b in bodies}) > 1:
        bad.append("a hole opens or closes inside")
    if any(_moved(a, b) < MOVE[0] for a, b in zip(bodies, bodies[1:])):
        bad.append("a step without motion")
    if any(_moved(a, b) > MOVE[1] for a, b in zip(bodies, bodies[1:])):
        bad.append("a step that changes %.0f%% of the body" % (100 * max(cr["moves"])))
    loop = cr["loop"]
    core = [p for p in solid if all((p[0] + i, p[1] + j) in solid for i, j in N4)]
    if any(f[y][x] != loop[0][y][x] for f in loop for x, y in core):
        bad.append("a still pixel changes colour")
    return bad


# ---------------------------------------------------------------- out
def write_apng(path, frames, ms=140, scale=1):
    """An animated PNG that loops for ever; viewers without support show the first frame."""
    w, h = len(frames[0][0]) * scale, len(frames[0]) * scale

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)
    out, seq = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)), 0
    out += chunk(b"acTL", struct.pack(">II", len(frames), 0))
    for k, pix in enumerate(frames):
        out += chunk(b"fcTL", struct.pack(">IIIIIHHBB", seq, w, h, 0, 0, ms, 1000, 0, 0))
        seq += 1
        raw = b"".join((b"\x00" + b"".join((bytes(c) + b"\xff" if c else b"\x00" * 4) * scale for c in r)) * scale for r in pix)
        if k == 0:
            out += chunk(b"IDAT", zlib.compress(raw, 9))
        else:
            out += chunk(b"fdAT", struct.pack(">I", seq) + zlib.compress(raw, 9))
            seq += 1
    with open(path, "wb") as f:
        f.write(out + chunk(b"IEND", b""))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("gen", "sheet", "range"):
        s = sub.add_parser(name)
        s.add_argument("--seed", default="1")
        s.add_argument("--size", type=int, default=24, help="canvas side, even, 16 to 64 (default 24)")
        s.add_argument("--frames", type=int, default=4, help="generations used; the loop has 2 x N - 2 frames (default 4)")
        s.add_argument("--no-eyes", action="store_true")
        if name != "range":
            s.add_argument("--png", help="picture on a dark ground, scaled")
            s.add_argument("--scale", type=int, default=8)
        if name == "gen":
            s.add_argument("--out", help="the loop as a strip at its own size, with transparency")
            s.add_argument("--still", help="the first frame alone at its own size, a parent for breed.py")
            s.add_argument("--anim", help="the loop as an animated PNG, scaled")
            s.add_argument("--ms", type=int, default=140, help="milliseconds a frame")
            s.add_argument("--json", action="store_true")
        elif name == "sheet":
            s.add_argument("--count", type=int, default=12)
        else:
            s.add_argument("--seeds", type=int, default=50)
    a = ap.parse_args(argv)
    count = 1 if a.cmd == "gen" else a.count if a.cmd == "sheet" else a.seeds
    if count < 1:
        ap.error("--count and --seeds start at 1")
    if a.cmd != "range" and not 1 <= a.scale <= 64:
        ap.error("--scale goes from 1 to 64")
    if a.cmd == "gen" and not 1 <= a.ms <= 65535:
        ap.error("--ms goes from 1 to 65535")
    try:
        crs = [generate(a.seed if a.cmd == "gen" else "%s-%d" % (a.seed, i + 1), a.size, a.frames, not a.no_eyes)
               for i in range(count)]
        if a.cmd != "range" and a.png:
            sheet_png(crs[0]["loop"] if a.cmd == "gen" else [c["loop"][0] for c in crs], a.png, scale=a.scale)
        if a.cmd == "gen" and a.out:
            write_rgba(a.out, [[c for f in crs[0]["loop"] for c in f[y]] for y in range(a.size)])
        if a.cmd == "gen" and a.still:
            write_rgba(a.still, crs[0]["loop"][0])
        if a.cmd == "gen" and a.anim:
            write_apng(a.anim, crs[0]["loop"], a.ms, a.scale)
    except (ValueError, OSError) as e:
        print("critter: %s" % e, file=sys.stderr)
        return 2
    fails = sum(bool(c["check"]) for c in crs)
    if a.cmd == "gen":
        c = crs[0]
        print(json.dumps(c) if a.json else "%dx%d, %d frames, body %s cells, moves %s, attempt %d, check: %s" % (
            a.size, a.size, len(c["loop"]), "/".join(map(str, c["bodies"])),
            "/".join("%.0f%%" % (100 * m) for m in c["moves"]), c["attempt"], "; ".join(c["check"]) or "ok"))
    elif a.cmd == "sheet":
        print("%d creatures, %d check failures%s" % (count, fails, (", png " + a.png) if a.png else ""))
    else:
        mv = sorted(m for c in crs for m in c["moves"])
        print(json.dumps({"seeds": count, "check_failures": fails, "distinct": len({json.dumps(c["loop"][0]) for c in crs}),
                          "move_p10": mv[len(mv) // 10], "move_p50": mv[len(mv) // 2], "move_p90": mv[9 * len(mv) // 10],
                          "rerolls": sum(c["attempt"] for c in crs)}))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
