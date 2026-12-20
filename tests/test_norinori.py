"""Tests for norinori.py (Norinori puzzles with one solution). Written for procwright 2026-12-20."""
import copy, itertools, os, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "procwright", "scripts"))
import norinori  # noqa: E402


def brute(reg, w, h):
    nb = norinori.nbrs(w, h)
    out = []
    for b in itertools.product([0, 1], repeat=w * h):
        if all(sum(b[i] for i in c) == 2 for c in norinori.regions_of(reg)) and \
                all(sum(b[j] for j in nb[i]) == 1 for i in range(w * h) if b[i]):
            out.append(list(b))
    return out


class TestNorinori(unittest.TestCase):
    def test_deterministic_and_seed_sensitive(self):
        self.assertEqual(norinori.generate("a", 6, 6)["hash"], norinori.generate("a", 6, 6)["hash"])
        self.assertNotEqual(norinori.generate("a", 6, 6)["hash"], norinori.generate("b", 6, 6)["hash"])

    def test_unique_over_seeds(self):
        for sd in range(1, 21):
            p = norinori.generate(str(sd), 6, 6)
            self.assertEqual(p["check"], [], sd)
            self.assertEqual(sum(p["solution"]), 2 * p["region_count"])

    def test_solver_matches_brute_force(self):
        for sd in range(8):
            p = norinori.generate(str(sd), 4, 4, regrows=0, layouts=1, moves=0)
            found, complete, _ = norinori.count_solutions(p["regions"], 4, 4, cap=10 ** 6, nodes=10 ** 7)
            self.assertTrue(complete)
            self.assertEqual(sorted(found), sorted(brute(p["regions"], 4, 4)), sd)

    def test_check_catches_bad_answer_and_split_region(self):
        p = norinori.generate("3", 6, 6)
        bad = copy.deepcopy(p)
        i = bad["solution"].index(0)
        bad["solution"][i] = 1
        self.assertTrue(norinori.check(bad))
        bad = copy.deepcopy(p)
        bad["regions"][0] = max(bad["regions"]) + 1  # lone cell region with no shaded pair
        self.assertTrue(any("region" in x or "solutions" in x for x in norinori.check(bad)))

    def test_cli_gen_png_and_solve_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            png, txt = os.path.join(d, "n.png"), os.path.join(d, "n.txt")
            self.assertEqual(norinori.main(["gen", "--seed", "2", "--width", "6", "--height", "6",
                                            "--solution", "--png", png]), 0)
            self.assertTrue(open(png, "rb").read(8).startswith(b"\x89PNG"))
            p = norinori.generate("2", 6, 6)
            open(txt, "w").write(norinori.text(p))
            self.assertEqual(norinori.main(["solve", txt]), 0)

    def test_grade_spreads_and_is_deterministic(self):
        gs = set()
        for sd in range(1, 13):
            p = norinori.generate(str(sd), 8, 8)
            self.assertIn(p["grade"], ("easy", "medium", "hard"))
            self.assertEqual(norinori.grade(p["regions"], 8, 8), (p["solve_nodes"], p["grade"]))
            gs.add(p["grade"])
        self.assertGreaterEqual(len(gs), 2)


if __name__ == "__main__":
    unittest.main()
