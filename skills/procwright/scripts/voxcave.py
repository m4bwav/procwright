#!/usr/bin/env python3
"""voxcave.py: 3D voxel caves for procwright (standard library only).

Provenance: written clean-room for procwright (2026-12-19). Methods are the textbook
ones: 3D cellular automata smoothing on the 26-neighbourhood (the 2D 4-5 rule lifted to
3D, as in Minecraft-style cave tutorials) and "Perlin worms" (walkers whose yaw and
pitch drift smoothly, carving spheres). No code taken from anywhere.

Commands:
  ca      random fill + 3D CA smoothing (wall if >= --birth of 26 neighbours are wall)
  worms   seeded worms carving tunnels through solid rock, with branching
  range   stats over many seeds (air share, regions, largest share, vertical reach)
  (every command takes --sheet out.png for a contact sheet of Z slices and --json)

Grid: vol[z][y][x], 1 = rock, 0 = air. Connectivity is 6-connected (face neighbours),
the strict sense a walking player needs. --connect keeps the largest air region and
fills the rest (or, with --connect tunnel, digs straight tunnels to join them).
"""
import argparse, json, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pcg import Rng, write_png  # noqa: E402

VERSION = "0.1.0"


def new_vol(w, h, d, v=1):
    return [[[v] * w for _ in range(h)] for _ in range(d)]


def box_counts(vol):
    """Rock count in each 3x3x3 box (out of range counts as rock), separable sums."""
    d, h, w = len(vol), len(vol[0]), len(vol[0][0])
    a = [[[1] + row + [1] for row in [[1] * w] + layer + [[1] * w]] for layer in vol]
    pad = [[1] * (w + 2) for _ in range(h + 2)]
    a = [pad] + a + [pad]
    # x pass
    bx = [[[r[x - 1] + r[x] + r[x + 1] for x in range(1, w + 1)] for r in L] for L in a]
    # y pass
    by = [[[L[y - 1][x] + L[y][x] + L[y + 1][x] for x in range(w)] for y in range(1, h + 1)] for L in bx]
    # z pass
    return [[[by[z - 1][y][x] + by[z][y][x] + by[z + 1][y][x] for x in range(w)] for y in range(h)]
            for z in range(1, d + 1)]


def cave_ca(w, h, d, seed, fill=50, steps=5, birth=14, survive=13, shell=True):
    """3D CA cave. A cell becomes rock with >= birth rock neighbours (of 26), stays rock with >= survive."""
    r = Rng("voxcave", seed)
    vol = [[[1 if r.below(100) < fill else 0 for _ in range(w)] for _ in range(h)] for _ in range(d)]
    for _ in range(steps):
        c = box_counts(vol)
        vol = [[[(1 if (c[z][y][x] - 1 >= survive) else 0) if vol[z][y][x]
                 else (1 if c[z][y][x] >= birth else 0) for x in range(w)] for y in range(h)] for z in range(d)]
    if shell:
        seal(vol)
    return vol


def seal(vol):
    d, h, w = len(vol), len(vol[0]), len(vol[0][0])
    for z in range(d):
        for y in range(h):
            for x in range(w):
                if z in (0, d - 1) or y in (0, h - 1) or x in (0, w - 1):
                    vol[z][y][x] = 1


def carve_sphere(vol, cx, cy, cz, rad):
    d, h, w = len(vol), len(vol[0]), len(vol[0][0])
    r2, ir = rad * rad, int(math.ceil(rad))
    for z in range(max(1, int(cz) - ir), min(d - 1, int(cz) + ir + 1)):
        for y in range(max(1, int(cy) - ir), min(h - 1, int(cy) + ir + 1)):
            for x in range(max(1, int(cx) - ir), min(w - 1, int(cx) + ir + 1)):
                if (x - cx) ** 2 + (y - cy) ** 2 + (z - cz) ** 2 <= r2:
                    vol[z][y][x] = 0


def cave_worms(w, h, d, seed, worms=4, length=120, radius=1.6, turn=0.35, branch=3, pitch=0.5):
    """Perlin-worm style tunnels: yaw/pitch drift by a smoothed random turn rate; pitch is
    damped toward level (caves run mostly horizontal). Branches spawn from a worm's path."""
    vol = new_vol(w, h, d)
    r = Rng("voxcave-worms", seed)
    queue = [(1 + r.unit() * (w - 2), 1 + r.unit() * (h - 2), 1 + r.unit() * (d - 2),
              r.unit() * 2 * math.pi, 0.0, length) for _ in range(worms)]
    made = 0
    while queue and made < worms * (1 + branch):
        x, y, z, yaw, pt, n = queue.pop(0)
        made += 1
        dyaw = dpt = 0.0
        for i in range(int(n)):
            carve_sphere(vol, x, y, z, radius * (0.8 + 0.4 * r.unit()))
            dyaw = 0.8 * dyaw + turn * (r.unit() - 0.5)
            dpt = 0.8 * dpt + turn * pitch * (r.unit() - 0.5)
            yaw += dyaw
            pt = max(-1.0, min(1.0, 0.9 * pt + dpt))
            x += math.cos(yaw) * math.cos(pt)
            y += math.sin(yaw) * math.cos(pt)
            z += math.sin(pt) * 0.6
            if not (1 <= x < w - 1):
                yaw = math.pi - yaw; x = min(max(x, 1), w - 2)
            if not (1 <= y < h - 1):
                yaw = -yaw; y = min(max(y, 1), h - 2)
            if not (1 <= z < d - 1):
                pt = -pt; z = min(max(z, 1), d - 2)
            if branch and i > 10 and r.below(int(n)) < branch and len(queue) < worms * branch:
                queue.append((x, y, z, yaw + (r.unit() - 0.5) * 2.0, pt, n * 0.5))
    return vol


def regions(vol):
    """6-connected air regions: (label volume, sizes list, sorted largest first by label order)."""
    d, h, w = len(vol), len(vol[0]), len(vol[0][0])
    lab = [[[-1] * w for _ in range(h)] for _ in range(d)]
    sizes = []
    for z0 in range(d):
        for y0 in range(h):
            for x0 in range(w):
                if vol[z0][y0][x0] or lab[z0][y0][x0] >= 0:
                    continue
                k = len(sizes); n = 0
                lab[z0][y0][x0] = k
                st = [(x0, y0, z0)]
                while st:
                    x, y, z = st.pop(); n += 1
                    for nx, ny, nz in ((x + 1, y, z), (x - 1, y, z), (x, y + 1, z), (x, y - 1, z), (x, y, z + 1), (x, y, z - 1)):
                        if 0 <= nx < w and 0 <= ny < h and 0 <= nz < d and not vol[nz][ny][nx] and lab[nz][ny][nx] < 0:
                            lab[nz][ny][nx] = k
                            st.append((nx, ny, nz))
                sizes.append(n)
    return lab, sizes


def connect(vol, mode="keep"):
    """Make all air one 6-connected region: 'keep' fills all but the largest; 'tunnel' digs
    straight 1-wide tunnels from each smaller region to the nearest cell of the main one."""
    lab, sizes = regions(vol)
    if len(sizes) <= 1:
        return vol
    big = max(range(len(sizes)), key=lambda k: sizes[k])
    d, h, w = len(vol), len(vol[0]), len(vol[0][0])
    cells = {}
    for z in range(d):
        for y in range(h):
            for x in range(w):
                k = lab[z][y][x]
                if k >= 0:
                    cells.setdefault(k, []).append((x, y, z))
    if mode == "keep":
        for k, cs in cells.items():
            if k != big:
                for x, y, z in cs:
                    vol[z][y][x] = 1
        return vol
    main = cells[big][::max(1, len(cells[big]) // 400)]
    for k in sorted(cells):
        if k == big:
            continue
        a = cells[k][0]
        b = min(main, key=lambda p: abs(p[0] - a[0]) + abs(p[1] - a[1]) + abs(p[2] - a[2]))
        x, y, z = a
        while (x, y, z) != b:  # axis steps keep the tunnel 6-connected
            if x != b[0]:
                x += 1 if b[0] > x else -1
            elif y != b[1]:
                y += 1 if b[1] > y else -1
            else:
                z += 1 if b[2] > z else -1
            vol[z][y][x] = 0
    return vol


def stats(vol):
    d, h, w = len(vol), len(vol[0]), len(vol[0][0])
    _, sizes = regions(vol)
    air = sum(sizes)
    layers = [z for z in range(d) if any(0 in row for row in vol[z])]
    return {"size": [w, h, d], "air": round(air / float(w * h * d), 4), "regions": len(sizes),
            "largest": round(max(sizes) / float(air), 4) if air else 0.0,
            "connected": len(sizes) == 1, "z_span": (layers[-1] - layers[0] + 1) if layers else 0}


def slices_text(vol):
    return "\n\n".join("z=%d\n" % z + "\n".join("".join("#" if c else "." for c in row) for row in L)
                       for z, L in enumerate(vol))


def sheet_png(path, vol, cols=None, scale=3, gap=2, every=1):
    """Contact sheet of Z slices; air tinted from deep blue (z=0) to warm (top), rock dark,
    and air cells with rock directly below (a floor you could stand on) drawn brighter."""
    d, h, w = len(vol), len(vol[0]), len(vol[0][0])
    zs = list(range(0, d, every))
    cols = cols or max(1, int(math.ceil(math.sqrt(len(zs)))))
    rows_n = (len(zs) + cols - 1) // cols
    W, H = cols * (w * scale + gap) + gap, rows_n * (h * scale + gap) + gap
    img = [bytearray(b"\x60\x60\x60" * W) for _ in range(H)]
    for i, z in enumerate(zs):
        t = z / float(max(1, d - 1))
        air = bytes((int(60 + 180 * t), int(110 + 60 * t), int(220 - 140 * t)))
        floor = bytes(min(255, c + 35) for c in air)
        ox, oy = gap + (i % cols) * (w * scale + gap), gap + (i // cols) * (h * scale + gap)
        for y in range(h):
            for x in range(w):
                if vol[z][y][x]:
                    col = b"\x20\x22\x2a"
                else:
                    col = floor if z > 0 and vol[z - 1][y][x] else air
                for yy in range(scale):
                    line = img[oy + y * scale + yy]
                    p = (ox + x * scale) * 3
                    line[p:p + 3 * scale] = col * scale
    write_png(path, W, H, img, rgb=True)


def build(a, seed):
    if a.cmd == "worms" or getattr(a, "method", "ca") == "worms":
        vol = cave_worms(a.width, a.height, a.depth, seed, a.worms, a.length, a.radius, a.turn, a.branch)
    else:
        vol = cave_ca(a.width, a.height, a.depth, seed, a.fill, a.steps, a.birth, a.survive)
    if a.connect:
        connect(vol, a.connect)
    return vol


def main(argv=None):
    p = argparse.ArgumentParser(prog="voxcave.py", description=__doc__.split("\n")[0])
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("ca", "worms", "range"):
        s = sub.add_parser(name)
        s.add_argument("--seed", default="0")
        s.add_argument("--width", type=int, default=48)
        s.add_argument("--height", type=int, default=48)
        s.add_argument("--depth", type=int, default=16)
        s.add_argument("--fill", type=int, default=50, help="ca: percent rock in the starting noise")
        s.add_argument("--steps", type=int, default=5)
        s.add_argument("--birth", type=int, default=14, help="ca: air becomes rock with >= this many rock neighbours of 26")
        s.add_argument("--survive", type=int, default=13, help="ca: rock stays rock with >= this many rock neighbours")
        s.add_argument("--worms", type=int, default=4)
        s.add_argument("--length", type=int, default=120)
        s.add_argument("--radius", type=float, default=1.6)
        s.add_argument("--turn", type=float, default=0.35)
        s.add_argument("--branch", type=int, default=3, help="worms: expected branches per worm")
        s.add_argument("--connect", choices=["keep", "tunnel"], help="force one 6-connected air region")
        s.add_argument("--sheet", help="PNG contact sheet of Z slices")
        s.add_argument("--out", help="write the slices as text")
        if name == "range":
            s.add_argument("--method", choices=["ca", "worms"], default="ca")
            s.add_argument("--seeds", type=int, default=20)
    a = p.parse_args(argv)
    if a.cmd == "range":
        rows = [stats(build(a, "%s-%d" % (a.seed, i))) for i in range(a.seeds)]
        keys = ("air", "regions", "largest", "z_span")
        summ = {k: {"min": min(r[k] for r in rows), "mean": round(sum(r[k] for r in rows) / len(rows), 4),
                    "max": max(r[k] for r in rows)} for k in keys}
        summ["connected_share"] = sum(r["connected"] for r in rows) / float(len(rows))
        print(json.dumps({"method": a.method, "seeds": a.seeds, "summary": summ}, indent=1))
        return 0
    vol = build(a, a.seed)
    if a.sheet:
        sheet_png(a.sheet, vol)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(slices_text(vol) + "\n")
    print(json.dumps(stats(vol)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
