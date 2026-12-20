"""Tests for lits.py (LITS puzzles with one solution). Written for procwright 2026-12-20."""
import copy, itertools, os, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "procwright", "scripts"))
import lits  # noqa: E402
from pcg import Rng  # noqa: E402


def valid(b, reg, w, h):
    nb = lits.nbrs(w, h)
    tets = []
    for cells in lits.regions_of(reg):
        on = [i for i in cells if b[i]]
        if len(on) != 4 or not lits.connected(on, nb) or lits.shape_of(on, w) is None:
            return False
        tets.append((on, lits.shape_of(on, w)))
    sh = [i for i in range(w * h) if b[i]]
    if not lits.connected(sh, nb):
        return False
    if any(all(b[k] for k in blk) for c in sh for blk in lits.blocks_with(c, w, h)):
        return False
    return not any(tets[x][1] == tets[y][1] and lits.touches(tets[x][0], tets[y][0], nb)
                   for x in range(len(tets)) for y in range(x + 1, len(tets)))


class TestLits(unittest.TestCase):
    def test_shapes(self):
        self.assertEqual(len(lits.FIXED), 18)  # 8 L, 2 I, 4 T, 4 S; the O square is never legal
        self.assertEqual(lits.shape_of([0, 1, 2, 3], 4), "I")
        self.assertEqual(lits.shape_of([0, 1, 4, 5], 4), None)  # O
        self.assertEqual(lits.shape_of([1, 2, 4, 5], 4), "S")

    def test_deterministic_and_seed_sensitive(self):
        self.assertEqual(lits.generate("a", 6, 6)["hash"], lits.generate("a", 6, 6)["hash"])
        self.assertNotEqual(lits.generate("a", 6, 6)["hash"], lits.generate("b", 6, 6)["hash"])

    def test_unique_over_seeds(self):
        for sd in range(1, 11):
            p = lits.generate(str(sd), 6, 6)
            self.assertEqual(p["check"], [], sd)
            self.assertTrue(valid(p["solution"], p["regions"], 6, 6))

    def test_solver_matches_brute_force(self):
        for sd in range(4):
            sol, tets = lits.plant(Rng(str(sd), "p"), 4, 5, 0.5)
            reg = lits.grow_regions(Rng(str(sd), "g"), 4, 5, tets)
            found, complete, _ = lits.count_solutions(reg, 4, 5, cap=10 ** 6, nodes=10 ** 7)
            self.assertTrue(complete)
            bf = [list(b) for b in itertools.product([0, 1], repeat=20) if valid(b, reg, 4, 5)]
            self.assertEqual(sorted(found), sorted(bf), sd)
            self.assertIn(sol, bf)

    def test_check_catches_bad_answer(self):
        p = lits.generate("3", 6, 6)
        bad = copy.deepcopy(p)
        bad["solution"][bad["solution"].index(0)] = 1
        self.assertTrue(lits.check(bad))

    def test_cli_gen_png_and_solve_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            png, txt = os.path.join(d, "l.png"), os.path.join(d, "l.txt")
            self.assertEqual(lits.main(["gen", "--seed", "2", "--width", "6", "--height", "6",
                                        "--solution", "--png", png]), 0)
            self.assertTrue(open(png, "rb").read(8).startswith(b"\x89PNG"))
            open(txt, "w").write(lits.text(lits.generate("2", 6, 6)))
            self.assertEqual(lits.main(["solve", txt]), 0)


if __name__ == "__main__":
    unittest.main()
