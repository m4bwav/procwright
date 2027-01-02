"""Tests for scansion.py (metre, rhyme and form of English verse). Written for procwright 2027-01-01."""
import contextlib, io, json, os, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "procwright", "scripts"))
import scansion as sc  # noqa: E402

DICT = os.path.join(HERE, "scansion_words.txt")
W = sc.Words(DICT)
VILLANELLE = """They are all gone away,
The House is shut and still,
There is nothing more to say.

Through broken walls and gray
The winds blow bleak and shrill:
They are all gone away.

Nor is there one to-day
To speak them good or ill:
There is nothing more to say.

Why is it then we stray
Around the sunken sill?
They are all gone away,

And our poor fancy-play
For them is wasted skill:
There is nothing more to say.

There is ruin and decay
In the House on the Hill:
They are all gone away,
There is nothing more to say.
"""  # Edwin Arlington Robinson, The House on the Hill, 1894
LIMERICK = "A programmer living in Kent\nWrote verses wherever he went.\nThey rhymed and they scanned,\nExactly as planned,\nBut nobody knew what they meant.\n"


def scan(line, metre="iambic", feet=5):
    return sc.scan(W, sc.tokens(line), metre, feet)


def run(*args, text=None):
    out, err = io.StringIO(), io.StringIO()
    with tempfile.TemporaryDirectory() as d:
        if text is not None:
            p = os.path.join(d, "p.txt")
            with open(p, "w", encoding="utf-8") as f:
                f.write(text)
            args = ("check", p, "--dict", DICT) + args
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = sc.main(list(args))
    return code, out.getvalue(), err.getvalue()


class TestScan(unittest.TestCase):
    def test_plain_line(self):
        s = scan("Shall I compare thee to a summer's day?")
        self.assertEqual((s["marks"], s["off"], s["notes"]), ("-+" * 5, False, []))

    def test_turned_first_foot_is_named_and_allowed(self):
        s = scan("Season of mists and mellow fruitfulness")
        self.assertEqual((s["marks"], s["off"], s["notes"]), ("+--+-+-+-+", False, ["foot 1 turned round"]))

    def test_turned_foot_wants_a_pause(self):
        a, b = scan("The cat is still, winter decay away"), scan("The cat is still winter decay away")
        self.assertLess(a["cost"] + 2, b["cost"])
        self.assertTrue(b["off"])

    def test_weak_ending(self):
        self.assertEqual(scan("And our poor cat is only there in winter")["notes"], ["weak ending"])

    def test_weak_ending_is_cheap(self):
        line = "And still the silence of the sea and season"
        self.assertLessEqual(scan(line)["cost"], 0.5)
        self.assertFalse(scan(line)["off"])

    def test_syllables_run_together_or_spelled_out(self):
        w = sc.Words(DICT)
        w.d["heaven"] = ["HH EH1 V AH0 N".split()]
        self.assertEqual(dict(w.say("heaven")), {(2, 0): 0, (2,): 0.4})
        self.assertLess(dict(W.say("banishèd"))[(2, 0, 0)], dict(W.say("banished"))[(2, 0, 0)])

    def test_quotes_are_no_part_of_a_word(self):
        self.assertEqual([x for x, _ in sc.tokens("'Good day,' he said, 'tis I")], ["good", "day", "he", "said", "'tis", "i"])

    def test_main_stress_between_the_beats_is_off(self):
        s = scan("The cat decay and winter say the day")
        self.assertFalse(s["off"])
        self.assertTrue(scan("The cat winter and decay say the day")["off"])

    def test_wrong_length_is_none_or_off(self):
        self.assertIsNone(scan("The cat sat", feet=5))
        r = sc.check(W, "The winds blow bleak and shrill\n" * 3, "iambic", [5])
        self.assertEqual((r["off"], r["lines"][0]["notes"]), (3, ["3 feet, not 5"]))

    def test_other_metres(self):
        self.assertEqual(scan("But nobody knew what they meant", "anapestic", 3)["marks"], "-+--+--+")
        self.assertFalse(scan("Season mellow winter city", "trochaic", 4)["off"])
        self.assertFalse(scan("nobody nobody nobody nobody", "dactylic", 4)["off"])

    def test_metre_is_found(self):
        self.assertEqual(sc.detect(W, [sc.tokens(x) for x in sc.read_poem(LIMERICK)]), ("anapestic", [3, 3, 2, 2, 3]))
        self.assertEqual(sc.detect(W, [sc.tokens(x) for x in sc.read_poem(VILLANELLE)]), ("iambic", [3]))

    def test_words_are_taken_apart(self):
        self.assertEqual(W.say("knight-at-arms")[0][0], (1.5, 0.5, 1.5))
        self.assertIn((2, 0, 0), [lv for lv, _ in W.say("banished")] + [lv for lv, _ in W.say("banish\u00e8d")])
        self.assertEqual(sc.tokens("\u2018Tis the cats\u2019 day\u2014away!"), [("'tis", False), ("the", False), ("cats'", False), ("day", True), ("away", True)])

    def test_unknown_word_is_named_not_fatal(self):
        r = sc.check(W, "The vorpal cat is there\n", "iambic", [3])
        self.assertEqual((r["unknown"], r["off"]), (["vorpal"], 0))


class TestRhyme(unittest.TestCase):
    def kind(self, a, b):
        return sc.rhyme(W, a, b)

    def test_kinds(self):
        for a, b, want in (("love", "dove", ("perfect", 1)), ("love", "prove", ("eye", 1)), ("nation", "station", ("perfect", 2)), ("knows", "nose", ("rich", 1)),
                           ("eternity", "sea", ("light", 1)), ("wild", "weld", ("consonance", 1)), ("mean", "dream", ("assonance", 1)), ("cat", "sea", ("none", 0)), ("sea", "sea", ("same word", 1))):
            self.assertEqual(self.kind(a, b), want, (a, b))
            self.assertEqual(self.kind(b, a), want, (b, a))

    def test_near_sounds_and_one_letter(self):
        w = sc.Words(DICT)
        w.d.update(roses=["R OW1 Z IH0 Z".split()], moses=["M OW1 Z AH0 Z".split()], sew=["S OW1".split()], few=["F Y UW1".split()], do=["D UW1".split()], go=["G OW1".split()])
        self.assertEqual([sc.rhyme(w, *p)[0] for p in (("roses", "moses"), ("sew", "few"), ("do", "go"))], ["perfect", "eye", "none"])

    def test_an_unstressed_last_syllable_alone_is_no_rhyme(self):
        self.assertNotIn(self.kind("nation", "ocean")[0], sc.GOOD)


class TestForm(unittest.TestCase):
    def test_rondeau_and_kyrielle_bring_lines_back(self):
        def faults(lines, form):
            return sc.check_form(W, lines, [sc.tokens(x) for x in lines], form)[0]
        poem = ["Away, away, the winter day", "We stray and say", "in silence, sea", "and then to thee", "the summer play", "The bleak decay", "of moonlight, free", "there is a day",
                "Away, away", "the gray, the day", "we play", "we stray", "the sea", "the free", "Away, away"]
        plan = sc.FORMS["rondeau"][0]
        self.assertEqual([x for x in faults(poem, plan) if "opening" in x], [])
        poem[8] = "The ocean mist"
        self.assertEqual([x for x in faults(poem, plan) if "opening" in x], ["line 9 should be the opening words of line 1"])
        self.assertEqual(sc.expand("kyrielle", 12)[1], [(7, 3), (11, 3)])

    def test_villanelle_holds(self):
        r = sc.check(W, VILLANELLE, form="villanelle")
        self.assertEqual((r["ok"], r["problems"], r["notes"]), (True, [], []))

    def test_villanelle_faults(self):
        lost = VILLANELLE.replace("sunken sill?\nThey are all gone away,", "sunken sill?\nThe cat sat quietly there,")
        self.assertIn("line 12 should bring back line 1", sc.check(W, lost, form="villanelle")["problems"])
        self.assertTrue(any("line 14 'sea'" in p and "no rhyme" in p for p in sc.check(W, VILLANELLE.replace("skill", "sea"), form="villanelle")["problems"]))
        self.assertEqual(sc.check(W, "\n".join(VILLANELLE.split("\n")[:8]), form="villanelle")["problems"], ["6 lines, the form wants 19 lines"])

    def test_plans(self):
        self.assertEqual(sc.expand("terza", 7)[0], {0: [0, 2], 1: [1, 3, 5], 2: [4, 6]})
        self.assertEqual(sc.expand("pantoum", 12)[1], [(4, 1), (6, 3), (8, 5), (10, 7), (9, 2), (11, 0)])
        self.assertEqual(sc.expand("aabb*", 8)[0], {("a", 0): [0, 1], ("b", 0): [2, 3], ("a", 1): [4, 5], ("b", 1): [6, 7]})
        self.assertEqual(sc.expand("a R a", 3)[2], [1])
        for n, (scheme, feet, metre, syl) in sc.FORMS.items():
            self.assertTrue(metre in sc.METRES or metre is None, n)

    def test_sestina_order(self):
        ends = "cat sea day winter moonlight city".split()
        lines, order = [], list(range(6))
        for _ in range(6):
            lines += ["the " + ends[i] for i in order]
            order = [order[i] for i in (5, 0, 4, 1, 3, 2)]
        poem = lines + ["the sea the moonlight", "the winter the day", "the city the cat"]
        self.assertEqual(sc.check_form(W, poem, [sc.tokens(x) for x in poem], "sestina")[0], [])
        poem[7] = "the day"
        self.assertEqual(sc.check_form(W, poem, [sc.tokens(x) for x in poem], "sestina")[0], ["line 8 ends in 'day', the plan wants 'cat'"])
        self.assertEqual([lines[i] for i in range(6, 12)], ["the city", "the cat", "the moonlight", "the sea", "the winter", "the day"])

    def test_haiku_counts_syllables(self):
        r = sc.check(W, "An old silent pond\nA frog jumps into the pond\nSplash! Silence\n", form="haiku")
        self.assertEqual([x["off"] for x in r["lines"]], [False, False, True])


class TestCli(unittest.TestCase):
    def test_exit_codes(self):
        self.assertEqual(run("--form", "limerick", text=LIMERICK)[0], 0)
        self.assertEqual(run("--form", "limerick", text=LIMERICK.replace("Kent", "winter"))[0], 1)
        for args, text in ((("--feet", "5"), LIMERICK), (("--feet", "0", "--meter", "iambic"), LIMERICK), (("--rhyme", "a-b"), LIMERICK), ((), ""), ((), "# title\n\n123\n")):
            code, out, err = run(*args, text=text)
            self.assertEqual((code, out), (2, ""), args)
            self.assertTrue(err.startswith("scansion: "), err)

    def test_no_dictionary_says_how_to_get_it(self):
        old = os.environ.get("PROCWRIGHT_CACHE")
        with tempfile.TemporaryDirectory() as d:
            os.environ["PROCWRIGHT_CACHE"] = d
            try:
                code, _, err = run("rhyme", "a", "b")
            finally:
                os.environ.pop("PROCWRIGHT_CACHE") if old is None else os.environ.update(PROCWRIGHT_CACHE=old)
        self.assertEqual(code, 2)
        self.assertIn("dict --fetch", err)

    def test_old_code_page(self):
        with tempfile.TemporaryDirectory() as d:
            for enc in ("utf-8", "utf-8-sig", "cp1252"):
                f = sc.Path(d) / enc
                f.write_bytes("Shall I compare th\u00e9e to a summer\u2019s day?\r\n".encode(enc))
                self.assertEqual(sc.read_file(f).strip(), "Shall I compare th\u00e9e to a summer\u2019s day?")

    def test_json_and_own_scheme(self):
        code, out, _ = run("--rhyme", "aabba", "--json", text=LIMERICK)
        r = json.loads(out)
        self.assertEqual((code, r["metre"]["name"], [p[2] for p in r["rhymes"]]), (0, "anapestic", ["perfect"] * 3))
        self.assertLess(r["rough"], 0.37)


class SecondCheck(unittest.TestCase):
    """What other poets showed before the merge."""

    def words(self, **more):
        w = sc.Words(DICT)
        w.d.update({k: [v.split()] for k, v in more.items()})
        return w

    def test_th_has_no_syllable(self):
        self.assertEqual([w for w, _ in sc.tokens("rend th' affrighted skies, th'impending woe")], ["rend", "affrighted", "skies", "impending", "woe"])
        self.assertEqual([w for w, _ in sc.tokens("with the thing")], ["with", "the", "thing"])

    def test_foreign_letters_do_not_cut_a_word(self):
        self.assertEqual([w for w, _ in sc.tokens("Simætha, Zoë, naïve façade and the banishèd")], ["simaetha", "zoe", "naive", "facade", "and", "the", "banishèd"])

    def test_word_read_as_two_is_a_guess(self):
        w = self.words(perse="P ER1 S", phone="F OW1 N", sea="S IY1")
        self.assertIn(4, [len(lv) for lv, _ in w.say("persephone")])
        r = sc.check(w, "persephone\nsea", "iambic", [2], scheme="aa")
        self.assertEqual(r["unknown"], ["persephone (read as perse + phone)"])
        self.assertEqual(r["problems"], [])
        self.assertIn("cannot say", r["notes"][0])

    def test_dactylic_ending_when_the_metre_is_given(self):
        w = self.words(lady="L EY1 D IY0", portugal="P AO1 R CH AH0 G AH0 L", young="Y AH1 NG")
        line = "a lady, a lady of Portugal"
        self.assertEqual(sc.check(w, line, "anapestic", [3])["off"], 0)
        self.assertLess(sc.scan(w, sc.tokens(line), "anapestic", 3, 0.4)["cost"], sc.scan(w, sc.tokens(line), "anapestic", 3)["cost"])

    def test_changing_lengths_are_not_called_prose(self):
        w = self.words(hill="HH IH1 L")
        long, short = "the hill " * 6, "the hill " * 2
        r = sc.check(w, "\n".join([long, short, short, long, short, long]))
        self.assertGreater(r["rough"], sc.PROSE)
        self.assertLess(r["rough_any_length"], 0.3)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            sc.show(r)
        self.assertIn("name the lengths", out.getvalue())
        self.assertNotIn("prose (", out.getvalue())
        self.assertNotIn("rough_any_length", sc.check(w, "\n".join([long] * 4)))

    def test_empty_scheme_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "p.txt")
            with open(p, "w") as f:
                f.write("the day")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(sc.main(["check", p, "--rhyme", "", "--dict", DICT]), 2)


if __name__ == "__main__":
    unittest.main()
