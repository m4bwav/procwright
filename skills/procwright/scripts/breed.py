#!/usr/bin/env python3
# harvestwright: bsky-sprite-breed https://bsky.app/profile/badpantssituation.bsky.social/post/3mc3aczallc2p tier - 2026-12-31
"""breed.py: cross two finished sprites into seeded offspring for procwright (standard library only).

Provenance: written fresh for procwright (2026-12-31) from a three-sentence description by
@badpantssituation (Hematic): find both outlines and pair points on them, morph and mix the
pixel colours by closeness to the outline, then run a few steps of a cellular automaton for
organic distortion. No code was published; the pairing, the rules and the checks are our own.

  1. Pair points of the two outlines that are near and face much the same way. Both sprites are
     warped along the pairs to a shared shape. A part with no partner (a bow, a spike) stays put.
  2. Where both have a pixel, the one lying deeper inside its own sprite weighs more, and the
     mix is snapped to a colour one of the parents owns. A part only one has is kept or dropped whole.
  3. The automaton grows and eats the edge where a smooth noise says so. A pixel is only eaten
     when nothing falls apart by it.
Outlined parents are bred without their outline and the child gets a new one; two mirrored parents
have a mirrored child (unless --hold names one side).

A parent is a PNG with transparency (at most 128 a side), or a generated one: sprite:KIND:SEED,
icon:KIND:SEED (sprite:monster:3, icon:sword:7).

Commands:
  gen    A B   one offspring (--out child.png at 1x, --png view.png with both parents, --json)
  sheet  A B   both parents, then N offspring, seeds <seed>-1..N (--png)
  range  A B   stats over many seeds (check failures, distinct, share of each parent)
Every offspring is checked: no more pieces than the parents had, colours only from the parents,
both parents present, a copy of neither, the --hold part as the morph left it (a new outline excepted).
"""
import argparse, json, os, struct, sys, zlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pcg import Rng, seed_int  # noqa: E402

VERSION = "0.1.0"
MAX_SIDE = 128
N4 = ((0, -1), (-1, 0), (1, 0), (0, 1))
N8 = ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1))  # a ring, in order
ANCHORS = ("auto", "c", "t", "b", "l", "r", "tl", "tr", "bl", "br")


# ---------------------------------------------------------------- PNG in and out
def _scanlines(raw, pos, w, h, chans, depth):
    """Undo the PNG row filters: (h rows of w pixels as channel tuples, position after them)."""
    stride, bpp = (w * chans * depth + 7) // 8, max(1, chans * depth // 8)
    prev, rows = bytearray(stride), []
    for _ in range(h):
        kind, line = raw[pos], bytearray(raw[pos + 1:pos + 1 + stride])
        pos += 1 + stride
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b, c = prev[i], prev[i - bpp] if i >= bpp else 0
            if kind == 1:
                add = a
            elif kind == 2:
                add = b
            elif kind == 3:
                add = (a + b) // 2
            elif kind == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                add = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
            else:
                add = 0
            line[i] = (line[i] + add) & 255
        prev = line
        if depth == 16:
            line = [line[i] << 8 | line[i + 1] for i in range(0, stride, 2)]
        elif depth < 8:
            line = [(line[x * depth // 8] >> (8 - depth - (x * depth) % 8)) & ((1 << depth) - 1) for x in range(w)]
        rows.append([tuple(line[x * chans:(x + 1) * chans]) for x in range(w)])
    return rows, pos


def read_png(path):
    """Rows of (r, g, b) or None (alpha under half). Takes every PNG kind, up to MAX_SIDE a side."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("%s is not a PNG" % path)
    pos, idat, plte, trns, head = 8, b"", None, None, None
    while pos + 8 <= len(data):
        n, tag = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        if data[pos + 8 + n:pos + 12 + n] != struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF):
            raise ValueError("%s is damaged" % path)
        pos += 12 + n
        if tag == b"IHDR" and len(body) == 13:
            head = struct.unpack(">IIBBBBB", body)
        elif tag == b"PLTE":
            plte = [tuple(body[i:i + 3]) for i in range(0, len(body) - 2, 3)]
        elif tag == b"tRNS":
            trns = body
        elif tag == b"IDAT":
            idat += body
        elif tag == b"IEND":
            break
    if head is None:
        raise ValueError("%s has no header" % path)
    w, h, depth, ctype, _, _, inter = head
    if not (0 < w <= MAX_SIDE and 0 < h <= MAX_SIDE):
        raise ValueError("%s is %dx%d; breed takes sprites up to %dx%d" % (path, w, h, MAX_SIDE, MAX_SIDE))
    if ctype not in (0, 2, 3, 4, 6) or depth not in (1, 2, 4, 8, 16) or inter > 1 or (ctype == 3 and not plte):
        raise ValueError("%s is not a valid PNG" % path)
    chans, top = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ctype], (1 << depth) - 1
    clear = None  # the one colour a PNG without alpha may name as transparent
    if trns and ctype in (0, 2) and len(trns) >= 2 * chans:
        clear = struct.unpack(">%dH" % chans, trns[:2 * chans])

    def colour(px):
        if ctype == 3:
            rgb, al = plte[px[0]], trns[px[0]] if trns and px[0] < len(trns) else 255
        else:
            v = [c * 255 // top for c in px]
            rgb = tuple(v[:3]) if chans >= 3 else (v[0],) * 3
            al = v[-1] if chans in (2, 4) else 0 if px == clear else 255
        return rgb if al >= 128 else None

    # interlaced (Adam7) files hold seven small pictures: start x, start y, step x, step y
    passes = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))
    out, pos = [[None] * w for _ in range(h)], 0
    try:
        raw = zlib.decompress(idat)
        for x0, y0, sx, sy in passes if inter else ((0, 0, 1, 1),):
            pw, ph = (w - x0 + sx - 1) // sx, (h - y0 + sy - 1) // sy
            if pw < 1 or ph < 1:
                continue
            rows, pos = _scanlines(raw, pos, pw, ph, chans, depth)
            for j, row in enumerate(rows):
                for i, px in enumerate(row):
                    out[y0 + j * sy][x0 + i * sx] = colour(px)
    except (zlib.error, IndexError):
        raise ValueError("%s is damaged" % path)
    return out


def write_rgba(path, pix):
    h, w = len(pix), len(pix[0])
    raw = b"".join(b"\x00" + b"".join(bytes(c) + b"\xff" if c else b"\x00\x00\x00\x00" for c in r) for r in pix)

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def load_parent(spec):
    """A PNG path, sprite:KIND:SEED or icon:KIND:SEED -> rows of rgb or None."""
    part = spec.split(":", 2)
    if len(part) == 3 and part[0] in ("sprite", "icon"):
        mod = __import__(part[0])
        return [list(r) for r in mod.generate(part[2], part[1])["pix"]]
    if not os.path.isfile(spec):
        raise ValueError("no such file: %s (a PNG, sprite:KIND:SEED or icon:KIND:SEED)" % spec)
    return read_png(spec)


# ---------------------------------------------------------------- shapes
def _cells(pix):
    return {(x, y) for y, r in enumerate(pix) for x, c in enumerate(r) if c is not None}


def _pieces(cells):
    """8-connected pieces, largest first (ties by position)."""
    left, out = set(cells), []
    for s in sorted(cells):
        if s not in left:
            continue
        left.discard(s)
        comp, stack = [s], [s]
        while stack:
            x, y = stack.pop()
            for dx, dy in N8:
                q = (x + dx, y + dy)
                if q in left:
                    left.discard(q)
                    comp.append(q)
                    stack.append(q)
        out.append(comp)
    return sorted(out, key=lambda c: (-len(c), min(c)))


def _depth(cells):
    """Steps to the outside for each cell: 1 on the edge, 2 next to it, and so on."""
    out, layer, d = {}, [p for p in cells if any((p[0] + i, p[1] + j) not in cells for i, j in N4)], 1
    while layer:
        for p in layer:
            out[p] = d
        d += 1
        layer = sorted({(x + i, y + j) for x, y in layer for i, j in N4 if (x + i, y + j) in cells} - set(out))
    return out


def _edge(cells):
    """Edge cells with the direction that points outward (a unit vector, or 0,0 on a thin line)."""
    out = {}
    for x, y in cells:
        if all((x + i, y + j) in cells for i, j in N4):
            continue
        nx = ny = 0
        for i, j in N8:
            if (x + i, y + j) not in cells:
                nx, ny = nx + i, ny + j
        ln = (nx * nx + ny * ny) ** 0.5
        out[(x, y)] = (nx / ln, ny / ln) if ln else (0.0, 0.0)
    return out


def _sample(points, n):
    """Up to n points spread evenly: always the one farthest from those already taken."""
    pts = sorted(points)
    if len(pts) <= n:
        return pts
    got, best = [pts[0]], {p: (p[0] - pts[0][0]) ** 2 + (p[1] - pts[0][1]) ** 2 for p in pts}
    while len(got) < n:
        q = max(pts, key=lambda p: best[p])
        got.append(q)
        for p in pts:
            best[p] = min(best[p], (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2)
    return got


def pair_outlines(a, b, reach, n=48):
    """[(point on A, step to its partner on B)]; the step is 0,0 for a point with no partner in reach."""
    ea, eb = _edge(a), _edge(b)
    pairs = []
    for src, dst, sign in ((ea, eb, 1), (eb, ea, -1)):
        cand = sorted(dst.items())
        for p in _sample(src, n):
            nx, ny = src[p]
            best = None
            for q, (mx, my) in cand:
                d2 = (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2
                if d2 > reach * reach:
                    continue
                cost = d2 + reach * reach * 0.25 * (1.0 - nx * mx - ny * my)
                if best is None or cost < best[0]:
                    best = (cost, q)
            q = best[1] if best else p
            pairs.append((p, (q[0] - p[0], q[1] - p[1])) if sign > 0 else (q, (p[0] - q[0], p[1] - q[1])))
    return pairs


def _luma(c):
    return 299 * c[0] + 587 * c[1] + 114 * c[2]


def outline_colour(pix):
    """The colour a sprite is outlined in, or None: its edge is mostly one dark colour."""
    cells = _cells(pix)
    edge = _edge(cells)
    inner = [p for p in cells if p not in edge]
    if not edge or not inner:
        return None
    count = {}
    for x, y in edge:
        count[pix[y][x]] = count.get(pix[y][x], 0) + 1
    col = max(sorted(count), key=lambda c: count[c])
    mean = sum(_luma(pix[y][x]) for x, y in inner) // len(inner)
    return col if count[col] * 10 >= len(edge) * 7 and _luma(col) * 10 < mean * 7 else None


def _peel(pix, col):
    """The sprite without its outline: edge cells of that colour go."""
    edge = _edge(_cells(pix))
    return [[None if (x, y) in edge and c == col else c for x, c in enumerate(r)] for y, r in enumerate(pix)]


def _mirrored(pix):
    return all((r[i] is None) == (r[-1 - i] is None) for r in pix for i in range(len(r) // 2))


# ---------------------------------------------------------------- the two on one canvas
def align(a, b, anchor="auto"):
    """Both sprites on one canvas. auto: as drawn when the canvases match, else centre on centre."""
    for pix, name in ((a, "first"), (b, "second")):
        if not _cells(pix):
            raise ValueError("the %s parent is empty" % name)
    if anchor == "auto" and len(a) == len(b) and len(a[0]) == len(b[0]):
        return a, b
    boxes = []
    for pix in (a, b):
        xs, ys = zip(*_cells(pix))
        boxes.append((min(xs), min(ys), max(xs) + 1, max(ys) + 1))
    w = max(x1 - x0 for x0, _, x1, _ in boxes) + 2
    h = max(y1 - y0 for _, y0, _, y1 in boxes) + 2
    out = []
    for pix, (x0, y0, x1, y1) in zip((a, b), boxes):
        sx, sy = w - (x1 - x0), h - (y1 - y0)
        ox = 1 if "l" in anchor else sx - 1 if "r" in anchor else sx // 2
        oy = 1 if "t" in anchor else sy - 1 if "b" in anchor else sy // 2
        if anchor == "auto":
            ox, oy = sx // 2, sy // 2
        grid = [[None] * w for _ in range(h)]
        for y in range(y0, y1):
            for x in range(x0, x1):
                grid[oy + y - y0][ox + x - x0] = pix[y][x]
        out.append(grid)
    return out[0], out[1]


def _held(w, h, hold):
    """Cells of the part that must stay as the warp left it: a third of the width and height at that side."""
    if hold in (None, "none"):
        return set()
    x0, x1 = (0, w // 3) if "l" in hold else (w - w // 3, w) if "r" in hold else (0, w)
    y0, y1 = (0, h // 3) if "t" in hold else (h - h // 3, h) if "b" in hold else (0, h)
    if hold == "c":
        x0, x1, y0, y1 = w // 3, w - w // 3, h // 3, h - h // 3
    return {(x, y) for x in range(x0, x1) for y in range(y0, y1)}


# ---------------------------------------------------------------- morph
def _warp(pa, pb, t, reach):
    """{cell: (colour of A or None, depth in A, colour of B or None, depth in B)} at the shape t of the way to B."""
    h, w = len(pa), len(pa[0])
    ca, cb = _cells(pa), _cells(pb)
    da, db = _depth(ca), _depth(cb)
    at = [(p[0] + t * v[0], p[1] + t * v[1], v[0], v[1]) for p, v in pair_outlines(ca, cb, reach)]
    out = {}
    for y in range(h):
        for x in range(w):
            sw = sx = sy = 0.0
            for px, py, vx, vy in at:
                k = (x - px) * (x - px) + (y - py) * (y - py) + 0.5
                k = 1.0 / (k * k)
                sw, sx, sy = sw + k, sx + k * vx, sy + k * vy
            dx, dy = sx / sw, sy / sw
            a = (int(x - t * dx + 100.5) - 100, int(y - t * dy + 100.5) - 100)
            b = (int(x + (1 - t) * dx + 100.5) - 100, int(y + (1 - t) * dy + 100.5) - 100)
            ia, ib = a in ca, b in cb
            if ia or ib:
                out[(x, y)] = (pa[a[1]][a[0]] if ia else None, da.get(a, 0), pb[b[1]][b[0]] if ib else None, db.get(b, 0))
    return out


def _nearest(c, palette):
    return min(palette, key=lambda p: (3 * (p[0] - c[0]) ** 2 + 6 * (p[1] - c[1]) ** 2 + (p[2] - c[2]) ** 2, p))


def _mix(warp, t, rng, palette):
    """Colours, and how much of each pixel is A's (0 to 1). Parts only one parent has are kept or dropped whole."""
    pix, src, memo = {}, {}, {}
    for own, other, chance in ((0, 2, 2 * (1 - t)), (2, 0, 2 * t)):
        for part in _pieces({p for p, v in warp.items() if v[own] is not None and v[other] is None}):
            if rng.unit() < chance:
                for p in part:
                    pix[p], src[p] = warp[p][own], 1.0 - own / 2.0
    for p, (a, d1, b, d2) in sorted(warp.items()):
        if a is None or b is None:
            continue
        ka, kb = (1 - t) * d1 * d1, t * d2 * d2
        if ka + kb == 0:
            ka, kb = 1 - t, t
        key = tuple(int((ka * i + kb * j) / (ka + kb) + 0.5) for i, j in zip(a, b))
        if key not in memo:
            memo[key] = _nearest(key, palette)
        pix[p], src[p] = memo[key], ka / (ka + kb)
    return pix, src


# ---------------------------------------------------------------- automaton
def _field(rng, w, h, step):
    """Smooth noise in -1..1 on a lattice of the given spacing."""
    nx, ny = w // step + 2, h // step + 2
    lat = [[rng.unit() * 2 - 1 for _ in range(nx)] for _ in range(ny)]
    out = {}
    for y in range(h):
        for x in range(w):
            i, j, fx, fy = x // step, y // step, (x % step) / step, (y % step) / step
            top = lat[j][i] + (lat[j][i + 1] - lat[j][i]) * fx
            bot = lat[j + 1][i] + (lat[j + 1][i + 1] - lat[j + 1][i]) * fx
            out[(x, y)] = top + (bot - top) * fy
    return out


def _removable(p, cells):
    """True when the ring round p holds one run of cells: taking p away splits nothing and shortens no line."""
    ring = [(p[0] + i, p[1] + j) in cells for i, j in N8]
    if sum(ring) < 2:
        return False
    for k in (0, 2, 4, 6):  # an empty corner between two filled sides joins nothing diagonally
        if not ring[k] and ring[k - 1] and ring[(k + 1) % 8]:
            return False
    return sum(ring[k] and not ring[k - 1] for k in range(8)) == 1


def grow(pix, src, w, h, rng, steps, rough, keep):
    """The automaton: per step and cell, in a shuffled order, grow, eat or smear where the noise says so."""
    noise = _field(rng, w, h, max(2, min(w, h) // 8))
    frame = [(x, y) for y in range(1, h - 1) for x in range(1, w - 1) if (x, y) not in keep]
    for _ in range(steps):
        for p in rng.shuffle(frame):
            near = [q for q in ((p[0] + i, p[1] + j) for i, j in N8) if q in pix]
            roll, f = rng.unit(), noise[p]
            if p not in pix:
                if 2 <= len(near) <= 5 and f > 0 and roll < rough * f:
                    q = rng.pick(near)
                    pix[p], src[p] = pix[q], src[q]
            elif f < 0 and len(near) < 7 and roll < -rough * f and _removable(p, pix):
                del pix[p], src[p]
            elif near and roll < rough * 0.12:
                q = rng.pick(near)
                pix[p], src[p] = pix[q], src[q]
    return pix, src


def _fold(pix, src, w, h, side):
    """Mirror one half over the other: side 0 keeps the left, 1 the right, None does nothing."""
    for x, y in [(x, y) for y in range(h) for x in range(w // 2)] if side is not None else ():
        p, q = ((x, y), (w - 1 - x, y))[::1 - 2 * side]
        if p in pix:
            pix[q], src[q] = pix[p], src[p]
        else:
            pix.pop(q, None), src.pop(q, None)


def _drop(pix, src, most):
    """Keep the `most` largest pieces."""
    for comp in _pieces(pix)[most:]:
        for p in comp:
            del pix[p], src[p]


# ---------------------------------------------------------------- offspring
def breed(pa, pb, seed="1", mix=0.5, steps=5, rough=0.5, hold="none", anchor="auto", outline="auto",
          mirror="auto", tries=20):
    """One offspring of two sprites (rows of rgb or None). Rerolls (up to tries) until it passes check."""
    if not 0 <= mix <= 1:
        raise ValueError("--mix goes from 0 (all A) to 1 (all B)")
    if not 0 <= rough <= 1:
        raise ValueError("--rough goes from 0 to 1")
    if not 0 <= steps <= 50:
        raise ValueError("--steps goes from 0 to 50")
    pa, pb = align(pa, pb, anchor)
    h, w = len(pa), len(pa[0])
    palette = sorted({c for pix in (pa, pb) for r in pix for c in r if c is not None})
    lines = (outline_colour(pa), outline_colour(pb))
    redraw = outline == "on" or (outline == "auto" and None not in lines)
    if redraw:
        dark = min(palette, key=lambda c: (_luma(c), c))
        lines = tuple(c or dark for c in lines)
    hold = hold or "none"
    aside = "l" in hold or "r" in hold
    if mirror == "on" and aside:
        raise ValueError("--mirror on cannot keep a part held at one side; hold t, b or c")
    fold = mirror == "on" or (mirror == "auto" and not aside and _mirrored(pa) and _mirrored(pb))
    qa, qb = (_peel(pa, lines[0]), _peel(pb, lines[1])) if redraw else (pa, pb)
    if not _cells(qa) or not _cells(qb):
        qa, qb = pa, pb
    keep = _held(w, h, hold)
    most = max(len(_pieces(_cells(qa))), len(_pieces(_cells(qb))))
    for attempt in range(tries):
        rng = Rng(seed_int(seed, "breed", attempt))
        t = min(1.0, max(0.0, mix + (0.2 * rng.unit() - 0.1 if 0 < mix < 1 else 0)))
        pix, src = _mix(_warp(qa, qb, t, max(w, h) / 6.0), t, rng, palette)
        side = rng.below(2) if fold else None
        _fold(pix, src, w, h, side)
        _drop(pix, src, most)
        before = {p: pix.get(p) for p in keep}
        grow(pix, src, w, h, rng, steps, rough, keep)
        _fold(pix, src, w, h, side)
        _drop(pix, src, most)
        held_ok = all(pix.get(p) == c for p, c in before.items())
        if redraw:
            for p in sorted({(x + i, y + j) for x, y in pix for i, j in N4} - set(pix)):
                if 0 <= p[0] < w and 0 <= p[1] < h:
                    by = [src[q] for q in ((p[0] + i, p[1] + j) for i, j in N4) if q in src]
                    pix[p] = lines[0] if 2 * len([v for v in by if v >= 0.5]) >= len(by) else lines[1]
        kid = {"seed": str(seed), "w": w, "h": h, "attempt": attempt, "mix": round(t, 3), "version": VERSION,
               "outlined": redraw, "mirrored": fold, "pix": [[pix.get((x, y)) for x in range(w)] for y in range(h)]}
        kid.update(measure(kid["pix"], pa, pb))
        kid["share_a"] = round(sum(int(1000 * v + 0.5) for v in src.values()) / (1000.0 * max(1, len(src))), 3)
        kid["check"] = check(kid, pa, pb, mix) + ([] if held_ok else ["the held part changed"])
        if not kid["check"]:
            break
    return kid


def measure(pix, pa, pb):
    """How a sprite relates to two others on the same canvas: pieces, and pixels that differ from each."""
    c = _cells(pix)
    out = {"pixels": len(c), "pieces": len(_pieces(c))}
    for name, par in (("a", pa), ("b", pb)):
        both = c | _cells(par)
        out["differs_" + name] = round(sum(pix[y][x] != par[y][x] for x, y in both) / float(max(1, len(both))), 3)
    return out


def check(kid, pa, pb, mix=0.5):
    """Problems as strings; [] when the offspring is whole, coloured from its parents and a copy of neither."""
    ca, cb, bad = _cells(pa), _cells(pb), []
    if not kid["pixels"]:
        return ["empty offspring"]
    most = max(len(_pieces(ca)), len(_pieces(cb)))
    if kid["pieces"] > most:
        bad.append("%d pieces, the parents have at most %d" % (kid["pieces"], most))
    own = {c for pix in (pa, pb) for r in pix for c in r}
    if any(c not in own for r in kid["pix"] for c in r if c is not None):
        bad.append("a colour neither parent has")
    if kid["pixels"] < min(len(ca), len(cb)) * 0.6 or kid["pixels"] > (len(ca) + len(cb)) * 1.2:
        bad.append("%d pixels from parents of %d and %d" % (kid["pixels"], len(ca), len(cb)))
    less = min(mix, 1 - mix)  # the parent that is meant to show less must still show
    if less >= 0.1 and pa != pb:
        if not less / 5 <= kid["share_a"] <= 1 - less / 5:
            bad.append("one parent is missing (share of A %.2f)" % kid["share_a"])
        if min(kid["differs_a"], kid["differs_b"]) < less * 0.3:
            bad.append("almost a copy of a parent")
    return bad


# ---------------------------------------------------------------- views and command line
def sheet_png(tiles, path, cols=6, scale=8, bg=(34, 36, 46), mark=0):
    """Tiles in a grid on a dark ground; the first `mark` (the parents) on a lighter one."""
    cols = min(cols, len(tiles))
    cw, ch = max(len(t[0]) for t in tiles) + 2, max(len(t) for t in tiles) + 2
    grid = [[bg] * (cols * cw) for _ in range(-(-len(tiles) // cols) * ch)]
    for i, t in enumerate(tiles):
        ox, oy = (i % cols) * cw, (i // cols) * ch
        for y in range(ch):
            for x in range(cw):
                c = t[y - 1][x - 1] if 0 < y <= len(t) and 0 < x <= len(t[0]) else None
                grid[oy + y][ox + x] = c or ((62, 66, 82) if i < mark else bg)
    write_rgba(path, [[c for c in r for _ in range(scale)] for r in grid for _ in range(scale)])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("gen", "sheet", "range"):
        s = sub.add_parser(name)
        s.add_argument("a", help="first parent: PNG, sprite:KIND:SEED or icon:KIND:SEED")
        s.add_argument("b", help="second parent")
        s.add_argument("--seed", default="1")
        s.add_argument("--mix", type=float, default=0.5, help="0 = all A, 1 = all B (default 0.5)")
        s.add_argument("--steps", type=int, default=5, help="automaton steps (default 5; 0 = the plain morph)")
        s.add_argument("--rough", type=float, default=0.5, help="how hard the automaton works, 0 to 1 (default 0.5)")
        s.add_argument("--anchor", choices=ANCHORS, default="auto", help="line the parents up at this side")
        s.add_argument("--hold", choices=("none",) + ANCHORS[1:], default="none",
                       help="keep the automaton out of the third at this side (a corner: a third by a third), e.g. bl for a grip")
        s.add_argument("--outline", choices=("auto", "on", "off"), default="auto",
                       help="redraw the dark outline (auto: when both parents have one)")
        s.add_argument("--mirror", choices=("auto", "on", "off"), default="auto",
                       help="fold the child down the middle (auto: when both parents are mirrored)")
        if name != "range":
            s.add_argument("--png", help="picture with both parents first")
            s.add_argument("--scale", type=int, default=8)
        if name == "gen":
            s.add_argument("--out", help="the offspring alone, at its own size, with transparency; not written when the check fails")
            s.add_argument("--json", action="store_true")
        elif name == "sheet":
            s.add_argument("--count", type=int, default=10)
        else:
            s.add_argument("--seeds", type=int, default=50)
    a = ap.parse_args(argv)
    count = 1 if a.cmd == "gen" else a.count if a.cmd == "sheet" else a.seeds
    if not 1 <= count <= 1000:
        ap.error("--count and --seeds go from 1 to 1000")
    if a.cmd != "range" and not 1 <= a.scale <= 64:
        ap.error("--scale goes from 1 to 64")
    try:
        pa, pb = align(load_parent(a.a), load_parent(a.b), a.anchor)
        kids = [breed(pa, pb, a.seed if a.cmd == "gen" else "%s-%d" % (a.seed, i + 1), a.mix, a.steps, a.rough,
                      a.hold, "auto", a.outline, a.mirror) for i in range(count)]
        if a.cmd != "range" and a.png:
            sheet_png([pa, pb] + [k["pix"] for k in kids], a.png, scale=a.scale, mark=2)
        if a.cmd == "gen" and a.out and not kids[0]["check"]:
            write_rgba(a.out, kids[0]["pix"])
    except (ValueError, OSError) as e:
        print("breed: %s" % e, file=sys.stderr)
        return 2
    fails = sum(bool(k["check"]) for k in kids)
    if a.cmd == "gen":
        k = kids[0]
        if a.json:
            print(json.dumps(k))
        else:
            print("%dx%d, %d pixels in %d piece(s), %.0f%% from A, differs from A %.2f and B %.2f, attempt %d, check: %s" % (
                k["w"], k["h"], k["pixels"], k["pieces"], 100 * k["share_a"], k["differs_a"], k["differs_b"],
                k["attempt"], "; ".join(k["check"]) or "ok"))
    elif a.cmd == "sheet":
        print("%d offspring, %d check failures%s" % (count, fails, (", png " + a.png) if a.png else ""))
    else:
        shares = sorted(k["share_a"] for k in kids)
        print(json.dumps({"seeds": count, "check_failures": fails, "distinct": len({json.dumps(k["pix"]) for k in kids}),
                          "share_a_p10": shares[count // 10], "share_a_p50": shares[count // 2],
                          "share_a_p90": shares[9 * count // 10], "rerolls": sum(k["attempt"] for k in kids)}))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
