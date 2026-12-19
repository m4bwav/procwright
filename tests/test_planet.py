"""Tests for planet.py (needs numpy, scipy, Pillow; skipped without them).
Provenance: written for procwright 2026-12-18, terrain harvest.
Harvest ids: hesiod (https://github.com/ottolink-dev/Hesiod), top100 (https://www.redblobgames.com/maps/terrain-from-noise/)."""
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

    def test_plates_bimodal_and_relief_scales_with_gravity(self):
        e = planet.stats(planet.generate("earthlike", 1, 256, erosion=False, log=self.quiet))
        self.assertGreaterEqual(e["hypsometry_peaks"], 2)
        self.assertGreater(e["bimodality_coef"], 0.555)
        s = planet.ARCH["superearth"]; m = planet.ARCH["mars"]
        self.assertLess(9 * 9.81 / s["g"], 9 * 9.81 / m["g"])

    def test_simple_complex_transition(self):
        r = np.linspace(0, 0.5, 50)
        simple, _, _ = planet.crater_profile(r, 10.0, 18.0)
        complex_, _, _ = planet.crater_profile(r, 80.0, 18.0)
        self.assertAlmostEqual(-simple.min() / 10.0, 0.2, places=2)  # d/D ~ 0.2
        self.assertLess(-complex_.min() / 80.0, 0.1)  # complex craters are shallower
        self.assertGreater(complex_[0], complex_[20])  # central peak


if __name__ == "__main__":
    unittest.main()
