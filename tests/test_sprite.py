"""Tests for sprite.py (mirrored-mask pixel sprites). Written for procwright 2026-12-20."""
import os, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "procwright", "scripts"))
import sprite  # noqa: E402


class TestSprite(unittest.TestCase):
    def test_deterministic_and_seed_sensitive(self):
        self.assertEqual(sprite.generate("a"), sprite.generate("a"))
        self.assertNotEqual(sprite.text(sprite.generate("a")), sprite.text(sprite.generate("b")))

    def test_all_kinds_pass_check_over_seeds(self):
        for kind in sprite.TEMPLATES:
            texts = set()
            for sd in range(1, 61):
                sp = sprite.generate(str(sd), kind)
                self.assertEqual(sp["check"], [], (kind, sd))
                texts.add(sprite.text(sp))
            self.assertGreater(len(texts), 55, kind)

    def test_check_catches_asymmetry_island_and_open_outline(self):
        sp = sprite.generate("4", "monster")
        g = [r[:] for r in sp["grid"]]
        g[1][1] = sprite.BODY  # lone body cell in the frame margin, one side only
        bad = dict(sp, grid=g)
        msgs = " ".join(sprite.check(bad))
        self.assertIn("mirror", msgs)
        self.assertIn("4-connected", msgs)
        self.assertIn("outline open", msgs)

    def test_png_written(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.png")
            self.assertEqual(sprite.main(["sheet", "--seed", "1", "--count", "4", "--kind", "mix", "--png", p]), 0)
            with open(p, "rb") as f:
                self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")


if __name__ == "__main__":
    unittest.main()
