#!/usr/bin/env python3
"""heyawake.py: Heyawake logic puzzles with exactly one solution, for procwright (standard library only).

Provenance: written clean-room for procwright (2026-12-20). Heyawake is a Nikoli pencil puzzle (rules
public). Built on the norinori.py scaffold (grid helpers, parser, PNG frame). No code taken.

Rules: the grid is cut into rectangular rooms, some with a number. Shade cells so that a numbered room
holds exactly that many shaded cells, no two shaded cells touch side to side, all unshaded cells join up
side to side, and no straight row or column run of unshaded cells crosses more than one room wall.

Commands:
  gen     one puzzle (text; --png out.png, --solution to shade it, --json)
  sheet   a contact sheet of N puzzles with their solutions, seeds <seed>-1 .. <seed>-N
  range   stats over many seeds (check failures, splits, rooms, clues, search nodes, distinct)
  solve   count the solutions of your own puzzle (text file: room letters, then a blank line, then
          one 'letter=count' per clued room)

Generation: the grid is split into rectangles by random guillotine cuts (rooms of 1 to about 9 cells).
The answer is found by the solver itself with no clues, branching shade-first over a seeded cell order,
so it is dense and already obeys every rule. Every room gets its count. While a second answer exists, a
room holding a cell where the two answers differ is cut in two (keeping the planted answer legal under
the wall-run rule), which adds a clue. Once unique, clues are removed in seeded order as long as the
answer stays unique (--clues all keeps them). The check re-derives everything from the grids.
"""
import argparse, hashlib, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pcg import Rng, search_count, write_png  # noqa: E402
from norinori import nbrs, regions_of, connected, LETTERS  # noqa: E402

VERSION = "0.1.1"
NODES = 60000


# ---------------------------------------------------------------- rooms
def split_rooms(rng, w, h, maxarea=9):
    """Guillotine cuts until every rectangle is small; returns a list of (x0, y0, x1, y1), exclusive ends."""
    todo, out = [(0, 0, w, h)], []
    while todo:
        x0, y0, x1, y1 = todo.pop()
        rw, rh = x1 - x0, y1 - y0
        area = rw * rh
        if area <= 2 or (area <= maxarea and rng.below(100) < 45 + 6 * (maxarea - area)) or (rw == 1 and rh == 1):
            out.append((x0, y0, x1, y1))
            continue
        vert = rw > rh if rw != rh else rng.below(2) == 0
        if rw == 1:
            vert = False
        if rh == 1:
            vert = True
        if vert:
            c = x0 + 1 + rng.below(rw - 1)
            todo += [(x0, y0, c, y1), (c, y0, x1, y1)]
        else:
            c = y0 + 1 + rng.below(rh - 1)
            todo += [(x0, y0, x1, c), (x0, c, x1, y1)]
    return sorted(out, key=lambda r: (r[1], r[0]))


def reg_of(rooms, w, h):
    reg = [0] * (w * h)
    for k, (x0, y0, x1, y1) in enumerate(rooms):
        for y in range(y0, y1):
            for x in range(x0, x1):
                reg[y * w + x] = k
    return reg


def segments(reg, w, h):
    """Cell runs that cross two room walls in a straight line: each must hold a shaded cell."""
    segs = []
    for lines in ([[y * w + x for x in range(w)] for y in range(h)], [[y * w + x for y in range(h)] for x in range(w)]):
        for line in lines:
            walls = [k for k in range(1, len(line)) if reg[line[k - 1]] != reg[line[k]]]
            for a, b in zip(walls, walls[1:]):
                segs.append(line[a - 1:b + 1])
    return segs


# ---------------------------------------------------------------- solver
def count_solutions(reg, clues, w, h, cap=2, nodes=NODES, order=None):
    """clues: {room: count}. Returns (solutions as lists of 0/1 up to cap, complete, nodes used).
    `order` (cell list) sets branch order; shade is tried first."""
    nb = nbrs(w, h)
    regs = regions_of(reg)
    segs = segments(reg, w, h)
    order = order or list(range(w * h))

    def propagate(s):
        s = list(s)
        changed = True
        while changed:
            changed = False
            for i, v in enumerate(s):
                if v == 1:
                    for j in nb[i]:
                        if s[j] == 1:
                            return None
                        if s[j] < 0:
                            s[j] = 0
                            changed = True
            for k, n in clues.items():
                cells = regs[k]
                ones = sum(1 for i in cells if s[i] == 1)
                und = [i for i in cells if s[i] < 0]
                if ones > n or ones + len(und) < n:
                    return None
                if und and (ones == n or ones + len(und) == n):
                    for i in und:
                        s[i] = 0 if ones == n else 1
                    changed = True
            for seg in segs:
                if any(s[i] == 1 for i in seg):
                    continue
                und = [i for i in seg if s[i] < 0]
                if not und:
                    return None
                if len(und) == 1:
                    s[und[0]] = 1
                    changed = True
            if changed:
                continue
            white = [i for i, v in enumerate(s) if v != 1]
            if not connected(white, nb):
                return None
        return s

    def branch(s):
        i = next((i for i in order if s[i] < 0), None)
        if i is None:
            return []
        return [s[:i] + [1] + s[i + 1:], s[:i] + [0] + s[i + 1:]]

    left = [nodes]

    def counted(s):
        left[0] -= 1
        return propagate(s)

    found, complete = search_count([-1] * (w * h), counted, branch, cap=cap, nodes=nodes)
    return found, complete, nodes - left[0]


def legal(sol, reg, w, h):
    nb = nbrs(w, h)
    if any(sol[i] and sol[j] for i in range(w * h) for j in nb[i]):
        return False
    if not connected([i for i in range(w * h) if not sol[i]], nb):
        return False
    return all(any(sol[i] for i in seg) for seg in segments(reg, w, h))


# ---------------------------------------------------------------- generator
def generate(seed, w=8, h=8, clues="min", maxarea=9, splits=60, layouts=8):
    if w < 4 or h < 4 or w > 14 or h > 14:
        raise ValueError("width and height must be 4..14")
    seed = str(seed)
    nodes, nsplit = 0, 0
    for layout in range(layouts):
        rng = Rng(seed, "heyawake", layout)
        rooms = split_rooms(rng, w, h, maxarea)
        reg = reg_of(rooms, w, h)
        order = rng.shuffle(list(range(w * h)))
        found, complete, used = count_solutions(reg, {}, w, h, cap=1, order=order)
        nodes += used
        if not found:
            continue
        sol = [int(v) for v in found[0]]
        unique = False
        for _ in range(splits + 1):
            reg = reg_of(rooms, w, h)
            cl = {k: sum(sol[i] for i in c) for k, c in enumerate(regions_of(reg))}
            found, complete, used = count_solutions(reg, cl, w, h)
            nodes += used
            if complete and len(found) == 1:
                unique = True
                break
            alt = next((f for f in found if f != sol), None)
            if alt is None:
                break
            diff = [i for i in range(w * h) if alt[i] != sol[i]]
            cut = None
            for d in rng.shuffle(diff):
                k = reg[d]
                x0, y0, x1, y1 = rooms[k]
                opts = [("v", c) for c in range(x0 + 1, x1)] + [("h", c) for c in range(y0 + 1, y1)]
                for ax, c in rng.shuffle(opts):
                    a, b = ((x0, y0, c, y1), (c, y0, x1, y1)) if ax == "v" else ((x0, y0, x1, c), (x0, c, x1, y1))
                    trial = rooms[:k] + [a, b] + rooms[k + 1:]
                    if legal(sol, reg_of(trial, w, h), w, h):
                        cut = trial
                        break
                if cut:
                    break
            if cut is None:
                break
            rooms = sorted(cut, key=lambda r: (r[1], r[0]))
            nsplit += 1
        if unique:
            break
    reg = reg_of(rooms, w, h)
    cl = {k: sum(sol[i] for i in c) for k, c in enumerate(regions_of(reg))}
    if unique and clues == "min":
        for k in rng.shuffle(sorted(cl)):
            trial = {q: v for q, v in cl.items() if q != k}
            found, complete, used = count_solutions(reg, trial, w, h)
            nodes += used
            if complete and len(found) == 1:
                cl = trial
    p = {"seed": seed, "w": w, "h": h, "regions": reg, "rooms": rooms, "clues": {str(k): v for k, v in sorted(cl.items())},
         "solution": sol, "splits": nsplit, "layouts": layout + 1, "nodes": nodes}
    p["room_count"] = len(rooms)
    p["hash"] = hashlib.sha256(json.dumps([w, h, reg, p["clues"]]).encode()).hexdigest()[:16]
    p["check"] = check(p)
    return p


def check(p):
    """Re-derive the rules from the grids alone; returns a list of problems (empty = good)."""
    w, h, reg, sol = p["w"], p["h"], p["regions"], p["solution"]
    nb, probs = nbrs(w, h), []
    cl = {int(k): v for k, v in p["clues"].items()}
    for k, cells in enumerate(regions_of(reg)):
        xs, ys = [i % w for i in cells], [i // w for i in cells]
        if (max(xs) - min(xs) + 1) * (max(ys) - min(ys) + 1) != len(cells):
            probs.append("room %d not a rectangle" % k)
        if k in cl and sum(sol[i] for i in cells) != cl[k]:
            probs.append("room %d count wrong" % k)
    if any(sol[i] and sol[j] for i in range(w * h) for j in nb[i]):
        probs.append("shaded cells touch")
    if not connected([i for i in range(w * h) if not sol[i]], nb):
        probs.append("unshaded cells split")
    if not all(any(sol[i] for i in seg) for seg in segments(reg, w, h)):
        probs.append("unshaded run crosses two walls")
    found, complete, _ = count_solutions(reg, cl, w, h)
    if not complete:
        probs.append("search ran out of nodes")
    elif len(found) != 1:
        probs.append("%d solutions" % len(found))
    elif found[0] != sol:
        probs.append("search answer differs from planted answer")
    return probs


# ---------------------------------------------------------------- text and png
def text(p, solution=False):
    w, h = p["w"], p["h"]
    rows = [" ".join("#" if solution and p["solution"][y * w + x] else LETTERS[p["regions"][y * w + x] % 62]
                     for x in range(w)) for y in range(h)]
    if not solution:
        rows.append("")
        rows += ["%s=%d" % (LETTERS[int(k) % 62], v) for k, v in p["clues"].items()]
    return "\n".join(rows)


def parse(path):
    raw = open(path, encoding="utf-8").read().splitlines()
    grid = [ln for ln in raw if ln.strip() and "=" not in ln]
    lines = [ln.split() if " " in ln.strip() else list(ln.strip()) for ln in grid]
    h, w = len(lines), len(lines[0])
    if any(len(r) != w for r in lines):
        raise ValueError("ragged grid")
    ids = {}
    reg = [ids.setdefault(c, len(ids)) for r in lines for c in r]
    clues = {}
    for ln in raw:
        if "=" in ln:
            a, b = ln.split("=")
            if a.strip() not in ids:
                raise ValueError("clue for unknown room %r" % a.strip())
            clues[ids[a.strip()]] = int(b)
    return reg, clues, w, h


FONT = ["111101101101111", "010110010010111", "111001111100111", "111001111001111", "101101111001001",
        "111100111001111", "111100111101111", "111001001001001", "111101111101111", "111101111001111"]


def pixels(p, solution, cs=24):
    w, h, reg, sol = p["w"], p["h"], p["regions"], p["solution"]
    W, H = w * cs + 3, h * cs + 3
    img = [bytearray(bytes((250, 248, 240)) * W) for _ in range(H)]

    def put(x, y, c):
        if 0 <= x < W and 0 <= y < H:
            img[y][3 * x:3 * x + 3] = bytes(c)
    for i in range(w * h):
        x0, y0 = (i % w) * cs + 1, (i // w) * cs + 1
        if solution and sol[i]:
            for y in range(y0 + 3, y0 + cs - 2):
                for x in range(x0 + 3, x0 + cs - 2):
                    put(x, y, (40, 44, 60))
        for t in range(cs + 1):
            put(x0 + t, y0, (190, 190, 185))
            put(x0, y0 + t, (190, 190, 185))
    ink = (20, 20, 25)
    for y in range(h):
        for x in range(w + 1):
            if x in (0, w) or reg[y * w + x - 1] != reg[y * w + x]:
                for t in range(cs + 1):
                    for d in (-1, 0, 1):
                        put(x * cs + 1 + d, y * cs + 1 + t, ink)
    for y in range(h + 1):
        for x in range(w):
            if y in (0, h) or reg[(y - 1) * w + x] != reg[y * w + x]:
                for t in range(cs + 1):
                    for d in (-1, 0, 1):
                        put(x * cs + 1 + t, y * cs + 1 + d, ink)
    for k, v in p["clues"].items():
        cell = reg.index(int(k))  # top-left cell of the room
        x0, y0 = (cell % w) * cs + 4, (cell // w) * cs + 4
        # a clue in a shaded cell is drawn light on the dark fill (was red on navy, unreadable)
        col = (255, 226, 120) if solution and sol[cell] else (30, 60, 160)
        for n, ch in enumerate(str(v)):
            bits = FONT[int(ch)]
            for b, on in enumerate(bits):
                if on == "1":
                    for dy in range(2):
                        for dx in range(2):
                            put(x0 + n * 8 + (b % 3) * 2 + dx, y0 + (b // 3) * 2 + dy, col)
    return img, W, H


def render_png(items, path, gap=10):
    tiles = [pixels(p, s) for p, s in items]
    cols = min(4, len(tiles))
    tw, th = max(t[1] for t in tiles), max(t[2] for t in tiles)
    rowsn = (len(tiles) + cols - 1) // cols
    W, H = cols * tw + (cols + 1) * gap, rowsn * th + (rowsn + 1) * gap
    canvas = [bytearray(bytes((36, 38, 46)) * W) for _ in range(H)]
    for k, (img, iw, ih) in enumerate(tiles):
        ox, oy = gap + (k % cols) * (tw + gap), gap + (k // cols) * (th + gap)
        for y in range(ih):
            canvas[oy + y][3 * ox:3 * (ox + iw)] = img[y]
    write_png(path, W, H, canvas, rgb=True)


def summary(p):
    return {k: p[k] for k in ("seed", "w", "h", "room_count", "splits", "layouts", "nodes", "hash", "check")} | {
        "clue_count": len(p["clues"]), "shaded": sum(p["solution"])}


# ---------------------------------------------------------------- cli
def main(argv=None):
    ap = argparse.ArgumentParser(prog="heyawake.py", description=__doc__.split("\n")[0])
    ap.add_argument("--version", action="version", version=VERSION)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("gen", "sheet", "range"):
        s = sub.add_parser(name)
        s.add_argument("--width", type=int, default=8)
        s.add_argument("--height", type=int, default=8)
        s.add_argument("--clues", choices=("min", "all"), default="min",
                       help="min: drop clues while the answer stays unique; all: number every room")
        if name == "gen":
            s.add_argument("--seed", default="1")
            s.add_argument("--json", action="store_true")
            s.add_argument("--solution", action="store_true", help="print and draw the answer too")
            s.add_argument("--png")
        elif name == "sheet":
            s.add_argument("--seed", default="1", help="puzzles use seeds <seed>-1 .. <seed>-N")
            s.add_argument("--count", type=int, default=4)
            s.add_argument("--png", required=True)
        else:
            s.add_argument("--seeds", type=int, default=50)
    sv = sub.add_parser("solve")
    sv.add_argument("file")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "solve":
            reg, clues, w, h = parse(a.file)
            found, complete, used = count_solutions(reg, clues, w, h)
            print("solutions: %s%d (search nodes %d)" % ("" if complete else ">=", len(found), used))
            if found:
                print(text({"w": w, "h": h, "regions": reg, "solution": found[0], "clues": {}}, True))
            return 0 if complete and len(found) == 1 else 1
        if a.cmd == "gen":
            p = generate(a.seed, a.width, a.height, a.clues)
            if a.png:
                render_png([(p, False), (p, True)] if a.solution else [(p, False)], a.png)
            if a.json:
                print(json.dumps(summary(p) | {"regions": p["regions"], "clues": p["clues"], "solution": p["solution"]}))
            else:
                print(text(p))
                if a.solution:
                    print()
                    print(text(p, True))
                s = summary(p)
                print("heyawake %s: %dx%d, %d rooms, %d clues, %d shaded, splits %d, layouts %d, search nodes %d"
                      % (s["seed"], s["w"], s["h"], s["room_count"], s["clue_count"], s["shaded"], s["splits"],
                         s["layouts"], s["nodes"]))
            print("check: " + ("ok" if not p["check"] else "; ".join(p["check"])), file=sys.stderr)
            return 1 if p["check"] else 0
        if a.cmd == "sheet":
            ps = [generate("%s-%d" % (a.seed, i), a.width, a.height, a.clues) for i in range(1, a.count + 1)]
            render_png([(p, s) for p in ps for s in (False, True)], a.png)
            for p in ps:
                print("%-6s rooms %2d clues %2d splits %3d %s" % (p["seed"], p["room_count"], len(p["clues"]),
                                                                p["splits"],
                                                                "ok" if not p["check"] else "; ".join(p["check"])))
            return 1 if any(p["check"] for p in ps) else 0
        ps = [generate(str(sd), a.width, a.height, a.clues) for sd in range(1, a.seeds + 1)]

        def p50(v):
            v = sorted(v)
            return v[len(v) // 2]
        out = {"seeds": a.seeds, "size": "%dx%d" % (a.width, a.height),
               "failed_checks": sum(bool(p["check"]) for p in ps), "distinct": len({p["hash"] for p in ps}),
               "rooms_p50": p50([p["room_count"] for p in ps]), "clues_p50": p50([len(p["clues"]) for p in ps]),
               "splits_p50": p50([p["splits"] for p in ps]), "splits_max": max(p["splits"] for p in ps),
               "layouts_max": max(p["layouts"] for p in ps),
               "nodes_p50": p50([p["nodes"] for p in ps]), "nodes_max": max(p["nodes"] for p in ps)}
        print(json.dumps(out, indent=1))
        return 1 if out["failed_checks"] else 0
    except ValueError as e:
        ap.error(str(e))


if __name__ == "__main__":
    sys.exit(main())
