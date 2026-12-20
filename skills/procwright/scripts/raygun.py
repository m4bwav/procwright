#!/usr/bin/env python3
"""raygun.py: procedural ray guns from typed parts for procwright (standard library only).

Provenance: written clean-room for procwright (2026-12-20), after r/proceduralgeneration
post 1yik5f8 (modular sci-fi weapon generator). Assembly reuses pcg.creature(): a root
body offers typed sockets (barrel, grip, core, sight, mod; barrels offer an emitter and
mirrored fins), every socket gets a part that fits it, tag clashes never meet, cost stays
under the budget. Each part adds base stats; each stat is rolled per part (+-RANGE %)
from its own seeded stream, the roll quality sets the rarity, and the strongest stat
names the gun. No code taken.

Commands:
  gen     one gun: part tree, rolled stats, rarity and name (--json, --png out.png)
  sheet   a contact sheet of N guns side by side with stat bars (--png)
  range   stats over many seeds (rarity mix, mean stats, distinct shapes, check failures)
Every gen run checks its own gun (sockets filled, fits, mirrored fins equal, budget,
clashes, a grip and an emitter present, stats inside their bounds) and says so.
"""
import argparse, collections, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pcg import Rng, creature, creature_stats, write_png  # noqa: E402

VERSION = "0.2.0"
STATS = ["damage", "rate", "range", "heat", "mass"]
ROLL = 15  # each part's stat contribution is rolled within +-ROLL %
RARITY = [(0.0, "common"), (0.35, "uncommon"), (0.6, "rare"), (0.8, "epic"), (0.93, "legendary")]
RARITY_NAMES = [n for _, n in RARITY]
SUFFIX = {"damage": "of Embers", "rate": "of Haste", "range": "of Reach", "heat": "of Frost", "mass": "of the Feather"}
PREFIX = {"damage": "Searing", "rate": "Rapid", "range": "Longshot", "heat": "Cool-running", "mass": "Featherweight"}

# s = base stats (damage, rate, range, heat, mass); higher heat and mass are worse.
PARTS = {
    "clash": [["plasma", "cryo"], ["compact", "heavy"]],
    "parts": {
        "body_pistol": {"root": True, "cost": 2, "tags": ["compact"], "s": [2, 4, 1, 1, 2], "len": 16, "ht": 9,
                        "sockets": [{"type": "barrel"}, {"type": "grip"}, {"type": "core"}, {"type": "sight"}]},
        "body_rifle": {"root": True, "cost": 3, "s": [3, 3, 4, 2, 4], "len": 26, "ht": 9,
                       "sockets": [{"type": "barrel"}, {"type": "grip"}, {"type": "core"}, {"type": "sight"},
                                   {"type": "mod"}]},
        "body_cannon": {"root": True, "cost": 3, "tags": ["heavy"], "s": [6, 1, 3, 4, 7], "len": 24, "ht": 14,
                        "sockets": [{"type": "barrel"}, {"type": "grip"}, {"type": "core"}, {"type": "mod"}]},
        "barrel_short": {"fits": ["barrel"], "cost": 1, "s": [1, 2, 1, 1, 1], "len": 8,
                         "sockets": [{"type": "emitter"}]},
        "barrel_long": {"fits": ["barrel"], "cost": 2, "s": [1, 0, 5, 1, 2], "len": 22,
                        "sockets": [{"type": "emitter"}, {"type": "fin", "mirror": True}]},
        "barrel_coil": {"fits": ["barrel"], "cost": 2, "tags": ["plasma"], "s": [3, 1, 3, 3, 2], "len": 16,
                        "sockets": [{"type": "emitter"}, {"type": "fin", "mirror": True}]},
        "barrel_twin": {"fits": ["barrel"], "cost": 2, "s": [2, 4, 2, 2, 3], "len": 14,
                        "sockets": [{"type": "emitter"}]},
        "emitter_lens": {"fits": ["emitter"], "cost": 1, "s": [1, 1, 2, 0, 0]},
        "emitter_ring": {"fits": ["emitter"], "cost": 1, "tags": ["plasma"], "s": [3, 0, 1, 2, 1]},
        "emitter_cryo": {"fits": ["emitter"], "cost": 1, "tags": ["cryo"], "s": [2, 1, 1, -2, 1]},
        "emitter_prong": {"fits": ["emitter"], "cost": 1, "s": [2, 2, 0, 1, 0]},
        "grip_plain": {"fits": ["grip"], "cost": 0, "s": [0, 0, 0, 0, 1], "weight": 14},
        "grip_ergo": {"fits": ["grip"], "cost": 1, "tags": ["compact"], "s": [0, 1, 1, 0, 1]},
        "grip_stock": {"fits": ["grip"], "cost": 1, "tags": ["heavy"], "s": [0, 0, 2, 0, 3]},
        "core_cell": {"fits": ["core"], "cost": 1, "s": [1, 1, 0, 1, 1], "weight": 14},
        "core_plasma": {"fits": ["core"], "cost": 2, "tags": ["plasma"], "s": [3, 1, 0, 3, 2]},
        "core_cryo": {"fits": ["core"], "cost": 2, "tags": ["cryo"], "s": [1, 2, 0, -3, 2]},
        "sight_scope": {"fits": ["sight"], "cost": 1, "s": [0, 0, 3, 0, 1]},
        "sight_dot": {"fits": ["sight"], "cost": 1, "s": [0, 1, 1, 0, 0]},
        "sight_none": {"fits": ["sight"], "cost": 0, "s": [0, 0, 0, 0, 0], "weight": 8},
        "mod_vents": {"fits": ["mod"], "cost": 1, "s": [0, 1, 0, -2, 1]},
        "mod_capacitor": {"fits": ["mod"], "cost": 1, "s": [2, -1, 0, 1, 1]},
        "mod_none": {"fits": ["mod"], "cost": 0, "s": [0, 0, 0, 0, 0], "weight": 8},
        "fin_blade": {"fits": ["fin"], "cost": 0, "s": [0, 0, 0, -1, 1]},
        "fin_spike": {"fits": ["fin"], "cost": 0, "s": [1, 0, 0, 0, 1]},
    }}
REQUIRED = ["grip", "emitter"]


def _bounds(lib):
    """Lowest and highest possible total per stat: every part at +-ROLL % (a loose but sure bound)."""
    lo = [0.0] * len(STATS)
    hi = [0.0] * len(STATS)
    for p in lib["parts"].values():
        for i, v in enumerate(p.get("s", [0] * len(STATS))):
            lo[i] += min(0, v) * 2 * (1 + ROLL / 100.0)
            hi[i] += max(0, v) * 2 * (1 + ROLL / 100.0)
    return lo, hi


def generate(seed, lib=None, budget=12):
    """One gun: the creature tree of parts, rolled stats, rarity, name."""
    lib = lib or PARTS
    c = creature(seed, lib, budget, depth=4, cap_chance=0)
    parts = lib["parts"]
    total = [0.0] * len(STATS)
    rolls = []
    for n in c["nodes"]:
        r = Rng(seed, "raygun-roll", n["id"])
        q = [r.range(-ROLL, ROLL) for _ in STATS]
        n["roll"] = q
        rolls += [x for x, v in zip(q, parts[n["part"]].get("s", [])) if v]
        for i, v in enumerate(parts[n["part"]].get("s", [0] * len(STATS))):
            total[i] += v * (1 + q[i] / 100.0)
    stats = {k: round(v, 2) for k, v in zip(STATS, total)}
    # quality: mean roll mapped to 0..1, good rolls count with their sign (higher heat/mass rolls are bad)
    signed = []
    for n in c["nodes"]:
        for i, v in enumerate(parts[n["part"]].get("s", [0] * len(STATS))):
            if v:
                good = n["roll"][i] if (STATS[i] in ("heat", "mass")) == (v < 0) else -n["roll"][i]
                signed.append(good)
    quality = (sum(signed) / len(signed) / ROLL + 1) / 2 if signed else 0.5
    quality = max(0.0, min(1.0, 0.5 + (quality - 0.5) * 3))  # stretch: means of many rolls bunch near 0.5
    rarity = [name for t, name in RARITY if quality >= t][-1]
    score = {k: stats[k] for k in ("damage", "rate", "range")}
    score["heat"], score["mass"] = -stats["heat"], -stats["mass"]
    best = max(STATS, key=lambda k: (score[k], -STATS.index(k)))
    second = max((k for k in STATS if k != best), key=lambda k: (score[k], -STATS.index(k)))
    noun = {"body_pistol": "Blaster", "body_rifle": "Ray Rifle", "body_cannon": "Beam Cannon"}[c["nodes"][0]["part"]]
    gun = dict(c, stats=stats, quality=round(quality, 3), rarity=rarity, name="%s %s" % (PREFIX[best], noun))
    if RARITY_NAMES.index(rarity) >= RARITY_NAMES.index("rare"):  # rare and up earn a suffix affix
        gun["name"] += " " + SUFFIX[second]
    gun["check"] = check(gun, lib)
    return gun


def check(gun, lib=None):
    """Problems as strings; [] means the gun is whole and its stats are in bounds."""
    lib = lib or PARTS
    st = creature_stats(gun, lib)
    out = []
    for k in ("open_sockets", "bad_fit", "asymmetric", "over_budget", "clashes"):
        if st[k]:
            out.append("%s=%d" % (k, st[k]))
    fits = collections.Counter(t for n in gun["nodes"] for t in lib["parts"][n["part"]].get("fits", []))
    for t in REQUIRED:
        if not fits[t]:
            out.append("no %s" % t)
    lo, hi = _bounds(lib)
    for i, k in enumerate(STATS):
        if not lo[i] - 1e-9 <= gun["stats"][k] <= hi[i] + 1e-9:
            out.append("%s out of bounds" % k)
    for n in gun["nodes"]:
        if any(abs(x) > ROLL for x in n.get("roll", [])):
            out.append("roll out of range on node %d" % n["id"])
    return out


def text(gun):
    kids = collections.defaultdict(list)
    for n in gun["nodes"]:
        kids[n["parent"]].append(n)
    lines = ["%s [%s]" % (gun["name"], gun["rarity"])]

    def walk(n, d):
        side = "" if n["side"] == "C" else " (%s)" % n["side"]
        lines.append("  " * d + n["part"] + side)
        for k in kids[n["id"]]:
            walk(k, d + 1)
    walk(gun["nodes"][0], 1)
    lines.append("  ".join("%s %.1f" % (k, gun["stats"][k]) for k in STATS))
    return "\n".join(lines)


# ---------------------------------------------------------------- rendering
RAR_COL = {"common": (170, 170, 170), "uncommon": (90, 200, 90), "rare": (70, 140, 255),
           "epic": (190, 90, 240), "legendary": (255, 170, 40)}
GLOW = {"plasma": (255, 90, 200), "cryo": (110, 230, 255), None: (120, 255, 140)}
STAT_COL = [(240, 80, 60), (250, 200, 60), (80, 180, 250), (250, 130, 40), (160, 160, 170)]
CW, CH = 120, 86  # cell size in pixels before scaling


def _draw_gun(img, gun, ox, oy, lib):
    parts = lib["parts"]
    W = len(img[0]) // 3
    H = len(img)

    def rect(x0, y0, x1, y1, col):
        for y in range(max(0, oy + y0), min(H, oy + y1)):
            row = img[y]
            for x in range(max(0, ox + x0), min(W, ox + x1)):
                row[3 * x:3 * x + 3] = col
    nodes = gun["nodes"]
    by_fit = {}
    for n in nodes:
        for t in parts[n["part"]].get("fits", []):
            by_fit.setdefault(t, []).append(n["part"])
    tags = set(gun["tags"])
    glow = GLOW["plasma" if "plasma" in tags else "cryo" if "cryo" in tags else None]
    body = parts[nodes[0]["part"]]
    metal = (120, 128, 140)
    dark = (70, 76, 88)
    bx0, by0 = 18, 30
    bx1, by1 = bx0 + body["len"] * 2, by0 + body["ht"] * 2
    rect(bx0, by0, bx1, by1, metal)
    rect(bx0, by1 - 3, bx1, by1, dark)
    # grip under the back of the body
    g = by_fit.get("grip", ["grip_plain"])[0]
    if g == "grip_stock":
        rect(bx0 - 16, by0 + 4, bx0, by1, dark)
        rect(bx0 + 4, by1, bx0 + 14, by1 + 16, dark)
    else:
        rect(bx0 + 4, by1, bx0 + 14, by1 + 18, dark)
        if g == "grip_ergo":
            rect(bx0 + 14, by1 + 4, bx0 + 17, by1 + 14, dark)
    # core: a glowing window on the body
    if "core" in by_fit:
        rect(bx0 + 6, by0 + 4, bx0 + 18, by0 + 10, glow)
    # sight on top
    s = by_fit.get("sight", ["sight_none"])[0]
    if s == "sight_scope":
        rect(bx0 + 8, by0 - 8, bx1 - 6, by0 - 2, dark)
        rect(bx1 - 8, by0 - 9, bx1 - 5, by0 - 1, (200, 220, 255))
    elif s == "sight_dot":
        rect(bx1 - 12, by0 - 5, bx1 - 4, by0, dark)
        rect(bx1 - 9, by0 - 4, bx1 - 7, by0 - 2, (255, 50, 50))
    m = by_fit.get("mod", ["mod_none"])[0]
    if m == "mod_vents":
        for i in range(3):
            rect(bx1 - 24 + 6 * i, by0 + 6, bx1 - 21 + 6 * i, by1 - 5, dark)
    elif m == "mod_capacitor":
        rect(bx0 + 22, by1, bx0 + 34, by1 + 6, (200, 180, 60))
    # barrel from the body front
    b = by_fit.get("barrel", ["barrel_short"])[0]
    blen = parts[b]["len"] * 2
    cy = by0 + (by1 - by0) // 2
    x0, x1 = bx1, bx1 + blen
    if b == "barrel_twin":
        rect(x0, cy - 6, x1, cy - 2, metal)
        rect(x0, cy + 2, x1, cy + 6, metal)
    else:
        rect(x0, cy - 3, x1, cy + 3, metal)
    if b == "barrel_coil":
        for x in range(x0 + 2, x1 - 2, 5):
            rect(x, cy - 5, x + 2, cy + 5, glow)
    fins = by_fit.get("fin", [])
    if fins:
        tall = 7 if fins[0] == "fin_blade" else 10
        for x in (x0 + 4, x0 + blen // 2):
            rect(x, cy - 3 - tall, x + 3, cy - 3, dark)
            rect(x, cy + 3, x + 3, cy + 3 + tall, dark)
    # emitter at the tip
    e = by_fit.get("emitter", ["emitter_lens"])[0]
    if e == "emitter_ring":
        rect(x1, cy - 8, x1 + 4, cy + 8, glow)
    elif e == "emitter_prong":
        rect(x1, cy - 6, x1 + 8, cy - 4, metal)
        rect(x1, cy + 4, x1 + 8, cy + 6, metal)
        rect(x1 + 2, cy - 1, x1 + 6, cy + 1, glow)
    elif e == "emitter_cryo":
        rect(x1, cy - 5, x1 + 5, cy + 5, (110, 230, 255))
        rect(x1 + 5, cy - 2, x1 + 8, cy + 2, (220, 250, 255))
    else:
        rect(x1, cy - 4, x1 + 3, cy + 4, (200, 220, 255))
    # rarity strip and stat bars along the bottom of the cell
    rect(2, 2, CW - 2, 5, RAR_COL[gun["rarity"]])
    lo, hi = _bounds(lib)
    for i, k in enumerate(STATS):
        frac = (gun["stats"][k] - lo[i]) / (hi[i] - lo[i]) if hi[i] > lo[i] else 0
        w = max(1, int(round(frac * (CW - 8) * 2.5)))  # typical totals use the first 40 % of the bound
        rect(4, CH - 14 + 2 * i, 4 + min(w, CW - 8), CH - 13 + 2 * i, STAT_COL[i])


def render_png(guns, path, cols=4, scale=2, lib=None):
    lib = lib or PARTS
    rows = (len(guns) + cols - 1) // cols
    W, H = CW * cols, CH * rows
    img = [bytearray([24, 26, 34] * W) for _ in range(H)]
    for i, g in enumerate(guns):
        _draw_gun(img, g, CW * (i % cols), CH * (i // cols), lib)
    if scale > 1:
        big = []
        for row in img:
            r2 = bytearray()
            for x in range(W):
                r2 += row[3 * x:3 * x + 3] * scale
            big += [bytearray(r2) for _ in range(scale)]
        img, W, H = big, W * scale, H * scale
    write_png(path, W, H, img, rgb=True)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="raygun.py", description=__doc__.split("\n")[0])
    ap.add_argument("--version", action="version", version=VERSION)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("gen", "sheet", "range"):
        s = sub.add_parser(name)
        s.add_argument("--budget", type=int, default=12, help="part cost budget")
        s.add_argument("--parts", help="part library JSON (same shape as PARTS; parts may carry s, len, ht)")
        if name == "gen":
            s.add_argument("--seed", default="1")
            s.add_argument("--json", action="store_true")
            s.add_argument("--png")
        elif name == "sheet":
            s.add_argument("--seed", default="1", help="guns use seeds <seed>-1 .. <seed>-N")
            s.add_argument("--count", type=int, default=8)
            s.add_argument("--png", required=True)
        else:
            s.add_argument("--seeds", type=int, default=200)
    a = ap.parse_args(argv)
    lib = None
    if a.parts:
        with open(a.parts, encoding="utf-8") as f:
            lib = json.load(f)
    try:
        if a.cmd == "gen":
            g = generate(a.seed, lib, a.budget)
            if a.png:
                render_png([g], a.png, cols=1, lib=lib)
            print(json.dumps(g) if a.json else text(g))
            print("check: " + ("ok" if not g["check"] else "; ".join(g["check"])), file=sys.stderr)
            return 1 if g["check"] else 0
        if a.cmd == "sheet":
            guns = [generate("%s-%d" % (a.seed, i), lib, a.budget) for i in range(1, a.count + 1)]
            render_png(guns, a.png, lib=lib)
            for g in guns:
                print("%-32s %-10s %s" % (g["name"], g["rarity"], " ".join("%.1f" % g["stats"][k] for k in STATS)))
            return 1 if any(g["check"] for g in guns) else 0
        guns = [generate(str(sd), lib, a.budget) for sd in range(1, a.seeds + 1)]
        shapes = {json.dumps([(n["part"], n["parent"]) for n in g["nodes"]]) for g in guns}
        out = {"seeds": a.seeds, "failed_checks": sum(bool(g["check"]) for g in guns),
               "distinct_shapes": len(shapes),
               "rarity": dict(collections.Counter(g["rarity"] for g in guns).most_common()),
               "names": len({g["name"] for g in guns}),
               "mean": {k: round(sum(g["stats"][k] for g in guns) / len(guns), 2) for k in STATS}}
        print(json.dumps(out, indent=1))
        return 1 if out["failed_checks"] else 0
    except ValueError as e:
        ap.error(str(e))


if __name__ == "__main__":
    sys.exit(main())
