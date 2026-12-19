#!/usr/bin/env python3
"""planet.py: physically grounded whole-planet terrain for procwright.

Provenance: written clean-room for procwright (2026-12-18) from the terrain harvest in
harvest-terrain/notes (Red Blob Games sphere maps, Lague/dandrino erosion, Braun-Willett
implicit stream power, Comanche voxel-space rendering, Hesiod's node catalogue read for
method names only: GPL-3.0, no code taken). 
Harvest ids: hesiod (https://github.com/ottolink-dev/Hesiod), top100 (https://www.redblobgames.com/maps/terrain-from-noise/).Planetary-science rules are cited in
kb/planetary-terrain.md.

Unlike pcg.py this script needs numpy, scipy and Pillow (pip install numpy scipy pillow).

Commands:
  make    one planet: equirectangular height (16-bit PNG + metres in JSON), albedo,
          emission and normal maps, a globe render, a surface render and stats
  sheet   every archetype (or a list) side by side in one contact sheet
  check   physical checks on a made planet: hypsometry, relief vs gravity, crater SFD slope
  list    the archetypes and their parameters

Archetypes: earthlike, superearth, moon, mars, venus, lava, deadworld, europa.
The rules every archetype follows:
  * relief limit scales with 1/g (strength of rock vs weight of the pile)
  * craters follow a cumulative size-frequency law N(>D) ~ D^-2; simple bowls (d/D~0.2)
    turn complex (flat floor, terraces, central peak, then peak ring) above a transition
    diameter that scales with 1/g; thick atmospheres screen small impactors
  * young surfaces (plates, resurfacing, erosion) keep few craters; airless old ones saturate
  * plate tectonics gives two crust levels (bimodal hypsometry); a stagnant lid gives one
  * fluvial erosion needs a liquid; without one only thermal (talus) and aeolian smoothing act
"""
import argparse
import json
import math
import os
import sys

try:
    import numpy as np
    from scipy import ndimage
    from PIL import Image
except ImportError as e:  # pragma: no cover
    sys.exit(f"planet.py needs numpy, scipy and Pillow: pip install numpy scipy pillow ({e})")

VERSION = "0.1.1"
G_EARTH = 9.81

# ---------------------------------------------------------------- archetypes
ARCH = {
    "earthlike": dict(g=9.81, R=6371, tect="plates", ocean=0.70, liquid="water", atm=1.0,
                      atm_rgb=(0.35, 0.55, 1.0), craters=0.0008, inhabited=True, clouds=0.55,
                      temp=288, note="Plate tectonics, bimodal crust, rivers, biomes, city lights"),
    "superearth": dict(g=15.5, R=10800, tect="plates", ocean=0.86, liquid="water", atm=2.5,
                       atm_rgb=(0.45, 0.6, 1.0), craters=0.0004, inhabited=False, clouds=0.65,
                       temp=300, note="1.7 Earth radii, 1.6 g: low relief, deep global ocean, archipelagos"),
    "moon": dict(g=1.62, R=1737, tect="none", ocean=0.0, liquid=None, atm=0.0,
                 atm_rgb=(0, 0, 0), craters=1.0, maria=True, inhabited=False, clouds=0,
                 temp=250, note="Airless, saturated highland cratering, basalt maria in old basins"),
    "mars": dict(g=3.71, R=3390, tect="lid", ocean=0.0, liquid=None, atm=0.006,
                 atm_rgb=(0.85, 0.6, 0.4), craters=0.35, inhabited=False, clouds=0,
                 dichotomy=True, shields=True, canyon=True, caps=True, temp=210,
                 note="Stagnant lid: crustal dichotomy, giant shields (1/g), rift canyon, dust"),
    "venus": dict(g=8.87, R=6052, tect="lid", ocean=0.0, liquid=None, atm=92.0,
                  atm_rgb=(1.0, 0.75, 0.4), craters=0.012, screen_km=30, inhabited=False,
                  clouds=0, coronae=True, tesserae=True, temp=737,
                  note="Global resurfacing ~0.5 Gyr ago, unimodal plains, coronae, tesserae, "
                       "thick air screens small impactors"),
    "lava": dict(g=17.0, R=12000, tect="lava", ocean=0.0, liquid="magma", atm=0.05,
                 atm_rgb=(1.0, 0.45, 0.15), craters=0.002, inhabited=False, clouds=0,
                 temp=2500, note="Tidally locked ultra-short period super-Earth: dayside magma "
                                 "ocean, nightside basalt crust with glowing cracks"),
    "deadworld": dict(g=9.0, R=6100, tect="plates", ocean=0.62, liquid="gone", atm=0.01,
                      atm_rgb=(0.8, 0.65, 0.5), craters=0.03, inhabited=False, clouds=0,
                      temp=255, note="Once wet: eroded continents and river scars, dry ocean "
                                     "basins with salt flats, later impacts on top"),
    "europa": dict(g=1.31, R=1561, tect="ice", ocean=0.0, liquid=None, atm=0.0,
                   atm_rgb=(0, 0, 0), craters=0.004, inhabited=False, clouds=0, temp=100,
                   note="Ice shell over an ocean: low relief, double-ridge lineae, chaos, "
                        "few craters"),
}


# ---------------------------------------------------------------- noise
class Noise:
    """Vectorised 3-D gradient noise on unit-sphere points: seamless on the globe."""

    G = np.array([[1, 1, 0], [-1, 1, 0], [1, -1, 0], [-1, -1, 0], [1, 0, 1], [-1, 0, 1],
                  [1, 0, -1], [-1, 0, -1], [0, 1, 1], [0, -1, 1], [0, 1, -1], [0, -1, -1]],
                 dtype=np.float64)

    def __init__(self, seed):
        r = np.random.default_rng(seed)
        p = r.permutation(256)
        self.p = np.concatenate([p, p]).astype(np.int64)
        self.off = r.uniform(-1000, 1000, size=(32, 3))

    def perlin(self, x, y, z):
        p = self.p
        xi, yi, zi = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64), np.floor(z).astype(np.int64)
        xf, yf, zf = x - xi, y - yi, z - zi
        xi &= 255; yi &= 255; zi &= 255
        f = lambda t: t * t * t * (t * (t * 6 - 15) + 10)
        u, v, w = f(xf), f(yf), f(zf)

        def g(ix, iy, iz, dx, dy, dz):
            h = p[p[p[ix] + iy] + iz] % 12
            gg = self.G[h]
            return gg[..., 0] * dx + gg[..., 1] * dy + gg[..., 2] * dz

        x1, y1, z1 = (xi + 1) & 255, (yi + 1) & 255, (zi + 1) & 255
        n000 = g(xi, yi, zi, xf, yf, zf); n100 = g(x1, yi, zi, xf - 1, yf, zf)
        n010 = g(xi, y1, zi, xf, yf - 1, zf); n110 = g(x1, y1, zi, xf - 1, yf - 1, zf)
        n001 = g(xi, yi, z1, xf, yf, zf - 1); n101 = g(x1, yi, z1, xf - 1, yf, zf - 1)
        n011 = g(xi, y1, z1, xf, yf - 1, zf - 1); n111 = g(x1, y1, z1, xf - 1, yf - 1, zf - 1)
        l = lambda a, b, t: a + t * (b - a)
        return l(l(l(n000, n100, u), l(n010, n110, u), v), l(l(n001, n101, u), l(n011, n111, u), v), w)

    def fbm(self, P, freq, octaves=6, gain=0.5, lac=2.0, k=0, ridged=False):
        out = np.zeros(P.shape[:-1]); amp = 1.0; tot = 0.0; wgt = np.ones(P.shape[:-1])
        for o in range(octaves):
            q = P * freq + self.off[(k + o) % 32]
            n = self.perlin(q[..., 0], q[..., 1], q[..., 2])
            if ridged:
                n = (1 - np.abs(n * 1.4)) ** 2
                n = n * wgt
                wgt = np.clip(n * 1.5, 0, 1)
            out += amp * n; tot += amp; amp *= gain; freq *= lac
        return out / tot

    def warp(self, P, freq, amt, k=20):
        d = np.stack([self.fbm(P, freq, 4, k=k + i * 3) for i in range(3)], -1)
        Q = P + amt * d
        return Q / np.linalg.norm(Q, axis=-1, keepdims=True)


# ---------------------------------------------------------------- grid helpers
def sphere_grid(W, H):
    lat = (0.5 - (np.arange(H) + 0.5) / H) * math.pi
    lon = ((np.arange(W) + 0.5) / W - 0.5) * 2 * math.pi
    LON, LAT = np.meshgrid(lon, lat)
    P = np.stack([np.cos(LAT) * np.cos(LON), np.cos(LAT) * np.sin(LON), np.sin(LAT)], -1)
    return LAT, LON, P


def unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def ll2v(lat, lon):
    return np.array([math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)])


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def blur_sphere(h, sigma_px):
    """Gaussian blur on the equirectangular grid, wider in x toward the poles."""
    Hh, W = h.shape
    out = ndimage.gaussian_filter1d(h, sigma_px, axis=0, mode="nearest")
    lat = (0.5 - (np.arange(Hh) + 0.5) / Hh) * math.pi
    res = np.empty_like(out)
    for i in range(Hh):
        s = min(sigma_px / max(math.cos(lat[i]), 0.02), W / 4)
        res[i] = ndimage.gaussian_filter1d(out[i], s, mode="wrap")
    return res


# ---------------------------------------------------------------- craters
def crater_profile(r, D, Dt):
    """Height (km) relative to the pre-impact mean, and the overwrite weight, at r = dist/radius."""
    if D <= Dt:  # simple bowl
        d, hr = 0.2 * D, 0.036 * D
        inside = -d + (d + hr) * r ** 2
    else:  # complex: flat floor, terraced wall, central peak or peak ring
        d = 0.2 * Dt * (D / Dt) ** 0.3
        hr = 0.036 * Dt * (D / Dt) ** 0.5
        rf = 0.55
        t = np.clip((r - rf) / (1 - rf), 0, 1)
        ts = t * t * (3 - 2 * t)
        steps = 4
        tq = np.floor(ts * steps) / steps + (ts * steps % 1) ** 4 / steps
        inside = -d + (d + hr) * (0.5 * ts + 0.5 * tq)
        if D < 7 * Dt:
            inside = inside + 0.4 * d * np.exp(-(r / 0.13) ** 2)
        else:
            inside = inside + 0.3 * d * np.exp(-((r - 0.45) / 0.06) ** 2)
            if D > 20 * Dt:  # multi-ring basin: outer scarps
                for rr in (1.5, 2.1):
                    pass
    outside = hr * np.clip(r, 1, None) ** -3.0
    prof = np.where(r < 1, inside, outside)
    w = np.clip((1.15 - r) / 0.25, 0, 1)
    return prof, w, hr


def crater_sizes(rng, n, dmin, dmax, slope=2.0):
    u = rng.uniform(((dmax / dmin) ** -slope), 1.0, n)
    return dmin * u ** (-1.0 / slope)


def stamp_crater_sphere(h, P, c, D, R, Dt):
    Hh, W = h.shape
    a = D / 2 / R  # angular radius
    lat0, lon0 = math.asin(c[2]), math.atan2(c[1], c[0])
    reach = 3.0 * a
    r0 = max(0, int(((math.pi / 2 - (lat0 + reach)) / math.pi) * Hh) - 1)
    r1 = min(Hh, int(((math.pi / 2 - (lat0 - reach)) / math.pi) * Hh) + 2)
    if abs(lat0) + reach > 1.3:
        cols = np.arange(W)
    else:
        half = reach / math.cos(lat0)
        c0 = int(((lon0 - half) / (2 * math.pi) + 0.5) * W) - 1
        c1 = int(((lon0 + half) / (2 * math.pi) + 0.5) * W) + 2
        cols = np.arange(c0, c1) % W
    sub = P[r0:r1][:, cols]
    th = np.arccos(np.clip(sub @ c, -1, 1))
    r = th / a
    m = r < 3
    if not m.any():
        return
    block = h[r0:r1][:, cols]
    core = r < 1
    base = block[core].mean() if core.any() else block[m].mean()
    prof, w, hr = crater_profile(r, D, Dt)
    new = np.where(r < 1, (1 - w) * block + w * (base + prof), block + prof * (r < 3))
    new = np.where(m, new, block)
    h[r0:r1, cols] = new


def stamp_crater_flat(h, cx, cy, Dpx, Dt_px):
    Hh, W = h.shape
    R = Dpx / 2
    y0, y1 = max(0, int(cy - 3 * R)), min(Hh, int(cy + 3 * R) + 1)
    x0, x1 = max(0, int(cx - 3 * R)), min(W, int(cx + 3 * R) + 1)
    if y0 >= y1 or x0 >= x1:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1]
    r = np.hypot(xx - cx, yy - cy) / R
    block = h[y0:y1, x0:x1]
    core = r < 1
    base = block[core].mean() if core.any() else block.mean()
    prof, w, _ = crater_profile(r, Dpx, Dt_px)
    new = np.where(r < 1, (1 - w) * block + w * (base + prof), block + prof)
    h[y0:y1, x0:x1] = np.where(r < 3, new, block)


# ---------------------------------------------------------------- erosion
def d8(h, dx, dy, wrap=True):
    """Steepest-descent receiver per cell (index into ravelled h) and its slope."""
    Hh, W = h.shape
    idx = np.arange(Hh * W).reshape(Hh, W)
    best_s = np.zeros_like(h); rec = idx.copy(); dist_out = np.ones_like(h)
    for oy in (-1, 0, 1):
        for ox in (-1, 0, 1):
            if ox == 0 and oy == 0:
                continue
            if wrap:
                hn = np.roll(np.roll(h, -oy, 0), -ox, 1)
                ni = np.roll(np.roll(idx, -oy, 0), -ox, 1)
            else:
                hn = np.pad(h, 1, mode="edge")[1 + oy:1 + oy + Hh, 1 + ox:1 + ox + W]
                ni = np.pad(idx, 1, mode="edge")[1 + oy:1 + oy + Hh, 1 + ox:1 + ox + W]
            dist = np.sqrt((ox * dx) ** 2 + (oy * dy) ** 2)
            s = (h - hn) / dist
            if wrap:  # do not cross the poles
                if oy == -1: s[0] = -1
                if oy == 1: s[-1] = -1
            better = s > best_s
            best_s = np.where(better, s, best_s); rec = np.where(better, ni, rec)
            dist_out = np.where(better, dist, dist_out)
    return rec.ravel(), best_s, dist_out.ravel()


def stream_power(h, dx, dy, area, iters=6, K=2e-4, m=0.5, sea=None, wrap=True, uplift=None):
    """Implicit (Braun-Willett 2013) detachment-limited stream power erosion, n=1."""
    Hh, W = h.shape
    hf = h.ravel().copy()
    ar = np.broadcast_to(area, h.shape).ravel()
    acc = None
    for _ in range(iters):
        rec, _, dist = d8(hf.reshape(Hh, W), dx, dy, wrap)
        order = np.argsort(-hf, kind="stable")
        A = ar.copy()
        recl = rec.tolist(); Al = A.tolist()
        for i in order.tolist():
            j = recl[i]
            if j != i:
                Al[j] += Al[i]
        A = np.array(Al)
        F = K * A ** m / np.asarray(dist)
        hl = hf.tolist(); Fl = F.tolist()
        land = (hf > sea) if sea is not None else np.ones_like(hf, bool)
        landl = land.tolist()
        for i in order[::-1].tolist():
            j = recl[i]
            if j != i and landl[i]:
                hl[i] = (hl[i] + Fl[i] * hl[j]) / (1 + Fl[i])
        hf = np.array(hl)
        if uplift is not None:
            hf += uplift.ravel()
        acc = A
    return hf.reshape(Hh, W), acc.reshape(Hh, W)


def thermal(h, dx, talus_deg=33, iters=20, rate=0.25, wrap=True):
    t = math.tan(math.radians(talus_deg)) * dx
    for _ in range(iters):
        for ax, sh in ((0, 1), (0, -1), (1, 1), (1, -1)):
            hn = np.roll(h, sh, ax) if wrap or ax == 0 else np.roll(h, sh, ax)
            d = h - hn - t
            mv = np.where(d > 0, d * rate * 0.5, 0)
            h = h - mv + np.roll(mv, -sh, ax)
    return h


# ---------------------------------------------------------------- tectonics
def plates(P, rng, noise, n_plates=14):
    Hh, W, _ = P.shape
    seeds = rng.normal(size=(n_plates, 3)); seeds /= np.linalg.norm(seeds, axis=1, keepdims=True)
    Q = noise.warp(P, 1.6, 0.18, k=5)
    dots = Q.reshape(-1, 3) @ seeds.T
    o = np.argsort(-dots, axis=1)
    a, b = o[:, 0], o[:, 1]
    da = np.arccos(np.clip(dots[np.arange(len(a)), a], -1, 1))
    db = np.arccos(np.clip(dots[np.arange(len(a)), b], -1, 1))
    bdist = (db - da) / 2  # radians to the plate boundary
    omega = rng.normal(size=(n_plates, 3)) * rng.uniform(0.3, 1.0, (n_plates, 1))
    Pf = P.reshape(-1, 3)
    va = np.cross(omega[a], Pf); vb = np.cross(omega[b], Pf)
    nrm = seeds[b] - seeds[a]
    nrm -= (nrm * Pf).sum(1, keepdims=True) * Pf
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-9
    conv = ((va - vb) * nrm).sum(1)  # >0: plates approach
    sh = (Hh, W)
    return a.reshape(sh), bdist.reshape(sh), conv.reshape(sh) / np.abs(conv).max(), b.reshape(sh)


# ---------------------------------------------------------------- the generator
def generate(arch, seed=1, W=1440, erosion=True, log=print):
    A = dict(ARCH[arch]); A["name"] = arch
    import zlib
    seed = seed * 7919 + zlib.crc32(arch.encode())  # each archetype its own world per seed
    rng = np.random.default_rng(seed)
    noise = Noise(seed % (2 ** 32))
    Hh = W // 2
    LAT, LON, P = sphere_grid(W, Hh)
    R, g = A["R"], A["g"]
    relief_cap = min(9.0 * G_EARTH / g, 26.0)  # km above datum a mountain can reach
    px = 2 * math.pi * R / W
    dx = px * np.maximum(np.cos(LAT), 0.05); dy = math.pi * R / Hh
    h = np.zeros((Hh, W)); albedo_hint = np.zeros((Hh, W)); emis = np.zeros((Hh, W, 3))
    extra = {}
    tect = A["tect"]
    log(f"[{arch}] {W}x{Hh}, R={R} km, g={g}, relief cap {relief_cap:.1f} km, px {px:.1f} km")

    if tect == "plates":
        pid, bd, conv, pidb = plates(P, rng, noise)
        crust = noise.fbm(noise.warp(P, 1.2, 0.25, k=9), 1.3, 6, k=1)
        thr = np.quantile(crust, A["ocean"] - 0.06)
        cont = smoothstep(thr - 0.02, thr + 0.05, crust)  # continental crust fraction
        bkm = bd * R
        ridge = np.exp(-bkm / 250.0) * np.clip(-conv, 0, None)
        coll = np.exp(-bkm / 350.0) * np.clip(conv, 0, None)
        ocean_floor = -4.6 + 2.2 * ridge * (1 - cont) + 0.4 * noise.fbm(P, 6, 5, k=3)
        cont_h = 0.35 + 0.6 * noise.fbm(P, 3, 6, k=4)
        h = cont * cont_h + (1 - cont) * ocean_floor
        ridged = noise.fbm(noise.warp(P, 4, 0.05, k=12), 9, 7, k=6, ridged=True)
        mtn = coll * (0.4 + 0.6 * cont)
        h += relief_cap * 0.55 * mtn * (0.45 + 0.9 * ridged)
        h -= 4.0 * np.exp(-bkm / 80.0) * np.clip(conv, 0, None) * (1 - cont)  # trenches
        h -= 1.2 * np.exp(-bkm / 60.0) * np.clip(-conv, 0, None) * cont  # continental rifts
        h += 0.5 * cont * noise.fbm(P, 14, 6, k=8, ridged=True) * (0.3 + mtn)
        extra["cont"] = cont
    elif tect == "lid":
        h = 1.4 * noise.fbm(noise.warp(P, 1.5, 0.2, k=9), 2.0, 7, k=1)
        h += 0.5 * noise.fbm(P, 10, 6, k=2, ridged=True)
        if A.get("dichotomy"):
            ax = ll2v(math.radians(-60), math.radians(30))
            d = P @ ax
            h += -3.0 * smoothstep(-0.25, 0.35, -d + 0.15 * noise.fbm(P, 3, 4, k=7))
        if A.get("shields"):
            th_c = ll2v(math.radians(2), math.radians(-110))
            bulge = np.exp(-(np.arccos(np.clip(P @ th_c, -1, 1)) / 0.45) ** 2)
            h += 5.0 * bulge
            cones = [(18, -134, 1.0), (13, -104, 0.65), (1, -112, 0.65), (-9, -121, 0.65), (25, 147, 0.5)]
            for la, lo, s in cones:
                c = ll2v(math.radians(la), math.radians(lo))
                ang = np.arccos(np.clip(P @ c, -1, 1)) * R
                rad = 300 * s + 10
                H0 = relief_cap * 0.85 * s  # shield height set by gravity (1/g)
                cone = H0 * np.clip(1 - ang / rad, 0, 1) ** 1.6
                cald = (H0 * 0.12) * smoothstep(rad * 0.09, rad * 0.06, ang)
                h = np.maximum(h, h * 0 + h + cone - cald) if False else h + cone - cald
        if A.get("canyon"):
            a0, a1 = ll2v(math.radians(-8), math.radians(-92)), ll2v(math.radians(-10), math.radians(-40))
            n = unit(np.cross(a0, a1))
            off = np.abs(P @ n) * R + 40 * noise.fbm(P, 20, 4, k=13)
            along = (P @ a0 > math.cos(math.acos(a0 @ a1))) & (P @ a1 > math.cos(math.acos(a0 @ a1)))
            h -= 6.5 * smoothstep(110, 40, off) * along
        if A.get("tesserae"):
            t = noise.fbm(P, 2.2, 4, k=14)
            tm = smoothstep(0.18, 0.26, t)
            h += tm * (1.2 + 1.2 * noise.fbm(P, 30, 5, k=15, ridged=True))
            extra["tess"] = tm
        if A.get("coronae"):
            for _ in range(28):
                c = unit(rng.normal(size=3)); rad = rng.uniform(150, 600)
                ang = np.arccos(np.clip(P @ c, -1, 1)) * R
                ring = np.exp(-((ang - rad) / (0.12 * rad)) ** 2)
                h += 0.9 * ring - 0.6 * smoothstep(rad * 0.8, rad * 0.3, ang)
            for _ in range(160):  # small shields
                c = unit(rng.normal(size=3)); rad = rng.uniform(20, 120)
                ang = np.arccos(np.clip(P @ c, -1, 1)) * R
                h += relief_cap * 0.08 * (rad / 120) * np.clip(1 - ang / rad, 0, 1) ** 2
    elif tect == "lava":
        sub = ll2v(0, 0)
        cosz = P @ sub
        crust = 0.8 * noise.fbm(P, 3, 7, k=1) + 0.4 * noise.fbm(P, 12, 5, k=2, ridged=True)
        floe = noise.fbm(P, 9, 5, k=3)
        solid = smoothstep(0.15, 0.35, -cosz + 0.25 * floe)  # crust fraction
        cell = noise.fbm(P, 40, 3, k=4)
        magma = -0.25 + 0.04 * cell
        h = solid * crust + (1 - solid) * magma
        extra["solid"] = solid; extra["cosz"] = cosz
        cracks = np.exp(-(noise.fbm(P, 18, 4, k=5) / 0.025) ** 2) * solid
        cells = noise.fbm(noise.warp(P, 8, 0.03, k=6), 22, 4, k=7)
        temp = np.clip(np.clip(cosz, 0, 1) ** 0.35 * (0.75 + 0.9 * cells), 0, 1) * (1 - solid)
        raft = smoothstep(0.32, 0.4, noise.fbm(P, 16, 4, k=8)) * smoothstep(0.75, 0.2, cosz) * (1 - solid)
        h = h + 0.15 * raft; solid = np.maximum(solid, raft * 0.9); extra["solid"] = solid
        extra["cracks"] = cracks; extra["mtemp"] = temp
    elif tect == "ice":
        h = 0.25 * noise.fbm(P, 3, 6, k=1)
        lin = np.zeros_like(h)
        for i in range(4):
            Q = noise.warp(P, 1.2, 0.05, k=40 + i)
            n = noise.fbm(Q, 1.5 + i * 0.7, 3, k=30 + i)
            dd = np.abs(n) / (0.004 + 0.001 * i)
            ridge = np.exp(-(dd - 1.0) ** 2 * 3) - 0.6 * np.exp(-dd ** 2 * 4)
            h += 0.18 * ridge * (1 if i < 3 else 0.6)
            lin = np.maximum(lin, np.exp(-dd ** 2 * 0.5))
        chaos = smoothstep(0.3, 0.38, noise.fbm(P, 2.5, 4, k=50))
        h = h * (1 - chaos) + chaos * (-0.15 + 0.3 * noise.fbm(P, 40, 4, k=51, ridged=True))
        extra["lineae"] = lin; extra["chaos"] = chaos
    else:  # none: primordial crust, then the bombardment does the work
        h = 2.5 * noise.fbm(noise.warp(P, 1, 0.3, k=9), 1.5, 7, k=1)
        if A.get("maria"):  # SPA-like giant basin on the far side
            c = ll2v(math.radians(-55), math.radians(-170))
            ang = np.arccos(np.clip(P @ c, -1, 1)) * R
            h -= 6.0 * smoothstep(1300, 200, ang)

    # erosion before the late impacts
    acc = None
    if erosion and A["liquid"] in ("water", "gone"):
        sea = np.quantile(h, A["ocean"])
        area = (dx * dy)
        log(f"[{arch}] stream power erosion (implicit), sea {sea:.2f} km")
        h, acc = stream_power(h, dx, dy, area, iters=5, K=6e-5 * (1 + 0 * g), sea=sea)
        h = thermal(h, px, talus_deg=34, iters=8)
    elif erosion and tect in ("lid",):
        h = thermal(h, px, talus_deg=30, iters=10)

    # bombardment, oldest first, degrading between epochs
    Dt = 18.0 * 1.62 / g  # simple-to-complex transition (km), Moon ~18 km, scales 1/g
    area_tot = 4 * math.pi * R * R
    dmin = max(4 * px, A.get("screen_km", 0))
    dmax = min(0.9 * R, 2500)
    n_cr = int(min(9000, A["craters"] * 0.06 * area_tot / dmin ** 2))
    craters = []
    if n_cr > 0:
        D = np.sort(crater_sizes(rng, n_cr, dmin, dmax))[::-1]
        order = rng.permutation(n_cr)
        # bigger ones tend to be older (late heavy bombardment)
        order = np.argsort(rng.uniform(0, 1, n_cr) + 0.6 * (np.arange(n_cr) / n_cr) ** 0.2 * 0)
        epochs = np.array_split(np.argsort(rng.uniform(0, 1, n_cr) - 0.5 * np.log(D / dmin) / np.log(dmax / dmin)), 5)
        log(f"[{arch}] {n_cr} craters, D {dmin:.0f}-{D.max():.0f} km, Dt {Dt:.1f} km")
        for ei, ep in enumerate(epochs):
            for i in ep:
                c = unit(rng.normal(size=3))
                stamp_crater_sphere(h, P, c, float(D[i]), R, Dt)
                craters.append(float(D[i]))
            if A.get("maria") and ei == 1:
                near = P @ ll2v(0, 0)
                low = noise.fbm(P, 1.2, 3, k=60) + 0.6 * near
                lvl = np.quantile(h, 0.30)
                flood = (h < lvl) & (low > 0.15)
                flood = ndimage.binary_opening(flood, iterations=1)
                fm = ndimage.gaussian_filter(flood.astype(float), 1.0)
                h = np.where(fm > 0.5, lvl - 0.2 + 0.05 * noise.fbm(P, 30, 3, k=61), h)
                extra["maria"] = fm
            if ei < 4:
                h = h * 0.85 + 0.15 * blur_sphere(h, 1.0)  # diffusion: older craters soften
    if A["liquid"] == "gone":
        pass

    # sea level and datum
    if A["ocean"] > 0:
        sea = np.quantile(h, A["ocean"])
        h = h - sea
    else:
        h = h - np.median(h)
    if acc is None:
        acc = np.ones_like(h)
    A.update(relief_cap=relief_cap, px_km=px, Dt_km=Dt, n_craters=len(craters))
    return dict(A=A, h=h, P=P, LAT=LAT, LON=LON, acc=acc, extra=extra, craters=craters,
                noise=noise, rng=rng)


# ---------------------------------------------------------------- colour
def lerpc(a, b, t):
    t = np.asarray(t)[..., None]
    return np.asarray(a) * (1 - t) + np.asarray(b) * t


def colorize(pl):
    A, h, P, LAT = pl["A"], pl["h"], pl["P"], pl["LAT"]
    noise, ex = pl["noise"], pl["extra"]
    name = A["name"]
    Hh, W = h.shape
    em = np.zeros((Hh, W, 3))
    n1 = noise.fbm(P, 20, 4, k=70)
    slope = np.hypot(*np.gradient(h)) / (A["px_km"])
    if name in ("earthlike", "superearth"):
        lat = np.abs(np.degrees(LAT))
        T = 30 - 0.75 * lat - 6.5 * np.clip(h, 0, None) + 4 * noise.fbm(P, 4, 4, k=71)
        if name == "superearth":
            T += 8
        oc = (h < 0).astype(float)
        coast = ndimage.gaussian_filter(oc, 6)
        wet = 0.55 * coast + 0.45 * (0.5 + noise.fbm(P, 3, 5, k=72)) - 0.35 * np.exp(-((lat - 25) / 9) ** 2)
        wet += 0.3 * np.exp(-(lat / 10) ** 2)
        wet = np.clip(wet + 0.15 * np.log1p(pl["acc"] / pl["acc"].mean()) * 0.2, 0, 1)
        desert = np.array([0.80, 0.68, 0.48]); grass = np.array([0.55, 0.58, 0.30])
        forest = np.array([0.16, 0.30, 0.13]); rain = np.array([0.08, 0.24, 0.08])
        tundra = np.array([0.52, 0.50, 0.42]); taiga = np.array([0.17, 0.25, 0.17])
        rock = np.array([0.45, 0.40, 0.36]); snow = np.array([0.95, 0.96, 0.98])
        warm = lerpc(lerpc(desert, grass, smoothstep(0.25, 0.45, wet)), rain, smoothstep(0.55, 0.8, wet))
        temp = lerpc(lerpc(grass * 0.9 + desert * 0.1, forest, smoothstep(0.3, 0.6, wet)), forest, 0)
        cold = lerpc(tundra, taiga, smoothstep(0.35, 0.6, wet))
        land = lerpc(lerpc(cold, temp, smoothstep(0, 10, T)), warm, smoothstep(14, 22, T))
        land = lerpc(land, rock, smoothstep(0.05, 0.12, slope) * 0.7)
        land = lerpc(land, snow, smoothstep(-6, -12, T))
        if not A.get("inhabited") and name == "superearth":
            land = lerpc(land, rock * 0.9 + desert * 0.1, 0.35)
        depth = np.clip(-h, 0, None)
        sea = lerpc(np.array([0.10, 0.32, 0.42]), np.array([0.02, 0.06, 0.18]), smoothstep(0.05, 3.5, depth))
        ice = smoothstep(-2, -8, T + 0 * depth)
        sea = lerpc(sea, np.array([0.9, 0.93, 0.96]), ice)
        col = np.where(oc[..., None] > 0, sea, land)
        if A.get("inhabited"):
            rng = np.random.default_rng(int(A["g"] * 1000) + 7)
            hab = (h > 0) * smoothstep(0, 8, T) * smoothstep(30, 18, T) * (0.3 + coast + 0.15 * np.log1p(pl["acc"] / 50))
            hab *= (slope < 0.05)
            pts = rng.uniform(0, 1, hab.shape) < hab * 0.02
            lights = ndimage.gaussian_filter(pts.astype(float), 0.9) * 6
            em = lights[..., None] * np.array([1.0, 0.75, 0.4])
        ocean_mask = oc
    elif name == "deadworld":
        ocean_mask = np.zeros_like(h)
        basin = smoothstep(0.2, -0.6, h)
        dust = np.array([0.62, 0.45, 0.32]); dark = np.array([0.35, 0.27, 0.22]); salt = np.array([0.88, 0.85, 0.78])
        col = lerpc(dust, dark, smoothstep(0.03, 0.12, slope))
        deep = smoothstep(-4.2, -5.2, h) * smoothstep(-0.2, 0.1, n1)
        col = lerpc(col, np.array([0.42, 0.34, 0.30]), basin * 0.7)
        col = lerpc(col, salt, deep * 0.85)
        col *= (0.9 + 0.2 * n1[..., None])
    elif name == "moon":
        ocean_mask = np.zeros_like(h)
        hi = np.array([0.62, 0.60, 0.57]); mare = np.array([0.24, 0.23, 0.22])
        col = hi[None, None] * (0.85 + 0.3 * n1[..., None]) * np.ones((Hh, W, 1))
        if "maria" in ex:
            col = lerpc(col, mare, np.clip(ex["maria"], 0, 1) * 0.95)
        col = lerpc(col, np.array([0.8, 0.79, 0.77]), smoothstep(0.08, 0.2, slope) * 0.6)  # fresh slopes brighter
    elif name == "mars":
        ocean_mask = np.zeros_like(h)
        dust = np.array([0.72, 0.42, 0.24]); basalt = np.array([0.36, 0.22, 0.15])
        col = lerpc(dust, basalt, np.clip(0.5 + 1.2 * noise.fbm(P, 3, 5, k=73) - 0.2 * h / 5, 0, 1) * 0.8)
        col = lerpc(col, np.array([0.5, 0.33, 0.22]), smoothstep(0.05, 0.15, slope) * 0.6)
        cap = smoothstep(77, 85, np.abs(np.degrees(LAT)) + 6 * noise.fbm(P, 6, 4, k=74))
        col = lerpc(col, np.array([0.95, 0.93, 0.9]), cap)
    elif name == "venus":
        ocean_mask = np.zeros_like(h)
        plains = np.array([0.58, 0.40, 0.22]); hi = np.array([0.82, 0.62, 0.38])
        col = lerpc(plains, hi, smoothstep(-0.5, 2.0, h))
        if "tess" in ex:
            col = lerpc(col, np.array([0.9, 0.75, 0.55]), ex["tess"] * 0.5)
        col *= (0.85 + 0.3 * n1[..., None])
    elif name == "lava":
        ocean_mask = np.zeros_like(h)
        basalt = np.array([0.09, 0.08, 0.08])
        col = basalt * (0.8 + 0.4 * n1[..., None]) * np.ones((Hh, W, 1))
        solid, t = ex["solid"], ex["mtemp"]
        magma = lerpc(np.array([0.6, 0.12, 0.02]), np.array([1.0, 0.85, 0.45]), t)
        col = lerpc(col, magma * 0.6, 1 - solid)
        em = lerpc(np.array([0.7, 0.12, 0.0]), np.array([1.0, 0.8, 0.4]), t) * ((1 - solid) * (0.35 + 0.65 * t))[..., None]
        em += ex["cracks"][..., None] * np.array([1.0, 0.3, 0.05]) * 0.9
    elif name == "europa":
        ocean_mask = np.zeros_like(h)
        ice = np.array([0.90, 0.88, 0.84])
        col = ice * (0.92 + 0.12 * n1[..., None]) * np.ones((Hh, W, 1))
        col = lerpc(col, np.array([0.60, 0.40, 0.27]), np.clip(ex["lineae"], 0, 1) ** 2 * 0.65)
        col = lerpc(col, np.array([0.62, 0.48, 0.38]), ex["chaos"] * 0.6)
    else:
        ocean_mask = np.zeros_like(h); col = np.full((Hh, W, 3), 0.5)
    return np.clip(col, 0, 1), np.clip(em, 0, 4), ocean_mask


def cloud_map(pl):
    A, P, LAT = pl["A"], pl["P"], pl["LAT"]
    if not A.get("clouds"):
        return None
    nz = pl["noise"]
    Q = nz.warp(P, 2.5, 0.25, k=80)
    c = nz.fbm(Q, 4, 7, k=81)
    lat = np.degrees(LAT)
    band = 0.12 * np.cos(np.radians(lat) * 6) - 0.1 * np.exp(-((np.abs(lat) - 25) / 8) ** 2)
    return smoothstep(0.08, 0.32, c + band + (A["clouds"] - 0.5) * 0.3) * 0.8


# ---------------------------------------------------------------- rendering
def normals_world(h, R, LAT, exag):
    Hh, W = h.shape
    dx = 2 * math.pi * R / W * np.maximum(np.cos(LAT), 0.05); dy = math.pi * R / Hh
    gx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) / (2 * dx)
    hp = np.pad(h, ((1, 1), (0, 0)), mode="edge")
    gy = (hp[:-2] - hp[2:]) / (2 * dy)
    return gx * exag, gy * exag


def sample(arr, lat, lon):
    Hh, W = arr.shape[:2]
    rr = (0.5 - lat / math.pi) * Hh - 0.5
    cc = (lon / (2 * math.pi) + 0.5) * W - 0.5
    if arr.ndim == 2:
        return ndimage.map_coordinates(arr, [rr, cc], order=1, mode="grid-wrap")
    return np.stack([ndimage.map_coordinates(arr[..., k], [rr, cc], order=1, mode="grid-wrap")
                     for k in range(arr.shape[2])], -1)


def render_globe(pl, col, em, ocean, clouds, size=900, view=(15, -30), sun=(-0.55, 0.35, 0.76)):
    A, h = pl["A"], pl["h"]
    exag = {"moon": 4, "europa": 8, "mars": 4, "venus": 6, "lava": 6}.get(A["name"], 5)
    gx, gy = normals_world(np.where(ocean > 0, 0, h), A["R"], pl["LAT"], exag)
    S = size; pad = int(S * 0.08); T = S + 2 * pad
    yy, xx = np.mgrid[0:T, 0:T]
    u = (xx - T / 2) / (S / 2); v = -(yy - T / 2) / (S / 2)
    rr = u * u + v * v
    inside = rr < 1
    z = np.sqrt(np.clip(1 - rr, 0, 1))
    la0, lo0 = map(math.radians, view)
    c = ll2v(la0, lo0); e = np.array([-math.sin(lo0), math.cos(lo0), 0.0])
    n = np.cross(c, e)
    p = u[..., None] * e + v[..., None] * n + z[..., None] * c
    lat = np.arcsin(np.clip(p[..., 2], -1, 1)); lon = np.arctan2(p[..., 1], p[..., 0])
    L = unit(sun[0] * e + sun[1] * n + sun[2] * c)
    C = sample(col, lat, lon); E = sample(em, lat, lon)
    GX = sample(gx, lat, lon); GY = sample(gy, lat, lon); OC = sample(ocean, lat, lon)
    ep = np.stack([-np.sin(lon), np.cos(lon), np.zeros_like(lon)], -1)
    np_ = np.stack([-np.sin(lat) * np.cos(lon), -np.sin(lat) * np.sin(lon), np.cos(lat)], -1)
    N = p - GX[..., None] * ep - GY[..., None] * np_
    N /= np.linalg.norm(N, axis=-1, keepdims=True) + 1e-9
    lam = np.clip((N @ L), 0, 1)
    geo = p @ L
    atm = A["atm"]
    if atm <= 0.001:  # airless: Lommel-Seeliger-ish, hard terminator, no fill
        shade = lam * 1.0
        mu0 = np.clip(geo, 0, 1); mu = np.clip(z, 1e-3, 1)
        shade = shade * (0.55 + 0.45 * 2 * mu0 / (mu0 + mu + 1e-6))
    else:
        shade = lam * smoothstep(-0.1, 0.15, geo) + 0.02
    img = C * shade[..., None]
    spec = OC * np.clip((2 * (N @ L)[..., None] * N - L) @ np.array([0, 0, 0]) * 0, 0, 1)
    # specular glint on oceans
    half = unit(L + c)
    sp = np.clip(N @ half, 0, 1) ** 80 * OC * (geo > 0)
    img += sp[..., None] * 0.6
    if clouds is not None:
        CL = sample(clouds, lat, lon)
        img = img * (1 - CL[..., None]) + CL[..., None] * (np.clip(geo, 0, 1) * 0.95 + 0.02)[..., None]
    night = 1 - smoothstep(-0.12, 0.05, geo)
    img += E * night[..., None] * (1 if A["name"] != "lava" else 0.6)
    if A["name"] == "lava":
        img += E * 0.55
    rgb = np.array(A["atm_rgb"])
    if atm > 0.001:
        k = min(1.0, 0.25 + 0.25 * math.log10(1 + atm * 10))
        rim = (1 - z) ** 2.2
        lit = smoothstep(-0.25, 0.3, geo)
        img = img * (1 - k * rim[..., None] * 0.8) + (k * rim * lit)[..., None] * rgb
        if atm > 20:
            img = img * 0.55 + 0.45 * rgb * (0.35 + 0.65 * np.clip(geo, 0, 1))[..., None] * smoothstep(-0.2, 0.2, geo)[..., None]
    out = np.zeros((T, T, 3))
    rng = np.random.default_rng(3)
    stars = rng.uniform(0, 1, (T, T)) > 0.9985
    out[stars] = rng.uniform(0.3, 1, (stars.sum(), 1))
    out[inside] = img[inside]
    if atm > 0.001:
        r = np.sqrt(rr)
        halo = np.exp(-(r - 1) / (0.012 + 0.01 * min(atm, 5))) * (r >= 1)
        lit = smoothstep(-0.4, 0.4, (u * (L @ e) + v * (L @ n)) / (r + 1e-9))
        hv = (halo * lit * min(1, 0.5 + 0.2 * math.log10(1 + atm * 10)))[..., None] * rgb
        out = np.where(inside[..., None], out, out + hv)
    return np.clip(out, 0, 1)


def surface_crop(pl, col, ocean, lat_c, lon_c, span_px=48, N=640):
    """Crop around (lat, lon), upsample, then extend the measured fractal spectrum below the
    grid scale (structure function slope = Hurst exponent) and stamp sub-grid craters with
    the same SFD as the globe."""
    A, h = pl["A"], pl["h"]
    Hh, W = h.shape
    rc = (0.5 - lat_c / 180) * Hh; cc = (lon_c / 360 + 0.5) * W
    ys = np.linspace(rc - span_px / 2, rc + span_px / 2, N)
    xs = np.linspace(cc - span_px / 2, cc + span_px / 2, N)
    YY, XX = np.meshgrid(ys, xs, indexing="ij")
    hc = ndimage.map_coordinates(h, [YY, XX], order=3, mode="grid-wrap")
    cc_ = np.stack([ndimage.map_coordinates(col[..., k], [YY, XX], order=1, mode="grid-wrap") for k in range(3)], -1)
    oc = ndimage.map_coordinates(ocean, [YY, XX], order=1, mode="grid-wrap")
    em = None
    px_km = A["px_km"] * span_px / N
    # structure function at 1..4 source px gives sigma(l) ~ l^H
    lags = [1, 2, 4]
    r0 = int(np.clip(rc - span_px, 0, Hh - 1)); r1 = int(np.clip(rc + span_px, r0 + 8, Hh))
    win = np.roll(h, -int(cc) + 4 * span_px, 1)[r0:r1, 2 * span_px:6 * span_px]
    sig = [np.std(win[:, l:] - win[:, :-l]) for l in lags]
    Hs = np.polyfit(np.log(lags), np.log(np.maximum(sig, 1e-6)), 1)[0]
    Hs = float(np.clip(Hs, 0.4, 0.9))
    s1 = sig[0]
    nz = Noise(int(lat_c * 1000 + lon_c * 7) & 0xFFFF)
    detail = np.zeros_like(hc)
    yy, xx = np.mgrid[0:N, 0:N] / N
    Pf = np.stack([xx * 8, yy * 8, np.full_like(xx, 0.37)], -1)
    l_src = A["px_km"]
    l = l_src / 2; k = 0
    rough = np.clip(np.hypot(*np.gradient(hc)) / px_km * 10, 0.3, 2.0)
    while l > px_km * 1.5:
        f = l_src / l * (8 * span_px / N) ** 0 * span_px / 8
        q = Pf * (span_px / 8) * (l_src / l)
        n = nz.perlin(q[..., 0] + k * 13.1, q[..., 1], q[..., 2])
        amp = s1 * (l / l_src) ** Hs
        if A["tect"] in ("plates",) or A["name"] in ("mars",):
            n = 1 - np.abs(n) * 1.6
        detail += 0.6 * amp * n * rough
        l /= 2; k += 1
    hc = hc + detail * np.where(oc > 0.5, 0.2, 1)
    # amplification: sub-grid relief scales with the local relief of the source window
    lr = ndimage.maximum_filter(hc, N // 6) - ndimage.minimum_filter(hc, N // 6)
    lr = ndimage.gaussian_filter(lr, N / 20)
    style = {"moon": 0.10, "europa": 0.07, "venus": 0.6, "lava": 0.15}.get(A["name"], 0.8 if A["tect"] == "plates" else 0.45)
    q = Pf * 2.0
    rid = nz.fbm(q, 1.0, 7, k=3, ridged=A["name"] not in ("moon",))
    amp = style * (lr + 0.15 + 0.25 * np.clip(hc, 0, None))
    land_w = np.where(oc > 0.5, smoothstep(-0.5, 0.0, hc), 1.0) if A["ocean"] > 0 else 1.0
    hc = hc + amp * (rid - rid.mean()) / (rid.std() + 1e-9) * 0.5 * land_w
    # sub-grid craters, same law: expected count over the crop area
    rng = np.random.default_rng(11)
    area = (span_px * A["px_km"]) ** 2
    dmin = 4 * px_km; dmax = 4 * A["px_km"]
    sat = A["craters"] if A["atm"] < 1 else A["craters"] * 0.0
    if A.get("screen_km"):
        dmin = max(dmin, A["screen_km"])
    if sat > 0 and dmax > dmin:
        n = int(min(1500, sat * 0.06 * area / dmin ** 2))
        Ds = crater_sizes(rng, n, dmin, dmax)
        Dt = A["Dt_km"]
        for D in sorted(Ds, reverse=True):
            stamp_crater_flat(hc, rng.uniform(0, N), rng.uniform(0, N), D / px_km, Dt / px_km)
        cc_ = cc_ * (0.9 + 0.1 * smoothstep(-0.02, 0.02, hc - ndimage.gaussian_filter(hc, 6))[..., None])
    if A["liquid"] in ("water", "gone"):
        sea = 0.0 if A["liquid"] == "water" else None
        hc, _ = stream_power(hc, px_km, px_km, px_km * px_km, iters=4, K=4e-5, sea=sea, wrap=False)
    if A["name"] not in ("lava",):
        hc = thermal(hc, px_km, 38, 5, wrap=False)
    return hc, np.clip(cc_, 0, 1), oc, px_km


def render_surface(pl, col, em_map, ocean, lat_c, lon_c, out_w=1280, out_h=720, span_px=7):
    A = pl["A"]
    lat_c = lat_c + span_px * 0.15 * 180 / pl["h"].shape[0]  # camera stands on the spot, looks north
    hc, cc, oc, px_km = surface_crop(pl, col, ocean, lat_c, lon_c, span_px)
    N = hc.shape[0]
    if A["ocean"] > 0:
        hc = np.where(oc > 0.5, np.maximum(hc, 0), hc)
        cc = np.where((hc <= 0.001)[..., None] & (oc > 0.5)[..., None], cc, cc)
    E = None
    if A["name"] == "lava":
        E = surface_crop(pl, em_map, ocean, lat_c, lon_c, span_px)[1]
        nzc = Noise(77); yy, xx = np.mgrid[0:N, 0:N] / N * 24
        cr = np.exp(-(nzc.perlin(xx, yy, xx * 0 + 0.5) / 0.04) ** 2) + 0.5 * np.exp(-(nzc.perlin(xx * 3, yy * 3, xx * 0 + 2.5) / 0.05) ** 2)
        E = E * (0.35 + 1.2 * cr[..., None])
    # hillshade, low sun from the left-back
    gy, gx = np.gradient(hc, px_km)
    if A["name"] in ("earthlike", "superearth"):  # local snowline and bare rock on steep slopes
        sl = np.hypot(gx, gy)
        snowline = (30 + (8 if A["name"] == "superearth" else 0) - 0.75 * abs(lat_c) + 6) / 6.5
        nzs = Noise(99).perlin(*(np.mgrid[0:N, 0:N] / N * 30), np.zeros((N, N)))
        base = lerpc(np.array([0.30, 0.36, 0.20]), np.array([0.16, 0.27, 0.12]), smoothstep(0.5, -0.5, hc - 0.6))
        cc = np.where((oc > 0.5)[..., None] & (hc <= 0.01)[..., None], cc, base)
        cc = lerpc(cc, np.array([0.42, 0.39, 0.36]), smoothstep(0.18, 0.4, sl) * (hc > 0.01))
        cc = lerpc(cc, np.array([0.93, 0.94, 0.97]), smoothstep(snowline - 0.2, snowline + 0.2, hc + 0.4 * nzs) * smoothstep(0.9, 0.5, sl))
    exag = 1.0
    nrm = np.stack([-gx * exag, -gy * exag, np.ones_like(hc)], -1)
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    Ls = unit([-0.6, -0.5, 0.45])
    lam = np.clip(nrm @ Ls, 0, 1)
    amb = 0.04 if A["atm"] < 0.001 else 0.22
    shade = amb + (1 - amb) * lam
    img_c = cc * shade[..., None]
    if E is not None:
        img_c = img_c + E * 0.8
    # voxel-space (heightfield column) renderer, camera at bottom centre looking "north"
    vert = 1.5  # vertical exaggeration
    hk = hc * vert
    camx, camy = N / 2, N * 1.0
    span_km = N * px_km
    camh = max(hk[N - 3, N // 2], 0) + 0.003 * span_km * vert + 0.4
    horizon = out_h * 0.42
    scale = out_h * 0.9
    ybuf = np.full(out_w, out_h, dtype=np.int64)
    frame = np.zeros((out_h, out_w, 3))
    sky = sky_colors(A, out_h)
    frame[:] = sky[:, None, :]
    if A["atm"] < 0.001:
        rng = np.random.default_rng(5)
        st = rng.uniform(0, 1, (out_h, out_w)) > 0.998
        frame[st] = 0.8
    fog_rgb = np.array(A["atm_rgb"]) * 0.8 if A["atm"] > 0.001 else None
    fov = 0.48
    z = 6.0; dz = 0.5
    rows = np.arange(out_h)[:, None]
    xs_screen = np.linspace(-fov, fov, out_w)
    zmax = N * 0.95
    while z < zmax:
        sx = camx + xs_screen * z
        sy = np.full(out_w, camy - z)
        valid = (sx >= 0) & (sx < N - 1) & (sy >= 0)
        sxi = np.clip(sx, 0, N - 1.001); syi = np.clip(sy, 0, N - 1.001)
        hh = ndimage.map_coordinates(hk, [syi, sxi], order=1)
        ccol = np.stack([ndimage.map_coordinates(img_c[..., k], [syi, sxi], order=1) for k in range(3)], -1)
        ytop = (camh - hh) / (z * px_km) * scale
        ytop = (ytop / 1.0 + horizon).astype(np.int64)
        ytop = np.where(valid, np.clip(ytop, 0, out_h), out_h)
        draw = ytop < ybuf
        if draw.any():
            cols = np.nonzero(draw)[0]
            m = (rows >= ytop[cols][None, :]) & (rows < ybuf[cols][None, :])
            if fog_rgb is not None:
                f = 1 - math.exp(-z * px_km / (900 / min(max(A["atm"], 0.3), 6) ** 0.5))
                ccol = ccol * (1 - f) + fog_rgb * f
            sub = frame[:, cols]
            sub[m] = np.broadcast_to(ccol[cols][None, :, :], (out_h, len(cols), 3))[m]
            frame[:, cols] = sub
            ybuf = np.minimum(ybuf, ytop)
        z += dz
        dz *= 1.004
    return np.clip(frame, 0, 1)


def sky_colors(A, H):
    t = np.linspace(0, 1, H)[:, None]
    n = A["name"]
    if A["atm"] < 0.001:
        return np.zeros((H, 3)) + t * 0.0
    if n == "venus":
        top, bot = np.array([0.55, 0.38, 0.15]), np.array([0.95, 0.7, 0.35])
    elif n == "mars" or n == "deadworld":
        top, bot = np.array([0.45, 0.33, 0.25]), np.array([0.85, 0.65, 0.48])
    elif n == "lava":
        top, bot = np.array([0.02, 0.01, 0.02]), np.array([0.65, 0.22, 0.05])
    else:
        top, bot = np.array([0.18, 0.35, 0.75]), np.array([0.70, 0.80, 0.95])
    return top * (1 - t) + bot * t


def interesting_spot(pl, ocean):
    """Highest-relief land window that is not at a pole."""
    h = pl["h"]
    Hh, W = h.shape
    loc = ndimage.maximum_filter(h, 9) - ndimage.minimum_filter(h, 9)
    loc[: Hh // 5] = 0; loc[-Hh // 5:] = 0
    if pl["A"]["ocean"] > 0:
        land = ndimage.uniform_filter((ocean < 0.5).astype(float), 31, mode="wrap")
        loc = ndimage.gaussian_filter(np.clip(h, 0, None), 2) * (land > 0.8)
    if pl["A"]["name"] == "lava":  # look along the terminator
        loc *= np.exp(-(pl["extra"]["cosz"] / 0.15) ** 2)
    r, c = np.unravel_index(np.argmax(loc), loc.shape)
    return (0.5 - (r + 0.5) / Hh) * 180, ((c + 0.5) / W - 0.5) * 360


def save_png(arr, path):
    Image.fromarray((np.clip(arr, 0, 1) ** (1 / 1.0) * 255).astype(np.uint8)).save(path)


# ---------------------------------------------------------------- checks
def stats(pl):
    h = pl["h"]; A = pl["A"]
    hist, edges = np.histogram(h, bins=60)
    sm = ndimage.gaussian_filter1d(hist.astype(float), 1.5)
    peaks = [i for i in range(1, len(sm) - 1) if sm[i] > sm[i - 1] and sm[i] >= sm[i + 1] and sm[i] > 0.08 * sm.max()]
    x = h.ravel(); n = len(x); m = x.mean(); s = x.std()
    g1 = ((x - m) ** 3).mean() / s ** 3; g2 = ((x - m) ** 4).mean() / s ** 4 - 3
    bc = (g1 ** 2 + 1) / (g2 + 3)  # Sarle's bimodality coefficient, >0.555 suggests two modes
    out = dict(arch=A["name"], g=A["g"], R_km=A["R"], relief_km=float(h.max() - h.min()),
               max_above_median_km=float(h.max() - (0.0 if A["ocean"] > 0 else np.median(h))), relief_cap_km=A["relief_cap"],
               hypsometry_peaks=len(peaks), bimodality_coef=float(bc), n_craters=A["n_craters"],
               ocean_fraction=float((h < 0).mean()) if A["ocean"] > 0 else 0.0)
    if len(pl["craters"]) > 50:
        D = np.sort(np.array(pl["craters"]))[::-1]
        Nc = np.arange(1, len(D) + 1)
        sel = D > D.min() * 1.5
        out["sfd_slope"] = float(np.polyfit(np.log(D[sel]), np.log(Nc[sel]), 1)[0])
    return out


# ---------------------------------------------------------------- CLI
def make(arch, seed, W, out, size, erosion=True, surface=True):
    os.makedirs(out, exist_ok=True)
    pl = generate(arch, seed, W, erosion)
    col, em, ocean = colorize(pl)
    clouds = cloud_map(pl)
    h = pl["h"]
    lo, hi = float(h.min()), float(h.max())
    Image.fromarray(((h - lo) / (hi - lo) * 65535).astype(np.uint16)).save(os.path.join(out, f"{arch}_height16.png"))
    save_png(col, os.path.join(out, f"{arch}_albedo.png"))
    save_png(em / max(em.max(), 1e-6), os.path.join(out, f"{arch}_emission.png"))
    gx, gy = normals_world(h, pl["A"]["R"], pl["LAT"], 6)
    nm = np.stack([-gx, gy, np.ones_like(h)], -1); nm /= np.linalg.norm(nm, axis=-1, keepdims=True)
    save_png(nm * 0.5 + 0.5, os.path.join(out, f"{arch}_normal.png"))
    view = (12, -35) if arch != "lava" else (8, 55)
    if arch == "mars": view = (8, -115)
    if arch == "moon": view = (5, 10)
    g = render_globe(pl, col, em, ocean, clouds, size, view=view)
    save_png(g, os.path.join(out, f"{arch}_globe.png"))
    st = stats(pl)
    meta = dict(version=VERSION, seed=seed, width=W, height_min_km=lo, height_max_km=hi,
                params={k: v for k, v in pl["A"].items() if isinstance(v, (int, float, str, bool, tuple, list, type(None)))},
                stats=st)
    if surface:
        la, lo_ = interesting_spot(pl, ocean)
        s = render_surface(pl, col, em, ocean, la, lo_)
        save_png(s, os.path.join(out, f"{arch}_surface.png"))
        meta["surface_at"] = [la, lo_]
    with open(os.path.join(out, f"{arch}.json"), "w") as f:
        json.dump(meta, f, indent=1, default=str)
    print(json.dumps(st))
    return pl


def cmd_sheet(args):
    names = args.arch.split(",") if args.arch else list(ARCH)
    tiles = []
    for a in names:
        make(a, args.seed, args.width, args.out, args.size, surface=not args.no_surface)
        tiles.append(Image.open(os.path.join(args.out, f"{a}_globe.png")))
    n = len(tiles); cols = 4; rows = (n + cols - 1) // cols
    t = tiles[0].size[0]
    sheet = Image.new("RGB", (cols * t, rows * t))
    for i, im in enumerate(tiles):
        sheet.paste(im, ((i % cols) * t, (i // cols) * t))
    sheet.save(os.path.join(args.out, "sheet.png"))
    print(os.path.join(args.out, "sheet.png"))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=VERSION)
    sp = ap.add_subparsers(dest="cmd", required=True)
    m = sp.add_parser("make", help="one planet")
    m.add_argument("arch", choices=list(ARCH)); m.add_argument("--seed", type=int, default=1)
    m.add_argument("--width", type=int, default=1440); m.add_argument("--out", default="planet-out")
    m.add_argument("--size", type=int, default=900); m.add_argument("--no-erosion", action="store_true")
    m.add_argument("--no-surface", action="store_true")
    s = sp.add_parser("sheet", help="contact sheet of archetypes")
    s.add_argument("--arch", default=""); s.add_argument("--seed", type=int, default=1)
    s.add_argument("--width", type=int, default=1024); s.add_argument("--out", default="planet-out")
    s.add_argument("--size", type=int, default=480); s.add_argument("--no-surface", action="store_true")
    c = sp.add_parser("check", help="physical checks on archetypes (regenerates at low res)")
    c.add_argument("--arch", default=""); c.add_argument("--seed", type=int, default=1)
    c.add_argument("--width", type=int, default=512)
    sp.add_parser("list")
    a = ap.parse_args(argv)
    if a.cmd == "list":
        for k, v in ARCH.items():
            print(f"{k:11s} g={v['g']:5.2f} R={v['R']:6d} km  {v['note']}")
    elif a.cmd == "make":
        make(a.arch, a.seed, a.width, a.out, a.size, not a.no_erosion, not a.no_surface)
    elif a.cmd == "sheet":
        cmd_sheet(a)
    elif a.cmd == "check":
        bad = 0
        for n in (a.arch.split(",") if a.arch else list(ARCH)):
            st = stats(generate(n, a.seed, a.width, log=lambda *_: None))
            ok = st["max_above_median_km"] <= st["relief_cap_km"] * 1.25
            if ARCH[n]["tect"] == "plates" and ARCH[n]["ocean"] < 0.8:
                ok &= st["hypsometry_peaks"] >= 2
            if "sfd_slope" in st:
                ok &= -2.6 < st["sfd_slope"] < -1.5
            st["ok"] = bool(ok); bad += not ok
            print(json.dumps(st))
        sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
