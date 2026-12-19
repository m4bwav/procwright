#!/usr/bin/env python3
"""pcg.py: procwright's standard-library procedural generation toolkit.

Every generator is seeded and deterministic: the same command, seed and version
give byte-identical output on every OS and Python 3.9+. Integer decisions,
stable hashes (blake2b), no built-in hash(), no global random.

Commands (run `pcg.py <cmd> -h`):
  seed      derive a stable sub-seed from a master seed and labels
  noise     value/perlin noise, fBm, ridged, domain warp -> PNG/PGM + stats
  poisson   Bridson Poisson-disc points -> JSON, with a spacing check
  cave      cellular-automata cave grid
  bsp       BSP rooms-and-corridors dungeon grid
  walk      drunkard-walk grid
  wfc       simple tiled wave function collapse from a JSON tileset
  lsys      expand an L-system; optional turtle SVG
  grammar   expand a Tracery-style JSON grammar
  markov    names from a word list (order-n Markov) with a novelty filter
  connect   connectivity and start-exit path check on a grid file
  range     expressive range: metrics over many seeds -> CSV + histograms
  sheet     contact sheet PNG of a grid generator over many seeds
  determinism  run a pcg.py command twice and compare output hashes
"""
import argparse
import collections
import hashlib
import json
import math
import os
import struct
import subprocess
import sys
import zlib

VERSION = "0.1.0"


# ---------------------------------------------------------------- seeds / rng
def seed_int(*parts):
    """Stable 64-bit seed from any labels (str/int). Never uses hash()."""
    text = "\x1f".join(str(p) for p in parts)
    return int.from_bytes(hashlib.blake2b(text.encode("utf-8"), digest_size=8).digest(), "little")


MASK64 = (1 << 64) - 1


class Rng:
    """SplitMix64: tiny, fast, specified exactly, identical on every platform."""

    def __init__(self, *parts):
        self.s = seed_int(*parts) if not (len(parts) == 1 and isinstance(parts[0], int)) else parts[0] & MASK64

    def next64(self):
        self.s = (self.s + 0x9E3779B97F4A7C15) & MASK64
        z = self.s
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
        return z ^ (z >> 31)

    def below(self, n):
        """Unbiased integer in [0, n)."""
        if n <= 0:
            raise ValueError("n must be positive")
        limit = (1 << 64) - ((1 << 64) % n)
        while True:
            r = self.next64()
            if r < limit:
                return r % n

    def range(self, lo, hi):
        return lo + self.below(hi - lo + 1)

    def chance(self, num, den):
        return self.below(den) < num

    def unit(self):
        return (self.next64() >> 11) / float(1 << 53)

    def pick(self, seq):
        return seq[self.below(len(seq))]

    def weighted(self, weights):
        total = sum(weights)
        r = self.below(total)
        for i, w in enumerate(weights):
            if r < w:
                return i
            r -= w
        return len(weights) - 1

    def shuffle(self, seq):
        seq = list(seq)
        for i in range(len(seq) - 1, 0, -1):
            j = self.below(i + 1)
            seq[i], seq[j] = seq[j], seq[i]
        return seq


def hash2(seed, x, y):
    """Per-coordinate hash in [0,1): order-independent, for infinite/chunked worlds."""
    h = seed_int(seed, x, y)
    return (h >> 11) / float(1 << 53)


# ---------------------------------------------------------------- image out
def write_png(path, w, h, rows, rgb=False):
    """rows: list of bytes-like rows (grey: w bytes, rgb: 3w bytes)."""
    raw = b"".join(b"\x00" + bytes(r) for r in rows)

    def chunk(tag, data):
        c = tag + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2 if rgb else 0, 0, 0, 0)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


# ---------------------------------------------------------------- noise
def _fade(t):
    return t * t * t * (t * (t * 6 - 15) + 10)


def _lerp(a, b, t):
    return a + (b - a) * t


_GRADS = [(math.cos(2 * math.pi * k / 16), math.sin(2 * math.pi * k / 16)) for k in range(16)]


def _grad(seed, ix, iy):
    return _GRADS[seed_int(seed, ix, iy) & 15]


def perlin(seed, x, y):
    """2D gradient noise, roughly in [-0.7, 0.7]; 16 gradients avoid axis artefacts."""
    x0, y0 = math.floor(x), math.floor(y)
    fx, fy = x - x0, y - y0
    out = []
    for dy in (0, 1):
        for dx in (0, 1):
            gx, gy = _grad(seed, x0 + dx, y0 + dy)
            out.append(gx * (fx - dx) + gy * (fy - dy))
    u, v = _fade(fx), _fade(fy)
    return _lerp(_lerp(out[0], out[1], u), _lerp(out[2], out[3], u), v)


def value_noise(seed, x, y):
    x0, y0 = math.floor(x), math.floor(y)
    fx, fy = _fade(x - x0), _fade(y - y0)
    c = [hash2(seed, x0 + dx, y0 + dy) * 2 - 1 for dy in (0, 1) for dx in (0, 1)]
    return _lerp(_lerp(c[0], c[1], fx), _lerp(c[2], c[3], fx), fy)


def fbm(fn, seed, x, y, octaves=5, lacunarity=2.0, gain=0.5, ridged=False):
    amp, freq, total, norm = 1.0, 1.0, 0.0, 0.0
    for o in range(octaves):
        n = fn(seed_int(seed, "oct", o), x * freq, y * freq)
        if ridged:
            n = 1 - abs(n) * 1.4
            n = n * n
        total += n * amp
        norm += amp
        amp *= gain
        freq *= lacunarity
    return total / norm


def noise_field(args):
    fn = perlin if args.kind == "perlin" else value_noise
    vals = []
    for j in range(args.height):
        row = []
        for i in range(args.width):
            x, y = i * args.scale, j * args.scale
            if args.warp:
                wx = fbm(fn, seed_int(args.seed, "warpx"), x, y, 3)
                wy = fbm(fn, seed_int(args.seed, "warpy"), x + 5.2, y + 1.3, 3)
                x, y = x + args.warp * wx, y + args.warp * wy
            row.append(fbm(fn, args.seed, x, y, args.octaves, args.lacunarity, args.gain, args.ridged))
        vals.append(row)
    flat = [v for r in vals for v in r]
    lo, hi = min(flat), max(flat)
    mean = sum(flat) / len(flat)
    span = (hi - lo) or 1.0
    rows = [bytes(int(round((v - lo) / span * 255)) for v in r) for r in vals]
    if args.out:
        write_png(args.out, args.width, args.height, rows)
    stats = {"min": round(lo, 6), "max": round(hi, 6), "mean": round(mean, 6),
             "note": "PNG is min-max normalised; raw range shown here. Do not assume noise spans [-1,1]."}
    print(json.dumps(stats))


# ---------------------------------------------------------------- poisson
def poisson(seed, w, h, r, k=30):
    """Bridson 2007. Returns points with pairwise distance >= r."""
    rng = Rng(seed, "poisson")
    cell = r / math.sqrt(2)
    gw, gh = int(math.ceil(w / cell)), int(math.ceil(h / cell))
    grid = [[-1] * gw for _ in range(gh)]
    pts, active = [], []

    def add(p):
        pts.append(p)
        active.append(len(pts) - 1)
        grid[int(p[1] / cell)][int(p[0] / cell)] = len(pts) - 1

    add((rng.unit() * w, rng.unit() * h))
    while active:
        ai = rng.below(len(active))
        px, py = pts[active[ai]]
        for _ in range(k):
            ang = rng.unit() * 2 * math.pi
            rad = r * (1 + rng.unit())
            q = (px + rad * math.cos(ang), py + rad * math.sin(ang))
            if not (0 <= q[0] < w and 0 <= q[1] < h):
                continue
            gx, gy = int(q[0] / cell), int(q[1] / cell)
            ok = True
            for yy in range(max(0, gy - 2), min(gh, gy + 3)):
                for xx in range(max(0, gx - 2), min(gw, gx + 3)):
                    idx = grid[yy][xx]
                    if idx >= 0 and (pts[idx][0] - q[0]) ** 2 + (pts[idx][1] - q[1]) ** 2 < r * r:
                        ok = False
                        break
                if not ok:
                    break
            if ok:
                add(q)
                break
        else:
            active.pop(ai)
    return [(round(x, 4), round(y, 4)) for x, y in pts]


def min_spacing(pts):
    best = float("inf")
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            d = math.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1])
            best = min(best, d)
    return best


# ---------------------------------------------------------------- grids
WALL, FLOOR = "#", "."


def cave(seed, w, h, fill=45, steps=5):
    rng = Rng(seed, "cave")
    g = [[WALL if (x in (0, w - 1) or y in (0, h - 1) or rng.below(100) < fill) else FLOOR
          for x in range(w)] for y in range(h)]
    for _ in range(steps):
        n = [row[:] for row in g]
        for y in range(1, h - 1):
            for x in range(1, w - 1):
                walls = sum(g[y + dy][x + dx] == WALL for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dx or dy)
                if walls >= 5:
                    n[y][x] = WALL
                elif walls <= 3:
                    n[y][x] = FLOOR
        g = n
    regions = flood_regions(g)
    if regions:
        keep = max(regions, key=len)
        keep_set = set(keep)
        g = [[FLOOR if (x, y) in keep_set else WALL for x in range(w)] for y in range(h)]
    return ["".join(r) for r in g]


def bsp(seed, w, h, min_leaf=8):
    rng = Rng(seed, "bsp")
    g = [[WALL] * w for _ in range(h)]
    leaves = []

    def split(x, y, ww, hh, depth):
        can_h = hh >= 2 * min_leaf
        can_v = ww >= 2 * min_leaf
        if depth > 6 or not (can_h or can_v):
            leaves.append((x, y, ww, hh))
            return
        horiz = can_h and (not can_v or (hh > ww) or (hh == ww and rng.chance(1, 2)))
        if horiz:
            cut = rng.range(min_leaf, hh - min_leaf)
            split(x, y, ww, cut, depth + 1)
            split(x, y + cut, ww, hh - cut, depth + 1)
        else:
            cut = rng.range(min_leaf, ww - min_leaf)
            split(x, y, cut, hh, depth + 1)
            split(x + cut, y, ww - cut, hh, depth + 1)

    split(0, 0, w, h, 0)
    centres = []
    for (x, y, ww, hh) in leaves:
        rw, rh = rng.range(3, max(3, ww - 3)), rng.range(3, max(3, hh - 3))
        rx, ry = x + rng.range(1, max(1, ww - rw - 1)), y + rng.range(1, max(1, hh - rh - 1))
        for yy in range(ry, min(h - 1, ry + rh)):
            for xx in range(rx, min(w - 1, rx + rw)):
                g[yy][xx] = FLOOR
        centres.append((min(w - 2, rx + rw // 2), min(h - 2, ry + rh // 2)))
    for (ax, ay), (bx, by) in zip(centres, centres[1:]):
        for xx in range(min(ax, bx), max(ax, bx) + 1):
            g[ay][xx] = FLOOR
        for yy in range(min(ay, by), max(ay, by) + 1):
            g[yy][bx] = FLOOR
    return ["".join(r) for r in g]


def walk(seed, w, h, share=40):
    rng = Rng(seed, "walk")
    g = [[WALL] * w for _ in range(h)]
    x, y = w // 2, h // 2
    target = (w - 2) * (h - 2) * share // 100
    dug = 0
    steps = 0
    while dug < target and steps < w * h * 50:
        if g[y][x] == WALL:
            g[y][x] = FLOOR
            dug += 1
        dx, dy = rng.pick([(1, 0), (-1, 0), (0, 1), (0, -1)])
        x = min(w - 2, max(1, x + dx))
        y = min(h - 2, max(1, y + dy))
        steps += 1
    return ["".join(r) for r in g]


def flood_regions(g):
    h, w = len(g), len(g[0])
    seen, regions = set(), []
    for y in range(h):
        for x in range(w):
            if g[y][x] != WALL and (x, y) not in seen:
                q, reg = collections.deque([(x, y)]), []
                seen.add((x, y))
                while q:
                    cx, cy = q.popleft()
                    reg.append((cx, cy))
                    for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                        if 0 <= nx < w and 0 <= ny < h and g[ny][nx] != WALL and (nx, ny) not in seen:
                            seen.add((nx, ny))
                            q.append((nx, ny))
                regions.append(reg)
    return regions


def bfs_path(g, start, goal):
    h, w = len(g), len(g[0])
    q, dist = collections.deque([start]), {start: 0}
    while q:
        c = q.popleft()
        if c == goal:
            return dist[c]
        for n in ((c[0] + 1, c[1]), (c[0] - 1, c[1]), (c[0], c[1] + 1), (c[0], c[1] - 1)):
            if 0 <= n[0] < w and 0 <= n[1] < h and g[n[1]][n[0]] != WALL and n not in dist:
                dist[n] = dist[c] + 1
                q.append(n)
    return None


def grid_metrics(g):
    cells = sum(len(r) for r in g)
    floor = sum(r.count(FLOOR) + sum(ch not in (WALL, FLOOR) for ch in r) for r in g)
    regions = flood_regions(g)
    largest = max((len(r) for r in regions), default=0)
    m = {"floor_share": round(floor / cells, 4), "regions": len(regions),
         "largest_share": round(largest / floor, 4) if floor else 0.0}
    if regions:
        reg = max(regions, key=len)
        a = min(reg)
        far = max(reg, key=lambda p: abs(p[0] - a[0]) + abs(p[1] - a[1]))
        m["span_path"] = bfs_path(g, a, far)
    return m


GENERATORS = {
    "cave": lambda s, w, h: cave(s, w, h),
    "bsp": lambda s, w, h: bsp(s, w, h),
    "walk": lambda s, w, h: walk(s, w, h),
}


# ---------------------------------------------------------------- wfc
def wfc(seed, tileset, w, h, restarts=20):
    """Simple tiled model. tileset: {"tiles": {"name": weight}, "adj": {"name": {"R":[..],"D":[..]}}}
    R = tiles allowed to the right, D = tiles allowed below. L/U are derived."""
    tiles = list(tileset["tiles"])
    weights = [tileset["tiles"][t] for t in tiles]
    idx = {t: i for i, t in enumerate(tiles)}
    n = len(tiles)
    allow = {d: [set() for _ in range(n)] for d in "RLDU"}
    for t, rules in tileset["adj"].items():
        for d, opp in (("R", "L"), ("D", "U")):
            for o in rules.get(d, []):
                allow[d][idx[t]].add(idx[o])
                allow[opp][idx[o]].add(idx[t])
    for attempt in range(restarts):
        rng = Rng(seed, "wfc", attempt)
        cells = [set(range(n)) for _ in range(w * h)]
        ok = True
        while True:
            best, best_e = None, None
            for i, c in enumerate(cells):
                if len(c) > 1:
                    tw = sum(weights[t] for t in c)
                    e = math.log(tw) - sum(weights[t] * math.log(weights[t]) for t in c) / tw
                    e = round(e, 9) * 1_000_000 + rng.below(1000)  # tie-break, deterministic
                    if best_e is None or e < best_e:
                        best, best_e = i, e
            if best is None:
                break
            opts = sorted(cells[best])
            cells[best] = {opts[rng.weighted([weights[t] for t in opts])]}
            stack = [best]
            while stack and ok:
                i = stack.pop()
                x, y = i % w, i // w
                for d, nx, ny in (("R", x + 1, y), ("L", x - 1, y), ("D", x, y + 1), ("U", x, y - 1)):
                    if not (0 <= nx < w and 0 <= ny < h):
                        continue
                    j = ny * w + nx
                    possible = set()
                    for t in cells[i]:
                        possible |= allow[d][t]
                    new = cells[j] & possible
                    if not new:
                        ok = False
                        break
                    if new != cells[j]:
                        cells[j] = new
                        stack.append(j)
            if not ok:
                break
        if ok:
            return [[tiles[next(iter(cells[y * w + x]))] for x in range(w)] for y in range(h)], attempt
    return None, restarts


# ---------------------------------------------------------------- lsystem
def lsys(axiom, rules, n, seed=None):
    """rules: {"F": "F+F"} or stochastic {"F": [["F+F", 2], ["F-F", 1]]}."""
    rng = Rng(seed, "lsys") if seed is not None else None
    s = axiom
    for _ in range(n):
        out = []
        for ch in s:
            r = rules.get(ch)
            if r is None:
                out.append(ch)
            elif isinstance(r, str):
                out.append(r)
            else:
                if rng is None:
                    raise ValueError("stochastic rules need --seed")
                out.append(r[rng.weighted([int(x[1]) for x in r])][0])
        s = "".join(out)
        if len(s) > 2_000_000:
            raise ValueError("expansion over 2M symbols; lower n")
    return s


def turtle_svg(s, angle, step=5.0):
    x, y, a = 0.0, 0.0, -90.0
    stack, segs = [], []
    for ch in s:
        if ch in "FG":
            nx, ny = x + step * math.cos(math.radians(a)), y + step * math.sin(math.radians(a))
            segs.append((x, y, nx, ny))
            x, y = nx, ny
        elif ch == "f":
            x, y = x + step * math.cos(math.radians(a)), y + step * math.sin(math.radians(a))
        elif ch == "+":
            a += angle
        elif ch == "-":
            a -= angle
        elif ch == "[":
            stack.append((x, y, a))
        elif ch == "]":
            x, y, a = stack.pop()
    if not segs:
        return '<svg xmlns="http://www.w3.org/2000/svg"/>'
    xs = [p for s_ in segs for p in (s_[0], s_[2])]
    ys = [p for s_ in segs for p in (s_[1], s_[3])]
    minx, miny = min(xs) - step, min(ys) - step
    vw, vh = max(xs) - minx + step, max(ys) - miny + step
    lines = "".join('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f"/>' % s_ for s_ in segs)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="%.2f %.2f %.2f %.2f">'
            '<g stroke="#2d5016" stroke-width="%.2f" stroke-linecap="round">%s</g></svg>'
            % (minx, miny, vw, vh, step / 4, lines))


# ---------------------------------------------------------------- grammar / markov
def expand(grammar, symbol, rng, depth=0):
    if depth > 40:
        raise ValueError("grammar recursion over 40 levels at #%s#" % symbol)
    opts = grammar[symbol]
    if isinstance(opts, str):
        opts = [opts]
    text = rng.pick(opts)
    out, i = [], 0
    while i < len(text):
        if text[i] == "#":
            j = text.index("#", i + 1)
            name = text[i + 1:j]
            mods = name.split(".")
            val = expand(grammar, mods[0], rng, depth + 1)
            for m in mods[1:]:
                if m == "capitalize":
                    val = val[:1].upper() + val[1:]
                elif m == "a":
                    val = ("an " if val[:1].lower() in "aeiou" else "a ") + val
                elif m == "s":
                    val = val + ("es" if val.endswith(("s", "x", "ch", "sh")) else "s")
            out.append(val)
            i = j + 1
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def grammar_lint(grammar, origin):
    import re
    refs = {k: set(m.split(".")[0] for o in ([v] if isinstance(v, str) else v)
                   for m in re.findall(r"#([^#]+)#", o)) for k, v in grammar.items()}
    undefined = sorted({r for rs in refs.values() for r in rs if r not in grammar})
    seen, stack = set(), [origin]
    while stack:
        s = stack.pop()
        if s in seen or s not in grammar:
            continue
        seen.add(s)
        stack.extend(refs[s])
    return {"undefined": undefined, "unreachable": sorted(set(grammar) - seen)}


def markov_names(words, n, order, seed, min_len=3, max_len=12):
    words = [w.strip().lower() for w in words if w.strip()]
    model = collections.defaultdict(list)
    for w in words:
        s = "^" * order + w + "$"
        for i in range(len(s) - order):
            model[s[i:i + order]].append(s[i + order])
    rng = Rng(seed, "markov")
    known, out, tries = set(words), [], 0
    while len(out) < n and tries < n * 200:
        tries += 1
        key, name = "^" * order, ""
        while True:
            c = rng.pick(model[key])
            if c == "$" or len(name) > max_len:
                break
            name += c
            key = key[1:] + c
        if min_len <= len(name) <= max_len and name not in known and name not in out:
            out.append(name)
    return out, tries


# ---------------------------------------------------------------- cli
def read_grid(path):
    with open(path, encoding="utf-8") as f:
        return [ln.rstrip("\n") for ln in f if ln.strip()]


def emit_grid(g, out):
    text = "\n".join(g) + "\n"
    if out:
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    else:
        sys.stdout.write(text)


def grid_png(path, grids, cols, scale=3, gap=2):
    gh, gw = len(grids[0]), len(grids[0][0])
    rows_n = (len(grids) + cols - 1) // cols
    W, H = cols * (gw * scale + gap) + gap, rows_n * (gh * scale + gap) + gap
    img = [bytearray(b"\x60\x60\x60" * W) for _ in range(H)]
    for k, g in enumerate(grids):
        ox, oy = gap + (k % cols) * (gw * scale + gap), gap + (k // cols) * (gh * scale + gap)
        for y, row in enumerate(g):
            for x, ch in enumerate(row):
                col = b"\x20\x22\x2a" if ch == WALL else b"\xe8\xe0\xcc"
                for yy in range(scale):
                    line = img[oy + y * scale + yy]
                    for xx in range(scale):
                        p = (ox + x * scale + xx) * 3
                        line[p:p + 3] = col
    write_png(path, W, H, img, rgb=True)


def main(argv=None):
    p = argparse.ArgumentParser(prog="pcg.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("seed", help="derive a stable sub-seed")
    s.add_argument("parts", nargs="+")

    s = sub.add_parser("noise", help="noise field to PNG + stats")
    s.add_argument("--seed", default="0")
    s.add_argument("--kind", choices=["perlin", "value"], default="perlin")
    s.add_argument("--width", type=int, default=128)
    s.add_argument("--height", type=int, default=128)
    s.add_argument("--scale", type=float, default=0.03)
    s.add_argument("--octaves", type=int, default=5)
    s.add_argument("--lacunarity", type=float, default=2.0)
    s.add_argument("--gain", type=float, default=0.5)
    s.add_argument("--ridged", action="store_true")
    s.add_argument("--warp", type=float, default=0.0, help="domain-warp strength (try 2-4)")
    s.add_argument("--out")

    s = sub.add_parser("poisson", help="Bridson Poisson-disc points")
    s.add_argument("--seed", default="0")
    s.add_argument("--width", type=float, default=100)
    s.add_argument("--height", type=float, default=100)
    s.add_argument("--radius", type=float, default=5)
    s.add_argument("--out")

    for name in GENERATORS:
        s = sub.add_parser(name, help="%s grid" % name)
        s.add_argument("--seed", default="0")
        s.add_argument("--width", type=int, default=60)
        s.add_argument("--height", type=int, default=30)
        s.add_argument("--out")

    s = sub.add_parser("wfc", help="simple tiled WFC")
    s.add_argument("tileset")
    s.add_argument("--seed", default="0")
    s.add_argument("--width", type=int, default=20)
    s.add_argument("--height", type=int, default=10)
    s.add_argument("--restarts", type=int, default=20)
    s.add_argument("--out")

    s = sub.add_parser("lsys", help="expand an L-system")
    s.add_argument("--axiom", required=True)
    s.add_argument("--rules", required=True, help='JSON, e.g. {"F":"F[+F]F[-F]F"}')
    s.add_argument("-n", type=int, default=4)
    s.add_argument("--seed")
    s.add_argument("--angle", type=float, default=25.7)
    s.add_argument("--svg")

    s = sub.add_parser("grammar", help="expand a Tracery-style grammar")
    s.add_argument("file")
    s.add_argument("--origin", default="origin")
    s.add_argument("--seed", default="0")
    s.add_argument("-n", type=int, default=5)
    s.add_argument("--lint", action="store_true")

    s = sub.add_parser("markov", help="names from a word list")
    s.add_argument("file")
    s.add_argument("--seed", default="0")
    s.add_argument("-n", type=int, default=10)
    s.add_argument("--order", type=int, default=2)

    s = sub.add_parser("connect", help="connectivity / path check on a grid file")
    s.add_argument("grid")
    s.add_argument("--start", help="x,y (default: first floor cell)")
    s.add_argument("--goal", help="x,y (default: farthest floor cell)")

    s = sub.add_parser("range", help="expressive range over seeds")
    s.add_argument("generator", choices=list(GENERATORS))
    s.add_argument("--seeds", type=int, default=100)
    s.add_argument("--width", type=int, default=60)
    s.add_argument("--height", type=int, default=30)
    s.add_argument("--csv")

    s = sub.add_parser("sheet", help="contact sheet PNG over seeds")
    s.add_argument("generator", choices=list(GENERATORS))
    s.add_argument("--seeds", type=int, default=16)
    s.add_argument("--first", type=int, default=1)
    s.add_argument("--width", type=int, default=60)
    s.add_argument("--height", type=int, default=30)
    s.add_argument("--cols", type=int, default=4)
    s.add_argument("--out", required=True)

    s = sub.add_parser("determinism", help="run a pcg.py command twice and compare")
    s.add_argument("rest", nargs=argparse.REMAINDER)

    a = p.parse_args(argv)

    if a.cmd == "seed":
        print(seed_int(*a.parts))
    elif a.cmd == "noise":
        noise_field(a)
    elif a.cmd == "poisson":
        pts = poisson(a.seed, a.width, a.height, a.radius)
        res = {"count": len(pts), "min_spacing": round(min_spacing(pts), 4) if len(pts) > 1 else None,
               "radius": a.radius, "points": pts}
        text = json.dumps(res)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text)
            print(json.dumps({k: v for k, v in res.items() if k != "points"}))
        else:
            print(text)
    elif a.cmd in GENERATORS:
        emit_grid(GENERATORS[a.cmd](a.seed, a.width, a.height), a.out)
    elif a.cmd == "wfc":
        with open(a.tileset, encoding="utf-8") as f:
            ts = json.load(f)
        grid, attempts = wfc(a.seed, ts, a.width, a.height, a.restarts)
        if grid is None:
            print(json.dumps({"error": "contradiction on every attempt", "restarts": attempts}))
            return 2
        glyph = ts.get("glyphs", {})
        lines = ["".join(glyph.get(t, t[0]) for t in row) for row in grid]
        sys.stderr.write("restarts used: %d\n" % attempts)
        emit_grid(lines, a.out)
    elif a.cmd == "lsys":
        s = lsys(a.axiom, json.loads(a.rules), a.n, a.seed)
        if a.svg:
            with open(a.svg, "w", encoding="utf-8") as f:
                f.write(turtle_svg(s, a.angle))
            print(json.dumps({"length": len(s), "svg": a.svg}))
        else:
            print(s)
    elif a.cmd == "grammar":
        with open(a.file, encoding="utf-8") as f:
            gr = json.load(f)
        if a.lint:
            print(json.dumps(grammar_lint(gr, a.origin)))
        else:
            rng = Rng(a.seed, "grammar")
            for _ in range(a.n):
                print(expand(gr, a.origin, rng))
    elif a.cmd == "markov":
        with open(a.file, encoding="utf-8") as f:
            names, tries = markov_names(f.read().split(), a.n, a.order, a.seed)
        print(json.dumps({"names": names, "tries": tries, "note": "training words excluded"}))
    elif a.cmd == "connect":
        g = read_grid(a.grid)
        m = grid_metrics(g)
        floors = [(x, y) for y, r in enumerate(g) for x, ch in enumerate(r) if ch != WALL]
        if floors:
            st = tuple(int(v) for v in a.start.split(",")) if a.start else floors[0]
            if a.goal:
                gl = tuple(int(v) for v in a.goal.split(","))
            else:
                gl = max(floors, key=lambda q: abs(q[0] - st[0]) + abs(q[1] - st[1]))
            m["start"], m["goal"], m["path"] = st, gl, bfs_path(g, st, gl)
            m["connected"] = m["regions"] == 1
        print(json.dumps(m))
        return 0 if m.get("path") is not None else 1
    elif a.cmd == "range":
        rows = []
        for sd in range(1, a.seeds + 1):
            m = grid_metrics(GENERATORS[a.generator](sd, a.width, a.height))
            m["seed"] = sd
            rows.append(m)
        keys = ["seed", "floor_share", "regions", "largest_share", "span_path"]
        if a.csv:
            with open(a.csv, "w", encoding="utf-8", newline="\n") as f:
                f.write(",".join(keys) + "\n")
                for r in rows:
                    f.write(",".join(str(r.get(k, "")) for k in keys) + "\n")
        summary = {}
        for k in keys[1:]:
            vals = sorted(r[k] for r in rows if r.get(k) is not None)
            if vals:
                q = lambda f: vals[min(len(vals) - 1, int(f * len(vals)))]
                summary[k] = {"p05": q(0.05), "p50": q(0.5), "p95": q(0.95), "min": vals[0], "max": vals[-1]}
        summary["distinct_outputs"] = len({hashlib.sha256("\n".join(
            GENERATORS[a.generator](sd, a.width, a.height)).encode()).hexdigest() for sd in range(1, a.seeds + 1)})
        print(json.dumps(summary))
    elif a.cmd == "sheet":
        grids = [GENERATORS[a.generator](sd, a.width, a.height) for sd in range(a.first, a.first + a.seeds)]
        grid_png(a.out, grids, a.cols)
        print(json.dumps({"out": a.out, "seeds": [a.first, a.first + a.seeds - 1]}))
    elif a.cmd == "determinism":
        rest = [r for r in a.rest if r != "--"]
        hashes = []
        for _ in range(2):
            r = subprocess.run([sys.executable, os.path.abspath(__file__)] + rest, capture_output=True,
                               env=dict(os.environ, PYTHONHASHSEED=str(len(hashes) * 7919 + 1)))
            hashes.append(hashlib.sha256(r.stdout).hexdigest())
        same = hashes[0] == hashes[1]
        print(json.dumps({"deterministic": same, "sha256": hashes}))
        return 0 if same else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
