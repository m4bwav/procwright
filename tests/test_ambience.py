"""Tests for ambience.py (seamless weather and day-night loops). Written for procwright 2026-12-20."""
import hashlib, os, struct, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "procwright", "scripts"))
import ambience  # noqa: E402


def hs(samples):
    return hashlib.sha256(struct.pack("<%dd" % len(samples), *samples)).hexdigest()[:16]


class TestAmbience(unittest.TestCase):
    def test_deterministic_and_seed_sensitive(self):
        a, b = ambience.gen("storm", "1", 2.0), ambience.gen("storm", "1", 2.0)
        self.assertEqual(hs(a["samples"]), hs(b["samples"]))
        self.assertEqual(a["events"], b["events"])
        self.assertNotEqual(hs(a["samples"]), hs(ambience.gen("storm", "2", 2.0)["samples"]))

    def test_every_preset_loops_seamlessly_over_seeds(self):
        for p in ambience.PRESETS:
            for sd in range(1, 9):
                r = ambience.gen(p, str(sd), 3.0)
                self.assertTrue(r["check"]["ok"], (p, sd, r["check"]))
                self.assertEqual(len(r["samples"]), int(3.0 * ambience.RATE))

    def test_check_catches_a_seam_jump_and_a_dip(self):
        r = ambience.gen("wind", "3", 3.0)
        bad = list(r["samples"])
        bad[-1] = bad[0] + 2.0          # a click at the seam
        self.assertFalse(ambience.check(bad, bad)["seam_ok"])
        bed = list(r["samples"])
        h = int(0.25 * ambience.RATE)
        bed[:h] = [v * 0.1 for v in bed[:h]]   # a 20 dB dip after the seam
        self.assertFalse(ambience.check(r["samples"], bed)["level_ok"])

    def test_events_wrap_inside_the_loop(self):
        for sd in range(1, 6):
            r = ambience.gen("storm", str(sd), 4.0)
            for e in r["events"]:
                self.assertTrue(0 <= e["t"] < 4.0 and e["t"] + e["d"] <= 4.0 + 1e-6, e)

    def test_strip_segments_do_not_overlap(self):
        r = ambience.gen("night", "1", 4.0)
        segs = ambience.strip(r["events"], 4.0)
        self.assertTrue(segs)
        for a, b in zip(segs, segs[1:]):
            self.assertLessEqual(a["t"] + a["d"], b["t"] + 1e-6)
        self.assertTrue(all(s["group"] == "chord" for s in segs))

    def test_unknown_preset(self):
        with self.assertRaises(ValueError):
            ambience.gen("snow", "1", 1.0)


if __name__ == "__main__":
    unittest.main()
