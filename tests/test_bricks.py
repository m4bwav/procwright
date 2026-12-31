"""Tests for bricks.py (toy-brick builds that hold together). Written for procwright 2026-12-31."""
# harvestwright: brickpack https://github.com/nicoptere/brickpack MIT - 2026-12-31
import io, json, os, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "procwright", "scripts"))
import bricks as bk  # noqa: E402
from pcg import write_png  # noqa: E402

CUBE = "".join("v %d %d %d\n" % (x, y, z) for x in (0, 1) for y in (0, 1) for z in (0, 1)) + \
    "f 1 2 4 3\nf 5 7 8 6\nf 1 5 6 2\nf 3 4 8 7\nf 1 3 7 5\nf 2 6 8 4\n"


def hang_together(parts):
    """One piece? A walk from part to part over studs, written without the script's own code."""
    cells = [{(x + i, y + j, z + k) for i in range(sx) for j in range(sy) for k in range(h)} for x, y, z, sx, sy, h, _ in parts]
    todo, seen = [0], {0}
    while todo:
        n = todo.pop()
        near = {(x, y, z + d) for x, y, z in cells[n] for d in (1, -1)}
        for m, c in enumerate(cells):
            if m not in seen and near & c:
                seen.add(m)
                todo.append(m)
    return len(seen) == len(parts)


class TestBricks(unittest.TestCase):
    def test_same_seed_same_build_and_golden(self):
        a, b = bk.build(bk.tower("1"), "1"), bk.build(bk.tower("1"), "1")
        self.assertEqual(a, b)
        self.assertEqual((len(a["parts"]), a["cells"], a["parts"][0][:6]), GOLDEN)

    def test_builds_are_one_piece_of_real_parts(self):
        for spec in ("tower:2", "tower:7", "tree:3", "tree:8", "sprite:ship:4"):
            o = bk.build(bk.shape(spec), "t")
            self.assertEqual((spec, o["check"]), (spec, []))
            self.assertTrue(hang_together(o["parts"]), spec)
            seen = [(x + i, y + j, z + k) for x, y, z, sx, sy, h, _ in o["parts"] for i in range(sx) for j in range(sy) for k in range(h)]
            self.assertEqual(len(seen), len(set(seen)))
            self.assertEqual(len(seen), o["cells"] - o["dropped"])

    def test_repair_is_needed_and_works(self):
        cells = bk.shape("tree:3")
        self.assertGreater(bk.build(cells, "t")["loose_at_first"], 0)
        self.assertGreater(bk.build(cells, "t", rounds=0)["dropped"], bk.build(cells, "t")["dropped"])

    def test_a_cube_mesh_is_a_full_block_and_not_mirrored(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "cube.obj")
            with open(p, "w") as f:
                f.write(CUBE)
            self.assertEqual(len(bk.from_obj(p, 4, (1, 2, 3))), 4 * 4 * 10)
            with open(p, "w") as f:           # a tall box to the right (+x), a low one to the viewer (+z)
                for k, (x, y, z, h) in enumerate(((0, 0, 0, 1), (1, 0, 0, 4), (0, 0, 1, 2))):
                    f.write("".join("v %d %d %d\n" % (x + i, y + j * h, z + m) for i in (0, 1) for j in (0, 1) for m in (0, 1)))
                    f.write("".join("f " + " ".join(str(int(v) + 8 * k) for v in l.split()[1:]) + "\n" for l in CUBE.splitlines() if l[0] == "f"))
            c = bk.from_obj(p, 8, (1, 2, 3))
            top = {q: max(z for x, y, z in c if (x, y) == q) for q in ((0, 0), (3, 0), (0, 3))}
            self.assertGreater(top[(3, 0)], top[(0, 3)])
            self.assertGreater(top[(0, 3)], top[(0, 0)])

    def test_bodies_pushed_into_each_other_are_one(self):
        def box(o, x0, x1):
            return "".join("v %g %g %g\n" % (x, y, z) for x in (x0, x1) for y in (0, 1) for z in (0, 1)) + "".join(
                "f " + " ".join(str(int(v) + o) for v in l.split()[1:]) + "\n" for l in CUBE.splitlines() if l[0] == "f")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "two.obj")
            with open(p, "w") as f:
                f.write(box(0, 0, 2) + box(8, 1, 4))
            self.assertEqual(len(bk.from_obj(p, 8, (1, 2, 3))), 8 * 2 * 5)

    def test_the_larger_body_is_kept_and_stands(self):
        low = {(x, y, 0): (9, 9, 9 * x) for x in range(3) for y in range(3)}          # many small parts, on the ground
        high = {(x + 9, y, z + 4): (9, 9, 9) for x in range(8) for y in range(4) for z in range(6)}
        o = bk.build({**low, **high})
        self.assertEqual(o["dropped"], 9)
        self.assertTrue(o["stands"])

    def test_sprite_rim_has_the_colour_of_its_pixel(self):
        c = bk.shape("sprite:ship:4")
        for (x, y, z), v in c.items():
            if y == 0 and any((x + i, 0, z + k) not in c for i, k in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                self.assertEqual(v, c[(x, 1, z)])

    def test_check_sees_faults(self):
        cells = bk.tower("3")
        low = [min(p[k] for p in cells) for k in range(3)]
        cells = {(x - low[0], y - low[1], z - low[2]): c for (x, y, z), c in cells.items()}

        def broken(change):
            o = bk.build(cells, "1")
            change(o)
            return " ".join(bk.check(o, cells))
        self.assertIn("two parts", broken(lambda o: o["parts"].append(o["parts"][0])))
        self.assertIn("not covered", broken(lambda o: o["parts"].pop()))
        self.assertIn("wrong colour", broken(lambda o: o["parts"][-1].__setitem__(6, [1, 2, 3])))
        self.assertIn("no such part", broken(lambda o: o["parts"][0].__setitem__(3, 5)))
        two = {(0, 0, 0): (9, 9, 9), (5, 0, 0): (9, 9, 9)}
        self.assertIn("2 pieces", " ".join(bk.build(two)["check"]))

    def test_ldraw(self):
        o = bk.build({(x, y, z): (255, 0, 16) for x in range(4) for y in range(2) for z in range(3)})
        self.assertEqual(len(o["parts"]), 1)
        self.assertIn("1 0x2FF0010 40 -24 -20 1 0 0 0 1 0 0 0 1 3001.dat", bk.ldraw(o, "a.ldr"))

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            f = [os.path.join(d, n) for n in ("a.png", "s.png", "a.ldr", "in.png")]
            write_png(f[3], 3, 3, [bytes((200, 0, 0)) * 3] * 3, rgb=True)
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(bk.main(["gen", f[3], "--size", "100", "--png", f[0], "--steps", f[1], "--ldr", f[2], "--json"]), 0)
                self.assertEqual(bk.main(["range", "tree", "--seeds", "2"]), 0)
                self.assertEqual(bk.main(["sheet", "tower", "--count", "2", "--size", "64", "--png", f[0]]), 0)
            self.assertEqual(json.loads(out.getvalue().splitlines()[0])["cells"], 180)
            self.assertTrue(all(os.path.getsize(p) > 100 for p in f[:3]))
            with redirect_stderr(io.StringIO()):
                bad = os.path.join(d, "bad.obj")
                with open(bad, "w") as g:
                    g.write("v 0 0 0\nf 1 2 3\n")
                for args in ([bad], ["nothing.png"], ["tower:1", "--studs", "1"], ["tower:1", "--colour", "red"]):
                    self.assertEqual(bk.main(["gen"] + args), 2)


GOLDEN = (389, 3596, [4, 1, 0, 6, 2, 3])

if __name__ == "__main__":
    unittest.main()
