"""Tests for agate.py (banded agate and geode slices). Written for procwright 2026-12-20."""
import copy, os, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "procwright", "scripts"))
import agate  # noqa: E402


class TestAgate(unittest.TestCase):
    def test_deterministic_and_seed_sensitive(self):
        self.assertEqual(agate.generate("a", 64)["hash"], agate.generate("a", 64)["hash"])
        self.assertNotEqual(agate.generate("a", 64)["hash"], agate.generate("b", 64)["hash"])

    def test_slices_pass_check_over_seeds(self):
        for style in agate.STYLES:
            for sd in range(1, 31):
                g = agate.generate(str(sd), 80, style)
                self.assertEqual(g["check"], [], (style, sd))
                self.assertGreaterEqual(g["bands"], 2)

    def test_geode_crystals_cover_core(self):
        g = agate.generate("4", 96, "geode")
        core = [(x, y) for y in range(96) for x in range(96) if g["band"][y][x] == g["bands"]]
        self.assertTrue(core and all(g["owner"][p] >= 0 for p in core))
        self.assertGreater(len(g["seeds"]), 5)

    def test_check_catches_skip_rind_and_hole(self):
        g = agate.generate("5", 80)
        bad = copy.deepcopy(g)
        x, y = next((x, y) for y in range(80) for x in range(80) if bad["band"][y][x] == 1)
        bad["band"][y][x] = 5
        self.assertTrue(any("skip" in p for p in agate.check(bad)))
        bad = copy.deepcopy(g)
        x, y = next((x, y) for y in range(80) for x in range(80) if bad["band"][y][x] == 0)
        bad["band"][y][x] = 1
        self.assertTrue(any("rind" in p for p in agate.check(bad)))
        bad = copy.deepcopy(g)
        bad["mask"][40][40], bad["band"][40][40] = False, -1
        self.assertTrue(any("hole" in p for p in agate.check(bad)))

    def test_edt_matches_brute_force(self):
        m = agate._outline(agate.Rng("e"), 40)[0]
        d = agate.edt(m, 40, 40)
        out = [(x, y) for y in range(40) for x in range(40) if not m[y][x]]
        for y in range(0, 40, 3):
            for x in range(0, 40, 3):
                if m[y][x]:
                    bf = min(((x - a) ** 2 + (y - b) ** 2) ** 0.5 for a, b in out)
                    self.assertAlmostEqual(d[y][x], bf, places=6)

    def test_png_and_cli(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.png")
            self.assertEqual(agate.main(["sheet", "--seed", "1", "--count", "2", "--size", "64", "--png", p]), 0)
            with open(p, "rb") as f:
                self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")


    def test_eyes_sit_in_outer_bands_and_leave_plain_slices_alone(self):
        plain = agate.generate("4", 128)
        eyed = agate.generate("4", 128, eyes=4)
        self.assertEqual(plain["eyes"], [])
        self.assertEqual(plain["hash"], eyed["hash"])
        self.assertEqual(len(eyed["eyes"]), 4)
        for x, y, r in eyed["eyes"]:
            self.assertGreaterEqual(eyed["band"][y][x], 1)
        self.assertNotEqual(agate.pixels(plain), agate.pixels(eyed))
        self.assertEqual(agate.pixels(eyed), agate.pixels(agate.generate("4", 128, eyes=4)))


if __name__ == "__main__":
    unittest.main()
