"""Tests for critter.py (creatures grown by a cellular automaton). Written for procwright 2026-12-31."""
# harvestwright: bsky-ca-critter https://bsky.app/profile/badpantssituation.bsky.social/post/3mbym5dk5c22t tier - 2026-12-31
import hashlib, io, json, os, struct, sys, tempfile, unittest, zlib
from contextlib import redirect_stderr, redirect_stdout
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "procwright", "scripts"))
import breed, critter  # noqa: E402


class TestCritter(unittest.TestCase):
    def test_same_seed_same_creature_and_golden(self):
        c = critter.generate("1")
        self.assertEqual(c, critter.generate("1"))
        self.assertNotEqual(c["loop"], critter.generate("2")["loop"])
        self.assertEqual(hashlib.sha256(json.dumps(c["loop"]).encode()).hexdigest()[:16], "7322997c52f7595f")

    def test_seeds_pass_at_every_size(self):
        for size, n in ((16, 12), (24, 25), (40, 5)):
            crs = [critter.generate(str(s), size) for s in range(1, n + 1)]
            self.assertEqual([c["check"] for c in crs], [[]] * n, size)
            self.assertEqual(len({json.dumps(c["loop"][0]) for c in crs}), n)

    def test_no_hole_blinks_inside(self):
        ring = {(x, y) for x in range(8) for y in range(8)}
        shut, open_ = ring - {(3, 3)}, ring - {(3, 3), (5, 5)}
        self.assertEqual(critter._calm([shut, open_], 8), [shut, shut])
        for seed in ("held-2", "7"):
            c = critter.generate(seed, 48)
            self.assertEqual(c["check"], [])

    def test_still_frame_is_a_parent_for_breed(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = os.path.join(d, "a.png"), os.path.join(d, "b.png")
            with redirect_stdout(io.StringIO()):
                for seed, p in (("1-3", a), ("1-5", b)):
                    self.assertEqual(critter.main(["gen", "--seed", seed, "--still", p]), 0)
                self.assertEqual(breed.main(["gen", a, b, "--out", os.path.join(d, "k.png")]), 0)

    def test_loop_goes_forward_and_back(self):
        for frames in (2, 3, 6):
            c = critter.generate("3", frames=frames)
            self.assertEqual(len(c["loop"]), 2 * frames - 2)
            self.assertEqual(c["loop"][frames:], c["loop"][frames - 2:0:-1])

    def test_eyes_are_in_every_frame(self):
        c = critter.generate("4")
        x, y = c["eyes"]
        for pix in c["loop"]:
            self.assertEqual(pix[y][x], (245, 245, 240))
            self.assertEqual(pix[y][23 - x], (245, 245, 240))
        self.assertIsNone(critter.generate("4", eyes=False)["eyes"])

    def test_check_names_the_faults(self):
        c = critter.generate("5")
        bodies = [{(x, y) for x in range(9, 15) for y in range(9, 15)}, {(x, y) for x in range(3, 21) for y in range(3, 21)}]
        loop = [[r[:] for r in f] for f in c["loop"]]
        loop[0][0][0], loop[1][11][11] = (1, 2, 3), (4, 5, 6)
        msgs = " ".join(critter.check(dict(c, loop=loop, moves=[0.89]), bodies, bodies[0]))
        for word in ("fills", "mirrored", "one piece", "outline", "changes 89%", "still pixel"):
            self.assertIn(word, msgs)
        self.assertIn("without motion", " ".join(critter.check(c, [bodies[1]] * 2, bodies[1])))

    def test_files(self):
        with tempfile.TemporaryDirectory() as d:
            strip, anim, view = (os.path.join(d, n) for n in ("s.png", "a.png", "v.png"))
            with redirect_stdout(io.StringIO()):
                self.assertEqual(critter.main(["gen", "--seed", "6", "--frames", "3", "--size", "16", "--out", strip,
                                               "--anim", anim, "--png", view, "--scale", "2"]), 0)
            loop = critter.generate("6", 16, 3)["loop"]
            rows = breed.read_png(strip)
            self.assertEqual([[r[k * 16:(k + 1) * 16] for r in rows] for k in range(4)], loop)
            with open(anim, "rb") as f:
                data = f.read()
            pos, tags, seqs = 8, [], []
            while pos < len(data):
                n, tag = struct.unpack(">I4s", data[pos:pos + 8])
                body = data[pos + 8:pos + 8 + n]
                self.assertEqual(struct.unpack(">I", data[pos + 8 + n:pos + 12 + n])[0], zlib.crc32(tag + body) & 0xFFFFFFFF)
                tags.append(tag)
                if tag in (b"fcTL", b"fdAT"):
                    seqs.append(struct.unpack(">I", body[:4])[0])
                pos += 12 + n
            self.assertEqual(tags, [b"IHDR", b"acTL", b"fcTL", b"IDAT"] + [b"fcTL", b"fdAT"] * 3 + [b"IEND"])
            self.assertEqual(seqs, list(range(7)))

    def test_bad_input_is_refused(self):
        for extra in (["--size", "15"], ["--size", "17"], ["--size", "200"], ["--frames", "1"], ["--frames", "99"]):
            with redirect_stderr(io.StringIO()):
                self.assertEqual(critter.main(["gen"] + extra), 2, extra)


if __name__ == "__main__":
    unittest.main()
