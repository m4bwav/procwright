#!/usr/bin/env python3
"""agate.py: banded agate and geode cross-sections for procwright (standard library only).

Provenance: written clean-room for procwright (2026-12-20), after r/proceduralgeneration
post 1ylu36g (agate slices). Methods are the textbook ones: a star-shaped noisy blob,
an exact Euclidean distance transform (Felzenszwalb and Huttenlocher 2012) from its
wall, bands as offset rings of that distance bent by smooth lattice noise, and for
geodes a Voronoi crystal lining whose cells grow inward from the last band. No code taken.

Commands:
  gen     one slice (--png out.png, --json summary); every run checks its own slice
  sheet   a contact sheet of N slices, seeds <seed>-1 .. <seed>-N
  range   stats over many seeds (check failures, re-rolls, bands, core share, distinct)

Styles: fort (fortification agate, solid chalcedony centre) and geode (hollow,
lined with quartz crystals pointing inward). Palettes: carnelian, blue-lace, moss,
grey, amethyst, or `mix` to let the seed pick.

The check re-derives from the grids alone: the outline is one 4-connected region
with no holes, the rind (band 0) is every inside cell that touches the outside,
4-neighbours never skip a band (rings nest, so a band never touches one two away),
every band exists, the core touches only the last band, and every core cell
belongs to a crystal seeded on the core wall.
"""
import argparse, bisect, collections, hashlib, json, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pcg import Rng, write_png  # noqa: E402

VERSION = "0.2.0"
INF = 1e20
PALETTES = {  # (dark, light, rind)
    "carnelian": ((150, 40, 20), (245, 205, 160), (110, 80, 60)),
    "blue-lace": ((70, 100, 150), (225, 235, 250), (120, 115, 105)),
    "moss": ((40, 85, 50), (215, 225, 195), (95, 90, 70)),
    "grey": ((60, 60, 66), (235, 232, 225), (115, 100, 85)),
    "amethyst": ((80, 40, 110), (230, 215, 240), (105, 95, 90)),
}
STYLES = ("fort", "geode")


# ---------------------------------------------------------------- distance transform
def _edt1(f):
    """1D squared distance transform of sampled function f (Felzenszwalb-Huttenlocher)."""
    n = len(f)
    d, v, z = [0.0] * n, [0] * n, [0.0] * (n + 1)
    k, z[0], z[1] = 0, -INF, INF
    for q in range(1, n):
        while True:
            s = ((f[q] + q * q) - (f[v[k]] + v[k] * v[k])) / (2 * q - 2 * v[k])
            if s <= z[k] and k > 0:
                k -= 1
                continue
            if s <= z[k]:  # k == 0 and f[v[0]] dominated: replace
                v[0], z[0], z[1] = q, -INF, INF
                break
            k += 1
            v[k], z[k], z[k + 1] = q, s, INF
            break
    k = 0
    for q in range(n):
        while z[k + 1] < q:
            k += 1
        d[q] = (q - v[k]) ** 2 + f[v[k]]
    return d


def edt(mask, w, h):
    """Euclidean distance from each inside cell to the nearest outside cell centre."""
    g = [[0.0 if not mask[y][x] else INF for x in range(w)] for y in range(h)]
    cols = [_edt1([g[y][x] for y in range(h)]) for x in range(w)]
    out = []
    for y in range(h):
        row = _edt1([cols[x][y] for x in range(w)])
        out.append([math.sqrt(v) for v in row])
    return out


# ---------------------------------------------------------------- smooth lattice noise
def lattice(rng, n):
    return [[rng.unit() * 2 - 1 for _ in range(n + 1)] for _ in range(n + 1)]


def sample(lat, n, u, v):
    """Smooth value noise on an n x n lattice over u, v in [0, 1]."""
    x, y = u * n, v * n
    x0, y0 = min(int(x), n - 1), min(int(y), n - 1)
    fx, fy = x - x0, y - y0
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a = lat[y0][x0] + (lat[y0][x0 + 1] - lat[y0][x0]) * fx
    b = lat[y0 + 1][x0] + (lat[y0 + 1][x0 + 1] - lat[y0 + 1][x0]) * fx
    return a + (b - a) * fy


# ---------------------------------------------------------------- generation
def _outline(rng, size):
    cx = size / 2 + (rng.unit() - 0.5) * size * 0.06
    cy = size / 2 + (rng.unit() - 0.5) * size * 0.06
    base = size * (0.40 + rng.unit() * 0.04)
    harm = [(k, base * (0.16 / k) * (0.3 + rng.unit()), rng.unit() * 2 * math.pi) for k in range(2, 7)]
    bumps = [rng.unit() * 2 - 1 for _ in range(48)]

    def r0(t):
        v = base + sum(a * math.cos(k * t + p) for k, a, p in harm)
        s = (t / (2 * math.pi)) % 1 * 48
        i = int(s) % 48
        f = s - int(s)
        f = f * f * (3 - 2 * f)
        v += base * 0.025 * (bumps[i] + (bumps[(i + 1) % 48] - bumps[i]) * f)
        return max(v, size * 0.22)

    def room(t):  # distance from the centre to a 2-cell margin along angle t
        dx, dy = math.cos(t), math.sin(t)
        lim = [((size - 2 - cx) / dx) if dx > 1e-9 else ((cx - 2) / -dx) if dx < -1e-9 else INF,
               ((size - 2 - cy) / dy) if dy > 1e-9 else ((cy - 2) / -dy) if dy < -1e-9 else INF]
        return min(lim)
    fit = min(1.0, min(room(2 * math.pi * i / 720) / r0(2 * math.pi * i / 720) for i in range(720)))

    def r(t):
        return r0(t) * fit
    mask = [[math.hypot(x + 0.5 - cx, y + 0.5 - cy) < r(math.atan2(y + 0.5 - cy, x + 0.5 - cx))
             for x in range(size)] for y in range(size)]
    return mask, (cx, cy)


def _bands(rng, total, style):
    """Band edges (cumulative widths) from the wall inward up to the core."""
    widths = [max(2.0, total * 0.03) * (1.4 + rng.unit())]  # rind
    acc = widths[0]
    while acc < total:
        r = rng.unit()
        wd = 1.6 + rng.unit() * 1.6 if r < 0.6 else (3.5 + rng.unit() * 3 if r < 0.9 else 7 + rng.unit() * 5)
        widths.append(wd)
        acc += wd
    edges, a = [], 0.0
    for wd in widths:
        a += wd
        edges.append(a)
    edges[-1] = total  # the core starts exactly here
    if len(edges) > 2 and edges[-1] - edges[-2] < 1.6:
        del edges[-2]  # never leave a sliver band in front of the core
    return edges


def _attempt(seed, size, style, pal, warp, rng):
    mask, centre = _outline(rng, size)
    dist = edt(mask, size, size)
    maxd = max(max(r) for r in dist)
    lat = lattice(Rng(seed, "agate-warp"), 6)
    amp = warp * maxd * 0.10
    field = [[dist[y][x] + (amp * sample(lat, 6, x / size, y / size) * min(1.0, dist[y][x] / 3.0)
                            if mask[y][x] else 0.0) for x in range(size)] for y in range(size)]
    core_frac = 0.62 + rng.unit() * 0.12 if style == "fort" else 0.50 + rng.unit() * 0.15
    edges = _bands(rng, maxd * core_frac, style)
    nb = len(edges)
    band = [[(min(bisect.bisect_right(edges, field[y][x]), nb) if mask[y][x] else -1)
             for x in range(size)] for y in range(size)]
    # cells touching the outside are rind whatever the warp says
    for y in range(size):
        for x in range(size):
            if mask[y][x] and any(not (0 <= x + dx < size and 0 <= y + dy < size) or not mask[y + dy][x + dx]
                                  for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                band[y][x] = 0
    return mask, centre, dist, band, nb


def _crystals(rng, band, nb, size):
    """Seed crystals on the core wall; every core cell joins its nearest seed."""
    wall = [(x, y) for y in range(size) for x in range(size) if band[y][x] == nb and any(
        band[y + dy][x + dx] == nb - 1 for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))]
    core = [(x, y) for y in range(size) for x in range(size) if band[y][x] == nb]
    if not core:
        return [], {}, None
    cx = sum(p[0] for p in core) / len(core)
    cy = sum(p[1] for p in core) / len(core)
    step = max(3, len(wall) // max(8, len(wall) // 5))
    order = rng.shuffle(wall)
    seeds = []
    for p in order:
        if all((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 >= step * step for q in seeds):
            seeds.append(p)
    owner = {}
    # bucket seeds for speed
    cell = max(4, step * 2)
    buckets = collections.defaultdict(list)
    for i, s in enumerate(seeds):
        buckets[(s[0] // cell, s[1] // cell)].append(i)
    for p in core:
        bx, by, best, bi, ring = p[0] // cell, p[1] // cell, INF, -1, 0
        while bi < 0 or ring <= 1:
            for gx in range(bx - ring, bx + ring + 1):
                for gy in range(by - ring, by + ring + 1):
                    if max(abs(gx - bx), abs(gy - by)) != ring:
                        continue
                    for i in buckets.get((gx, gy), ()):
                        d = (seeds[i][0] - p[0]) ** 2 + (seeds[i][1] - p[1]) ** 2
                        if d < best or (d == best and i < bi):
                            best, bi = d, i
            ring += 1
            if ring > size:
                break
        owner[p] = bi
    return seeds, owner, (cx, cy)


def generate(seed, size=192, style="fort", palette="mix", warp=1.0, eyes=0):
    if style not in STYLES:
        raise ValueError("style must be one of %s" % ", ".join(STYLES))
    if palette != "mix" and palette not in PALETTES:
        raise ValueError("palette must be mix or one of %s" % ", ".join(PALETTES))
    if not 48 <= size <= 1024:
        raise ValueError("size must be 48..1024")
    rng = Rng(seed, "agate")
    pal = rng.pick(sorted(PALETTES)) if palette == "mix" else palette
    rerolls, w = 0, warp
    while True:
        mask, centre, dist, band, nb = _attempt(seed, size, style, pal, w, Rng(seed, "agate-shape"))
        a = {"seed": str(seed), "size": size, "style": style, "palette": pal, "warp": w, "bands": nb,
             "mask": mask, "band": band, "seeds": [], "owner": {}, "rerolls": rerolls}
        if style == "geode":
            a["seeds"], a["owner"], a["core_centre"] = _crystals(Rng(seed, "agate-crystal"), band, nb, size)
        a["check"] = check(a)
        if not a["check"] or rerolls >= 4:
            break
        rerolls += 1
        w *= 0.5  # weaker warp until the rings nest
    tone = Rng(seed, "agate-tone")
    a["tones"] = [tone.unit() for _ in range(nb + 1)]
    inside = sum(r.count(True) for r in mask)
    a["core_share"] = round(sum(r.count(nb) for r in band) / max(1, inside), 3)
    a["hash"] = hashlib.sha256(json.dumps(band).encode()).hexdigest()[:16]
    a["eyes"] = _eyes(Rng(seed, "agate-eyes"), band, nb, size, eyes) if eyes else []
    return a


def _eyes(rng, band, nb, size, count):
    """Eye agate: small concentric spots in the outer bands, kept apart and inside the stone.
    Separate stream, drawn over the bands, so --eyes 0 leaves every slice byte-identical."""
    out, outer = [], max(1, nb // 3)
    for _ in range(count * 40):
        if len(out) >= count:
            break
        r = max(3, size // 24 + rng.below(max(1, size // 32)))
        x, y = rng.range(r, size - 1 - r), rng.range(r, size - 1 - r)
        if not 1 <= band[y][x] <= outer:
            continue
        if any(band[y + dy][x + dx] < 0 for dx, dy in ((r, 0), (-r, 0), (0, r), (0, -r))):
            continue
        if any(math.hypot(x - ex, y - ey) < r + er + 2 for ex, ey, er in out):
            continue
        out.append((x, y, r))
    return out


# ---------------------------------------------------------------- check
def check(a):
    """Re-derive every rule from mask, band and crystal owner alone. Returns problems."""
    n, mask, band, nb = a["size"], a["mask"], a["band"], a["bands"]
    probs = []
    inside = [(x, y) for y in range(n) for x in range(n) if mask[y][x]]
    if not inside:
        return ["empty slice"]

    def flood(start, ok):
        seen, st = {start}, [start]
        while st:
            x, y = st.pop()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                q = (x + dx, y + dy)
                if 0 <= q[0] < n and 0 <= q[1] < n and q not in seen and ok(q):
                    seen.add(q)
                    st.append(q)
        return seen
    if len(flood(inside[0], lambda q: mask[q[1]][q[0]])) != len(inside):
        probs.append("outline is not one region")
    outside = [(x, y) for y in range(n) for x in range(n) if not mask[y][x]]
    border = [p for p in outside if p[0] in (0, n - 1) or p[1] in (0, n - 1)]
    if border:
        reach = set()
        for p in border:
            if p not in reach:
                reach |= flood(p, lambda q: not mask[q[1]][q[0]])
        if len(reach) != len(outside):
            probs.append("outline has a hole")
    seen_b = set()
    skips = rind = 0
    for x, y in inside:
        b = band[y][x]
        seen_b.add(b)
        edge = False
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            qx, qy = x + dx, y + dy
            if not (0 <= qx < n and 0 <= qy < n) or not mask[qy][qx]:
                edge = True
            elif abs(band[qy][qx] - b) > 1:
                skips += 1
        if edge and b != 0:
            rind += 1
    if rind:
        probs.append("%d wall cells are not rind" % rind)
    if skips:
        probs.append("%d neighbour pairs skip a band" % (skips // 2))
    missing = [b for b in range(nb + 1) if b not in seen_b]
    if missing:
        probs.append("bands missing: %s" % missing[:5])
    if a["style"] == "geode":
        core = [p for p in inside if band[p[1]][p[0]] == nb]
        owner, seeds = a["owner"], a["seeds"]
        if any(owner.get(p, -1) < 0 for p in core):
            probs.append("core cell without a crystal")
        if any(band[s[1]][s[0]] != nb for s in seeds):
            probs.append("crystal seeded off the core")
        if seeds and len({owner[p] for p in core}) != len(seeds):
            probs.append("crystal with no cells")
    return probs


# ---------------------------------------------------------------- render
def _mix(c1, c2, t):
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


def pixels(a):
    n, band, nb = a["size"], a["band"], a["bands"]
    dark, light, rind = PALETTES[a["palette"]]
    bg = (24, 24, 28)
    cols = []
    for b in range(nb + 1):
        t = a["tones"][b]
        t = 0.15 + 0.35 * t if b % 2 else 0.55 + 0.45 * t  # alternate dark and light
        cols.append(_mix(dark, light, t))
    cols[0] = rind
    seeds, owner, cc = a.get("seeds", []), a.get("owner", {}), a.get("core_centre")
    rows = []
    for y in range(n):
        row = bytearray()
        for x in range(n):
            b = band[y][x]
            if b < 0:
                c = bg
            elif a["style"] == "geode" and b == nb and owner:
                sx, sy = seeds[owner[(x, y)]]
                ax, ay = cc[0] - sx, cc[1] - sy  # crystal axis points inward
                cross = ax * (y - sy) - ay * (x - sx)
                along = (ax * (x - sx) + ay * (y - sy)) / max(1e-9, math.hypot(ax, ay))
                facet = 0.85 if cross > 0 else 0.6
                depth = min(1.0, along / max(1.0, math.hypot(ax, ay)))
                tip = 0.55 + 0.35 * a["tones"][owner[(x, y)] % len(a["tones"])]  # crystal length
                if depth > tip:
                    c = (34, 30, 38)  # the hollow
                else:
                    c = _mix(_mix((250, 250, 255), dark, 0.25), (90, 90, 105), depth / tip * 0.6)
                    c = tuple(int(v * facet) for v in c)
            else:
                c = cols[min(b, nb)]
            for ex, ey, er in a.get("eyes", ()):
                d = math.hypot(x - ex, y - ey)
                if d <= er and b >= 0:
                    k = int(d * 4 / er)  # four rings, dark pupil in the centre
                    c = _mix(dark, light, (0.1, 0.9, 0.35, 0.75, 0.75)[k]) if k else (int(dark[0] * 0.6), int(dark[1] * 0.6), int(dark[2] * 0.6))
                    break
            row += bytes(c)
        rows.append(row)
    return rows


def render_png(slices, path, cols=None, gap=6):
    cols = cols or min(4, len(slices))
    n = slices[0]["size"]
    rowsn = (len(slices) + cols - 1) // cols
    W, H = cols * n + (cols + 1) * gap, rowsn * n + (rowsn + 1) * gap
    canvas = [bytearray(bytes((24, 24, 28)) * W) for _ in range(H)]
    for i, a in enumerate(slices):
        ox, oy = gap + (i % cols) * (n + gap), gap + (i // cols) * (n + gap)
        for y, r in enumerate(pixels(a)):
            canvas[oy + y][ox * 3:(ox + n) * 3] = r
    write_png(path, W, H, canvas, rgb=True)


def summary(a):
    return {k: a[k] for k in ("seed", "size", "style", "palette", "bands", "warp", "rerolls", "core_share",
                              "hash", "check")} | {"crystals": len(a.get("seeds", []))}


# ---------------------------------------------------------------- cli
def main(argv=None):
    ap = argparse.ArgumentParser(prog="agate.py", description=__doc__.split("\n")[0])
    ap.add_argument("--version", action="version", version=VERSION)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("gen", "sheet", "range"):
        s = sub.add_parser(name)
        s.add_argument("--style", default="fort", choices=STYLES)
        s.add_argument("--palette", default="mix", help="mix or " + ", ".join(PALETTES))
        s.add_argument("--warp", type=float, default=1.0, help="band wobble, 0 = pure offset rings")
        s.add_argument("--size", type=int, default=192 if name != "range" else 96)
        s.add_argument("--eyes", type=int, default=0, help="eye agate spots in the outer bands (0 = none)")
        if name == "gen":
            s.add_argument("--seed", default="1")
            s.add_argument("--json", action="store_true")
            s.add_argument("--png")
        elif name == "sheet":
            s.add_argument("--seed", default="1", help="slices use seeds <seed>-1 .. <seed>-N")
            s.add_argument("--count", type=int, default=8)
            s.add_argument("--png", required=True)
        else:
            s.add_argument("--seeds", type=int, default=50)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "gen":
            g = generate(a.seed, a.size, a.style, a.palette, a.warp, a.eyes)
            if a.png:
                render_png([g], a.png, cols=1)
            s = summary(g)
            print(json.dumps(s) if a.json else "agate %s: %s %s, %d bands, core %.0f%%, %d crystals, re-rolls %d"
                  % (s["seed"], s["style"], s["palette"], s["bands"], 100 * s["core_share"], s["crystals"],
                     s["rerolls"]))
            print("check: " + ("ok" if not g["check"] else "; ".join(g["check"])), file=sys.stderr)
            return 1 if g["check"] else 0
        if a.cmd == "sheet":
            gs = [generate("%s-%d" % (a.seed, i), a.size, a.style, a.palette, a.warp, a.eyes) for i in range(1, a.count + 1)]
            render_png(gs, a.png)
            for g in gs:
                print("%-6s %-10s bands %2d core %.2f %s" % (g["seed"], g["palette"], g["bands"], g["core_share"],
                                                            "ok" if not g["check"] else "; ".join(g["check"])))
            return 1 if any(g["check"] for g in gs) else 0
        gs = [generate(str(sd), a.size, a.style, a.palette, a.warp, a.eyes) for sd in range(1, a.seeds + 1)]
        bands = sorted(g["bands"] for g in gs)
        out = {"seeds": a.seeds, "style": a.style, "failed_checks": sum(bool(g["check"]) for g in gs),
               "rerolls": sum(g["rerolls"] for g in gs), "distinct": len({g["hash"] for g in gs}),
               "bands_p50": bands[len(bands) // 2], "bands_min": bands[0], "bands_max": bands[-1],
               "core_share_p50": sorted(g["core_share"] for g in gs)[len(gs) // 2],
               "palettes": dict(collections.Counter(g["palette"] for g in gs).most_common())}
        print(json.dumps(out, indent=1))
        return 1 if out["failed_checks"] else 0
    except ValueError as e:
        ap.error(str(e))


if __name__ == "__main__":
    sys.exit(main())
