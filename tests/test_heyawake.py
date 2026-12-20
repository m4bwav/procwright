"""Tests for heyawake.py (Heyawake puzzles with one solution). Written for procwright 2026-12-20."""
import copy, itertools, os, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "procwright", "scripts"))
import heyawake  # noqa: E402


def brute(reg, clues, w, h):
    regs = heyawake.regions_of(reg)
    out = []
    for b in itertools.product([0, 1], repeat=w * h):
        b = list(b)
        if all(sum(b[i] for i in regs[k]) == n for k, n in clues.items()) and heyawake.legal(b, reg, w, h):
            out.append(b)
    return out


class TestHeyawake(unittest.TestCase):
    def test_deterministic_and_seed_sensitive(self):
        self.assertEqual(heyawake.generate("a", 6, 6)["hash"], heyawake.generate("a", 6, 6)["hash"])
        self.assertNotEqual(heyawake.generate("a", 6, 6)["hash"], heyawake.generate("b", 6, 6)["hash"])

    def test_unique_over_seeds(self):
        for sd in range(1, 16):
            for clues in ("min", "all"):
                p = heyawake.generate(str(sd), 6, 6, clues)
                self.assertEqual(p["check"], [], (sd, clues))
            self.assertEqual(len(p["clues"]), p["room_count"])

    def test_solver_matches_brute_force(self):
        for sd in range(6):
            p = heyawake.generate(str(sd), 4, 4, "min")
            cl = {int(k): v for k, v in p["clues"].items()}
            for clues in (cl, dict(list(cl.items())[:1])):
                found, complete, _ = heyawake.count_solutions(p["regions"], clues, 4, 4, cap=10 ** 5, nodes=10 ** 6)
                self.assertTrue(complete)
                self.assertEqual(sorted(found), sorted(brute(p["regions"], clues, 4, 4)), sd)

    def test_shaded_clue_is_readable_on_answer_image(self):
        lum = lambda c: 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
        for sd in range(40):
            p = heyawake.generate(str(sd), 6, 6, "all")
            shaded = [k for k in p["clues"] if p["solution"][p["regions"].index(int(k))]]
            if shaded:
                break
        self.assertTrue(shaded)
        img, W, _ = heyawake.pixels(p, True)
        cell = p["regions"].index(int(shaded[0]))
        x0, y0 = (cell % p["w"]) * 24 + 4, (cell // p["w"]) * 24 + 4
        cols = {bytes(img[y][3 * x:3 * x + 3]) for y in range(y0, y0 + 10) for x in range(x0, x0 + 6)}
        # the clue digit must stand far off the dark shading (40, 44, 60)
        self.assertTrue(any(lum(c) - lum((40, 44, 60)) > 120 for c in cols))

    def test_check_catches_bad_answer(self):
        p = heyawake.generate("3", 6, 6)
        bad = copy.deepcopy(p)
        i = bad["solution"].index(1)
        bad["solution"][i + 1 if i + 1 < 36 else i - 1] = 1
        self.assertTrue(heyawake.check(bad))

    def test_cli_gen_png_and_solve_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            png, txt = os.path.join(d, "h.png"), os.path.join(d, "h.txt")
            self.assertEqual(heyawake.main(["gen", "--seed", "2", "--width", "6", "--height", "6",
                                            "--solution", "--png", png]), 0)
            self.assertTrue(open(png, "rb").read(8).startswith(b"\x89PNG"))
            p = heyawake.generate("2", 6, 6)
            open(txt, "w").write(heyawake.text(p))
            self.assertEqual(heyawake.main(["solve", txt]), 0)


if __name__ == "__main__":
    unittest.main()
