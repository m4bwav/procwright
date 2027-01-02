#!/usr/bin/env python3
"""pcg.py: procwright's standard-library procedural generation toolkit.

Every generator is seeded and deterministic: the same command, seed and version
give byte-identical output on every OS and Python 3.9+. Integer decisions,
stable hashes (blake2b), no built-in hash(), no global random.
Layered scatter (scatter): harvest id infinigen-scatter, https://arxiv.org/abs/2306.09310 (Infinigen, BSD-3), method only, 2026-12-19.

Commands (run `pcg.py <cmd> -h`):
  seed      derive a stable sub-seed from a master seed and labels
  noise     value/perlin/worley/simplex noise, fBm, ridged, domain warp -> PNG/PGM + stats
  poisson   Bridson Poisson-disc points -> JSON, with a spacing check
  scatter   layered rocks and plants: density = noise x slope x altitude masks, clearance, camera culling
  cave      cellular-automata cave grid
  bsp       BSP rooms-and-corridors dungeon grid
  walk      drunkard-walk grid
  wfc       simple tiled wave function collapse from a JSON tileset
  lsys      expand an L-system; optional turtle SVG
  grammar   expand a Tracery-style JSON grammar
  markov    names from a word list (order-n Markov) with a novelty filter
  rhythm    Euclidean (Bjorklund) drum rhythms + scale-constrained Markov melody -> note list
  quest     Doran-Parberry quest grammar: NPC motivation -> strategy -> action tree, with completability checks
  creature  body-plan part assembly: typed sockets filled or capped, mirrored limbs, part budget
  streets   city road network: Parish-Mueller growth with snapping, planar graph, blocks from faces;
            --lots puts a floorplan building on every street lot, door facing the street
  galaxy    spiral-arm star placement + per-star planetary systems (orbit ratios, frost line, habitable zone)
  loot      weighted loot rolls: independent, shuffle bag or pseudo-random distribution
  pieces    Tetris piece randomizers (7-bag, 14-bag, NES, TGM history) with drought and flood stats
  platform  Spelunky-style side-view level: solution path through a room grid, chunked rooms, jump-reachability check
  connect   connectivity and start-exit path check on a grid file
  range     expressive range: metrics over many seeds -> CSV + histograms
  sheet     contact sheet PNG of a grid generator over many seeds
  chunks    noise built in shuffled chunks must match the whole field
  rooms     Poisson rooms, Delaunay, minimum spanning tree plus loops -> JSON
  keylock   key-and-door solvability (BFS over cell and keys held)
  erode     droplet hydraulic erosion of an fBm heightmap -> PNG
  determinism  run a pcg.py command twice and compare output hashes
"""
import argparse
import collections
import hashlib
import heapq
import json
import math
import os
import re
import struct
import subprocess
import sys
import zlib

VERSION = "0.113.0"


# ---- seeds / rng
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


# ---- image out
def write_png(path, w, h, rows, rgb=False):
    """rows: list of bytes-like rows (grey: w bytes, rgb: 3w bytes)."""
    raw = b"".join(b"\x00" + bytes(r) for r in rows)

    def chunk(tag, data):
        c = tag + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2 if rgb else 0, 0, 0, 0)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


# ---- noise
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
    fn = NOISE_KINDS[args.kind]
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


# ---- poisson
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


# ---- scatter
# Infinigen (Raistrick et al. 2023, BSD-3) style layered scatter, method only: each layer's density is a product
# of masks (noise, slope, altitude) on the terrain; points come from a Poisson set thinned by that density, so the
# spacing floor survives; later layers keep clear of earlier ones; an optional camera drops what it cannot see.
SCATTER_LAYERS = [
    # name, radius, max slope (rise per cell), altitude band (0..1), noise scale, clearance from earlier layers, share
    ("boulder", 6.0, 0.9, (0.0, 1.0), 0.05, 0.0, 0.12),
    ("tree", 4.0, 0.35, (0.15, 0.7), 0.04, 1.0, 0.8),
    ("rock", 2.5, 1.2, (0.0, 1.0), 0.12, 1.0, 0.4),
    ("shrub", 1.5, 0.6, (0.1, 0.85), 0.09, 0.5, 0.8),
]


def scatter(seed, w, h, camera=None, view=None, fov=None):
    hs = seed_int(seed, "height")
    H = [[fbm(perlin, hs, i * 0.03, j * 0.03, 5) for i in range(w + 1)] for j in range(h + 1)]
    flat = [v for r in H for v in r]
    lo, hi = min(flat), max(flat)
    span = (hi - lo) or 1.0
    H = [[(v - lo) / span for v in r] for r in H]
    relief = 12.0  # height units of the full 0..1 range, per cell of 1

    def slope(x, y):
        i, j = min(int(x), w - 1), min(int(y), h - 1)
        return relief * math.hypot(H[j][i + 1] - H[j][i], H[j + 1][i] - H[j][i])

    placed, report = [], []
    for name, r, smax, (alo, ahi), nsc, clear, share in SCATTER_LAYERS:
        ns = seed_int(seed, "dens", name)
        cand = poisson(seed_int(seed, "pts", name), w, h, r)
        rng = Rng(seed_int(seed, "keep", name), "keep")
        got = []
        for x, y in cand:
            a = H[min(int(y), h)][min(int(x), w)]
            d = share * (0.5 + 0.5 * math.tanh(4 * fbm(perlin, ns, x * nsc, y * nsc, 3)))
            if slope(x, y) > smax or not (alo <= a <= ahi):
                d = 0.0
            if clear and any((x - q["x"]) ** 2 + (y - q["y"]) ** 2 < (clear + q["r"]) ** 2 for q in placed):
                d = 0.0
            if camera is not None:
                dx, dy = x - camera[0], y - camera[1]
                dist = math.hypot(dx, dy)
                if view and dist > view:
                    d = 0.0
                if fov and dist > 0 and abs((math.degrees(math.atan2(dy, dx)) - camera[2] + 180) % 360 - 180) > fov / 2:
                    d = 0.0
            if rng.unit() < d:
                got.append({"kind": name, "x": x, "y": y, "r": r, "alt": round(a, 3), "slope": round(slope(x, y), 3),
                            "scale": round(0.7 + 0.6 * rng.unit(), 3), "yaw": round(rng.unit() * 360, 1)})
        placed += got
        sp = min_spacing([(q["x"], q["y"]) for q in got]) if len(got) > 1 else None
        report.append({"layer": name, "candidates": len(cand), "placed": len(got), "radius": r,
                       "min_spacing": round(sp, 3) if sp is not None else None,
                       "max_slope_seen": max((q["slope"] for q in got), default=None), "slope_limit": smax})
    ok = all((l["min_spacing"] is None or l["min_spacing"] >= l["radius"] - 1e-6)
             and (l["max_slope_seen"] is None or l["max_slope_seen"] <= l["slope_limit"]) for l in report)
    starved = [l["layer"] for l in report if l["placed"] == 0]
    return {"ok": ok and not starved, "starved": starved, "layers": report, "count": len(placed), "points": placed}


def scatter_png(path, res, w, h):
    rows = []
    col = {"boulder": (90, 80, 70), "rock": (150, 140, 130), "tree": (30, 110, 40), "shrub": (120, 170, 60)}
    img = [[(235, 230, 215)] * w for _ in range(h)]
    for q in res["points"]:
        rr = max(1, int(q["r"] * 0.4))
        for yy in range(int(q["y"]) - rr, int(q["y"]) + rr + 1):
            for xx in range(int(q["x"]) - rr, int(q["x"]) + rr + 1):
                if 0 <= xx < w and 0 <= yy < h and (xx - q["x"]) ** 2 + (yy - q["y"]) ** 2 <= rr * rr:
                    img[yy][xx] = col[q["kind"]]
    for r in img:
        rows.append(bytes(c for px in r for c in px))
    write_png(path, w, h, rows, rgb=True)


# ---- grids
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


def maze(seed, w, h):
    """Perfect maze by iterative recursive backtracker: cells on odd coordinates,
    walls between; every floor cell reachable by exactly one path (a spanning tree)."""
    rng = Rng(seed, "maze")
    g = [[WALL] * w for _ in range(h)]
    cw, ch = (w - 1) // 2, (h - 1) // 2
    if cw < 1 or ch < 1:
        return ["".join(r) for r in g]
    sx, sy = rng.below(cw), rng.below(ch)
    g[2 * sy + 1][2 * sx + 1] = FLOOR
    stack = [(sx, sy)]
    while stack:
        cx, cy = stack[-1]
        nbrs = [(cx + dx, cy + dy, dx, dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
                if 0 <= cx + dx < cw and 0 <= cy + dy < ch
                and g[2 * (cy + dy) + 1][2 * (cx + dx) + 1] == WALL]
        if not nbrs:
            stack.pop()
            continue
        nx, ny, dx, dy = rng.pick(nbrs)
        g[2 * cy + 1 + dy][2 * cx + 1 + dx] = FLOOR
        g[2 * ny + 1][2 * nx + 1] = FLOOR
        stack.append((nx, ny))
    return ["".join(r) for r in g]


def prim(seed, w, h):
    """Perfect maze by randomized Prim: grow from one cell, each step open a random
    frontier wall. Same spanning-tree guarantee as `maze` but many short dead ends
    and little long corridor (a bushier texture than the backtracker)."""
    rng = Rng(seed, "prim")
    g = [[WALL] * w for _ in range(h)]
    cw, ch = (w - 1) // 2, (h - 1) // 2
    if cw < 1 or ch < 1:
        return ["".join(r) for r in g]
    sx, sy = rng.below(cw), rng.below(ch)
    g[2 * sy + 1][2 * sx + 1] = FLOOR
    front = [(sx, sy, dx, dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
             if 0 <= sx + dx < cw and 0 <= sy + dy < ch]
    while front:
        i = rng.below(len(front))
        front[i], front[-1] = front[-1], front[i]
        cx, cy, dx, dy = front.pop()
        nx, ny = cx + dx, cy + dy
        if g[2 * ny + 1][2 * nx + 1] == FLOOR:
            continue
        g[2 * cy + 1 + dy][2 * cx + 1 + dx] = FLOOR
        g[2 * ny + 1][2 * nx + 1] = FLOOR
        front.extend((nx, ny, ex, ey) for ex, ey in ((1, 0), (-1, 0), (0, 1), (0, -1))
                     if 0 <= nx + ex < cw and 0 <= ny + ey < ch
                     and g[2 * (ny + ey) + 1][2 * (nx + ex) + 1] == WALL)
    return ["".join(r) for r in g]



# ---- polymaze: hex, polar and square graph mazes
def polymaze_grid(shape, w, h):
    """Cell graph for a maze shape. Returns (cells, nbrs): cells are tuples
    ("sq"/"hex": (x, y); "polar": (ring, index)), nbrs[i] the neighbour ids.
    polar: ring 0 is one centre cell, ring 1 has 6 cells and a ring doubles its
    count whenever cells would grow wider than 1.5 units, so cells stay near square."""
    nb = []
    if shape == "polar":
        cnt = [1, 6]
        for i in range(2, w):
            cnt.append(cnt[-1] * 2 if 2 * math.pi * i / cnt[-1] > 1.5 else cnt[-1])
        cnt = cnt[:w]
        cells = [(i, j) for i in range(w) for j in range(cnt[i])]
        idx = {c: k for k, c in enumerate(cells)}
        for i, j in cells:
            n = []
            if cnt[i] > 1:
                n += [idx[(i, (j + 1) % cnt[i])], idx[(i, (j - 1) % cnt[i])]]
            if i > 0:
                n.append(idx[(i - 1, j * cnt[i - 1] // cnt[i])])
            if i + 1 < w:
                k = cnt[i + 1] // cnt[i]
                n += [idx[(i + 1, j * k + t)] for t in range(k)]
            nb.append(sorted(set(n)))
        return cells, nb
    cells = [(x, y) for y in range(h) for x in range(w)]
    for x, y in cells:
        if shape == "hex":
            o = y & 1
            d = [(1, 0), (o, 1), (o - 1, 1), (-1, 0), (o - 1, -1), (o, -1)]
        else:
            d = [(1, 0), (0, 1), (-1, 0), (0, -1)]
        nb.append([(y + dy) * w + x + dx for dx, dy in d if 0 <= x + dx < w and 0 <= y + dy < h])
    return cells, nb


def polymaze(seed, shape="hex", w=12, h=10, algo="backtrack", braid=0.0):
    """Maze on a hex, polar (circular) or square cell graph by recursive backtracker
    (long corridors), Prim (bushy) or Wilson (uniform spanning tree, no bias);
    braid opens that share of dead ends into loops. Start is cell 0 (the centre
    for polar), the exit the cell farthest from it, so the solution is the
    longest shortest path from the start."""
    rng = Rng(seed, "polymaze", shape, algo)
    cells, nb = polymaze_grid(shape, w, h)
    n = len(cells)
    links = [set() for _ in range(n)]

    def link(a, b):
        links[a].add(b)
        links[b].add(a)
    if algo == "backtrack":
        seen, stack = {rng.below(n)}, None
        stack = [next(iter(seen))]
        while stack:
            c = stack[-1]
            opts = [m for m in nb[c] if m not in seen]
            if not opts:
                stack.pop()
                continue
            m = rng.pick(opts)
            link(c, m)
            seen.add(m)
            stack.append(m)
    elif algo == "prim":
        s = rng.below(n)
        seen, front = {s}, [(s, m) for m in nb[s]]
        while front:
            i = rng.below(len(front))
            front[i], front[-1] = front[-1], front[i]
            c, m = front.pop()
            if m in seen:
                continue
            link(c, m)
            seen.add(m)
            front += [(m, k) for k in nb[m] if k not in seen]
    elif algo == "wilson":
        seen = {rng.below(n)}
        for c in range(n):
            nxt, cur = {}, c
            while cur not in seen:
                nxt[cur] = rng.pick(nb[cur])
                cur = nxt[cur]
            cur = c
            while cur not in seen:
                seen.add(cur)
                link(cur, nxt[cur])
                cur = nxt[cur]
    else:
        raise ValueError("algo must be backtrack, prim or wilson")
    if braid > 0:
        ends = [c for c in range(n) if len(links[c]) == 1]
        for i in range(len(ends) - 1, 0, -1):
            j = rng.below(i + 1)
            ends[i], ends[j] = ends[j], ends[i]
        for c in ends:
            if len(links[c]) == 1 and rng.unit() < braid:
                opts = [m for m in nb[c] if m not in links[c]]
                if opts:
                    dead = [m for m in opts if len(links[m]) == 1]
                    link(c, rng.pick(dead or opts))
    start = 0
    dist = polymaze_bfs(links, start)
    end = max(range(n), key=lambda k: (dist[k], -k))
    return {"shape": shape, "algo": algo, "w": w, "h": h, "braid": braid, "cells": [list(c) for c in cells],
            "links": [sorted(l) for l in links], "start": start, "end": end}


def polymaze_bfs(links, start):
    dist = [-1] * len(links)
    dist[start], q = 0, [start]
    for c in q:
        for m in links[c]:
            if dist[m] < 0:
                dist[m] = dist[c] + 1
                q.append(m)
    return dist


def polymaze_path(m):
    links, prev = m["links"], {m["start"]: None}
    q = [m["start"]]
    for c in q:
        for k in links[c]:
            if k not in prev:
                prev[k] = c
                q.append(k)
    if m["end"] not in prev:
        return []
    out, c = [], m["end"]
    while c is not None:
        out.append(c)
        c = prev[c]
    return out[::-1]


def polymaze_check(m):
    """Proofs, not a look: every passage joins grid neighbours, the maze is
    connected (solvable from any cell), and perfect means exactly one path
    between any two cells (connected and passages == cells - 1)."""
    cells, nb = polymaze_grid(m["shape"], m["w"], m["h"])
    links = m["links"]
    n = len(cells)
    legal = all(k in nb[c] and c in links[k] for c in range(n) for k in links[c])
    edges = sum(len(l) for l in links) // 2
    dist = polymaze_bfs(links, m["start"])
    connected = min(dist) >= 0
    path = polymaze_path(m)
    dead = sum(1 for l in links if len(l) == 1)
    return {"cells": n, "passages": edges, "legal": legal, "connected": connected,
            "solvable": dist[m["end"]] >= 0, "perfect": connected and edges == n - 1,
            "loops": edges - (n - 1) if connected else None, "solution": len(path),
            "solution_share": round(len(path) / n, 3), "dead_ends": round(dead / n, 3)}


def polymaze_range(seeds, shape, w, h, algo, braid):
    rows = [polymaze_check(polymaze(s, shape, w, h, algo, braid)) for s in range(1, seeds + 1)]
    breaks = sum(1 for r in rows if not (r["legal"] and r["connected"] and r["solvable"]
                                         and (braid > 0 or r["perfect"])))

    def stat(k):
        v = sorted(r[k] for r in rows)
        return {"min": v[0], "median": v[len(v) // 2], "max": v[-1]}
    return {"seeds": seeds, "shape": shape, "algo": algo, "braid": braid, "rule_breaks": breaks,
            "solution": stat("solution"), "dead_ends": stat("dead_ends")}


def polymaze_svg(m, path=False, unit=20.0):
    """Walls as SVG line/arc segments; path=True draws the solution in red."""
    shape, cells, links = m["shape"], m["cells"], m["links"]
    _, nb = polymaze_grid(shape, m["w"], m["h"])
    seg, centre = [], []
    if shape == "polar":
        R = m["w"]
        cnt = {}
        for i, j in cells:
            cnt[i] = cnt.get(i, 0) + 1
        idx = {(i, j): k for k, (i, j) in enumerate(cells)}
        c0 = R * unit + unit

        def pt(r, a):
            return c0 + r * unit * math.cos(a), c0 + r * unit * math.sin(a)
        for k, (i, j) in enumerate(cells):
            n = cnt[i]
            a0, a1 = 2 * math.pi * j / n, 2 * math.pi * (j + 1) / n
            centre.append(pt(0, 0) if i == 0 else pt(i + 0.5, (a0 + a1) / 2))
            if i == 0:
                continue
            par = idx[(i - 1, j * cnt[i - 1] // n)]
            if par not in links[k]:
                (x0, y0), (x1, y1) = pt(i, a0), pt(i, a1)
                seg.append('<path d="M%.1f %.1fA%.1f %.1f 0 0 1 %.1f %.1f"/>' % (x0, y0, i * unit, i * unit, x1, y1))
            if idx[(i, (j + 1) % n)] not in links[k]:
                (x0, y0), (x1, y1) = pt(i, a1), pt(i + 1, a1)
                seg.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % (x0, y0, x1, y1))
        seg.append('<circle cx="%.1f" cy="%.1f" r="%.1f"/>' % (c0, c0, R * unit))
        size = (2 * c0, 2 * c0)
    else:
        hexs = shape == "hex"
        s3 = math.sqrt(3)
        for k, (x, y) in enumerate(cells):
            if hexs:
                cx, cy = unit * s3 * (x + 0.5 * (y & 1) + 0.5) + unit, unit * (1.5 * y + 1) + unit
                corner = [(cx + unit * math.cos(math.radians(60 * i - 30)),
                           cy + unit * math.sin(math.radians(60 * i - 30))) for i in range(7)]
                o = y & 1
                d = [(1, 0), (o, 1), (o - 1, 1), (-1, 0), (o - 1, -1), (o, -1)]
            else:
                cx, cy = unit * (x + 0.5) + unit, unit * (y + 0.5) + unit
                h2 = unit / 2
                corner = [(cx + h2, cy - h2), (cx + h2, cy + h2), (cx - h2, cy + h2), (cx - h2, cy - h2), (cx + h2, cy - h2)]
                d = [(1, 0), (0, 1), (-1, 0), (0, -1)]
            centre.append((cx, cy))
            for i, (dx, dy) in enumerate(d):
                nx, ny = x + dx, y + dy
                inside = 0 <= nx < m["w"] and 0 <= ny < m["h"]
                other = ny * m["w"] + nx
                if inside and (other < k or other in links[k]):
                    continue
                (x0, y0), (x1, y1) = corner[i], corner[i + 1]
                seg.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % (x0, y0, x1, y1))
        size = ((m["w"] + 0.5) * unit * s3 + 2 * unit, (1.5 * m["h"] + 0.5) * unit + 2 * unit) if hexs \
            else ((m["w"] + 2) * unit, (m["h"] + 2) * unit)
    extra = ""
    if path:
        p = polymaze_path(m)
        extra = '<polyline fill="none" stroke="#c0392b" stroke-width="%.1f" stroke-linejoin="round" points="%s"/>' % (
            unit / 4, " ".join("%.1f,%.1f" % centre[c] for c in p))
    for c, col in ((m["start"], "#2e8b57"), (m["end"], "#2c5aa0")):
        extra += '<circle cx="%.1f" cy="%.1f" r="%.1f" fill="%s"/>' % (centre[c][0], centre[c][1], unit / 3, col)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %.0f %.0f" width="%.0f" height="%.0f">'
            '<rect width="100%%" height="100%%" fill="#f4efe1"/>%s'
            '<g fill="none" stroke="#2b2b2b" stroke-width="%.1f" stroke-linecap="round">%s</g></svg>'
            % (size[0], size[1], size[0], size[1], extra, unit / 8, "".join(seg)))

def dla(seed, w, h, share=30):
    """Diffusion-limited aggregation: random walkers wander until they touch the
    cluster, then stick. Branching coral or cave tunnels, one region by construction."""
    rng = Rng(seed, "dla")
    g = [[WALL] * w for _ in range(h)]
    if w < 3 or h < 3:
        return ["".join(r) for r in g]
    g[h // 2][w // 2] = FLOOR
    target = max(1, (w - 2) * (h - 2) * share // 100)
    dug, budget = 1, w * h * 400
    # Hot loop, inlined for speed (same RNG draws as rng.pick over four steps,
    # since 2**64 % 4 == 0 makes below(4) a plain next64() & 3). near[y*w+x] is
    # true when a 4-neighbour is floor; byte-identical to the plain version.
    near = bytearray(w * h)
    c = h // 2 * w + w // 2
    for o in (1, -1, w, -w):
        near[c + o] = 1
    steps = ((1, 0), (-1, 0), (0, 1), (0, -1))
    xmax, ymax, M = w - 2, h - 2, MASK64
    while dug < target and budget > 0:
        x, y = 1 + rng.below(w - 2), 1 + rng.below(h - 2)
        if g[y][x] == FLOOR:
            continue
        st = rng.s
        while budget > 0:
            budget -= 1
            i = y * w + x
            if near[i]:
                g[y][x] = FLOOR
                for o in (1, -1, w, -w):
                    near[i + o] = 1
                dug += 1
                break
            st = (st + 0x9E3779B97F4A7C15) & M
            z = ((st ^ (st >> 30)) * 0xBF58476D1CE4E5B9) & M
            z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & M
            dx, dy = steps[(z ^ (z >> 31)) & 3]
            x += dx
            y += dy
            if x < 1:
                x = 1
            elif x > xmax:
                x = xmax
            if y < 1:
                y = 1
            elif y > ymax:
                y = ymax
        rng.s = st
    return ["".join(r) for r in g]


def spacecol(seed, w, h, attractors=0, step=1, kill=2, radius=0):
    """Space colonization (Runions et al. 2007): scattered attractor points pull
    branch tips toward them; a tip that reaches one removes it. Grows a tree from
    the bottom middle: roots, rivers, veins, cave branches. One region by construction."""
    rng = Rng(seed, "spacecol")
    g = [[WALL] * w for _ in range(h)]
    if w < 3 or h < 3:
        return ["".join(r) for r in g]
    n = attractors or max(4, (w - 2) * (h - 2) // 12)
    radius = radius or max(w, h)
    pts = [(1 + rng.below(w - 2), 1 + rng.below(h - 3)) for _ in range(n)]
    nodes = [(w // 2, h - 2)]
    g[h - 2][w // 2] = FLOOR
    # Each attractor keeps its nearest node (lowest index on ties); only new
    # nodes are checked each round, and only against attractor buckets whose
    # largest current distance could still improve. Per-node pull sums are kept
    # incrementally. Same output as the full rescan, far faster at 1024.
    r2, k2 = radius * radius + 1, kill * kill
    n0x, n0y = nodes[0]
    P = [p for p in pts if (n0x - p[0]) ** 2 + (n0y - p[1]) ** 2 > k2]
    m = len(P)
    px = [p[0] for p in P]
    py = [p[1] for p in P]
    best, bd = [None] * m, [r2] * m
    cnt, sx, sy, act = [0], [0], [0], set()
    for k in range(m):
        d = (n0x - px[k]) ** 2 + (n0y - py[k]) ** 2
        if d < r2:
            best[k], bd[k] = 0, d
            cnt[0] += 1
            sx[0] += px[k]
            sy[0] += py[k]
            act.add(0)
    C = min(16, max(4, max(w, h) // 8))
    cw = (w + C - 1) // C
    buckets = {}
    for k in range(m):
        buckets.setdefault((py[k] // C) * cw + px[k] // C, []).append(k)
    cells = []  # [x0, x1, y0, y1, members, maxbd]
    for key in sorted(buckets):
        mem = buckets[key]
        bx, by = key % cw, key // cw
        mem.sort(key=lambda k: -bd[k])
        cells.append([bx * C, bx * C + C - 1, by * C, by * C + C - 1, mem, bd[mem[0]], [bd[k] for k in mem]])
    alive, lbrow = m, {}
    for _ in range(w * h):
        if not alive or not act:
            break
        first = len(nodes)
        for i in sorted(act):
            nx, ny = nodes[i]
            c = cnt[i]
            ax, ay = sx[i] - c * nx, sy[i] - c * ny
            if abs(ax) >= abs(ay):
                cand = (nx + (step if ax > 0 else -step if ax < 0 else 0), ny)
            else:
                cand = (nx, ny + (step if ay > 0 else -step))
            cx, cy = min(w - 2, max(1, cand[0])), min(h - 2, max(1, cand[1]))
            if g[cy][cx] != FLOOR:
                g[cy][cx] = FLOOR
                nodes.append((cx, cy))
        if len(nodes) == first:
            break
        grow = len(nodes) - first
        cnt += [0] * grow
        sx += [0] * grow
        sy += [0] * grow
        dirty, old = set(), {}
        groups = {}
        for j in range(first, len(nodes)):
            groups.setdefault((nodes[j][1] // C) * cw + nodes[j][0] // C, []).append(j)
        for jj in range(first, len(nodes)):
            gk = (nodes[jj][1] // C) * cw + nodes[jj][0] // C
            if gk not in groups:
                continue
            row = lbrow.get(gk)
            if row is None:
                gx0, gy0 = (gk % cw) * C, (gk // cw) * C
                row = lbrow[gk] = [
                    (max(0, cl[0] - gx0 - C + 1, gx0 - cl[1]) ** 2 + max(0, cl[2] - gy0 - C + 1, gy0 - cl[3]) ** 2)
                    for cl in cells]
            cand_cells = [ci for ci, lb in enumerate(row) if lb < cells[ci][5] and cells[ci][5] > k2]
            for j in groups.pop(gk):
                nx, ny = nodes[j]
                for ci in cand_cells:
                    cell = cells[ci]
                    mb = cell[5]
                    dx = cell[0] - nx if nx < cell[0] else nx - cell[1] if nx > cell[1] else 0
                    dy = cell[2] - ny if ny < cell[2] else ny - cell[3] if ny > cell[3] else 0
                    lb2 = dx * dx + dy * dy
                    if lb2 >= mb:
                        continue
                    touched = False
                    for k, sb in zip(cell[4], cell[6]):
                        if sb <= lb2:
                            break
                        b = bd[k]
                        if b < 0:
                            continue
                        d = (nx - px[k]) ** 2 + (ny - py[k]) ** 2
                        if d < b or d <= k2 or (d == b and best[k] is not None and j < best[k]):
                            if k not in old:
                                old[k] = best[k]
                            touched = True
                            if d <= k2:
                                bd[k], best[k] = -1, None
                            else:
                                best[k], bd[k] = j, d
                    if touched:
                        dirty.add(ci)
        for k, o in old.items():
            n_ = best[k]
            if o == n_:
                continue
            if o is not None:
                cnt[o] -= 1
                sx[o] -= px[k]
                sy[o] -= py[k]
                if not cnt[o]:
                    act.discard(o)
            if bd[k] < 0:
                alive -= 1
            if n_ is not None:
                cnt[n_] += 1
                sx[n_] += px[k]
                sy[n_] += py[k]
                act.add(n_)
        for ci in dirty:
            cell = cells[ci]
            mem = [k for k in cell[4] if bd[k] >= 0]
            mem.sort(key=lambda k: -bd[k])
            cell[4] = mem
            cell[6] = [bd[k] for k in mem]
            cell[5] = cell[6][0] if mem else 0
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
    if any("S" in r for r in g) and any("E" in r for r in g):
        m["locks"] = sum(ch.isupper() and ch not in "SE" for r in g for ch in r)
        m["solve_steps"] = keylock(g)["steps"]
        if any(ch in "<>" for r in g for ch in r):
            m["valves"] = sum(r.count("<") + r.count(">") for r in g)
        if any("%" in r for r in g):
            m["secrets"] = sum(r.count("%") for r in g)
            m["solve_steps_no_secrets"] = keylock(g, secrets=False)["steps"]
    return m


def rogue(seed, w, h, cols=3, rows=3, loops=1):
    """Classic Rogue (1980) layout: split the map into a cols x rows grid, one room
    per cell, join neighbouring cells by a random spanning tree plus `loops` extra
    links, L-shaped corridors between room centres. One region by construction."""
    rng = Rng(seed, "rogue")
    g = [[WALL] * w for _ in range(h)]
    cw, ch = (w - 1) // cols, (h - 1) // rows
    if cw < 4 or ch < 4:
        return ["".join(r) for r in g]
    centres = {}
    for cy in range(rows):
        for cx in range(cols):
            rw, rh = rng.range(2, cw - 2), rng.range(2, ch - 2)
            x0 = 1 + cx * cw + rng.below(cw - rw - 1 + 1)
            y0 = 1 + cy * ch + rng.below(ch - rh - 1 + 1)
            for y in range(y0, min(y0 + rh, h - 1)):
                for x in range(x0, min(x0 + rw, w - 1)):
                    g[y][x] = FLOOR
            centres[(cx, cy)] = (x0 + rw // 2, y0 + rh // 2)
    links, seen = [], {(rng.below(cols), rng.below(rows))}
    frontier = []
    def push(c):
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n = (c[0] + dx, c[1] + dy)
            if 0 <= n[0] < cols and 0 <= n[1] < rows:
                frontier.append((c, n))
    for c in seen:
        push(c)
    while frontier:
        a, b = frontier.pop(rng.below(len(frontier)))
        if b in seen:
            continue
        seen.add(b)
        links.append((a, b))
        push(b)
    spare = [((x, y), (x + dx, y + dy)) for y in range(rows) for x in range(cols)
             for dx, dy in ((1, 0), (0, 1)) if x + dx < cols and y + dy < rows]
    spare = [e for e in spare if e not in links and (e[1], e[0]) not in links]
    for e in rng.shuffle(spare)[:loops]:
        links.append(e)
    for a, b in links:
        (x1, y1), (x2, y2) = centres[a], centres[b]
        if rng.chance(1, 2):
            xs, ys = [(x, y1) for x in range(min(x1, x2), max(x1, x2) + 1)], [(x2, y) for y in range(min(y1, y2), max(y1, y2) + 1)]
        else:
            xs, ys = [(x1, y) for y in range(min(y1, y2), max(y1, y2) + 1)], [(x, y2) for x in range(min(x1, x2), max(x1, x2) + 1)]
        for x, y in xs + ys:
            g[y][x] = FLOOR
    return ["".join(r) for r in g]


def sieve(seed, w, h, share=55, cell=4):
    """Polyomino room sieving (two-pass room fitting, "The Labyrinth"): a drunkard
    walk grows one blob polyomino on a coarse grid of `cell`-tile cells (blueprint
    pass), then a sieve pass cuts it greedily into rectangular room polyominoes
    (3x3 down to 1x1, larger shapes weighted higher), and a random spanning tree
    over room adjacency puts one door in each shared wall. One region by
    construction; rooms differ in size and shape, never overlap."""
    return ["".join(r) for r in _sieve(seed, w, h, share, cell)[0]]


def _sieve(seed, w, h, share=55, cell=4):
    """sieve() parts: (grid rows as lists, rooms as coarse-cell lists, doors as
    (room a, room b, (x, y)) in tree order, walls {(a, b): [(cx, cy, dx, dy)]} between
    adjacent rooms). Shared by sieve, lockkey and cyclic."""
    rng = Rng(seed, "sieve")
    g = [[WALL] * w for _ in range(h)]
    cols, rows = (w - 1) // cell, (h - 1) // cell
    if cols < 2 or rows < 2:
        return g, [], [], {}
    want = max(2, cols * rows * share // 100)
    x, y = rng.below(cols), rng.below(rows)
    blob = {(x, y)}
    while len(blob) < want:
        dx, dy = ((1, 0), (-1, 0), (0, 1), (0, -1))[rng.below(4)]
        x, y = min(cols - 1, max(0, x + dx)), min(rows - 1, max(0, y + dy))
        blob.add((x, y))
    shapes = [(3, 3, 6), (3, 2, 5), (2, 3, 5), (2, 2, 4), (2, 1, 2), (1, 2, 2), (1, 1, 1)]
    owner, rooms, left = {}, [], set(blob)
    for c in sorted(blob, key=lambda c: (c[1], c[0])):
        if c not in left:
            continue
        fits = [(sw, sh, wt) for sw, sh, wt in shapes
                if all((c[0] + i, c[1] + j) in left for i in range(sw) for j in range(sh))]
        pick = rng.below(sum(f[2] for f in fits))
        for sw, sh, wt in fits:
            if pick < wt:
                break
            pick -= wt
        cells = [(c[0] + i, c[1] + j) for j in range(sh) for i in range(sw)]
        for k in cells:
            left.discard(k)
            owner[k] = len(rooms)
        rooms.append(cells)
    for k, cells in enumerate(rooms):
        xs, ys = [c[0] for c in cells], [c[1] for c in cells]
        for ty in range(min(ys) * cell + 1, (max(ys) + 1) * cell):
            for tx in range(min(xs) * cell + 1, (max(xs) + 1) * cell):
                g[ty][tx] = FLOOR
    walls = {}
    for (cx, cy), a in owner.items():
        for dx, dy in ((1, 0), (0, 1)):
            b = owner.get((cx + dx, cy + dy))
            if b is not None and b != a:
                walls.setdefault((a, b), []).append((cx, cy, dx, dy))
    seen, doors = {0}, []
    edges = sorted(walls)
    frontier = [e for e in edges if 0 in e]
    while frontier:
        e = frontier.pop(rng.below(len(frontier)))
        n = e[1] if e[0] in seen else e[0]
        if n in seen:
            continue
        seen.add(n)
        segs = walls[e]
        cx, cy, dx, dy = segs[rng.below(len(segs))]
        off = 1 + rng.below(cell - 1)
        if dx:
            d = ((cx + 1) * cell, cy * cell + off)
        else:
            d = (cx * cell + off, (cy + 1) * cell)
        g[d[1]][d[0]] = FLOOR
        doors.append((e[0], e[1], d))
        frontier += [f for f in edges if n in f]
    return g, rooms, doors, walls


def weather(grid, seed, passes=3, strength=35):
    """Grid weathering pass (phase-style decay, after rhinoc/xprite-phase): each
    pass, an inner wall tile crumbles to floor with chance strength% times the
    share of its 8 neighbours that are floor, so exposed corners and thin walls
    go first and solid rock stays; a tile only
    crumbles if it touches floor orthogonally, so no sealed pockets. Floor never turns to wall, so connectivity
    can only grow; the map border is never touched. Returns a new grid."""
    g = [list(r) for r in grid]
    h, w = len(g), len(g[0]) if g else 0
    for p in range(passes):
        rng = Rng(seed, "weather", p)
        nxt = [r[:] for r in g]
        for y in range(1, h - 1):
            for x in range(1, w - 1):
                if g[y][x] != WALL:
                    rng.below(100)
                    continue
                n = sum(g[y + j][x + i] == FLOOR for j in (-1, 0, 1) for i in (-1, 0, 1) if i or j)
                ortho = any(g[y + j][x + i] == FLOOR for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1)))
                if rng.below(800) < strength * n and ortho:
                    nxt[y][x] = FLOOR
        g = nxt
    return ["".join(r) for r in g]


def ruin(seed, w, h, passes=3, strength=35):
    """Ruined dungeon: a `sieve` room layout, then `weather` decay passes that
    break walls and open rooms into each other. One region by construction."""
    return weather(sieve(seed, w, h), Rng(seed, "ruin").below(1 << 30), passes, strength)


def lockkey(seed, w, h, locks=3, cell=4):
    """Lock-and-key dungeon (mission-first, after Dormans): a `sieve` room tree,
    S in a random room, E in the room farthest from it, up to `locks` doors A, B,
    C... on tree edges spread along the S-to-E path, key a for door A, b for B
    and so on. Each key sits in a room reachable once the earlier doors are open
    but before its own door, side-branch rooms first, so the player detours.
    Rooms join only through one-tile doors in a tree, so every door is a true
    gate: solvable, and never solvable without the keys. `keylock` checks it."""
    g, rooms, doors, _ = _sieve(seed, w, h, cell=cell)
    n = len(rooms)
    if n < 2:
        return ["".join(r) for r in g]
    rng = Rng(seed, "lockkey")
    adj = collections.defaultdict(list)
    for a, b, d in doors:
        adj[a].append((b, d))
        adj[b].append((a, d))

    def tree_from(root, cut=None):
        par, order = {root: None}, [root]
        for r in order:
            for m, d in adj[r]:
                if m not in par and d != cut:
                    par[m] = (r, d)
                    order.append(m)
        return par
    s_room = rng.below(n)
    par = tree_from(s_room)
    depth = {s_room: 0}
    for r in par:
        if par[r]:
            depth[r] = depth[par[r][0]] + 1
    e_room = max(sorted(par), key=lambda r: depth[r])
    path, r = [], e_room
    while par[r]:
        path.append(par[r][1])
        r = par[r][0]
    path.reverse()
    on_path = set()
    r = e_room
    while r is not None:
        on_path.add(r)
        r = par[r][0] if par[r] else None
    k = min(locks, len(path), 26)
    gates = [path[(i + 1) * len(path) // (k + 1)] for i in range(k)] if k else []
    used = set()

    def spot(room):
        cells = rooms[room]
        tiles = [(tx, ty) for cx, cy in cells
                 for ty in range(cy * cell + 1, (cy + 1) * cell)
                 for tx in range(cx * cell + 1, (cx + 1) * cell)
                 if g[ty][tx] == FLOOR and (tx, ty) not in used]
        t = tiles[rng.below(len(tiles))]
        used.add(t)
        return t
    for (x, y), ch in ((spot(s_room), "S"), (spot(e_room), "E")):
        g[y][x] = ch
    before = {s_room}
    for i, d in enumerate(gates):
        reach = set(tree_from(s_room, d))
        fresh = sorted(reach - before - {e_room}) or sorted(reach - {e_room})
        side = [r for r in fresh if r not in on_path]
        pool = side or fresh
        kx, ky = spot(pool[rng.below(len(pool))])
        g[ky][kx] = chr(97 + i)
        g[d[1]][d[0]] = chr(65 + i)
        before = reach
    return ["".join(r) for r in g]


def cyclic(seed, w, h, cell=4):
    """Cyclic dungeon (Dormans cycles: lock-and-key cycle with a one-way valve) on
    a `sieve` room tree. S in a random room, E in the farthest room behind door A
    (the last door on the S-to-E path). One extra door through a vertical wall
    closes the longest loop the tree allows on S's side of A; it is a one-way
    valve `>` or `<` that opens from the loop's deep end back toward S. Key a sits
    in the loop room farthest from S, so the player walks out one arc, takes the
    key and returns by the valve shortcut. `keylock` honours the valve (enter and
    leave it only moving in its arrow's direction). If no loop fits, key a goes
    in S's room and there is no valve."""
    g, rooms, doors, walls = _sieve(seed, w, h, cell=cell)
    n = len(rooms)
    if n < 3:
        return ["".join(r) for r in g]
    rng = Rng(seed, "cyclic")
    adj = collections.defaultdict(list)
    for a, b, d in doors:
        adj[a].append((b, d))
        adj[b].append((a, d))
    s_room = rng.below(n)
    par, order = {s_room: None}, [s_room]
    for r in order:
        for m, d in adj[r]:
            if m not in par:
                par[m] = (r, d)
                order.append(m)
    depth = {s_room: 0}
    for r in order[1:]:
        depth[r] = depth[par[r][0]] + 1
    e_room = max(sorted(par), key=lambda r: depth[r])
    lock = par[e_room][1]
    behind, stack = {e_room}, [e_room]
    while stack:
        r = stack.pop()
        for m, d in adj[r]:
            if m not in behind and depth[m] > depth[r]:
                behind.add(m)
                stack.append(m)

    def tree_path(a, b):
        up, x = [], a
        while x is not None:
            up.append(x)
            x = par[x][0] if par[x] else None
        on = {r: i for i, r in enumerate(up)}
        down, y = [], b
        while y not in on:
            down.append(y)
            y = par[y][0]
        return up[:on[y] + 1] + down[::-1]
    tree = {tuple(sorted((a, b))) for a, b, _ in doors}
    best = None
    for (a, b) in sorted(walls):
        if tuple(sorted((a, b))) in tree or a in behind or b in behind:
            continue
        segs = [sg for sg in walls[(a, b)] if sg[2]]
        if not segs:
            continue
        loop = tree_path(a, b)
        if best is None or len(loop) > len(best[0]):
            best = (loop, a, b, segs)
    used = set()

    def spot(room):
        tiles = [(tx, ty) for cx, cy in rooms[room]
                 for ty in range(cy * cell + 1, (cy + 1) * cell)
                 for tx in range(cx * cell + 1, (cx + 1) * cell)
                 if g[ty][tx] == FLOOR and (tx, ty) not in used]
        t = tiles[rng.below(len(tiles))]
        used.add(t)
        return t
    for (x, y), ch in ((spot(s_room), "S"), (spot(e_room), "E")):
        g[y][x] = ch
    g[lock[1]][lock[0]] = "A"
    if best is None:
        kx, ky = spot(s_room)
        g[ky][kx] = "a"
        return ["".join(r) for r in g]
    loop, a, b, segs = best
    cx, cy, _, _ = segs[rng.below(len(segs))]
    vx, vy = (cx + 1) * cell, cy * cell + 1 + rng.below(cell - 1)
    left = a if (cx, cy) in rooms[a] else b
    deep = a if depth[a] >= depth[b] else b
    g[vy][vx] = "<" if deep != left else ">"
    far = max(loop, key=lambda r: (depth[r], -loop.index(r)))
    kx, ky = spot(far)
    g[ky][kx] = "a"
    return ["".join(r) for r in g]


def mission_graph(seed, length=4, locks=2, loops=1, valves=0):
    """Dormans-style mission graph by rewriting, before any space exists. Start:
    S - t1 .. t`length` - E (a chain of task nodes). Rule `lock` (applied `locks`
    times, earliest edge first): turn a main-path edge after the previous lock
    into door A, B.. and hang its key a, b.. as a leaf off a main-path node between
    the previous lock and this one. Rule `loop` (applied `loops` times): beside an
    unlocked main-path edge u-v add two nodes x, y as u - x - y - v, an even
    4-cycle that a grid can embed. Locked edges are never on a loop, so every lock
    is a bridge: a true gate. Rule `valve` (applied `valves` times, at most once per
    loop): mark a loop to get a one-way valve on its side path when rendered, so the
    side path is a return shortcut (Dormans valve). Returns {"nodes": [kind],
    "edges": [(a, b, door)], "rules": [applied rule names], "loops": [[u, x, y, v]],
    "valve_loops": [loop index]}; kind is S, E, t, or a key letter."""
    rng = Rng(seed, "mission")
    nodes = ["S"] + ["t"] * length + ["E"]
    main = list(range(len(nodes)))
    edges = [[main[i], main[i + 1], ""] for i in range(len(main) - 1)]
    rules, k = [], min(locks, length, 26)
    cuts = sorted(rng.shuffle(list(range(1, len(main) - 1)))[:k])
    prev = 0
    for i, c in enumerate(cuts):
        edges[c][2] = chr(65 + i)
        host = main[prev + rng.below(c - prev + 1)]
        nodes.append(chr(97 + i))
        edges.append([host, len(nodes) - 1, ""])
        rules.append("lock")
        prev = c + 1
    free = [i for i in range(len(main) - 1) if not edges[i][2]]
    cycles = []
    for i in sorted(rng.shuffle(free)[:loops]):
        u, v = edges[i][0], edges[i][1]
        nodes += ["t", "t"]
        x, y = len(nodes) - 2, len(nodes) - 1
        edges += [[u, x, ""], [x, y, ""], [y, v, ""]]
        rules.append("loop")
        cycles.append([u, x, y, v])
    vl = []
    if valves and cycles:  # own stream: graphs without valves are unchanged
        vl = sorted(Rng(seed, "mission", "valve").shuffle(list(range(len(cycles))))[:valves])
        rules += ["valve"] * len(vl)
    return {"nodes": nodes, "edges": [tuple(e) for e in edges], "rules": rules,
            "loops": cycles, "valve_loops": vl}


def _embed(graph, cols, rows, rng, cap=20000):
    """Place graph nodes on distinct coarse cells so every edge joins 4-adjacent
    cells: backtracking in BFS order from S, candidates shuffled. None past `cap` steps."""
    n = len(graph["nodes"])
    adj = collections.defaultdict(set)
    for a, b, _ in graph["edges"]:
        adj[a].add(b)
        adj[b].add(a)
    order, seen = [0], {0}
    for u in order:
        for v in sorted(adj[u]):
            if v not in seen:
                seen.add(v)
                order.append(v)
    if len(order) < n or n > cols * rows:
        return None
    pos, used, steps = {}, set(), [0]

    def go(i):
        if i == n:
            return True
        steps[0] += 1
        if steps[0] > cap:
            return False
        u = order[i]
        placed = [pos[v] for v in adj[u] if v in pos]
        if placed:
            px, py = placed[0]
            cand = [(px + dx, py + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))]
            cand = [c for c in cand if 0 <= c[0] < cols and 0 <= c[1] < rows and c not in used
                    and all(abs(c[0] - q[0]) + abs(c[1] - q[1]) == 1 for q in placed)]
        else:
            cand = [(rng.below(cols), rng.below(rows))]
        for c in rng.shuffle(cand):
            pos[u] = c
            used.add(c)
            if go(i + 1):
                return True
            del pos[u]
            used.discard(c)
        return False
    return pos if go(0) else None


def mission(seed, w, h, length=5, locks=2, loops=2, cell=7, valves=0, secrets=0):
    """Grid only; see mission_plan for the graph."""
    return mission_plan(seed, w, h, length, locks, loops, cell, valves, secrets)[0]


def mission_plan(seed, w, h, length=5, locks=2, loops=2, cell=7, valves=0, secrets=0):
    """Mission graph rendered onto rooms (Dormans: mission first, then space). A
    `mission_graph` is embedded on a coarse grid of `cell`-tile cells, one room per
    node with a random inset, one corridor per edge; a door edge gets its door
    glyph where the corridor crosses the cell boundary, a key node holds its key.
    Graph edges are the only connections, so locks stay true gates and loops stay
    loops. If the graph does not fit, loops then locks then length are dropped;
    a grid too small for S and E stays all wall. `keylock` checks it.
    `valves`: valve loops get `>`/`<` on a horizontal side-path corridor, pointing
    from the deeper node back toward S, so the side path is one-way home.
    `secrets`: hidden shortcuts `%` between rooms on 4-adjacent cells that share a
    lock region but are 3+ graph steps apart (never across a door, so gates hold).
    Returns (grid, graph): graph has nodes, edges [a, b, kind] (kind "" corridor,
    A-Z door, ">" valve passable only from a to b, "%" secret), rules and pos."""
    g = [[WALL] * w for _ in range(h)]
    cols, rows = (w - 1) // cell, (h - 1) // cell
    rng = Rng(seed, "mission", "embed")
    tries = [(length, locks, loops)]
    while tries[-1] != (1, 0, 0):
        L, k, o = tries[-1]
        tries.append((L, k, o - 1) if o else (L, k - 1, 0) if k else (L - 1, 0, 0))
    for L, k, o in tries:
        mg = mission_graph(seed, L, k, o, min(valves, o))
        pos = _embed(mg, cols, rows, rng) if cols * rows >= 2 else None
        if pos:
            break
    else:
        return ["".join(r) for r in g], None
    edges = [list(e) for e in mg["edges"]]
    for li in mg["valve_loops"]:
        u, x, y, v = mg["loops"][li]
        for a, b in ((v, y), (y, x), (x, u)):  # side path, walked home: deeper to shallower
            if pos[a][1] == pos[b][1]:
                e = next(e for e in edges if {e[0], e[1]} == {a, b})
                e[0], e[1], e[2] = a, b, ">"
                break
    if secrets:
        srng = Rng(seed, "mission", "secret")
        adj = collections.defaultdict(set)
        for a, b, d in edges:
            if d in ("", ">"):
                adj[a].add(b)
                adj[b].add(a)
        at = {c: u for u, c in pos.items()}

        def dist(a):
            d, q = {a: 0}, collections.deque([a])
            while q:
                x = q.popleft()
                for y in sorted(adj[x]):
                    if y not in d:
                        d[y] = d[x] + 1
                        q.append(y)
            return d
        linked = {frozenset((a, b)) for a, b, _ in edges}
        cand = []
        for u in sorted(pos):
            du = dist(u)
            cx, cy = pos[u]
            for c in ((cx + 1, cy), (cx, cy + 1)):
                v = at.get(c)
                if v is not None and frozenset((u, v)) not in linked and du.get(v, 0) >= 3:
                    cand.append((u, v))
        for u, v in srng.shuffle(cand)[:secrets]:
            edges.append([u, v, "%"])
    rect = {}
    for u, (cx, cy) in pos.items():
        x0, y0 = cx * cell + 1, cy * cell + 1
        x1, y1 = x0 + cell - 2, y0 + cell - 2
        mid = (x0 + cell // 2 - 1, y0 + cell // 2 - 1)
        if cell > 5:
            x0, y0 = x0 + rng.below(2), y0 + rng.below(2)
            x1, y1 = x1 - rng.below(2), y1 - rng.below(2)
        rect[u] = (x0, y0, x1, y1, mid)
        for ty in range(y0, y1 + 1):
            for tx in range(x0, x1 + 1):
                g[ty][tx] = FLOOR
    for a, b, door in edges:
        (ax, ay), (bx, by) = pos[a], pos[b]
        if door == ">" and ax > bx:
            door = "<"
        if (ax, ay) > (bx, by):
            a, b, ax, ay, bx, by = b, a, bx, by, ax, ay
        ma, mb = rect[a][4], rect[b][4]
        if ax != bx:
            y = ma[1]
            for x in range(ma[0], mb[0] + 1):
                g[y][x] = FLOOR if g[y][x] == WALL else g[y][x]
            gate = (bx * cell, y)
        else:
            x = ma[0]
            for y in range(ma[1], mb[1] + 1):
                g[y][x] = FLOOR if g[y][x] == WALL else g[y][x]
            gate = (x, by * cell)
        if door:
            g[gate[1]][gate[0]] = door
    for u, kind in enumerate(mg["nodes"]):
        if kind != "t":
            x0, y0, x1, y1, mid = rect[u]
            spots = [(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1) if (x, y) != mid]
            x, y = spots[rng.below(len(spots))] if spots else mid
            g[y][x] = kind
    graph = {"nodes": mg["nodes"], "edges": edges, "rules": mg["rules"] + ["secret"] * sum(
        e[2] == "%" for e in edges), "pos": {str(u): list(c) for u, c in sorted(pos.items())}}
    return ["".join(r) for r in g], graph


def _hbw_tile(seed, kind, sig, variant, n):
    """One Wang tile of the tileset: a brick 2n x n (kind 'H') or n x 2n ('V') with
    walls on its rim, a door at the middle of every open unit edge, a room and L
    corridors from each door to the room. Depends only on (seed, kind, sig, variant)."""
    bw, bh = (2 * n, n) if kind == "H" else (n, 2 * n)
    rng = Rng(seed, "hbw-tile", kind, sig, variant)
    t = [[WALL] * bw for _ in range(bh)]
    rw, rh = rng.range(2, max(2, bw - 4)), rng.range(2, max(2, bh - 4))
    rx, ry = rng.range(1, bw - 1 - rw), rng.range(1, bh - 1 - rh)
    for y in range(ry, ry + rh):
        for x in range(rx, rx + rw):
            t[y][x] = FLOOR
    cx, cy = rx + rw // 2, ry + rh // 2
    for (dx, dy) in _hbw_doors(kind, sig, n):
        x, y = dx, dy
        t[y][x] = FLOOR
        ix, iy = min(max(x, 1), bw - 2), min(max(y, 1), bh - 2)
        horiz_first = rng.chance(1, 2)
        for step in (0, 1):
            if (step == 0) == horiz_first:
                while ix != cx:
                    t[iy][ix] = FLOOR
                    ix += 1 if cx > ix else -1
            else:
                while iy != cy:
                    t[iy][ix] = FLOOR
                    iy += 1 if cy > iy else -1
        t[iy][ix] = FLOOR
    return t


def _hbw_edges(kind):
    """Unit edges of a brick, in a fixed order: (side, unit index). H has 2 top, 2 bottom,
    1 left, 1 right; V has 1 top, 1 bottom, 2 left, 2 right."""
    if kind == "H":
        return [("N", 0), ("N", 1), ("S", 0), ("S", 1), ("W", 0), ("E", 0)]
    return [("N", 0), ("S", 0), ("W", 0), ("W", 1), ("E", 0), ("E", 1)]


def _hbw_doors(kind, sig, n):
    bw, bh = (2 * n, n) if kind == "H" else (n, 2 * n)
    out = []
    for bit, (side, i) in enumerate(_hbw_edges(kind)):
        if not sig >> bit & 1:
            continue
        m = i * n + n // 2
        out.append({"N": (m, 0), "S": (m, bh - 1), "W": (0, m), "E": (bw - 1, m)}[side])
    return out


def herringbone(seed, w, h, n=6, variants=4, edge_open=60):
    """Herringbone Wang tiles (Sean Barrett, 2010). Bricks of 2x1 units lie in a
    herringbone: unit cell (u, v) belongs to a horizontal brick when (u - v) mod 4 is 0
    or 1, to a vertical one when it is 2 or 3. Every unit edge between two bricks gets
    a colour (open or shut) from a coordinate hash, so both bricks see the same colour
    and the Wang constraint holds by construction, in any order and for any chunk. Each
    brick takes one of `variants` tiles drawn for its kind and edge signature; the
    largest connected region is kept."""
    g = [[WALL] * w for _ in range(h)]

    def edge(ax, ay, bx, by):  # canonical unit edge between unit cells a and b
        a, b = sorted([(ax, ay), (bx, by)])
        return hash2((seed, "hbw-edge"), a[0] * 100003 + a[1], b[0] * 100003 + b[1]) * 100 < edge_open

    for v in range(-2, h // n + 3):
        for u in range(-2, w // n + 3):
            d = (u - v) % 4
            if d == 0:
                kind, cells = "H", [(u, v), (u + 1, v)]
                nbr = [((u, v - 1), (u, v)), ((u + 1, v - 1), (u + 1, v)), ((u, v + 1), (u, v)),
                       ((u + 1, v + 1), (u + 1, v)), ((u - 1, v), (u, v)), ((u + 2, v), (u + 1, v))]
            elif d == 3:
                kind, cells = "V", [(u, v), (u, v + 1)]
                nbr = [((u, v - 1), (u, v)), ((u, v + 2), (u, v + 1)), ((u - 1, v), (u, v)),
                       ((u - 1, v + 1), (u, v + 1)), ((u + 1, v), (u, v)), ((u + 1, v + 1), (u, v + 1))]
            else:
                continue
            sig = sum(1 << i for i, (o, c) in enumerate(nbr) if edge(o[0], o[1], c[0], c[1]))
            var = int(hash2((seed, "hbw-pick"), u, v) * variants)
            t = _hbw_tile(seed, kind, sig, var, n)
            ox, oy = u * n, v * n
            for ty, row in enumerate(t):
                y = oy + ty
                if 0 < y < h - 1:
                    for tx, c in enumerate(row):
                        x = ox + tx
                        if 0 < x < w - 1 and c == FLOOR:
                            g[y][x] = FLOOR
    regions = flood_regions(g)
    if regions:
        keep = set(max(regions, key=len))
        g = [[FLOOR if (x, y) in keep else WALL for x in range(w)] for y in range(h)]
    return ["".join(r) for r in g]


def floorplan(seed, w, h, min_room=3, max_room=9, loops=1, notch=50):
    """Building floorplan by recursive room subdivision: the footprint is split
    along its longer side by one-tile walls until every room is at most `max_room`
    wide and tall (never under `min_room`), a corner room may be cut away for an
    L-shaped footprint (`notch` percent), a random spanning tree over shared walls
    puts one door + in each tree wall plus `loops` extra doors, and the front
    entrance + opens the bottom outer wall. Every room is reachable by construction."""
    return ["".join(r) for r in _floorplan(seed, w, h, min_room, max_room, loops, notch)[0]]


def _floorplan(seed, w, h, min_room=3, max_room=9, loops=1, notch=50):
    """floorplan() parts: (grid rows as lists, rooms as (x0, y0, x1, y1) inclusive
    floor rects, doors as (room a, room b, (x, y)); room b is -1 for the entrance)."""
    rng = Rng(seed, "floorplan")
    g = [[WALL] * w for _ in range(h)]
    if w < min_room + 2 or h < min_room + 2:
        return g, [], []
    rooms, stack = [], [(1, 1, w - 2, h - 2)]
    while stack:
        x0, y0, x1, y1 = stack.pop()
        rw, rh = x1 - x0 + 1, y1 - y0 + 1
        can_v, can_h = rw >= 2 * min_room + 1, rh >= 2 * min_room + 1
        must = rw > max_room or rh > max_room
        if not (can_v or can_h) or (not must and not rng.chance(1, 3)):
            rooms.append((x0, y0, x1, y1))
            continue
        vert = can_v and (not can_h or rw > rh or (rw == rh and rng.chance(1, 2)))
        if vert:
            c = rng.range(x0 + min_room, x1 - min_room)
            stack += [(x0, y0, c - 1, y1), (c + 1, y0, x1, y1)]
        else:
            c = rng.range(y0 + min_room, y1 - min_room)
            stack += [(x0, y0, x1, c - 1), (x0, c + 1, x1, y1)]
    rooms.sort(key=lambda r: (r[1], r[0]))
    def shared(a, b):
        """door cells in the one-tile wall between rooms a and b (corners excluded)."""
        (ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1) = a, b
        if ax1 + 2 == bx0 or bx1 + 2 == ax0:
            x = ax1 + 1 if ax1 + 2 == bx0 else bx1 + 1
            return [(x, y) for y in range(max(ay0, by0), min(ay1, by1) + 1)]
        if ay1 + 2 == by0 or by1 + 2 == ay0:
            y = ay1 + 1 if ay1 + 2 == by0 else by1 + 1
            return [(x, y) for x in range(max(ax0, bx0), min(ax1, bx1) + 1)]
        return []
    n = len(rooms)
    adj = {}
    for i in range(n):
        for j in range(i + 1, n):
            cells = shared(rooms[i], rooms[j])
            if cells:
                adj[(i, j)] = cells
    alive = set(range(n))
    def connected(keep):
        keep = sorted(keep)
        seen, todo = {keep[0]}, [keep[0]]
        while todo:
            a = todo.pop()
            for (i, j) in adj:
                for u, v in ((i, j), (j, i)):
                    if u == a and v in keep and v not in seen:
                        seen.add(v)
                        todo.append(v)
        return len(seen) == len(keep)
    if n > 3 and rng.below(100) < notch:
        corner = [i for i, (x0, y0, x1, y1) in enumerate(rooms)
                  if (x0 == 1 or x1 == w - 2) and (y0 == 1 or y1 == h - 2) and y1 != h - 2]
        for i in rng.shuffle(corner):
            if connected(alive - {i}):
                alive.discard(i)
                break
    for i in alive:
        x0, y0, x1, y1 = rooms[i]
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                g[y][x] = FLOOR
    edges = rng.shuffle(sorted(e for e in adj if e[0] in alive and e[1] in alive))
    parent = {i: i for i in alive}
    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    doors, spare = [], []
    for a, b in edges:
        ra, rb = find(a), find(b)
        if ra == rb:
            spare.append((a, b))
            continue
        parent[ra] = rb
        doors.append((a, b, rng.pick(adj[(a, b)])))
    for a, b in spare[:loops]:
        doors.append((a, b, rng.pick(adj[(a, b)])))
    front = [i for i in sorted(alive) if rooms[i][3] == h - 2]
    if front:
        i = rng.pick(front)
        doors.append((i, -1, (rng.range(rooms[i][0], rooms[i][2]), h - 1)))
    for _, _, (x, y) in doors:
        g[y][x] = "+"
    keep = sorted(alive)
    ix = {r: k for k, r in enumerate(keep)}
    ix[-1] = -1
    return g, [rooms[i] for i in keep], [(ix[a], ix[b], c) for a, b, c in doors]


# ---- prefab
# Prefab stitching: hand-made room templates with door sockets (+ on the rim) are
# attached socket to socket. A candidate is rotated, aligned so its door sits on the
# open socket, and rejected if any of its cells lands on a different existing cell
# (walls may share walls; floors may not overlap anything). Unused sockets close.
PREFABS = [
    ["#####", "#...#", "+...+", "#...#", "##+##"],
    ["#######", "#.....#", "+.....+", "#.....#", "###+###"],
    ["###+###", "#.....#", "#.###.#", "+.###.+", "#.###.#", "#.....#", "###+###"],
    ["###", "+.+", "###"],
    ["#+#", "#.#", "#.#", "#.#", "#+#"],
    ["#+###", "#...#", "#...+", "#...#", "#####"],
    ["####+####", "#.......#", "+.......#", "#.......#", "#########"],
    ["###+###", "##...##", "+.....+", "##...##", "###+###"],
]
_DIRS = {(0, -1): "N", (1, 0): "E", (0, 1): "S", (-1, 0): "W"}


def prefab_rotate(rows):
    h, w = len(rows), len(rows[0])
    return ["".join(rows[h - 1 - y][x] for y in range(h)) for x in range(w)]


def prefab_sockets(rows):
    """Door cells on the rim with their outward direction."""
    h, w = len(rows), len(rows[0])
    out = []
    for y in range(h):
        for x in range(w):
            if rows[y][x] == "+":
                d = (0, -1) if y == 0 else (0, 1) if y == h - 1 else (-1, 0) if x == 0 else (1, 0) if x == w - 1 else None
                if d:
                    out.append((x, y, d))
    return out


def prefab_variants(prefabs):
    out = []
    for i, p in enumerate(prefabs):
        seen, r = set(), p
        for _ in range(4):
            key = tuple(r)
            if key not in seen:
                seen.add(key)
                out.append((i, r))
            r = prefab_rotate(r)
    return out


def prefab_parse(text):
    blocks, cur = [], []
    for ln in text.splitlines() + [""]:
        ln = ln.rstrip()
        if ln.strip():
            cur.append(ln)
        elif cur:
            wd = max(len(r) for r in cur)
            blocks.append([r.ljust(wd, " ") for r in cur])
            cur = []
    for b in blocks:
        if not prefab_sockets(b):
            raise ValueError("prefab without a rim door socket (+):\n" + "\n".join(b))
    return blocks


def prefab_stitch(seed, w, h, prefabs=None, rooms=40, tries=30):
    """Returns (grid rows, info). info: placed rooms [(prefab, x, y, rows)], links, rejections."""
    prefabs = prefabs or PREFABS
    rng = Rng(seed, "prefab")
    var = prefab_variants(prefabs)
    cell = {}
    placed, links = [], []
    rej = {"overlap": 0, "bounds": 0, "no_fit": 0}

    def fits(rows, ox, oy, door):
        for y, row in enumerate(rows):
            for x, ch in enumerate(row):
                if ch == " ":
                    continue
                gx, gy = ox + x, oy + y
                if not (0 <= gx < w and 0 <= gy < h):
                    return "bounds"
                old = cell.get((gx, gy))
                if old is None or (gx, gy) == door or (old == "#" and ch == "#"):
                    continue
                return "overlap"
        return None

    def stamp(i, rows, ox, oy):
        placed.append((i, ox, oy, rows))
        k = len(placed) - 1
        for y, row in enumerate(rows):
            for x, ch in enumerate(row):
                if ch != " ":
                    cell.setdefault((ox + x, oy + y), ch)
        for x, y, d in prefab_sockets(rows):
            if (ox + x, oy + y) not in linked:
                open_.append((ox + x, oy + y, d, k))

    linked = set()
    open_ = []
    i, rows = var[rng.below(len(var))]
    stamp(i, rows, (w - len(rows[0])) // 2, (h - len(rows)) // 2)
    while open_ and len(placed) < rooms:
        sx, sy, d, owner = open_.pop(rng.below(len(open_)))
        if (sx, sy) in linked:
            continue
        ok = False
        for _ in range(tries):
            i, rows = var[rng.below(len(var))]
            socks = [s for s in prefab_sockets(rows) if s[2] == (-d[0], -d[1])]
            if not socks:
                continue
            px, py, _ = rng.pick(socks)
            ox, oy = sx - px, sy - py
            why = fits(rows, ox, oy, (sx, sy))
            if why:
                rej[why] += 1
                continue
            linked.add((sx, sy))
            links.append((owner, len(placed), sx, sy))
            stamp(i, rows, ox, oy)
            ok = True
            break
        if not ok:
            rej["no_fit"] += 1
            cell[(sx, sy)] = "#"
    for sx, sy, d, owner in open_:
        if (sx, sy) not in linked:
            cell[(sx, sy)] = "#"
    g = [[cell.get((x, y), "#") for x in range(w)] for y in range(h)]
    for y in range(h):
        for x in range(w):
            if g[y][x] == " ":
                g[y][x] = "#"
    return ["".join(r) for r in g], {"placed": placed, "links": links, "rejections": rej}


def prefab(seed, w, h, rooms=40):
    return prefab_stitch(seed, w, h, rooms=rooms)[0]


def prefab_stats(grid, info, prefabs=None):
    """Independent checks: every room re-stamped matches the grid (no floor overlap),
    every link is a door shared by two rooms, every door has floor on both sides,
    and all floor is one 4-connected region."""
    breaks = 0
    owner = {}
    for k, (i, ox, oy, rows) in enumerate(info["placed"]):
        for y, row in enumerate(rows):
            for x, ch in enumerate(row):
                if ch == ".":
                    if (ox + x, oy + y) in owner or grid[oy + y][ox + x] != ".":
                        breaks += 1
                    owner[(ox + x, oy + y)] = k
    for a_, b_, x, y in info["links"]:
        if grid[y][x] != "+":
            breaks += 1
    h, w = len(grid), len(grid[0])
    for y in range(h):
        for x in range(w):
            if grid[y][x] == "+":
                n = [grid[y + dy][x + dx] if 0 <= x + dx < w and 0 <= y + dy < h else "#"
                     for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))]
                if not ((n[0] != "#" and n[1] != "#") or (n[2] != "#" and n[3] != "#")):
                    breaks += 1
    regions = flood_regions(grid)
    floor = sum(r.count(".") for r in grid)
    return {"rooms": len(info["placed"]), "doors": len(info["links"]), "regions": len(regions),
            "connected": len(regions) == 1, "floor_share": round(floor / float(w * h), 3),
            "prefab_use": dict(collections.Counter(str(p[0]) for p in info["placed"])),
            "rejections": info["rejections"], "rule_breaks": breaks + (len(regions) != 1)}


def prefab_range(n, w, h, prefabs=None, rooms=40):
    rows, outs = [], set()
    for s in range(1, n + 1):
        g, info = prefab_stitch(s, w, h, prefabs, rooms)
        st = prefab_stats(g, info, prefabs)
        rows.append(st)
        outs.add("\n".join(g))
    rm = sorted(r["rooms"] for r in rows)
    return {"seeds": n, "rule_breaks": sum(r["rule_breaks"] for r in rows),
            "disconnected": sum(not r["connected"] for r in rows),
            "rooms_min": rm[0], "rooms_p50": rm[len(rm) // 2], "rooms_max": rm[-1],
            "overlap_rejections": sum(r["rejections"]["overlap"] for r in rows),
            "distinct": len(outs)}


GENERATORS = {
    "cave": lambda s, w, h: cave(s, w, h),
    "bsp": lambda s, w, h: bsp(s, w, h),
    "walk": lambda s, w, h: walk(s, w, h),
    "maze": lambda s, w, h: maze(s, w, h),
    "prim": lambda s, w, h: prim(s, w, h),
    "dla": lambda s, w, h: dla(s, w, h),
    "spacecol": lambda s, w, h: spacecol(s, w, h),
    "rogue": lambda s, w, h: rogue(s, w, h),
    "sieve": lambda s, w, h: sieve(s, w, h),
    "ruin": lambda s, w, h: ruin(s, w, h),
    "lockkey": lambda s, w, h: lockkey(s, w, h),
    "cyclic": lambda s, w, h: cyclic(s, w, h),
    "mission": lambda s, w, h: mission(s, w, h),
    "herringbone": lambda s, w, h: herringbone(s, w, h),
    "floorplan": lambda s, w, h: floorplan(s, w, h),
    "prefab": lambda s, w, h: prefab(s, w, h),
}


# ---- wfc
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


# ---- lsystem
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


# ---- loot tables

def prd_c(p):
    """Pseudo-random distribution constant: the per-try increment C whose
    average rate (chance C*k on the k-th try since the last hit) equals p."""
    def rate(c):
        q, ev, k = 1.0, 0.0, 1
        while True:
            hit = min(1.0, c * k)
            ev += k * q * hit
            q *= 1 - hit
            if hit >= 1.0:
                return 1.0 / ev
            k += 1
    lo, hi = 0.0, p
    for _ in range(60):
        mid = (lo + hi) / 2
        if rate(mid) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def loot(seed, table, n, mode="roll"):
    """n draws from {item: integer weight}. roll: independent weighted draws.
    bag: shuffle bag holding each item weight times, refilled when empty, so
    every full bag gives exact proportions. prd: table must be {item: w, miss: w}
    style two entries; the first is the hit with chance w/total under a
    pseudo-random distribution (droughts bounded by ceil(1/C) tries)."""
    rng = Rng(seed, "loot", mode)
    items = list(table)
    weights = [int(table[k]) for k in items]
    if not items or min(weights) < 0 or sum(weights) <= 0:
        raise ValueError("weights must be non-negative integers with a positive sum")
    out = []
    if mode == "roll":
        out = [items[rng.weighted(weights)] for _ in range(n)]
    elif mode == "bag":
        bag = []
        while len(out) < n:
            if not bag:
                bag = [k for k, w in zip(items, weights) for _ in range(w)]
                bag = rng.shuffle(bag)
            out.append(bag.pop())
    elif mode == "prd":
        if len(items) != 2:
            raise ValueError("prd needs exactly two entries: hit then miss")
        c = prd_c(weights[0] / float(sum(weights)))
        k = 1
        for _ in range(n):
            if rng.unit() < c * k:
                out.append(items[0])
                k = 1
            else:
                out.append(items[1])
                k += 1
    else:
        raise ValueError("mode must be roll, bag or prd")
    return out


def loot_stats(draws, items):
    counts = {k: draws.count(k) for k in items}
    drought = {}
    for k in items:
        gap = best = 0
        for d in draws:
            gap = 0 if d == k else gap + 1
            best = max(best, gap)
        drought[k] = best
    return {"n": len(draws), "counts": counts, "longest_drought": drought}


# ---- pieces (Tetris randomizers)
PIECES = "IJLOSTZ"
PIECE_MODES = ["random", "nes", "bag7", "bag14", "tgm1", "tgm2", "tgm3"]


def pieces(seed, n=70, mode="bag7"):
    """Tetromino sequence from a named randomizer. random: uniform. nes: one reroll (8-sided die,
    reroll on the 8th face or a repeat). bag7/bag14: shuffle 1 or 2 copies of the set, deal, refill.
    tgm1: history of 4 (starts ZZZZ), up to 4 rolls to miss it. tgm2: history starts ZSZS, 6 rolls.
    tgm3: 35-piece pool (5 of each), 6 rolls against the history, and each pick's pool slot is
    replaced by the piece waiting longest (drought-weighted). TGM modes never open on S, Z or O."""
    if mode not in PIECE_MODES:
        raise ValueError("mode must be one of " + ", ".join(PIECE_MODES))
    rng = Rng(seed, "pieces", mode)
    out = []
    if mode == "random":
        return [rng.pick(PIECES) for _ in range(n)]
    if mode == "nes":
        prev = None
        for _ in range(n):
            i = rng.below(8)
            if i == 7 or PIECES[i] == prev:
                i = rng.below(7)
            prev = PIECES[i]
            out.append(prev)
        return out
    if mode in ("bag7", "bag14"):
        bag = []
        while len(out) < n:
            if not bag:
                bag = rng.shuffle(PIECES * (1 if mode == "bag7" else 2))
            out.append(bag.pop())
        return out
    hist = list("ZZZZ" if mode == "tgm1" else "ZSZS")
    rolls = 4 if mode == "tgm1" else 6
    pool = [p for p in PIECES for _ in range(5)]
    wait = {p: 0 for p in PIECES}
    for k in range(n):
        if k == 0:
            pc = rng.pick("IJLT")
            idx = None
        else:
            for r in range(rolls):
                if mode == "tgm3":
                    idx = rng.below(len(pool))
                    pc = pool[idx]
                else:
                    pc = rng.pick(PIECES)
                if pc not in hist or r == rolls - 1:
                    break
                if mode == "tgm3":
                    pool[idx] = max(PIECES, key=lambda p: (wait[p], -PIECES.index(p)))
        if mode == "tgm3":
            for p in PIECES:
                wait[p] += 1
            wait[pc] = 0
            if idx is not None:
                pool[idx] = max(PIECES, key=lambda p: (wait[p], -PIECES.index(p)))
        hist = hist[1:] + [pc]
        out.append(pc)
    return out


def piece_stats(seq, window=7):
    """Droughts and floods: longest gap without each piece (counted from the start), the longest run
    of one piece, most copies of one piece in any `window` pieces, longest S/Z-only run, repeats."""
    n = len(seq)
    counts = {p: seq.count(p) for p in PIECES}
    gaps = {}
    for p in PIECES:
        last, best = -1, 0
        for i, q in enumerate(seq):
            if q == p:
                best = max(best, i - last - 1)
                last = i
        gaps[p] = max(best, n - last - 1)
    run = snake = cur = sz = 0
    for i, q in enumerate(seq):
        cur = cur + 1 if i and q == seq[i - 1] else 1
        run = max(run, cur)
        sz = sz + 1 if q in "SZ" else 0
        snake = max(snake, sz)
    flood = 0
    for i in range(max(1, n - window + 1)):
        w = seq[i:i + window]
        flood = max([flood] + [w.count(p) for p in PIECES])
    return {"n": n, "counts": counts, "max_drought": max(gaps.values()) if n else 0, "drought": gaps,
            "longest_run": run, "flood": flood, "snake_run": snake,
            "repeats": sum(1 for i in range(1, n) if seq[i] == seq[i - 1])}


def pieces_compare(seeds=20, n=700, modes=None):
    """Worst case and mean of each stat over seeds 1..N for every mode; chi2 of counts vs uniform."""
    rows = {}
    for m in modes or PIECE_MODES:
        st = [piece_stats(pieces(sd, n, m)) for sd in range(1, seeds + 1)]
        tot = {p: sum(s["counts"][p] for s in st) for p in PIECES}
        exp = sum(tot.values()) / 7.0
        rows[m] = {"max_drought": max(s["max_drought"] for s in st),
                   "mean_max_drought": round(sum(s["max_drought"] for s in st) / seeds, 2),
                   "longest_run": max(s["longest_run"] for s in st),
                   "flood": max(s["flood"] for s in st),
                   "snake_run": max(s["snake_run"] for s in st),
                   "repeat_rate": round(sum(s["repeats"] for s in st) / float(seeds * max(1, n - 1)), 4),
                   "chi2": round(sum((tot[p] - exp) ** 2 / exp for p in PIECES), 2)}
    return {"seeds": seeds, "n": n, "modes": rows}


# ---- platform (Spelunky-style room stitching)
def _plat_solid(g, x, y):
    return not (0 <= y < len(g) and 0 <= x < len(g[0])) or g[y][x] == "#"


def plat_moves(g, jump=3, reach=4):
    """Standing cells (open, solid below) and a move function: walk one step (then fall), or jump up
    k <= jump cells and travel d <= reach cells sideways at that height, falling straight down after
    any step. Returns (stand(x, y) -> bool, moves(x, y) -> [(nx, ny, is_jump)])."""
    def fall(x, y):
        while not _plat_solid(g, x, y + 1):
            y += 1
        return x, y

    def moves(x, y):
        out = []
        for dx in (-1, 1):
            for k in range(jump + 1):
                if k and _plat_solid(g, x, y - k):
                    break
                for d in range(1, (reach if k else 1) + 1):
                    nx = x + dx * d
                    if _plat_solid(g, nx, y - k):
                        break
                    fx, fy = fall(nx, y - k)
                    out.append((fx, fy, 1 if k else 0))
        return out

    return (lambda x, y: not _plat_solid(g, x, y) and _plat_solid(g, x, y + 1)), moves


def plat_reach(g, start, jump=3, reach=4):
    """0-1 BFS from a standing start: {cell: fewest jumps to stand there}."""
    _, moves = plat_moves(g, jump, reach)
    dist = {start: 0}
    dq = collections.deque([start])
    while dq:
        c = dq.popleft()
        for nx, ny, j in moves(*c):
            nd = dist[c] + j
            if (nx, ny) not in dist or nd < dist[(nx, ny)]:
                dist[(nx, ny)] = nd
                (dq.append if j else dq.appendleft)((nx, ny))
    return dist


def platform(seed, rooms_w=4, rooms_h=4, room_w=10, room_h=8, jump=3, reach=4, chunks=4, tries=12):
    """Spelunky-style level: a solution path through a rooms_w x rooms_h room grid is chosen first
    (start in the top row, wander left/right, drop down, exit in the bottom row), every room gets
    openings (path rooms the ones the path needs, side rooms random), then random chunks (floating
    ledges, floor blocks) fill each room. A platformer reachability BFS (walk, fall, jump up to
    `jump` and `reach` across) must reach E from S; if not, the path room at the break and the one
    before it are re-rolled, and after `tries` failures cleared to bare floor, which always passes."""
    if rooms_w < 1 or rooms_h < 1 or room_w < 7 or room_h < 5 or jump < 1 or reach < 1:
        raise ValueError("platform: need rooms >= 1x1, room >= 7x5, jump and reach >= 1")
    rng = Rng(seed, "platform")
    # 1. solution path
    cx, cy = rng.below(rooms_w), 0
    path = [(cx, cy)]
    opens = {(x, y): set() for x in range(rooms_w) for y in range(rooms_h)}
    d = rng.pick((-1, 1))
    while True:
        r = rng.below(5)
        if r == 0 or not (0 <= cx + d < rooms_w):
            if cy == rooms_h - 1:
                if not (0 <= cx + d < rooms_w):
                    break
                if r == 0:
                    break
            else:
                opens[(cx, cy)].add("D")
                cy += 1
                opens[(cx, cy)].add("U")
                path.append((cx, cy))
                d = rng.pick((-1, 1))
                continue
        if (cx + d, cy) in path:
            d = -d
            continue
        opens[(cx, cy)].add("R" if d > 0 else "L")
        cx += d
        opens[(cx, cy)].add("L" if d > 0 else "R")
        path.append((cx, cy))
    onpath = set(path)
    dcol = {}
    for a, b in zip(path, path[1:]):
        if b[1] > a[1]:
            up = dcol.get((a[0], a[1] - 1), -9) if "U" in opens[a] else -9
            cols = [c for c in range(1, room_w - 2) if abs(c - up) >= 2]
            dcol[a] = rng.pick(cols)
    for y in range(rooms_h):
        for x in range(rooms_w - 1):
            if (x, y) not in onpath or (x + 1, y) not in onpath:
                if rng.chance(1, 2):
                    opens[(x, y)].add("R")
                    opens[(x + 1, y)].add("L")
    W, H = rooms_w * room_w + 2, rooms_h * room_h + 1
    g = [["."] * W for _ in range(H)]

    def origin(rx, ry):
        return 1 + rx * room_w, 1 + ry * room_h

    def build(rx, ry, flat):
        x0, y0 = origin(rx, ry)
        op = opens[(rx, ry)]
        for y in range(y0, y0 + room_h):
            for x in range(x0, x0 + room_w):
                g[y][x] = "."
        for x in range(x0, x0 + room_w):
            g[y0 + room_h - 1][x] = "#"
        door = range(y0 + room_h - 4, y0 + room_h - 1)
        for side, x in (("L", x0), ("R", x0 + room_w - 1)):
            for y in range(y0, y0 + room_h - 1):
                if side not in op or y not in door:
                    g[y][x] = "#"
        if not flat:
            for _ in range(rng.range(1, chunks)):
                if rng.chance(1, 2):
                    lw = rng.range(2, 4)
                    lx = rng.range(x0 + 1, x0 + room_w - 1 - lw)
                    ly = rng.range(y0 + 1, y0 + room_h - 4)
                    for x in range(lx, lx + lw):
                        g[ly][x] = "#"
                else:
                    bw, bh = rng.range(1, 2), rng.range(1, 2)
                    bx = rng.range(x0 + 1, x0 + room_w - 1 - bw)
                    for x in range(bx, bx + bw):
                        for y in range(y0 + room_h - 1 - bh, y0 + room_h - 1):
                            g[y][x] = "#"
        if "D" in op:
            for x in (x0 + dcol[(rx, ry)], x0 + dcol[(rx, ry)] + 1):
                g[y0 + room_h - 1][x] = "."
        if "U" in op:
            for x in (x0 + dcol[(rx, ry - 1)], x0 + dcol[(rx, ry - 1)] + 1):
                for y in range(y0, y0 + room_h - 1):
                    g[y][x] = "."

    for ry in range(rooms_h):
        for rx in range(rooms_w):
            build(rx, ry, False)
    for x in range(W):
        g[0][x] = "#"
        g[H - 1][x] = "#"
    for y in range(H):
        g[y][0] = g[y][W - 1] = "#"

    def place(room, avoid=()):
        x0, y0 = origin(*room)
        fy = y0 + room_h - 2
        bad = set()
        for k in ((room[0], room[1] - 1), room):
            if k in dcol:
                bad |= {x0 + dcol[k] + i for i in (-1, 0, 1, 2)}
        cols = [x for x in range(x0 + 1, x0 + room_w - 1) if x not in bad and x not in avoid]
        x = rng.pick(cols)
        g[fy][x] = "."
        g[fy - 1][x] = "." if fy - 1 > y0 else g[fy - 1][x]
        return x, fy

    sx, sy = place(path[0])
    ex, ey = place(path[-1], (sx - 1, sx, sx + 1))
    repairs = cleared = 0
    fails = {}
    while True:
        dist = plat_reach(g, (sx, sy), jump, reach)
        if (ex, ey) in dist:
            break
        seen = {(rx, ry) for (x, y) in dist for rx, ry in [((x - 1) // room_w, (y - 1) // room_h)]}
        j = next(i for i, rm in enumerate(path) if rm not in seen and i > 0) if any(
            rm not in seen for rm in path[1:]) else len(path) - 1
        tgt = path[j] if fails.get(j, 0) % 2 == 0 or j == 0 else path[j - 1]
        fails[j] = fails.get(j, 0) + 1
        flat = fails[j] > tries
        if flat:
            build(*path[j], True)
            build(*path[max(0, j - 1)], True)
            cleared += 1
        else:
            build(*tgt, False)
            repairs += 1
        for (x, y) in ((sx, sy), (ex, ey)):
            g[y][x] = "."
            if g[y - 1][x] == "#" and y - 1 > 0:
                g[y - 1][x] = "."
        if cleared > len(path) + 2:
            raise RuntimeError("platform: repair did not converge")
    g[sy][sx], g[ey][ex] = "S", "E"
    return {"rows": ["".join(r) for r in g], "path": [list(p) for p in path], "room": [room_w, room_h],
            "jump": jump, "reach": reach, "repairs": repairs, "cleared": cleared,
            "openings": {"%d,%d" % k: "".join(sorted(v)) for k, v in sorted(opens.items())}}


def platform_stats(lvl):
    """Independent re-check of a platform level read from its rows: one S, one E, solid border,
    S and E standing, E reachable from S by the jump physics, every path room adjacent to the next
    with the joining openings, and the player can stand in every path room. Also fewest jumps."""
    rows = lvl["rows"]
    g = [list(r.replace("S", ".").replace("E", ".")) for r in rows]
    H, W = len(g), len(g[0])
    find = lambda ch: [(x, y) for y, r in enumerate(rows) for x, c in enumerate(r) if c == ch]
    s, e = find("S"), find("E")
    breaks = []
    if len(s) != 1 or len(e) != 1:
        return {"rule_breaks": ["S or E count"], "jumps": None, "reached_cells": 0, "path_rooms": len(lvl["path"]),
                "drops": 0, "solid": 0}
    s, e = s[0], e[0]
    if any(g[0][x] != "#" or g[H - 1][x] != "#" for x in range(W)) or any(
            g[y][0] != "#" or g[y][W - 1] != "#" for y in range(H)):
        breaks.append("border not solid")
    stand, _ = plat_moves(g, lvl["jump"], lvl["reach"])
    if not stand(*s) or not stand(*e):
        breaks.append("S or E not standing")
    dist = plat_reach(g, s, lvl["jump"], lvl["reach"])
    if e not in dist:
        breaks.append("E unreachable")
    rw, rh = lvl["room"]
    path = [tuple(p) for p in lvl["path"]]
    seen = {((x - 1) // rw, (y - 1) // rh) for (x, y) in dist}
    for a, b in zip(path, path[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        if (abs(dx) + abs(dy) != 1) or dy < 0:
            breaks.append("path step %s->%s" % (a, b))
    for p in path:
        if p not in seen:
            breaks.append("path room %s not reached" % (p,))
    if len(set(path)) != len(path):
        breaks.append("path revisits a room")
    return {"rule_breaks": breaks, "jumps": dist.get(e), "reached_cells": len(dist),
            "path_rooms": len(path), "drops": sum(1 for a, b in zip(path, path[1:]) if b[1] > a[1]),
            "solid": round(sum(r.count("#") for r in rows) / float(W * H), 3)}


# ---- item affixes
def _affix_check(spec):
    rar = spec.get("rarities")
    aff = spec.get("affixes")
    if not isinstance(rar, dict) or not rar or not isinstance(aff, list) or not aff:
        raise ValueError("spec needs a non-empty 'rarities' object and 'affixes' list")
    for name, r in rar.items():
        lo, hi = r.get("affixes", [0, 0])
        if int(r.get("weight", 0)) < 0 or not 0 <= lo <= hi or int(r.get("budget", 0)) < 0:
            raise ValueError("rarity %s: weight >= 0, affixes [lo, hi] with 0 <= lo <= hi, budget >= 0" % name)
    if sum(int(r.get("weight", 0)) for r in rar.values()) <= 0:
        raise ValueError("rarity weights must have a positive sum")
    for a in aff:
        if "name" not in a or a.get("kind", "suffix") not in ("prefix", "suffix"):
            raise ValueError("affix needs a name and kind prefix or suffix: %r" % (a,))
        if int(a.get("weight", 1)) <= 0 or int(a.get("cost", 0)) < 0 or a.get("min", 1) > a.get("max", 1):
            raise ValueError("affix %s: weight > 0, cost >= 0, min <= max" % a["name"])


def affix_item(rng, spec):
    """One item: rarity by weight, base by weight, then affix rolls without
    replacement. An affix is eligible when its group is not taken yet, its
    kind has a free slot (max_prefix / max_suffix, default 3 each), its
    min_rarity tier is reached and its cost fits the remaining value budget.
    Rolls stop at the drawn count or when nothing is eligible."""
    rnames = list(spec["rarities"])
    rname = rnames[rng.weighted([int(spec["rarities"][k].get("weight", 0)) for k in rnames])]
    r = spec["rarities"][rname]
    tier = rnames.index(rname)
    bases = spec.get("bases") or {"item": {"weight": 1, "value": 0}}
    bnames = list(bases)
    base = bnames[rng.weighted([int(bases[k].get("weight", 1)) for k in bnames])]
    lo, hi = r.get("affixes", [0, 0])
    want = rng.range(int(lo), int(hi))
    budget = int(r.get("budget", 0))
    caps = {"prefix": int(spec.get("max_prefix", 3)), "suffix": int(spec.get("max_suffix", 3))}
    used, groups, picked = 0, set(), []
    taken = set()
    while len(picked) < want:
        pool = []
        for i, a in enumerate(spec["affixes"]):
            mr = a.get("min_rarity")
            if (i in taken or a.get("group", a["name"]) in groups or caps[a.get("kind", "suffix")] <= 0
                    or (mr in rnames and rnames.index(mr) > tier)
                    or used + int(a.get("cost", 0)) > budget):
                continue
            pool.append(i)
        if not pool:
            break
        i = pool[rng.weighted([int(spec["affixes"][j].get("weight", 1)) for j in pool])]
        a = spec["affixes"][i]
        taken.add(i)
        groups.add(a.get("group", a["name"]))
        caps[a.get("kind", "suffix")] -= 1
        used += int(a.get("cost", 0))
        picked.append({"name": a["name"], "kind": a.get("kind", "suffix"), "group": a.get("group", a["name"]),
                       "stat": a.get("stat", a["name"]), "value": rng.range(int(a.get("min", 1)), int(a.get("max", 1))),
                       "cost": int(a.get("cost", 0))})
    pre = [x["name"] for x in picked if x["kind"] == "prefix"]
    suf = [x["name"] for x in picked if x["kind"] == "suffix"]
    title = " ".join(pre[:1] + [base] + suf[:1])
    return {"rarity": rname, "base": base, "name": title, "affixes": picked, "budget": budget, "spent": used,
            "value": int(bases[base].get("value", 0)) + used, "wanted": want}


def affixes(seed, spec, n):
    """n items from an affix spec (see affix_item). Seeded per item index, so
    item k is the same whatever n is."""
    _affix_check(spec)
    return [affix_item(Rng(seed, "affix", k), spec) for k in range(n)]


def affix_stats(items):
    """Expressive range of an item batch: rarity mix, affix count spread,
    budget use, distinct names, and the rule checks (group clashes and
    overspends, both must be 0)."""
    rar, use, counts = {}, [], {}
    clash = over = 0
    for it in items:
        rar[it["rarity"]] = rar.get(it["rarity"], 0) + 1
        k = len(it["affixes"])
        counts[k] = counts.get(k, 0) + 1
        if it["budget"]:
            use.append(it["spent"] / float(it["budget"]))
        g = [a["group"] for a in it["affixes"]]
        clash += len(g) - len(set(g))
        over += it["spent"] > it["budget"]
    use.sort()
    return {"n": len(items), "rarity": rar, "affix_count": {str(k): counts[k] for k in sorted(counts)},
            "budget_use_p50": round(use[len(use) // 2], 3) if use else 0.0,
            "short_of_count": sum(len(it["affixes"]) < it["wanted"] for it in items),
            "distinct_names": len(set(it["name"] for it in items)),
            "distinct_rolls": len(set(json.dumps(it, sort_keys=True) for it in items)),
            "group_clashes": clash, "over_budget": over}


# ---- rhythm / melody
def euclid(k, n, rot=0):
    """Bjorklund's algorithm: k onsets spread as evenly as possible over n
    steps (Toussaint's Euclidean rhythms), as a string of x and '.', rotated
    left by rot. E(3,8) = x..x..x."""
    if n <= 0 or not 0 <= k <= n:
        raise ValueError("euclid needs 0 <= k <= n and n > 0, got k=%s n=%s" % (k, n))
    if k == 0:
        return "." * n
    a, b = [["x"]] * k, [["."]] * (n - k)
    while len(b) > 1:
        m = min(len(a), len(b))
        a, b = [a[i] + b[i] for i in range(m)], (a[m:] if len(a) > m else b[m:])
    s = "".join("".join(p) for p in a + b)
    rot %= n
    return s[rot:] + s[:rot]


SCALES = {
    "major": [0, 2, 4, 5, 7, 9, 11], "minor": [0, 2, 3, 5, 7, 8, 10],
    "dorian": [0, 2, 3, 5, 7, 9, 10], "phrygian": [0, 1, 3, 5, 7, 8, 10],
    "mixolydian": [0, 2, 4, 5, 7, 9, 10], "harmonic": [0, 2, 3, 5, 7, 8, 11],
    "pentatonic": [0, 2, 4, 7, 9], "minpent": [0, 3, 5, 7, 10], "blues": [0, 3, 5, 6, 7, 10],
}
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
# Markov step weights over scale-degree moves: steps beat leaps, big leaps rare.
MELODY_MOVES = {-4: 1, -3: 1, -2: 3, -1: 6, 0: 2, 1: 6, 2: 3, 3: 1, 4: 1}


def note_name(m):
    return "%s%d" % (NOTE_NAMES[m % 12], m // 12 - 1)


def parse_voices(text):
    """'kick:4,snare:2:4,hat:7' -> [(name, k, rot)]."""
    out = []
    for part in text.split(","):
        bits = part.strip().split(":")
        if len(bits) not in (2, 3) or not bits[0]:
            raise ValueError("voice must be name:hits[:rotation], got %r" % part)
        out.append((bits[0], int(bits[1]), int(bits[2]) if len(bits) == 3 else 0))
    return out


def rhythm(seed, steps=16, bars=2, voices="kick:4,snare:2:4,hat:7:1", scale="minor", root=57,
           low=55, high=79, hits=None):
    """Euclidean drum voices plus a scale-constrained Markov melody.
    The melody rides its own Euclidean rhythm (hits per bar, default chosen by
    the seed in [steps/4, steps/2]); each note lasts until the next onset; pitch
    walks scale degrees by MELODY_MOVES, reflected back inside [low, high], and
    the last note lands on the tonic nearest the previous note. Returns a dict
    with patterns and a note list {step, midi, note, dur}."""
    if scale not in SCALES:
        raise ValueError("unknown scale %r (choose from %s)" % (scale, ", ".join(sorted(SCALES))))
    if not 4 <= steps <= 64 or not 1 <= bars <= 64:
        raise ValueError("steps must be 4-64 and bars 1-64")
    sc = SCALES[scale]
    pitches = [root + 12 * o + d for o in range(-5, 6) for d in sc]
    pitches = sorted(p for p in pitches if low <= p <= high and 0 <= p <= 127)
    if len(pitches) < 3:
        raise ValueError("range %d-%d holds fewer than 3 scale notes" % (low, high))
    pats = {name: euclid(k, steps, rot) * bars for name, k, rot in parse_voices(voices)}
    r = Rng(seed, "rhythm")
    k = hits if hits is not None else r.range(max(1, steps // 4), max(1, steps // 2))
    mel = euclid(k, steps, r.below(steps)) * bars
    onsets = [i for i, c in enumerate(mel) if c == "x"]
    tonics = [i for i, p in enumerate(pitches) if (p - root) % 12 == 0]
    cur = tonics[len(tonics) // 2] if tonics else len(pitches) // 2
    moves = sorted(MELODY_MOVES)
    notes = []
    for j, st in enumerate(onsets):
        if j == len(onsets) - 1 and tonics and j > 0:
            cur = min(tonics, key=lambda t: (abs(t - cur), t))
        elif j > 0:
            mv = moves[r.weighted([MELODY_MOVES[m] for m in moves])]
            nxt = cur + mv
            if not 0 <= nxt < len(pitches):
                nxt = cur - mv
            cur = max(0, min(len(pitches) - 1, nxt))
        end = onsets[j + 1] if j + 1 < len(onsets) else len(mel)
        notes.append({"step": st, "midi": pitches[cur], "note": note_name(pitches[cur]), "dur": end - st})
    pats["melody"] = mel
    return {"steps": steps, "bars": bars, "scale": scale, "root": note_name(root), "root_midi": root,
            "patterns": pats, "notes": notes}


def rhythm_stats(res, low, high):
    """Rule checks and shape of one rhythm: out-of-range and out-of-scale notes
    (both must be 0), ends on tonic, largest leap, step share, pitch span."""
    sc = SCALES[res["scale"]]
    root = res["root_midi"]
    ms = [n["midi"] for n in res["notes"]]
    leaps = [abs(b - a) for a, b in zip(ms, ms[1:])]
    return {"notes": len(ms),
            "out_of_range": sum(1 for m in ms if not low <= m <= high),
            "out_of_scale": sum(1 for m in ms if (m - root) % 12 not in sc),
            "ends_on_tonic": bool(ms) and (ms[-1] - root) % 12 == 0,
            "max_leap": max(leaps) if leaps else 0,
            "step_share": round(sum(1 for l in leaps if l <= 2) / len(leaps), 3) if leaps else 1.0,
            "span": (max(ms) - min(ms)) if ms else 0}


# ---- chord progressions
# Functional harmony as a Markov chain over Roman numerals (Piston's table of
# usual root progressions, Kostka-Payne's T -> PD -> D -> T flow): tonic chords
# go anywhere, predominants (ii, IV) go to dominants, dominants (V, vii) resolve
# to tonic (or V -> vi, deceptive). The last two chords are a chosen cadence.
# Four-part voicing is a Viterbi search over every SATB voicing of each chord:
# hard rules (no parallel fifths or octaves, no crossing, spacing <= an octave
# between upper voices, no doubled leading tone, root and third present) and a
# cost of total voice motion, so the inner voices move by step where they can.
CHORD_FUNC = ["T", "PD", "T", "PD", "D", "T", "D"]          # I ii iii IV V vi vii
CHORD_NEXT = {0: {1: 2, 2: 1, 3: 3, 4: 3, 5: 2, 6: 1},
              1: {4: 5, 6: 2},
              2: {5: 3, 3: 2},
              3: {4: 4, 0: 2, 1: 1, 6: 1},
              4: {0: 5, 5: 2},
              5: {1: 3, 3: 3, 4: 1},
              6: {0: 4}}
CADENCES = {"authentic": [4, 0], "half": [None, 4], "plagal": [3, 0], "deceptive": [4, 5]}
SATB = [(60, 79), (55, 74), (48, 69), (40, 60)]             # soprano, alto, tenor, bass


def chord_label(deg, minor):
    major_q = [True, False, False, True, True, False, False]
    minor_q = [False, False, True, False, True, True, False]
    q = (minor_q if minor else major_q)[deg]
    name = ["I", "II", "III", "IV", "V", "VI", "VII"][deg]
    dim = deg == 6 or (minor and deg == 1)
    return (name if q else name.lower()) + ("o" if dim else "")


def chord_pcs(deg, minor, root):
    """Pitch classes (root, third, fifth) of the triad on a scale degree; minor
    keys use harmonic minor so V is major and vii is diminished."""
    sc = SCALES["harmonic" if minor else "major"]
    return [(root + sc[(deg + k) % 7]) % 12 for k in (0, 2, 4)]


def satb_voicings(pcs, lead_pc):
    """Every SATB voicing of a root-position triad within SATB ranges."""
    rt, th, fi = pcs
    def notes(pc, lo, hi):
        return [m for m in range(lo, hi + 1) if m % 12 == pc]
    out = []
    for b in notes(rt, *SATB[3]):
        for t in range(max(b, SATB[2][0]), SATB[2][1] + 1):
            if t % 12 not in pcs:
                continue
            for a in range(max(t, SATB[1][0]), min(t + 12, SATB[1][1]) + 1):
                if a % 12 not in pcs:
                    continue
                for s in range(max(a, SATB[0][0]), min(a + 12, SATB[0][1]) + 1):
                    if s % 12 not in pcs:
                        continue
                    v = (s, a, t, b)
                    pc = [x % 12 for x in v]
                    if th not in pc or pc.count(th) > 1 or pc.count(lead_pc) > 1:
                        continue   # third present and never doubled; one leading tone
                    if fi not in pc and pc.count(rt) != 3:
                        continue   # an incomplete chord omits the fifth and triples the root
                    out.append(v)
    return out


def parallel_count(v1, v2):
    """Parallel perfect fifths/octaves (incl. unisons) between two voicings."""
    n = 0
    for i in range(4):
        for j in range(i + 1, 4):
            a, b = v1[i] - v1[j], v2[i] - v2[j]
            if a % 12 in (0, 7) and a % 12 == b % 12 and v1[i] != v2[i] and v1[j] != v2[j]:
                if (v2[i] - v1[i] > 0) == (v2[j] - v1[j] > 0):
                    n += 1
    return n


def chords(seed, length=8, key="C", minor=False, cadence="authentic"):
    """A functional-harmony progression of `length` chords starting on I and
    ending in `cadence`, voiced in four parts by Viterbi over SATB voicings."""
    if cadence not in CADENCES:
        raise ValueError("unknown cadence %r (choose from %s)" % (cadence, ", ".join(sorted(CADENCES))))
    if not 3 <= length <= 64:
        raise ValueError("length must be 3-64")
    if key not in NOTE_NAMES:
        raise ValueError("key must be one of %s" % " ".join(NOTE_NAMES))
    root = NOTE_NAMES.index(key)
    r = Rng(seed, "chords")
    cad = CADENCES[cadence]
    body_len = length - 2 if cad[0] is not None else length - 1
    for _ in range(500):
        prog = [0]
        while len(prog) < body_len:
            nx = CHORD_NEXT[prog[-1]]
            ks = sorted(nx)
            prog.append(ks[r.weighted([nx[k] for k in ks])])
        tail = [c for c in cad if c is not None]
        if tail[0] in CHORD_NEXT[prog[-1]] and (prog[-1] != tail[0]):
            prog += tail
            break
    else:
        raise ValueError("no progression reached the cadence")
    lead = (root + 11) % 12
    cands = [satb_voicings(chord_pcs(d, minor, root), lead) for d in prog]
    # Viterbi: cost = upper-voice motion + bass motion/2; parallels forbidden.
    INF = float("inf")
    cost = [[abs(v[0] - 72) + abs(v[3] - 48) * 0.5 for v in cands[0]]]
    back = [[None] * len(cands[0])]
    for i in range(1, len(prog)):
        row, bk = [], []
        for v in cands[i]:
            best, arg = INF, None
            for k, u in enumerate(cands[i - 1]):
                if cost[-1][k] == INF or parallel_count(u, v):
                    continue
                c = cost[-1][k] + sum(abs(v[x] - u[x]) for x in range(3)) + abs(v[3] - u[3]) * 0.5
                if c < best:
                    best, arg = c, k
            row.append(best)
            bk.append(arg)
        cost.append(row)
        back.append(bk)
    k = min(range(len(cost[-1])), key=lambda j: (cost[-1][j], cands[-1][j]))
    if cost[-1][k] == INF:
        raise ValueError("no voicing avoids parallels")
    vo = []
    for i in range(len(prog) - 1, -1, -1):
        vo.append(cands[i][k])
        k = back[i][k]
    vo.reverse()
    out = [{"roman": chord_label(d, minor), "function": CHORD_FUNC[d],
            "satb": list(v), "notes": [note_name(m) for m in v]} for d, v in zip(prog, vo)]
    return {"key": key + (" minor" if minor else " major"), "cadence": cadence, "degrees": prog,
            "roman": [c["roman"] for c in out], "chords": out, "lead_pc": lead}


def chords_stats(res):
    """Voice-leading and harmony checks (rule counts must be 0): parallels,
    crossings, spacing over an octave, out-of-range voices, doubled leading
    tones, retrogressions (D -> PD); plus motion per chord and the cadence."""
    vs = [tuple(c["satb"]) for c in res["chords"]]
    root = NOTE_NAMES.index(res["key"].split()[0])
    lead = (root + 11) % 12
    deg = res["degrees"]
    minor = res["key"].endswith("minor")
    fn = [CHORD_FUNC[d] for d in deg]
    motion = [sum(abs(b[x] - a[x]) for x in range(3)) for a, b in zip(vs, vs[1:])]
    return {"chords": len(vs),
            "parallels": sum(parallel_count(a, b) for a, b in zip(vs, vs[1:])),
            "crossings": sum(1 for v in vs for i in range(3) if v[i] < v[i + 1]),
            "spacing": sum(1 for v in vs for i in range(2) if v[i] - v[i + 1] > 12),
            "out_of_range": sum(1 for v in vs for i in range(4) if not SATB[i][0] <= v[i] <= SATB[i][1]),
            "doubled_leading": sum(1 for v in vs if [m % 12 for m in v].count(lead) > 1),
            "doubled_third": sum(1 for v, d in zip(vs, deg)
                                 if [m % 12 for m in v].count(chord_pcs(d, minor, root)[1]) > 1),
            "retrogressions": sum(1 for a, b in zip(fn, fn[1:]) if a == "D" and b == "PD"),
            "illegal_moves": sum(1 for a, b in zip(deg, deg[1:]) if b not in CHORD_NEXT[a]),
            "starts_on_tonic": deg[0] == 0,
            "upper_motion_mean": round(sum(motion) / len(motion), 2) if motion else 0.0,
            "common_tone_share": round(sum(1 for a, b in zip(vs, vs[1:]) for x in range(3) if a[x] == b[x])
                                       / max(1, 3 * (len(vs) - 1)), 3)}


# ---- audio render
# Stdlib WAV renderer for the music generators (rhythm, chords): additive
# tones with an attack/release envelope, synthesized kick/snare/hat from an
# integer xorshift noise source, mixed in floats, peak-normalized to -1 dBFS
# and written as 16-bit mono PCM. Same events -> same bytes.
WAV_RATE = 22050


def _midi_hz(m):
    return 440.0 * 2 ** ((m - 69) / 12.0)


def _noise(n, state):
    out = []
    x = state & 0xFFFFFFFF or 1
    for _ in range(n):
        x ^= (x << 13) & 0xFFFFFFFF
        x ^= x >> 17
        x ^= (x << 5) & 0xFFFFFFFF
        out.append(x / 2147483648.0 - 1.0)
    return out


def _drum_kind(name):
    n = name.lower()
    if "kick" in n or n in ("bd", "bass"):
        return "kick"
    if "snare" in n or "clap" in n or n in ("sd", "rim"):
        return "snare"
    if "hat" in n or n in ("hh", "oh", "ch", "cym", "ride"):
        return "hat"
    return "tom"


def _add_drum(buf, start, kind, amp, rate=WAV_RATE):
    if kind == "kick":
        n = int(0.25 * rate)
        ph = 0.0
        for i in range(n):
            t = i / rate
            ph += 2 * math.pi * (45 + 110 * math.exp(-t * 30)) / rate
            if start + i < len(buf):
                buf[start + i] += amp * math.sin(ph) * math.exp(-t * 12)
    elif kind == "snare":
        n = int(0.18 * rate)
        nz = _noise(n, 0x5EED + start)
        for i in range(n):
            t = i / rate
            if start + i < len(buf):
                buf[start + i] += amp * (0.6 * nz[i] * math.exp(-t * 22)
                                         + 0.4 * math.sin(2 * math.pi * 185 * t) * math.exp(-t * 30))
    elif kind == "hat":
        n = int(0.05 * rate)
        nz = _noise(n + 1, 0xBEEF + start)
        for i in range(n):
            if start + i < len(buf):
                buf[start + i] += amp * 0.35 * (nz[i + 1] - nz[i]) * math.exp(-i / rate * 70)
    else:
        n = int(0.2 * rate)
        for i in range(n):
            t = i / rate
            if start + i < len(buf):
                buf[start + i] += amp * math.sin(2 * math.pi * 140 * t) * math.exp(-t * 15)


def _add_tone(buf, start, dur, midi, amp, rate=WAV_RATE):
    f = _midi_hz(midi)
    n = max(1, int(dur * rate))
    att, rel = int(0.01 * rate), min(int(0.08 * rate), n // 2)
    for i in range(n):
        if start + i >= len(buf):
            break
        env = min(1.0, i / att if att else 1.0, (n - i) / rel if rel else 1.0)
        w = 2 * math.pi * f * i / rate
        buf[start + i] += amp * env * (math.sin(w) + 0.3 * math.sin(2 * w) + 0.12 * math.sin(3 * w))


def write_wav(path, buf, rate=WAV_RATE):
    """Peak-normalize to -1 dBFS and write 16-bit mono PCM WAV (stdlib wave)."""
    import wave
    peak = max((abs(v) for v in buf), default=0.0) or 1.0
    g = 0.891 / peak
    data = struct.pack("<%dh" % len(buf), *(int(round(max(-1.0, min(1.0, v * g)) * 32767)) for v in buf))
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(data)
    return {"wav": path, "seconds": round(len(buf) / rate, 3), "rate": rate, "bytes": 44 + len(data)}


# --- sfx: seeded sfxr-style one-shot sound effects (ported from sfxwright's retro synth) ---
# Each preset is ranges for a square/saw/sine/noise oscillator with an
# exponential pitch slide or an arpeggio, vibrato, an attack/punch/decay
# envelope and a one-pole low-pass. A seed draws one point inside the ranges;
# --mutate widens every range around its middle (0 = the preset's own ranges).
SFX_PRESETS = {
    "coin":      dict(wave=("square",), dur=(0.22, 0.32), f0=(900, 1300), slide=(0, 0), arp=((0, 5), (0, 7), (0, 4)), duty=(0.5, 0.5), vib=(0, 0), punch=(0.2, 0.5), lp=(9000, 9000)),
    "jump":      dict(wave=("square",), dur=(0.15, 0.28), f0=(180, 320), slide=(0.8, 1.5), arp=None, duty=(0.25, 0.5), vib=(0, 0), punch=(0, 0.2), lp=(6000, 9000)),
    "laser":     dict(wave=("square", "saw"), dur=(0.12, 0.28), f0=(1000, 2200), slide=(-3.0, -1.8), arp=None, duty=(0.15, 0.5), vib=(0, 0.05), punch=(0, 0.3), lp=(7000, 11000)),
    "explosion": dict(wave=("noise",), dur=(0.35, 0.7), f0=(1200, 2400), slide=(-4.0, -3.0), arp=None, duty=(0.5, 0.5), vib=(0, 0), punch=(0.6, 1.0), lp=(2500, 6000)),
    "powerup":   dict(wave=("square", "saw"), dur=(0.35, 0.55), f0=(300, 500), slide=(0, 0), arp=((0, 4, 7, 12, 16, 19), (0, 5, 7, 12, 17, 19), (0, 3, 7, 12, 15, 19)), duty=(0.4, 0.5), vib=(0, 0.03), punch=(0, 0.2), lp=(8000, 11000)),
    "hit":       dict(wave=("noise",), dur=(0.08, 0.18), f0=(1800, 3500), slide=(-3.5, -2.5), arp=None, duty=(0.5, 0.5), vib=(0, 0), punch=(0.3, 0.7), lp=(5000, 9000)),
    "blip":      dict(wave=("square", "sine"), dur=(0.05, 0.09), f0=(500, 1200), slide=(0, 0), arp=None, duty=(0.25, 0.5), vib=(0, 0), punch=(0, 0.1), lp=(9000, 11000)),
    # select, hurt, teleport: from sfxwright 0.19.0 `retro` kinds
    "select":    dict(wave=("square",), dur=(0.08, 0.14), f0=(700, 1100), slide=(0, 0), arp=((0, 5), (0, 7)), duty=(0.5, 0.5), vib=(0, 0), punch=(0, 0.2), lp=(9000, 11000)),
    "hurt":      dict(wave=("square",), dur=(0.15, 0.3), f0=(500, 900), slide=(-2.5, -1.8), arp=None, duty=(0.4, 0.5), vib=(0.04, 0.1), punch=(0.5, 0.7), lp=(5000, 8000)),
    "teleport":  dict(wave=("square", "sine"), dur=(0.4, 0.7), f0=(200, 400), slide=(2.6, 3.3), arp=None, duty=(0.5, 0.5), vib=(0.08, 0.15), punch=(0, 0.2), lp=(8000, 11000)),
}


def sfx(seed, preset="coin", mutate=0.0):
    """Draw one sound's parameters from a preset; deterministic per (seed, preset, mutate)."""
    if preset not in SFX_PRESETS:
        raise ValueError("preset must be one of " + ", ".join(SFX_PRESETS))
    if not 0.0 <= mutate <= 1.0:
        raise ValueError("--mutate must be 0..1")
    P, r = SFX_PRESETS[preset], Rng(seed, "sfx", preset)

    def u(key, lo_cap=None):
        lo, hi = P[key]
        mid, half = (lo + hi) / 2.0, (hi - lo) / 2.0 + mutate * max(abs(lo), abs(hi), 0.05) * 0.5
        v = mid - half + 2 * half * r.unit()
        return max(lo_cap, v) if lo_cap is not None else v

    p = {"preset": preset, "wave": r.pick(P["wave"]), "dur": round(u("dur", 0.02), 4),
         "f0": round(u("f0", 40.0), 2), "slide_oct": round(u("slide"), 3),
         "duty": round(min(0.9, u("duty", 0.05)), 3), "vib": round(u("vib", 0.0), 4),
         "punch": round(u("punch", 0.0), 3), "lp_hz": round(u("lp", 500.0), 1)}
    p["arp"] = list(r.pick(P["arp"])) if P["arp"] else []
    return {"seed": str(seed), "params": p, "stats": sfx_stats(p)}


def sfx_stats(p):
    f1 = p["f0"] * 2 ** (p["arp"][-1] / 12.0) if p["arp"] else p["f0"] * 2 ** p["slide_oct"]
    sweep = (p["arp"][-1] / 12.0) if p["arp"] else p["slide_oct"]
    return {"seconds": p["dur"], "f_start": p["f0"], "f_end": round(f1, 2), "sweep_oct": round(sweep, 3),
            "noise_share": 1.0 if p["wave"] == "noise" else 0.0, "steps": len(p["arp"]) or 1}


def render_sfx_wav(res, path, rate=WAV_RATE):
    """Synthesize the params (stdlib only) and write a 16-bit mono WAV."""
    p = res["params"]
    r = Rng(res["seed"], "sfx-noise", p["preset"])
    n = max(1, int(p["dur"] * rate))
    buf, phase, hold, val, y = [0.0] * n, 0.0, 0, 0.0, 0.0
    a = 1.0 - math.exp(-2 * math.pi * p["lp_hz"] / rate)
    for i in range(n):
        t = i / n
        if p["arp"]:
            f = p["f0"] * 2 ** (p["arp"][min(len(p["arp"]) - 1, int(t * len(p["arp"])))] / 12.0)
        else:
            f = p["f0"] * 2 ** (p["slide_oct"] * t)
        if p["vib"]:
            f *= 1 + p["vib"] * math.sin(2 * math.pi * 14 * i / rate)
        phase = (phase + f / rate) % 1.0
        w = p["wave"]
        if w == "noise":
            hold += 1
            if hold >= max(1, int(rate / max(f, 1) / 2)):
                val, hold = (1.0 if r.below(2) else -1.0), 0
            s = val
        elif w == "square":
            s = 1.0 if phase < p["duty"] else -1.0
        elif w == "saw":
            s = 2 * phase - 1
        else:
            s = math.sin(2 * math.pi * phase)
        env = min(1.0, i / (0.0005 * rate + 1)) * (1 + p["punch"] * math.exp(-t * 20)) * (1 - t) ** 1.5
        y += a * (s * env - y)
        buf[i] = y
    return write_wav(path, buf, rate)


def sfx_range(n, preset, mutate=0.0):
    rows = [sfx(sd, preset, mutate) for sd in range(1, n + 1)]
    st = [x["stats"] for x in rows]

    def span(k):
        v = sorted(x[k] for x in st)
        return {"min": v[0], "median": v[len(v) // 2], "max": v[-1]}
    return {"preset": preset, "seeds": n, "mutate": mutate,
            "distinct": len({json.dumps(x["params"], sort_keys=True) for x in rows}),
            "seconds": span("seconds"), "sweep_oct": span("sweep_oct"), "f_start": span("f_start"),
            "noise_share": round(sum(x["noise_share"] for x in st) / n, 3),
            "waves": dict(collections.Counter(x["params"]["wave"] for x in rows))}


def render_rhythm_wav(res, path, bpm=110, loops=1, rate=WAV_RATE, events=None):
    """Drums (by voice name: kick/snare/hat, other names a tom) plus the melody
    notes; one step is a sixteenth at `bpm` when steps=16 (a bar is 4 beats)."""
    step = 4 * 60.0 / bpm / res["steps"]
    total = res["steps"] * res["bars"]
    buf = [0.0] * (int((total * loops * step + 0.3) * rate))
    for lp in range(loops):
        off = lp * total
        for name, pat in sorted(res["patterns"].items()):
            if name == "melody":
                continue
            kind = _drum_kind(name)
            for i, c in enumerate(pat):
                if c == "x":
                    _add_drum(buf, int((off + i) * step * rate), kind, 0.8 if kind != "hat" else 0.5, rate)
                    _ev(events, (off + i) * step, step, name, name, "drum")
        for n in res["notes"]:
            _add_tone(buf, int((off + n["step"]) * step * rate), n["dur"] * step * 0.95, n["midi"], 0.3, rate)
            _ev(events, (off + n["step"]) * step, n["dur"] * step * 0.95, n["note"], n["note"], "note", n["midi"])
    return write_wav(path, buf, rate)


def _wav_for(a):
    """The WAV path to render: --wav if given, else a temp file next to --mp4."""
    return a.wav or os.path.splitext(a.mp4)[0] + ".tmp.wav"


def _mp4_out(a, res, events, view, title):
    """Mux the rendered WAV with avclip.py's synced highlight video when --mp4 is set."""
    if not getattr(a, "mp4", None):
        return
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import avclip
    wav = res["audio"]["wav"]
    res["video"] = avclip.render(wav, a.mp4, events=events, view=view, title=title)
    if not a.wav and wav.endswith(".tmp.wav"):
        os.remove(wav)


def _chip_sfx(a):
    """sfx --chip NAME: the chip constraint layer in scripts/chip.py."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import chip
    name = a.chip.upper()
    if name not in chip.CHIPS:
        raise ValueError("--chip must be one of " + ", ".join(chip.CHIPS))
    one, many, render = chip.CHIPS[name]
    if a.preset not in chip.CATEGORIES:
        raise ValueError("preset must be one of " + ", ".join(chip.CATEGORIES))
    base = sys.modules[__name__]
    if a.range:
        return many(a.range, a.preset, a.mutate, base)
    res = one(a.seed, a.preset, a.mutate, base)
    if a.wav or a.mp4:
        ev = []
        res["audio"] = render(res, _wav_for(a), base, events=ev)
        _mp4_out(a, res, ev, "roll" if a.preset == "jingle" else "wave", "%s %s seed %s" % (name, a.preset, a.seed))
    return res


def _ev(events, t, d, row, label, group, midi=None):
    """Record one sounding event (seconds) for the synced video (avclip.py)."""
    if events is not None:
        events.append({"t": t, "d": d, "row": row, "label": label, "group": group, "midi": midi})


def render_chords_wav(res, path, bpm=80, beats=2, rate=WAV_RATE, events=None):
    """Each SATB chord held `beats` beats; the final chord twice as long."""
    beat = 60.0 / bpm
    durs = [beats * beat] * len(res["chords"])
    durs[-1] *= 2
    buf = [0.0] * int((sum(durs) + 0.2) * rate)
    t = 0.0
    for c, d in zip(res["chords"], durs):
        for v, m in enumerate(c["satb"]):
            _add_tone(buf, int(t * rate), d * 0.97, m, 0.22, rate)
            _ev(events, t, d * 0.97, note_name(m), "SATB"[v], "note", m)
        _ev(events, t, d, "chord", c["roman"], "chord")
        t += d
    return write_wav(path, buf, rate)


# ---- melody over chords
# A lead line over a `chords` progression, one bar (16 sixteenths) per chord.
# Rhythm: per beat a weighted cell of note lengths; the final bar is one held
# note. Pitch: onsets on beats 1 and 3 must be chord tones; other onsets are
# scale tones within a third of the last note (passing and neighbour tones).
# Each pick minimises leap + distance to an arch contour (rises to a peak about
# 60% through, falls to the cadence) + a seeded jitter, so phrases climb and
# settle. The last note is the final chord's root (the tonic after an authentic,
# or plagal cadence; a deceptive one ends on vi's root, a half one on V's).
MELODY_CELLS = [([4], 4), ([2, 2], 5), ([3, 1], 2), ([1, 1, 2], 2), ([2, 1, 1], 2), ([1, 1, 1, 1], 1)]


def melody(seed, prog, low=60, high=84, density=1.0):
    """Lead melody over a chords() result. Returns {key, notes:[{step, midi,
    note, dur, chord, strong}], steps_per_bar} with one bar per chord."""
    if not 0 <= low < high <= 127 or high - low < 12:
        raise ValueError("melody range must span at least an octave inside 0-127")
    if not 0.25 <= density <= 2.0:
        raise ValueError("density must be 0.25-2.0")
    root = NOTE_NAMES.index(prog["key"].split()[0])
    minor = prog["key"].endswith("minor")
    sc = SCALES["harmonic" if minor else "major"]
    scale = [m for m in range(low, high + 1) if (m - root) % 12 in sc]
    r = Rng(seed, "melody")
    cells = [c for c, _ in MELODY_CELLS]
    wts = [max(1, int(round(w * (density if len(c) > 1 else 1 / density) * 4))) for c, w in MELODY_CELLS]
    n_bars = len(prog["chords"])
    onsets = []                                  # (step, dur, bar)
    for b in range(n_bars):
        if b == n_bars - 1:
            onsets.append((b * 16, 16, b))
            continue
        st = b * 16
        for beat in range(4):
            for d in cells[r.weighted(wts)]:
                onsets.append((st, d, b))
                st += d
    total = n_bars * 16
    peak_at = 0.5 + r.below(21) / 100.0          # 0.50-0.70
    mid, span = (low + high) / 2.0, (high - low) / 2.0
    notes, prev = [], None
    for j, (st, d, b) in enumerate(onsets):
        pcs = chord_pcs(prog["degrees"][b], minor, root)
        strong = st % 8 == 0
        t = st / float(total)
        shape = t / peak_at if t <= peak_at else (1 - t) / (1 - peak_at)
        target = mid - span * 0.5 + span * 0.9 * shape
        if j == len(onsets) - 1:
            pool = [m for m in scale if m % 12 == pcs[0]]
            pick = min(pool, key=lambda m: (abs(m - (prev or target)), m))
        else:
            if strong:
                pool = [m for m in scale if m % 12 in pcs]
            else:
                pool = [m for m in scale if prev is None or 0 < abs(m - prev) <= 4]
            if prev is not None:
                near = [m for m in pool if abs(m - prev) <= 7]
                pool = near or pool
                if len(notes) >= 2 and notes[-1]["midi"] == notes[-2]["midi"] == prev:
                    pool = [m for m in pool if m != prev] or pool
            pick = min(pool, key=lambda m: (abs(m - prev) * 0.6 if prev is not None else 0)
                       + abs(m - target) * 0.35 + r.below(1000) / 400.0)
        notes.append({"step": st, "midi": pick, "note": note_name(pick), "dur": d,
                      "chord": prog["roman"][b], "strong": strong})
        prev = pick
    return {"key": prog["key"], "roman": prog["roman"], "steps_per_bar": 16, "bars": n_bars,
            "peak_at": peak_at, "notes": notes}


def melody_stats(res, prog):
    """Checks (rule counts must be 0): strong-beat notes off the chord,
    out-of-scale notes; plus ends on the final chord's root, largest leap, step
    share, where the highest note falls (0-1) and the span."""
    root = NOTE_NAMES.index(res["key"].split()[0])
    minor = res["key"].endswith("minor")
    sc = SCALES["harmonic" if minor else "major"]
    ns = res["notes"]
    ms = [n["midi"] for n in ns]
    leaps = [abs(b - a) for a, b in zip(ms, ms[1:])]
    total = res["bars"] * res["steps_per_bar"]
    top = max(range(len(ms)), key=lambda i: (ms[i], -i))
    return {"notes": len(ms),
            "strong_off_chord": sum(1 for n in ns if n["strong"] and n["midi"] % 12 not in
                                    chord_pcs(prog["degrees"][n["step"] // 16], minor, root)),
            "out_of_scale": sum(1 for m in ms if (m - root) % 12 not in sc),
            "ends_on_root": ms[-1] % 12 == chord_pcs(prog["degrees"][-1], minor, root)[0],
            "max_leap": max(leaps) if leaps else 0,
            "step_share": round(sum(1 for l in leaps if l <= 2) / len(leaps), 3) if leaps else 1.0,
            "peak_pos": round(ns[top]["step"] / float(total), 3),
            "span": max(ms) - min(ms)}


def render_song_wav(prog, mel, path, bpm=100, voices="kick:4,snare:2:4,hat:8", rate=WAV_RATE, events=None):
    """Song mode: chord pad (SATB, quiet) + bass an octave down + Euclidean
    drums (one bar per chord, the last bar drums only on beat 1) + the melody."""
    step = 60.0 / bpm / 4
    bars = len(prog["chords"])
    buf = [0.0] * int((bars * 16 * step + 0.6) * rate)
    pats = [(n, _drum_kind(n), euclid(k, 16, rot)) for n, k, rot in parse_voices(voices)]
    for b, c in enumerate(prog["chords"]):
        s0 = int(b * 16 * step * rate)
        for m in c["satb"][:3]:
            _add_tone(buf, s0, 16 * step * 0.98, m, 0.07, rate)
        _add_tone(buf, s0, 16 * step * 0.9, c["satb"][3] - 12, 0.16, rate)
        _ev(events, b * 16 * step, 16 * step, "chord", c["roman"], "chord")
        _ev(events, b * 16 * step, 16 * step * 0.9, "bass", note_name(c["satb"][3] - 12), "bass", c["satb"][3] - 12)
        for name, kind, pat in pats:
            for i, ch in enumerate(pat):
                if ch == "x" and (b < bars - 1 or i == 0):
                    _add_drum(buf, int((b * 16 + i) * step * rate), kind, 0.5 if kind != "hat" else 0.3, rate)
                    _ev(events, (b * 16 + i) * step, step, name, name, "drum")
    for n in mel["notes"]:
        _add_tone(buf, int(n["step"] * step * rate), n["dur"] * step * 0.92, n["midi"], 0.3, rate)
        _ev(events, n["step"] * step, n["dur"] * step * 0.92, n["note"], n["note"], "note", n["midi"])
    return write_wav(path, buf, rate)


def render_melody_wav(mel, path, bpm=100, rate=WAV_RATE, events=None):
    step = 60.0 / bpm / 4
    buf = [0.0] * int((mel["bars"] * 16 * step + 0.3) * rate)
    for b, rn in enumerate(mel["roman"]):
        _ev(events, b * 16 * step, 16 * step, "chord", rn, "chord")
    for n in mel["notes"]:
        _add_tone(buf, int(n["step"] * step * rate), n["dur"] * step * 0.92, n["midi"], 0.3, rate)
        _ev(events, n["step"] * step, n["dur"] * step * 0.92, n["note"], n["note"], "note", n["midi"])
    return write_wav(path, buf, rate)


# ---- MIDI export
# Standard MIDI File type 1 writer and reader, stdlib only. Track 0 holds the
# tempo and 4/4 meter; each part gets its own track and channel; drums go on
# channel 10 (index 9) with General MIDI keys. 480 ticks per quarter note.
MIDI_PPQ = 480
GM_DRUMS = {"kick": 36, "snare": 38, "hat": 42, "tom": 45}


def _vlq(n):
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append(0x80 | (n & 0x7F))
        n >>= 7
    return bytes(reversed(out))


def write_midi(path, parts, bpm=120.0, ppq=MIDI_PPQ, title="procwright"):
    """parts: [{name, channel, program, notes: [(start_tick, dur_ticks, key, velocity)]}].
    Writes an SMF type 1 file; returns {path, tracks, notes, ticks, bytes}."""
    def chunk(tag, body):
        return tag + struct.pack(">I", len(body)) + body

    tempo = int(round(60000000.0 / bpm))
    tb = title.encode("ascii", "replace")
    t0 = (b"\x00\xff\x03" + _vlq(len(tb)) + tb +b"\x00\xff\x51\x03" + tempo.to_bytes(3, "big")
          + b"\x00\xff\x58\x04\x04\x02\x18\x08" + b"\x00\xff\x2f\x00")
    tracks, count, end = [chunk(b"MTrk", t0)], 0, 0
    for p in parts:
        ch = p["channel"] & 15
        nm = p["name"].encode("ascii", "replace")
        evs = []
        for st, d, k, v in p["notes"]:
            if not 0 <= k <= 127:
                raise ValueError("MIDI key %d out of 0-127" % k)
            evs.append((st + max(1, d), 0, 0x80 | ch, k, 0))   # note-offs sort before note-ons at a tick
            evs.append((st, 1, 0x90 | ch, k, max(1, min(127, v))))
        evs.sort()
        body = b"\x00\xff\x03" + _vlq(len(nm)) + nm
        if ch != 9:
            body += b"\x00" + bytes([0xC0 | ch, p.get("program", 0) & 127])
        last = 0
        for t, _, s, k, v in evs:
            body += _vlq(t - last) + bytes([s, k, v])
            last = t
        body += b"\x00\xff\x2f\x00"
        tracks.append(chunk(b"MTrk", body))
        count += len(p["notes"])
        end = max(end, last)
    data = chunk(b"MThd", struct.pack(">HHH", 1, len(tracks), ppq)) + b"".join(tracks)
    with open(path, "wb") as f:
        f.write(data)
    return {"path": path, "tracks": len(tracks), "notes": count, "ticks": end, "bytes": len(data)}


def read_midi(path):
    """Minimal SMF reader for checks: {format, ppq, tempo_us, tracks: [{name, notes:
    [(start, dur, key, vel, channel)]}]}. Handles running status and meta/sysex skips."""
    data = open(path, "rb").read()
    if data[:4] != b"MThd":
        raise ValueError("not a MIDI file")
    fmt, ntr, ppq = struct.unpack(">HHH", data[8:14])
    pos, tempo, out = 8 + struct.unpack(">I", data[4:8])[0], None, []
    for _ in range(ntr):
        ln = struct.unpack(">I", data[pos + 4:pos + 8])[0]
        i, endp, t, run, name, on, notes = pos + 8, pos + 8 + ln, 0, 0, "", {}, []
        while i < endp:
            d = 0
            while True:
                b = data[i]; i += 1
                d = (d << 7) | (b & 0x7F)
                if b < 0x80:
                    break
            t += d
            s = data[i]
            if s == 0xFF:
                typ = data[i + 1]; i += 2
                n = 0
                while True:
                    b = data[i]; i += 1
                    n = (n << 7) | (b & 0x7F)
                    if b < 0x80:
                        break
                if typ == 0x03:
                    name = data[i:i + n].decode("ascii", "replace")
                elif typ == 0x51:
                    tempo = int.from_bytes(data[i:i + 3], "big")
                i += n
                continue
            if s in (0xF0, 0xF7):
                i += 1
                n = 0
                while True:
                    b = data[i]; i += 1
                    n = (n << 7) | (b & 0x7F)
                    if b < 0x80:
                        break
                i += n
                continue
            if s & 0x80:
                run = s; i += 1
            hi = run & 0xF0
            if hi in (0xC0, 0xD0):
                i += 1
                continue
            k, v = data[i], data[i + 1]; i += 2
            key = (run & 15, k)
            if hi == 0x90 and v > 0:
                on[key] = (t, v)
            elif hi in (0x80, 0x90) and key in on:
                st, vel = on.pop(key)
                notes.append((st, t - st, k, vel, run & 15))
        out.append({"name": name, "notes": sorted(notes)})
        pos = endp
    return {"format": fmt, "ppq": ppq, "tempo_us": tempo, "tracks": out}


def midi_parts_rhythm(res, ppq=MIDI_PPQ):
    """One drum track per voice (GM keys, channel 10) and the melody (channel 1)."""
    tps = ppq * 4 // res["steps"]
    parts = []
    for name, pat in sorted(res["patterns"].items()):
        if name == "melody":
            continue
        key = GM_DRUMS[_drum_kind(name)]
        parts.append({"name": name, "channel": 9,
                      "notes": [(i * tps, tps, key, 100) for i, c in enumerate(pat) if c == "x"]})
    parts.append({"name": "melody", "channel": 0, "program": 80,
                  "notes": [(n["step"] * tps, n["dur"] * tps, n["midi"], 90) for n in res["notes"]]})
    return parts


def midi_parts_chords(res, beats=2, ppq=MIDI_PPQ):
    """SATB as four tracks; each chord `beats` beats, the last twice as long (as the WAV)."""
    parts = [{"name": v, "channel": i, "program": 48, "notes": []} for i, v in enumerate(("soprano", "alto", "tenor", "bass"))]
    t = 0
    for j, c in enumerate(res["chords"]):
        d = beats * ppq * (2 if j == len(res["chords"]) - 1 else 1)
        for v, m in enumerate(c["satb"]):
            parts[v]["notes"].append((t, d, m, 80))
        t += d
    return parts


def midi_parts_melody(mel, prog=None, voices="kick:4,snare:2:4,hat:8", ppq=MIDI_PPQ):
    """The melody; with `prog` the full song as --song plays it: chord pad, bass an
    octave down, Euclidean drums (last bar beat 1 only) and the melody."""
    tps = ppq // 4
    parts = []
    if prog is not None:
        bar = 16 * tps
        bars = len(prog["chords"])
        parts.append({"name": "chords", "channel": 1, "program": 89,
                      "notes": [(b * bar, bar, m, 60) for b, c in enumerate(prog["chords"]) for m in c["satb"][:3]]})
        parts.append({"name": "bass", "channel": 2, "program": 33,
                      "notes": [(b * bar, bar, c["satb"][3] - 12, 90) for b, c in enumerate(prog["chords"])]})
        for name, k, rot in parse_voices(voices):
            key = GM_DRUMS[_drum_kind(name)]
            pat = euclid(k, 16, rot)
            parts.append({"name": name, "channel": 9,
                          "notes": [((b * 16 + i) * tps, tps, key, 100) for b in range(bars)
                                    for i, ch in enumerate(pat) if ch == "x" and (b < bars - 1 or i == 0)]})
    parts.append({"name": "melody", "channel": 0, "program": 73,
                  "notes": [(n["step"] * tps, n["dur"] * tps, n["midi"], 96) for n in mel["notes"]]})
    return parts


# ---- quest grammar
# Doran & Parberry 2011, "A prototype quest generator based on a structural
# analysis of quests from four MMORPGs": an NPC motivation picks a strategy (a
# sequence of actions); <nonterminal> actions expand by rules, recursively, until
# only atomic actions remain. Rule 0 of each nonterminal is its base case and is
# all-atomic, so at the depth bound every branch closes.
QUEST_STRATEGIES = {
    "knowledge": [("deliver item for study", ["<get>", "<goto>", "give"]), ("spy", ["<spy>"]),
                  ("interview NPC", ["<goto>", "listen", "<goto>", "report"]),
                  ("use an item in the field", ["<get>", "<goto>", "use", "<goto>", "give"])],
    "comfort": [("obtain luxuries", ["<get>", "<goto>", "give"]),
                ("kill pests", ["<goto>", "damage", "<goto>", "report"])],
    "reputation": [("obtain rare items", ["<get>", "<goto>", "give"]),
                   ("kill enemies", ["<kill>", "<goto>", "report"]),
                   ("visit a dangerous place", ["<goto>", "explore", "<goto>", "report"])],
    "serenity": [("revenge", ["<goto>", "damage"]),
                 ("capture criminal", ["<capture>", "<goto>", "give"]),
                 ("check on NPC", ["<goto>", "listen", "<goto>", "report"]),
                 ("recover lost item", ["<get>", "<goto>", "give"]),
                 ("rescue captured NPC", ["<goto>", "damage", "escort", "<goto>", "report"])],
    "protection": [("attack threatening entities", ["<goto>", "damage", "<goto>", "report"]),
                   ("treat or repair", ["<get>", "<goto>", "use"]),
                   ("create a diversion", ["<goto>", "damage"]),
                   ("assemble fortification", ["<goto>", "repair"]),
                   ("guard entity", ["<goto>", "defend"])],
    "conquest": [("attack enemy", ["<goto>", "damage"]),
                 ("steal stuff", ["<steal>", "<goto>", "give"])],
    "wealth": [("gather raw materials", ["<goto>", "<get>"]), ("steal valuables", ["<steal>"]),
               ("make valuables", ["repair"])],
    "ability": [("assemble tool for new skill", ["repair", "use"]), ("obtain training materials", ["<get>", "use"]),
                ("practice combat", ["damage"]), ("practice skill", ["use"]),
                ("research a skill", ["<get>", "experiment"])],
    "equipment": [("assemble", ["repair"]), ("deliver supplies", ["<get>", "<goto>", "give"]),
                  ("steal supplies", ["<steal>"]), ("trade for supplies", ["<goto>", "<get>", "exchange"])],
}
QUEST_RULES = {  # rule 0 is the all-atomic base case used at the depth bound
    "<subquest>": [["goto"], ["<goto>", "<quest>", "goto"]],
    "<goto>": [["goto"], ["explore", "goto"], ["<learn>", "goto"]],
    "<learn>": [["listen"], ["<goto>", "<subquest>", "listen"], ["<goto>", "<get>", "read"],
                ["<get>", "<subquest>", "give", "listen"]],
    "<get>": [["gather"], ["<steal>"], ["<goto>", "gather"], ["<goto>", "<get>", "<goto>", "<subquest>", "exchange"]],
    "<steal>": [["stealth", "take"], ["<goto>", "stealth", "take"], ["<goto>", "<kill>", "take"]],
    "<spy>": [["goto", "spy", "goto", "report"], ["<goto>", "spy", "<goto>", "report"]],
    "<capture>": [["gather", "goto", "capture"], ["<get>", "<goto>", "capture"]],
    "<kill>": [["goto", "kill"], ["<goto>", "kill"]],
}
QUEST_ATOMIC = {"goto", "explore", "listen", "read", "give", "gather", "take", "stealth", "spy", "report",
                "capture", "kill", "damage", "escort", "use", "repair", "defend", "experiment", "exchange"}
# what each atomic action needs and yields, for the completability walk
QUEST_MAKES_ITEM = {"gather", "take", "exchange", "repair", "capture"}
QUEST_NEEDS_ITEM = {"give", "exchange"}
QUEST_MAKES_FACT = {"listen", "read", "spy", "explore", "kill", "damage", "defend", "escort", "experiment"}
QUEST_NEEDS_FACT = {"report"}
QUEST_POOLS = {
    "place": ["the old mill", "Crow Hollow", "the salt mine", "Ashford gate", "the drowned chapel", "Kestrel Tower",
              "the market", "the bandit camp", "the far shore", "Thornwood"],
    "npc": ["Mira the herbalist", "Old Tobin", "Captain Vell", "the hermit", "Sister Anwe", "the smith",
            "the reeve", "a lost child"],
    "item": ["a silver key", "wolfsbane", "a sealed letter", "iron ore", "a relic", "the ledger", "healing salts",
             "a map fragment"],
    "foe": ["the bandit chief", "giant rats", "a cave troll", "the cultists", "a wyvern", "the smugglers"],
}
QUEST_TARGET = {"goto": "place", "explore": "place", "listen": "npc", "report": "npc", "give": "npc",
                "escort": "npc", "spy": "foe", "kill": "foe", "damage": "foe", "capture": "foe", "defend": "npc",
                "read": "item", "gather": "item", "take": "item", "use": "item", "repair": "item",
                "exchange": "item", "experiment": "item", "stealth": "place"}


def quest(seed, depth=3, motivation=None, pools=None):
    """A Doran-Parberry quest tree: {motivation, strategy, tree}. Each node is
    {action, children} for a nonterminal or {action, target} for an atomic
    action. Nonterminals at depth >= `depth` take their all-atomic base rule, so
    the tree never nests deeper than depth + 1 nonterminal levels."""
    if motivation is not None and motivation not in QUEST_STRATEGIES:
        raise ValueError("unknown motivation %r (choose from %s)" % (motivation, ", ".join(sorted(QUEST_STRATEGIES))))
    if not 0 <= depth <= 8:
        raise ValueError("depth must be 0-8")
    r = Rng(seed, "quest")
    mots = sorted(QUEST_STRATEGIES)
    mot = motivation or r.pick(mots)

    def strat(m):
        return QUEST_STRATEGIES[m][r.below(len(QUEST_STRATEGIES[m]))]

    def node(sym, d):
        if sym in QUEST_ATOMIC:
            return {"action": sym, "target": r.pick((pools or QUEST_POOLS)[QUEST_TARGET[sym]])}
        if sym == "<quest>":
            m = r.pick(mots)
            name, seq = strat(m)
            return {"action": "<quest>", "motivation": m, "strategy": name,
                    "children": [node(s, d + 1) for s in seq]}
        rules = QUEST_RULES[sym]
        rule = rules[0] if d >= depth else rules[r.below(len(rules))]
        return {"action": sym, "children": [node(s, d + 1) for s in rule]}

    name, seq = strat(mot)
    return {"motivation": mot, "strategy": name, "depth_bound": depth,
            "tree": [node(s, 0) for s in seq]}


def quest_leaves(q):
    out = []

    def walk(n):
        if "children" in n:
            for c in n["children"]:
                walk(c)
        else:
            out.append(n)
    for n in q["tree"]:
        walk(n)
    return out


def quest_stats(q):
    """Rule checks: every leaf atomic, nesting within the bound, and a
    completability walk in order: give/exchange need an item held, report needs
    a fact learned. Returns counts; non_atomic and blocked must be 0."""
    def deep(n, d):
        return max([deep(c, d + 1) for c in n.get("children", [])] or [d])
    leaves = quest_leaves(q)
    items = facts = blocked = 0
    for lf in leaves:
        a = lf["action"]
        if a in QUEST_NEEDS_ITEM:
            if items <= 0:
                blocked += 1
            else:
                items -= 1
        if a in QUEST_NEEDS_FACT:
            if facts <= 0:
                blocked += 1
        if a in QUEST_MAKES_ITEM:
            items += 1
        if a in QUEST_MAKES_FACT:
            facts += 1
    nest = max([deep(n, 1) for n in q["tree"]] or [0])
    return {"actions": len(leaves), "non_atomic": sum(1 for lf in leaves if lf["action"] not in QUEST_ATOMIC),
            "blocked": blocked, "completable": blocked == 0, "nesting": nest,
            "within_bound": nest <= q["depth_bound"] + 3, "subquests": _quest_count(q)}


def _quest_count(q):
    c = 0
    stack = list(q["tree"])
    while stack:
        n = stack.pop()
        if n["action"] == "<quest>":
            c += 1
        stack.extend(n.get("children", []))
    return c


def quest_text(q):
    lines = ["%s: %s" % (q["motivation"], q["strategy"])]

    def walk(n, ind):
        if "children" in n:
            lab = n["action"] if n["action"] != "<quest>" else "<quest> %s: %s" % (n["motivation"], n["strategy"])
            lines.append("  " * ind + lab)
            for c in n["children"]:
                walk(c, ind + 1)
        else:
            lines.append("  " * ind + "%s %s" % (n["action"], n["target"]))
    for n in q["tree"]:
        walk(n, 1)
    return "\n".join(lines)


# ---- creature part assembly
# A body plan grown from a root torso: every part offers typed sockets, every
# socket gets a part that fits its type or a cap (stump, blank), so nothing is
# left open. Sockets marked "mirror" grow one subtree for the left side and copy
# it to the right, so bilateral symmetry holds by construction. Tags in a
# "clash" pair never meet in one creature; cost never passes the budget.
CREATURE_PARTS = {
    "clash": [["avian", "aquatic"], ["avian", "insect"], ["beast", "insect"]],
    "parts": {
        "torso_quadruped": {"root": True, "cost": 2, "tags": ["beast"], "sockets": [
            {"type": "neck"}, {"type": "limb", "mirror": True}, {"type": "limb", "mirror": True},
            {"type": "back", "mirror": True}, {"type": "tail"}]},
        "torso_biped": {"root": True, "cost": 2, "sockets": [
            {"type": "neck"}, {"type": "limb", "mirror": True}, {"type": "limb", "mirror": True}, {"type": "tail"}]},
        "torso_serpent": {"root": True, "cost": 2, "tags": ["aquatic"], "sockets": [
            {"type": "neck"}, {"type": "back", "mirror": True}, {"type": "tail"}]},
        "torso_insect": {"root": True, "cost": 2, "tags": ["insect"], "sockets": [
            {"type": "neck"}, {"type": "limb", "mirror": True}, {"type": "limb", "mirror": True},
            {"type": "limb", "mirror": True}, {"type": "back", "mirror": True}]},
        "head_jaw": {"fits": ["neck"], "cost": 1, "tags": ["beast"], "sockets": [{"type": "crest", "mirror": True}]},
        "head_beak": {"fits": ["neck"], "cost": 1, "tags": ["avian"], "sockets": [{"type": "crest"}]},
        "head_tentacled": {"fits": ["neck"], "cost": 2, "tags": ["aquatic"], "sockets": [{"type": "hand", "mirror": True}]},
        "head_mandible": {"fits": ["neck"], "cost": 1, "tags": ["insect"], "sockets": [{"type": "crest", "mirror": True}]},
        "leg_hoof": {"fits": ["limb"], "cost": 1, "tags": ["beast"]},
        "leg_claw": {"fits": ["limb"], "cost": 1},
        "leg_jointed": {"fits": ["limb"], "cost": 1, "tags": ["insect"]},
        "arm": {"fits": ["limb"], "cost": 1, "sockets": [{"type": "hand"}]},
        "wing_feather": {"fits": ["limb", "back"], "cost": 2, "tags": ["avian"]},
        "wing_membrane": {"fits": ["back"], "cost": 2, "tags": ["insect"]},
        "fin": {"fits": ["limb", "back"], "cost": 1, "tags": ["aquatic"]},
        "spine_ridge": {"fits": ["back"], "cost": 1},
        "tail_spiked": {"fits": ["tail"], "cost": 1, "tags": ["beast"]},
        "tail_fluke": {"fits": ["tail"], "cost": 1, "tags": ["aquatic"]},
        "tail_plume": {"fits": ["tail"], "cost": 1, "tags": ["avian"]},
        "tail_segment": {"fits": ["tail"], "cost": 1, "sockets": [{"type": "tail"}]},
        "claw_hand": {"fits": ["hand"], "cost": 1},
        "sucker": {"fits": ["hand"], "cost": 1, "tags": ["aquatic"]},
        "horn": {"fits": ["crest"], "cost": 1, "tags": ["beast"]},
        "antenna": {"fits": ["crest"], "cost": 1, "tags": ["insect"]},
        "crest_feather": {"fits": ["crest"], "cost": 1, "tags": ["avian"]},
        "stump": {"cap": True, "fits": ["limb", "back", "tail", "hand", "crest"], "cost": 0},
        "blank_head": {"cap": True, "fits": ["neck"], "cost": 0},
    }}


def _clashes(tags, clash):
    return [c for c in clash if all(t in tags for t in c)]


def creature(seed, lib=None, budget=14, depth=4, cap_chance=15):
    """Grow one creature: a tree of parts, every socket filled or capped, mirrored pairs equal."""
    lib = lib or CREATURE_PARTS
    parts, clash = lib["parts"], lib.get("clash", [])
    roots = sorted(n for n, p in parts.items() if p.get("root"))
    if not roots:
        raise ValueError("part library has no root part")
    r = Rng(seed, "creature")
    root = roots[r.below(len(roots))]
    st = {"cost": parts[root].get("cost", 1), "tags": set(parts[root].get("tags", []))}
    if st["cost"] > budget:
        raise ValueError("budget %d is below the root cost" % budget)

    def fill(stype, d, mult):
        cands = []
        for n in sorted(parts):
            p = parts[n]
            if p.get("root") or p.get("cap") or stype not in p.get("fits", []):
                continue
            if d > depth or st["cost"] + p.get("cost", 1) * mult > budget:
                continue
            if _clashes(st["tags"] | set(p.get("tags", [])), clash):
                continue
            cands.append(n)
        if not cands or r.below(100) < cap_chance:
            caps = sorted(n for n, p in parts.items() if p.get("cap") and stype in p.get("fits", []))
            if not caps:
                return None  # left open: creature_stats counts it
            return {"part": caps[0], "kids": []}
        n = cands[r.weighted([parts[c].get("weight", 10) for c in cands])]
        st["cost"] += parts[n].get("cost", 1) * mult
        st["tags"] |= set(parts[n].get("tags", []))
        return {"part": n, "kids": grow(n, d + 1, mult)}

    def grow(name, d, mult):
        kids = []
        for i, so in enumerate(parts[name].get("sockets", [])):
            if so.get("mirror"):
                sub = fill(so["type"], d, mult * 2)
                if sub is not None:
                    kids.append(dict(sub, socket=i, side="L"))
                    kids.append(dict(json.loads(json.dumps(sub)), socket=i, side="R"))
            else:
                sub = fill(so["type"], d, mult)
                if sub is not None:
                    kids.append(dict(sub, socket=i, side="C"))
        return kids

    tree = {"part": root, "kids": grow(root, 1, 1), "socket": -1, "side": "C"}
    nodes = []

    def flat(t, parent, side):
        sd = t["side"] if t["side"] != "C" else side
        nodes.append({"id": len(nodes), "part": t["part"], "parent": parent, "socket": t["socket"], "side": sd})
        me = nodes[-1]["id"]
        for k in t["kids"]:
            flat(k, me, sd)
    flat(tree, -1, "C")
    return {"seed": str(seed), "budget": budget, "cost": st["cost"], "tags": sorted(st["tags"]), "nodes": nodes}


def creature_stats(c, lib=None):
    """Rule checks: every socket filled or capped, parts fit their sockets, mirror pairs equal, budget, tag clashes."""
    lib = lib or CREATURE_PARTS
    parts, clash = lib["parts"], lib.get("clash", [])
    nodes = c["nodes"]
    kids = collections.defaultdict(list)
    for n in nodes:
        if n["parent"] >= 0:
            kids[n["parent"]].append(n)

    def shape(i):
        return [nodes[i]["part"], [(k["socket"], shape(k["id"])) for k in kids[i]]]
    open_ = bad_fit = asym = caps = 0
    cost = 0
    tags = set()
    for n in nodes:
        p = parts[n["part"]]
        cost += p.get("cost", 1)
        tags |= set(p.get("tags", []))
        caps += bool(p.get("cap"))
        for i, so in enumerate(p.get("sockets", [])):
            got = [k for k in kids[n["id"]] if k["socket"] == i]
            want = 2 if so.get("mirror") else 1
            if len(got) != want:
                open_ += 1
                continue
            for k in got:
                if so["type"] not in parts[k["part"]].get("fits", []):
                    bad_fit += 1
            if want == 2 and shape(got[0]["id"]) != shape(got[1]["id"]):
                asym += 1
    sig = json.dumps(shape(0))
    return {"parts": len(nodes), "caps": caps, "cost": cost, "open_sockets": open_, "bad_fit": bad_fit,
            "asymmetric": asym, "over_budget": int(cost > c["budget"]), "clashes": len(_clashes(tags, clash)),
            "root": nodes[0]["part"], "shape": hashlib.sha256(sig.encode()).hexdigest()[:8]}


def creature_text(c):
    kids = collections.defaultdict(list)
    for n in c["nodes"]:
        kids[n["parent"]].append(n)
    lines = []

    def walk(n, d):
        side = "" if n["side"] == "C" else " (%s)" % n["side"]
        lines.append("  " * d + n["part"] + side)
        for k in kids[n["id"]]:
            walk(k, d + 1)
    walk(c["nodes"][0], 0)
    return "\n".join(lines)


# ---- galaxy / star systems
# Spiral arms as logarithmic spirals r = r0 * exp(theta * tan(pitch)), stars
# scattered about each arm with a Gaussian angular spread plus a central bulge.
# Each star's planetary system is seeded by (seed, "system", id) alone, so a
# system generated on its own equals the same system inside its galaxy.
# Orbits: first at 0.1-0.3 AU * sqrt(L), each next one a ratio 1.4-2.0 out
# (Titius-Bode-like geometric spacing, as in Accrete/StarGen rules of thumb);
# frost line 2.7 AU * sqrt(L) (Hayashi snow line scaled by luminosity);
# habitable zone 0.95-1.37 AU * sqrt(L) (Kasting et al. 1993 conservative).
STAR_CLASSES = [  # class, weight (per mille, main-sequence census), mass range (solar)
    ("M", 760, 0.08, 0.45), ("K", 121, 0.45, 0.8), ("G", 76, 0.8, 1.04),
    ("F", 30, 1.04, 1.4), ("A", 6, 1.4, 2.1), ("B", 1, 2.1, 16.0)]
GALAXY_PITCH = 0.22  # tan(pitch) ~ 12.4 deg, a Milky-Way-like arm pitch


def _gauss(r):
    u = max(r.unit(), 1e-12)
    return math.sqrt(-2.0 * math.log(u)) * math.cos(2 * math.pi * r.unit())


def _arm_theta(r_ly, r0):
    return math.log(r_ly / r0) / GALAXY_PITCH


def star_system(seed, star_id, mass):
    """Planets of one star: orbits in AU, type by frost line, habitable flag."""
    r = Rng(seed, "system", star_id)
    lum = mass ** 4 if mass < 2.0 else 1.4 * mass ** 3.5
    sq = math.sqrt(lum)
    sig = lambda v: float("%.4g" % v)  # decide on the printed value so stats re-check exactly
    frost, hz = sig(2.7 * sq), (sig(0.95 * sq), sig(1.37 * sq))
    a = (0.1 + 0.2 * r.unit()) * sq
    outer = 40.0 * mass
    planets = []
    while a < outer and len(planets) < 12:
        ap = sig(a)
        if r.below(100) < 85:  # some slots stay empty
            if ap < frost:
                kind = "hot rocky" if ap < hz[0] * 0.5 else "rocky"
            elif ap < frost * 3.0:
                kind = "gas giant" if r.below(100) < 70 else "ice giant"
            else:
                kind = "ice giant" if r.below(100) < 60 else "dwarf"
            planets.append({"a": ap, "kind": kind,
                            "habitable": kind == "rocky" and hz[0] <= ap <= hz[1]})
        a *= 1.4 + 0.6 * r.unit()
    return {"id": star_id, "mass": round(mass, 3), "luminosity": sig(lum),
            "frost_line": frost, "hz": list(hz), "planets": planets}


def galaxy(seed, stars=300, arms=2, radius=50000.0, bulge=0.15, systems=True):
    """Stars on logarithmic spiral arms plus a bulge; each with a planetary system."""
    if not 1 <= arms <= 6:
        raise ValueError("arms must be 1-6")
    if not 1 <= stars <= 100000:
        raise ValueError("stars must be 1-100000")
    r = Rng(seed, "galaxy")
    r0 = radius * 0.05
    out = []
    for i in range(stars):
        if r.unit() < bulge:
            rr = abs(_gauss(r)) * r0 * 1.5
            th = 2 * math.pi * r.unit()
            arm = -1
        else:
            arm = r.below(arms)
            rr = r0 + (radius - r0) * math.sqrt(r.unit())
            th = 2 * math.pi * arm / arms + _arm_theta(rr, r0) + _gauss(r) * 0.18
        ci = r.weighted([c[1] for c in STAR_CLASSES])
        cls, _, lo, hi = STAR_CLASSES[ci]
        mass = lo + (hi - lo) * r.unit()
        s = {"id": i, "x": round(rr * math.cos(th), 1), "y": round(rr * math.sin(th), 1),
             "arm": arm, "class": cls, "mass": round(mass, 3)}
        if systems:
            s["system"] = star_system(seed, i, s["mass"])
        out.append(s)
    return {"seed": str(seed), "arms": arms, "radius": radius, "stars": out}


def galaxy_stats(g):
    """Rule checks: arm adherence, orbit spacing, frost-line ordering, habitable zone."""
    arms, r0 = g["arms"], g["radius"] * 0.05
    sector = 2 * math.pi / arms
    on_arm = disc = 0
    bad_ratio = bad_order = bad_kind = bad_hab = planets = habitable = 0
    for s in g["stars"]:
        rr = math.hypot(s["x"], s["y"])
        if s["arm"] >= 0 and rr > r0:
            disc += 1
            res = (math.atan2(s["y"], s["x"]) - _arm_theta(rr, r0)) % sector
            if min(res, sector - res) < sector / 8:  # a uniform disc scores 0.25
                on_arm += 1
        sy = s.get("system")
        if not sy:
            continue
        prev = None
        for p in sy["planets"]:
            planets += 1
            habitable += p["habitable"]
            if prev is not None:
                ratio = p["a"] / prev
                if ratio < 1.39 or ratio > 2.01 ** 6:  # empty slots may skip steps
                    bad_ratio += 1
                if p["a"] <= prev:
                    bad_order += 1
            prev = p["a"]
            rocky = p["kind"] in ("rocky", "hot rocky")
            if rocky != (p["a"] < sy["frost_line"]):
                bad_kind += 1
            if p["habitable"] != (p["kind"] == "rocky" and sy["hz"][0] <= p["a"] <= sy["hz"][1]):
                bad_hab += 1
    cls = collections.Counter(s["class"] for s in g["stars"])
    return {"stars": len(g["stars"]), "arm_fraction": round(on_arm / disc, 3) if disc else 0.0,
            "planets": planets, "habitable": habitable, "bad_ratio": bad_ratio, "bad_order": bad_order,
            "bad_kind": bad_kind, "bad_habitable": bad_hab, "classes": dict(sorted(cls.items()))}


def galaxy_png(path, g, size=512):
    """Top-down star map: brightness by class, bulge and arms visible."""
    tint = {"M": (255, 140, 100), "K": (255, 190, 130), "G": (255, 240, 200),
            "F": (240, 240, 255), "A": (200, 215, 255), "B": (160, 180, 255)}
    px = [[0, 0, 0] * size for _ in range(size)]
    half, rad = size / 2.0, g["radius"] * 1.05
    for s in g["stars"]:
        x = int(half + s["x"] / rad * half)
        y = int(half + s["y"] / rad * half)
        if 0 <= x < size and 0 <= y < size:
            c = tint[s["class"]]
            for k in range(3):
                px[y][3 * x + k] = c[k]
    write_png(path, size, size, px, rgb=True)


# ---- streets / city road network
# Parish and Mueller 2001 road growth, as simplified in Kelly and McCabe's
# Citygen: a priority queue of proposed segments, each run through local
# constraints before it is kept: (1) an end within `snap` of a node joins it,
# (2) a segment that crosses a road is cut at the crossing (both split there),
# (3) an end within `snap` of a road is extended onto it; anything making an
# angle under 30 degrees with a road at either end is dropped. Highways run
# long and bend a little, branch rarely; streets branch at right angles and
# stop at the city radius. The graph stays planar, so blocks are its faces,
# found by walking half-edges (turn to the next edge clockwise at each node).
STREET_MIN_ANGLE = math.radians(30)


def _seg_cross(p, q, r, s):
    """Proper crossing of pq and rs: (t along pq, u along rs) or None."""
    dx, dy, ex, ey = q[0] - p[0], q[1] - p[1], s[0] - r[0], s[1] - r[1]
    den = dx * ey - dy * ex
    if abs(den) < 1e-12:
        return None
    fx, fy = r[0] - p[0], r[1] - p[1]
    t = (fx * ey - fy * ex) / den
    u = (fx * dy - fy * dx) / den
    if 1e-9 < t < 1 - 1e-9 and 1e-9 < u < 1 - 1e-9:
        return t, u
    return None


STREET_FIELDS = ("grid", "radial", "mix")


def street_field(seed, kind, size=1000.0):
    """Tensor-field basis elements (Chen et al. 2008, 'Interactive procedural street
    modeling'): grid elements carry an angle, radial elements a centre; each is
    weighted by exp(-d^2 / decay^2) so districts blend. Own RNG stream, so the
    default (fieldless) network does not move."""
    if kind not in STREET_FIELDS:
        raise ValueError("field must be one of %s" % ", ".join(STREET_FIELDS))
    r = Rng(seed, "streets-field", kind)
    els = []
    n = 3 + r.below(3)
    for i in range(n):
        if kind == "grid" or (kind == "mix" and i % 2 == 0):
            t = "grid"
        else:
            t = "radial"
        x, y = (r.unit() - 0.5) * size * 0.6, (r.unit() - 0.5) * size * 0.6
        els.append({"type": t, "x": round(x, 2), "y": round(y, 2),
                    "angle": round(math.pi * r.unit(), 4), "decay": round(size * (0.15 + 0.15 * r.unit()), 2)})
    return els


def field_angle(els, x, y):
    """Major eigenvector angle of the summed tensor at (x, y), in [0, pi)."""
    c = s = 0.0
    for e in els:
        dx, dy = x - e["x"], y - e["y"]
        w = math.exp(-(dx * dx + dy * dy) / (e["decay"] ** 2))
        th = e["angle"] if e["type"] == "grid" else math.atan2(dy, dx)
        c += w * math.cos(2 * th)
        s += w * math.sin(2 * th)
    if abs(c) + abs(s) < 1e-12:
        return els[0]["angle"] % math.pi  # degenerate point: fall back to the first element
    return (math.atan2(s, c) / 2) % math.pi


def _field_snap(els, x, y, th):
    """Turn heading th to the nearest of the field's four directions (major, minor, both ways)."""
    a = field_angle(els, x, y)
    k = round((th - a) / (math.pi / 2))
    return a + k * math.pi / 2


def streets(seed, segments=400, size=1000.0, highway=60.0, street=30.0, snap=10.0, branch=35, field=None):
    """Planar road graph grown from the centre: nodes [[x, y]], edges [[u, v, highway]].
    field=grid|radial|mix steers streets along a tensor field (opt-in; adds g['field'])."""
    if not 10 <= segments <= 20000:
        raise ValueError("segments must be 10-20000")
    if not 0 <= branch <= 100:
        raise ValueError("branch must be 0-100")
    els = street_field(seed, field, size) if field else None
    r = Rng(seed, "streets")
    nodes, adj, edges = [], [], {}
    cell = max(highway, 32.0)
    buckets = collections.defaultdict(set)
    radius = size * (0.32 + 0.1 * r.unit())

    def cells(a, b):
        (x0, y0), (x1, y1) = nodes[a], nodes[b]
        for cx in range(int(math.floor(min(x0, x1) / cell)), int(math.floor(max(x0, x1) / cell)) + 1):
            for cy in range(int(math.floor(min(y0, y1) / cell)), int(math.floor(max(y0, y1) / cell)) + 1):
                yield cx, cy

    def near(x0, y0, x1, y1):
        out = set()
        for cx in range(int(math.floor(min(x0, x1) / cell)) - 1, int(math.floor(max(x0, x1) / cell)) + 2):
            for cy in range(int(math.floor(min(y0, y1) / cell)) - 1, int(math.floor(max(y0, y1) / cell)) + 2):
                out |= buckets.get((cx, cy), set())
        return sorted(out)

    def add_node(x, y):
        nodes.append((round(x, 2), round(y, 2)))
        adj.append([])
        return len(nodes) - 1

    def add_edge(a, b, hw):
        k = (min(a, b), max(a, b))
        edges[k] = hw
        adj[a].append(b)
        adj[b].append(a)
        for c in cells(*k):
            buckets[c].add(k)

    def del_edge(k):
        for c in cells(*k):
            buckets[c].discard(k)
        del edges[k]
        adj[k[0]].remove(k[1])
        adj[k[1]].remove(k[0])

    def split(k, x, y):
        hw = edges[k]
        del_edge(k)
        n = add_node(x, y)
        add_edge(k[0], n, hw)
        add_edge(n, k[1], hw)
        return n

    def angle_ok(n, x, y):
        ax, ay = nodes[n]
        h = math.atan2(y - ay, x - ax)
        for m in adj[n]:
            d = abs((math.atan2(nodes[m][1] - ay, nodes[m][0] - ax) - h + math.pi) % (2 * math.pi) - math.pi)
            if d < STREET_MIN_ANGLE:
                return False
        return True

    def heading(a, b):
        return math.atan2(nodes[b][1] - nodes[a][1], nodes[b][0] - nodes[a][0])

    half = size / 2.0
    c0 = add_node(0.0, 0.0)
    q, tick = [], 0
    th0 = 2 * math.pi * r.unit()
    for th in (th0, th0 + math.pi):
        heapq.heappush(q, (0, tick, c0, th, True))
        tick += 1
    while q and len(edges) < segments:
        t, _, a, th, hw = heapq.heappop(q)
        ln = highway if hw else street
        ax, ay = nodes[a]
        if els and not hw:
            th = _field_snap(els, ax, ay, th)
        bx, by = ax + ln * math.cos(th), ay + ln * math.sin(th)
        if not (-half <= bx <= half and -half <= by <= half):
            continue
        if not hw and math.hypot(bx, by) > radius:
            continue
        # (2) nearest crossing along the proposal
        best = None
        for k in near(ax, ay, bx, by):
            if a in k:
                continue
            hit = _seg_cross((ax, ay), (bx, by), nodes[k[0]], nodes[k[1]])
            if hit and (best is None or hit[0] < best[0]):
                best = (hit[0], k)
        end, grow = None, True
        if best:
            px, py = ax + (bx - ax) * best[0], ay + (by - ay) * best[0]
            if math.hypot(px - ax, py - ay) < snap:
                continue
            k = best[1]
            for m in k:  # a crossing next to a node: join the node instead
                if math.hypot(nodes[m][0] - px, nodes[m][1] - py) < snap:
                    end = m
            if end is None:
                rd = heading(k[0], k[1])
                d = abs((th - rd + math.pi) % math.pi)
                if min(d, math.pi - d) < STREET_MIN_ANGLE:
                    continue
                end = ("split", k, px, py)
            grow = False
        else:
            # (1) node within snap
            cand = None
            for k in near(bx, by, bx, by):
                for m in k:
                    dd = math.hypot(nodes[m][0] - bx, nodes[m][1] - by)
                    if m != a and dd < snap and (cand is None or dd < cand[0]):
                        cand = (dd, m)
            if cand:
                end, grow = cand[1], False
            else:
                # (3) road within snap: extend onto it
                proj = None
                for k in near(bx, by, bx, by):
                    if a in k:
                        continue
                    (x0, y0), (x1, y1) = nodes[k[0]], nodes[k[1]]
                    vx, vy = x1 - x0, y1 - y0
                    L2 = vx * vx + vy * vy
                    s = ((bx - x0) * vx + (by - y0) * vy) / L2
                    if 0.05 < s < 0.95:
                        px, py = x0 + s * vx, y0 + s * vy
                        dd = math.hypot(px - bx, py - by)
                        if dd < snap and (proj is None or dd < proj[0]):
                            proj = (dd, k, px, py)
                if proj:
                    _, k, px, py = proj
                    if any(_seg_cross((ax, ay), (px, py), nodes[j[0]], nodes[j[1]])
                           for j in near(ax, ay, px, py) if a not in j and j != k):
                        continue
                    end, grow = ("split", k, px, py), False
        if end is None:
            if not angle_ok(a, bx, by):
                continue
            b = add_node(bx, by)
            add_edge(a, b, hw)
        elif isinstance(end, tuple):
            _, k, px, py = end
            rd = heading(k[0], k[1])
            d = abs((math.atan2(py - ay, px - ax) - rd) % math.pi)
            if min(d, math.pi - d) < STREET_MIN_ANGLE or not angle_ok(a, px, py):
                continue
            b = split(k, px, py)
            add_edge(a, b, hw)
        else:
            b = end
            if b == a or (min(a, b), max(a, b)) in edges or not angle_ok(a, *nodes[b]) or not angle_ok(b, ax, ay):
                continue
            # the straight join must not cross anything either
            if any(_seg_cross((ax, ay), nodes[b], nodes[j[0]], nodes[j[1]])
                   for j in near(ax, ay, *nodes[b]) if a not in j and b not in j):
                continue
            add_edge(a, b, hw)
        if not grow:
            continue
        if hw:
            heapq.heappush(q, (t + 1, tick, b, th + _gauss(r) * 0.08, True))
            tick += 1
            if r.below(100) < 6:
                heapq.heappush(q, (t + 1, tick, b, th + r.pick([-1, 1]) * math.pi / 2, True))
                tick += 1
            for side in (-1, 1):
                if r.below(100) < branch:
                    heapq.heappush(q, (t + 4, tick, b, th + side * math.pi / 2, False))
                    tick += 1
        else:
            if r.below(100) < 90:
                heapq.heappush(q, (t + 1, tick, b, th, False))
                tick += 1
            for side in (-1, 1):
                if r.below(100) < branch:
                    heapq.heappush(q, (t + 2, tick, b, th + side * math.pi / 2, False))
                    tick += 1
    out = {"seed": str(seed), "size": size, "nodes": [list(n) for n in nodes],
           "edges": [[u, v, hw] for (u, v), hw in sorted(edges.items())]}
    if els:
        out["field"] = els
    return out


def field_alignment(g, els=None):
    """Median angle (degrees) between each street edge and the nearest field direction
    at its start. A field-steered network sits near 0; an unsteered one near 22.5."""
    els = els or g.get("field")
    if not els:
        return None
    nodes, devs = g["nodes"], []
    for u, v, hw in g["edges"]:
        if hw:
            continue
        (x0, y0), (x1, y1) = nodes[u], nodes[v]
        h = math.atan2(y1 - y0, x1 - x0)
        a = field_angle(els, x0, y0)
        d = (h - a) % (math.pi / 2)
        devs.append(math.degrees(min(d, math.pi / 2 - d)))
    devs.sort()
    return round(devs[len(devs) // 2], 2) if devs else None


def street_faces(g):
    """Faces of the planar road graph by half-edge walk; returns (blocks, outer) as (area, node cycle)."""
    nodes = g["nodes"]
    adj = collections.defaultdict(list)
    for u, v, _ in g["edges"]:
        adj[u].append(v)
        adj[v].append(u)
    ang = lambda a, b: math.atan2(nodes[b][1] - nodes[a][1], nodes[b][0] - nodes[a][0])
    order = {n: sorted(adj[n], key=lambda m: ang(n, m)) for n in adj}
    seen, blocks, outer = set(), [], []
    for u, v, _ in g["edges"]:
        for he in ((u, v), (v, u)):
            if he in seen:
                continue
            cyc, (a, b) = [], he
            while (a, b) not in seen:
                seen.add((a, b))
                cyc.append(a)
                ring = order[b]
                i = ring.index(a)
                a, b = b, ring[(i - 1) % len(ring)]  # next edge clockwise from the one we came in on
            area = 0.0
            for i in range(len(cyc)):
                x0, y0 = nodes[cyc[i]]
                x1, y1 = nodes[cyc[(i + 1) % len(cyc)]]
                area += x0 * y1 - x1 * y0
            (blocks if area > 1e-6 else outer).append((round(abs(area) / 2, 1), cyc))
    return blocks, outer


def streets_stats(g):
    """Rule checks: crossings 0, one component, Euler V - E + blocks = components, no near-duplicate nodes."""
    nodes, edges = g["nodes"], g["edges"]
    half = g["size"] / 2.0
    crossings = 0
    for i in range(len(edges)):
        u, v, _ = edges[i]
        p, q = nodes[u], nodes[v]
        for j in range(i + 1, len(edges)):
            a, b, _ = edges[j]
            if len({u, v, a, b}) < 4:
                continue
            r_, s_ = nodes[a], nodes[b]
            if (max(p[0], q[0]) < min(r_[0], s_[0]) or max(r_[0], s_[0]) < min(p[0], q[0])
                    or max(p[1], q[1]) < min(r_[1], s_[1]) or max(r_[1], s_[1]) < min(p[1], q[1])):
                continue
            if _seg_cross(p, q, r_, s_):
                crossings += 1
    used = sorted({n for e in edges for n in e[:2]})
    parent = {n: n for n in used}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for u, v, _ in edges:
        parent[find(u)] = find(v)
    comps = len({find(n) for n in used})
    deg = collections.Counter(n for e in edges for n in e[:2])
    grid = collections.defaultdict(list)
    dup = 0
    for n in used:
        x, y = nodes[n]
        cx, cy = int(x // 4), int(y // 4)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for m in grid[(cx + dx, cy + dy)]:
                    if math.hypot(nodes[m][0] - x, nodes[m][1] - y) < 1.0:
                        dup += 1
        grid[(cx, cy)].append(n)
    blocks, outer = street_faces(g)
    areas = sorted(b[0] for b in blocks)
    lens = sorted(math.hypot(nodes[u][0] - nodes[v][0], nodes[u][1] - nodes[v][1]) for u, v, _ in edges)
    return {"nodes": len(used), "edges": len(edges), "highway_edges": sum(1 for e in edges if e[2]),
            "components": comps, "crossings": crossings, "near_duplicate_nodes": dup,
            "euler_ok": len(used) - len(edges) + len(blocks) == comps,
            "out_of_bounds": sum(1 for n in used if abs(nodes[n][0]) > half or abs(nodes[n][1]) > half),
            "dead_ends": sum(1 for n in used if deg[n] == 1),
            "junctions": sum(1 for n in used if deg[n] >= 3),
            "blocks": len(blocks), "block_area_p50": areas[len(areas) // 2] if areas else 0.0,
            "edge_len_min": round(lens[0], 2) if lens else 0.0,
            "total_length": round(sum(lens), 1)}


def streets_png(path, g, size=512, blocks=True, lots=None):
    """Map: blocks tinted by a hash of their nodes, highways yellow, streets white;
    with `lots` (street_lots output) each building's walls, floors and doors."""
    px = [[20, 22, 28] * size for _ in range(size)]
    sc = size / g["size"]
    half = g["size"] / 2.0
    to = lambda p: (int((p[0] + half) * sc), int((p[1] + half) * sc))
    nodes = g["nodes"]
    top = max([o.get("floors", 0) for o in (lots or {}).get("lots", [])] or [0])
    if blocks:
        for area, cyc in street_faces(g)[0]:
            pts = [to(nodes[n]) for n in cyc]
            h = seed_int("block", *sorted(cyc))
            col = [60 + h % 70, 60 + (h >> 8) % 70, 60 + (h >> 16) % 70] if not top else [38, 46, 40]
            ys = [p[1] for p in pts]
            for y in range(max(min(ys), 0), min(max(ys), size - 1) + 1):
                xs = []
                for i in range(len(pts)):
                    (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % len(pts)]
                    if (y0 <= y < y1) or (y1 <= y < y0):
                        xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
                xs.sort()
                for i in range(0, len(xs) - 1, 2):
                    for x in range(max(int(xs[i]) + 1, 0), min(int(xs[i + 1]), size - 1) + 1):
                        px[y][3 * x:3 * x + 3] = col
    for u, v, hw in g["edges"]:
        (x0, y0), (x1, y1) = to(nodes[u]), to(nodes[v])
        col = [255, 210, 60] if hw else [235, 235, 235]
        n = max(abs(x1 - x0), abs(y1 - y0), 1)
        for i in range(n + 1):
            x, y = x0 + (x1 - x0) * i // n, y0 + (y1 - y0) * i // n
            for ox, oy in ((0, 0), (1, 0), (0, 1)) if hw else ((0, 0),):
                if 0 <= x + ox < size and 0 <= y + oy < size:
                    px[y + oy][3 * (x + ox):3 * (x + ox) + 3] = col
    sub = 3
    for lot in (lots or {}).get("lots", []):
        h, tl = lot["h"], lots["tile"]
        for y, row in enumerate(lot["grid"]):
            for x, c in enumerate(row):
                col = [200, 60, 50] if c == "+" else [235, 225, 200] if c == "." else [70, 55, 45]
                if top:  # a roof, the lighter the higher
                    k = math.log(lot["floors"]) / (math.log(top) or 1.0)
                    col = [int(70 + 185 * k), int(80 + 150 * k), int(110 + 30 * k)]
                for i in range(sub):
                    for j in range(sub):
                        X, Y = to(_lot_point(lot, (x + (i + 0.5) / sub) * tl, lots["setback"] + (h - y - (j + 0.5) / sub) * tl))
                        if 0 <= X < size and 0 <= Y < size:
                            px[Y][3 * X:3 * X + 3] = col
    write_png(path, size, size, px, rgb=True)


# ---- street lots + floorplans
# Each block edge (a street segment) is walked inward-facing: lots are rectangles in
# the edge's frame (along the street, inward by a setback), kept only when every
# corner is inside the block, no block edge cuts them and they overlap no other lot.
# Each lot gets a floorplan() whose entrance row faces the street.
def _pip(p, poly):
    x, y, ins = p[0], p[1], False
    for i in range(len(poly)):
        (x0, y0), (x1, y1) = poly[i], poly[i - 1]
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            ins = not ins
    return ins


def _rect_overlap(a, b):
    """separating-axis test for two convex quads (lists of 4 points); touching is not overlap."""
    for poly in (a, b):
        for i in range(4):
            (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % 4]
            nx, ny = y0 - y1, x1 - x0
            pa = [nx * x + ny * y for x, y in a]
            pb = [nx * x + ny * y for x, y in b]
            if max(pa) <= min(pb) + 1e-9 or max(pb) <= min(pa) + 1e-9:
                return False
    return True


def _lot_point(lot, along, inward):
    (ox, oy), (dx, dy), (nx, ny) = lot["origin"], lot["dir"], lot["normal"]
    return (ox + dx * along + nx * inward, oy + dy * along + ny * inward)


def street_lots(g, seed, tile=2.0, setback=2.0, gap=2.0, max_lots=400):
    """Lots along every block edge, each with a floorplan whose entrance faces its street.
    Lot dict: block, edge (u, v), origin (street-side corner), dir (along), normal (into
    the block), w, h (tiles), corners, grid (floorplan rows; row h-1 is the street side)."""
    rng = Rng(seed, "lots")
    nodes, lots = g["nodes"], []
    blocks = sorted(street_faces(g)[0], key=lambda b: b[1])
    for bi, (area, cyc) in enumerate(blocks):
        poly = [nodes[n] for n in cyc]
        sa = sum(poly[i][0] * poly[i - 1][1] - poly[i - 1][0] * poly[i][1] for i in range(len(poly)))
        for i in range(len(cyc)):
            u, v = cyc[i], cyc[(i + 1) % len(cyc)]
            (ax, ay), (bx, by) = nodes[u], nodes[v]
            L = math.hypot(bx - ax, by - ay)
            if L < 1e-9:
                continue
            dx, dy = (bx - ax) / L, (by - ay) / L
            nx, ny = (-dy, dx) if sa < 0 else (dy, -dx)
            mid = ((ax + bx) / 2 + nx * 0.5, (ay + by) / 2 + ny * 0.5)
            if not _pip(mid, poly):
                nx, ny = -nx, -ny
            t = gap
            while t < L and len(lots) < max_lots:
                w, h = rng.range(7, 13), rng.range(7, 11)
                lot = {"block": bi, "edge": [u, v], "origin": [ax + dx * t, ay + dy * t],
                       "dir": [dx, dy], "normal": [nx, ny], "w": w, "h": h}
                lot["corners"] = [list(_lot_point(lot, a_, b_)) for a_, b_ in
                                  ((0, setback), (w * tile, setback), (w * tile, setback + h * tile), (0, setback + h * tile))]
                ok = t + w * tile <= L - gap and all(_pip(c, poly) for c in lot["corners"])
                ok = ok and not any(_seg_cross(lot["corners"][k], lot["corners"][(k + 1) % 4], poly[j], poly[j - 1])
                                    for k in range(4) for j in range(len(poly)))
                ok = ok and not any(_rect_overlap(lot["corners"], o["corners"]) for o in lots)
                if ok:
                    lot["seed"] = "%s/lot%d" % (seed, len(lots))
                    lot["grid"] = floorplan(lot["seed"], w, h)
                    lots.append(lot)
                    t += w * tile + gap
                else:
                    t += tile
    return {"tile": tile, "setback": setback, "lots": lots}


def lot_floors(L, seed, top=20, centre=(0.0, 0.0)):
    """Give every lot its `floors`, 1 to top, the way real cities have them: high in the middle, but distance settles only
    about a fifth of it, and tall buildings stand in clumps. The log of the floors is a curve that falls with the distance
    from the centre, plus a spread that falls the same way; six tenths of the spread is smooth noise (a district), the
    rest the lot's own. The falling curve is the standard city model (Alain Bertaud, Order without Design, ch. 4); how
    loosely real buildings follow it was measured on New York and Chicago (kb/generators.md)."""
    if not 1 <= top <= 200:
        raise ValueError("--floors must be 1-200")
    lots = L["lots"]
    if not lots:
        return L
    at = [_lot_point(o, o["w"] * L["tile"] / 2.0, L["setback"] + o["h"] * L["tile"] / 2.0) for o in lots]
    away = [math.hypot(x - centre[0], y - centre[1]) for x, y in at]
    edge = max(away) or 1.0
    smooth = [perlin(seed_int(seed, "district"), x * 3.0 / edge, y * 3.0 / edge) for x, y in at]
    mean = sum(smooth) / len(smooth)
    sd = math.sqrt(sum((v - mean) ** 2 for v in smooth) / len(smooth)) or 1.0
    rng = Rng(seed, "floors")
    fall = [math.exp(-4.0 * d / edge) for d in away]
    bump = [(0.4 + 0.6 * math.sqrt(f)) * (math.sqrt(0.6) * (v - mean) / sd + math.sqrt(0.4) * (sum(rng.unit() for _ in range(12)) - 6.0))
            for f, v in zip(fall, smooth)]

    def logs(core):                             # core: log of the median at the centre; at the edge the median is 1 or 2
        rim = max(0.0, min(math.log(2.0), core - math.log(2.5)))
        return [rim + (core - rim) * f + b for f, b in zip(fall, bump)]
    lo, hi = 0.0, 60.0 * math.log(top)          # far above top: the middle may hold no lot, only its slope
    for _ in range(50):                         # the centre for which the tallest building has `top` floors
        mid = (lo + hi) / 2.0
        lo, hi = (lo, mid) if max(logs(mid)) > math.log(top) else (mid, hi)
    for o, v in zip(lots, logs(lo)):
        o["floors"] = max(1, min(top, int(math.exp(v) + 0.5)))
    return L


def floors_stats(L, centre=(0.0, 0.0), bins=8):
    """What a skyline should show: share of the log floors that distance explains (rings), and how much a lot's rest is
    like that of its five nearest lots. Real: 0.14-0.29 and 0.23-0.64."""
    lots = L["lots"]
    if len(lots) < 2 * bins:
        return {"floors_max": max([o["floors"] for o in lots] or [0])}
    at = [_lot_point(o, o["w"] * L["tile"] / 2.0, L["setback"] + o["h"] * L["tile"] / 2.0) for o in lots]
    away = [math.hypot(x - centre[0], y - centre[1]) for x, y in at]
    ring = [min(bins - 1, int(bins * d / (max(away) or 1.0))) for d in away]
    y = [math.log(o["floors"]) for o in lots]
    mean = sum(y) / len(y)
    of = collections.defaultdict(list)
    for k, v in zip(ring, y):
        of[k].append(v)
    rest = [v - sum(of[k]) / len(of[k]) for k, v in zip(ring, y)]
    total = sum((v - mean) ** 2 for v in y)
    near = []
    for i, (px, py) in enumerate(at):
        js = sorted((j for j in range(len(at)) if j != i), key=lambda j: (at[j][0] - px) ** 2 + (at[j][1] - py) ** 2)[:5]
        near.append(sum(rest[j] for j in js) / 5.0)
    mn = sum(near) / len(near)
    cov = sum(a * (b - mn) for a, b in zip(rest, near))
    den = math.sqrt(sum(a * a for a in rest) * sum((b - mn) ** 2 for b in near))
    mid = lambda ks: (lambda v: v[len(v) // 2] if v else 0)(sorted(o["floors"] for o, k in zip(lots, ring) if k in ks))
    return {"floors_max": max(o["floors"] for o in lots), "floors_p50_centre": mid((0, 1)), "floors_p50_edge": mid((bins - 2, bins - 1)),
            "distance_share": round(1 - sum(v * v for v in rest) / total, 3) if total else 0.0,
            "neighbour_r": round(cov / den, 3) if den else 0.0}


def lots_stats(g, L):
    """Independent checks: every building tile corner inside its lot and its block, lots
    pairwise disjoint, one entrance per building on the street row, and the door's
    outward walk of `setback` lands on its own street segment."""
    nodes, tile, sb = g["nodes"], L["tile"], L["setback"]
    blocks = sorted(street_faces(g)[0], key=lambda b: b[1])
    out_lot = out_block = overlaps = bad_door = 0
    eps = 1e-6
    for i, lot in enumerate(L["lots"]):
        poly = [nodes[n] for n in blocks[lot["block"]][1]]
        w, h = lot["w"], lot["h"]
        (ox, oy), (dx, dy), (nx, ny) = lot["origin"], lot["dir"], lot["normal"]
        for y, row in enumerate(lot["grid"]):
            for x, c in enumerate(row):
                for cx, cy in ((x, y), (x + 1, y), (x, y + 1), (x + 1, y + 1)):
                    p = _lot_point(lot, cx * tile, sb + (h - cy) * tile)
                    rel = ((p[0] - ox) * dx + (p[1] - oy) * dy, (p[0] - ox) * nx + (p[1] - oy) * ny)
                    if not (-eps <= rel[0] <= w * tile + eps and sb - eps <= rel[1] <= sb + h * tile + eps):
                        out_lot += 1
                    if not _pip(p, poly):
                        out_block += 1
        for j in range(i):
            if _rect_overlap(lot["corners"], L["lots"][j]["corners"]):
                overlaps += 1
        front = [x for x, c in enumerate(lot["grid"][h - 1]) if c == "+"]
        if len(front) != 1:
            bad_door += 1
            continue
        p = _lot_point(lot, (front[0] + 0.5) * tile, sb)
        street = (p[0] - nx * sb, p[1] - ny * sb)
        (ax, ay), (bx, by) = nodes[lot["edge"][0]], nodes[lot["edge"][1]]
        cross = (bx - ax) * (street[1] - ay) - (by - ay) * (street[0] - ax)
        dot = (street[0] - ax) * (bx - ax) + (street[1] - ay) * (by - ay)
        if abs(cross) > 1e-6 * (1 + abs(bx - ax) + abs(by - ay)) or not 0 <= dot <= (bx - ax) ** 2 + (by - ay) ** 2:
            bad_door += 1
    n = len(L["lots"])
    return {"lots": n, "blocks_with_lots": len({l["block"] for l in L["lots"]}),
            "out_of_lot": out_lot, "out_of_block": out_block, "overlaps": overlaps,
            "doors_off_street": bad_door,
            "rule_breaks": out_lot + out_block + overlaps + bad_door}


# ---- grammar / markov
SAVE = r"\[([^\W\d][\w-]*):"  # the head of a Tracery save, [name:


def expand(grammar, symbol, rng, depth=0, mem=None):
    """One line of a Tracery grammar. `[hero:#name#]` saves a pick under a name: for the rest of the line, or inside a
    tag, `#[hero:#name#]story#`, for that tag. Commas part several values, `[hero:POP]` ends it. `#[#setup#]story#`
    runs the saves of another symbol first. A backslash before # [ ] prints it."""
    if depth > 120:
        raise ValueError("grammar recursion over 120 levels at #%s#" % symbol)
    mem = {} if mem is None else mem
    opts = mem.get(symbol) or grammar[symbol]
    text = _fill(grammar, rng.pick([opts] if isinstance(opts, str) else opts), rng, depth, mem)
    return text if depth else re.sub(r"\\([][#,])", r"\1", text)


def _fill(grammar, text, rng, depth, mem):
    out, i = [], 0

    def close(i, end):  # the next `end` that stands in no bracket
        deep = 0
        while deep or text[i] != end:
            deep += (text[i] == "[") - (text[i] == "]")
            i += 1 + (text[i] == "\\")
        return i

    def save(i, tag=False):  # the saves from i on: [name:value], in a tag [#symbol#] too
        while re.match(SAVE, text[i:i + 60]) or tag and text[i:i + 2] == "[#":
            j = close(i + 1, "]")
            name, _, val = text[i + 1:j].partition(":")
            if name[0] == "#":
                _fill(grammar, text[i + 1:j], rng, depth + 1, mem)
            else:
                old.setdefault(name, mem.get(name))
                mem[name] = None if val == "POP" else [_fill(grammar, v, rng, depth + 1, mem) for v in val.split(",")]
            i = j + 1
        return i

    while i < len(text):
        old = {}
        if text[i] == "#":
            i = save(i + 1, True)
            j = close(i, "#")
            mods = text[i:j].split(".")
            val = expand(grammar, mods[0], rng, depth + 1, mem) if mods[0] else ""
            for m in mods[1:]:
                if m == "capitalize":
                    val = val[:1].upper() + val[1:]
                elif m == "a":
                    val = ("an " if val[:1].lower() in "aeiou" else "a ") + val
                elif m == "s":
                    val = val + ("es" if val.endswith(("s", "x", "ch", "sh")) else "s")
                elif isinstance(grammar, _Refs):
                    grammar.mods.add(m)
            out.append(val)
            mem.update(old)
            i = j + 1
        elif re.match(SAVE, text[i:i + 60]):
            i = save(i)
        elif text[i:i + 2] == "[#":  # [#setup#] leaves nothing behind when it only saves
            j = close(i + 1, "]")
            val = _fill(grammar, text[i + 1:j], rng, depth + 1, mem)
            out.append(val and "[%s]" % val)
            i = j + 1
        else:
            n = 1 + (text[i] == "\\")
            out.append(text[i:i + n])
            i += n
    return "".join(out)


class _Refs(dict):  # stands in for a grammar and notes what a rule asks of it
    def __init__(self):
        self.mods = set()

    def __missing__(self, k):
        self[k] = ""
        return ""


def grammar_lint(grammar, origin):
    refs, saved, broken, mods = {}, set(), set(), set()
    for k, v in grammar.items():
        refs[k] = _Refs()
        for o in [v] if isinstance(v, str) else v:
            mem = {}
            try:
                _fill(refs[k], o, Rng(0, "grammar"), 0, mem)
            except IndexError:
                broken.add(k)
            saved.update(mem)
        mods |= refs[k].mods
    undefined = sorted({r for rs in [[origin], *refs.values()] for r in rs if r not in grammar and r not in saved})
    seen, stack = set(), [origin]
    while stack:
        s = stack.pop()
        if s in seen or s not in grammar:
            continue
        seen.add(s)
        stack.extend(refs[s])
    res = {"undefined": undefined, "unreachable": sorted(set(grammar) - seen)}
    if saved and not undefined:  # tried, not proved: 500 lines
        early = set()
        for s in range(500):
            try:
                expand(grammar, origin, Rng(s, "grammar"))
            except KeyError as e:
                early.add(e.args[0])
            except (ValueError, IndexError):
                pass
        res["used_before_saved"] = sorted(early)
    if mods:
        res["ignored_modifiers"] = sorted(mods)
    if broken:
        res["never_closed"] = sorted(broken)
    return res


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


# ---- autotile
# Blob autotiling (cr31 "blob" set): 8 neighbour bits, a corner bit kept only when
# both edges beside it are set, which leaves exactly 47 distinct tiles.
BLOB_BITS = ((0, -1, 1), (1, -1, 2), (1, 0, 4), (1, 1, 8), (0, 1, 16), (-1, 1, 32), (-1, 0, 64), (-1, -1, 128))


def blob_reduce(m):
    """Drop each corner bit whose two neighbouring edge bits are not both set."""
    for c, e1, e2 in ((2, 1, 4), (8, 4, 16), (32, 16, 64), (128, 64, 1)):
        if m & c and not (m & e1 and m & e2):
            m &= ~c
    return m


BLOB47 = sorted({blob_reduce(m) for m in range(256)})
BLOB_INDEX = {m: i for i, m in enumerate(BLOB47)}


def autotile(g, solid=WALL, edge=True):
    """Blob-47 tile index per cell of a text grid. Cells whose glyph is in `solid` get
    an index 0-46 (BLOB47[i] is its reduced 8-bit mask, N=1 NE=2 E=4 ... NW=128); other
    cells get -1. `edge` True counts off-grid neighbours as solid. Returns (tiles, stats)."""
    h, w = len(g), max((len(r) for r in g), default=0)

    def on(x, y):
        if 0 <= y < h and 0 <= x < w:
            return x < len(g[y]) and g[y][x] in solid
        return edge
    tiles, hist = [], {}
    for y in range(h):
        row = []
        for x in range(w):
            if not on(x, y):
                row.append(-1)
                continue
            m = blob_reduce(sum(b for dx, dy, b in BLOB_BITS if on(x + dx, y + dy)))
            i = BLOB_INDEX[m]
            hist[i] = hist.get(i, 0) + 1
            row.append(i)
        tiles.append(row)
    return tiles, autotile_stats(tiles, edge, hist)


def autotile_stats(tiles, edge=True, hist=None):
    """Re-check every tile against its neighbours: each edge bit must equal that
    neighbour's solidity and each corner bit must equal (both edges and the corner solid)."""
    h, w = len(tiles), len(tiles[0]) if tiles else 0
    if hist is None:
        hist = {}
        for r in tiles:
            for i in r:
                if i >= 0:
                    hist[i] = hist.get(i, 0) + 1

    def on(x, y):
        return tiles[y][x] >= 0 if 0 <= y < h and 0 <= x < w else edge
    bad = 0
    for y in range(h):
        for x in range(w):
            i = tiles[y][x]
            if i < 0:
                continue
            m = BLOB47[i]
            for dx, dy, b in BLOB_BITS:
                want = on(x + dx, y + dy)
                if dx and dy:
                    want = want and on(x + dx, y) and on(x, y + dy)
                if bool(m & b) != want:
                    bad += 1
    return {"cells": w * h, "solid": sum(hist.values()), "distinct": len(hist), "of": len(BLOB47),
            "missing": [i for i in range(len(BLOB47)) if i not in hist],
            "hist": {str(k): hist[k] for k in sorted(hist)}, "rule_breaks": bad}


def autotile_text(tiles):
    return [" ".join("%2d" % i if i >= 0 else " ." for i in r) for r in tiles]


def autotile_png(path, tiles, scale=3):
    """Each cell drawn as 3x3 subcells: centre, the four edges and the four corners from its
    mask, so seams between neighbouring tiles must line up (a visual proof of the 47 set)."""
    h, w = len(tiles), len(tiles[0])
    k = 3 * scale
    img = [bytearray(b"\xe8\xe0\xcc" * (w * k)) for _ in range(h * k)]
    sub = {(1, 1): None, (1, 0): 1, (2, 0): 2, (2, 1): 4, (2, 2): 8, (1, 2): 16, (0, 2): 32, (0, 1): 64, (0, 0): 128}
    for y in range(h):
        for x in range(w):
            i = tiles[y][x]
            if i < 0:
                continue
            m = BLOB47[i]
            for (sx, sy), b in sub.items():
                if b is not None and not m & b:
                    continue
                for yy in range(scale):
                    line = img[y * k + sy * scale + yy]
                    p = (x * k + sx * scale) * 3
                    line[p:p + 3 * scale] = b"\x20\x22\x2a" * scale
    write_png(path, w * k, h * k, img, rgb=True)


# ---- dress (dungeon furniture)
# Item glyphs. Blocking items stand on floor and must never cut the map; '!' torches sit
# in wall cells next to a room; ',' rubble is passable clutter.
DRESS_ITEMS = {"!": "torch", "$": "chest", "=": "table", "_": "chair", "~": "bed", '"': "bookshelf",
               "&": "altar", "*": "throne", "%": "crate", ";": "barrel", ":": "coffin", ",": "rubble",
               "/": "weapon rack", "^": "fire pit"}
DRESS_PASSABLE = {",", "!"}
# Role -> (centre items, wall-hugging items, how many per 10 floor cells). Glyphs are all
# punctuation so letters stay free for locks, keys, S and E from lockkey/cyclic/mission.
DRESS_ROLES = {
    "entrance": ("", "%;", 0.3),
    "hall": ("==_", ";", 0.8),
    "barracks": ("^", "~~/", 0.9),
    "library": ("=", '"""', 1.0),
    "storage": ("", "%%;;", 1.4),
    "shrine": ("&", "", 0.3),
    "crypt": ("::", ":", 0.7),
    "treasure": ("", "$$%", 0.7),
    "boss": ("*", "/", 0.4),
}
DRESS_FILLER = ("hall", "barracks", "library", "storage", "shrine", "crypt")


def dress_rooms(g):
    """Rooms = 4-connected groups of 'open' floor cells (all 8 neighbours walkable), grown by one
    ring of floor; everything else walkable is corridor. Returns (rooms as cell lists, owner map)."""
    h, w = len(g), len(g[0])
    walk_ = lambda x, y: 0 <= x < w and 0 <= y < h and g[y][x] != WALL
    opn = {(x, y) for y in range(h) for x in range(w)
           if walk_(x, y) and all(walk_(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))}
    rooms, seen = [], set()
    for c in sorted(opn, key=lambda p: (p[1], p[0])):
        if c in seen:
            continue
        q, reg = collections.deque([c]), []
        seen.add(c)
        while q:
            cx, cy = q.popleft()
            reg.append((cx, cy))
            for n in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                if n in opn and n not in seen:
                    seen.add(n)
                    q.append(n)
        if len(reg) >= 4:
            rooms.append(reg)
    owner = {}
    for i, reg in enumerate(rooms):
        for c in reg:
            owner[c] = i
    for i, reg in enumerate(rooms):
        for (cx, cy) in list(reg):
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    n = (cx + dx, cy + dy)
                    if walk_(*n) and n not in owner:
                        owner[n] = i
                        reg.append(n)
    return rooms, owner


def _dress_dist(g, start):
    h, w = len(g), len(g[0])
    d, q = {start: 0}, collections.deque([start])
    while q:
        cx, cy = q.popleft()
        for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
            if 0 <= nx < w and 0 <= ny < h and g[ny][nx] not in (WALL,) and (nx, ny) not in d:
                d[(nx, ny)] = d[(cx, cy)] + 1
                q.append((nx, ny))
    return d


def dress(seed, g, density=1.0, clutter=12):
    """Furniture dressing by room role on any '#'/'.' dungeon grid. Finds rooms (open floor),
    gives roles by graph distance from the entrance (farthest = boss, next = treasure, the rest
    from a filler list), then places centre items near the room middle and wall items against
    walls, torches in walls and rubble in corridors. A blocking item goes down only if every
    walkable cell stays connected and it does not touch a doorway (room cell next to corridor).
    Returns (grid, info) with info.rule_breaks counted by an independent re-check."""
    rng = Rng(seed, "dress")
    h, w = len(g), len(g[0])
    grid = [list(r.ljust(w, WALL)) for r in g]
    rooms, owner = dress_rooms(grid)
    info = {"rooms": [], "items": {}, "rule_breaks": 0, "rejected": 0}
    if not rooms:
        return ["".join(r) for r in grid], info
    walkable = [(x, y) for y in range(h) for x in range(w) if grid[y][x] != WALL]
    s = next(((x, y) for (x, y) in walkable if grid[y][x] == "S"), None)
    ent = owner.get(s) if s else None
    if ent is None:
        ent = min(range(len(rooms)), key=lambda i: min(x + y for x, y in rooms[i]))
    cen = [sorted(r)[len(r) // 2] for r in rooms]
    dist = _dress_dist(grid, cen[ent])
    order = sorted(range(len(rooms)), key=lambda i: (dist.get(cen[i], 1 << 30), i))
    roles = {ent: "entrance"}
    rest = [i for i in reversed(order) if i != ent]
    if len(rest) >= 1:
        roles[rest[0]] = "boss" if len(rooms) >= 3 else "treasure"
    if len(rest) >= 2 and len(rooms) >= 3:
        roles[rest[1]] = "treasure"
    for i in range(len(rooms)):
        if i not in roles:
            roles[i] = rng.pick(DRESS_FILLER)
    corridor = {c for c in walkable if c not in owner}
    doorway = {c for c in owner for n in ((c[0] + 1, c[1]), (c[0] - 1, c[1]), (c[0], c[1] + 1), (c[0], c[1] - 1))
               if n in corridor or (n in owner and owner[n] != owner[c])}

    def keeps_connected(c):
        grid[c[1]][c[0]] = "?"
        free = [p for p in walkable if _dress_free(grid[p[1]][p[0]])]
        ok = not free or len(_dress_reach(grid, free[0])) == len(free)
        grid[c[1]][c[0]] = FLOOR
        return ok

    def put(c, it):
        x, y = c
        if grid[y][x] != FLOOR or c in doorway:
            return False
        if it not in DRESS_PASSABLE and not keeps_connected(c):
            info["rejected"] += 1
            return False
        grid[y][x] = it
        info["items"][DRESS_ITEMS[it]] = info["items"].get(DRESS_ITEMS[it], 0) + 1
        return True

    for i in sorted(range(len(rooms)), key=lambda k: order.index(k)):
        role, reg = roles[i], sorted(rooms[i])
        mid_items, wall_items, per10 = DRESS_ROLES[role]
        cx = sum(x for x, _ in reg) / len(reg)
        cy = sum(y for _, y in reg) / len(reg)
        by_mid = sorted(reg, key=lambda p: ((p[0] - cx) ** 2 + (p[1] - cy) ** 2, p))
        placed = 0
        for it in mid_items:
            for c in by_mid[:9]:
                if put(c, it):
                    placed += 1
                    break
        hug = [c for c in reg if any(grid[c[1] + dy][c[0] + dx] == WALL for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))]
        want = int(len(reg) * per10 * density / 10)
        tries = 0
        while wall_items and placed < want + len(mid_items) and hug and tries < 6 * len(hug):
            tries += 1
            if put(rng.pick(hug), rng.pick(wall_items)):
                placed += 1
        walls = sorted({(x + dx, y + dy) for x, y in reg for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
                        if 0 <= y + dy < h and 0 <= x + dx < w and grid[y + dy][x + dx] == WALL})
        lit = []
        for wc in [walls[k] for k in sorted(rng.below(len(walls)) for _ in range(len(walls)))] if walls else []:
            if len(lit) >= max(1, len(walls) // 10):
                break
            if all(abs(wc[0] - a) + abs(wc[1] - b) >= 5 for a, b in lit):
                grid[wc[1]][wc[0]] = "!"
                lit.append(wc)
        info["items"]["torch"] = info["items"].get("torch", 0) + len(lit)
        info["rooms"].append({"role": role, "cells": len(reg), "items": placed, "torches": len(lit)})
    if clutter:
        for c in sorted(corridor, key=lambda p: (p[1], p[0])):
            if grid[c[1]][c[0]] == FLOOR and rng.chance(1, clutter):
                put(c, ",")
    out = ["".join(r) for r in grid]
    info["rule_breaks"] = dress_check(g, out)
    info["room_role"] = [roles[i] for i in range(len(rooms))]
    info["roles"] = {r: sum(1 for x in roles.values() if x == r) for r in sorted(set(roles.values()))}
    return out, info


def _dress_free(ch):
    return ch not in (WALL, "?", "!") and (ch not in DRESS_ITEMS or ch in DRESS_PASSABLE)


def _dress_reach(grid, start):
    h, w = len(grid), len(grid[0])
    ok = _dress_free
    seen, q = {start}, collections.deque([start])
    while q:
        cx, cy = q.popleft()
        for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
            if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in seen and ok(grid[ny][nx]):
                seen.add((nx, ny))
                q.append((nx, ny))
    return seen


def dress_check(before, after):
    """Independent check: torches only replace walls, other items only replace '.', and every cell
    walkable before that is still walkable is in one connected piece. Returns the break count."""
    breaks = 0
    free = []
    for y, (a, b) in enumerate(zip(before, after)):
        for x, (p, q) in enumerate(zip(a.ljust(len(b), WALL), b)):
            if p != q and not ((q == "!" and p == WALL) or (p == FLOOR and q in DRESS_ITEMS and q != "!")):
                breaks += 1
            if _dress_free(q):
                free.append((x, y))
    if free and len(_dress_reach([list(r) for r in after], free[0])) != len(free):
        breaks += 1
    return breaks


DRESS_COLOURS = {WALL: (32, 30, 40), FLOOR: (214, 204, 182), ",": (150, 140, 120), "!": (255, 170, 40),
                 "$": (240, 200, 40), "=": (140, 90, 50), "_": (170, 120, 70), "~": (90, 120, 200),
                 '"': (110, 60, 40), "&": (230, 230, 250), "*": (200, 40, 60), "%": (160, 120, 60),
                 ";": (120, 80, 40), ":": (90, 90, 100), "/": (150, 160, 170), "^": (230, 80, 20)}
DRESS_ROLE_TINT = {"entrance": (200, 225, 200), "hall": (226, 210, 180), "barracks": (210, 200, 200),
                   "library": (215, 200, 225), "storage": (205, 195, 170), "shrine": (215, 230, 240),
                   "crypt": (190, 190, 195), "treasure": (240, 228, 170), "boss": (235, 190, 185)}


def dress_png(path, grid, rooms_owner=None, roles=None, scale=8):
    h, w = len(grid), len(grid[0])
    rows = []
    for y in range(h):
        for yy in range(scale):
            line = bytearray()
            for x in range(w):
                ch = grid[y][x]
                base = DRESS_COLOURS.get(ch, (120, 200, 120))
                if ch == FLOOR or ch in DRESS_ITEMS and ch != "!":
                    i = rooms_owner.get((x, y)) if rooms_owner else None
                    floor = DRESS_ROLE_TINT.get(roles[i], DRESS_COLOURS[FLOOR]) if i is not None and roles else DRESS_COLOURS[FLOOR]
                else:
                    floor = base
                for xx in range(scale):
                    edge = xx < 1 or yy < 1 or xx >= scale - 1 or yy >= scale - 1
                    if ch in DRESS_ITEMS and not edge and (ch != "," or (xx + yy) % 3 == 0):
                        line += bytes(base)
                    else:
                        line += bytes(floor)
            rows.append(line)
    write_png(path, w * scale, h * scale, rows, rgb=True)


# Wang-16 sets (cr31 "Wang tiles"): the edge set keys a solid cell on its four
# edge neighbours (N=1 E=2 S=4 W=8); the corner set (marching squares, dual grid)
# puts one tile on every grid vertex keyed by the four cells that meet there
# (NW=1 NE=2 SE=4 SW=8). The terrain form gives each corner a class id, so one
# vertex tile can mix up to four terrains; layer k's 16-index is the mask of
# corners whose class >= k (the stacked-transition way to draw it).
WANG_EDGE = ((0, -1, 1), (1, 0, 2), (0, 1, 4), (-1, 0, 8))


def wang_edge(g, solid=WALL, edge=True):
    """Wang-16 edge tile per solid cell (-1 elsewhere). Returns (tiles, stats)."""
    h, w = len(g), max((len(r) for r in g), default=0)

    def on(x, y):
        if 0 <= y < h and 0 <= x < w:
            return x < len(g[y]) and g[y][x] in solid
        return edge
    tiles = [[sum(b for dx, dy, b in WANG_EDGE if on(x + dx, y + dy)) if on(x, y) else -1
              for x in range(w)] for y in range(h)]
    return tiles, wang_edge_stats(tiles, edge)


def wang_edge_stats(tiles, edge=True):
    """Every edge bit must equal the neighbour's solidity, and each pair of solid
    neighbours must agree on their shared edge (A's E bit and B's W bit both set)."""
    h, w = len(tiles), len(tiles[0]) if tiles else 0
    hist, bad = {}, 0

    def on(x, y):
        return tiles[y][x] >= 0 if 0 <= y < h and 0 <= x < w else edge
    for y in range(h):
        for x in range(w):
            i = tiles[y][x]
            if i < 0:
                continue
            hist[i] = hist.get(i, 0) + 1
            for dx, dy, b in WANG_EDGE:
                if bool(i & b) != on(x + dx, y + dy):
                    bad += 1
            for dx, dy, b, ob in ((1, 0, 2, 8), (0, 1, 4, 1)):
                if 0 <= x + dx < w and 0 <= y + dy < h and tiles[y + dy][x + dx] >= 0:
                    if bool(i & b) != bool(tiles[y + dy][x + dx] & ob):
                        bad += 1
    return {"set": "edge16", "cells": w * h, "solid": sum(hist.values()), "distinct": len(hist), "of": 16,
            "missing": [i for i in range(16) if i not in hist],
            "hist": {str(k): hist[k] for k in sorted(hist)}, "rule_breaks": bad}


def wang_corner(g, terrains=None, solid=WALL, edge=None):
    """Corner (dual-grid) tiles: an (h+1) x (w+1) grid of 4-tuples (NW, NE, SE, SW) of
    terrain class ids. `terrains` lists glyph groups low to high ("~", ".", "#"); a cell
    whose glyph is in no group is class 0. Without terrains: class 1 = `solid`, 0 = rest.
    Off-grid cells take class `edge` (default: the nearest on-grid cell, clamped)."""
    h, w = len(g), max((len(r) for r in g), default=0)
    groups = list(terrains) if terrains else ["", solid]
    cls = {}
    for k, grp in enumerate(groups):
        for ch in grp:
            cls[ch] = k

    def c(x, y):
        if not (0 <= y < h and 0 <= x < w):
            if edge is not None:
                return edge
            x, y = min(max(x, 0), w - 1), min(max(y, 0), h - 1)
        return cls.get(g[y][x], 0) if x < len(g[y]) else 0
    cells = [[c(x, y) for x in range(-1, w + 1)] for y in range(-1, h + 1)]
    tiles = [[(cells[vy][vx], cells[vy][vx + 1], cells[vy + 1][vx + 1], cells[vy + 1][vx])
              for vx in range(w + 1)] for vy in range(h + 1)]
    return tiles, wang_corner_stats(tiles, len(groups), cells)


def corner_layer(t, k):
    """Layer k's 16-index of a corner tile: NW=1 NE=2 SE=4 SW=8 where class >= k."""
    return sum(b for v, b in zip(t, (1, 2, 4, 8)) if v >= k)


def wang_corner_stats(tiles, n=2, cells=None):
    """Neighbouring vertex tiles must share corners: right neighbour's NW/SW equal this
    NE/SE, lower neighbour's NW/NE equal this SW/SE. With `cells` (the padded class grid)
    each corner is also checked against the cell it covers."""
    h, w = len(tiles), len(tiles[0]) if tiles else 0
    hist, pairs, bad = {}, {}, 0
    for y in range(h):
        for x in range(w):
            t = tiles[y][x]
            hist[t] = hist.get(t, 0) + 1
            kinds = sorted(set(t))
            if len(kinds) > 1:
                key = "-".join(map(str, kinds))
                pairs[key] = pairs.get(key, 0) + 1
            if x + 1 < w:
                r = tiles[y][x + 1]
                bad += (r[0] != t[1]) + (r[3] != t[2])
            if y + 1 < h:
                d = tiles[y + 1][x]
                bad += (d[0] != t[3]) + (d[1] != t[2])
            if cells is not None:
                bad += (t != (cells[y][x], cells[y][x + 1], cells[y + 1][x + 1], cells[y + 1][x]))
    full = n ** 4
    layers = {str(k): len({corner_layer(t, k) for t in hist}) for k in range(1, n)}
    return {"set": "corner", "terrains": n, "vertices": w * h, "distinct": len(hist), "of": full,
            "transitions": {k: pairs[k] for k in sorted(pairs)}, "layer_distinct": layers,
            "rule_breaks": bad}


def wang_text(tiles, corner=False):
    if corner:
        return [" ".join("".join(map(str, t)) for t in r) for r in tiles]
    return [" ".join("%2d" % i if i >= 0 else " ." for i in r) for r in tiles]


TERRAIN_RGB = (b"\x2a\x5c\xa8", b"\x6c\xa8\x4a", b"\x8a\x7a\x5a", b"\xe8\xe8\xf0", b"\x20\x22\x2a", b"\xc8\xb0\x60")


def wang_png(path, tiles, corner=False, scale=4):
    """Edge set: each cell as 3x3 subcells, centre plus an arm per set edge bit.
    Corner set: each vertex tile as 2x2 quadrants coloured by corner class, laid on the
    dual grid, so a seam anywhere would show as a colour step mid-cell."""
    h, w = len(tiles), len(tiles[0])
    if corner:
        k = 2 * scale
        img = [bytearray(w * k * 3) for _ in range(h * k)]
        for y in range(h):
            for x in range(w):
                for q, (sx, sy) in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
                    col = TERRAIN_RGB[tiles[y][x][q] % len(TERRAIN_RGB)]
                    for yy in range(scale):
                        line = img[y * k + sy * scale + yy]
                        p = (x * k + sx * scale) * 3
                        line[p:p + 3 * scale] = col * scale
        write_png(path, w * k, h * k, img, rgb=True)
        return
    k = 3 * scale
    img = [bytearray(b"\xe8\xe0\xcc" * (w * k)) for _ in range(h * k)]
    sub = {(1, 1): None, (1, 0): 1, (2, 1): 2, (1, 2): 4, (0, 1): 8}
    for y in range(h):
        for x in range(w):
            i = tiles[y][x]
            if i < 0:
                continue
            for (sx, sy), b in sub.items():
                if b is not None and not i & b:
                    continue
                for yy in range(scale):
                    line = img[y * k + sy * scale + yy]
                    p = (x * k + sx * scale) * 3
                    line[p:p + 3 * scale] = b"\x20\x22\x2a" * scale
    write_png(path, w * k, h * k, img, rgb=True)


# ---- life
# Life-like and Generations cellular automata from a rule string. "B3/S23" (Life),
# "S23/B3", "23/3" (S/B), Generations "B2/S/C3" or "/2/3" (S/B/C, Brian's Brain).
LIFE_RULES = {"life": "B3/S23", "highlife": "B36/S23", "seeds": "B2/S", "daynight": "B3678/S34678",
              "maze": "B3/S12345", "coral": "B3/S45678", "replicator": "B1357/S1357",
              "brian": "B2/S/C3", "starwars": "B2/S345/C4", "frogs": "B34/S12/C3"}


LTL_RULES = {"bosco": "R5,C0,M1,S34..58,B34..45,NM", "majority": "R4,C0,M1,S41..81,B41..81,NM",
             "waffle": "R7,C0,M1,S100..200,B75..170,NM", "globe": "R8,C0,M0,S163..223,B74..252,NM"}


def ltl_rule(t):
    """Larger than Life rule 'R5,C0,M1,S34..58,B34..45,NM' (Golly/Evans): range R, C states
    (0 or 2 = two-state), M1 counts the cell itself, S/B count ranges, N = M Moore, N von Neumann,
    H hexagonal. Returns (birth, survive, states, (hood, r, mid))."""
    d = {}
    for part in t.split(","):
        if not part:
            continue
        k, v = part[0], part[1:]
        if k in d or k not in "RCMSBN":
            raise ValueError("bad LtL part %r" % part)
        d[k] = v
    if not d.get("R", "").isdigit() or not 1 <= int(d["R"]) <= 50:
        raise ValueError("LtL needs R1..R50")
    r = int(d["R"])
    if not d.get("C", "0").isdigit():
        raise ValueError("LtL C must be a number")
    c = int(d.get("C", "0") or 0)
    c = 2 if c in (0, 1) else c
    if not 2 <= c <= 36:
        raise ValueError("states must be 2-36")
    mid = d.get("M", "0")
    if mid not in ("0", "1"):
        raise ValueError("LtL M must be 0 or 1")
    hood = {"M": "moore", "N": "vonneumann", "H": "hex", "": "moore"}.get(d.get("N", "M"))
    if hood is None:
        raise ValueError("LtL N must be M, N or H")
    top = len(life_offsets(hood, r)) + (mid == "1")
    sets = []
    for k in "BS":
        out = set()
        for rng in filter(None, d.get(k, "").split(";")):
            lo, _, hi = rng.partition("..")
            if not lo.isdigit() or (hi and not hi.isdigit()):
                raise ValueError("bad LtL range %r" % rng)
            lo, hi = int(lo), int(hi or lo)
            if hi > top or lo > hi:
                raise ValueError("LtL range %s..%s outside 0..%d" % (lo, hi, top))
            out.update(range(lo, hi + 1))
        sets.append(frozenset(out))
    return sets[0], sets[1], c, (hood, r, mid == "1")


def life_offsets(hood, r=1):
    """Neighbour offsets (not the cell itself). Hex is Golly's skewed square grid:
    (x+1,y-1) and (x-1,y+1) are not neighbours, so |dx-dy| <= r."""
    out = []
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if (dx or dy) and (hood == "moore" or (hood == "vonneumann" and abs(dx) + abs(dy) <= r)
                               or (hood == "hex" and abs(dx - dy) <= r)):
                out.append((dx, dy))
    return out


def life_rule(text):
    """Parse a rule string into (birth set, survive set, states), plus a fourth item
    (hood, range, count-self) for anything but the Moore range-1 neighbourhood:
    a trailing H (hex, 6 neighbours) or V (von Neumann, 4) on a B/S rule, or a Larger than Life rule."""
    t = LIFE_RULES.get(text.strip().lower(), text).strip().upper().replace(" ", "")
    t = LTL_RULES.get(t.lower(), t)
    if t[:1] == "R" and "," in t:
        return ltl_rule(t)
    hood = {"H": "hex", "V": "vonneumann"}.get(t[-1:]) if len(t) > 1 else None
    if hood:
        t = t[:-1]
    b = s = None
    c = 2
    parts = t.split("/")
    if any(p[:1] in "BSCG" and p for p in parts):
        for p in parts:
            if not p:
                continue
            k, v = p[0], p[1:]
            if k not in "BSCG" or not (v.isdigit() or (v == "" and k in "BS")):
                raise ValueError("bad rule part %r" % p)
            if k == "B":
                b = v
            elif k == "S":
                s = v
            else:
                c = int(v)
        b, s = b or "", s or ""
    else:
        if len(parts) not in (2, 3) or not all(p == "" or p.isdigit() for p in parts):
            raise ValueError("bad rule %r" % text)
        s, b = parts[0], parts[1]
        if len(parts) == 3:
            c = int(parts[2] or 2)
    top = {"hex": 6, "vonneumann": 4}.get(hood, 8)
    if any(int(ch) > top for ch in b + s):
        raise ValueError("neighbour counts are 0-%d" % top)
    if not 2 <= c <= 36:
        raise ValueError("states must be 2-36")
    out = (frozenset(int(ch) for ch in b), frozenset(int(ch) for ch in s), c)
    return out + ((hood, 1, False),) if hood else out


def _ranges(vals):
    out = []
    for x in sorted(vals):
        if out and out[-1][1] == x - 1:
            out[-1][1] = x
        else:
            out.append([x, x])
    return ";".join("%d..%d" % (a, b) if a != b else "%d" % a for a, b in out)


def rule_text(rule):
    b, s, c = rule[:3]
    hood = rule[3] if len(rule) > 3 else None
    if hood and (hood[1] > 1 or hood[2]):
        return "R%d,C%d,M%d,S%s,B%s,N%s" % (hood[1], c if c > 2 else 0, hood[2], _ranges(s), _ranges(b),
                                            {"moore": "M", "vonneumann": "N", "hex": "H"}[hood[0]])
    r = "B%s/S%s" % ("".join(map(str, sorted(b))), "".join(map(str, sorted(s))))
    return r + ("/C%d" % c if c > 2 else "") + ({"hex": "H", "vonneumann": "V"}.get(hood[0], "") if hood else "")


def life_counts(g, hood, r, mid, wrap):
    """Alive-neighbour counts for any neighbourhood: Moore by a summed-area table, others by offsets."""
    h, w = len(g), len(g[0])
    a = [[1 if v == 1 else 0 for v in row] for row in g]
    if hood == "moore":
        H, W = (h + 2 * r, w + 2 * r) if wrap else (h, w)
        S = [[0] * (W + 1) for _ in range(H + 1)]
        for y in range(H):
            acc, sy, s1 = 0, S[y], S[y + 1]
            src = a[(y - r) % h] if wrap else a[y]
            for x in range(W):
                acc += src[(x - r) % w] if wrap else src[x]
                s1[x + 1] = sy[x + 1] + acc
        out = []
        for y in range(h):
            row = []
            for x in range(w):
                if wrap:
                    y0, y1, x0, x1 = y, y + 2 * r + 1, x, x + 2 * r + 1
                else:
                    y0, y1, x0, x1 = max(0, y - r), min(h, y + r + 1), max(0, x - r), min(w, x + r + 1)
                n = S[y1][x1] - S[y0][x1] - S[y1][x0] + S[y0][x0]
                row.append(n if mid else n - a[y][x])
            out.append(row)
        return out
    offs = life_offsets(hood, r)
    out = []
    for y in range(h):
        row = []
        for x in range(w):
            n = a[y][x] if mid else 0
            for dx, dy in offs:
                yy, xx = y + dy, x + dx
                if wrap:
                    n += a[yy % h][xx % w]
                elif 0 <= yy < h and 0 <= xx < w:
                    n += a[yy][xx]
            row.append(n)
        out.append(row)
    return out


def life_step(g, rule, wrap=False):
    """One synchronous step. Cells: 0 dead, 1 alive, 2..C-1 dying (Generations).
    Only alive cells count as neighbours."""
    b, s, c = rule[:3]
    h, w = len(g), len(g[0])
    if len(rule) > 3:
        cnt = life_counts(g, rule[3][0], rule[3][1], rule[3][2], wrap)
        return [[(v + 1) % c if v >= 2 else (1 if cnt[y][x] in s else 2 % c) if v == 1
                 else (1 if cnt[y][x] in b else 0) for x, v in enumerate(row)] for y, row in enumerate(g)]
    out = []
    for y in range(h):
        row = []
        for x in range(w):
            v = g[y][x]
            if v >= 2:
                row.append((v + 1) % c)
                continue
            n = 0
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dx or dy:
                        yy, xx = y + dy, x + dx
                        if wrap:
                            n += g[yy % h][xx % w] == 1
                        elif 0 <= yy < h and 0 <= xx < w:
                            n += g[yy][xx] == 1
            if v == 1:
                row.append(1 if n in s else (2 % c))
            else:
                row.append(1 if n in b else 0)
        out.append(row)
    return out


def life_soup(seed, w, h, fill=35):
    rng = Rng(seed, "life")
    return [[1 if rng.below(100) < fill else 0 for _ in range(w)] for _ in range(h)]


def life(seed, w, h, rule="B3/S23", fill=35, steps=200, wrap=False, grid=None):
    """Run a soup (or `grid`) up to `steps` steps, stopping at the first repeated state.
    Returns (final grid, stats): population series, period (1 = still life, 0 = extinct,
    None = no repeat within steps), transient length."""
    r = life_rule(rule) if isinstance(rule, str) else rule
    g = [row[:] for row in grid] if grid is not None else life_soup(seed, w, h, fill)
    seen = {}
    pop = []
    period = start = None
    for t in range(steps + 1):
        key = hashlib.sha1(bytes(v for row in g for v in row)).digest()
        pop.append(sum(v == 1 for row in g for v in row))
        if key in seen:
            start, period = seen[key], t - seen[key]
            break
        seen[key] = t
        if t < steps:
            g = life_step(g, r, wrap)
    if period is not None and not any(v for row in g for v in row):
        period = 0
    return g, {"rule": rule_text(r), "states": r[2], "steps": len(pop) - 1, "period": period,
               "transient": start, "population": pop[-1], "pop_max": max(pop), "pop_min": min(pop),
               "series": pop}


def life_text(g):
    return ["".join(".#"[v] if v < 2 else "0123456789abcdefghijklmnopqrstuvwxyz"[min(v - 1, 35)] for v in row)
            for row in g]


def life_parse(lines):
    return [[0 if ch in ".0 " else 1 if ch in "#O*" else (int(ch, 36) + 1) for ch in ln] for ln in lines]


def life_check(prev, nxt, rule, wrap=False):
    """Count cells of `nxt` that break the rule given `prev`, counting neighbours again
    by a different route (a padded or wrapped copy) so the stepper is checked independently."""
    b, s, c = rule[:3]
    h, w = len(prev), len(prev[0])
    if len(rule) > 3:
        hood, r, mid = rule[3]
        offs = life_offsets(hood, r) + ([(0, 0)] if mid else [])
        if wrap:
            pad = [[prev[(y - r) % h][(x - r) % w] for x in range(w + 2 * r)] for y in range(h + 2 * r)]
        else:
            edge = [[0] * (w + 2 * r) for _ in range(r)]
            pad = edge + [[0] * r + row + [0] * r for row in prev] + [e[:] for e in edge]
        bad = 0
        for y in range(h):
            for x in range(w):
                n = sum(pad[y + r + dy][x + r + dx] == 1 for dx, dy in offs)
                v = prev[y][x]
                want = (v + 1) % c if v >= 2 else (1 if n in s else 2 % c) if v == 1 else (1 if n in b else 0)
                bad += nxt[y][x] != want
        return bad
    if wrap:
        pad = [prev[(y - 1) % h][-1:] + prev[(y - 1) % h] + prev[(y - 1) % h][:1] for y in range(h + 2)]
    else:
        pad = [[0] * (w + 2)] + [[0] + r + [0] for r in prev] + [[0] * (w + 2)]
    bad = 0
    for y in range(h):
        for x in range(w):
            blk = [pad[y + i][x + j] for i in range(3) for j in range(3)]
            n = sum(v == 1 for v in blk) - (blk[4] == 1)
            v = prev[y][x]
            want = (v + 1) % c if v >= 2 else (1 if n in s else 2 % c) if v == 1 else (1 if n in b else 0)
            bad += nxt[y][x] != want
    return bad


def life_rle(g, rule=None):
    """Golly RLE text for a grid: b/o for two states, ./A-X for Generations (A = alive)."""
    states = rule[2] if rule else max([v for row in g for v in row] + [1]) + 1
    sym = (lambda v: "bo"[v]) if states <= 2 else (lambda v: "." if v == 0 else chr(64 + v))
    head = "x = %d, y = %d" % (len(g[0]) if g else 0, len(g)) + (", rule = %s" % rule_text(rule) if rule else "")
    toks, blank = [], 0
    for i, row in enumerate(g):
        runs, prev, n = [], None, 0
        for v in row:
            if v == prev:
                n += 1
            else:
                if prev is not None:
                    runs.append((n, prev))
                prev, n = v, 1
        if prev is not None:
            runs.append((n, prev))
        if runs and runs[-1][1] == 0:
            runs.pop()
        blank += i > 0
        if not runs:
            continue
        if blank:
            toks.append("%d$" % blank if blank > 1 else "$")
        blank = 0
        toks.extend(("%d%s" % (k, sym(v)) if k > 1 else sym(v)) for k, v in runs)
    toks.append("!")
    lines, cur = [], ""
    for t in toks:
        if len(cur) + len(t) > 70:
            lines.append(cur)
            cur = ""
        cur += t
    return [head] + lines + [cur]


def life_rle_parse(lines):
    """Read Golly RLE (comments #, header x/y/rule, runs of b o . A-X $ !). Returns (grid, rule string or None)."""
    w = h = None
    rule = None
    body = []
    for ln in lines:
        t = ln.strip()
        if not t or t.startswith("#"):
            continue
        if w is None and t.replace(" ", "").startswith("x="):
            for kv in t.split(","):
                k, _, v = kv.partition("=")
                k, v = k.strip().lower(), v.strip()
                if k == "x":
                    w = int(v)
                elif k == "y":
                    h = int(v)
                elif k == "rule":
                    rule = t.split("=", 3)[-1].strip() if "rule" in t else v
            continue
        body.append(t)
    if w is None:
        raise ValueError("RLE has no 'x = , y =' header")
    rows, row, n = [], [], ""
    for ch in "".join(body):
        if ch.isdigit():
            n += ch
            continue
        if ch.isspace():
            continue
        k = int(n or 1)
        n = ""
        if ch == "!":
            break
        if ch == "$":
            rows.append(row)
            rows.extend([] for _ in range(k - 1))
            row = []
        elif ch in "b.":
            row += [0] * k
        elif ch == "o":
            row += [1] * k
        elif "A" <= ch <= "X":
            row += [ord(ch) - 64] * k
        else:
            raise ValueError("bad RLE symbol %r" % ch)
    rows.append(row)
    w = max([w] + [len(r) for r in rows])
    h = max(h or 0, len(rows))
    rows += [[] for _ in range(h - len(rows))]
    return [r + [0] * (w - len(r)) for r in rows], rule


def life_png(path, g, scale=4, states=2):
    h, w = len(g), len(g[0])
    img = []
    for row in g:
        line = bytearray()
        for v in row:
            if v == 0:
                px = b"\x10\x12\x18"
            elif v == 1:
                px = b"\xf0\xe8\xc0"
            else:
                k = 40 + int(150 * (states - v) / max(1, states - 2))
                px = bytes((k // 3, k // 2, k))
            line += px * scale
        img.extend([bytes(line)] * scale)
    write_png(path, w * scale, h * scale, img, rgb=True)


def life_range(n, w, h, rule="B3/S23", fill=35, steps=200, wrap=False):
    r = life_rule(rule)
    periods, pops, finals, bad = {}, [], set(), 0
    for sd in range(1, n + 1):
        g0 = life_soup(sd, w, h, fill)
        g1 = life_step(g0, r, wrap)
        bad += life_check(g0, g1, r, wrap)
        g, st = life(sd, w, h, r, fill, steps, wrap)
        key = "none" if st["period"] is None else "extinct" if st["period"] == 0 else str(st["period"])
        periods[key] = periods.get(key, 0) + 1
        pops.append(st["population"])
        finals.add(hashlib.sha1(bytes(v for row in g for v in row)).hexdigest())
    pops.sort()
    return {"rule": rule_text(r), "seeds": n, "periods": dict(sorted(periods.items())),
            "pop_p50": pops[n // 2], "pop_min": pops[0], "pop_max": pops[-1],
            "distinct_finals": len(finals), "rule_breaks": bad}


# ---- cli
def read_grid(path, parser=None):
    try:
        with open(path, encoding="utf-8") as f:
            return [ln.rstrip("\n") for ln in f if ln.strip()]
    except (OSError, UnicodeDecodeError) as e:
        if parser is None:
            raise
        parser.error("cannot read grid file %s: %s" % (path, getattr(e, "strerror", None) or e))


# ---- sokoban
SOKO_DIRS = ((0, -1, "U"), (0, 1, "D"), (-1, 0, "L"), (1, 0, "R"))


def soko_parse(rows):
    """XSB rows -> (walls set, goals set, boxes frozenset, player). # wall, . goal, $ box, * box on goal, @ player, + player on goal."""
    walls, goals, boxes, player = set(), set(), set(), None
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            if c == "#":
                walls.add((x, y))
            if c in ".*+":
                goals.add((x, y))
            if c in "$*":
                boxes.add((x, y))
            if c in "@+":
                player = (x, y)
    if player is None:
        raise ValueError("no player @")
    if not boxes or len(boxes) != len(goals):
        raise ValueError("need as many boxes as goals (%d boxes, %d goals)" % (len(boxes), len(goals)))
    return walls, goals, frozenset(boxes), player


def soko_text(w, h, walls, goals, boxes, player):
    out = []
    for y in range(h):
        row = []
        for x in range(w):
            p = (x, y)
            if p in walls:
                row.append("#")
            elif p in boxes:
                row.append("*" if p in goals else "$")
            elif p == player:
                row.append("+" if p in goals else "@")
            else:
                row.append("." if p in goals else " ")
        out.append("".join(row).rstrip() or "")
    return out


def soko_reach(walls, boxes, start):
    seen, stack = {start}, [start]
    while stack:
        x, y = stack.pop()
        for dx, dy, _ in SOKO_DIRS:
            q = (x + dx, y + dy)
            if q not in seen and q not in walls and q not in boxes:
                seen.add(q)
                stack.append(q)
    return seen


def soko_live(walls, goals, floor):
    """Cells a box can stand on and still reach a goal: pull every goal backwards (box at c, player at c+d, box goes to c+d)."""
    live, stack = set(goals), list(goals)
    while stack:
        x, y = stack.pop()
        for dx, dy, _ in SOKO_DIRS:
            b, p = (x + dx, y + dy), (x + 2 * dx, y + 2 * dy)
            if b not in live and b in floor and p in floor:
                live.add(b)
                stack.append(b)
    return live


def soko_solve(walls, goals, boxes, player, limit=200000):
    """Push-optimal BFS. Returns (pushes list [(x, y, dir)] or None, states explored, exhausted bool)."""
    floor = soko_reach(walls, set(), player)
    live = soko_live(walls, goals, floor)
    goals = frozenset(goals)

    def key(bx, pl):
        return bx, min(soko_reach(walls, bx, pl))
    start = key(frozenset(boxes), player)
    if start[0] == goals:
        return [], 1, False
    prev = {start: None}
    frontier = [(start, player)]
    while frontier:
        nxt = []
        for st, pl in frontier:
            bx = st[0]
            reach = soko_reach(walls, bx, pl)
            for b in sorted(bx):
                for dx, dy, dn in SOKO_DIRS:
                    stand, to = (b[0] - dx, b[1] - dy), (b[0] + dx, b[1] + dy)
                    if stand not in reach or to in walls or to in bx or to not in live:
                        continue
                    nb = (bx - {b}) | {to}
                    k = key(nb, b)
                    if k in prev:
                        continue
                    prev[k] = (st, (b[0], b[1], dn))
                    if nb == goals:
                        path, cur = [], k
                        while prev[cur] is not None:
                            cur, mv = prev[cur]
                            path.append(mv)
                        return path[::-1], len(prev), False
                    if len(prev) >= limit:
                        return None, len(prev), True
                    nxt.append((k, b))
        frontier = nxt
    return None, len(prev), False


def soko_replay(walls, goals, boxes, player, pushes):
    """Independent check: replays pushes, each needing the player to walk to the cell behind the box. Returns error text or None."""
    bx = set(boxes)
    for i, (x, y, dn) in enumerate(pushes):
        dx, dy = {d[2]: d[:2] for d in SOKO_DIRS}[dn]
        if (x, y) not in bx:
            return "push %d: no box at %d,%d" % (i, x, y)
        stand, to = (x - dx, y - dy), (x + dx, y + dy)
        if stand not in soko_reach(walls, bx, player):
            return "push %d: player cannot reach %d,%d" % (i, stand[0], stand[1])
        if to in walls or to in bx:
            return "push %d: blocked" % i
        bx.remove((x, y))
        bx.add(to)
        player = (x, y)
    return None if bx == set(goals) else "boxes not all on goals"


def soko_room(rng, w, h):
    walls = {(x, y) for y in range(h) for x in range(w)}
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            if not rng.chance(1, 6):
                walls.discard((x, y))
    floor = [(x, y) for y in range(h) for x in range(w) if (x, y) not in walls]
    if not floor:
        return walls, set()
    best = set()
    seen = set()
    for c in floor:
        if c not in seen:
            reg = soko_reach(walls, set(), c)
            seen |= reg
            if len(reg) > len(best):
                best = reg
    walls = {(x, y) for y in range(h) for x in range(w)} - best
    return walls, best


def sokoban_one(rng, w, h, boxes, pulls, limit):
    walls, floor = soko_room(rng, w, h)
    cells = sorted(floor)
    if len(cells) < boxes * 3 + 2:
        return None
    # goals away from dead corners: need a pull out of the cell
    pullable = [c for c in cells if any((c[0] + dx, c[1] + dy) in floor and (c[0] + 2 * dx, c[1] + 2 * dy) in floor for dx, dy, _ in SOKO_DIRS)]
    if len(pullable) < boxes + 1:
        return None
    rng.shuffle(pullable)
    goals = set(pullable[:boxes])
    bx = set(goals)
    free = [c for c in cells if c not in bx]
    player = rng.pick(free)
    for _ in range(pulls):
        moves = []
        for dx, dy, _ in SOKO_DIRS:
            to = (player[0] + dx, player[1] + dy)
            if to in floor and to not in bx:
                behind = (player[0] - dx, player[1] - dy)
                moves.append((to, behind if behind in bx else None))
        if not moves:
            break
        pulls_only = [m for m in moves if m[1]]
        to, pulled = rng.pick(pulls_only) if pulls_only and rng.chance(2, 3) else rng.pick(moves)
        if pulled:
            bx.remove(pulled)
            bx.add(player)
        player = to
    if bx == goals:
        return None
    sol, states, exhausted = soko_solve(walls, goals, bx, player, limit)
    if sol is None:
        return None
    return {"rows": soko_text(w, h, walls, goals, bx, player), "pushes": len(sol), "solution": ["%d,%d%s" % m for m in sol],
            "states": states, "boxes": boxes}


def sokoban(seed, w=9, h=8, boxes=3, pulls=300, tries=20, limit=200000):
    """Best of `tries` reverse-played rooms by minimum push count, each proven solvable by BFS. Returns dict or None."""
    rng = Rng(seed, "sokoban")
    best = None
    for t in range(tries):
        lvl = sokoban_one(rng, w, h, boxes, pulls, limit)
        if lvl and (best is None or lvl["pushes"] > best["pushes"]):
            best = lvl
            best["try"] = t
    return best


def sokoban_stats(lvl, limit=200000):
    """Independent checks: re-parse the text, replay the stored solution, and re-solve for the same push count."""
    walls, goals, bx, player = soko_parse(lvl["rows"])
    mv = []
    for s in lvl["solution"]:
        a, b = s[:-1].split(",")
        mv.append((int(a), int(b), s[-1]))
    err = soko_replay(walls, goals, bx, player, mv)
    sol, _, _ = soko_solve(walls, goals, bx, player, limit)
    breaks = []
    if err:
        breaks.append(err)
    if sol is None or len(sol) != lvl["pushes"]:
        breaks.append("re-solve gives %s pushes, stored %d" % (None if sol is None else len(sol), lvl["pushes"]))
    return {"pushes": lvl["pushes"], "boxes": len(bx), "rule_breaks": breaks}


def soko_swept(boxes, pushes):
    """Every cell a box stands on while the pushes are played."""
    bx, seen = set(boxes), set(boxes)
    for x, y, dn in pushes:
        dx, dy = {d[2]: d[:2] for d in SOKO_DIRS}[dn]
        bx.remove((x, y)); bx.add((x + dx, y + dy)); seen.add((x + dx, y + dy))
    return seen


def sokoban_populate(seed, lvl, enemies=2, treasure=3, limit=200000):
    """Place enemies (m, block like walls) and treasure (t, walkable pickups) on a solved Sokoban level
    without changing the puzzle: an enemy is kept only if the level re-solves in the same push count with
    it as a wall; treasure only on cells the player can walk to at the start. Goals, boxes and the
    player cell are never used. Own RNG stream. Returns a new level dict with rows and items."""
    rng = Rng(seed, "sokoban-populate")
    walls, goals, bx, player = soko_parse(lvl["rows"])
    w = max(len(r) for r in lvl["rows"])
    h = len(lvl["rows"])
    cells = sorted(c for c in soko_reach(walls, set(), player) if c not in goals and c not in bx and c != player)
    rng.shuffle(cells)
    foes, tried = [], 0
    for c in cells:
        if len(foes) >= enemies:
            break
        tried += 1
        sol, _, _ = soko_solve(walls | set(foes) | {c}, goals, bx, player, limit)
        if sol is not None and len(sol) == lvl["pushes"]:
            foes.append(c)
    block = walls | set(foes)
    open_ = soko_reach(block, bx, player)
    sol, _, _ = soko_solve(block, goals, bx, player, limit)
    swept = soko_swept(bx, sol)
    loot = [c for c in cells if c not in foes and c in open_ and c not in swept][:treasure]
    rows = [list(r.ljust(w)) for r in lvl["rows"]]
    for ch, cs in (("m", foes), ("t", loot)):
        for x, y in cs:
            rows[y][x] = ch
    out = dict(lvl)
    out["rows"] = ["".join(r).rstrip() for r in rows]
    out["solution"] = ["%d,%d%s" % m for m in sol]
    out["items"] = {"m": [list(c) for c in foes], "t": [list(c) for c in loot]}
    out["enemy_tries"] = tried
    return out


def sokoban_populate_stats(lvl, limit=200000):
    """Independent check of a populated level: enemies read back from the text as walls, the stored
    solution replays and the re-solve keeps the push count; every treasure is walkable from the start;
    no item on a goal, box or the player."""
    rows = [r.replace("m", "#").replace("t", " ") for r in lvl["rows"]]
    walls, goals, bx, player = soko_parse(rows)
    breaks = []
    mv = [(int(s[:-1].split(",")[0]), int(s[:-1].split(",")[1]), s[-1]) for s in lvl["solution"]]
    err = soko_replay(walls, goals, bx, player, mv)
    if err:
        breaks.append(err)
    sol, _, _ = soko_solve(walls, goals, bx, player, limit)
    if sol is None or len(sol) != lvl["pushes"]:
        breaks.append("with enemies as walls re-solve gives %s pushes, stored %d" % (None if sol is None else len(sol), lvl["pushes"]))
    reach = soko_reach(walls, bx, player)
    t = [(x, y) for y, r in enumerate(lvl["rows"]) for x, ch in enumerate(r) if ch == "t"]
    m = [(x, y) for y, r in enumerate(lvl["rows"]) for x, ch in enumerate(r) if ch == "m"]
    breaks += ["treasure %d,%d unreachable" % c for c in t if c not in reach]
    breaks += ["item %d,%d on goal/box/player" % c for c in t + m if c in goals or c in bx or c == player]
    breaks += ["treasure %d,%d on a box path" % c for c in t if c in soko_swept(bx, mv)]
    return {"enemies": len(m), "treasure": len(t), "pushes": lvl["pushes"], "rule_breaks": breaks}


def sokoban_range(n, w=9, h=8, boxes=3, pulls=300, tries=20, limit=200000):
    pushes, breaks, fails, shapes = [], 0, 0, set()
    for s in range(1, n + 1):
        lvl = sokoban(s, w, h, boxes, pulls, tries, limit)
        if lvl is None:
            fails += 1
            continue
        st = sokoban_stats(lvl, limit)
        breaks += len(st["rule_breaks"])
        pushes.append(lvl["pushes"])
        shapes.add("\n".join(lvl["rows"]))
    pushes.sort()
    q = lambda f: pushes[min(len(pushes) - 1, int(f * len(pushes)))] if pushes else None
    return {"seeds": n, "levels": len(pushes), "no_level": fails, "rule_breaks": breaks, "distinct": len(shapes),
            "pushes": {"min": pushes[0] if pushes else None, "p50": q(0.5), "p90": q(0.9), "max": pushes[-1] if pushes else None}}


# ---- conlang
CL_STOPS = ["p", "t", "k", "b", "d", "g", "q", "ʔ"]
CL_FRIC = ["f", "s", "ʃ", "x", "h", "v", "z", "θ"]
CL_NASAL = ["m", "n", "ŋ"]
CL_LIQ = ["l", "r", "w", "j"]
CL_VOWELS = ["a", "e", "i", "o", "u", "ə", "aː", "iː", "uː"]
CL_ORDER = CL_STOPS + CL_FRIC + CL_NASAL + CL_LIQ + CL_VOWELS
CL_SPELL = {"ʔ": ["'"], "ʃ": ["sh", "sch", "š"], "x": ["kh", "x", "ch"], "θ": ["th", "þ"], "ŋ": ["ng", "ñ"],
            "j": ["y", "j"], "ə": ["ë", "y"], "aː": ["aa", "á"], "iː": ["ii", "í"], "uː": ["uu", "ú"]}
CL_GLOSS = ["water", "river", "stone", "hill", "mountain", "sea", "sun", "moon", "fire", "tree", "forest", "town",
            "fort", "king", "mother", "father", "child", "bird", "wolf", "horse", "red", "black", "white", "great",
            "old", "new", "north", "south", "gold", "iron", "star", "sky", "wind", "road", "field", "lake", "island",
            "bridge", "death", "home"]
CL_PLACE_HEAD = ["town", "fort", "river", "hill", "lake", "field", "island", "bridge"]
CL_PLACE_MOD = ["stone", "black", "white", "red", "old", "new", "north", "south", "gold", "iron", "wolf", "bird",
                "horse", "star", "sun", "moon", "great", "king", "sea", "wind", "tree"]


def _cl_take(rng, pool, k):
    pool = list(pool)
    out = []
    for _ in range(min(k, len(pool))):
        out.append(pool.pop(rng.below(len(pool))))
    return sorted(out, key=CL_ORDER.index)


def conlang_lang(seed):
    """A language: phoneme inventory, syllable structure, phonotactic bans and a spelling."""
    rng = Rng(seed, "conlang")
    stops = _cl_take(rng, CL_STOPS, rng.range(3, 6))
    fric = _cl_take(rng, CL_FRIC, rng.range(1, 4))
    nasal = _cl_take(rng, CL_NASAL, rng.range(1, 3))
    liq = _cl_take(rng, CL_LIQ, rng.range(1, 4))
    vowels = sorted(set(["a", "i", "u"] + _cl_take(rng, ["e", "o"] + CL_VOWELS[5:], rng.range(0, 4))), key=CL_ORDER.index)
    cons = stops + fric + nasal + liq
    onset_req = rng.chance(1, 3)
    lr = [c for c in liq if c in ("l", "r")]
    cluster = bool(lr) and rng.chance(2, 5)
    coda = rng.pick(["", "N", "N", "C", "C"])
    if coda == "N":
        coda_set = nasal[:]
    elif coda == "C":
        coda_set = _cl_take(rng, [c for c in cons if c not in ("ʔ", "h", "w", "j")], rng.range(2, 5))
    else:
        coda_set = []
    bans = []
    if coda_set:
        for _ in range(rng.range(2, 4)):
            pr = [rng.pick(coda_set), rng.pick(cons)]
            if pr not in bans:
                bans.append(pr)
    if rng.chance(1, 2):
        bans.append(["V", "V"])  # no hiatus: two vowels never meet
    spell = {}
    for ph in cons + vowels:
        opts = CL_SPELL.get(ph, [ph])
        g = rng.pick(opts)
        if g in spell.values():
            g = next((o for o in opts if o not in spell.values()), ph + "'")
        spell[ph] = g
    pattern = ("C" if onset_req else "(C)") + ("(L)" if cluster else "") + "V" + {"": "", "N": "(N)", "C": "(C)"}[coda]
    lo = rng.range(1, 2)
    return {"seed": str(seed), "consonants": cons, "vowels": vowels, "liquids": lr,
            "onset_required": onset_req, "cluster": cluster, "coda_set": coda_set, "bans": bans,
            "spell": spell, "pattern": pattern, "syllables": [lo, lo + rng.range(1, 2)]}


def conlang_valid(lang, ph):
    """Does phoneme list `ph` obey lang's inventory, bans and syllable structure? (independent parse, not the generator)"""
    cons, vow = set(lang["consonants"]), set(lang["vowels"])
    if not ph or any(p not in cons and p not in vow for p in ph):
        return False
    for a, b in zip(ph, ph[1:]):
        if a == b and a in cons:
            return False
        for x, y in lang["bans"]:
            if (x == a or (x == "V" and a in vow)) and (y == b or (y == "V" and b in vow)):
                return False
    liq, codas, n = set(lang["liquids"]), set(lang["coda_set"]), len(ph)
    obstr = cons - set(CL_NASAL) - set(CL_LIQ)
    reach = {(0, 0)}
    frontier = [(0, 0)]
    while frontier:
        i, s = frontier.pop()
        onsets = [] if lang["onset_required"] else [0]
        if i < n and ph[i] in cons:
            onsets.append(1)
            if lang["cluster"] and i + 1 < n and ph[i] in obstr and ph[i + 1] in liq:
                onsets.append(2)
        for o in onsets:
            j = i + o
            if j < n and ph[j] in vow:
                for k in ([j + 1, j + 2] if j + 1 < n and ph[j + 1] in codas else [j + 1]):
                    if (k, s + 1) not in reach:
                        reach.add((k, s + 1))
                        frontier.append((k, s + 1))
    lo, hi = lang["syllables"]
    return any((n, s) in reach for s in range(lo, hi + 1))


def conlang_spell(lang, ph):
    return "".join(lang["spell"].get(p, "?") for p in ph)


def _cl_syl(rng, lang):
    cons = lang["consonants"]
    obstr = [c for c in cons if c not in CL_NASAL and c not in CL_LIQ]
    out = []
    if lang["onset_required"] or rng.chance(3, 4):
        c = rng.pick(cons)
        out.append(c)
        if lang["cluster"] and c in obstr and rng.chance(1, 4):
            out.append(rng.pick(lang["liquids"]))
    out.append(rng.pick(lang["vowels"]))
    if lang["coda_set"] and rng.chance(1, 3):
        out.append(rng.pick(lang["coda_set"]))
    return out


def conlang_word(rng, lang, syl=None):
    lo, hi = lang["syllables"]
    for _ in range(500):
        ph = []
        for _ in range(syl or rng.range(lo, hi)):
            ph += _cl_syl(rng, lang)
        if conlang_valid(dict(lang, syllables=[1, 9]) if syl else lang, ph):
            return ph
    raise ValueError("conlang: no valid word in 500 tries")


def _cl_name_lang(lang, kind):
    lo, hi = lang["syllables"]
    return dict(lang, syllables=[lo, hi * 2] if kind == "places" else [lo, hi + 1])


def conlang(seed, words=40, places=8, people=8):
    """Language + lexicon + place names (compounds of two lexicon roots) + person names, all obeying the phonotactics."""
    lang = conlang_lang(seed)
    rng = Rng(seed, "conlang-lex")
    glosses = CL_GLOSS[:words] + ["w%d" % i for i in range(len(CL_GLOSS), words)]
    lex, used = {}, set()
    for g in glosses:
        while True:
            ph = conlang_word(rng, lang)
            if tuple(ph) not in used:
                used.add(tuple(ph))
                lex[g] = ph
                break

    def entry(ph, gl, cap=False):
        t = conlang_spell(lang, ph)
        return {"ph": ph, "text": cl_cap(t) if cap else t, "gloss": gl}

    mods = [m for m in CL_PLACE_MOD if m in lex] or list(lex)
    heads = [h for h in CL_PLACE_HEAD if h in lex] or list(lex)
    pl_lang, pp_lang = _cl_name_lang(lang, "places"), _cl_name_lang(lang, "people")
    pl, seen = [], set(used)
    for _ in range(places * 40):
        if len(pl) == places:
            break
        mod, head = rng.pick(mods), rng.pick(heads)
        ph = lex[mod] + lex[head]
        if mod != head and conlang_valid(pl_lang, ph) and tuple(ph) not in seen:
            seen.add(tuple(ph))
            pl.append(entry(ph, mod + "-" + head, True))
    pp = []
    suffix = conlang_word(rng, lang, 1)
    for _ in range(people * 40):
        if len(pp) == people:
            break
        root = conlang_word(rng, lang)
        ph = root + suffix if rng.chance(1, 2) else root
        if conlang_valid(pp_lang, ph) and tuple(ph) not in seen:
            seen.add(tuple(ph))
            pp.append(entry(ph, "person", True))
    return {"lang": lang, "lexicon": [entry(lex[g], g) for g in glosses], "places": pl, "people": pp}


def conlang_stats(cl):
    """Independent checks: every word parses under its language, spells as stored, spelling is one grapheme per phoneme."""
    lang, breaks = cl["lang"], []
    if len(set(lang["spell"].values())) != len(lang["spell"]):
        breaks.append("spelling not one grapheme per phoneme")
    for kind, lg in (("lexicon", lang), ("places", _cl_name_lang(lang, "places")), ("people", _cl_name_lang(lang, "people"))):
        for w in cl[kind]:
            if not conlang_valid(lg, w["ph"]):
                breaks.append("%s %s breaks phonotactics" % (kind, w["text"]))
            if conlang_spell(lang, w["ph"]).lower() != w["text"].lower():
                breaks.append("%s %s spelled wrong" % (kind, w["text"]))
    if len({tuple(w["ph"]) for w in cl["lexicon"]}) != len(cl["lexicon"]):
        breaks.append("lexicon has homophones")
    return {"pattern": lang["pattern"], "inventory": len(lang["consonants"]) + len(lang["vowels"]),
            "words": len(cl["lexicon"]), "places": len(cl["places"]), "people": len(cl["people"]), "rule_breaks": breaks}


def conlang_cross(a, b):
    """Share of b's lexicon that would also be legal words of a (lower = more distinct), and inventory Jaccard."""
    ia = set(a["lang"]["consonants"] + a["lang"]["vowels"])
    ib = set(b["lang"]["consonants"] + b["lang"]["vowels"])
    ok = sum(conlang_valid(a["lang"], w["ph"]) for w in b["lexicon"])
    return {"cross_pass": round(ok / max(1, len(b["lexicon"])), 3), "jaccard": round(len(ia & ib) / len(ia | ib), 3)}


def conlang_range(n, words=40):
    langs = [conlang(s, words) for s in range(1, n + 1)]
    breaks = sum(len(conlang_stats(c)["rule_breaks"]) for c in langs)
    cross, jac = [], []
    for i, a in enumerate(langs):
        for j, b in enumerate(langs):
            if i != j:
                r = conlang_cross(a, b)
                cross.append(r["cross_pass"])
                jac.append(r["jaccard"])
    sig = {(tuple(c["lang"]["consonants"]), tuple(c["lang"]["vowels"]), c["lang"]["pattern"]) for c in langs}
    q = lambda v, f: sorted(v)[int(f * (len(v) - 1))] if v else 0
    return {"languages": n, "rule_breaks": breaks, "distinct": len(sig),
            "patterns": sorted({c["lang"]["pattern"] for c in langs}),
            "cross_pass_p50": q(cross, 0.5), "cross_pass_p90": q(cross, 0.9), "cross_pass_max": max(cross or [0]),
            "jaccard_p50": q(jac, 0.5)}


def conlang_text(cl):
    lang = cl["lang"]
    show = lambda ps: " ".join(p if lang["spell"][p] == p else "%s<%s>" % (p, lang["spell"][p]) for p in ps)
    out = ["language %s  syllable %s  words of %d-%d syllables" % (lang["seed"], lang["pattern"], lang["syllables"][0], lang["syllables"][1]),
           "consonants: " + show(lang["consonants"]), "vowels: " + show(lang["vowels"])]
    if lang["bans"]:
        out.append("banned: " + ", ".join(a + b for a, b in lang["bans"]))
    out.append("lexicon: " + ", ".join("%s '%s'" % (w["text"], w["gloss"]) for w in cl["lexicon"]))
    out.append("places: " + ", ".join("%s '%s'" % (w["text"], w["gloss"]) for w in cl["places"]))
    out.append("people: " + ", ".join(w["text"] for w in cl["people"]))
    return out


# ---- history
HIST_SYL = ["ar", "bel", "cor", "dun", "el", "fal", "gor", "har", "is", "kel", "lor", "mar", "nor", "or", "quel",
            "ran", "sar", "tor", "ul", "val", "wen", "yr", "zan", "ath", "eth", "ond"]


def history_map(rng, regions):
    """Region graph: points in the unit square, each joined to its 2 nearest, components then bridged by the closest pair."""
    pts = [(rng.unit(), rng.unit()) for _ in range(regions)]
    d2 = lambda a, b: (pts[a][0] - pts[b][0]) ** 2 + (pts[a][1] - pts[b][1]) ** 2
    adj = {i: set() for i in range(regions)}
    for i in range(regions):
        for j in sorted((j for j in range(regions) if j != i), key=lambda j: (d2(i, j), j))[:2]:
            adj[i].add(j)
            adj[j].add(i)
    while True:
        comp, stack = {0}, [0]
        while stack:
            for n in adj[stack.pop()]:
                if n not in comp:
                    comp.add(n)
                    stack.append(n)
        if len(comp) == regions:
            break
        a, b = min(((a, b) for a in comp for b in range(regions) if b not in comp), key=lambda p: (d2(*p), p))
        adj[a].add(b)
        adj[b].add(a)
    return pts, {i: sorted(adj[i]) for i in adj}


def history_name(rng):
    return "".join(rng.pick(HIST_SYL) for _ in range(rng.range(2, 3))).capitalize()


def history(seed, regions=16, factions=4, years=200):
    """Factions on a region graph over `years`: settle, war, battle, peace, alliance, betrayal, split, fall.
    Returns {points, adj, factions, chronicle, owner}; every event names only live factions."""
    rng = Rng(seed, "history")
    pts, adj = history_map(rng, regions)
    owner = {r: None for r in range(regions)}
    fac, chron = {}, []
    wars, allies = set(), set()
    pair = lambda a, b: (min(a, b), max(a, b))

    def ev(year, kind, actors, region=None):
        e = {"year": year, "kind": kind, "actors": list(actors)}
        if region is not None:
            e["region"] = region
        chron.append(e)

    def found(year, region, kind="found", parent=None):
        fid = len(fac)
        names = {f["name"] for f in fac.values()}
        name = history_name(rng)
        while name in names:
            name = history_name(rng)
        fac[fid] = {"id": fid, "name": name, "founded": year, "fell": None, "parent": parent, "power": 3 + rng.below(4)}
        owner[region] = fid
        ev(year, kind, [fid] if parent is None else [fid, parent], region)
        return fid

    def held(f):
        return [r for r in range(regions) if owner[r] == f]

    def border(a, b):
        return [r for r in held(b) if any(owner[n] == a for n in adj[r])]

    def fall(year, f, by):
        fac[f]["fell"] = year
        for p in [p for p in wars | allies if f in p]:
            wars.discard(p)
            allies.discard(p)
        ev(year, "fall", [f, by])

    for r in rng.shuffle(range(regions))[:max(1, min(factions, regions))]:
        found(0, r)
    for y in range(1, years + 1):
        for f in [f for f in sorted(fac) if fac[f]["fell"] is None]:
            fac[f]["power"] = max(1, fac[f]["power"] + rng.range(-1, 1))
            free = sorted({n for r in held(f) for n in adj[r] if owner[n] is None})
            if free and rng.chance(1, 6):
                r = rng.pick(free)
                owner[r] = f
                ev(y, "settle", [f], r)
        live = [f for f in sorted(fac) if fac[f]["fell"] is None]
        for i, a in enumerate(live):
            for b in live[i + 1:]:
                p = pair(a, b)
                if not border(a, b) or p in wars:
                    continue
                if p in allies:
                    if rng.chance(1, 40):
                        allies.discard(p)
                        ev(y, "betrayal", [a, b] if rng.chance(1, 2) else [b, a])
                elif rng.chance(1, 25):
                    wars.add(p)
                    ev(y, "war", [a, b] if rng.chance(1, 2) else [b, a])
                elif rng.chance(1, 30):
                    allies.add(p)
                    ev(y, "alliance", [a, b])
        for p in sorted(wars):
            if p not in wars:
                continue
            a, b = p
            if rng.chance(1, 8):
                wars.discard(p)
                ev(y, "peace", [a, b])
                continue
            pa = fac[a]["power"] + len(held(a)) + sum(1 for q in allies if a in q)
            pb = fac[b]["power"] + len(held(b)) + sum(1 for q in allies if b in q)
            win, lose = (a, b) if rng.below(pa + pb) < pa else (b, a)
            front = border(win, lose)
            if not front or not rng.chance(1, 2):
                continue
            r = rng.pick(front)
            owner[r] = win
            ev(y, "conquest", [win, lose], r)
            if not held(lose):
                fall(y, lose, win)
        for f in [f for f in sorted(fac) if fac[f]["fell"] is None]:
            hl = held(f)
            if len(hl) >= 4 and rng.chance(1, 30):
                core = rng.pick(hl)
                rebel = [core] + [n for n in adj[core] if owner[n] == f][:1]
                nf = found(y, core, "split", parent=f)
                for r in rebel[1:]:
                    owner[r] = nf
                    ev(y, "secede", [nf, f], r)
                wars.add(pair(nf, f))
    return {"seed": str(seed), "years": years, "points": [[round(x, 4), round(z, 4)] for x, z in pts], "adj": adj,
            "factions": [fac[f] for f in sorted(fac)], "chronicle": chron, "owner": [owner[r] for r in range(regions)]}


HIST_TEXT = {"found": "{0} rose in region {r}", "settle": "{0} settled region {r}", "war": "{0} declared war on {1}",
             "peace": "{0} and {1} made peace", "alliance": "{0} and {1} swore an alliance", "betrayal": "{0} broke faith with {1}",
             "conquest": "{0} took region {r} from {1}", "fall": "{0} fell to {1}", "split": "{0} broke away from {1} in region {r}",
             "secede": "region {r} left {1} for {0}"}


def history_text(hist):
    names = {f["id"]: f["name"] for f in hist["factions"]}
    return ["Year %d: %s." % (e["year"], HIST_TEXT[e["kind"]].format(*[names[a] for a in e["actors"]], r=e.get("region")))
            for e in hist["chronicle"]]


def history_stats(hist):
    """Independent replay of the chronicle: years never go back, every actor exists and is alive at its event,
    no faction acts after it falls, claims follow the graph, wars and alliances are consistent,
    and the replayed map and survivors equal the final state."""
    n = len(hist["adj"])
    adj = {int(k): v for k, v in hist["adj"].items()}
    owner, alive, ever, breaks = [None] * n, set(), set(), []
    wars, allies = set(), set()
    last = 0
    for i, e in enumerate(hist["chronicle"]):
        k, act, r = e["kind"], e["actors"], e.get("region")
        tag = "event %d (%s, year %d)" % (i, k, e["year"])
        if e["year"] < last:
            breaks.append(tag + ": year goes back")
        last = e["year"]
        if r is not None and not (isinstance(r, int) and 0 <= r < n):
            breaks.append(tag + ": unknown region %s" % r)
            continue
        if k in ("found", "split"):
            if act[0] in ever:
                breaks.append(tag + ": faction %d founded twice" % act[0])
            if k == "split" and (act[1] not in alive or owner[r] != act[1]):
                breaks.append(tag + ": parent not alive or not holding the region")
            if k == "found" and owner[r] is not None:
                breaks.append(tag + ": founded on a held region")
            ever.add(act[0])
            alive.add(act[0])
            if k == "split":
                wars.add((min(act), max(act)))
            owner[r] = act[0]
            continue
        dead = [a for a in act if a not in alive]
        if dead:
            breaks.append(tag + ": names dead or unknown faction %s" % dead)
        p = (min(act), max(act)) if len(act) == 2 else None
        if k == "settle":
            if owner[r] is not None or not any(owner[m] == act[0] for m in adj[r]):
                breaks.append(tag + ": settled a held or non-adjacent region")
            owner[r] = act[0]
        elif k == "conquest":
            if owner[r] != act[1] or p not in wars or not any(owner[m] == act[0] for m in adj[r]):
                breaks.append(tag + ": conquest without war, border or ownership")
            owner[r] = act[0]
        elif k == "secede":
            if owner[r] != act[1] or not any(owner[m] == act[0] for m in adj[r]):
                breaks.append(tag + ": secession not from the parent or not adjacent")
            owner[r] = act[0]
        elif k == "war":
            if p in wars or p in allies:
                breaks.append(tag + ": war between allies or already at war")
            wars.add(p)
        elif k == "peace":
            if p not in wars:
                breaks.append(tag + ": peace without war")
            wars.discard(p)
        elif k == "alliance":
            if p in wars or p in allies:
                breaks.append(tag + ": alliance at war or twice")
            allies.add(p)
        elif k == "betrayal":
            if p not in allies:
                breaks.append(tag + ": betrayal without alliance")
            allies.discard(p)
        elif k == "fall":
            if act[0] in owner:
                breaks.append(tag + ": fell while holding land")
            alive.discard(act[0])
            wars = {q for q in wars if act[0] not in q}
            allies = {q for q in allies if act[0] not in q}
        else:
            breaks.append(tag + ": unknown kind")
    if owner != hist["owner"]:
        breaks.append("replayed map differs from the final owners")
    want = {f["id"] for f in hist["factions"] if f["fell"] is None}
    if alive != want:
        breaks.append("replayed survivors %s differ from %s" % (sorted(alive), sorted(want)))
    kinds = {}
    for e in hist["chronicle"]:
        kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
    return {"events": len(hist["chronicle"]), "factions": len(ever), "survivors": len(alive), "kinds": kinds, "rule_breaks": breaks}


def history_range(n, regions=16, factions=4, years=200):
    breaks, surv, events, made, shapes, kinds = 0, [], [], [], set(), {}
    for s in range(1, n + 1):
        hst = history(s, regions, factions, years)
        st = history_stats(hst)
        breaks += len(st["rule_breaks"])
        surv.append(st["survivors"])
        events.append(st["events"])
        made.append(st["factions"])
        shapes.add(json.dumps(hst["chronicle"]))
        for k, v in st["kinds"].items():
            kinds[k] = kinds.get(k, 0) + v
    q = lambda xs, f: sorted(xs)[min(len(xs) - 1, int(f * len(xs)))]
    return {"seeds": n, "rule_breaks": breaks, "distinct": len(shapes),
            "survivors": {"min": min(surv), "p50": q(surv, 0.5), "max": max(surv)},
            "factions_ever": {"min": min(made), "p50": q(made, 0.5), "max": max(made)},
            "events": {"min": min(events), "p50": q(events, 0.5), "max": max(events)}, "kinds": dict(sorted(kinds.items()))}



# ---- saga: history + conlang + quest hooks
# One seed drives three generators: `history` makes the chronicle, `conlang` names
# every region, faction and ruler in one language, and the open threads at the
# end of the chronicle (unended wars, betrayals, fallen realms, lost regions)
# become quest hooks whose targets come only from the history's own names.
SAGA_HOOK = {"war": "conquest", "betrayal": "serenity", "fall": "knowledge", "conquest": "protection"}


def cl_cap(t):
    """Capitalise the first letter, past a leading glottal mark: 'adu -> 'Adu, not 'adu."""
    for i, c in enumerate(t):
        if c.isalpha():
            return t[:i] + c.upper() + t[i + 1:]
    return t


def _saga_names(rng, lang, count, taken, base, kind):
    nl = _cl_name_lang(lang, kind)
    out = [n for n in base if tuple(n["ph"]) not in taken][:count]
    for n in out:
        taken.add(tuple(n["ph"]))
    while len(out) < count:
        ph = conlang_word(rng, lang)
        if conlang_valid(nl, ph) and tuple(ph) not in taken:
            taken.add(tuple(ph))
            t = conlang_spell(lang, ph)
            out.append({"ph": ph, "text": cl_cap(t), "gloss": kind})
    return out


def saga(seed, regions=16, factions=4, years=200, hooks=3, depth=2):
    """History with conlang names and quest hooks drawn from its open threads."""
    hst = history(seed, regions, factions, years)
    nf = len(hst["factions"])
    cl = conlang(seed, words=40, places=regions, people=nf)
    lang = cl["lang"]
    rng = Rng(seed, "saga")
    taken = {tuple(e["ph"]) for e in cl["lexicon"]}
    region_n = _saga_names(rng, lang, regions, taken, cl["places"], "places")
    ruler_n = _saga_names(rng, lang, nf, taken, cl["people"], "people")
    fac_n = _saga_names(rng, lang, nf, taken, [], "people")
    for f in hst["factions"]:
        f["name"] = fac_n[f["id"]]["text"]
        f["ruler"] = ruler_n[f["id"]]["text"]
    names = {"regions": region_n, "factions": fac_n, "rulers": ruler_n}
    rn = [n["text"] for n in region_n]
    fn = {f["id"]: f for f in hst["factions"]}
    chron = hst["chronicle"]
    # open threads, newest first: a war with no later peace or fall of either side, etc.
    closed, threads, seen = set(), [], set()
    for i in range(len(chron) - 1, -1, -1):
        e = chron[i]
        k, act = e["kind"], e["actors"]
        if k in ("peace", "fall"):
            closed.add(tuple(sorted(act[:2])) if k == "peace" else act[0])
        if k not in SAGA_HOOK or k in seen:
            continue
        if k in ("war", "betrayal", "conquest") and (tuple(sorted(act)) in closed or act[0] in closed or act[1] in closed):
            continue
        seen.add(k)
        threads.append(i)
    out = []
    for h, i in enumerate(threads[:hooks]):
        e = chron[i]
        a, b = fn[e["actors"][0]], fn[e["actors"][1]]
        if e["kind"] == "fall":
            giver, foe = b, a  # the victor hunts the fallen realm's remnants and lore
        elif e["kind"] in ("war", "betrayal"):
            giver, foe = (b, a) if e["kind"] == "betrayal" else (a, b)
        else:
            giver, foe = b, a  # the loser of a conquest wants protection from the winner
        regs = [e["region"]] if "region" in e else []
        regs += [r for r in range(regions) if hst["owner"][r] in (a["id"], b["id"])][:4]
        if not regs:
            regs = [r for r in range(regions) if hst["owner"][r] is not None][:3] or [0]
        regs = sorted(set(regs))
        pools = {"place": [rn[r] for r in regs],
                 "npc": [giver["ruler"], "the envoy of %s" % giver["name"], "a scribe of %s" % giver["name"]],
                 "item": ["the crown of %s" % foe["name"], "the chronicle of year %d" % e["year"],
                          "the seal of %s" % giver["name"]],
                 "foe": ["the host of %s" % foe["name"], "%s, ruler of %s" % (foe["ruler"], foe["name"])]}
        q = quest("%s/hook%d" % (seed, h), depth, SAGA_HOOK[e["kind"]], pools)
        out.append({"event": i, "kind": e["kind"], "year": e["year"], "giver": giver["id"], "foe": foe["id"],
                    "pools": pools, "quest": q})
    return {"seed": str(seed), "lang": lang, "names": names, "history": hst, "hooks": out}


def saga_text(sg):
    hst = sg["history"]
    rn = [n["text"] for n in sg["names"]["regions"]]
    nm = {f["id"]: f["name"] for f in hst["factions"]}
    lines = ["Language: pattern %s, vowels %s" % (sg["lang"]["pattern"], " ".join(sg["lang"]["spell"][c] for c in sg["lang"]["vowels"]))]
    lines += ["%s, ruled by %s" % (f["name"], f["ruler"]) for f in hst["factions"]]
    for e in hst["chronicle"]:
        t = HIST_TEXT[e["kind"]].replace("region {r}", "{r}")
        lines.append("Year %d: %s." % (e["year"], t.format(*[nm[x] for x in e["actors"]], r=rn[e["region"]] if "region" in e else "")))
    for h in sg["hooks"]:
        g = hst["factions"][h["giver"]]
        lines.append("")
        lines.append("Hook (%s, year %d): %s of %s asks for help." % (h["kind"], h["year"], g["ruler"], g["name"]))
        lines.append(quest_text(h["quest"]))
    return lines


def saga_stats(sg):
    """Checks: history replays clean; every name parses in the language and spells back to its text; names are
    unique; each hook points at a real event of its kind naming its giver and foe; every quest target comes from
    that hook's history pools; every quest is completable with atomic leaves."""
    hst, lang = sg["history"], sg["lang"]
    breaks = ["history: " + b for b in history_stats(hst)["rule_breaks"]]
    allnames = [n for k in ("regions", "factions", "rulers") for n in sg["names"][k]]
    for k in ("regions", "factions", "rulers"):
        nl = _cl_name_lang(lang, "places" if k == "regions" else "people")
        for n in sg["names"][k]:
            if not conlang_valid(nl, n["ph"]):
                breaks.append("name %s breaks the phonotactics" % n["text"])
            if conlang_spell(lang, n["ph"]).lower() != n["text"].lower():
                breaks.append("name %s does not spell back" % n["text"])
    if len({n["text"].lower() for n in allnames}) != len(allnames):
        breaks.append("duplicate names")
    for f in hst["factions"]:
        if f["name"] != sg["names"]["factions"][f["id"]]["text"] or f["ruler"] != sg["names"]["rulers"][f["id"]]["text"]:
            breaks.append("faction %d name mismatch" % f["id"])
    for h in sg["hooks"]:
        e = hst["chronicle"][h["event"]] if 0 <= h["event"] < len(hst["chronicle"]) else None
        if e is None or e["kind"] != h["kind"] or {h["giver"], h["foe"]} != set(e["actors"][:2]):
            breaks.append("hook %d does not match its event" % h["event"])
            continue
        pool = {t for v in h["pools"].values() for t in v}
        for lf in quest_leaves(h["quest"]):
            if lf["target"] not in pool:
                breaks.append("hook %d target %r not from history" % (h["event"], lf["target"]))
        qs = quest_stats(h["quest"])
        if qs["non_atomic"] or not qs["completable"]:
            breaks.append("hook %d quest not completable" % h["event"])
        if h["quest"]["motivation"] != SAGA_HOOK[h["kind"]]:
            breaks.append("hook %d motivation" % h["event"])
    return {"rule_breaks": breaks, "names": len(allnames), "hooks": len(sg["hooks"]),
            "hook_kinds": sorted(h["kind"] for h in sg["hooks"])}


def saga_dialogues(sg):
    """One conversation per quest giver: the ruler greets, the hub offers one topic per hook this giver
    holds, each topic tells the chronicle event, then offers the hook's quest. Accepting ends the talk
    with ending 'quest:<n>'; refusing marks the topic done. Graphs use the `dialogue` format."""
    hst = sg["history"]
    rn = [n["text"] for n in sg["names"]["regions"]]
    nm = {f["id"]: f["name"] for f in hst["factions"]}
    out = []
    for gid in sorted({h["giver"] for h in sg["hooks"]}):
        g = hst["factions"][gid]
        ruler = g["ruler"]
        nodes = {}

        def node(nid, text, choices):
            nodes[nid] = {"speaker": ruler, "text": text, "choices": choices}
        node("greet", "%s of %s receives you." % (ruler, g["name"]),
             [{"text": "I come to serve.", "goto": "hub"}, {"text": "[Leave]", "end": "left"}])
        hub, hooks = [], []
        for n, h in enumerate(sg["hooks"]):
            if h["giver"] != gid:
                continue
            hooks.append(n)
            e = hst["chronicle"][h["event"]]
            t = HIST_TEXT[e["kind"]].replace("region {r}", "{r}")
            told = t.format(*[nm[x] for x in e["actors"]], r=rn[e["region"]] if "region" in e else "")
            tag = "h%d" % n
            hub.append({"text": "Tell me of the year %d." % e["year"], "goto": tag + "_1", "if": ["!done_" + tag]})
            node(tag + "_1", "In the year %d, %s." % (e["year"], told), [
                {"text": "What would you have me do?", "goto": tag + "_2", "set": ["heard_" + tag]},
                {"text": "[Back]", "goto": "hub", "set": ["done_" + tag]}])
            lf = quest_leaves(h["quest"])[0]
            node(tag + "_2", "%s. Begin with this: %s %s." % (h["quest"]["strategy"].capitalize(), lf["action"], lf["target"]), [
                {"text": "I'll do it.", "end": "quest:%d" % n, "set": ["accepted_" + tag]},
                {"text": "Not now.", "goto": "hub", "set": ["done_" + tag]}])
        hub.append({"text": "Farewell.", "end": "farewell"})
        node("hub", "What else would you know?", hub)
        flags = sorted({f for nd in nodes.values() for c in nd["choices"] for f in c.get("set", [])})
        out.append({"role": "ruler", "npc": ruler, "giver": gid, "hooks": hooks, "topics": ["h%d" % n for n in hooks],
                    "start": "greet", "flags": flags, "nodes": nodes})
    return out


def saga_dialogue_stats(sg, dls):
    """Each giver's graph passes dialogue_stats; every hook is offered once, by its own giver's ruler,
    its 'quest:<n>' ending is reachable, and the event text names the hook's year."""
    breaks, offered = [], {}
    for d in dls:
        st = dialogue_stats(d)
        breaks += ["dialogue %s: %s" % (d["npc"], b) for b in st["rule_breaks"]]
        if d["npc"] != sg["history"]["factions"][d["giver"]]["ruler"]:
            breaks.append("dialogue speaker %s is not ruler of giver %d" % (d["npc"], d["giver"]))
        for n in d["hooks"]:
            offered[n] = offered.get(n, 0) + 1
            if sg["hooks"][n]["giver"] != d["giver"]:
                breaks.append("hook %d offered by the wrong giver" % n)
            if "quest:%d" % n not in st.get("endings", []):
                breaks.append("hook %d quest ending unreachable" % n)
            if str(sg["hooks"][n]["year"]) not in d["nodes"]["h%d_1" % n]["text"]:
                breaks.append("hook %d event text lacks its year" % n)
    for n in range(len(sg["hooks"])):
        if offered.get(n) != 1:
            breaks.append("hook %d offered %d times" % (n, offered.get(n, 0)))
    return breaks


def saga_range(n, regions=16, factions=4, years=200, hooks=3):
    breaks, hk, kinds, shapes = 0, [], {}, set()
    for s in range(1, n + 1):
        sg = saga(s, regions, factions, years, hooks)
        st = saga_stats(sg)
        breaks += len(st["rule_breaks"]) + len(saga_dialogue_stats(sg, saga_dialogues(sg)))
        hk.append(st["hooks"])
        for k in st["hook_kinds"]:
            kinds[k] = kinds.get(k, 0) + 1
        shapes.add(json.dumps([sg["names"]["factions"][0]["text"], [h["quest"] for h in sg["hooks"]]]))
    q = lambda xs, f: sorted(xs)[min(len(xs) - 1, int(f * len(xs)))]
    return {"seeds": n, "rule_breaks": breaks, "distinct": len(shapes),
            "hooks": {"min": min(hk), "p50": q(hk, 0.5), "max": max(hk)}, "hook_kinds": dict(sorted(kinds.items()))}


ECO_DIRS = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1))


ECO_DEFAULTS = dict(w=40, h=40, prey=100, predators=25, steps=800, regrow=20, prey_gain=4, pred_gain=30,
                    prey_birth=10, pred_birth=5)


def ecosim(seed, w=40, h=40, prey=100, predators=25, steps=800, regrow=20, prey_gain=4, pred_gain=30,
           prey_birth=10, pred_birth=5):
    """Wolf-sheep-grass agent model (Wilensky 1997) on a torus. Grass cells regrow `regrow` steps after being
    eaten; prey and predators move one cell, pay 1 energy, eat (grass, prey), breed with chance birth% by
    halving energy, and die at energy 0. Agents act in a seeded shuffled order each step.
    Returns {params, series: [{t, grass, prey, pred}], events: [per-step counts], final: census}."""
    rng = Rng(seed, "ecosim")
    cells = w * h
    timer = [0 if rng.chance(1, 2) else rng.range(1, regrow) for _ in range(cells)]  # 0 = grown
    agents = {}  # id -> [kind, x, y, energy]
    nid = 0
    for kind, n, gain in (("prey", prey, prey_gain), ("pred", predators, pred_gain)):
        for _ in range(n):
            agents[nid] = [kind, rng.below(w), rng.below(h), rng.range(1, 2 * gain)]
            nid += 1
    count = lambda k: sum(1 for a in agents.values() if a[0] == k)
    series = [{"t": 0, "grass": timer.count(0), "prey": count("prey"), "pred": count("pred")}]
    events = []
    for t in range(1, steps + 1):
        ev = {"prey_born": 0, "pred_born": 0, "prey_starved": 0, "pred_starved": 0, "prey_eaten": 0, "grass_eaten": 0, "grass_grown": 0}
        at = {}
        for i, a in agents.items():
            if a[0] == "prey":
                at.setdefault(a[1] + a[2] * w, []).append(i)
        for i in rng.shuffle(sorted(agents)):
            a = agents.get(i)
            if a is None:
                continue  # eaten earlier this step
            k, x, y = a[0], a[1], a[2]
            if k == "prey":
                at[x + y * w].remove(i)
            dx, dy = rng.pick(ECO_DIRS)
            x, y = (x + dx) % w, (y + dy) % h
            a[1], a[2] = x, y
            a[3] -= 1
            c = x + y * w
            if k == "prey":
                if timer[c] == 0:
                    timer[c] = regrow
                    a[3] += prey_gain
                    ev["grass_eaten"] += 1
            else:
                here = at.get(c)
                if here:
                    v = here.pop(rng.below(len(here)))
                    del agents[v]
                    a[3] += pred_gain
                    ev["prey_eaten"] += 1
            if a[3] <= 0:
                del agents[i]
                ev[k + "_starved"] += 1
                continue
            if k == "prey":
                at.setdefault(c, []).append(i)
            if rng.below(100) < (prey_birth if k == "prey" else pred_birth) and a[3] >= 2:
                half = a[3] // 2
                a[3] -= half
                agents[nid] = [k, x, y, half]
                if k == "prey":
                    at[c].append(nid)
                nid += 1
                ev[k + "_born"] += 1
        for c in range(cells):
            if timer[c] > 0:
                timer[c] -= 1
                if timer[c] == 0:
                    ev["grass_grown"] += 1
        events.append(ev)
        series.append({"t": t, "grass": timer.count(0), "prey": count("prey"), "pred": count("pred")})
        if not agents:
            break
    final = {"grass": timer.count(0), "prey": count("prey"), "pred": count("pred"),
             "min_energy": min((a[3] for a in agents.values()), default=None),
             "in_bounds": all(0 <= a[1] < w and 0 <= a[2] < h for a in agents.values())}
    return {"seed": str(seed), "params": {"w": w, "h": h, "prey": prey, "predators": predators, "steps": steps, "regrow": regrow,
            "prey_gain": prey_gain, "pred_gain": pred_gain, "prey_birth": prey_birth, "pred_birth": pred_birth},
            "series": series, "events": events, "final": final}


def eco_period(xs):
    """Dominant period of a series by autocorrelation: the first peak after the first zero crossing, if its
    correlation is at least 0.2 (after 9-step smoothing). Returns (period or None, correlation)."""
    k = 4  # centred moving average over 9 steps so demographic noise does not hide the cycle
    xs = [sum(xs[i - k:i + k + 1]) / (2 * k + 1) for i in range(k, len(xs) - k)]
    n = len(xs)
    if n < 20:
        return None, 0.0
    m = sum(xs) / n
    d = [x - m for x in xs]
    var = sum(v * v for v in d)
    if var == 0:
        return None, 0.0
    ac = [sum(d[i] * d[i + lag] for i in range(n - lag)) / var for lag in range(n // 2)]
    lag = 1
    while lag < len(ac) and ac[lag] > 0:
        lag += 1
    best = None
    for L in range(lag + 1, len(ac) - 1):
        if ac[L] >= ac[L - 1] and ac[L] >= ac[L + 1] and (best is None or ac[L] > ac[best]):
            best = L
    if best is None or ac[best] < 0.2:
        return None, round(ac[best], 3) if best else 0.0
    return best, round(ac[best], 3)


def ecosim_stats(sim, burn=100):
    """Independent ledger checks: every count is a non-negative integer, grass stays within the grid,
    each step's populations equal the previous plus births minus deaths, grass equals previous minus
    eaten plus regrown, the last row equals the final census, no live agent has energy <= 0 or sits off
    the grid. Then coexistence and the prey/predator oscillation period after `burn` steps."""
    p, s, ev = sim["params"], sim["series"], sim["events"]
    cells = p["w"] * p["h"]
    breaks = []
    for r in s:
        for k in ("grass", "prey", "pred"):
            if not isinstance(r[k], int) or r[k] < 0:
                breaks.append("t %d: %s is %r" % (r["t"], k, r[k]))
        if r["grass"] > cells:
            breaks.append("t %d: grass %d exceeds %d cells" % (r["t"], r["grass"], cells))
    if len(ev) != len(s) - 1:
        breaks.append("events and series lengths differ")
    for i, e in enumerate(ev):
        a, b = s[i], s[i + 1]
        if any(v < 0 for v in e.values()):
            breaks.append("t %d: negative event count" % b["t"])
        if b["prey"] != a["prey"] + e["prey_born"] - e["prey_starved"] - e["prey_eaten"]:
            breaks.append("t %d: prey ledger off" % b["t"])
        if b["pred"] != a["pred"] + e["pred_born"] - e["pred_starved"]:
            breaks.append("t %d: predator ledger off" % b["t"])
        if b["grass"] != a["grass"] - e["grass_eaten"] + e["grass_grown"]:
            breaks.append("t %d: grass ledger off" % b["t"])
        if e["prey_eaten"] > a["prey"] + e["prey_born"]:
            breaks.append("t %d: more prey eaten than existed" % b["t"])
    f = sim["final"]
    if (s[-1]["grass"], s[-1]["prey"], s[-1]["pred"]) != (f["grass"], f["prey"], f["pred"]):
        breaks.append("last series row differs from the final census")
    if f["min_energy"] is not None and f["min_energy"] <= 0:
        breaks.append("a live agent has energy %d" % f["min_energy"])
    if not f["in_bounds"]:
        breaks.append("an agent is off the grid")
    tail = s[burn:] if len(s) > burn + 20 else []
    prey_p, prey_r = eco_period([r["prey"] for r in tail])
    pred_p, pred_r = eco_period([r["pred"] for r in tail])
    coexist = f["prey"] > 0 and f["pred"] > 0 and len(s) == p["steps"] + 1
    out = {"steps_run": len(s) - 1, "coexist": coexist,
           "outcome": "coexist" if coexist else ("all dead" if f["prey"] == 0 and f["pred"] == 0 else ("predators extinct" if f["pred"] == 0 else "prey extinct")),
           "prey_period": prey_p, "prey_ac": prey_r, "pred_period": pred_p, "pred_ac": pred_r,
           "oscillating": prey_p is not None and pred_p is not None,
           "peak_prey": max(r["prey"] for r in s), "peak_pred": max(r["pred"] for r in s), "rule_breaks": breaks}
    if out["oscillating"]:
        pr = [r["prey"] for r in tail]
        pd = [r["pred"] for r in tail]
        mpr, mpd = sum(pr) / len(pr), sum(pd) / len(pd)
        best, lagbest = None, 0
        for L in range(0, prey_p):
            c = sum((pr[i] - mpr) * (pd[i + L] - mpd) for i in range(len(pr) - L))
            if best is None or c > best:
                best, lagbest = c, L
        out["pred_lag"] = lagbest  # steps the predator peak trails the prey peak
    return out


def ecosim_range(n, **kw):
    breaks, outcomes, periods, lags, shapes = 0, {}, [], [], set()
    for s in range(1, n + 1):
        sim = ecosim(s, **kw)
        st = ecosim_stats(sim)
        breaks += len(st["rule_breaks"])
        outcomes[st["outcome"]] = outcomes.get(st["outcome"], 0) + 1
        if st["oscillating"]:
            periods.append(st["prey_period"])
            lags.append(st["pred_lag"])
        shapes.add(json.dumps(sim["series"]))
    q = lambda xs, f: sorted(xs)[min(len(xs) - 1, int(f * len(xs)))] if xs else None
    return {"seeds": n, "rule_breaks": breaks, "distinct": len(shapes), "outcomes": dict(sorted(outcomes.items())),
            "coexist_rate": round(outcomes.get("coexist", 0) / n, 3), "oscillating": len(periods),
            "period": {"min": min(periods, default=None), "p50": q(periods, 0.5), "max": max(periods, default=None)},
            "pred_lag_p50": q(lags, 0.5)}


def ecosim_text(sim, every=10):
    lines = ["t\tgrass\tprey\tpred"]
    for r in sim["series"]:
        if r["t"] % every == 0 or r is sim["series"][-1]:
            lines.append("%d\t%d\t%d\t%d" % (r["t"], r["grass"], r["prey"], r["pred"]))
    return lines


# ---- forest

FOREST_SPECIES = {
    # grow: height per year in full light; hmax; tol: least light % to grow; endure: shaded years survived;
    # life: max age; mature: height that seeds; seeds: tries per year; disperse: seed radius
    "birch": dict(ch="b", grow=6, hmax=60, tol=55, endure=2, life=70, mature=18, seeds=4, disperse=6),
    "oak": dict(ch="o", grow=3, hmax=100, tol=30, endure=6, life=260, mature=40, seeds=2, disperse=2),
    "beech": dict(ch="e", grow=2, hmax=90, tol=8, endure=20, life=320, mature=35, seeds=2, disperse=2),
}
FOREST_DEFAULTS = dict(w=40, h=40, years=400, start=40, rain=3, shade1=16, shade2=7, storm=8, storm_r=4)


def forest_light(trees, x, y, w, h, shade1, shade2):
    """Light % at (x, y): 100 minus shade from each strictly taller tree within Chebyshev distance 2 (torus)."""
    me = trees[(x, y)][1]
    light = 100
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            if dx or dy:
                o = trees.get(((x + dx) % w, (y + dy) % h))
                if o and o[1] > me:
                    light -= shade1 if max(abs(dx), abs(dy)) == 1 else shade2
    return max(0, light)


def forest(seed, w=40, h=40, years=400, start=40, rain=3, shade1=16, shade2=7, storm=8, storm_r=4, species=None):
    """Individual-based forest gap model with light competition. Each cell holds at most one tree
    [species, height, age, stress]. Every year, from start-of-year heights: light = 100 - shade from taller
    neighbours; a tree grows grow*light/100 (at least 1) if light >= its tolerance, else gains stress and dies past
    `endure`; old trees die past `life`; mature trees throw seeds within `disperse`; `rain` outside seeds land at
    random; a storm (chance storm/1000) flattens a disc of radius storm_r. Shade-intolerant fast pioneers take
    open ground, shade-tolerant slow trees replace them under the canopy: succession, self-thinning and gaps."""
    sp = species or FOREST_SPECIES
    names = sorted(sp)
    rng = Rng(seed, "forest")
    trees = {}
    for _ in range(start):
        c = (rng.below(w), rng.below(h))
        trees.setdefault(c, [rng.pick(names), 1, 0, 0])
    census = lambda: {n: sum(1 for t in trees.values() if t[0] == n) for n in names}
    hmean = lambda: (sum(t[1] for t in trees.values()) * 10 // len(trees)) / 10 if trees else 0
    series = [dict(t=0, trees=len(trees), mean_h=hmean(), **census())]
    events, storms = [], []
    for yr in range(1, years + 1):
        ev = {n: {"born": 0, "starved": 0, "old": 0, "storm": 0} for n in names}
        light = {c: forest_light(trees, c[0], c[1], w, h, shade1, shade2) for c in trees}
        for c in sorted(trees):
            t = trees[c]
            s = sp[t[0]]
            t[2] += 1
            if light[c] >= s["tol"]:
                t[1] = min(s["hmax"], t[1] + max(1, s["grow"] * light[c] // 100))
                t[3] = 0
            else:
                t[3] += 1
        for c in sorted(trees):
            t = trees[c]
            s = sp[t[0]]
            why = "old" if t[2] > s["life"] else "starved" if t[3] > s["endure"] else None
            if why:
                ev[t[0]][why] += 1
                del trees[c]
        seeds = []
        for c in rng.shuffle(sorted(trees)):
            t = trees[c]
            s = sp[t[0]]
            if t[1] >= s["mature"]:
                for _ in range(s["seeds"]):
                    r = s["disperse"]
                    seeds.append((((c[0] + rng.range(-r, r)) % w, (c[1] + rng.range(-r, r)) % h), t[0]))
        for _ in range(rain):
            seeds.append(((rng.below(w), rng.below(h)), rng.pick(names)))
        for c, n in seeds:
            if c not in trees:
                trees[c] = [n, 1, 0, 0]
                ev[n]["born"] += 1
        if rng.below(1000) < storm:
            cx, cy = rng.below(w), rng.below(h)
            hit = 0
            for c in sorted(trees):
                dx = min(abs(c[0] - cx), w - abs(c[0] - cx))
                dy = min(abs(c[1] - cy), h - abs(c[1] - cy))
                if dx * dx + dy * dy <= storm_r * storm_r:
                    ev[trees[c][0]]["storm"] += 1
                    del trees[c]
                    hit += 1
            storms.append({"t": yr, "x": cx, "y": cy, "killed": hit})
        events.append(ev)
        series.append(dict(t=yr, trees=len(trees), mean_h=hmean(), **census()))
    final = [{"x": c[0], "y": c[1], "species": t[0], "h": t[1], "age": t[2], "stress": t[3],
              "light": forest_light(trees, c[0], c[1], w, h, shade1, shade2)} for c, t in sorted(trees.items())]
    return {"params": dict(w=w, h=h, years=years, start=start, rain=rain, shade1=shade1, shade2=shade2, storm=storm,
                           storm_r=storm_r), "species": sp, "series": series, "events": events, "storms": storms, "final": final}


def forest_stats(sim):
    """Independent re-check: per-species ledger (count change = born - deaths), one tree per cell, heights and ages
    within species limits, final light recomputed by brute force over every pair; then succession (pioneer share
    early vs late), dominant species, peak density vs final (self-thinning) and canopy cover."""
    p, sp, ser = sim["params"], sim["species"], sim["series"]
    names = sorted(sp)
    breaks = []
    for i, ev in enumerate(sim["events"]):
        for n in names:
            e = ev[n]
            if min(e.values()) < 0 or ser[i + 1][n] - ser[i][n] != e["born"] - e["starved"] - e["old"] - e["storm"]:
                breaks.append("ledger year %d %s" % (i + 1, n))
    fin = sim["final"]
    cells = [(t["x"], t["y"]) for t in fin]
    if len(set(cells)) != len(cells):
        breaks.append("two trees in one cell")
    for t in fin:
        s = sp[t["species"]]
        if not (1 <= t["h"] <= s["hmax"]) or t["age"] > s["life"] or t["stress"] > s["endure"]:
            breaks.append("limits at %d,%d" % (t["x"], t["y"]))
    if any(sum(r[n] for n in names) != r["trees"] for r in ser):
        breaks.append("census sum")
    w, h = p["w"], p["h"]
    for a in fin:  # brute force light, not via forest_light
        lit = 100
        for b in fin:
            dx = min(abs(a["x"] - b["x"]), w - abs(a["x"] - b["x"]))
            dy = min(abs(a["y"] - b["y"]), h - abs(a["y"] - b["y"]))
            d = max(dx, dy)
            if 0 < d <= 2 and b["h"] > a["h"]:
                lit -= p["shade1"] if d == 1 else p["shade2"]
        if max(0, lit) != a.get("light"):
            breaks.append("light at %d,%d" % (a["x"], a["y"]))
    pioneer = max(names, key=lambda n: (sp[n]["tol"], n))
    third = max(1, len(ser) // 3)
    share = lambda rows: round(sum(r[pioneer] for r in rows) / max(1, sum(r["trees"] for r in rows)), 3)
    last = ser[-1]
    dom = max(names, key=lambda n: (last[n], n)) if last["trees"] else None
    peak = max(ser, key=lambda r: (r["trees"], -r["t"]))
    tall = sum(1 for t in fin if t["h"] >= sp[t["species"]]["mature"])
    early, late = share(ser[1:third + 1]), share(ser[-third:])
    return {"rule_breaks": breaks, "pioneer": pioneer, "pioneer_early": early, "pioneer_late": late,
            "succession": early > late, "dominant": dom, "final_trees": last["trees"], "peak_trees": peak["trees"],
            "peak_year": peak["t"], "thinning": peak["trees"] > last["trees"], "mean_h": last["mean_h"],
            "canopy": round(tall / (w * h), 3), "storms": len(sim["storms"]),
            "deaths": {k: sum(e[n][k] for e in sim["events"] for n in names) for k in ("starved", "old", "storm")}}


def forest_range(n, **kw):
    breaks, dom, succ, shapes, canopy = 0, {}, 0, set(), []
    for s in range(1, n + 1):
        sim = forest(s, **kw)
        st = forest_stats(sim)
        breaks += len(st["rule_breaks"])
        dom[st["dominant"]] = dom.get(st["dominant"], 0) + 1
        succ += st["succession"]
        canopy.append(st["canopy"])
        shapes.add(json.dumps(sim["final"]))
    canopy.sort()
    return {"seeds": n, "rule_breaks": breaks, "distinct": len(shapes), "dominant": dict(sorted((str(k), v) for k, v in dom.items())),
            "succession_rate": round(succ / n, 3), "canopy": {"min": canopy[0], "p50": canopy[len(canopy) // 2], "max": canopy[-1]}}


def forest_map(sim):
    p, sp = sim["params"], sim["species"]
    g = [["."] * p["w"] for _ in range(p["h"])]
    for t in sim["final"]:
        ch = sp[t["species"]]["ch"]
        g[t["y"]][t["x"]] = ch.upper() if t["h"] >= sp[t["species"]]["mature"] else ch
    return ["".join(r) for r in g]


# ---- dialogue

DLG_ROLES = {
    "innkeeper": {"name": ["Marta", "Old Bren", "Hollis", "Wenna"], "place": ["the Gilded Goose", "the Broken Oar", "the Last Lamp"],
                  "rumor": ["wolves on the north road", "lights in the old mill", "a stranger paying in old coin"],
                  "ware": ["a hot meal", "a room for the night", "a skin of cider"]},
    "guard": {"name": ["Sergeant Kell", "Ivo", "Corporal Dane", "Tamsin"], "place": ["the east gate", "the bridge post", "the watchtower"],
              "rumor": ["smugglers under the docks", "a deserter in the hills", "a missing patrol"],
              "ware": ["a travel pass", "a map of the patrol routes", "a spare lantern"]},
    "smuggler": {"name": ["Quill", "Sable", "Fen", "the Ferryman"], "place": ["the dockside", "the cellar", "the reed beds"],
                 "rumor": ["a customs ship due at dawn", "a vault left unguarded", "a buyer for stolen relics"],
                 "ware": ["unmarked salt", "a forged seal", "a crate of southern wine"]},
    "hermit": {"name": ["Brother Ash", "Old Mother Rook", "Ennick", "the Watcher"], "place": ["the cave", "the stone circle", "the hollow oak"],
               "rumor": ["a star that fell last winter", "the barrow that sings", "a spring that heals"],
               "ware": ["a sprig of moonwort", "a bone charm", "a jar of honey"]},
}

# topic -> (hub flags required: list of "flag" / "!flag", flags it can set)
DLG_TOPICS = ["name", "rumor", "trade", "persuade", "quest", "secret", "threaten"]
DLG_NEEDS = {"quest": ["rumor"], "secret": ["rumor", "persuade"], "threaten": []}


def dialogue(seed, role=None, topics=4):
    """An NPC conversation graph: greet -> hub -> topic branches -> ends. Choices carry conditions
    ("flag" or "!flag") and set flags; every topic's way back to the hub sets done_<topic>, so the hub
    loop shrinks and every path ends. Returns {role, npc, start, flags, nodes}."""
    if role is not None and role not in DLG_ROLES:
        raise ValueError("unknown role %r (choose from %s)" % (role, ", ".join(sorted(DLG_ROLES))))
    if not 1 <= topics <= len(DLG_TOPICS):
        raise ValueError("topics must be 1-%d" % len(DLG_TOPICS))
    r = Rng(seed, "dialogue")
    role = role or r.pick(sorted(DLG_ROLES))
    pool = DLG_ROLES[role]
    npc, place, rumor, ware = r.pick(pool["name"]), r.pick(pool["place"]), r.pick(pool["rumor"]), r.pick(pool["ware"])
    order = r.shuffle(DLG_TOPICS)
    chosen = []
    for t in order:
        if len(chosen) >= topics:
            break
        need = [n for n in DLG_NEEDS.get(t, []) if n not in chosen]
        if len(chosen) + len(need) + 1 > topics:
            continue
        for n in need + [t]:
            if n not in chosen:
                chosen.append(n)
    chosen.sort(key=DLG_TOPICS.index)
    nodes = {}

    def node(nid, text, choices):
        nodes[nid] = {"speaker": npc, "text": text, "choices": choices}

    def ch(text, goto=None, end=None, cond=(), sets=()):
        c = {"text": text}
        if cond:
            c["if"] = list(cond)
        if sets:
            c["set"] = list(sets)
        if end:
            c["end"] = end
        else:
            c["goto"] = goto
        return c

    rude = r.chance(1, 2)
    greet = [ch("Good day to you.", "hub"), ch("I'm in a hurry.", "hub", sets=["curt"])]
    if rude:
        greet.append(ch("Out of my way.", "hub", sets=["angered"]))
    greet.append(ch("[Leave]", end="left"))
    node("greet", r.pick(["Welcome to %s." % place, "You there. What brings you to %s?" % place,
                          "Another traveller at %s. Speak." % place]), greet)
    labels = {"name": "Who are you?", "rumor": "Heard any news?", "trade": "What have you got?",
              "persuade": "I could use a friend here.", "quest": "Tell me more about %s." % rumor,
              "secret": "What aren't you telling me?", "threaten": "Talk, or else."}
    gates = {"name": [], "rumor": [], "trade": ["!angered"], "persuade": ["!angered"], "quest": ["knows_rumor"],
             "secret": ["knows_rumor", "trusted"], "threaten": []}
    hub = []
    for t in chosen:
        hub.append(ch(labels[t], t + "_1", cond=gates[t] + ["!done_" + t]))
    hub.append(ch("Farewell.", end="farewell"))
    node("hub", r.pick(["Anything else?", "What else do you want?", "Well?"]), hub)
    back = lambda t, text="[Back]", sets=(): ch(text, "hub", sets=list(sets) + ["done_" + t])
    for t in chosen:
        if t == "name":
            node("name_1", "%s. I keep %s." % (npc, place), [back(t, "A pleasure.", ["met"]), back(t, "Never heard of you.")])
        elif t == "rumor":
            n = 1 + r.below(3)
            for i in range(1, n + 1):
                last = i == n
                text = "Word is, %s." % rumor if i == 1 else r.pick(["And that's not the half of it.", "Folk won't go near it after dark.", "Mind you keep that to yourself."])
                node("rumor_%d" % i, text, [back(t, "Interesting.", ["knows_rumor"]) if last else ch("Go on.", "rumor_%d" % (i + 1)),
                                            back(t, "Spare me the gossip.")])
        elif t == "trade":
            node("trade_1", "I can offer %s." % ware, [ch("I'll take it.", "trade_2", sets=["bought"]), back(t, "Not today.")])
            node("trade_2", "A fair deal. Pleasure doing business.", [back(t, "Likewise.")])
        elif t == "persuade":
            node("persuade_1", "Friends are earned, stranger.", [
                back(t, "Then let me earn it.", ["trusted"]),
                ch("You'd be wise to help me.", end="hostile", sets=["angered"]),
                back(t, "Fair enough.")])
        elif t == "quest":
            node("quest_1", "If you mean %s, someone ought to look into it. I'd pay." % rumor, [
                ch("I'll do it.", end="quest", sets=["quest_accepted"]),
                ch("How much?", "quest_2", cond=["met"] if "name" in chosen else ()),
                back(t, "Not my problem.")])
            node("quest_2", "More than you'd think. Well?", [ch("Deal.", end="quest", sets=["quest_accepted"]), back(t, "Still no.")])
        elif t == "secret":
            node("secret_1", "Since you've been straight with me: %s is no accident." % rumor, [
                back(t, "I'll keep it quiet.", ["knows_secret"])])
        elif t == "threaten":
            node("threaten_1", r.pick(["You'll regret that.", "Guards! Guards!", "Try it."]), [
                ch("[Attack]", end="fight", sets=["angered"]), ch("[Back off]", end="hostile", sets=["angered"])])
    flags = sorted({f for nd in nodes.values() for c in nd["choices"] for f in c.get("set", [])})
    for nd in nodes.values():  # "!f" on a flag this graph never sets is always true: drop it
        for c in nd["choices"]:
            if "if" in c:
                c["if"] = [f for f in c["if"] if not (f.startswith("!") and f[1:] not in flags)]
                if not c["if"]:
                    del c["if"]
    return {"role": role, "npc": npc, "topics": chosen, "start": "greet", "flags": flags, "nodes": nodes}


def _dlg_ok(cond, fl):
    for c in cond:
        if c.startswith("!"):
            if c[1:] in fl:
                return False
        elif c not in fl:
            return False
    return True


def dialogue_stats(d, cap=200000, loops_ok=False):
    """Independent checks by walking the (node, flags) state graph from the start: every node reachable,
    every choice enabled somewhere, no condition names a flag nothing sets, every set flag actually set on
    a taken path, no stuck state (no enabled choice), an ending within reach of every state, all gotos exist,
    no loop (loops_ok: a loop that can be left is listed under "loops", and paths are not counted)."""
    nodes, breaks = d["nodes"], []
    if d["start"] not in nodes:
        return {"rule_breaks": ["start %r missing" % d["start"]]}
    set_any = {f for nd in nodes.values() for c in nd["choices"] for f in c.get("set", [])}
    for nid, nd in nodes.items():
        for i, c in enumerate(nd["choices"]):
            if "end" not in c and c.get("goto") not in nodes:
                breaks.append("%s choice %d goes to missing node %r" % (nid, i, c.get("goto")))
            for f in c.get("if", []):
                if f.lstrip("!") not in set_any:
                    breaks.append("%s choice %d tests flag %r that nothing sets" % (nid, i, f.lstrip("!")))
    if breaks:
        return {"rule_breaks": breaks}
    start = (d["start"], frozenset())
    succ, seen, stack = {}, {start}, [start]
    used, set_taken, stuck = set(), set(), []
    while stack:
        s = stack.pop()
        nid, fl = s
        out = []
        for i, c in enumerate(nodes[nid]["choices"]):
            if not _dlg_ok(c.get("if", []), fl):
                continue
            used.add((nid, i))
            set_taken.update(c.get("set", []))
            if "end" in c:
                out.append(("END", c["end"], i))
                continue
            t = (c["goto"], fl | frozenset(c.get("set", [])))
            out.append(("GO", t, i))
            if t not in seen:
                if len(seen) >= cap:
                    return {"rule_breaks": ["state graph over %d states" % cap]}
                seen.add(t)
                stack.append(t)
        if not out:
            stuck.append(s)
        succ[s] = out
    reached = {s[0] for s in seen}
    for nid in nodes:
        if nid not in reached:
            breaks.append("node %s unreachable" % nid)
    for nid, nd in nodes.items():
        for i in range(len(nd["choices"])):
            if nid in reached and (nid, i) not in used:
                breaks.append("%s choice %d never enabled" % (nid, i))
    for f in sorted(set_any - set_taken):
        breaks.append("flag %s never set on a reachable path" % f)
    for nid, fl in stuck:
        breaks.append("stuck at %s with flags %s" % (nid, ",".join(sorted(fl)) or "-"))
    back = {}
    for s in succ:
        for kind, t, _ in succ[s]:
            if kind == "GO":
                back.setdefault(t, []).append(s)
    stack = [s for s in succ if any(o[0] == "END" for o in succ[s])]
    alive = set(stack)
    while stack:
        for s in back.get(stack.pop(), []):
            if s not in alive:
                alive.add(s)
                stack.append(s)
    if start not in alive:
        breaks.append("no ending can be reached from the start")
    traps = {}
    for s in succ:
        for kind, t, i in succ[s]:
            if s in alive and kind == "GO" and t not in alive:
                traps.setdefault((s[0], i, t[0]), ",".join(sorted(t[1])) or "-")
    breaks += ["%s choice %d leads to %s with flags %s: no ending can be reached from there" % (k + (v,))
               for k, v in traps.items()]
    # loop check (iterative DFS colouring) and path count by memo over the DAG
    colour, paths, longest, loops, it = {start: 1}, {}, {}, set(), [(start, 0)]
    while it:
        s, k = it[-1]
        if k < len(succ[s]):
            it[-1] = (s, k + 1)
            kind, t, _ = succ[s][k]
            if kind == "GO" and colour.get(t) == 1:
                loops.add(t)
            elif kind == "GO" and t not in colour:
                colour[t] = 1
                it.append((t, 0))
            continue
        colour[s] = 2
        paths[s] = sum(1 if o[0] == "END" else paths.get(o[1], 0) for o in succ[s])
        longest[s] = max([1 if o[0] == "END" else longest.get(o[1], 0) + 1 for o in succ[s]], default=0)
        it.pop()
    res = {"rule_breaks": breaks, "nodes": len(nodes), "choices": sum(len(n["choices"]) for n in nodes.values()),
           "flags": len(set_any), "states": len(seen), "paths": paths[start],
           "endings": sorted({o[1] for v in succ.values() for o in v if o[0] == "END"}), "longest": longest[start]}
    if loops:
        if not loops_ok:
            breaks.append("loop through %s: a path can go on forever" % min(t[0] for t in loops))
            return {"rule_breaks": breaks, "states": len(seen)}
        res.update(loops=sorted({t[0] for t in loops if t in alive}), paths=None, longest=None)
    return res


def dialogue_range(n, role=None, topics=4):
    breaks, shapes, paths, ends, longest = 0, set(), [], {}, []
    for s in range(1, n + 1):
        d = dialogue(s, role, topics)
        st = dialogue_stats(d)
        breaks += len(st["rule_breaks"])
        shapes.add(json.dumps(d, sort_keys=True))
        if "paths" in st:
            paths.append(st["paths"])
            longest.append(st["longest"])
            for e in st["endings"]:
                ends[e] = ends.get(e, 0) + 1
    q = lambda xs, f: sorted(xs)[min(len(xs) - 1, int(f * len(xs)))] if xs else None
    return {"seeds": n, "rule_breaks": breaks, "distinct": len(shapes),
            "paths": {"min": min(paths, default=None), "p50": q(paths, 0.5), "max": max(paths, default=None)},
            "longest_p50": q(longest, 0.5), "ending_seeds": dict(sorted(ends.items()))}


def dialogue_text(d):
    lines = ["%s (%s), topics: %s" % (d["npc"], d["role"], ", ".join(d["topics"]))]
    for nid, nd in d["nodes"].items():
        lines.append("[%s] %s: \"%s\"" % (nid, nd["speaker"], nd["text"]))
        for i, c in enumerate(nd["choices"], 1):
            extra = (" if " + " ".join(c["if"]) if c.get("if") else "") + (" set " + " ".join(c["set"]) if c.get("set") else "")
            lines.append("  %d. \"%s\" -> %s%s" % (i, c["text"], c.get("goto") or "END:" + c["end"], extra))
    return lines


def read_text(path, parser, what):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError) as e:
        parser.error("cannot read %s file %s: %s" % (what, path, getattr(e, "strerror", None) or e))


def read_json(path, parser, what):
    try:
        return json.loads(read_text(path, parser, what))
    except ValueError as e:
        parser.error("%s file %s is not valid JSON: %s" % (what, path, e))


def emit_grid(g, out):
    text = "\n".join(g) + "\n"
    if out:
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    else:
        sys.stdout.write(text)


def _marker_rgb(ch):
    """Sheet colour for a non-wall, non-floor glyph (None = plain floor): S start green,
    E exit blue, A-Z locks red, a-z keys gold, + doors brown, > stairs purple."""
    if ch == "S":
        return b"\x30\xa0\x50"
    if ch == "E":
        return b"\x30\x60\xd0"
    if ch == "+":
        return b"\x9a\x6a\x3a"
    if ch == ">":
        return b"\x90\x40\xc0"
    if "A" <= ch <= "Z":
        return b"\xd0\x30\x30"
    if "a" <= ch <= "z":
        return b"\xe8\xb0\x20"
    return None


def grid_png(path, grids, cols, scale=3, gap=2):
    """Contact sheet: walls dark, floor paper; marker glyphs (start, exit, locks, keys,
    doors, stairs) drawn in colour, start/exit/locks/keys as a 3x3-cell blob so they
    read at sheet scale (since 0.102.0; before, every non-wall glyph was floor)."""
    gh, gw = len(grids[0]), len(grids[0][0])
    rows_n = (len(grids) + cols - 1) // cols
    W, H = cols * (gw * scale + gap) + gap, rows_n * (gh * scale + gap) + gap
    img = [bytearray(b"\x60\x60\x60" * W) for _ in range(H)]

    def cell(ox, oy, x, y, col):
        for yy in range(scale):
            line = img[oy + y * scale + yy]
            for xx in range(scale):
                p = (ox + x * scale + xx) * 3
                line[p:p + 3] = col

    for k, g in enumerate(grids):
        ox, oy = gap + (k % cols) * (gw * scale + gap), gap + (k // cols) * (gh * scale + gap)
        marks = []
        for y, row in enumerate(g):
            for x, ch in enumerate(row):
                cell(ox, oy, x, y, b"\x20\x22\x2a" if ch == WALL else b"\xe8\xe0\xcc")
                m = _marker_rgb(ch) if ch not in (WALL, FLOOR) else None
                if m:
                    marks.append((x, y, ch, m))
        for x, y, ch, m in marks:
            r = 0 if ch in "+>" else 1
            for yy in range(max(0, y - r), min(gh, y + r + 1)):
                for xx in range(max(0, x - r), min(gw, x + r + 1)):
                    cell(ox, oy, xx, yy, m)
    write_png(path, W, H, img, rgb=True)


# ---- more noise
def worley(seed, x, y):
    """Cellular (Worley) noise: F1 distance to one hashed feature point per cell, mapped to about [-1, 1]."""
    xi, yi = math.floor(x), math.floor(y)
    best = 9.0
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            cx, cy = xi + dx, yi + dy
            px = cx + hash2(seed, cx, cy)
            py = cy + hash2(seed_int(seed, "wy"), cx, cy)
            best = min(best, (px - x) ** 2 + (py - y) ** 2)
    return min(math.sqrt(best), 1.0) * 2 - 1


_F2 = 0.5 * (math.sqrt(3.0) - 1.0)
_G2 = (3.0 - math.sqrt(3.0)) / 6.0


def simplex(seed, x, y):
    """2D simplex-lattice noise (the skew OpenSimplex2 also uses), about [-1, 1]; fewer grid artefacts than perlin."""
    s = (x + y) * _F2
    i, j = math.floor(x + s), math.floor(y + s)
    t = (i + j) * _G2
    x0, y0 = x - (i - t), y - (j - t)
    i1, j1 = (1, 0) if x0 > y0 else (0, 1)
    corners = ((0, 0, x0, y0), (i1, j1, x0 - i1 + _G2, y0 - j1 + _G2),
               (1, 1, x0 - 1 + 2 * _G2, y0 - 1 + 2 * _G2))
    total = 0.0
    for di, dj, cx, cy in corners:
        a = 0.5 - cx * cx - cy * cy
        if a > 0:
            gx, gy = _grad(seed, i + di, j + dj)
            total += a ** 4 * (gx * cx + gy * cy)
    return total * 99.2


NOISE_KINDS = {"perlin": perlin, "value": value_noise, "worley": worley, "simplex": simplex}


def chunk_check(seed, kind, size, count):
    """Generate a noise field whole and as count x count chunks in a shuffled order; they must match."""
    fn = NOISE_KINDS[kind]
    n = size * count
    whole = [[fbm(fn, seed, i * 0.05, j * 0.05, 3) for i in range(n)] for j in range(n)]
    order = Rng(seed, "chunk-order").shuffle([(cx, cy) for cy in range(count) for cx in range(count)])
    stitched = [[None] * n for _ in range(n)]
    for cx, cy in order:
        for j in range(size):
            for i in range(size):
                gi, gj = cx * size + i, cy * size + j
                stitched[gj][gi] = fbm(fn, seed, gi * 0.05, gj * 0.05, 3)
    bad = sum(1 for j in range(n) for i in range(n) if stitched[j][i] != whole[j][i])
    return {"kind": kind, "chunks": count * count, "chunk_size": size, "mismatched_cells": bad,
            "order_independent": bad == 0}


# ---- room graphs
def delaunay(pts):
    """Bowyer-Watson. pts: list of (x, y). Returns sorted list of (i, j) edges, i < j."""
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    mx, my = min(xs), min(ys)
    d = max(max(xs) - mx, max(ys) - my, 1.0) * 20
    P = list(pts) + [(mx - d, my - d), (mx + 2 * d, my - d), (mx - d, my + 2 * d)]
    n = len(pts)
    tris = [(n, n + 1, n + 2)]

    def circum(t):
        (ax, ay), (bx, by), (cx, cy) = P[t[0]], P[t[1]], P[t[2]]
        dd = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
        if dd == 0:
            return (0.0, 0.0, float("inf"))
        ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / dd
        uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / dd
        return (ux, uy, (ax - ux) ** 2 + (ay - uy) ** 2)

    for k in range(n):
        px, py = P[k]
        bad = [t for t in tris if (lambda c: (px - c[0]) ** 2 + (py - c[1]) ** 2 < c[2])(circum(t))]
        count = collections.Counter()
        for t in bad:
            for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                count[tuple(sorted(e))] += 1
        tris = [t for t in tris if t not in bad]
        for e, c in sorted(count.items()):
            if c == 1:
                tris.append((e[0], e[1], k))
    edges = set()
    for t in tris:
        for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            if e[0] < n and e[1] < n:
                edges.add(tuple(sorted(e)))
    return sorted(edges)


def room_graph(seed, w, h, radius, loops=0.15):
    """Room centres by Poisson-disc, Delaunay edges, minimum spanning tree, then a share of the
    leftover edges added back so the map has loops (Tiny Keep style)."""
    pts = poisson(seed_int(seed, "rooms"), w, h, radius)
    edges = delaunay(pts) if len(pts) >= 3 else ([(0, 1)] if len(pts) == 2 else [])
    length = lambda e: math.hypot(pts[e[0]][0] - pts[e[1]][0], pts[e[0]][1] - pts[e[1]][1])
    parent = list(range(len(pts)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    mst, rest = [], []
    for e in sorted(edges, key=lambda e: (length(e), e)):
        ra, rb = find(e[0]), find(e[1])
        if ra != rb:
            parent[ra] = rb
            mst.append(e)
        else:
            rest.append(e)
    extra = sorted(Rng(seed, "loops").shuffle(rest)[:int(round(len(rest) * loops))])
    return {"rooms": pts, "delaunay": len(edges), "mst": mst, "extra": extra,
            "edges": sorted(mst + extra), "cycles": len(extra)}


def room_metrics(g):
    """Graph metrics for a room_graph result: size, loops, depth (diameter in hops), dead ends."""
    n = len(g["rooms"])
    adj = [[] for _ in range(n)]
    for a, b in g["edges"]:
        adj[a].append(b)
        adj[b].append(a)

    def far(src):
        dist = {src: 0}
        q = [src]
        for u in q:
            for v in adj[u]:
                if v not in dist:
                    dist[v] = dist[u] + 1
                    q.append(v)
        return max(dist.values())

    return {"rooms": n, "edges": len(g["edges"]), "cycles": g["cycles"],
            "depth": max((far(i) for i in range(n)), default=0),
            "dead_ends": sum(1 for x in adj if len(x) == 1),
            "mean_degree": round(2 * len(g["edges"]) / n, 3) if n else 0}


# ---- key and lock
def _valve_ok(ch, dx):
    """One-way valve rule: a > tile is crossed only moving right, a < only moving left."""
    return ch not in "<>" or dx == (1 if ch == ">" else -1)


def keylock(g, secrets=True):
    """BFS over (cell, keys held). Grid: # wall, S start, E exit, a-z key, A-Z door opened by its
    lower-case key (no door S or E), > and < one-way valves (enter and leave only moving
    in the arrow's direction), % secret passage (walkable; a wall when secrets=False). Returns steps to E and the keys picked up on that path, or None if unsolvable."""
    start = goal = None
    for y, row in enumerate(g):
        for x, ch in enumerate(row):
            if ch == "S":
                start = (x, y)
            elif ch == "E":
                goal = (x, y)
    if start is None or goal is None:
        raise ValueError("grid needs S and E")
    h = len(g)
    q = collections.deque([(start, 0)])
    prev = {(start, 0): None}
    while q:
        (x, y), keys = q.popleft()
        if (x, y) == goal:
            steps, node, held = 0, ((x, y), keys), keys
            while prev[node] is not None:
                node, steps = prev[node], steps + 1
            got = [chr(97 + b) for b in range(26) if held >> b & 1]
            return {"solvable": True, "steps": steps, "keys_used": got}
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if not (0 <= ny < h and 0 <= nx < len(g[ny])):
                continue
            ch = g[ny][nx]
            if not (_valve_ok(ch, nx - x) and _valve_ok(g[y][x], nx - x)):
                continue
            if ch == WALL or (ch == "%" and not secrets) or (ch not in "SE" and "A" <= ch <= "Z" and not keys >> (ord(ch) - 65) & 1):
                continue
            nk = keys | (1 << (ord(ch) - 97)) if "a" <= ch <= "z" else keys
            st = ((nx, ny), nk)
            if st not in prev:
                prev[st] = ((x, y), keys)
                q.append(st)
    return {"solvable": False, "steps": None, "keys_used": []}


# ---- erosion
def erode(heights, seed, drops, inertia=0.05, capacity=4.0, deposit=0.3, erosion=0.3,
          evaporate=0.02, gravity=4.0, lifetime=30):
    """Particle (droplet) hydraulic erosion, after Mei et al. 2007 and Lague's write-up.
    heights: list of lists of floats, edited in place. Returns total material moved."""
    h, w = len(heights), len(heights[0])
    rng = Rng(seed, "erode")

    def sample(x, y):
        ix, iy = int(x), int(y)
        fx, fy = x - ix, y - iy
        a, b = heights[iy][ix], heights[iy][ix + 1]
        c, d = heights[iy + 1][ix], heights[iy + 1][ix + 1]
        gx = (b - a) * (1 - fy) + (d - c) * fy
        gy = (c - a) * (1 - fx) + (d - b) * fx
        return a * (1 - fx) * (1 - fy) + b * fx * (1 - fy) + c * (1 - fx) * fy + d * fx * fy, gx, gy

    moved = 0.0
    for _ in range(drops):
        x, y = rng.unit() * (w - 2), rng.unit() * (h - 2)
        dx = dy = 0.0
        speed, water, sed = 1.0, 1.0, 0.0
        for _ in range(lifetime):
            ix, iy = int(x), int(y)
            fx, fy = x - ix, y - iy
            hh, gx, gy = sample(x, y)
            dx, dy = dx * inertia - gx * (1 - inertia), dy * inertia - gy * (1 - inertia)
            ln = math.hypot(dx, dy)
            if ln == 0:
                break
            dx, dy = dx / ln, dy / ln
            nx, ny = x + dx, y + dy
            if not (0 <= nx < w - 1 and 0 <= ny < h - 1):
                break
            diff = sample(nx, ny)[0] - hh
            cap = max(-diff * speed * water * capacity, 0.01)
            wts = ((ix, iy, (1 - fx) * (1 - fy)), (ix + 1, iy, fx * (1 - fy)),
                   (ix, iy + 1, (1 - fx) * fy), (ix + 1, iy + 1, fx * fy))
            if sed > cap or diff > 0:
                amt = min(diff, sed) if diff > 0 else (sed - cap) * deposit
                sed -= amt
                for cx, cy, wt in wts:
                    heights[cy][cx] += amt * wt
            else:
                amt = min((cap - sed) * erosion, -diff)
                sed += amt
                moved += amt
                for cx, cy, wt in wts:
                    heights[cy][cx] -= amt * wt
            speed = math.sqrt(max(speed * speed + diff * gravity, 0.0))
            water *= 1 - evaporate
            x, y = nx, ny
    return moved


def heightmap(seed, size):
    return [[(fbm(perlin, seed, i * 0.02, j * 0.02, 5) + 1) * 0.5 for i in range(size)] for j in range(size)]


def grey_rows(vals):
    flat = [v for r in vals for v in r]
    lo, hi = min(flat), max(flat)
    span = (hi - lo) or 1.0
    return [bytes(int(round((v - lo) / span * 255)) for v in r) for r in vals]


# ---- range extras
def diversity(grids):
    """Mean pairwise share of differing cells (0 = all identical, about 0.5 = unrelated noise)."""
    flat = ["".join(g) for g in grids]
    tot, pairs = 0.0, 0
    for i in range(len(flat)):
        for j in range(i + 1, len(flat)):
            a, b = flat[i], flat[j]
            tot += sum(1 for p, q in zip(a, b) if p != q) / max(len(a), 1)
            pairs += 1
    return round(tot / pairs, 4) if pairs else 0.0


def heat_png(path, rows, xk, yk, bins=32, scale=6):
    """2D expressive-range histogram (Smith and Whitehead 2010): x metric across, y metric up."""
    pts = [(r[xk], r[yk]) for r in rows if r.get(xk) is not None and r.get(yk) is not None]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    cnt = [[0] * bins for _ in range(bins)]
    for x, y in pts:
        bx = min(bins - 1, int((x - x0) / ((x1 - x0) or 1) * bins))
        by = min(bins - 1, int((y - y0) / ((y1 - y0) or 1) * bins))
        cnt[bins - 1 - by][bx] += 1
    top = max(max(r) for r in cnt) or 1
    img = []
    for r in cnt:
        line = bytearray()
        for c in r:
            v = int(round(255 * math.sqrt(c / top))) if c else 0
            line += bytes((v, v // 2 if c else 0, 255 - v if c else 0)) * scale
        img += [bytes(line)] * scale
    write_png(path, bins * scale, bins * scale, img, rgb=True)
    return {"heatmap": path, "x": [xk, x0, x1], "y": [yk, y0, y1], "points": len(pts)}


# ---- thermal erosion
def thermal(heights, iterations, talus=0.01, rate=0.5):
    """Thermal erosion (Musgrave et al. 1989): where a cell is steeper than talus to a
    4-neighbour, move part of the excess downhill. Edits heights in place; total mass is kept.
    Returns material moved."""
    h, w = len(heights), len(heights[0])
    moved = 0.0
    for _ in range(iterations):
        delta = [[0.0] * w for _ in range(h)]
        for y in range(h):
            for x in range(w):
                c = heights[y][x]
                lows, tot = [], 0.0
                for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if 0 <= nx < w and 0 <= ny < h:
                        d = c - heights[ny][nx]
                        if d > talus:
                            lows.append((nx, ny, d))
                            tot += d
                if not lows:
                    continue
                dmax = max(d for _, _, d in lows)
                amt = rate * (dmax - talus) / 2
                delta[y][x] -= amt
                moved += amt
                for nx, ny, d in lows:
                    delta[ny][nx] += amt * d / tot
        for y in range(h):
            for x in range(w):
                heights[y][x] += delta[y][x]
    return moved


# ---- voronoi regions
def voronoi(seed, w, h, n, relax=0):
    """Label each cell with its nearest of n seeded sites; relax runs Lloyd steps
    (move each site to its region's centroid). Returns (grid of labels, sites, stats)."""
    rng = Rng(seed, "voronoi")
    sites = [(rng.unit() * w, rng.unit() * h) for _ in range(n)]

    def label():
        g = []
        for y in range(h):
            row = []
            for x in range(w):
                px, py = x + 0.5, y + 0.5
                best, bi = None, 0
                for i, (sx, sy) in enumerate(sites):
                    d = (sx - px) ** 2 + (sy - py) ** 2
                    if best is None or d < best:
                        best, bi = d, i
                row.append(bi)
            g.append(row)
        return g

    g = label()
    for _ in range(relax):
        acc = [[0.0, 0.0, 0] for _ in range(n)]
        for y in range(h):
            for x in range(w):
                a = acc[g[y][x]]
                a[0] += x + 0.5
                a[1] += y + 0.5
                a[2] += 1
        sites = [(a[0] / a[2], a[1] / a[2]) if a[2] else sites[i] for i, a in enumerate(acc)]
        g = label()
    sizes = [0] * n
    for row in g:
        for v in row:
            sizes[v] += 1
    mean = w * h / float(n)
    cv = math.sqrt(sum((s_ - mean) ** 2 for s_ in sizes) / n) / mean
    return g, sites, {"sites": n, "relax": relax, "min_area": min(sizes), "max_area": max(sizes),
                      "area_cv": round(cv, 4)}


def voronoi_png(path, g, seed, scale=3):
    cols = {}
    img = []
    for row in g:
        line = bytearray()
        for v in row:
            if v not in cols:
                r = Rng(seed, "vcol", v)
                cols[v] = bytes(64 + r.below(176) for _ in range(3))
            line += cols[v] * scale
        img += [bytes(line)] * scale
    write_png(path, len(g[0]) * scale, len(g) * scale, img, rgb=True)


# ---- A* path cost
def astar(g, start, goal, costs=None):
    """A* over a character grid, 4-connected. costs maps a glyph to its entry cost
    (default 1; WALL and glyphs mapped to None block). Returns (cost, path) or (None, [])."""
    costs = costs or {}
    h, w = len(g), len(g[0])
    floor = min([v for v in costs.values() if v is not None] + [1])

    def cost(x, y):
        ch = g[y][x]
        if ch == WALL:
            return None
        return costs.get(ch, 1)

    def est(c):
        return (abs(c[0] - goal[0]) + abs(c[1] - goal[1])) * floor

    openh = [(est(start), 0, start)]
    best, prev, tie = {start: 0}, {}, 0
    while openh:
        _, gc, c = heapq.heappop(openh)
        if c == goal:
            path = [c]
            while c in prev:
                c = prev[c]
                path.append(c)
            return gc, path[::-1]
        if gc > best.get(c, gc):
            continue
        for n in ((c[0] + 1, c[1]), (c[0] - 1, c[1]), (c[0], c[1] + 1), (c[0], c[1] - 1)):
            if 0 <= n[0] < w and 0 <= n[1] < h:
                k = cost(*n)
                if k is None:
                    continue
                ng = gc + k
                if ng < best.get(n, float("inf")):
                    best[n], prev[n] = ng, c
                    tie += 1
                    heapq.heappush(openh, (ng + est(n), ng, n))
    return None, []


def dijkstra_map(g, sources, costs=None, flee=None):
    """Multi-source Dijkstra map (Brogue-style) over a character grid, 4-connected.
    Returns {(x, y): distance} for every reachable non-wall cell. With flee (e.g. 1.2),
    distances are multiplied by -flee and relaxed again, giving a safety map whose
    downhill leads away from the sources without running into dead ends."""
    costs = costs or {}
    h, w = len(g), len(g[0])

    def cost(x, y):
        ch = g[y][x]
        return None if ch == WALL else costs.get(ch, 1)

    def relax(dist):
        heap = [(d, c) for c, d in dist.items()]
        heapq.heapify(heap)
        while heap:
            d, c = heapq.heappop(heap)
            if d > dist.get(c, float("inf")):
                continue
            for n in ((c[0] + 1, c[1]), (c[0] - 1, c[1]), (c[0], c[1] + 1), (c[0], c[1] - 1)):
                if 0 <= n[0] < w and 0 <= n[1] < h:
                    k = cost(*n)
                    if k is None:
                        continue
                    if d + k < dist.get(n, float("inf")):
                        dist[n] = d + k
                        heapq.heappush(heap, (d + k, n))
        return dist

    dist = relax({tuple(s): 0 for s in sources if cost(*s) is not None})
    if flee:
        dist = relax({c: -d * flee for c, d in dist.items()})
    return dist


def populate(seed, g, enemies=8, treasure=4, spawns=2, ramp=1.5, safe=0.15, gap=2):
    """Place enemies (m), treasure ($) and spawn/checkpoint points (P) on any level grid,
    paced by Dijkstra depth from the start S (existing S glyph, else the first floor cell).
    Only plain floor '.' is overwritten. Checkpoints sit at even depth fractions; enemy weight
    grows as (depth/max)**ramp and none sit inside the safe radius; treasure prefers dead ends
    and depth. Items keep a Chebyshev gap. Returns (grid, stats)."""
    rng = Rng(seed, "populate")
    g = [list(r) for r in g]
    h, w = len(g), len(g[0])
    starts = [(x, y) for y in range(h) for x in range(w) if g[y][x] == "S"]
    floors = [(x, y) for y in range(h) for x in range(w) if g[y][x] != WALL]
    if not floors:
        return ["".join(r) for r in g], {"error": "no floor"}
    s0 = starts[0] if starts else floors[0]
    dist = dijkstra_map(["".join(r) for r in g], [s0])
    dmax = max(dist.values()) or 1
    free = sorted(c for c in dist if g[c[1]][c[0]] == FLOOR and c != s0)
    taken = [s0]

    def clear(c):
        return all(max(abs(c[0] - t[0]), abs(c[1] - t[1])) > gap for t in taken)

    def put(c, ch):
        g[c[1]][c[0]] = ch
        taken.append(c)

    placed = {"P": [], "m": [], "$": []}
    for i in range(1, spawns + 1):
        want = dmax * i / (spawns + 1)
        cands = [c for c in free if clear(c)]
        if cands:
            c = min(cands, key=lambda c: (abs(dist[c] - want), c))
            put(c, "P")
            placed["P"].append(c)

    def deg(c):
        return sum(1 for n in ((c[0] + 1, c[1]), (c[0] - 1, c[1]), (c[0], c[1] + 1), (c[0], c[1] - 1))
                   if 0 <= n[0] < w and 0 <= n[1] < h and g[n[1]][n[0]] != WALL)

    def draw(n, ch, weight):
        for _ in range(n):
            cands = [c for c in free if g[c[1]][c[0]] == FLOOR and clear(c)]
            ws = [weight(c) for c in cands]
            tot = sum(ws)
            if tot <= 0:
                break
            r = rng.below(1 << 30) / float(1 << 30) * tot
            for c, wt in zip(cands, ws):
                r -= wt
                if r < 0 and wt > 0:
                    break
            put(c, ch)
            placed[ch].append(c)

    draw(treasure, "$", lambda c: (dist[c] / dmax) * (4 if deg(c) == 1 else 1))
    draw(enemies, "m", lambda c: 0 if dist[c] < safe * dmax else (dist[c] / dmax) ** ramp)
    md = sorted(dist[c] / dmax for c in placed["m"])
    thirds = [sum(1 for v in md if min(2, int(v * 3)) == k) for k in range(3)]
    stats = {"start": s0, "max_depth": dmax, "spawns": len(placed["P"]), "enemies": len(md),
             "treasure": len(placed["$"]), "enemy_thirds": thirds,
             "enemy_depth_p50": round(md[len(md) // 2], 3) if md else None,
             "min_enemy_depth": round(md[0], 3) if md else None,
             "treasure_dead_ends": sum(1 for c in placed["$"] if deg(c) == 1)}
    return ["".join(r) for r in g], stats


def populate_stats(before, after, safe=0.15):
    """Independent check of a populate pass on any grid (prefab, sokoban-free grids, files): only plain
    floor changed and only to m/$/P, every placed glyph reachable from S by a fresh 4-connected BFS,
    no enemy inside the safe depth fraction. Returns {"rule_breaks": [...], "unreachable": n}."""
    h, w = len(after), len(after[0])
    breaks = []
    for y in range(h):
        for x in range(w):
            a, b = before[y][x], after[y][x]
            if a != b and not (a == FLOOR and b in "m$P"):
                breaks.append("cell %d,%d changed %r -> %r" % (x, y, a, b))
    s0 = next(((x, y) for y in range(h) for x in range(w) if before[y][x] == "S"),
              next(((x, y) for y in range(h) for x in range(w) if before[y][x] != WALL), None))
    if s0 is None:
        return {"rule_breaks": breaks, "unreachable": 0}
    dist, q, i = {s0: 0}, [s0], 0
    while i < len(q):
        c = q[i]; i += 1
        for n in ((c[0] + 1, c[1]), (c[0] - 1, c[1]), (c[0], c[1] + 1), (c[0], c[1] - 1)):
            if 0 <= n[0] < w and 0 <= n[1] < h and n not in dist and after[n[1]][n[0]] != WALL:
                dist[n] = dist[c] + 1; q.append(n)
    items = [(x, y) for y in range(h) for x in range(w) if after[y][x] in "m$P" and before[y][x] == FLOOR]
    bad = [c for c in items if c not in dist]
    breaks += ["item %d,%d unreachable from S" % c for c in bad]
    return {"rule_breaks": breaks, "unreachable": len(bad), "items": len(items)}


def patrol(seed, g, points=3, leash=8, keep=3):
    """Looped patrol routes for every enemy (m) on a populated grid. Each enemy gets `points`
    waypoints on floor within `leash` path steps of its post, at least `keep` steps from any
    checkpoint P or start S (checkpoints stay safe; paths route round that zone); waypoints are ordered by angle round the
    post and joined by shortest 4-connected paths, closing the loop back at the post.
    Own RNG stream, so populate output never moves. Returns (routes, stats); each route is the
    full cell list, first cell = post, last step returns to it."""
    rng = Rng(seed, "patrol")
    h, w = len(g), len(g[0])
    walk = lambda c: 0 <= c[0] < w and 0 <= c[1] < h and g[c[1]][c[0]] != WALL

    def bfs(src, limit=None, avoid=()):
        prev, q, i = {src: None}, [src], 0
        dist = {src: 0}
        while i < len(q):
            c = q[i]; i += 1
            if limit is not None and dist[c] >= limit:
                continue
            for n in ((c[0] + 1, c[1]), (c[0] - 1, c[1]), (c[0], c[1] + 1), (c[0], c[1] - 1)):
                if n not in prev and walk(n) and n not in avoid:
                    prev[n] = c; dist[n] = dist[c] + 1; q.append(n)
        return dist, prev

    safe = [(x, y) for y in range(h) for x in range(w) if g[y][x] in "PS"]
    near = {}
    for s in safe:
        for c, d in bfs(s, keep)[0].items():
            near[c] = min(near.get(c, d), d)
    posts = [(x, y) for y in range(h) for x in range(w) if g[y][x] == "m"]
    routes, lens, spans, intr = [], [], [], 0
    for post in posts:
        avoid = {c for c in near if c != post}
        dist, _ = bfs(post, leash, avoid)
        cands = sorted(c for c, d in dist.items() if d >= 2 and c not in near and g[c[1]][c[0]] != "m")
        picks = []
        for _ in range(min(points, len(cands))):
            c = cands.pop(rng.below(len(cands)))
            picks.append(c)
        picks.sort(key=lambda c: (math.atan2(c[1] - post[1], c[0] - post[0]), c))
        route, cur = [post], post
        for tgt in picks + [post]:
            _, prev = bfs(cur, None, avoid)
            seg, c = [], tgt
            while c != cur:
                seg.append(c); c = prev[c]
            route += seg[::-1]
            cur = tgt
        routes.append(route)
        lens.append(len(route) - 1)
        spans.append(max(dist.get(c, leash) for c in route) if len(route) > 1 else 0)
        intr += sum(1 for c in route[1:-1] if c in avoid)
    sl = sorted(lens)
    stats = {"routes": len(routes), "static": sum(1 for n in lens if n == 0),
             "loop_len_p50": sl[len(sl) // 2] if sl else None, "loop_len_max": sl[-1] if sl else None,
             "span_max": max(spans) if spans else None, "safe_intrusions": intr,
             "covered_cells": len({c for r in routes for c in r})}
    return routes, stats


# ---- rivers and roads on a heightmap
ROAD_GLYPHS = {"~": b"\x2a\x4a\x7a", "w": b"\x3c\x78\xc8", "=": b"\xc8\x8c\x3c", "H": b"\xf0\xf0\xf0",
               "T": b"\xe0\x28\x28"}
N8 = ((1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
      (1, 1, 1.4142), (-1, 1, 1.4142), (1, -1, 1.4142), (-1, -1, 1.4142))


def _land_shade(v):
    k = int(70 + 150 * v)
    return bytes((k * 3 // 4, k, k * 2 // 3))


def roads(seed, w=96, h=64, towns=6, sea=0.25, river=0.012, slope=40.0, bridge=6.0, reuse=0.5,
          carve=0.03, scale=0.03):
    """Rivers carved by D8 flow accumulation, then towns joined by slope-aware A* roads.
    fBm heights; the lowest `sea` share of cells is sea (impassable). Every land cell drains to
    its lowest 8-neighbour (cells taken high to low); cells draining at least river*w*h cells
    are river and are cut `carve` deeper. Towns are Poisson-disc points on dry land, joined
    along a Delaunay minimum spanning tree; each road is an 8-connected A* whose step cost is
    length * (1 + slope * |rise|), with river cells costing `bridge` extra per step (a bridge)
    and existing road costing `reuse` times as much, so roads merge into a network.
    Returns (grid rows, heights, stats). Glyphs: ~ sea, w river, . land, = road, H bridge, T town."""
    rng = Rng(seed, "roads")
    hts = [[(fbm(perlin, seed, i * scale, j * scale, 5) + 1) * 0.5 for i in range(w)] for j in range(h)]
    order = sorted(((hts[y][x], y, x) for y in range(h) for x in range(w)), reverse=True)
    sea_lv = order[min(len(order) - 1, int(len(order) * (1 - sea)))][0] if sea > 0 else -1.0
    wet = [[hts[y][x] <= sea_lv for x in range(w)] for y in range(h)]
    # priority flood (Barnes et al. 2014) from sea and map edge: every land cell drains to the
    # cell that reached it, so pits fill and every river runs to the sea or off the map
    acc = [[1] * w for _ in range(h)]
    down, seen, pops = {}, set(), []
    heap = []
    for y in range(h):
        for x in range(w):
            if wet[y][x] or x in (0, w - 1) or y in (0, h - 1):
                heap.append((hts[y][x], y, x))
                seen.add((x, y))
    heapq.heapify(heap)
    while heap:
        v, y, x = heapq.heappop(heap)
        pops.append((x, y))
        for dx, dy, _ in N8:
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in seen:
                seen.add((nx, ny))
                down[(nx, ny)] = (x, y)
                heapq.heappush(heap, (max(hts[ny][nx], v), ny, nx))
    for c in reversed(pops):
        if c in down and not wet[c[1]][c[0]]:
            d = down[c]
            acc[d[1]][d[0]] += acc[c[1]][c[0]]
    thr = max(2, int(river * w * h))
    riv = [[not wet[y][x] and acc[y][x] >= thr for x in range(w)] for y in range(h)]
    for y in range(h):
        for x in range(w):
            if riv[y][x]:
                hts[y][x] -= carve
    g = [["~" if wet[y][x] else "w" if riv[y][x] else "." for x in range(w)] for y in range(h)]
    r = max(4.0, math.sqrt(w * h / max(towns, 1)) * 0.6)
    cand = [(int(px), int(py)) for px, py in poisson(seed_int(seed, "towns"), w, h, r)]
    land, best_land = {}, 0
    for y in range(h):
        for x in range(w):
            if g[y][x] != "~" and (x, y) not in land:
                k, stack = len(land), [(x, y)]
                land[(x, y)] = (x, y)
                comp = [(x, y)]
                while stack:
                    c = stack.pop()
                    for dx, dy, _ in N8:
                        n = (c[0] + dx, c[1] + dy)
                        if 0 <= n[0] < w and 0 <= n[1] < h and n not in land and g[n[1]][n[0]] != "~":
                            land[n] = (x, y)
                            comp.append(n)
                            stack.append(n)
                if len(comp) > best_land:
                    best_land, main_land = len(comp), (x, y)
    cand = [c for c in cand if g[c[1]][c[0]] == "." and 1 <= c[0] < w - 1 and 1 <= c[1] < h - 1
            and land[c] == main_land]
    rng.shuffle(cand)
    pts = sorted(cand[:towns], key=lambda c: (c[1], c[0]))
    edges = []
    if len(pts) >= 3:
        edges = delaunay([(float(x), float(y)) for x, y in pts])
    elif len(pts) == 2:
        edges = [(0, 1)]
    edges.sort(key=lambda e: (math.dist(pts[e[0]], pts[e[1]]), e))
    parent = list(range(len(pts)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    road, unlinked = set(), 0
    fmin = min(reuse, 1.0)
    for i, j in edges:
        if find(i) == find(j):
            continue
        a, b = pts[i], pts[j]

        def est(c):
            dx, dy = abs(c[0] - b[0]), abs(c[1] - b[1])
            return (max(dx, dy) + 0.4142 * min(dx, dy)) * fmin

        best, prev, heap = {a: 0.0}, {}, [(est(a), 0.0, a)]
        found = False
        while heap:
            _, gc, c = heapq.heappop(heap)
            if c == b:
                found = True
                break
            if gc > best[c]:
                continue
            for dx, dy, ln in N8:
                n = (c[0] + dx, c[1] + dy)
                if not (0 <= n[0] < w and 0 <= n[1] < h) or g[n[1]][n[0]] == "~":
                    continue
                if dx and dy and g[c[1]][n[0]] in "~w" and g[n[1]][c[0]] in "~w":
                    continue  # no slipping diagonally through a river or coast
                k = ln * (1 + slope * abs(hts[n[1]][n[0]] - hts[c[1]][c[0]]))
                if g[n[1]][n[0]] == "w":
                    k += bridge * ln
                if n in road:
                    k *= reuse
                ng = gc + k
                if ng < best.get(n, float("inf")):
                    best[n], prev[n] = ng, c
                    heapq.heappush(heap, (ng + est(n), ng, n))
        if not found:
            unlinked += 1
            continue
        parent[find(i)] = find(j)
        c = b
        while c != a:
            road.add(c)
            c = prev[c]
        road.add(a)
    bridges, grades = 0, []
    for x, y in sorted(road):
        if g[y][x] == "w":
            g[y][x] = "H"
        elif g[y][x] == ".":
            g[y][x] = "="
    for x, y in sorted(road):
        for dx, dy, ln in N8[:4] + N8[4:6]:
            n = (x + dx, y + dy)
            if n in road and dx >= 0 and (dy > 0 or dx > 0):
                grades.append(abs(hts[n[1]][n[0]] - hts[y][x]) / ln)
    seen = set()
    for x, y in sorted(road):
        if g[y][x] == "H" and (x, y) not in seen:
            bridges += 1
            stack = [(x, y)]
            seen.add((x, y))
            while stack:
                c = stack.pop()
                for dx, dy, _ in N8:
                    n = (c[0] + dx, c[1] + dy)
                    if n in road and n not in seen and g[n[1]][n[0]] == "H":
                        seen.add(n)
                        stack.append(n)
    for x, y in pts:
        g[y][x] = "T"
    straight = []
    for i, j in edges:
        (x0, y0), (x1, y1) = pts[i], pts[j]
        n = max(abs(x1 - x0), abs(y1 - y0))
        for s in range(n):
            ax, ay = x0 + (x1 - x0) * s // n, y0 + (y1 - y0) * s // n
            bx, by = x0 + (x1 - x0) * (s + 1) // n, y0 + (y1 - y0) * (s + 1) // n
            straight.append(abs(hts[by][bx] - hts[ay][ax]) / math.hypot(bx - ax, by - ay))
    comps = len({find(i) for i in range(len(pts))})
    sg = sorted(grades)
    stats = {"towns": len(pts), "components": comps, "connected": comps <= 1, "unlinked": unlinked,
             "road_cells": len(road), "bridges": bridges,
             "river_cells": sum(r.count(True) for r in riv), "sea_share": round(sum(r.count(True) for r in wet) / (w * h), 3),
             "grade_mean": round(sum(sg) / len(sg), 5) if sg else None,
             "grade_p95": round(sg[int(len(sg) * 0.95)], 5) if sg else None,
             "straight_grade_mean": round(sum(straight) / len(straight), 5) if straight else None}
    return ["".join(row) for row in g], hts, stats


def roads_png(path, maps, cols, scale=4, gap=2):
    """maps: list of (grid, heights) pairs from roads(); land shaded by height."""
    gh, gw = len(maps[0][0]), len(maps[0][0][0])
    rows_n = (len(maps) + cols - 1) // cols
    W, H = cols * (gw * scale + gap) + gap, rows_n * (gh * scale + gap) + gap
    img = [bytearray(b"\x60\x60\x60" * W) for _ in range(H)]
    for k, (g, hts) in enumerate(maps):
        lo = min(min(r) for r in hts)
        span = (max(max(r) for r in hts) - lo) or 1.0
        ox, oy = gap + (k % cols) * (gw * scale + gap), gap + (k // cols) * (gh * scale + gap)
        for y, row in enumerate(g):
            for x, ch in enumerate(row):
                col = ROAD_GLYPHS.get(ch) or _land_shade((hts[y][x] - lo) / span)
                for yy in range(scale):
                    line = img[oy + y * scale + yy]
                    line[(ox + x * scale) * 3:(ox + x * scale + scale) * 3] = col * scale
    write_png(path, W, H, img, rgb=True)


# ---- texture synthesis
TEXSYNTH_EXEMPLARS = {
    "bricks": ["##########", "#...#....#", "##########", "...#....#.", "##########",
               "#...#....#", "##########", "...#....#."],
    "weave": ["/\\../\\../\\", "\\/..\\/..\\/", "..[]..[]..", "..[]..[]..", "/\\../\\../\\",
              "\\/..\\/..\\/", "..[]..[]..", "..[]..[].."],
    "pebbles": ["..oo....O.", ".oooo..OOO", "..oo...OO.", "........o.", ".OO..oo...",
                "OOOO.oooo.", ".OO...oo..", "....o....o", "..OOO..oo.", "..OO..oooo"],
}


def texsynth_read(path):
    """Exemplar from a text grid (one glyph per cell) or a PPM (P3 or P6). Returns (grid, rgb)."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:2] in (b"P3", b"P6"):
        pos, hdr = 2, []
        while len(hdr) < 3:
            while data[pos:pos + 1].isspace():
                pos += 1
            if data[pos:pos + 1] == b"#":
                while data[pos:pos + 1] not in (b"\n", b""):
                    pos += 1
                continue
            st = pos
            while data[pos:pos + 1] and not data[pos:pos + 1].isspace():
                pos += 1
            hdr.append(int(data[st:pos]))
        w, h, mx = hdr
        if data[:2] == b"P6":
            px = list(data[pos + 1:pos + 1 + 3 * w * h])
        else:
            px = [int(t) for t in data[pos:].split()[:3 * w * h]]
        if len(px) < 3 * w * h or w < 1 or h < 1:
            raise ValueError("PPM is truncated")
        if mx != 255:
            px = [int(round(v * 255.0 / mx)) for v in px]
        return [[tuple(px[3 * (y * w + x):3 * (y * w + x) + 3]) for x in range(w)] for y in range(h)], True
    rows = [r.rstrip("\r") for r in data.decode("utf-8").split("\n") if r.rstrip("\r")]
    if not rows:
        raise ValueError("exemplar is empty")
    w = max(len(r) for r in rows)
    return [list(r.ljust(w, ".")) for r in rows], False


def _tsd(a, b, rgb):
    if rgb:
        return sum((p - q) * (p - q) for p, q in zip(a, b)) / (3 * 255.0 * 255.0)
    return 0.0 if a == b else 1.0


def _ts_pick(errs, tol, rng):
    m = min(e for e, _ in errs)
    return rng.pick([p for e, p in errs if e <= m * (1 + tol) + 1e-12])


def texsynth_quilt(ex, w, h, seed=0, patch=5, overlap=2, tol=0.1, rgb=False):
    """Efros-Freeman image quilting: patches tiled with overlap, each picked among the
    best-matching exemplar patches, joined along a minimum-error boundary cut.
    Returns (out, src, seams): src[y][x] is the exemplar cell each output cell copies."""
    EH, EW = len(ex), len(ex[0])
    if patch > min(EH, EW) or not 0 < overlap < patch:
        raise ValueError("need 0 < overlap < patch <= exemplar size")
    rng = Rng(seed, "texsynth-quilt")
    step = patch - overlap
    nx, ny = max(1, -(-(w - overlap) // step)), max(1, -(-(h - overlap) // step))
    CW, CH = nx * step + overlap, ny * step + overlap
    src = [[None] * CW for _ in range(CH)]
    seams = []
    cands = [(py, px) for py in range(EH - patch + 1) for px in range(EW - patch + 1)]
    for ty in range(ny):
        for tx in range(nx):
            oy, ox = ty * step, tx * step
            errs = []
            for py, px in cands:
                e = 0.0
                for dy in range(patch):
                    row = src[oy + dy]
                    for dx in range(patch):
                        s = row[ox + dx]
                        if s is not None:
                            e += _tsd(ex[s[0]][s[1]], ex[py + dy][px + dx], rgb)
                errs.append((e, (py, px)))
            py, px = _ts_pick(errs, tol, rng)

            def cost(dy, dx):
                s = src[oy + dy][ox + dx]
                return _tsd(ex[s[0]][s[1]], ex[py + dy][px + dx], rgb)
            keep = [[False] * patch for _ in range(patch)]
            for vertical, has in ((True, tx > 0), (False, ty > 0)):
                if not has:
                    continue
                # dynamic programming along the seam: `patch` steps across `overlap` cells
                E = [[cost(i, j) if vertical else cost(j, i) for j in range(overlap)] for i in range(patch)]
                D = [E[0][:]]
                for i in range(1, patch):
                    D.append([E[i][j] + min(D[i - 1][k] for k in range(max(0, j - 1), min(overlap, j + 2)))
                              for j in range(overlap)])
                j = min(range(overlap), key=lambda k: (D[-1][k], k))
                path = [0] * patch
                for i in range(patch - 1, -1, -1):
                    path[i] = j
                    if i:
                        j = min(range(max(0, j - 1), min(overlap, j + 2)), key=lambda k: (D[i - 1][k], k))
                seams.append(sum(E[i][path[i]] for i in range(patch)))
                for i in range(patch):
                    for j in range(path[i]):
                        if vertical:
                            keep[i][j] = True
                        else:
                            keep[j][i] = True
            for dy in range(patch):
                for dx in range(patch):
                    if not keep[dy][dx] or src[oy + dy][ox + dx] is None:
                        src[oy + dy][ox + dx] = (py + dy, px + dx)
    src = [r[:w] for r in src[:h]]
    out = [[ex[s[0]][s[1]] for s in r] for r in src]
    return out, src, seams


def texsynth_efros(ex, w, h, seed=0, n=2, tol=0.1, rgb=False):
    """Efros-Leung non-parametric sampling in scanline order: each cell copies the exemplar
    cell whose causal neighbourhood (rows above within n, cells to the left within n) best
    matches what is already placed, picked at random among matches within tol of the best."""
    EH, EW = len(ex), len(ex[0])
    rng = Rng(seed, "texsynth-efros")
    nb = [(dy, dx) for dy in range(-n, 1) for dx in range(-n, n + 1) if dy < 0 or dx < 0]
    cands = [(y, x) for y in range(n, EH) for x in range(n, EW - n)]
    if not cands:
        raise ValueError("exemplar too small for neighbourhood n")
    src = [[None] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            known = [(dy, dx, src[y + dy][x + dx]) for dy, dx in nb if 0 <= y + dy and 0 <= x + dx < w]
            errs = []
            for cy, cx in cands:
                e = 0.0
                for dy, dx, s in known:
                    e += _tsd(ex[s[0]][s[1]], ex[cy + dy][cx + dx], rgb)
                errs.append((e, (cy, cx)))
            src[y][x] = _ts_pick(errs, tol, rng)
    return [[ex[s[0]][s[1]] for s in r] for r in src], src


def texsynth_stats(ex, out, src=None, k=3, ktol=0.0, rgb=False, seed=0):
    """Independent checks: every cell equals the exemplar at its recorded source and uses only
    exemplar values (rule breaks otherwise); share of output k x k windows found in the exemplar
    (within ktol mean per-cell distance), against the same cells shuffled as a baseline."""
    EH, EW, H, W = len(ex), len(ex[0]), len(out), len(out[0])
    breaks = []
    if src is not None:
        for y in range(H):
            for x in range(W):
                s = src[y][x]
                if not (0 <= s[0] < EH and 0 <= s[1] < EW) or ex[s[0]][s[1]] != out[y][x]:
                    breaks.append(f"cell {x},{y} differs from its source {s}")
    palette = {c for r in ex for c in r}
    foreign = sum(1 for r in out for c in r if c not in palette)
    if foreign:
        breaks.append(f"{foreign} cells not in the exemplar palette")
    exw = [[ex[y + i][x + j] for i in range(k) for j in range(k)]
           for y in range(EH - k + 1) for x in range(EW - k + 1)]
    exset = {tuple(v) for v in exw}

    def match(g):
        hit = tot = 0
        for y in range(len(g) - k + 1):
            for x in range(len(g[0]) - k + 1):
                v = [g[y + i][x + j] for i in range(k) for j in range(k)]
                tot += 1
                if tuple(v) in exset or (ktol > 0 and min(
                        sum(_tsd(a, b, rgb) for a, b in zip(v, e)) / (k * k) for e in exw) <= ktol):
                    hit += 1
        return hit / tot if tot else 0.0
    flat = Rng(seed, "texsynth-baseline").shuffle([c for r in out for c in r])
    base = [flat[i * W:(i + 1) * W] for i in range(H)]
    return {"rule_breaks": breaks, "window": k, "window_match": round(match(out), 4),
            "baseline_match": round(match(base), 4)}


def texsynth(ex, w=48, h=24, seed=0, method="quilt", patch=5, overlap=2, n=2, tol=0.1, rgb=False):
    if w < 1 or h < 1:
        raise ValueError("need width and height >= 1")
    if method == "quilt":
        out, src, seams = texsynth_quilt(ex, w, h, seed, patch, overlap, tol, rgb)
    else:
        (out, src), seams = texsynth_efros(ex, w, h, seed, n, tol, rgb), []
    return {"out": out, "src": src, "seams": seams}


def texsynth_range(ex, seeds, w=48, h=24, method="quilt", k=3, rgb=False, **kw):
    q = lambda v, f: sorted(v)[int(f * (len(v) - 1))] if v else 0
    outs, wm, bm, seam, breaks = set(), [], [], [], 0
    for s in range(1, seeds + 1):
        r = texsynth(ex, w, h, s, method, rgb=rgb, **kw)
        st = texsynth_stats(ex, r["out"], r["src"], k, rgb=rgb, seed=s)
        breaks += len(st["rule_breaks"])
        outs.add(json.dumps(r["out"]))
        wm.append(st["window_match"])
        bm.append(st["baseline_match"])
        if r["seams"]:
            seam.append(sum(r["seams"]) / len(r["seams"]))
    return {"seeds": seeds, "method": method, "rule_breaks": breaks, "distinct": len(outs),
            "window_match_p50": q(wm, 0.5), "window_match_min": min(wm),
            "baseline_match_p50": q(bm, 0.5),
            "seam_err_mean_p50": round(q(seam, 0.5), 4) if seam else None,
            "seam_err_mean_max": round(max(seam), 4) if seam else None}


def texsynth_emit(out, rgb, path):
    if not rgb:
        text = "\n".join("".join(r) for r in out)
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        else:
            print(text)
        return
    if not path:
        raise ValueError("an RGB exemplar needs --out file.ppm or file.png")
    H, W = len(out), len(out[0])
    if path.lower().endswith(".png"):
        write_png(path, W, H, [bytes(v for c in r for v in c) for r in out], rgb=True)
    else:
        with open(path, "wb") as f:
            f.write(b"P6\n%d %d\n255\n" % (W, H) + bytes(v for r in out for c in r for v in c))


# ---- verse: meter and rhyme constrained poems
# Lexicon rows "word stress rhyme pos". stress: per syllable 1 stressed, 0 unstressed, x a content
# monosyllable that may take either. rhyme: key of the last stressed vowel onward ("-" cannot end a rhymed line).
# pos letters: d determiner, a adjective, n noun, t transitive verb, i intransitive verb, p preposition, v adverb, c conjunction.
VERSE_LEXICON = """
the 0 - d|my 0 - d|her 0 - d|his 0 - d|our 0 - d|no 0 - d|that 0 - d|each 0 - d|and 0 - c
cold x old a|pale x ale a|wild x ild a|lost x ost a|lone x one a|old x old a|dark x ark a|deep x eep a
bright x ight a|white x ight a|gray x ay a|red x ed a|slow x ow a|proud x oud a|still x ill av
silver 10 - a|golden 10 - a|silent 10 - a|ancient 10 - a|gentle 10 - a|bitter 10 - a|hidden 10 - a
quiet 10 - a|broken 10 - a|distant 10 - a|hollow 10 - a|weary 10 - a|restless 10 - a|endless 10 - a
crimson 10 - a|frozen 10 - a|sleepless 10 - a|forgotten 010 - a|eternal 010 - a|unbroken 010 - a
enchanted 010 - a|forsaken 010 - a
night x ight n|light x ight n|flight x ight n|sight x ight n|day x ay n|way x ay n|clay x ay n|bay x ay n
sea x ee n|tree x ee n|key x ee n|rain x ain n|chain x ain n|plain x ain n|grain x ain n
shore x ore n|door x ore n|floor x ore n|core x ore n|stone x one n|bone x one n|throne x one n
fire x ire n|spire x ire n|pyre x ire n|desire 01 ire n|snow x ow n|crow x ow n|glow x ow n
spark x ark n|lark x ark n|ark x ark n|bark x ark n|sleep x eep n|sheep x eep n|song x ong n|throng x ong n
hall x all n|wall x all n|moon x oon n|tune x oon n|dune x oon n|noon x oon n|lagoon 01 oon n
heart x art n|art x art n|dream x eam n|stream x eam n|beam x eam n|star x ar n|scar x ar n
sky x y n|eye x y n|tide x ide n|bride x ide n|pride x ide n|side x ide n|hill x ill n|will x ill n|chill x ill n
river 10 - n|shadow 10 - n|ember 10 - n|lantern 10 - n|forest 10 - n|garden 10 - n|mountain 10 - n
willow 10 - n|raven 10 - n|harbor 10 - n|valley 10 - n|meadow 10 - n|candle 10 - n|thunder 10 - n
sorrow 10 - n|ocean 10 - n|kingdom 10 - n|tower 10 - n|dragon 10 - n|morning 10 - n|maiden 10 - n
sparrow 10 - n|castle 10 - n|winter 10 - n|summer 10 - n|autumn 10 - n|silence 10 - n
horizon 010 - n|memory 100 - n|wanderer 100 - n
holds x - t|keeps x - t|finds x - t|breaks x - t|wakes x - t|guards x - t|hides x - t|binds x - t
haunts x - t|gathers 10 - t|follows 10 - t|carries 10 - t|shelters 10 - t|swallows 10 - t
remembers 010 - t|forgets 01 - t|devours 01 - t|beholds 01 - t|embraces 010 - t
burns x urns ti|calls x alls ti|sleeps x eeps i|weeps x eeps i|creeps x eeps i|falls x alls i|crawls x alls i
remains 01 ains i|complains 01 ains i|grows x ows i|flows x ows i|glows x ows i|goes x ows i
sings x ings i|rings x ings i|clings x ings i|fades x ades i|wades x ades i|waits x aits i
dreams x eams i|gleams x eams i|streams x eams i|returns 01 urns i|yearns x urns i|turns x urns i
departs 01 arts i|starts x arts i|parts x arts i|sighs x ies i|dies x ies i|flies x ies i|cries x ies i
wanders 10 - i|whispers 10 - i|trembles 10 - i|lingers 10 - i
in 0 - p|through 0 - p|by 0 - p|from 0 - p|on 0 - p|with 0 - p|to 0 - p|beneath 01 - p|above 01 - p
across 01 - p|between 01 - p|among 01 - p|upon 01 - p|along 01 - p|within 01 - p|beyond 01 - p
against 01 - p|under 10 - p|over 10 - p
alone 01 one v|below 01 ow v|before 01 ore v|evermore 101 ore v|tonight 01 ight v|away 01 ay v
today 01 ay v|astray 01 ay v|apart 01 art v|afar 01 ar v|aglow 01 ow v|asleep 01 eep v|ashore 01 ore v
aside 01 ide v|high x y v|forever 010 - v|slowly 10 - v|softly 10 - v
"""

VERSE_TEMPLATES = ["dantdan", "dntdan", "danipdn", "pdandni", "dnipdan", "cdaniv", "antdn", "daniv",
                   "dntdn", "anipdn", "dantdn", "cdnipdn", "dan", "ani", "dni", "dnipdn"]

VERSE_FORMS = {
    "couplet": {"scheme": "AABB", "meter": ["01010101"] * 4},
    "quatrain": {"scheme": "ABAB", "meter": ["0101010101"] * 4},
    "trochaic": {"scheme": "AABB", "meter": ["1010101"] * 4},
    "limerick": {"scheme": "AABBA", "meter": ["01001001", "01001001", "01001", "01001", "01001001"]},
    "sonnet": {"scheme": "ABAB CDCD EFEF GG", "meter": ["0101010101"] * 14},
    "haiku": {"scheme": "XYZ", "syllables": [5, 7, 5]},
}


def verse_lexicon(rows=None):
    """Parse lexicon rows (string or list) into {word: {stress, rhyme, pos}}; reject bad or duplicate rows."""
    if rows is None:
        rows = VERSE_LEXICON
    if isinstance(rows, str):
        rows = [r for line in rows.splitlines() for r in line.split("|")]
    lex = {}
    for r in rows:
        r = str(r).strip()
        if not r:
            continue
        parts = r.split()
        if len(parts) != 4 or not parts[1] or set(parts[1]) - set("01x") or set(parts[3]) - set("dantipvc"):
            raise ValueError("bad lexicon row %r (want 'word stress rhyme pos')" % r)
        w = parts[0].lower()
        if w in lex:
            raise ValueError("word %r listed twice" % w)
        lex[w] = {"stress": parts[1], "rhyme": parts[2], "pos": parts[3]}
    return lex


def _verse_fits(stress, meter, at):
    if at + len(stress) > len(meter):
        return False
    return all(s == "x" or s == meter[at + i] for i, s in enumerate(stress))


def _verse_fams(lex):
    """Rhyme key -> set of words that can end a line (noun, intransitive verb, adverb)."""
    fams = {}
    for w, e in lex.items():
        if e["rhyme"] != "-" and set(e["pos"]) & set("niv"):
            fams.setdefault(e["rhyme"], set()).add(w)
    return fams


def verse_line(rng, lex, bypos, meter=None, syllables=None, rhyme=None, avoid_rhymes=(), used=(), need=1, budget=400, fams=None):
    """Fill one line: pick a template, then an end word that fits the line's tail (rhyme key, or a fresh key
    with `need` unused words), then fill the rest left to right by depth-first search so stress fits the
    meter (or the syllable count matches exactly)."""
    total = len(meter) if meter else syllables
    if fams is None:
        fams = _verse_fams(lex)

    def end_ok(w):
        if need == 0:
            return True
        k = lex[w]["rhyme"]
        if k == "-":
            return False
        if rhyme is not None:
            return k == rhyme
        return k not in avoid_rhymes and len(fams[k] - used) >= need

    def fits(st, at):
        if at < 0:
            return False
        return _verse_fits(st, meter, at) if meter else at + len(st) <= total

    def go(t, i, at, end, words, count):
        count[0] += 1
        if count[0] > budget:
            return None
        if i == len(t):
            return list(words) if at == end else None
        if end - at < len(t) - i:
            return None
        for w in rng.shuffle(bypos.get(t[i], ())):
            st = lex[w]["stress"]
            if w in words or (w in used and st != "0") or not fits(st, at):
                continue
            words.append(w)
            r = go(t, i + 1, at + len(st), end, words, count)
            words.pop()
            if r:
                return r
        return None

    for t in rng.shuffle(VERSE_TEMPLATES):
        ends = [w for w in bypos.get(t[-1], ()) if w not in used and end_ok(w)
                and fits(lex[w]["stress"], total - len(lex[w]["stress"]))]
        for e in rng.shuffle(ends)[:6]:
            r = go(t[:-1], 0, 0, total - len(lex[e]["stress"]), [e], [0])
            if r:
                return r[1:] + [e], t
    return None, None


def verse(seed, form="quatrain", lexicon=None, scheme=None, meter=None, tries=40):
    """A poem per seed: lines in the form's meter, end words rhyming by the scheme (same letter, same key;
    different letters, different keys; no end word repeats). Haiku counts syllables and does not rhyme."""
    lex = verse_lexicon(lexicon)
    if form not in VERSE_FORMS:
        raise ValueError("unknown form %r (have %s)" % (form, ", ".join(sorted(VERSE_FORMS))))
    f = dict(VERSE_FORMS[form])
    if scheme:
        if set(scheme) - set("ABCDEFGHIJKLMNOPQRSTUVWXYZ "):
            raise ValueError("--scheme takes capital letters and spaces")
        f = {"scheme": scheme.strip(), "meter": [meter or "0101010101"] * len(scheme.replace(" ", ""))}
    elif meter:
        f["meter"] = [meter] * len(f["scheme"].replace(" ", ""))
        f.pop("syllables", None)
    letters = f["scheme"].replace(" ", "")
    stanza_ends, k = set(), 0
    for ch in f["scheme"]:
        if ch == " ":
            stanza_ends.add(k - 1)
        else:
            k += 1
    bypos = {}
    for w in sorted(lex):
        for c in lex[w]["pos"]:
            bypos.setdefault(c, []).append(w)
    rhymed = "syllables" not in f
    fams = _verse_fams(lex)
    rng = Rng(seed, "verse", f["scheme"], "/".join(f.get("meter") or []))
    for attempt in range(tries):
        keys, used, lines = {}, set(), []
        for li, ch in enumerate(letters):
            need = (letters[li:].count(ch) if ch not in keys else 1) if rhymed else 0
            words, t = verse_line(rng, lex, bypos,
                                  meter=f["meter"][li] if rhymed else None,
                                  syllables=None if rhymed else f["syllables"][li],
                                  rhyme=keys.get(ch), avoid_rhymes=set(keys.values()), used=used, need=need, fams=fams)
            if not words:
                break
            if rhymed:
                keys.setdefault(ch, lex[words[-1]]["rhyme"])
            used.update(words)
            text = " ".join(words)
            text = text[0].upper() + text[1:] + ("." if li == len(letters) - 1 or li in stanza_ends else ",")
            lines.append({"text": text, "letter": ch, "template": t,
                          "stress": "".join(lex[w]["stress"] for w in words)})
        else:
            return {"seed": str(seed), "form": form, "scheme": f["scheme"], "meter": f.get("meter"),
                    "syllables": f.get("syllables"), "rhymes": keys, "lines": lines,
                    "stanza_ends": sorted(stanza_ends), "attempts": attempt + 1}
    raise ValueError("no %s found in %d tries; the lexicon may lack rhyme families or words for that meter" % (form, tries))


def _verse_words(text):
    return [w.strip(".,;:!?").lower() for w in text.split()]


def verse_stats(v, lexicon=None):
    """Independent re-scan of the printed text: every word in the lexicon, each line parses as a template,
    stress fits the meter (or syllables match), same letters rhyme, different letters do not, no end word repeats."""
    lex = verse_lexicon(lexicon)
    breaks, ends = [], {}
    letters = v["scheme"].replace(" ", "")
    if len(v["lines"]) != len(letters):
        breaks.append("line count %d != scheme %d" % (len(v["lines"]), len(letters)))
    for li, ln in enumerate(v["lines"][:len(letters)]):
        ws = _verse_words(ln["text"])
        miss = [w for w in ws if w not in lex]
        if miss:
            breaks.append("line %d unknown words %s" % (li + 1, miss))
            continue
        if not any(len(t) == len(ws) and all(c in lex[w]["pos"] for c, w in zip(t, ws)) for t in VERSE_TEMPLATES):
            breaks.append("line %d matches no template" % (li + 1))
        stress = "".join(lex[w]["stress"] for w in ws)
        if v.get("meter"):
            m = v["meter"][li]
            if len(stress) != len(m) or any(s != "x" and s != c for s, c in zip(stress, m)):
                breaks.append("line %d stress %s off meter %s" % (li + 1, stress, m))
            ends.setdefault(letters[li], []).append(ws[-1])
        elif len(stress) != v["syllables"][li]:
            breaks.append("line %d has %d syllables, want %d" % (li + 1, len(stress), v["syllables"][li]))
    keyof = {}
    for ch, ws in ends.items():
        ks = {lex[w]["rhyme"] for w in ws}
        if "-" in ks or len(ks) != 1:
            breaks.append("letter %s end words %s do not rhyme" % (ch, ws))
        if len(set(ws)) != len(ws):
            breaks.append("letter %s repeats an end word" % ch)
        keyof[ch] = lex[ws[0]]["rhyme"]
    if len(set(keyof.values())) != len(keyof):
        breaks.append("two scheme letters share a rhyme")
    content = [w for ln in v["lines"] for w in _verse_words(ln["text"]) if w in lex and lex[w]["stress"] != "0"]
    return {"form": v["form"], "lines": len(v["lines"]), "templates": len({ln["template"] for ln in v["lines"]}),
            "content_words": len(content), "repeated_content": len(content) - len(set(content)), "rule_breaks": breaks}


def verse_range(n, form="quatrain", lexicon=None):
    poems, fails = [], 0
    for s in range(1, n + 1):
        try:
            poems.append(verse(s, form, lexicon))
        except ValueError:
            fails += 1
    breaks = sum(len(verse_stats(p, lexicon)["rule_breaks"]) for p in poems)
    ends = [_verse_words(ln["text"])[-1] for p in poems for ln in p["lines"]]
    words = [w for p in poems for ln in p["lines"] for w in _verse_words(ln["text"])]
    return {"form": form, "poems": len(poems), "fails": fails, "rule_breaks": breaks,
            "distinct": len({tuple(ln["text"] for ln in p["lines"]) for p in poems}),
            "rhyme_families": len({k for p in poems for k in p["rhymes"].values()}),
            "templates": len({ln["template"] for p in poems for ln in p["lines"]}),
            "distinct_end_words": len(set(ends)), "vocab_used": len(set(words)),
            "attempts_max": max([p["attempts"] for p in poems] or [0])}


def verse_text(v):
    out = []
    for i, ln in enumerate(v["lines"]):
        out.append(ln["text"])
        if i in v["stanza_ends"]:
            out.append("")
    return out



# ---- nonogram

def nono_clue(line):
    """Run lengths of 1s in a 0/1 line; [] for an empty line."""
    out, run = [], 0
    for v in line:
        if v:
            run += 1
        elif run:
            out.append(run); run = 0
    if run:
        out.append(run)
    return out


def nono_clues(sol):
    h, w = len(sol), len(sol[0])
    return [nono_clue(r) for r in sol], [nono_clue([sol[y][x] for y in range(h)]) for x in range(w)]


def nono_line(clue, cells):
    """Exact line solver: every cell forced by all placements of `clue` consistent with `cells`
    (-1 unknown, 0 white, 1 black). Returns the refined list, or None on contradiction."""
    n, k = len(cells), len(clue)
    memo = {}

    def fits(i, j):
        e = i + clue[j]
        return e <= n and 0 not in cells[i:e] and (e == n or cells[e] != 1)

    def ok(i, j):
        key = (i, j)
        if key in memo:
            return memo[key]
        if j == k:
            r = all(c != 1 for c in cells[i:])
        elif i >= n:
            r = False
        else:
            r = cells[i] != 1 and ok(i + 1, j)
            if not r and fits(i, j):
                e = i + clue[j]
                r = ok(e + 1, j + 1) if e < n else (j + 1 == k)
        memo[key] = r
        return r

    if not ok(0, 0):
        return None
    can0, can1 = [False] * n, [False] * n
    seen = set()
    stack = [(0, 0)]
    while stack:
        i, j = stack.pop()
        if (i, j) in seen:
            continue
        seen.add((i, j))
        if j == k:
            for t in range(i, n):
                can0[t] = True
            continue
        if i >= n:
            continue
        if cells[i] != 1 and ok(i + 1, j):
            can0[i] = True
            stack.append((i + 1, j))
        if fits(i, j):
            e = i + clue[j]
            if (ok(e + 1, j + 1) if e < n else (j + 1 == k)):
                for t in range(i, e):
                    can1[t] = True
                if e < n:
                    can0[e] = True
                    stack.append((e + 1, j + 1))
    return [1 if (c1 and not c0) else 0 if (c0 and not c1) else -1 for c0, c1 in zip(can0, can1)]


def nono_propagate(rows, cols, grid):
    """Line solving to a fixed point. Returns (grid, sweeps); grid is None on contradiction."""
    h, w = len(rows), len(cols)
    g = [list(r) for r in grid]
    sweeps = 0
    dirty_r, dirty_c = set(range(h)), set(range(w))
    while dirty_r or dirty_c:
        sweeps += 1
        nc, nr = set(dirty_c), set()
        for y in sorted(dirty_r):
            new = nono_line(rows[y], g[y])
            if new is None:
                return None, sweeps
            for x in range(w):
                if new[x] != g[y][x]:
                    g[y][x] = new[x]; nc.add(x)
        for x in sorted(nc):
            col = [g[y][x] for y in range(h)]
            new = nono_line(cols[x], col)
            if new is None:
                return None, sweeps
            for y in range(h):
                if new[y] != col[y]:
                    g[y][x] = new[y]; nr.add(y)
        dirty_r, dirty_c = nr, set()
    return g, sweeps


def nono_count(rows, cols, cap=2, nodes=20000):
    """Count solutions up to `cap` by line propagation plus branching on the first unknown cell.
    Returns (count, first solution or None, complete) where complete is False if the node budget ran out."""
    h, w = len(rows), len(cols)

    def branch(g):
        for y in range(h):
            for x in range(w):
                if g[y][x] == -1:
                    out = []
                    for v in (1, 0):
                        g2 = [list(r) for r in g]
                        g2[y][x] = v
                        out.append(g2)
                    return out
        return []

    found, done = search_count([[-1] * w for _ in range(h)], lambda g: nono_propagate(rows, cols, g)[0], branch, cap, nodes)
    return len(found), (found[0] if found else None), done


def nono_picture(rng, w, h, fill, smooth, sym):
    g = [[1 if rng.unit() < fill else 0 for _ in range(w)] for _ in range(h)]
    for _ in range(smooth):
        ng = [[0] * w for _ in range(h)]
        for y in range(h):
            for x in range(w):
                s = sum(g[yy][xx] for yy in range(max(0, y - 1), min(h, y + 2)) for xx in range(max(0, x - 1), min(w, x + 2)))
                ng[y][x] = 1 if s >= 5 else 0
        g = ng
    if sym:
        for y in range(h):
            for x in range(w // 2):
                g[y][w - 1 - x] = g[y][x]
    return g


def nonogram(seed, w=15, h=15, fill=0.55, smooth=2, sym=False, tries=20, edits=40):
    """Picture -> clues, then repair: while line solving stalls, flip the picture at an undetermined cell.
    Kept only when line solving alone (no guessing) reaches the picture, which also makes it unique."""
    rng = Rng(seed, "nonogram")
    for t in range(tries):
        sol = nono_picture(rng, w, h, fill, smooth, sym)
        for e in range(edits + 1):
            rows, cols = nono_clues(sol)
            g, sweeps = nono_propagate(rows, cols, [[-1] * w for _ in range(h)])
            unk = [(x, y) for y in range(h) for x in range(w) if g[y][x] == -1]
            if not unk:
                return {"seed": str(seed), "width": w, "height": h, "rows": rows, "cols": cols,
                        "solution": ["".join("#" if v else "." for v in r) for r in sol],
                        "try": t, "edits": e, "sweeps": sweeps,
                        "fill": round(sum(map(sum, sol)) / float(w * h), 3)}
            x, y = rng.pick(unk)
            sol[y][x] ^= 1
            if sym:
                sol[y][w - 1 - x] = sol[y][x]
    return None


def nonogram_stats(puz):
    """Independent re-check: clues re-derived from the solution, solution count by branching search
    (cap 2), and line solving alone reaching the picture."""
    sol = [[1 if c == "#" else 0 for c in r] for r in puz["solution"]]
    breaks = []
    rows, cols = nono_clues(sol)
    if rows != puz["rows"] or cols != puz["cols"]:
        breaks.append("clues do not match the solution")
    n, first, done = nono_count(puz["rows"], puz["cols"], 2)
    if not done:
        breaks.append("search budget ran out")
    elif n != 1:
        breaks.append("solutions=%d" % n)
    elif first != sol:
        breaks.append("search found a different picture")
    g, sweeps = nono_propagate(puz["rows"], puz["cols"], [[-1] * len(cols) for _ in rows])
    line = g is not None and not any(-1 in r for r in g)
    if not line:
        breaks.append("not line-solvable")
    return {"solutions": n, "line_solvable": line, "sweeps": sweeps, "rule_breaks": breaks}


def nonogram_text(puz):
    rs = [" ".join(map(str, r)) or "0" for r in puz["rows"]]
    cs = [c or [0] for c in puz["cols"]]
    pad = max(len(s) for s in rs)
    depth = max(len(c) for c in cs)
    out = []
    for d in range(depth):
        line = []
        for c in cs:
            k = d - (depth - len(c))
            line.append("%3s" % (c[k] if k >= 0 else ""))
        out.append(" " * pad + " |" + "".join(line))
    out.append("-" * (pad + 2 + 3 * len(cs)))
    for s, r in zip(rs, puz["solution"]):
        out.append(s.rjust(pad) + " |" + "".join("  " + ch for ch in r))
    return "\n".join(out)


def nonogram_range(n, w, h, fill, smooth, sym, tries, edits):
    br, made, distinct, ed, sw, fl = 0, 0, set(), [], [], []
    for sd in range(1, n + 1):
        puz = nonogram(sd, w, h, fill, smooth, sym, tries, edits)
        if puz is None:
            continue
        made += 1
        br += len(nonogram_stats(puz)["rule_breaks"])
        distinct.add(tuple(puz["solution"]))
        ed.append(puz["edits"]); sw.append(puz["sweeps"]); fl.append(puz["fill"])

    def p50(v):
        return sorted(v)[len(v) // 2] if v else None
    return {"seeds": n, "made": made, "rule_breaks": br, "distinct": len(distinct),
            "edits_p50": p50(ed), "edits_max": max(ed) if ed else None,
            "sweeps_p50": p50(sw), "sweeps_max": max(sw) if sw else None, "fill_p50": p50(fl)}


# ---- kakuro

def search_count(start, propagate, branch, cap=2, nodes=20000):
    """Shared propagate-and-branch solution counter (nonogram and kakuro). `propagate(state)` returns a
    refined state or None on contradiction; `branch(state)` returns the child states, or [] when solved.
    Returns (solutions found, up to cap, complete) where complete is False if the node budget ran out."""
    found, left = [], [nodes]

    def rec(s):
        if len(found) >= cap or left[0] <= 0:
            return
        left[0] -= 1
        s = propagate(s)
        if s is None:
            return
        kids = branch(s)
        if not kids:
            found.append(s)
            return
        for k in kids:
            rec(k)

    rec(start)
    return found, left[0] > 0 or len(found) >= cap


KAKU_COMBOS = {}


def kaku_combos(n, total):
    """Bitmasks (bit d = digit d) of every set of n distinct digits 1-9 summing to total."""
    key = (n, total)
    if key not in KAKU_COMBOS:
        out = []
        for m in range(1 << 10):
            if m & 1 or bin(m).count("1") != n:
                continue
            if sum(d for d in range(1, 10) if m >> d & 1) == total:
                out.append(m)
        KAKU_COMBOS[key] = out
    return KAKU_COMBOS[key]


def kaku_runs(grid):
    """Runs of white cells ('.') across and down: list of (dir, clue cell, [cells]). Clue cell is the black
    cell before the run."""
    h, w = len(grid), len(grid[0])
    runs = []
    for y in range(h):
        x = 0
        while x < w:
            if grid[y][x] == "." and (x == 0 or grid[y][x - 1] != "."):
                cells = []
                while x < w and grid[y][x] == ".":
                    cells.append((x, y)); x += 1
                runs.append(("a", (cells[0][0] - 1, y), cells))
            else:
                x += 1
    for x in range(w):
        y = 0
        while y < h:
            if grid[y][x] == "." and (y == 0 or grid[y - 1][x] != "."):
                cells = []
                while y < h and grid[y][x] == ".":
                    cells.append((x, y)); y += 1
                runs.append(("d", (x, cells[0][1] - 1), cells))
            else:
                y += 1
    return runs


def kaku_layout(rng, w, h, white, sym):
    """Black/white mask: row 0 and column 0 black, interior white with probability `white`, then cells in
    runs of 1 blackened and runs over 9 split until stable; the largest white region is kept."""
    g = [["#"] * w for _ in range(h)]
    for y in range(1, h):
        for x in range(1, w):
            if rng.unit() < white:
                g[y][x] = "."
    if sym:
        for y in range(1, h):
            for x in range(1, w):
                yy, xx = h - y, w - x
                if 1 <= yy < h and 1 <= xx < w:
                    g[yy][xx] = g[y][x]
    return kaku_clean(g)


def kaku_clean(g):
    """Blacken cells in runs of 1, split runs over 9, keep the largest white region; repeat until stable."""
    h, w = len(g), len(g[0])
    changed = True
    while changed:
        changed = False
        for _, _, cells in kaku_runs(g):
            if len(cells) == 1:
                x, y = cells[0]
                g[y][x] = "#"; changed = True
            elif len(cells) > 9:
                x, y = cells[len(cells) // 2]
                g[y][x] = "#"; changed = True
        if not changed:
            comps, seen = [], set()
            for y in range(h):
                for x in range(w):
                    if g[y][x] == "." and (x, y) not in seen:
                        comp, st = [], [(x, y)]
                        seen.add((x, y))
                        while st:
                            cx, cy = st.pop(); comp.append((cx, cy))
                            for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                                if 0 <= nx < w and 0 <= ny < h and g[ny][nx] == "." and (nx, ny) not in seen:
                                    seen.add((nx, ny)); st.append((nx, ny))
                        comps.append(comp)
            comps.sort(key=len, reverse=True)
            for comp in comps[1:]:
                for x, y in comp:
                    g[y][x] = "#"
                changed = True
    return g


def kaku_fill(rng, grid, runs, nodes=20000):
    """Random digits 1-9 with no repeat in any run, by backtracking in reading order."""
    cells = [(x, y) for y in range(len(grid)) for x in range(len(grid[0])) if grid[y][x] == "."]
    of = {}
    for i, (_, _, cs) in enumerate(runs):
        for c in cs:
            of.setdefault(c, []).append(i)
    used = [set() for _ in runs]
    val, left = {}, [nodes]

    def rec(i):
        if i == len(cells):
            return True
        left[0] -= 1
        if left[0] <= 0:
            return False
        c = cells[i]
        for d in rng.shuffle(range(1, 10)):
            if all(d not in used[r] for r in of[c]):
                val[c] = d
                for r in of[c]:
                    used[r].add(d)
                if rec(i + 1):
                    return True
                for r in of[c]:
                    used[r].discard(d)
        return False

    return val if rec(0) else None


def kaku_count(grid, clues, cap=2, nodes=20000):
    sols, done = kaku_solve(grid, clues, cap, nodes)
    return len(sols), (sols[0] if sols else None), done


def kaku_solve(grid, clues, cap=2, nodes=20000):
    """Count digit fillings of `grid` meeting run sums `clues` ({(dir, clue cell): sum}) up to `cap`.
    Propagation: each run keeps the digit sets (from kaku_combos) still possible for its cells, a fixed
    digit is struck from the rest of its run; branching on the cell with fewest candidates."""
    runs = [(cs, clues[(d, k)]) for d, k, cs in kaku_runs(grid)]
    cells = sorted({c for cs, _ in runs for c in cs}, key=lambda c: (c[1], c[0]))
    of = {c: [] for c in cells}
    for i, (cs, _) in enumerate(runs):
        for c in cs:
            of[c].append(i)
    full = 0b1111111110

    def prop(dom):
        dom = dict(dom)
        queue = list(range(len(runs)))
        inq = set(queue)
        while queue:
            i = queue.pop(); inq.discard(i)
            cs, total = runs[i]
            ds = [dom[c] for c in cs]
            fixed = 0
            for m in ds:
                if m & (m - 1) == 0:
                    if fixed & m:
                        return None
                    fixed |= m
            union = 0
            for combo in kaku_combos(len(cs), total):
                if combo & fixed != fixed:
                    continue
                if all(m & combo for m in ds):
                    # Hall check: the cells' joint candidates within combo must cover combo
                    cov = 0
                    for m in ds:
                        cov |= m & combo
                    if cov == combo:
                        union |= combo
            if not union:
                return None
            for c, m in zip(cs, ds):
                nm = m & union
                if m & (m - 1):
                    nm &= ~fixed
                if nm != m:
                    if not nm:
                        return None
                    dom[c] = nm
                    for j in of[c]:
                        if j not in inq:
                            queue.append(j); inq.add(j)
        return dom

    def branch(dom):
        best = None
        for c in cells:
            m = dom[c]
            if m & (m - 1):
                k = bin(m).count("1")
                if best is None or k < best[0]:
                    best = (k, c)
        if best is None:
            return []
        c = best[1]
        out = []
        for d in range(1, 10):
            if dom[c] >> d & 1:
                nd = dict(dom); nd[c] = 1 << d
                out.append(nd)
        return out

    found, done = search_count({c: full for c in cells}, prop, branch, cap, nodes)
    return [{c: m.bit_length() - 1 for c, m in f.items()} for f in found], done


def _kaku_white(g):
    return sum(r.count(".") for r in g)


def kaku_pack(grid, val):
    rows = []
    for y, r in enumerate(grid):
        rows.append("".join(str(val[(x, y)]) if ch == "." else "#" for x, ch in enumerate(r)))
    return rows


def kaku_clues_of(grid, val):
    return {(d, k): sum(val[c] for c in cs) for d, k, cs in kaku_runs(grid)}


def kakuro(seed, w=9, h=9, white=0.75, sym=False, tries=20, edits=60, nodes=3000, min_white=0.35, loss=2):
    """Layout -> digits -> run sums. While the sums allow a second filling: when the fillings differ in at most
    4 cells (a 2x2 swap that digit changes only move around), blacken the differing cell that costs the fewest
    white cells after cleanup (at most `loss`); otherwise re-pick the digit of one differing cell (any digit not
    already in its runs). Layouts under `min_white` of the interior are redrawn (up to 50 times) and no
    blackening may take the puzzle below it, so small puzzles no longer win just by settling first. A layout
    that will not settle in `edits` repairs is dropped. Kept only when the search finds exactly one filling."""
    rng = Rng(seed, "kakuro")
    floor = min_white * (w - 1) * (h - 1)
    for t in range(tries):  # `nodes` caps each uniqueness search; a layout that needs more is dropped
        g = None
        for _ in range(50):
            cand = kaku_layout(rng, w, h, white, sym)
            if g is None or _kaku_white(cand) > _kaku_white(g):
                g = cand
            if _kaku_white(g) >= floor:
                break
        runs = kaku_runs(g)
        if not runs:
            continue
        val = kaku_fill(rng, g, runs)
        if val is None:
            continue
        for e in range(edits + 1):
            runs = kaku_runs(g)
            of = {}
            for _, _, cs in runs:
                for c in cs:
                    of.setdefault(c, []).append(cs)
            clues = kaku_clues_of(g, val)
            sols, done = kaku_solve(g, clues, 2, nodes)
            if not done:
                break
            if len(sols) == 1:
                return {"seed": str(seed), "width": w, "height": h,
                        "clues": [{"dir": d, "x": k[0], "y": k[1], "sum": clues[(d, k)], "len": len(cs)}
                                  for d, k, cs in runs],
                        "solution": kaku_pack(g, val), "try": t, "edits": e,
                        "white": len(val)}
            diff = [c for c in sorted(val, key=lambda c: (c[1], c[0])) if sols[1][c] != sols[0][c]]
            if len(diff) <= 4 and not sym:
                best = None
                for c in diff:
                    g2 = [r[:] for r in g]
                    g2[c[1]][c[0]] = "#"
                    g2 = kaku_clean(g2)
                    lost = len(val) - _kaku_white(g2)
                    if best is None or lost < best[0]:
                        best = (lost, g2)
                if best[0] <= loss and len(val) - best[0] >= floor:
                    g = best[1]
                    val = {k: v for k, v in val.items() if g[k[1]][k[0]] == "."}
                    continue
            c = rng.pick(diff)
            taken = {val[o] for cs in of[c] for o in cs if o != c}
            opts = [d for d in range(1, 10) if d not in taken and d != val[c]]
            if opts:
                # prefer the digit leaving its runs' new sums with the fewest digit sets (rarer sums pin cells)
                def combos(d):
                    return sum(len(kaku_combos(len(cs), sum(val[o] for o in cs if o != c) + d)) for cs in of[c])
                best = min(combos(d) for d in opts)
                val[c] = rng.pick([d for d in opts if combos(d) == best])
    return None


def kakuro_stats(puz):
    """Independent re-check: digits 1-9, no repeat in a run, every run at least 2 long, clue sums match the
    solution, and the solution count by search (cap 2) is 1 and finds the same digits."""
    g = [["." if ch != "#" else "#" for ch in r] for r in puz["solution"]]
    val = {(x, y): int(ch) for y, r in enumerate(puz["solution"]) for x, ch in enumerate(r) if ch != "#"}
    breaks = []
    if any(not 1 <= v <= 9 for v in val.values()):
        breaks.append("digit outside 1-9")
    runs = kaku_runs(g)
    for d, k, cs in runs:
        ds = [val[c] for c in cs]
        if len(cs) < 2:
            breaks.append("run of 1 at %s" % (k,))
        if len(set(ds)) != len(ds):
            breaks.append("repeat in run at %s %s" % (d, k))
    clues = {(c["dir"], (c["x"], c["y"])): c["sum"] for c in puz["clues"]}
    if clues != kaku_clues_of(g, val):
        breaks.append("clues do not match the solution")
        clues = {(d, k): clues.get((d, k), 0) for d, k, _ in runs}
    sols, done = kaku_solve(g, clues, 2)
    if not done:
        breaks.append("search budget ran out")
    elif len(sols) != 1:
        breaks.append("solutions=%d" % len(sols))
    elif sols[0] != val:
        breaks.append("search found a different filling")
    return {"solutions": len(sols), "runs": len(runs), "rule_breaks": breaks}


def kakuro_text(puz, blank=False):
    """Grid of 6-wide cells: clue cells 'down/across', white cells the digit (or '.' with blank)."""
    a = {(c["x"], c["y"]): c["sum"] for c in puz["clues"] if c["dir"] == "a"}
    d = {(c["x"], c["y"]): c["sum"] for c in puz["clues"] if c["dir"] == "d"}
    out = []
    for y, r in enumerate(puz["solution"]):
        line = []
        for x, ch in enumerate(r):
            if ch == "#":
                if (x, y) in a or (x, y) in d:
                    line.append(("%s/%s" % (d.get((x, y), ""), a.get((x, y), ""))).center(6))
                else:
                    line.append(" #### ")
            else:
                line.append(("." if blank else ch).center(6))
        out.append("".join(line).rstrip())
    return "\n".join(out)


def kakuro_range(n, w, h, white, sym, tries, edits, min_white=0.35):
    br, made, distinct, ed, wh, rn = 0, 0, set(), [], [], []
    for sd in range(1, n + 1):
        puz = kakuro(sd, w, h, white, sym, tries, edits, min_white=min_white)
        if puz is None:
            continue
        made += 1
        st = kakuro_stats(puz)
        br += len(st["rule_breaks"])
        distinct.add(tuple(puz["solution"]))
        ed.append(puz["edits"]); wh.append(puz["white"]); rn.append(st["runs"])

    def p50(v):
        return sorted(v)[len(v) // 2] if v else None
    return {"seeds": n, "made": made, "rule_breaks": br, "distinct": len(distinct),
            "edits_p50": p50(ed), "edits_max": max(ed) if ed else None,
            "white_p50": p50(wh), "runs_p50": p50(rn)}



# ---- slitherlink

def slither_geom(w, h):
    """Edges of a w x h cell grid: horizontal (x, y) for y 0..h, then vertical. Returns (n edges, cell -> 4 edge
    ids, vertex -> edge ids, edge -> its two vertices)."""
    hid = lambda x, y: y * w + x
    vid = lambda x, y: (h + 1) * w + y * (w + 1) + x
    n = (h + 1) * w + h * (w + 1)
    cell = {(x, y): (hid(x, y), hid(x, y + 1), vid(x, y), vid(x + 1, y)) for y in range(h) for x in range(w)}
    ends = [None] * n
    for y in range(h + 1):
        for x in range(w):
            ends[hid(x, y)] = ((x, y), (x + 1, y))
    for y in range(h):
        for x in range(w + 1):
            ends[vid(x, y)] = ((x, y), (x, y + 1))
    vert = {}
    for e, (a, b) in enumerate(ends):
        vert.setdefault(a, []).append(e)
        vert.setdefault(b, []).append(e)
    return n, cell, vert, ends


def slither_loop_edges(inside, w, h):
    """Edge ids on the boundary of a cell set."""
    n, cell, _, _ = slither_geom(w, h)
    on = [0] * n
    for c in inside:
        for e in cell[c]:
            on[e] ^= 1
    return on


def slither_region(rng, w, h, fill):
    """Grow a cell region from one seed cell; a cell joins only if the outside stays 4-connected to the border
    and no 2x2 block becomes a diagonal checkerboard, so the boundary is one simple loop."""
    inside = {(rng.below(w), rng.below(h))}
    target = max(1, int(round(fill * w * h)))

    def ok(c):
        s = inside | {c}
        cx, cy = c
        for dx in (-1, 0):
            for dy in (-1, 0):
                q = [(cx + dx + i, cy + dy + j) in s for j in (0, 1) for i in (0, 1)]
                if q == [True, False, False, True] or q == [False, True, True, False]:
                    return False
        seen, todo = set(), [(x, y) for x in range(-1, w + 1) for y in (-1, h)] + [(x, y) for y in range(h) for x in (-1, w)]
        seen.update(todo)
        while todo:
            x, y = todo.pop()
            for nb in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if -1 <= nb[0] <= w and -1 <= nb[1] <= h and nb not in seen and nb not in s:
                    seen.add(nb); todo.append(nb)
        return len(seen) + len(s) == (w + 2) * (h + 2)

    stall = 0
    while len(inside) < target and stall < 4 * w * h:
        front = sorted({(x + dx, y + dy) for x, y in inside for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
                        if 0 <= x + dx < w and 0 <= y + dy < h and (x + dx, y + dy) not in inside})
        if not front:
            break
        c = front[rng.below(len(front))]
        if ok(c):
            inside.add(c)
        else:
            stall += 1
    return inside


def slither_propagate(geom, clues, s):
    """Cell counts, vertex degree 0 or 2, and the single-loop rule to a fixed point. None on contradiction."""
    n, cell, vert, ends = geom
    s = list(s)
    changed = True
    while changed:
        changed = False
        for c, k in clues.items():
            es = cell[c]
            on = sum(1 for e in es if s[e] == 1)
            unk = [e for e in es if s[e] < 0]
            if on > k or on + len(unk) < k:
                return None
            if unk and (on == k or on + len(unk) == k):
                v = 0 if on == k else 1
                for e in unk:
                    s[e] = v
                changed = True
        for v, es in vert.items():
            on = sum(1 for e in es if s[e] == 1)
            unk = [e for e in es if s[e] < 0]
            if on > 2 or (on == 1 and not unk):
                return None
            if unk and (on == 2 or (on == 0 and len(unk) == 1)):
                for e in unk:
                    s[e] = 0
                changed = True
            elif on == 1 and len(unk) == 1:
                s[unk[0]] = 1
                changed = True
        # loop rule: path components by union-find over on edges
        par = {}

        def f(a):
            while par.setdefault(a, a) != a:
                par[a] = par[par[a]]
                a = par[a]
            return a
        ons = [e for e in range(n) if s[e] == 1]
        for e in ons:
            a, b = ends[e]
            par[f(a)] = f(b)
        deg = {}
        for e in ons:
            for v in ends[e]:
                deg[v] = deg.get(v, 0) + 1
        comps = {}
        for v in deg:
            comps.setdefault(f(v), []).append(v)
        closed = [r for r, vs in comps.items() if all(deg[v] == 2 for v in vs)]
        if closed:
            if len(comps) > 1:
                return None
            if any(x < 0 for x in s):
                s = [0 if x < 0 else x for x in s]
                changed = True
            continue
        if len(comps) > 1:  # an edge joining the two ends of one path would close a loop while others remain
            for e in range(n):
                if s[e] < 0:
                    a, b = ends[e]
                    if a in deg and b in deg and f(a) == f(b):
                        s[e] = 0
                        changed = True
    if all(x >= 0 for x in s) and not any(s):
        return None
    return s


def slither_count(w, h, clues, cap=2, nodes=20000, stats=None):
    """Loop fillings of a slitherlink, up to cap, via search_count. Returns (solutions, complete)."""
    geom = slither_geom(w, h)
    n, _, vert, ends = geom
    calls = [0]

    def prop(s):
        calls[0] += 1
        return slither_propagate(geom, clues, s)

    def branch(s):
        unk = [e for e in range(n) if s[e] < 0]
        if not unk:
            return []
        pick = unk[0]
        for e in unk:  # extend a path end first
            if any(sum(1 for q in vert[v] if s[q] == 1) == 1 for v in ends[e]):
                pick = e
                break
        a, b = list(s), list(s)
        a[pick], b[pick] = 1, 0
        return [a, b]

    sols, done = search_count([-1] * n, prop, branch, cap, nodes)
    if stats is not None:
        stats["nodes"] = calls[0]
        root = slither_propagate(geom, clues, [-1] * n)
        stats["no_guess"] = root is not None and all(x >= 0 for x in root)
    return sols, done


def slither_clues_of(on, w, h):
    _, cell, _, _ = slither_geom(w, h)
    return {c: sum(on[e] for e in es) for c, es in cell.items()}


def slitherlink(seed, w=7, h=7, fill=0.5, tries=10, nodes=20000):
    """Grow a loop region, give every cell its count, then remove clues in random order while the search still
    finds exactly one loop. Grade from slither_grade."""
    rng = Rng(seed, "slitherlink")
    for t in range(tries):
        inside = slither_region(rng, w, h, fill)
        on = slither_loop_edges(inside, w, h)
        full = slither_clues_of(on, w, h)
        sols, done = slither_count(w, h, full, 2, nodes)
        if not done or len(sols) != 1:
            continue
        clues = dict(full)
        order = sorted(full)
        for i in range(len(order) - 1, 0, -1):
            j = rng.below(i + 1)
            order[i], order[j] = order[j], order[i]
        for c in order:
            k = clues.pop(c)
            sols, done = slither_count(w, h, clues, 2, nodes)
            if not done or len(sols) != 1:
                clues[c] = k
        st = {}
        slither_count(w, h, clues, 2, nodes, st)
        return {"seed": str(seed), "width": w, "height": h, "try": t,
                "clues": ["".join(str(clues[(x, y)]) if (x, y) in clues else "." for x in range(w)) for y in range(h)],
                "loop": on, "inside": len(inside), "givens": len(clues),
                "grade": slither_grade(st, w, h), "nodes": st["nodes"]}
    return None


def slither_grade(st, w, h):
    """easy: the rules alone solve it; medium: the search needs at most 4 nodes per cell; hard: more."""
    return "easy" if st["no_guess"] else "medium" if st["nodes"] <= 4 * w * h else "hard"


def slither_parse(rows):
    h, w = len(rows), len(rows[0]) if rows else 0
    if not h or any(len(r) != w for r in rows) or any(ch not in "0123." for r in rows for ch in r):
        raise ValueError("rows must be equal length, chars 0-3 or .")
    return w, h, {(x, y): int(ch) for y, r in enumerate(rows) for x, ch in enumerate(r) if ch != "."}


def slitherlink_stats(puz):
    """Re-check: the loop is one simple closed loop, every clue matches it, and the clues admit one loop."""
    w, h, clues = slither_parse(puz["clues"])
    n, cell, vert, ends = slither_geom(w, h)
    on = puz["loop"]
    br = []
    for c, k in clues.items():
        if sum(on[e] for e in cell[c]) != k:
            br.append("clue %s" % (c,))
    if any(sum(on[e] for e in es) not in (0, 2) for es in vert.values()):
        br.append("vertex degree")
    st = slither_propagate((n, cell, vert, ends), {}, on)
    if st is None:
        br.append("not one loop")
    sols, done = slither_count(w, h, clues, 2)
    if not done or len(sols) != 1:
        br.append("not unique")
    return {"rule_breaks": br}


def slitherlink_text(puz, blank=False):
    w, h, clues = slither_parse(puz["clues"])
    n, cell, _, _ = slither_geom(w, h)
    on = [0] * n if blank else puz["loop"]
    out = []
    for y in range(h + 1):
        out.append("+" + "+".join("--" if on[y * w + x] else "  " for x in range(w)) + "+")
        if y < h:
            vrow = ""
            for x in range(w + 1):
                vrow += "|" if on[(h + 1) * w + y * (w + 1) + x] else " "
                if x < w:
                    vrow += (str(clues[(x, y)]) if (x, y) in clues else " ") + " "
            out.append(vrow)
    return "\n".join(out)


def slitherlink_range(n, w, h, fill, tries):
    made, br, distinct, giv, grades, nd = 0, 0, set(), [], {}, []
    for sd in range(1, n + 1):
        puz = slitherlink(sd, w, h, fill, tries)
        if puz is None:
            continue
        made += 1
        br += len(slitherlink_stats(puz)["rule_breaks"])
        distinct.add(tuple(puz["loop"]))
        giv.append(puz["givens"]); nd.append(puz["nodes"])
        grades[puz["grade"]] = grades.get(puz["grade"], 0) + 1

    def p50(v):
        return sorted(v)[len(v) // 2] if v else None
    return {"seeds": n, "made": made, "rule_breaks": br, "distinct": len(distinct), "givens_p50": p50(giv),
            "givens_min": min(giv) if giv else None, "givens_max": max(giv) if giv else None,
            "grades": grades, "nodes_p50": p50(nd), "nodes_max": max(nd) if nd else None}


# ---- hashi (bridges)

def hashi_edges(isl):
    """Visible island pairs: each island to the nearest island right of it and below it. Returns (edges as index
    pairs, crossing pairs of edge ids). A horizontal and a vertical edge cross when their open spans meet."""
    pos = {p: i for i, p in enumerate(isl)}
    edges = []
    for i, (x, y) in enumerate(isl):
        for dx, dy in ((1, 0), (0, 1)):
            nx, ny = x + dx, y + dy
            while (nx, ny) not in pos and nx <= max(p[0] for p in isl) and ny <= max(p[1] for p in isl):
                nx, ny = nx + dx, ny + dy
            if (nx, ny) in pos:
                edges.append((i, pos[(nx, ny)]))
    cross = []
    for a, (i, j) in enumerate(edges):
        (x1, y1), (x2, y2) = isl[i], isl[j]
        if y1 != y2:
            continue
        for b, (k, l) in enumerate(edges):
            (u1, v1), (u2, v2) = isl[k], isl[l]
            if u1 == u2 and x1 < u1 < x2 and v1 < y1 < v2:
                cross.append((a, b))
    return edges, cross


def hashi_propagate(isl, need, edges, cross, s):
    """State: [lo, hi] per edge (0-2 bridges). Island sums, no crossing, and connectivity of the hi>0 graph. None
    on contradiction."""
    s = [list(r) for r in s]
    inc = [[] for _ in isl]
    for e, (i, j) in enumerate(edges):
        inc[i].append(e); inc[j].append(e)
    changed = True
    while changed:
        changed = False
        for a, b in cross:
            for p, q in ((a, b), (b, a)):
                if s[p][0] > 0 and s[q][1] > 0:
                    s[q][1] = 0
                    changed = True
        for i, es in enumerate(inc):
            lo, hi = sum(s[e][0] for e in es), sum(s[e][1] for e in es)
            if lo > need[i] or hi < need[i]:
                return None
            for e in es:
                nl = max(s[e][0], need[i] - (hi - s[e][1]))
                nh = min(s[e][1], need[i] - (lo - s[e][0]))
                if nl > nh:
                    return None
                if (nl, nh) != tuple(s[e]):
                    s[e] = [nl, nh]
                    changed = True
    seen, todo = {0}, [0]
    while todo:
        i = todo.pop()
        for e in inc[i]:
            if s[e][1] > 0:
                j = edges[e][0] + edges[e][1] - i
                if j not in seen:
                    seen.add(j); todo.append(j)
    if len(seen) < len(isl):
        return None
    return s


def hashi_count(isl, need, cap=2, nodes=20000, stats=None):
    """Bridge fillings of a hashi, up to cap, via search_count. Returns (solutions as bridge counts per edge, complete)."""
    edges, cross = hashi_edges(isl)
    calls = [0]

    def prop(s):
        calls[0] += 1
        return hashi_propagate(isl, need, edges, cross, s)

    def branch(s):
        for e, (lo, hi) in enumerate(s):
            if lo < hi:
                return [[r if k != e else [v, v] for k, r in enumerate(s)] for v in range(hi, lo - 1, -1)]
        return []

    sols, done = search_count([[0, 2] for _ in edges], prop, branch, cap, nodes)
    if stats is not None:
        stats["nodes"] = calls[0]
        root = hashi_propagate(isl, need, edges, cross, [[0, 2] for _ in edges])
        stats["no_guess"] = root is not None and all(lo == hi for lo, hi in root)
    return [[lo for lo, _ in x] for x in sols], done


def hashi_grow(rng, w, h, n):
    """Spanning network: from one island, repeatedly pick an island and a direction, walk 2+ cells over empty
    water (no bridge, no island beside the landing) and land a new island joined by 1 or 2 bridges."""
    isl = [(rng.below(w), rng.below(h))]
    br = {}
    used = set()  # cells under a bridge
    stall = 0
    while len(isl) < n and stall < 60 * n:
        stall += 1
        i = rng.below(len(isl))
        dx, dy = ((1, 0), (-1, 0), (0, 1), (0, -1))[rng.below(4)]
        d = 2 + rng.below(max(1, max(w, h) // 2))
        x, y = isl[i]
        path = [(x + dx * k, y + dy * k) for k in range(1, d)]
        nx, ny = x + dx * d, y + dy * d
        if not (0 <= nx < w and 0 <= ny < h) or (nx, ny) in used:
            continue
        if any(c in used or c in isl for c in path):
            continue
        if any((nx + a, ny + b) in isl for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1), (0, 0))):
            continue
        isl.append((nx, ny))
        used.update(path)
        br[(i, len(isl) - 1)] = 1 + rng.below(2)
    return isl, br


def hashi(seed, w=9, h=9, n=14, tries=30, nodes=20000):
    """Grow a bridge network, give each island its bridge total, keep the first try whose clues admit exactly
    one solution (all clues stay; uniqueness comes from the layout)."""
    rng = Rng(seed, "hashi")
    for t in range(tries):
        isl, br = hashi_grow(rng, w, h, n)
        if len(isl) < max(2, n * 3 // 4):
            continue
        order = sorted(range(len(isl)), key=lambda i: (isl[i][1], isl[i][0]))
        rank = {old: new for new, old in enumerate(order)}
        pts = [isl[i] for i in order]
        bridges = {tuple(sorted((rank[a], rank[b]))): k for (a, b), k in br.items()}
        need = [0] * len(pts)
        for (a, b), k in bridges.items():
            need[a] += k; need[b] += k
        st = {}
        sols, done = hashi_count(pts, need, 2, nodes, st)
        if not done or len(sols) != 1:
            continue
        edges, _ = hashi_edges(pts)
        return {"seed": str(seed), "width": w, "height": h, "try": t,
                "islands": [[x, y, need[i]] for i, (x, y) in enumerate(pts)],
                "bridges": [[edges[e][0], edges[e][1], k] for e, k in enumerate(sols[0]) if k],
                "grade": "easy" if st["no_guess"] else "medium" if st["nodes"] <= 2 * len(pts) else "hard",
                "nodes": st["nodes"]}
    return None


def hashi_parse(rows):
    h, w = len(rows), len(rows[0]) if rows else 0
    if not h or any(len(r) != w for r in rows) or any(ch not in "12345678." for r in rows for ch in r):
        raise ValueError("rows must be equal length, chars 1-8 or .")
    isl = [(x, y) for y, r in enumerate(rows) for x, ch in enumerate(r) if ch != "."]
    if not isl:
        raise ValueError("no islands")
    return w, h, isl, [int(rows[y][x]) for x, y in isl]


def hashi_stats(puz):
    """Re-check the stored bridges: island sums, visible pairs only, no crossing, connected, and uniqueness."""
    pts = [(x, y) for x, y, _ in puz["islands"]]
    need = [k for _, _, k in puz["islands"]]
    edges, cross = hashi_edges(pts)
    eid = {e: k for k, e in enumerate(edges)}
    v = [0] * len(edges)
    br = []
    for a, b, k in puz["bridges"]:
        if (a, b) not in eid or not 1 <= k <= 2:
            br.append("bad bridge %d-%d" % (a, b))
        else:
            v[eid[(a, b)]] = k
    if not br:
        if hashi_propagate(pts, need, edges, cross, [[k, k] for k in v]) is None:
            br.append("sums, crossing or connectivity")
        sols, done = hashi_count(pts, need, 2)
        if not done or len(sols) != 1:
            br.append("not unique")
    return {"rule_breaks": br}


def hashi_text(puz, blank=False):
    w, h = puz["width"], puz["height"]
    g = [["." for _ in range(w)] for _ in range(h)]
    for x, y, k in puz["islands"]:
        g[y][x] = str(k)
    if not blank:
        for a, b, k in puz["bridges"]:
            (x1, y1, _), (x2, y2, _) = puz["islands"][a], puz["islands"][b]
            ch = ("-" if k == 1 else "=") if y1 == y2 else ("|" if k == 1 else "H")
            for x in range(x1, x2 + 1):
                for y in range(y1, y2 + 1):
                    if g[y][x] == ".":
                        g[y][x] = ch
    return "\n".join("".join(r) for r in g)


def hashi_range(n, w, h, isl, tries):
    made, br, distinct, sizes, grades, nd = 0, 0, set(), [], {}, []
    for sd in range(1, n + 1):
        puz = hashi(sd, w, h, isl, tries)
        if puz is None:
            continue
        made += 1
        br += len(hashi_stats(puz)["rule_breaks"])
        distinct.add(json.dumps(puz["islands"]))
        sizes.append(len(puz["islands"])); nd.append(puz["nodes"])
        grades[puz["grade"]] = grades.get(puz["grade"], 0) + 1
    p50 = lambda v: sorted(v)[len(v) // 2] if v else None
    return {"seeds": n, "made": made, "rule_breaks": br, "distinct": len(distinct), "islands_p50": p50(sizes),
            "islands_min": min(sizes) if sizes else None, "grades": grades, "nodes_p50": p50(nd),
            "nodes_max": max(nd) if nd else None}


# --- star battle: regions grown from a star layout, repaired until the search finds one solution

def star_units(n, reg):
    """Rows, columns and regions as cell-index lists."""
    units = [[y * n + x for x in range(n)] for y in range(n)] + [[y * n + x for y in range(n)] for x in range(n)]
    by = {}
    for c, r in enumerate(reg):
        by.setdefault(r, []).append(c)
    return units + [by[r] for r in sorted(by)]


def star_nbrs(n):
    return [[yy * n + xx for yy in range(y - 1, y + 2) for xx in range(x - 1, x + 2)
             if (xx, yy) != (x, y) and 0 <= xx < n and 0 <= yy < n] for y in range(n) for x in range(n)]


def star_propagate(units, nb, s, st):
    """Cells -1 unknown, 0 empty, 1 star. Stars blank their 8 neighbours; a unit with s stars blanks the rest,
    a unit whose unknowns are exactly the stars it still needs fills them. None on contradiction."""
    st = list(st)
    changed = True
    while changed:
        changed = False
        for c, v in enumerate(st):
            if v == 1:
                for d in nb[c]:
                    if st[d] == 1:
                        return None
                    if st[d] == -1:
                        st[d] = 0; changed = True
        for u in units:
            stars = sum(1 for c in u if st[c] == 1)
            unk = [c for c in u if st[c] == -1]
            if stars > s or stars + len(unk) < s:
                return None
            if unk and stars == s:
                for c in unk:
                    st[c] = 0
                changed = True
            elif unk and stars + len(unk) == s:
                for c in unk:
                    st[c] = 1
                changed = True
    return st


def star_count(n, reg, s=1, cap=2, nodes=20000, stats=None):
    """Star placements of a star battle, up to cap, via search_count. Returns (solutions as star cell lists, complete)."""
    units, nb = star_units(n, reg), star_nbrs(n)
    calls = [0]

    def prop(st):
        calls[0] += 1
        return star_propagate(units, nb, s, st)

    def branch(st):
        best = None
        for u in units:
            unk = [c for c in u if st[c] == -1]
            if unk and (best is None or len(unk) < len(best)):
                best = unk
        if best is None:
            return []
        c = best[0]
        return [[1 if k == c else v for k, v in enumerate(st)], [0 if k == c else v for k, v in enumerate(st)]]

    sols, done = search_count([-1] * (n * n), prop, branch, cap, nodes)
    if stats is not None:
        stats["nodes"] = calls[0]
        root = star_propagate(units, nb, s, [-1] * (n * n))
        stats["no_guess"] = root is not None and -1 not in root
    return [[c for c, v in enumerate(x) if v == 1] for x in sols], done


def star_layout(rng, n, s):
    """s stars per row and column, none touching (diagonals too), by randomised row-by-row backtracking."""
    nb = star_nbrs(n)
    import itertools
    combos = [c for c in itertools.combinations(range(n), s) if all(b - a > 1 for a, b in zip(c, c[1:]))]
    cols, stars, left = [0] * n, set(), [4000]

    def rec(y):
        if y == n:
            return True
        left[0] -= 1
        if left[0] < 0:
            return False
        order = list(combos)
        for i in range(len(order) - 1, 0, -1):
            j = rng.below(i + 1); order[i], order[j] = order[j], order[i]
        for cb in order:
            cells = [y * n + x for x in cb]
            if any(cols[x] >= s for x in cb) or any(d in stars for c in cells for d in nb[c]):
                continue
            for x in cb:
                cols[x] += 1
            stars.update(cells)
            if rec(y + 1):
                return True
            for x in cb:
                cols[x] -= 1
            stars.difference_update(cells)
        return False

    return sorted(stars) if rec(0) else None


def _star_adj(n, c):
    x, y = c % n, c // n
    return [yy * n + xx for xx, yy in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)) if 0 <= xx < n and 0 <= yy < n]


def _star_connected(n, cells):
    cells = set(cells)
    if not cells:
        return True
    start = next(iter(cells))
    seen, todo = {start}, [start]
    while todo:
        c = todo.pop()
        for d in _star_adj(n, c):
            if d in cells and d not in seen:
                seen.add(d); todo.append(d)
    return len(seen) == len(cells)


def _star_chunk(n, reg, c, true):
    """Cells that leave c's region with c: c alone when the rest stays connected, else c plus every piece
    cut off from the piece holding the region's true stars; None when those stars would be split."""
    r = reg[c]
    rest = set(e for e, v in enumerate(reg) if v == r and e != c)
    keep = [e for e in rest if e in true]
    if not keep:
        return None
    seen, todo = {keep[0]}, [keep[0]]
    while todo:
        e = todo.pop()
        for d in _star_adj(n, e):
            if d in rest and d not in seen:
                seen.add(d); todo.append(d)
    if any(e not in seen for e in keep):
        return None
    return [c] + sorted(rest - seen)


def star_regions(rng, n, s, stars, pairings=20):
    """n regions holding s stars each: grow one patch per star by random frontier steps, then (s=2) merge
    touching patches in pairs; None when the pairing fails."""
    reg = [-1] * (n * n)
    for i, c in enumerate(stars):
        reg[c] = i
    free = n * n - len(stars)
    while free:
        r = rng.below(len(stars))
        front = sorted({d for c, v in enumerate(reg) if v == r for d in _star_adj(n, c) if reg[d] == -1})
        if not front:
            if all(reg[d] != -1 for c, v in enumerate(reg) if v == r for d in _star_adj(n, c)):
                # this patch is boxed in; let any patch take a free cell instead
                cand = sorted({d for c, v in enumerate(reg) if v != -1 for d in _star_adj(n, c) if reg[d] == -1})
                d = cand[rng.below(len(cand))]
                reg[d] = reg[next(e for e in _star_adj(n, d) if reg[e] != -1)]
                free -= 1
            continue
        reg[front[rng.below(len(front))]] = r
        free -= 1
    if s == 1:
        return reg
    k = len(stars)
    touch = [sorted({reg[d] for c, v in enumerate(reg) if v == r for d in _star_adj(n, c) if reg[d] != r}) for r in range(k)]
    for _ in range(pairings):  # greedy matching, fewest-neighbour patch first; retried in a new random order
        mate = [-1] * k
        for r in sorted(range(k), key=lambda r: (len(touch[r]), rng.below(1000))):
            if mate[r] != -1:
                continue
            opts = [q for q in touch[r] if mate[q] == -1 and q != r]
            if not opts:
                break
            q = opts[rng.below(len(opts))]
            mate[r], mate[q] = q, r
        if -1 not in mate:
            break
    else:
        return None
    ids, out = {}, []
    for v in reg:
        key = min(v, mate[v])
        out.append(ids.setdefault(key, len(ids)))
    return out


def star_battle(seed, n=8, s=1, tries=40, repairs=60, nodes=20000):
    """Star layout -> regions grown around it -> while a second solution exists, move a cell under one of its
    wrong stars into a neighbouring region (regions stay connected, true stars stay put). Keep the first
    layout whose regions admit exactly one placement."""
    rng = Rng(seed, "starbattle")
    for t in range(tries):
        stars = star_layout(rng, n, s)
        if stars is None:
            continue
        reg = star_regions(rng, n, s, stars)
        if reg is None:
            continue
        true = set(stars)
        for rep in range(repairs + 1):
            st = {}
            sols, done = star_count(n, reg, s, 2, nodes, st)
            if done and len(sols) == 1:
                ids = {}
                reg = [ids.setdefault(r, len(ids)) for r in reg]
                return {"seed": str(seed), "n": n, "stars": s, "try": t, "repairs": rep,
                        "regions": [reg[y * n:(y + 1) * n] for y in range(n)],
                        "solution": sorted(sols[0]),
                        "grade": "easy" if st["no_guess"] else "medium" if st["nodes"] <= 2 * n else "hard",
                        "nodes": st["nodes"]}
            if not done:
                break
            alt = [c for sol in sols for c in sol if c not in true]
            moves = []
            for c in alt:
                r = reg[c]
                for d in _star_adj(n, c):
                    if reg[d] != r:
                        moves.append((c, reg[d]))
            # shuffled; take the first move by preference: one cell leaving >= 2 behind, then any chunk leaving
            # >= 2, then anything (a region shrunk to its star alone is a free given, so it comes last)
            order = []
            while moves:
                order.append(moves.pop(rng.below(len(moves))))
            pick = None
            for c, r2 in order:
                chunk = _star_chunk(n, reg, c, true)
                if chunk is None:
                    continue
                left = sum(1 for v in reg if v == reg[c]) - len(chunk)
                rank = 0 if len(chunk) == 1 and left >= 2 else 1 if left >= 2 else 2
                if pick is None or rank < pick[0]:
                    pick = (rank, chunk, r2)
                    if rank == 0:
                        break
            if pick is None:
                break
            for e in pick[1]:
                reg[e] = pick[2]
    return None


def star_parse(rows):
    """Rows of region letters (any non-space characters), square, one letter per region."""
    n = len(rows)
    if not n or any(len(r) != n for r in rows):
        raise ValueError("need n rows of n region letters")
    ids = {}
    reg = [ids.setdefault(ch, len(ids)) for r in rows for ch in r]
    if len(ids) != n:
        raise ValueError("need exactly n regions, found %d" % len(ids))
    return n, reg


def star_stats(puz):
    """Re-check the stored solution: s per row, column and region, no two touching, connected regions, unique."""
    n, s = puz["n"], puz["stars"]
    reg = [r for row in puz["regions"] for r in row]
    units, nb = star_units(n, reg), star_nbrs(n)
    br = []
    if len(units) != 3 * n:
        br.append("region count")
    for r in set(reg):
        if not _star_connected(n, [c for c, v in enumerate(reg) if v == r]):
            br.append("region %d split" % r)
    st = [1 if c in set(puz["solution"]) else 0 for c in range(n * n)]
    if star_propagate(units, nb, s, st) is None:
        br.append("counts or touching stars")
    sols, done = star_count(n, reg, s, 2)
    if not done or len(sols) != 1:
        br.append("not unique")
    return {"rule_breaks": br}


def star_text(puz, blank=False):
    n = puz["n"]
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    sol = set(puz["solution"])
    return "\n".join("".join("*" if not blank and y * n + x in sol else letters[puz["regions"][y][x]]
                             for x in range(n)) for y in range(n))


def star_range(cnt, n, s, tries):
    made, br, distinct, grades, nd, reps = 0, 0, set(), {}, [], []
    for sd in range(1, cnt + 1):
        puz = star_battle(sd, n, s, tries)
        if puz is None:
            continue
        made += 1
        br += len(star_stats(puz)["rule_breaks"])
        distinct.add(json.dumps(puz["regions"]))
        nd.append(puz["nodes"]); reps.append(puz["repairs"])
        grades[puz["grade"]] = grades.get(puz["grade"], 0) + 1
    p50 = lambda v: sorted(v)[len(v) // 2] if v else None
    return {"seeds": cnt, "made": made, "rule_breaks": br, "distinct": len(distinct), "grades": grades,
            "nodes_p50": p50(nd), "nodes_max": max(nd) if nd else None, "repairs_p50": p50(reps)}


# --- racetrack: closed spline circuit from a perturbed convex hull ---------------------------

def _rt_hull(pts):
    """Andrew monotone chain, counter-clockwise, no collinear points."""
    pts = sorted(set(pts))
    if len(pts) < 3:
        return pts
    cross = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, hi = [], []
    for q in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], q) <= 0:
            lo.pop()
        lo.append(q)
    for q in reversed(pts):
        while len(hi) >= 2 and cross(hi[-2], hi[-1], q) <= 0:
            hi.pop()
        hi.append(q)
    return lo[:-1] + hi[:-1]


def _rt_seg_cross(p1, p2, p3, p4):
    """Proper or touching intersection of segments p1p2 and p3p4."""
    def o(a, b, c):
        v = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        return (v > 1e-12) - (v < -1e-12)

    def on(a, b, c):
        return (min(a[0], b[0]) - 1e-12 <= c[0] <= max(a[0], b[0]) + 1e-12 and
                min(a[1], b[1]) - 1e-12 <= c[1] <= max(a[1], b[1]) + 1e-12)
    d1, d2, d3, d4 = o(p3, p4, p1), o(p3, p4, p2), o(p1, p2, p3), o(p1, p2, p4)
    if d1 * d2 < 0 and d3 * d4 < 0:
        return True
    return ((d1 == 0 and on(p3, p4, p1)) or (d2 == 0 and on(p3, p4, p2)) or
            (d3 == 0 and on(p1, p2, p3)) or (d4 == 0 and on(p1, p2, p4)))


def _rt_self_crossings(poly):
    """Pairs of non-adjacent edges of a closed polyline that touch or cross (brute force)."""
    n, out = len(poly), []
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if _rt_seg_cross(a, b, poly[j], poly[(j + 1) % n]):
                out.append((i, j))
    return out


def _rt_catmull(ctrl, per):
    """Closed uniform Catmull-Rom through every control point, `per` samples per span."""
    n, out = len(ctrl), []
    for i in range(n):
        p0, p1, p2, p3 = ctrl[i - 1], ctrl[i], ctrl[(i + 1) % n], ctrl[(i + 2) % n]
        for k in range(per):
            t = k / float(per)
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * (2 * p1[d] + (-p0[d] + p2[d]) * t
                                    + (2 * p0[d] - 5 * p1[d] + 4 * p2[d] - p3[d]) * t2
                                    + (-p0[d] + 3 * p1[d] - 3 * p2[d] + p3[d]) * t3) for d in (0, 1)))
    return out


def _rt_turn(p, q, r):
    """Signed heading change at q in degrees (left positive)."""
    a1 = math.atan2(q[1] - p[1], q[0] - p[0])
    a2 = math.atan2(r[1] - q[1], r[0] - q[0])
    return (math.degrees(a2 - a1) + 540.0) % 360.0 - 180.0


def _rt_signed_area(poly):
    return sum(poly[i - 1][0] * poly[i][1] - poly[i][0] * poly[i - 1][1] for i in range(len(poly))) / 2.0


def racetrack(seed, w=100.0, h=60.0, points=12, rough=0.35, min_dist=8.0, max_turn=100.0, per=12, tries=40):
    """Closed racing circuit. Random points -> convex hull -> a displaced midpoint inserted in every
    hull edge (up to `rough` x edge length, in or out) -> control points pushed apart to `min_dist`
    -> control corners turning more than `max_turn` degrees eased toward their neighbours -> closed
    Catmull-Rom spline. A spline that touches itself or leaves the box is re-rolled (up to `tries`),
    so the result is always a simple counter-clockwise loop inside the w x h box."""
    if points < 3 or w <= 0 or h <= 0 or per < 2:
        raise ValueError("need points >= 3, positive size and per >= 2")
    for attempt in range(tries):
        rng = Rng(seed, "racetrack", attempt)
        pts = [(rng.unit() * w * 0.8 + w * 0.1, rng.unit() * h * 0.8 + h * 0.1) for _ in range(points)]
        hull = _rt_hull(pts)
        if len(hull) < 3:
            continue
        ctrl = []
        for i, a in enumerate(hull):
            b = hull[(i + 1) % len(hull)]
            ex, ey = b[0] - a[0], b[1] - a[1]
            ln = math.hypot(ex, ey)
            off = (rng.unit() * 2 - 1) * rough * ln
            ctrl.append(a)
            ctrl.append(((a[0] + b[0]) / 2 + ey / ln * off, (a[1] + b[1]) / 2 - ex / ln * off))
        for _ in range(4):
            for i in range(len(ctrl)):
                for j in range(i + 1, len(ctrl)):
                    dx, dy = ctrl[j][0] - ctrl[i][0], ctrl[j][1] - ctrl[i][1]
                    d = math.hypot(dx, dy)
                    if 0 < d < min_dist:
                        s = (min_dist - d) / d / 2
                        ctrl[i] = (ctrl[i][0] - dx * s, ctrl[i][1] - dy * s)
                        ctrl[j] = (ctrl[j][0] + dx * s, ctrl[j][1] + dy * s)
            for i in range(len(ctrl)):
                p, q, r = ctrl[i - 1], ctrl[i], ctrl[(i + 1) % len(ctrl)]
                if abs(_rt_turn(p, q, r)) > max_turn:
                    ctrl[i] = ((p[0] + r[0]) / 4 + q[0] / 2, (p[1] + r[1]) / 4 + q[1] / 2)
        ctrl = [(min(max(x, 0.0), w), min(max(y, 0.0), h)) for x, y in ctrl]
        path = _rt_catmull(ctrl, per)
        if _rt_signed_area(path) < 0:
            path.reverse()
            ctrl.reverse()
        if all(0 <= x <= w and 0 <= y <= h for x, y in path) and not _rt_self_crossings(path) and \
                min(math.hypot(path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1]) for i in range(len(path))) > 0:
            return {"seed": str(seed), "w": w, "h": h, "attempt": attempt,
                    "control": [[round(x, 3), round(y, 3)] for x, y in ctrl],
                    "path": [[round(x, 3), round(y, 3)] for x, y in path]}
    raise ValueError("no simple track in %d tries; lower --rough or --max-turn" % tries)


def racetrack_stats(tr, corner_turn=4.0, min_radius=6.0):
    """Re-checks a track from its path alone: simple closed loop (brute-force edge crossings), inside
    the box, counter-clockwise, total heading change 360. Radius per sample is mean segment length
    over the turn in radians; a corner is a run of samples turning over `corner_turn` degrees each;
    tightest radius, longest straight, left/right corners. Radii under `min_radius` are counted, not
    rule breaks."""
    p = [tuple(v) for v in tr["path"]]
    n, breaks = len(p), []
    if n < 3:
        return {"rule_breaks": ["fewer than 3 points"]}
    cr = _rt_self_crossings(p)
    if cr:
        breaks.append("self-crossing edges %s" % (cr[:3],))
    if any(not (0 <= x <= tr["w"] and 0 <= y <= tr["h"]) for x, y in p):
        breaks.append("point outside the box")
    if _rt_signed_area(p) <= 0:
        breaks.append("not counter-clockwise")
    seg = [math.hypot(p[(i + 1) % n][0] - p[i][0], p[(i + 1) % n][1] - p[i][1]) for i in range(n)]
    if min(seg) <= 0:
        return {"rule_breaks": breaks + ["repeated point"]}
    turns = [_rt_turn(p[i - 1], p[i], p[(i + 1) % n]) for i in range(n)]
    total = sum(turns)
    if abs(total - 360.0) > 1e-3:
        breaks.append("total turning %.2f, not 360" % total)
    radii = []
    for i in range(n):
        t = math.radians(abs(turns[i]))
        if t > 1e-9:
            radii.append((seg[i - 1] + seg[i]) / 2 / t)
    sharp = [abs(t) > corner_turn for t in turns]
    corners = []
    if all(sharp):
        corners = [(0, n)]
    elif any(sharp):
        start = sharp.index(False)
        i = 0
        while i < n:
            if sharp[(start + i) % n]:
                j = i
                while j < n and sharp[(start + j) % n]:
                    j += 1
                corners.append(((start + i) % n, j - i))
                i = j
            else:
                i += 1
    left = sum(1 for c0, ln in corners if sum(turns[(c0 + k) % n] for k in range(ln)) >= 0)
    run, best = 0.0, 0.0
    for i in range(2 * n):
        if not sharp[i % n]:
            run += seg[i % n]
            best = max(best, run)
        else:
            run = 0.0
    return {"rule_breaks": breaks, "points": n, "length": round(sum(seg), 2),
            "corners": len(corners), "left": left, "right": len(corners) - left,
            "tightest_radius": round(min(radii), 2) if radii else None,
            "tight_samples": sum(1 for r in radii if r < min_radius),
            "longest_straight": round(min(best, sum(seg)), 2),
            "total_turn": round(total, 3)}


def racetrack_ascii(tr, cols=60, rows=24):
    """Text render: '#' track on '.' ground, 'S' at the first sample, y up."""
    g = [["."] * cols for _ in range(rows)]
    p = tr["path"]

    def cell(x, y):
        return rows - 1 - min(rows - 1, int(y / tr["h"] * rows)), min(cols - 1, int(x / tr["w"] * cols))
    for i in range(len(p)):
        a, b = p[i], p[(i + 1) % len(p)]
        for k in range(8):
            t = k / 8.0
            r, c = cell(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            g[r][c] = "#"
    r, c = cell(*p[0])
    g[r][c] = "S"
    return ["".join(row) for row in g]


# --- golf: procedural golf holes and courses, par from yardage, shot-graph playability ---------

GOLF_CARRY = {"t": 25, "=": 25, "g": 25, "o": 25, ",": 20, ":": 16, "S": 12}  # max shot in cells by lie
GOLF_PAR_YARDS = ((3, 130, 220), (4, 300, 450), (5, 480, 570))


def golf_par(yards):
    """Par from effective length, after the USGA guideline bands (men): up to 260 is a par 3,
    up to 490 a par 4, longer a par 5 (the bands overlap in the guide; this takes the midpoints)."""
    return 3 if yards <= 250 else 4 if yards <= 470 else 5


def _golf_strokes(g, carry=None):
    """Fewest shots from the tee to land on the green: breadth-first over landing cells; a shot
    carries over anything but must land on fairway, rough, sand or green, never water or trees.
    Returns None when the green cannot be reached."""
    carry = carry or GOLF_CARRY
    h, w = len(g), len(g[0])
    start = [(x, y) for y in range(h) for x in range(w) if g[y][x] == "t"]
    if not start:
        return None
    seen, front, k = set(start), start, 0
    offs = {}
    for r in set(carry.values()):
        offs[r] = [(dx, dy) for dy in range(-r, r + 1) for dx in range(-r, r + 1) if dx * dx + dy * dy <= r * r]
    while front:
        k += 1
        nxt = []
        for x, y in front:
            for dx, dy in offs[carry[g[y][x]]]:
                nx, ny = x + dx, y + dy
                if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in seen and g[ny][nx] in carry:
                    if g[ny][nx] in "go":
                        return k
                    seen.add((nx, ny))
                    nxt.append((nx, ny))
        front = nxt
    return None


def golf_hole(seed, par=0, width=32, yards_per_cell=10, tries=40):
    """One golf hole on a grid, tee at the bottom row band, green at the top. Par (rolled 2:5:2 for
    3/4/5 when 0) sets a yardage band; the centre line is a Catmull-Rom spline from tee through 0-2
    dogleg points to the green, its measured length gives the yardage and the par must agree. The
    fairway hugs the line with a varying half-width and starts after a carry from the tee (none on a
    par 3), rough and deep rough flank it, trees fill the rest; bunkers sit at the drive landing
    zone and beside the green, a pond may cross or flank the line. A hole is re-rolled until the
    green is reachable in regulation (par - 2 shots) by the shot graph."""
    if par not in (0, 3, 4, 5) or width < 16 or yards_per_cell <= 0:
        raise ValueError("par must be 0, 3, 4 or 5; width >= 16")
    for attempt in range(tries):
        rng = Rng(seed, "golf", attempt)
        p = par or (3, 4, 5)[rng.weighted([2, 5, 2])]
        _, lo, hi = GOLF_PAR_YARDS[p - 3]
        target = lo + rng.unit() * (hi - lo)
        straight = target / yards_per_cell
        bends = 0 if p == 3 else rng.range(0, 1) if p == 4 else rng.range(1, 2)
        cx = width / 2.0
        ctrl = [(cx + (rng.unit() - 0.5) * 4, 3.0)]
        for b in range(bends):
            f = (b + 1) / (bends + 1.0) + (rng.unit() - 0.5) * 0.1
            side = rng.pick((-1, 1))
            ctrl.append((cx + side * (4 + rng.unit() * (width / 2 - 9)), 3.0 + straight * f))
        ctrl.append((cx + (rng.unit() - 0.5) * (width - 16), 3.0 + straight))
        pts = [ctrl[0]] + ctrl + [ctrl[-1]]
        line = []
        for i in range(1, len(pts) - 2):
            p0, p1, p2, p3 = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
            for k in range(16):
                t = k / 16.0
                line.append(tuple(0.5 * (2 * p1[d] + (-p0[d] + p2[d]) * t + (2 * p0[d] - 5 * p1[d] + 4 * p2[d] - p3[d]) * t * t
                                         + (-p0[d] + 3 * p1[d] - 3 * p2[d] + p3[d]) * t ** 3) for d in (0, 1)))
        line.append(ctrl[-1])
        along = [0.0]
        for a, b in zip(line, line[1:]):
            along.append(along[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        yards = int(round(along[-1] * yards_per_cell))
        if golf_par(yards) != p:
            continue
        h = int(math.ceil(ctrl[-1][1])) + 6
        wid = [2.0 + rng.unit() * 2.5 for _ in range(len(ctrl) + 1)]
        g = [[None] * width for _ in range(h)]
        tseed = seed_int(seed, "golf-trees", attempt)
        for y in range(h):
            for x in range(width):
                best, bi = 1e9, 0
                for i, q in enumerate(line):
                    d = (q[0] - x) ** 2 + (q[1] - y) ** 2
                    if d < best:
                        best, bi = d, i
                d = math.sqrt(best)
                s = along[bi]
                f = bi / float(len(line) - 1) * (len(wid) - 1)
                hw = wid[int(f)] + (wid[min(int(f) + 1, len(wid) - 1)] - wid[int(f)]) * (f - int(f))
                carry0 = 0 if p == 3 else 9
                if d <= hw and s >= carry0 and p > 3:
                    c = "="
                elif d <= hw + 2.5:
                    c = ","
                elif d <= hw + 5:
                    c = ":"
                else:
                    c = "^" if value_noise(tseed, x / 3.0, y / 3.0) + (d - hw - 5) * 0.08 > -0.1 else ":"
                g[y][x] = c
        gx, gy = ctrl[-1]
        gr, ge = 2.2 + rng.unit() * 1.2, 0.7 + rng.unit() * 0.6
        for y in range(h):
            for x in range(width):
                if ((x - gx) / gr) ** 2 + ((y - gy) / (gr * ge)) ** 2 <= 1:
                    g[y][x] = "g"
        green = [(x, y) for y in range(h) for x in range(width) if g[y][x] == "g"]
        if len(green) < 4:
            continue
        tx, ty = int(round(ctrl[0][0])), 2
        for x in (tx - 1, tx, tx + 1):
            g[ty][x] = "t"

        def blob(x0, y0, rx, ry, c, keep="tgo"):
            n = 0
            for y in range(max(0, int(y0 - ry) - 1), min(h, int(y0 + ry) + 2)):
                for x in range(max(0, int(x0 - rx) - 1), min(width, int(x0 + rx) + 2)):
                    if ((x - x0) / rx) ** 2 + ((y - y0) / ry) ** 2 <= 1 and g[y][x] not in keep:
                        g[y][x] = c
                        n += 1
            return n

        def at(dist):
            i = min(range(len(along)), key=lambda j: abs(along[j] - dist))
            j = min(i + 1, len(line) - 1)
            dx, dy = line[j][0] - line[max(i - 1, 0)][0], line[j][1] - line[max(i - 1, 0)][1]
            ln = math.hypot(dx, dy) or 1.0
            return line[i], (-dy / ln, dx / ln)
        bunkers = water = 0
        if p > 3:
            for _ in range(rng.range(1, 3)):
                (lx, ly), (nx, ny) = at(22 + rng.unit() * 5)
                off = rng.pick((-1, 1)) * (wid[1] + 0.5 + rng.unit() * 2)
                bunkers += 1 if blob(lx + nx * off, ly + ny * off, 1.2 + rng.unit(), 1.0 + rng.unit(), "S") else 0
        for _ in range(rng.range(1, 3)):
            ang = rng.unit() * math.pi * 2
            if math.sin(ang) > 0.6:
                ang += math.pi
            bunkers += 1 if blob(gx + math.cos(ang) * (gr + 1.3), gy + math.sin(ang) * (gr * ge + 1.3),
                                 1.0 + rng.unit() * 0.8, 0.9 + rng.unit() * 0.6, "S") else 0
        if rng.unit() < 0.45:
            (lx, ly), (nx, ny) = at(along[-1] * (0.35 + rng.unit() * 0.45))
            off = (rng.unit() - 0.5) * 10
            water = blob(lx + nx * off, ly + ny * off, 2.5 + rng.unit() * 4, 1.5 + rng.unit() * 1.5, "~")
        cup = green[rng.below(len(green))]
        g[cup[1]][cup[0]] = "o"
        rows = ["".join(r) for r in g]
        k = _golf_strokes(rows)
        if k is None or k > p - 2:
            continue
        return {"seed": str(seed), "attempt": attempt, "par": p, "yards": yards,
                "yards_per_cell": yards_per_cell, "doglegs": bends, "bunkers": bunkers,
                "water_cells": water, "control": [[round(x, 2), round(y, 2)] for x, y in ctrl], "grid": rows}
    raise ValueError("no playable hole in %d tries" % tries)


def golf_stats(hole):
    """Re-checks a hole from its grid alone: one tee box, one cup on a connected green, every cell a
    known symbol, the green reachable in regulation (par - 2 shots) by the shot graph, and the stored
    par matching the stored yardage."""
    g, breaks = hole["grid"], []
    cells = "".join(g)
    bad = set(cells) - set("t=g o,:S^~".replace(" ", ""))
    if bad:
        breaks.append("unknown cells %s" % "".join(sorted(bad)))
    if cells.count("o") != 1:
        breaks.append("%d cups, need 1" % cells.count("o"))
    if "t" not in cells:
        breaks.append("no tee")
    green = {(x, y) for y, r in enumerate(g) for x, c in enumerate(r) if c in "go"}
    if green:
        stack, seen = [next(iter(green))], set()
        while stack:
            x, y = stack.pop()
            if (x, y) in seen:
                continue
            seen.add((x, y))
            stack.extend(q for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)) if q in green)
        if seen != green:
            breaks.append("green split")
    k = _golf_strokes(g)
    if k is None:
        breaks.append("green unreachable")
    elif k > hole["par"] - 2:
        breaks.append("green not reachable in regulation (%d shots, par %d)" % (k, hole["par"]))
    if golf_par(hole["yards"]) != hole["par"]:
        breaks.append("par %d does not match %d yards" % (hole["par"], hole["yards"]))
    return {"rule_breaks": breaks, "par": hole["par"], "yards": hole["yards"], "doglegs": hole.get("doglegs"),
            "shots_to_green": k, "bunkers": hole.get("bunkers"), "water": cells.count("~") > 0,
            "fairway_cells": cells.count("="), "green_cells": len(green), "trees": cells.count("^")}


def golf_course(seed, holes=18, **kw):
    """A course: pars dealt from a shuffled 18-hole mix of four par 3s, ten par 4s and four par 5s
    (par 72; shorter courses take the first `holes`), no two par 3s in a row, then one hole per par."""
    if not 1 <= holes <= 18:
        raise ValueError("holes must be 1..18")
    rng = Rng(seed, "golf-course")
    for _ in range(200):
        mix = [3] * 4 + [4] * 10 + [5] * 4
        for i in range(len(mix) - 1, 0, -1):
            j = rng.below(i + 1)
            mix[i], mix[j] = mix[j], mix[i]
        if all(not (a == b == 3) for a, b in zip(mix, mix[1:])):
            break
    out = [golf_hole("%s:%d" % (seed, i + 1), par=mix[i], **kw) for i in range(holes)]
    return {"seed": str(seed), "holes": out, "par": sum(h["par"] for h in out), "yards": sum(h["yards"] for h in out)}


# --- constellation: star field, MST/RNG star figures, Markov names, myth blurbs ---------------

CON_SEED_NAMES = ("andromeda antlia apus aquarius aquila ara aries auriga bootes caelum camelopardalis cancer "
                  "canis capricornus carina cassiopeia centaurus cepheus cetus chamaeleon circinus columba coma "
                  "corona corvus crater crux cygnus delphinus dorado draco equuleus eridanus fornax gemini grus "
                  "hercules horologium hydra hydrus indus lacerta leo lepus libra lupus lynx lyra mensa "
                  "microscopium monoceros musca norma octans ophiuchus orion pavo pegasus perseus phoenix pictor "
                  "pisces puppis pyxis reticulum sagitta sagittarius scorpius sculptor scutum serpens sextans "
                  "taurus telescopium triangulum tucana ursa vela virgo volans vulpecula").split()
CON_BLOCK = {"anus", "anal", "penis", "pubis", "uranus"}  # Markov chains find rude words; drop them
CON_GREEK = ("alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma "
             "tau upsilon phi chi psi omega").split()
CON_FIGURES = {"ring": ("Crown", "Shield", "Wreath", "Cauldron", "Lantern"),
               "chain": ("Serpent", "River", "Eel", "Road", "Whip"),
               "branch": ("Hunter", "Stag", "Tree", "Giant", "Spider"),
               "small": ("Arrow", "Dart", "Seed", "Key", "Lamp")}
CON_DEEDS = ("stole fire from the forge of", "outran the hounds of", "guarded the well of", "drowned the fleet of",
             "sang the moon awake for", "tricked the twin kings of", "carried the dead across the sea for",
             "broke the chains of")
CON_TARGETS = ("the mountain giants", "the drowned city", "the first queen", "the wolf clans", "the moon", "the storm kings")
CON_GODS = ("the Weaver", "the Sky-Father", "the Ash Queen", "the Tide-Mother", "the Blind Smith", "the Night Hunter")
CON_REASONS = ("as a warning to the proud", "so sailors would know the north", "to mark the winter feast",
               "out of grief", "as a debt repaid", "so none would forget the deed")


def _con_mags(rng, n, mmin, mmax, slope):
    # N(<m) ∝ 10^(slope*m): inverse CDF over [mmin, mmax], about 4x more stars per magnitude at slope 0.6
    lo, hi = 10 ** (slope * mmin), 10 ** (slope * mmax)
    return [round(math.log10(lo + rng.unit() * (hi - lo)) / slope, 2) for _ in range(n)]


def _con_figure(nodes, lines):
    deg = collections.Counter()
    for a, b in lines:
        deg[a] += 1
        deg[b] += 1
    if len(nodes) <= 3:
        return "small"
    if len(lines) >= len(nodes):
        return "ring"
    return "chain" if max(deg.values()) <= 2 else "branch"


def constellation(seed, w=120.0, h=60.0, stars=1500, limit=4.5, mmin=-1.5, mmax=6.5, slope=0.6, cut=1.6,
                  min_size=3, max_size=10, loop_chance=0.35):
    """Star field with a magnitude power law; stars brighter than `limit` are linked by an MST over the
    bright stars, cut at `cut` x the median edge, split above max_size, and closed into one loop sometimes
    with the shortest relative-neighbourhood edge. Names come from a Markov chain over the 88 IAU names."""
    if stars < 3 or w <= 0 or h <= 0 or not (mmin < limit <= mmax) or min_size < 2 or max_size < min_size:
        raise ValueError("need stars >= 3, positive box, mmin < limit <= mmax, 2 <= min_size <= max_size")
    rng = Rng(seed, "constellation")
    xy = [(round(rng.unit() * w, 2), round(rng.unit() * h, 2)) for _ in range(stars)]
    mag = _con_mags(rng, stars, mmin, mmax, slope)
    star = [{"id": i, "x": xy[i][0], "y": xy[i][1], "mag": mag[i]} for i in range(stars)]
    bright = sorted((i for i in range(stars) if mag[i] < limit), key=lambda i: (mag[i], i))
    d = lambda i, j: math.hypot(xy[i][0] - xy[j][0], xy[i][1] - xy[j][1])
    pairs = sorted((d(i, j), i, j) for a, i in enumerate(bright) for j in bright[a + 1:])
    par = {i: i for i in bright}

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i
    mst = []
    for L, i, j in pairs:
        ri, rj = find(i), find(j)
        if ri != rj:
            par[ri] = rj
            mst.append((L, i, j))
    med = sorted(L for L, _, _ in mst)[len(mst) // 2] if mst else 0.0
    keep = [(L, i, j) for L, i, j in mst if L <= cut * med]

    def comps(edges, nodes):
        adj = {v: [] for v in nodes}
        for _, i, j in edges:
            adj[i].append(j)
            adj[j].append(i)
        seen, out = set(), []
        for v in nodes:
            if v in seen:
                continue
            st, grp = [v], []
            seen.add(v)
            while st:
                u = st.pop()
                grp.append(u)
                for x in adj[u]:
                    if x not in seen:
                        seen.add(x)
                        st.append(x)
            out.append(sorted(grp))
        return out
    groups, todo = [], comps(keep, bright)
    while todo:
        g = todo.pop()
        gs = set(g)
        ge = [e for e in keep if e[1] in gs and e[2] in gs]
        if len(g) > max_size:
            ge.remove(max(ge))
            todo.extend(comps(ge, g))
        elif len(g) >= min_size:
            groups.append((g, ge))
    groups.sort(key=lambda t: min(mag[i] for i in t[0]) * 1000 + t[0][0])
    names, _ = markov_names(CON_SEED_NAMES, len(groups) + 8, 2, "%s/names" % seed, 4, 11)
    names = [n for n in names if n not in CON_BLOCK]
    rng2 = Rng(seed, "constellation", "myth")
    cons = []
    all_lines = [(i, j) for g, ge in groups for _, i, j in ge]
    for k, (g, ge) in enumerate(groups):
        lines = [[i, j] for _, i, j in sorted(ge)]
        if rng2.unit() < loop_chance:
            gs, have = set(g), {(min(i, j), max(i, j)) for i, j in lines}
            for L, i, j in pairs:
                if i in gs and j in gs and (min(i, j), max(i, j)) not in have and L <= cut * med:
                    # relative neighbourhood: no third star closer to both ends than they are to each other
                    if any(max(d(i, m), d(j, m)) < L for m in range(stars) if m != i and m != j and mag[m] < limit):
                        continue
                    if any(_seg_cross(xy[i], xy[j], xy[a], xy[b]) for a, b in all_lines):
                        continue
                    lines.append([i, j])
                    all_lines.append((i, j))
                    break
        name = (names[k] if k < len(names) else "nameless%d" % k).capitalize()
        fig = _con_figure(g, lines)
        figure = rng2.pick(CON_FIGURES[fig])
        order = sorted(g, key=lambda i: (mag[i], i))
        labels = {i: "%s %s" % (CON_GREEK[r].capitalize() if r < len(CON_GREEK) else str(r + 1), name)
                  for r, i in enumerate(order)}
        myth = "%s, the %s, who %s %s, was set among the stars by %s %s." % (
            name, figure, rng2.pick(CON_DEEDS), rng2.pick(CON_TARGETS), rng2.pick(CON_GODS),
            rng2.pick(CON_REASONS))
        cons.append({"name": name, "shape": fig, "figure": figure, "stars": sorted(g), "lines": lines,
                     "brightest": labels[order[0]], "labels": {str(i): labels[i] for i in order}, "myth": myth})
    return {"seed": str(seed), "w": w, "h": h, "limit": limit, "mmin": mmin, "mmax": mmax, "slope": slope,
            "stars": star, "constellations": cons}


def constellation_stats(sky, max_line=None):
    """Re-check a sky: magnitudes in range, each figure's lines form one connected graph over exactly its
    stars, lines join only stars brighter than the limit, no two lines cross, no star in two figures, names
    distinct; plus the magnitude slope fitted from cumulative counts."""
    breaks, st = [], sky["stars"]
    for s in st:
        if not (sky["mmin"] - 1e-9 <= s["mag"] <= sky["mmax"] + 1e-9):
            breaks.append("star %d magnitude %s out of range" % (s["id"], s["mag"]))
        if not (0 <= s["x"] <= sky["w"] and 0 <= s["y"] <= sky["h"]):
            breaks.append("star %d outside the box" % s["id"])
    owner, segs, names = {}, [], set()
    for c in sky["constellations"]:
        if c["name"].lower() in names:
            breaks.append("duplicate name %s" % c["name"])
        names.add(c["name"].lower())
        nodes = set(c["stars"])
        for i in nodes:
            if i in owner:
                breaks.append("star %d in %s and %s" % (i, owner[i], c["name"]))
            owner[i] = c["name"]
            if st[i]["mag"] >= sky["limit"]:
                breaks.append("%s uses faint star %d" % (c["name"], i))
        adj = collections.defaultdict(set)
        for i, j in c["lines"]:
            if i not in nodes or j not in nodes:
                breaks.append("%s line %d-%d leaves the figure" % (c["name"], i, j))
            adj[i].add(j)
            adj[j].add(i)
            p, q = (st[i]["x"], st[i]["y"]), (st[j]["x"], st[j]["y"])
            if max_line is not None and math.hypot(p[0] - q[0], p[1] - q[1]) > max_line:
                breaks.append("%s line %d-%d too long" % (c["name"], i, j))
            segs.append((p, q, c["name"]))
        seen, todo = set(), [min(nodes)] if nodes else []
        while todo:
            u = todo.pop()
            if u not in seen:
                seen.add(u)
                todo.extend(adj[u])
        if seen != nodes:
            breaks.append("%s is not one connected figure" % c["name"])
    for a in range(len(segs)):
        for b in range(a + 1, len(segs)):
            if _seg_cross(segs[a][0], segs[a][1], segs[b][0], segs[b][1]):
                breaks.append("lines cross in %s and %s" % (segs[a][2], segs[b][2]))
    mags = sorted(s["mag"] for s in st)
    # fit log10 N(<m) against m over the middle of the range: should come back near the input slope
    xs = [m for m in (1.5, 2.5, 3.5, 4.5, 5.5) if sky["mmin"] < m < sky["mmax"]]
    ys = [math.log10(max(1, sum(1 for v in mags if v < m))) for m in xs]
    fit = None
    if len(xs) >= 2:
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        fit = round(sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs), 3)
    sizes = [len(c["stars"]) for c in sky["constellations"]]
    return {"rule_breaks": breaks, "stars": len(st), "bright": sum(1 for s in st if s["mag"] < sky["limit"]),
            "constellations": len(sizes), "in_figures": sum(sizes), "size_max": max(sizes) if sizes else 0,
            "loops": sum(1 for c in sky["constellations"] if len(c["lines"]) >= len(c["stars"])),
            "shapes": dict(collections.Counter(c.get("shape", "?") for c in sky["constellations"])), "mag_slope": fit}


def constellation_ascii(sky, cols=72, rows=24):
    g = [[" "] * cols for _ in range(rows)]
    cx = lambda x: min(cols - 1, int(x / sky["w"] * cols))
    cy = lambda y: min(rows - 1, int(y / sky["h"] * rows))
    st = sky["stars"]
    for c in sky["constellations"]:
        for i, j in c["lines"]:
            x0, y0, x1, y1 = cx(st[i]["x"]), cy(st[i]["y"]), cx(st[j]["x"]), cy(st[j]["y"])
            n = max(abs(x1 - x0), abs(y1 - y0), 1)
            for t in range(n + 1):
                g[round(y0 + (y1 - y0) * t / n)][round(x0 + (x1 - x0) * t / n)] = ":"
    for s in sorted(st, key=lambda s: -s["mag"]):
        ch = "@" if s["mag"] < 1 else "*" if s["mag"] < 2.5 else "+" if s["mag"] < sky["limit"] else "."
        if ch != "." or (s["mag"] < 5.5 and g[cy(s["y"])][cx(s["x"])] == " "):
            g[cy(s["y"])][cx(s["x"])] = ch
    return ["".join(r).rstrip() for r in g]



# ---- ship / vehicle deck plan
# Top-down deck plan, bow to the right: a mirror-symmetric hull from a half-width profile, a spine corridor on the
# centre line, rooms packed along both sides of it with one door each onto the spine, engine room at the stern and
# bridge at the bow. `--wreck` shears the hull, holes it, scatters debris and jams doors, then checks which rooms a
# salvager reaches from the airlock or a breach and digs the cheapest path to the bridge if it is cut off.
SH_KINDS = {  # length range, max half-width range, bow taper share, bow power, stern width share, required rooms, filler weights
    "freighter": ((40, 60), (6, 8), 0.18, 0.6, 0.85, ("cargo", "cargo", "quarters", "galley"),
                  (("cargo", 6), ("storage", 3), ("quarters", 2), ("life support", 1), ("workshop", 1))),
    "warship": ((44, 64), (5, 7), 0.40, 1.0, 0.7, ("armoury", "medbay", "quarters", "turret"),
                (("turret", 3), ("armoury", 2), ("quarters", 2), ("sensors", 1), ("magazine", 2), ("medbay", 1))),
    "yacht": ((30, 44), (5, 7), 0.30, 1.6, 0.55, ("lounge", "cabin", "cabin", "galley"),
              (("cabin", 4), ("lounge", 2), ("bath", 2), ("observation", 1), ("storage", 1))),
}
SH_WALL, SH_FLOOR, SH_DOOR, SH_LOCK, SH_DEBRIS, SH_OUT = "#", ".", "+", "A", "%", " "


def _sh_profile(rng, kind, L, hw):
    p = SH_KINDS[kind]
    bow, bpow, stern = p[2], p[3], p[4]
    raw = []
    for x in range(L):
        t = x / (L - 1.0)
        h = hw
        if t > 1 - bow:
            h = hw * ((1 - t) / bow) ** (1.0 / bpow)
        if t < 0.12:
            h = hw * (stern + (1 - stern) * t / 0.12)
        raw.append(h)
    bumps = [rng.range(-1, 1) for _ in range(L // 6 + 2)]  # coarse plate steps, held over 6 columns
    return [max(1, min(hw, int(round(raw[x] + 0.5 * bumps[x // 6])))) for x in range(L)]


def ship(seed, kind=None, tries=30):
    """One seeded deck plan that passes ship_stats with no breaks; re-rolls on a failed check."""
    last = None
    for t in range(tries):
        rng = Rng(seed, "ship", t)
        k = kind or rng.pick(sorted(SH_KINDS))
        if k not in SH_KINDS:
            raise ValueError("unknown ship kind %s (freighter, warship, yacht)" % k)
        p = SH_KINDS[k]
        L, hw = rng.range(*p[0]), rng.range(*p[1])
        half = _sh_profile(rng, k, L, hw)
        H, c = 2 * hw + 3, hw + 1
        g = [[SH_OUT] * L for _ in range(H)]
        for x in range(L):
            for y in range(c - half[x], c + half[x] + 1):
                g[y][x] = SH_FLOOR
        inside = [[g[y][x] == SH_FLOOR for x in range(L)] for y in range(H)]
        for y in range(H):  # hull plating: inside cells touching outside or the grid edge
            for x in range(L):
                if inside[y][x] and any(not (0 <= y + dy < H and 0 <= x + dx < L) or not inside[y + dy][x + dx]
                                        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                    g[y][x] = SH_WALL
        cols = [x for x in range(L) if g[c][x] == SH_FLOOR]
        x0, x1 = cols[0], cols[-1]
        e = rng.range(3, 5)
        b = rng.range(3, 5)
        x1w = max(x for x in cols if half[x] >= 3)  # the bridge starts where the bow is still wide enough for side rooms
        xe, xb = x0 + e, x1w - b  # wall columns closing the engine room and the bridge
        rooms = []
        for wx in (xe, xb):
            for y in range(H):
                if g[y][wx] == SH_FLOOR:
                    g[y][wx] = SH_WALL
            g[c][wx] = SH_DOOR
        rooms.append({"type": "engine", "x": [x0, xe - 1], "side": "aft", "door": [xe, c]})
        rooms.append({"type": "bridge", "x": [xb + 1, x1], "side": "bow", "door": [xb, c]})
        for x in range(xe + 1, xb):  # spine walls
            for y in (c - 1, c + 1):
                if g[y][x] == SH_FLOOR:
                    g[y][x] = SH_WALL
        side_rooms = []
        for side, sgn in (("port", -1), ("starboard", 1)):
            x = xe + 1
            while x < xb:
                w = rng.range(3, 6)
                r0, r1 = x, min(xb - 1, x + w - 1)
                if xb - 1 - r1 < 3:  # never leave a sliver too thin for a room
                    r1 = xb - 1
                cells = [(xx, y) for xx in range(r0, r1 + 1) for y in range(H) if g[y][xx] == SH_FLOOR and (y - c) * sgn >= 2]
                if len(cells) >= 4:
                    doors = [xx for xx in range(r0, r1 + 1) if g[c + 2 * sgn][xx] == SH_FLOOR]
                    dx = doors[len(doors) // 2] if doors else None
                    if dx is not None:
                        g[c + sgn][dx] = SH_DOOR
                    side_rooms.append({"type": None, "x": [r0, r1], "side": side, "door": None if dx is None else [dx, c + sgn], "area": len(cells)})
                else:
                    for xx, y in cells:
                        g[y][xx] = SH_WALL
                if r1 + 1 < xb:
                    for y in range(H):
                        if g[y][r1 + 1] == SH_FLOOR and (y - c) * sgn >= 2:
                            g[y][r1 + 1] = SH_WALL
                x = r1 + 2
        order = sorted(range(len(side_rooms)), key=lambda i: (-side_rooms[i]["area"], i))
        req = list(p[5])
        for i in order:
            side_rooms[i]["type"] = req.pop(0) if req else p[6][rng.weighted([w for _, w in p[6]])][0]
        rooms += side_rooms
        port = [r for r in side_rooms if r["side"] == "port"]
        if port:  # airlock in the outer hull of the aft-most port room
            r = port[0]
            for xx in range(r["x"][0], r["x"][1] + 1):
                ys = [y for y in range(H) if g[y][xx] == SH_FLOOR and y < c - 1]
                if ys and g[ys[0] - 1][xx] == SH_WALL and ys[0] - 2 >= 0 and g[ys[0] - 2][xx] == SH_OUT:
                    g[ys[0] - 1][xx] = SH_LOCK
                    r["airlock"] = [xx, ys[0] - 1]
                    break
        for r in rooms:
            r.pop("area", None)
        sh = {"seed": str(seed), "kind": k, "length": L, "beam": 2 * max(half) + 1, "centre": c,
              "grid": ["".join(row) for row in g], "rooms": rooms, "wreck": None}
        last = sh
        if not ship_stats(sh)["rule_breaks"]:
            return sh
    return last


def _sh_rooms(grid):
    """Room regions: floor (debris counts as floor) components with doors, airlocks and walls as boundaries."""
    H, W = len(grid), len(grid[0])
    lab = [[-1] * W for _ in range(H)]
    regs = []
    for y in range(H):
        for x in range(W):
            if grid[y][x] in (SH_FLOOR, SH_DEBRIS) and lab[y][x] < 0:
                stack, cells = [(x, y)], []
                lab[y][x] = len(regs)
                while stack:
                    cx, cy = stack.pop()
                    cells.append((cx, cy))
                    for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                        if 0 <= nx < W and 0 <= ny < H and grid[ny][nx] in (SH_FLOOR, SH_DEBRIS) and lab[ny][nx] < 0:
                            lab[ny][nx] = len(regs)
                            stack.append((nx, ny))
                regs.append(cells)
    return lab, regs


def _sh_reach(grid, starts):
    H, W = len(grid), len(grid[0])
    seen = set(starts)
    stack = list(starts)
    while stack:
        cx, cy = stack.pop()
        for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
            if 0 <= nx < W and 0 <= ny < H and (nx, ny) not in seen and grid[ny][nx] in (SH_FLOOR, SH_DOOR, SH_LOCK):
                seen.add((nx, ny))
                stack.append((nx, ny))
    return seen


def _sh_entries(grid):
    """Airlocks, plus floor cells open to space (breaches) in a wreck."""
    H, W = len(grid), len(grid[0])
    out = []
    for y in range(H):
        for x in range(W):
            ch = grid[y][x]
            if ch == SH_LOCK:
                out.append((x, y))
            elif ch in (SH_FLOOR, SH_DOOR) and any(not (0 <= y + dy < H and 0 <= x + dx < W) or grid[y + dy][x + dx] == SH_OUT
                                        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                out.append((x, y))
    return out


def ship_stats(sh):
    """Checks a deck plan from its grid alone: intact hulls are mirror-symmetric and sealed (no floor touches space),
    every room has a door, a bridge sits at the bow, one airlock exists, and everything is reachable from it.
    Wrecks report the share of rooms reachable from the airlock or a breach, and break only if the bridge is cut off."""
    grid = sh["grid"]
    H, W = len(grid), len(grid[0])
    breaks = []
    lab, regs = _sh_rooms(grid)
    doors = [(x, y) for y in range(H) for x in range(W) if grid[y][x] in (SH_DOOR, SH_LOCK)]
    doored = set()
    for x, y in doors:
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < W and 0 <= ny < H and lab[ny][nx] >= 0 and grid[y][x] != SH_DEBRIS:
                doored.add(lab[ny][nx])
    bow = max(((x, y) for cells in regs for x, y in cells), default=None)
    wreck = sh.get("wreck")
    entries = _sh_entries(grid)
    seen = _sh_reach(grid, entries)
    reached = {lab[y][x] for x, y in seen if lab[y][x] >= 0}
    bridge_reg = lab[bow[1]][bow[0]] if bow else -1
    if not wreck:
        if any((grid[y][x] == SH_OUT) != (grid[H - 1 - y][x] == SH_OUT) for y in range(H) for x in range(W)):
            breaks.append("hull is not mirror-symmetric")
        if sum(grid[y][x] == SH_LOCK for y in range(H) for x in range(W)) != 1:
            breaks.append("needs exactly one airlock")
        if any(grid[y][x] == SH_FLOOR for x, y in entries):
            breaks.append("floor open to space on an intact hull")
        for i, cells in enumerate(regs):
            if i not in doored:
                breaks.append("room at %d,%d has no door" % cells[0])
        if len(reached) < len(regs):
            breaks.append("%d of %d rooms unreachable from the airlock" % (len(regs) - len(reached), len(regs)))
    elif bridge_reg not in reached:
        breaks.append("bridge unreachable from any entry")
    sizes = sorted(len(c) for c in regs)
    res = {"kind": sh.get("kind"), "length": W, "beam": H - 2, "rooms": len(regs),
           "room_area_p50": sizes[len(sizes) // 2] if sizes else 0, "doors": len(doors),
           "reachable": round(len(reached) / max(1, len(regs)), 3), "entries": len(entries),
           "rule_breaks": breaks}
    if wreck:
        res.update({k: wreck[k] for k in ("breaches", "debris", "jammed", "dug")})
    return res


def ship_wreck(sh, seed=None):
    """Damage pass on an intact plan: a jagged shear through the hull (both halves keep their rooms, the gap is space),
    hull holes, debris thickest near the shear, a share of doors jammed. Then dig the fewest debris/jam cells that
    reconnect the bridge to an entry (0-1 BFS), so the salvage target is always reachable."""
    rng = Rng(sh["seed"] if seed is None else seed, "wreck")
    g = [list(r) for r in sh["grid"]]
    H, W = len(g), len(g[0])
    b = next(r for r in sh["rooms"] if r["type"] == "bridge")
    e = next(r for r in sh["rooms"] if r["type"] == "engine")
    xs = rng.range(e["x"][1] + 4, max(e["x"][1] + 4, b["x"][0] - 4))
    off = 0
    cut = []
    for y in range(H):
        off = max(-2, min(2, off + rng.range(-1, 1)))
        for x in range(xs + off, xs + off + rng.range(1, 2)):
            if 0 <= x < W:
                g[y][x] = SH_OUT
                cut.append((x, y))
    hull = [(x, y) for y in range(H) for x in range(W) if g[y][x] == SH_WALL and
            any(0 <= y + dy < H and g[y + dy][x] == SH_OUT for dy in (-1, 1))]
    holes = rng.range(1, 3)
    for x, y in rng.shuffle(hull)[:holes]:
        g[y][x] = SH_OUT
    debris = 0
    for y in range(H):
        for x in range(W):
            if g[y][x] == SH_FLOOR:
                d = abs(x - xs)
                if rng.unit() < 0.30 * max(0.0, 1 - d / 10.0) + 0.04:
                    g[y][x] = SH_DEBRIS
                    debris += 1
    jammed = 0
    for y in range(H):
        for x in range(W):
            if g[y][x] == SH_DOOR and rng.chance(1, 4):
                g[y][x] = SH_DEBRIS
                jammed += 1
    grid = ["".join(r) for r in g]
    dug = 0
    seen = _sh_reach(grid, _sh_entries(grid))
    target = max(((x, y) for y in range(H) for x in range(W) if g[y][x] in (SH_FLOOR, SH_DEBRIS)), default=None)
    if target and target not in seen:
        from collections import deque
        dist, prev = {}, {}
        dq = deque()
        for s in list(seen) + [(x, y) for y in range(H) for x in range(W) if g[y][x] == SH_OUT]:  # space is open
            dist[s] = 0
            dq.append(s)
        while dq:
            cx, cy = dq.popleft()
            if (cx, cy) == target:
                break
            for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                if not (0 <= nx < W and 0 <= ny < H) or g[ny][nx] not in (SH_FLOOR, SH_DOOR, SH_LOCK, SH_DEBRIS) or (nx, ny) in dist and dist[(nx, ny)] == 0:
                    continue
                w = 1 if g[ny][nx] == SH_DEBRIS else 0
                nd = dist[(cx, cy)] + w
                if nd < dist.get((nx, ny), 1 << 30):
                    dist[(nx, ny)] = nd
                    prev[(nx, ny)] = (cx, cy)
                    (dq.append if w else dq.appendleft)((nx, ny))
        cur = target if target in dist else None
        while cur is not None and cur in prev:
            if g[cur[1]][cur[0]] == SH_DEBRIS:
                g[cur[1]][cur[0]] = SH_FLOOR
                dug += 1
            cur = prev[cur]
    out = dict(sh)
    out["grid"] = ["".join(r) for r in g]
    out["wreck"] = {"shear_x": xs, "breaches": holes + 1, "debris": debris, "jammed": jammed, "dug": dug}
    return out


def ship_ascii(sh):
    """Grid with each room's type initial at its centre (engine E, bridge B, ...)."""
    g = [list(r) for r in sh["grid"]]
    keys = ship_legend(sh)
    for r in sh["rooms"]:
        x = (r["x"][0] + r["x"][1]) // 2
        side = {"port": lambda y: y < sh["centre"] - 1, "starboard": lambda y: y > sh["centre"] + 1}.get(r["side"], lambda y: True)
        ys = [y for y in range(len(g)) if g[y][x] == SH_FLOOR and side(y)]
        if ys:
            y = ys[len(ys) // 2]
            g[y][x] = keys[r["type"]]
    return "\n".join("".join(r).rstrip() for r in g)


def ship_legend(sh):
    """One distinct letter per room type: its first letter not taken yet (engine E, bridge B, bath A ...)."""
    keys, used = {}, set()
    for t in ["engine", "bridge"] + sorted({r["type"] for r in sh["rooms"]} - {"engine", "bridge"}):
        ch = next((c.upper() for c in t.replace(" ", "") if c.upper() not in used), "?")
        keys[t] = ch
        used.add(ch)
    return keys


def ship_range(n, kind=None, wreck=False):
    rows = []
    for sd in range(1, n + 1):
        sh = ship(sd, kind)
        if wreck:
            sh = ship_wreck(sh)
        st = ship_stats(sh)
        st["sig"] = seed_int("|".join(sh["grid"]))
        rows.append(st)
    med = lambda f: sorted(f(r) for r in rows)[len(rows) // 2]
    return {"seeds": n, "kind": kind or "mixed", "wreck": wreck, "rule_breaks": sum(len(r["rule_breaks"]) for r in rows),
            "distinct": len({r["sig"] for r in rows}), "length_p50": med(lambda r: r["length"]),
            "rooms_p50": med(lambda r: r["rooms"]), "rooms_min": min(r["rooms"] for r in rows),
            "rooms_max": max(r["rooms"] for r in rows), "room_area_p50": med(lambda r: r["room_area_p50"]),
            "reachable_p50": med(lambda r: r["reachable"]), "reachable_min": min(r["reachable"] for r in rows)}


# ---- card / deck generator
# Vanilla test: a card of mana cost c is worth budget(c) = 2c + 1 points (a 3-mana 3/4). Stats cost 1 point each,
# keywords and spell effects have fixed point prices. Rarity buys a small premium, so power creep stays bounded.
CD_KEYWORDS = {"taunt": 1.0, "charge": 2.0, "lifesteal": 1.5, "shield": 1.5, "poison": 2.5, "stealth": 1.0, "ranged": 1.5}
CD_EFFECTS = {  # name: (points per unit, min units, max units, text)
    "damage": (1.0, 1, 10, "Deal {n} damage"),
    "aoe": (2.5, 1, 4, "Deal {n} damage to all enemy minions"),
    "heal": (0.5, 2, 12, "Restore {n} health"),
    "draw": (2.0, 1, 3, "Draw {n} card{s}"),
    "armor": (0.75, 2, 10, "Gain {n} armor"),
    "buff": (2.0, 1, 4, "Give a minion +{n}/+{n}"),
    "summon": (2.0, 1, 4, "Summon {n} 1/1 token{s}"),
}
CD_BATTLECRY = ("damage", "heal", "draw", "armor", "buff")
CD_RARITY = {"common": 0.0, "rare": 0.5, "epic": 1.0, "legendary": 1.5}
CD_RARITY_W = (("common", 50), ("rare", 30), ("epic", 14), ("legendary", 6))
CD_TOL = 0.5
CD_CURVES = {  # share of a deck by cost 1..7+ (7 means 7 or more)
    "aggro": (0.20, 0.27, 0.23, 0.13, 0.10, 0.04, 0.03),
    "midrange": (0.10, 0.20, 0.20, 0.17, 0.15, 0.10, 0.08),
    "control": (0.07, 0.17, 0.17, 0.17, 0.17, 0.12, 0.13),
}
CD_NAME = {"adj": "Ashen Brazen Cinder Dusk Ember Feral Gilded Hollow Iron Jade Keen Lunar Mire Night Oath Pale Quiet Rune Storm Thorn Umber Vale Wild Young".split(),
           "minion": "Acolyte Brute Champion Drake Envoy Familiar Golem Herald Imp Juggernaut Knight Lurker Mender Nomad Oracle Prowler Ranger Sentinel Titan Warden Whelp".split(),
           "spell": "Blast Blessing Bolt Call Covenant Edict Flare Insight Mending Nova Rite Surge Tempest Torrent Vow Ward".split()}


def card_budget(cost, rarity="common"):
    return 2 * cost + 1 + CD_RARITY.get(rarity, 0.0)


def card_value(card):
    """Points a card spends: stats, keywords and effects at the CD_* prices; a 0-attack minion refunds half a point."""
    v = 0.0
    if card["type"] == "minion":
        v += card["attack"] + card["health"] - (0.5 if card["attack"] == 0 else 0)
        v += sum(CD_KEYWORDS[k] for k in card.get("keywords", []))
    for e in card.get("effects", []):
        v += CD_EFFECTS[e["kind"]][0] * e["n"]
    return v


def card_text(card):
    parts = [k.capitalize() for k in card.get("keywords", [])]
    for e in card.get("effects", []):
        t = CD_EFFECTS[e["kind"]][3].format(n=e["n"], s="" if e["n"] == 1 else "s")
        parts.append(("Battlecry: " + t if card["type"] == "minion" else t) + ".")
    return " ".join(parts)


def card_stats(card):
    """Budget check: |value - budget| <= CD_TOL, legal stats and effect ranges."""
    breaks = []
    c, r = card.get("cost", 0), card.get("rarity", "common")
    if not 0 <= c <= 10:
        breaks.append("cost %s out of 0..10" % c)
    if r not in CD_RARITY:
        breaks.append("unknown rarity %s" % r)
    if card.get("type") not in ("minion", "spell"):
        breaks.append("type must be minion or spell")
        return {"rule_breaks": breaks}
    if card["type"] == "minion" and (card.get("health", 0) < 1 or card.get("attack", -1) < 0):
        breaks.append("minion needs health >= 1 and attack >= 0")
    if card["type"] == "spell" and not card.get("effects"):
        breaks.append("spell with no effect")
    for k in card.get("keywords", []):
        if k not in CD_KEYWORDS:
            breaks.append("unknown keyword %s" % k)
    for e in card.get("effects", []):
        if e.get("kind") not in CD_EFFECTS:
            breaks.append("unknown effect %s" % e.get("kind")); continue
        lo, hi = CD_EFFECTS[e["kind"]][1:3]
        if not lo <= e["n"] <= hi:
            breaks.append("%s %d out of %d..%d" % (e["kind"], e["n"], lo, hi))
    if breaks:
        return {"rule_breaks": breaks}
    b, v = card_budget(c, r), card_value(card)
    if abs(v - b) > CD_TOL:
        breaks.append("%s: value %.2f vs budget %.2f (%s)" % (card.get("name", "card"), v, b, "over-statted" if v > b else "under-statted"))
    return {"cost": c, "budget": b, "value": round(v, 2), "delta": round(v - b, 2), "rule_breaks": breaks}


def _cd_spend(rng, card, left, pool, cap):
    """Spend `left` points on random effects from pool; returns the remainder."""
    for _ in range(cap):
        opts = [k for k in pool if CD_EFFECTS[k][0] * CD_EFFECTS[k][1] <= left + CD_TOL and not any(e["kind"] == k for e in card["effects"])]
        if not opts:
            break
        k = rng.pick(opts)
        ppu, lo, hi = CD_EFFECTS[k][:3]
        n = max(lo, min(hi, int((left + CD_TOL) // ppu)))
        if card["effects"] or rng.chance(1, 2):
            n = rng.range(lo, n)
        card["effects"].append({"kind": k, "n": n})
        left -= ppu * n
        if left <= CD_TOL:
            break
    return left


def card(seed, cost=None, ctype=None, rarity=None, tries=40):
    """One seeded card that passes card_stats: cost, type and rarity drawn, then the budget is spent on
    keywords / battlecries (minions) or effects (spells) and the remainder becomes stats; re-roll on miss."""
    for t in range(tries):
        rng = Rng(seed, "card", t)
        c = cost if cost is not None else rng.range(1, 8)
        r = rarity or CD_RARITY_W[rng.weighted([w for _, w in CD_RARITY_W])][0]
        ty = ctype or ("spell" if rng.chance(1, 3) else "minion")
        cd = {"cost": c, "type": ty, "rarity": r, "keywords": [], "effects": []}
        left = card_budget(c, r)
        if ty == "minion":
            nk = rng.weighted([5, 4, 2 if r in ("epic", "legendary") else 1])
            for k in rng.shuffle(sorted(CD_KEYWORDS))[:nk]:
                if CD_KEYWORDS[k] <= left - 2:
                    cd["keywords"].append(k); left -= CD_KEYWORDS[k]
            if c >= 2 and rng.chance(1, 3):
                res = max(0.0, left - 2.0)
                left -= res - _cd_spend(rng, cd, res, CD_BATTLECRY, 1)
            stats = int(round(left + (0.5 if rng.chance(1, 4) else 0)))
            if stats < 1:
                continue
            frac = 0.25 + 0.5 * rng.unit()
            atk = max(0, min(stats - 1, int(round(stats * frac))))
            cd["attack"], cd["health"] = atk, stats - atk
            cd["keywords"].sort()
        else:
            left = _cd_spend(rng, cd, left, sorted(CD_EFFECTS), 2)
        if not card_stats(cd)["rule_breaks"]:
            nr = Rng(seed, "card", "name", t)
            cd["name"] = nr.pick(CD_NAME["adj"]) + " " + nr.pick(CD_NAME[ty])
            cd["text"] = card_text(cd)
            cd["tries"] = t + 1
            return cd
    return None


def card_pool(seed, n=120):
    """n seeded cards, curve-shaped by cost (more cheap cards), names made unique with a suffix."""
    rng, pool, seen = Rng(seed, "cardpool"), [], {}
    for i in range(n):
        c = 1 + rng.weighted([10, 14, 14, 12, 10, 7, 5, 4])
        cd = card((seed, "pool", i), cost=c)
        if cd is None:
            continue
        seen[cd["name"]] = seen.get(cd["name"], 0) + 1
        if seen[cd["name"]] > 1:
            cd["name"] += " " + "IVX"[min(seen[cd["name"]] - 2, 2)] if seen[cd["name"]] <= 4 else " %d" % seen[cd["name"]]
        cd["id"] = i
        pool.append(cd)
    return pool


def _cd_bin(c):
    return max(1, min(7, c)) - 1


def deck_build(seed, pool, archetype="midrange", size=30):
    """Greedy curve fill: each pick goes to the cost bin furthest under its target count, choosing the card with
    the best value/budget there (ties seeded); 2 copies max, 1 for legendaries. Archetype also tilts types."""
    if archetype not in CD_CURVES:
        raise ValueError("archetype must be one of %s" % ", ".join(sorted(CD_CURVES)))
    rng = Rng(seed, "deck", archetype)
    target = [s * size for s in CD_CURVES[archetype]]
    counts, used, deck = [0] * 7, {}, []
    tilt = {"aggro": ("charge", "damage"), "midrange": ("buff", "taunt"), "control": ("aoe", "draw", "heal", "taunt")}[archetype]
    jitter = {cd["id"]: rng.unit() for cd in pool}

    def score(cd):
        s = card_value(cd) - card_budget(cd["cost"], cd["rarity"])
        s += 0.6 * sum(1 for k in cd.get("keywords", []) + [e["kind"] for e in cd.get("effects", [])] if k in tilt)
        return s + 0.3 * jitter[cd["id"]]
    while len(deck) < size:
        order = sorted(range(7), key=lambda b: (counts[b] - target[b], b))
        pick = None
        for b in order:
            cands = [cd for cd in pool if _cd_bin(cd["cost"]) == b and used.get(cd["id"], 0) < (1 if cd["rarity"] == "legendary" else 2)]
            if cands:
                pick = max(cands, key=lambda cd: (score(cd), -cd["id"]))
                break
        if pick is None:
            break
        used[pick["id"]] = used.get(pick["id"], 0) + 1
        counts[_cd_bin(pick["cost"])] += 1
        deck.append(pick)
    deck.sort(key=lambda cd: (cd["cost"], cd["id"]))
    return {"archetype": archetype, "size": size, "cards": deck}


def deck_stats(deck, sims=2000, seed=0, turns=6):
    """Curve histogram vs target, mean cost, copies check, and a seeded Monte Carlo of the opening: P(a play on
    curve) for turns 1..turns (going first, 3-card hand, mulligan cards costing > 3, one draw a turn)."""
    cards, size = deck["cards"], deck.get("size", 30)
    breaks = []
    if len(cards) != size:
        breaks.append("deck has %d cards, wants %d" % (len(cards), size))
    cnt = {}
    for cd in cards:
        key = cd.get("id", cd.get("name"))
        cnt[key] = cnt.get(key, 0) + 1
        lim = 1 if cd.get("rarity") == "legendary" else 2
        if cnt[key] == lim + 1:
            breaks.append("too many copies of %s" % cd.get("name", key))
    for cd in cards:
        if card_stats(cd)["rule_breaks"]:
            breaks.append("off-budget card %s" % cd.get("name"))
    hist = [0] * 7
    for cd in cards:
        hist[_cd_bin(cd["cost"])] += 1
    out = {"cards": len(cards), "curve": hist, "mean_cost": round(sum(cd["cost"] for cd in cards) / max(1, len(cards)), 2)}
    if deck.get("archetype") in CD_CURVES and cards:
        tgt = [s * len(cards) for s in CD_CURVES[deck["archetype"]]]
        out["curve_error"] = round(sum(abs(h - t) for h, t in zip(hist, tgt)) / len(cards), 3)
    out["minion_share"] = round(sum(1 for cd in cards if cd["type"] == "minion") / max(1, len(cards)), 2)
    out["mean_delta"] = round(sum(card_value(cd) - card_budget(cd["cost"], cd.get("rarity", "common")) for cd in cards) / max(1, len(cards)), 3)
    if cards:
        rng, costs = Rng(seed, "deckstats"), [cd["cost"] for cd in cards]
        hit = [0] * turns
        for _ in range(sims):
            lib = rng.shuffle(costs)
            hand, lib = lib[:3], lib[3:]
            keep = [c for c in hand if c <= 3]
            lib = rng.shuffle(lib + [c for c in hand if c > 3])
            hand = keep + lib[:3 - len(keep)]
            lib = lib[3 - len(keep):]
            for t in range(1, turns + 1):
                if lib:
                    hand.append(lib.pop(0))
                play = [c for c in hand if c == t]
                if play:
                    hit[t - 1] += 1; hand.remove(t)
                else:
                    fit = sorted((c for c in hand if c < t), reverse=True)
                    if fit:
                        hand.remove(fit[0])
        out["on_curve"] = [round(h / sims, 3) for h in hit]
    out["rule_breaks"] = breaks
    return out


# ---- cocktail recipe grammar
# Ingredient: role, ABV %, sugar g/100 ml, acid %, flavour tags. Numbers after Arnold, Liquid Intelligence (2014).
CK_INGREDIENTS = {
    "gin": ("base", 41, 0, 0, "herbal floral"), "rye whiskey": ("base", 50, 0, 0, "spicy"),
    "bourbon": ("base", 45, 0, 0, "sweet nutty"), "white rum": ("base", 40, 0, 0, "fruity sweet"),
    "aged rum": ("base", 40, 0, 0, "sweet nutty spicy"), "blanco tequila": ("base", 40, 0, 0, "herbal spicy"),
    "mezcal": ("base", 42, 0, 0, "smoky herbal"), "islay scotch": ("base", 43, 0, 0, "smoky"),
    "cognac": ("base", 41, 0, 0, "fruity nutty"), "vodka": ("base", 40, 0, 0, ""),
    "pisco": ("base", 42, 0, 0, "floral fruity"),
    "lime juice": ("sour", 0, 1.6, 6.0, "citrus"), "lemon juice": ("sour", 0, 2.5, 6.0, "citrus"),
    "grapefruit juice": ("sour", 0, 7.0, 2.4, "citrus bitter"),
    "simple syrup": ("sweet", 0, 61.5, 0, "sweet"), "honey syrup": ("sweet", 0, 61.5, 0, "sweet floral"),
    "demerara syrup": ("sweet", 0, 61.5, 0, "sweet nutty"), "orgeat": ("sweet", 0, 60.0, 0, "nutty"),
    "ginger syrup": ("sweet", 0, 55.0, 0, "spicy"), "grenadine": ("sweet", 0, 60.0, 0.5, "fruity"),
    "orange liqueur": ("liqueur", 40, 25.0, 0, "citrus sweet"), "maraschino": ("liqueur", 32, 35.0, 0, "fruity nutty"),
    "elderflower liqueur": ("liqueur", 20, 33.0, 0, "floral"), "green chartreuse": ("liqueur", 55, 25.0, 0, "herbal"),
    "coffee liqueur": ("liqueur", 20, 40.0, 0, "coffee sweet"), "amaretto": ("liqueur", 28, 35.0, 0, "nutty sweet"),
    "creme de cacao": ("liqueur", 24, 40.0, 0, "coffee sweet"),
    "sweet vermouth": ("wine", 16.5, 16.0, 0.6, "herbal sweet"), "dry vermouth": ("wine", 17.5, 3.0, 0.6, "herbal floral"),
    "blanc vermouth": ("wine", 16, 10.0, 0.6, "floral"), "fino sherry": ("wine", 15, 0, 0.4, "nutty"),
    "campari": ("bitter", 24, 24.0, 0, "bitter citrus"), "aperol": ("bitter", 11, 24.0, 0, "bitter citrus fruity"),
    "fernet": ("bitter", 39, 8.0, 0, "bitter herbal"),
    "soda water": ("topper", 0, 0, 0, ""), "tonic water": ("topper", 0, 8.5, 0.3, "bitter"),
    "ginger beer": ("topper", 0, 10.0, 0.3, "spicy"), "cola": ("topper", 0, 10.6, 0.1, "sweet spicy"),
    "prosecco": ("topper", 11, 1.5, 0.6, "fruity"),
    "heavy cream": ("cream", 0, 3.0, 0, "cream"), "cold espresso": ("cream", 0, 0, 0.1, "coffee bitter"),
    "angostura bitters": ("bitters", 45, 0, 0, "spicy"), "orange bitters": ("bitters", 45, 0, 0, "citrus"),
    "peychaud's bitters": ("bitters", 35, 0, 0, "floral"),
}
CK_GARNISH = {"citrus": "lemon twist", "herbal": "rosemary sprig", "floral": "edible flower", "smoky": "flamed orange peel",
              "spicy": "grated nutmeg", "fruity": "brandied cherry", "nutty": "orange peel", "coffee": "three coffee beans",
              "bitter": "orange wheel", "sweet": "cherry", "cream": "grated nutmeg", "": "lemon twist"}
# Tag pairs that go together, and pairs that clash (a clash is a rule break).
CK_AFFINITY = {frozenset(p.split("-")) for p in (
    "citrus-herbal citrus-fruity citrus-floral citrus-bitter citrus-sweet smoky-sweet smoky-citrus smoky-bitter smoky-spicy "
    "coffee-cream coffee-nutty coffee-sweet nutty-sweet nutty-fruity spicy-fruity spicy-sweet spicy-citrus herbal-bitter "
    "herbal-floral floral-fruity bitter-sweet bitter-fruity cream-nutty cream-sweet").split()}
CK_CLASH = {frozenset(p.split("-")) for p in "cream-citrus smoky-floral coffee-floral coffee-citrus cream-bitter".split()}
# Family: method, dilution (water added as a share of mixed volume, after Arnold), role slots (role, min oz, max oz), bands.
CK_FAMILIES = {
    "sour": ("shaken", 0.55, [("base", 1.5, 2), ("sour", 0.75, 1), ("sweet", 0.5, 1), ("bitters", 0, 2)],
             {"abv": (12, 20), "sugar": (5, 10), "acid": (0.6, 1.1)}),
    "daisy": ("shaken", 0.55, [("base", 1.5, 2), ("sour", 0.75, 1), ("liqueur", 0.5, 1), ("sweet", 0, 0.25)],
              {"abv": (14, 22), "sugar": (4.5, 10), "acid": (0.6, 1.1)}),
    "stirred": ("stirred", 0.4, [("base", 1.5, 2.5), ("wine", 0.5, 1.25), ("liqueur", 0, 0.5), ("bitters", 1, 3)],
                {"abv": (19, 32), "sugar": (0, 7), "acid": (0, 0.25)}),
    "old fashioned": ("built", 0.25, [("base", 2, 2.5), ("sweet", 0.25, 0.5), ("bitters", 2, 3)],
                      {"abv": (24, 36), "sugar": (2, 9), "acid": (0, 0.1)}),
    "highball": ("built", 0.15, [("base", 1.5, 2), ("topper", 3, 5), ("sour", 0, 0.5)],
                 {"abv": (8, 18), "sugar": (0, 9), "acid": (0, 0.6)}),
    "spritz": ("built", 0.1, [("bitter", 1.5, 2), ("topper", 3, 3), ("soda water", 1, 1)],
               {"abv": (6, 14), "sugar": (3, 12), "acid": (0, 0.6)}),
    "flip": ("shaken", 0.5, [("base", 1.5, 2), ("liqueur", 0.75, 1), ("cream", 0.75, 1)],
             {"abv": (10, 20), "sugar": (5, 13), "acid": (0, 0.1)}),
    "bitter stirred": ("stirred", 0.4, [("base", 1, 1.5), ("bitter", 0.75, 1), ("wine", 0.75, 1)],
                       {"abv": (17, 28), "sugar": (4, 12), "acid": (0, 0.25)}),
}
CK_DASH_OZ = 1 / 32.0  # one dash ~ 0.9 ml
CK_WORDS = {
    "smoky": ["Ember", "Cinder", "Ash", "Bonfire"], "citrus": ["Sun", "Zest", "Lantern", "Noon"],
    "herbal": ["Garden", "Meadow", "Sage", "Fern"], "bitter": ["Thorn", "Rook", "Iron"],
    "floral": ["Blossom", "Petal", "Lilac"], "coffee": ["Midnight", "Owl", "Ink"], "spicy": ["Fire", "Saffron", "Tinder"],
    "fruity": ["Orchard", "Plum", "Harvest"], "nutty": ["Hearth", "Almond", "Oak"], "cream": ["Velvet", "Snow", "Silk"],
    "sweet": ["Honey", "Gilded", "Amber"], "": ["Silver", "Glass", "North"]}
CK_GRAMMAR = {
    "name": ["#adj# #noun#", "The #adj# #noun#", "#adj# #family#", "#noun# of #place#", "#place# #family#", "#base# #noun#"],
    "noun": ["Crossing", "Reverie", "Heron", "Compass", "Veil", "Signal", "Fox", "Lark", "Harbour", "Tide", "Gate", "Ledger"],
    "place": ["Lisbon", "the Harbour", "Saint Clare", "Havana", "the North Road", "Kyoto", "Oaxaca", "Bristol", "the Quay"],
}


def _ck_tags(name):
    return CK_INGREDIENTS[name][4].split() if name in CK_INGREDIENTS else []


def _ck_pair_score(a, b):
    ta, tb = _ck_tags(a) or [""], _ck_tags(b) or [""]
    aff = clash = 0
    for x in ta:
        for y in tb:
            if x and y and (x == y or frozenset((x, y)) in CK_AFFINITY):
                aff += 1
            if frozenset((x, y)) in CK_CLASH:
                clash += 1
    return aff, clash


def cocktail_balance(ings, family):
    """ABV %, sugar g/100 ml and acid % of the finished drink after dilution."""
    method, dil, _, _ = CK_FAMILIES[family]
    vol = eth = sug = acid = 0.0
    for nm, oz in ings:
        _, abv, s, ac, _ = CK_INGREDIENTS[nm]
        vol += oz; eth += oz * abv / 100; sug += oz * s; acid += oz * ac
    fin = vol * (1 + dil) if vol else 1
    return {"volume_oz": round(fin, 2), "abv": round(100 * eth / fin, 1), "sugar": round(sug / fin, 1), "acid": round(acid / fin, 2)}


def cocktail_stats(rec):
    fam = rec.get("family")
    ings = [(i["name"], i["oz"]) for i in rec.get("ingredients", [])]
    breaks = []
    if fam not in CK_FAMILIES:
        return {"rule_breaks": ["unknown family %r" % fam]}
    for nm, _ in ings:
        if nm not in CK_INGREDIENTS:
            breaks.append("unknown ingredient %r" % nm)
    if breaks:
        return {"rule_breaks": breaks}
    names = [n for n, _ in ings]
    if len(names) != len(set(names)):
        breaks.append("ingredient used twice")
    method, _, slots, bands = CK_FAMILIES[fam]
    roles = [CK_INGREDIENTS[n][0] for n in names]
    for role, lo, hi in slots:
        want = role if role in {r for r, *_ in CK_INGREDIENTS.values()} else None
        have = sum(1 for n in names if (n == role) or (want and CK_INGREDIENTS[n][0] == role))
        if lo > 0 and not have:
            breaks.append("missing %s for a %s" % (role, fam))
    if method == "stirred" and "sour" in roles:
        breaks.append("citrus juice in a stirred drink (shake anything with juice)")
    if "cream" in roles and any(CK_INGREDIENTS[n][3] >= 1 for n in names):
        breaks.append("cream with acid curdles")
    main = [n for n in names if CK_INGREDIENTS[n][0] not in ("bitters", "topper") or n == "prosecco"]
    aff = pairs = 0
    for i in range(len(main)):
        for j in range(i + 1, len(main)):
            a, c = _ck_pair_score(main[i], main[j])
            pairs += 1; aff += 1 if a else 0
            if c:
                breaks.append("flavour clash: %s with %s" % (main[i], main[j]))
    bal = cocktail_balance(ings, fam)
    for k, (lo, hi) in bands.items():
        if not lo <= bal[k] <= hi:
            breaks.append("%s %s outside %s..%s for a %s" % (k, bal[k], lo, hi, fam))
    out = {"family": fam, "method": method, "ingredients": len(ings), "harmony": round(aff / pairs, 2) if pairs else 1.0}
    out.update(bal)
    out["rule_breaks"] = breaks
    return out


def _ck_pick(rng, role, chosen):
    pool = sorted(n for n, v in CK_INGREDIENTS.items() if v[0] == role and n not in chosen)
    weights = []
    for n in pool:
        aff = clash = 0
        for c in chosen:
            a, cl = _ck_pair_score(n, c)
            aff += a; clash += cl
        weights.append(0 if clash else 1 + 3 * aff)
    if not any(weights):
        return None
    return pool[rng.weighted(weights)]


def _ck_name(rng, rec):
    tags = {}
    for i in rec["ingredients"]:
        for t in _ck_tags(i["name"]):
            tags[t] = tags.get(t, 0) + i["oz"]
    lead = sorted(tags, key=lambda t: (-tags[t], t))[:2] or [""]
    base = next((i["name"] for i in rec["ingredients"] if CK_INGREDIENTS[i["name"]][0] == "base"), "")
    sym = {"adj": [w for t in lead for w in CK_WORDS[t]], "family": [rec["family"].title()],
           "base": [base.split()[0].title()] if base else ["House"]}
    sym.update(CK_GRAMMAR)
    pats = [p for p in sym["name"] if base or "#base#" not in p]

    def expand(s):
        out, k = "", 0
        while k < len(s):
            if s[k] == "#":
                e = s.index("#", k + 1)
                out += expand(rng.pick(sym[s[k + 1:e]])); k = e + 1
            else:
                out += s[k]; k += 1
        return out
    return expand(rng.pick(pats))


def cocktail(seed, family=None, tries=60):
    """Seeded cocktail: family template -> ingredients by role picked for flavour affinity (no clashes),
    quarter-ounce amounts inside the template, re-rolled until ABV, sugar and acid sit in the family band."""
    if family is not None and family not in CK_FAMILIES:
        raise ValueError("family must be one of: %s" % ", ".join(sorted(CK_FAMILIES)))
    rng = Rng(seed, "cocktail")
    fam = family or rng.pick(sorted(CK_FAMILIES))
    method, _, slots, _ = CK_FAMILIES[fam]
    for t in range(1, tries + 1):
        chosen, ings = [], []
        ok = True
        for role, lo, hi in slots:
            if role in CK_INGREDIENTS:
                nm = role
            else:
                if hi <= 0 or (lo == 0 and rng.chance(1, 2)):
                    continue
                nm = _ck_pick(rng, role, chosen)
                if nm is None:
                    ok = False; break
            if CK_INGREDIENTS[nm][0] == "bitters":
                d = rng.range(max(1, int(lo)), int(hi))
                ings.append({"name": nm, "oz": round(d * CK_DASH_OZ, 4), "dashes": d})
            else:
                q = rng.range(int(round(max(lo, 0.25) * 4)), int(round(hi * 4)))
                ings.append({"name": nm, "oz": q / 4.0})
            chosen.append(nm)
        if not ok:
            continue
        rec = {"family": fam, "method": method, "ingredients": ings}
        if not cocktail_stats(rec)["rule_breaks"]:
            top = max(ings, key=lambda i: (len(_ck_tags(i["name"])) * i["oz"], i["name"]))
            rec["garnish"] = CK_GARNISH[(_ck_tags(top["name"]) or [""])[0]]
            rec["glass"] = {"shaken": "coupe", "stirred": "nick and nora", "built": "rocks glass"}[method] if fam not in ("highball", "spritz") else ("collins glass" if fam == "highball" else "wine glass")
            rec["name"] = _ck_name(Rng(seed, "cocktail", "name", t), rec)
            rec["tries"] = t
            return rec
    return None


def cocktail_text(rec):
    lines = ["%s (%s, %s)" % (rec["name"], rec["family"], rec["method"])]
    for i in rec["ingredients"]:
        amt = "%d dash%s" % (i["dashes"], "es" if i["dashes"] > 1 else "") if "dashes" in i else ("%g oz" % i["oz"])
        lines.append("  %-9s %s" % (amt, i["name"]))
    verb = {"shaken": "Shake hard with ice, strain", "stirred": "Stir with ice 30 s, strain", "built": "Build over ice"}[rec["method"]]
    lines.append("  %s into a %s. Garnish: %s." % (verb, rec["glass"], rec["garnish"]))
    return lines


# ---- crossword fill
# Bundled word list: tier 2 = everyday words, tier 1 = valid but weaker fill. 3 to 5 letters.
CW_WORDS_2 = """
ace act add age ago aid aim air all and ant any ape arc are arm art ash ask ate awe axe bad bag ban bar bat bay bed bee beg bet bid big bin bit bow box boy bud bug bun bus but buy cab can cap car cat cow cry cub cup cut dad dam day den dew did die dig dim dip dog dot dry due dug dye ear eat egg ego elf elk elm end era eve eye fan far fat fed fee few fig fin fir fit fix fly foe fog for fox fry fun fur gap gas gel gem get gin god got gum gun gut guy gym had ham has hat hay hen her hid him hip his hit hog hop hot how hub hue hug hum hut ice icy ill ink inn ion its ivy jam jar jaw jet job jog joy jug key kid kin kit lab lad lap law lay led leg let lid lie lip lit log lot low mad man map mat may men met mid mix mob mom mop mud mug nap net new nil nod nor not now nut oak oar oat odd off oft oil old one opt orb ore our out owe owl own pad pal pan par pat paw pay pea pen pet pie pig pin pit ply pod pop pot pro pub pun pup put rag ram ran rap rat raw ray red rib rid rim rip rob rod rot row rub rug rum run rut sad sag sap sat saw say sea see set sew she shy sin sip sir sit six ski sky sly sob sod son sow soy spa spy sub sum sun tab tag tan tap tar tea ten the tie tin tip toe ton too top tow toy try tub tug two urn use van vat vet via vow wag war was wax way web wed wet who why wig win wit woe won wow yak yam yap yes yet you zip zoo
able ache acid acre aged aide airy ajar akin alas ally alms also alto amid anew apex arch area aria arid army atom aunt aura auto avid away axis axle baby back bait bake bald ball band bank bare bark barn base bath bead beak beam bean bear beat beef been beer bell belt bend best bike bill bind bird bite blow blue blur boar boat body boil bold bolt bond bone book boot bore born boss both bowl bulb bull burn bush busy cage cake calf call calm came camp cane cape card care cart case cash cast cave cell cent chat chef chin chip city clam clan clap claw clay clip club clue coal coat code coil coin cold come cone cook cool cope copy cord core corn cost coat crab crew crop crow cube cure curl dame dare dark dart dash data date dawn dead deal dear debt deck deed deep deer desk dial dice diet dime dine dirt dish dive dock does dome done door dose dove down drag draw drip drop drum dual duck dune dusk dust duty each earn ease east easy edge else emit envy epic even ever evil exam exit face fact fade fail fair fake fall fame fare farm fast fate fear feat feed feel feet fell felt fern file fill film find fine fire firm fish fist five flag flat flaw flea fled flew flip flow foam fold folk fond food fool foot fork form fort foul four free frog from fuel full fund fuse gain gale game gate gave gaze gear gift girl give glad glow glue goal goat gold golf gone good gown grab gray grew grid grim grin grip grow gulf gust hail hair half hall halt hand hang hard hare harm harp hate have hawk head heal heap hear heat heel held helm help herb herd here hero hide high hike hill hint hire hold hole holy home hood hook hope horn hose host hour huge hull hung hunt hurt idea idle inch into iron isle item jade jail jest join joke jump just keen keep kept kick kind king kiss kite knee knew knit knob knot know lace lack lady laid lake lamb lamp land lane last late lawn lead leaf lean leap left lend lens less liar lice lick life lift like lily limb lime line link lion list live load loaf loan lock loft lone long look loop lord lose loss lost loud love luck lump lung made mail main make male mall many mare mark mask mast mate maze meal mean meat meet melt menu mere mesh mild mile milk mill mind mine mint miss mist moat mode mold mole mood moon more moss most moth move much mule must myth nail name navy near neat neck need nest news next nice nine node none noon norm nose note noun nude oath obey odor once only onto open oral oven over pace pack page paid pail pain pair pale palm pane park part pass past path peak pear peel peer pest pick pier pike pile pine pink pipe plan play plea plot plow plug plum poem poet pole poll pond pony pool poor pore pork port pose post pour pray prey pull pump pure push race rack raft rage raid rail rain rake ramp rang rank rare rate read real rear reed reef rein rely rent rest rice rich ride ring riot rise risk road roam roar robe rock rode role roll roof room root rope rose rose ruby rude ruin rule rush rust sack safe sage said sail sake sale salt same sand sang save seal seam seat seed seek seem seen self sell send sent shed ship shoe shop shot show shut sick side sigh sign silk sing sink site size skin slab slam slap sled slid slim slip slot slow snap snow soak soap soar sock sofa soft soil sold sole some song soon sore sort soul soup sour span spin spot star stay stem step stew stir stop such suit sung sure swan swim tail take tale talk tall tame tank tape task team tear tell tend tent term test text than that them then they thin this tide tidy tile till time tint tiny tire toad told toll tomb tone took tool torn tour town trap tray tree trim trio trip true tube tuna tune turn twin type ugly unit upon urge used user vain vase vast veil vein vent verb very vest vote wade wage wail wait wake walk wall wand want ward warm warn wash wave weak wear weed week well went were west what when whip wide wife wild will wind wine wing wipe wire wise wish with woke wolf wood wool word wore work worm wrap yard yarn year yell yoga your zero zone
about above actor acute adapt adult after again agent agree ahead alarm album alert alien align alike alive allow alone along alter amber among angel anger angle angry ankle apart apple apply apron arena argue arise armor aroma arrow aside asset atlas attic audio avoid awake award aware awful bacon badge baker baste beach beard beast began begin being below bench berry birth black blade blame blank blast blaze bleak blend bless blind blink bliss block blond blood bloom blown board boast bonus boost booth bound brain brake brand brass brave bread break breed brick bride brief bring brisk broad broke brook broom brown brush build built bunch burst cabin cable camel canal candy canoe cargo carry carve catch cause cease chain chair chalk charm chart chase cheap check cheek cheer chess chest chief child chill chime choir chord chose cider cigar civic claim clash class clean clear clerk click cliff climb cling cloak clock close cloth cloud clown coach coast cobra coral couch cough could count court cover crack craft crane crash crate crawl crazy cream creek crest crime crisp crops cross crowd crown crude cruel crumb crush crust cubic curve cycle daily dairy daisy dance dealt death debut decay decoy delay delta dense depot depth diary dimly diner dirty ditch diver dizzy dodge doing donor doubt dough dozen draft drain drama drank drape drawn dread dream dress dried drift drill drink drive drone drown dwarf dying eager eagle early earth easel eaten ebony eight elbow elder elect elite elope empty enemy enjoy enter entry equal erase error essay ether event every exact exile exist extra fable faint fairy faith false fancy feast fence ferry fetch fever fiber field fiery fifth fifty fight final first flame flank flash flask fleet flesh flint float flock flood floor flour fluid flush flute focus force forge forth forty forum found frame fresh front frost froze fruit fully funny gauge ghost giant given glass gleam glide globe gloom glory glove going grace grade grain grand grant grape graph grasp grass grave gravy great greed green greet grief grill grind groan groom gross group grove grown guard guess guest guide guild habit happy harsh haste hatch haven heart heavy hedge hello hence heron hinge hobby honey honor horse hotel hound house hover human humid humor hurry ideal image imply inbox index inner input irony issue ivory jewel joint judge juice jumbo karma kayak knife knock known label labor ladder lance large laser later laugh layer leafy learn lease least leave ledge legal lemon level lever light lilac limit linen liner lived liver llama lobby local lodge logic loose lorry loved lover lower loyal lucky lunar lunch lying magic major maker manor maple march marsh match mayor meant medal media melon mercy merit merry metal meter might minor minus mirth model moist money month moose moral motor motto mound mount mourn mouse mouth movie muddy music naive nerve never newer night noble noise north notch novel nurse oasis occur ocean offer often olive onion onset opera orbit order organ other otter ought ounce outer owner oxide ozone paint panel panic paper party pasta paste patch pause peace peach pearl pedal penny perch peril petal phase phone photo piano piece pilot pinch pitch pixel pizza place plain plane plank plant plate plaza plead pluck plumb plume plush poems point polar porch pound power press price pride prime print prior prism prize probe proof proud prove prune pulse punch pupil puppy purse quack quail quake queen query quest queue quick quiet quilt quite quota quote radar radio rainy raise rally ranch range rapid raven razor reach react ready realm rebel refer reign relax relay renew reply rhyme ridge rifle right rigid rinse ripen risen risky rival river roast robin robot rocky rogue roost rouge rough round route royal rugby ruler rural rusty saint salad salon salsa sandy sauce sauna scale scarf scene scent scone scoop scope score scout scrap screw sense serve setup seven shade shady shaft shake shall shame shape share shark sharp shave sheep sheet shelf shell shift shine shiny shirt shock shore short shout shown shrub sight silly since siren sixth sixty skate skill skirt skull slate sleep slice slide slope smart smell smile smoke snack snail snake sneak solar solid solve sorry sound south space spade spare spark speak spear speed spell spend spent spice spike spill spine spite split spoke spoon sport spray squad stack staff stage stain stair stake stale stall stamp stand stare start state steak steal steam steel steep steer stern stick stiff still sting stock stone stood stool store storm story stove strap straw stray strip stuck study stuff style sugar suite sunny super surge swamp swarm swear sweat sweep sweet swept swift swing sword table taken taste teach tease teeth tempo tenor tense thank theft their theme there these thick thief thing think third thorn those three threw throw thumb tiger tight timer tired title toast today token tonic tooth topic torch total touch tough tower toxic trace track trade trail train trait tramp trash tread treat trend trial tribe trick tried troop trout truck truly trunk trust truth tulip tumor tuner twice twist ulcer uncle under unify union unite unity until upper upset urban usage usual utter valid value valve vapor vault venue verse video vigor vinyl viola viral virus visit vital vivid vocal voice voter wagon waist waste watch water weary weave wedge weigh weird whale wheat wheel where which while whirl white whole whose widen widow width wield witch woman women woods world worry worse worst worth would wound woven wrath wreck wrist write wrong wrote yacht yearn yeast yield young youth zebra
"""
CW_WORDS_1 = """
abe ado aft ail ale alp amp ani apt asp auk awl bah bod boa bog bra cad cod cog cot cox cud dab dew doe don dud eel eke emu ere ewe fad fen fez fib fob gab gad gal gee gnu goa hag hem hex hew hob hoe ire jab jib jot kea keg lag lam lax lea lee lei lob lox lug maw mew moo mow nab nag nib nit oaf oho ohm orc ova pas pew pix pox pry psi pus pyx rho roe rue rye sac sax shh sic sob sty tad tat tee tic tom tor tot tsk tux ump vex wan wok wry yaw yew yon zag zen
abet aeon agar alee aloe amen anon ante arty asea awry babe bane bard beau bier bile bloc boon brat brew brim brow bunt buoy burr cant char chic cite clad cola coma coup cove crag cram crux cyst dais dank dean dell dent dewy dire dole dolt dorm dote dour drab dram dray drub duet dupe earl eave ebon ecru eddy elan emir epee etch exam fawn feta fief fife fizz flan flax flog flue foal fray fret gait gala gall garb gash gaunt gild gist glib glum gnat gnaw gong gore grit hilt hoar hone hoop hued idol inky iris irk jamb jeer jilt jolt keel kelp kiln kiwi knelt lair lard lath leer levy lien lilt lint lisp loam lode lore lout lull lure lute lyre mace mane maul mead meek mien mire moan mote muse nape nary nave newt node oboe ogle ogre oleo omen onyx opal oust ouzo pall pang pare pate peat pelt peon pith plod plop pod prod prow puce pyre quay rasp reap rend rive roan rote ruse sate scow sear sect sere shim shod shoo silo silt skew slat sloe slur smog snag snip snob sod sole spar spat sped spur stab stag stud swab swat tarn taut teal teat tern tier tine toga tome tote tusk twig undo urea vale vane veer vial vile void wane wart wean welt whet whim wick wily wren yolk yore
adore aisle alibi aloft altar amaze amiss ample anvil aorta apnea arbor ardor ascot aspen atone attar avail avert baron basil baton bayou beget beret bevel bidet bigot bison blare bleat bliss bloat bluff blurt boast bogus borax bough brawl brawn briar brine brink broth brute buxom cairn caper caret carol caste cater cavil cello chafe chant chasm cheat chide chive cinch civil clamp clout coven covet crass crave creed crepe croak crone crony crypt cumin cynic decal deign deity delve demon denim deter digit dingo dirge ditty dowel dowry dregs droll drool druid dryad duvet eclat edict egret eject elegy elfin emcee enema ennui envoy epoch erode ester ethic etude evade evoke expel fakir farce feint felon femur feral fetid fetus fiend filch filet finch fjord flail flair fleck flier flora fluke foray foyer frail friar frond fudge furor gamut gaudy gauze genre gild girth glean glint gloat gnash gnome golem gorge gouge gourd grail grate gripe grout gruel gruff guile gusto hasty haunt heist helix heron hippo hoist hovel hutch hydra hyena icing idiom idler igloo impel inane inept inert ingot inlet irate islet jaunt jaded joust kiosk knave knell kudos lapel lapse larva latch lathe leech liege lithe livid llama loath locus lofty lunge lurch lusty macho mange manic mauve melee midst mimic mince miser mocha molar mogul moped motif murky musty nadir nasal navel newel niche nymph oaken octet odium offal ombre opine orate ovary ovoid paean pagan pansy parka pecan penal perky pesky picot piety pique plaid pleat plied poise posse prawn primp prong prose prowl psalm pulpy purge pylon quash quell quirk rabid raspy ravel realm recap regal relic remit renal repel rerun resin retch revel rhino riser roach rodeo roost rotor rowdy ruddy runic sable saber sabot satin satyr savor scald scamp scant scold scour scowl screed scrub sepia serum shard shawl sheaf shied shire shoal shrew sinew siren skiff skulk slack slake slang sleet slick slosh sloth slump slunk smirk smite smock snare sneer snide snipe snoop snore snout sober sonar sooth spasm spawn spelt spiel spire splay spore sprig spurn squat staid stalk stash steed stein stoic stoke stomp stork stout strut stump stung stunt suave sulky surly swath swill swoon swoop taffy talon tamer tapir tardy taunt tawny tepid terse thane thong thyme tiara tibia tilde tithe toady topaz totem trawl tress triad trite troll truce tryst tunic tutor twang tweed udder ulcer umbra unfit unlit usher usurp uvula valor vaunt vegan venom verge vicar viper visor vixen vogue vouch wafer waltz weald wharf whelp whiff wince wield wrest wring yodel zesty
"""


def cw_wordlist(extra=None, min_len=3, max_len=5):
    """Word -> tier (2 everyday, 1 weaker fill). `extra` is a list of (word, tier)."""
    words = {}
    for tier, blob in ((1, CW_WORDS_1), (2, CW_WORDS_2)):
        for wd in blob.split():
            if min_len <= len(wd) <= max_len and wd.isalpha():
                words[wd] = tier
    for wd, t in extra or []:
        wd = wd.lower()
        if wd.isalpha() and min_len <= len(wd):
            words[wd] = t
    return words


def cw_slots(grid):
    """Every across and down run of 2+ white cells: list of (dir, r, c, length, cells)."""
    h, w = len(grid), len(grid[0])
    out = []
    for d, (dr, dc) in (("A", (0, 1)), ("D", (1, 0))):
        for r in range(h):
            for c in range(w):
                if grid[r][c] == "#":
                    continue
                pr, pc = r - dr, c - dc
                if 0 <= pr < h and 0 <= pc < w and grid[pr][pc] != "#":
                    continue
                cells = []
                rr, cc = r, c
                while rr < h and cc < w and grid[rr][cc] != "#":
                    cells.append((rr, cc))
                    rr, cc = rr + dr, cc + dc
                if len(cells) >= 2:
                    out.append((d, r, c, len(cells), cells))
    return out


def cw_runs_ok(grid, min_len, max_len):
    """No white run (across or down) shorter than min_len or longer than max_len, counting single cells too."""
    h, w = len(grid), len(grid[0])
    for lines in ([grid[r] for r in range(h)], [[grid[r][c] for r in range(h)] for c in range(w)]):
        for line in lines:
            run = 0
            for ch in list(line) + ["#"]:
                if ch == "#":
                    if run and not (min_len <= run <= max_len):
                        return False
                    run = 0
                else:
                    run += 1
    return True


def cw_connected(grid):
    h, w = len(grid), len(grid[0])
    whites = [(r, c) for r in range(h) for c in range(w) if grid[r][c] != "#"]
    if not whites:
        return False
    seen, stack = {whites[0]}, [whites[0]]
    while stack:
        r, c = stack.pop()
        for nr, nc in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
            if 0 <= nr < h and 0 <= nc < w and grid[nr][nc] != "#" and (nr, nc) not in seen:
                seen.add((nr, nc))
                stack.append((nr, nc))
    return len(seen) == len(whites)


def cw_blocks(rng, size, min_len=3, max_len=5, extra=0, tries=50):
    """Symmetric (180-degree) block pattern: blocks break every run longer than max_len, then `extra` more pairs;
    each block pair kept only if every run stays min_len..max_len-or-longer-pending and white cells stay connected."""
    g = [["." for _ in range(size)] for _ in range(size)]

    def runs_short_ok():
        return cw_runs_ok(g, min_len, size)

    def place(r, c):
        mr, mc = size - 1 - r, size - 1 - c
        if g[r][c] == "#" or g[mr][mc] == "#":
            return False
        g[r][c] = g[mr][mc] = "#"
        if runs_short_ok() and cw_connected(g):
            return True
        g[r][c] = g[mr][mc] = "."
        return False

    t = 0
    for _restart in range(tries):
        g[:] = [["." for _ in range(size)] for _ in range(size)]
        while not cw_runs_ok(g, min_len, max_len):
            opts = []
            for _d, _r, _c, n, cells in cw_slots(g):
                if n > max_len:
                    opts += [cells[i] for i in range(n) if all(k == 0 or k >= min_len for k in (i, n - 1 - i))]
            opts = sorted(set(opts))
            for i in range(len(opts) - 1, 0, -1):
                j = rng.below(i + 1)
                opts[i], opts[j] = opts[j], opts[i]
            if not any(place(r, c) for r, c in opts):
                break
        if cw_runs_ok(g, min_len, max_len):
            break
    else:
        return None
    added = 0
    while added < extra and t < 400:
        t += 1
        if place(rng.below(size), rng.below(size)):
            added += 1
    return ["".join(row) for row in g]


def cw_fill(rng, grid, words, nodes=20000):
    """Fill a block pattern from `words` (word -> tier) by backtracking: most-constrained slot first (fewest
    candidates), candidates tried tier-first in seeded order, forward checking that every crossing slot keeps a
    candidate, no word used twice. Returns (filled rows or None, nodes used)."""
    slots = [s for s in cw_slots(grid)]
    by_len = {}
    for wd in words:
        by_len.setdefault(len(wd), []).append(wd)
    for n in by_len:
        lst = sorted(by_len[n])
        keys = [(-words[wd], rng.next64()) for wd in lst]
        by_len[n] = [wd for _k, wd in sorted(zip(keys, lst))]
    index = {}  # (len, pos, letter) -> set of words
    for n, lst in by_len.items():
        for wd in lst:
            for i, ch in enumerate(wd):
                index.setdefault((n, i, ch), set()).add(wd)
    cell_slots = {}
    for si, s in enumerate(slots):
        for cell in s[4]:
            cell_slots.setdefault(cell, []).append(si)
    letters = {}
    assigned = [None] * len(slots)
    used = set()
    left = [nodes]

    allset = {n: set(lst) for n, lst in by_len.items()}
    rank = {wd: i for lst in by_len.values() for i, wd in enumerate(lst)}

    def cands(si):
        """Set of words still fitting slot si (crossing letters, unused)."""
        n, cells = slots[si][3], slots[si][4]
        pool = None
        for i, cell in enumerate(cells):
            ch = letters.get(cell)
            if ch:
                s = index.get((n, i, ch), set())
                pool = s if pool is None else pool & s
                if not pool:
                    return pool
        return (allset.get(n, set()) if pool is None else pool) - used

    def rec():
        if left[0] <= 0:
            return False
        left[0] -= 1
        best, best_c = None, None
        for si in range(len(slots)):
            if assigned[si] is None:
                c = cands(si)
                if best_c is None or len(c) < len(best_c):
                    best, best_c = si, c
                    if not c:
                        return False
        if best is None:
            return True
        cells = slots[best][4]
        for wd in sorted(best_c, key=rank.get):
            newly = [cell for cell in cells if cell not in letters]
            for cell, ch in zip(cells, wd):
                letters[cell] = ch
            assigned[best] = wd
            used.add(wd)
            ok = True
            for cell in newly:
                for sj in cell_slots[cell]:
                    if sj != best and assigned[sj] is None and not cands(sj):
                        ok = False
                        break
                if not ok:
                    break
            if ok and rec():
                return True
            used.discard(wd)
            assigned[best] = None
            for cell in newly:
                del letters[cell]
            if left[0] <= 0:
                return False
        return False

    ok = rec()
    if not ok:
        return None, nodes - left[0]
    rows = ["".join("#" if grid[r][c] == "#" else letters[(r, c)] for c in range(len(grid[0])))
            for r in range(len(grid))]
    return rows, nodes - left[0]


def crossword(seed, size=9, min_len=3, max_len=5, extra=0, tries=20, nodes=20000, words=None):
    """Crossword: symmetric block pattern, then a backtracking fill from the bundled list (or `words`).
    Returns {size, grid, words: [{dir, num, r, c, word, tier}], tries, nodes} or None if no fill in `tries`."""
    if size < 3 or not (2 <= min_len <= max_len):
        raise ValueError("need size >= 3 and 2 <= min_len <= max_len")
    wl = words if words is not None else cw_wordlist(min_len=min_len, max_len=max_len)
    if not any(len(wd) == max_len for wd in wl):
        raise ValueError("no %d-letter words in the list; lower --max-len or add --words" % max_len)
    rng = Rng(seed, "crossword")
    total_nodes = 0
    for t in range(1, tries + 1):
        g = cw_blocks(rng, size, min_len, max_len, extra)
        if g is None:
            continue
        rows, used = cw_fill(rng, g, wl, nodes)
        total_nodes += used
        if rows:
            return {"size": size, "min_len": min_len, "max_len": max_len, "grid": rows,
                    "words": cw_entries(rows, wl), "tries": t, "nodes": total_nodes}
    return None


def cw_entries(rows, wl):
    """Numbered entries in reading order, as a crossword prints them."""
    num, out, nums = 0, [], {}
    slots = cw_slots(rows)
    starts = sorted({(r, c) for _d, r, c, _n, _cells in slots})
    for rc in starts:
        num += 1
        nums[rc] = num
    for d, r, c, n, cells in sorted(slots, key=lambda s: (s[0], nums[(s[1], s[2])])):
        wd = "".join(rows[rr][cc] for rr, cc in cells)
        out.append({"dir": d, "num": nums[(r, c)], "r": r, "c": c, "word": wd, "tier": wl.get(wd, 0)})
    return out


def crossword_stats(puz, words=None):
    """Re-check a filled crossword from its grid alone and score the fill."""
    rows = puz["grid"]
    wl = words if words is not None else cw_wordlist(min_len=2, max_len=99)
    n = len(rows)
    breaks = []
    if any(len(r) != n for r in rows):
        breaks.append("grid not square")
    else:
        for r in range(n):
            for c in range(n):
                if (rows[r][c] == "#") != (rows[n - 1 - r][n - 1 - c] == "#"):
                    breaks.append("blocks not 180-degree symmetric at %d,%d" % (r, c))
                    break
            else:
                continue
            break
    if not cw_runs_ok(rows, puz.get("min_len", 3), 99):
        breaks.append("a white run is shorter than %d" % puz.get("min_len", 3))
    if not cw_connected(rows):
        breaks.append("white cells not connected")
    seen, tiers = set(), []
    entries = cw_entries(rows, wl)
    for e in entries:
        if e["word"] not in wl:
            breaks.append("not a word: %s %d%s" % (e["word"], e["num"], e["dir"]))
        if e["word"] in seen:
            breaks.append("word used twice: %s" % e["word"])
        seen.add(e["word"])
        tiers.append(wl.get(e["word"], 0))
    cells = n * n
    blocks = sum(r.count("#") for r in rows)
    lens = [len(e["word"]) for e in entries]
    letters = "".join(r.replace("#", "") for r in rows)
    return {"rule_breaks": breaks, "words": len(entries), "blocks": blocks, "block_share": round(blocks / cells, 3),
            "mean_len": round(sum(lens) / max(1, len(lens)), 2),
            "fill_score": round(sum(tiers) / max(1, len(tiers)), 3),
            "weak_words": sum(1 for t in tiers if t < 2),
            "distinct_letters": len(set(letters)),
            "scrabbly": sum(1 for ch in letters if ch in "jqxzkvwy")}


def crossword_text(puz):
    out = [" ".join(r) for r in puz["grid"]]
    for d, label in (("A", "Across"), ("D", "Down")):
        out.append(label + ": " + ", ".join("%d %s" % (e["num"], e["word"]) for e in puz["words"] if e["dir"] == d))
    return out


# --- minesweeper: boards a logic solver clears from the first click without a guess

def mine_nbrs(w, h):
    return [[yy * w + xx for yy in range(y - 1, y + 2) for xx in range(x - 1, x + 2)
             if (xx, yy) != (x, y) and 0 <= xx < w and 0 <= yy < h] for y in range(h) for x in range(w)]


def mine_solve(w, h, mines, click, nb=None):
    """Play the board from `click` with logic only: zeros flood open; a number whose unknown neighbours equal
    its missing mines flags them, a satisfied number opens the rest; the subset rule between two numbers
    (B's unknowns contain A's: the difference holds B-A mines); and the global mine count at the end.
    Returns {cleared, opened, flags, passes, subset, global, frontier}; frontier = unknown cells next to
    an opened number when stuck. Never opens a mine: every rule is sound."""
    nb = nb or mine_nbrs(w, h)
    mine = set(mines)
    cnt = [sum(1 for d in nb[c] if d in mine) for c in range(w * h)]
    opened, flags = set(), set()

    def open_(c):
        todo = [c]
        while todo:
            c = todo.pop()
            if c in opened:
                continue
            if c in mine:
                raise AssertionError("solver opened a mine")
            opened.add(c)
            if cnt[c] == 0:
                todo.extend(d for d in nb[c] if d not in opened)

    res = {"cleared": False, "opened": opened, "flags": flags, "passes": 0, "subset": 0, "global": 0, "frontier": []}
    if click in mine:
        return res
    open_(click)
    safe_total = w * h - len(mine)
    while len(opened) < safe_total:
        res["passes"] += 1
        cons = {}
        for c in sorted(opened):
            unk = frozenset(d for d in nb[c] if d not in opened and d not in flags)
            if unk:
                cons[unk] = cnt[c] - sum(1 for d in nb[c] if d in flags)
        progress = False
        for unk, need in cons.items():
            if need == len(unk):
                flags |= unk; progress = True
            elif need == 0:
                for d in sorted(unk):
                    open_(d)
                progress = True
        if not progress:
            by = {}
            for unk in cons:
                for d in unk:
                    by.setdefault(d, []).append(unk)
            for a_ in sorted(cons, key=sorted):
                for b_ in {b for d in a_ for b in by[d]}:
                    if a_ < b_:
                        diff, dn = b_ - a_, cons[b_] - cons[a_]
                        if dn == 0:
                            for d in sorted(diff):
                                open_(d)
                            progress = True
                        elif dn == len(diff):
                            flags |= diff; progress = True
                    if progress:
                        break
                if progress:
                    break
            res["subset"] += progress
        if not progress:
            unknown = [c for c in range(w * h) if c not in opened and c not in flags]
            rem = len(mine) - len(flags)
            if rem == 0:
                for d in unknown:
                    open_(d)
                progress = True
            elif rem == len(unknown):
                flags.update(unknown); progress = True
            res["global"] += progress
        if not progress:
            res["frontier"] = sorted({d for c in opened if cnt[c] for d in nb[c] if d not in opened and d not in flags})
            return res
    res["cleared"] = True
    return res


def mine_3bv(w, h, mines, nb=None):
    """Board 3BV: openings (connected zero areas, with their rim) plus numbers outside any opening, i.e. the
    fewest clicks that clear the board."""
    nb = nb or mine_nbrs(w, h)
    mine = set(mines)
    cnt = [sum(1 for d in nb[c] if d in mine) for c in range(w * h)]
    seen, n = set(), 0
    for c in range(w * h):
        if c in mine or cnt[c] or c in seen:
            continue
        n += 1
        todo = [c]
        while todo:
            e = todo.pop()
            if e in seen:
                continue
            seen.add(e)
            if cnt[e] == 0:
                todo.extend(nb[e])
    return n + sum(1 for c in range(w * h) if c not in mine and c not in seen)


def minesweeper(seed, w=16, h=16, mines=40, click=None, tries=40, repairs=300):
    """Random mines outside the click's 3x3 -> play with logic only -> while stuck, move one unflagged mine on
    the stuck frontier to an unknown cell away from what is opened (the click zone stays clear), replay.
    First board the solver clears wins; None when no try converges."""
    nb = mine_nbrs(w, h)
    cx, cy = click if click else (w // 2, h // 2)
    ci = cy * w + cx
    zone = {ci} | set(nb[ci])
    cells = [c for c in range(w * h) if c not in zone]
    if mines > len(cells):
        raise ValueError("too many mines for the board")
    rng = Rng(seed, "minesweeper")
    for t in range(tries):
        pool = list(cells)
        for i in range(len(pool) - 1, 0, -1):
            j = rng.below(i + 1); pool[i], pool[j] = pool[j], pool[i]
        mset = set(pool[:mines])
        for rep in range(repairs + 1):
            r = mine_solve(w, h, mset, ci, nb)
            if r["cleared"]:
                ms = sorted(mset)
                return {"seed": str(seed), "width": w, "height": h, "mines": ms, "count": mines, "click": [cx, cy],
                        "try": t, "repairs": rep, "passes": r["passes"], "subset": r["subset"], "global": r["global"],
                        "grade": "easy" if not r["subset"] and not r["global"] else "hard" if r["global"] else "medium",
                        "bbbv": mine_3bv(w, h, ms, nb)}
            near = set(r["opened"]) | {d for c in r["opened"] for d in nb[c]}
            src = [c for c in r["frontier"] if c in mset]
            dst = [c for c in range(w * h) if c not in mset and c not in near and c not in zone]
            if not src or not dst:
                break
            mset.discard(src[rng.below(len(src))])
            mset.add(dst[rng.below(len(dst))])
    return None


def mine_text(b, numbers=True):
    w, h, ms = b["width"], b["height"], set(b["mines"])
    nb = mine_nbrs(w, h)
    out = []
    for y in range(h):
        row = ""
        for x in range(w):
            c = y * w + x
            k = sum(1 for d in nb[c] if d in ms)
            row += "*" if c in ms else (str(k) if k and numbers else ".")
        out.append(row)
    return "\n".join(out)


def mine_parse(rows):
    """Rows of '*' (mine) and anything else (safe)."""
    h = len(rows)
    if not h or any(len(r) != len(rows[0]) for r in rows):
        raise ValueError("need equal-length rows")
    w = len(rows[0])
    return w, h, [y * w + x for y in range(h) for x in range(w) if rows[y][x] == "*"]


def mine_stats(b):
    """Re-check: mine count, click zone clear, and a fresh logic-only replay clears the board."""
    w, h, ms = b["width"], b["height"], b["mines"]
    cx, cy = b["click"]
    nb = mine_nbrs(w, h)
    ci = cy * w + cx
    br = []
    if len(set(ms)) != b["count"]:
        br.append("mine count")
    if set(ms) & ({ci} | set(nb[ci])):
        br.append("mine in click zone")
    if not mine_solve(w, h, ms, ci, nb)["cleared"]:
        br.append("needs a guess")
    return {"rule_breaks": br}


def mine_range(cnt, w, h, m, tries):
    made, br, distinct, grades, reps, bv = 0, 0, set(), {}, [], []
    for sd in range(1, cnt + 1):
        b = minesweeper(sd, w, h, m, None, tries)
        if b is None:
            continue
        made += 1
        br += len(mine_stats(b)["rule_breaks"])
        distinct.add(tuple(b["mines"]))
        reps.append(b["repairs"]); bv.append(b["bbbv"])
        grades[b["grade"]] = grades.get(b["grade"], 0) + 1
    p50 = lambda v: sorted(v)[len(v) // 2] if v else None
    return {"seeds": cnt, "made": made, "rule_breaks": br, "distinct": len(distinct), "grades": grades,
            "repairs_p50": p50(reps), "repairs_max": max(reps) if reps else None, "bbbv_p50": p50(bv)}


def main(argv=None):
    p = argparse.ArgumentParser(prog="pcg.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("seed", help="derive a stable sub-seed")
    s.add_argument("parts", nargs="+")

    s = sub.add_parser("noise", help="noise field to PNG + stats")
    s.add_argument("--seed", default="0")
    s.add_argument("--kind", choices=["perlin", "value", "worley", "simplex"], default="perlin")
    s.add_argument("--width", type=int, default=128)
    s.add_argument("--height", type=int, default=128)
    s.add_argument("--scale", type=float, default=0.03)
    s.add_argument("--octaves", type=int, default=5)
    s.add_argument("--lacunarity", type=float, default=2.0)
    s.add_argument("--gain", type=float, default=0.5)
    s.add_argument("--ridged", action="store_true")
    s.add_argument("--warp", type=float, default=0.0, help="domain-warp strength (try 0.5-2; above 3 it turns to static)")
    s.add_argument("--out")

    s = sub.add_parser("scatter", help="layered rock and plant scatter on a noise terrain (Infinigen-style density masks)")
    s.add_argument("--seed", default="0")
    s.add_argument("--width", type=int, default=128)
    s.add_argument("--height", type=int, default=128)
    s.add_argument("--camera", help="x,y,heading_deg: drop what the camera cannot see")
    s.add_argument("--view", type=float, help="view distance with --camera")
    s.add_argument("--fov", type=float, help="field of view in degrees with --camera")
    s.add_argument("--png")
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
        if name == "prefab":
            s.add_argument("--prefabs", help="text file of room templates separated by blank lines; + on the rim = door socket")
            s.add_argument("--rooms", type=int, default=40, help="stop after this many rooms")
            s.add_argument("--stats", action="store_true", help="print the stitch checks as JSON")
            s.add_argument("--range", type=int, default=0, help="checks over seeds 1..N")
        if name == "mission":
            s.add_argument("--length", type=int, default=5)
            s.add_argument("--locks", type=int, default=2)
            s.add_argument("--loops", type=int, default=2)
            s.add_argument("--valves", type=int, default=0, help="one-way valves on loop side paths")
            s.add_argument("--secrets", type=int, default=0, help="hidden shortcuts %% inside a lock region")
            s.add_argument("--json", action="store_true", help="print the mission graph and grid as JSON")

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

    s = sub.add_parser("loot", help="weighted loot rolls (roll, bag or prd) with counts and droughts")
    s.add_argument("file", help="JSON {item: integer weight}")
    s.add_argument("--seed", default="0")
    s.add_argument("-n", type=int, default=20)
    s.add_argument("--mode", choices=["roll", "bag", "prd"], default="roll")
    s.add_argument("--stats", action="store_true", help="print counts and longest droughts only")

    s = sub.add_parser("pieces", help="Tetris-style piece randomizers (random, nes, 7-bag, 14-bag, TGM history) with drought/flood stats")
    s.add_argument("--seed", default="0")
    s.add_argument("-n", type=int, default=70)
    s.add_argument("--mode", choices=PIECE_MODES, default="bag7")
    s.add_argument("--stats", action="store_true", help="stats only, no sequence")
    s.add_argument("--compare", type=int, default=0, help="compare every mode over seeds 1..N")

    s = sub.add_parser("constellation", help="star map: magnitude power law, MST/relative-neighbourhood constellation figures, Markov names, myth blurbs")
    s.add_argument("--seed", default="0")
    s.add_argument("--size", default="120x60", help="sky box WxH")
    s.add_argument("--stars", type=int, default=1500)
    s.add_argument("--limit", type=float, default=4.5, help="stars brighter than this magnitude form figures")
    s.add_argument("--slope", type=float, default=0.6, help="log10 N(<m) slope; 0.6 is a uniform star field")
    s.add_argument("--cut", type=float, default=1.6, help="drop MST edges longer than this x the median")
    s.add_argument("--max-size", type=int, default=10)
    s.add_argument("--json", action="store_true", help="print stars and constellations")
    s.add_argument("--stats", action="store_true", help="stats only")
    s.add_argument("--range", type=int, default=0, help="expressive range over seeds 1..N")

    s = sub.add_parser("ship", help="ship/vehicle deck plan: mirror-symmetric hull from a half-width profile, spine corridor, rooms packed along both sides with doors onto the spine, engine aft and bridge at the bow, airlock; checked sealed and connected; --wreck shears, holes, scatters debris and jams doors, then digs the bridge free")
    s.add_argument("--seed", default="0")
    s.add_argument("--kind", help="freighter, warship or yacht; default picks one")
    s.add_argument("--wreck", action="store_true", help="apply the damage pass")
    s.add_argument("--check", help="re-check a ship JSON file ({grid:[...], wreck:null|{...}})")
    s.add_argument("--json", action="store_true")
    s.add_argument("--stats", action="store_true", help="stats only")
    s.add_argument("--range", type=int, default=0, help="expressive range over seeds 1..N")

    s = sub.add_parser("cards", help="card/deck generator: cards priced against a mana budget (vanilla 2c+1 curve, keyword and effect point costs, rarity premium), curve-targeted deck building, balance stats and an opening-hand Monte Carlo")
    s.add_argument("--seed", default="0")
    s.add_argument("--pool", type=int, default=120, help="cards in the generated pool")
    s.add_argument("--archetype", default="midrange", help="aggro, midrange or control")
    s.add_argument("--size", type=int, default=30)
    s.add_argument("--sims", type=int, default=2000)
    s.add_argument("--card", action="store_true", help="print one card for --seed instead of a deck")
    s.add_argument("--check", help="re-check a card JSON file or a deck JSON file ({cards:[...]})")
    s.add_argument("--json", action="store_true")
    s.add_argument("--stats", action="store_true", help="stats only")
    s.add_argument("--range", type=int, default=0, help="expressive range over seeds 1..N")

    s = sub.add_parser("cocktail", help="cocktail recipe grammar: family ratio templates, ingredient roles picked by flavour affinity with clash rules, ABV/sugar/acid balance bands after dilution, grammar names")
    s.add_argument("--seed", default="0")
    s.add_argument("--family", help="sour, daisy, stirred, old fashioned, highball, spritz, flip, bitter stirred; default picks one")
    s.add_argument("--tries", type=int, default=60)
    s.add_argument("--check", help="re-check a recipe JSON file ({family, ingredients:[{name, oz}]})")
    s.add_argument("--json", action="store_true")
    s.add_argument("--stats", action="store_true", help="stats only")
    s.add_argument("--range", type=int, default=0, help="expressive range over seeds 1..N")

    s = sub.add_parser("crossword", help="crossword fill: 180-degree symmetric blocks, backtracking fill from a bundled word list with most-constrained-slot and forward checking, fill-quality stats")
    s.add_argument("--seed", default="0")
    s.add_argument("--size", type=int, default=9)
    s.add_argument("--min-len", type=int, default=3)
    s.add_argument("--max-len", type=int, default=5, help="longest entry; the bundled list stops at 5")
    s.add_argument("--extra", type=int, default=0, help="extra symmetric block pairs beyond those needed")
    s.add_argument("--tries", type=int, default=20)
    s.add_argument("--nodes", type=int, default=20000, help="search node budget per block pattern")
    s.add_argument("--words", help="word list file: one word per line, optional tier 1 or 2 after it; added to the bundled list")
    s.add_argument("--only-words", action="store_true", help="use --words alone, not the bundled list")
    s.add_argument("--check", help="re-check a filled grid file (rows, # for blocks) against the word list")
    s.add_argument("--json", action="store_true")
    s.add_argument("--stats", action="store_true", help="stats only")
    s.add_argument("--range", type=int, default=0, help="expressive range over seeds 1..N")

    s = sub.add_parser("racetrack", help="closed racing circuit: perturbed convex hull, Catmull-Rom spline, no self-crossing, corner/curvature stats")
    s.add_argument("--seed", default="0")
    s.add_argument("--size", default="100x60", help="box WxH")
    s.add_argument("--points", type=int, default=12)
    s.add_argument("--rough", type=float, default=0.35, help="midpoint displacement as a share of hull edge length")
    s.add_argument("--min-dist", type=float, default=8.0)
    s.add_argument("--max-turn", type=float, default=100.0, help="ease control corners turning more than this (degrees)")
    s.add_argument("--json", action="store_true", help="print control points and path")
    s.add_argument("--stats", action="store_true", help="stats only")
    s.add_argument("--range", type=int, default=0, help="expressive range over seeds 1..N")

    s = sub.add_parser("golf", help="golf hole or course: spline fairway with doglegs, bunkers, water, trees; par from yardage; green reachable in regulation by a shot graph")
    s.add_argument("--seed", default="0")
    s.add_argument("--par", type=int, default=0, choices=(0, 3, 4, 5), help="0 rolls 3/4/5 at 2:5:2")
    s.add_argument("--width", type=int, default=32, help="grid columns (10 yards each)")
    s.add_argument("--holes", type=int, default=0, help="a course of N holes (par 72 mix for 18)")
    s.add_argument("--json", action="store_true", help="print the grid and control points")
    s.add_argument("--stats", action="store_true", help="stats only")
    s.add_argument("--range", type=int, default=0, help="expressive range over seeds 1..N")

    s = sub.add_parser("platform", help="Spelunky-style platformer level: room-grid solution path, random chunks, jump-reachability check and repair")
    s.add_argument("--seed", default="0")
    s.add_argument("--rooms", default="4x4", help="room grid WxH")
    s.add_argument("--room", default="10x8", help="room size in tiles WxH")
    s.add_argument("--jump", type=int, default=3, help="jump height in tiles")
    s.add_argument("--reach", type=int, default=4, help="cells across at jump height")
    s.add_argument("--chunks", type=int, default=4, help="max chunks per room")
    s.add_argument("--stats", action="store_true", help="print the re-check JSON after the level")
    s.add_argument("--json", action="store_true", help="level, path and stats as JSON")
    s.add_argument("--range", type=int, default=0, help="re-check seeds 1..N and summarise")

    s = sub.add_parser("rhythm", help="Euclidean drum rhythms + scale-constrained Markov melody as a note list")
    s.add_argument("--seed", default="0")
    s.add_argument("--steps", type=int, default=16, help="steps per bar")
    s.add_argument("--bars", type=int, default=2)
    s.add_argument("--voices", default="kick:4,snare:2:4,hat:7:1", help="name:hits[:rotation],...")
    s.add_argument("--scale", default="minor", help="|".join(sorted(SCALES)))
    s.add_argument("--root", type=int, default=57, help="tonic MIDI note (57 = A3)")
    s.add_argument("--low", type=int, default=55)
    s.add_argument("--high", type=int, default=79)
    s.add_argument("--hits", type=int, help="melody onsets per bar (default: seeded)")
    s.add_argument("--range", type=int, metavar="N", help="stats over seeds 1..N instead of one rhythm")
    s.add_argument("--wav", metavar="PATH", help="also render the drums and melody to a 16-bit mono WAV")
    s.add_argument("--mp4", metavar="PATH", help="also write an H.264+AAC MP4 whose video lights each part as it plays (avclip.py, needs ffmpeg)")
    s.add_argument("--bpm", type=float, default=110)
    s.add_argument("--mid", metavar="PATH", help="also write the drums (GM, channel 10) and melody as a type 1 MIDI file")

    s = sub.add_parser("chords", help="functional-harmony chord progression (Markov over Roman numerals) voiced SATB with voice-leading checks")
    s.add_argument("--seed", default="0")
    s.add_argument("--length", type=int, default=8)
    s.add_argument("--key", default="C", help=" ".join(NOTE_NAMES))
    s.add_argument("--minor", action="store_true")
    s.add_argument("--cadence", default="authentic", help="|".join(sorted(CADENCES)))
    s.add_argument("--range", type=int, metavar="N", help="stats over seeds 1..N instead of one progression")
    s.add_argument("--wav", metavar="PATH", help="also render the SATB chords to a 16-bit mono WAV")
    s.add_argument("--mp4", metavar="PATH", help="also write an H.264+AAC MP4 whose video lights each part as it plays (avclip.py, needs ffmpeg)")
    s.add_argument("--bpm", type=float, default=80)
    s.add_argument("--mid", metavar="PATH", help="also write the SATB voices as a type 1 MIDI file (one track per voice)")

    s = sub.add_parser("sfx", help="seeded sfxr-style one-shot sound effect (coin, jump, laser, explosion, powerup, hit, blip); --wav renders it")
    s.add_argument("--seed", default="0")
    s.add_argument("--preset", default="coin", help="|".join(SFX_PRESETS))
    s.add_argument("--mutate", type=float, default=0.0, help="0..1: widen every preset range (0 = stay in the preset)")
    s.add_argument("--range", type=int, metavar="N", help="stats over seeds 1..N instead of one sound")
    s.add_argument("--wav", metavar="PATH", help="render the sound to a 16-bit mono WAV")
    s.add_argument("--mp4", metavar="PATH", help="also write an H.264+AAC MP4 whose video lights each part as it plays (avclip.py, needs ffmpeg)")
    s.add_argument("--chip", metavar="NAME", help="obey a chip's limits (NES: 2A03 2 pulse, triangle, noise; GB: DMG 2 pulse, 4-bit wave RAM, noise LFSR; SNES: S-DSP 8 BRR voices, ADSR, noise, echo+FIR; GEN: YM2612 6 FM channels x 4 operators, 8 algorithms + SN76489 3 squares and noise; SID: C64 3 voices, ADSR, ring mod, sync, filter; APPLE2: 1-bit speaker, counted delay loops, pulse-width volume, two-voice duet; PCSPK: 8253 PIT channel 2 square, PWM sample playback; OPL2: AdLib YM3812 9 channels x 2-op FM, 4 waveforms, rhythm mode; SB: Sound Blaster OPL2 FM + one 8-bit PCM DAC (time constant, 64 KB DMA); PAULA: Amiga 4 DMA 8-bit sample channels, period >= 124, volume 0..64, hard stereo, LED filter; 60 Hz driver frames, 50 Hz on PAULA) and render through its channel model and mixer; adds preset jingle (scripts/chip.py)")

    s = sub.add_parser("melody", help="lead melody over a chords progression (chord tones on strong beats, arch contour, cadence); --song layers chords+drums+melody")
    s.add_argument("--seed", default="0")
    s.add_argument("--length", type=int, default=8, help="chords (bars)")
    s.add_argument("--key", default="C", help=" ".join(NOTE_NAMES))
    s.add_argument("--minor", action="store_true")
    s.add_argument("--cadence", default="authentic", help="|".join(sorted(CADENCES)))
    s.add_argument("--low", type=int, default=60)
    s.add_argument("--high", type=int, default=84)
    s.add_argument("--density", type=float, default=1.0, help="0.25-2: higher = more short notes")
    s.add_argument("--range", type=int, metavar="N", help="stats over seeds 1..N instead of one melody")
    s.add_argument("--wav", metavar="PATH", help="render the melody alone to a 16-bit mono WAV")
    s.add_argument("--song", metavar="PATH", help="render chords + bass + drums + melody as one WAV")
    s.add_argument("--mp4", metavar="PATH", help="also write an H.264+AAC MP4 whose video lights each part as it plays (avclip.py, needs ffmpeg)")
    s.add_argument("--voices", default="kick:4,snare:2:4,hat:8", help="drums for --song, name:hits[:rotation],...")
    s.add_argument("--bpm", type=float, default=100)
    s.add_argument("--mid", metavar="PATH", help="also write a type 1 MIDI file: the melody, or with --song chords + bass + drums + melody")

    s = sub.add_parser("quest", help="Doran-Parberry quest: motivation -> strategy -> recursive action tree, all leaves atomic")
    s.add_argument("--seed", default="0")
    s.add_argument("--depth", type=int, default=3, help="recursion bound; deeper nonterminals take their atomic base rule")
    s.add_argument("--motivation", help="|".join(sorted(QUEST_STRATEGIES)) + " (default: seeded)")
    s.add_argument("--json", action="store_true", help="print the tree and stats as JSON")
    s.add_argument("--range", type=int, metavar="N", help="stats over seeds 1..N instead of one quest")

    s = sub.add_parser("creature", help="creature part assembly: body plan tree, typed sockets filled or capped, mirrored limbs, part budget")
    s.add_argument("--seed", default="0")
    s.add_argument("--parts", help="part library JSON (default: built-in; see examples/creature_parts.json)")
    s.add_argument("--budget", type=int, default=14)
    s.add_argument("--depth", type=int, default=4)
    s.add_argument("--json", action="store_true", help="print the node list as JSON")
    s.add_argument("--range", type=int, metavar="N", help="rule checks and variety over seeds 1..N")

    s = sub.add_parser("galaxy", help="spiral-arm galaxy, each star with planets: Titius-Bode-like orbits, frost line, habitable zone")
    s.add_argument("--seed", default="0")
    s.add_argument("--stars", type=int, default=300)
    s.add_argument("--arms", type=int, default=2)
    s.add_argument("--system", type=int, metavar="ID", help="print one star's system only (same as inside the galaxy)")
    s.add_argument("--out", help="write a top-down star map PNG")
    s.add_argument("--json", action="store_true", help="print the whole galaxy as JSON")
    s.add_argument("--range", type=int, metavar="N", help="stats over seeds 1..N instead of one galaxy")

    s = sub.add_parser("streets", help="city street network: Parish-Mueller road growth, snapping, planar graph, blocks from faces")
    s.add_argument("--seed", default="0")
    s.add_argument("--segments", type=int, default=400)
    s.add_argument("--size", type=float, default=1000.0)
    s.add_argument("--branch", type=int, default=35, help="percent chance per side that a road sprouts a street")
    s.add_argument("--out", help="write a map PNG (blocks tinted, highways yellow)")
    s.add_argument("--json", action="store_true", help="print nodes, edges and blocks as JSON")
    s.add_argument("--range", type=int, metavar="N", help="rule checks and variety over seeds 1..N")
    s.add_argument("--field", choices=STREET_FIELDS, help="steer streets along a tensor field (grid districts, radial plazas, or a mix); adds field_alignment_p50")
    s.add_argument("--lots", action="store_true", help="cut building lots along every block edge, a floorplan in each, door facing the street; adds lot checks")
    s.add_argument("--floors", type=int, default=None, metavar="N", help="with lots: floors for every building, 1 to N, tall ones "
                   "clumped near the centre as in real cities; the PNG shows roofs, lighter = higher")

    s = sub.add_parser("affix", help="items with rarity tiers and affixes: exclusion groups, weighted rolls, value budget")
    s.add_argument("file", help="JSON {rarities: {name: {weight, affixes: [lo, hi], budget}}, bases: {name: {weight, value}}, affixes: [{name, kind, group, weight, cost, min, max, stat, min_rarity}]}")
    s.add_argument("--seed", default="0")
    s.add_argument("-n", type=int, default=10)
    s.add_argument("--stats", action="store_true", help="print the expressive-range stats only")

    s = sub.add_parser("texsynth", help="texture synthesis from an exemplar: image quilting (min-error cut) or Efros-Leung sampling, checked by window match")
    s.add_argument("--exemplar", default="bricks", help="text grid or PPM file, or a built-in: " + ", ".join(sorted(TEXSYNTH_EXEMPLARS)))
    s.add_argument("--method", choices=["quilt", "efros"], default="quilt")
    s.add_argument("--seed", default="0")
    s.add_argument("--width", type=int, default=48)
    s.add_argument("--height", type=int, default=24)
    s.add_argument("--patch", type=int, default=5)
    s.add_argument("--overlap", type=int, default=2)
    s.add_argument("-n", type=int, default=2, help="efros neighbourhood half-width")
    s.add_argument("--tol", type=float, default=0.1, help="pick among candidates within (1+tol) of the best error")
    s.add_argument("--window", type=int, default=3, help="k for the k x k window-match check")
    s.add_argument("--stats", action="store_true")
    s.add_argument("--range", type=int, default=0)
    s.add_argument("--out")

    s = sub.add_parser("verse", help="poems in meter and rhyme: couplet, quatrain, trochaic, limerick, sonnet, haiku from a stress-and-rhyme lexicon, re-scanned by an independent checker")
    s.add_argument("--seed", default="0")
    s.add_argument("--form", default="quatrain", choices=sorted(VERSE_FORMS))
    s.add_argument("--scheme", help="custom rhyme scheme like AABBA (space = stanza break); uses --meter")
    s.add_argument("--meter", help="stress pattern per line like 01010101 (iambic tetrameter)")
    s.add_argument("--lexicon", help="JSON list of 'word stress rhyme pos' rows replacing the built-in lexicon")
    s.add_argument("--json", action="store_true")
    s.add_argument("--stats", action="store_true", help="meter, rhyme and grammar re-scan only")
    s.add_argument("--range", type=int, default=0, help="checks and variety over seeds 1..N")
    s.add_argument("--out")

    s = sub.add_parser("conlang", help="constructed language: phoneme inventory, syllable structure, bans, spelling; lexicon, place and person names checked against the phonotactics")
    s.add_argument("--seed", default="0")
    s.add_argument("--words", type=int, default=40)
    s.add_argument("--places", type=int, default=8)
    s.add_argument("--people", type=int, default=8)
    s.add_argument("--json", action="store_true")
    s.add_argument("--stats", action="store_true", help="phonotactic and spelling checks only")
    s.add_argument("--range", type=int, default=0, help="checks and distinctness over seeds 1..N")
    s.add_argument("--out")

    s = sub.add_parser("history", help="faction history: wars, alliances, splits and falls on a region graph, as a dated chronicle checked by replay")
    s.add_argument("--seed", default="0")
    s.add_argument("--regions", type=int, default=16)
    s.add_argument("--factions", type=int, default=4)
    s.add_argument("--years", type=int, default=200)
    s.add_argument("--json", action="store_true", help="full history (map, factions, chronicle) as JSON")
    s.add_argument("--stats", action="store_true", help="replay checks only")
    s.add_argument("--range", type=int, default=0, help="replay checks and variety over seeds 1..N")
    s.add_argument("--out")

    s = sub.add_parser("saga", help="history + conlang + quest: a chronicle with every region, faction and ruler named in one language, and quest hooks from its open threads")
    s.add_argument("--seed", default="0")
    s.add_argument("--regions", type=int, default=16)
    s.add_argument("--factions", type=int, default=4)
    s.add_argument("--years", type=int, default=200)
    s.add_argument("--hooks", type=int, default=3)
    s.add_argument("--depth", type=int, default=2, help="quest recursion bound per hook")
    s.add_argument("--json", action="store_true")
    s.add_argument("--dialogue", action="store_true", help="each quest giver's conversation offering its hooks (dialogue format)")
    s.add_argument("--stats", action="store_true", help="name, hook, quest and giver-dialogue checks only")
    s.add_argument("--range", type=int, default=0, help="checks and variety over seeds 1..N")
    s.add_argument("--out")

    s = sub.add_parser("dialogue", help="branching NPC conversation graph with flag conditions, checked by a state-graph walk: every node reachable, every path ends, no unset flag tested")
    s.add_argument("--seed", default="0")
    s.add_argument("--role", choices=sorted(DLG_ROLES))
    s.add_argument("--topics", type=int, default=4, help="topics on the hub, 1-%d (prerequisites included)" % len(DLG_TOPICS))
    s.add_argument("--check", help="check your own dialogue JSON ({start, nodes: {id: {text, choices: [{text, if, set, goto|end}]}}})")
    s.add_argument("--json", action="store_true")
    s.add_argument("--stats", action="store_true", help="state-graph checks, path count, endings")
    s.add_argument("--range", type=int, default=0, help="checks, path counts and endings over seeds 1..N")
    s.add_argument("--out")

    s = sub.add_parser("ecosim", help="predator/prey/grass agent ecosystem on a torus: population series checked by ledger, coexistence and oscillation over seeds")
    s.add_argument("--seed", default="0")
    for k, v in ECO_DEFAULTS.items():
        s.add_argument("--" + k.replace("_", "-"), type=int, default=v, dest=k)
    s.add_argument("--every", type=int, default=10, help="print every Nth step of the series")
    s.add_argument("--json", action="store_true", help="params, full series, per-step events and final census")
    s.add_argument("--stats", action="store_true", help="ledger checks, outcome and oscillation only")
    s.add_argument("--range", type=int, default=0, help="checks, coexistence rate and period over seeds 1..N")
    s.add_argument("--out")

    s = sub.add_parser("forest", help="forest gap model with light competition: pioneers then shade-tolerant succession, checked by ledger and light re-count")
    s.add_argument("--seed", default="0")
    for k, v in FOREST_DEFAULTS.items():
        s.add_argument("--" + k.replace("_", "-"), type=int, default=v, dest=k)
    s.add_argument("--species", help="JSON file of species (keys as FOREST_SPECIES)")
    s.add_argument("--every", type=int, default=25, help="print every Nth year of the series")
    s.add_argument("--json", action="store_true", help="params, series, per-year events, storms and final trees")
    s.add_argument("--stats", action="store_true", help="ledger and light checks, succession, dominance, thinning")
    s.add_argument("--range", type=int, default=0, help="checks, dominant species and succession rate over seeds 1..N")
    s.add_argument("--out")

    s = sub.add_parser("sokoban", help="Sokoban puzzles by reverse play, each proven solvable by a push-optimal BFS; min pushes = difficulty")
    s.add_argument("--seed", default="0")
    s.add_argument("--width", type=int, default=9)
    s.add_argument("--height", type=int, default=8)
    s.add_argument("--boxes", type=int, default=3)
    s.add_argument("--pulls", type=int, default=300, help="reverse-play steps from the solved state")
    s.add_argument("--tries", type=int, default=20, help="rooms tried; the one with the most pushes wins")
    s.add_argument("--limit", type=int, default=200000, help="solver state cap")
    s.add_argument("--solve", help="XSB level file to solve instead of generating")
    s.add_argument("--json", action="store_true")
    s.add_argument("--range", type=int, default=0, help="checks over seeds 1..N")
    s.add_argument("--populate", action="store_true", help="add enemies m (block) and treasure t (pickups) without changing the push count")
    s.add_argument("--enemies", type=int, default=2)
    s.add_argument("--treasure", type=int, default=3)
    s.add_argument("--out")

    s = sub.add_parser("nonogram", help="nonogram (picross) puzzles: picture -> clues, repaired until line solving alone finds it, uniqueness re-checked by search")
    s.add_argument("--seed", default="0")
    s.add_argument("--width", type=int, default=15)
    s.add_argument("--height", type=int, default=15)
    s.add_argument("--fill", type=float, default=0.55, help="black share before smoothing")
    s.add_argument("--smooth", type=int, default=2, help="majority smoothing passes (blobs, not static)")
    s.add_argument("--sym", action="store_true", help="mirror the picture left-right")
    s.add_argument("--tries", type=int, default=20)
    s.add_argument("--edits", type=int, default=40, help="picture flips allowed per try to remove ambiguity")
    s.add_argument("--solve", help="JSON file {rows, cols} to solve instead of generating")
    s.add_argument("--json", action="store_true")
    s.add_argument("--range", type=int, default=0, help="checks over seeds 1..N")
    s.add_argument("--out")

    s = sub.add_parser("kakuro", help="kakuro (cross sums) puzzles: layout -> digits -> run sums, repaired until the search finds exactly one filling")
    s.add_argument("--seed", default="0")
    s.add_argument("--width", type=int, default=9, help="including the clue row and column")
    s.add_argument("--height", type=int, default=9)
    s.add_argument("--white", type=float, default=0.75, help="white (digit) share before cleanup")
    s.add_argument("--sym", action="store_true", help="180-degree rotational symmetry of the layout")
    s.add_argument("--tries", type=int, default=20)
    s.add_argument("--edits", type=int, default=60, help="digit re-picks per layout to remove a second filling")
    s.add_argument("--min-white", type=float, default=0.35, dest="min_white", help="smallest white share of the interior to keep (0 = any size)")
    s.add_argument("--blank", action="store_true", help="text render without the digits")
    s.add_argument("--solve", help="puzzle JSON (solution rows with '#' for black, any other char white; clues list) to count fillings of")
    s.add_argument("--json", action="store_true")
    s.add_argument("--range", type=int, default=0, help="checks over seeds 1..N")
    s.add_argument("--out")

    s = sub.add_parser("slitherlink", help="slitherlink loop puzzles: grown region -> boundary loop -> cell counts, clues removed while the search finds exactly one loop")
    s.add_argument("--seed", default="0")
    s.add_argument("--width", type=int, default=7)
    s.add_argument("--height", type=int, default=7)
    s.add_argument("--fill", type=float, default=0.5, help="target share of cells inside the loop")
    s.add_argument("--tries", type=int, default=10)
    s.add_argument("--blank", action="store_true", help="text render without the loop")
    s.add_argument("--solve", help="text file of clue rows (0-3 or .) to count loops of")
    s.add_argument("--json", action="store_true")
    s.add_argument("--range", type=int, default=0, help="checks over seeds 1..N")
    s.add_argument("--out")

    s = sub.add_parser("polymaze", help="mazes on hex, polar (circular) or square cell graphs (backtracker, Prim, Wilson) with perfect/solvable checks and SVG")
    s.add_argument("--seed", default="0")
    s.add_argument("--shape", choices=["hex", "polar", "square"], default="hex")
    s.add_argument("--width", type=int, default=12, help="columns (polar: rings)")
    s.add_argument("--height", type=int, default=10, help="rows (ignored for polar)")
    s.add_argument("--algo", choices=["backtrack", "prim", "wilson"], default="backtrack")
    s.add_argument("--braid", type=float, default=0.0, help="share of dead ends opened into loops (0 = perfect maze)")
    s.add_argument("--svg", help="write the maze as SVG")
    s.add_argument("--path", action="store_true", help="draw the solution in the SVG")
    s.add_argument("--json", action="store_true", help="print the whole maze graph, not just the checks")
    s.add_argument("--range", type=int, default=0, help="checks over seeds 1..N")

    s = sub.add_parser("minesweeper", help="minesweeper boards a logic solver clears from the first click without guessing (mines repaired off stuck frontiers)")
    s.add_argument("--seed", default="0")
    s.add_argument("--width", type=int, default=16)
    s.add_argument("--height", type=int, default=16)
    s.add_argument("--mines", type=int, default=40)
    s.add_argument("--click", help="first click x,y (default the centre)")
    s.add_argument("--tries", type=int, default=40)
    s.add_argument("--blank", action="store_true", help="text render with mines only, no numbers")
    s.add_argument("--solve", help="text file of rows ('*' mine, anything else safe) to replay from --click")
    s.add_argument("--json", action="store_true")
    s.add_argument("--range", type=int, default=0, help="checks over seeds 1..N")
    s.add_argument("--out")

    s = sub.add_parser("starbattle", help="star battle puzzles: star layout -> grown regions, repaired until the search finds exactly one placement")
    s.add_argument("--seed", default="0")
    s.add_argument("--size", type=int, default=8)
    s.add_argument("--stars", type=int, default=1, choices=(1, 2))
    s.add_argument("--tries", type=int, default=40)
    s.add_argument("--blank", action="store_true", help="text render without stars")
    s.add_argument("--solve", help="text file of n rows of region letters to count placements of (with --stars)")
    s.add_argument("--json", action="store_true")
    s.add_argument("--range", type=int, default=0, help="checks over seeds 1..N")
    s.add_argument("--out")

    s = sub.add_parser("hashi", help="hashi (bridges) puzzles: grown island network -> bridge totals, kept when the search finds exactly one bridging")
    s.add_argument("--seed", default="0")
    s.add_argument("--width", type=int, default=9)
    s.add_argument("--height", type=int, default=9)
    s.add_argument("--islands", type=int, default=14)
    s.add_argument("--tries", type=int, default=30)
    s.add_argument("--blank", action="store_true", help="text render without bridges")
    s.add_argument("--solve", help="text file of rows (island totals 1-8 or .) to count bridgings of")
    s.add_argument("--json", action="store_true")
    s.add_argument("--range", type=int, default=0, help="checks over seeds 1..N")
    s.add_argument("--out")
    s = sub.add_parser("life", help="Life-like and Generations cellular automata from a rule string (B3/S23, B2/S/C3), period detection")
    s.add_argument("--rule", help="B/S rule (default B3/S23), S/B like 23/3, Generations B2/S/C3 or /2/3, a trailing H (hex) or V (von Neumann), Larger than Life R5,C0,M1,S34..58,B34..45,NM, or a name: " + ", ".join(list(LIFE_RULES) + list(LTL_RULES)))
    s.add_argument("--seed", default="0")
    s.add_argument("--width", type=int, default=64)
    s.add_argument("--height", type=int, default=32)
    s.add_argument("--fill", type=int, default=35, help="percent alive in the starting soup")
    s.add_argument("--steps", type=int, default=200)
    s.add_argument("--wrap", action="store_true", help="torus edges (default: dead border)")
    s.add_argument("--grid", help="start from a pattern file (. dead, # or O alive, or Golly .rle) instead of a soup; an RLE pattern is centred in --width x --height and its rule is used unless --rule is given")
    s.add_argument("--out", help="write the final grid as text")
    s.add_argument("--rle", help="write the final grid as Golly RLE")
    s.add_argument("--png", help="render the final grid")
    s.add_argument("--series", action="store_true", help="include the population per step")
    s.add_argument("--range", type=int, default=0, help="periods, populations and a rule check over seeds 1..N")

    s = sub.add_parser("dress", help="dungeon furniture dressing by room role: tables, torches, chests, rubble on any dungeon grid, never blocking a path")
    s.add_argument("grid", nargs="?", help="grid file (or use --gen)")
    s.add_argument("--gen", choices=list(GENERATORS), help="dress a generator's output instead of a file")
    s.add_argument("--seed", default="0")
    s.add_argument("--width", type=int, default=60)
    s.add_argument("--height", type=int, default=30)
    s.add_argument("--density", type=float, default=1.0, help="furniture multiplier per room (default 1)")
    s.add_argument("--clutter", type=int, default=12, help="1 in N corridor cells gets rubble; 0 for none")
    s.add_argument("--out", help="write the dressed grid as text (stats then go to stdout)")
    s.add_argument("--png", help="render rooms tinted by role with items")
    s.add_argument("--range", type=int, default=0, help="with --gen: rule breaks, roles and item counts over seeds 1..N")

    s = sub.add_parser("autotile", help="blob-47 autotiling bitmask pass over a grid: tile index per cell, coverage of the 47 set")
    s.add_argument("grid", nargs="?", help="grid file (or use --gen)")
    s.add_argument("--gen", choices=list(GENERATORS), help="autotile a generator's output instead of a file")
    s.add_argument("--seed", default="0")
    s.add_argument("--width", type=int, default=60)
    s.add_argument("--height", type=int, default=30)
    s.add_argument("--solid", default=WALL, help="glyphs that count as solid (default #)")
    s.add_argument("--edge", choices=["solid", "empty"], default="solid", help="what lies off the grid")
    s.add_argument("--out", help="write the tile-index grid as text")
    s.add_argument("--png", help="render the tiles 9x per cell")
    s.add_argument("--range", type=int, default=0, help="with --gen: union tile coverage over seeds 1..N")
    s.add_argument("--set", choices=["47", "16", "corner"], default="47",
                   help="47 blob, 16 Wang edge set, corner Wang/marching-squares on the dual grid")
    s.add_argument("--terrain", help="corner set with several terrains: glyph groups low to high, comma-separated, e.g. '~,.,^#'")

    s = sub.add_parser("connect", help="connectivity / path check on a grid file")
    s.add_argument("grid")
    s.add_argument("--start", help="x,y (default: first floor cell)")
    s.add_argument("--goal", help="x,y (default: farthest floor cell)")

    s = sub.add_parser("range", help="expressive range over seeds")
    s.add_argument("generator", choices=list(GENERATORS) + ["rooms"])
    s.add_argument("--seeds", type=int, default=100)
    s.add_argument("--width", type=int, default=60)
    s.add_argument("--height", type=int, default=30)
    s.add_argument("--csv")
    s.add_argument("--diversity", action="store_true", help="add mean pairwise cell difference")
    s.add_argument("--heatmap", help="2D histogram PNG of --x against --y")
    s.add_argument("--x", default="floor_share")
    s.add_argument("--y", default="span_path")
    s.add_argument("--radius", type=float, default=14, help="rooms only: Poisson radius")
    s.add_argument("--loops", type=float, default=0.15, help="rooms only: share of non-tree edges")

    s = sub.add_parser("sheet", help="contact sheet PNG over seeds")
    s.add_argument("generator", choices=list(GENERATORS))
    s.add_argument("--seeds", type=int, default=16)
    s.add_argument("--first", type=int, default=1)
    s.add_argument("--width", type=int, default=60)
    s.add_argument("--height", type=int, default=30)
    s.add_argument("--cols", type=int, default=4)
    s.add_argument("--out", required=True)

    s = sub.add_parser("chunks", help="noise made in shuffled chunks must equal the whole field")
    s.add_argument("--seed", default="0")
    s.add_argument("--kind", choices=["perlin", "value", "worley", "simplex"], default="perlin")
    s.add_argument("--size", type=int, default=16)
    s.add_argument("--count", type=int, default=4)

    s = sub.add_parser("rooms", help="Poisson rooms, Delaunay, MST plus loops")
    s.add_argument("--seed", default="0")
    s.add_argument("--width", type=float, default=100)
    s.add_argument("--height", type=float, default=60)
    s.add_argument("--radius", type=float, default=14)
    s.add_argument("--loops", type=float, default=0.15, help="share of non-tree edges added back")

    s = sub.add_parser("keylock", help="solvability of a key-and-door grid (BFS over cell and keys)")
    s.add_argument("grid")

    s = sub.add_parser("erode", help="hydraulic (droplet) erosion of an fBm heightmap")
    s.add_argument("--seed", default="0")
    s.add_argument("--size", type=int, default=96)
    s.add_argument("--drops", type=int, default=20000)
    s.add_argument("--out")
    s.add_argument("--before")
    s.add_argument("--thermal", type=int, default=0, help="thermal erosion passes after the droplets")
    s.add_argument("--talus", type=float, default=0.01)

    s = sub.add_parser("voronoi", help="Voronoi regions, optional Lloyd relaxation")
    s.add_argument("--seed", default="0")
    s.add_argument("--width", type=int, default=96)
    s.add_argument("--height", type=int, default=64)
    s.add_argument("--sites", type=int, default=24)
    s.add_argument("--relax", type=int, default=0, help="Lloyd relaxation steps (2-3 evens the cells)")
    s.add_argument("--out", help="PNG of the regions")

    s = sub.add_parser("path", help="A* least-cost path on a grid file with glyph costs")
    s.add_argument("grid")
    s.add_argument("--start", help="x,y (default: first floor cell)")
    s.add_argument("--goal", help="x,y (default: last floor cell)")
    s.add_argument("--costs", default="{}", help='JSON glyph costs, e.g. {"~":5,"^":null}')

    s = sub.add_parser("dmap", help="Dijkstra map: distance from sources, farthest cell, flee map")
    s.add_argument("grid")
    s.add_argument("--sources", help="x,y;x,y (default: first floor cell)")
    s.add_argument("--costs", default="{}", help='JSON glyph costs, e.g. {"~":5,"^":null}')
    s.add_argument("--flee", type=float, help="safety map coefficient, e.g. 1.2")
    s.add_argument("--out", help="text grid of distances (base-36 digits, capped at z; # wall, ? unreachable)")

    s = sub.add_parser("populate", help="place enemies, treasure and checkpoints by Dijkstra depth from S")
    s.add_argument("grid", nargs="?", help="grid file (or use --gen)")
    s.add_argument("--gen", choices=list(GENERATORS), help="generate the level instead of reading a file")
    s.add_argument("--seed", default="0")
    s.add_argument("--width", type=int, default=60)
    s.add_argument("--height", type=int, default=30)
    s.add_argument("--enemies", type=int, default=8)
    s.add_argument("--treasure", type=int, default=4)
    s.add_argument("--spawns", type=int, default=2, help="checkpoints P at even depth fractions")
    s.add_argument("--ramp", type=float, default=1.5, help="enemy weight exponent on depth (0 = flat)")
    s.add_argument("--safe", type=float, default=0.15, help="no enemies within this depth fraction of S")
    s.add_argument("--range", type=int, metavar="N", help="with --gen: stats over seeds 1..N instead of one grid")
    s.add_argument("--patrol", type=int, default=0, metavar="K",
                   help="give each enemy a looped patrol of K waypoints (drawn as ',' on floor; routes in JSON)")
    s.add_argument("--leash", type=int, default=8, help="patrol waypoints within this many steps of the post")
    s.add_argument("--out")

    s = sub.add_parser("roads", help="rivers by flow accumulation, towns joined by slope-aware A* roads with bridges")
    s.add_argument("--seed", default="0")
    s.add_argument("--width", type=int, default=96)
    s.add_argument("--height", type=int, default=64)
    s.add_argument("--towns", type=int, default=6)
    s.add_argument("--sea", type=float, default=0.25, help="share of cells under sea level")
    s.add_argument("--river", type=float, default=0.012, help="drainage share of the map that makes a river cell")
    s.add_argument("--slope", type=float, default=40.0, help="cost per unit rise (0 = slope-blind)")
    s.add_argument("--bridge", type=float, default=6.0, help="extra cost per river cell crossed")
    s.add_argument("--reuse", type=float, default=0.5, help="cost factor on cells already road")
    s.add_argument("--range", type=int, metavar="N", help="stats over seeds 1..N instead of one map")
    s.add_argument("--sheet", help="contact sheet PNG of the seeds (with --range) or the one map")
    s.add_argument("--out", help="grid text file")

    s = sub.add_parser("determinism", help="run a pcg.py command twice and compare")
    s.add_argument("rest", nargs=argparse.REMAINDER)

    a = p.parse_args(argv)

    if a.cmd == "seed":
        print(seed_int(*a.parts))
    elif a.cmd == "noise":
        noise_field(a)
    elif a.cmd == "scatter":
        cam = [float(v) for v in a.camera.split(",")] if a.camera else None
        res = scatter(a.seed, a.width, a.height, cam, a.view, a.fov)
        if a.png:
            scatter_png(a.png, res, a.width, a.height)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(json.dumps(res))
        print(json.dumps({k: v for k, v in res.items() if k != "points"}))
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
    elif a.cmd == "mission":
        grid, graph = mission_plan(a.seed, a.width, a.height, a.length, a.locks, a.loops,
                                   valves=a.valves, secrets=a.secrets)
        if a.json:
            text = json.dumps({"graph": graph, "grid": grid, "keylock": keylock(grid) if graph else None})
            if a.out:
                with open(a.out, "w", encoding="utf-8") as f:
                    f.write(text)
            else:
                print(text)
        else:
            emit_grid(grid, a.out)
    elif a.cmd == "texsynth":
        try:
            if a.exemplar in TEXSYNTH_EXEMPLARS:
                ex, rgb = [list(r) for r in TEXSYNTH_EXEMPLARS[a.exemplar]], False
            else:
                ex, rgb = texsynth_read(a.exemplar)
            kw = dict(patch=a.patch, overlap=a.overlap, n=a.n, tol=a.tol)
            if a.range:
                res = texsynth_range(ex, a.range, a.width, a.height, a.method, a.window, rgb, **kw)
                print(json.dumps(res))
                return 0 if res["rule_breaks"] == 0 else 1
            r = texsynth(ex, a.width, a.height, a.seed, a.method, rgb=rgb, **kw)
            if a.stats:
                st = texsynth_stats(ex, r["out"], r["src"], a.window, rgb=rgb, seed=a.seed)
                if r["seams"]:
                    sm = sorted(r["seams"])
                    st.update(seams=len(sm), seam_err_mean=round(sum(sm) / len(sm), 4), seam_err_max=round(sm[-1], 4))
                print(json.dumps(st))
                return 0 if not st["rule_breaks"] else 1
            texsynth_emit(r["out"], rgb, a.out)
        except (OSError, ValueError, UnicodeDecodeError) as e:
            p.error(f"texsynth: {e}")
    elif a.cmd == "verse":
        try:
            lexicon = None
            if a.lexicon:
                with open(a.lexicon, encoding="utf-8") as f:
                    lexicon = json.load(f)
                if not isinstance(lexicon, list):
                    raise ValueError("lexicon must be a JSON list of 'word stress rhyme pos' strings")
            if a.meter is not None and (not a.meter or set(a.meter) - set("01")):
                raise ValueError("--meter must be 0s and 1s")
            if a.range:
                res = verse_range(a.range, a.form, lexicon)
                print(json.dumps(res))
                return 0 if res["rule_breaks"] == 0 and res["fails"] == 0 else 1
            v = verse(a.seed, a.form, lexicon, a.scheme, a.meter)
        except (OSError, ValueError) as e:
            p.error(f"verse: {e}")
        if a.stats:
            st = verse_stats(v, lexicon)
            print(json.dumps(st))
            return 0 if not st["rule_breaks"] else 1
        text = json.dumps(v) if a.json else "\n".join(verse_text(v))
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        else:
            print(text)
    elif a.cmd == "conlang":
        if a.words < 1 or a.places < 0 or a.people < 0:
            p.error("conlang: need --words >= 1, --places >= 0, --people >= 0")
        if a.range:
            res = conlang_range(a.range, a.words)
            print(json.dumps(res))
            return 0 if res["rule_breaks"] == 0 else 1
        cl = conlang(a.seed, a.words, a.places, a.people)
        if a.stats:
            st = conlang_stats(cl)
            print(json.dumps(st, ensure_ascii=False))
            return 0 if not st["rule_breaks"] else 1
        text = json.dumps(cl, ensure_ascii=False) if a.json else "\n".join(conlang_text(cl))
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        else:
            sys.stdout.buffer.write((text + "\n").encode("utf-8"))
    elif a.cmd == "history":
        if a.regions < 2 or a.factions < 1 or a.years < 1:
            p.error("history: need --regions >= 2, --factions >= 1, --years >= 1")
        if a.range:
            res = history_range(a.range, a.regions, a.factions, a.years)
            print(json.dumps(res))
            return 0 if res["rule_breaks"] == 0 else 1
        hst = history(a.seed, a.regions, a.factions, a.years)
        if a.stats:
            st = history_stats(hst)
            print(json.dumps(st))
            return 0 if not st["rule_breaks"] else 1
        text = json.dumps(hst) if a.json else "\n".join(history_text(hst))
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        else:
            print(text)
    elif a.cmd == "saga":
        if a.regions < 2 or a.factions < 1 or a.years < 1 or a.hooks < 0:
            p.error("saga: need --regions >= 2, --factions >= 1, --years >= 1, --hooks >= 0")
        if a.range:
            res = saga_range(a.range, a.regions, a.factions, a.years, a.hooks)
            print(json.dumps(res))
            return 0 if res["rule_breaks"] == 0 else 1
        sg = saga(a.seed, a.regions, a.factions, a.years, a.hooks, a.depth)
        if a.stats:
            st = saga_stats(sg)
            st["rule_breaks"] += saga_dialogue_stats(sg, saga_dialogues(sg))
            print(json.dumps(st, ensure_ascii=False))
            return 0 if not st["rule_breaks"] else 1
        if a.dialogue:
            dls = saga_dialogues(sg)
            text = json.dumps(dls, ensure_ascii=False) if a.json else "\n\n".join("\n".join(dialogue_text(d)) for d in dls)
        else:
            text = json.dumps(sg, ensure_ascii=False) if a.json else "\n".join(saga_text(sg))
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        else:
            sys.stdout.buffer.write((text + "\n").encode("utf-8"))
    elif a.cmd == "dialogue":
        if not 1 <= a.topics <= len(DLG_TOPICS):
            p.error("dialogue: --topics must be 1-%d" % len(DLG_TOPICS))
        if a.range:
            res = dialogue_range(a.range, a.role, a.topics)
            print(json.dumps(res))
            return 0 if res["rule_breaks"] == 0 else 1
        if a.check:
            d = read_json(a.check, p, "dialogue JSON")
            if not isinstance(d, dict) or not isinstance(d.get("nodes"), dict) or "start" not in d:
                p.error("dialogue --check: need a JSON object with start and nodes")
            try:
                st = dialogue_stats(d, loops_ok=True)
            except (KeyError, TypeError, AttributeError) as e:
                p.error("dialogue --check: malformed node or choice (%s: %s)" % (type(e).__name__, e))
            print(json.dumps(st))
            return 0 if not st["rule_breaks"] else 1
        d = dialogue(a.seed, a.role, a.topics)
        if a.stats:
            st = dialogue_stats(d)
            print(json.dumps(st))
            return 0 if not st["rule_breaks"] else 1
        text = json.dumps(d) if a.json else "\n".join(dialogue_text(d))
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        else:
            print(text)
    elif a.cmd == "ecosim":
        kw = {k: getattr(a, k) for k in ECO_DEFAULTS}
        if a.w < 3 or a.h < 3 or a.prey < 0 or a.predators < 0 or a.steps < 1 or a.regrow < 1 or a.every < 1 \
                or min(a.prey_gain, a.pred_gain) < 1 or not (0 <= a.prey_birth <= 100 and 0 <= a.pred_birth <= 100):
            p.error("ecosim: need --w/--h >= 3, counts >= 0, --steps/--regrow/--every/gains >= 1, births 0..100")
        if a.range:
            res = ecosim_range(a.range, **kw)
            print(json.dumps(res))
            return 0 if res["rule_breaks"] == 0 else 1
        sim = ecosim(a.seed, **kw)
        if a.stats:
            st = ecosim_stats(sim)
            print(json.dumps(st))
            return 0 if not st["rule_breaks"] else 1
        text = json.dumps(sim) if a.json else "\n".join(ecosim_text(sim, a.every))
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        else:
            print(text)
    elif a.cmd == "forest":
        kw = {k: getattr(a, k) for k in FOREST_DEFAULTS}
        if a.w < 5 or a.h < 5 or a.years < 1 or a.every < 1 or min(a.start, a.rain, a.shade1, a.shade2, a.storm, a.storm_r) < 0:
            p.error("forest: need --w/--h >= 5, --years/--every >= 1, other values >= 0")
        if a.species:
            try:
                kw["species"] = json.loads(read_text(a.species, p, "species file"))
                need = set(FOREST_SPECIES["oak"])
                if not kw["species"] or any(not need <= set(v) for v in kw["species"].values()):
                    raise ValueError
            except ValueError:
                p.error("forest: species file must be JSON {name: {%s}}" % ", ".join(sorted(FOREST_SPECIES["oak"])))
        if a.range:
            res = forest_range(a.range, **kw)
            print(json.dumps(res))
            return 0 if res["rule_breaks"] == 0 else 1
        sim = forest(a.seed, **kw)
        if a.stats:
            st = forest_stats(sim)
            print(json.dumps(st))
            return 0 if not st["rule_breaks"] else 1
        if a.json:
            text = json.dumps(sim)
        else:
            names = sorted(sim["species"])
            lines = ["year\ttrees\tmean_h\t" + "\t".join(names)]
            for r in sim["series"]:
                if r["t"] % a.every == 0 or r is sim["series"][-1]:
                    lines.append("%d\t%d\t%s\t" % (r["t"], r["trees"], r["mean_h"]) + "\t".join(str(r[n]) for n in names))
            text = "\n".join(lines + [""] + forest_map(sim))
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        else:
            print(text)
    elif a.cmd == "nonogram":
        if a.solve:
            try:
                d = json.loads(read_text(a.solve, p, "clue file"))
                rows, cols = d["rows"], d["cols"]
            except (ValueError, KeyError, TypeError) as e:
                p.error("nonogram: bad clue file: %s" % e)
            n, first, done = nono_count(rows, cols, 2)
            g, sweeps = nono_propagate(rows, cols, [[-1] * len(cols) for _ in rows])
            print(json.dumps({"solutions": n, "unique": n == 1 and done, "search_complete": done,
                              "line_solvable": g is not None and not any(-1 in r for r in g), "sweeps": sweeps,
                              "solution": None if first is None else ["".join("#" if v else "." for v in r) for r in first]}))
            return 0 if n == 1 and done else 1
        if a.width < 2 or a.height < 2 or not 0 < a.fill < 1:
            p.error("nonogram: need a map at least 2x2 and 0 < --fill < 1")
        if a.range:
            res = nonogram_range(a.range, a.width, a.height, a.fill, a.smooth, a.sym, a.tries, a.edits)
            print(json.dumps(res))
            return 0 if res["rule_breaks"] == 0 else 1
        puz = nonogram(a.seed, a.width, a.height, a.fill, a.smooth, a.sym, a.tries, a.edits)
        if puz is None:
            print(json.dumps({"error": "no line-solvable puzzle in %d tries; raise --edits or --tries" % a.tries}))
            return 2
        puz["rule_breaks"] = nonogram_stats(puz)["rule_breaks"]
        text = json.dumps(puz) if a.json else nonogram_text(puz)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                print(text, file=f)
        print(text)
    elif a.cmd == "kakuro":
        if a.solve:
            try:
                d = json.loads(read_text(a.solve, p, "puzzle file"))
                g = [["#" if ch == "#" else "." for ch in r] for r in d["solution"]]
                clues = {(c["dir"], (c["x"], c["y"])): c["sum"] for c in d["clues"]}
                missing = [k for dd, k, _ in kaku_runs(g) if (dd, k) not in clues]
            except (ValueError, KeyError, TypeError, IndexError) as e:
                p.error("kakuro: bad puzzle file: %s" % e)
            if missing:
                p.error("kakuro: runs without a clue at %s" % missing[:3])
            sols, done = kaku_solve(g, clues, 2)
            print(json.dumps({"solutions": len(sols), "unique": len(sols) == 1 and done, "search_complete": done,
                              "solution": kaku_pack(g, sols[0]) if sols else None}))
            return 0 if len(sols) == 1 and done else 1
        if a.width < 3 or a.height < 3 or not 0 < a.white < 1 or not 0 <= a.min_white < 1:
            p.error("kakuro: need a map at least 3x3, 0 < --white < 1 and 0 <= --min-white < 1")
        if a.range:
            res = kakuro_range(a.range, a.width, a.height, a.white, a.sym, a.tries, a.edits, a.min_white)
            print(json.dumps(res))
            return 0 if res["rule_breaks"] == 0 else 1
        puz = kakuro(a.seed, a.width, a.height, a.white, a.sym, a.tries, a.edits, min_white=a.min_white)
        if puz is None:
            print(json.dumps({"error": "no unique kakuro in %d tries; raise --edits or --tries" % a.tries}))
            return 2
        puz["rule_breaks"] = kakuro_stats(puz)["rule_breaks"]
        text = json.dumps(puz) if a.json else kakuro_text(puz, a.blank)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                print(text, file=f)
        print(text)
    elif a.cmd == "slitherlink":
        if a.solve:
            try:
                w, h, clues = slither_parse([r.strip() for r in read_text(a.solve, p, "puzzle file").splitlines() if r.strip()])
            except ValueError as e:
                p.error("slitherlink: bad puzzle file: %s" % e)
            st = {}
            sols, done = slither_count(w, h, clues, 2, 20000, st)
            print(json.dumps({"solutions": len(sols), "unique": len(sols) == 1 and done, "search_complete": done,
                              "grade": slither_grade(st, w, h), "nodes": st["nodes"],
                              "loop": sols[0] if sols else None}))
            return 0 if len(sols) == 1 and done else 1
        if a.width < 2 or a.height < 2 or not 0 < a.fill < 1:
            p.error("slitherlink: need a grid at least 2x2 and 0 < --fill < 1")
        if a.range:
            res = slitherlink_range(a.range, a.width, a.height, a.fill, a.tries)
            print(json.dumps(res))
            return 0 if res["rule_breaks"] == 0 else 1
        puz = slitherlink(a.seed, a.width, a.height, a.fill, a.tries)
        if puz is None:
            print(json.dumps({"error": "no unique slitherlink in %d tries; raise --tries" % a.tries}))
            return 2
        puz["rule_breaks"] = slitherlink_stats(puz)["rule_breaks"]
        text = json.dumps(puz) if a.json else slitherlink_text(puz, a.blank)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                print(text, file=f)
        print(text)
    elif a.cmd == "polymaze":
        if a.width < 2 or (a.shape != "polar" and a.height < 2):
            p.error("polymaze: need --width (and --height) >= 2")
        if not 0 <= a.braid <= 1:
            p.error("polymaze: --braid must be 0..1")
        if a.range:
            res = polymaze_range(a.range, a.shape, a.width, a.height, a.algo, a.braid)
            print(json.dumps(res))
            return 0 if res["rule_breaks"] == 0 else 1
        m = polymaze(a.seed, a.shape, a.width, a.height, a.algo, a.braid)
        out = dict(m) if a.json else {"shape": m["shape"], "algo": m["algo"], "start": m["start"], "end": m["end"]}
        out.update(polymaze_check(m))
        if a.svg:
            with open(a.svg, "w", encoding="utf-8") as f:
                f.write(polymaze_svg(m, a.path))
            out["svg"] = a.svg
        print(json.dumps(out))
    elif a.cmd == "minesweeper":
        click = None
        if a.click:
            try:
                click = tuple(int(v) for v in a.click.split(","))
                assert len(click) == 2
            except (ValueError, AssertionError):
                p.error("minesweeper: --click wants x,y")
        if a.solve:
            try:
                w, h, ms = mine_parse([r.strip() for r in read_text(a.solve, p, "board file").splitlines() if r.strip()])
            except ValueError as e:
                p.error("minesweeper: bad board file: %s" % e)
            cx, cy = click if click else (w // 2, h // 2)
            r = mine_solve(w, h, ms, cy * w + cx)
            print(json.dumps({"no_guess": r["cleared"], "opened": len(r["opened"]), "safe": w * h - len(ms),
                              "subset": r["subset"], "global": r["global"], "stuck_frontier": r["frontier"],
                              "bbbv": mine_3bv(w, h, ms)}))
            return 0 if r["cleared"] else 1
        if a.width < 4 or a.height < 4:
            p.error("minesweeper: need --width and --height >= 4")
        if click and not (0 <= click[0] < a.width and 0 <= click[1] < a.height):
            p.error("minesweeper: --click outside the board")
        if not 0 < a.mines <= a.width * a.height - 9:
            p.error("minesweeper: --mines must be 1..width*height-9")
        if a.range:
            res = mine_range(a.range, a.width, a.height, a.mines, a.tries)
            print(json.dumps(res))
            return 0 if res["rule_breaks"] == 0 else 1
        b = minesweeper(a.seed, a.width, a.height, a.mines, click, a.tries)
        if b is None:
            print(json.dumps({"error": "no no-guess board in %d tries; lower --mines or raise --tries" % a.tries}))
            return 2
        text = json.dumps(dict(b, rows=mine_text(b).splitlines())) if a.json else mine_text(b, not a.blank)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                print(text, file=f)
        print(text)
    elif a.cmd == "starbattle":
        if a.solve:
            try:
                n, reg = star_parse([r.strip() for r in read_text(a.solve, p, "puzzle file").splitlines() if r.strip()])
            except ValueError as e:
                p.error("starbattle: bad puzzle file: %s" % e)
            st = {}
            sols, done = star_count(n, reg, a.stars, 2, 20000, st)
            print(json.dumps({"solutions": len(sols), "unique": len(sols) == 1 and done, "search_complete": done,
                              "nodes": st["nodes"], "solution": sols[0] if sols else None}))
            return 0 if len(sols) == 1 and done else 1
        if a.size < 4 * a.stars + (1 if a.stars == 1 else 2):
            p.error("starbattle: need --size >= 5 for 1 star, >= 10 for 2")
        if a.range:
            res = star_range(a.range, a.size, a.stars, a.tries)
            print(json.dumps(res))
            return 0 if res["rule_breaks"] == 0 else 1
        puz = star_battle(a.seed, a.size, a.stars, a.tries)
        if puz is None:
            print(json.dumps({"error": "no unique star battle in %d tries; raise --tries" % a.tries}))
            return 2
        puz["rule_breaks"] = star_stats(puz)["rule_breaks"]
        text = json.dumps(puz) if a.json else star_text(puz, a.blank)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                print(text, file=f)
        print(text)
    elif a.cmd == "hashi":
        if a.solve:
            try:
                w, h, pts, need = hashi_parse([r.strip() for r in read_text(a.solve, p, "puzzle file").splitlines() if r.strip()])
            except ValueError as e:
                p.error("hashi: bad puzzle file: %s" % e)
            st = {}
            sols, done = hashi_count(pts, need, 2, 20000, st)
            edges, _ = hashi_edges(pts)
            print(json.dumps({"solutions": len(sols), "unique": len(sols) == 1 and done, "search_complete": done,
                              "nodes": st["nodes"],
                              "bridges": [[edges[e][0], edges[e][1], k] for e, k in enumerate(sols[0]) if k] if sols else None}))
            return 0 if len(sols) == 1 and done else 1
        if a.width < 3 or a.height < 3 or a.islands < 2:
            p.error("hashi: need a grid at least 3x3 and --islands >= 2")
        if a.range:
            res = hashi_range(a.range, a.width, a.height, a.islands, a.tries)
            print(json.dumps(res))
            return 0 if res["rule_breaks"] == 0 else 1
        puz = hashi(a.seed, a.width, a.height, a.islands, a.tries)
        if puz is None:
            print(json.dumps({"error": "no unique hashi in %d tries; raise --tries or lower --islands" % a.tries}))
            return 2
        puz["rule_breaks"] = hashi_stats(puz)["rule_breaks"]
        text = json.dumps(puz) if a.json else hashi_text(puz, a.blank)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                print(text, file=f)
        print(text)
    elif a.cmd == "sokoban":
        if a.solve:
            try:
                walls, goals, bx, pl = soko_parse(read_text(a.solve, p, "level file").splitlines())
            except ValueError as e:
                p.error("sokoban: %s" % e)
            sol, states, ex = soko_solve(walls, goals, bx, pl, a.limit)
            print(json.dumps({"solvable": sol is not None, "pushes": None if sol is None else len(sol),
                              "solution": None if sol is None else ["%d,%d%s" % m for m in sol], "states": states, "limit_hit": ex}))
            return 0 if sol is not None else 1
        if a.boxes < 1 or a.width < 5 or a.height < 5:
            p.error("sokoban: need --boxes >= 1 and a map at least 5x5")
        if a.range and a.populate:
            en, tr, br, lv = [], [], 0, 0
            for sd in range(1, a.range + 1):
                lvl = sokoban(sd, a.width, a.height, a.boxes, a.pulls, a.tries, a.limit)
                if lvl is None:
                    continue
                st = sokoban_populate_stats(sokoban_populate(sd, lvl, a.enemies, a.treasure, a.limit), a.limit)
                lv += 1; br += len(st["rule_breaks"]); en.append(st["enemies"]); tr.append(st["treasure"])
            res = {"seeds": a.range, "levels": lv, "rule_breaks": br, "enemies_min": min(en) if en else None,
                   "enemies_total": sum(en), "treasure_min": min(tr) if tr else None, "treasure_total": sum(tr)}
            print(json.dumps(res))
            return 0 if br == 0 else 1
        if a.range:
            res = sokoban_range(a.range, a.width, a.height, a.boxes, a.pulls, a.tries, a.limit)
            print(json.dumps(res))
            return 0 if res["rule_breaks"] == 0 else 1
        lvl = sokoban(a.seed, a.width, a.height, a.boxes, a.pulls, a.tries, a.limit)
        if lvl is None:
            print(json.dumps({"error": "no solvable level in %d tries; raise --tries or the map size" % a.tries}))
            return 2
        if a.populate:
            lvl = sokoban_populate(a.seed, lvl, a.enemies, a.treasure, a.limit)
            lvl["rule_breaks"] = sokoban_populate_stats(lvl, a.limit)["rule_breaks"]
        if a.json:
            print(json.dumps(lvl))
        else:
            emit_grid(lvl["rows"], a.out)
            print(json.dumps({"pushes": lvl["pushes"], "states": lvl["states"]}), file=sys.stderr if not a.out else sys.stdout)
    elif a.cmd == "prefab":
        try:
            pf = prefab_parse(read_text(a.prefabs, p, "prefab file")) if a.prefabs else None
        except ValueError as e:
            p.error("prefab: %s" % e)
        if a.range:
            res = prefab_range(a.range, a.width, a.height, pf, a.rooms)
            print(json.dumps(res))
            return 0 if res["rule_breaks"] == 0 else 1
        g, info = prefab_stitch(a.seed, a.width, a.height, pf, a.rooms)
        emit_grid(g, a.out)
        if a.stats:
            print(json.dumps(prefab_stats(g, info, pf)), file=sys.stderr if not a.out else sys.stdout)
    elif a.cmd in GENERATORS:
        emit_grid(GENERATORS[a.cmd](a.seed, a.width, a.height), a.out)
    elif a.cmd == "wfc":
        ts = read_json(a.tileset, p, "tileset")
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
        gr = read_json(a.file, p, "grammar")
        if not isinstance(gr, dict):
            p.error("grammar: need a JSON object of symbols")
        odd = [k for k, v in gr.items() if not isinstance(v, str)
               and not (isinstance(v, list) and v and all(isinstance(x, str) for x in v))]
        for k in odd:
            del gr[k]
        if a.lint:
            print(json.dumps(dict(grammar_lint(gr, a.origin), **({"not_a_list_of_texts": odd} if odd else {}))))
        else:
            rng = Rng(a.seed, "grammar")
            try:
                for _ in range(a.n):
                    print(expand(gr, a.origin, rng))
            except KeyError as e:
                p.error("grammar: no symbol %s%s (--lint names them all)" % (e, " with a list of texts" * (e.args[0] in odd)))
            except (ValueError, IndexError) as e:
                p.error("grammar: %s" % (e if "over 120" in str(e) else "a # or [ is never closed"))
    elif a.cmd == "loot":
        table = read_json(a.file, p, "loot table")
        try:
            draws = loot(a.seed, table, a.n, a.mode)
        except ValueError as e:
            p.error("loot: %s" % e)
        res = loot_stats(draws, list(table))
        if not a.stats:
            res["draws"] = draws
        print(json.dumps(res))
    elif a.cmd == "pieces":
        if a.n < 1:
            p.error("pieces: -n must be positive")
        if a.compare:
            print(json.dumps(pieces_compare(a.compare, a.n)))
            return 0
        seq = pieces(a.seed, a.n, a.mode)
        res = piece_stats(seq)
        if not a.stats:
            res["sequence"] = "".join(seq)
        print(json.dumps(res))
    elif a.cmd == "ship":
        if a.check:
            obj = json.load(open(a.check, encoding="utf-8"))
            print(json.dumps(ship_stats(obj.get("ship", obj))))
            return 0
        try:
            if a.range:
                print(json.dumps(ship_range(a.range, a.kind, a.wreck)))
                return 0
            sh = ship(a.seed, a.kind)
        except ValueError as e:
            p.error("ship: %s" % e)
        if a.wreck:
            sh = ship_wreck(sh)
        res = ship_stats(sh)
        if a.json:
            res["ship"] = sh
        elif not a.stats:
            print(ship_ascii(sh))
            print("  ".join("%s=%s" % (k, t) for t, k in ship_legend(sh).items()))
        print(json.dumps(res))
        return 0
    elif a.cmd == "cards":
        if a.check:
            obj = json.load(open(a.check, encoding="utf-8"))
            print(json.dumps(deck_stats(obj, sims=a.sims) if "cards" in obj else card_stats(obj)))
            return 0
        if a.card:
            cd = card(a.seed)
            res = card_stats(cd); res["name"] = cd["name"]
            if a.json:
                res["card"] = cd
            elif not a.stats:
                print("%s  (%d mana %s %s)%s  %s" % (cd["name"], cd["cost"], cd["rarity"], cd["type"],
                      "  %d/%d" % (cd["attack"], cd["health"]) if cd["type"] == "minion" else "", cd["text"]))
            print(json.dumps(res)); return 0
        try:
            if a.range:
                rows = []
                for sd in range(1, a.range + 1):
                    pool = card_pool(sd, a.pool)
                    d = deck_build(sd, pool, a.archetype, a.size)
                    st = deck_stats(d, sims=200, seed=sd)
                    st["pool"] = len(pool); st["pool_breaks"] = sum(len(card_stats(c)["rule_breaks"]) for c in pool)
                    st["distinct"] = len({c["id"] for c in d["cards"]}); rows.append(st)
                med = lambda f: sorted(f(r) for r in rows)[len(rows) // 2]
                print(json.dumps({"seeds": a.range, "archetype": a.archetype, "pool_p50": med(lambda r: r["pool"]),
                                  "rule_breaks": sum(len(r["rule_breaks"]) + r["pool_breaks"] for r in rows),
                                  "mean_cost_p50": med(lambda r: r["mean_cost"]), "curve_error_p50": med(lambda r: r["curve_error"]),
                                  "distinct_p50": med(lambda r: r["distinct"]), "on_curve_t2_p50": med(lambda r: r["on_curve"][1]),
                                  "on_curve_t3_p50": med(lambda r: r["on_curve"][2])}))
                return 0
            pool = card_pool(a.seed, a.pool)
            d = deck_build(a.seed, pool, a.archetype, a.size)
        except ValueError as e:
            p.error("cards: %s" % e)
        res = deck_stats(d, sims=a.sims, seed=a.seed)
        res["pool"] = len(pool)
        if a.json:
            res["deck"] = d
        elif not a.stats:
            last = None
            for cd in d["cards"]:
                if cd is last:
                    continue
                n = sum(1 for x in d["cards"] if x is cd); last = cd
                print("%dx %-22s %d %-9s %-6s %s %s" % (n, cd["name"], cd["cost"], cd["rarity"], cd["type"],
                      "%d/%d" % (cd["attack"], cd["health"]) if cd["type"] == "minion" else "   ", cd["text"]))
        print(json.dumps(res))
    elif a.cmd == "cocktail":
        if a.check:
            print(json.dumps(cocktail_stats(json.load(open(a.check, encoding="utf-8")))))
            return 0
        try:
            if a.range:
                rows, recs, fails = [], [], 0
                for sd in range(1, a.range + 1):
                    r = cocktail(sd, family=a.family, tries=a.tries)
                    if r is None:
                        fails += 1; continue
                    recs.append(r); rows.append(cocktail_stats(r))
                med = lambda k: sorted(r[k] for r in rows)[len(rows) // 2] if rows else None
                print(json.dumps({"seeds": a.range, "made": len(recs), "failed": fails,
                                  "distinct_specs": len({json.dumps(r["ingredients"]) for r in recs}),
                                  "distinct_names": len({r["name"] for r in recs}),
                                  "families": len({r["family"] for r in recs}),
                                  "distinct_ingredients": len({i["name"] for r in recs for i in r["ingredients"]}),
                                  "rule_breaks": sum(len(r["rule_breaks"]) for r in rows),
                                  "harmony_p50": med("harmony"), "abv_p50": med("abv"), "tries_p50": sorted(r["tries"] for r in recs)[len(recs) // 2] if recs else None}))
                return 0
            rec = cocktail(a.seed, family=a.family, tries=a.tries)
        except ValueError as e:
            p.error("cocktail: %s" % e)
        if rec is None:
            print(json.dumps({"error": "no balanced recipe in %d tries" % a.tries})); return 1
        res = cocktail_stats(rec)
        res["name"] = rec["name"]
        if a.json:
            res["recipe"] = rec
        elif not a.stats:
            print(chr(10).join(cocktail_text(rec)))
        print(json.dumps(res))
    elif a.cmd == "crossword":
        extra = []
        if a.words:
            for line in open(a.words, encoding="utf-8"):
                parts = line.split()
                if parts:
                    extra.append((parts[0], int(parts[1]) if len(parts) > 1 else 2))
        wl = cw_wordlist(extra, a.min_len, max(a.max_len, 99 if a.check else a.max_len))
        if a.only_words:
            wl = {w.lower(): t for w, t in extra}
        if a.check:
            rows = [ln.strip().lower() for ln in open(a.check, encoding="utf-8") if ln.strip()]
            print(json.dumps(crossword_stats({"grid": rows, "min_len": a.min_len}, wl)))
            return 0
        try:
            if a.range:
                rows, grids, made = [], set(), 0
                for sd in range(1, a.range + 1):
                    puz = crossword(sd, a.size, a.min_len, a.max_len, a.extra, a.tries, a.nodes, wl)
                    if puz:
                        made += 1
                        grids.add("".join(puz["grid"]))
                        st = crossword_stats(puz, wl)
                        st["nodes"], st["tries"] = puz["nodes"], puz["tries"]
                        rows.append(st)
                med = lambda k: sorted(r[k] for r in rows)[len(rows) // 2] if rows else None
                print(json.dumps({"seeds": a.range, "filled": made, "distinct": len(grids),
                                  "rule_breaks": sum(len(r["rule_breaks"]) for r in rows),
                                  "block_share_p50": med("block_share"), "fill_score_p50": med("fill_score"),
                                  "weak_words_p50": med("weak_words"), "nodes_p50": med("nodes"),
                                  "tries_max": max((r["tries"] for r in rows), default=None)}))
                return 0
            puz = crossword(a.seed, a.size, a.min_len, a.max_len, a.extra, a.tries, a.nodes, wl)
        except ValueError as e:
            p.error("crossword: %s" % e)
        if puz is None:
            print(json.dumps({"error": "no fill in %d tries; raise --tries or --nodes, or add --extra blocks" % a.tries}))
            return 1
        res = crossword_stats(puz, wl)
        res.update(tries=puz["tries"], nodes=puz["nodes"])
        if a.json:
            res.update(grid=puz["grid"], entries=puz["words"])
            print(json.dumps(res))
        else:
            if not a.stats:
                print(chr(10).join(crossword_text(puz)))
            print(json.dumps(res))
    elif a.cmd == "constellation":
        try:
            cw, chh = (float(v) for v in a.size.lower().split("x"))
            kw = dict(w=cw, h=chh, stars=a.stars, limit=a.limit, slope=a.slope, cut=a.cut, max_size=a.max_size)
            if a.range:
                rows, shapes = [], set()
                for sd in range(1, a.range + 1):
                    sky = constellation(sd, **kw)
                    shapes.add(json.dumps([c["lines"] for c in sky["constellations"]]))
                    rows.append(constellation_stats(sky))
                med = lambda k: sorted(r[k] for r in rows)[len(rows) // 2]
                print(json.dumps({"seeds": a.range, "distinct": len(shapes),
                                  "rule_breaks": sum(len(r["rule_breaks"]) for r in rows),
                                  "constellations_p50": med("constellations"),
                                  "constellations_min": min(r["constellations"] for r in rows),
                                  "in_figures_p50": med("in_figures"), "loops": sum(r["loops"] for r in rows),
                                  "mag_slope_p50": med("mag_slope")}))
                return 0
            sky = constellation(a.seed, **kw)
        except ValueError as e:
            p.error("constellation: %s" % e)
        res = constellation_stats(sky)
        if a.json:
            res.update(stars_list=sky["stars"], constellation_list=sky["constellations"])
        elif not a.stats:
            print(chr(10).join(constellation_ascii(sky)))
            for c in sky["constellations"]:
                print("%s (%s, %d stars, brightest %s): %s" % (c["name"], c["figure"], len(c["stars"]), c["brightest"], c["myth"]))
        print(json.dumps(res))
    elif a.cmd == "racetrack":
        try:
            tw, th = (float(v) for v in a.size.lower().split("x"))
            kw = dict(w=tw, h=th, points=a.points, rough=a.rough, min_dist=a.min_dist, max_turn=a.max_turn)
            if a.range:
                rows, shapes = [], set()
                for sd in range(1, a.range + 1):
                    tr = racetrack(sd, **kw)
                    shapes.add(json.dumps(tr["path"]))
                    st = racetrack_stats(tr)
                    st["attempt"] = tr["attempt"]
                    rows.append(st)
                med = lambda k: sorted(r[k] for r in rows)[len(rows) // 2]
                print(json.dumps({"seeds": a.range, "distinct": len(shapes),
                                  "rule_breaks": sum(len(r["rule_breaks"]) for r in rows),
                                  "corners_p50": med("corners"), "corners_min": min(r["corners"] for r in rows),
                                  "corners_max": max(r["corners"] for r in rows), "length_p50": med("length"),
                                  "tightest_radius_p50": med("tightest_radius"),
                                  "longest_straight_p50": med("longest_straight"),
                                  "rerolled": sum(1 for r in rows if r["attempt"])}))
                return 0
            tr = racetrack(a.seed, **kw)
        except ValueError as e:
            p.error("racetrack: %s" % e)
        res = racetrack_stats(tr)
        if a.json:
            res.update(control=tr["control"], path=tr["path"])
        elif not a.stats:
            print(chr(10).join(racetrack_ascii(tr)))
        print(json.dumps(res))
    elif a.cmd == "golf":
        try:
            if a.range:
                rows, shapes = [], set()
                for sd in range(1, a.range + 1):
                    hole = golf_hole(sd, par=a.par, width=a.width)
                    shapes.add("".join(hole["grid"]))
                    st = golf_stats(hole)
                    st["attempt"] = hole["attempt"]
                    rows.append(st)
                med = lambda k: sorted(r[k] for r in rows)[len(rows) // 2]
                print(json.dumps({"seeds": a.range, "distinct": len(shapes),
                                  "rule_breaks": sum(len(r["rule_breaks"]) for r in rows),
                                  "par_counts": {str(q): sum(1 for r in rows if r["par"] == q) for q in (3, 4, 5)},
                                  "yards_min": min(r["yards"] for r in rows), "yards_max": max(r["yards"] for r in rows),
                                  "doglegs_p50": med("doglegs"), "bunkers_p50": med("bunkers"),
                                  "water_share": round(sum(1 for r in rows if r["water"]) / float(len(rows)), 2),
                                  "rerolled": sum(1 for r in rows if r["attempt"])}))
                return 0
            if a.holes:
                course = golf_course(a.seed, a.holes, width=a.width)
                res = {"par": course["par"], "yards": course["yards"],
                       "holes": [golf_stats(hl) for hl in course["holes"]]}
                res["rule_breaks"] = sum(len(r["rule_breaks"]) for r in res["holes"])
                if a.json:
                    for r, hl in zip(res["holes"], course["holes"]):
                        r["grid"] = hl["grid"]
                elif not a.stats:
                    for i, r in enumerate(res["holes"]):
                        print("hole %2d  par %d  %3d yd  doglegs %d  bunkers %d%s" % (
                            i + 1, r["par"], r["yards"], r["doglegs"], r["bunkers"], "  water" if r["water"] else ""))
                print(json.dumps(res))
                return 0
            hole = golf_hole(a.seed, par=a.par, width=a.width)
        except ValueError as e:
            p.error("golf: %s" % e)
        res = golf_stats(hole)
        if a.json:
            res.update(control=hole["control"], grid=hole["grid"])
        elif not a.stats:
            print(chr(10).join(reversed(hole["grid"])))
        print(json.dumps(res))
    elif a.cmd == "platform":
        try:
            rw, rh = (int(v) for v in a.rooms.lower().split("x"))
            cw, ch = (int(v) for v in a.room.lower().split("x"))
            kw = dict(rooms_w=rw, rooms_h=rh, room_w=cw, room_h=ch, jump=a.jump, reach=a.reach, chunks=a.chunks)
            if a.range:
                rows, shapes = [], set()
                for sd in range(1, a.range + 1):
                    lv = platform(sd, **kw)
                    shapes.add("\n".join(lv["rows"]))
                    st = platform_stats(lv)
                    st.update(repairs=lv["repairs"], cleared=lv["cleared"])
                    rows.append(st)
                med = lambda k: sorted(r[k] for r in rows)[len(rows) // 2]
                print(json.dumps({"seeds": a.range, "distinct": len(shapes),
                                  "rule_breaks": sum(len(r["rule_breaks"]) for r in rows),
                                  "jumps_p50": med("jumps"), "jumps_max": max(r["jumps"] for r in rows),
                                  "path_rooms_p50": med("path_rooms"), "repaired": sum(1 for r in rows if r["repairs"]),
                                  "cleared": sum(r["cleared"] for r in rows)}))
                return 0
            lv = platform(a.seed, **kw)
        except ValueError as e:
            p.error(str(e))
        st = platform_stats(lv)
        if a.json:
            lv["stats"] = st
            print(json.dumps(lv))
        else:
            print("\n".join(lv["rows"]))
            if a.stats:
                print(json.dumps(st))
    elif a.cmd == "rhythm":
        kw = dict(steps=a.steps, bars=a.bars, voices=a.voices, scale=a.scale, root=a.root,
                  low=a.low, high=a.high, hits=a.hits)
        try:
            if a.range:
                rows = [rhythm_stats(rhythm(sd, **kw), a.low, a.high) for sd in range(1, a.range + 1)]
                mels = {json.dumps([n["midi"] for n in rhythm(sd, **kw)["notes"]]) for sd in range(1, a.range + 1)}
                res = {"seeds": a.range, "distinct_melodies": len(mels),
                       "out_of_range": sum(x["out_of_range"] for x in rows),
                       "out_of_scale": sum(x["out_of_scale"] for x in rows),
                       "ends_on_tonic": sum(x["ends_on_tonic"] for x in rows),
                       "max_leap": max(x["max_leap"] for x in rows),
                       "step_share_p50": sorted(x["step_share"] for x in rows)[len(rows) // 2],
                       "span_p50": sorted(x["span"] for x in rows)[len(rows) // 2]}
            else:
                res = rhythm(a.seed, **kw)
                res["stats"] = rhythm_stats(res, a.low, a.high)
                if a.wav or a.mp4:
                    ev = []
                    res["audio"] = render_rhythm_wav(res, _wav_for(a), bpm=a.bpm, events=ev)
                    _mp4_out(a, res, ev, "roll", "rhythm seed %s" % a.seed)
                if a.mid:
                    res["midi"] = write_midi(a.mid, midi_parts_rhythm(res), bpm=a.bpm, title="rhythm seed %s" % a.seed)
        except ValueError as e:
            p.error("rhythm: %s" % e)
        print(json.dumps(res))
    elif a.cmd == "chords":
        kw = dict(length=a.length, key=a.key, minor=a.minor, cadence=a.cadence)
        try:
            if a.range:
                rs = [chords(sd, **kw) for sd in range(1, a.range + 1)]
                rows = [chords_stats(x) for x in rs]
                res = {"seeds": a.range, "distinct": len({tuple(x["roman"]) for x in rs})}
                for k in ("parallels", "crossings", "spacing", "out_of_range", "doubled_leading", "doubled_third",
                          "retrogressions", "illegal_moves"):
                    res[k] = sum(x[k] for x in rows)
                res["upper_motion_p50"] = sorted(x["upper_motion_mean"] for x in rows)[len(rows) // 2]
                res["common_tone_p50"] = sorted(x["common_tone_share"] for x in rows)[len(rows) // 2]
            else:
                res = chords(a.seed, **kw)
                res["stats"] = chords_stats(res)
                if a.wav or a.mp4:
                    ev = []
                    res["audio"] = render_chords_wav(res, _wav_for(a), bpm=a.bpm, events=ev)
                    _mp4_out(a, res, ev, "roll", "chords %s seed %s" % (res["key"], a.seed))
                if a.mid:
                    res["midi"] = write_midi(a.mid, midi_parts_chords(res), bpm=a.bpm, title="chords %s seed %s" % (res["key"], a.seed))
        except ValueError as e:
            p.error("chords: %s" % e)
        print(json.dumps(res))
    elif a.cmd == "sfx":
        try:
            if a.chip:
                res = _chip_sfx(a)
            elif a.range:
                res = sfx_range(a.range, a.preset, a.mutate)
            else:
                res = sfx(a.seed, a.preset, a.mutate)
                if a.wav or a.mp4:
                    res["audio"] = render_sfx_wav(res, _wav_for(a))
                    _mp4_out(a, res, [], "wave", "sfx %s seed %s" % (a.preset, a.seed))
        except ValueError as e:
            p.error("sfx: %s" % e)
        print(json.dumps(res))
    elif a.cmd == "melody":
        ck = dict(length=a.length, key=a.key, minor=a.minor, cadence=a.cadence)
        mk = dict(low=a.low, high=a.high, density=a.density)
        try:
            if a.range:
                rows, seen = [], set()
                for sd in range(1, a.range + 1):
                    pr = chords(sd, **ck)
                    m = melody(sd, pr, **mk)
                    rows.append(melody_stats(m, pr))
                    seen.add(tuple(n["midi"] for n in m["notes"]))
                med = lambda k: sorted(x[k] for x in rows)[len(rows) // 2]
                res = {"seeds": a.range, "distinct": len(seen),
                       "strong_off_chord": sum(x["strong_off_chord"] for x in rows),
                       "out_of_scale": sum(x["out_of_scale"] for x in rows),
                       "ends_on_root": sum(x["ends_on_root"] for x in rows),
                       "max_leap": max(x["max_leap"] for x in rows),
                       "step_share_p50": med("step_share"), "peak_pos_p50": med("peak_pos"),
                       "span_p50": med("span"), "notes_p50": med("notes")}
            else:
                pr = chords(a.seed, **ck)
                res = melody(a.seed, pr, **mk)
                res["stats"] = melody_stats(res, pr)
                ev = []
                if a.wav or (a.mp4 and not a.song):
                    res["audio"] = render_melody_wav(res, _wav_for(a), bpm=a.bpm, events=ev)
                if a.song:
                    ev = []
                    res["song"] = render_song_wav(pr, res, a.song, bpm=a.bpm, voices=a.voices, events=ev)
                    res["audio"] = res["song"]
                if a.mp4:
                    _mp4_out(a, res, ev, "roll", "%s %s seed %s" % ("song" if a.song else "melody", res["key"], a.seed))
                if a.mid:
                    res["midi"] = write_midi(a.mid, midi_parts_melody(res, pr if a.song else None, a.voices), bpm=a.bpm,
                                              title="%s %s seed %s" % ("song" if a.song else "melody", res["key"], a.seed))
        except ValueError as e:
            p.error("melody: %s" % e)
        print(json.dumps(res))
    elif a.cmd == "quest":
        try:
            if a.range:
                qs = [quest(sd, a.depth, a.motivation) for sd in range(1, a.range + 1)]
                rows = [quest_stats(q) for q in qs]
                med = lambda k: sorted(x[k] for x in rows)[len(rows) // 2]
                print(json.dumps({"seeds": a.range,
                                  "distinct": len({json.dumps(q, sort_keys=True) for q in qs}),
                                  "non_atomic": sum(x["non_atomic"] for x in rows),
                                  "completable": sum(x["completable"] for x in rows),
                                  "within_bound": sum(x["within_bound"] for x in rows),
                                  "actions_p50": med("actions"), "actions_max": max(x["actions"] for x in rows),
                                  "nesting_p50": med("nesting"), "subquests_p50": med("subquests"),
                                  "motivations": dict(sorted(collections.Counter(q["motivation"] for q in qs).items()))}))
            else:
                q = quest(a.seed, a.depth, a.motivation)
                if a.json:
                    q["stats"] = quest_stats(q)
                    print(json.dumps(q))
                else:
                    print(quest_text(q))
        except ValueError as e:
            p.error("quest: %s" % e)
    elif a.cmd == "creature":
        try:
            lib = None
            if a.parts:
                try:
                    with open(a.parts, encoding="utf-8") as f:
                        lib = json.load(f)
                except (OSError, json.JSONDecodeError) as e:
                    raise ValueError("cannot read %s: %s" % (a.parts, e))
                if not isinstance(lib, dict) or not isinstance(lib.get("parts"), dict):
                    raise ValueError("part library needs a \"parts\" object")
            if a.range:
                rows = [creature_stats(creature(sd, lib, a.budget, a.depth), lib) for sd in range(1, a.range + 1)]
                med = lambda k: sorted(x[k] for x in rows)[len(rows) // 2]
                print(json.dumps({"seeds": a.range, "parts_p50": med("parts"), "parts_max": max(x["parts"] for x in rows),
                                  "cost_max": max(x["cost"] for x in rows), "caps_p50": med("caps"),
                                  "distinct_shapes": len({x["shape"] for x in rows}),
                                  "roots": dict(sorted(collections.Counter(x["root"] for x in rows).items())),
                                  "rule_breaks": sum(x["open_sockets"] + x["bad_fit"] + x["asymmetric"] + x["over_budget"] + x["clashes"] for x in rows)}))
            else:
                c = creature(a.seed, lib, a.budget, a.depth)
                print(json.dumps(c) if a.json else creature_text(c) + "\n" + json.dumps(creature_stats(c, lib)))
        except (ValueError, KeyError) as e:
            p.error("creature: %s" % e)
    elif a.cmd == "galaxy":
        try:
            if a.range:
                rows = [galaxy_stats(galaxy(sd, a.stars, a.arms)) for sd in range(1, a.range + 1)]
                med = lambda k: sorted(x[k] for x in rows)[len(rows) // 2]
                print(json.dumps({"seeds": a.range, "arm_fraction_p50": med("arm_fraction"),
                                  "arm_fraction_min": min(x["arm_fraction"] for x in rows),
                                  "planets_p50": med("planets"), "habitable_p50": med("habitable"),
                                  "rule_breaks": sum(x["bad_ratio"] + x["bad_order"] + x["bad_kind"] + x["bad_habitable"] for x in rows)}))
            elif a.system is not None:
                g = galaxy(a.seed, a.stars, a.arms, systems=False)
                if not 0 <= a.system < len(g["stars"]):
                    raise ValueError("--system must be 0-%d" % (len(g["stars"]) - 1))
                st = g["stars"][a.system]
                print(json.dumps(dict(st, system=star_system(a.seed, a.system, st["mass"]))))
            else:
                g = galaxy(a.seed, a.stars, a.arms)
                if a.out:
                    galaxy_png(a.out, g)
                if a.json:
                    print(json.dumps(g))
                else:
                    print(json.dumps(galaxy_stats(g)))
        except ValueError as e:
            p.error("galaxy: %s" % e)
    elif a.cmd == "streets":
        try:
            a.lots = a.lots or a.floors is not None
            if a.range:
                rows, lrows = [], []
                for sd in range(1, a.range + 1):
                    g = streets(sd, a.segments, a.size, branch=a.branch, field=a.field)
                    rows.append(dict(streets_stats(g), align=field_alignment(g)))
                    if a.lots:
                        L = street_lots(g, sd)
                        lrows.append(lots_stats(g, L))
                        if a.floors is not None:
                            lrows[-1].update(floors_stats(lot_floors(L, sd, a.floors)))
                med = lambda k: sorted(x[k] for x in rows)[len(rows) // 2]
                extra = {"lots_p50": sorted(x["lots"] for x in lrows)[len(lrows) // 2],
                         "lots_min": min(x["lots"] for x in lrows),
                         "lot_rule_breaks": sum(x["rule_breaks"] for x in lrows)} if a.lots else {}
                if a.floors is not None:
                    for k in ("floors_max", "floors_p50_centre", "floors_p50_edge", "distance_share", "neighbour_r"):
                        extra[k + "_mid"] = sorted(x.get(k, 0) for x in lrows)[len(lrows) // 2]
                if a.field:
                    extra["field_alignment_p50"] = sorted(x["align"] for x in rows)[len(rows) // 2]
                print(json.dumps(dict({"seeds": a.range, "edges_p50": med("edges"), "blocks_p50": med("blocks"),
                                  "blocks_min": min(x["blocks"] for x in rows),
                                  "dead_ends_p50": med("dead_ends"), "junctions_p50": med("junctions"),
                                  "block_area_p50": med("block_area_p50"),
                                  "distinct_lengths": len({x["total_length"] for x in rows}),
                                  "rule_breaks": sum(x["crossings"] + x["near_duplicate_nodes"] + x["out_of_bounds"]
                                                     + (x["components"] != 1) + (not x["euler_ok"]) for x in rows)}, **extra)))
            else:
                g = streets(a.seed, a.segments, a.size, branch=a.branch, field=a.field)
                L = street_lots(g, a.seed) if a.lots else None
                if a.floors is not None:
                    lot_floors(L, a.seed, a.floors)
                if a.out:
                    streets_png(a.out, g, lots=L)
                if a.json:
                    d = dict(g, blocks=[c for _, c in street_faces(g)[0]])
                    if L:
                        d["lots"] = L["lots"]
                    print(json.dumps(d))
                else:
                    st = streets_stats(g)
                    if a.field:
                        st["field_alignment"] = field_alignment(g)
                    if L:
                        st["lots"] = lots_stats(g, L)
                    if a.floors is not None:
                        st["floors"] = floors_stats(L)
                    print(json.dumps(st))
        except ValueError as e:
            p.error("streets: %s" % e)
    elif a.cmd == "affix":
        spec = read_json(a.file, p, "affix spec")
        try:
            items = affixes(a.seed, spec, a.n)
        except (ValueError, TypeError, AttributeError, KeyError) as e:
            p.error("affix: %s" % e)
        res = affix_stats(items)
        if not a.stats:
            res["items"] = items
        print(json.dumps(res))
    elif a.cmd == "markov":
        names, tries = markov_names(read_text(a.file, p, "word list").split(), a.n, a.order, a.seed)
        print(json.dumps({"names": names, "tries": tries, "note": "training words excluded"}))
    elif a.cmd == "life":
        start = None
        if a.grid:
            lines = read_grid(a.grid, p)
            if a.grid.lower().endswith(".rle") or any(ln.replace(" ", "").startswith("x=") for ln in lines[:20]):
                try:
                    start, rle_rule = life_rle_parse(lines)
                except ValueError as e:
                    p.error("life: %s" % e)
                a.rule = a.rule or rle_rule
                ph, pw = len(start), len(start[0]) if start else 0
                if ph < a.height or pw < a.width:  # RLE patterns are bounding boxes: centre in the field
                    H, W = max(ph, a.height), max(pw, a.width)
                    oy, ox = (H - ph) // 2, (W - pw) // 2
                    field = [[0] * W for _ in range(H)]
                    for y, row in enumerate(start):
                        field[oy + y][ox:ox + pw] = row
                    start = field
            else:
                start = life_parse(lines)
        a.rule = a.rule or "B3/S23"
        try:
            rule = life_rule(a.rule)
        except ValueError as e:
            p.error("life: %s" % e)
        if a.range:
            res = life_range(a.range, a.width, a.height, a.rule, a.fill, a.steps, a.wrap)
            print(json.dumps(res))
            return 0 if res["rule_breaks"] == 0 else 1
        if start:
            wd = max(len(r) for r in start)
            start = [r + [0] * (wd - len(r)) for r in start]
        g, st = life(a.seed, a.width, a.height, rule, a.fill, a.steps, a.wrap, start)
        if not a.series:
            del st["series"]
        if a.out:
            emit_grid(life_text(g), a.out)
        if a.rle:
            emit_grid(life_rle(g, rule), a.rle)
        if a.png:
            life_png(a.png, g, states=rule[2])
        print(json.dumps(st))
    elif a.cmd == "dress":
        if not a.gen and not a.grid:
            p.error("dress needs a grid file or --gen")
        if a.range:
            if not a.gen:
                p.error("dress --range needs --gen")
            bad, items, roles, outs = 0, {}, {}, set()
            for sd in range(1, a.range + 1):
                g2, inf = dress(sd, GENERATORS[a.gen](sd, a.width, a.height), a.density, a.clutter)
                bad += inf["rule_breaks"]
                outs.add("|".join(g2))
                for k, v in inf["items"].items():
                    items[k] = items.get(k, 0) + v
                for k, v in inf.get("roles", {}).items():
                    roles[k] = roles.get(k, 0) + v
            print(json.dumps({"gen": a.gen, "seeds": a.range, "rule_breaks": bad, "distinct": len(outs),
                              "roles": dict(sorted(roles.items())), "items": dict(sorted(items.items()))}))
            return 0 if bad == 0 else 1
        g = GENERATORS[a.gen](a.seed, a.width, a.height) if a.gen else read_grid(a.grid, p)
        out, inf = dress(a.seed, g, a.density, a.clutter)
        if a.png:
            _, owner = dress_rooms([list(r) for r in g])
            dress_png(a.png, out, owner, inf.get("room_role"))
        emit_grid(out, a.out)
        st = {k: inf[k] for k in ("roles", "items", "rejected", "rule_breaks") if k in inf}
        print(json.dumps(st), file=sys.stdout if a.out else sys.stderr)
        return 0 if inf["rule_breaks"] == 0 else 1
    elif a.cmd == "autotile":
        if not a.gen and not a.grid:
            p.error("autotile needs a grid file or --gen")
        if a.range and not a.gen:
            p.error("autotile --range needs --gen")
        edge = a.edge == "solid"
        if a.terrain and a.set != "corner":
            a.set = "corner"
        if a.set != "47":
            corner = a.set == "corner"
            terr = a.terrain.split(",") if a.terrain else None

            def run(g):
                if corner:
                    return wang_corner(g, terr, a.solid, None if a.edge == "solid" else 0)
                return wang_edge(g, a.solid, edge)
            if a.range:
                used, bad, per = set(), 0, []
                for sd in range(1, a.range + 1):
                    t, st = run(GENERATORS[a.gen](sd, a.width, a.height))
                    used |= {x for r in t for x in r if x != -1}
                    bad += st["rule_breaks"]
                    per.append(st["distinct"])
                per.sort()
                print(json.dumps({"gen": a.gen, "set": a.set, "seeds": a.range, "distinct_union": len(used),
                                  "of": st["of"], "distinct_p50": per[len(per) // 2], "distinct_min": per[0],
                                  "rule_breaks": bad}))
                return 0 if bad == 0 else 1
            g = GENERATORS[a.gen](a.seed, a.width, a.height) if a.gen else read_grid(a.grid, p)
            tiles, st = run(g)
            if a.out:
                emit_grid(wang_text(tiles, corner), a.out)
            if a.png and tiles:
                wang_png(a.png, tiles, corner)
            print(json.dumps(st))
            return 0 if st["rule_breaks"] == 0 else 1
        if a.range:
            used, bad, per = set(), 0, []
            for sd in range(1, a.range + 1):
                st = autotile(GENERATORS[a.gen](sd, a.width, a.height), a.solid, edge)[1]
                used |= {int(k) for k in st["hist"]}
                bad += st["rule_breaks"]
                per.append(st["distinct"])
            per.sort()
            print(json.dumps({"gen": a.gen, "seeds": a.range, "distinct_union": len(used), "of": len(BLOB47),
                              "missing": [i for i in range(len(BLOB47)) if i not in used],
                              "distinct_p50": per[len(per) // 2], "distinct_min": per[0], "rule_breaks": bad}))
            return 0 if bad == 0 else 1
        g = GENERATORS[a.gen](a.seed, a.width, a.height) if a.gen else read_grid(a.grid, p)
        tiles, st = autotile(g, a.solid, edge)
        if a.out:
            emit_grid(autotile_text(tiles), a.out)
        if a.png and tiles:
            autotile_png(a.png, tiles)
        print(json.dumps(st))
        return 0 if st["rule_breaks"] == 0 else 1
    elif a.cmd == "connect":
        g = read_grid(a.grid, p)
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
    elif a.cmd == "range" and a.generator == "rooms":
        if a.diversity:
            p.error("--diversity needs a grid generator")
        graphs = [room_graph(sd, a.width, a.height, a.radius, a.loops) for sd in range(1, a.seeds + 1)]
        rows = [dict(room_metrics(g), seed=sd) for sd, g in enumerate(graphs, 1)]
        keys = ["seed", "rooms", "edges", "cycles", "depth", "dead_ends", "mean_degree"]
        if a.csv:
            with open(a.csv, "w", encoding="utf-8", newline="\n") as f:
                f.write(",".join(keys) + "\n")
                for r in rows:
                    f.write(",".join(str(r[k]) for k in keys) + "\n")
        summary = {}
        for k in keys[1:]:
            vals = sorted(r[k] for r in rows)
            q = lambda f: vals[min(len(vals) - 1, int(f * len(vals)))]
            summary[k] = {"p05": q(0.05), "p50": q(0.5), "p95": q(0.95), "min": vals[0], "max": vals[-1]}
        summary["distinct_outputs"] = len({hashlib.sha256(json.dumps(g, sort_keys=True).encode()).hexdigest()
                                           for g in graphs})
        if a.heatmap:
            x = "rooms" if a.x == "floor_share" else a.x
            y = "depth" if a.y == "span_path" else a.y
            summary["heatmap"] = heat_png(a.heatmap, rows, x, y)
        print(json.dumps(summary))
    elif a.cmd == "range":
        rows = []
        for sd in range(1, a.seeds + 1):
            m = grid_metrics(GENERATORS[a.generator](sd, a.width, a.height))
            m["seed"] = sd
            rows.append(m)
        keys = ["seed", "floor_share", "regions", "largest_share", "span_path"]
        keys += [k for k in ("locks", "solve_steps", "valves") if any(k in r for r in rows)]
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
        if a.diversity:
            summary["diversity"] = diversity([GENERATORS[a.generator](sd, a.width, a.height)
                                              for sd in range(1, a.seeds + 1)])
        if a.heatmap:
            summary["heatmap"] = heat_png(a.heatmap, rows, a.x, a.y)
        print(json.dumps(summary))
    elif a.cmd == "sheet":
        grids = [GENERATORS[a.generator](sd, a.width, a.height) for sd in range(a.first, a.first + a.seeds)]
        grid_png(a.out, grids, a.cols)
        print(json.dumps({"out": a.out, "seeds": [a.first, a.first + a.seeds - 1]}))
    elif a.cmd == "chunks":
        r = chunk_check(a.seed, a.kind, a.size, a.count)
        print(json.dumps(r))
        return 0 if r["order_independent"] else 1
    elif a.cmd == "rooms":
        print(json.dumps(room_graph(a.seed, a.width, a.height, a.radius, a.loops)))
    elif a.cmd == "keylock":
        r = keylock(read_grid(a.grid, p))
        print(json.dumps(r))
        return 0 if r["solvable"] else 1
    elif a.cmd == "erode":
        hm = heightmap(a.seed, a.size)
        if a.before:
            write_png(a.before, a.size, a.size, grey_rows(hm))
        moved = erode(hm, a.seed, a.drops)
        th = thermal(hm, a.thermal, a.talus) if a.thermal else 0.0
        if a.out:
            write_png(a.out, a.size, a.size, grey_rows(hm))
        res = {"drops": a.drops, "moved": round(moved, 4), "out": a.out}
        if a.thermal:
            res["thermal_moved"] = round(th, 4)
        print(json.dumps(res))
    elif a.cmd == "roads":
        kw = dict(towns=a.towns, sea=a.sea, river=a.river, slope=a.slope, bridge=a.bridge, reuse=a.reuse)
        if a.range:
            runs = [roads(sd, a.width, a.height, **kw) for sd in range(1, a.range + 1)]
            st = [r[2] for r in runs]
            gm = sorted(x["grade_mean"] or 0 for x in st)
            res = {"seeds": a.range, "connected_share": round(sum(x["connected"] for x in st) / len(st), 3),
                   "towns_min": min(x["towns"] for x in st), "bridges_total": sum(x["bridges"] for x in st),
                   "road_cells_min": min(x["road_cells"] for x in st), "road_cells_max": max(x["road_cells"] for x in st),
                   "grade_mean_p50": gm[len(gm) // 2],
                   "flatter_than_straight_share": round(sum((x["grade_mean"] or 0) < (x["straight_grade_mean"] or 0)
                                                            for x in st) / len(st), 3),
                   "diversity": round(diversity([r[0] for r in runs]), 4)}
            if a.sheet:
                roads_png(a.sheet, [(r[0], r[1]) for r in runs], min(4, len(runs)))
                res["sheet"] = a.sheet
            print(json.dumps(res))
            return 0
        g, hts, st = roads(a.seed, a.width, a.height, **kw)
        emit_grid(g, a.out)
        if a.sheet:
            roads_png(a.sheet, [(g, hts)], 1)
            st["sheet"] = a.sheet
        print(json.dumps(st), file=sys.stderr if not a.out else sys.stdout)
    elif a.cmd == "voronoi":
        g, sites, st = voronoi(a.seed, a.width, a.height, a.sites, a.relax)
        if a.out:
            voronoi_png(a.out, g, a.seed)
            st["out"] = a.out
        print(json.dumps(st))
    elif a.cmd == "path":
        g = read_grid(a.grid, p)
        floors = [(x, y) for y, r in enumerate(g) for x, ch in enumerate(r) if ch != WALL]
        st = tuple(int(v) for v in a.start.split(",")) if a.start else floors[0]
        gl = tuple(int(v) for v in a.goal.split(",")) if a.goal else floors[-1]
        c, pth = astar(g, st, gl, json.loads(a.costs))
        print(json.dumps({"start": st, "goal": gl, "cost": c, "steps": len(pth) - 1 if pth else None}))
        return 0 if c is not None else 1
    elif a.cmd == "dmap":
        g = read_grid(a.grid, p)
        floors = [(x, y) for y, r in enumerate(g) for x, ch in enumerate(r) if ch != WALL]
        src = [tuple(int(v) for v in p_.split(",")) for p_ in a.sources.split(";")] if a.sources else floors[:1]
        d = dijkstra_map(g, src, json.loads(a.costs), a.flee)
        far = max(sorted(d), key=lambda c: d[c]) if d else None
        print(json.dumps({"sources": src, "reachable": len(d), "unreachable": len(floors) - len(d),
                          "max": round(d[far], 3) if d else None, "farthest": far,
                          "mean": round(sum(d.values()) / len(d), 3) if d else None}))
        if a.out:
            dig = "0123456789abcdefghijklmnopqrstuvwxyz"
            lo = min(d.values()) if d else 0
            lines = ["".join(WALL if ch == WALL else ("?" if (x, y) not in d else dig[min(35, int(d[(x, y)] - lo))])
                             for x, ch in enumerate(r)) for y, r in enumerate(g)]
            emit_grid(lines, a.out)
        return 0 if d else 1
    elif a.cmd == "populate":
        if not a.grid and not a.gen:
            p.error("populate: give a grid file or --gen")
        kw = dict(enemies=a.enemies, treasure=a.treasure, spawns=a.spawns, ramp=a.ramp, safe=a.safe)
        if a.range:
            if not a.gen:
                p.error("populate: --range needs --gen")
            rows, pats = [], []
            for sd in range(1, a.range + 1):
                src = GENERATORS[a.gen](sd, a.width, a.height)
                out, st = populate(sd, src, **kw)
                st["rule_breaks"] = len(populate_stats(src, out, a.safe)["rule_breaks"])
                rows.append(st)
                if a.patrol:
                    pats.append(patrol(sd, out, a.patrol, a.leash)[1])
            far = sorted(r["enemy_thirds"][2] / max(1, r["enemies"]) for r in rows)
            dep = sorted(r["enemy_depth_p50"] or 0 for r in rows)
            res = {"seeds": a.range, "enemies_placed_min": min(r["enemies"] for r in rows),
                              "treasure_placed_min": min(r["treasure"] for r in rows),
                              "far_third_share_p50": round(far[len(far) // 2], 3),
                              "enemy_depth_p50": round(dep[len(dep) // 2], 3),
                              "min_enemy_depth": min(r["min_enemy_depth"] or 0 for r in rows),
                              "treasure_dead_end_share": round(sum(r["treasure_dead_ends"] for r in rows) /
                                                               max(1, sum(r["treasure"] for r in rows)), 3),
                   "rule_breaks": sum(r["rule_breaks"] for r in rows)}
            if pats:
                ln = sorted(q["loop_len_p50"] or 0 for q in pats)
                res["patrol"] = {"loop_len_p50": ln[len(ln) // 2], "loop_len_min": ln[0], "loop_len_max": ln[-1],
                                 "static_total": sum(q["static"] for q in pats),
                                 "safe_intrusions_total": sum(q["safe_intrusions"] for q in pats)}
            print(json.dumps(res))
            return 0
        g = GENERATORS[a.gen](a.seed, a.width, a.height) if a.gen else read_grid(a.grid, p)
        out, st = populate(a.seed, g, **kw)
        if "error" not in st:
            st["rule_breaks"] = populate_stats(g, out, a.safe)["rule_breaks"]
        if a.patrol and "error" not in st:
            routes, st["patrol"] = patrol(a.seed, out, a.patrol, a.leash)
            st["routes"] = [[list(c) for c in r] for r in routes]
            out = [list(r) for r in out]
            for r in routes:
                for x, y in r:
                    if out[y][x] == FLOOR:
                        out[y][x] = ","
            out = ["".join(r) for r in out]
        print(json.dumps(st))
        if a.out:
            emit_grid(out, a.out)
        else:
            for line in out:
                sys.stderr.write(line + chr(10))
        return 0 if "error" not in st else 1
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
