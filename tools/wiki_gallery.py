#!/usr/bin/env python3
"""Render the wiki Gallery images from pcg.py output.

Usage: python tools/wiki_gallery.py <wiki-clone>/images [--only NAME ...]

Every image is a pcg.py run with a fixed seed, so a rerun on the same version
gives the same files. Add a generator by adding one entry to JOBS: the name
(used as images/<name>.<ext>) and the pcg.py arguments ({out} is the path).
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PCG = os.path.join(HERE, "..", "skills", "procwright", "scripts", "pcg.py")

GRID = ["cave", "bsp", "walk", "maze", "prim", "dla", "spacecol", "rogue", "sieve",
        "ruin", "lockkey", "cyclic", "mission", "herringbone", "floorplan", "prefab"]

JOBS = [(g, "png", ["sheet", g, "--seeds", "8", "--cols", "4", "--out", "{out}"]) for g in GRID]
JOBS += [
    ("noise", "png", ["noise", "--seed", "7", "--octaves", "5", "--out", "{out}"]),
    ("noise-warp", "png", ["noise", "--seed", "7", "--octaves", "5", "--warp", "40", "--out", "{out}"]),
    ("erode", "png", ["erode", "--seed", "3", "--out", "{out}"]),
    ("voronoi", "png", ["voronoi", "--seed", "5", "--out", "{out}"]),
    ("roads", "png", ["roads", "--seed", "1", "--range", "4", "--sheet", "{out}"]),
    ("autotile", "png", ["autotile", "--gen", "cave", "--seed", "1", "--png", "{out}"]),
    ("lsys", "svg", ["lsys", "--axiom", "X", "--rules", '{"X":"F+[[X]-X]-F[-FX]+X","F":"FF"}',
                     "-n", "5", "--angle", "25", "--svg", "{out}"]),
]


# ------------------------------------------------ renders for text/JSON commands
# These commands print JSON or a glyph grid; the gallery draws them with pcg's own
# functions and its PNG writer so the picture is the exact output of a seeded run.
sys.path.insert(0, os.path.dirname(PCG))
import pcg  # noqa: E402

INK, PAPER, GREY = (0x20, 0x22, 0x2a), (0xe8, 0xe0, 0xcc), (0x60, 0x60, 0x60)
RED, GOLD, BLUE, GREEN = (0xd0, 0x30, 0x30), (0xe8, 0xb0, 0x20), (0x30, 0x60, 0xd0), (0x30, 0xa0, 0x50)


class Canvas:
    def __init__(self, w, h, bg=PAPER):
        self.w, self.h = w, h
        self.px = [bytearray(bytes(bg) * w) for _ in range(h)]

    def put(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.px[y][x * 3:x * 3 + 3] = bytes(c)

    def box(self, x, y, s, c):
        for yy in range(s):
            for xx in range(s):
                self.put(x + xx, y + yy, c)

    def line(self, x0, y0, x1, y1, c):
        n = max(abs(x1 - x0), abs(y1 - y0), 1)
        for i in range(n + 1):
            self.put(round(x0 + (x1 - x0) * i / n), round(y0 + (y1 - y0) * i / n), c)

    def save(self, path):
        pcg.write_png(path, self.w, self.h, self.px, rgb=True)


def draw_grid(g, s, colors):
    cv = Canvas(len(g[0]) * s, len(g) * s)
    for y, row in enumerate(g):
        for x, ch in enumerate(row):
            cv.box(x * s, y * s, s, colors.get(ch, PAPER))
    return cv


def render_poisson(out):
    pts = pcg.poisson(1, 96, 60, 4)
    cv = Canvas(96 * 6, 60 * 6)
    for x, y in pts:
        cv.box(int(x * 6) - 2, int(y * 6) - 2, 5, INK)
    cv.save(out)


def render_wfc(out):
    import json
    ts = json.load(open(os.path.join(os.path.dirname(PCG), "..", "examples", "pipes.json")))
    g, _ = pcg.wfc(1, ts, 32, 20)
    s, bar = 12, (-2, -1, 0, 1)
    cv = Canvas(32 * s, 20 * s)
    for y, row in enumerate(g):
        for x, t in enumerate(row):
            gl = ts["glyphs"][t]
            for i in range(s):
                for d in bar:
                    if gl in "-+":
                        cv.put(x * s + i, y * s + s // 2 + d, INK)
                    if gl in "|+":
                        cv.put(x * s + s // 2 + d, y * s + i, INK)
    cv.save(out)


def render_rooms(out):
    g = pcg.room_graph(1, 100, 60, 9)
    s = 6
    cv = Canvas(100 * s, 60 * s)
    P = g["rooms"]
    for col, es in ((RED, g["extra"]), (INK, g["mst"])):
        for a, b in es:
            cv.line(int(P[a][0] * s), int(P[a][1] * s), int(P[b][0] * s), int(P[b][1] * s), col)
    for x, y in P:
        cv.box(int(x * s) - 4, int(y * s) - 4, 9, BLUE)
    cv.save(out)


def _cave():
    return pcg.GENERATORS["cave"](1, 48, 32)


def render_path(out):
    g = _cave()
    fl = [(x, y) for y, r in enumerate(g) for x, ch in enumerate(r) if ch != pcg.WALL]
    _, pth = pcg.astar(g, fl[0], fl[-1])
    s = 8
    cv = draw_grid(g, s, {pcg.WALL: INK})
    for x, y in pth:
        cv.box(x * s + 2, y * s + 2, s - 4, RED)
    for (x, y), c in ((fl[0], GREEN), (fl[-1], BLUE)):
        cv.box(x * s, y * s, s, c)
    cv.save(out)


def render_dmap(out):
    g = _cave()
    fl = [(x, y) for y, r in enumerate(g) for x, ch in enumerate(r) if ch != pcg.WALL]
    d = pcg.dijkstra_map(g, fl[:1])
    top = max(d.values()) or 1
    s = 8
    cv = draw_grid(g, s, {pcg.WALL: INK})
    for (x, y), v in d.items():
        t = v / top  # near = yellow, far = deep blue
        cv.box(x * s, y * s, s, (int(250 - 210 * t), int(220 - 160 * t), int(60 + 140 * t)))
    cv.save(out)


def render_populate(out):
    g, _ = pcg.populate(1, pcg.GENERATORS["bsp"](1, 60, 40))
    s = 8
    cv = draw_grid(g, s, {pcg.WALL: INK})
    for y, row in enumerate(g):
        for x, ch in enumerate(row):
            c = {"m": RED, "$": GOLD, "P": BLUE, "S": GREEN}.get(ch)
            if c:
                cv.box(x * s + 1, y * s + 1, s - 2, c)
    cv.save(out)


DIGITS = {"1": "010110010010111", "2": "111001111100111", "3": "111001111001111", "4": "101101111001001",
          "5": "111100111001111", "6": "111100111101111", "7": "111001001001001", "8": "111101111101111"}
MINE_INK = [None, BLUE, GREEN, RED, (0x20, 0x20, 0x80), (0x80, 0x20, 0x20), (0x20, 0x80, 0x80), INK, GREY]


def render_minesweeper(out):
    """Expert no-guess board (30x16, 99 mines): mines red, numbers in 3x5 digits, first click green."""
    b = pcg.minesweeper(3, 30, 16, 99)
    rows, s = pcg.mine_text(b).splitlines(), 16
    cv = Canvas(30 * s, 16 * s)
    cx, cy = b["click"]
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            cv.box(x * s, y * s, s, (0xc8, 0xc0, 0xac))
            cv.box(x * s + 1, y * s + 1, s - 2, GREEN if (x, y) == (cx, cy) else PAPER)
            if ch == "*":
                cv.box(x * s + 4, y * s + 4, s - 8, RED)
            elif ch in DIGITS:
                for i, bit in enumerate(DIGITS[ch]):
                    if bit == "1":
                        cv.box(x * s + 4 + (i % 3) * 3, y * s + 1 + (i // 3) * 3, 3, MINE_INK[int(ch)])
    cv.save(out)


RENDERS = {"poisson": render_poisson, "wfc": render_wfc, "rooms": render_rooms, "path": render_path,
           "dmap": render_dmap, "populate": render_populate,
           "minesweeper": render_minesweeper}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir")
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)
    bad = 0
    for name, ext, args in JOBS:
        if a.only and name not in a.only:
            continue
        out = os.path.join(a.outdir, name + "." + ext)
        cmd = [sys.executable, PCG] + [x.replace("{out}", out) for x in args]
        r = subprocess.run(cmd, capture_output=True, text=True)
        ok = r.returncode == 0 and os.path.exists(out)
        bad += not ok
        print(("ok  " if ok else "FAIL") + " " + name + "." + ext + ("" if ok else " " + r.stderr[-300:]))
    for name, fn in RENDERS.items():
        if a.only and name not in a.only:
            continue
        out = os.path.join(a.outdir, name + ".png")
        try:
            fn(out)
            print("ok   " + name + ".png")
        except Exception as e:  # report and carry on, like the CLI jobs
            bad += 1
            print("FAIL " + name + ".png " + repr(e))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
