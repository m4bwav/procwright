#!/usr/bin/env python3
"""pcb.py: procedural circuit boards for procwright (standard library only).

Provenance: written clean-room for procwright (2026-12-20), after r/proceduralgeneration
posts 1ye8tbe and 1yg37zr (PCB-look art). Methods are the textbook ones: grid (Lee/A*)
maze routing on two copper layers with 45-degree moves, vias as layer changes, nets
routed shortest-first with seeded re-orderings, best attempt kept. No code taken.

Commands:
  gen     place parts (DIP chips, two-pin parts, an edge header), make nets, route them
  range   stats over many seeds (completion, vias per net, bends, wire length)
  (gen takes --png out.png and --json; every run checks its own board and says so)

Grid: cells are the routing pitch, so traces in neighbouring cells keep clearance.
Pads are through-hole (both layers). A trace may not cross another net's diagonal
in the same 2x2 square on the same layer. Turns are 45 degrees (cheap) or 90 (dear);
135-degree hairpins are not allowed.
"""
import argparse, heapq, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pcg import Rng, write_png  # noqa: E402

VERSION = "0.2.0"
DIRS = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]  # 45-degree steps
VIA_COST, TURN = 40, {0: 0, 1: 3, 2: 12}


# ---------------------------------------------------------------- placement
def place_parts(w, h, nparts, rng):
    """Returns parts: [{kind, pads:[(x,y)], body:[x0,y0,x1,y1] or None}]."""
    parts, boxes = [], []

    def free(x0, y0, x1, y1):
        if x0 < 1 or y0 < 1 or x1 > w - 2 or y1 > h - 2:
            return False
        return all(x1 + 2 < a or a2 + 2 < x0 or y1 + 2 < b or b2 + 2 < y0 for a, b, a2, b2 in boxes)

    # an edge header on the left edge
    n = rng.range(4, min(8, max(4, (h - 4) // 2)))
    y0 = (h - 2 * n) // 2
    pads = [(1, y0 + 2 * i) for i in range(n)]
    parts.append({"kind": "header", "pads": pads, "body": None})
    boxes.append((1, y0, 1, y0 + 2 * n - 2))
    tries = 0
    while len(parts) < nparts and tries < 400:
        tries += 1
        if rng.unit() < 0.55:  # DIP chip: two rows of pins, body between
            k = rng.range(3, 6)
            x0, y0 = rng.range(2, w - 2 * k - 2), rng.range(2, h - 7)
            x1, y1 = x0 + 2 * (k - 1), y0 + 4
            if not free(x0, y0, x1, y1):
                continue
            pads = [(x0 + 2 * i, y0) for i in range(k)] + [(x0 + 2 * i, y1) for i in range(k)]
            parts.append({"kind": "chip", "pads": pads, "body": [x0, y0 + 1, x1, y1 - 1]})
        else:  # two-pin part, horizontal or vertical
            horiz = rng.unit() < 0.5
            x0, y0 = rng.range(2, w - 6), rng.range(2, h - 6)
            x1, y1 = (x0 + 3, y0) if horiz else (x0, y0 + 3)
            if not free(x0, y0, x1, y1):
                continue
            parts.append({"kind": "part", "pads": [(x0, y0), (x1, y1)], "body": None})
        boxes.append((x0, y0, x1, y1))
    return parts


def make_nets(parts, density, rng):
    """Nets of 2-3 pins on different parts, joined to near neighbours."""
    owner = {p: i for i, part in enumerate(parts) for p in part["pads"]}
    pads = sorted(owner)
    pads = rng.shuffle(pads)
    used, nets = set(), []
    for p in pads:
        if p in used or rng.unit() > density:
            continue
        cand = sorted((abs(q[0] - p[0]) + abs(q[1] - p[1]), q) for q in pads
                      if q not in used and q != p and owner[q] != owner[p])[:4]
        if not cand:
            continue
        want = 2 if rng.unit() < 0.7 else 3
        net = [p]
        for _, q in cand:
            if len(net) == want:
                break
            if all(owner[q] != owner[r] for r in net):
                net.append(q)
        if len(net) < 2:
            continue
        used.update(net)
        nets.append(net)
    return nets


# ---------------------------------------------------------------- routing
def _octile(a, b):
    dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
    return 10 * max(dx, dy) + 4 * min(dx, dy)


def route_board(w, h, parts, nets, order):
    """Route nets in the given order. Returns (routes {net: [[x,y,l],...] paths}, occ, diag)."""
    occ = [[[-1] * w for _ in range(h)] for _ in range(2)]
    diag = [dict(), dict()]  # layer -> {(x,y,sense): net}  sense 0 = '\\' , 1 = '/'
    padnet = {}
    for i, net in enumerate(nets):
        for p in net:
            padnet[p] = i
    for part in parts:
        for p in part["pads"]:
            for l in (0, 1):
                occ[l][p[1]][p[0]] = padnet.get(p, -2)
        if part["body"]:
            x0, y0, x1, y1 = part["body"]
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    occ[0][y][x] = -3  # chip body blocks the top layer
    routes = {}
    for i in order:
        net = nets[i]
        tree = {(net[0][0], net[0][1], l) for l in (0, 1)}
        paths, ok = [], True
        for pin in net[1:]:
            path = _astar(w, h, occ, diag, i, pin, tree, net)
            if path is None:
                ok = False
                break
            paths.append(path)
            for k, (x, y, l) in enumerate(path):
                occ[l][y][x] = i
                tree.add((x, y, l))
                if k and path[k - 1][2] != l:  # via: both layers
                    for ll in (0, 1):
                        occ[ll][y][x] = i
                        tree.add((x, y, ll))
                if k and path[k - 1][2] == l:
                    px, py = path[k - 1][0], path[k - 1][1]
                    if px != x and py != y:
                        diag[l][_dkey(px, py, x, y)] = i
            for l in (0, 1):
                tree.add((pin[0], pin[1], l))
        if ok:
            routes[i] = paths
        else:  # rip this net's partial copper back out
            for path in paths:
                for k, (x, y, l) in enumerate(path):
                    if (x, y) not in padnet:
                        for ll in (0, 1):
                            if occ[ll][y][x] == i:
                                occ[ll][y][x] = -1
            for l in (0, 1):
                for key in [k for k, v in diag[l].items() if v == i]:
                    del diag[l][key]
    return routes, occ, diag


def _dkey(x0, y0, x1, y1):
    """Key of the 2x2 square a diagonal step lives in plus which diagonal it is."""
    sx, sy = min(x0, x1), min(y0, y1)
    sense = 0 if (x1 - x0) * (y1 - y0) > 0 else 1
    return (sx, sy, sense)


def _astar(w, h, occ, diag, net, start, tree, pins):
    targets = [p for p in pins if (p[0], p[1], 0) in tree] or [start]
    def hcost(x, y):
        return min(_octile((x, y), t) for t in targets)
    heap, best, came, cnt = [], {}, {}, 0
    for l in (0, 1):
        s = (start[0], start[1], l, 8)
        best[s] = 0
        heapq.heappush(heap, (hcost(*start), 0, cnt, s))
        cnt += 1
    while heap:
        f, g, _, s = heapq.heappop(heap)
        if g > best.get(s, 1 << 60):
            continue
        x, y, l, d = s
        if (x, y, l) in tree and (x, y) != (start[0], start[1]):
            out = [(x, y, l)]
            while s in came:
                s = came[s]
                out.append((s[0], s[1], s[2]))
            return [list(c) for c in reversed(out)]
        moves = []
        for nd, (dx, dy) in enumerate(DIRS):
            if d != 8:
                turn = min((nd - d) % 8, (d - nd) % 8)
                if turn > 2:
                    continue
            else:
                turn = 0
            nx, ny = x + dx, y + dy
            if not (0 <= nx < w and 0 <= ny < h):
                continue
            o = occ[l][ny][nx]
            if o != -1 and o != net:
                continue
            if dx and dy:
                k = _dkey(x, y, nx, ny)
                other = (k[0], k[1], 1 - k[2])
                if diag[l].get(other, net) != net:
                    continue
            moves.append(((nx, ny, l, nd), (14 if dx and dy else 10) + TURN[turn]))
        ol = 1 - l
        if occ[ol][y][x] in (-1, net) and occ[l][y][x] in (-1, net):
            moves.append(((x, y, ol, 8), VIA_COST))
        for ns, c in moves:
            ng = g + c
            if ng < best.get(ns, 1 << 60):
                best[ns] = ng
                came[ns] = s
                heapq.heappush(heap, (ng + hcost(ns[0], ns[1]), ng, cnt, ns))
                cnt += 1
    return None


# ---------------------------------------------------------------- board
def generate(seed, w=64, h=40, nparts=17, density=0.9, tries=4):
    rng = Rng(seed, "pcb")
    parts = place_parts(w, h, nparts, rng)
    nets = make_nets(parts, density, rng)
    base = sorted(range(len(nets)), key=lambda i: (_span(nets[i]), i))
    best = None
    for t in range(max(1, tries)):
        order = list(base)
        if t:
            order = Rng(seed, "pcb-order", t).shuffle(order)
        routes, _, _ = route_board(w, h, parts, nets, order)
        score = (len(routes), -wire_length(routes))
        if best is None or score > best[0]:
            best = (score, t, routes)
    _, t, routes = best
    board = {"version": VERSION, "seed": str(seed), "width": w, "height": h, "parts": parts,
             "nets": [[list(p) for p in n] for n in nets], "attempt": t,
             "routes": {str(i): routes[i] for i in sorted(routes)}}
    board["stats"] = stats(board)
    return board


def _span(net):
    xs, ys = [p[0] for p in net], [p[1] for p in net]
    return max(xs) - min(xs) + max(ys) - min(ys)


def wire_length(routes):
    total = 0.0
    for paths in routes.values():
        for p in paths:
            for a, b in zip(p, p[1:]):
                if a[2] == b[2]:
                    total += 1.4142 if a[0] != b[0] and a[1] != b[1] else 1.0
    return round(total, 3)


def stats(board):
    routes = {int(k): v for k, v in board["routes"].items()}
    vias = bends = 0
    for paths in routes.values():
        for p in paths:
            prev = None
            for a, b in zip(p, p[1:]):
                if a[2] != b[2]:
                    vias += 1
                    prev = None
                    continue
                d = (b[0] - a[0], b[1] - a[1])
                if prev and d != prev:
                    bends += 1
                prev = d
    n = len(board["nets"])
    return {"nets": n, "routed": len(routes), "completion": round(len(routes) / n, 3) if n else 1.0,
            "vias": vias, "bends": bends, "wire": wire_length(routes)}


def check(board):
    """Independent check from the JSON alone: returns a list of problems (empty = ok)."""
    w, h = board["width"], board["height"]
    probs, cell, dg = [], {}, {}
    padnet = {}
    for i, net in enumerate(board["nets"]):
        for p in net:
            padnet[tuple(p)] = i
    allpads = {tuple(p) for part in board["parts"] for p in part["pads"]}
    for k, paths in board["routes"].items():
        i = int(k)
        for p in paths:
            for a, b in zip(p, p[1:]):
                dx, dy = b[0] - a[0], b[1] - a[1]
                if a[2] != b[2]:
                    if (dx, dy) != (0, 0):
                        probs.append(f"net {i}: via moves sideways at {a}")
                elif max(abs(dx), abs(dy)) != 1:
                    probs.append(f"net {i}: step {a}->{b} is not one 45-degree move")
                elif dx and dy:
                    key = (min(a[0], b[0]), min(a[1], b[1]), a[2])
                    sense = 0 if dx * dy > 0 else 1
                    if dg.get(key, (i, sense))[1] != sense and dg[key][0] != i:
                        probs.append(f"net {i}: crosses net {dg[key][0]} at {key}")
                    dg.setdefault(key, (i, sense))
            for x, y, l in p:
                if not (0 <= x < w and 0 <= y < h):
                    probs.append(f"net {i}: off board at {(x, y)}")
                if (x, y) in allpads and padnet.get((x, y)) != i:
                    probs.append(f"net {i}: runs over a foreign pad at {(x, y)}")
                if cell.setdefault((x, y, l), i) != i:
                    probs.append(f"net {i}: shorts net {cell[(x, y, l)]} at {(x, y, l)}")
        # connectivity: every pin joined through the net's copper
        adj, nodes = {}, set()
        for p in paths:
            for a, b in zip(p, p[1:]):
                a, b = tuple(a), tuple(b)
                adj.setdefault(a, set()).add(b)
                adj.setdefault(b, set()).add(a)
                nodes.update((a, b))
        for (x, y, l) in list(nodes):  # through-hole pads join the layers
            if (x, y) in padnet:
                adj.setdefault((x, y, l), set()).add((x, y, 1 - l))
                adj.setdefault((x, y, 1 - l), set()).add((x, y, l))
        pins = board["nets"][i]
        start = next(((pins[0][0], pins[0][1], l) for l in (0, 1) if (pins[0][0], pins[0][1], l) in nodes), None)
        seen, stack = set(), [start] if start else []
        while stack:
            c = stack.pop()
            if c in seen:
                continue
            seen.add(c)
            stack.extend(adj.get(c, ()))
        for pin in pins:
            if not any((pin[0], pin[1], l) in seen for l in (0, 1)):
                probs.append(f"net {i}: pin {tuple(pin)} not connected")
    return probs


# ---------------------------------------------------------------- render
def board_pixels(board, scale=8):
    w, h = board["width"], board["height"]
    W, H = w * scale, h * scale
    img = [bytearray(bytes((18, 82, 40)) * W) for _ in range(H)]

    def box(cx, cy, r, col):
        for y in range(max(0, cy - r), min(H, cy + r + 1)):
            for x in range(max(0, cx - r), min(W, cx + r + 1)):
                img[y][3 * x:3 * x + 3] = bytes(col)

    def ring(cx, cy, r, col, hole):
        box(cx, cy, r, col)
        box(cx, cy, max(0, r - 2), hole)

    c = lambda v: v * scale + scale // 2  # noqa: E731
    for part in board["parts"]:
        if part["body"]:
            x0, y0, x1, y1 = part["body"]
            for y in range(c(y0) - scale // 3, c(y1) + scale // 3 + 1):
                for x in range(c(x0) - scale // 2, c(x1) + scale // 2 + 1):
                    if 0 <= x < W and 0 <= y < H:
                        img[y][3 * x:3 * x + 3] = b"\x26\x26\x2a"
    cols = {0: (205, 125, 45), 1: (60, 140, 175)}
    for layer in (1, 0):
        for paths in board["routes"].values():
            for p in paths:
                for a, b in zip(p, p[1:]):
                    if a[2] != layer or b[2] != layer:
                        continue
                    for t in range(scale + 1):
                        x = c(a[0]) + (c(b[0]) - c(a[0])) * t // scale
                        y = c(a[1]) + (c(b[1]) - c(a[1])) * t // scale
                        box(x, y, 1, cols[layer])
    for paths in board["routes"].values():
        for p in paths:
            for a, b in zip(p, p[1:]):
                if a[2] != b[2]:
                    ring(c(b[0]), c(b[1]), 2, (215, 185, 90), (10, 30, 15))
    for part in board["parts"]:
        for x, y in part["pads"]:
            ring(c(x), c(y), 3, (225, 195, 85), (10, 30, 15))
    return img, W, H


def render_png(board, path, scale=8):
    img, W, H = board_pixels(board, scale)
    write_png(path, W, H, img, rgb=True)


def render_sheet(boards, path, scale=6, gap=8, cols=3):
    """Several boards on one dark contact sheet, row-major."""
    tiles = [board_pixels(b, scale) for b in boards]
    cols = min(cols, len(tiles))
    tw, th = max(t[1] for t in tiles), max(t[2] for t in tiles)
    rows = (len(tiles) + cols - 1) // cols
    W, H = cols * tw + (cols + 1) * gap, rows * th + (rows + 1) * gap
    canvas = [bytearray(bytes((28, 30, 34)) * W) for _ in range(H)]
    for k, (img, iw, ih) in enumerate(tiles):
        ox, oy = gap + (k % cols) * (tw + gap), gap + (k // cols) * (th + gap)
        for y in range(ih):
            canvas[oy + y][3 * ox:3 * (ox + iw)] = img[y]
    write_png(path, W, H, canvas, rgb=True)


# ---------------------------------------------------------------- cli
def main(argv=None):
    ap = argparse.ArgumentParser(prog="pcb.py", description=__doc__.split("\n")[0])
    ap.add_argument("--version", action="version", version=VERSION)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("gen", "sheet", "range"):
        s = sub.add_parser(name)
        s.add_argument("--width", type=int, default=64)
        s.add_argument("--height", type=int, default=40)
        s.add_argument("--parts", type=int, default=16, help="parts besides the edge header")
        s.add_argument("--density", type=float, default=0.9, help="share of pads that start a net")
        s.add_argument("--tries", type=int, default=4, help="net orderings tried, best kept")
        if name == "gen":
            s.add_argument("--seed", default="1")
            s.add_argument("--png")
            s.add_argument("--json", action="store_true")
        elif name == "sheet":
            s.add_argument("--seed", default="1", help="boards use seeds <seed>-1 .. <seed>-N")
            s.add_argument("--count", type=int, default=6)
            s.add_argument("--png", required=True)
        else:
            s.add_argument("--seeds", type=int, default=20)
    a = ap.parse_args(argv)
    kw = dict(w=a.width, h=a.height, nparts=a.parts + 1, density=a.density, tries=a.tries)
    if a.cmd == "gen":
        b = generate(a.seed, **kw)
        probs = check(b)
        if a.png:
            render_png(b, a.png)
        if a.json:
            print(json.dumps(b, separators=(",", ":")))
        else:
            s = b["stats"]
            print(f"pcb seed {a.seed}: {a.width}x{a.height}, {len(b['parts'])} parts, "
                  f"{s['routed']}/{s['nets']} nets routed ({s['completion']:.0%}), "
                  f"{s['vias']} vias, {s['bends']} bends, wire {s['wire']}, best ordering {b['attempt']}")
            print("check: ok" if not probs else "check: FAIL\n  " + "\n  ".join(probs[:20]))
        return 1 if probs else 0
    if a.cmd == "sheet":
        bs = [generate("%s-%d" % (a.seed, i), **kw) for i in range(1, a.count + 1)]
        render_sheet(bs, a.png)
        bad = 0
        for b in bs:
            probs = check(b)
            bad += bool(probs)
            st = b["stats"]
            print(f"{b['seed']} {st['routed']}/{st['nets']} nets, {st['vias']} vias, "
                  f"wire {st['wire']}: {'ok' if not probs else 'FAIL'}")
        return 1 if bad else 0
    rows, bad = [], 0
    for sd in range(1, a.seeds + 1):
        b = generate(str(sd), **kw)
        bad += bool(check(b))
        rows.append(b["stats"])
    def mean(k):
        return sum(r[k] for r in rows) / len(rows)
    comp = [r["completion"] for r in rows]
    print(f"pcb range over {a.seeds} seeds: completion mean {mean('completion'):.2f} "
          f"(min {min(comp):.2f}), nets {mean('nets'):.1f}, vias/net {mean('vias') / max(1e-9, mean('nets')):.2f}, "
          f"bends {mean('bends'):.1f}, wire {mean('wire'):.0f}; check failures {bad}")
    if max(comp) - min(comp) < 0.01 and len({r['nets'] for r in rows}) == 1:
        print("samey: every seed gave the same net count and completion")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
