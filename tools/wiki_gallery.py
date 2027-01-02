#!/usr/bin/env python3
"""Render the wiki Gallery images from pcg.py output.

Usage: python tools/wiki_gallery.py <wiki-clone>/images [--only NAME ...]
Audio examples (AUDIO jobs) go to the sibling <wiki-clone>/audio folder as
H.264+AAC MP4s made by pcg.py --mp4 (avclip.py: the video lights each note,
chord, drum hit or waveform position as it plays). Needs ffmpeg. See
ai-docs/notes/2026-12-19-wiki-audio-players.md for how the wiki shows them.

Every image is a pcg.py run with a fixed seed, so a rerun on the same version
gives the same files. Add a generator by adding one entry to JOBS: the name
(used as images/<name>.<ext>) and the pcg.py arguments ({out} is the path).
"""
import argparse
import json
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
    ("noise-warp", "png", ["noise", "--seed", "7", "--octaves", "5", "--warp", "1", "--out", "{out}"]),
    ("erode", "png", ["erode", "--seed", "3", "--out", "{out}"]),
    ("dress", "png", ["dress", "--gen", "lockkey", "--seed", "1", "--png", "{out}"]),
    ("voronoi", "png", ["voronoi", "--seed", "5", "--out", "{out}"]),
    ("roads", "png", ["roads", "--seed", "1", "--range", "4", "--sheet", "{out}"]),
    ("life", "png", ["life", "--seed", "2", "--width", "96", "--height", "64", "--steps", "60", "--png", "{out}"]),
    ("galaxy", "png", ["galaxy", "--seed", "4", "--stars", "4000", "--out", "{out}"]),
    ("streets", "png", ["streets", "--seed", "1", "--out", "{out}"]),
    ("streets-floors", "png", ["streets", "--seed", "7", "--floors", "45", "--out", "{out}"]),
    ("polymaze-hex", "svg", ["polymaze", "--seed", "3", "--shape", "hex", "--width", "18", "--height", "14",
                             "--svg", "{out}", "--path"]),
    ("polymaze-polar", "svg", ["polymaze", "--seed", "3", "--shape", "polar", "--width", "12", "--svg", "{out}", "--path"]),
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


def render_scatter(out):
    """Four layers on one noise terrain, lighter = higher: dark boulders, green trees, grey rocks, small light shrubs."""
    w = h = 96
    s, res, seed = 6, pcg.scatter(1, w, h), pcg.seed_int(1, "height")
    H = [[pcg.fbm(pcg.perlin, seed, i * 0.03 / s, j * 0.03 / s, 5) for i in range(w * s)] for j in range(h * s)]
    lo, hi = min(map(min, H)), max(map(max, H))
    cv = Canvas(w * s, h * s)
    for y, row in enumerate(H):
        for x, v in enumerate(row):
            f = int(5 * (v - lo) / (hi - lo + 1e-9)) / 4
            cv.put(x, y, tuple(int(a + (b - a) * f) for a, b in zip((0x9c, 0xa8, 0x78), (0xec, 0xe4, 0xcc))))
    for q in res["points"]:
        k, x, y = q["kind"], int(q["x"] * s), int(q["y"] * s)
        size = {"boulder": 12, "tree": 11, "rock": 5, "shrub": 3}[k] * q["scale"]
        _disc(cv, x + 2, y + 2, int(size), (0x70, 0x74, 0x5c))
        _disc(cv, x, y, int(size), {"boulder": (0x5a, 0x50, 0x46), "tree": (0x1e, 0x6e, 0x28),
                                    "rock": (0x8c, 0x88, 0x84), "shrub": (0x78, 0xaa, 0x3c)}[k])
    cv.save(out)


def render_wfc(out):
    """examples/tubes.json, 16 pipe tiles that must meet open side to open side."""
    # pipes.json has only straights and crossings, which draws a plain grid of lines
    ts = json.load(open(os.path.join(os.path.dirname(PCG), "..", "examples", "tubes.json"), encoding="utf-8"))
    g, _ = pcg.wfc(1, ts, 40, 24)
    s, r = 14, 3
    TEAL, RIM = (0x2a, 0x8c, 0x8c), (0x18, 0x4a, 0x50)
    cv = Canvas(40 * s, 24 * s)
    for y, row in enumerate(g):
        for x, t in enumerate(row):
            cx, cy = x * s + s // 2, y * s + s // 2
            arms = {"N": (0, -1), "E": (1, 0), "S": (0, 1), "W": (-1, 0)}
            for side in t if t != "x" else "":
                dx, dy = arms[side]
                for i in range(s // 2 + 1):
                    for d in range(-r - 1, r + 2):
                        c = RIM if abs(d) == r + 1 else TEAL
                        cv.put(cx + dx * i + (d if dy else 0), cy + dy * i + (d if dx else 0), c)
            if len(t) == 1 and t != "x" or len(t) >= 3:
                cv.box(cx - r - 1, cy - r - 1, 2 * r + 3, RIM if len(t) == 1 else TEAL)
                if len(t) == 1:
                    cv.box(cx - 1, cy - 1, 3, GOLD)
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


TEX_INK = {"#": (0x90, 0x40, 0x30), ".": (0xd8, 0xcc, 0xb0), "O": (0x70, 0x70, 0x78), "o": (0xa0, 0xa0, 0xa8),
           "[": BLUE, "]": BLUE, "/": GOLD, chr(92): GOLD}


def render_texsynth(out):
    """Three built-in exemplars (left) each quilted to 64x32 (right), one row per exemplar."""
    s, rows = 6, []
    for i, name in enumerate(["bricks", "pebbles", "weave"]):
        ex = [list(r) for r in pcg.TEXSYNTH_EXEMPLARS[name]]
        rows.append((ex, pcg.texsynth(ex, 64, 32, i + 1, "quilt", patch=6, overlap=2)["out"]))
    exw = max(len(e[0]) for e, _ in rows)
    cv = Canvas((exw + 2 + 64) * s, 3 * 34 * s)
    for i, (ex, o) in enumerate(rows):
        oy = i * 34 * s
        for grid, ox in ((ex, 0), (o, (exw + 2) * s)):
            for y, row in enumerate(grid):
                for x, ch in enumerate(row):
                    cv.box(ox + x * s, oy + y * s, s, TEX_INK.get(ch, PAPER))
    cv.save(out)


def render_platform(out):
    """Seeds 1-4 side by side: walls ink, start green, exit gold."""
    s, lvls = 5, [pcg.platform(sd) for sd in range(1, 5)]
    w, h = len(lvls[0]["rows"][0]), len(lvls[0]["rows"])
    cv = Canvas(4 * (w + 2) * s, h * s)
    for i, lv in enumerate(lvls):
        ox = i * (w + 2) * s
        for y, row in enumerate(lv["rows"]):
            for x, ch in enumerate(row):
                cv.box(ox + x * s, y * s, s, {"#": INK, "S": GREEN, "E": GOLD}.get(ch, PAPER))
    cv.save(out)


def _thick(cv, x0, y0, x1, y1, c, t=1):
    for dx in range(-t, t + 1):
        for dy in range(-t, t + 1):
            if dx * dx + dy * dy <= t * t:
                cv.line(x0 + dx, y0 + dy, x1 + dx, y1 + dy, c)


def _disc(cv, x, y, r, c):
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dx * dx + dy * dy <= r * r:
                cv.put(x + dx, y + dy, c)


def render_constellation(out):
    """Seed 1 sky: stars sized and lit by magnitude, figure lines in bright gold, figure stars ringed."""
    sky, k = pcg.constellation(1), 9
    bg = (0x0a, 0x0e, 0x24)
    cv = Canvas(int(sky["w"] * k), int(sky["h"] * k), bg)
    pos = {st["id"]: (int(st["x"] * k), int(st["y"] * k)) for st in sky["stars"]}
    for st in sky["stars"]:  # faint field stars first
        lum = max(70, min(200, int(230 - (st["mag"] + 1.5) * 18)))
        cv.put(*pos[st["id"]], (lum, lum, min(255, lum + 25)))
    fig = set()
    for c in sky["constellations"]:
        for a, b in c["lines"]:
            _thick(cv, *pos[a], *pos[b], (0x60, 0x4c, 0x18), 2)
        for a, b in c["lines"]:
            _thick(cv, *pos[a], *pos[b], (0xf4, 0xc4, 0x48), 1)
            fig.update((a, b))
    for st in sky["stars"]:
        if st["id"] in fig or st["mag"] < 2.5:
            r = max(2, int((sky["limit"] + 2 - st["mag"]) / 1.6))
            x, y = pos[st["id"]]
            _disc(cv, x, y, r + 2, (0x30, 0x3c, 0x70))
            _disc(cv, x, y, r, (0xff, 0xfa, 0xe8))
    cv.save(out)


FOREST_INK = {"birch": (0xd8, 0xd0, 0x70), "oak": (0x50, 0x90, 0x40), "beech": (0x20, 0x50, 0x30)}


def _plot(cv, ser, keys, x0, y0, w, h):
    top = max(max(p[k] for k in keys) for p in ser) or 1
    for k, col in keys.items():
        pts = [(x0 + int(i * (w - 1) / (len(ser) - 1)), y0 + h - 1 - int(p[k] * (h - 1) / top))
               for i, p in enumerate(ser)]
        for a, b in zip(pts, pts[1:]):
            cv.line(*a, *b, col)


def render_forest(out):
    """Seed 1 after 400 years: tree map (birch pale, oak mid, beech dark, brighter = taller),
    species counts over the years below."""
    sim, s, ch = pcg.forest(1), 10, 120
    w, h = sim["params"]["w"], sim["params"]["h"]
    cv = Canvas(w * s, h * s + ch + 8)
    for t in sim["final"]:
        f = 0.5 + 0.5 * min(1, t["h"] / 90)
        cv.box(t["x"] * s + 1, t["y"] * s + 1, s - 2, tuple(int(v * f) for v in FOREST_INK[t["species"]]))
    _plot(cv, sim["series"], FOREST_INK, 0, h * s + 8, w * s, ch)
    cv.save(out)


def render_ecosim(out):
    """Seed 1 wolf-sheep-grass run over 800 steps. Left: one panel per species, each scaled
    to its own range (grass green, sheep gold, wolves red). Right: sheep against wolves,
    the predator-prey cycle as a loop (early steps pale, late steps dark)."""
    ser = pcg.ecosim(1)["series"]
    pw, ph, gap = 620, 110, 10
    cv = Canvas(pw + gap + 3 * ph + 2 * gap + 20, 3 * ph + 2 * gap)
    for i, (key, col) in enumerate((("grass", GREEN), ("prey", GOLD), ("pred", RED))):
        y0 = i * (ph + gap)
        vals = [p[key] for p in ser]
        lo, hi = min(vals), max(vals) or 1
        for yy in range(ph):
            for xx in range(pw):
                cv.put(xx, y0 + yy, (0xf2, 0xec, 0xdc))
        for f in (0.25, 0.5, 0.75):
            cv.line(0, y0 + int(ph * f), pw - 1, y0 + int(ph * f), (0xd8, 0xd0, 0xbc))
        pts = [(int(j * (pw - 1) / (len(vals) - 1)), y0 + ph - 4 - int((v - lo) * (ph - 8) / max(1, hi - lo)))
               for j, v in enumerate(vals)]
        for a, b in zip(pts, pts[1:]):
            _thick(cv, *a, *b, col, 1)
    ox, side = pw + gap + 10, 3 * ph + 2 * gap
    for yy in range(side):
        for xx in range(side):
            cv.put(ox + xx, yy, (0xf2, 0xec, 0xdc))
    def smooth(v, r=12):
        return [sum(v[max(0, j - r):j + r + 1]) / len(v[max(0, j - r):j + r + 1]) for j in range(len(v))]
    px, pd = smooth([p["prey"] for p in ser]), smooth([p["pred"] for p in ser])
    ax, bx, ay, by = min(px), max(px), min(pd), max(pd)
    pts = [(ox + 6 + int((a - ax) * (side - 12) / max(1, bx - ax)), side - 6 - int((b - ay) * (side - 12) / max(1, by - ay)))
           for a, b in zip(px, pd)]
    for j, (a, b) in enumerate(zip(pts, pts[1:])):
        f = j / len(pts)
        _thick(cv, *a, *b, tuple(int(0xe0 + (c - 0xe0) * (0.25 + 0.75 * f)) for c in (0x60, 0x30, 0x80)), 1)
    _disc(cv, *pts[0], 4, GREEN)
    _disc(cv, *pts[-1], 4, INK)
    cv.save(out)


FONT = dict(DIGITS, **{"0": "111101101101111", "9": "111101111001111", "/": "001001010100100"})


RECORD = None  # a list while --recipes renders: every pcg.py call a picture makes


def _cli(*args):
    if RECORD is not None:
        RECORD.append(list(args))
    return subprocess.run([sys.executable, PCG] + list(args), capture_output=True, text=True, check=True).stdout


def text_grid(text, colors, s=8):
    """Draw a glyph grid: mapped chars fill their cell, digits and '/' use a 3x5 font."""
    rows = text.rstrip("\n").splitlines()
    w = max(len(r) for r in rows)
    cv = Canvas(w * s, len(rows) * s)
    k = max(1, s // 6)
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch in colors:
                cv.box(x * s, y * s, s, colors[ch])
            elif ch in FONT:
                for i, bit in enumerate(FONT[ch]):
                    if bit == "1":
                        cv.box(x * s + (s - 3 * k) // 2 + (i % 3) * k, y * s + (s - 5 * k) // 2 + (i // 3) * k, k, INK)
    return cv


def _side(cvs, gap=12):
    """Lay canvases out left to right on one paper canvas."""
    out, ox = Canvas(sum(c.w for c in cvs) + gap * (len(cvs) - 1), max(c.h for c in cvs)), 0
    for c in cvs:
        for y in range(c.h):
            out.px[y][ox * 3:(ox + c.w) * 3] = c.px[y]
        ox += c.w + gap
    return out


def render_racetrack(out):
    """Seeds 1-4 in a 2x2 grid, drawn as circuits: grass, kerb, asphalt, white centre
    dashes, a chequered start line."""
    import json
    s, cvs = 7, []
    asph, kerb, grass = (0x4a, 0x4c, 0x52), (0xe8, 0xe8, 0xe8), (0x5c, 0x9c, 0x48)
    for sd in range(1, 5):
        pts = json.loads(_cli("racetrack", "--seed", str(sd), "--json"))["path"]
        cv = Canvas(100 * s, 60 * s, grass)
        segs = [((round(x0 * s), round(y0 * s)), (round(x1 * s), round(y1 * s)))
                for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1])]
        for a, b in segs:
            _thick(cv, *a, *b, kerb, 12)
        for a, b in segs:
            _thick(cv, *a, *b, asph, 10)
        run = 0
        for a, b in segs:
            n = max(abs(b[0] - a[0]), abs(b[1] - a[1]), 1)
            for i in range(n):
                if (run + i) // 10 % 2 == 0:
                    _disc(cv, round(a[0] + (b[0] - a[0]) * i / n), round(a[1] + (b[1] - a[1]) * i / n), 1, kerb)
            run += n
        x, y = segs[0][0]
        for j in range(-3, 3):
            for i in range(-1, 1):
                cv.box(x + i * 5, y + j * 4, 5 if i else 5, kerb if (i + j) % 2 else INK)
        cvs.append(cv)
    top, bot = _side(cvs[:2], 14), _side(cvs[2:], 14)
    full = Canvas(top.w, top.h + bot.h + 14)
    for y in range(top.h):
        full.px[y][:] = top.px[y]
    for y in range(bot.h):
        full.px[top.h + 14 + y][:] = bot.px[y]
    full.save(out)


def _blob_tile(cv, x, y, k, m, fill):
    """One blob-47 tile at (x, y), k px a side: fill where its 3x3 subcell is solid."""
    t = k // 3
    sub = {(1, 1): None, (1, 0): 1, (2, 0): 2, (2, 1): 4, (2, 2): 8, (1, 2): 16, (0, 2): 32, (0, 1): 64, (0, 0): 128}
    for (sx, sy), b in sub.items():
        if b is None or m & b:
            for yy in range(t):
                for xx in range(t):
                    cv.put(x + sx * t + xx, y + sy * t + yy, fill)


def _hue(i):
    import colorsys
    if pcg.BLOB47[i] == 255:
        return 0x50, 0x54, 0x5c
    r, g, b = colorsys.hsv_to_rgb((i * 0.618) % 1, 0.55, 0.62)
    return int(r * 255), int(g * 255), int(b * 255)


def render_autotile(out):
    """All 47 blob tiles, then a seed-1 cave with each wall cell drawn as the pcg.autotile tile it picked."""
    g = [list(r) for r in _cli("cave", "--seed", "1", "--width", "40", "--height", "18").split()]
    tiles, _ = pcg.autotile(g)
    k, cols = 24, 24
    atlas_h = 2 * (k + 6)
    w, h = len(tiles[0]), len(tiles)
    cv = Canvas(max(cols * (k + 6), w * k) + 8, atlas_h + 10 + h * k + 8)
    for i, m in enumerate(pcg.BLOB47):
        x, y = 4 + (i % cols) * (k + 6), 4 + (i // cols) * (k + 6)
        cv.box(x - 1, y - 1, k + 2, (0xc8, 0xc0, 0xac))
        cv.box(x, y, k, PAPER)
        _blob_tile(cv, x, y, k, m, _hue(i))
    oy = atlas_h + 10
    for y in range(h):
        for x in range(w):
            i = tiles[y][x]
            if i >= 0:
                _blob_tile(cv, 4 + x * k, oy + y * k, k, pcg.BLOB47[i], _hue(i))
    for x in range(w + 1):
        cv.line(4 + x * k, oy, 4 + x * k, oy + h * k, (0xc8, 0xc0, 0xac))
    for y in range(h + 1):
        cv.line(4, oy + y * k, 4 + w * k, oy + y * k, (0xc8, 0xc0, 0xac))
    cv.save(out)


GOLF_INK = {"t": (0xc0, 0x40, 0x40), "=": (0x70, 0xc0, 0x50), ",": (0x50, 0x98, 0x40), ":": (0x40, 0x78, 0x34),
            "^": (0x1c, 0x48, 0x24), "S": (0xe8, 0xd8, 0xa0), "~": (0x40, 0x80, 0xd0), "g": (0x90, 0xe0, 0x70), "o": INK}


def render_golf(out):
    """Seeds 1-4 (par 5, 3, 4, 5): tee red, fairway, rough, trees, sand, water, green, cup; green at the top."""
    import json
    cvs = []
    for sd in range(1, 5):
        grid = json.loads(_cli("golf", "--seed", str(sd), "--json"))["grid"]
        cvs.append(text_grid(chr(10).join(reversed(grid)), GOLF_INK, 6))
    _side(cvs).save(out)


SHIP_INK = {"#": INK, ".": PAPER, "+": GOLD, "E": RED, "B": BLUE, "A": (0x80, 0xc0, 0xd0), "C": GREEN,
            "G": (0xc0, 0x70, 0x30), "L": (0xb0, 0x60, 0xb0), "S": GREY}


def render_ship(out):
    """Seeds 1-3 and seed 1 wrecked: hull ink, doors gold, room tags coloured by role."""
    def plan(*a):
        return text_grid(_cli("ship", *a).strip("\n").split("\n\n")[0], SHIP_INK, 6)
    _side([plan("--seed", "1"), plan("--seed", "2"), plan("--seed", "3"), plan("--seed", "1", "--wreck")]).save(out)


def render_sokoban(out):
    """Seeds 1-4: walls ink, goals gold, boxes brown, box on goal green, player red."""
    c = {"#": INK, ".": GOLD, "$": (0x90, 0x60, 0x30), "*": GREEN, "@": RED, "+": RED}
    tmp, cvs = out + ".xsb", []
    for sd in range(1, 5):
        _cli("sokoban", "--seed", str(sd), "--out", tmp)
        with open(tmp) as f:
            cvs.append(text_grid(f.read(), c, 16))
    os.remove(tmp)
    _side(cvs).save(out)


def glyphs(cv, x, y, text, k=2, c=INK):
    """Write digits and '/' at (x, y) in the 3x5 font, k pixels per font dot."""
    for j, ch in enumerate(text):
        for i, bit in enumerate(FONT.get(ch, "0" * 15)):
            if bit == "1":
                cv.box(x + j * 4 * k + (i % 3) * k, y + (i // 3) * k, k, c)


def render_nonogram(out):
    """Seed 1 solution (15x15) with its row clues left and column clues on top."""
    import json
    p, s, m = json.loads(_cli("nonogram", "--seed", "1", "--json")), 16, 64
    w, h = p["width"], p["height"]
    cv = Canvas(m + w * s + 1, m + h * s + 1)
    for y, row in enumerate(p["solution"]):
        for x, ch in enumerate(row):
            cv.box(m + x * s, m + y * s, s, GREY)
            cv.box(m + x * s + 1, m + y * s + 1, s - 1, INK if ch == "#" else PAPER)
    for y, clue in enumerate(p["rows"]):
        t = " ".join(map(str, clue)) or "0"
        glyphs(cv, m - 4 - len(t) * 8, m + y * s + 3, t)
    for x, clue in enumerate(p["cols"]):
        for j, n in enumerate(reversed(clue or [0])):
            glyphs(cv, m + x * s + 5, m - 14 - j * 13, str(n)[-1] if n < 10 else str(n))
    cv.save(out)


def render_kakuro(out):
    """Seed 4 solved (the roomiest of seeds 1-8): black cells ink, down sum bottom-left, across top-right."""
    import json
    p, s = json.loads(_cli("kakuro", "--seed", "4", "--json")), 32
    cv = Canvas(p["width"] * s + 1, p["height"] * s + 1, GREY)
    clue = {}
    for c in p["clues"]:
        clue.setdefault((c["x"], c["y"]), {})[c["dir"]] = str(c["sum"])
    for y, row in enumerate(p["solution"]):
        for x, ch in enumerate(row):
            cv.box(x * s + 1, y * s + 1, s - 1, INK if ch == "#" else PAPER)
            if ch != "#":
                glyphs(cv, x * s + 13, y * s + 11, ch)
    for (x, y), d in clue.items():
        cv.line(x * s + 1, y * s + 1, x * s + s, y * s + s, GREY)
        if "d" in d:
            glyphs(cv, x * s + 3, y * s + s - 12, d["d"], 2, PAPER)
        if "a" in d:
            glyphs(cv, x * s + s - 2 - len(d["a"]) * 8, y * s + 3, d["a"], 2, PAPER)
    cv.save(out)


def render_slitherlink(out):
    """Seed 1: the single loop (red) over the clue grid."""
    text_grid(_cli("slitherlink", "--seed", "1"), {"+": GREY, "-": RED, "|": RED}, 10).save(out)


REGION_INK = [(0xe0, 0xc8, 0xa0), (0xb8, 0xd8, 0xb0), (0xa8, 0xc8, 0xe0), (0xe0, 0xb0, 0xb8), (0xd0, 0xc0, 0xe8),
              (0xc8, 0xe0, 0xe0), (0xe8, 0xe0, 0xa8), (0xc0, 0xc0, 0xc0), (0xe8, 0xc8, 0xe0), (0xb0, 0xe0, 0xc8)]


def render_starbattle(out):
    """Seed 1 (8x8, one star): regions tinted, stars red."""
    rows, s = _cli("starbattle", "--seed", "1").strip().splitlines(), 28
    cv = Canvas(len(rows[0]) * s, len(rows) * s, INK)
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            cv.box(x * s + 1, y * s + 1, s - 2, PAPER if ch == "*" else REGION_INK[(ord(ch) - 65) % len(REGION_INK)])
            if ch == "*":
                cv.box(x * s + 8, y * s + 8, s - 16, RED)
    cv.save(out)


def render_hashi(out):
    """Seed 1: islands as numbers, single bridges grey, double bridges ink."""
    text_grid(_cli("hashi", "--seed", "1"), {"-": GREY, "|": GREY, "=": INK, "H": INK}, 14).save(out)


RENDERS = {"poisson": render_poisson, "wfc": render_wfc, "rooms": render_rooms, "path": render_path,
           "dmap": render_dmap, "populate": render_populate, "scatter": render_scatter,
           "minesweeper": render_minesweeper, "texsynth": render_texsynth, "platform": render_platform,
           "voxcave": lambda out: render_voxcave(out),
           "pcb": lambda out: render_pcb(out),
           "raygun": lambda out: render_raygun(out),
           "ambience": lambda out: render_ambience(out),
           "sprite": lambda out: render_sprite(out),
           "icon": lambda out: render_icon(out),
           "breed": lambda out: render_breed(out),
           "critter": lambda out: render_critter(out),
           "clockwork": lambda out: render_clockwork(out),
           "bricks": lambda out: render_bricks(out),
           "agate": lambda out: render_agate(out),
           "agate-eyes": lambda out: render_agate(out, eyes=5),
           "norinori": lambda out: render_norinori(out),
           "lits": lambda out: render_lits(out),
           "heyawake": lambda out: render_heyawake(out),
           "constellation": render_constellation, "forest": render_forest, "ecosim": render_ecosim,
           "racetrack": render_racetrack, "autotile": render_autotile, "golf": render_golf, "ship": render_ship, "sokoban": render_sokoban,
           "nonogram": render_nonogram, "kakuro": render_kakuro, "slitherlink": render_slitherlink,
           "starbattle": render_starbattle, "hashi": render_hashi}


# ------------------------------------------------ SVG cards for text generators
# Prose, verse, chronicles and trees are pictured as the exact seeded text on a
# card; SVG keeps the accents and IPA that the 3x5 PNG font cannot draw.
EX = os.path.join(os.path.dirname(PCG), "..", "examples")


def _cliu(*args):
    if RECORD is not None:
        RECORD.append(list(args))
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, PCG] + list(args), capture_output=True, check=True,
                          env=env).stdout.decode("utf-8").replace("\r\n", "\n")


def _esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _svg(out, parts, w, h):
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d">\n' % (w, h))
        f.write("\n".join(parts) + "\n</svg>\n")


def text_card(text, out, title, width=92, lines=28):
    rows = [ln if len(ln) <= width else ln[:width - 3] + "..." for ln in text.rstrip("\n").split("\n")[:lines]]
    w, h = 16 + 8 * max(len(title), max(len(r) for r in rows)), 46 + 16 * len(rows)
    parts = ['<rect width="100%" height="100%" fill="#e8e0cc"/>',
             '<text x="8" y="22" font-family="monospace" font-size="14" font-weight="bold" fill="#d03030">%s</text>'
             % _esc(title)]
    for i, r in enumerate(rows):
        parts.append('<text x="8" y="%d" font-family="monospace" font-size="13" fill="#20222a" '
                     'xml:space="preserve">%s</text>' % (44 + 16 * i, _esc(r)))
    _svg(out, parts, w, h)


def card(*args, **kw):
    title = "pcg.py " + " ".join(os.path.basename(a) if os.sep in a else a for a in args)
    return lambda out: text_card(_cliu(*args), out, title, **kw)


def render_crossword(out):
    """Seed 1: the filled 9x9 grid with clue numbers, blocks dark."""
    grid = [r.split() for r in _cliu("crossword", "--seed", "1").splitlines()
            if r and not r.startswith(("Across", "Down", "{"))]
    s, n, num, parts = 36, len(grid), 0, []
    for y, row in enumerate(grid):
        for x, ch in enumerate(row):
            blk = ch == "#"
            parts.append('<rect x="%d" y="%d" width="%d" height="%d" fill="%s" stroke="#20222a"/>'
                         % (x * s + 1, y * s + 1, s, s, "#20222a" if blk else "#e8e0cc"))
            if blk:
                continue
            across = (x == 0 or row[x - 1] == "#") and x + 1 < n and row[x + 1] != "#"
            down = (y == 0 or grid[y - 1][x] == "#") and y + 1 < n and grid[y + 1][x] != "#"
            if across or down:
                num += 1
                parts.append('<text x="%d" y="%d" font-family="sans-serif" font-size="9">%d</text>'
                             % (x * s + 3, y * s + 11, num))
            parts.append('<text x="%d" y="%d" font-family="sans-serif" font-size="18" text-anchor="middle">%s</text>'
                         % (x * s + s // 2 + 1, y * s + 28, ch.upper()))
    _svg(out, parts, n * s + 2, n * s + 2)


def render_markov(out):
    names = json.loads(_cliu("markov", os.path.join(EX, "names.txt"), "--seed", "1", "-n", "16"))["names"]
    text_card("\n".join(names), out, "pcg.py markov names.txt --seed 1 -n 16")


def render_verse(out):
    text = _cliu("verse", "--seed", "1", "--form", "limerick") + "\n" + _cliu("verse", "--seed", "1", "--form", "haiku")
    text_card(text, out, "pcg.py verse --seed 1 --form limerick, then --form haiku")


def render_scansion(out):
    """scansion.py (not pcg.py), on examples/poem.txt; the dictionary has to be there (scansion.py dict --fetch)."""
    args = ["check", os.path.join(EX, "poem.txt"), "--meter", "iambic", "--feet", "5", "--rhyme", "abab"]
    p = subprocess.run([sys.executable, os.path.join(os.path.dirname(PCG), "scansion.py")] + args, capture_output=True)
    if p.returncode != 1:  # the poem has two faults on purpose
        raise RuntimeError(p.stderr.decode("utf-8") or "scansion.py found nothing wrong with examples/poem.txt")
    text_card(p.stdout.decode("utf-8").replace("\r\n", "\n"), out, "scansion.py check poem.txt --meter iambic --feet 5 --rhyme abab", width=120)


def render_affix(out):
    items = json.loads(_cliu("affix", os.path.join(EX, "affixes.json"), "--seed", "3", "-n", "12"))["items"]
    rows = ["%-10s %-28s %s" % (it["rarity"], it["name"], ", ".join(
        "%s %+d" % (a["stat"], a["value"]) for a in it["affixes"]) or "-") for it in items]
    text_card("\n".join(rows), out, "pcg.py affix affixes.json --seed 3 -n 12")


def render_loot(out):
    tbl, text = os.path.join(EX, "loot.json"), ""
    for mode in ("roll", "bag"):
        st = json.loads(_cliu("loot", tbl, "--seed", "1", "-n", "200", "--mode", mode, "--stats"))
        text += "--mode %s, 200 drops\n" % mode + "\n".join(
            "  %-16s count %3d  longest drought %3d" % (k, v, st["longest_drought"][k])
            for k, v in st["counts"].items()) + "\n"
    text_card(text, out, "pcg.py loot loot.json --seed 1 -n 200 --mode <m> --stats")


def render_pieces(out):
    rows = []
    for m in ("random", "nes", "bag7", "tgm3"):
        st = json.loads(_cliu("pieces", "--seed", "1", "-n", "42", "--mode", m))
        rows.append("%-6s %s  drought %2d flood %d" % (m, st["sequence"], st["max_drought"], st["flood"]))
    text_card("\n".join(rows), out, "pcg.py pieces --seed 1 -n 42 --mode <m>")


def render_rhythm(out):
    d = json.loads(_cliu("rhythm", "--seed", "1"))
    rows = ["%-7s %s" % (k, v) for k, v in d["patterns"].items()]
    rows += ["", "melody  " + " ".join(n["note"] for n in d["notes"])]
    text_card("\n".join(rows), out, "pcg.py rhythm --seed 1  (%s %s)" % (d["root"], d["scale"]))


def render_chords(out):
    d = json.loads(_cliu("chords", "--seed", "1"))
    rows = ["      " + "  ".join("%-5s" % c["roman"] for c in d["chords"])]
    for i, part in enumerate(("S", "A", "T", "B")):
        rows.append("%-5s " % part + "  ".join("%-5s" % c["notes"][i] for c in d["chords"]))
    rows += ["", "parallels %(parallels)d  crossings %(crossings)d  illegal moves %(illegal_moves)d" % d["stats"]]
    text_card("\n".join(rows), out, "pcg.py chords --seed 1  (%s, %s cadence)" % (d["key"], d["cadence"]))


def render_sfx(out):
    rows = ["preset     wave    sec    Hz start -> end   pitch over time"]
    for pre in ("coin", "jump", "laser", "explosion", "powerup", "hit", "blip"):
        d = json.loads(_cliu("sfx", "--preset", pre, "--seed", "1"))
        p, st = d["params"], d["stats"]
        import math as _m
        cols = []
        for i in range(24):
            t = i / 23.0
            semi = p["arp"][min(len(p["arp"]) - 1, int(t * len(p["arp"])))] if p["arp"] else 12 * p["slide_oct"] * t
            f = p["f0"] * 2 ** (semi / 12.0)
            cols.append(" .:-=+*#%@"[max(0, min(9, int((_m.log2(f) - 6) * 1.5)))])
        rows.append("%-10s %-7s %.2f  %5d -> %-5d   %s" % (pre, p["wave"], st["seconds"], st["f_start"], st["f_end"], "".join(cols)))
    rows += ["", "darker glyph = higher pitch; seed 1 of each preset; --mutate widens the ranges"]
    text_card(chr(10).join(rows), out, "pcg.py sfx --preset <name> --seed 1")


def render_melody(out):
    d = json.loads(_cliu("melody", "--seed", "1"))
    rows, bar = [], -1
    for n in d["notes"]:
        b = n["step"] // 16
        if b != bar:
            rows.append("%-4s " % n["chord"])
            bar = b
        rows[-1] += (n["note"] if n["strong"] else n["note"].lower()) + " "
    rows += ["", "UPPER = chord tone on beats 1 and 3; peak at %(peak_pos)s, max leap %(max_leap)d" % d["stats"]]
    text_card(chr(10).join(rows), out, "pcg.py melody --seed 1  (%s)" % d["key"])

def render_voxcave(out):
    """voxcave.py (not pcg.py): seed 1 CA cave, 8 Z slices, stray pockets tunnelled in."""
    vox = os.path.join(os.path.dirname(PCG), "voxcave.py")
    subprocess.run([sys.executable, vox, "ca", "--seed", "1", "--width", "48", "--height", "48",
                    "--depth", "8", "--connect", "tunnel", "--sheet", out], capture_output=True, check=True)


def render_pcb(out):
    """pcb.py (not pcg.py): seed 3 board, default 64x40, two copper layers."""
    script = os.path.join(os.path.dirname(PCG), "pcb.py")
    subprocess.run([sys.executable, script, "gen", "--seed", "3", "--png", out], capture_output=True, check=True)


def render_raygun(out):
    """raygun.py (not pcg.py): sheet of 8 guns, seeds 1-1 .. 1-8."""
    script = os.path.join(os.path.dirname(PCG), "raygun.py")
    subprocess.run([sys.executable, script, "sheet", "--seed", "1", "--count", "8", "--png", out],
                   capture_output=True, check=True)


def render_ambience(out):
    """ambience.py (not pcg.py): frames at 2.2 s of the rain, storm and night seed-1 MP4s, stacked (needs ffmpeg)."""
    import tempfile
    script = os.path.join(os.path.dirname(PCG), "ambience.py")
    tmp = tempfile.mkdtemp()
    pngs = []
    for p in ("rain", "storm", "night"):
        mp4 = os.path.join(tmp, p + ".mp4")
        subprocess.run([sys.executable, script, "gen", "--preset", p, "--seed", "1", "--mp4", mp4],
                       capture_output=True, check=True)
        pngs.append(os.path.join(tmp, p + ".png"))
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", "2.2", "-i", mp4, "-frames:v", "1", pngs[-1]],
                       check=True)
    args = ["ffmpeg", "-loglevel", "error", "-y"]
    for q in pngs:
        args += ["-i", q]
    subprocess.run(args + ["-filter_complex", "vstack=inputs=3", out], check=True)


def render_sprite(out):
    """sprite.py (not pcg.py): sheet of 16 sprites (humanoid, monster, ship in turn), seeds 1-1 .. 1-16."""
    script = os.path.join(os.path.dirname(PCG), "sprite.py")
    subprocess.run([sys.executable, script, "sheet", "--seed", "1", "--count", "16", "--kind", "mix", "--png", out],
                   capture_output=True, check=True)


def render_bricks(out):
    """bricks.py (not pcg.py): 6 brick towers, seeds 1-1 .. 1-6."""
    script = os.path.join(os.path.dirname(PCG), "bricks.py")
    subprocess.run([sys.executable, script, "sheet", "tower", "--seed", "1", "--count", "6", "--png", out],
                   capture_output=True, check=True)


def render_clockwork(out):
    """clockwork.py (not pcg.py): 12 clocks at 10:08, seeds 1-1 .. 1-12."""
    script = os.path.join(os.path.dirname(PCG), "clockwork.py")
    subprocess.run([sys.executable, script, "sheet", "--seed", "1", "--count", "12", "--png", out],
                   capture_output=True, check=True)


def render_critter(out):
    """critter.py (not pcg.py): first frames of 24 creatures, seeds 1-1 .. 1-24."""
    script = os.path.join(os.path.dirname(PCG), "critter.py")
    subprocess.run([sys.executable, script, "sheet", "--seed", "1", "--count", "24", "--png", out],
                   capture_output=True, check=True)


def render_breed(out):
    """breed.py (not pcg.py): a monster and a ship, then their 10 offspring, seeds 1-1 .. 1-10."""
    script = os.path.join(os.path.dirname(PCG), "breed.py")
    subprocess.run([sys.executable, script, "sheet", "sprite:monster:3", "sprite:ship:4", "--seed", "1", "--count", "10",
                    "--png", out], capture_output=True, check=True)


def render_icon(out):
    """icon.py (not pcg.py): sheet of 16 item icons (gem, potion, shield, sword in turn), seeds 1-1 .. 1-16."""
    script = os.path.join(os.path.dirname(PCG), "icon.py")
    subprocess.run([sys.executable, script, "sheet", "--seed", "1", "--count", "16", "--kind", "mix", "--png", out],
                   capture_output=True, check=True)


def render_agate(out, eyes=0):
    """agate.py (not pcg.py): sheet of 8 fortification agates, seeds 1-1 .. 1-8 (eyes > 0: eye agate)."""
    script = os.path.join(os.path.dirname(PCG), "agate.py")
    extra = ["--eyes", str(eyes)] if eyes else []
    subprocess.run([sys.executable, script, "sheet", "--seed", "1", "--count", "8", "--png", out] + extra,
                   capture_output=True, check=True)


def render_norinori(out):
    """norinori.py (not pcg.py): 4 puzzles with their answers, seeds 1-1 .. 1-4."""
    script = os.path.join(os.path.dirname(PCG), "norinori.py")
    subprocess.run([sys.executable, script, "sheet", "--seed", "1", "--count", "4", "--png", out],
                   capture_output=True, check=True)


def render_lits(out):
    """lits.py (not pcg.py): 4 puzzles with their answers, seeds 1-1 .. 1-4."""
    script = os.path.join(os.path.dirname(PCG), "lits.py")
    subprocess.run([sys.executable, script, "sheet", "--seed", "1", "--count", "4", "--png", out],
                   capture_output=True, check=True)


def render_heyawake(out):
    """heyawake.py (not pcg.py): 4 puzzles with their answers, seeds 1-1 .. 1-4."""
    script = os.path.join(os.path.dirname(PCG), "heyawake.py")
    subprocess.run([sys.executable, script, "sheet", "--seed", "1", "--count", "4", "--png", out],
                   capture_output=True, check=True)


SVG_RENDERS = {
    "affix": render_affix,
    "loot": render_loot,
    "pieces": render_pieces,
    "cards": card("cards", "--seed", "1"),
    "cocktail": card("cocktail", "--seed", "1"),
    "rhythm": render_rhythm,
    "chords": render_chords,
    "melody": render_melody,
    "sfx": render_sfx,
    "crossword": render_crossword,
    "grammar": card("grammar", os.path.join(EX, "tale.json"), "--seed", "1", "-n", "8"),
    "markov": render_markov,
    "verse": render_verse,
    "scansion": render_scansion,
    "conlang": card("conlang", "--seed", "1", width=110),
    "history": card("history", "--seed", "1"),
    "saga": card("saga", "--seed", "1"),
    "dialogue": card("dialogue", "--seed", "1"),
    "quest": card("quest", "--seed", "1"),
    "creature": card("creature", "--seed", "1"),
}


# (audio file stem, pcg.py args); "{out}" is the WAV path.
AUDIO = [
    ("rhythm-seed1", ["rhythm", "--seed", "1", "--mp4", "{out}"]),
    ("rhythm-seed2-dorian", ["rhythm", "--seed", "2", "--scale", "dorian", "--bars", "4", "--mp4", "{out}"]),
    ("chords-seed1", ["chords", "--seed", "1", "--mp4", "{out}"]),
    ("chords-seed3-minor", ["chords", "--seed", "3", "--minor", "--key", "A", "--mp4", "{out}"]),
    ("melody-seed1", ["melody", "--seed", "1", "--mp4", "{out}"]),
    ("melody-seed1-song", ["melody", "--seed", "1", "--song", "{wav}", "--mp4", "{out}"]),
    ("sfx-coin-seed1", ["sfx", "--preset", "coin", "--seed", "1", "--mp4", "{out}"]),
    ("sfx-jump-seed1", ["sfx", "--preset", "jump", "--seed", "1", "--mp4", "{out}"]),
    ("sfx-laser-seed1", ["sfx", "--preset", "laser", "--seed", "1", "--mp4", "{out}"]),
    ("sfx-explosion-seed1", ["sfx", "--preset", "explosion", "--seed", "1", "--mp4", "{out}"]),
    ("sfx-powerup-seed1", ["sfx", "--preset", "powerup", "--seed", "1", "--mp4", "{out}"]),
    ("sfx-hit-seed1", ["sfx", "--preset", "hit", "--seed", "1", "--mp4", "{out}"]),
    ("nes-jump-seed1", ["sfx", "--chip", "NES", "--preset", "jump", "--seed", "1", "--mp4", "{out}"]),
    ("nes-coin-seed1", ["sfx", "--chip", "NES", "--preset", "coin", "--seed", "1", "--mp4", "{out}"]),
    ("nes-laser-seed1", ["sfx", "--chip", "NES", "--preset", "laser", "--seed", "1", "--mp4", "{out}"]),
    ("nes-explosion-seed1", ["sfx", "--chip", "NES", "--preset", "explosion", "--seed", "1", "--mp4", "{out}"]),
    ("nes-powerup-seed1", ["sfx", "--chip", "NES", "--preset", "powerup", "--seed", "1", "--mp4", "{out}"]),
    ("nes-hit-seed1", ["sfx", "--chip", "NES", "--preset", "hit", "--seed", "1", "--mp4", "{out}"]),
    ("nes-blip-seed1", ["sfx", "--chip", "NES", "--preset", "blip", "--seed", "1", "--mp4", "{out}"]),
    ("nes-jingle-seed1", ["sfx", "--chip", "NES", "--preset", "jingle", "--seed", "1", "--mp4", "{out}"]),
    ("gb-jump-seed1", ["sfx", "--chip", "GB", "--preset", "jump", "--seed", "1", "--mp4", "{out}"]),
    ("gb-coin-seed1", ["sfx", "--chip", "GB", "--preset", "coin", "--seed", "1", "--mp4", "{out}"]),
    ("gb-laser-seed1", ["sfx", "--chip", "GB", "--preset", "laser", "--seed", "1", "--mp4", "{out}"]),
    ("gb-explosion-seed1", ["sfx", "--chip", "GB", "--preset", "explosion", "--seed", "1", "--mp4", "{out}"]),
    ("gb-powerup-seed1", ["sfx", "--chip", "GB", "--preset", "powerup", "--seed", "1", "--mp4", "{out}"]),
    ("gb-hit-seed1", ["sfx", "--chip", "GB", "--preset", "hit", "--seed", "1", "--mp4", "{out}"]),
    ("gb-blip-seed1", ["sfx", "--chip", "GB", "--preset", "blip", "--seed", "1", "--mp4", "{out}"]),
    ("gb-jingle-seed1", ["sfx", "--chip", "GB", "--preset", "jingle", "--seed", "1", "--mp4", "{out}"]),
    ("snes-jump-seed1", ["sfx", "--chip", "SNES", "--preset", "jump", "--seed", "1", "--mp4", "{out}"]),
    ("snes-coin-seed1", ["sfx", "--chip", "SNES", "--preset", "coin", "--seed", "1", "--mp4", "{out}"]),
    ("snes-laser-seed1", ["sfx", "--chip", "SNES", "--preset", "laser", "--seed", "1", "--mp4", "{out}"]),
    ("snes-explosion-seed1", ["sfx", "--chip", "SNES", "--preset", "explosion", "--seed", "1", "--mp4", "{out}"]),
    ("snes-powerup-seed1", ["sfx", "--chip", "SNES", "--preset", "powerup", "--seed", "1", "--mp4", "{out}"]),
    ("snes-hit-seed1", ["sfx", "--chip", "SNES", "--preset", "hit", "--seed", "1", "--mp4", "{out}"]),
    ("snes-blip-seed1", ["sfx", "--chip", "SNES", "--preset", "blip", "--seed", "1", "--mp4", "{out}"]),
    ("snes-jingle-seed1", ["sfx", "--chip", "SNES", "--preset", "jingle", "--seed", "1", "--mp4", "{out}"]),
    ("gen-jump-seed1", ["sfx", "--chip", "GEN", "--preset", "jump", "--seed", "1", "--mp4", "{out}"]),
    ("gen-coin-seed1", ["sfx", "--chip", "GEN", "--preset", "coin", "--seed", "1", "--mp4", "{out}"]),
    ("gen-laser-seed1", ["sfx", "--chip", "GEN", "--preset", "laser", "--seed", "1", "--mp4", "{out}"]),
    ("gen-explosion-seed1", ["sfx", "--chip", "GEN", "--preset", "explosion", "--seed", "1", "--mp4", "{out}"]),
    ("gen-powerup-seed1", ["sfx", "--chip", "GEN", "--preset", "powerup", "--seed", "1", "--mp4", "{out}"]),
    ("gen-hit-seed1", ["sfx", "--chip", "GEN", "--preset", "hit", "--seed", "1", "--mp4", "{out}"]),
    ("gen-blip-seed1", ["sfx", "--chip", "GEN", "--preset", "blip", "--seed", "1", "--mp4", "{out}"]),
    ("gen-jingle-seed1", ["sfx", "--chip", "GEN", "--preset", "jingle", "--seed", "1", "--mp4", "{out}"]),
    ("sid-jump-seed1", ["sfx", "--chip", "SID", "--preset", "jump", "--seed", "1", "--mp4", "{out}"]),
    ("sid-coin-seed1", ["sfx", "--chip", "SID", "--preset", "coin", "--seed", "1", "--mp4", "{out}"]),
    ("sid-laser-seed1", ["sfx", "--chip", "SID", "--preset", "laser", "--seed", "1", "--mp4", "{out}"]),
    ("sid-explosion-seed1", ["sfx", "--chip", "SID", "--preset", "explosion", "--seed", "1", "--mp4", "{out}"]),
    ("sid-powerup-seed1", ["sfx", "--chip", "SID", "--preset", "powerup", "--seed", "1", "--mp4", "{out}"]),
    ("sid-hit-seed1", ["sfx", "--chip", "SID", "--preset", "hit", "--seed", "1", "--mp4", "{out}"]),
    ("sid-blip-seed1", ["sfx", "--chip", "SID", "--preset", "blip", "--seed", "1", "--mp4", "{out}"]),
    ("sid-jingle-seed1", ["sfx", "--chip", "SID", "--preset", "jingle", "--seed", "1", "--mp4", "{out}"]),
    ("apple2-jump-seed1", ["sfx", "--chip", "APPLE2", "--preset", "jump", "--seed", "1", "--mp4", "{out}"]),
    ("apple2-coin-seed1", ["sfx", "--chip", "APPLE2", "--preset", "coin", "--seed", "1", "--mp4", "{out}"]),
    ("apple2-laser-seed1", ["sfx", "--chip", "APPLE2", "--preset", "laser", "--seed", "1", "--mp4", "{out}"]),
    ("apple2-explosion-seed1", ["sfx", "--chip", "APPLE2", "--preset", "explosion", "--seed", "1", "--mp4", "{out}"]),
    ("apple2-powerup-seed1", ["sfx", "--chip", "APPLE2", "--preset", "powerup", "--seed", "1", "--mp4", "{out}"]),
    ("apple2-hit-seed1", ["sfx", "--chip", "APPLE2", "--preset", "hit", "--seed", "1", "--mp4", "{out}"]),
    ("apple2-blip-seed1", ["sfx", "--chip", "APPLE2", "--preset", "blip", "--seed", "1", "--mp4", "{out}"]),
    ("apple2-jingle-seed1", ["sfx", "--chip", "APPLE2", "--preset", "jingle", "--seed", "1", "--mp4", "{out}"]),
    ("pcspk-jump-seed1", ["sfx", "--chip", "PCSPK", "--preset", "jump", "--seed", "1", "--mp4", "{out}"]),
    ("pcspk-coin-seed1", ["sfx", "--chip", "PCSPK", "--preset", "coin", "--seed", "1", "--mp4", "{out}"]),
    ("pcspk-laser-seed1", ["sfx", "--chip", "PCSPK", "--preset", "laser", "--seed", "1", "--mp4", "{out}"]),
    ("pcspk-explosion-seed1", ["sfx", "--chip", "PCSPK", "--preset", "explosion", "--seed", "1", "--mp4", "{out}"]),
    ("pcspk-powerup-seed1", ["sfx", "--chip", "PCSPK", "--preset", "powerup", "--seed", "1", "--mp4", "{out}"]),
    ("pcspk-hit-seed1", ["sfx", "--chip", "PCSPK", "--preset", "hit", "--seed", "1", "--mp4", "{out}"]),
    ("pcspk-blip-seed1", ["sfx", "--chip", "PCSPK", "--preset", "blip", "--seed", "1", "--mp4", "{out}"]),
    ("pcspk-jingle-seed1", ["sfx", "--chip", "PCSPK", "--preset", "jingle", "--seed", "1", "--mp4", "{out}"]),
    ("opl2-jump-seed1", ["sfx", "--chip", "OPL2", "--preset", "jump", "--seed", "1", "--mp4", "{out}"]),
    ("opl2-coin-seed1", ["sfx", "--chip", "OPL2", "--preset", "coin", "--seed", "1", "--mp4", "{out}"]),
    ("opl2-laser-seed1", ["sfx", "--chip", "OPL2", "--preset", "laser", "--seed", "1", "--mp4", "{out}"]),
    ("opl2-explosion-seed1", ["sfx", "--chip", "OPL2", "--preset", "explosion", "--seed", "1", "--mp4", "{out}"]),
    ("opl2-powerup-seed1", ["sfx", "--chip", "OPL2", "--preset", "powerup", "--seed", "1", "--mp4", "{out}"]),
    ("opl2-hit-seed1", ["sfx", "--chip", "OPL2", "--preset", "hit", "--seed", "1", "--mp4", "{out}"]),
    ("opl2-blip-seed1", ["sfx", "--chip", "OPL2", "--preset", "blip", "--seed", "1", "--mp4", "{out}"]),
    ("opl2-jingle-seed1", ["sfx", "--chip", "OPL2", "--preset", "jingle", "--seed", "1", "--mp4", "{out}"]),
    ("sb-jump-seed1", ["sfx", "--chip", "SB", "--preset", "jump", "--seed", "1", "--mp4", "{out}"]),
    ("sb-coin-seed1", ["sfx", "--chip", "SB", "--preset", "coin", "--seed", "1", "--mp4", "{out}"]),
    ("sb-laser-seed1", ["sfx", "--chip", "SB", "--preset", "laser", "--seed", "1", "--mp4", "{out}"]),
    ("sb-explosion-seed1", ["sfx", "--chip", "SB", "--preset", "explosion", "--seed", "1", "--mp4", "{out}"]),
    ("sb-powerup-seed1", ["sfx", "--chip", "SB", "--preset", "powerup", "--seed", "1", "--mp4", "{out}"]),
    ("sb-hit-seed1", ["sfx", "--chip", "SB", "--preset", "hit", "--seed", "1", "--mp4", "{out}"]),
    ("sb-blip-seed1", ["sfx", "--chip", "SB", "--preset", "blip", "--seed", "1", "--mp4", "{out}"]),
    ("sb-jingle-seed1", ["sfx", "--chip", "SB", "--preset", "jingle", "--seed", "1", "--mp4", "{out}"]),
    ("paula-jump-seed1", ["sfx", "--chip", "PAULA", "--preset", "jump", "--seed", "1", "--mp4", "{out}"]),
    ("paula-coin-seed1", ["sfx", "--chip", "PAULA", "--preset", "coin", "--seed", "1", "--mp4", "{out}"]),
    ("paula-laser-seed1", ["sfx", "--chip", "PAULA", "--preset", "laser", "--seed", "1", "--mp4", "{out}"]),
    ("paula-explosion-seed1", ["sfx", "--chip", "PAULA", "--preset", "explosion", "--seed", "1", "--mp4", "{out}"]),
    ("paula-powerup-seed1", ["sfx", "--chip", "PAULA", "--preset", "powerup", "--seed", "1", "--mp4", "{out}"]),
    ("paula-hit-seed1", ["sfx", "--chip", "PAULA", "--preset", "hit", "--seed", "1", "--mp4", "{out}"]),
    ("paula-blip-seed1", ["sfx", "--chip", "PAULA", "--preset", "blip", "--seed", "1", "--mp4", "{out}"]),
    ("paula-jingle-seed1", ["sfx", "--chip", "PAULA", "--preset", "jingle", "--seed", "1", "--mp4", "{out}"]),
    ("sfx-blip-seed1", ["sfx", "--preset", "blip", "--seed", "1", "--mp4", "{out}"]),
    ("sfx-select-seed1", ["sfx", "--preset", "select", "--seed", "1", "--mp4", "{out}"]),
    ("sfx-hurt-seed1", ["sfx", "--preset", "hurt", "--seed", "1", "--mp4", "{out}"]),
    ("sfx-teleport-seed1", ["sfx", "--preset", "teleport", "--seed", "1", "--mp4", "{out}"]),
    ("sfx-laser-mutate-seed7", ["sfx", "--preset", "laser", "--seed", "7", "--mutate", "0.8", "--mp4", "{out}"]),
    ("ambience-rain-seed1", ["ambience.py", "gen", "--preset", "rain", "--seed", "1", "--mp4", "{out}"]),
    ("ambience-wind-seed1", ["ambience.py", "gen", "--preset", "wind", "--seed", "1", "--mp4", "{out}"]),
    ("ambience-thunder-seed1", ["ambience.py", "gen", "--preset", "thunder", "--seed", "1", "--mp4", "{out}"]),
    ("ambience-crickets-seed1", ["ambience.py", "gen", "--preset", "crickets", "--seed", "1", "--mp4", "{out}"]),
    ("ambience-storm-seed1", ["ambience.py", "gen", "--preset", "storm", "--seed", "1", "--mp4", "{out}"]),
    ("ambience-night-seed1", ["ambience.py", "gen", "--preset", "night", "--seed", "1", "--mp4", "{out}"]),
    ("melody-seed3-minor-song", ["melody", "--seed", "3", "--minor", "--key", "A", "--bpm", "90", "--song", "{wav}", "--mp4", "{out}"]),
]


def render_audio(outdir, only):
    """Render AUDIO jobs to MP4 (synced highlight video + AAC); returns failures."""
    bad = 0
    os.makedirs(outdir, exist_ok=True)
    for stem, args in AUDIO:
        if only and stem.split("-")[0] not in only:
            continue
        wav, mp4 = os.path.join(outdir, stem + ".tmp.wav"), os.path.join(outdir, stem + ".mp4")
        script = PCG                       # args may start with a sibling script name (ambience.py)
        if args[0].endswith(".py"):
            script, args = os.path.join(os.path.dirname(PCG), args[0]), args[1:]
        r = subprocess.run([sys.executable, script] + [x.replace("{out}", mp4).replace("{wav}", wav) for x in args],
                           capture_output=True, text=True)
        ok = r.returncode == 0 and os.path.exists(mp4)
        if os.path.exists(wav):
            os.remove(wav)       # the wiki commits MP4s only
        bad += not ok
        print(("ok  " if ok else "FAIL") + " audio/" + stem + ("" if ok else " " + r.stderr[-300:]))
    return bad


# ------------------------------------------------ sub-pages (wikiwright L-173 `split-long-pages`)
# Gallery and Recipes are split by category so no page needs more than a few screens of scrolling.
# Each `## ` section belongs to the generator whose Generator-<name> page it links. A new generator
# must be added to one category here; `split_pages` refuses an unmapped section.
CATEGORIES = [
    # (group, page suffix, title, one line, generators)
    ("Mazes and levels", "Dungeons", "Dungeons and caves", "rooms, corridors, caves and dungeon structure",
     ["cave", "bsp", "walk", "rogue", "sieve", "ruin", "lockkey", "cyclic", "mission", "herringbone",
      "floorplan", "prefab", "rooms"]),
    ("Mazes and levels", "Mazes-and-puzzles", "Mazes and puzzles", "mazes and logic puzzles with one answer",
     ["maze", "prim", "polymaze", "minesweeper", "sokoban", "nonogram", "kakuro", "slitherlink",
      "starbattle", "hashi", "norinori", "lits", "heyawake", "crossword"]),
    ("Mazes and levels", "Levels", "Levels, tracks and courses", "platformers, golf, racetracks, ships, "
     "paths and pacing", ["platform", "golf", "racetrack", "ship", "path", "dmap", "populate", "dress"]),
    ("Audio", "Audio", "Music", "chords, drum rhythms and melodies, each with a player",
     ["rhythm", "chords", "melody"]),
    ("Audio", "Audio-Sfx", "Sound effects", "seeded retro sound effects and seamless weather ambience loops, "
     "each with a player", ["sfx", "ambience"]),
    ("Audio", "Audio-Chips", "Chip-era sound", "seeded sounds that obey one console or computer sound chip, "
     "each with a player", ["chip-NES", "chip-GB", "chip-SNES", "chip-GEN", "chip-SID", "chip-APPLE2", "chip-PCSPK", "chip-OPL2", "chip-SB", "chip-PAULA"]),
    ("Visual", "Terrain-and-nature", "Terrain and nature", "noise, erosion, regions, roads, planets, "
     "scatter and living systems", ["noise", "erode", "voronoi", "roads", "streets", "planet", "voxcave",
                                    "poisson", "scatter", "forest", "ecosim"]),
    ("Visual", "Patterns-and-space", "Patterns, tiles and space", "L-systems, tiles, automata, textures, "
     "galaxies, constellations, creatures, circuit boards, clocks, brick builds and agates", ["lsys", "wfc", "autotile", "life", "texsynth",
                                               "galaxy", "constellation", "creature", "dla", "spacecol", "pcb", "clockwork", "bricks",
                                               "agate"]),
    ("Visual", "Items-and-sprites", "Items and sprites", "pixel sprites, animated creatures, item icons, bred sprites and ray guns",
     ["sprite", "critter", "icon", "breed", "raygun"]),
    ("Text", "Text", "Text and tables", "names, languages, verse, dialogue, quests, sagas, cards, loot "
     "and cocktails", ["grammar", "markov", "verse", "scansion", "conlang", "history", "saga", "dialogue", "quest",
                       "affix", "loot", "pieces", "cards", "cocktail"]),
]
SPLIT_MARK = "<!-- split by tools/wiki_gallery.py --split; edit the sub-pages -->"


def _sections(text):
    """(intro, [section text]) split on `## ` headings outside code fences."""
    intro, secs, cur, fence = [], [], None, False
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith("```"):
            fence = not fence
        if not fence and line.startswith("## "):
            cur = [line]
            secs.append(cur)
        elif cur is None:
            intro.append(line)
        else:
            cur.append(line)
    return "\n".join(intro).strip(), ["\n".join(s).rstrip() for s in secs]


def _generator(section):
    import re
    m = re.search(r"\]\(Generator-([A-Za-z0-9-]+)\)", section)
    return m.group(1) if m else None


def split_pages(wiki, base):
    """Split <wiki>/<base>.md (or re-split its existing sub-pages) into category sub-pages and an index.
    Returns the list of sub-page names written."""
    import glob
    import re
    path = os.path.join(wiki, base + ".md")
    text = open(path, encoding="utf-8").read()
    intro, secs = _sections(text)
    if SPLIT_MARK in text:  # already split: gather the sections back from the sub-pages
        intro = text.split(SPLIT_MARK)[0].strip()
        secs = []
        for _, suffix, *_ in CATEGORIES:
            sub = os.path.join(wiki, "%s-%s.md" % (base, suffix))
            if os.path.exists(sub):
                secs += _sections(open(sub, encoding="utf-8").read())[1]
    where = {g: c for c in CATEGORIES for g in c[4]}
    buckets = {c[1]: [] for c in CATEGORIES}
    for s in secs:
        g = _generator(s)
        if g not in where:
            raise SystemExit("%s: section %r links no mapped generator (add it to CATEGORIES)"
                             % (base, s.split("\n")[0]))
        buckets[where[g][1]].append((where[g][4].index(g), s))
    written, index, group = [], [intro, "", SPLIT_MARK], None
    for grp, suffix, title, line, gens in CATEGORIES:
        items = [s for _, s in sorted(buckets[suffix], key=lambda t: t[0])]
        if not items:
            continue
        name = "%s-%s" % (base, suffix)
        head = "%s: %s. One part of the [%s](%s); the others are in the sidebar." % (title, line, base, base)
        with open(os.path.join(wiki, name + ".md"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(head + "\n\n" + "\n\n".join(items) + "\n")
        written.append(name)
        if grp != group:
            index += ["", "## " + grp, ""]
            group = grp
        thumb = ""
        if base == "Gallery":
            img = re.search(r"!\[[^\]]*\]\((images/[^)]+)\)", "\n".join(items))
            thumb = '<a href="%s"><img src="%s" width="160" align="left"></a> ' % (name, img.group(1)) if img else ""
        index += ["%s**[%s](%s)**: %s (%d).<br clear=\"left\">" % (thumb, title, name, line, len(items)), ""]
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(index).rstrip() + "\n")
    for old in glob.glob(os.path.join(wiki, base + "-*.md")):
        if os.path.basename(old)[:-3] not in written:
            os.remove(old)
    return written


def sidebar_links(wiki, subpages):
    """Put each base page's sub-pages, indented, under its sidebar entry (idempotent)."""
    import re
    path = os.path.join(wiki, "_Sidebar.md")
    lines = open(path, encoding="utf-8").read().replace("\r\n", "\n").split("\n")
    lines = [x for x in lines if not re.match(r"^\s+- \[[^\]]+\]\((Gallery|Recipes)-[A-Za-z-]+\)$", x)]
    titles = {s: t for _, s, t, _, _ in CATEGORIES}
    out = []
    for x in lines:
        out.append(x)
        m = re.match(r"^- \[[^\]]+\]\((Gallery|Recipes)\)$", x)
        if m:
            for name in subpages.get(m.group(1), []):
                out.append("  - [%s](%s)" % (titles[name.split("-", 1)[1]], name))
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(out))


# ------------------------------------------------ recipes (wikiwright L-174 `gallery-item-recipe`)
# Every gallery item has a brief description before it and the exact command after it. `--recipes`
# writes both into the Gallery-* sub-pages: the description from the generator page's first
# sentence (only when the item has none), the command block from JOBS, AUDIO or the pcg.py calls a
# drawn picture makes (recorded by running it), replaced on every run so it never goes stale.
ATTACH = os.path.join(HERE, "wiki_attachments.json")
EXTRA_CMDS = {
    "scansion": ["python skills/procwright/scripts/scansion.py dict --fetch",
                 "python skills/procwright/scripts/scansion.py check skills/procwright/examples/poem.txt --meter iambic --feet 5 --rhyme abab"],
    "ambience": ["python skills/procwright/scripts/ambience.py gen --preset rain --seed 1 --mp4 ambience-rain-seed1.mp4",
                 "python skills/procwright/scripts/ambience.py gen --preset storm --seed 1 --mp4 ambience-storm-seed1.mp4",
                 "python skills/procwright/scripts/ambience.py gen --preset night --seed 1 --mp4 ambience-night-seed1.mp4"],
    "planet": ["python skills/procwright/scripts/planet.py sheet --seed 1 --out planet-out"],
    "planet-space": ["python skills/procwright/scripts/planet.py space earthlike --seed 1 --width 1024 --dist 4.5 --phase 60 "
                     "--moon moon --w 960 --h 540 --out planet-out"],
    "planet-mars": ["python skills/procwright/scripts/planet.py ground mars --seed 1 --width 1024 --site land --views 1 "
                    "--w 960 --h 400 --sun-el 3 --sun-az -12 --out planet-out"],
    "planet-cubemap": ["python skills/procwright/scripts/planet.py cubemap earthlike --seed 1 --width 1024 --out planet-out"],
    "scatter": ["python skills/procwright/scripts/pcg.py scatter --seed 1 --width 96 --height 96 --png scatter.png",
                "# larger, on its terrain: python tools/wiki_gallery.py images --only scatter"],
    "voxcave": ["python skills/procwright/scripts/voxcave.py ca --seed 1 --width 48 --height 48 --depth 8 "
                "--connect tunnel --sheet voxcave.png"],
    "pcb": ["python skills/procwright/scripts/pcb.py gen --seed 3 --png pcb.png"],
    "raygun": ["python skills/procwright/scripts/raygun.py sheet --seed 1 --count 8 --png raygun.png"],
    "sprite": ["python skills/procwright/scripts/sprite.py sheet --seed 1 --count 16 --kind mix --png sprite.png"],
    "icon": ["python skills/procwright/scripts/icon.py sheet --seed 1 --count 16 --kind mix --png icon.png"],
    "bricks": ["python skills/procwright/scripts/bricks.py sheet tower --seed 1 --count 6 --png bricks.png"],
    "clockwork": ["python skills/procwright/scripts/clockwork.py sheet --seed 1 --count 12 --png clockwork.png"],
    "critter": ["python skills/procwright/scripts/critter.py sheet --seed 1 --count 24 --png critter.png"],
    "breed": ["python skills/procwright/scripts/breed.py sheet sprite:monster:3 sprite:ship:4 --seed 1 --count 10 --png breed.png"],
    "agate": ["python skills/procwright/scripts/agate.py sheet --seed 1 --count 8 --png agate.png"],
    "agate-eyes": ["python skills/procwright/scripts/agate.py sheet --seed 1 --count 8 --eyes 5 --png agate-eyes.png"],
    "norinori": ["python skills/procwright/scripts/norinori.py sheet --seed 1 --count 4 --png norinori.png"],
    "lits": ["python skills/procwright/scripts/lits.py sheet --seed 1 --count 4 --png lits.png"],
    "heyawake": ["python skills/procwright/scripts/heyawake.py sheet --seed 1 --count 4 --png heyawake.png"],
}
SCRIPT = "python skills/procwright/scripts/pcg.py"


def _q(arg, out_name=None):
    import shlex
    a = str(arg)
    if out_name and a in ("{out}",):
        return out_name
    if os.path.isabs(a):
        ex = os.path.abspath(EX)
        a = ("skills/procwright/examples/" + os.path.relpath(a, ex).replace(os.sep, "/")
             if os.path.abspath(a).startswith(ex) else os.path.basename(a))
    return shlex.quote(a)


def _pcg_line(args, out_name=None, wav_name=None):
    parts = []
    script = SCRIPT
    if args and args[0].endswith(".py"):
        script, args = SCRIPT.replace("pcg.py", args[0]), args[1:]
    for x in args:
        if x == "{out}":
            parts.append(out_name)
        elif x == "{wav}":
            parts.append(wav_name)
        else:
            parts.append(_q(x))
    return script + " " + " ".join(parts)


def recipe_commands():
    """stem -> list of command lines (images by stem, audio by AUDIO stem)."""
    import inspect
    import re
    import tempfile
    global RECORD
    cmds = {}
    for name, ext, args in JOBS:
        cmds[name] = [_pcg_line(args, name + "." + ext)]
    for stem, args in AUDIO:
        cmds[stem] = [_pcg_line(args, stem + ".mp4", stem + ".wav")]
    tmp = tempfile.mkdtemp()
    for table, ext in ((RENDERS, "png"), (SVG_RENDERS, "svg")):
        for name, fn in table.items():
            if name in EXTRA_CMDS:
                cmds[name] = list(EXTRA_CMDS[name])
                continue
            RECORD = []
            try:
                fn(os.path.join(tmp, name + "." + ext))
            except Exception as e:  # noqa: BLE001 - report the picture, keep the others
                print("FAIL recipe %s: %r" % (name, e))
            calls, RECORD = RECORD, None
            lines = []
            for c in calls:
                line = _pcg_line(c)
                if line not in lines:
                    lines.append(line)
            if not lines:
                try:
                    src = inspect.getsource(fn)
                except (OSError, TypeError):
                    src = ""
                lines = ["# pcg as a library: " + m
                         for m in dict.fromkeys(re.findall(r"pcg\.\w+\([^()]*\)", src))][:3]
                doc = (inspect.getdoc(fn) or "").split("\n")[0]
                if doc:
                    lines.insert(0, "# shows: " + doc)
            lines.append("# picture: python tools/wiki_gallery.py images --only %s" % name)
            cmds[name] = lines
    for k, v in EXTRA_CMDS.items():
        cmds.setdefault(k, list(v))
    return cmds


def _blurb(wiki, gen):
    """First sentence of Generator-<gen>.md's opening paragraph, without the `cmd`: lead-in."""
    import re
    path = os.path.join(wiki, "Generator-%s.md" % gen)
    if not os.path.exists(path):
        return None
    for line in open(path, encoding="utf-8").read().split("\n"):
        t = line.strip()
        if not t or t.startswith(("#", "!", "```", "|", "<", "**")):
            continue
        t = re.sub(r"^`[^`]+`(\s*\([^)]*\))?\s*:\s*", "", t)
        m = re.match(r"(.+?[.!?])(\s|$)", t)
        t = (m.group(1) if m else t)
        return t[0].upper() + t[1:] if t else None
    return None


ITEM_RE = __import__("re").compile(r"^\s*!\[[^\]]*\]\((images/([A-Za-z0-9_.-]+?)\.\w+)\)\s*$")
ATT_RE = __import__("re").compile(r"^\s*https://github\.com/user-attachments/assets/([\w-]+)\s*$")


def add_recipes(wiki, cmds=None):
    """Write description + command blocks around every item of every Gallery-* page; returns
    (pages changed, items without a known command)."""
    import glob
    import re
    cmds = cmds if cmds is not None else recipe_commands()
    att = json.load(open(ATTACH, encoding="utf-8"))
    changed, unknown = 0, []
    for path in sorted(glob.glob(os.path.join(wiki, "Gallery-*.md"))):
        old = open(path, encoding="utf-8").read()
        src, out, gen, i, fence = old.split("\n"), [], None, 0, False
        while i < len(src):
            line = src[i]
            if line.startswith("```"):
                fence = not fence
            h = re.match(r"^## .*\]\(Generator-([A-Za-z0-9-]+)\)", line)
            if h and not fence:
                gen = h.group(1)
            m, a = ITEM_RE.match(line), ATT_RE.match(line)
            if fence or not (m or a):
                out.append(line)
                i += 1
                continue
            stem = m.group(2) if m else att.get(a.group(1))
            # a description: any prose line back to the previous item, heading or code block
            described = False
            for prev in reversed(out):
                p = prev.strip()
                if not p:
                    continue
                if p.startswith(("#", "```")) or ITEM_RE.match(prev) or ATT_RE.match(prev):
                    break
                described = True
                break
            if not described:
                blurb = _blurb(wiki, gen) or "What `%s` makes with a fixed seed." % (gen or stem)
                out += [blurb, ""]
            out.append(line)
            i += 1
            # drop an existing recipe block right after the item, then write the fresh one
            j = i
            while j < len(src) and not src[j].strip():
                j += 1
            if j < len(src) and src[j].startswith("```"):
                k = j + 1
                while k < len(src) and not src[k].startswith("```"):
                    k += 1
                old_block = src[j + 1:k]
                i = k + 1
            else:
                old_block = None
            lines = cmds.get(stem)
            if not lines:
                unknown.append("%s: %s" % (os.path.basename(path), stem))
                lines = old_block
            if lines:
                out += ["", "```sh"] + lines + ["```"]
        new = "\n".join(out)
        new = re.sub(r"\n{3,}", "\n\n", new)
        if new != old:
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(new)
            changed += 1
    return changed, unknown


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--split", action="store_true",
                    help="outdir is the wiki clone: split Gallery and Recipes into category sub-pages "
                         "and link them in the sidebar (renders nothing)")
    ap.add_argument("--recipes", action="store_true",
                    help="outdir is the wiki clone: give every Gallery-* item a description before it and "
                         "its exact command after it (wikiwright L-174); renders into a temp folder only")
    a = ap.parse_args()
    if a.recipes:
        changed, unknown = add_recipes(a.outdir)
        print("recipes: %d pages changed" % changed)
        for u in unknown:
            print("no command known for " + u)
        return 1 if unknown else 0
    if a.split:
        subs = {b: split_pages(a.outdir, b) for b in ("Gallery", "Recipes")}
        sidebar_links(a.outdir, subs)
        for b, names in subs.items():
            print("%s: %s" % (b, ", ".join(names)))
        return 0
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
    for name, fn in SVG_RENDERS.items():
        if a.only and name not in a.only:
            continue
        out = os.path.join(a.outdir, name + ".svg")
        try:
            fn(out)
            print("ok   " + name + ".svg")
        except Exception as e:  # report and carry on, like the CLI jobs
            bad += 1
            print("FAIL " + name + ".svg " + repr(e))
    bad += render_audio(os.path.join(os.path.dirname(os.path.abspath(a.outdir)), "audio"), a.only)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
