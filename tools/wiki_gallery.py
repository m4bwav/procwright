#!/usr/bin/env python3
"""Render the wiki Gallery images from pcg.py output.

Usage: python tools/wiki_gallery.py <wiki-clone>/images [--only NAME ...]

Every image is a pcg.py run with a fixed seed, so a rerun on the same version
gives the same files. Add a generator by adding one entry to JOBS: the name
(used as images/<name>.<ext>) and the pcg.py arguments ({out} is the path).
"""
import argparse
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
    ("noise-warp", "png", ["noise", "--seed", "7", "--octaves", "5", "--warp", "40", "--out", "{out}"]),
    ("erode", "png", ["erode", "--seed", "3", "--out", "{out}"]),
    ("voronoi", "png", ["voronoi", "--seed", "5", "--out", "{out}"]),
    ("lsys", "svg", ["lsys", "--axiom", "X", "--rules", '{"X":"F+[[X]-X]-F[-FX]+X","F":"FF"}',
                     "-n", "5", "--angle", "25", "--svg", "{out}"]),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir")
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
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
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
