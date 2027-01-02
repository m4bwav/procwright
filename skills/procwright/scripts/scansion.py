#!/usr/bin/env python3
"""scansion.py: does this verse scan, does it rhyme, does it keep its form? For English text from anywhere.

  scansion.py dict --fetch                              once: the CMU Pronouncing Dictionary (3.6 MB) into the cache
  scansion.py check poem.txt                            finds the metre, marks every line, names the lines that are off
  scansion.py check poem.txt --meter iambic --feet 5    the metre you meant; --feet 4,3 for lines that alternate
  scansion.py check poem.txt --form villanelle          line count, rhyme scheme and refrains too (scansion.py forms)
  scansion.py check poem.txt --rhyme "abab cdcd"        a scheme of your own: a b rhyme, A1 is a line that comes back, x is free
  scansion.py rhyme love prove                          what kind of rhyme two words make

Exit code 0 when nothing is off, 1 when something is, 2 when it could not look. Standard library, Python 3.9+.
Which feet may be swapped, the kinds of rhyme and the plans of the forms follow Stephen Fry, The Ode Less Travelled
(2005), ch. 1 to 3, in own words; how often they hold on real poems is in RESEARCH.md (R-20270101-2).
"""
import argparse
import difflib
import json
import os
import re
import sys
import unicodedata
import urllib.request
from pathlib import Path

URL = "https://raw.githubusercontent.com/cmusphinx/cmudict/master/cmudict.dict"
# small words: they take a beat only when the line gives them one
SMALL = set("""a an the and or nor but if as than that this these those of in on at to for from by with up out into upon
i me my mine we us our you your he him his she her it its they them their thee thou thy thine ye who whom whose which
what when where while how am is are was were be been do does did has have had will would shall should can could
may might must not no so too then there here such some any each both o oh 'tis 'twas 'twere 'twill hath doth
dost hast art wert wilt shalt canst let yet ere o'er oft""".split())
# two syllables, but lighter than a noun: the first stress may stand off the beat
LIGHT = set("into upon over under after never ever any many only very within without until unto".split())
ARCHAIC = {"thee": "DH IY1", "thou": "DH AW1", "thy": "DH AY1", "thine": "DH AY1 N", "hath": "HH AE1 TH", "doth": "D AH1 TH",
           "dost": "D AH1 S T", "hast": "HH AE1 S T", "wert": "W ER1 T", "wilt": "W IH1 L T", "shalt": "SH AE1 L T",
           "canst": "K AE1 N S T", "didst": "D IH1 D S T", "ere": "EH1 R", "o'er": "AO1 R", "ne'er": "N EH1 R", "e'er": "EH1 R",
           "e'en": "IY1 N", "'tis": "T IH1 Z", "'twas": "T W AH1 Z", "'twere": "T W ER1", "'twill": "T W IH1 L", "ye": "Y IY1",
           "oft": "AO1 F T", "heav'n": "HH EH1 V N", "ev'ry": "EH1 V R IY0", "flow'r": "F L AW1 R", "pow'r": "P AW1 R",
           "hour": "AW1 R", "our": "AW1 R", "fire": "F AY1 R", "'midst": "M IH1 D S T", "enow": "IH0 N AW1", "wherefore": "W EH1 R F AO0 R"}
SPELL = (("our", "or"), ("ise", "ize"), ("isi", "izi"), ("ys", "yz"), ("grey", "gray"), ("tre", "ter"), ("'d", "ed"),
         ("lled", "led"), ("lling", "ling"))
ENDS = (("'s", ["Z"]), ("s'", []), ("'", []), ("eth", ["IH0", "TH"]), ("est", ["AH0", "S", "T"]), ("'st", ["S", "T"]),
        ("ward", ["W", "ER0", "D"]), ("less", ["L", "AH0", "S"]), ("ness", ["N", "AH0", "S"]), ("ly", ["L", "IY0"]), ("s", ["Z"]),
        ("ing", ["IH0", "NG"]), ("er", ["ER0"]), ("y", ["IY0"]))
FRONTS = (("un", ["AH0", "N"]), ("out", ["AW1", "T"]), ("be", ["B", "IH0"]), ("re", ["R", "IY0"]), ("over", ["OW1", "V", "ER0"]), ("a", ["AH0"]))
# name: (scheme, feet per line, metre, syllables per line). A * repeats the scheme with fresh rhymes, x is a free line.
FORMS = {
    "couplets": ("aa*", None, None, None), "quatrain": ("abab*", None, None, None), "envelope": ("abba*", None, None, None),
    "ballad": ("xaxa*", "4,3", "iambic", None), "common-measure": ("abab*", "4,3", "iambic", None), "rubai": ("aaxa*", "5", "iambic", None),
    "rhyme-royal": ("ababbcc*", "5", "iambic", None), "ottava-rima": ("abababcc*", "5", "iambic", None),
    "spenserian-stanza": ("ababbcbcc*", "5,5,5,5,5,5,5,5,6", "iambic", None), "terza-rima": ("terza", "5", "iambic", None),
    "sonnet": ("abab cdcd efef gg", "5", "iambic", None), "petrarchan-sonnet": ("abba abba xxxxxx", "5", "iambic", None),
    "spenserian-sonnet": ("abab bcbc cdcd ee", "5", "iambic", None),
    "villanelle": ("A1 b A2 a b A1 a b A2 a b A1 a b A2 a b A1 A2", None, None, None), "triolet": ("A1 B1 a A1 a b A1 B1", None, None, None),
    "rondel": ("A1 B1 b a a b A1 B1 a b b a A1", None, None, None), "rondeau": ("a a b b a a a b R a a b b a R", None, None, None),
    "kyrielle": ("kyrielle", None, None, None), "pantoum": ("pantoum", None, None, None), "sestina": ("sestina", None, None, None),
    "limerick": ("aabba", "3,3,2,2,3", "anapestic", None), "haiku": ("xxx", None, None, (5, 7, 5)), "tanka": ("xxxxx", None, None, (5, 7, 5, 7, 7))}
SAID = {"terza": "aba bcb cdc ...", "pantoum": "lines 2 and 4 come back as 1 and 3 of the next stanza", "sestina": "six end words in turning order, all six in the last three lines",
        "kyrielle": "the last line of every stanza of four is the same"}
METRES = {"iambic": "01", "trochaic": "10", "anapestic": "001", "dactylic": "100"}
# liberties with a foot inside the line: (pattern, name)
SWAPS = {"iambic": (("10", "turned"), ("001", "three")), "trochaic": (("01", "turned"), ("100", "three")), "anapestic": (("01", "two"),), "dactylic": (("10", "two"),)}
FRONT = {"iambic": (("1", 1.0, "first syllable missing"),), "trochaic": (("0", 1.0, "a syllable before the first beat"),), "anapestic": (),
         "dactylic": (("0", 1.2, "a syllable before the first beat"), ("00", 1.4, "two syllables before the first beat"))}
FEET = {1: "monometer", 2: "dimeter", 3: "trimeter", 4: "tetrameter", 5: "pentameter", 6: "hexameter", 7: "heptameter", 8: "octameter"}
PROSE = 0.37  # roughness above which the metre found is no steadier than prose cut to length
FIGHT = 3.0  # a main stress off the beat, or a foot turned round where no pause covers it


def cache():
    return Path(os.environ.get("PROCWRIGHT_CACHE") or os.path.join(os.path.expanduser("~"), ".cache", "procwright")) / "cmudict.dict"


def fetch(url=URL):
    p = cache()
    p.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "procwright"}), timeout=60) as r:
        data = r.read(20_000_000)
    if data.count(b"\n") < 100_000:
        raise ValueError("what came from %s is no pronouncing dictionary" % url)
    tmp = p.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(p)
    return p


def accentless(w):
    return w.replace("è", "e").replace("é", "e")


def vowel(s):
    return s[-1].isdigit()


class Words:
    """Pronunciations. A word nobody knows gets a guessed number of syllables with free stress, and is named."""

    def __init__(self, path=None):
        self.d, self.memo, self.two = {}, {}, {}  # two: words read as two others, a guess
        path = Path(path) if path else cache()
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            w, _, ph = line.split("#")[0].split(";;;")[0].partition(" ")
            if ph.strip():
                self.d.setdefault(re.sub(r"\(\d+\)$", "", w.lower()), []).append(ph.split())
        if not self.d:
            raise ValueError("no pronunciations in %s" % path)
        for w, ph in ARCHAIC.items():
            have = self.d.setdefault(w, [])
            if ph.split() not in have:
                have.insert(0, ph.split())

    def raw(self, w):
        """Every pronunciation, by the spelling or by the parts of the word."""
        if w in self.d:
            return self.d[w]
        for a, b in SPELL:
            if a in w and w.replace(a, b) != w and self.raw(w.replace(a, b)):
                return self.raw(w.replace(a, b))
        if "-" in w:
            parts = [self.raw(p) for p in w.split("-") if p]
            return [[s for p in parts for s in p[0]]] if parts and all(parts) else []
        for suf, add in ENDS:
            stem = w[:-len(suf)]
            if w.endswith(suf) and len(stem) > 1:
                for st in (stem, stem + "e", stem[:-1] if stem[-1] == stem[-2] else stem):
                    if st in self.d:
                        return [p + add for p in self.d[st]]
        for pre, add in FRONTS:
            if w.startswith(pre) and len(w) > len(pre) + 2 and w[len(pre):] in self.d:
                return [add + p for p in self.d[w[len(pre):]]]
        for i in range(3, len(w) - 2):  # two words written as one: moonlit, deathbed
            if w[:i] in self.d and w[i:] in self.d and w[i:] not in SMALL:
                self.two[w] = w[:i] + " + " + w[i:]
                return [self.d[w[:i]][0] + [s.replace("1", "2") for s in self.d[w[i:]][0]]]
        return []

    def say(self, w):
        if w not in self.memo:
            self.memo[w] = self._say(w)
        return self.memo[w]

    def _say(self, w):
        """[(levels, cost)]: a level per syllable, 0 weak, .5 small word, 1 second stress, 1.5 word of one syllable, 2 main stress."""
        accent = "è" in w or "é" in w
        w = accentless(w)
        if "-" in w and w not in self.d:  # knight-at-arms: every part keeps its own weight
            out = {(): 0}
            for part in filter(None, w.split("-")):
                out = {a + b: round(c + d, 2) for a, c in out.items() for b, d in self.say(part)}
            return list(out.items())
        small, out = w in SMALL or (w.split("'")[0] in SMALL and "'" in w[1:]), []
        for ph in self.raw(w):
            at = [i for i, s in enumerate(ph) if vowel(s)]
            lv = [{"1": 2, "2": 1, "0": 0}[ph[i][-1]] for i in at]
            if len(lv) == 1:
                lv = [0.5 if small else 1.5]
            elif small or w in LIGHT:
                lv = [min(x, 1.5) for x in lv]
            out.append((tuple(lv), 0))
            if sorted(lv) == [1, 2]:  # sometime, moonlight: the line may lean on the other half
                out.append((tuple(lv[::-1]), 0.5))
            # what poets run together: two vowels in a row, heav(e)n, and a weak vowel before r l n m and another weak one
            for n, i in enumerate(at):
                if i and ph[i][-1] == "0" and lv:
                    nx, nx2 = ph[i + 1:i + 2], ph[i + 2:i + 3]
                    if vowel(ph[i - 1]) or (ph[i - 1] in ("V", "DH") and nx == ["N"]) or (ph[i] == "ER0" and nx and nx[0][-1] == "0") \
                            or (nx and nx[0][0] in "RLNM" and nx2 and nx2[0][-1] == "0"):
                        out.append((tuple(lv[:n] + lv[n + 1:]), 0.4))
            if w.endswith("ed") and len(ph) > 2 and ph[-1] in ("D", "T") and ph[-2][-1] != "0":  # banished in three syllables
                out.append((tuple(lv if len(lv) > 1 else [2]) + (0,), -0.1 if accent else 0.5))
        if not out or w in self.two:  # moonlit is right as moon + lit, Persephone is not perse + phone: leave both readings open
            n, more = len(re.findall(r"[aeiouy]+", re.sub(r"(?<=[^aeiouyl])e$|(?<=[^aeiouytd])ed$", "", w))) or 1, 0.6 if out else 0
            out += sorted((((None,) * k, more + 0.3 * abs(n - k)) for k in {n, n + 1, max(1, n - 1)}), key=lambda x: x[1])
        best = {}
        for lv, c in out:
            best[lv] = min(c, best.get(lv, 9))
        return list(best.items())


def tokens(line):
    """[(word, a pause follows)]"""
    line = line.replace("&", " and ").replace("’", "'").replace("‘", "'").lower().replace("æ", "ae").replace("œ", "oe")
    line = "".join(c if c in "èé" else unicodedata.normalize("NFD", c)[0] for c in unicodedata.normalize("NFC", line))  # Zoë, naïve
    line = re.sub(r"\bth'\s*(?=[a-z])", "", line)  # th' affrighted skies: no syllable of its own
    out = []
    for m in re.finditer(r"('?[a-zèé]+(?:['-][a-zèé]+)*'?)([^a-z']*)", line):
        w = m[1]
        if w[0] == "'" and w.rstrip("'") not in ARCHAIC:
            w = w[1:]
        if w.endswith("'") and not w.endswith("s'"):
            w = w[:-1]
        if w:
            out.append((w, bool(re.search(r"[,.;:!?()–—…\"]|--| - ", m[2]))))
    return out


def weight(level, beat):
    """Cost of a syllable on a beat, or between beats."""
    if level is None:
        return 0.1
    return {0: 0.6, 0.5: 0.3, 1: 0.05}.get(level, 0) if beat else {0: 0, 0.5: 0, 1: 0.3, 1.5: 0.5}.get(level, FIGHT)


def foots(metre, k, feet, pause):
    """The patterns foot k may take: (pattern, cost, note). `pause`: the foot starts after a comma or a stop."""
    last, n = k == feet - 1, k + 1
    yield METRES[metre], 0, None
    for pat, kind in SWAPS[metre]:
        if kind == "turned" and not last and (metre == "iambic" or k):
            yield pat, 0.4 if metre == "iambic" and (k == 0 or pause) else FIGHT, "foot %d turned round" % n
        elif kind == "three":
            yield pat, 1.1, "three syllables in foot %d" % n
        elif kind == "two":
            free = k == 0 or (metre == "dactylic" and last)
            yield pat, 0.3 if free else 0.6, None if free else "two syllables in foot %d" % n
    if last and metre in ("trochaic", "dactylic"):
        yield "1", 0.1 if metre == "trochaic" else 0.3, None


def scan(words, toks, metre, feet, double=1.2):
    """The cheapest way to say a line in so many feet: {"cost", "marks", "notes", "off"}, or None when it has another length.
    double: the price of two syllables after the last beat."""
    weak = 0.2 if metre in ("iambic", "anapestic") else 1.2
    # a cell: (what is left of this foot, feet begun, syllables after the last beat) -> (cost, marks, notes)
    cells = {("", 0, 0): (0.0, "", ())}
    for pat, c, note in FRONT[metre]:
        cells[(pat, int(pat == "1"), 0)] = (c + (1.0 if metre == "iambic" and feet > 4 else 0), "", (note,))
    pause = False
    for w, after in toks:
        new = {}
        for (rest, k, t), (c, marks, notes) in cells.items():
            for lv, wc in words.say(w):
                todo = [(rest, k, t, c + wc, marks, notes)]
                for n, level in enumerate(lv):
                    more = []
                    for r, kk, tt, cc, mm, nn in todo:
                        if r:
                            more.append((r, kk, tt, cc, mm, nn))
                        elif kk < feet:
                            more += [(p, kk + 1, tt, cc + pc, mm, nn + ((note,) if note else ())) for p, pc, note in foots(metre, kk, feet, pause and n == 0)]
                        elif tt < 2:
                            more.append(("0", kk, tt + 1, cc + (double if tt else weak), mm, nn + ("two syllables after the last beat" if tt else "weak ending",)))
                    todo = []
                    for r, kk, tt, cc, mm, nn in more:
                        x = weight(level, r[0] == "1")
                        todo.append((r[1:], kk, tt, cc + x, mm + "-+"[r[0] == "1"], nn + (("'%s' is stressed between the beats" % w,) if x == FIGHT else ())))
                for r, kk, tt, cc, mm, nn in todo:
                    if (r, kk, tt) not in new or cc < new[(r, kk, tt)][0]:
                        new[(r, kk, tt)] = (cc, mm, nn)
        cells, pause = new, after
    done = [v for (r, k, t), v in cells.items() if k == feet and not r]
    if metre == "dactylic":
        done += [(v[0] + 0.3,) + v[1:] for (r, k, t), v in cells.items() if k == feet and r == "0"]
    if not done:
        return None
    c, marks, notes = min(done)
    return {"cost": round(c, 2), "marks": marks, "notes": [n for n in dict.fromkeys(notes) if not (n == "weak ending" and "two syllables after the last beat" in notes)],
            "off": c >= 0.9 + 0.27 * feet}  # one fight, or more small liberties than the line has room for


def syllables(words, toks):
    """(fewest, as written, most)"""
    says = [[len(lv) for lv, _ in words.say(w)] for w, _ in toks]
    return sum(map(min, says)), sum(s[0] for s in says), sum(map(max, says))


def lengths(words, toks, metre):
    """[(cost, feet)] of every length the line can have"""
    lo, _, hi = syllables(words, toks)
    n = len(METRES[metre])
    return [(s["cost"], f) for f in range(max(1, lo // n - 1), min(8, hi // (2 if n == 3 else n) + 1) + 1) for s in [scan(words, toks, metre, f)] if s]


def plans(feet):
    """One length for all lines, two that alternate, or the limerick's"""
    def common(xs):
        return max(sorted(set(xs)), key=xs.count)
    good = [f for f in feet if f] or [4]
    out, a, b = [[common(good)]], [f for f in feet[::2] if f], [f for f in feet[1::2] if f]
    if a and b and common(a) != common(b):
        out.append([common(a), common(b)])
    return out + ([[3, 3, 2, 2, 3]] if len(feet) % 5 == 0 else [])


def detect(words, lines, metres=tuple(METRES)):
    """(metre, [feet per line]) that fits the whole poem cheapest"""
    some, best = lines[:24], None
    for metre in metres:
        got = [lengths(words, t, metre) for t in some]
        for plan in plans([min(g)[1] if g else 0 for g in got]):
            cost = sum(min([4.0] + [c for c, f in g if f == plan[i % len(plan)]]) for i, g in enumerate(got)) / len(some)
            cost += {"iambic": 0, "anapestic": 0.3}.get(metre, 0.25) + 0.1 * (len(plan) > 1)
            if best is None or cost < best[0]:
                best = (cost, metre, plan)
    return best[1], best[2]


# ---- rhyme

def tails(words, w):
    """[(sounds before, sounds from a stressed vowel to the end, syllables, light)]"""
    out = set()
    for ph in words.raw(w):
        at = [i for i, s in enumerate(ph) if vowel(s)]
        if not at:
            continue
        main = [i for i in at if ph[i][-1] in "12"] or at[-1:]
        cuts = {(main[-1], False), (main[0], False)}
        if len(at) > 2 and main[-1] < at[-2]:  # eternity with sea: after two weak syllables the last one carries a beat
            cuts.add((at[-1], True))
        for cut, light in cuts:
            on = []
            for s in reversed(ph[:cut]):
                if vowel(s):
                    break
                on.insert(0, s)
            tail = [s.rstrip("012").replace("AO", "AA") for s in ph[cut:]]
            tail = [tail[0]] + ["AH" if s == "IH" else s for s in tail[1:]]
            out.add((tuple(on), tuple(tail), sum(vowel(s) for s in ph[cut:]), light))
    return sorted(out)


KINDS = ["perfect", "rich", "light", "same word", "consonance", "assonance", "eye", "none"]
GOOD = KINDS[:4]


def rhyme(words, a, b):
    """(kind, syllables) of the rhyme between two words, the best over their pronunciations."""
    if a == b:
        return "same word", 1
    best = ("none", 0)
    for oa, ta, na, la in tails(words, a):
        for ob, tb, nb, lb in tails(words, b):
            if ta == tb:
                kind = "light" if la or lb else "rich" if oa == ob else "perfect"
            elif na == nb and len(ta) > 1 and ta[1:] == tb[1:]:
                kind = "consonance"
            elif na == nb and ta[0] == tb[0]:
                kind = "assonance"
            else:
                continue
            if (KINDS.index(kind), -na) < (KINDS.index(best[0]), -best[1]):
                best = (kind, na)
    if best[0] not in GOOD:
        ea, eb = (re.search(r"[aeiouy]+[^aeiouy]*e?$", x) for x in (a, b))
        if ea and eb and ea[0] == eb[0] and len(ea[0]) > 1:
            return "eye", 1
    return best


# ---- form

def plain(line):
    return " ".join(w for w, _ in tokens(line))


def like(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio()


def same_end(a, b):
    return a.rstrip("s") == b.rstrip("s") or (min(len(a), len(b)) > 3 and (a.startswith(b) or b.startswith(a) or a.endswith(b) or b.endswith(a)))


def expand(form, n):
    """(rhyme groups {name: [line]}, refrains [(line, earlier line)], short refrains [line], what is wrong with the length)"""
    groups, back, short = {}, [], []
    if form == "terza":
        for i in range(n):
            groups.setdefault(i // 3 + (i % 3 == 1), []).append(i)  # the middle line starts the next stanza's rhyme
        return groups, back, short, None if n % 3 in (0, 1) and n > 3 else "stanzas of 3 and one line at the end"
    if form == "pantoum":
        if n < 8 or n % 4:
            return None, back, short, "a multiple of 4 lines, 8 at least"
        for s in range(0, n, 4):
            groups[s], groups[s + 1] = [s, s + 2], [s + 1, s + 3]
            if s:
                back += [(s, s - 3), (s + 2, s - 1)]
        return groups, back + [(n - 3, 2), (n - 1, 0)], short, None
    if form == "kyrielle":
        return groups, [(i, 3) for i in range(7, n, 4)], short, None if n % 4 == 0 and n > 4 else "a multiple of 4 lines, 8 at least"
    rep, toks = form.endswith("*"), re.findall(r"[A-Z]\d|[A-Za-z]", form)
    if n % len(toks) if rep else n != len(toks):
        return None, back, short, ("a multiple of %d lines" if rep else "%d lines") % len(toks)
    first = {}
    for i in range(n):
        t, r = toks[i % len(toks)], i // len(toks)
        if t == "R":
            short.append(i)
        elif t != "x":
            if t[0].isupper() and (t, r) in first:
                back.append((i, first[(t, r)]))
                continue
            first[(t, r)] = i
            groups.setdefault((t[0].lower(), r), []).append(i)
    return groups, back, short, None


def check_form(words, lines, toks, form):
    """(problems, notes, pairs) on length, rhyme and refrains"""
    bad, notes, pairs, ends = [], [], [], [t[-1][0] for t in toks]
    if form == "sestina":
        if len(lines) != 39:
            return ["%d lines, the form wants 39: six stanzas of six and three at the end" % len(lines)], notes, pairs
        order = list(range(6))
        for s in range(1, 6):
            order = [order[i] for i in (5, 0, 4, 1, 3, 2)]
            bad += ["line %d ends in '%s', the plan wants '%s'" % (6 * s + i + 1, ends[6 * s + i], ends[o]) for i, o in enumerate(order) if not same_end(ends[6 * s + i], ends[o])]
        tail = " ".join(plain(x) for x in lines[36:]).split()
        return bad + ["'%s' is missing from the last three lines" % w for w in ends[:6] if not any(same_end(w, t) for t in tail)], notes, pairs
    groups, back, short, wrong = expand(form, len(lines))
    if wrong:
        bad.append("%d lines, the form wants %s" % (len(lines), wrong))
        if groups is None:
            return bad, notes, pairs
    for i, k in back:
        r = like(plain(lines[i]), plain(lines[k]))
        if r < 0.6 and not (r > 0.35 and ends[i] == ends[k]):
            bad.append("line %d should bring back line %d" % (i + 1, k + 1))
        elif r < 1:
            notes.append("line %d brings back line %d with changes" % (i + 1, k + 1))
    for i in short:
        a, b = plain(lines[i]), plain(lines[0])
        if like(a, b[:len(a)]) < 0.8:
            bad.append("line %d should be the opening words of line 1" % (i + 1))
    for idx in groups.values():
        for j, i in enumerate(idx[1:], 1):
            (kind, n), k = min(((rhyme(words, ends[i], ends[k]), k) for k in idx[:j]), key=lambda x: KINDS.index(x[0][0]))
            pairs.append((i + 1, k + 1, kind, n))
            text = "line %d '%s' with line %d '%s': " % (i + 1, ends[i], k + 1, ends[k])
            missing = [w for w in (ends[i], ends[k]) if not words.raw(w) or w in words.two]
            if missing and kind == "none":
                notes.append(text + "cannot say, '%s' is not in the dictionary" % missing[0])
            elif kind in ("none", "assonance"):
                bad.append(text + ("no rhyme" if kind == "none" else "only the vowel agrees"))
            elif kind not in ("perfect", "light"):
                notes.append(text + {"eye": "rhymes to the eye only", "consonance": "slant, the consonants agree", "rich": "rich, the same sound before the vowel too", "same word": "the same word"}[kind])
    return bad, notes, pairs


def read_poem(text):
    """Lines of verse: no blank lines, no markdown heading, no line numbers"""
    out = []
    for line in text.splitlines():
        s = re.sub(r"^\s*(?:>\s*)?(?:\d+[.)]?\s+)?|[*_`]+|\s+\d+\s*$", "", line).strip()
        if tokens(s) and not line.lstrip().startswith("#"):
            out.append(s)
    return out


def check(words, text, metre=None, feet=None, form=None, scheme=None):
    lines = read_poem(text)
    if not lines:
        raise ValueError("no lines of verse in there")
    if len(lines) > 5000:
        raise ValueError("%d lines; check one poem at a time" % len(lines))
    toks, syl = [tokens(x) for x in lines], None
    if form:
        scheme, f2, m2, syl = FORMS[form]
        if f2 and not metre and not feet:
            metre, feet = m2, [int(x) for x in f2.split(",")]
    res = {"metre": None, "form": form, "lines": []}
    if syl:
        for i, t in enumerate(toks):
            lo, mid, hi = syllables(words, t)
            want = syl[i] if i < len(syl) else None
            res["lines"].append({"n": i + 1, "text": lines[i], "syllables": mid, "want": want, "off": want is not None and not lo <= want <= hi})
    else:
        found = not (metre and feet)
        if found:
            metre, feet = detect(words, toks, (metre,) if metre else tuple(METRES))
        res["metre"] = {"name": metre, "feet": feet, "found": found}
        short = expand(scheme, len(lines))[2] if scheme and "R" in scheme else ()
        for i, t in enumerate(toks):
            f = min(lengths(words, t, metre) or [(0, feet[0])])[1] if i in short else feet[i % len(feet)]
            s = scan(words, t, metre, f, 0.4 if metre == "anapestic" and not found else 1.2)  # a young lady of Portugal: at home in a limerick
            row = {"n": i + 1, "text": lines[i], "syllables": syllables(words, t)[1], "off": not s or s["off"], "marks": s["marks"] if s else "", "notes": s["notes"] if s else [],
                   "cost": min(s["cost"] if s else 4, 4) / f}
            if row["off"]:
                other = [x for x in lengths(words, t, metre) if x[0] < 0.9 + 0.27 * x[1] and x[1] != f]
                if other:
                    row["notes"] = ["%d feet, not %d" % (min(other)[1], f)]
                elif not s:
                    row["notes"] = ["does not fit %d %s feet" % (f, metre)]
                elif not any("between" in n for n in s["notes"]):
                    row["notes"].append("too many liberties for one line")
            res["lines"].append(row)
    if res["metre"]:
        res["rough"] = round(sum(r.pop("cost") for r in res["lines"]) / len(lines), 2)
        if res["rough"] > PROSE:  # the same with every line at its own length: a stanza of 5,3,5,2 feet is no prose
            own = [min((c / f for c, f in lengths(words, t, metre)), default=4) for t in toks]
            res["rough_any_length"] = round(sum(own) / len(own), 2)
    res["off"] = sum(r["off"] for r in res["lines"])
    res["problems"], res["notes"], res["rhymes"] = check_form(words, lines, toks, scheme) if scheme else ([], [], [])
    res["unknown"] = sorted({p for t in toks for w, _ in t for p in ([w] if words.raw(accentless(w)) else accentless(w).split("-")) if p and not words.raw(p)})
    res["unknown"] += ["%s (read as %s)" % x for x in sorted(words.two.items()) if any(x[0] in w.split("-") for t in toks for w, _ in t)]
    res["ok"] = not res["off"] and not res["problems"]
    return res


def show(r):
    if r["metre"]:
        f = r["metre"]["feet"]
        print("%s %s%s: %d of %d lines off" % (r["metre"]["name"], FEET[f[0]] if len(f) == 1 else "/".join(map(str, f)) + " feet",
                                              " (found, not given)" if r["metre"]["found"] else "", r["off"], len(r["lines"])))
        print("roughness %.2f a foot (half of the poems scanned by hand are under 0.2, prose cut to length is over 0.37)%s" % (r["rough"], "" if r["rough"] <= PROSE else
              ": the lines keep the metre but not one length, so name the lengths with --meter and --feet, such as 5,3,5,2" if r["rough_any_length"] < 0.3 else ": no steadier than prose (dialect and mixed metres end up here too)"))
    for x in r["lines"]:
        mark, head = "!" if x["off"] else " ", "%d syllables" % x["syllables"] if "want" in x or not x["marks"] else x["marks"]
        notes = ["the form wants %s" % x["want"]] if "want" in x and x["off"] else x.get("notes", [])
        print("%s %3d  %-16s %s%s" % (mark, x["n"], head, x["text"], "  [%s]" % "; ".join(notes) if notes else ""))
    for p in r["problems"]:
        print("! " + p)
    for p in r["notes"]:
        print("  " + p)
    if r["unknown"]:
        print("not in the dictionary, stress guessed: " + ", ".join(r["unknown"][:20]))


def read_file(name):
    """The text of a file: UTF-8, else the Windows code page old text files are in."""
    raw = Path(name).read_bytes()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="scan a poem")
    c.add_argument("file", help="a text file, or - for standard input")
    c.add_argument("--meter", "--metre", choices=sorted(METRES))
    c.add_argument("--feet", help="beats per line, or a cycle such as 4,3")
    c.add_argument("--form", choices=sorted(FORMS))
    c.add_argument("--rhyme", metavar="SCHEME")
    c.add_argument("--json", action="store_true")
    r = sub.add_parser("rhyme", help="kind of rhyme of each word with the first")
    r.add_argument("words", nargs="+")
    sub.add_parser("forms", help="the forms and their plans")
    d = sub.add_parser("dict", help="where the dictionary is; --fetch gets it")
    d.add_argument("--fetch", action="store_true")
    for p in (c, r):
        p.add_argument("--dict", help="a file in CMUdict format instead of the cached one")
    a = ap.parse_args(argv)
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    try:
        if a.cmd == "forms":
            for n, (s, f, m, y) in sorted(FORMS.items()):
                print("%-18s %s%s%s" % (n, SAID.get(s, s), "; %s, %s feet" % (m, f) if f else "", "; %s syllables" % "-".join(map(str, y)) if y else ""))
            return 0
        if a.cmd == "dict":
            print(fetch() if a.fetch else cache() if cache().exists() else "not here yet: scansion.py dict --fetch")
            return 0 if cache().exists() else 2
        if not a.dict and not cache().exists():
            raise ValueError("the pronouncing dictionary is not here yet: run scansion.py dict --fetch once (3.6 MB)")
        words = Words(a.dict)
        if a.cmd == "rhyme":
            if len(a.words) < 2:
                raise ValueError("give two words or more")
            first = a.words[0].lower()
            for w in map(str.lower, a.words[1:]):
                miss = [x for x in (first, w) if not words.raw(x)]
                k, n = rhyme(words, first, w)
                print("%s / %s: %s" % (first, w, "not in the dictionary: " + ", ".join(miss) if miss else k + {2: " (double)", 3: " (triple)"}.get(n, "") * (k in GOOD)))
            return 0
        feet = None
        if a.feet:
            if not re.fullmatch(r"[1-8](,[1-8])*", a.feet):
                raise ValueError("--feet wants numbers from 1 to 8, such as 5 or 4,3")
            if not a.meter:
                raise ValueError("--feet wants --meter too")
            feet = [int(x) for x in a.feet.split(",")]
        if a.rhyme is not None and (a.form or not re.fullmatch(r"\s*(?:(?:[A-Z]\d|[a-z])\s*)+\*?", a.rhyme)):
            raise ValueError("--rhyme wants a scheme such as 'abab cdcd' and no --form beside it")
        text = sys.stdin.read() if a.file == "-" else read_file(a.file)
        res = check(words, text, a.meter, feet, a.form, a.rhyme)
    except (ValueError, OSError) as e:
        print("scansion: %s" % e, file=sys.stderr)
        return 2
    print(json.dumps(res, ensure_ascii=False, indent=1)) if a.json else show(res)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
