"""Tests for clockwork.py (gear trains that keep time). Written for procwright 2026-12-31."""
# harvestwright: bsky-everyclock https://bsky.app/profile/badpantssituation.bsky.social/post/3n5weu7fslk23 tier - 2026-12-31
import io, json, math, os, re, struct, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "procwright", "scripts"))
import clockwork as cw  # noqa: E402


class TestClockwork(unittest.TestCase):
    def test_same_seed_same_clock_and_golden(self):
        c = cw.generate("1")
        self.assertEqual(c, cw.generate("1"))
        self.assertEqual(cw.svg(c), cw.svg(cw.generate("1")))
        self.assertEqual(c["pairs"], GOLDEN)

    def test_many_seeds_pass_and_differ(self):
        cks = [cw.generate(str(s)) for s in range(200)]
        self.assertEqual([c["check"] for c in cks], [[]] * 200)
        self.assertGreater(len({json.dumps(c["pairs"]) for c in cks}), 180)

    def test_step_lists_are_exact(self):
        for (a, b), (c, d) in cw.HOUR:
            self.assertEqual(F(b, a) * F(d, c), 12)
            self.assertEqual(a + b, c + d)
        for (a, b), (c, d) in cw.SECOND:
            self.assertEqual(F(b, a) * F(d, c), 60)

    def test_teeth_never_overlap_while_turning(self):
        # drawn outlines, turned through one tooth: no corner of one gear inside the other
        def inside(p, poly):
            hit = False
            for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
                if (y0 > p[1]) != (y1 > p[1]) and p[0] < x0 + (p[1] - y0) * (x1 - x0) / (y1 - y0):
                    hit = not hit
            return hit
        for seed in ("1", "2", "3"):
            c = cw.generate(seed)
            by = {}
            for g in c["gears"][:-1]:
                by.setdefault(g["layer"], []).append(g)
            for pair in by.values():
                self.assertEqual(len(pair), 2)
                one_tooth = 3600 / abs(float(F(pair[0]["per_hour"]))) / pair[0]["teeth"]
                for k in range(6):
                    polys = []
                    for g in pair:
                        a = g["turn"] + 2 * math.pi * float(F(g["per_hour"])) * one_tooth * k / 6 / 3600
                        polys.append([(g["x"] + x * math.cos(a) - y * math.sin(a), g["y"] + x * math.sin(a) + y * math.cos(a))
                                      for x, y in cw.outline(g)])
                    self.assertFalse(any(inside(p, polys[1]) for p in polys[0]), (seed, k))
                    self.assertFalse(any(inside(p, polys[0]) for p in polys[1]), (seed, k))

    def test_check_sees_faults(self):
        def broken(change):
            c = json.loads(json.dumps(cw.generate("1")))
            change(c)
            return " ".join(cw.check(c))
        self.assertIn("hour hand", broken(lambda c: c["pairs"][0].__setitem__(4, c["pairs"][0][4] + 1)))
        self.assertIn("second hand", broken(lambda c: c["pairs"][3].__setitem__(4, c["pairs"][3][4] + 1)))
        self.assertIn("pendulum", broken(lambda c: c.__setitem__("swing_s", "1")))
        self.assertIn("distance", broken(lambda c: c["arbors"]["1"].__setitem__(0, c["arbors"]["1"][0] + 1)))
        self.assertIn("tooth on tooth", broken(lambda c: c["gears"][1].__setitem__("turn", c["gears"][1]["turn"] + math.pi / c["gears"][1]["teeth"])))
        self.assertIn("runs into", broken(lambda c: c["arbors"].__setitem__("3", [8.0, 0.0])))

    def test_svg_hands_turn_at_the_right_speed(self):
        s = cw.svg(cw.generate("2"), speed=60)
        turns = re.findall(r'from="0 \S+ \S+" to="(-?\d+) \S+ \S+" dur="([\d.]+)s"', s)
        self.assertEqual([(int(a), float(b)) for a, b in turns[-6:]],
                         [(360, 720.0)] * 2 + [(360, 60.0)] * 2 + [(360, 1.0)] * 2)

    def test_svg_wheels_stay_in_step_for_hours(self):
        for speed in (1, 60, 3600, 2.5):
            for seed in ("2", "3", "4"):
                ck = cw.generate(seed)
                s = cw.svg(ck, speed)
                turns = re.findall(r'from="0 \S+ \S+" to="(-?\d+) \S+ \S+" dur="([\d.]+)s"', s)
                gears = sorted(ck["gears"], key=lambda g: (-g["layer"], -g["radius"]))
                for g, (deg, dur) in zip(gears, turns[::2]):
                    off = F(int(deg), 360) / F(dur) * 3600 - F(g["per_hour"]) * F(str(speed))
                    self.assertLess(abs(off), 0.001 if speed < 3600 else 0.05)     # turns after an hour of watching
                n, dur = re.search(r'values="([^"]+)".*? dur="([\d.]+)s"', s).groups()
                self.assertAlmostEqual(float(dur) / (len(n.split(";")) // 2) / (float(F(ck["swing_s"])) / speed), 1, 4)

    def test_escape_teeth_lean_the_way_they_turn(self):
        ways = set()
        for seed in range(12):
            g = next(g for g in cw.generate(seed)["gears"] if g["escape"])
            tooth = [math.atan2(y, x) for x, y in cw.outline(g)[:4]]
            lean = (tooth[1] + tooth[2]) - (tooth[0] + tooth[3])
            self.assertGreater(lean * float(F(g["per_hour"])), 0)
            ways.add(lean > 0)
        self.assertEqual(len(ways), 2)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            png, svg = os.path.join(d, "c.png"), os.path.join(d, "c.svg")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(cw.main(["gen", "--seed", "5", "--size", "120", "--png", png, "--svg", svg]), 0)
                self.assertEqual(cw.main(["sheet", "--count", "3", "--size", "64", "--png", os.path.join(d, "s.png")]), 0)
                self.assertEqual(cw.main(["range", "--seeds", "5"]), 0)
            self.assertIn("check: ok", out.getvalue())
            with open(png, "rb") as f:
                self.assertEqual(struct.unpack(">II", f.read()[16:24]), (120, 120))
            with redirect_stderr(io.StringIO()):
                self.assertEqual(cw.main(["gen", "--png", os.path.join(d, "no", "c.png")]), 2)
                for bad in (["gen", "--size", "5"], ["range", "--seeds", "0"], ["gen", "--speed", "nan"]):
                    with self.assertRaises(SystemExit):
                        cw.main(bad)


GOLDEN = [[1, 0, 10, 1, 45], [0, 1, 15, "hour", 40], [2, 0, 90, 2, 9], [3, 2, 96, 3, 16], [4, 3, 27, 4, 14]]

if __name__ == "__main__":
    unittest.main()
