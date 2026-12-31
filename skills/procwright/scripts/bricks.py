#!/usr/bin/env python3
# harvestwright: brickpack https://github.com/nicoptere/brickpack MIT - 2026-12-31
"""bricks.py: a shape as a toy-brick build that holds together, for procwright (standard library only).

Provenance: written fresh for procwright (2026-12-31). The idea of tearing down and refilling parts of a brick layout
until all of it hangs together comes from BRICKPACK by @nicoptere (MIT), read as a paper; no code was taken. Theirs
also fits slopes and round parts to the surface; this one uses plain bricks and plates only.

  1. The shape becomes cells of one stud by one stud by one plate (a brick is three plates high): from an OBJ mesh,
     from a sprite (a pixel is 2 studs wide and 5 plates high, which is square), or from a seeded tower or tree.
  2. Cells are filled with parts of one colour, big ones first; a part that ties several parts below together counts
     for more than its size. Colour is free where nobody sees it.
  3. Parts that touch over studs form groups. While there is more than one, a place where a small group meets another
     is cleared, one part is laid across, and the rest is filled again; the result stays when no more cells hang loose
     than before. Then the same without the bridge, as long as it saves parts.
  4. What still hangs loose is left out and counted.

Commands:
  gen SHAPE     tower:SEED, tree:SEED, a sprite (PNG, sprite:KIND:SEED, icon:KIND:SEED) or model.obj
                (--png view, --steps building steps, --ldr file for LDraw viewers, --json)
  sheet KIND    N builds of tower or tree, seeds <seed>-1..N (--png)
  range KIND    stats over many seeds (loose groups, parts, cells left out)
"""
import argparse, colorsys, json, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pcg import Rng, write_png  # noqa: E402
from breed import load_parent  # noqa: E402
from clockwork import raster  # noqa: E402

VERSION = "0.1.0"
# (length, width, height in plates): LDraw number
PARTS = {(1, 1, 3): "3005", (2, 1, 3): "3004", (3, 1, 3): "3622", (4, 1, 3): "3010", (6, 1, 3): "3009", (8, 1, 3): "3008",
         (2, 2, 3): "3003", (3, 2, 3): "3002", (4, 2, 3): "3001", (6, 2, 3): "2456",
         (1, 1, 1): "3024", (2, 1, 1): "3023", (3, 1, 1): "3623", (4, 1, 1): "3710", (6, 1, 1): "3666", (8, 1, 1): "3460",
         (2, 2, 1): "3022", (3, 2, 1): "3021", (4, 2, 1): "3020", (6, 2, 1): "3795", (8, 2, 1): "3034"}
SIZES = sorted({(l, w, h) for l, w, h in PARTS} | {(w, l, h) for l, w, h in PARTS}, key=lambda s: (-s[0] * s[1] * s[2], s))
TIE = 3.0        # what one more part tied together below is worth, in cells
ALONE = 100.0    # and what a part loses that could hold on to others and does not
MOST = 90000     # cells; a full sprite of 64 x 64 has 81,920
BACK = (92, 96, 104)     # parts nobody sees from the front
SIDES = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))


# ---------------------------------------------------------------- shapes: {(x, y, z): colour}, x to the right, y to the
# viewer, z up in plates; colour None: any will do
def tower(seed):
    rng = Rng(str(seed), "bricks", "tower")
    hue = rng.unit()
    stone = _rgb(hue, 0.62, 0.12)
    roof, trim = _rgb(hue + 0.4 + 0.2 * rng.unit(), 0.42, 0.65), _rgb(hue, 0.40, 0.14)
    r, floors, out, z = rng.range(4, 6), rng.range(2, 4), {}, 0
    c = r + 2.0

    def ring(radius, z0, h, colour, inner=0.0):
        for x in range(int(2 * c)):
            for y in range(int(2 * c)):
                d = math.hypot(x + 0.5 - c, y + 0.5 - c)
                if inner <= d <= radius:
                    for k in range(h):
                        out[(x, y, z0 + k)] = colour
    for f in range(floors):
        h = 3 * rng.range(3, 5)
        ring(r + 0.5, z, h, stone, r - 1.6)
        turn = rng.unit() * math.pi
        for k in range(4):                                   # openings, never in the lowest or highest course
            t = turn + k * math.pi / 2
            x, y = int(c + (r - 0.3) * math.cos(t)), int(c + (r - 0.3) * math.sin(t))
            for q in ((x, y), (int(c + (r - 1.3) * math.cos(t)), int(c + (r - 1.3) * math.sin(t)))):
                for k2 in range(3, h - 3):
                    out.pop((q[0], q[1], z + k2), None)
        z += h
        ring(r + 1.2, z, 2, trim)                            # two plates: one alone cannot hold all its corners
        z += 2
        r -= rng.range(0, 1) if r > 3 else 0
    if rng.unit() < 0.5:                                     # a pointed roof or a crown
        top, tall = r + 1.6, rng.range(2, 4)
        for k in range(int(top * tall)):
            ring(max(0.8, top - k / float(tall)), z + k, 1, roof)
    else:
        ring(r + 1.2, z, 3, stone, r - 0.4)
        for x, y, k in [p for p in out if p[2] == z + 2]:
            if int(8 * (math.atan2(y + 0.5 - c, x + 0.5 - c) / (2 * math.pi) + 1)) % 2:
                for j in range(3):
                    out[(x, y, z + 3 + j)] = stone
    return out


def tree(seed):
    rng = Rng(str(seed), "bricks", "tree")
    bark, hue = _rgb(0.07, 0.30, 0.45), (0.27, 0.33, 0.10, 0.93)[rng.range(0, 3)] + 0.04 * rng.unit()
    leaf = [_rgb(hue + 0.03 * k, 0.34 + 0.09 * k, 0.55) for k in range(3)]
    n, c, high, out = 17, 8.5, rng.range(14, 24), {}
    lean = [(rng.unit() - 0.5) * 3 for _ in range(2)]
    ground = _rgb(0.28, 0.32, 0.45)                          # a foot of grass, so that a leaning tree stands
    for x in range(n):
        for y in range(n):
            if math.hypot(x + 0.5 - c, y + 0.5 - c) <= 4.6:
                out[(x, y, -1)] = out[(x, y, -2)] = ground
    for z in range(high + 4):
        wide = 2.1 if z < 4 else 1.5
        x0, y0 = c + lean[0] * z / high, c + lean[1] * z / high
        for x in range(n):
            for y in range(n):
                if math.hypot(x + 0.5 - x0, y + 0.5 - y0) <= wide:
                    out[(x, y, z)] = bark
    for k in range(rng.range(4, 7)):                         # leaf balls around the crown; a plate is 0.4 studs high
        t, far = rng.unit() * 2 * math.pi, 0.0 if k == 0 else 2.0 + 1.5 * rng.unit()
        bx, by, bz = c + lean[0] + far * math.cos(t), c + lean[1] + far * math.sin(t), high + 4 + rng.unit() * 8
        rad = 2.6 + 1.2 * rng.unit()
        for x in range(n):
            for y in range(n):
                for z in range(max(0, int(bz - rad / 0.4)), int(bz + rad / 0.4) + 1):
                    if math.sqrt((x + 0.5 - bx) ** 2 + (y + 0.5 - by) ** 2 + (0.4 * (z + 0.5 - bz)) ** 2) <= rad:
                        out[(x, y, z)] = leaf[k % 3]
    return out


def from_sprite(spec):
    pix = load_parent(spec)
    h = len(pix)
    front = {(2 * x + i, 5 * (h - 1 - y) + k): tuple(c[:3]) for y, r in enumerate(pix) for x, c in enumerate(r) if c is not None
             for i in range(2) for k in range(5)}
    out = {}
    for (x, z), c in front.items():                          # the back row shows at the rim only; elsewhere any colour will do
        rim = any(q not in front for q in ((x - 1, z), (x + 1, z), (x, z - 1), (x, z + 1)))
        out[(x, 1, z)], out[(x, 0, z)] = c, c if rim else None
    return out


def from_obj(path, studs, colour, up="y"):
    """Cells whose middle lies inside the mesh: a vote of three counts of walls crossed, along x, y and z."""
    vs, tris = [], []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            p = line.split()
            if p[:1] == ["v"]:
                x, y, z = (float(v) for v in p[1:4])
                vs.append((x, z, y) if up == "y" else (x, -y, z))
            elif p[:1] == ["f"]:
                ix = [int(q.split("/")[0]) for q in p[1:]]
                ix = [i - 1 if i > 0 else len(vs) + i for i in ix]
                tris += [(ix[0], ix[k], ix[k + 1]) for k in range(1, len(ix) - 1)]
    if not tris or any(not 0 <= i < len(vs) for t in tris for i in t) or not all(math.isfinite(c) for v in vs for c in v):
        raise ValueError("%s holds no usable triangles" % path)
    used = [vs[i] for i in sorted({i for t in tris for i in t})]
    lo, hi = [min(v[k] for v in used) for k in range(3)], [max(v[k] for v in used) for k in range(3)]
    size = max(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]) / float(studs)
    if not size > 0:
        raise ValueError("%s has no extent" % path)
    cell = (size, size, 0.4 * size)
    dims = [max(1, int(math.ceil((hi[k] - lo[k]) / cell[k] - 1e-9))) for k in range(3)]
    if dims[0] * dims[1] * dims[2] > 40 * MOST:
        raise ValueError("too large; lower --studs")
    pts = [tuple((v[k] - lo[k]) / cell[k] for k in range(3)) for v in vs]
    votes = {}
    for ax in range(3):
        u, v = (ax + 1) % 3, (ax + 2) % 3
        hits = {}
        for t in tris:
            a, b, c = (pts[i] for i in t)
            area = (b[u] - a[u]) * (c[v] - a[v]) - (c[u] - a[u]) * (b[v] - a[v])
            if not area:
                continue
            for i in range(max(0, int(min(a[u], b[u], c[u]) - 0.51)), min(dims[u] - 1, int(max(a[u], b[u], c[u]))) + 1):
                for j in range(max(0, int(min(a[v], b[v], c[v]) - 0.51)), min(dims[v] - 1, int(max(a[v], b[v], c[v]))) + 1):
                    pu, pv = i + 0.5 + 1.7e-5, j + 0.5 + 2.9e-5          # a hair off, so that no ray runs along an edge
                    s = ((b[u] - pu) * (c[v] - pv) - (c[u] - pu) * (b[v] - pv)) / area
                    q = ((c[u] - pu) * (a[v] - pv) - (a[u] - pu) * (c[v] - pv)) / area
                    if s >= 0 and q >= 0 and s + q <= 1:
                        hits.setdefault((i, j), []).append((s * a[ax] + q * b[ax] + (1 - s - q) * c[ax], 1 if area > 0 else -1))
        for (i, j), zs in hits.items():
            zs.sort()
            if sum(way for _, way in zs):                    # walls that face both ways at random: every second one leads out
                zs = [(z, 1 - 2 * (n & 1)) for n, (z, _) in enumerate(zs)]
            deep, runs = 0, []                               # else count in and out, so that bodies may overlap
            for z, way in zs:
                if not deep:
                    runs.append([z, z])
                deep += way
                runs[-1][1] = z
            for z0, z1 in runs:
                for k in range(max(0, int(math.ceil(z0 - 0.5))), min(dims[ax] - 1, int(math.floor(z1 - 0.5))) + 1):
                    p = [0, 0, 0]
                    p[ax], p[u], p[v] = k, i, j
                    votes[tuple(p)] = votes.get(tuple(p), 0) + 1
    return {p: colour for p in sorted(votes) if votes[p] >= 2}


def _rgb(h, l, s):
    return tuple(int(round(255 * v)) for v in colorsys.hls_to_rgb(h % 1.0, l, s))


# ---------------------------------------------------------------- building
def _seen(cells):
    return {p for p in cells if any((p[0] + i, p[1] + j, p[2] + k) not in cells for i, j, k in SIDES)}


class Build:
    """Parts on a set of cells: parts[id] = (x, y, z, size x, size y, height, colour), own[cell] = id."""

    def __init__(self, cells, rng):
        self.cells, self.rng, self.parts, self.own, self.next = cells, rng, {}, {}, 0
        seen = _seen(cells)
        self.colour = {p: (c if p in seen else None) for p, c in cells.items()}    # None: any colour will do

    def fill(self, todo, noise):
        """Cover the free cells of `todo`, lowest first, each time with the part that is worth most there."""
        rng, own, cells = self.rng, self.own, self.cells
        flip, ways = rng.range(0, 3), [(rng.range(0, 1), rng.range(0, 1)) for _ in range(4)]

        def key(p):                                          # each layer starts at another corner, along x or along y
            back = ways[p[2] % 4]
            x, y = -p[0] if back[0] else p[0], -p[1] if back[1] else p[1]
            return (p[2], x, y) if (p[2] + flip) & 1 else (p[2], y, x)
        for x, y, z in sorted(todo, key=key):
            if (x, y, z) in own:
                continue
            best, back = None, ways[z % 4]
            for sx, sy, h in SIZES:
                if best and sx * sy * (h + TIE + TIE) < best[0]:
                    continue
                x0, y0 = x - (sx - 1) * back[0], y - (sy - 1) * back[1]
                tone = self.fits(x0, y0, z, sx, sy, h)
                if not tone:
                    continue
                foot = [(x0 + i, y0 + j) for i in range(sx) for j in range(sy)]
                under = [own.get((i, j, z - 1)) for i, j in foot]
                over = [(i, j, z + h) in cells for i, j in foot]
                free = sum(u is None and not o for u, o in zip(under, over))      # cells held by this part alone
                worth = sx * sy * h + TIE * len(set(under) - {None})
                if free < len(foot):
                    worth += TIE * free
                elif any((i, j, k) in cells for k in range(z, z + h) for i, j in [(i, y0 + d) for i in range(x0, x0 + sx) for d in (-1, sy)]
                         + [(x0 + d, j) for j in range(y0, y0 + sy) for d in (-1, sx)]):
                    worth -= ALONE                           # touches others and holds none of them
                worth *= 1 - noise * rng.unit() if worth > 0 else 1
                if best is None or worth > best[0]:
                    best = (worth, x0, y0, sx, sy, h, tone)
            _, x0, y0, sx, sy, h, tone = best
            self.put(self.next, (x0, y0, z, sx, sy, h, tone))
            self.next += 1

    def fits(self, x, y, z, sx, sy, h):
        """The one colour a part here would need (BACK if any will do), or None when it does not fit."""
        tone = None
        for i in range(sx):
            for j in range(sy):
                for k in range(h):
                    p = (x + i, y + j, z + k)
                    if p in self.own or p not in self.colour:
                        return None
                    c = self.colour[p]
                    if c is not None:
                        if tone is not None and c != tone:
                            return None
                        tone = c
        return tone or self.cells[(x, y, z)] or BACK

    def bridge(self, p, q):
        """Lay one part, picked at random, over two neighbouring free cells."""
        ways = []
        for sx, sy, h in SIZES:
            for i in range(sx):
                for j in range(sy):
                    if 0 <= i + q[0] - p[0] < sx and 0 <= j + q[1] - p[1] < sy:
                        for k in range(h):
                            tone = self.fits(p[0] - i, p[1] - j, p[2] - k, sx, sy, h)
                            if tone:
                                ways.append((p[0] - i, p[1] - j, p[2] - k, sx, sy, h, tone))
        if ways:
            self.put(self.next, ways[self.rng.range(0, len(ways) - 1)])
            self.next += 1

    def put(self, n, part):
        x, y, z, sx, sy, h, _ = self.parts[n] = part
        for i in range(sx):
            for j in range(sy):
                for k in range(h):
                    self.own[(x + i, y + j, z + k)] = n

    def take(self, ids):
        free = []
        for n in ids:
            x, y, z, sx, sy, h, _ = self.parts.pop(n)
            for i in range(sx):
                for j in range(sy):
                    for k in range(h):
                        free.append((x + i, y + j, z + k))
                        del self.own[free[-1]]
        return free


def groups(parts):
    """Sets of part ids that hang together over studs, the one with most cells first. Worked out from the parts alone."""
    top, up = {}, {n: n for n in parts}

    def root(n):
        while up[n] != n:
            up[n] = up[up[n]]
            n = up[n]
        return n
    for n, (x, y, z, sx, sy, h, _) in parts.items():
        for i in range(sx):
            for j in range(sy):
                top[(x + i, y + j, z + h)] = n
    for n, (x, y, z, sx, sy, h, _) in parts.items():
        for i in range(sx):
            for j in range(sy):
                m = top.get((x + i, y + j, z))
                if m is not None:
                    up[root(m)] = root(n)
    out = {}
    for n in parts:
        out.setdefault(root(n), []).append(n)
    return sorted(out.values(), key=lambda g: (-sum(parts[n][3] * parts[n][4] * parts[n][5] for n in g), g[0]))


def _alone(b, group):
    mine = set(group)
    return not any(b.own.get((x + i + di, y + j + dj, z + k + dk), group[0]) not in mine for x, y, z, sx, sy, h, _ in (b.parts[n] for n in group)
                   for i in range(sx) for j in range(sy) for k in range(h) for di, dj, dk in SIDES)


def islands(cells):
    """How many pieces the shape itself has: cells joined by their faces."""
    todo, n = set(cells), 0
    while todo:
        n, stack = n + 1, [todo.pop()]
        while stack:
            x, y, z = stack.pop()
            for i, j, k in SIDES:
                p = (x + i, y + j, z + k)
                if p in todo:
                    todo.remove(p)
                    stack.append(p)
    return n


def build(cells, seed="1", rounds=500, noise=0.35):
    """Cells -> {"parts": [...], "groups", "dropped", ...}: one connected build."""
    if not cells:
        raise ValueError("the shape has no cells")
    if len(cells) > MOST:
        raise ValueError("%d cells; at most %d (lower --studs or take a smaller sprite)" % (len(cells), MOST))
    low = [min(p[k] for p in cells) for k in range(3)]
    cells = {(x - low[0], y - low[1], z - low[2]): c for (x, y, z), c in sorted(cells.items())}
    rng = Rng(str(seed), "bricks", "build")
    b = Build(cells, rng)
    b.fill(list(cells), 0.0)
    gs = groups(b.parts)
    first, tied, gain, polish, fresh, ids = len(gs), 0, 0, 0, True, []
    loose = sum(b.parts[n][3] * b.parts[n][4] * b.parts[n][5] for g in gs[1:] for n in g)
    while (tied - gain < rounds) if len(gs) > 1 else (polish < rounds // 4):
        if len(gs) > 1:                                      # where a loose group touches something else
            tied += 1
            group = gs[1 + rng.range(0, len(gs) - 2)]
            mine = set(group)
            spots = []
            for n in group:
                x, y, z, sx, sy, h, _ = b.parts[n]
                edge = [(i, j, i + d, j) for j in range(sy) for i, d in ((0, -1), (sx - 1, 1))]
                edge += [(i, j, i, j + d) for i in range(sx) for j, d in ((0, -1), (sy - 1, 1))]
                spots += [((x + i, y + j, z + k), (x + i2, y + j2, z + k)) for i, j, i2, j2 in edge for k in range(h)
                          if b.own.get((x + i2, y + j2, z + k), n) not in mine]
            if not spots:                                    # touches nothing: cannot be tied
                if all(_alone(b, g) for g in gs[1:]):
                    break
                continue
            pair = spots[rng.range(0, len(spots) - 1)]
            x, y, z = pair[0]
        else:                                                # one piece: now fewer parts
            polish, pair = polish + 1, None
            ids = sorted(b.parts) if fresh else ids
            fresh = False
            x, y, z = b.parts[ids[rng.range(0, len(ids) - 1)]][:3]
        r, d = rng.range(1, 4), rng.range(1, 6)
        near = sorted({b.own[p] for p in ((i, j, k) for i in range(x - r, x + r + 1) for j in range(y - r, y + r + 1)
                                          for k in range(z - d, z + d + 1)) if p in b.own})
        keep = {n: b.parts[n] for n in near}
        mark = b.next
        free = b.take(near)
        if pair:
            b.bridge(*pair)
        b.fill(free, noise)
        more = (b.next - mark) - len(near)
        if len(gs) > 1 or more <= 0:
            now = groups(b.parts)
            left = sum(b.parts[n][3] * b.parts[n][4] * b.parts[n][5] for g in now[1:] for n in g)
            if left < loose or (left == loose and more <= (2 if len(gs) > 1 else 0)):
                gain = tied if left < loose else gain
                gs, loose, fresh = now, left, True
                continue
        b.take(range(mark, b.next))
        for n, part in keep.items():
            b.put(n, part)
    lost = sum(len(b.take(g)) for g in gs[1:])
    parts = sorted(b.parts.values(), key=lambda p: (p[2], p[1], p[0]))
    out = {"version": VERSION, "cells": len(cells), "dropped": lost, "loose_at_first": first - 1, "rounds": tied,
           "parts": [list(p[:6]) + [list(p[6])] for p in parts], "pieces": islands(cells), "stands": stands(parts)}
    out["check"] = check(out, cells)
    return out


def stands(parts):
    """Does the middle of the weight lie over the parts on the ground?"""
    w = [(sx * sy * h, x + sx / 2.0, y + sy / 2.0) for x, y, z, sx, sy, h, _ in parts]
    total = float(math.fsum(m for m, _, _ in w))
    cx, cy = math.fsum(m * x for m, x, _ in w) / total, math.fsum(m * y for m, _, y in w) / total
    low = min(p[2] for p in parts)
    pts = sorted({(x + i * sx, y + j * sy) for x, y, z, sx, sy, h, _ in parts if z == low for i in (0, 1) for j in (0, 1)})
    hull = []
    for run in (pts, pts[::-1]):
        part = []
        for p in run:
            while len(part) > 1 and (part[-1][0] - part[-2][0]) * (p[1] - part[-2][1]) - (part[-1][1] - part[-2][1]) * (p[0] - part[-2][0]) <= 0:
                part.pop()
            part.append(p)
        hull += part[:-1]
    return bool(hull) and all((b[0] - a[0]) * (cy - a[1]) - (b[1] - a[1]) * (cx - a[0]) >= 0 for a, b in zip(hull, hull[1:] + hull[:1]))


def check(out, cells):
    """Problems as strings, worked out from the list of parts: real parts, no overlap, inside the shape, one piece, colours."""
    bad, filled = [], {}
    for x, y, z, sx, sy, h, c in out["parts"]:
        if (max(sx, sy), min(sx, sy), h) not in PARTS:
            bad.append("no such part: %d x %d x %d" % (sx, sy, h))
        for i in range(sx):
            for j in range(sy):
                for k in range(h):
                    p = (x + i, y + j, z + k)
                    if p in filled:
                        bad.append("two parts in one place at %d,%d,%d" % p)
                    if p not in cells:
                        bad.append("a part sticks out of the shape at %d,%d,%d" % p)
                    filled[p] = tuple(c)
    if len(filled) + out["dropped"] != len(cells):
        bad.append("%d cells are not covered" % (len(cells) - out["dropped"] - len(filled)))
    n = len(groups(dict(enumerate(out["parts"]))))
    if n != 1:
        bad.append("%d groups that do not hold together" % n)
    seen = _seen(cells)
    if any(filled[p] != tuple(cells[p]) for p in filled if p in seen and cells[p] is not None):
        bad.append("a visible cell in the wrong colour")
    if out["dropped"] > 0.03 * len(cells):
        bad.append("%.0f%% of the shape hangs loose and was left out%s" % (100.0 * out["dropped"] / len(cells),
                   "; the shape itself is in %d pieces" % out["pieces"] if out["pieces"] > 1 else ""))
    return bad[:8]


# ---------------------------------------------------------------- out
def faces(parts, dim=()):
    """The build from the front right, back to front, as shapes for clockwork.raster; parts in `dim` are greyed."""
    own, col = {}, {}
    for n, (x, y, z, sx, sy, h, c) in enumerate(parts):
        col[n] = tuple(int(0.35 * v + 0.65 * 96) for v in c) if n in dim else tuple(c)
        for i in range(sx):
            for j in range(sy):
                for k in range(h):
                    own[(x + i, y + j, z + k)] = n
    cs, sn, out = 0.866, 0.5, []

    def at(x, y, z):
        return ((x - y) * cs, (x + y) * sn - 0.4 * z)

    def tone(c, f):
        return tuple(min(255, int(v * f + (255 * (f - 1) * 0.5 if f > 1 else 0))) for v in c)

    def face(c, a, b, d, e, edges):
        out.append(("f", c, [[a, b, d, e]]))
        for (x0, y0), (x1, y1), on in edges:
            if on:
                ln = math.hypot(x1 - x0, y1 - y0) or 1.0
                ux, uy = -(y1 - y0) / ln * 0.035, (x1 - x0) / ln * 0.035
                out.append(("e", tone(c, 0.55), [[(x0 - ux, y0 - uy), (x1 - ux, y1 - uy), (x1 + ux, y1 + uy), (x0 + ux, y0 + uy)]]))
    for (x, y, z), n in sorted(own.items(), key=lambda q: (q[0][2] + 0.0 + 3 * (q[0][0] + q[0][1]), q[0])):
        c = col[n]
        if (x, y + 1, z) not in own:         # left face
            a, b, d, e = at(x, y + 1, z), at(x + 1, y + 1, z), at(x + 1, y + 1, z + 1), at(x, y + 1, z + 1)
            face(tone(c, 0.80), a, b, d, e, ((a, b, own.get((x, y, z - 1)) != n), (b, d, own.get((x + 1, y, z)) != n),
                                             (d, e, own.get((x, y, z + 1)) != n), (e, a, own.get((x - 1, y, z)) != n)))
        if (x + 1, y, z) not in own:         # right face
            a, b, d, e = at(x + 1, y + 1, z), at(x + 1, y, z), at(x + 1, y, z + 1), at(x + 1, y + 1, z + 1)
            face(tone(c, 0.62), a, b, d, e, ((a, b, own.get((x, y, z - 1)) != n), (b, d, own.get((x, y - 1, z)) != n),
                                             (d, e, own.get((x, y, z + 1)) != n), (e, a, own.get((x, y + 1, z)) != n)))
        if (x, y, z + 1) not in own:         # top and stud
            a, b, d, e = at(x, y, z + 1), at(x + 1, y, z + 1), at(x + 1, y + 1, z + 1), at(x, y + 1, z + 1)
            face(c, a, b, d, e, ((a, b, own.get((x, y - 1, z)) != n), (b, d, own.get((x + 1, y, z)) != n),
                                 (d, e, own.get((x, y + 1, z)) != n), (e, a, own.get((x - 1, y, z)) != n)))
            px, py = at(x + 0.5, y + 0.5, z + 1)
            for up, f in ((0.0, 0.62), (0.17, 1.12)):
                ring = [(px + 0.36 * math.cos(math.pi * t / 8), py - up + 0.21 * math.sin(math.pi * t / 8)) for t in range(16)]
                if not up:
                    ring = [(rx, ry if ry > py else ry - 0.17) for rx, ry in ring]
                out.append(("s", tone(c, f), [ring]))
    return out


def picture(out, size):
    return raster(faces(out["parts"]), size, bg=(226, 228, 232))


def steps(out, size, most=12):
    """Tiles of the build growing from the ground; what was there before is greyed."""
    tops = sorted({p[2] for p in out["parts"]})
    n = min(most, len(tops))
    cuts = [tops[(k + 1) * len(tops) // n - 1] for k in range(n)]
    pts = [p for _, _, rings in faces(out["parts"]) for r in rings for p in r]
    box = (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))
    tiles, last = [], -1
    for cut in cuts:
        have = [p for p in out["parts"] if p[2] <= cut]
        tiles.append(raster(faces(have, {i for i, p in enumerate(have) if p[2] <= last}), size, bg=(226, 228, 232), box=box))
        last = cut
    return tiles


def ldraw(out, name):
    """An LDraw file: 20 units a stud, 8 a plate, y down, z away from the viewer, parts held at the middle of their top."""
    rows = ["0 " + name, "0 Name: " + name, "0 Made with bricks.py"]
    last = None
    for x, y, z, sx, sy, h, c in out["parts"]:
        if last is not None and z != last:
            rows.append("0 STEP")
        last = z
        turn = "1 0 0 0 1 0 0 0 1" if sx >= sy else "0 0 1 0 1 0 -1 0 0"
        rows.append("1 0x2%02X%02X%02X %g %d %g %s %s.dat" % (c[0], c[1], c[2], 20 * x + 10 * sx, -8 * (z + h), -20 * y - 10 * sy, turn,
                                                            PARTS[(max(sx, sy), min(sx, sy), h)]))
    return "\n".join(rows) + "\n"


def shape(spec, studs=16, colour=(200, 170, 120), up="y"):
    kind, _, seed = spec.partition(":")
    if kind in ("tower", "tree") and seed:
        return (tower if kind == "tower" else tree)(seed)
    if spec.lower().endswith(".obj"):
        return from_obj(spec, studs, colour, up)
    return from_sprite(spec)


def tile_png(path, tiles, size, cols):
    blank = [bytes((226, 228, 232)) * size] * size
    tiles = tiles + [blank] * (-len(tiles) % cols)
    write_png(path, cols * size, len(tiles) // cols * size,
              [b"".join(t[y] for t in tiles[r:r + cols]) for r in range(0, len(tiles), cols) for y in range(size)], rgb=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("gen", "sheet", "range"):
        s = sub.add_parser(name)
        s.add_argument("--seed", default="1", help="which of many layouts (gen), or which builds")
        s.add_argument("--rounds", type=int, default=500, help="give up on a loose group after so many tries without a gain (default 500)")
        if name == "gen":
            s.add_argument("shape", help="tower:SEED, tree:SEED, a PNG, sprite:KIND:SEED, icon:KIND:SEED or model.obj")
            s.add_argument("--studs", type=int, default=16, help="longest side of an OBJ model in studs (default 16)")
            s.add_argument("--up", choices=("y", "z"), default="y", help="the OBJ's upward axis")
            s.add_argument("--colour", default="c8aa78", help="colour of an OBJ model, RRGGBB")
            s.add_argument("--steps", help="picture of the building steps")
            s.add_argument("--ldr", help="LDraw file, opens in the free LDraw viewers and editors")
            s.add_argument("--json", action="store_true")
        else:
            s.add_argument("kind", choices=("tower", "tree"))
            s.add_argument("--count" if name == "sheet" else "--seeds", dest="count", type=int, default=6 if name == "sheet" else 20)
        if name != "range":
            s.add_argument("--png")
            s.add_argument("--size", type=int, default=640 if name == "gen" else 320, help="pixels a side for one build")
    a = ap.parse_args(argv)
    if a.cmd != "gen" and not 1 <= a.count <= 500:
        ap.error("--count and --seeds go from 1 to 500")
    if a.cmd != "range" and not 64 <= a.size <= 2000:
        ap.error("--size goes from 64 to 2000")
    if not 0 <= a.rounds <= 20000:
        ap.error("--rounds goes from 0 to 20000")
    try:
        if a.cmd == "gen":
            if not 2 <= a.studs <= 64:
                raise ValueError("--studs goes from 2 to 64")
            if len(a.colour) != 6 or any(ch not in "0123456789abcdefABCDEF" for ch in a.colour):
                raise ValueError("--colour is six hex digits, such as c02020")
            outs = [build(shape(a.shape, a.studs, tuple(int(a.colour[k:k + 2], 16) for k in (0, 2, 4)), a.up), a.seed, a.rounds)]
        else:
            outs = [build((tower if a.kind == "tower" else tree)("%s-%d" % (a.seed, i + 1)), "%s-%d" % (a.seed, i + 1), a.rounds)
                    for i in range(a.count)]
        if a.cmd != "range" and a.png:
            tile_png(a.png, [picture(o, a.size) for o in outs], a.size, 1 if a.cmd == "gen" else min(3, a.count))
        if a.cmd == "gen" and a.steps:
            tile_png(a.steps, steps(outs[0], max(64, a.size // 2)), max(64, a.size // 2), 4)
        if a.cmd == "gen" and a.ldr:
            with open(a.ldr, "w", encoding="utf-8", newline="\r\n") as f:
                f.write(ldraw(outs[0], os.path.basename(a.ldr)))
    except (ValueError, OSError) as e:
        print("bricks: %s" % e, file=sys.stderr)
        return 2
    fails = sum(bool(o["check"]) for o in outs)
    if a.cmd == "gen":
        o = outs[0]
        print(json.dumps(o) if a.json else "%d parts for %d cells, %d loose groups at first, %d rounds of repair, %d cells left out, %s, check: %s" % (
            len(o["parts"]), o["cells"], o["loose_at_first"], o["rounds"], o["dropped"],
            "stands" if o["stands"] else "falls over without a base", "; ".join(o["check"]) or "ok"))
    elif a.cmd == "sheet":
        print("%d builds, %d check failures%s" % (len(outs), fails, (", png " + a.png) if a.png else ""))
    else:
        n = sorted(len(o["parts"]) for o in outs)
        print(json.dumps({"seeds": len(outs), "check_failures": fails, "distinct": len({json.dumps(o["parts"]) for o in outs}),
                          "loose_at_first": sum(o["loose_at_first"] > 0 for o in outs), "left_out": sum(o["dropped"] > 0 for o in outs),
                          "stands": sum(o["stands"] for o in outs), "parts_p10": n[len(n) // 10], "parts_p50": n[len(n) // 2],
                          "parts_p90": n[9 * len(n) // 10]}))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
