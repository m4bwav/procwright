"""chip.py: sfx --chip NES obeys the 2A03's limits and replays from a seed."""
import hashlib, json, os, subprocess, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "skills", "procwright", "scripts")
sys.path.insert(0, SCRIPTS)
import pcg  # noqa: E402
import chip  # noqa: E402


class TestChipNES(unittest.TestCase):
    def test_timer_formulas(self):
        self.assertEqual(chip.pulse_timer(440.0), 253)      # CPU / (16 * 254) = 440.4 Hz
        self.assertEqual(chip.tri_timer(440.0), 126)
        self.assertLess(abs(chip.cents(chip.timer_hz("pulse1", 253), 440.0)), 2)
        self.assertEqual(len(chip.NOISE_PERIOD), 16)

    def test_every_category_obeys_the_chip(self):
        for pr in chip.CATEGORIES:
            r = chip.nes_range(25, pr, 0.0, pcg)
            self.assertEqual(r["breaks"], 0, pr)
            self.assertGreaterEqual(r["distinct"], 20, pr)
            self.assertLessEqual(len(r["channels"]), 4)

    def test_check_catches_illegal_values(self):
        row = {c: {"on": 0} for c in chip.CHANNELS}
        row["pulse1"] = {"on": 1, "timer": 5, "duty": 0.5, "vol": 8}       # below 8 is silent on hardware
        row["triangle"] = {"on": 1, "timer": 100, "vol": 8}                 # triangle has no volume
        row["noise"] = {"on": 1, "period": 16, "mode": 0, "vol": 3}
        self.assertEqual(len(chip.nes_check([row])), 3)
        row = {c: {"on": 0} for c in chip.CHANNELS}
        row["pulse2"] = {"on": 1, "timer": 300, "duty": 0.33, "vol": 8}    # not one of the four duties
        self.assertEqual(len(chip.nes_check([row])), 1)

    def test_deterministic_frames_and_wav(self):
        a = chip.nes(7, "jingle", 0.0, pcg)
        b = chip.nes(7, "jingle", 0.0, pcg)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        self.assertNotEqual(a["frames"], chip.nes(8, "jingle", 0.0, pcg)["frames"])
        tmp = tempfile.mkdtemp()
        h = []
        for i in range(2):
            p = os.path.join(tmp, "%d.wav" % i)
            ev = []
            chip.render_nes(chip.nes(3, "coin", 0.0, pcg), p, pcg, events=ev)
            h.append(hashlib.sha1(open(p, "rb").read()).hexdigest())
            self.assertTrue(ev and all(e["row"] in chip.CHANNELS for e in ev))
        self.assertEqual(h[0], h[1])

    def test_sfx_mapping_keeps_the_sound(self):
        res = pcg.sfx(5, "laser")
        frames, _ = chip.nes_from_sfx(res)
        self.assertEqual(len(frames), max(2, round(res["params"]["dur"] * 60)))
        on = [f["pulse1"] for f in frames if f["pulse1"]["on"]]
        self.assertGreater(on[-1]["timer"], on[0]["timer"])               # laser falls: period grows

    def test_cli(self):
        out = subprocess.run([sys.executable, os.path.join(SCRIPTS, "pcg.py"), "sfx", "--chip", "NES",
                              "--preset", "jingle", "--range", "5"], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout)["breaks"], 0)
        bad = subprocess.run([sys.executable, os.path.join(SCRIPTS, "pcg.py"), "sfx", "--chip", "SID"],
                             capture_output=True, text=True)
        self.assertNotEqual(bad.returncode, 0)


if __name__ == "__main__":
    unittest.main()
