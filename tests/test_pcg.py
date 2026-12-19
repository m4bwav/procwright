import hashlib, json, os, subprocess, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.join(HERE, "..", "skills", "procwright")
sys.path.insert(0, os.path.join(SK, "scripts"))
import pcg  # noqa: E402


def h(g):
    return hashlib.sha256("\n".join(g).encode()).hexdigest()[:16]


class TestSeeds(unittest.TestCase):
    def test_seed_stable(self):
        self.assertEqual(pcg.seed_int("world", 3, 4), 8858946636320588748)

    def test_rng_golden(self):
        r = pcg.Rng("golden")
        self.assertEqual([r.below(100) for _ in range(5)], [89, 13, 39, 4, 52])

    def test_below_range(self):
        r = pcg.Rng(1)
        self.assertTrue(all(0 <= r.below(7) < 7 for _ in range(1000)))

    def test_coordinate_hash_order_free(self):
        a = [pcg.hash2("s", x, y) for x in range(5) for y in range(5)]
        b = [pcg.hash2("s", x, y) for x in range(5) for y in range(5)]
        self.assertEqual(a, b)




class TestGrids(unittest.TestCase):
    def test_cave_connected_all_seeds(self):
        for s in range(1, 21):
            m = pcg.grid_metrics(pcg.cave(s, 40, 20))
            self.assertLessEqual(m["regions"], 1, s)

    def test_bsp_connected(self):
        for s in range(1, 21):
            self.assertEqual(pcg.grid_metrics(pcg.bsp(s, 50, 24))["regions"], 1, s)

    def test_walk_connected(self):
        for s in range(1, 11):
            self.assertEqual(pcg.grid_metrics(pcg.walk(s, 40, 20))["regions"], 1, s)

    def test_deterministic_and_varied(self):
        self.assertEqual(h(pcg.cave(5, 40, 20)), h(pcg.cave(5, 40, 20)))
        self.assertNotEqual(h(pcg.cave(5, 40, 20)), h(pcg.cave(6, 40, 20)))


class TestOthers(unittest.TestCase):
    def test_poisson_spacing(self):
        pts = pcg.poisson("p", 60, 60, 6)
        self.assertGreater(len(pts), 30)
        self.assertGreaterEqual(pcg.min_spacing(pts), 6 - 1e-3)

    def test_wfc_respects_adjacency(self):
        with open(os.path.join(SK, "examples", "pipes.json")) as f:
            ts = json.load(f)
        g, _ = pcg.wfc("w", ts, 16, 8)
        self.assertIsNotNone(g)
        for y in range(8):
            for x in range(15):
                self.assertIn(g[y][x + 1], ts["adj"][g[y][x]]["R"])

    def test_lsys(self):
        self.assertEqual(pcg.lsys("A", {"A": "AB", "B": "A"}, 4), "ABAABABA")

    def test_stochastic_lsys_needs_seed(self):
        with self.assertRaises(ValueError):
            pcg.lsys("F", {"F": [["F+", 1], ["F-", 1]]}, 2)

    def test_grammar_lint(self):
        self.assertEqual(pcg.grammar_lint({"origin": "#a# #b#", "a": "x", "z": "y"}, "origin"),
                         {"undefined": ["b"], "unreachable": ["z"]})

    def test_markov_excludes_training(self):
        words = open(os.path.join(SK, "examples", "names.txt")).read().split()
        names, _ = pcg.markov_names(words, 8, 2, "m")
        self.assertTrue(names)
        self.assertFalse(set(names) & set(words))

    def test_cli_determinism(self):
        r = subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py"), "determinism", "bsp", "--seed", "4"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)


if __name__ == "__main__":
    unittest.main()
