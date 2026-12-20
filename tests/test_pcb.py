"""Tests for pcb.py (procedural circuit boards). Written for procwright 2026-12-20."""
import copy, hashlib, json, os, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "procwright", "scripts"))
import pcb  # noqa: E402


def hb(board):
    return hashlib.sha256(json.dumps(board, sort_keys=True).encode()).hexdigest()[:16]


class TestPcb(unittest.TestCase):
    def test_deterministic_and_seed_sensitive(self):
        self.assertEqual(hb(pcb.generate("a")), hb(pcb.generate("a")))
        self.assertNotEqual(hb(pcb.generate("a")), hb(pcb.generate("b")))

    def test_boards_pass_check_over_seeds(self):
        for sd in range(1, 9):
            b = pcb.generate(str(sd))
            self.assertEqual(pcb.check(b), [], sd)
            self.assertGreaterEqual(b["stats"]["completion"], 0.9, sd)

    def test_steps_are_45_degree_moves(self):
        b = pcb.generate("1")
        for paths in b["routes"].values():
            for p in paths:
                for a, c in zip(p, p[1:]):
                    if a[2] == c[2]:
                        self.assertEqual(max(abs(a[0] - c[0]), abs(a[1] - c[1])), 1)
                    else:
                        self.assertEqual(a[:2], c[:2])

    def test_check_catches_short_and_break(self):
        b = pcb.generate("2")
        keys = sorted(b["routes"], key=int)
        bad = copy.deepcopy(b)
        bad["routes"][keys[1]][0].insert(1, list(bad["routes"][keys[0]][0][1]))
        self.assertTrue(pcb.check(bad))
        broke = copy.deepcopy(b)
        path = broke["routes"][keys[0]][0]
        del path[len(path) // 2:]
        self.assertTrue(any("not connected" in s or "step" in s for s in pcb.check(broke)))

    def test_check_catches_crossing_diagonals(self):
        b = {"width": 4, "height": 4, "parts": [{"kind": "part", "pads": [[0, 0], [1, 1]], "body": None},
                                                 {"kind": "part", "pads": [[1, 0], [0, 1]], "body": None}],
             "nets": [[[0, 0], [1, 1]], [[1, 0], [0, 1]]],
             "routes": {"0": [[[0, 0, 0], [1, 1, 0]]], "1": [[[1, 0, 0], [0, 1, 0]]]}}
        self.assertTrue(any("crosses" in s for s in pcb.check(b)))
        b["routes"]["1"] = [[[1, 0, 1], [0, 1, 1]]]  # other layer: fine
        self.assertEqual(pcb.check(b), [])

    def test_png_and_cli(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "b.png")
            self.assertEqual(pcb.main(["gen", "--seed", "4", "--width", "40", "--height", "28",
                                       "--parts", "8", "--png", out]), 0)
            with open(out, "rb") as f:
                self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")

    def test_sheet_writes_png(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "s.png")
            self.assertEqual(pcb.main(["sheet", "--count", "2", "--width", "32", "--height", "20",
                                       "--parts", "5", "--png", out]), 0)
            self.assertEqual(open(out, "rb").read(4)[1:], b"PNG")

