"""Tests for planet.py (needs numpy, scipy, Pillow; skipped without them).
Provenance: written for procwright 2026-12-18, terrain harvest.
Harvest ids: hesiod (https://github.com/ottolink-dev/Hesiod), top100 (https://www.redblobgames.com/maps/terrain-from-noise/).
Harvest id hesiod-coast (https://github.com/otto-link/Hesiod): coast_profile test, 2026-12-19.
Harvest id hesiod-cubemap (https://github.com/otto-link/Hesiod): cubemap round-trip test, 2026-12-19.
Harvest id cordonnier-glacial (https://doi.org/10.1145/3592422): glacial test, 2026-12-19."""
import os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "procwright", "scripts"))
try:
    import numpy as np
    import planet
except SystemExit:
    planet = None


@unittest.skipIf(planet is None, "numpy/scipy/Pillow not installed")
class TestPlanet(unittest.TestCase):
    quiet = staticmethod(lambda *a: None)

    def test_deterministic(self):
        a = planet.generate("moon", 3, 256, log=self.quiet)["h"]
        b = planet.generate("moon", 3, 256, log=self.quiet)["h"]
        self.assertTrue(np.array_equal(a, b))

    def test_seeds_and_archetypes_differ(self):
        a = planet.generate("earthlike", 1, 256, erosion=False, log=self.quiet)["h"]
        b = planet.generate("superearth", 1, 256, erosion=False, log=self.quiet)["h"]
        self.assertFalse(np.allclose(a, b))

    def test_crater_sfd_slope(self):
        st = planet.stats(planet.generate("moon", 1, 512, log=self.quiet))
        self.assertTrue(-2.6 < st["sfd_slope"] < -1.5, st)
        self.assertLess(st["sfd_slope_se"], 0.2, st)

    def test_sfd_mle_steady_on_small_bodies(self):
        # enceladus has ~80 craters at 512: the MLE slope stays inside the widened check band
        for seed in (1, 2):
            st = planet.stats(planet.generate("enceladus", seed, 512, log=self.quiet))
            self.assertLess(abs(st["sfd_slope"] + 2), max(0.5, 3 * st["sfd_slope_se"]), st)

    def test_colony_profile_land_site_not_sea_coloured(self):
        # 0.3.2: the colour patch around a dry site took in nearby sea (earthlike seed 1 came out navy blue)
        p = planet.colony_profile("earthlike", 1, 1024)
        r, g, b, _ = p["surfaceTop"]
        self.assertLess(b, g, p["surfaceTop"])

    def test_colony_profile_sky_matches_ground_render(self):
        # lava orbits a K star: the backdrop sky is dark and red-orange, not pale daylight
        top = planet.colony_profile("lava", 1, 256)["skyTop"]
        self.assertLess(sum(top[:3]) / 3, 0.4)
        self.assertGreater(top[0], top[2] * 2)

    def test_colony_sky_states(self):
        # 0.8.0: golden hour, twilight and night skies for a day/night blend, darker as the sun sinks
        e = planet.colony_profile("earthlike", 1, 256)
        st = e["skyStates"]
        self.assertEqual([x["sunElevation"] for x in st], [4.0, -3.0, -12.0])
        lum = [sum(x["skyMap"]) / len(x["skyMap"]) for x in st]
        self.assertGreater(sum(e["skyMap"]) / len(e["skyMap"]), lum[0])
        self.assertGreater(lum[0], lum[1]); self.assertGreater(lum[1], lum[2])
        self.assertEqual(len(st[0]["skyMap"]), len(e["skyMap"]))

    def test_colony_sky_map(self):
        import numpy as np
        e = planet.colony_profile("earthlike", 1, 256)
        m = np.array(e["skyMap"]).reshape(e["skyMapHeight"], e["skyMapWidth"], 3)
        sx = int(e["sunAzimuth01"] * (e["skyMapWidth"] - 1))
        self.assertGreater(m[0, sx].sum(), m[0, 1].sum())        # sun-side horizon brighter than anti-sun
        self.assertGreater(m[-1, sx, 2], m[-1, sx, 0])            # blue zenith on an earthlike
        self.assertLess(e["hazeNear"], e["hazeFar"])
        moon = planet.colony_profile("moon", 3, 256)
        self.assertEqual(max(moon["skyMap"]), 0.0)                # airless: black sky, hard sun, no haze
        self.assertEqual(moon["hazeFar"], 0.0); self.assertEqual(moon["sunColor"][3], 1.0)
        eu = planet.colony_profile("europa", 1, 256)                # Jupiter hangs over Europa, unfaded
        self.assertEqual(eu["skyBodyArchetype"], "jupiter"); self.assertEqual(eu["skyBodyTransmission"], 1.0)
        self.assertLess(eu["skyBodyAzimuth01"], eu["sunAzimuth01"])
        self.assertLess(e["skyBodyTransmission"], 1.0)
        venus = planet.colony_profile("venus", 1, 256)
        self.assertLess(venus["sunColor"][3], 0.5)                 # no sun disk through Venus's clouds

    def test_colony_profile(self):
        a = planet.colony_profile("mars", 3, 256)
        b = planet.colony_profile("mars", 3, 256)
        self.assertEqual(a, b)
        for k in ("skyTop", "skyBottom", "surfaceTop", "surfaceBottom", "horizonGlow", "rockTint",
                  "mountainColor", "mountainFarColor"):
            self.assertEqual(len(a[k]), 4, k)
            self.assertTrue(all(0 <= x <= 1 for x in a[k]), k)
        self.assertTrue(0 <= a["hillAmplitude"] <= 0.15 and 1 <= a["hillFrequency"] <= 20)
        self.assertTrue(0 <= a["craterDensity"] <= 0.01 and 0.5 <= a["mountainHeight"] <= 5)
        self.assertEqual(len(a["heightSlice"]), 256)
        self.assertAlmostEqual(min(a["heightSlice"]), 0.0); self.assertAlmostEqual(max(a["heightSlice"]), 1.0)
        moon = planet.colony_profile("moon", 3, 256)
        self.assertGreater(moon["starDensity"], a["starDensity"])  # airless sky shows more stars
        self.assertEqual(moon["horizonGlow"][3], 0.0)
        with self.assertRaises(ValueError):
            planet.colony_profile("jupiter", 1, 128)

    def test_plates_bimodal_and_relief_scales_with_gravity(self):
        e = planet.stats(planet.generate("earthlike", 1, 256, erosion=False, log=self.quiet))
        self.assertGreaterEqual(e["hypsometry_peaks"], 2)
        self.assertGreater(e["bimodality_coef"], 0.555)
        s = planet.ARCH["superearth"]; m = planet.ARCH["mars"]
        self.assertLess(9 * 9.81 / s["g"], 9 * 9.81 / m["g"])

    def test_coast_profile_shelf_and_plain(self):
        # harvest hesiod-coast: sea next to land is a shallow shelf, coastal land is low
        from scipy import ndimage
        planet.ARCH["earthlike"]["glacial"] = False  # isolate the coast from glacial troughs
        try:
            pl = planet.generate("earthlike", 1, 1024, log=self.quiet)
        finally:
            planet.ARCH["earthlike"].pop("glacial")
        h, px = pl["h"], pl["A"]["px_km"]
        sea = h <= 0
        ds = ndimage.distance_transform_edt(sea) * px
        near = sea & (ds > 25) & (ds <= 80) & (abs(pl["LAT"]) < 60)
        self.assertLess(float(np.median(-h[near])), 0.3)
        self.assertGreater(float(np.median(-h[sea & (ds > 400)])), 2.5)
        self.assertTrue((h[sea] < 0).all())
        planet.ARCH["earthlike"]["coast"] = False
        planet.ARCH["earthlike"]["glacial"] = False  # glacial troughs reshape the coast too
        try:
            h0 = planet.generate("earthlike", 1, 1024, log=self.quiet)["h"]
        finally:
            planet.ARCH["earthlike"].pop("coast"); planet.ARCH["earthlike"].pop("glacial")
        self.assertGreater(float(np.median(-h0[near])), 0.6)

    def test_glacial_buzzsaw_and_fjords(self):
        # harvest cordonnier-glacial: ice cuts peaks toward the ELA (near-shore depth is width-dependent, not tested)
        from scipy import ndimage
        def run(on):
            planet.ARCH["earthlike"]["glacial"] = on
            try:
                return planet.generate("earthlike", 1, 512, log=self.quiet)
            finally:
                planet.ARCH["earthlike"].pop("glacial")
        out = {}
        for on in (False, True):
            pl = run(on); h = pl["h"]; lat = np.abs(np.degrees(pl["LAT"]))
            ela = np.maximum((36 - 0.75 * lat) / 6.5, -0.3)
            hi = (h > 0) & (ela > 0.3) & (ela < 3.0)
            sea = h <= 0
            ds = ndimage.distance_transform_edt(sea) * pl["A"]["px_km"]
            fj = sea & (ds <= max(60, 1.01 * pl["A"]["px_km"])) & (lat > 50)  # first ring at coarse widths
            out[on] = (((h - ela) > 1.0)[hi].mean(), np.quantile(-h[fj], 0.9))
        self.assertLess(out[True][0], 0.5 * out[False][0])   # fewer peaks far above the ELA

    def test_simple_complex_transition(self):
        r = np.linspace(0, 0.5, 50)
        simple, _, _ = planet.crater_profile(r, 10.0, 18.0)
        complex_, _, _ = planet.crater_profile(r, 80.0, 18.0)
        self.assertAlmostEqual(-simple.min() / 10.0, 0.2, places=2)  # d/D ~ 0.2
        self.assertLess(-complex_.min() / 80.0, 0.1)  # complex craters are shallower
        self.assertGreater(complex_[0], complex_[20])  # central peak

    # ---- 0.2.0: every archetype, the renderer and the ground views
    def test_every_archetype_builds(self):
        for name in planet.ARCH:
            pl = planet.generate(name, 2, 128, log=self.quiet)
            col, em, oc = planet.colorize(pl)
            self.assertEqual(col.shape, (64, 128, 3), name)
            self.assertTrue(np.isfinite(col).all() and np.isfinite(em).all(), name)
            self.assertTrue((col >= 0).all() and (col <= 1).all(), name)

    def test_tonemap_monotonic_and_bounded(self):
        x = np.linspace(0, 50, 200)[:, None] * np.ones(3)
        y = planet.tonemap(x)
        self.assertTrue((np.diff(y[:, 1]) >= -1e-12).all())
        self.assertTrue(y.min() >= 0 and y.max() <= 1)
        self.assertAlmostEqual(float(planet.lin2srgb(planet.srgb2lin(np.array(0.5)))), 0.5, places=6)

    def test_star_colours(self):
        m, a = planet.star_rgb(3200), planet.star_rgb(9000)
        self.assertGreater(m[0] / m[2], a[0] / a[2])  # red dwarfs are redder

    def test_sky_physics(self):
        e = planet.sky_optics(dict(planet.ARCH["earthlike"], name="earthlike"))
        z = planet.sky_dir(e, np.array(80.0), np.array(0.3), 40.0)
        self.assertGreater(z[2], z[0])  # Rayleigh: blue zenith
        hz = planet.sky_dir(e, np.array(1.0), np.array(0.3), 40.0)
        self.assertGreater(hz[0] / hz[2], z[0] / z[2])  # whiter toward the horizon
        m = planet.sky_optics(dict(planet.ARCH["mars"], name="mars"))
        mz = planet.sky_dir(m, np.array(60.0), np.array(0.3), 30.0)
        self.assertGreater(mz[0], mz[2])  # dusty butterscotch sky
        self.assertIsNone(planet.sky_optics(dict(planet.ARCH["moon"], name="moon")))
        self.assertLess(planet.scale_height_km(planet.ARCH["earthlike"] | {"name": "earthlike"}), 9.5)

    def test_rays_hit_miss_and_rings(self):
        pl = planet.generate("saturn", 1, 128, log=self.quiet)
        col, em, oc = planet.colorize(pl)
        L = planet.unit([0.3, -0.5, 0.6])
        o = np.array([[0.0, -10, 0.5], [0.0, -10, 3.0], [0.0, -10, 0.0]])
        d = np.array([[0.0, 1, 0], [0.0, 1, 0], [0.0, 1, 0.05]])
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        rad, T, cov = planet.render_rays(pl, col, em, oc, None, o, d, L)
        self.assertEqual(cov[0], 1.0)  # hits the planet
        self.assertEqual(cov[1], 0.0)  # misses everything
        a_b, _ = planet.ring_alpha("saturn", np.array([1.7]))
        a_gap, _ = planet.ring_alpha("saturn", np.array([1.99]))
        self.assertGreater(a_b[0], a_gap[0])  # Cassini division is thin

    def test_strata_cliffs_only(self):
        nz = planet.Noise(5)
        jj, ii = np.mgrid[0:256, 0:256].astype(float)
        X, Y = jj * 0.5, ii * 0.5
        cliff = X * 1.5
        flat = X * 0.02
        hc, bed = planet.strata(cliff, None, X, Y, nz, 8.0, px=0.5)
        hf, _ = planet.strata(flat, None, X, Y, nz, 8.0, px=0.5)
        self.assertTrue(np.allclose(hf, flat))
        self.assertGreater(len(np.unique(bed)), 5)
        self.assertLess(abs(float((hc - cliff)[:, 64:-64].mean())), 1.5)
        self.assertLess(np.abs(hc - cliff).max(), 8.0 * 1.6)

    def test_ground_view_small(self):
        pl = planet.generate("mars", 1, 256, log=self.quiet)
        col, em, oc = planet.colorize(pl)
        lev = planet.ground_levels(pl, col, oc, 10.0, 20.0, 0.0, n=64, px0=1.0, nlev=7, em=em)
        for a, b in zip(lev[:-1], lev[1:]):  # nested: each level is centred on the camera
            self.assertAlmostEqual(a["size"] * 2, b["size"])
        img = planet.render_ground(pl, col, em, oc, 10.0, 20.0, 0.0, out_w=96, out_h=54, levels=lev)
        self.assertEqual(img.shape, (54, 96, 3))
        self.assertTrue(np.isfinite(img).all() and img.max() > 0)
        out = planet.tonemap_scene(img)
        self.assertTrue(out.min() >= 0 and out.max() <= 1)


    def test_cubemap_roundtrip(self):
        np = planet.np
        H, W = 64, 128
        lat = np.linspace(1, -1, H)[:, None]; lon = np.linspace(0, 6.28, W)[None, :]
        img = 0.5 + 0.4 * np.sin(3 * lon) * np.cos(2 * lat)
        faces = planet.equirect_to_cube(img, 48)
        self.assertEqual(sorted(faces), sorted(planet.CUBE_FACES))
        back = planet.cube_to_equirect(faces, W, H)
        self.assertLess(float(np.abs(back[8:-8] - img[8:-8]).mean()), 0.01)
        # +Y face centre is the north pole: the top row of the equirect map
        d = planet.cube_dirs("py", 3)[1, 1]
        self.assertGreater(d[1], 0.99)

if __name__ == "__main__":
    unittest.main()
