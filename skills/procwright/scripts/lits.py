#!/usr/bin/env python3
"""lits.py: LITS logic puzzles with exactly one solution, for procwright (standard library only).

Provenance: written clean-room for procwright (2026-12-20). LITS is a Nikoli pencil puzzle (rules
public). Built on norinori.py (grid helpers, region parsing, PNG drawing) and the same plant, grow,
method, except that the region walls are annealed (see Generation). No code taken.

Rules: the grid is cut into regions. Shade exactly four connected cells (a tetromino) in every
region so that all shaded cells form one connected group, no 2x2 block is fully shaded, and two
tetrominoes of the same shape (L, I, T or S, rotations and mirror images counting as the same) never
share an edge across a region wall.

Commands:
  gen     one puzzle (text; --png out.png, --solution to shade it, --json)
  sheet   a contact sheet of N puzzles with their solutions, seeds <seed>-1 .. <seed>-N
  range   stats over many seeds (check failures, moves, layouts, regions, search nodes, distinct)
  solve   count the solutions of your own puzzle (text file, one letter or digit per cell = region)

Generation: tetrominoes are planted one at a time, each touching the shaded group so far, never
closing a 2x2 block or touching a twin of its shape, until about `density` of the grid is shaded.
Each tetromino seeds one region; free cells join regions one at a time, always where they add the
fewest new tetromino placements. The solver tries every tetromino placement inside each region
(fewest choices first), filters the other regions' choices after each pick (twin shapes touching,
2x2 blocks) and prunes when the shaded cells can no longer join up. Then the walls move: one cell
at a time changes region (both regions stay connected with at least 4 cells), kept when the solution
count does not rise (3% of worse moves kept too, never a move to zero), until one answer is left;
that answer may differ from the planted one. After `steps` tries a new layout is planted. Hand
repairs that only moved answer-unshaded cells (the norinori method) stalled at dozens of answers.
The check re-derives every rule from the grids, then demands a search count of exactly one.
"""
import argparse, collections, hashlib, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pcg import Rng  # noqa: E402
from norinori import nbrs, regions_of, connected, parse, render_png, LETTERS  # noqa: E402

VERSION = "0.1.0"
NODES = 40000


# ---------------------------------------------------------------- tetrominoes
def _norm(cells):
    mx, my = min(x for x, _ in cells), min(y for _, y in cells)
    return tuple(sorted((x - mx, y - my) for x, y in cells))


def _syms(cells):
    out = []
    for fx in (1, -1):
        for sw in (False, True):
            for fy in (1, -1):
                out.append(_norm([((y if sw else x) * fx, (x if sw else y) * fy) for x, y in cells]))
    return out


BASE = {"L": [(0, 0), (0, 1), (0, 2), (1, 2)], "I": [(0, 0), (0, 1), (0, 2), (0, 3)],
        "T": [(0, 0), (1, 0), (2, 0), (1, 1)], "S": [(1, 0), (2, 0), (0, 1), (1, 1)]}
FIXED = sorted({(f, k) for k, c in BASE.items() for f in _syms(c)})  # 18 fixed shapes (no O)


def placements(w, h, allowed=None):
    """Every tetromino on the grid as (cells tuple, shape letter), optionally only inside `allowed`."""
    out = []
    for f, k in FIXED:
        fw, fh = max(x for x, _ in f) + 1, max(y for _, y in f) + 1
        for oy in range(h - fh + 1):
            for ox in range(w - fw + 1):
                cells = tuple(sorted((oy + y) * w + ox + x for x, y in f))
                if allowed is None or all(c in allowed for c in cells):
                    out.append((cells, k))
    return out


def shape_of(cells, w):
    f = _norm([(c % w, c // w) for c in cells])
    for k, c in BASE.items():
        if f in _syms(c):
            return k
    return None


def blocks_with(c, w, h):
    x, y = c % w, c // w
    for bx in (x - 1, x):
        for by in (y - 1, y):
            if 0 <= bx < w - 1 and 0 <= by < h - 1:
                yield (by * w + bx, by * w + bx + 1, (by + 1) * w + bx, (by + 1) * w + bx + 1)


def closes_block(cells, shaded, w, h):
    s = set(shaded) | set(cells)
    return any(all(b in s for b in blk) for c in cells for blk in blocks_with(c, w, h))


def touches(a, b, nb):
    sb = set(b)
    return any(j in sb for i in a for j in nb[i])


# ---------------------------------------------------------------- solver
def count_solutions(reg, w, h, cap=2, nodes=NODES):
    """(solutions as lists of 0/1 up to cap, complete, nodes used)."""
    nb = nbrs(w, h)
    regs = regions_of(reg)

    def prep(p):
        cs = frozenset(p[0])
        halo = frozenset(j for i in p[0] for j in nb[i]) - cs
        blks = {b for c in p[0] for b in blocks_with(c, w, h)}
        # each 2x2 block this piece touches, as the cells it still needs from others
        need = [frozenset(b) - cs for b in blks]
        return (p[0], p[1], cs, halo, need)
    doms = [[prep(p) for p in placements(w, h, set(cells))] for cells in regs]
    found, left = [], [nodes]

    def rec(assign, shaded, doms):
        if len(found) >= cap or left[0] <= 0:
            return
        left[0] -= 1
        free = [r for r in range(len(regs)) if r not in assign]
        if not free:
            if connected(shaded, nb):
                s = [0] * (w * h)
                for c in shaded:
                    s[c] = 1
                found.append(s)
            return
        r = min(free, key=lambda q: (len(doms[q]), q))
        for p in doms[r]:
            sh2 = shaded | p[2]
            d2, dead, possible = list(doms), False, set(sh2)
            for q in free:
                if q == r:
                    continue
                keep = [o for o in doms[q] if not (o[1] == p[1] and o[3] & p[2])
                        and not any(n <= sh2 for n in o[4])]
                if not keep:
                    dead = True
                    break
                d2[q] = keep
                for o in keep:
                    possible |= o[2]
            if dead:
                continue
            comp = _component(next(iter(sh2)), possible, nb)
            if not sh2 <= comp:
                continue
            a2 = dict(assign)
            a2[r] = p
            rec(a2, sh2, d2)
            if len(found) >= cap or left[0] <= 0:
                return

    if any(not d for d in doms):
        return [], True, 0
    rec({}, frozenset(), doms)
    return found, left[0] > 0, nodes - left[0]


def _component(start, cells, nb):
    seen, stack = {start}, [start]
    while stack:
        for j in nb[stack.pop()]:
            if j in cells and j not in seen:
                seen.add(j)
                stack.append(j)
    return seen


# ---------------------------------------------------------------- generator
def plant(rng, w, h, density):
    """Tetrominoes added one at a time touching the group, no 2x2 block, no twin shapes touching."""
    nb = nbrs(w, h)
    allp = placements(w, h)
    target = max(2, round(w * h * density / 4))
    shaded, tets = [], []
    first = rng.pick(allp)
    tets.append(first)
    shaded.extend(first[0])
    while len(tets) < target:
        ss = set(shaded)
        cands = []
        for p in allp:
            if ss & set(p[0]):
                continue
            contact = sum(1 for i in p[0] for j in nb[i] if j in ss)
            if not contact or contact > 3 or closes_block(p[0], shaded, w, h):
                continue
            if any(t[1] == p[1] and touches(p[0], t[0], nb) for t in tets):
                continue
            cands.append(p)
        if not cands:
            break
        p = rng.pick(cands)
        tets.append(p)
        shaded.extend(p[0])
    sol = [0] * (w * h)
    for c in shaded:
        sol[c] = 1
    return sol, tets


def grow_regions(rng, w, h, tets):
    """Each tetromino seeds a region; free cells join one at a time, always the (cell, region) pair that
    adds the fewest new tetromino placements to that region (random tie-break), so regions stay tight."""
    nb = nbrs(w, h)
    reg = [-1] * (w * h)
    for r, t in enumerate(tets):
        for c in t[0]:
            reg[c] = r
    through = collections.defaultdict(list)
    for p in placements(w, h):
        for c in p[0]:
            through[c].append(p[0])

    def gain(c, r):
        return sum(1 for cells in through[c] if all(reg[k] == r or k == c for k in cells))
    while -1 in reg:
        best, opts = None, []
        for i, v in enumerate(reg):
            if v >= 0:
                continue
            for r in sorted({reg[j] for j in nb[i] if reg[j] >= 0}):
                g = gain(i, r)
                if best is None or g < best:
                    best, opts = g, [(i, r)]
                elif g == best:
                    opts.append((i, r))
        i, r = rng.pick(opts)
        reg[i] = r
    return reg


def anneal(rng, reg, w, h, steps, warm=3):
    """Move single cells between side-neighbour regions (both kept connected, at least 4 cells), keeping a
    move when the solution count (capped at 100) does not rise, and `warm` percent of the time anyway;
    never a move to zero solutions. Returns (unique, moves kept, steps, nodes used)."""
    nb = nbrs(w, h)
    found, complete, nodes = count_solutions(reg, w, h, cap=100, nodes=4000)
    cur = len(found) if complete else 101
    kept = step = 0
    while cur != 1 and step < steps:
        step += 1
        i = rng.below(w * h)
        own = reg[i]
        ts = sorted({reg[j] for j in nb[i] if reg[j] != own})
        rest = [j for j, r in enumerate(reg) if r == own and j != i]
        if not ts or len(rest) < 4 or not connected(rest, nb):
            continue
        reg[i] = rng.pick(ts)
        found, complete, used = count_solutions(reg, w, h, cap=100, nodes=4000)
        nodes += used
        s = len(found) if complete else 101
        if s > 0 and (s <= cur or rng.below(100) < warm):
            cur, kept = s, kept + 1
        else:
            reg[i] = own
    return cur == 1, kept, step, nodes


def generate(seed, w=8, h=8, density=0.55, steps=1500, layouts=8):
    if w < 4 or h < 4 or w > 16 or h > 16:
        raise ValueError("width and height must be 4..16")
    seed = str(seed)
    nodes = kept = 0
    for layout in range(layouts):
        sol, tets = plant(Rng(seed, "lits-plant", layout), w, h, density)
        reg = grow_regions(Rng(seed, "lits-grow", layout), w, h, tets)
        unique, k, _, used = anneal(Rng(seed, "lits-anneal", layout), reg, w, h, steps)
        nodes, kept = nodes + used, kept + k
        if unique:
            break
    found, complete, used = count_solutions(reg, w, h, cap=2, nodes=NODES * 5)
    nodes += used
    if complete and len(found) == 1:
        sol = found[0]  # the moves may have settled on another shading than the planted one
    tets = []
    for cells in regions_of(reg):
        on = [i for i in cells if sol[i]]
        tets.append({"cells": on, "shape": shape_of(on, w) if len(on) == 4 else None})
    p = {"seed": seed, "w": w, "h": h, "regions": reg, "solution": sol, "tetrominoes": tets,
         "moves": kept, "layouts": layout + 1, "nodes": nodes}
    p["region_count"] = len(set(reg))
    p["shapes"] = "".join(sorted(t["shape"] or "?" for t in tets))
    p["hash"] = hashlib.sha256(json.dumps([w, h, reg]).encode()).hexdigest()[:16]
    p["check"] = check(p)
    return p


def check(p):
    """Re-derive the rules from the grids alone; returns a list of problems (empty = good)."""
    w, h, reg, sol = p["w"], p["h"], p["regions"], p["solution"]
    nb, probs = nbrs(w, h), []
    tets = []
    for k, cells in enumerate(regions_of(reg)):
        if not connected(cells, nb):
            probs.append("region %d not connected" % k)
        on = [i for i in cells if sol[i]]
        if len(on) != 4 or not connected(on, nb) or shape_of(on, w) is None:
            probs.append("region %d does not hold one L, I, T or S tetromino" % k)
        else:
            tets.append((on, shape_of(on, w)))
    shaded = [i for i in range(w * h) if sol[i]]
    if not connected(shaded, nb):
        probs.append("shaded cells not connected")
    if any(all(sol[b] for b in blk) for c in shaded for blk in blocks_with(c, w, h)):
        probs.append("a 2x2 block is shaded")
    for a in range(len(tets)):
        for b in range(a + 1, len(tets)):
            if tets[a][1] == tets[b][1] and touches(tets[a][0], tets[b][0], nb):
                probs.append("two %s tetrominoes touch" % tets[a][1])
    found, complete, _ = count_solutions(reg, w, h, cap=2, nodes=NODES * 5)
    if not complete:
        probs.append("search ran out of nodes")
    elif len(found) != 1:
        probs.append("%d solutions" % len(found))
    elif found[0] != sol:
        probs.append("search answer differs from planted answer")
    return probs


def text(p, solution=False):
    w, h = p["w"], p["h"]
    return "\n".join(" ".join("#" if solution and p["solution"][y * w + x] else LETTERS[p["regions"][y * w + x] % 62]
                              for x in range(w)) for y in range(h))


def summary(p):
    return {k: p[k] for k in ("seed", "w", "h", "region_count", "shapes", "moves", "layouts", "nodes", "hash",
                              "check")}


# ---------------------------------------------------------------- cli
def main(argv=None):
    ap = argparse.ArgumentParser(prog="lits.py", description=__doc__.split("\n")[0])
    ap.add_argument("--version", action="version", version=VERSION)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("gen", "sheet", "range"):
        s = sub.add_parser(name)
        s.add_argument("--width", type=int, default=8)
        s.add_argument("--height", type=int, default=8)
        s.add_argument("--density", type=float, default=0.55, help="target share of shaded cells")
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
                print("lits %s: %dx%d, %d regions (%s), moves %d, layouts %d, search nodes %d"
                      % (s["seed"], s["w"], s["h"], s["region_count"], s["shapes"], s["moves"], s["layouts"],
                         s["nodes"]))
            print("check: " + ("ok" if not p["check"] else "; ".join(p["check"])), file=sys.stderr)
            return 1 if p["check"] else 0
        if a.cmd == "sheet":
            ps = [generate("%s-%d" % (a.seed, i), a.width, a.height, a.density) for i in range(1, a.count + 1)]
            render_png([(p, s) for p in ps for s in (False, True)], a.png)
            for p in ps:
                print("%-6s regions %2d moves %3d layouts %2d %s" % (p["seed"], p["region_count"], p["moves"],
                                                                    p["layouts"],
                                                                     "ok" if not p["check"] else "; ".join(p["check"])))
            return 1 if any(p["check"] for p in ps) else 0
        ps = [generate(str(sd), a.width, a.height, a.density) for sd in range(1, a.seeds + 1)]

        def p50(v):
            v = sorted(v)
            return v[len(v) // 2]
        out = {"seeds": a.seeds, "size": "%dx%d" % (a.width, a.height),
               "failed_checks": sum(bool(p["check"]) for p in ps), "distinct": len({p["hash"] for p in ps}),
               "regions_p50": p50([p["region_count"] for p in ps]), "moves_p50": p50([p["moves"] for p in ps]),
               "moves_max": max(p["moves"] for p in ps), "layouts_max": max(p["layouts"] for p in ps),
               "nodes_p50": p50([p["nodes"] for p in ps]), "nodes_max": max(p["nodes"] for p in ps)}
        print(json.dumps(out, indent=1))
        return 1 if out["failed_checks"] else 0
    except ValueError as e:
        ap.error(str(e))


if __name__ == "__main__":
    sys.exit(main())
