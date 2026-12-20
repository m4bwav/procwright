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
        bad = subprocess.run([sys.executable, os.path.join(SCRIPTS, "pcg.py"), "sfx", "--chip", "NOPE"],
                             capture_output=True, text=True)
        self.assertNotEqual(bad.returncode, 0)


class TestChipGB(unittest.TestCase):
    def test_register_formulas(self):
        self.assertEqual(chip.gb_pulse_x(440.0), 1750)        # 131072 / (2048 - 1750) = 439.8 Hz
        self.assertEqual(chip.gb_wave_x(440.0), 1899)         # 65536 / 149 = 439.8 Hz
        self.assertLess(abs(chip.cents(chip.gb_hz("pulse1", 1750), 440.0)), 2)
        self.assertEqual(chip.gb_noise_hz(0, 0), 524288.0)    # r = 0 counts as 0.5
        self.assertTrue(all(len(w) == 32 and max(w) <= 15 and min(w) >= 0 for w in chip.GB_WAVES.values()))

    def test_every_category_obeys_the_chip(self):
        for pr in chip.CATEGORIES:
            r = chip.gb_range(25, pr, 0.0, pcg)
            self.assertEqual(r["breaks"], 0, pr)
            self.assertGreaterEqual(r["distinct"], 20, pr)
        self.assertEqual(chip.gb_range(5, "jingle", 0.0, pcg)["channels"], ["noise", "pulse1", "pulse2", "wave"])

    def test_check_catches_illegal_values(self):
        row = {c: {"on": 0} for c in chip.GB_CHANNELS}
        row["pulse1"] = {"on": 1, "x": 2048, "duty": 0.5, "vol": 8}       # x is 11-bit
        row["wave"] = {"on": 1, "x": 100, "level": 1, "vol": 8}            # wave has no volume, only a level
        row["noise"] = {"on": 1, "r": 0, "s": 14, "width": 0, "vol": 3}    # s 14, 15 stop the clock
        self.assertEqual(len(chip.gb_check([row])), 3)
        self.assertEqual(len(chip.gb_check([], [16] * 32)), 1)             # wave RAM is 4-bit
        self.assertEqual(len(chip.gb_check([], [1] * 31)), 1)              # and 32 samples

    def test_deterministic_and_nes_unchanged(self):
        a, b = chip.gb(7, "jingle", 0.0, pcg), chip.gb(7, "jingle", 0.0, pcg)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        tmp = tempfile.mkdtemp()
        h = []
        for i in range(2):
            p = os.path.join(tmp, "%d.wav" % i)
            ev = []
            chip.render_gb(chip.gb(3, "laser", 0.0, pcg), p, pcg, events=ev)
            h.append(hashlib.sha1(open(p, "rb").read()).hexdigest())
            self.assertTrue(ev and all(e["row"] in chip.GB_CHANNELS for e in ev))
        self.assertEqual(h[0], h[1])
        p = os.path.join(tmp, "nes.wav")
        chip.render_nes(chip.nes(4, "jingle", 0.0, pcg), p, pcg)
        self.assertEqual(hashlib.md5(open(p, "rb").read()).hexdigest(), "58bfae1d522b97d95dff17d28db69f2c")

    def test_saw_and_sine_use_the_wave_channel(self):
        for sd in range(1, 40):
            res = pcg.sfx(sd, "laser")
            if res["params"]["wave"] in ("saw", "sine"):
                frames, _, table = chip.gb_from_sfx(res)
                self.assertTrue(any(f["wave"]["on"] for f in frames))
                self.assertEqual(table, "saw" if res["params"]["wave"] == "saw" else "sine")
                return
        self.skipTest("no saw/sine laser in seeds 1..39")

    def test_cli(self):
        out = subprocess.run([sys.executable, os.path.join(SCRIPTS, "pcg.py"), "sfx", "--chip", "gb",
                              "--preset", "coin", "--range", "5"], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout)["chip"], "GB")


class TestChipSNES(unittest.TestCase):
    def test_pitch_and_rate_formulas(self):
        self.assertEqual(chip.snes_pitch(440.0), 1802)          # 32000 * 1802 / 4096 / 32 = 439.9 Hz
        self.assertLess(abs(chip.cents(chip.snes_hz(1802), 440.0)), 2)
        self.assertEqual(len(chip.SNES_RATES), 32)
        self.assertEqual(chip.SNES_RATES[31], 1)

    def test_brr_round_trip(self):
        for kind in ("square", "saw", "sine"):
            pcm = chip.snes_cycle(kind)
            blocks = chip.brr_encode(pcm)
            self.assertEqual(len(blocks), 2)
            self.assertEqual(blocks[0]["filter"], 0)
            self.assertTrue(blocks[-1]["end"])
            dec = chip.brr_decode(blocks)
            self.assertLess(max(abs(a - b) for a, b in zip(pcm, dec)), 1500, kind)   # 4-bit nibbles, ~-18 dB worst

    def test_every_category_obeys_the_chip(self):
        for pr in chip.CATEGORIES:
            r = chip.snes_range(25, pr, 0.0, pcg)
            self.assertEqual(r["breaks"], 0, pr)
            self.assertGreaterEqual(r["distinct"], 20, pr)
        self.assertEqual(chip.snes_range(5, "jingle", 0.0, pcg)["channels"], ["v0", "v1", "v2", "v3"])

    def test_check_catches_illegal_values(self):
        x = chip.snes(2, "laser", 0.0, pcg)
        row = {v: {"on": 0} for v in chip.SNES_VOICES}
        row["v0"] = {"on": 1, "inst": 0, "pitch": 0x4000, "vol": 64}           # pitch is 14-bit
        row["v1"] = {"on": 1, "noise": 10, "vol": 64}
        row["v2"] = {"on": 1, "noise": 12, "vol": 200}                         # second noise rate, vol > 127
        bad = chip.snes_check([row], x["instruments"], x["echo"])
        self.assertEqual(len(bad), 3)
        echo = dict(x["echo"], edl=15, fir=[127, 127, 0, 0, 0, 0, 0, 0])       # FIR sum 254 would blow up
        self.assertTrue(chip.snes_check([], x["instruments"], echo))
        big = [dict(x["instruments"][0], brr=x["instruments"][0]["brr"] * 3000)]
        self.assertTrue(any("ARAM" in b for b in chip.snes_check([], big, x["echo"])))

    def test_deterministic_and_other_chips_unchanged(self):
        a, b = chip.snes(7, "jingle", 0.0, pcg), chip.snes(7, "jingle", 0.0, pcg)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        tmp = tempfile.mkdtemp()
        h = []
        for i in range(2):
            p = os.path.join(tmp, "%d.wav" % i)
            ev = []
            chip.render_snes(chip.snes(3, "coin", 0.0, pcg), p, pcg, events=ev)
            h.append(hashlib.sha1(open(p, "rb").read()).hexdigest())
            self.assertTrue(ev)
        self.assertEqual(h[0], h[1])
        out = subprocess.run([sys.executable, os.path.join(SCRIPTS, "pcg.py"), "sfx", "--chip", "snes",
                              "--preset", "explosion", "--range", "5"], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout)["breaks"], 0)


class TestChipGEN(unittest.TestCase):
    def test_register_formulas(self):
        b, fn = chip.gen_fnum(440.0)
        self.assertEqual((b, fn), (4, 1083))                          # 1083 * 53267 * 8 / 2^20 = 440.1 Hz
        self.assertLess(abs(chip.cents(chip.gen_fm_hz(b, fn), 440.0)), 2)
        self.assertEqual(chip.gen_psg_n(440.0), 254)                  # 3579545 / (32 * 254) = 440.4 Hz
        self.assertEqual(chip.gen_fnum(20000.0)[0], 7)

    def test_every_category_obeys_the_chip(self):
        for pr in chip.CATEGORIES:
            r = chip.gen_range(25, pr, 0.0, pcg)
            self.assertEqual(r["breaks"], 0, pr)
            self.assertGreaterEqual(r["distinct"], 20, pr)
        self.assertEqual(chip.gen_range(5, "jingle", 0.0, pcg)["channels"], ["fm1", "fm2", "noise", "psg1"])

    def test_check_catches_illegal_values(self):
        x = chip.gen(2, "jingle", 0.0, pcg)
        row = dict(x["frames"][0])
        row["fm1"] = dict(row["fm1"], fnum=2048)                     # F-number is 11-bit
        row["psg1"] = dict(row["psg1"], att=16)                      # attenuation is 4-bit
        row["noise"] = {"on": 1, "white": 1, "rate": 4, "att": 0}      # rate code 0..3
        self.assertEqual(len(chip.gen_check([row], x["patches"])), 3)
        bad = [dict(x["patches"][0], alg=8)]
        self.assertTrue(chip.gen_check([], bad))
        op = dict(x["patches"][0]["ops"][0], tl=128)
        self.assertTrue(chip.gen_check([], [dict(x["patches"][0], ops=[op] * 4)]))

    def test_waves_pick_the_right_chip(self):
        for pr, ch in (("explosion", "noise"), ("coin", "psg1")):
            self.assertEqual(chip.gen(1, pr, 0.0, pcg)["stats"]["channels"], [ch], pr)
        saw = [s for s in range(1, 40) if pcg.sfx(s, "laser")["params"]["wave"] == "saw"][0]
        x = chip.gen(saw, "laser", 0.0, pcg)
        self.assertEqual(x["stats"]["channels"], ["fm1"])
        self.assertEqual(x["patches"][0]["name"], "saw")

    def test_deterministic_and_other_chips_unchanged(self):
        a, b = chip.gen(7, "jingle", 0.0, pcg), chip.gen(7, "jingle", 0.0, pcg)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        tmp = tempfile.mkdtemp()
        h = []
        for i in range(2):
            p = os.path.join(tmp, "%d.wav" % i)
            ev = []
            chip.render_gen(chip.gen(3, "jingle", 0.0, pcg), p, pcg, events=ev)
            h.append(hashlib.sha1(open(p, "rb").read()).hexdigest())
            self.assertTrue(ev)
        self.assertEqual(h[0], h[1])
        out = subprocess.run([sys.executable, os.path.join(SCRIPTS, "pcg.py"), "sfx", "--chip", "gen",
                              "--preset", "hit", "--range", "5"], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout)["breaks"], 0)


class TestChipSID(unittest.TestCase):
    def test_register_formulas(self):
        self.assertEqual(chip.sid_freq(440.0), 7218)                   # 7218 * 1022727 / 2^24 = 440.0 Hz
        self.assertLess(abs(chip.cents(chip.sid_hz(7218), 440.0)), 1)
        self.assertEqual(chip.sid_freq(9999.0), 65535)                # 16-bit register, top ~3995 Hz
        self.assertEqual(chip.sid_ms_index(48, chip.SID_DECAY_MS), 2)

    def test_every_category_obeys_the_chip(self):
        for pr in chip.CATEGORIES:
            r = chip.sid_range(25, pr, 0.0, pcg)
            self.assertEqual(r["breaks"], 0, pr)
            self.assertGreaterEqual(r["distinct"], 20, pr)
        self.assertEqual(chip.sid_range(5, "jingle", 0.0, pcg)["channels"], ["v1", "v2", "v3"])

    def test_check_catches_illegal_values(self):
        x = chip.sid(2, "jingle", 0.0, pcg)
        row = dict(x["frames"][0])
        row["v1"] = dict(row["v1"], pw=4096)                          # pulse width is 12-bit
        row["v2"] = dict(row["v2"], ring=1)                           # ring mod needs the triangle
        row["filter"] = dict(row["filter"], fc=2048)                  # cutoff is 11-bit
        self.assertEqual(len(chip.sid_check([row])), 3)
        row = dict(x["frames"][0], v1=dict(x["frames"][0]["v1"], freq=70000))
        self.assertEqual(len(chip.sid_check([row])), 1)

    def test_ring_sync_and_filter_are_used(self):
        blip = chip.sid(1, "blip", 0.0, pcg)
        self.assertTrue(blip["stats"]["ring_or_sync"])
        self.assertEqual(blip["frames"][0]["v1"]["wave"], "tri")
        saw = [s for s in range(1, 40) if pcg.sfx(s, "laser")["params"]["wave"] == "saw"][0]
        self.assertTrue(chip.sid(saw, "laser", 0.0, pcg)["frames"][0]["v1"]["sync"])
        ex = chip.sid(1, "explosion", 0.0, pcg)["frames"]
        self.assertEqual(ex[0]["v1"]["filt"], 1)
        self.assertGreater(ex[0]["filter"]["fc"], ex[-1]["filter"]["fc"])     # low-pass sweeps shut

    def test_deterministic_and_other_chips_unchanged(self):
        a, b = chip.sid(7, "jingle", 0.0, pcg), chip.sid(7, "jingle", 0.0, pcg)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        tmp = tempfile.mkdtemp()
        h = []
        for i in range(2):
            p = os.path.join(tmp, "%d.wav" % i)
            ev = []
            chip.render_sid(chip.sid(3, "jingle", 0.0, pcg), p, pcg, events=ev)
            h.append(hashlib.sha1(open(p, "rb").read()).hexdigest())
            self.assertTrue(ev)
        self.assertEqual(h[0], h[1])
        out = subprocess.run([sys.executable, os.path.join(SCRIPTS, "pcg.py"), "sfx", "--chip", "sid",
                              "--preset", "hit", "--range", "5"], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout)["breaks"], 0)


class TestChipAPPLE2(unittest.TestCase):
    def test_loop_formulas(self):
        self.assertEqual(chip.a2_half(1), 18)                          # 13 + 5 cycles per count
        nh, nl = chip.a2_tone(1000.0, 0.5)
        self.assertLess(abs(chip.cents(chip.a2_tone_hz(nh, nl), 1000.0)), 10)
        self.assertEqual(chip.a2_duet_n(10.0), 255)                    # 8-bit duet counter
        self.assertEqual(chip.a2_n(10 ** 9), 65535)

    def test_every_category_obeys_the_chip(self):
        for pr in chip.CATEGORIES:
            r = chip.apple2_range(25, pr, 0.0, pcg)
            self.assertEqual(r["breaks"], 0, pr)
            self.assertGreaterEqual(r["distinct"], 20, pr)
        self.assertEqual(chip.apple2_range(5, "jingle", 0.0, pcg)["channels"], ["bass", "lead"])
        self.assertLess(chip.apple2_range(25, "jingle", 0.0, pcg)["max_cents_off"], 50)

    def test_check_catches_illegal_values(self):
        x = chip.apple2(2, "jingle", 0.0, pcg)
        row = x["frames"][0]
        self.assertEqual(len(chip.a2_check([dict(row, spk2={"on": 1})])), 1)     # one speaker
        self.assertEqual(len(chip.a2_check([{"spk": dict(row["spk"], n1=256)}])), 1)
        self.assertEqual(len(chip.a2_check([{"spk": {"on": 1, "mode": "tone", "nh": 0, "nl": 5}}])), 1)
        self.assertEqual(len(chip.a2_check([{"spk": {"on": 1, "mode": "pwm"}}])), 1)

    def test_fade_is_pulse_width(self):
        fr = chip.apple2(1, "coin", 0.0, pcg)["frames"]
        duty = [chip.a2_half(f["spk"]["nh"]) / float(chip.a2_half(f["spk"]["nh"]) + chip.a2_half(f["spk"]["nl"]))
                for f in fr]
        self.assertGreater(duty[0], duty[-1])
        self.assertEqual(chip.apple2(1, "explosion", 0.0, pcg)["frames"][0]["spk"]["mode"], "noise")

    def test_deterministic_and_other_chips_unchanged(self):
        a, b = chip.apple2(7, "jingle", 0.0, pcg), chip.apple2(7, "jingle", 0.0, pcg)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        tmp = tempfile.mkdtemp()
        h = []
        for i in range(2):
            p = os.path.join(tmp, "%d.wav" % i)
            ev = []
            chip.render_apple2(chip.apple2(3, "jingle", 0.0, pcg), p, pcg, events=ev)
            h.append(hashlib.sha1(open(p, "rb").read()).hexdigest())
            self.assertEqual({e["row"] for e in ev}, {"lead", "bass"})
        self.assertEqual(h[0], h[1])
        out = subprocess.run([sys.executable, os.path.join(SCRIPTS, "pcg.py"), "sfx", "--chip", "apple2",
                              "--preset", "hit", "--range", "5"], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout)["breaks"], 0)


class TestChipPCSPK(unittest.TestCase):
    def test_timer_formulas(self):
        self.assertEqual(chip.pc_div(1193182.0 / 1000), 1000)          # f = PIT / divisor
        self.assertEqual(chip.pc_div(1.0), 65535)                       # 16-bit divisor
        self.assertLess(abs(chip.cents(chip.pc_hz(chip.pc_div(440.0)), 440.0)), 2)

    def test_every_category_obeys_the_chip(self):
        for pr in chip.CATEGORIES:
            r = chip.pcspk_range(25, pr, 0.0, pcg)
            self.assertEqual(r["breaks"], 0, pr)
            self.assertGreaterEqual(r["distinct"], 20, pr)
            self.assertEqual(r["channels"], ["spk"], pr)

    def test_check_catches_illegal_values(self):
        self.assertEqual(len(chip.pc_check([{"spk": {"on": 1}, "spk2": {"on": 1}}])), 1)
        self.assertEqual(len(chip.pc_check([{"spk": {"on": 1, "mode": "tone", "div": 65536}}])), 1)
        self.assertEqual(len(chip.pc_check([{"spk": {"on": 1, "mode": "pwm", "div": 16, "src": "noise",
                                                     "hold": 1, "amp": 0.5}}])), 1)  # carrier audible
        self.assertEqual(len(chip.pc_check([{"spk": {"on": 1, "mode": "fm"}}])), 1)

    def test_noise_is_pwm_and_tones_cut_off(self):
        ex = chip.pcspk(1, "explosion", 0.0, pcg)["frames"]
        self.assertTrue(all(f["spk"]["mode"] == "pwm" for f in ex))
        self.assertGreater(ex[0]["spk"]["amp"], ex[-1]["spk"]["amp"])
        coin = chip.pcspk(1, "coin", 0.0, pcg)["frames"]
        self.assertEqual(coin[0]["spk"]["mode"], "tone")

    def test_deterministic_and_other_chips_unchanged(self):
        a, b = chip.pcspk(7, "jingle", 0.0, pcg), chip.pcspk(7, "jingle", 0.0, pcg)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        tmp = tempfile.mkdtemp()
        h = []
        for i in range(2):
            p = os.path.join(tmp, "%d.wav" % i)
            ev = []
            chip.render_pcspk(chip.pcspk(3, "jingle", 0.0, pcg), p, pcg, events=ev)
            h.append(hashlib.sha1(open(p, "rb").read()).hexdigest())
            self.assertIn("spk", {e["row"] for e in ev})
        self.assertEqual(h[0], h[1])
        out = subprocess.run([sys.executable, os.path.join(SCRIPTS, "pcg.py"), "sfx", "--chip", "pcspk",
                              "--preset", "hit", "--range", "5"], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout)["breaks"], 0)


class TestChipOPL2(unittest.TestCase):
    def test_fnum_formula(self):
        b, fn = chip.opl_fnum(440.0)
        self.assertLessEqual(fn, 1023)
        self.assertLess(abs(chip.cents(chip.opl_hz(b, fn), 440.0)), 3)
        self.assertEqual(chip.opl_fnum(1e6), (7, 1023))

    def test_every_category_obeys_the_chip(self):
        for pr in chip.CATEGORIES:
            r = chip.opl2_range(25, pr, 0.0, pcg)
            self.assertEqual(r["breaks"], 0, pr)
            self.assertGreaterEqual(r["distinct"], 20, pr)

    def test_check_catches_illegal_values(self):
        pt = [chip._opl_patch("organ")]
        row = {c: chip._off() for c in chip.OPL_CHANNELS}
        row["rhy"] = {"on": 1}
        row["c8"] = {"on": 1, "block": 3, "fnum": 500, "patch": 0, "vol": 0}
        self.assertEqual(len(chip.opl_check([row], pt)), 1)       # rhythm mode owns 7-9
        bad = chip._opl_patch("organ")
        bad["ops"][1]["ws"] = 5                                     # OPL3-only waveform
        self.assertEqual(len(chip.opl_check([], [bad])), 1)
        row["rhy"] = {"on": 0}
        row["c8"]["fnum"] = 1024                                    # 10-bit F-number
        self.assertEqual(len(chip.opl_check([row], pt)), 1)

    def test_jingle_uses_rhythm_mode(self):
        j = chip.opl2(2, "jingle", 0.0, pcg)
        self.assertIn("rhy", j["stats"]["channels"])
        self.assertFalse(any(f[c]["on"] for f in j["frames"] for c in ("c7", "c8", "c9")))

    def test_deterministic_and_dac(self):
        self.assertEqual(chip.opl_dac(0.5), chip.opl_dac(0.5))
        self.assertNotEqual(chip.opl_dac(0.9) * 32767 % 64, 1)
        tmp = tempfile.mkdtemp()
        h = []
        for i in range(2):
            p = os.path.join(tmp, "%d.wav" % i)
            ev = []
            chip.render_opl2(chip.opl2(3, "jingle", 0.0, pcg), p, pcg, events=ev)
            h.append(hashlib.sha1(open(p, "rb").read()).hexdigest())
            self.assertIn("bd", {e["row"] for e in ev})
        self.assertEqual(h[0], h[1])
        out = subprocess.run([sys.executable, os.path.join(SCRIPTS, "pcg.py"), "sfx", "--chip", "opl2",
                              "--preset", "laser", "--range", "5"], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout)["breaks"], 0)


class TestChipSB(unittest.TestCase):
    def test_time_constant(self):
        self.assertEqual(chip.sb_tc(22050), 211)
        self.assertAlmostEqual(chip.sb_rate(156), 10000.0)

    def test_every_category_obeys_the_chip(self):
        for pr in chip.CATEGORIES:
            r = chip.sb_range(25, pr, 0.0, pcg)
            self.assertEqual(r["breaks"], 0, pr)
            self.assertGreaterEqual(r["distinct"], 20, pr)

    def test_check_catches_illegal_values(self):
        res = chip.sb(1, "explosion", 0.0, pcg)
        self.assertEqual(chip.sb_check(res["frames"], res["patches"], [[300]]), ["sample 0: not 8-bit unsigned"])
        self.assertEqual(len(chip.sb_check(res["frames"], res["patches"], [[128] * 70000])), 1)
        f = [dict(res["frames"][0], pcm=dict(res["frames"][0]["pcm"], tc=240))]
        self.assertEqual(len(chip.sb_check(f, res["patches"], res["samples"])), 1)

    def test_jingle_drums_on_pcm(self):
        j = chip.sb(2, "jingle", 0.0, pcg)
        self.assertIn("pcm", j["stats"]["channels"])
        self.assertFalse(any(f["rhy"]["on"] for f in j["frames"]))
        self.assertEqual(len(j["samples"]), 2)

    def test_fm_part_matches_opl2_and_deterministic(self):
        tmp = tempfile.mkdtemp()
        a, b = os.path.join(tmp, "o.wav"), os.path.join(tmp, "s.wav")
        chip.render_opl2(chip.opl2(4, "coin", 0.0, pcg), a, pcg)
        chip.render_sb(chip.sb(4, "coin", 0.0, pcg), b, pcg)
        self.assertEqual(open(a, "rb").read(), open(b, "rb").read())
        h = []
        for i in range(2):
            p = os.path.join(tmp, "%d.wav" % i)
            ev = []
            chip.render_sb(chip.sb(3, "jingle", 0.0, pcg), p, pcg, events=ev)
            h.append(hashlib.sha1(open(p, "rb").read()).hexdigest())
            self.assertIn("pcm", {e["row"] for e in ev})
        self.assertEqual(h[0], h[1])
        out = subprocess.run([sys.executable, os.path.join(SCRIPTS, "pcg.py"), "sfx", "--chip", "sb",
                              "--preset", "hit", "--range", "5"], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout)["breaks"], 0)


class TestChipPaula(unittest.TestCase):
    def test_period(self):
        self.assertEqual(chip.paula_per(440.0, 32), 252)
        self.assertAlmostEqual(chip.paula_hz(252, 32), 439.844, places=2)

    def test_every_category_obeys_the_chip(self):
        for pr in chip.CATEGORIES:
            r = chip.paula_range(25, pr, 0.0, pcg)
            self.assertEqual(r["breaks"], 0, pr)
            self.assertGreaterEqual(r["distinct"], 20, pr)
            self.assertLess(r["max_cents_off"], 8.0, pr)

    def test_check_catches_illegal_values(self):
        res = chip.paula(1, "coin", 0.0, pcg)
        f = [dict(res["frames"][0], ch0=dict(res["frames"][0]["ch0"], per=100))]
        self.assertEqual(len(chip.paula_check(f, res["samples"])), 1)
        f = [dict(res["frames"][0], ch0=dict(res["frames"][0]["ch0"], vol=65))]
        self.assertEqual(len(chip.paula_check(f, res["samples"])), 1)
        self.assertEqual(chip.paula_check(res["frames"], [{"data": [0, 0, 0], "loop": 1}]),
                         ["sample 0: 3 bytes (AUDxLEN counts words, 1..65535)"])
        self.assertEqual(chip.paula_check(res["frames"], [{"data": [200, 0], "loop": 1}]), ["sample 0: not 8-bit signed"])

    def test_jingle_four_channels_hard_stereo(self):
        j = chip.paula(2, "jingle", 0.0, pcg)
        self.assertEqual(j["stats"]["channels"], list(chip.PAULA_CHANNELS))
        self.assertEqual(j["stats"]["pan"], {"ch0": "L", "ch1": "R", "ch2": "R", "ch3": "L"})

    def test_render_deterministic_and_others_unchanged(self):
        tmp = tempfile.mkdtemp()
        h = []
        for i in range(2):
            p = os.path.join(tmp, "%d.wav" % i)
            ev = []
            chip.render_paula(chip.paula(3, "jingle", 0.0, pcg), p, pcg, events=ev)
            h.append(hashlib.sha1(open(p, "rb").read()).hexdigest())
            self.assertEqual({e["row"] for e in ev}, set(chip.PAULA_CHANNELS))
        self.assertEqual(h[0], h[1])
        out = subprocess.run([sys.executable, os.path.join(SCRIPTS, "pcg.py"), "sfx", "--chip", "paula",
                              "--preset", "explosion", "--range", "5"], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout)["breaks"], 0)


if __name__ == "__main__":
    unittest.main()
