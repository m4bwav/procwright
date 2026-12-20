#!/usr/bin/env python3
"""norinori.py: Norinori (dominion) logic puzzles with exactly one solution, for procwright (standard library only).

Provenance: written clean-room for procwright (2026-12-20). Norinori is a Nikoli pencil puzzle
(rules public). The method mirrors pcg.py `starbattle`: plant the answer, grow regions around it,
then repair the regions until a propagate-and-branch search (pcg.search_count) finds exactly one
answer. No code taken.

Rules: the grid is cut into regions. Shade cells so that every region holds exactly two shaded
cells and every shaded cell touches exactly one other shaded cell orthogonally (the shaded cells
form dominoes that never touch side to side; corners may touch).

Commands:
  gen     one puzzle (text; --png out.png, --solution to shade it, --json)
  sheet   a contact sheet of N puzzles with their solutions, seeds <seed>-1 .. <seed>-N
  range   stats over many seeds (check failures, repairs, re-grows, regions, search nodes, distinct)
  solve   count the solutions of your own puzzle (text file, one letter or digit per cell = region)

Generation: dominoes are placed at random on cells whose side neighbours are free (about one
cell in four shaded); every domino seeds one region, which grows by random frontier steps until
the grid is covered. If the search finds a second answer, a cell shaded only in that answer is
moved into a neighbouring region (keeping its old region connected) and the search runs again;
after 80 moves the regions are regrown (at most 30 times). The check re-derives everything from
the grids: regions connected, two shaded cells each, dominoes isolated, search count exactly one.
"""
import argparse, collections, hashlib, json, os, string, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pcg import Rng, search_count, write_png  # noqa: E402

VERSION = "0.2.0"
NODES = 40000


# ---------------------------------------------------------------- grid helpers
def nbrs(w, h):
    out = []
    for i in range(w * h):
        x, y = i % w, i // w
        out.append([j for j, ok in ((i - 1, x > 0), (i + 1, x < w - 1), (i - w, y > 0), (i + w, y < h - 1)) if ok])
    return out


def regions_of(reg):
    out = collections.defaultdict(list)
    for i, r in enumerate(reg):
        out[r].append(i)
    return [out[k] for k in sorted(out)]


def connected(cells, nb):
    cells = set(cells)
    if not cells:
        return False
    start = next(iter(cells))
    seen, stack = {start}, [start]
    while stack:
        for j in nb[stack.pop()]:
            if j in cells and j not in seen:
                seen.add(j)
                stack.append(j)
    return len(seen) == len(cells)


# ---------------------------------------------------------------- solver
def count_solutions(reg, w, h, cap=2, nodes=NODES):
    """(solutions as lists of 0/1 up to cap, complete, nodes used)."""
    nb = nbrs(w, h)
    regs = regions_of(reg)

    def propagate(s):
        s = list(s)
        changed = True
        while changed:
            changed = False
            for cells in regs:
                ones = sum(1 for i in cells if s[i] == 1)
                und = [i for i in cells if s[i] < 0]
                if ones > 2 or ones + len(und) < 2:
                    return None
                if und and (ones == 2 or ones + len(und) == 2):
                    v = 0 if ones == 2 else 1
                    for i in und:
                        s[i] = v
                    changed = True
            for i, v in enumerate(s):
                if v == 1:
                    on = [j for j in nb[i] if s[j] == 1]
                    un = [j for j in nb[i] if s[j] < 0]
                    if len(on) > 1:
                        return None
                    if on and un:
                        for j in un:
                            s[j] = 0
                        changed = True
                    elif not on and not un:
                        return None
                    elif not on and len(un) == 1:
                        s[un[0]] = 1
                        changed = True
                elif v < 0:
                    if all(s[j] == 0 for j in nb[i]):
                        s[i] = 0
                        changed = True
                    elif sum(1 for j in nb[i] if s[j] == 1) > 1 or any(
                            s[j] == 1 and any(s[k] == 1 for k in nb[j] if k != i) for j in nb[i]):
                        s[i] = 0  # would touch two shaded cells, or a finished domino
                        changed = True
        return s

    def branch(s):
        best = None
        for cells in regs:
            und = [i for i in cells if s[i] < 0]
            if und and (best is None or len(und) < len(best)):
                best = und
        if best is None:
            return []
        i = best[0]
        return [s[:i] + [1] + s[i + 1:], s[:i] + [0] + s[i + 1:]]

    left = [nodes]

    def counted(s):
        left[0] -= 1
        return propagate(s)

    found, complete = search_count([-1] * (w * h), counted, branch, cap=cap, nodes=nodes)
    return found, complete, nodes - left[0]


# ---------------------------------------------------------------- generator
def place_dominoes(rng, w, h, density=0.45):
    """Isolated dominoes (no two touch side to side) packed greedily: each step takes, among the free
    candidate dominoes, one that rules out the fewest others (random tie-break), until `density` of the
    cells are shaded or nothing fits. Dense packing is what makes the regions small and the answer unique."""
    nb = nbrs(w, h)
    target = max(2, int(w * h * density / 2))
    cand = sorted({tuple(sorted((i, j))) for i in range(w * h) for j in nb[i]})
    zone = {d: set(d) | {k for c in d for k in nb[c]} for d in cand}

    def clash(d, e):
        return bool(zone[d] & set(e))
    shaded, doms = [0] * (w * h), []
    while cand and len(doms) < target:
        cost = {d: sum(1 for e in cand if e != d and clash(d, e)) for d in cand}
        low = min(cost.values())
        d = rng.pick([d for d in cand if cost[d] == low])
        doms.append(d)
        for c in d:
            shaded[c] = 1
        cand = [e for e in cand if not clash(d, e)]
    return shaded, doms


def grow_regions(rng, w, h, sol, doms):
    """One patch per shaded cell grown by random frontier steps (small patches first), then touching
    patches merged in pairs, preferring a patch from another domino so dominoes straddle region walls.
    None when the pairing fails."""
    nb = nbrs(w, h)
    cells = [i for i in range(w * h) if sol[i]]
    reg = [-1] * (w * h)
    for r, i in enumerate(cells):
        reg[i] = r
    size = [1] * len(cells)
    left = w * h - len(cells)
    while left:
        frontier = collections.defaultdict(set)
        for i, v in enumerate(reg):
            if v < 0:
                for j in nb[i]:
                    if reg[j] >= 0:
                        frontier[reg[j]].add(i)
        cands = sorted(frontier)
        r = cands[rng.weighted([max(1, 8 - size[r]) for r in cands])]
        reg[rng.pick(sorted(frontier[r]))] = r
        size[r] += 1
        left -= 1
    partner = {}
    for a, b in doms:
        partner[reg[a]], partner[reg[b]] = reg[b], reg[a]
    k = len(cells)
    touch = [set() for _ in range(k)]
    for i in range(w * h):
        for j in nb[i]:
            if reg[i] != reg[j]:
                touch[reg[i]].add(reg[j])
    mate = [-1] * k
    for r in sorted(range(k), key=lambda r: (len(touch[r]), rng.below(1000))):
        if mate[r] != -1:
            continue
        opts = sorted(q for q in touch[r] if mate[q] == -1)
        cross = [q for q in opts if q != partner[r]]
        if not opts:
            continue
        q = rng.pick(cross) if cross else opts[0]
        mate[r], mate[q] = q, r

    def augment(r, seen, depth):
        """Alternating path from unmatched r: take a matched neighbour q, re-mate q's old mate."""
        for q in sorted(touch[r]):
            if q in seen:
                continue
            seen.add(q)
            m = mate[q]
            if m == -1 or (depth and augment(m, seen | {m}, depth - 1)):
                mate[r], mate[q] = q, r
                return True
        return False
    for r in range(k):
        if mate[r] == -1 and not augment(r, {r}, 8):
            return None
    ids = {}
    return [ids.setdefault(min(v, mate[v]), len(ids)) for v in reg]


def repair(rng, reg, sol, alt, w, h, tries=6, cap=24):
    """Try up to `tries` moves of an unshaded-in-the-answer cell (shaded only in `alt`, else next to one)
    into a side-neighbour region (old region kept connected); keep the one leaving the fewest solutions
    (counted up to `cap`). Returns (moved, nodes used)."""
    nb = nbrs(w, h)
    diff = [i for i in range(w * h) if alt[i] == 1 and sol[i] == 0]
    near = sorted({j for i in diff for j in nb[i] if sol[j] == 0} - set(diff))
    moves = []
    for i in rng.shuffle(diff) + rng.shuffle(near):
        own = reg[i]
        if not connected([j for j, r in enumerate(reg) if r == own and j != i], nb):
            continue
        for t in sorted({reg[j] for j in nb[i] if reg[j] != own}):
            moves.append((i, t))
        if len(moves) >= tries:
            break
    best, used = None, 0
    for i, t in moves[:tries]:
        old, reg[i] = reg[i], t
        found, complete, u = count_solutions(reg, w, h, cap=cap)
        reg[i] = old
        used += u
        score = len(found) if complete else cap + 1
        if best is None or score < best[0]:
            best = (score, i, t)
        if score == 1:
            break
    if best is None:
        return False, used
    reg[best[1]] = best[2]
    return True, used


def generate(seed, w=8, h=8, density=0.5, moves=40, regrows=6, layouts=4):
    if w < 4 or h < 4 or w > 16 or h > 16:
        raise ValueError("width and height must be 4..16")
    seed = str(seed)
    rng = Rng(seed, "norinori")
    total_moves, nodes, reg, unique, tries = 0, 0, None, False, 0
    for layout in range(layouts):
        key = (seed, "norinori-doms") if layout == 0 else (seed, "norinori-doms", layout)
        sol, doms = place_dominoes(Rng(*key), w, h, density)
        for regrow in range(regrows + 1):
            grow = (seed, "norinori-grow", regrow) if layout == 0 else (seed, "norinori-grow", layout, regrow)
            reg = grow_regions(Rng(*grow), w, h, sol, doms)
            if reg is None:
                continue
            tries += 1
            for _ in range(moves + 1):
                found, complete, used = count_solutions(reg, w, h)
                nodes += used
                if complete and len(found) == 1:
                    unique = True
                    break
                alt = next((f for f in found if f != sol), None)
                if alt is None:
                    break
                moved, used = repair(rng, reg, sol, alt, w, h)
                nodes += used
                if not moved:
                    break
                total_moves += 1
            if unique:
                break
        if unique:
            break
    p = {"seed": seed, "w": w, "h": h, "regions": reg, "solution": sol, "dominoes": doms,
         "repairs": total_moves, "regrows": tries - 1, "layouts": layout + 1, "nodes": nodes}
    p["region_count"] = len(set(reg))
    p["hash"] = hashlib.sha256(json.dumps([w, h, reg]).encode()).hexdigest()[:16]
    p["check"] = check(p)
    p["solve_nodes"], p["grade"] = grade(reg, w, h)
    return p


GRADES = ((50, "easy"), (180, "medium"))  # 8x8 seeds 1-30: thirds of the solve-node spread


def grade(reg, w, h):
    """Difficulty by search nodes a fresh solve needs to prove the answer unique (cap 2)."""
    _, _, used = count_solutions(reg, w, h)
    scale = used * 64 / (w * h)  # normalise to the 8x8 cut points
    return used, next((g for cut, g in GRADES if scale <= cut), "hard")


def check(p):
    """Re-derive the rules from the grids alone; returns a list of problems (empty = good)."""
    w, h, reg, sol = p["w"], p["h"], p["regions"], p["solution"]
    nb, probs = nbrs(w, h), []
    for k, cells in enumerate(regions_of(reg)):
        if not connected(cells, nb):
            probs.append("region %d not connected" % k)
        n = sum(sol[i] for i in cells)
        if n != 2:
            probs.append("region %d has %d shaded" % (k, n))
    for i in range(w * h):
        if sol[i] and sum(sol[j] for j in nb[i]) != 1:
            probs.append("cell %d,%d not in exactly one domino" % (i % w, i // w))
    found, complete, _ = count_solutions(reg, w, h)
    if not complete:
        probs.append("search ran out of nodes")
    elif len(found) != 1:
        probs.append("%d solutions" % len(found))
    elif found[0] != sol:
        probs.append("search answer differs from planted answer")
    return probs


# ---------------------------------------------------------------- text and png
LETTERS = string.ascii_uppercase + string.ascii_lowercase + string.digits


def text(p, solution=False):
    w, h = p["w"], p["h"]
    rows = []
    for y in range(h):
        rows.append(" ".join("#" if solution and p["solution"][y * w + x] else LETTERS[p["regions"][y * w + x] % 62]
                             for x in range(w)))
    return "\n".join(rows)


def parse(path):
    lines = [ln.split() if " " in ln.strip() else list(ln.strip())
             for ln in open(path, encoding="utf-8").read().splitlines() if ln.strip()]
    h, w = len(lines), len(lines[0])
    if any(len(r) != w for r in lines):
        raise ValueError("ragged grid")
    ids = {}
    reg = [ids.setdefault(c, len(ids)) for r in lines for c in r]
    return reg, w, h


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
    return img, W, H


def render_png(items, path, gap=10):
    """items: list of (puzzle, solution flag); laid out in rows of up to 4."""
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
    return {k: p[k] for k in ("seed", "w", "h", "region_count", "repairs", "regrows", "nodes", "solve_nodes", "grade", "hash", "check")} | {
        "shaded": sum(p["solution"])}


# ---------------------------------------------------------------- cli
def main(argv=None):
    ap = argparse.ArgumentParser(prog="norinori.py", description=__doc__.split("\n")[0])
    ap.add_argument("--version", action="version", version=VERSION)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("gen", "sheet", "range"):
        s = sub.add_parser(name)
        s.add_argument("--width", type=int, default=8)
        s.add_argument("--height", type=int, default=8)
        s.add_argument("--density", type=float, default=0.5, help="target share of shaded cells (packing caps it near 0.5)")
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
            reg, w, h = parse(a.file)
            found, complete, used = count_solutions(reg, w, h)
            print("solutions: %s%d (search nodes %d)" % ("" if complete else ">=", len(found), used))
            if found:
                print(text({"w": w, "h": h, "regions": reg, "solution": found[0]}, True))
            return 0 if complete and len(found) == 1 else 1
        if a.cmd == "gen":
            p = generate(a.seed, a.width, a.height, a.density)
            if a.png:
                render_png([(p, False), (p, True)] if a.solution else [(p, False)], a.png)
            if a.json:
                print(json.dumps(summary(p) | {"regions": p["regions"], "solution": p["solution"]}))
            else:
                print(text(p))
                if a.solution:
                    print()
                    print(text(p, True))
                s = summary(p)
                print("norinori %s: %dx%d, %d regions, %d shaded, repairs %d, regrows %d, search nodes %d, grade %s (%d)"
                      % (s["seed"], s["w"], s["h"], s["region_count"], s["shaded"], s["repairs"], s["regrows"],
                         s["nodes"], s["grade"], s["solve_nodes"]))
            print("check: " + ("ok" if not p["check"] else "; ".join(p["check"])), file=sys.stderr)
            return 1 if p["check"] else 0
        if a.cmd == "sheet":
            ps = [generate("%s-%d" % (a.seed, i), a.width, a.height, a.density) for i in range(1, a.count + 1)]
            render_png([(p, s) for p in ps for s in (False, True)], a.png)
            for p in ps:
                print("%-6s regions %2d repairs %3d regrows %2d %-6s %s" % (p["seed"], p["region_count"], p["repairs"],
                                                                     p["regrows"], p["grade"],
                                                                     "ok" if not p["check"] else "; ".join(p["check"])))
            return 1 if any(p["check"] for p in ps) else 0
        ps = [generate(str(sd), a.width, a.height, a.density) for sd in range(1, a.seeds + 1)]

        def p50(v):
            v = sorted(v)
            return v[len(v) // 2]
        out = {"seeds": a.seeds, "size": "%dx%d" % (a.width, a.height),
               "failed_checks": sum(bool(p["check"]) for p in ps), "distinct": len({p["hash"] for p in ps}),
               "regions_p50": p50([p["region_count"] for p in ps]), "repairs_p50": p50([p["repairs"] for p in ps]),
               "repairs_max": max(p["repairs"] for p in ps), "regrows_total": sum(p["regrows"] for p in ps),
               "nodes_p50": p50([p["nodes"] for p in ps]), "nodes_max": max(p["nodes"] for p in ps),
               "grades": {g: sum(p["grade"] == g for p in ps) for g in ("easy", "medium", "hard")}}
        print(json.dumps(out, indent=1))
        return 1 if out["failed_checks"] else 0
    except ValueError as e:
        ap.error(str(e))


if __name__ == "__main__":
    sys.exit(main())
