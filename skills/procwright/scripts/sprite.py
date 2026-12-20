#!/usr/bin/env python3
"""sprite.py: seeded pixel-art characters, monsters and ships for procwright (standard library only).

Provenance: written clean-room for procwright (2026-12-20) after Dave Bollinger's
"pixel spaceships" mask technique (2006, described in prose on his site) and its many
re-tellings. A half-width template marks every cell as always empty, always body,
maybe body, or maybe body-else-outline; a seeded roll settles the maybes, the half is
mirrored, stray islands are dropped (only the largest 4-connected body stays), and
every empty cell touching the body becomes the dark outline. Colours: one hue per
sprite, body shade from a vertical light ramp plus per-cell jitter, an optional accent
hue on the template's accent cells (eyes, cockpit, belt). No code taken.

Commands:
  gen     one sprite (--kind humanoid|monster|ship, --png out.png --scale 8, --json)
  sheet   a contact sheet of N sprites, seeds <seed>-1..N (--png)
  range   stats over many seeds (fill, distinct shapes, check failures)
Every sprite is checked: mirror-symmetric, one 4-connected body, closed outline (no
body cell touches empty space or the frame edge), fill inside the kind's band.
"""
import argparse, colorsys, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pcg import Rng, write_png  # noqa: E402

VERSION = "0.1.0"
EMPTY, BODY, OUTLINE, ACCENT = 0, 1, 2, 3

# Half templates, left half, the last column is the mirror axis side.
# '.' always empty, '#' always body, '?' body or empty, '+' body or outline (never a hole),
# '*' accent (eyes, cockpit) always body in the accent colour.
TEMPLATES = {
    "humanoid": [
        "......",
        "....??",
        "...+##",
        "...+*#",
        "...+##",
        "....?#",
        "..??##",
        ".?+###",
        ".?+###",
        ".?.+##",
        "...+##",
        "...?#.",
        "...?#.",
        "...+#.",
        "..??#.",
        "......",
    ],
    "monster": [
        "........",
        "...?..??",
        "..?+?+##",
        "..?+##*#",
        ".??+####",
        ".?++####",
        "??++####",
        ".?++####",
        "..?+####",
        "..??+?##",
        "..?+?.?#",
        "..??...?",
        "........",
    ],
    "ship": [
        "......",
        ".....?",
        "....+#",
        "....+#",
        "...?+#",
        "...+*#",
        "..?+##",
        ".??+##",
        ".?++##",
        "??+###",
        "?+?+##",
        "?.?+?#",
        "...?.#",
        "......",
    ],
}
FILL_BAND = {"humanoid": (0.18, 0.55), "monster": (0.25, 0.70), "ship": (0.18, 0.60)}


def _roll_half(tpl, rng):
    half = []
    for row in tpl:
        out = []
        for ch in row:
            if ch == "#":
                out.append(BODY)
            elif ch == "*":
                out.append(ACCENT)
            elif ch == "?":
                out.append(BODY if rng.chance(1, 2) else EMPTY)
            elif ch == "+":
                out.append(BODY if rng.chance(1, 2) else OUTLINE)
            else:
                out.append(EMPTY)
        half.append(out)
    return half


def _mirror(half):
    return [r + r[::-1] for r in half]


def _largest_body(grid):
    h, w = len(grid), len(grid[0])
    seen, best = set(), []
    for y in range(h):
        for x in range(w):
            if grid[y][x] in (BODY, ACCENT) and (y, x) not in seen:
                comp, stack = [], [(y, x)]
                seen.add((y, x))
                while stack:
                    cy, cx = stack.pop()
                    comp.append((cy, cx))
                    for ny, nx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)):
                        if 0 <= ny < h and 0 <= nx < w and (ny, nx) not in seen and grid[ny][nx] in (BODY, ACCENT):
                            seen.add((ny, nx))
                            stack.append((ny, nx))
                if len(comp) > len(best) or (len(comp) == len(best) and min(comp) < min(best)):
                    best = comp
    keep = set(best)
    return [[grid[y][x] if (y, x) in keep else EMPTY for x in range(w)] for y in range(h)]


def _outline(grid):
    h, w = len(grid), len(grid[0])
    out = [row[:] for row in grid]
    for y in range(h):
        for x in range(w):
            if grid[y][x] in (BODY, ACCENT):
                continue
            near = any(0 <= ny < h and 0 <= nx < w and grid[ny][nx] in (BODY, ACCENT)
                       for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)))
            out[y][x] = OUTLINE if near else EMPTY
    return out


def _colours(rng, h, w, grid):
    hue = rng.unit()
    acc = (hue + 0.33 + 0.34 * rng.unit()) % 1.0
    sat = 0.45 + 0.4 * rng.unit()
    pix = [[None] * w for _ in range(h)]
    for y in range(h):
        light = 0.72 - 0.35 * y / max(1, h - 1)
        for x in range(w // 2):
            c = grid[y][x]
            if c == BODY:
                v = min(0.95, max(0.2, light + 0.12 * (rng.unit() - 0.5)))
                rgb = colorsys.hls_to_rgb(hue, v, sat)
            elif c == ACCENT:
                rgb = colorsys.hls_to_rgb(acc, 0.6, 0.9)
            elif c == OUTLINE:
                rgb = colorsys.hls_to_rgb(hue, 0.1, 0.4)
            else:
                rgb = None
            if rgb is not None:
                rgb = tuple(int(round(255 * v)) for v in rgb)
            pix[y][x] = pix[y][w - 1 - x] = rgb
    return pix, round(hue, 3)


def generate(seed, kind="humanoid", tries=20):
    """One sprite: grid of cell codes, colours, stats. Rerolls (up to tries) until it passes check."""
    if kind not in TEMPLATES:
        raise ValueError("kind must be one of " + ", ".join(sorted(TEMPLATES)))
    tpl = TEMPLATES[kind]
    for attempt in range(tries):
        rng = Rng(seed, "sprite", kind, attempt)
        grid = _largest_body(_mirror(_roll_half(tpl, rng)))
        grid = [[EMPTY] * (len(grid[0]) + 2)] + [[EMPTY] + r + [EMPTY] for r in grid] + [[EMPTY] * (len(grid[0]) + 2)]
        grid = _outline(grid)
        h, w = len(grid), len(grid[0])
        pix, hue = _colours(Rng(seed, "sprite-col", kind), h, w, grid)
        sp = {"seed": str(seed), "kind": kind, "w": w, "h": h, "attempt": attempt, "hue": hue,
              "grid": grid, "pix": pix, "version": VERSION}
        sp["fill"] = round(sum(c in (BODY, ACCENT) for r in grid for c in r) / float(w * h), 3)
        sp["check"] = check(sp)
        if not sp["check"]:
            return sp
    return sp


def check(sp):
    """Problems as strings; [] when the sprite is mirrored, one piece, outlined and in its fill band."""
    g, h, w = sp["grid"], sp["h"], sp["w"]
    bad = []
    if any(r != r[::-1] for r in g):
        bad.append("not mirror-symmetric")
    body = [(y, x) for y in range(h) for x in range(w) if g[y][x] in (BODY, ACCENT)]
    if not body:
        return ["empty sprite"]
    if sum(c in (BODY, ACCENT) for r in _largest_body(g) for c in r) != len(body):
        bad.append("body is not one 4-connected piece")
    for y, x in body:
        for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
            if not (0 <= ny < h and 0 <= nx < w) or g[ny][nx] == EMPTY:
                bad.append("outline open at %d,%d" % (x, y))
                break
        else:
            continue
        break
    lo, hi = FILL_BAND[sp["kind"]]
    if not lo <= sp["fill"] <= hi:
        bad.append("fill %.2f outside %.2f-%.2f" % (sp["fill"], lo, hi))
    return bad


def text(sp):
    ch = {EMPTY: ".", BODY: "#", OUTLINE: "o", ACCENT: "*"}
    return "\n".join("".join(ch[c] for c in r) for r in sp["grid"])


def render_png(sprites, path, cols=8, scale=8, bg=(34, 36, 46), pad=1):
    cw = max(s["w"] for s in sprites) + 2 * pad
    chh = max(s["h"] for s in sprites) + 2 * pad
    cols = min(cols, len(sprites))
    rows_n = (len(sprites) + cols - 1) // cols
    W, H = cols * cw * scale, rows_n * chh * scale
    img = [bytearray(bytes(bg) * W) for _ in range(H)]
    for i, s in enumerate(sprites):
        ox = (i % cols) * cw + pad + (cw - 2 * pad - s["w"]) // 2
        oy = (i // cols) * chh + pad + (chh - 2 * pad - s["h"]) // 2
        for y in range(s["h"]):
            for x in range(s["w"]):
                c = s["pix"][y][x]
                if c is None:
                    continue
                for yy in range((oy + y) * scale, (oy + y + 1) * scale):
                    row = img[yy]
                    for xx in range((ox + x) * scale, (ox + x + 1) * scale):
                        row[3 * xx:3 * xx + 3] = bytes(c)
    write_png(path, W, H, img, rgb=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("gen", "sheet", "range"):
        s = sub.add_parser(name)
        s.add_argument("--seed", default="1")
        s.add_argument("--kind", default="humanoid", choices=sorted(TEMPLATES) + ["mix"])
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
    kinds = sorted(TEMPLATES)

    def kind_for(i):
        return kinds[i % len(kinds)] if a.kind == "mix" else a.kind

    if a.cmd == "gen":
        sp = generate(a.seed, kind_for(0))
        if a.png:
            render_png([sp], a.png, cols=1, scale=a.scale)
        if a.json:
            print(json.dumps(sp))
        else:
            print(text(sp))
            print("%s %dx%d fill %.2f hue %.3f attempt %d check: %s" % (
                sp["kind"], sp["w"], sp["h"], sp["fill"], sp["hue"], sp["attempt"],
                "ok" if not sp["check"] else "; ".join(sp["check"])))
        return 0 if not sp["check"] else 1
    if a.cmd == "sheet":
        sps = [generate("%s-%d" % (a.seed, i + 1), kind_for(i)) for i in range(a.count)]
        if a.png:
            render_png(sps, a.png, scale=a.scale)
        fails = sum(bool(s["check"]) for s in sps)
        print("%d sprites, %d check failures%s" % (len(sps), fails, (", png " + a.png) if a.png else ""))
        return 0 if not fails else 1
    sps = [generate("%s-%d" % (a.seed, i + 1), kind_for(i)) for i in range(a.seeds)]
    fills = sorted(s["fill"] for s in sps)
    print(json.dumps({"seeds": a.seeds, "kind": a.kind, "check_failures": sum(bool(s["check"]) for s in sps),
                      "distinct": len({text(s) for s in sps}), "fill_p10": fills[len(fills) // 10],
                      "fill_p50": fills[len(fills) // 2], "fill_p90": fills[9 * len(fills) // 10],
                      "rerolls": sum(s["attempt"] for s in sps)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
