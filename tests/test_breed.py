"""Tests for breed.py (offspring of two sprites). Written for procwright 2026-12-31."""
# harvestwright: bsky-sprite-breed https://bsky.app/profile/badpantssituation.bsky.social/post/3mc3aczallc2p tier - 2026-12-31
import hashlib, io, json, os, struct, sys, tempfile, unittest, zlib
from contextlib import redirect_stderr, redirect_stdout
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "procwright", "scripts"))
import breed  # noqa: E402

PAIRS = [("icon:sword:3", "icon:gem:2"), ("sprite:monster:3", "sprite:ship:4"), ("sprite:humanoid:3", "icon:potion:5")]


def parents(a, b, anchor="auto"):
    return breed.align(breed.load_parent(a), breed.load_parent(b), anchor)


def png(w, h, depth, ctype, raw, extra=b"", inter=0):
    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, depth, ctype, 0, 0, inter)) + extra
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class TestBreed(unittest.TestCase):
    def read(self, data):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.png")
            with open(p, "wb") as f:
                f.write(data)
            return breed.read_png(p)

    def test_same_seed_same_child_and_golden(self):
        pa, pb = parents(*PAIRS[0])
        k = breed.breed(pa, pb, "1")
        self.assertEqual(k, breed.breed(pa, pb, "1"))
        self.assertNotEqual(k["pix"], breed.breed(pa, pb, "2")["pix"])
        self.assertEqual(hashlib.sha256(json.dumps(k["pix"]).encode()).hexdigest()[:16], "c1f8fbec540e1665")

    def test_offspring_pass_and_differ(self):
        for a, b in PAIRS:
            pa, pb = parents(a, b)
            kids = [breed.breed(pa, pb, str(s)) for s in range(1, 21)]
            self.assertEqual([k["check"] for k in kids], [[]] * 20, (a, b))
            self.assertGreater(len({json.dumps(k["pix"]) for k in kids}), 18)

    def test_mix_ends_give_one_parent(self):
        pa, pb = parents(*PAIRS[0])
        for mix, want in ((0, 1.0), (1, 0.0)):
            k = breed.breed(pa, pb, "1", mix=mix, steps=0)
            self.assertEqual(k["share_a"], want)
            self.assertLess(k["differs_a" if want else "differs_b"], 0.05)

    def test_mirrored_parents_mirrored_child(self):
        pa, pb = parents("sprite:monster:3", "sprite:ship:4")
        k = breed.breed(pa, pb, "5")
        self.assertTrue(k["mirrored"] and breed._mirrored(k["pix"]))
        self.assertFalse(breed._mirrored(breed.breed(pa, pb, "5", mirror="off")["pix"]))

    def test_automaton_never_splits_and_spares_the_held_part(self):
        pa, pb = parents(*PAIRS[2])
        h, w = len(pa), len(pa[0])
        keep = breed._held(w, h, "b")
        for s in range(12):
            cells = {p: pa[p[1]][p[0]] for p in breed._cells(pa)}
            held, n = {p: cells.get(p) for p in keep}, len(breed._pieces(cells))
            breed.grow(cells, {p: 1.0 for p in cells}, w, h, breed.Rng("t", s), 12, 1.0, keep)
            self.assertLessEqual(len(breed._pieces(cells)), n)
            self.assertEqual({p: cells.get(p) for p in keep}, held)

    def test_similar_parents_and_uneven_mixes_pass(self):
        pa, _ = parents(*PAIRS[0])
        red = [[c and (c[2], c[0] // 2, c[1]) for c in r] for r in pa]
        self.assertEqual([breed.breed(pa, red, str(s))["check"] for s in range(5)], [[]] * 5)
        ga, gb = parents("icon:gem:3", "icon:gem:11")
        for mix in (0.2, 0.8):
            self.assertEqual([breed.breed(ga, gb, str(s), mix=mix)["check"] for s in range(10)], [[]] * 10)

    def test_held_part_stays_also_in_mirrored_children(self):
        pa, pb = parents(*PAIRS[1])
        h, w = len(pa), len(pa[0])
        for hold in ("l", "bl", "b", "c"):
            keep = breed._held(w, h, hold)
            for s in range(6):
                kid = breed.breed(pa, pb, str(s), hold=hold, outline="off")
                self.assertEqual(kid["check"], [])
                self.assertEqual(kid["mirrored"], hold in "bc")
        with self.assertRaises(ValueError):
            breed.breed(pa, pb, hold="l", mirror="on")

    def test_check_names_the_faults(self):
        pa, pb = parents(*PAIRS[0])
        k = breed.breed(pa, pb, "1")
        pix = [r[:] for r in k["pix"]]
        full = breed._cells(pix)
        x, y = next((x, y) for y in range(k["h"]) for x in range(k["w"])
                    if not any((x + i, y + j) in full for i in (-1, 0, 1) for j in (-1, 0, 1)))
        pix[y][x] = (1, 2, 3)
        bad = dict(k, pix=pix, share_a=0.99, **breed.measure(pix, pa, pb))
        msgs = " ".join(breed.check(bad, pa, pb))
        for word in ("pieces", "neither parent", "missing"):
            self.assertIn(word, msgs)
        self.assertIn("copy", " ".join(breed.check(dict(k, pix=pa, **breed.measure(pa, pa, pb)), pa, pb)))

    def test_reads_palette_16_bit_grey_and_interlaced(self):
        plte = struct.pack(">I", 6) + b"PLTE" + bytes((9, 8, 7, 200, 100, 50))
        plte += struct.pack(">I", zlib.crc32(plte[4:]) & 0xFFFFFFFF)
        self.assertEqual(self.read(png(3, 1, 1, 3, b"\x00\x40", plte)), [[(9, 8, 7), (200, 100, 50), (9, 8, 7)]])
        self.assertEqual(self.read(png(2, 1, 16, 6, b"\x00" + b"\xff\xff\x80\x80\x00\x00\xff\xff" + b"\x00" * 8)),
                         [[(255, 128, 0), None]])
        self.assertEqual(self.read(png(2, 1, 2, 0, b"\x00\x60")), [[(85,) * 3, (170,) * 3]])
        # Adam7, 3x3 grey: pass 1 (0,0); 4 (2,0); 5 row 2: (0,2) (2,2); 6 (1,0) (1,2); 7 row 1
        raw = b"\x00\x01" + b"\x00\x03" + b"\x00\x07\x09" + b"\x00\x02" + b"\x00\x08" + b"\x00\x04\x05\x06"
        self.assertEqual(self.read(png(3, 3, 8, 0, raw, inter=1)),
                         [[(v,) * 3 for v in r] for r in ((1, 2, 3), (4, 5, 6), (7, 8, 9))])
        for broken in (b"nothing", png(2, 1, 8, 6, b"\x00\x01"), png(1, 1, 8, 0, b"\x00\x05")[:-20] + b"\x00" * 20, png(200, 1, 8, 0, b"\x00" * 201), png(1, 1, 8, 3, b"\x00\x00")):
            with self.assertRaises(ValueError):
                self.read(broken)

    def test_written_png_reads_back(self):
        pa, pb = parents(*PAIRS[1])
        with tempfile.TemporaryDirectory() as d:
            one, view = os.path.join(d, "o.png"), os.path.join(d, "v.png")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(breed.main(["gen", *PAIRS[1], "--seed", "4", "--out", one, "--png", view, "--scale", "1", "--json"]), 0)
            self.assertEqual(json.loads(out.getvalue())["pix"],
                             [[list(c) if c else None for c in r] for r in breed.read_png(one)])
            self.assertEqual(len(breed.read_png(view)[0]), 3 * (len(pa[0]) + 2))

    def test_parents_of_different_size_line_up_at_the_anchor(self):
        pa, pb = parents("sprite:humanoid:3", "icon:gem:2", "bl")
        self.assertEqual((len(pa), len(pa[0])), (len(pb), len(pb[0])))
        for p in (pa, pb):
            xs, ys = zip(*breed._cells(p))
            self.assertEqual((min(xs), max(ys)), (1, len(p) - 2))

    def test_bad_input_is_refused(self):
        for extra in (["--mix", "nan"], ["--mix", "2"], ["--steps", "-1"], ["--rough", "nan"]):
            with redirect_stderr(io.StringIO()):
                self.assertEqual(breed.main(["gen", *PAIRS[0]] + extra), 2, extra)
        with redirect_stderr(io.StringIO()):
            self.assertEqual(breed.main(["gen", "no.png", "icon:gem:1"]), 2)
            self.assertEqual(breed.main(["gen", "icon:axe:1", "icon:gem:1"]), 2)
            for flag in ("--out", "--png"):
                self.assertEqual(breed.main(["gen", *PAIRS[0], flag, os.path.join(HERE, "no", "such", "x.png")]), 2)
        with self.assertRaises(ValueError):
            breed.align([[None]], [[(1, 2, 3)]])


if __name__ == "__main__":
    unittest.main()
