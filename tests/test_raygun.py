"""Tests for raygun.py (ray guns from typed parts). Written for procwright 2026-12-20."""
import copy, hashlib, json, os, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "procwright", "scripts"))
import raygun  # noqa: E402


def hg(g):
    return hashlib.sha256(json.dumps(g, sort_keys=True).encode()).hexdigest()[:16]


class TestRaygun(unittest.TestCase):
    def test_deterministic_and_seed_sensitive(self):
        self.assertEqual(hg(raygun.generate("a")), hg(raygun.generate("a")))
        self.assertNotEqual(hg(raygun.generate("a")), hg(raygun.generate("b")))

    def test_guns_pass_check_over_seeds(self):
        for sd in range(1, 121):
            g = raygun.generate(str(sd))
            self.assertEqual(g["check"], [], sd)
            self.assertLessEqual(g["cost"], g["budget"])

    def test_every_gun_has_grip_and_emitter(self):
        for sd in range(1, 41):
            fits = {t for n in raygun.generate(str(sd))["nodes"] for t in raygun.PARTS["parts"][n["part"]].get("fits", [])}
            self.assertTrue({"grip", "emitter"} <= fits, sd)

    def test_check_catches_missing_emitter_and_bad_roll(self):
        g = raygun.generate("5")
        bad = copy.deepcopy(g)
        for n in bad["nodes"]:
            if raygun.PARTS["parts"][n["part"]].get("fits") == ["emitter"]:
                n["part"] = "fin_blade"
        self.assertTrue(any("emitter" in p for p in raygun.check(bad)))
        bad2 = copy.deepcopy(g)
        bad2["nodes"][0]["roll"][0] = raygun.ROLL + 5
        self.assertTrue(any("roll" in p for p in raygun.check(bad2)))

    def test_rarity_mix_and_variety(self):
        guns = [raygun.generate(str(sd)) for sd in range(1, 201)]
        self.assertGreaterEqual(len({g["rarity"] for g in guns}), 4)
        self.assertGreaterEqual(len({json.dumps([n["part"] for n in g["nodes"]]) for g in guns}), 120)

    def test_png_and_cli(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.png")
            self.assertEqual(raygun.main(["sheet", "--seed", "1", "--count", "4", "--png", p]), 0)
            with open(p, "rb") as f:
                self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")


    def test_rare_and_up_get_a_suffix_from_the_second_stat(self):
        seen = set()
        for sd in range(1, 60):
            g = raygun.generate(str(sd))
            has = any(g["name"].endswith(v) for v in raygun.SUFFIX.values())
            self.assertEqual(has, g["rarity"] in ("rare", "epic", "legendary"), g["name"])
            seen.add(has)
        self.assertEqual(seen, {True, False})


if __name__ == "__main__":
    unittest.main()
