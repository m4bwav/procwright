#!/usr/bin/env python3
"""icon.py: seeded pixel-art item icons (potions, swords, shields, gems) for procwright (standard library only).

Written clean-room for procwright (2026-12-20). Each kind is a small parametric shape
on a 16x16 canvas: the seed picks the silhouette parameters (bottle shape, neck, fill
level; blade length, tip, guard, pommel; shield outline and emblem; gem cut), the left
half is drawn as material labels (glass, liquid, cork, blade, edge, guard, grip, rim,
face, emblem, table, crown, pavilion) and mirrored, then sprite.py's outline pass draws a
dark border. Colour comes per material: a seeded hue for liquids, gems, shield faces and
emblems, greys and golds for metal, browns for wood and cork, a lighter left-top shine.
A rarity roll (common .. legendary) scales saturation and adds a socket gem on swords
and shields; a short name comes from the hue word and the shape.

Commands:
  gen     one icon (--kind potion|sword|shield|gem, --png out.png --scale 8, --json)
  sheet   a contact sheet of N icons, seeds <seed>-1..N (--kind mix cycles the kinds)
  range   stats over many seeds (check failures, distinct shapes, rarity counts)
Every icon is checked: silhouette mirror-symmetric, one 4-connected piece, closed
outline, fill inside the kind's band, and the kind's required parts present.
"""
import argparse, colorsys, json, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pcg import Rng  # noqa: E402
from sprite import render_png, _outline, _largest_body  # noqa: E402

VERSION = "0.1.0"
N = 16          # inner canvas, a 1-cell frame is added round it
HALF = N // 2
KINDS = ["gem", "potion", "shield", "sword"]
FILL_BAND = {"potion": (0.18, 0.60), "sword": (0.12, 0.40), "shield": (0.35, 0.80), "gem": (0.25, 0.75)}
REQUIRED = {"potion": {"cork", "glass", "liquid"}, "sword": {"blade", "guard", "grip", "pommel"},
            "shield": {"rim", "face"}, "gem": {"table", "crown", "pavilion"}}
RARITY = [("common", 50), ("uncommon", 28), ("rare", 14), ("epic", 6), ("legendary", 2)]
HUE_WORDS = [(0.03, "Crimson"), (0.09, "Amber"), (0.15, "Golden"), (0.25, "Verdant"), (0.42, "Emerald"),
             (0.52, "Teal"), (0.62, "Azure"), (0.72, "Sapphire"), (0.82, "Violet"), (0.93, "Rose"), (1.01, "Crimson")]
EMPTY_C, OUTLINE_C = 0, 2  # sprite.py codes


def _blank():
    return [[None] * HALF for _ in range(N)]


def _put(half, y, hw, mat, inner=None):
    """Fill row y of the half from the axis out to half width hw (cells HALF-hw .. HALF-1)."""
    if 0 <= y < N:
        for x in range(max(0, HALF - hw), HALF):
            half[y][x] = mat if inner is None or x < HALF - inner else inner


def _potion(rng, half):
    shape = rng.pick(["round", "flask", "square", "vial"])
    nw = 1 if shape == "vial" else rng.range(1, 2)
    cork_h = rng.range(1, 2)
    neck_h = rng.range(1, 3)
    y = 1 if cork_h == 2 else 2
    for _ in range(cork_h):
        _put(half, y, nw, "cork")
        y += 1
    _put(half, y, nw + 1, "glass")  # lip
    y += 1
    for _ in range(neck_h):
        _put(half, y, nw, "glass")
        y += 1
    top, bot = y, 14
    hgt = bot - top + 1
    maxw = 3 if shape == "vial" else rng.range(5, 7)
    widths = []
    for i in range(hgt):
        t = (i + 0.5) / hgt
        if shape == "round":
            w = int(round(maxw * math.sqrt(max(0.0, 1 - (2 * t - 1) ** 2)) + 0.3))
        elif shape == "flask":
            w = int(round(nw + (maxw - nw) * min(1.0, t * 1.25)))
        elif shape == "square":
            w = maxw - (1 if i in (0, hgt - 1) else 0)
        else:
            w = maxw - (1 if i == hgt - 1 else 0)
        widths.append(max(nw, min(HALF - 1, w)))
    level = top + int(round(hgt * (1 - (0.35 + 0.55 * rng.unit()))))
    for i, w in enumerate(widths):
        yy = top + i
        _put(half, yy, w, "liquid" if yy >= level else "glass")
    # a shine column hugging the left glass wall, upper body (colour only, shape stays mirrored)
    sy = top + max(1, hgt // 4)
    sx = HALF - widths[sy - top] + 1
    if sx < HALF:
        half[sy][sx] = "shine"
    return {"shape": shape, "fill_level": round(1 - (level - top) / float(hgt), 2)}


def _sword(rng, half, rare):
    blade_w = rng.range(1, 2)
    tip = rng.pick(["point", "point", "round", "broad"])
    guard_y = rng.range(9, 11)
    blade_top = rng.range(0, 2)
    for y in range(blade_top, guard_y):
        k = y - blade_top
        if tip == "point" and k < blade_w:
            w = k + 1
        elif tip == "round" and k == 0:
            w = max(1, blade_w - 1)
        else:
            w = blade_w
        _put(half, y, w, "edge", inner=1 if w > 1 else None)
        if w > 1:
            half[y][HALF - 1] = "blade"
        else:
            half[y][HALF - 1] = "blade"
    if tip == "broad":
        _put(half, blade_top, blade_w + 1, "edge")
    gw = rng.range(3, 6)
    curl = rng.chance(1, 2)
    _put(half, guard_y, gw, "guard")
    if curl:
        half[guard_y - 1][HALF - gw] = "guard"
    grip_end = min(13, guard_y + rng.range(2, 3))
    for y in range(guard_y + 1, grip_end + 1):
        _put(half, y, 1, "grip")
    pw = rng.range(1, 2)
    for y in range(grip_end + 1, min(N, grip_end + 1 + pw)):
        _put(half, y, pw, "pommel")
    if rare:
        half[guard_y][HALF - 1] = "socket"
    return {"blade": tip, "blade_len": guard_y - blade_top, "guard": gw * 2, "curl": curl}


def _shield(rng, half, rare):
    shape = rng.pick(["heater", "round", "kite", "tower"])
    big = rng.range(5, 7)
    for y in range(N - 1):
        t = y / float(N - 2)
        if shape == "heater":
            w = big if t < 0.5 else int(round(big * math.sqrt(max(0.0, 1 - ((t - 0.5) / 0.5) ** 2))))
        elif shape == "round":
            w = int(round(big * math.sqrt(max(0.0, 1 - (2 * t - 1) ** 2)) + 0.4))
        elif shape == "kite":
            w = int(round(big * (t / 0.3))) if t < 0.3 else int(round(big * (1 - (t - 0.3) / 0.75)))
        else:
            w = big - 1 if 0 < y < N - 2 else big - 2
        w = max(1, min(HALF - 1, w))
        _put(half, y, w, "face")
    emblem = rng.pick(["boss", "pale", "fess", "chevron", "cross", "plain"])
    cy = (6 if shape in ("heater", "kite") else 7) + rng.range(-1, 1)
    rad = rng.range(1, 2)
    for y in range(N):
        for x in range(HALF):
            if half[y][x] != "face":
                continue
            dx = HALF - 1 - x  # 0 on the axis
            hit = ((emblem == "boss" and dx * dx + (y - cy) ** 2 <= rad * rad + 1) or (emblem == "pale" and dx < rad)
                   or (emblem == "fess" and abs(y - cy) < rad) or (emblem == "chevron" and 0 <= (y - 4) - dx <= 2)
                   or (emblem == "cross" and (dx == 0 or y == cy)))
            if hit:
                half[y][x] = "emblem"
    if rare:
        half[cy][HALF - 1] = "socket"
    _rim(half)
    return {"shape": shape, "emblem": emblem}


def _rim(half):
    """Body cells next to empty (or the canvas edge) become rim; the axis side mirrors so it is inside."""
    full = [r + r[::-1] for r in half]
    for y in range(N):
        for x in range(HALF):
            if half[y][x] is None:
                continue
            for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if not (0 <= ny < N and 0 <= nx < N) or full[ny][nx] is None:
                    half[y][x] = "rim"
                    break


def _gem(rng, half):
    cut = rng.pick(["brilliant", "oval", "emerald", "pear", "trillion"])
    big = rng.range(5, 7)  # half width
    tfrac = 0.35 + 0.3 * rng.unit()
    mfrac = 0.3 + 0.15 * rng.unit()
    for y in range(N - 1):
        t = (y + 0.5) / (N - 1)
        if cut == "brilliant":
            w = big - max(0, abs(2 * t - 1) * big - 2.5)
        elif cut == "oval":
            w = (big - 1) * math.sqrt(max(0.0, 1 - (2 * t - 1) ** 2)) + 0.5
        elif cut == "emerald":
            w = (big - 1) - max(0, abs(2 * t - 1) * 7 - 5) if 1 <= y <= N - 3 else 0
        elif cut == "pear":
            w = big * t * 1.6 if t < 0.55 else big * math.sqrt(max(0.0, 1 - ((t - 0.55) / 0.45) ** 2))
        else:
            w = big * (1 - t) + 0.5
        w = int(round(w))
        if w >= 1:
            _put(half, y, min(HALF - 1, w), "pavilion")
    rows = [y for y in range(N) if any(half[y])]
    top, bot = rows[0], rows[-1]
    mid = top + (bot - top) * mfrac
    for y in rows:
        w = sum(c is not None for c in half[y])
        tw = max(1, int(round(w * tfrac)))
        for x in range(HALF - w, HALF):
            dx = HALF - 1 - x
            if dx < tw and abs(y - mid) < (bot - top) * 0.22:
                half[y][x] = "table"
            elif y <= mid:
                half[y][x] = "crown"
    sy = rows[1] + 1 if len(rows) > 2 else rows[0]
    sx = HALF - sum(c is not None for c in half[sy]) + 1
    if sx < HALF and half[sy][sx] is not None:
        half[sy][sx] = "shine"
    return {"cut": cut}


def _hue_word(h):
    for lim, word in HUE_WORDS:
        if h < lim:
            return word
    return "Crimson"


def _palette(rng, rarity_i):
    hue = rng.unit()
    sat = 0.35 + 0.12 * rarity_i + 0.15 * rng.unit()
    metal_gold = rng.chance(1, 4) or rarity_i >= 3
    accent = (hue + 0.4 + 0.2 * rng.unit()) % 1.0

    def hls(h, l, s):
        return tuple(int(round(255 * v)) for v in colorsys.hls_to_rgb(h, l, min(1.0, s)))
    metal_h = 0.12 if metal_gold else 0.6
    metal_s = 0.65 if metal_gold else 0.08
    return {
        "liquid": hls(hue, 0.45, sat + 0.2), "glass": hls(0.55, 0.82, 0.25), "cork": hls(0.08, 0.38, 0.45),
        "shine": (250, 252, 255), "blade": hls(0.6, 0.62, 0.1), "edge": hls(0.6, 0.84, 0.08),
        "guard": hls(metal_h, 0.5, metal_s), "grip": hls(0.07, 0.3, 0.5), "pommel": hls(metal_h, 0.45, metal_s),
        "socket": hls(accent, 0.55, 0.9), "face": hls(hue, 0.42, sat), "emblem": hls(accent, 0.6, sat + 0.2),
        "rim": hls(metal_h, 0.55, metal_s), "table": hls(hue, 0.7, sat + 0.3), "crown": hls(hue, 0.52, sat + 0.3),
        "pavilion": hls(hue, 0.32, sat + 0.3), "outline": hls(hue, 0.08, 0.3),
    }, round(hue, 3), metal_gold


def generate(seed, kind="potion", tries=20):
    """One icon: material grid, sprite-style cell grid and colours, stats. Rerolls until it passes check."""
    if kind not in KINDS:
        raise ValueError("kind must be one of " + ", ".join(KINDS))
    rr = Rng(seed, "icon-rarity", kind)
    roll, acc, rarity_i = rr.range(1, 100), 0, 0
    for i, (_, wgt) in enumerate(RARITY):
        acc += wgt
        if roll <= acc:
            rarity_i = i
            break
    rare = rarity_i >= 2
    pal, hue, gold = _palette(Rng(seed, "icon-col", kind), rarity_i)
    for attempt in range(tries):
        rng = Rng(seed, "icon", kind, attempt)
        half = _blank()
        if kind == "potion":
            info = _potion(rng, half)
        elif kind == "sword":
            info = _sword(rng, half, rare)
        elif kind == "shield":
            info = _shield(rng, half, rare)
        else:
            info = _gem(rng, half)
        mats = [r + [("glass" if c == "shine" and kind == "potion" else
                      "crown" if c == "shine" else c) for c in r[::-1]] for r in half]
        mats = [[None] * (N + 2)] + [[None] + r + [None] for r in mats] + [[None] * (N + 2)]
        grid = [[1 if c is not None else EMPTY_C for c in r] for r in mats]
        grid = _outline(_largest_body(grid))
        h, w = len(grid), len(grid[0])
        pix = [[pal["outline"] if grid[y][x] == OUTLINE_C else (pal[mats[y][x]] if grid[y][x] == 1 else None)
                for x in range(w)] for y in range(h)]
        noun = {"potion": "Potion", "sword": "Sword", "shield": "Shield", "gem": "Gem"}[kind]
        word = _hue_word(hue) if kind != "sword" else ("Gilded" if gold else "Steel")
        ic = {"seed": str(seed), "kind": kind, "w": w, "h": h, "attempt": attempt, "hue": hue,
              "rarity": RARITY[rarity_i][0], "name": "%s %s" % (word, noun), "info": info,
              "mats": mats, "grid": grid, "pix": pix, "version": VERSION}
        ic["fill"] = round(sum(c == 1 for r in grid for c in r) / float(w * h), 3)
        ic["check"] = check(ic)
        if not ic["check"]:
            return ic
    return ic


def check(ic):
    """Problems as strings; [] when the silhouette is mirrored, one piece, outlined, in band, with its parts."""
    g, h, w = ic["grid"], ic["h"], ic["w"]
    bad = []
    if any(r != r[::-1] for r in g):
        bad.append("silhouette not mirror-symmetric")
    body = [(y, x) for y in range(h) for x in range(w) if g[y][x] == 1]
    if not body:
        return ["empty icon"]
    if sum(c == 1 for r in _largest_body(g) for c in r) != len(body):
        bad.append("body is not one 4-connected piece")
    for y, x in body:
        if any(not (0 <= ny < h and 0 <= nx < w) or g[ny][nx] == EMPTY_C
               for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1))):
            bad.append("outline open at %d,%d" % (x, y))
            break
    lo, hi = FILL_BAND[ic["kind"]]
    if not lo <= ic["fill"] <= hi:
        bad.append("fill %.2f outside %.2f-%.2f" % (ic["fill"], lo, hi))
    have = {ic["mats"][y][x] for y, x in body}
    missing = REQUIRED[ic["kind"]] - have
    if missing:
        bad.append("missing parts: " + ", ".join(sorted(missing)))
    return bad


def text(ic):
    ch = {"cork": "c", "glass": "g", "liquid": "~", "shine": "'", "blade": "|", "edge": "!", "guard": "=",
          "grip": "h", "pommel": "o", "socket": "*", "face": "#", "emblem": "+", "rim": "r", "table": "T",
          "crown": "^", "pavilion": "v"}
    return "\n".join("".join("O" if g == OUTLINE_C else ch.get(m, ".") if g == 1 else "."
                             for g, m in zip(gr, mr)) for gr, mr in zip(ic["grid"], ic["mats"]))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("gen", "sheet", "range"):
        s = sub.add_parser(name)
        s.add_argument("--seed", default="1")
        s.add_argument("--kind", default="potion", choices=KINDS + ["mix"])
        if name == "gen":
            s.add_argument("--json", action="store_true")
        if name != "range":
            s.add_argument("--png")
            s.add_argument("--scale", type=int, default=8)
        if name == "sheet":
            s.add_argument("--count", type=int, default=8)
        if name == "range":
            s.add_argument("--seeds", type=int, default=50)
    a = ap.parse_args(argv)

    def kind_for(i):
        return KINDS[i % len(KINDS)] if a.kind == "mix" else a.kind

    if a.cmd == "gen":
        ic = generate(a.seed, kind_for(0))
        if a.png:
            render_png([ic], a.png, cols=1, scale=a.scale)
        if a.json:
            print(json.dumps({k: v for k, v in ic.items() if k != "pix"}))
        else:
            print(text(ic))
            print("%s: %s (%s) %s fill %.2f attempt %d check: %s" % (
                ic["kind"], ic["name"], ic["rarity"], json.dumps(ic["info"]), ic["fill"], ic["attempt"],
                "ok" if not ic["check"] else "; ".join(ic["check"])))
        return 0 if not ic["check"] else 1
    if a.cmd == "sheet":
        ics = [generate("%s-%d" % (a.seed, i + 1), kind_for(i)) for i in range(a.count)]
        if a.png:
            render_png(ics, a.png, scale=a.scale)
        for ic in ics:
            print("%s %s: %s (%s)" % (ic["seed"], ic["kind"], ic["name"], ic["rarity"]))
        fails = sum(bool(i["check"]) for i in ics)
        print("%d icons, %d check failures%s" % (len(ics), fails, (", png " + a.png) if a.png else ""))
        return 0 if not fails else 1
    ics = [generate("%s-%d" % (a.seed, i + 1), kind_for(i)) for i in range(a.seeds)]
    fills = sorted(i["fill"] for i in ics)
    rar = {r: 0 for r, _ in RARITY}
    for i in ics:
        rar[i["rarity"]] += 1
    print(json.dumps({"seeds": a.seeds, "kind": a.kind, "check_failures": sum(bool(i["check"]) for i in ics),
                      "distinct": len({text(i) for i in ics}), "fill_p10": fills[len(fills) // 10],
                      "fill_p50": fills[len(fills) // 2], "fill_p90": fills[9 * len(fills) // 10],
                      "rerolls": sum(i["attempt"] for i in ics), "rarity": rar}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
