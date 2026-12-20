"""Tests for icon.py (seeded pixel item icons). Written for procwright 2026-12-20."""
import os, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "procwright", "scripts"))
import icon  # noqa: E402


class TestIcon(unittest.TestCase):
    def test_deterministic_and_seed_sensitive(self):
        self.assertEqual(icon.generate("a", "sword"), icon.generate("a", "sword"))
        self.assertNotEqual(icon.text(icon.generate("a", "potion")), icon.text(icon.generate("b", "potion")))

    def test_all_kinds_pass_check_over_seeds(self):
        for kind in icon.KINDS:
            texts = set()
            for sd in range(1, 61):
                ic = icon.generate(str(sd), kind)
                self.assertEqual(ic["check"], [], (kind, sd))
                self.assertTrue(icon.REQUIRED[kind] <= {m for r in ic["mats"] for m in r})
                texts.add(icon.text(ic))
            self.assertGreater(len(texts), 30, kind)

    def test_check_catches_asymmetry_island_and_missing_part(self):
        ic = icon.generate("4", "potion")
        g = [r[:] for r in ic["grid"]]
        g[0][0] = 1
        mats = [[None if m == "cork" else m for m in r] for r in ic["mats"]]
        msgs = " ".join(icon.check(dict(ic, grid=g, mats=mats)))
        for want in ("mirror", "4-connected", "outline open", "missing parts: cork"):
            self.assertIn(want, msgs)

    def test_png_written(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "i.png")
            self.assertEqual(icon.main(["sheet", "--seed", "1", "--count", "8", "--kind", "mix", "--png", p]), 0)
            with open(p, "rb") as f:
                self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")


if __name__ == "__main__":
    unittest.main()
