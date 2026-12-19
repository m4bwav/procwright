"""Render the README banner with pcg.py itself: warped fBm terrain, eroded, with a hillshade.

python .github/images/banner.py  ->  .github/images/banner.png (1536x640), seed "procwright-banner".
The committed banner.jpg is that PNG saved with Pillow at quality 88; the social preview is its centre 1280x640 crop, uploaded in Settings.
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "skills", "procwright", "scripts"))
import pcg  # noqa: E402

W, H, S = 768, 320, 2          # computed at half size, written at 2x
SEED = "procwright-banner"


def height(i, j):
    x, y = i * 0.0022, j * 0.0022
    wx = pcg.fbm(pcg.simplex, pcg.seed_int(SEED, "wx"), x, y, 3)
    wy = pcg.fbm(pcg.simplex, pcg.seed_int(SEED, "wy"), x + 5.2, y + 1.3, 3)
    return pcg.fbm(pcg.simplex, SEED, x + 0.7 * wx, y + 0.7 * wy, 7)


hm = [[height(i, j) for i in range(W)] for j in range(H)]
lo = min(min(r) for r in hm)
hi = max(max(r) for r in hm)
hm = [[(v - lo) / (hi - lo) for v in r] for r in hm]
pcg.erode(hm, SEED, 60000)

STOPS = [(0.00, (18, 32, 64)), (0.38, (34, 74, 120)), (0.42, (196, 182, 140)), (0.50, (92, 138, 74)),
         (0.66, (54, 96, 58)), (0.80, (120, 110, 96)), (0.92, (236, 236, 240)), (1.01, (255, 255, 255))]


def colour(v):
    for (a, ca), (b, cb) in zip(STOPS, STOPS[1:]):
        if v <= b:
            t = (v - a) / (b - a)
            return [ca[k] + (cb[k] - ca[k]) * t for k in range(3)]
    return list(STOPS[-1][1])


rows = []
for j in range(H):
    line = bytearray()
    for i in range(W):
        v = hm[j][i]
        c = colour(v)
        if v > 0.38:
            dx = hm[j][min(i + 1, W - 1)] - hm[j][max(i - 1, 0)]
            dy = hm[min(j + 1, H - 1)][i] - hm[max(j - 1, 0)][i]
            shade = max(0.7, min(1.2, 1.0 + (dy - dx) * 7))
            c = [min(255, ch * shade) for ch in c]
        px = bytes(int(ch) for ch in c)
        line += px * S
    rows += [bytes(line)] * S
pcg.write_png(os.path.join(HERE, "banner.png"), W * S, H * S, rows, rgb=True)
print("banner.png", W * S, H * S)
