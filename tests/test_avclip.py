"""avclip.py: the synced highlight video must light each event exactly while it sounds."""
import json, os, shutil, subprocess, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "procwright", "scripts"))
import pcg  # noqa: E402
import avclip  # noqa: E402

FPS = 30


def px(fr, x, y):
    o = (int(y) * avclip.W + int(x)) * 3
    return tuple(fr[o:o + 3])


class TestAvclip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _render(self, fn, *a, **k):
        ev = []
        wav = os.path.join(self.tmp, "x.wav")
        fn(*a, path=wav, events=ev, **k)
        s, rate = avclip.read_wav(wav)
        return ev, s, rate

    def test_event_times_match_audio_schedule(self):
        res = pcg.rhythm(1)
        ev, s, rate = self._render(pcg.render_rhythm_wav, res, bpm=120)
        step = 4 * 60.0 / 120 / res["steps"]
        kicks = sorted(e["t"] for e in ev if e["row"] == "kick")
        want = [i * step for i, c in enumerate(res["patterns"]["kick"]) if c == "x"]
        self.assertEqual(kicks, want)
        notes = sorted(e["t"] for e in ev if e["group"] == "note")
        self.assertEqual(notes, sorted(n["step"] * step for n in res["notes"]))

    def test_chord_highlight_frames_match_event_times(self):
        prog = pcg.chords(1)
        ev, s, rate = self._render(pcg.render_chords_wav, prog, bpm=120)
        ev = sorted(ev, key=lambda e: (e["t"], e["row"]))
        _, _, boxes = avclip._layout(ev, len(s) / float(rate))
        frames = list(avclip.frames(s, rate, ev, "roll", FPS, pad=0))
        lit = avclip.COL["chord"][1]
        for i, e in enumerate(ev):
            if e["group"] != "chord":
                continue
            x0, y0, x1, y1 = boxes[i]
            cy = (y0 + y1) / 2
            for k, (now, fr) in enumerate(frames):
                ph = avclip.playhead_x(now, len(s), rate)
                cx = x0 + 2 if abs(ph - (x0 + 2)) > 4 else x1 - 3   # a pixel the playhead does not cover
                on = e["t"] <= now < e["t"] + e["d"]
                self.assertEqual(px(fr, cx, cy) == lit, on, "chord %s frame %d t=%.3f" % (e["label"], k, now))

    def test_waveform_playhead_position(self):
        res = pcg.sfx(1, "laser")
        wav = os.path.join(self.tmp, "s.wav")
        pcg.render_sfx_wav(res, wav)
        s, rate = avclip.read_wav(wav)
        dur = len(s) / float(rate)
        y = avclip.BOT - 3                    # below the waveform, only the playhead is white there
        for now, fr in avclip.frames(s, rate, [], "wave", FPS, pad=0):
            xs = [x for x in range(avclip.W) if px(fr, x, y) == avclip.HEAD]
            want = avclip.X0 + min(avclip.X1 - avclip.X0 - 1, int(round(now / dur * (avclip.X1 - avclip.X0))))
            self.assertEqual(xs[0], want)

    def test_played_part_tinted(self):
        res = pcg.sfx(1, "explosion")
        wav = os.path.join(self.tmp, "e.wav")
        pcg.render_sfx_wav(res, wav)
        s, rate = avclip.read_wav(wav)
        fr = list(avclip.frames(s, rate, [], "wave", FPS, pad=0))
        now, f = fr[len(fr) // 2]
        x = avclip.playhead_x(now, len(s), rate)
        mid = (avclip.TOP + avclip.BOT) // 2
        left = {px(f, xx, mid) for xx in range(avclip.X0, x - 2)}
        right = {px(f, xx, mid) for xx in range(x + 3, avclip.X1)}
        self.assertIn(avclip.WAVE_PLAYED, left)
        self.assertNotIn(avclip.WAVE_PLAYED, right)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs ffmpeg")
    def test_cli_mp4_is_h264_aac(self):
        out = os.path.join(self.tmp, "c.mp4")
        r = subprocess.run([sys.executable, pcg.__file__, "chords", "--seed", "2", "--mp4", out],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertGreater(json.loads(r.stdout)["video"]["frames"], 100)
        p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,pix_fmt", "-of", "csv=p=0", out],
                           capture_output=True, text=True).stdout.split()
        self.assertIn("h264,yuv420p", p)
        self.assertIn("aac", p)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "c.tmp.wav")))

    def test_no_drawtext_keeps_video(self):
        """An ffmpeg without drawtext (Homebrew's) still writes the clip, labels left off, with a warning."""
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpeg not on PATH")
        ev, _, _ = self._render(pcg.render_chords_wav, pcg.chords(2), bpm=160)
        wav = os.path.join(self.tmp, "x.wav")
        out = os.path.join(self.tmp, "nd.mp4")
        ff = shutil.which("ffmpeg")
        old = avclip._DRAWTEXT.get(ff)
        avclip._DRAWTEXT[ff] = False
        try:
            res = avclip.render(wav, out, events=ev, title="t")
        finally:
            if old is None:
                avclip._DRAWTEXT.pop(ff, None)
            else:
                avclip._DRAWTEXT[ff] = old
        self.assertTrue(os.path.getsize(out) > 1000)
        self.assertIn("drawtext", res["warning"])


if __name__ == "__main__":
    unittest.main()
