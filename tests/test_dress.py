"""Tests for pcg.dress (dungeon furniture dressing by room role). Written for procwright 0.104.0."""
import os, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "procwright", "scripts"))
import pcg  # noqa: E402


class TestDress(unittest.TestCase):
    def test_deterministic_and_seed_sensitive(self):
        g = pcg.bsp(3, 60, 30)
        self.assertEqual(pcg.dress(3, g), pcg.dress(3, g))
        self.assertNotEqual(pcg.dress(3, g)[0], pcg.dress(4, g)[0])

    def test_no_rule_breaks_over_generators(self):
        for gen in ("bsp", "rogue", "cave", "sieve", "lockkey", "cyclic", "mission", "floorplan", "prefab", "walk"):
            for sd in range(1, 6):
                g = pcg.GENERATORS[gen](sd, 60, 30)
                out, info = pcg.dress(sd, g)
                self.assertEqual(info["rule_breaks"], 0, (gen, sd))
                self.assertEqual(pcg.dress_check(g, out), 0)

    def test_roles_and_items(self):
        out, info = pcg.dress(1, pcg.lockkey(1, 60, 30))
        roles = info["roles"]
        self.assertEqual(roles.get("entrance"), 1)
        self.assertEqual(roles.get("boss"), 1)
        self.assertEqual(roles.get("treasure"), 1)
        self.assertGreater(info["items"].get("torch", 0), 0)
        # lock/key letters survive untouched
        self.assertEqual(sorted(c for c in "".join(out) if c.isalpha()),
                         sorted(c for c in "".join(pcg.lockkey(1, 60, 30)) if c.isalpha()))

    def test_check_catches_a_blocked_corridor(self):
        g = ["#####", "#...#", "#####"]
        self.assertEqual(pcg.dress_check(g, ["#####", "#.$.#", "#####"]), 1)
        self.assertEqual(pcg.dress_check(g, ["#####", "#.,.#", "##!##"]), 0)

    def test_cli_png(self):
        with tempfile.TemporaryDirectory() as d:
            png = os.path.join(d, "d.png")
            self.assertEqual(pcg.main(["dress", "--gen", "bsp", "--seed", "3", "--png", png,
                                       "--out", os.path.join(d, "d.txt")]), 0)
            with open(png, "rb") as f:
                self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")


if __name__ == "__main__":
    unittest.main()
