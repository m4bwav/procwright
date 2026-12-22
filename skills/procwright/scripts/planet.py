#!/usr/bin/env python3
"""planet.py: physically grounded whole-planet terrain for procwright.

Cubemap export (cubemap): harvest id hesiod-cubemap, https://github.com/otto-link/Hesiod (ExportAsCubemap; GPU Gems 2 clipmaps), method only, 2026-12-19.
Coastal shelf and plain (coast_profile): harvest id hesiod-coast, https://github.com/otto-link/Hesiod (method only), 2026-12-19.
Glacial erosion (glacial): harvest id cordonnier-glacial, https://doi.org/10.1145/3592422 (Cordonnier et al. 2023, method only), 2026-12-19.
Provenance: written clean-room for procwright (2026-12-18) from the terrain harvest in
harvest-terrain/notes (Red Blob Games sphere maps, Lague/dandrino erosion, Braun-Willett
implicit stream power, Comanche voxel-space rendering, Hesiod's node catalogue read for
method names only: GPL-3.0, no code taken). 
Harvest ids: hesiod (https://github.com/ottolink-dev/Hesiod), top100 (https://www.redblobgames.com/maps/terrain-from-noise/).Planetary-science rules are cited in
kb/planetary-terrain.md.

Unlike pcg.py this script needs numpy, scipy and Pillow (pip install numpy scipy pillow).

Commands:
  make    one planet: equirectangular height (16-bit PNG + metres in JSON), albedo,
          emission and normal maps, a globe render, a ground render and stats
  ground  base-site views at eye height: ranked sites (land, shore, open ocean), best azimuth
  orbit   a low-orbit window: curved limb, true-scale atmosphere, a coastline or rough region
  space   the ship's view: planet at any phase, the star (M..A) in frame, an optional moon
  sheet   every archetype (or a list) side by side in one contact sheet
  cubemap equirect maps as six cube faces (Unity order +X,-X,+Y,-Y,+Z,-Z) and a 6x1 strip,
          with a round-trip error check; tile faces per LOD level for a quadtree sphere
  profile ColonyTerrainProfile JSON (sky, surface, hills, craters, height slice) for a colony backdrop
  check   physical checks on a made planet: hypsometry, relief vs gravity, crater SFD slope
  list    the archetypes and their parameters

Archetypes (26): earthlike, superearth, ocean, hycean, snowball, eyeball, desert, carbon,
deadworld, mars, venus, lava, moon, mercury, europa, ganymede, callisto, io, titan, enceladus,
pluto, jupiter, saturn, neptune, uranus, hotjupiter.
Rendering is physically based: linear light, Rayleigh/Mie/absorption single scattering plus a
two-stream diffuse term, Minnaert / Lommel-Seeliger / Fresnel-GGX reflectance, black-body stars,
ACES or photographic tone mapping (kb/planetary-terrain.md, "Making it look photographic").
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

VERSION = "0.9.0"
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
    # ---- 0.2.0: the rest of the solar system and the theoretical types
    "ocean": dict(g=11.0, R=7600, tect="plates", ocean=0.975, liquid="water", atm=1.5,
                  atm_rgb=(0.4, 0.6, 1.0), craters=0.0003, inhabited=False, clouds=0.62, temp=295,
                  note="Water world: a few volcanic island arcs in a global ocean"),
    "hycean": dict(g=12.5, R=15000, tect="plates", ocean=0.999, liquid="water", atm=20.0,
                   atm_rgb=(0.55, 0.75, 0.9), craters=0.0, inhabited=False, clouds=0.5, temp=320,
                   note="Hydrogen envelope over a deep warm ocean: no land, thick hazy air"),
    "snowball": dict(g=9.5, R=6200, tect="plates", ocean=0.68, liquid="water", atm=0.8,
                     atm_rgb=(0.4, 0.6, 1.0), craters=0.001, inhabited=False, clouds=0.25, temp=225,
                     frozen=True, note="Global glaciation: sea ice to the equator, nunataks, blue crevasses"),
    "eyeball": dict(g=10.0, R=6800, tect="plates", ocean=0.6, liquid="water", atm=1.2,
                    atm_rgb=(0.4, 0.6, 1.0), craters=0.001, inhabited=False, clouds=0.5, temp=260,
                    locked=True, note="Tidally locked: open sea under the star, ice everywhere else"),
    "desert": dict(g=8.0, R=5600, tect="lid", ocean=0.0, liquid=None, atm=0.6,
                   atm_rgb=(0.9, 0.75, 0.55), craters=0.004, inhabited=False, clouds=0.04, temp=315,
                   dunes=True, caps=True, note="Dune world: sand seas in the basins, dry rock highlands, "
                                               "small polar caps"),
    "carbon": dict(g=13.0, R=8500, tect="lid", ocean=0.22, liquid="tar", atm=4.0,
                   atm_rgb=(0.6, 0.45, 0.3), craters=0.002, inhabited=False, clouds=0, temp=600,
                   note="Carbon planet: graphite crust, tar lowlands, brown hydrocarbon smog"),
    "mercury": dict(g=3.70, R=2440, tect="none", ocean=0.0, liquid=None, atm=0.0,
                    atm_rgb=(0, 0, 0), craters=1.0, scarps=True, rays=True, inhabited=False,
                    clouds=0, temp=440, note="Airless, darker than the Moon, lobate thrust scarps, "
                                             "bright ray craters"),
    "callisto": dict(g=1.24, R=2410, tect="none", ocean=0.0, liquid=None, atm=0.0,
                     atm_rgb=(0, 0, 0), craters=1.0, multiring=True, rays=True, inhabited=False,
                     clouds=0, temp=134, note="Saturated dark ice, bright crater rims, a Valhalla "
                                              "multi-ring basin"),
    "ganymede": dict(g=1.43, R=2634, tect="groove", ocean=0.0, liquid=None, atm=0.0,
                     atm_rgb=(0, 0, 0), craters=0.35, rays=True, inhabited=False, clouds=0,
                     temp=110, note="Old dark terrain cut by bright grooved lanes, frost caps"),
    "io": dict(g=1.80, R=1822, tect="io", ocean=0.0, liquid=None, atm=0.0,
               atm_rgb=(0, 0, 0), craters=0.0, inhabited=False, clouds=0, temp=130,
               note="Tidal heating: sulfur plains, paterae, plume rings, block mountains, no craters"),
    "titan": dict(g=1.35, R=2575, tect="titan", ocean=0.0, liquid="methane", atm=1.5,
                  atm_rgb=(0.95, 0.6, 0.25), craters=0.003, inhabited=False, clouds=0.1, temp=94,
                  deck=True, note="Orange haze hides the surface: equatorial dunes, northern methane seas"),
    "enceladus": dict(g=0.113, R=252, tect="ice", ocean=0.0, liquid=None, atm=0.0,
                      atm_rgb=(0, 0, 0), craters=0.25, stripes=True, inhabited=False, clouds=0,
                      temp=75, note="Brightest body known: fresh snow, south polar tiger stripes"),
    "pluto": dict(g=0.62, R=1188, tect="pluto", ocean=0.0, liquid=None, atm=0.0001,
                  atm_rgb=(0.5, 0.7, 1.0), craters=0.25, inhabited=False, clouds=0, temp=44,
                  note="Nitrogen ice plain with convection cells, tholin-red uplands, blue haze"),
    "jupiter": dict(g=24.8, R=69911, tect="gas", ocean=0.0, liquid=None, atm=1000.0,
                    atm_rgb=(0.8, 0.75, 0.7), craters=0.0, inhabited=False, clouds=0, temp=165,
                    note="Gas giant: zones and belts, festoons, a great red oval, mottled poles"),
    "saturn": dict(g=10.4, R=58232, tect="gas", ocean=0.0, liquid=None, atm=1000.0,
                   atm_rgb=(0.85, 0.78, 0.6), craters=0.0, inhabited=False, clouds=0, temp=134,
                   note="Muted butterscotch bands, polar hexagon, ring system with gaps and shadow"),
    "neptune": dict(g=11.15, R=24622, tect="gas", ocean=0.0, liquid=None, atm=1000.0,
                    atm_rgb=(0.3, 0.5, 1.0), craters=0.0, inhabited=False, clouds=0, temp=72,
                    note="Ice giant: methane blue, dark vortex, white cirrus streaks"),
    "uranus": dict(g=8.69, R=25362, tect="gas", ocean=0.0, liquid=None, atm=1000.0,
                   atm_rgb=(0.6, 0.85, 0.9), craters=0.0, inhabited=False, clouds=0, temp=76,
                   note="Ice giant: pale cyan, almost featureless, bright pole, faint dark rings"),
    "hotjupiter": dict(g=20.0, R=90000, tect="gas", ocean=0.0, liquid=None, atm=1000.0,
                       atm_rgb=(0.3, 0.45, 0.8), craters=0.0, inhabited=False, clouds=0, temp=1500,
                       locked=True, selfglow=True,
                       note="Tidally locked, dark blue dayside, glowing nightside, hot spot east of noon"),
}

# Atmosphere optics, per archetype: vertical optical depths (blue-channel Rayleigh tR, Mie tM),
# Mie single-scatter colour (gM may be one value or an rgb triple), extra absorption (rgb tau, e.g. haze eating blue), Henyey-Greenstein g,
# and a visual scale height H in planet radii (exaggerated so a 1000 px globe can show it).
SKY = {
    "earthlike": dict(tR=0.27, tM=0.06, mie=(0.95, 0.95, 0.95), ab=(0, 0.005, 0.02), gM=0.76, H=0.012),
    "superearth": dict(tR=0.55, tM=0.10, mie=(0.95, 0.95, 0.95), ab=(0, 0.01, 0.03), gM=0.76, H=0.012),
    "ocean": dict(tR=0.38, tM=0.08, mie=(0.95, 0.96, 0.97), ab=(0, 0.01, 0.03), gM=0.76, H=0.012),
    "hycean": dict(tR=1.1, tM=0.45, mie=(0.85, 0.95, 0.92), ab=(0.08, 0.02, 0.05), gM=0.7, H=0.02),
    "snowball": dict(tR=0.22, tM=0.03, mie=(0.97, 0.97, 0.97), ab=(0, 0, 0.01), gM=0.76, H=0.012),
    "eyeball": dict(tR=0.32, tM=0.06, mie=(0.95, 0.95, 0.95), ab=(0, 0.005, 0.02), gM=0.76, H=0.012),
    "desert": dict(tR=0.14, tM=0.35, mie=(0.95, 0.78, 0.58), ab=(0, 0.04, 0.12), gM=0.7, H=0.012),
    "carbon": dict(tR=0.25, tM=0.6, mie=(0.8, 0.72, 0.62), ab=(0.03, 0.08, 0.18), gM=0.65, H=0.02),
    # Mars: ~1.5 um dust forward-scatters blue into a tighter lobe than red, so the sky round a
    # low sun turns blue while the rest stays butterscotch (Ehlmann et al. 2005, Spirit/Curiosity).
    "mars": dict(tR=0.01, tM=0.45, mie=(0.92, 0.7, 0.5), ab=(0.01, 0.05, 0.12), gM=(0.6, 0.7, 0.82), H=0.012),
    "deadworld": dict(tR=0.03, tM=0.12, mie=(0.9, 0.75, 0.6), ab=(0, 0.03, 0.08), gM=0.7, H=0.01),
    "venus": dict(tR=0.6, tM=0.6, mie=(0.98, 0.93, 0.8), ab=(0.02, 0.08, 0.3), gM=0.7, H=0.02),
    "titan": dict(tR=0.2, tM=3.0, mie=(0.95, 0.7, 0.4), ab=(0.2, 0.9, 2.6), gM=0.6, H=0.05),
    "lava": dict(tR=0.02, tM=0.15, mie=(1.0, 0.75, 0.5), ab=(0, 0.05, 0.15), gM=0.7, H=0.008),
    "pluto": dict(tR=0.02, tM=0.05, mie=(0.7, 0.85, 1.0), ab=(0, 0, 0), gM=0.5, H=0.03),
    "jupiter": dict(tR=0.25, tM=0.12, mie=(0.95, 0.93, 0.9), ab=(0, 0.01, 0.04), gM=0.7, H=0.006),
    "saturn": dict(tR=0.3, tM=0.25, mie=(0.95, 0.9, 0.8), ab=(0, 0.02, 0.06), gM=0.7, H=0.006),
    "neptune": dict(tR=0.9, tM=0.15, mie=(0.9, 0.95, 1.0), ab=(0.6, 0.12, 0.0), gM=0.7, H=0.008),
    "uranus": dict(tR=0.7, tM=0.3, mie=(0.9, 0.97, 1.0), ab=(0.35, 0.06, 0.03), gM=0.7, H=0.008),
    "hotjupiter": dict(tR=0.12, tM=0.35, mie=(0.75, 0.55, 0.45), ab=(0.6, 0.25, 0.05), gM=0.7, H=0.008),
}
RAY = np.array([0.175, 0.41, 1.0])  # Rayleigh lambda^-4 for ~680/550/440 nm, blue = 1

# Rings: list of (inner, outer, opacity, rgb) in planet radii
RINGS = {
    "saturn": [(1.24, 1.53, 0.12, (0.62, 0.58, 0.52)), (1.53, 1.95, 0.85, (0.86, 0.78, 0.64)),
               (1.95, 2.03, 0.06, (0.5, 0.47, 0.42)), (2.03, 2.265, 0.5, (0.8, 0.74, 0.62)),
               (2.32, 2.33, 0.6, (0.85, 0.8, 0.7))],
    "uranus": [(1.64, 1.66, 0.35, (0.25, 0.25, 0.25)), (1.73, 1.745, 0.3, (0.25, 0.25, 0.25)),
               (1.80, 1.81, 0.3, (0.25, 0.25, 0.25)), (1.95, 2.0, 0.6, (0.3, 0.3, 0.3))],
}
VIEWS = {"mars": (8, -115), "moon": (5, 10), "saturn": (24, 0), "uranus": (55, 0),
         "enceladus": (-35, 20), "pluto": (20, 175), "titan": (10, 0), "callisto": (10, 0),
         "io": (5, 30), "jupiter": (5, 60), "neptune": (-10, 0)}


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


def dune_field(noise, LAT, LON, along="lon", f_fast=70, f_slow=5):
    """Ridged anisotropic noise: crests run along `along` (longitudinal dunes along="lon",
    transverse crests across an east-west wind along="lat")."""
    if along == "lon":
        Q = np.stack([np.cos(LON) * f_slow, np.sin(LON) * f_slow, np.sin(LAT) * f_fast], -1)
    else:
        Q = np.stack([np.cos(LON) * f_fast, np.sin(LON) * f_fast, np.sin(LAT) * f_slow], -1)
    n = noise.fbm(Q, 1.0, 3, k=95)
    return (1 - np.abs(n) * 2.2).clip(0, 1) ** 2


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


def sphere_dist_km(mask, dy_km, dx_km):
    """km from each pixel to the nearest True pixel of mask, wrapping in longitude.
    Uses the equatorial column spacing, so east-west distances read long toward the poles."""
    Hh, W = mask.shape
    pad = W // 4
    m = np.concatenate([mask[:, -pad:], mask, mask[:, :pad]], axis=1)
    return ndimage.distance_transform_edt(~m, sampling=(dy_km, dx_km))[:, pad:pad + W]


def coast_profile(h, P, noise, px, dy, shelf_km=80.0, shelf_depth=0.13, slope=0.06, plain_km=150.0,
                  plain_slope=0.002, cliff_frac=0.3):
    """Shelf and beach profile for a wet world whose sea level is h = 0 (after Hesiod's coastal
    erosion profile, method only). Sea floor within a noisy shelf width rises to a shallow
    shelf (about 130 m deep at the break on Earth), then a continental slope runs down to the
    old abyssal depth; depth can only get shallower. Land near water flattens to a low coastal
    plain except where a noise mask keeps cliffs. Returns the new heights."""
    sea = h <= 0
    ds = sphere_dist_km(~sea, dy, px)          # sea pixels: km to land
    dl = sphere_dist_km(sea, dy, px)           # land pixels: km to water
    n = noise.fbm(P, 3, 4, k=91)
    w = shelf_km * np.exp(1.6 * n)             # wide passive margins, narrow active ones
    shelf = np.where(ds < w, shelf_depth * np.sqrt(np.clip(ds / w, 0, 1)),
                     shelf_depth + (ds - w) * slope)
    depth = np.maximum(np.minimum(-h, shelf), 0.004)
    out = np.where(sea, -depth, h)
    cliff = smoothstep(0.5 - cliff_frac, 0.6 - cliff_frac, noise.fbm(P, 9, 3, k=92))  # 1 = cliff
    ramp = 0.002 + plain_slope * dl
    wl = smoothstep(plain_km, 0.0, dl) * (1 - cliff)
    out = np.where(sea, out, h * (1 - wl) + np.minimum(h, ramp) * wl)
    return out


def glacial(h, LAT, dx, dy, ela_off=0.0, warm=0.0, K=0.22, trough=0.6, iters=2):
    """Glacial erosion for a cold wet world whose sea level is h = 0 (after Cordonnier et al.
    2023, "Forming terrestrial mountains with glaciers", method only). Ice accumulates above an
    equilibrium-line altitude (ELA) at the snow line colorize draws (about 5.5 km at the equator,
    sea level near 48 degrees), flows down the steepest-descent
    tree and melts below the ELA. Where ice flows: peaks are cut toward the ELA (the glacial
    buzzsaw, so land piles up near it), trunk glaciers deepen their valleys by the square root
    of ice flux (U-troughs, fjords below sea level where they reach the coast) and cirque heads
    flatten into benches just above the ELA. Returns (heights, ice flux)."""
    Hh, W = h.shape
    lat = np.abs(np.degrees(LAT))
    ela = (36.0 + warm - 0.75 * lat) / 6.5 + ela_off          # km above sea
    ela = np.maximum(ela, -0.3)
    cell = (dx * dy)
    Q = np.zeros_like(h)
    for _ in range(iters):
        rec, _, _ = d8(h, dx, dy, True)
        hf = h.ravel()
        d = h - ela
        b = np.where(d > 0, np.minimum(d, 2.0), 4.0 * np.maximum(d, -1.0)).ravel() * cell.ravel()  # melt is fast below the ELA
        order = np.argsort(-hf, kind="stable").tolist()
        recl = rec.tolist(); ql = b.tolist()
        for i in order:
            q = ql[i]
            if q <= 0:
                ql[i] = 0.0
                continue
            j = recl[i]
            if j != i:
                ql[j] += q
        Q = np.array(ql).reshape(Hh, W)
        ice = Q > 0
        qn = np.sqrt(Q / (np.quantile(Q[ice], 0.95) + 1e-9)) if ice.any() else Q
        qn = np.clip(qn, 0, 1.5)
        above = np.clip(h - ela, 0, None)
        cut = K * above * np.tanh(3 * qn) * ice                         # buzzsaw toward the ELA
        cut += trough * 0.5 * qn * ice * smoothstep(0.02, 0.3, qn)      # trunk troughs
        head = ice & (qn < 0.15) & (h > ela + 0.15) & (h < ela + 0.8)
        cut += np.where(head, 0.5 * (h - ela - 0.15), 0.0)              # cirque benches
        cut = ndimage.gaussian_filter(cut, 1.2, mode=("nearest", "wrap"))  # ice is wider than a d8 line
        h = h - cut
    return h, Q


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
        if A.get("dunes"):
            zone = smoothstep(0.0, -0.6, h - np.median(h)) * smoothstep(60, 40, np.abs(np.degrees(LAT)))
            h += 0.15 * dune_field(noise, LAT, LON, along="lat") * zone
            extra["erg"] = zone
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
        if A.get("stripes"):  # tiger stripes: four parallel troughs with raised flanks
            pole = smoothstep(-55, -70, np.degrees(LAT))
            d1 = unit([1.0, 0.25, 0.0])
            x = P @ d1 + 0.01 * noise.fbm(P, 6, 3, k=55)
            st = np.zeros_like(h)
            for o in (-0.24, -0.08, 0.08, 0.24):
                dd = np.abs(x - o) * R
                h += pole * (0.25 * np.exp(-(dd / 6) ** 2) - 0.45 * np.exp(-(dd / 2) ** 2))
                st = np.maximum(st, np.exp(-(dd / 5) ** 2))
            extra["stripes"] = st * pole
            extra["chaos"] = extra["chaos"] * 0.2
    elif tect == "gas":
        h = np.zeros((Hh, W))  # no solid surface: colour comes from gas_colors
    elif tect == "io":
        h = 0.5 * noise.fbm(P, 3, 6, k=1)
        mtn = smoothstep(0.30, 0.38, noise.fbm(noise.warp(P, 3, 0.1, k=4), 2.5, 4, k=2))
        h += mtn * relief_cap * 0.45 * (0.5 + 0.5 * noise.fbm(P, 20, 5, k=3, ridged=True))
        pat = []
        for _ in range(140):  # paterae: flat-floored volcanic pits
            c = unit(rng.normal(size=3)); rad = float(rng.uniform(12, 100))
            ang = np.arccos(np.clip(P @ c, -1, 1)) * R
            h -= 0.4 * smoothstep(rad, rad * 0.8, ang); pat.append((c, rad))
        extra["paterae"] = pat; extra["mtn"] = mtn
    elif tect == "titan":
        h = 0.6 * noise.fbm(noise.warp(P, 1.5, 0.2, k=9), 2.0, 6, k=1)
        h += 0.3 * noise.fbm(P, 8, 5, k=2, ridged=True)
        zone = smoothstep(30, 18, np.abs(np.degrees(LAT))) * smoothstep(0.1, -0.1, h)
        dn = dune_field(noise, LAT, LON, along="lon")
        h += 0.12 * dn * zone
        extra["dunes"] = zone
    elif tect == "pluto":
        h = 1.2 * noise.fbm(noise.warp(P, 1.2, 0.25, k=9), 1.6, 7, k=1)
        h += 0.8 * noise.fbm(P, 9, 5, k=2, ridged=True)
        c = ll2v(math.radians(20), math.radians(175))
        ang = np.arccos(np.clip(P @ c, -1, 1)) * R
        basin = smoothstep(560, 430, ang + 70 * noise.fbm(P, 4, 4, k=3))
        cellt = np.zeros_like(h)
        idx = np.nonzero(basin > 0.01)
        if len(idx[0]):
            pts = P[idx]
            s = np.array([unit(c + rng.normal(size=3) * 0.22) for _ in range(350)])
            d = np.sort(pts @ s.T, axis=1)
            edge = (np.arccos(np.clip(d[:, -2], -1, 1)) - np.arccos(np.clip(d[:, -1], -1, 1))) / 2 * R
            cellt[idx] = np.exp(-edge / 3.0)
        rim = np.exp(-((ang - 560) / 90) ** 2) * (0.5 + noise.fbm(P, 14, 5, k=4, ridged=True))
        h = h * (1 - basin) + basin * (-2.5 - 0.12 * cellt) + 2.2 * rim
        extra["sputnik"] = basin; extra["cells"] = cellt * basin
    elif tect == "groove":  # Ganymede: dark old crust, bright grooved lanes
        h = 0.6 * noise.fbm(noise.warp(P, 1.5, 0.2, k=9), 2.0, 6, k=1)
        bright = smoothstep(-0.03, 0.05, noise.fbm(noise.warp(P, 2, 0.25, k=10), 1.8, 5, k=2))
        best = np.full(h.shape, -9.0); groove = np.zeros_like(h)
        for i in range(4):
            d = unit(rng.normal(size=3))
            gi = np.sin((P @ d) * R / 30 * 2 * math.pi + 8 * noise.fbm(P, 3, 3, k=20 + i))
            wi = noise.fbm(P, 3, 3, k=30 + i)
            sel = wi > best
            groove = np.where(sel, gi, groove); best = np.maximum(best, wi)
        h += bright * (0.35 * groove - 0.4)
        extra["bright"] = bright; extra["groove"] = groove
    else:  # none: primordial crust, then the bombardment does the work
        h = 2.5 * noise.fbm(noise.warp(P, 1, 0.3, k=9), 1.5, 7, k=1)
        if A.get("maria"):  # SPA-like giant basin on the far side
            c = ll2v(math.radians(-55), math.radians(-170))
            ang = np.arccos(np.clip(P @ c, -1, 1)) * R
            h -= 6.0 * smoothstep(1300, 200, ang)
        if A.get("scarps"):  # lobate thrust scarps from global contraction
            for _ in range(30):
                nrm = unit(rng.normal(size=3)); m = unit(np.cross(nrm, rng.normal(size=3)))
                ln = rng.uniform(0.08, 0.3)
                arc = smoothstep(math.cos(ln), math.cos(ln * 0.6), P @ m)
                sd = (P @ nrm) * R
                h += 1.2 * arc * smoothstep(-4, 0, sd) * np.exp(-np.clip(sd, 0, None) / 70)
        if A.get("multiring"):  # Valhalla
            c = ll2v(math.radians(15), 0.0)
            ang = np.arccos(np.clip(P @ c, -1, 1)) * R
            h = h * (1 - 0.6 * smoothstep(400, 200, ang)) - 0.5 * smoothstep(400, 200, ang)
            for k in range(1, 14):
                rk = 300 + 140 * k + 30 * rng.normal()
                h += 0.35 * smoothstep(-25, 0, ang - rk) * np.exp(-np.clip(ang - rk, 0, None) / 25)
            extra["valhalla"] = smoothstep(2300, 300, ang)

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
    craters = []; crater_c = []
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
                craters.append(float(D[i])); crater_c.append((c, float(D[i]), ei))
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
        if A["liquid"] in ("water", "gone") and A["ocean"] < 0.99 and A.get("coast", True):
            h = coast_profile(h, P, noise, px, dy)
            log(f"[{arch}] coastal shelf and plains")
        if A["liquid"] == "water" and A["ocean"] < 0.99 and A.get("glacial", True) and erosion:
            h, iceQ = glacial(h, LAT, dx, dy, warm=8.0 if arch in ("superearth", "ocean") else 0.0)
            extra["ice_flux"] = iceQ
            log(f"[{arch}] glacial erosion, {100 * (iceQ > 0).mean():.1f}% of the surface under ice")
    else:
        h = h - np.median(h)
    if acc is None:
        acc = np.ones_like(h)
    A.update(relief_cap=relief_cap, px_km=px, Dt_km=Dt, n_craters=len(craters))
    extra["crater_c"] = crater_c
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
    if A["tect"] == "gas":
        col, em = gas_colors(pl)
        return np.clip(col, 0, 1), em, np.zeros_like(h)
    if name in ("earthlike", "superearth", "ocean", "hycean"):
        lat = np.abs(np.degrees(LAT))
        T = 30 - 0.75 * lat - 6.5 * np.clip(h, 0, None) + 4 * noise.fbm(P, 4, 4, k=71)
        if name in ("superearth", "ocean"):
            T += 8
        if name == "hycean":
            T += 25
        oc = (h < 0).astype(float)
        coast = ndimage.gaussian_filter(oc, 6)
        wet = 0.55 * coast + 0.45 * (0.5 + noise.fbm(P, 3, 5, k=72)) - 0.35 * np.exp(-((lat - 25) / 9) ** 2)
        wet += 0.3 * np.exp(-(lat / 10) ** 2)
        wet = np.clip(wet + 0.15 * np.log1p(pl["acc"] / pl["acc"].mean()) * 0.2, 0, 1)
        desert = np.array([0.80, 0.68, 0.48]); grass = np.array([0.42, 0.52, 0.22])
        forest = np.array([0.16, 0.30, 0.13]); rain = np.array([0.08, 0.24, 0.08])
        tundra = np.array([0.42, 0.43, 0.30]); taiga = np.array([0.17, 0.25, 0.17])
        rock = np.array([0.45, 0.40, 0.36]); snow = np.array([0.95, 0.96, 0.98])
        warm = lerpc(lerpc(desert, grass, smoothstep(0.25, 0.45, wet)), rain, smoothstep(0.55, 0.8, wet))
        temp = lerpc(lerpc(grass, forest, smoothstep(0.3, 0.6, wet)), forest, 0)
        cold = lerpc(tundra, taiga, smoothstep(0.35, 0.6, wet))
        land = lerpc(lerpc(cold, temp, smoothstep(0, 10, T)), warm, smoothstep(14, 22, T))
        land = lerpc(land, rock, smoothstep(0.05, 0.12, slope) * 0.7)
        land = lerpc(land, snow, smoothstep(-6, -12, T))
        if not A.get("inhabited") and name == "superearth":
            land = lerpc(land, rock * 0.9 + desert * 0.1, 0.35)
        if name == "ocean":  # young volcanic islands: black sand, green slopes
            land = lerpc(land, np.array([0.12, 0.12, 0.11]), smoothstep(0.3, 0.0, h) * 0.8)
        depth = np.clip(-h, 0, None)
        sea = lerpc(np.array([0.10, 0.32, 0.42]), np.array([0.02, 0.06, 0.18]), smoothstep(0.05, 3.5, depth))
        if name == "hycean":  # warm ocean with algal tint
            sea = lerpc(np.array([0.05, 0.22, 0.2]), np.array([0.02, 0.08, 0.1]), smoothstep(0.05, 3.5, depth))
            sea = sea * (0.85 + 0.3 * smoothstep(-0.2, 0.3, noise.fbm(noise.warp(P, 3, 0.3, k=75), 5, 5, k=76)))[..., None]
        ice = smoothstep(-2, -8, T + 0 * depth)
        sea = lerpc(sea, np.array([0.9, 0.93, 0.96]), ice)
        col = np.where(oc[..., None] > 0, sea, land)
        if A.get("inhabited"):
            rng = np.random.default_rng(int(A["g"] * 1000) + 7)
            hab = (h > 0) * smoothstep(0, 8, T) * smoothstep(30, 18, T) * (0.3 + coast + 0.15 * np.log1p(pl["acc"] / 50))
            hab *= (slope < 0.05)
            pts = rng.uniform(0, 1, hab.shape) < hab * 0.05
            lights = ndimage.gaussian_filter(pts.astype(float), 0.6) * 2.5 + ndimage.gaussian_filter(pts.astype(float), 3) * 3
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
        dust = np.array([0.66, 0.46, 0.32]); basalt = np.array([0.34, 0.25, 0.2])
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
    elif name == "snowball":
        oc = (h < 0).astype(float)
        glacier = np.array([0.93, 0.95, 0.98]); seaice = np.array([0.80, 0.86, 0.92])
        thin = np.array([0.50, 0.62, 0.74]); rockc = np.array([0.30, 0.28, 0.27])
        lat = np.abs(np.degrees(LAT))
        sea = lerpc(thin, seaice, smoothstep(5, 30, lat + 12 * noise.fbm(P, 5, 4, k=77)))
        sea = lerpc(sea, glacier, smoothstep(0.1, 0.4, noise.fbm(P, 12, 4, k=78)) * 0.5)
        cre = np.exp(-(noise.fbm(noise.warp(P, 6, 0.05, k=79), 30, 3, k=80) / 0.02) ** 2)
        land = lerpc(glacier, np.array([0.55, 0.72, 0.88]), cre * 0.6)
        land = lerpc(land, rockc, smoothstep(0.10, 0.2, slope) * smoothstep(0.5, 2.0, h))
        col = np.where(oc[..., None] > 0, sea, land) * (0.94 + 0.08 * n1[..., None])
        ocean_mask = np.zeros_like(h)
    elif name == "eyeball":
        cosz = P @ ll2v(0, 0)
        oc = (h < 0).astype(float)
        T = 75 * cosz - 45 - 6.5 * np.clip(h, 0, None) + 5 * noise.fbm(P, 4, 4, k=71)
        sea = lerpc(np.array([0.06, 0.25, 0.35]), np.array([0.02, 0.06, 0.18]), smoothstep(0.05, 3.5, -h))
        ice = np.array([0.88, 0.91, 0.95])
        desert = np.array([0.72, 0.58, 0.42]); steppe = np.array([0.45, 0.45, 0.28]); tund = np.array([0.42, 0.40, 0.36])
        land = lerpc(lerpc(tund, steppe, smoothstep(-5, 8, T)), desert, smoothstep(15, 25, T))
        land = lerpc(land, ice, smoothstep(-5, -15, T))
        sea = lerpc(sea, ice, smoothstep(-1, -6, T))
        col = np.where(oc[..., None] > 0, sea, land)
        ocean_mask = oc * smoothstep(-1, 1, T)
    elif name == "desert":
        ocean_mask = np.zeros_like(h)
        sand = np.array([0.84, 0.64, 0.42]); rockc = np.array([0.38, 0.27, 0.19]); pale = np.array([0.72, 0.58, 0.45])
        col = lerpc(pale, rockc, smoothstep(0.03, 0.12, slope) * 0.8 + smoothstep(0.5, 2.5, h - np.median(h)) * 0.3)
        col = lerpc(col, sand * (0.9 + 0.15 * n1[..., None]), ex.get("erg", 0 * h) * 0.9)
        salt = smoothstep(-1.0, -1.6, h - np.median(h)) * smoothstep(0.0, 0.2, n1)
        col = lerpc(col, np.array([0.92, 0.9, 0.86]), salt * 0.8)
        cap = smoothstep(80, 86, np.abs(np.degrees(LAT)) + 4 * noise.fbm(P, 6, 4, k=74))
        col = lerpc(col, np.array([0.95, 0.94, 0.92]), cap)
    elif name == "carbon":
        lowc = h < np.quantile(h, A["ocean"])
        ocean_mask = lowc.astype(float)
        graph = np.array([0.22, 0.22, 0.24]); carb = np.array([0.42, 0.41, 0.44])
        col = lerpc(graph, carb, smoothstep(0.03, 0.10, slope)) * (0.8 + 0.4 * n1[..., None])
        strata = noise.fbm(noise.warp(P, 4, 0.15, k=87), 9, 5, k=88)
        col = lerpc(col, np.array([0.30, 0.26, 0.22]), smoothstep(0.0, 0.3, strata) * 0.5)  # tholin-brown plains
        col = lerpc(col, np.array([0.55, 0.55, 0.58]), smoothstep(0.5, 2.0, h - np.median(h)) * 0.4)  # graphite highs
        col = np.where(lowc[..., None], np.array([0.05, 0.04, 0.03]), col)
    elif name in ("mercury", "callisto"):
        ocean_mask = np.zeros_like(h)
        if name == "mercury":
            base = np.array([0.44, 0.42, 0.40]); dark = np.array([0.30, 0.30, 0.31])
            col = lerpc(base, dark, smoothstep(-0.1, 0.25, noise.fbm(P, 2, 5, k=81)))
        else:
            base = np.array([0.27, 0.25, 0.22])
            col = base * (0.85 + 0.3 * n1[..., None]) * np.ones((Hh, W, 1))
            if "valhalla" in ex:
                col = lerpc(col, np.array([0.5, 0.48, 0.45]), ex["valhalla"] * 0.5)
        bright = np.array([0.75, 0.74, 0.72])
        col = lerpc(col, bright, smoothstep(0.06, 0.18, slope) * (0.55 if name == "callisto" else 0.4))
    elif name == "ganymede":
        ocean_mask = np.zeros_like(h)
        dark = np.array([0.36, 0.32, 0.28]); brt = np.array([0.66, 0.64, 0.60])
        col = lerpc(dark, brt, ex["bright"]) * (0.9 + 0.08 * ex["groove"][..., None] * ex["bright"][..., None])
        col = col * (0.9 + 0.2 * n1[..., None])
        col = lerpc(col, np.array([0.88, 0.88, 0.9]), smoothstep(45, 65, np.abs(np.degrees(LAT)) + 8 * noise.fbm(P, 5, 3, k=82)) * 0.6)
    elif name == "io":
        ocean_mask = np.zeros_like(h)
        sulf = np.array([0.86, 0.80, 0.44]); frost = np.array([0.92, 0.90, 0.80])
        orange = np.array([0.78, 0.45, 0.20]); greenish = np.array([0.55, 0.56, 0.32])
        t1 = noise.fbm(noise.warp(P, 3, 0.2, k=83), 3, 6, k=84)
        col = lerpc(sulf, frost, smoothstep(0.0, 0.3, t1))
        col = lerpc(col, orange, smoothstep(0.05, 0.3, -t1) * 0.7)
        polar = smoothstep(35, 65, np.abs(np.degrees(LAT)))
        col = lerpc(col, np.array([0.55, 0.42, 0.30]), polar * 0.6)
        col = lerpc(col, np.array([0.62, 0.55, 0.40]), ex["mtn"] * 0.6)
        prng = np.random.default_rng(17)
        for c, rad in ex["paterae"]:
            ang = np.arccos(np.clip(P @ c, -1, 1)) * A["R"]
            col = lerpc(col, np.array([0.14, 0.11, 0.08]), smoothstep(rad, rad * 0.75, ang) * 0.95)
            if rad > 55 and prng.uniform() < 0.35:  # plume deposit ring (Pele-like red, or white SO2)
                rc = np.array([0.72, 0.28, 0.12]) if prng.uniform() < 0.6 else np.array([0.93, 0.92, 0.86])
                rr = rad * prng.uniform(4, 7)
                col = lerpc(col, rc, np.exp(-((ang - rr) / (0.2 * rr)) ** 2) * 0.7)
            elif prng.uniform() < 0.4:
                col = lerpc(col, greenish, np.exp(-((ang - rad * 1.3) / (0.3 * rad)) ** 2) * 0.6)
            if prng.uniform() < 0.3:
                em = em + (smoothstep(rad * 0.18, rad * 0.05, ang) * 0.8)[..., None] * np.array([1.0, 0.35, 0.08])
    elif name == "titan":
        lat = np.degrees(LAT)
        lake = (lat > 55) & (h < np.quantile(h[lat > 55], 0.35))
        lake = ndimage.binary_opening(lake, iterations=1)
        ocean_mask = lake.astype(float)
        hi = np.array([0.55, 0.45, 0.32]); dark = np.array([0.20, 0.15, 0.11])
        col = lerpc(hi, dark, np.clip(ex["dunes"] * 1.2, 0, 1)) * (0.85 + 0.3 * n1[..., None])
        col = np.where(lake[..., None], np.array([0.03, 0.03, 0.035]), col)
    elif name == "enceladus":
        ocean_mask = np.zeros_like(h)
        col = np.array([0.97, 0.97, 0.98]) * (0.97 + 0.04 * n1[..., None]) * np.ones((Hh, W, 1))
        col = lerpc(col, np.array([0.55, 0.64, 0.72]), ex["stripes"] * 0.8)
        col = lerpc(col, np.array([0.85, 0.86, 0.88]), np.clip(ex["lineae"], 0, 1) ** 2 * 0.3)
    elif name == "pluto":
        ocean_mask = np.zeros_like(h)
        tholin = np.array([0.40, 0.20, 0.10]); mid = np.array([0.78, 0.62, 0.48]); n2 = np.array([0.95, 0.89, 0.83])
        lat = np.degrees(LAT)
        dark = smoothstep(-0.1, 0.25, noise.fbm(noise.warp(P, 2, 0.3, k=85), 1.5, 5, k=86)) * smoothstep(35, 10, np.abs(lat + 5))
        col = lerpc(mid, tholin, dark) * (0.9 + 0.2 * n1[..., None])
        col = lerpc(col, n2, smoothstep(1.2, 2.5, h) * 0.6)  # methane frost on peaks
        col = lerpc(col, n2 * (1 - 0.15 * ex["cells"][..., None]), ex["sputnik"])
        col = lerpc(col, np.array([0.55, 0.35, 0.25]), smoothstep(55, 80, lat) * 0.5)  # dark reddish north cap
    else:
        ocean_mask = np.zeros_like(h); col = np.full((Hh, W, 3), 0.5)
    if A.get("rays"):
        col = crater_rays(col, P, ex.get("crater_c", []), A["R"], pl["rng"])
    return np.clip(col, 0, 1), np.clip(em, 0, 4), ocean_mask


def crater_rays(col, P, craters, R, rng, n_max=18):
    """Bright ejecta blankets and ray systems on the youngest large craters."""
    young = [c for c in craters if c[2] == 4]
    young = sorted(young, key=lambda t: -t[1])[:n_max]
    for c, D, _ in young:
        a = D / 2 / R
        ang = np.arccos(np.clip(P @ c, -1, 1))
        m = ang < 14 * a
        if not m.any():
            continue
        Pm = P[m]
        t1 = unit(np.cross(c, rng.normal(size=3))); t2 = np.cross(c, t1)
        az = np.arctan2(Pm @ t2, Pm @ t1)
        r = ang[m] / a
        k = rng.integers(9, 18)
        phases = rng.uniform(0, 2 * math.pi, k); widths = rng.uniform(0.04, 0.12, k); lens = rng.uniform(5, 13, k)
        ray = np.zeros(len(r))
        for ph, wd, ln in zip(phases, widths, lens):
            dphi = np.angle(np.exp(1j * (az - ph)))
            ray = np.maximum(ray, np.exp(-(dphi / wd) ** 2) * np.exp(-np.clip(r - 1, 0, None) / (ln / 3)) * (r < ln))
        blanket = np.exp(-np.clip(r - 1, 0, None) / 0.6) * (r > 0.8)
        bright = np.clip(0.75 * ray + 0.6 * blanket, 0, 1) * 0.55
        col[m] = col[m] * (1 - bright[:, None]) + bright[:, None] * np.array([0.85, 0.84, 0.82])
    return col


def swirl(P, c, rad, strength):
    """Rotate points about axis c by an angle that falls off with distance: a vortex."""
    cosang = np.clip(P @ c, -1, 1)
    th = strength * np.exp(-(np.arccos(cosang) / rad) ** 2)
    k = np.asarray(c)
    ct, st = np.cos(th)[..., None], np.sin(th)[..., None]
    return P * ct + np.cross(k, P) * st + k * cosang[..., None] * (1 - ct)


GAS_PAL = {  # zone, belt, accent, polar
    "jupiter": ((0.92, 0.87, 0.77), (0.62, 0.42, 0.28), (0.82, 0.58, 0.36), (0.55, 0.55, 0.58)),
    "saturn": ((0.90, 0.82, 0.62), (0.78, 0.66, 0.46), (0.86, 0.74, 0.52), (0.62, 0.64, 0.62)),
    "neptune": ((0.30, 0.48, 0.86), (0.22, 0.38, 0.76), (0.40, 0.56, 0.90), (0.26, 0.42, 0.80)),
    "uranus": ((0.66, 0.85, 0.88), (0.60, 0.80, 0.84), (0.66, 0.85, 0.88), (0.76, 0.90, 0.92)),
    "hotjupiter": ((0.22, 0.30, 0.48), (0.14, 0.19, 0.33), (0.28, 0.34, 0.52), (0.16, 0.22, 0.36)),
}
GAS_CONTRAST = {"jupiter": 1.0, "saturn": 0.55, "neptune": 0.6, "uranus": 0.12, "hotjupiter": 0.9}


def gas_colors(pl):
    """Zonal bands from a random latitude profile, sheared turbulence, vortices and storms."""
    A, P, LAT, LON, nz = pl["A"], pl["P"], pl["LAT"], pl["LON"], pl["noise"]
    name = A["name"]; rng = np.random.default_rng(pl["rng"].integers(1 << 30))
    zone, belt, acc, polar = (np.array(c) for c in GAS_PAL[name])
    con = GAS_CONTRAST[name]
    Q = P.copy()
    storms = []
    if name == "jupiter":
        storms.append((ll2v(math.radians(-22), math.radians(60)), 0.11, 2.2, (0.80, 0.42, 0.26), 1.6))
        for i in range(6):
            storms.append((ll2v(math.radians(-33), math.radians(-60 + 25 * i)), 0.03, 2.5, (0.95, 0.93, 0.88), 1.0))
    if name == "neptune":
        storms.append((ll2v(math.radians(-22), math.radians(10)), 0.09, 2.0, (0.10, 0.18, 0.45), 1.4))
        storms.append((ll2v(math.radians(-55), math.radians(60)), 0.04, 2.0, (0.20, 0.32, 0.65), 1.0))
    if name in ("jupiter", "saturn"):  # small eddies all over
        for _ in range(60 if name == "jupiter" else 20):
            la = rng.uniform(-60, 60); lo = rng.uniform(-180, 180)
            storms.append((ll2v(math.radians(la), math.radians(lo)), rng.uniform(0.01, 0.03),
                           rng.choice([-1.5, 1.5]), None, 0))
    for c, rad, stg, _, _ in storms:
        Q = swirl(Q, c, rad, stg)
    # shear turbulence: stretched along longitude, strongest at band edges
    st = np.stack([np.cos(LON) * 2, np.sin(LON) * 2, np.sin(LAT) * 30], -1)
    shear = nz.fbm(st, 1.0, 4, k=90)
    Q = nz.warp(Q, 6, 0.025 * con + 0.004, k=91)
    lat = np.arcsin(np.clip(Q[..., 2], -1, 1)) + 0.02 * shear * con
    # latitude profile: sum of random cosines
    prof = np.zeros_like(lat)
    for f in (7, 11, 17, 26, 38):
        prof += rng.uniform(0.4, 1.0) / f ** 0.6 * np.cos(lat * f + rng.uniform(0, 6.28))
    prof /= np.abs(prof).max()
    bandm = smoothstep(-0.15, 0.25, prof)
    col = lerpc(zone, belt, bandm * con)
    tint = nz.fbm(np.stack([np.cos(LON) * 1.5, np.sin(LON) * 1.5, np.sin(lat) * 14], -1), 1.0, 5, k=92)
    col = lerpc(col, acc, np.clip(0.5 + tint, 0, 1) * 0.5 * con)
    fine = nz.fbm(Q, 25, 4, k=93)
    col = col * (1 + 0.12 * con * fine)[..., None]
    alat = np.abs(np.degrees(LAT))
    col = lerpc(col, polar, smoothstep(50, 72, alat + 6 * nz.fbm(P, 6, 4, k=94)) * (0.8 if name != "uranus" else 0.6))
    if name == "saturn":  # north polar hexagon
        colat = 90 - np.degrees(LAT)
        a = np.mod(LON, math.pi / 3) - math.pi / 6
        rh = 14.0 * math.cos(math.pi / 6) / np.cos(a)
        col = lerpc(col, np.array([0.50, 0.58, 0.62]), smoothstep(rh + 1, rh - 1, colat) * 0.7)
    if name in ("neptune",):  # high white cirrus
        ci = nz.fbm(np.stack([np.cos(LON) * 3, np.sin(LON) * 3, np.sin(LAT) * 45], -1), 1.0, 4, k=96)
        col = lerpc(col, np.array([0.92, 0.94, 0.98]), smoothstep(0.25, 0.45, ci) * 0.9)
    for c, rad, _, sc, w in storms:
        if sc is None:
            continue
        ang = np.arccos(np.clip(P @ c, -1, 1))
        col = lerpc(col, np.array(sc), smoothstep(rad * 1.1, rad * 0.5, ang) * 0.85 * min(w, 1))
    em = np.zeros(col.shape)
    if A.get("selfglow"):
        hot = ll2v(0, math.radians(30))  # hot spot advected east of the substellar point
        T = 0.35 + 0.65 * np.clip(P @ hot, 0, 1) + 0.08 * fine
        em = (T[..., None] ** 3) * np.array([0.9, 0.28, 0.06]) * 0.6
    return col, em



def cloud_map(pl):
    """Cloud cover 0..1: circulation bands (ITCZ, subtropical clear belt, storm tracks), cyclones
    spun the right way per hemisphere, stretched cirrus and cellular cumulus texture."""
    A, P, LAT, LON = pl["A"], pl["P"], pl["LAT"], pl["LON"]
    if not A.get("clouds"):
        return None
    nz = pl["noise"]
    rng = np.random.default_rng(int(A["R"]) + 31)
    Q = P.copy()
    for _ in range(int(10 + 8 * A["clouds"])):  # extratropical cyclones and a few tropical storms
        la = rng.choice([-1, 1]) * rng.uniform(35, 65) if rng.uniform() < 0.8 else rng.choice([-1, 1]) * rng.uniform(10, 22)
        c = ll2v(math.radians(la), rng.uniform(-math.pi, math.pi))
        rad = rng.uniform(0.08, 0.2) if abs(la) > 30 else rng.uniform(0.03, 0.06)
        Q = swirl(Q, c, rad, -np.sign(la) * rng.uniform(2.5, 5.0))
    Q = nz.warp(Q, 2.5, 0.12, k=80)
    lat = np.degrees(LAT)
    if A.get("locked"):  # convective cloud deck over the substellar point
        band = 0.5 * (P @ ll2v(0, 0)) - 0.15
    else:
        band = (0.22 * np.exp(-(lat / 7) ** 2) - 0.18 * np.exp(-((np.abs(lat) - 24) / 8) ** 2)
                + 0.12 * np.exp(-((np.abs(lat) - 55) / 12) ** 2))
    base = nz.fbm(Q, 3.0, 6, k=81)
    st = np.stack([np.cos(LON) * 4, np.sin(LON) * 4, np.sin(LAT) * 22], -1)
    cir = nz.fbm(nz.warp(st / 4, 2, 0.1, k=84), 4.0, 5, k=85)
    cell = nz.fbm(Q, 40, 3, k=86)
    cov = base + band + (A["clouds"] - 0.5) * 0.35
    thick = smoothstep(0.02, 0.30, cov + 0.10 * cell)
    thin = smoothstep(0.15, 0.45, cir) * 0.45 * smoothstep(-0.3, 0.0, cov)
    c = np.clip(np.maximum(thick * (0.75 + 0.25 * smoothstep(-0.2, 0.3, cell)), thin), 0, 1)
    return c * 0.95


# ---------------------------------------------------------------- rendering (HDR, linear light)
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


def srgb2lin(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def lin2srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def tonemap(x, exposure=1.0):
    """ACES filmic fit (Narkowicz 2015), then sRGB encoding."""
    x = np.maximum(x * exposure, 0)
    y = (x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14)
    return lin2srgb(y)


def sky_optics(A, real=False):
    """Optics for the archetype. real=True uses the true scale height (close and orbital views);
    otherwise the exaggerated visual one that lets a whole globe show its limb."""
    S = SKY.get(A["name"])
    if S is None or A["atm"] <= 0.001 and A["name"] != "pluto":
        return None
    H = S["H"]
    if real:
        H = min(H, max(scale_height_km(A) / A["R"], 0.0008))
    bR = S["tR"] * RAY / H
    bM = S["tM"] / H
    bA = np.array(S["ab"]) / H
    mie = np.array(S["mie"])
    ext = bR + bM + bA
    return dict(H=H, bR=bR, bM=bM, mie=mie, ext=ext, gM=S["gM"], top=1 + 8 * H,
                tau=S["tR"] * RAY + S["tM"] + np.array(S["ab"]),
                scat=(S["tR"] * RAY + S["tM"] * mie))


def _sun_od(p, L, O, m=6):
    """Optical depth (density path, planet radii) from points p toward the sun; inside the
    planet the density blows up, which gives the geometric shadow with a soft edge."""
    b = p @ L
    c = (p * p).sum(-1) - O["top"] ** 2
    t_exit = -b + np.sqrt(np.clip(b * b - c, 0, None))
    ds = t_exit / m
    od = np.zeros(len(p))
    for k in range(m):
        q = p + L * ((k + 0.5) * ds)[:, None]
        hq = np.sqrt((q * q).sum(-1)) - 1
        od += np.where(hq >= 0, np.exp(-np.clip(hq, 0, None) / O["H"]), 60.0) * ds
    return od


def starfield(Hh, W, seed=7, density=1.0, milky=True):
    """Linear HDR star background: power-law brightness, black-body-ish tints, a faint band."""
    rng = np.random.default_rng(seed)
    img = np.zeros((Hh, W, 3))
    n = int(Hh * W * 0.0025 * density)
    ys = rng.integers(0, Hh, n); xs = rng.integers(0, W, n)
    b = (rng.pareto(1.8, n) + 1) ** 1.5 * 0.006
    t = rng.uniform(0, 1, n)
    tint = np.stack([0.75 + 0.35 * t, 0.85 + 0.1 * t, 1.15 - 0.4 * t], -1)
    np.add.at(img, (ys, xs), b[:, None] * tint)
    big = b > 0.25
    glow = np.zeros_like(img)
    np.add.at(glow, (ys[big], xs[big]), (b[big, None] * tint[big]))
    img += ndimage.gaussian_filter(glow, (1.6, 1.6, 0)) * 3
    if milky:
        nz = Noise(seed + 1)
        yy, xx = np.mgrid[0:Hh, 0:W] / max(Hh, W)
        ang = rng.uniform(-0.6, 0.6)
        d = (yy - 0.5) * math.cos(ang) - (xx - 0.5) * math.sin(ang) + rng.uniform(-0.2, 0.2)
        Pz = np.stack([xx * 3, yy * 3, np.full_like(xx, 0.5)], -1)
        cl = nz.fbm(Pz, 1.0, 6, k=1)
        dust = nz.fbm(Pz, 2.5, 5, k=2)
        band = np.exp(-(d / 0.12) ** 2) * np.clip(0.5 + cl, 0, 1.5)
        band *= np.clip(1 - 1.6 * np.clip(dust, 0, None) * np.exp(-(d / 0.05) ** 2), 0.15, 1)
        img += band[..., None] * np.array([0.020, 0.018, 0.022])
        neb = np.clip(nz.fbm(Pz, 1.2, 5, k=3) - 0.15, 0, None)
        nm = np.ones((Hh, W))
        nm = nm[..., None] * (1 + 0 * img)
        dens = np.clip(band * 6, 0, 1)[..., None]
        extra = rng.uniform(0, 1, (Hh, W)) < 0.004 * dens[..., 0]
        img[extra] += rng.uniform(0.01, 0.05, (extra.sum(), 1))
    return img


def cam_basis(view):
    la0, lo0 = map(math.radians, view)
    c = ll2v(la0, lo0); e = np.array([-math.sin(lo0), math.cos(lo0), 0.0])
    n = np.cross(c, e)
    return c, e, n


def ring_alpha(name, r):
    a = np.zeros_like(r); col = np.zeros(r.shape + (3,))
    for r0, r1, op, rgb in RINGS.get(name, []):
        m = (r >= r0) & (r < r1)
        a = np.where(m, op, a); col[m] = rgb
    if name in RINGS:
        nz = np.random.default_rng(5)
        f = np.zeros_like(r)
        for k in range(30):
            f += nz.uniform(0.3, 1) * np.sin(r * nz.uniform(80, 900) + nz.uniform(0, 6))
        a = np.clip(a * (0.8 + 0.25 * f / 8), 0, 0.97)
    return a, col


def atmosphere_rays(org, dirs, tmax, L, O, n=14):
    """Single scattering along arbitrary rays (planet frame, radii). Returns in-scattered
    radiance (sun irradiance = 1) and view transmittance, both (M,3)."""
    mu = -(dirs @ -L)  # cos of the angle between light travel (-L) and the ray back to the eye (-d)
    mu = (dirs @ L) * 1.0
    pR = (3 / (16 * math.pi) * (1 + mu * mu))[:, None]
    g = np.asarray(O["gM"], float)
    pM = (1 - g * g) / (4 * math.pi * (1 + g * g - 2 * g * mu[:, None]) ** 1.5)
    ds = tmax / n
    od = np.zeros((len(org), 3)); ins = np.zeros((len(org), 3))
    sc = O["bR"] * pR + O["bM"] * O["mie"] * pM
    for k in range(n):
        p = org + dirs * ((k + 0.5) * ds)[:, None]
        hgt = np.sqrt((p * p).sum(-1)) - 1
        rho = np.exp(-np.clip(hgt, 0, None) / O["H"])
        Ts = np.exp(-_sun_od(p, L, O)[:, None] * O["ext"])
        half = od + (rho * ds)[:, None] * O["ext"] * 0.5
        ins += (rho * ds)[:, None] * sc * np.exp(-half) * Ts
        od += (rho * ds)[:, None] * O["ext"]
    return ins * math.pi, np.exp(-od)


def _ring_n(name):
    return np.array([0.0, 0.0, 1.0])


def render_rays(pl, col, em, ocean, clouds, o, d, Lw, real_atm=False):
    """Shade rays (planet frame, unit radius, z = spin axis) against the planet, its atmosphere
    and rings. Returns radiance (N,3), background transmittance (N,3) and coverage (N,)."""
    A, h = pl["A"], pl["h"]
    name = A["name"]
    O = sky_optics(A, real_atm)
    gas = A["tect"] == "gas"
    deck = A.get("deck") or name == "venus"
    N_ = len(o)
    rad = np.zeros((N_, 3)); Tbg = np.ones((N_, 3)); cover = np.zeros(N_)
    b = (o * d).sum(-1); c0 = (o * o).sum(-1)
    disc = b * b - (c0 - 1)
    sq = np.sqrt(np.clip(disc, 0, None))
    t_hit = -b - sq
    hit = (disc > 0) & (t_hit > 0)
    if hit.any():
        p = o[hit] + d[hit] * t_hit[hit][:, None]
        V = -d[hit]
        lat = np.arcsin(np.clip(p[:, 2], -1, 1)); lon = np.arctan2(p[:, 1], p[:, 0])
        geo = p @ Lw
        C = srgb2lin(deck_map(pl, lat, lon) if deck else sample(col, lat, lon))
        if not (gas or deck):
            nzp = pl["noise"]
            C = C * (1 + 0.07 * nzp.perlin(p[:, 0] * 300, p[:, 1] * 300, p[:, 2] * 300)
                     + 0.05 * nzp.perlin(p[:, 0] * 1300, p[:, 1] * 1300, p[:, 2] * 1300))[:, None]
        E = sample(em, lat, lon)
        OC = sample(ocean, lat, lon)
        if gas or deck:
            Nn = p
        else:
            exag = {"moon": 4, "europa": 8, "mars": 4, "venus": 6, "lava": 6, "mercury": 4, "callisto": 4,
                    "enceladus": 3, "io": 6, "pluto": 5, "ganymede": 6}.get(name, 5)
            gg = pl.setdefault("_grad", {})
            if exag not in gg:
                gg[exag] = normals_world(np.where(ocean > 0, 0, h), A["R"], pl["LAT"], exag)
            gx, gy = gg[exag]
            GX = sample(gx, lat, lon); GY = sample(gy, lat, lon)
            ep = np.stack([-np.sin(lon), np.cos(lon), np.zeros_like(lon)], -1)
            np_ = np.stack([-np.sin(lat) * np.cos(lon), -np.sin(lat) * np.sin(lon), np.cos(lat)], -1)
            Nn = p - GX[:, None] * ep - GY[:, None] * np_
            Nn /= np.linalg.norm(Nn, axis=-1, keepdims=True) + 1e-9
        lam = np.clip(Nn @ Lw, 0, 1)
        mu = np.clip((p * V).sum(-1), 1e-3, 1)
        mu0 = np.clip(geo, 0, 1)
        if O is not None:
            Ts = np.exp(-_sun_od(p * (1 + (3 * O["H"] if deck else 0.0005)), Lw, O)[:, None] * O["ext"])
            amb = (diffuse_sky(O, max(5.0, 30.0)) * 1.2 + (1 - np.exp(-O["tau"])) * O["scat"] / (O["tau"] + 1e-6) * 0.1) \
                * np.clip(geo + 0.25, 0, 1)[:, None]
        else:
            Ts = np.ones((len(p), 3)); amb = np.zeros((len(p), 3))
        if O is None:
            shade = lam * (0.4 + 0.6 * 2 * mu0 / (mu0 + mu + 1e-6) * smoothstep(0.0, 0.05, mu0))
            direct = shade[:, None]
        elif gas or deck:
            k = 0.85 if gas else 0.9
            direct = (mu0 ** k * mu ** (k - 1))[:, None] * np.clip(geo * 8, 0, 1)[:, None]
        else:
            direct = lam[:, None] * smoothstep(-0.02, 0.06, geo)[:, None]
        r = C * (direct * Ts + amb)
        if OC.max() > 0:
            Hv = Lw[None, :] + V; Hv /= np.linalg.norm(Hv, axis=-1, keepdims=True)
            NH = np.clip((Nn * Hv).sum(-1), 0, 1)
            NV = np.clip((Nn * V).sum(-1), 0, 1)
            F = 0.02 + 0.98 * (1 - NV) ** 5
            a2 = 0.004
            D = a2 / (math.pi * ((NH * NH) * (a2 - 1) + 1) ** 2)
            glint = D * 0.25 * F / np.maximum(NV, 0.05) * lam * 0.6
            r = r * (1 - OC[:, None] * F[:, None]) + OC[:, None] * (glint[:, None] * Ts + F[:, None] * amb * 2)
        if clouds is not None:
            CL = sample(clouds, lat, lon)
            off = 0.004 * (Lw[None, :] - geo[:, None] * p)
            ps = p + off; ps /= np.linalg.norm(ps, axis=-1, keepdims=True)
            CS = sample(clouds, np.arcsin(np.clip(ps[:, 2], -1, 1)), np.arctan2(ps[:, 1], ps[:, 0]))
            r = r * (1 - 0.75 * CS)[:, None]
            cl_shade = (0.25 + 0.75 * mu0 + 0.25 * (CL - CS)) * np.clip(geo * 6 + 0.1, 0, 1)
            crad = 0.85 * (cl_shade[:, None] * Ts + amb * 1.5)
            r = r * (1 - CL[:, None]) + CL[:, None] * crad
        night = 1 - smoothstep(-0.1, 0.05, geo)
        if name in ("lava", "io", "hotjupiter"):
            r = r + E * (0.6 + 0.6 * night[:, None])
        else:
            r = r + E * night[:, None] * 0.5
        if name in RINGS and abs(Lw[2]) > 1e-4:  # ring shadow on the planet
            t = -p[:, 2] / Lw[2]
            q = p + t[:, None] * Lw[None, :]
            al, _ = ring_alpha(name, np.linalg.norm(q, axis=-1))
            r = r * (1 - np.where(t > 0, al, 0))[:, None]
        rad[hit] = r
        Tbg[hit] = 0; cover[hit] = 1
    if O is not None:
        discA = b * b - (c0 - O["top"] ** 2)
        sqA = np.sqrt(np.clip(discA, 0, None))
        tA0 = np.clip(-b - sqA, 0, None); tA1 = -b + sqA
        if deck:
            dd = b * b - (c0 - (1 + 3 * O["H"]) ** 2)
            td = -b - np.sqrt(np.clip(dd, 0, None))
            tA1 = np.where(hit & (dd > 0) & (td > 0), td, np.where(hit, t_hit, tA1))
        else:
            tA1 = np.where(hit, t_hit, tA1)
        inA = (discA > 0) & (tA1 > tA0)
        if inA.any():
            ins, Tv = atmosphere_rays(o[inA] + d[inA] * tA0[inA][:, None], d[inA], tA1[inA] - tA0[inA], Lw, O)
            rad[inA] = rad[inA] * Tv + ins
            Tbg[inA] = Tbg[inA] * Tv
    if name in RINGS:
        dz = d[:, 2]
        tr = np.where(np.abs(dz) > 1e-6, -o[:, 2] / np.where(np.abs(dz) > 1e-6, dz, 1), -1)
        q = o + d * tr[:, None]
        rq = np.linalg.norm(q, axis=-1)
        al, rc = ring_alpha(name, rq)
        vis = (tr > 0) & (al > 0) & (~hit | (tr < t_hit))
        if vis.any():
            qv = q[vis]
            bb = qv @ Lw; cc2 = (qv * qv).sum(-1) - 1
            shadow = (bb < 0) & (bb * bb - cc2 > 0)
            lit_side = np.sign(Lw[2]) == np.sign(o[vis, 2])
            aL = abs(Lw[2])
            base = srgb2lin(rc[vis])
            av = al[vis]
            rr_ = np.where(lit_side[:, None], base * (0.25 + aL) * 0.9,
                           base * (1 - av)[:, None] * 0.6 * (0.2 + aL)) * (~shadow)[:, None]
            rad[vis] = rad[vis] * (1 - av)[:, None] + av[:, None] * rr_
            Tbg[vis] = Tbg[vis] * (1 - av)[:, None]
            cover[vis] = np.maximum(cover[vis], av)
    return rad, Tbg, cover


def render_planet(pl, col, em, ocean, clouds, bg, center, rpx, view=(15, -30), sun=None, exposure=None):
    """Orthographic planet drawn into the linear HDR canvas bg (copy returned). sun is a direction
    in camera space (x right, y up, z toward the viewer); tidally locked worlds take it from their
    substellar point when sun is None."""
    A = pl["A"]; name = A["name"]
    out = bg.copy()
    Hc, Wc = out.shape[:2]
    cx, cy = center
    O = sky_optics(A)
    reach = max(O["top"] if O else 1.0, max((r[1] for r in RINGS.get(name, [])), default=1.0)) * 1.02
    x0, x1 = max(0, int(cx - reach * rpx)), min(Wc, int(cx + reach * rpx) + 1)
    y0, y1 = max(0, int(cy - reach * rpx)), min(Hc, int(cy + reach * rpx) + 1)
    if x0 >= x1 or y0 >= y1:
        return out
    yy, xx = np.mgrid[y0:y1, x0:x1]
    u = ((xx + 0.5 - cx) / rpx).ravel(); v = (-(yy + 0.5 - cy) / rpx).ravel()
    keep = u * u + v * v < reach * reach
    c, e, n = cam_basis(view)
    if sun is None:
        if A.get("locked"):
            s = ll2v(0, 0)
            sun = (s @ e, s @ n, s @ c)
            if sun[2] < 0.2:
                sun = (-0.55, 0.35, 0.76)
        else:
            sun = (-0.55, 0.35, 0.76)
    L = unit(sun)
    Lw = L[0] * e + L[1] * n + L[2] * c
    o = (u[keep, None] * e + v[keep, None] * n + 20.0 * c)
    d = np.broadcast_to(-c, o.shape).copy()
    rad, Tbg, cover = render_rays(pl, col, em, ocean, clouds, o, d, Lw)
    reg = out[y0:y1, x0:x1].reshape(-1, 3)
    sub = reg[keep]
    reg[keep] = sub * Tbg + rad
    out[y0:y1, x0:x1] = reg.reshape(y1 - y0, x1 - x0, 3)
    return out


def look_basis(fwd, up_hint=(0, 0, 1)):
    f = unit(fwd)
    r = np.cross(f, up_hint)
    if np.linalg.norm(r) < 1e-6:
        r = np.cross(f, [0, 1, 0])
    r = unit(r); u = np.cross(r, f)
    return f, r, u


def render_persp(pl, col, em, ocean, clouds, cam, fwd, W=1920, H=1080, fov=60.0, sun_w=None, up=(0, 0, 1),
                 bg=None, star=None, real_atm=True):
    """Perspective view from cam (planet frame, radii) looking along fwd: approach shots, low
    orbit with the curved limb, a moon's sky. sun_w: direction to the star in the planet frame."""
    f, r, u = look_basis(fwd, up)
    t = math.tan(math.radians(fov / 2))
    yy, xx = np.mgrid[0:H, 0:W]
    sx = ((xx + 0.5) / W * 2 - 1) * t; sy = (1 - (yy + 0.5) / H * 2) * t * H / W
    d = f[None, None, :] + sx[..., None] * r + sy[..., None] * u
    d = (d / np.linalg.norm(d, axis=-1, keepdims=True)).reshape(-1, 3)
    o = np.broadcast_to(np.asarray(cam, float), d.shape).copy()
    Lw = unit(sun_w if sun_w is not None else (1, -0.4, 0.3))
    if bg is None:
        bg = starfield(H, W, seed=21, milky=True)
    if star is not None:
        bg = draw_star(bg, d.reshape(H, W, 3), Lw, *star)
    rad, Tbg, cover = render_rays(pl, col, em, ocean, clouds, o, d, Lw, real_atm)
    return (bg.reshape(-1, 3) * Tbg + rad).reshape(H, W, 3)


def draw_star(bg, dirs, Lw, cls="G", rdeg=0.27, glare=1.0):
    """The star's photosphere (limb darkened) and a glare halo, seen along per-pixel dirs."""
    col = star_rgb(STAR_T.get(cls, 5800))
    ang = np.degrees(np.arccos(np.clip(dirs @ Lw, -1, 1)))
    x = ang / rdeg
    mu = np.sqrt(np.clip(1 - x * x, 0, 1))
    disc = (x < 1) * (1 - 0.6 * (1 - mu))
    halo = glare * (0.6 * np.exp(-x / 1.5) + 0.08 * np.exp(-x / 12) + 0.01 * np.exp(-ang / 15))
    return bg + (disc * 80 + halo)[..., None] * col


def deck_map(pl, lat, lon):
    """Opaque cloud deck colour (Venus sulfuric clouds, Titan haze) at given lat/lon."""
    name = pl["A"]["name"]
    nz = pl["noise"]
    P = np.stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], -1)
    if name == "venus":  # faint dark Y / chevron from the superrotation
        Q = nz.warp(P, 2, 0.15, k=101)
        chev = np.cos(lon * 1 + 3.2 * np.abs(np.sin(lat)))
        t = 0.5 + 0.25 * chev + 0.25 * nz.fbm(Q, 3, 5, k=102)
        c = lerpc(np.array([0.92, 0.86, 0.70]), np.array([0.80, 0.70, 0.52]), np.clip(t, 0, 1) * 0.6)
        return c
    # titan: uniform orange, darker north hood
    t = smoothstep(20, 70, np.degrees(lat))
    c = lerpc(np.array([0.82, 0.58, 0.30]), np.array([0.62, 0.42, 0.22]), t * 0.6)
    return c * (0.97 + 0.04 * nz.fbm(P, 3, 3, k=103))[..., None]


def render_globe(pl, col, em, ocean, clouds, size=900, view=(15, -30), sun=None, exposure=1.3):
    name = pl["A"]["name"]
    ringed = name in RINGS
    S = size
    T = int(S * (2.5 if ringed else 1.16))
    bg = starfield(T, T, seed=3, milky=False)
    img = render_planet(pl, col, em, ocean, clouds, bg, (T / 2, T / 2), S / 2, view, sun)
    return tonemap(img, exposure)


def sky_colors(A, H, sun_el=20.0):
    """Sky gradient (linear, sun = 1) from the archetype's optics: horizon at the bottom row.
    Uses airmass X(el) (Kasten-Young) and a single-scatter column."""
    O = sky_optics(A)
    el = np.linspace(55, 0.3, H)
    if O is None:
        return np.zeros((H, 3))
    def X(e):
        return 1 / (np.sin(np.radians(e)) + 0.50572 * (e + 6.07995) ** -1.6364)
    m = X(el)[:, None]; ms = X(sun_el)
    alb = O["scat"] / (O["tau"] + 1e-6)
    sky = alb * (1 - np.exp(-O["tau"] * m)) * np.exp(-O["tau"] * ms * 0.35) * 0.9
    return sky


def sun_light(A, sun_el=20.0):
    """Direct and diffuse illumination at the ground (linear rgb)."""
    O = sky_optics(A)
    if O is None:
        return np.ones(3), np.zeros(3)
    ms = 1 / (math.sin(math.radians(sun_el)) + 0.50572 * (sun_el + 6.07995) ** -1.6364)
    direct = np.exp(-O["tau"] * ms)
    alb = O["scat"] / (O["tau"] + 1e-6)
    diffuse = alb * (1 - np.exp(-O["tau"] * ms)) * 0.55 + 0.03
    return direct, diffuse


# ---------------------------------------------------------------- ground views (base sites)
STAR_T = {"M": 3200, "K": 4600, "G": 5800, "F": 6700, "A": 9000}
# star class and apparent angular radius (deg) as seen from each archetype
SITE_STAR = {"earthlike": ("G", 0.27), "superearth": ("G", 0.3), "ocean": ("G", 0.3), "hycean": ("M", 0.9),
             "snowball": ("G", 0.22), "eyeball": ("M", 1.3), "desert": ("K", 0.4), "carbon": ("G", 0.35),
             "mars": ("G", 0.18), "venus": ("G", 0.37), "moon": ("G", 0.27), "mercury": ("G", 0.7),
             "lava": ("K", 7.0), "deadworld": ("K", 0.35), "europa": ("G", 0.05), "io": ("G", 0.05),
             "ganymede": ("G", 0.05), "callisto": ("G", 0.05), "titan": ("G", 0.028), "enceladus": ("G", 0.028),
             "pluto": ("G", 0.007)}
# what hangs in the sky: (archetype, angular radius deg, azimuth from the look direction, elevation)
SKY_BODY = {"europa": ("jupiter", 6.0, 22, 24), "io": ("jupiter", 9.5, -18, 30),
            "ganymede": ("jupiter", 4.0, 25, 20), "callisto": ("jupiter", 2.2, 20, 16),
"enceladus": ("saturn", 15.0, 10, 30),
            "moon": ("earthlike", 1.0, 18, 10), "earthlike": ("moon", 0.26, 25, 22),
            "deadworld": ("moon", 0.7, 18, 26), "desert": ("callisto", 0.5, 28, 30),
            "ocean": ("io", 0.6, 25, 20), "mercury": (None, 0, 0, 0)}
MU_GAS = {"mars": 44, "venus": 44, "titan": 28, "hycean": 4, "carbon": 20, "lava": 40}


def star_rgb(T):
    """Black-body colour at 610/550/465 nm, normalised to green = 1 (linear)."""
    lam = np.array([610e-9, 550e-9, 465e-9])
    b = 1 / (lam ** 5 * (np.exp(1.4388e-2 / (lam * T)) - 1))
    return b / b[1]


def scale_height_km(A):
    return 8.5 * (A["temp"] / 288) * (G_EARTH / A["g"]) * (29 / MU_GAS.get(A["name"], 29))


def airmass(el_deg):
    e = np.clip(el_deg, 0.0, 90)
    return 1 / (np.sin(np.radians(e)) + 0.50572 * (e + 6.07995) ** -1.6364)


def sky_dir(O, el_deg, cos_th, sun_el):
    """Plane-parallel single-scattering sky radiance (sun irradiance = 1, linear rgb) seen at
    elevation el_deg, cos_th from the sun. Multiple scattering is folded in as a flat lift."""
    el_deg = np.asarray(el_deg, float); cos_th = np.asarray(cos_th, float)
    shp = np.broadcast(el_deg, cos_th).shape
    if O is None:
        return np.zeros(shp + (3,))
    mv = airmass(np.maximum(el_deg, 0.3))[..., None]
    ms = float(airmass(max(sun_el, 0.5)))
    tau = O["tau"]
    tR = O["tau"] * 0 + (O["scat"] - O["mie"] * (O["bM"] * O["H"]))  # rayleigh part of the column
    tM = O["mie"] * (O["bM"] * O["H"])
    c = cos_th[..., None]
    pR = 3 / (16 * math.pi) * (1 + c * c)
    g = np.asarray(O["gM"], float)
    pM = (1 - g * g) / (4 * math.pi * (1 + g * g - 2 * g * c) ** 1.5)
    sp = tR * pR + tM * pM
    dm = mv - ms
    a = np.exp(-tau * ms); b = np.exp(-tau * mv)
    F = np.where(np.abs(dm) < 1e-3, tau * mv * b, mv * (a - b) / np.where(np.abs(dm) < 1e-3, 1, dm))
    single = math.pi * sp / (tau + 1e-9) * F
    night = smoothstep(-6, 4, sun_el)
    return (single * 1.2 + diffuse_sky(O, sun_el)) * night


def diffuse_sky(O, sun_el):
    """Multiply scattered (two-stream) radiance: what lights Titan's and Venus's surfaces and
    keeps thick hazes glowing instead of black."""
    tau = O["tau"]
    w = O["scat"] / (tau + 1e-9)
    Td = w ** 3 / (1 + 0.75 * tau * (1 - np.asarray(O["gM"], float)))
    return Td * (1 - np.exp(-tau)) * max(math.sin(math.radians(max(sun_el, 0.5))), 0.05) ** 0.5 * 0.3


SLOPE_RMS = {"moon": 7, "mercury": 7, "mars": 5, "venus": 4, "desert": 4, "earthlike": 12, "superearth": 9,
             "ocean": 12, "snowball": 5, "europa": 5, "enceladus": 6, "callisto": 8, "ganymede": 7, "io": 5,
             "titan": 4, "pluto": 8, "lava": 6, "carbon": 6, "deadworld": 6, "eyeball": 9, "hycean": 3}


def _octaves(nz, X, Y, lmin, lmax, s1, l_src, Hs, ridge_w, k0=0, slope_deg=8):
    """Fractal detail between wavelengths lmax..lmin (same units as X,Y). Amplitude follows the
    global map's structure function s1*(l/l_src)^Hs at large scales and a measured RMS slope
    (tan(slope) at 10 m, Hurst 0.85) at small scales, whichever is smaller."""
    out = np.zeros_like(X)
    l = lmax; k = k0
    ts = math.tan(math.radians(slope_deg))
    while l >= lmin * 0.999:
        ki = int(round(math.log2(l_src / l)))
        n = nz.perlin(X / l + ki * 17.31, Y / l - ki * 7.7, np.full_like(X, 0.37 + 0.1 * ki))
        r = 1 - np.abs(n) * 1.6
        amp = min(s1 * (l / l_src) ** Hs, 0.35 * l * ts * (l / 10.0) ** (0.85 - 1))
        out += amp * ((1 - ridge_w) * n + ridge_w * (r - 0.4)) * 0.9
        l /= 2; k += 1
    return out


def _shadow(hm, px, Len, sun_el):
    """Cast shadow on a heightfield (rows = north, cols = east): resample along the sun's
    azimuth and keep a running max of h + s*tan(el) toward the sun (horizon sweep). 1 = lit."""
    n0, n1 = hm.shape
    d = np.array([Len[0], Len[1]]); d = d / (np.linalg.norm(d) + 1e-12)
    t = math.tan(math.radians(max(sun_el, 0.5)))
    # march every cell toward the sun in steps of one cell; 1.5*n steps cover the grid
    ii, jj = np.mgrid[0:n0, 0:n1].astype(float)
    best = np.full(hm.shape, -1e30)
    steps = int(min(1.5 * max(n0, n1), 600))
    s = 1.0
    while s < steps:
        hi = ii + d[1] * s; hj = jj + d[0] * s
        hq = ndimage.map_coordinates(hm, [hi, hj], order=1, mode="nearest")
        best = np.maximum(best, hq - s * px * t)
        s = s * 1.06 + 1
    return smoothstep(-0.6 * px, 0.4 * px, hm - best)


def site_spot(pl, ocean, kind="auto", n=1):
    """A buildable base site with a view: flat ground within ~1 px, high relief within ~10 px.
    kind: land, ocean (open water), shore (land next to water)."""
    h, A = pl["h"], pl["A"]
    Hh, W = h.shape
    hs = ndimage.gaussian_filter(h, 1)
    gy, gx = np.gradient(hs)
    slope = np.hypot(gx, gy) / A["px_km"]
    relief = ndimage.maximum_filter(h, 7, mode="wrap") - ndimage.minimum_filter(h, 7, mode="wrap")
    score = ndimage.gaussian_filter(relief, 2) * np.exp(-slope / 0.01)
    alat = np.abs(np.degrees(pl["LAT"]))
    score *= smoothstep(70, 50, alat)
    wet = ocean > 0.5
    if kind == "auto":
        kind = "ocean" if A["ocean"] > 0.9 and A["liquid"] == "water" else ("shore" if A["name"] == "eyeball" else "land")
    if A["ocean"] > 0 or wet.any():
        near = ndimage.uniform_filter(wet.astype(float), 9, mode="wrap")
        if kind == "ocean" and wet.any():
            score = (wet * near) * (1 + ndimage.gaussian_filter(np.clip(h, 0, None).max() * 0 + relief, 2)) * smoothstep(70, 50, alat)
        elif kind == "shore":
            score *= (~wet) * (near > 0.25) * (near < 0.7)
        else:
            score *= (~wet) * (near < 0.5)
    if A["name"] == "lava":  # near the terminator, on the crust
        score *= np.exp(-(pl["extra"]["cosz"] / 0.25) ** 2) * (pl["extra"]["solid"] > 0.8)
    if A["name"] in ("earthlike", "superearth"):  # temperate, below the snow line
        score *= smoothstep(55, 35, alat) * smoothstep(2.2, 1.2, h)
    if A["name"] == "eyeball":
        cz = pl["P"] @ ll2v(0, 0)
        score *= smoothstep(0.2, 0.5, cz) * smoothstep(0.95, 0.75, cz)
    # candidates: best local scores, then rank by the skyline a 3 m observer would see
    cand = []
    sc = score.copy()
    for _ in range(24):
        r, c = np.unravel_index(np.argmax(sc), sc.shape)
        if sc[r, c] <= 0:
            break
        cand.append((r, c))
        sc[max(r - 12, 0):r + 13, :][:, np.arange(c - 12, c + 13) % W] = 0
    if not cand:
        cand = [np.unravel_index(np.argmax(score), score.shape)]
    Rm = A["R"] * 1000
    best = None; ranked = []
    for r, c in cand:
        la = (0.5 - (r + 0.5) / Hh) * math.pi
        h0 = h[r, c] * 1000 if not (kind == "ocean") else max(h[r, c] * 1000, 0)
        top = []
        for i in range(16):
            az_ = 2 * math.pi * i / 16
            ang = -90.0
            for d in np.geomspace(3000, min(4e5, 2 * math.sqrt(2 * Rm * 9000)), 28):
                rr_ = r - d * math.cos(az_) / (A["px_km"] * 1000)
                cc_ = c + d * math.sin(az_) / (A["px_km"] * 1000 * max(math.cos(la), 0.1))
                hv = ndimage.map_coordinates(h, [[rr_], [cc_]], order=1, mode="grid-wrap")[0] * 1000
                if A["ocean"] > 0:
                    hv = max(hv, 0)
                ang = max(ang, math.degrees(math.atan((hv - h0 - 3 - d * d / (2 * Rm)) / d)))
            top.append(ang)
        top = np.array(top)
        q = np.sum(np.exp(-((top - 5) / 3) ** 2)) + 0.3 * np.sum(top > 0.5)
        ranked.append((q, r, c))
        if best is None or q > best[0]:
            best = (q, r, c)
    if n > 1:
        ranked.sort(key=lambda t: -t[0])
        return [((0.5 - (r_ + 0.5) / Hh) * 180, ((c_ + 0.5) / W - 0.5) * 360, None) for _, r_, c_ in ranked[:n]]
    _, r, c = best
    lat = (0.5 - (r + 0.5) / Hh) * 180; lon = ((c + 0.5) / W - 0.5) * 360
    # look toward the highest ground within 12 px
    win = 12
    rr, cc = np.mgrid[-win:win + 1, -win:win + 1]
    vals = h[np.clip(r + rr, 0, Hh - 1), (c + cc) % W]
    dist = np.hypot(rr, cc) + 1
    i = np.argmax(vals - 0.02 * dist * A["px_km"] * 0)
    dr, dc = rr.ravel()[i], cc.ravel()[i]
    az = math.degrees(math.atan2(dc * math.cos(math.radians(lat)), -dr)) if (dr or dc) else 0.0
    return lat, lon, az


STRATA = {"mars": 9.0, "deadworld": 7.0, "desert": 11.0}  # mean layer thickness, metres


def strata(hm, sl, X, Y, nz, T, strength=0.8, px=None):
    """Layered cliffs (after Hesiod's Strata/StrataTerrace node, method only): where the ground
    climbs several beds within a short run, the height snaps to a staircase of beds of mean
    thickness T. Each bed is a flat tread and a short riser; bed boundaries wobble with
    low-frequency noise so layers dip and pinch out. The staircase is centred on the original
    surface (no net lowering), and mounds or craters smaller than about three beds are left
    alone: the cliff test reads the slope and relief of the surface smoothed over 4 T.
    Returns (height, bed index)."""
    if px is not None:
        hs = ndimage.gaussian_filter(hm, max(2 * T / px, 1.0))
        gy, gx = np.gradient(hs, px)
        sl = np.hypot(gx, gy)
        relief = ndimage.maximum_filter(hs, int(max(8 * T / px, 3))) - ndimage.minimum_filter(hs, int(max(8 * T / px, 3)))
        big = smoothstep(2 * T, 4 * T, relief)
    else:
        big = 1.0
    warp = T * 0.6 * nz.perlin(X / (T * 40), Y / (T * 40), np.full_like(X, 12.7))
    z = (hm + warp) / T
    bed = np.floor(z)
    f = z - bed
    stair = (bed + smoothstep(0.78, 1.0, f) + 0.5 - 0.11) * T - warp  # 0.11 = mean of the riser term
    w = strength * smoothstep(0.25, 0.6, sl) * big
    return hm + (stair - hm) * w, bed


def ground_levels(pl, col, ocean, lat_c, lon_c, az, n=384, px0=0.08, nlev=13, seed=0, em=None):
    """Nested height/colour grids around a camera at (lat_c, lon_c) looking along az (deg from
    north). Level k has n x n cells of px0*2^k metres; each level = cubic upsample of the coarser
    one + the fractal octaves (and craters) only it can resolve, so detail is consistent."""
    A, h = pl["A"], pl["h"]
    if em is None:
        em = np.zeros(col.shape)
    R = A["R"] * 1000.0
    Hh, W = h.shape
    nz = Noise(int(abs(lat_c * 1000 + lon_c * 7)) + seed & 0xFFFF)
    rng = np.random.default_rng(int(abs(lat_c * 7919 + lon_c * 31)) + seed)
    a = math.radians(az)
    la0 = math.radians(lat_c); lo0 = math.radians(lon_c)
    # roughness statistics of the global map around the site
    rc = int((0.5 - lat_c / 180) * Hh); cc = int((lon_c / 360 + 0.5) * W)
    win = np.roll(h, -cc + 32, 1)[max(rc - 32, 0):rc + 32, 0:64] * 1000
    sig = [np.std(win[:, l:] - win[:, :-l]) for l in (1, 2, 4)]
    Hs = float(np.clip(np.polyfit(np.log([1, 2, 4]), np.log(np.maximum(sig, 1e-3)), 1)[0], 0.45, 0.9))
    l_src = A["px_km"] * 1000
    s1 = max(sig[0], 5.0)
    style = {"moon": 0.5, "mercury": 0.5, "callisto": 0.5, "europa": 0.35, "enceladus": 0.35,
             "venus": 0.6, "lava": 0.5, "io": 0.6, "titan": 0.5, "pluto": 0.7, "hycean": 0.3,
             "ocean": 0.9}.get(A["name"], 0.8 if A["tect"] == "plates" else 0.6)
    ridge_w = 0.65 if A["tect"] in ("plates",) or A["name"] in ("mars", "desert", "deadworld", "pluto", "snowball") else 0.15
    airless = A["atm"] < 0.001 or A["name"] == "pluto"
    sat = A["craters"] if A["atm"] < 0.05 else 0.0
    lin_col = srgb2lin(col)
    levels = []
    prev = None
    for k in range(nlev - 1, -1, -1):
        px = px0 * 2 ** k
        size = n * px
        ii, jj = np.mgrid[0:n, 0:n]
        E = (jj + 0.5 - n / 2) * px                # east, metres (camera at the centre)
        Nn = (ii + 0.5 - n / 2) * px               # north, metres
        X, Y = E, Nn
        lat = la0 + Nn / R; lon = lo0 + E / (R * math.cos(la0))
        gr = (0.5 - lat / math.pi) * Hh - 0.5; gc = (lon / (2 * math.pi) + 0.5) * W - 0.5
        if prev is None:
            hm = ndimage.map_coordinates(h, [gr, gc], order=3, mode="grid-wrap") * 1000
            lmax = l_src / 2
        else:
            pp, ppx = prev["hb"], prev["px"]
            pi_ = Nn / ppx + n / 2 - 0.5; pj = E / ppx + n / 2 - 0.5
            hm = ndimage.map_coordinates(pp, [pi_, pj], order=3, mode="nearest")
            lmax = 2 * ppx
        lmin = 2 * px
        rough = 1.0
        if prev is not None:
            gyy, gxx = np.gradient(hm, px)
            rough = np.clip(np.hypot(gxx, gyy) * 2 + 0.6, 0.6, 1.2)
        if lmax >= lmin:
            hm = hm + style * rough * _octaves(nz, X, Y, lmin, lmax, s1, l_src, Hs, ridge_w,
                                               slope_deg=SLOPE_RMS.get(A["name"], 8))
        if A.get("dunes") or A["name"] == "titan":  # dunes: 300 m wavelength crests
            if 40 <= px <= 200 or (k == 0 and False):
                pass
            if px <= 60:
                d = nz.perlin(X / 900, Y / 900, np.full_like(X, 3.3))
                crest = (np.sin((X * 0.9 + Y * 0.3) / 320 * 2 * math.pi + 6 * d) + 1) / 2
                hm = hm + 18 * crest ** 3 * (prev is None or True)
        if sat > 0:  # craters this level can resolve: D in [4px, 8px)
            dmin, dmax = 4 * px, 8 * px if k < nlev - 1 else 4 * l_src
            area = size * size
            cnt = int(min(400, sat * 0.06 * area / dmin ** 2))
            if cnt:
                hp = hm / px
                Dt = A["Dt_km"] * 1000 / px
                for D in sorted(crater_sizes(rng, cnt, dmin, dmax), reverse=True):
                    before = hp.copy()
                    stamp_crater_flat(hp, rng.uniform(0, n), rng.uniform(0, n), D / px, Dt)
                    fresh = rng.uniform(0.1, 1.0) ** (1.5 if A["atm"] > 0.001 else 0.8)  # infill, erosion
                    hp = before + (hp - before) * fresh
                hm = hp * px
        T = STRATA.get(A["name"])
        bed = None
        if T and px <= 2 * T:  # beds where a cell is finer than two beds; finer levels inherit and sharpen them
            hm, bed = strata(hm, None, X, Y, nz, T, px=px)
        rockd = ROCKS.get(A["name"], 0.3)
        rocks = None
        if px <= 1.6 and rockd > 0:  # rocks and boulders, cumulative N(>D) ~ D^-2.5 per m^2
            Dl = 3 * px
            dens = rockd * 0.25 * (Dl / 0.3) ** -2.5 * (1 - 2 ** -2.5)
            p_cell = min(dens * px * px, 0.2)
            imp = (rng.uniform(0, 1, (n, n)) < p_cell) * rng.uniform(0.4, 1.0, (n, n))
            blk = ndimage.grey_dilation(imp, footprint=np.array([[0, 1, 1], [1, 1, 1], [1, 1, 0]], bool))
            facet = 0.75 + 0.25 * nz.perlin(E / px * 0.9, Nn / px * 0.9, np.full_like(E, 7.7))
            rocks = ndimage.gaussian_filter(blk * facet, 0.45)
            if A["ocean"] > 0:
                rocks = rocks * (hm > 0.5)
            hm = hm + rocks * Dl * 0.55
            rocks = np.clip(rocks * 1.4, 0, 1)
        # colour
        cl = np.stack([ndimage.map_coordinates(lin_col[..., c], [gr, gc], order=1, mode="grid-wrap")
                       for c in range(3)], -1)
        oc = ndimage.map_coordinates(ocean, [gr, gc], order=1, mode="grid-wrap")
        tex = 1 + 0.18 * nz.perlin(X / (px * 6), Y / (px * 6), np.full_like(X, 9.1)) \
            + 0.12 * nz.perlin(X / (px * 1.5), Y / (px * 1.5), np.full_like(X, 5.3))
        gyy, gxx = np.gradient(hm, px)
        sl = np.hypot(gxx, gyy)
        cl = ground_material(A, cl, hm, sl, X, Y, nz, px) * tex[..., None]
        if bed is not None:  # alternate bed albedo on exposed faces: hashed per bed, +-15 %
            band = 0.85 + 0.3 * ((np.sin(bed * 12.9898) * 43758.5453) % 1.0)
            cl = cl * (1 + (band - 1) * smoothstep(0.25, 0.7, sl))[..., None]
        hb = hm.copy()  # bare ground: what finer levels inherit (the canopy is a layer, not terrain)
        if A["name"] in ("earthlike", "superearth", "ocean"):  # forest canopy, same at every level
            fmask = smoothstep(0.05, 0.3, nz.perlin(E / 1500, Nn / 1500, np.full_like(E, 1.7))
                               + 0.35 * nz.perlin(E / 300, Nn / 300, np.full_like(E, 2.9))
                               + 0.15 * nz.perlin(E / 60, Nn / 60, np.full_like(E, 3.9)))
            fmask = fmask * smoothstep(0.9, 0.4, sl) * smoothstep(2, 8, hm) * smoothstep(2300, 1500, hm)
            canopy = 16.0 * fmask
            if px <= 3.2:  # individual crowns: ~7 m spacing, rounded tops
                cell = 7.0 / px
                imp = (rng.uniform(0, 1, (n, n)) < min(1.0 / cell ** 2 * 1.3, 0.5)) * rng.uniform(0.6, 1.0, (n, n))
                crown = ndimage.grey_dilation(imp, size=(max(int(cell * 0.8), 1),) * 2)
                crown = ndimage.gaussian_filter(crown, max(cell * 0.25, 0.5))
                canopy = canopy * (0.55 + 0.6 * crown)
            hm = hm + canopy
            leaf = srgb2lin(np.array([0.09, 0.15, 0.07])) * (0.75 + 0.5 * nz.perlin(E / 9, Nn / 9, np.full_like(E, 8.8)))[..., None]
            cl = lerpc(cl, leaf, np.clip(fmask * 1.5, 0, 1))
        if rocks is not None:
            rc = srgb2lin(np.array(ROCK_RGB.get(A["name"], (0.33, 0.31, 0.29))))
            cl = lerpc(cl, rc * (0.8 + 0.4 * rng.uniform(0, 1, (n, n)))[..., None], np.clip(rocks * 1.5, 0, 1))
        water = (oc > 0.5) & (hm < 0) if A["liquid"] in ("water", "methane", "tar") else np.zeros_like(oc, bool)
        if A.get("frozen") or (A["name"] == "eyeball"):
            water = water & (oc > 0.5)
        emi = np.stack([ndimage.map_coordinates(em[..., c], [gr, gc], order=1, mode="grid-wrap") for c in range(3)], -1)
        if A["name"] == "lava" and px <= 400:
            emi = emi * 0.0  # the global crack glow is km-wide here: drop it, draw metre-scale cracks
            pw = (nz.perlin(E / (px * 40), Nn / (px * 40), np.full_like(E, 2.2))
                  + 0.15 * nz.perlin(E / (px * 7), Nn / (px * 7), np.full_like(E, 3.4)))
            crk = np.exp(-(pw / 0.008) ** 2)
            cl = cl * (1 - 0.6 * np.exp(-(pw / 0.05) ** 2))[..., None]  # chilled dark rims
            emi = emi + crk[..., None] * np.array([1.0, 0.32, 0.06]) * 0.9
        lev = dict(h=hm, hb=hb, px=px, size=size, col=cl, water=water, k=k, em=emi)
        levels.append(lev); prev = lev
    levels.sort(key=lambda d: d["k"])
    return levels


ROCKS = {"earthlike": 0.02, "superearth": 0.02, "ocean": 0.05, "moon": 1.0, "mercury": 1.0, "mars": 1.2, "venus": 0.9, "desert": 0.4, "io": 0.6, "deadworld": 0.9,
         "callisto": 0.8, "ganymede": 0.6, "europa": 0.5, "enceladus": 0.2, "pluto": 0.5, "titan": 0.9,
         "lava": 1.2, "carbon": 0.8, "snowball": 0.1, "eyeball": 0.4}
ROCK_RGB = {"mars": (0.28, 0.2, 0.16), "moon": (0.42, 0.41, 0.4), "venus": (0.22, 0.2, 0.19), "io": (0.3, 0.27, 0.2),
            "titan": (0.75, 0.68, 0.58), "europa": (0.8, 0.78, 0.74), "enceladus": (0.95, 0.95, 0.96),
            "lava": (0.06, 0.05, 0.05), "desert": (0.35, 0.25, 0.18), "carbon": (0.1, 0.1, 0.11)}


def ground_material(A, cl, hm, sl, X, Y, nz, px):
    """Per-archetype ground materials at metre scale on top of the global albedo (linear)."""
    name = A["name"]
    rock = srgb2lin(np.array({"moon": (0.55, 0.53, 0.5), "mercury": (0.48, 0.46, 0.44), "mars": (0.42, 0.26, 0.17),
                              "venus": (0.35, 0.3, 0.26), "desert": (0.45, 0.32, 0.22), "io": (0.6, 0.55, 0.4),
                              "titan": (0.4, 0.33, 0.25), "europa": (0.75, 0.72, 0.68)}.get(name, (0.36, 0.34, 0.32))))
    steep = smoothstep(0.45, 0.9, sl)[..., None]
    if name in ("earthlike", "superearth", "ocean", "eyeball"):
        g1 = srgb2lin(np.array([0.30, 0.38, 0.16])); g2 = srgb2lin(np.array([0.22, 0.30, 0.12]))
        straw = srgb2lin(np.array([0.55, 0.50, 0.32])); dirt = srgb2lin(np.array([0.36, 0.30, 0.22]))
        dryness = np.clip(cl.mean(-1, keepdims=True) / (srgb2lin(np.array([0.5])) + 1e-6), 0, 1.5)
        m1 = smoothstep(-0.25, 0.25, nz.perlin(X / 35, Y / 35, np.full_like(X, 6.1)) + 0.5 * nz.perlin(X / 6, Y / 6, np.full_like(X, 6.7)))
        grass = lerpc(g1, g2, m1)
        grass = lerpc(grass, straw, np.clip(smoothstep(0.1, 0.5, nz.perlin(X / 120, Y / 120, np.full_like(X, 7.3))) * dryness[..., 0], 0, 1))
        grass = lerpc(grass, dirt, smoothstep(0.35, 0.55, nz.perlin(X / 25, Y / 25, np.full_like(X, 8.1))) * 0.8)
        grass = grass * (0.8 + 0.4 * nz.perlin(X / (px * 2.5), Y / (px * 2.5), np.full_like(X, 9.9)))[..., None]
        forest = cl * np.array([0.35, 0.45, 0.35])
        f = smoothstep(0.0, 0.25, nz.perlin(X / 400, Y / 400, np.full_like(X, 1.7)) + 0.1 * nz.perlin(X / 40, Y / 40, np.full_like(X, 2.9)))
        g = lerpc(grass, forest, f * smoothstep(0.6, 0.2, sl))
        cl = lerpc(g, rock, steep[..., 0])
        snow = smoothstep(2600, 3400, hm + 300 * nz.perlin(X / 700, Y / 700, np.full_like(X, 4.4)))
        cl = lerpc(cl, np.array([0.85, 0.87, 0.9]), (snow * smoothstep(1.0, 0.6, sl)) if name != "eyeball" else 0 * snow)
        beach = smoothstep(6, 0, hm) * (hm > -2)
        cl = lerpc(cl, srgb2lin(np.array([0.76, 0.7, 0.56])), beach * 0.8)
        return cl
    if name == "snowball":
        return lerpc(cl, rock, steep[..., 0] * 0.8)
    return lerpc(cl, rock * (cl.mean(-1, keepdims=True) / (rock.mean() + 1e-6)) ** 0.5, steep[..., 0] * 0.6)


def _ground_sample(levels, glob, z, X, Y, a, la0, lo0, R, want_col=True):
    """Height (m), shaded radiance and water flag at camera-frame points (X right, Y forward)."""
    E = X * math.cos(a) + Y * math.sin(a); N = -X * math.sin(a) + Y * math.cos(a)
    lev = None
    for L_ in levels:
        if z < 0.4 * L_["size"]:
            lev = L_
            break
    if lev is not None:
        px, n = lev["px"], lev["h"].shape[0]
        ii = N / px + n / 2 - 0.5; jj = E / px + n / 2 - 0.5
        hs = ndimage.map_coordinates(lev["h"], [ii, jj], order=1, mode="nearest")
        if not want_col:
            return hs, None, None
        cs = np.stack([ndimage.map_coordinates(lev["rad"][..., c], [ii, jj], order=1, mode="nearest") for c in range(3)], -1)
        wt = ndimage.map_coordinates(lev["water"].astype(float), [ii, jj], order=1, mode="nearest") > 0.5
        return hs, cs, wt
    gh, rad, ocean, liquid_ok = glob[:4]
    Hg, Wg = gh.shape
    lat = la0 + N / R; lon = lo0 + E / (R * math.cos(la0))
    gr = (0.5 - lat / math.pi) * Hg - 0.5; gc = (lon / (2 * math.pi) + 0.5) * Wg - 0.5
    if len(glob) > 4:  # prefiltered cubic B-spline: smooth ridges instead of linear teeth
        hs = ndimage.map_coordinates(glob[4], [gr, gc], order=3, mode="grid-wrap", prefilter=False) * 1000
    else:
        hs = ndimage.map_coordinates(gh, [gr, gc], order=1, mode="grid-wrap") * 1000
    if not want_col:
        return hs, None, None
    cs = np.stack([ndimage.map_coordinates(rad[..., c], [gr, gc], order=1, mode="grid-wrap") for c in range(3)], -1)
    oc = ndimage.map_coordinates(ocean, [gr, gc], order=1, mode="grid-wrap")
    wt = (oc > 0.5) & (hs < 0) & liquid_ok
    return hs, cs, wt


def best_view_az(levels, glob, cam_h, la0, lo0, R, n_az=48):
    """Scan the horizon: pick the azimuth whose skyline stands 2-9 degrees high, else the highest
    one under 20 degrees; a base wants mountains in view without a wall in the face."""
    best = None
    zs = []
    z = 3.0
    zmax = min(2.2e6, 2 * math.sqrt(2 * R * 12000))
    while z < zmax:
        zs.append(z); z *= 1.04
    zs = np.array(zs)
    out = []; near = []
    for i in range(n_az):
        a = 2 * math.pi * i / n_az
        ang = -90.0; nang = -90.0
        for z in zs:
            hs, _, _ = _ground_sample(levels, glob, z, np.zeros(1), np.full(1, z), a, la0, lo0, R, want_col=False)
            e_ = math.degrees(math.atan((hs[0] - z * z / (2 * R) - cam_h) / z))
            ang = max(ang, e_)
            if z < 400:
                nang = max(nang, e_)
        out.append(ang); near.append(nang)
    out = np.array(out); near = np.array(near)
    q = np.exp(-((out - 5) / 3.5) ** 2) - (out > 14) * 2.0 - np.clip(near - 3, 0, None) * 0.4
    q = q + 0.3 * np.roll(q, 1) + 0.3 * np.roll(q, -1)
    for sh in range(2, n_az * 35 // 360 + 1):  # no wall anywhere across a 70 degree frame
        for sgn in (1, -1):
            q = q - 0.6 * (np.roll(out, sgn * sh) > 14) - 0.3 * np.clip(np.roll(near, sgn * sh) - 6, 0, None)
    i = int(np.argmax(q))
    return math.degrees(2 * math.pi * i / n_az), out


def tonemap_scene(img, key=0.18):
    """Photographic operator for ground views: expose for the ground (log-average of the lower
    half), compress luminance with extended Reinhard so the brightest sky reaches white, keep hue,
    then a gentle filmic S-curve and sRGB."""
    w = np.array([0.2126, 0.7152, 0.0722])
    lum = img @ w
    g = math.exp(float(np.mean(np.log(lum[img.shape[0] // 2:] + 1e-5))))
    e = key / g
    L = lum * e
    Lw = max(float(np.percentile(L, 99.5)), 1.0)
    Ld = L * (1 + L / (Lw * Lw)) / (1 + L)
    out = img * e * (Ld / (L + 1e-9))[..., None]
    out = np.clip(out, 0, None)
    out = np.clip(out, 0, 1)
    out = out * out * (3 - 2 * out) * 0.35 + out * 0.65
    return lin2srgb(out)


def auto_exposure(img, key=0.2):
    """Ground-keyed exposure, capped so the bright sky (95th percentile) stays below white."""
    w = np.array([0.2126, 0.7152, 0.0722])
    lum = img[img.shape[0] // 2:] @ w
    g = math.exp(float(np.mean(np.log(lum + 1e-4))))
    top = np.percentile(img[: img.shape[0] // 3] @ w, 90)
    e = key / g
    if top > 1e-4:
        e = min(e, 1.1 / top)
    return float(np.clip(e, 0.25, 60))


def render_ground(pl, col, em, ocean, lat_c, lon_c, az, out_w=1280, out_h=720, eye=3.0, hfov=70.0,
                  sun_el=None, sun_az=-40.0, star=None, body=None, seed=0, exposure=1.2, levels=None, eye_m=None,
                  clouds_cover=None, proj="persp"):
    """Perspective view from a base site: voxel-space columns over nested levels, global map
    beyond, physical sky with the star disc, a parent planet or moon in the sky, aerial
    perspective, cast shadows, curvature drop. Returns linear HDR."""
    A = pl["A"]
    O = sky_optics(A)
    R = A["R"] * 1000.0
    st_cls, st_r = star or SITE_STAR.get(A["name"], ("G", 0.27))
    srgb_star = star_rgb(STAR_T[st_cls])
    if sun_el is None:
        sun_el = 16.0
        if A.get("locked"):
            sun_el = max(3.0, math.degrees(math.asin(np.clip(ll2v(math.radians(lat_c), math.radians(lon_c)) @ ll2v(0, 0), -1, 1))))
    if levels is None:
        levels = ground_levels(pl, col, ocean, lat_c, lon_c, 0.0, seed=seed, em=em)
    gh = pl["h"]
    la0 = math.radians(lat_c); lo0 = math.radians(lon_c)
    n0 = levels[0]["h"].shape[0]
    cam_h = float(levels[0]["h"][n0 // 2, n0 // 2])
    ocean_site = bool(levels[0]["water"][n0 // 2, n0 // 2])
    if ocean_site:
        cam_h = 0.0
    cam_h += eye if eye_m is None else eye_m
    if az is None:
        az, _ = best_view_az(levels, (gh, None, ocean, False, ndimage.spline_filter(gh, order=3, mode="grid-wrap")),
                             cam_h, la0, lo0, R)
    a = math.radians(az)
    # sun vector in the camera frame: x right, y forward, z up; and in the map frame (east, north, up)
    se, sa = math.radians(sun_el), math.radians(sun_az)
    Lc = np.array([math.cos(se) * math.sin(sa), math.cos(se) * math.cos(sa), math.sin(se)])
    Len = np.array([Lc[0] * math.cos(a) + Lc[1] * math.sin(a), -Lc[0] * math.sin(a) + Lc[1] * math.cos(a), Lc[2]])
    direct = np.exp(-O["tau"] * airmass(sun_el)) if O is not None else np.ones(3)
    direct = direct * srgb_star
    if O is not None:
        amb_sky = sky_dir(O, np.array([60.0]), np.array([math.sin(se) * 0.87]), sun_el)[0] * 1.2 + 0.002
        amb_sky = amb_sky + diffuse_sky(O, sun_el) * 2.0
    else:
        amb_sky = np.full(3, 0.0015)
    amb_sky = amb_sky * srgb_star
    # shade every level (lambert + cast shadow + cheap AO)
    for lev in levels:
        hm, px = lev["h"], lev["px"]
        gy, gx = np.gradient(hm, px)
        nrm = np.stack([-gx, -gy, np.ones_like(hm)], -1); nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
        lam = np.clip(nrm @ Len, 0, 1)
        sh = _shadow(hm, px, Len, sun_el)
        ao = np.clip(1 - (ndimage.gaussian_filter(hm, 4) - hm) / (6 * px), 0.4, 1.0)
        bounce = lev["col"].mean() * direct * max(Lc[2], 0) * 0.35
        rad = lev["col"] * (direct * (lam * sh)[..., None] + amb_sky * (ao * (0.6 + 0.4 * nrm[..., 2]))[..., None]
                            + bounce * (ao * (1.05 - nrm[..., 2]) * 0.5 + 0.06)[..., None])
        if A["name"] == "lava" or A["name"] == "io":
            pass
        lev["rad"] = rad + lev["em"] * 1.5; lev["nrm"] = nrm
    cyl = proj == "cyl"  # cylindrical panorama: each column is an azimuth (wide game backdrops)
    f = out_w / math.radians(hfov) if cyl else (out_w / 2) / math.tan(math.radians(hfov / 2))
    yh = out_h * 0.45
    xs = (np.arange(out_w) + 0.5 - out_w / 2) / f
    # ---------------- sky
    rows = np.arange(out_h) + 0.5
    el = np.degrees(np.arctan((yh - rows) / f))[:, None]
    azc = (((np.arange(out_w) + 0.5 - out_w / 2) / f) if cyl else np.arctan(xs))[None, :]
    az_cols = azc[0]
    cos_th = (np.sin(np.radians(el)) * math.sin(se)
              + np.cos(np.radians(el)) * math.cos(se) * np.cos(azc - sa))
    frame = sky_dir(O, np.broadcast_to(el, (out_h, out_w)), cos_th, sun_el) * srgb_star
    Tsky = np.exp(-O["tau"] * airmass(np.maximum(el, 0.3))[..., None]) if O is not None else np.ones((out_h, 1, 3))
    stars = starfield(out_h, out_w, seed=11, density=1.0, milky=True) * 0.6
    frame = frame + stars * Tsky * (1 - smoothstep(0.0, 0.02, frame.mean(-1, keepdims=True)))
    # parent planet / moon in the sky
    sb = body if body is not None else SKY_BODY.get(A["name"])
    if sb and sb[0]:
        frame = _sky_body(frame, sb, f, yh, out_w, out_h, Lc, O, el, cyl)
    # sun disc + glare (forward scattering is already in the sky; add the photosphere)
    if cyl:
        xsun = out_w / 2 + f * sa if abs(sa) < math.radians(hfov / 2) + 0.05 else None
    else:
        xsun = out_w / 2 + f * math.tan(sa) if abs(sun_az) < 80 else None
    if xsun is not None:
        ysun = yh - f * math.tan(se) / (1.0 if cyl else max(math.cos(sa), 0.2))
        rpx = max(1.2, f * math.radians(st_r))
        yy, xx = np.mgrid[0:out_h, 0:out_w]
        d = np.hypot(xx - xsun, yy - ysun) / rpx
        mu = np.sqrt(np.clip(1 - d * d, 0, 1))
        ld = (1 - 0.6 * (1 - mu)) * (d < 1)
        Ts = np.exp(-O["tau"] * airmass(sun_el)) if O is not None else np.ones(3)
        frame = frame + ld[..., None] * srgb_star * Ts * 60.0
        frame = frame + (np.exp(-d / 3) * 0.25 + np.exp(-d / 25) * 0.04)[..., None] * srgb_star * Ts * (0.3 if O is None else 1.0)
    sky_h = frame[min(int(yh), out_h - 1)].copy()  # horizon colour per column for aerial perspective
    if clouds_cover is None and O is not None and A.get("clouds"):
        cm = cloud_map(pl)
        if cm is not None:
            clouds_cover = float(sample(cm, np.array([math.radians(lat_c)]), np.array([math.radians(lon_c)]))[0])
            clouds_cover = float(np.clip(0.15 + 0.85 * clouds_cover, 0, 0.9))
    if clouds_cover and O is not None:
        frame = sky_clouds(frame, el, azc, sa, se, clouds_cover, direct, amb_sky, O, A, sky_h, seed=seed)
    # ---------------- terrain
    lin_glob = srgb2lin(col)
    ggy, ggx = np.gradient(gh * 1000, A["px_km"] * 1000)
    gn = np.stack([-ggx, ggy, np.ones_like(gh)], -1); gn /= np.linalg.norm(gn, axis=-1, keepdims=True)
    grad = lin_glob * (direct * np.clip(gn @ Len, 0, 1)[..., None] + amb_sky)
    glob = (gh, grad, ocean, A["liquid"] in ("water", "methane", "tar") and not A.get("frozen"),
            ndimage.spline_filter(gh, order=3, mode="grid-wrap"))
    ybuf = np.full(out_w, out_h, dtype=np.int64)
    Hkm = scale_height_km(A)
    z = 0.6
    zmax = min(2.2e6, 2 * math.sqrt(2 * R * 12000))
    wave_nz = Noise(4242)
    sky_blur = ndimage.gaussian_filter(frame, (out_h / 60, out_w / 400, 0))  # rough water blurs its mirror
    while z < zmax:
        if cyl:
            X = np.sin(az_cols) * z; Y = np.cos(az_cols) * z
        else:
            X = xs * z; Y = np.full(out_w, z)
        hs, cs, wt = _ground_sample(levels, glob, z, X, Y, a, la0, lo0, R)
        hs = np.where(wt, 0.0, hs)
        drop = z * z / (2 * R)
        ys = yh - (hs - drop - cam_h) / z * f
        ytop = np.clip(np.ceil(ys), 0, out_h).astype(np.int64)
        draw = ytop < ybuf
        if draw.any():
            cols = np.nonzero(draw)[0]
            if wt[cols].any():  # water: Fresnel sky reflection, sun glitter, deep colour
                wc = cols[wt[cols]]
                xw, yw = X[wc], Y[wc]
                foot = z * 1.0 / f  # metres per pixel at this distance
                sx_ = np.zeros_like(xw); sy_ = np.zeros_like(xw)
                for (kx, ky, lam, ph, sl) in WAVES:
                    if lam < 3 * foot:  # too small to resolve: becomes roughness, not a normal
                        continue
                    arg = (kx * xw + ky * yw) * (2 * math.pi / lam) + ph
                    c_ = np.cos(arg) * sl
                    sx_ += kx * c_; sy_ += ky * c_
                nw = np.stack([-sx_, -sy_, np.ones_like(xw)], -1); nw /= np.linalg.norm(nw, axis=-1, keepdims=True)
                v = np.stack([-xw, -yw, np.full_like(xw, cam_h)], -1); v /= np.linalg.norm(v, axis=-1, keepdims=True)
                rdir = 2 * (nw * v).sum(-1, keepdims=True) * nw - v
                rel = np.degrees(np.arcsin(np.clip(rdir[:, 2], 0.005, 1)))
                rct = rdir @ np.array([Lc[0], Lc[1], Lc[2]])
                # screen-space reflection: the mirrored row of what is already drawn (sky, clouds, hills)
                yr = np.clip((yh - f * np.tan(np.radians(rel))).astype(np.int64), 0, out_h - 1)
                yr = np.minimum(yr, np.maximum(ybuf[wc] - 1, 0))
                refl = sky_blur[yr, wc] if O is not None else np.zeros((len(wc), 3))
                F = 0.02 + 0.98 * (1 - np.clip((nw * v).sum(-1), 0, 1)) ** 5
                hv = v + Lc; hv /= np.linalg.norm(hv, axis=-1, keepdims=True)
                NH = np.clip((nw * hv).sum(-1), 0, 1)
                a2 = 0.01 + 0.05 * smoothstep(0, 1500, z)
                D = a2 / (math.pi * ((NH * NH) * (a2 - 1) + 1) ** 2)
                glit = (D * F * 0.25 / np.maximum(v[:, 2], 0.05))[:, None] * direct * (Lc[2] > 0)
                deep = np.array({"methane": (0.012, 0.009, 0.006), "tar": (0.004, 0.003, 0.002)}.get(A["liquid"], (0.008, 0.035, 0.05)))
                if A["name"] == "hycean":
                    deep = np.array([0.01, 0.045, 0.035])
                body_c = deep * (direct * max(Lc[2], 0.1) + amb_sky * 3)
                cs = cs.copy()
                cs[wc] = F[:, None] * refl + (1 - F[:, None]) * body_c + glit
            if O is not None:
                T = np.exp(-O["tau"][None, :] * ((z / 1000.0) / Hkm * np.exp(-np.clip(hs[cols], 0, None) / 1000 / Hkm))[:, None])
                col_ = cs[cols] * T + sky_h[cols] * (1 - T)
            else:
                col_ = cs[cols]
            top = ytop[cols]; bot = ybuf[cols]
            Ln = bot - top
            rr = np.repeat(top, Ln) + (np.arange(Ln.sum()) - np.repeat(np.cumsum(Ln) - Ln, Ln))
            frame[rr, np.repeat(cols, Ln)] = np.repeat(col_, Ln, axis=0)
            ybuf = np.minimum(ybuf, ytop)
            if ybuf.max() <= 0:
                break
        z += max(0.02, z * 0.004)
    if A["name"] == "titan":  # orange haze reads oversaturated: pull toward grey, lift the floor
        lum = frame.mean(-1, keepdims=True)
        frame = lum + (frame - lum) * 0.55 + 0.04 * lum.mean()
    return frame


_wr = np.random.default_rng(99)
# wind waves: direction near the wind (+x), wavelengths 1.5-40 m, slope amplitude falling with size
WAVES = [(math.cos(t), math.sin(t), lam, ph, 0.03 * (lam / 10) ** -0.35)
         for lam, t, ph in zip(np.geomspace(1.5, 40, 18), _wr.normal(0, 0.55, 18), _wr.uniform(0, 6.28, 18))]


def sky_clouds(frame, el, azc, sa, se, cover, direct, amb, O, A, sky_h, seed=0, base_m=1800.0, thick_m=900.0):
    """A cumulus layer seen from the ground: each sky pixel's ray meets the cloud base at
    t = base/sin(el); density is 2-D fBm thresholded by the local cover; the side toward the sun
    is lit (Henyey-Greenstein silver lining), the far side and the bases darker; aerial
    perspective fades distant clouds into the horizon sky."""
    Hh, W = frame.shape[:2]
    elr = np.radians(np.broadcast_to(el, (Hh, W)))
    az = np.broadcast_to(azc, (Hh, W))
    up = elr > math.radians(0.4)
    t = np.where(up, base_m / np.maximum(np.sin(elr), 1e-3), 0)
    t = np.minimum(t, 1.2e5)
    X = np.sin(az) * np.cos(elr) * t; Y = np.cos(az) * np.cos(elr) * t
    nz = Noise(777 + seed)

    def dens(x, y):
        q = np.stack([x / 9000, y / 9000, np.full_like(x, 0.3)], -1)
        wv = np.stack([nz.fbm(q, 1.0, 3, k=k) for k in (1, 2)], -1)
        q2 = np.stack([x / 2600 + 0.8 * wv[..., 0], y / 2600 + 0.8 * wv[..., 1], np.full_like(x, 0.7)], -1)
        b = nz.fbm(q2, 1.0, 6, k=5)
        return smoothstep(0.42 - cover * 0.75, 0.62 - cover * 0.6, b + 0.35)
    d = dens(X, Y) * up
    sx, sy = math.sin(sa) * math.cos(se), math.cos(sa) * math.cos(se)
    d_sun = dens(X + sx * 500, Y + sy * 500)
    alpha = 1 - np.exp(-4.0 * d * (1 + thick_m / 1000))
    cos_th = np.sin(elr) * math.sin(se) + np.cos(elr) * math.cos(se) * np.cos(az - sa)
    g = 0.6
    hg = (1 - g * g) / (1 + g * g - 2 * g * cos_th) ** 1.5 / 4.0
    lit = np.clip(1.0 - 1.3 * (d_sun - d) - 0.35 * d, 0.15, 1.2)
    sunpart = direct[None, None, :] * (0.95 * lit + 0.35 * hg * (1 - d))[..., None] * max(math.sin(se), 0.25) ** 0.5
    crad = sunpart + amb[None, None, :] * (2.6 * (1.1 - 0.45 * d))[..., None]
    Hkm = scale_height_km(A)
    T = np.exp(-O["tau"][None, None, :] * (t / 1000.0 / Hkm * math.exp(-base_m / 1000 / Hkm))[..., None])
    crad = crad * T + sky_h[None, :, :] * (1 - T)
    return frame * (1 - alpha[..., None]) + crad * alpha[..., None]


def _sky_body(frame, sb, f, yh, W, H, Lc, O, el, cyl=False):
    """Render a whole planet (parent gas giant, a moon) at its angular size in the sky."""
    arch, rdeg, azd, eld = sb
    key = ("_skybody", arch)
    cache = _sky_body.__dict__.setdefault("cache", {})
    if arch not in cache:
        p2 = generate(arch, 3, 1024, erosion=False, log=lambda *_: None)
        c2, e2, o2 = colorize(p2)
        cache[arch] = (p2, c2, e2, o2, cloud_map(p2))
    p2, c2, e2, o2, cl2 = cache[arch]
    be_max = math.degrees(math.atan((yh - 0.1 * H) / f)) - rdeg
    eld = min(eld, max(be_max, 3 + rdeg))
    lim = math.degrees(W / 2 / f) * 0.8 if cyl else 30
    azd = float(np.clip(azd, -lim + rdeg, lim - rdeg)) if rdeg < 25 else azd
    ba, be = math.radians(azd), math.radians(eld)
    b = np.array([math.cos(be) * math.sin(ba), math.cos(be) * math.cos(ba), math.sin(be)])
    if cyl:
        cx = W / 2 + f * ba; cy = yh - f * math.tan(be)
    else:
        cx = W / 2 + f * math.tan(ba); cy = yh - f * math.tan(be) / max(math.cos(ba), 0.2)
    rpx = f * math.radians(rdeg)
    right = unit(np.cross(b, [0, 0, 1])); up = np.cross(right, b)
    Lb = (Lc @ right, Lc @ up, Lc @ -b)
    layer = render_planet(p2, c2, e2, o2, cl2, np.zeros_like(frame), (cx, cy), rpx,
                          view=VIEWS.get(arch, (5, 30)), sun=Lb)
    yy, xx = np.mgrid[0:H, 0:W]
    disc = (np.hypot(xx - cx, yy - cy) < rpx * 1.0)[..., None]
    T = np.exp(-O["tau"] * airmass(np.maximum(el, 0.3))[..., None]) if O is not None else 1.0
    return np.where(disc, frame + layer * T, frame + layer * T * 0.5)


def bloom(img, strength=0.06):
    hi = np.clip(img - 1.0, 0, None)
    return img + strength * (ndimage.gaussian_filter(hi, (6, 6, 0)) + 0.5 * ndimage.gaussian_filter(hi, (30, 30, 0)))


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
        # maximum-likelihood power-law slope (Clauset, Shalizi & Newman 2009): a least-squares
        # fit to the cumulative curve swings by +-0.8 between seeds when only ~80 craters exist
        D = np.array(pl["craters"]); n = len(D)
        b = (n - 1) / float(np.log(D / D.min()).sum())
        out["sfd_slope"] = -b
        out["sfd_slope_se"] = b / math.sqrt(n)
    return out


# ---------------------------------------------------------------- cubemap
# Face order and axes follow the DirectX/OpenGL cube convention Unity samples with texCUBE:
# s runs left to right, t top to bottom, both in [-1, 1].
CUBE_FACES = ("px", "nx", "py", "ny", "pz", "nz")


def cube_dirs(face, n):
    s = (np.arange(n) + 0.5) / n * 2 - 1
    S, T = np.meshgrid(s, s)
    one = np.ones_like(S)
    x, y, z = {"px": (one, -T, -S), "nx": (-one, -T, S), "py": (S, one, T),
               "ny": (S, -one, -T), "pz": (S, -T, one), "nz": (-S, -T, -one)}[face]
    d = np.stack([x, y, z], -1)
    return d / np.linalg.norm(d, axis=-1, keepdims=True)


def dir_to_equirect_px(d, W, H):
    """Unity direction -> fractional (col, row) of the equirect map, as PlanetGlobe.shader:
    lon = atan2(x, -z), u = lon/2pi + 0.5; lat = asin(y), row 0 = north."""
    lon = np.arctan2(d[..., 0], -d[..., 2]); lat = np.arcsin(np.clip(d[..., 1], -1, 1))
    return (lon / (2 * np.pi) + 0.5) * W - 0.5, (0.5 - lat / np.pi) * H - 0.5


def sample_equirect(img, col, row):
    """Bilinear sample that wraps in longitude and clamps at the poles."""
    H, W = img.shape[:2]
    c0 = np.floor(col).astype(int); r0 = np.floor(row).astype(int)
    fc = col - c0; fr = row - r0
    if img.ndim == 3:
        fc = fc[..., None]; fr = fr[..., None]
    c0w, c1w = c0 % W, (c0 + 1) % W
    r0c, r1c = np.clip(r0, 0, H - 1), np.clip(r0 + 1, 0, H - 1)
    top = img[r0c, c0w] * (1 - fc) + img[r0c, c1w] * fc
    bot = img[r1c, c0w] * (1 - fc) + img[r1c, c1w] * fc
    return top * (1 - fr) + bot * fr


def equirect_to_cube(img, n):
    H, W = img.shape[:2]
    return {f: sample_equirect(img, *dir_to_equirect_px(cube_dirs(f, n), W, H)) for f in CUBE_FACES}


def cube_to_equirect(faces, W, H):
    """Inverse lookup, used by the round-trip check."""
    n = next(iter(faces.values())).shape[0]
    lon = ((np.arange(W) + 0.5) / W - 0.5) * 2 * np.pi
    lat = (0.5 - (np.arange(H) + 0.5) / H) * np.pi
    LON, LAT = np.meshgrid(lon, lat)
    d = np.stack([np.cos(LAT) * np.sin(LON), np.sin(LAT), -np.cos(LAT) * np.cos(LON)], -1)
    ax = np.abs(d); big = ax.argmax(-1); sgn = np.take_along_axis(d, big[..., None], -1)[..., 0] > 0
    out = np.zeros(d.shape[:2] + faces["px"].shape[2:])
    for f in CUBE_FACES:
        axis = "xyz".index(f[1]); pos = f[0] == "p"
        m = (big == axis) & (sgn == pos)
        if not m.any():
            continue
        v = d[m] / ax[m][:, axis:axis + 1]
        x, y, z = v[:, 0], v[:, 1], v[:, 2]
        S, T = {"px": (-z, -y), "nx": (z, -y), "py": (x, z), "ny": (x, -z),
                "pz": (x, -y), "nz": (-x, -y)}[f]
        col = (S + 1) / 2 * n - 0.5; row = (T + 1) / 2 * n - 0.5
        img = faces[f]
        c0 = np.clip(np.floor(col).astype(int), 0, n - 1); c1 = np.clip(c0 + 1, 0, n - 1)
        r0 = np.clip(np.floor(row).astype(int), 0, n - 1); r1 = np.clip(r0 + 1, 0, n - 1)
        fc = np.clip(col - c0, 0, 1); fr = np.clip(row - r0, 0, 1)
        if img.ndim == 3:
            fc = fc[:, None]; fr = fr[:, None]
        out[m] = (img[r0, c0] * (1 - fc) + img[r0, c1] * fc) * (1 - fr) + (img[r1, c0] * (1 - fc) + img[r1, c1] * fc) * fr
    return out


def cmd_cubemap(arch, seed, W, out, face, lod):
    os.makedirs(out, exist_ok=True)
    pl = generate(arch, seed, W, log=lambda *_: None)
    col, em, _ = colorize(pl)
    h = pl["h"]; lo, hi = float(h.min()), float(h.max())
    gx, gy = normals_world(h, pl["A"]["R"], pl["LAT"], 6)
    nm = np.stack([-gx, gy, np.ones_like(h)], -1); nm /= np.linalg.norm(nm, axis=-1, keepdims=True)
    maps = {"height": (h - lo) / (hi - lo), "albedo": np.clip(col, 0, 1),
            "emission": em / max(em.max(), 1e-6), "normal": nm * 0.5 + 0.5}
    face = face or max(64, W // 4)
    meta = dict(version=VERSION, arch=arch, seed=seed, width=W, face=face, order=list(CUBE_FACES),
                height_min_km=lo, height_max_km=hi, lod=lod, roundtrip={})
    for name, img in maps.items():
        faces = equirect_to_cube(img, face)
        for f, a in faces.items():
            p = os.path.join(out, f"{arch}_{name}_{f}.png")
            if name == "height":
                Image.fromarray((np.clip(a, 0, 1) * 65535).astype(np.uint16)).save(p)
            else:
                save_png(a, p)
            for k in range(1, lod + 1):  # quadtree tiles: level k has 2^k x 2^k tiles per face
                t = face >> k
                for i in range(1 << k):
                    for j in range(1 << k):
                        tile = a[i * t:(i + 1) * t, j * t:(j + 1) * t]
                        tp = os.path.join(out, "lod", f"{k}", f"{arch}_{name}_{f}_{i}_{j}.png")
                        os.makedirs(os.path.dirname(tp), exist_ok=True)
                        (Image.fromarray((np.clip(tile, 0, 1) * 65535).astype(np.uint16)).save(tp)
                         if name == "height" else save_png(tile, tp))
        strip = np.concatenate([faces[f] for f in CUBE_FACES], 1)
        if name == "height":
            Image.fromarray((np.clip(strip, 0, 1) * 65535).astype(np.uint16)).save(
                os.path.join(out, f"{arch}_{name}_strip.png"))
        else:
            save_png(strip, os.path.join(out, f"{arch}_{name}_strip.png"))
        back = cube_to_equirect(faces, img.shape[1], img.shape[0])
        band = slice(img.shape[0] // 12, img.shape[0] - img.shape[0] // 12)  # skip the pole rows
        meta["roundtrip"][name] = float(np.abs(back[band] - img[band]).mean())
    with open(os.path.join(out, f"{arch}_cubemap.json"), "w") as fh:
        json.dump(meta, fh, indent=1)
    print(json.dumps(meta["roundtrip"]))
    return meta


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
    view = VIEWS.get(arch, (12, -35) if not ARCH[arch].get("locked") else (8, 55))
    g = render_globe(pl, col, em, ocean, clouds, size, view=view)
    save_png(g, os.path.join(out, f"{arch}_globe.png"))
    st = stats(pl)
    meta = dict(version=VERSION, seed=seed, width=W, height_min_km=lo, height_max_km=hi,
                params={k: v for k, v in pl["A"].items() if isinstance(v, (int, float, str, bool, tuple, list, type(None)))},
                stats=st)
    if surface and pl["A"]["tect"] != "gas":
        la, lo_, az = site_spot(pl, ocean)
        s = render_ground(pl, col, em, ocean, la, lo_, None)
        save_png(tonemap_scene(bloom(s)), os.path.join(out, f"{arch}_surface.png"))
        meta["surface_at"] = [la, lo_, az]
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


# ---------------------------------------------------------------- scenes for a game
def _planet(arch, seed, width):
    pl = generate(arch, seed, width, log=lambda *_: None)
    col, em, ocean = colorize(pl)
    return pl, col, em, ocean, cloud_map(pl)


def _write(img_lin, path, meta, scene=False):
    save_png(tonemap_scene(bloom(img_lin)) if scene else tonemap(bloom(img_lin), meta.get("exposure", 1.25)), path)
    with open(os.path.splitext(path)[0] + ".json", "w") as f:
        json.dump(meta, f, indent=1, default=float)
    print(path)


def scene_ground(arch, seed=1, width=1024, out=".", views=3, w=1920, h=1080, site="auto", sun_el=None,
                 sun_az=-40.0, eye=3.0, lat=None, lon=None, az=None, pano=False, hfov=None):
    """Base-site views: the best few sites by skyline, each looking at its best azimuth."""
    pl, col, em, ocean, cl = _planet(arch, seed, width)
    if pl["A"]["tect"] == "gas":
        sys.exit(f"{arch} has no surface: use orbit or space")
    sites = [(lat, lon, az)] if lat is not None else site_spot(pl, ocean, site, n=max(views, 2))[:views]
    for i, (la, lo, a_) in enumerate(sites):
        img = render_ground(pl, col, em, ocean, la, lo, a_, out_w=w, out_h=h, eye=eye, sun_el=sun_el, sun_az=sun_az,
                            proj="cyl" if pano else "persp", hfov=hfov or (150.0 if pano else 70.0))
        _write(img, os.path.join(out, f"{arch}_{'pano' if pano else 'ground'}_{seed}_{i}.png"),
               dict(arch=arch, seed=seed, view="ground", lat=la, lon=lo, sun_el=sun_el, sun_az=sun_az,
                    eye_m=eye, version=VERSION), scene=True)


def colony_profile(arch, seed=1, width=1024, lat=None, lon=None, slice_n=256):
    """ColonyTerrainProfile values for a 2D side-view colony backdrop, read off the real planet at a
    base site: sky gradient from the archetype's optics, surface colours from the albedo there, hill
    amplitude and frequency from the local relief (relief already scales with 1/g), crater density
    from the archetype, and a 1-D east-west height slice for the foreground ridge. Colours are sRGB
    0-1 RGBA lists; field names match the Unity ScriptableObject."""
    pl, col, em, ocean, cl = _planet(arch, seed, width)
    A, h = pl["A"], pl["h"]
    if A["tect"] == "gas":
        raise ValueError(f"{arch} has no surface")
    Hh, W = h.shape
    if lat is None or lon is None:
        lat, lon, _ = site_spot(pl, ocean, "auto")
    r = int(np.clip((0.5 - lat / 180) * Hh, 0, Hh - 1)); c = int(((lon / 360 + 0.5) * W)) % W
    win = max(4, W // 64)
    rr = np.clip(np.arange(r - win, r + win + 1), 0, Hh - 1); cc = np.arange(c - win, c + win + 1) % W
    patch_h = h[np.ix_(rr, cc)]; patch_c = col[np.ix_(rr, cc)].reshape(-1, 3)
    gy, gx = np.gradient(patch_h); steep = np.hypot(gx, gy).ravel()
    def rgba(v, a=1.0):
        return [round(float(x), 4) for x in np.clip(v, 0, 1)] + [round(float(a), 4)]
    O = sky_optics(A)
    tau = 0.0 if O is None else float(np.mean(O["tau"]))
    if O is None:
        top, bot = np.array([0.02, 0.02, 0.05]), np.array([0.05, 0.04, 0.08])
    else:
        # the sky render_ground draws (same sun, star colour and exposure), at 55 deg and the horizon,
        # looking 40 deg off the sun: a K star's red light reaches the backdrop too
        sun_el = 16.0
        if A.get("locked"):
            sun_el = max(3.0, math.degrees(math.asin(np.clip(ll2v(math.radians(lat), math.radians(lon)) @ ll2v(0, 0), -1, 1))))
        st_cls, _ = SITE_STAR.get(A["name"], ("G", 0.27))
        els = np.array([55.0, 0.3]); se = math.radians(sun_el)
        cos_th = np.sin(np.radians(els)) * math.sin(se) + np.cos(np.radians(els)) * math.cos(se) * math.cos(math.radians(40))
        sky = sky_dir(O, els, cos_th, sun_el) * star_rgb(STAR_T[st_cls])
        top, bot = tonemap(sky[0], 1.25), tonemap(sky[1], 1.25)
        top = np.maximum(top, 0.01); bot = np.maximum(bot, top * 0.8)
    smap, sun = colony_sky_map(A, O, lat, lon)
    # day/night: the same sky at golden hour, civil twilight and night (sun 4, -3, -12 deg), for a
    # side view that blends them as the planet turns. Locked worlds keep their sun where it is.
    states = []
    if not A.get("locked"):
        for el in SKY_STATE_ELEVATIONS:
            m, s = colony_sky_map(A, O, lat, lon, sun_el=el)
            states.append(dict(sunElevation=el, sunColor=s["sunColor"], skyMap=m))
    # colour from the ground the base stands on: a dry site ignores sea pixels in the patch
    dry = (np.asarray(ocean)[np.ix_(rr, cc)] <= 0.5).ravel()
    if dry[dry.size // 2] and dry.sum() >= 4:
        patch_c, steep = patch_c[dry], steep[dry]
    surf = np.median(patch_c, 0)
    rock = patch_c[steep >= np.quantile(steep, 0.8)].mean(0) if steep.size > 4 else surf * 0.85
    haze = float(1 - math.exp(-1.5 * tau))
    # aerial perspective (Hillaire 2020): a horizontal path d at the ground crosses tau*d/H of the
    # column, so the near ridge (~20 km) and far ridge (~60 km) fade toward the horizon colour
    Hs = scale_height_km(A) if O is not None else 1.0
    hz_near = 0.0 if O is None else float(1 - math.exp(-tau * 20.0 / Hs))
    hz_far = 0.0 if O is None else float(1 - math.exp(-tau * 60.0 / Hs))
    # east-west slice through the site, ~400 km (one colony view), detrended and scaled to 0..1
    span = int(np.clip(400.0 / (A["px_km"] * max(math.cos(math.radians(lat)), 0.2)), 32, W // 4))
    sl = h[r, (c - span // 2 + np.arange(span)) % W].astype(float)
    xs = np.linspace(0, span - 1, slice_n); sl = np.interp(xs, np.arange(span), sl)
    sl = sl - np.linspace(sl[0], sl[-1], slice_n)
    rel_km = float(sl.max() - sl.min())
    hn = (sl - sl.min()) / (rel_km + 1e-9)
    d = np.diff(np.sign(np.diff(ndimage.gaussian_filter1d(hn, 3))))
    peaks = int((d < 0).sum())
    rough = float(np.std(hn - ndimage.gaussian_filter1d(hn, 4)))
    local_km = float(patch_h.max() - patch_h.min())
    amp = 0.01 + 0.14 * min(1.0, rel_km / (0.5 * A["relief_cap"]))
    craters = float(A.get("craters", 0.0))
    return dict(
        skyTop=rgba(top), skyBottom=rgba(bot),
        starDensity=round(0.003 * math.exp(-4 * tau), 5),
        starBrightness=round(float(np.clip(0.9 * math.exp(-1.5 * tau), 0.2, 1)), 3),
        surfaceTop=rgba(surf), surfaceBottom=rgba(surf * 0.55),
        surfaceRoughness=round(float(np.clip(rough * 1.5, 0.0, 0.1)), 4),
        hillFrequency=float(np.clip(peaks, 1, 20)),
        hillAmplitude=round(float(np.clip(amp, 0, 0.15)), 4),
        horizonGlow=rgba(bot * 0.9 + np.array([0.1, 0.05, 0.0]) * haze, 0.5 * haze),
        horizonGlowHeight=round(0.01 + 0.06 * haze, 4),
        rockTint=rgba(rock),
        craterDensity=round(float(np.clip(craters * 0.04, 0, 0.01)), 5),
        enableMountains=True,
        mountainColor=rgba(rock * 0.6, 1 - hz_near),
        mountainFarColor=rgba(rock * 0.5, 1 - hz_far),
        hazeNear=round(hz_near, 4), hazeFar=round(hz_far, 4),
        skyMapWidth=SKYMAP_W, skyMapHeight=SKYMAP_H, skyMapTopElevation=SKYMAP_TOP,
        skyMap=smap, **sun, skyStates=states,
        mountainHeight=round(float(np.clip(0.5 + 4.5 * local_km / (0.5 * A["relief_cap"]), 0.5, 5)), 3),
        mountainParallax=0.7,
        heightSlice=[round(float(x), 4) for x in hn],
        source=dict(arch=arch, seed=seed, width=width, lat=round(float(lat), 3), lon=round(float(lon), 3),
                    g=A["g"], relief_cap_km=A["relief_cap"], slice_relief_km=round(rel_km, 3),
                    slice_span_km=round(span * A["px_km"] * math.cos(math.radians(lat)), 1),
                    sky_tau=round(tau, 4), version=VERSION))


SKYMAP_W, SKYMAP_H, SKYMAP_TOP, SKYMAP_FOV = 48, 24, 55.0, 180.0
SKY_STATE_ELEVATIONS = (4.0, -3.0, -12.0)  # golden hour, civil twilight, night


def colony_sky_map(A, O, lat=0.0, lon=0.0, sun_el=None, sun_x=0.62):
    """The colony sky as a small azimuth x elevation grid (Hillaire 2020's sky-view LUT, flattened
    for a 2D side view): SKYMAP_FOV degrees of azimuth across, 0..SKYMAP_TOP degrees of elevation
    up, horizon on the first row, flat sRGB 0-1 rgb, row-major. Brighter sun-side horizon, Mie halo
    round the sun and a darker anti-sun side come from sky_dir. Also the sun disk: position in the
    map, angular radius and an HDR linear colour (>1 so Bloom catches it). Airless: black sky."""
    if sun_el is None:
        sun_el = 16.0
        if A.get("locked"):
            sun_el = max(3.0, math.degrees(math.asin(np.clip(ll2v(math.radians(lat), math.radians(lon)) @ ll2v(0, 0), -1, 1))))
    st_cls, st_r = SITE_STAR.get(A["name"], ("G", 0.27))
    srgb = star_rgb(STAR_T[st_cls])
    az = (np.linspace(0, 1, SKYMAP_W) - sun_x) * SKYMAP_FOV
    el = np.linspace(0.3, SKYMAP_TOP, SKYMAP_H)
    E, Z = np.meshgrid(np.radians(el), np.radians(az), indexing="ij")
    se = math.radians(sun_el)
    cos_th = np.sin(E) * math.sin(se) + np.cos(E) * math.cos(se) * np.cos(Z)
    if O is None:
        img = np.zeros((SKYMAP_H, SKYMAP_W, 3))
        ext = np.ones(3)
    else:
        img = tonemap(sky_dir(O, np.degrees(E), cos_th, sun_el) * srgb, 1.25)
        ext = np.exp(-O["tau"] * float(airmass(max(sun_el, 0.5))))
    sun_lin = srgb * ext / max(float((srgb * ext).max()), 1e-6) * (6.0 if O is None else 2.0 + 4.0 * float(ext.mean()))
    smap = [round(float(v), 4) for v in np.clip(img, 0, 1).reshape(-1)]
    body = {}
    sb = SKY_BODY.get(A["name"])
    if sb and sb[0]:
        # mirrored to the anti-sun side of the panorama so it never sits on the sun; seen through
        # the air it fades by the line-of-sight transmission (Earth's Moon by day is pale)
        tb = 1.0 if O is None else float(np.exp(-O["tau"] * float(airmass(max(sb[3], 0.5)))).mean())
        body = dict(skyBodyArchetype=sb[0], skyBodyRadiusDeg=sb[1],
                    skyBodyAzimuth01=round(0.5 - sb[2] / SKYMAP_FOV, 4), skyBodyElevation=float(sb[3]),
                    skyBodyTransmission=round(tb, 4))
    return smap, dict(**body, sunAzimuth01=sun_x, sunElevation=round(float(sun_el), 3), sunRadiusDeg=st_r,
                      sunColor=[round(float(v), 4) for v in sun_lin] + [round(float(np.clip((ext.mean() - 0.05) / 0.1, 0, 1)), 4)])


def orbit_target(pl, ocean):
    """Where an orbital view is worth looking: a coastline on wet worlds, the roughest region on
    dry ones, avoiding the poles."""
    h = pl["h"]; Hh, W = h.shape
    alat = np.abs(np.degrees(pl["LAT"]))
    if ocean.max() > 0 and 0.02 < (ocean > 0.5).mean() < 0.98:
        lf = ndimage.uniform_filter((ocean < 0.5).astype(float), 41, mode="wrap")
        sc = np.exp(-((lf - 0.45) / 0.15) ** 2)
    else:
        sc = ndimage.uniform_filter(np.abs(h - ndimage.uniform_filter(h, 9, mode="wrap")), 41, mode="wrap")
    sc = sc * smoothstep(60, 35, alat)
    r, c = np.unravel_index(np.argmax(sc), sc.shape)
    return (0.5 - (r + 0.5) / Hh) * 180, ((c + 0.5) / W - 0.5) * 360


def scene_orbit(arch, seed=1, width=2048, out=".", alt_km=None, lat=None, lon=None, heading=90.0,
                w=1920, h=1080, fov=70.0, sun_up=0.45, tilt=9.0):
    """A low-orbit station's window: the curved limb, the atmosphere band, the star near the
    horizon. alt_km defaults to ~6% of the radius (the ISS sits at 6.6% of Earth's)."""
    pl, col, em, ocean, cl = _planet(arch, seed, width)
    R = pl["A"]["R"]
    gas = pl["A"]["tect"] == "gas"
    alt = alt_km if alt_km is not None else (0.42 * R if gas else max(0.12 * R, 15.0))
    r = 1 + alt / R
    if gas:  # bands run east-west: look north across them from the southern belts
        heading = 0.0 if heading == 90.0 else heading
        lat = -12.0 if lat is None else lat
        lon = 0.0 if lon is None else lon
    if lat is None or lon is None:  # stand back from the target so the camera looks at it
        tl, tn = orbit_target(pl, ocean)
        lat, lon = tl, tn - math.degrees(math.acos(1 / r)) * 0.8 / max(math.cos(math.radians(tl)), 0.3)
    up = ll2v(math.radians(lat), math.radians(lon))
    hd = math.radians(heading)
    east = np.array([-math.sin(math.radians(lon)), math.cos(math.radians(lon)), 0.0])
    north = np.cross(up, east)
    tang = unit(east * math.sin(hd) + north * math.cos(hd))
    dip = math.acos(1 / r)
    fwd = tang * math.cos(dip + math.radians(tilt)) - up * math.sin(dip + math.radians(tilt))
    sun = unit(-tang * 0.15 + up * sun_up + np.cross(tang, up) * 0.85)
    img = render_persp(pl, col, em, ocean, cl, up * r, fwd, w, h, fov, sun_w=sun, up=up,
                       star=(SITE_STAR.get(arch, ("G", 0.27))[0], 0.27))
    _write(img, os.path.join(out, f"{arch}_orbit_{seed}.png"),
           dict(arch=arch, seed=seed, view="orbit", alt_km=alt, lat=lat, lon=lon, heading=heading,
                sun=list(sun), version=VERSION))


def scene_space(arch, seed=1, width=1024, out=".", dist=3.2, phase=60.0, offset=(0.22, -0.05), w=1920,
                h=1080, fov=50.0, star="G", star_deg=0.5, moon=None, lat=12.0, lon=-30.0, tag="space"):
    """The ship's view: the planet at `dist` radii at phase angle `phase` (0 = full, 150 = thin
    crescent), optionally a moon, the star in frame when phase is high. The planet sits off-centre
    by `offset` (fractions of the half-width) to leave room for UI."""
    pl, col, em, ocean, cl = _planet(arch, seed, width)
    tgt = ll2v(math.radians(lat), math.radians(lon))
    cam = tgt * dist
    to_pl = -unit(cam)
    f, r_, u_ = look_basis(to_pl)
    t = math.tan(math.radians(fov / 2))
    fwd = unit(f - offset[0] * t * r_ - offset[1] * t * h / w * u_)
    ph = math.radians(phase)
    sun = unit(-to_pl * math.cos(ph) + r_ * math.sin(ph) * 0.9 + u_ * math.sin(ph) * 0.3)
    bg = starfield(h, w, seed=seed + 40, milky=True)
    img = render_persp(pl, col, em, ocean, cl, cam, fwd, w, h, fov, sun_w=sun, bg=None,
                       star=(star, star_deg))
    if moon:
        pm, cm, emm, om, clm = _planet(moon, seed + 1, 512)
        rm = ARCH[moon]["R"] / ARCH[arch]["R"]
        Mpos = cam + unit(fwd + r_ * 0.55 * t + u_ * 0.25 * t) * (dist * 2.2)
        img = render_persp(pm, cm, emm, om, clm, (cam - Mpos) / rm, fwd, w, h, fov, sun_w=sun, bg=img)
    _write(img, os.path.join(out, f"{arch}_{tag}_{seed}.png"),
           dict(arch=arch, seed=seed, view="space", dist_radii=dist, phase_deg=phase, star=star,
                sun=list(sun), moon=moon, version=VERSION))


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
    g = sp.add_parser("ground", help="base-site views at ground level (several sites)")
    g.add_argument("arch", choices=list(ARCH)); g.add_argument("--seed", type=int, default=1)
    g.add_argument("--width", type=int, default=1024); g.add_argument("--out", default="planet-out")
    g.add_argument("--views", type=int, default=3); g.add_argument("--w", type=int, default=1920)
    g.add_argument("--h", type=int, default=1080); g.add_argument("--site", default="auto",
                                                                  choices=["auto", "land", "shore", "ocean"])
    g.add_argument("--sun-el", type=float, default=None); g.add_argument("--sun-az", type=float, default=-40.0)
    g.add_argument("--eye", type=float, default=3.0, help="camera height in metres (3 = standing, 30 = tower)")
    g.add_argument("--lat", type=float); g.add_argument("--lon", type=float); g.add_argument("--az", type=float)
    g.add_argument("--pano", action="store_true", help="cylindrical panorama (e.g. --w 2880 --h 540 for a side-view backdrop)")
    g.add_argument("--hfov", type=float, default=None, help="horizontal field of view, degrees (70 flat, 150 pano)")
    pf = sp.add_parser("profile", help="ColonyTerrainProfile JSON for a 2D colony backdrop at a site")
    pf.add_argument("arch", choices=list(ARCH)); pf.add_argument("--seed", type=int, default=1)
    pf.add_argument("--width", type=int, default=1024); pf.add_argument("--lat", type=float)
    pf.add_argument("--lon", type=float); pf.add_argument("--out", help="write JSON here (default: stdout)")
    cm = sp.add_parser("cubemap", help="six cube faces (+ strip, + LOD tiles) of height, albedo, emission, normal")
    cm.add_argument("arch", choices=list(ARCH)); cm.add_argument("--seed", type=int, default=1)
    cm.add_argument("--width", type=int, default=1024); cm.add_argument("--out", default="planet-out")
    cm.add_argument("--face", type=int, default=0, help="face edge in pixels (default width/4)")
    cm.add_argument("--lod", type=int, default=0, help="quadtree levels of tiles to write per face")
    o = sp.add_parser("orbit", help="low-orbit view with the curved limb")
    o.add_argument("arch", choices=list(ARCH)); o.add_argument("--seed", type=int, default=1)
    o.add_argument("--width", type=int, default=2048); o.add_argument("--out", default="planet-out")
    o.add_argument("--alt", type=float, default=None, help="altitude km")
    o.add_argument("--lat", type=float, default=None); o.add_argument("--lon", type=float, default=None)
    o.add_argument("--heading", type=float, default=90.0); o.add_argument("--w", type=int, default=1920)
    o.add_argument("--h", type=int, default=1080)
    v = sp.add_parser("space", help="the ship's view: planet, star, optional moon")
    v.add_argument("arch", choices=list(ARCH)); v.add_argument("--seed", type=int, default=1)
    v.add_argument("--width", type=int, default=1024); v.add_argument("--out", default="planet-out")
    v.add_argument("--dist", type=float, default=3.2, help="camera distance in planet radii")
    v.add_argument("--phase", type=float, default=60.0, help="0 full, 90 half, 150 crescent")
    v.add_argument("--star", default="G", choices=list(STAR_T)); v.add_argument("--star-deg", type=float, default=0.5)
    v.add_argument("--moon", default=None, choices=list(ARCH)); v.add_argument("--w", type=int, default=1920)
    v.add_argument("--h", type=int, default=1080)
    a = ap.parse_args(argv)
    if a.cmd in ("ground", "orbit", "space"):
        os.makedirs(a.out, exist_ok=True)
    if a.cmd == "ground":
        scene_ground(a.arch, a.seed, a.width, a.out, a.views, a.w, a.h, a.site, a.sun_el, a.sun_az, a.eye,
                     a.lat, a.lon, a.az, a.pano, a.hfov)
    elif a.cmd == "orbit":
        scene_orbit(a.arch, a.seed, a.width, a.out, a.alt, a.lat, a.lon, a.heading, a.w, a.h)
    elif a.cmd == "space":
        scene_space(a.arch, a.seed, a.width, a.out, a.dist, a.phase, w=a.w, h=a.h, star=a.star,
                    star_deg=a.star_deg, moon=a.moon)
    if a.cmd == "profile":
        try:
            prof = colony_profile(a.arch, a.seed, a.width, a.lat, a.lon)
        except ValueError as e:
            sys.exit(f"{e}: use orbit or space")
        txt = json.dumps(prof, indent=1)
        if a.out:
            os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
            with open(a.out, "w", encoding="utf-8", newline="") as fh:
                print(txt, file=fh)
            print(a.out)
        else:
            print(txt)
    if a.cmd == "list":
        for k, v in ARCH.items():
            print(f"{k:11s} g={v['g']:5.2f} R={v['R']:6d} km  {v['note']}")
    elif a.cmd == "make":
        make(a.arch, a.seed, a.width, a.out, a.size, not a.no_erosion, not a.no_surface)
    elif a.cmd == "cubemap":
        cmd_cubemap(a.arch, a.seed, a.width, a.out, a.face, a.lod)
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
                tol = max(0.5, 3 * st["sfd_slope_se"])  # wider band for small crater counts
                ok &= abs(st["sfd_slope"] + 2.0) < tol
            st["ok"] = bool(ok); bad += not ok
            print(json.dumps(st))
        sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
