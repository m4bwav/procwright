"""Tests for voxcave.py (3D voxel caves). Written for procwright 2026-12-19."""
import hashlib, os, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "procwright", "scripts"))
import voxcave as vc  # noqa: E402


def hv(vol):
    return hashlib.sha256(vc.slices_text(vol).encode()).hexdigest()[:16]


class TestVoxcave(unittest.TestCase):
    def test_ca_deterministic_and_sealed(self):
        a, b = vc.cave_ca(24, 20, 10, "s"), vc.cave_ca(24, 20, 10, "s")
        self.assertEqual(hv(a), hv(b))
        self.assertNotEqual(hv(a), hv(vc.cave_ca(24, 20, 10, "t")))
        self.assertTrue(all(c == 1 for row in a[0] for c in row))
        self.assertTrue(all(a[z][y][0] == 1 for z in range(10) for y in range(20)))

    def test_box_counts_matches_brute_force(self):
        v = vc.cave_ca(9, 8, 7, "b", steps=0, shell=False)
        c = vc.box_counts(v)
        for z in range(7):
            for y in range(8):
                for x in range(9):
                    n = sum(v[zz][yy][xx] if 0 <= zz < 7 and 0 <= yy < 8 and 0 <= xx < 9 else 1
                            for zz in (z - 1, z, z + 1) for yy in (y - 1, y, y + 1) for xx in (x - 1, x, x + 1))
                    self.assertEqual(c[z][y][x], n)

    def test_regions_are_six_connected(self):
        v = vc.new_vol(5, 5, 5)
        v[2][2][2] = 0; v[3][3][3] = 0  # diagonal only: two regions
        self.assertEqual(len(vc.regions(v)[1]), 2)
        v[2][2][3] = 0; v[2][3][3] = 0  # face path 2,2,2 -> 2,2,3 -> 2,3,3 -> 3,3,3
        self.assertEqual(vc.regions(v)[1], [4])

    def test_connect_modes(self):
        for mode in ("keep", "tunnel"):
            v = vc.connect(vc.cave_ca(32, 32, 12, "c1"), mode)
            self.assertTrue(vc.stats(v)["connected"], mode)

    def test_worms_deterministic_and_carve(self):
        a = vc.cave_worms(32, 32, 12, "w")
        self.assertEqual(hv(a), hv(vc.cave_worms(32, 32, 12, "w")))
        s = vc.stats(a)
        self.assertGreater(s["air"], 0.03)
        self.assertGreater(s["z_span"], 3)

    def test_sheet_and_cli(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "s.png")
        self.assertEqual(vc.main(["ca", "--width", "16", "--height", "16", "--depth", "6", "--sheet", p]), 0)
        with open(p, "rb") as f:
            self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")
        self.assertEqual(vc.main(["range", "--method", "worms", "--seeds", "2", "--width", "16", "--height", "16", "--depth", "6"]), 0)


if __name__ == "__main__":
    unittest.main()
